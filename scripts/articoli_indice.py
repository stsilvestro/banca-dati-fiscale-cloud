"""Articoli di stampa e di dottrina per ogni voce dell'Indice della pagina "Banca dati fiscale di studio".

Per ogni voce dell'albero (indice_pagina.json, aree fisco e lavoro) cerca nella banca dati gli articoli
pertinenti tra la dottrina EC News (dottrina-fiscale, dottrina-lavoro) e le notizie delle testate (news),
e scrive archivio/articoli_indice.json.gz.txt per la pagina.

Di ogni articolo si tengono SOLO titolo, testata, data, una sintesi breve e il link: il testo resta sul sito
della testata (diritto d'autore).

Uso: python articoli_indice.py [--dir CARTELLA] [--out CARTELLA_PAGINA] [--per-voce 8]
"""
import argparse
import base64
import gzip
import json
import os
import re
import sqlite3
import sys
import unicodedata
from datetime import date, datetime
from pathlib import Path

STOP = set("""a ad al allo ai agli all alla alle agl col coi con da dal dallo dai dagli dall dalla dalle di del dello
dei degli dell della delle e ed in nel nello nei negli nell nella nelle o od per su sul sullo sui sugli sull sulla sulle
tra fra il lo la i gli le l un uno una un' che chi cui non come anche piu più ma se si sia sono essere ex art artt c
d dlgs dl dpr n nr cd c.d. es ecc altri altre altro altra casi caso aspetti aspetto generali generale particolari
particolare premessa nozione nozioni disciplina profili profilo regole regola cenni ambito ambiti varie vari principi
principio fino dal""".split())

GENERICI = re.compile(r"^(aspetti generali|premessa|nozione|definizione|casi particolari|altri casi|generalit[aà]|"
                      r"introduzione|ambito (soggettivo|oggettivo|di applicazione)|soggetti (interessati|obbligati)|"
                      r"adempimenti|sanzioni|termini|modalit[aà]|decorrenza|normativa|prassi|esempi?|"
                      r"casistica|novit[aà]|faq|riepilogo|schema)$", re.I)

TIPI = {"fisco": ("dottrina-fiscale", "news"), "lavoro": ("dottrina-lavoro", "news")}


def norm(s: str) -> str:
    # gli apostrofi tipografici vanno uniformati PRIMA di togliere i caratteri non ASCII ("L’assegno")
    s = (s or "").replace("’", "'").replace("‘", "'").replace("`", "'")
    s = unicodedata.normalize("NFD", s).encode("ascii", "ignore").decode().lower()
    s = re.sub(r"\b(l|d|dell|all|dall|nell|sull|un|quest|quell|c)'", " ", s)
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def termini(titolo: str) -> list[str]:
    """Parole significative del titolo di una voce come espressioni FTS. Le parole che finiscono per vocale
    cercano le forme del singolare e del plurale (assegno -> assegno OR assegni OR assegna OR assegne), così
    "assegno" non trova "assegnazione"; sigle e parole brevi cercano la parola intera (IVA, IMU, ANF)."""
    out = []
    for w in norm(titolo).split():
        if w in STOP or len(w) < 2 or w.isdigit() and len(w) < 4:
            continue
        w = w.replace("forfett", "forfet")
        if len(w) <= 4 or w[-1] not in "aeio":
            t = f'"{w}"'
        else:
            r = w[:-1]
            t = "(" + " OR ".join(f'"{r}{v}"' for v in ("", "a", "e", "i", "o") if len(r + v) > 2) + ")"
        if t not in out:
            out.append(t)
        if len(out) == 5:
            break
    return out


