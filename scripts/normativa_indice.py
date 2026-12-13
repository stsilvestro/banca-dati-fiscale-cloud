"""Normativa di riferimento per ogni voce dell'Indice della pagina "Banca dati fiscale di studio".

Per ogni voce dell'albero (indice_pagina.json) cerca tra gli articoli delle norme della banca dati (Normattiva)
quelli che ne trattano: parole della voce nel testo dell'articolo e vicinanza di significato (vettori calcolati
in locale da "bdf.py vettori"), con una preferenza per le norme fondamentali (TUIR, IVA, accertamento...).
Scrive archivio/normativa_indice.json.gz.txt: per ogni voce gli articoli (atto, articolo, link Normattiva
all'articolo) e, dalle date di vigenza di Normattiva (vigenza_articoli.json), se l'articolo cessa di essere in
vigore e da quando.

Uso: python normativa_indice.py [--dir CARTELLA] [--out CARTELLA_PAGINA] [--per-voce 6] [--prova area:percorso ...]
"""
import argparse
import base64
import gzip
import json
import os
import re
import sqlite3
import sys
from datetime import date, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from articoli_indice import GENERICI, nodi, norm, termini  # noqa: E402

BASE = set(range(1, 16))  # norme fondamentali scaricate con "leggi-base" (TUIR, IVA, 600, 602, registro, statuto...)
SIGLE = [("DECRETO DEL PRESIDENTE DELLA REPUBBLICA", "D.P.R."), ("DECRETO DEL PRESIDENTE DEL CONSIGLIO DEI MINISTRI", "D.P.C.M."),
         ("DECRETO LEGISLATIVO", "D.Lgs."), ("DECRETO-LEGGE", "D.L."), ("DECRETO LEGGE", "D.L."), ("REGIO DECRETO", "R.D."),
         ("LEGGE COSTITUZIONALE", "L. cost."), ("LEGGE", "L."), ("DECRETO", "D.M.")]


def nome_atto(did, titolo):
    """'TUIR - DPR 917/1986' -> 'TUIR (D.P.R. 917/1986)'; 'DECRETO LEGISLATIVO 18 dicembre 2025, n. 192' -> 'D.Lgs. 192/2025'."""
    t = (titolo or "").strip()
    if did in BASE and " - " in t:
        a, b = t.split(" - ", 1)
        return f"{a} ({b.replace('DPR ', 'D.P.R. ')})"
    m = re.match(r"([A-Z' -]+?)\s+\d{1,2}\s+\w+\s+(\d{4}),\s*n\.\s*(\w+)", t)
    if m:
        tipo = m.group(1).strip()
        sig = next((v for k, v in SIGLE if tipo.startswith(k)), tipo.title())
        return f"{sig} {m.group(3)}/{m.group(2)}"
    return t[:80]


def num_art(pos):
    """'Art. 10-bis. [parte 2/4]' -> '10-bis'."""
    m = re.match(r"Art\.\s*([\w-]+)", pos or "")
    return m.group(1).lstrip("0") or "0" if m else ""


PRASSI = ("circolare", "risoluzione", "risposta-interpello", "principio-di-diritto", "consulenza-giuridica",
          "provvedimento", "scheda-ade", "modello-istruzioni", "inps-circolare", "inps-messaggio", "inps-notaoperativa",
          "inail-circolare", "mef-circolare", "mef-risoluzione", "mef-linee-guida", "mef-documento", "mef-faq",
          "lavoro-circolare", "lavoro-interpello", "lavoro-nota", "lavoro-circolare-congiunta", "adm-circolare",
          "ader-documento")
TIPI_ATTO = [(r"d\.?\s?p\.?\s?r\.?|decreto del presidente della repubblica", "DPR"),
             (r"d\.?\s?lgs\.?|decreto legislativo|d\.?\s?leg\.?vo", "DLGS"),
             (r"d\.?\s?l\.?|decreto[- ]legge", "DL"), (r"legge|l\.", "L")]
_SUFF = r"(?:[- ]?(?:bis|ter|quater|quinquies|sexies|septies|octies|novies|nonies|decies|undecies|duodecies|terdecies))?"
RE_ART = re.compile(r"\bart(?:icol[oi]|t?\.)\s*(\d{1,4}" + _SUFF + r")\b", re.I)
RE_ATTO = re.compile(
    r"(?P<tuir>\bT\.?\s?U\.?\s?I\.?\s?R\b|testo unico delle imposte sui redditi)|(?P<iva>decreto iva\b)|"
    r"(?P<statuto>statuto dei diritti del contribuente)|"
    r"(?P<k>d\.?\s?p\.?\s?r\.?|decreto del presidente della repubblica|d\.?\s?lgs\.?|decreto legislativo|"
    r"d\.?\s?l\.?|decreto[- ]legge|legge|\bl\.)\s*(?:del\s*)?(?:\d{1,2}[°º]?\s+[a-z]+\s+(?P<y1>\d{4}),?\s*)?"
    r"n\.?\s*(?P<n>\d{1,4})(?:\s*(?:/|del(?:l['’])?\s*(?:\d{1,2}[°º]?\s+[a-z]+\s+)?)\s*(?P<y2>\d{4}))?", re.I)
MESI = "gennaio febbraio marzo aprile maggio giugno luglio agosto settembre ottobre novembre dicembre".split()


def tipo_atto(k):
    for rx, v in TIPI_ATTO:
        if re.fullmatch(rx, k.strip(), re.I):
            return v
    return ""


def chiavi_atto(titolo, url):
    """Chiavi (tipo, numero, anno) di una norma, dal titolo o dall'URN di Normattiva."""
    out = []
    m = re.search(r"urn:nir:stato:([\w.]+):(\d{4})-\d\d-\d\d;(\d+)", url or "")
    if m:
        t = {"legge": "L", "decreto.legislativo": "DLGS", "decreto.legge": "DL",
             "decreto.del.presidente.della.repubblica": "DPR"}.get(m.group(1), "")
        if t:
            out.append((t, m.group(3), m.group(2)))
    return out