def nodi(albero, area):
    """Visita l'albero compatto [titolo, chiave, 0, figli?] restituendo (percorso, titolo, antenati)."""
    def w(arr, path, anc):
        for n in arr:
            p = (path + "/" if path else "") + str(n[1])
            yield p, str(n[0]), anc
            if len(n) > 3 and isinstance(n[3], list):
                yield from w(n[3], p, anc + [str(n[0])])
    yield from w(albero, "", [])


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", default=os.environ.get("BANCA_DATI_FISCALE") or str(Path.home() / "Documents" / "BancaDatiFiscale"))
    ap.add_argument("--out", default=None)
    ap.add_argument("--per-voce", type=int, default=8)
    ap.add_argument("--anni", type=int, default=5, help="si preferiscono gli articoli degli ultimi N anni")
    ap.add_argument("--soglia", type=float, default=0.35, help="somiglianza minima (vettori) tra voce e articolo")
    ap.add_argument("--prova", nargs="*", default=None, help="mostra i punteggi per queste voci (area:percorso)")
    a = ap.parse_args(argv)
    base = Path(a.dir)
    arch = (Path(a.out) if a.out else base / "pagina") / "archivio"
    src = base / "indice_pagina.json"
    if not src.exists():
        print(f"Manca {src}: copia lì l'indice della pagina (archivio/indice.json)")
        return
    alberi = json.loads(src.read_text(encoding="utf-8"))["alberi"]

    db = sqlite3.connect(f"file:{base / 'indice.sqlite'}?mode=ro", uri=True, timeout=60)
    mem = sqlite3.connect(":memory:")
    mem.execute("CREATE VIRTUAL TABLE a USING fts5(titolo, sintesi, cat, tipo UNINDEXED, data UNINDEXED,"
                " tokenize='unicode61 remove_diacritics 2')")
    righe = {}
    for did, tipo, titolo, oggetto, data, url, fonte, note in db.execute(
            "SELECT id,tipo,titolo,oggetto,data,url,fonte,note FROM documenti "
            "WHERE tipo IN ('dottrina-fiscale','dottrina-lavoro','news') AND url LIKE 'https://%'"):
        t = re.sub(r"^EC News - ", "", (titolo or "").strip())
        m = re.search(r"Categoria: ([^;]+)", note or "") or re.search(r"sezione ([^.]+)\.", note or "")
        cat = m.group(1).strip() if m else ""
        righe[did] = (t, (oggetto or "").strip(), data or "", url, fonte or "", tipo)
        mem.execute("INSERT INTO a(rowid,titolo,sintesi,cat,tipo,data) VALUES(?,?,?,?,?,?)",
                    (did, norm(t).replace("forfett", "forfet"), norm(oggetto).replace("forfett", "forfet"),
                     norm(cat), tipo, data or ""))
    soglia = f"{date.today().year - a.anni}-01-01"

    def cerca(q, tipi, recenti):
        filt = " AND data>=?" if recenti else ""
        par = [q, *tipi] + ([soglia] if recenti else [])
        sql = (f"SELECT rowid FROM a WHERE a MATCH ? AND tipo IN ({','.join('?' * len(tipi))}){filt} "
               f"ORDER BY bm25(a, 10.0, 3.0, 4.0), data DESC LIMIT ?")
        try:
            return [r[0] for r in mem.execute(sql, par + [a.per_voce * 3])]
        except sqlite3.OperationalError:
            return []

    # vettori degli articoli (un frammento per articolo, calcolati da "bdf.py vettori"): ricerca per significato
    import numpy as np
    sys.path.insert(0, str(Path(__file__).parent))
    import vettori as V
    cv = base / "vettori"
    ids_f = np.load(cv / "ids.npy")
    emb = np.load(cv / "emb.npy", mmap_mode="r")
    pos = {int(r): k for k, r in enumerate(ids_f)}
    frm = {}
    for rid, did in db.execute("SELECT f.rowid, f.doc_id FROM frammenti f JOIN documenti d ON d.id=f.doc_id "
                               "WHERE d.tipo IN ('dottrina-fiscale','dottrina-lavoro','news')"):
        if did in righe and did not in frm and rid in pos:
            frm[did] = pos[rid]
    doc_ids = list(righe)
    M = np.zeros((len(doc_ids), emb.shape[1]), dtype=np.float32)
    mancano = []
    for k, did in enumerate(doc_ids):
        if did in frm:
            M[k] = emb[frm[did]].astype(np.float32)
        else:
            mancano.append(k)
    if mancano:  # articoli senza vettore (scaricati dopo l'ultimo "bdf.py vettori"): calcolati ora
        testi = [righe[doc_ids[k]][0] + ". " + righe[doc_ids[k]][1] for k in mancano]
        for k, v in zip(mancano, V.modello().embed(testi)):
            M[k] = v
    M /= np.maximum(np.linalg.norm(M, axis=1, keepdims=True), 1e-9)
    tipo_v = np.array([righe[d][5] for d in doc_ids])
    recente_v = np.array([righe[d][2] >= soglia for d in doc_ids])
    riga_di = {d: k for k, d in enumerate(doc_ids)}

    _vett = {}

    def vett(t):
        """1 per gli articoli che contengono la parola (prefisso FTS), 0 per gli altri."""
        if t not in _vett:
            v = np.zeros(len(doc_ids), dtype=np.float32)
            try:
                for (r,) in mem.execute("SELECT rowid FROM a WHERE a MATCH ?", (t,)):
                    v[riga_di[r]] = 1
            except sqlite3.OperationalError:
                pass
            _vett[t] = v
        return _vett[t]

    _df = {}

    def df(t, tipi):
        k = (t, tipi)
        if k not in _df:
            try:
                _df[k] = mem.execute(f"SELECT count(*) FROM a WHERE a MATCH ? AND tipo IN ({','.join('?' * len(tipi))})",
                                     [t, *tipi]).fetchone()[0]
            except sqlite3.OperationalError:
                _df[k] = 10 ** 9
        return _df[k] or 10 ** 9   # parola mai presente: in fondo

    usati, voci, vuote = {}, {}, 0
    for area, albero in alberi.items():
        tipi = TIPI.get(area, ("dottrina-fiscale", "news"))
        maschera = np.isin(tipo_v, tipi)
        elenco_voci = list(nodi(albero, area))
        # testo di ogni voce per la ricerca per significato: la voce, la cartella che la contiene e quella principale
        def descr(titolo, anc):
            parti = [titolo] + [x for x in reversed(anc) if not GENERICI.match(norm(x))][:2]
            if anc and anc[0] not in parti:
                parti.append(anc[0])
            return " - ".join(parti)
        Q = np.array(list(V.modello().embed([descr(t, an) for _, t, an in elenco_voci])), dtype=np.float32)
        Q /= np.maximum(np.linalg.norm(Q, axis=1, keepdims=True), 1e-9)
        for (path, titolo, anc), qv in zip(elenco_voci, Q):
            # parole: le voci generiche ("Aspetti generali", "Sanzioni"...) prendono senso dalla cartella che le contiene
            proprie = termini(titolo)
            utili = [x for x in reversed(anc) if termini(x) and not GENERICI.match(norm(x))]
            if GENERICI.match(norm(titolo)) or not proprie:
                prec = termini(utili[0]) if utili else []
                proprie = (proprie + prec) if proprie else prec
                utili = utili[1:]
            if not proprie:
                vuote += 1
                continue
            # contesto: la cartella superiore che distingue la voce (es. "IVS") e la cartella principale
            radice = [r for r in (termini(anc[0])[:2] if anc else []) if r not in proprie]
            sopra = [t for t in (termini(utili[0])[:2] if utili and utili[0] != (anc[0] if anc else None) else [])
                     if t not in proprie and t not in radice]
            # quante parole della voce ha ogni articolo (vettore su tutti gli articoli)
            conta = np.zeros(len(doc_ids), dtype=np.float32)
            for t in proprie:
                conta += vett(t)
            frac = conta / len(proprie)
            ok = maschera & (frac >= (0.5 if len(proprie) > 1 else 1))
            # l'articolo deve parlare anche della materia: della cartella superiore che distingue la voce
            # (es. IVS) o, se manca, della cartella principale
            sim = M @ qv
            ctxv = np.ones(len(doc_ids), dtype=bool)
            if sopra or radice:
                ctxv = np.zeros(len(doc_ids), dtype=bool)
                for t in (sopra[:1] or radice[:1]):
                    ctxv |= vett(t).astype(bool)
                ok &= ctxv
            # articoli molto vicini per significato anche con altre parole (es. "Cigs" per "Intervento straordinario")
            ok |= maschera & ctxv & (sim >= a.soglia + 0.25)
            sim = M @ qv
            punteggio = sim + 0.25 * frac + 0.03 * recente_v
            ok &= sim >= np.where(frac == 1, a.soglia - 0.1, np.where(frac >= 0.5, a.soglia, a.soglia + 0.25))
            sel = np.nonzero(ok)[0]
            sel = sel[np.argsort(-punteggio[sel])][:a.per_voce]
            punti = [(float(punteggio[k]), doc_ids[k], float(sim[k]), float(frac[k])) for k in sel]
            if a.prova is not None and f"{area}:{path}" in a.prova:
                print("##", area, path, "|", proprie, "| contesto", radice[:1] + sopra)
                for p_, d_, s_, f_ in punti[:10]:
                    print(f"   {p_:.3f} sim {s_:.3f} parole {f_:.2f} {righe[d_][2]} {righe[d_][0][:90]}")
            ids = sorted([d_ for _, d_, _, _ in punti[:a.per_voce]], key=lambda i: righe[i][2], reverse=True)
            if not ids:
                vuote += 1
                continue
            voci[f"{area}:{path}"] = [usati.setdefault(i, len(usati)) for i in ids]

    elenco = [None] * len(usati)
    for did, k in usati.items():
        t, s, d, u, f, tipo = righe[did]
        if len(s) > 240:
            s = s[:237].rsplit(" ", 1)[0] + "…"
        elenco[k] = [t, f, d, u, s, "d" if tipo.startswith("dottrina") else "n"]
    dati = json.dumps({"aggiornato": datetime.now().strftime("%d/%m/%Y"), "articoli": elenco, "voci": voci},
                      ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    arch.mkdir(parents=True, exist_ok=True)
    dest = arch / "articoli_indice.json.gz.txt"
    dest.write_bytes(base64.b64encode(gzip.compress(dati, compresslevel=9, mtime=0)))
    tot = sum(1 for al in alberi.values() for _ in nodi(al, ""))
    print(f"Articoli per l'indice: {len(voci)} voci su {tot} con articoli ({vuote} senza), "
          f"{len(elenco)} articoli distinti, {dest.stat().st_size / 1e6:.1f} MB in {dest}")


if __name__ == "__main__":
    main()