def citazioni(testo, atti, articoli):
    """Articoli di norma citati in un testo di prassi: [(id norma, numero articolo)], solo se l'articolo è in banca dati."""
    out = []
    arts = list(RE_ART.finditer(testo))
    for i, m in enumerate(arts):
        fine = arts[i + 1].start() if i + 1 < len(arts) else len(testo)
        seg = testo[m.end():min(fine, m.end() + 160)]
        x = RE_ATTO.search(seg)
        if not x or x.start() > 120:
            continue
        if x.group("tuir"):
            k = ("DPR", "917", "1986")
        elif x.group("iva"):
            k = ("DPR", "633", "1972")
        elif x.group("statuto"):
            k = ("L", "212", "2000")
        else:
            k = (tipo_atto(x.group("k")), x.group("n"), x.group("y1") or x.group("y2") or "")
        did = atti.get(k)
        if did is None:
            continue
        n = re.sub(r"[ ]", "-", m.group(1).lower()).replace("--", "-")
        n = re.sub(r"^(\d+)(?=[a-z])", r"\1-", n)
        if (did, n) in articoli:
            # "commi da 54 a 89" diventa "54-89"; il comma si trova anche prima dell'articolo ("comma 57 dell'articolo 1")
            num = r"\d{1,4}(?:-?(?:bis|ter|quater|quinquies|sexies|septies|octies))?"
            rc = re.compile(rf"\bcomm[ai]\s*(?:da\s+)?({num})(?:\s*(?:a|-)\s*({num})\b)?", re.I)
            c = rc.search(seg[:x.start()])
            if not c:
                prima = testo[max(0, m.start() - 45):m.start()]
                if re.search(r"\bdel(?:l'|l’)?\s*$", prima, re.I):
                    c = ([None] + list(rc.finditer(prima)))[-1]
            cm = ""
            if c:
                cm = c.group(1).lower() + (f"-{c.group(2).lower()}" if c.group(2) else "")
            out.append((did, n, cm))
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", default=os.environ.get("BANCA_DATI_FISCALE") or str(Path.home() / "Documents" / "BancaDatiFiscale"))
    ap.add_argument("--out", default=None)
    ap.add_argument("--per-voce", type=int, default=6)
    ap.add_argument("--soglia", type=float, default=0.42, help="punteggio minimo di un articolo")
    ap.add_argument("--prova", nargs="*", default=None)
    a = ap.parse_args(argv)
    import numpy as np
    import vettori as VT
    base = Path(a.dir)
    arch = (Path(a.out) if a.out else base / "pagina") / "archivio"
    alberi = json.loads((base / "indice_pagina.json").read_text(encoding="utf-8"))["alberi"]
    db = sqlite3.connect(f"file:{base / 'indice.sqlite'}?mode=ro", uri=True, timeout=60)

    # articoli delle norme presenti nella banca dati: (atto, numero articolo)
    doc = {did: (t, u or "", n or "") for did, t, u, n in db.execute(
        "SELECT id,titolo,url,note FROM documenti WHERE tipo='norma'")}
    articoli, nfr, fa = set(), {}, {}
    for did, pos in db.execute("SELECT doc_id,posizione FROM frammenti WHERE doc_id IN "
                               "(SELECT id FROM documenti WHERE tipo='norma')"):
        n = num_art(pos)
        if n:
            articoli.add((did, n.lower()))
            fa[(did, n.lower())] = fa.get((did, n.lower()), 0) + 1
        nfr[did] = nfr.get(did, 0) + 1
    # atti per (tipo, numero, anno): le norme fondamentali prima, poi la copia con più testo
    atti = {}
    for did, (t, u, _) in sorted(doc.items(), key=lambda x: (x[0] not in BASE, -nfr.get(x[0], 0))):
        for k in chiavi_atto(t, u):
            atti.setdefault(k, did)
    print(f"{len(articoli)} articoli di {len(doc)} norme")

    # prassi (Agenzia, INPS, INAIL, MEF, Ministero del lavoro, istruzioni dei modelli): vettori e norme citate
    ids_v = np.load(base / "vettori" / "ids.npy")
    emb = np.load(base / "vettori" / "emb.npy", mmap_mode="r")
    pos_v = {int(r): k for k, r in enumerate(ids_v)}
    q = ",".join("?" * len(PRASSI))
    fr, righe_v, cit = [], [], []
    for rid, did, testo in db.execute(f"SELECT f.rowid,f.doc_id,f.testo FROM frammenti f JOIN documenti d ON d.id=f.doc_id "
                                      f"WHERE d.tipo IN ({q})", PRASSI):
        if rid not in pos_v:
            continue
        # articoli lunghi (leggi di bilancio, decreti omnibus): conta anche il comma; negli altri solo l'articolo
        # l'art. 11 dello Statuto è la base procedurale di ogni interpello: non dice nulla sul tema
        # e degli articoli lunghissimi senza comma (art. 1 delle leggi di bilancio) non si sa a quale parte si riferiscano
        c = [(d, n, cm if fa.get((d, n), 0) > 8 else "") for d, n, cm in citazioni(testo or "", atti, articoli)
             if (d, n) != (atti.get(("L", "212", "2000")), "11") and not (fa.get((d, n), 0) > 8 and not cm)]
        fr.append((rid, did))
        righe_v.append(pos_v[rid])
        cit.append(c)
    righe_v = np.array(righe_v)
    ordine = np.argsort(righe_v)  # lettura sequenziale del file dei vettori
    P = np.empty((len(fr), emb.shape[1]), dtype=np.float32)
    for k0 in range(0, len(ordine), 50000):
        blocco = ordine[k0:k0 + 50000]
        P[blocco] = emb[righe_v[blocco]].astype(np.float32)
    P /= np.maximum(np.linalg.norm(P, axis=1, keepdims=True), 1e-9)
    riga_fr = {rid: k for k, (rid, _) in enumerate(fr)}
    con_cit = np.array([bool(c) for c in cit])
    print(f"{len(fr)} frammenti di prassi, {int(con_cit.sum())} con norme citate")

    _vett = {}

    def vett(t):
        """1 per i frammenti di prassi che contengono la parola, 0 per gli altri."""
        if t not in _vett:
            v = np.zeros(len(fr), dtype=np.float32)
            try:
                for (r,) in db.execute("SELECT rowid FROM frammenti WHERE frammenti MATCH ?", (t,)):
                    k = riga_fr.get(r)
                    if k is not None:
                        v[k] = 1
            except sqlite3.OperationalError:
                pass
            _vett[t] = v
        return _vett[t]

    # date di vigenza per articolo (Normattiva): articoli che cessano di essere in vigore
    vig = {}
    vf = base / "vigenza_articoli.json"
    if vf.exists():
        for urn, at in json.loads(vf.read_text(encoding="utf-8")).get("atti", {}).items():
            vig[urn] = at.get("art", {})
    oggi = date.today().isoformat()

    def descr(titolo, anc):
        parti = [titolo] + [x for x in reversed(anc) if not GENERICI.match(norm(x))][:2]
        if anc and anc[0] not in parti:
            parti.append(anc[0])
        return " - ".join(parti)

    usati, voci, vuote = {}, {}, 0
    for area, albero in alberi.items():
        elenco = list(nodi(albero, area))
        if a.prova is not None and a.prova:  # prova veloce: solo le voci indicate
            elenco = [x for x in elenco if f"{area}:{x[0]}" in a.prova]
            if not elenco:
                continue
        Q = np.array(list(VT.modello().embed([descr(t, an) for _, t, an in elenco])), dtype=np.float32)
        Q /= np.maximum(np.linalg.norm(Q, axis=1, keepdims=True), 1e-9)
        for (path, titolo, anc), qv in zip(elenco, Q):
            proprie = termini(titolo)
            utili = [x for x in reversed(anc) if termini(x) and not GENERICI.match(norm(x))]
            if GENERICI.match(norm(titolo)) or not proprie:
                prec = termini(utili[0]) if utili else []
                proprie = (proprie + prec) if proprie else prec
            radice = [r for r in (termini(anc[0])[:1] if anc else []) if r not in proprie]
            sim = P @ qv
            frac = (sum(vett(t) for t in proprie) / len(proprie)) if proprie else np.zeros(len(fr), dtype=np.float32)
            ok = con_cit & (frac >= (0.5 if len(proprie) > 1 else 1))
            for t in radice:
                ok &= vett(t).astype(bool) | (frac == 1)
            punti = sim + 0.15 * frac
            cand = np.nonzero(ok)[0]
            cand = cand[np.argsort(-punti[cand])][:60]
            # le norme più citate dai documenti di prassi più vicini alla voce
            voti, docs_v = {}, {}
            for k in cand:
                peso = max(float(punti[k]), 0.05)
                for c in set(cit[k]):
                    voti[c] = voti.get(c, 0) + peso
                    docs_v.setdefault(c, set()).add(fr[k][1])
            # contano le norme citate in almeno due documenti diversi (o in uno solo se la voce ne ha pochi)
            min_doc = 2 if len({fr[k][1] for k in cand}) >= 4 else 1
            ordinate = sorted((c for c in voti if len(docs_v[c]) >= min_doc), key=lambda c: -voti[c])
            scelti, per_atto = {}, {}
            for c in ordinate:
                if per_atto.get(c[0], 0) >= 3:
                    continue
                scelti[c] = voti[c]
                per_atto[c[0]] = per_atto.get(c[0], 0) + 1
                if len(scelti) >= a.per_voce:
                    break
            if a.prova is not None and f"{area}:{path}" in a.prova:
                print("##", area, path, "|", descr(titolo, anc))
                for (did, n, cm), p in scelti.items():
                    print(f"   {p:.2f} ({len(docs_v[(did, n, cm)])} doc) {nome_atto(did, doc[did][0])} art. {n}"
                          f"{', c. ' + cm if cm else ''}")
            if not scelti:
                vuote += 1
                continue
            voci[f"{area}:{path}"] = [usati.setdefault(c, len(usati)) for c in scelti]

    rif = [None] * len(usati)
    for (did, n, cm), k in usati.items():
        t, u, nota = doc[did]
        urn = u.split("?", 1)[-1] if "urn:nir:" in u else ""
        link = f"{u}~art{n.replace('-', '')}" if urn else u
        # fine vigore dalle date di Normattiva; articolo abrogato o soppresso dal testo dell'articolo
        fine, abr = "", ""
        v = vig.get(urn, {}).get(n)
        if v and len(v) > 1 and v[1] and v[1][:4] != "9999":
            fine = v[1]
        r = db.execute("SELECT testo FROM frammenti WHERE doc_id=? AND (posizione=? OR posizione LIKE ?) LIMIT 1",
                       (did, f"Art. {n}.", f"Art. {n}. [parte 1/%")).fetchone()
        if r:
            m = re.search(r"\(\(\s*ARTICOLO (?:ABROGATO|SOPPRESSO)\s+(?:DA(?:L|LLA|LL'|GLI|I)?\s+)?([^)]{3,120}?)\s*\)\)",
                          r[0][:600], re.I)
            if m:
                abr = re.sub(r"\s+", " ", m.group(1)).strip().rstrip(".,")
        rif[k] = [nome_atto(did, t), n, cm, link if link.startswith("https://") else "", fine, abr]
    dati = json.dumps({"aggiornato": datetime.now().strftime("%d/%m/%Y"), "oggi": oggi, "rif": rif, "voci": voci},
                      ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    arch.mkdir(parents=True, exist_ok=True)
    dest = arch / "normativa_indice.json.gz.txt"
    dest.write_bytes(base64.b64encode(gzip.compress(dati, compresslevel=9, mtime=0)))
    tot = sum(1 for al in alberi.values() for _ in nodi(al, ""))
    print(f"Normativa per l'indice: {len(voci)} voci su {tot} ({vuote} senza), {len(rif)} articoli distinti, "
          f"{dest.stat().st_size / 1e6:.1f} MB in {dest}")


if __name__ == "__main__":
    main()
