#!/usr/bin/env python3
"""Esporta la banca dati (indice.sqlite) in file di testo da caricare su Google Drive,
per consultare l'archivio dalla chat di claude.ai con il connettore Google Drive.

Struttura (cartella "Banca dati fiscale"):
  Norme/<collezione>/<decennio>/...          un file per atto; atti lunghi divisi per gruppi di articoli
  Prassi Agenzia Entrate/<tipo>/<anno>/...   circolari, risoluzioni, risposte, principi, consulenze, provvedimenti
  INPS/<tipo>/<anno>/...   MEF Dipartimento Finanze/<tipo>/...   Gazzetta Ufficiale/<anno>/...
  Schede operative/<fonte>/...   ATECO 2025/...   Delibere comunali/<regione>/...
  _Indici/   LEGGIMI, schede per argomento e per materia, tabelle degli estremi, norme abrogate

Ogni file inizia con una scheda: estremi, data, link ufficiale, vigenza, materie, argomenti e
parole chiave (varianti degli estremi), così la ricerca di Drive trova l'atto anche scritto in modo diverso.

Aggiornamento incrementale: il manifesto (drive_manifest.json, fuori dalla cartella da caricare)
ricorda l'impronta di ogni file; si riscrivono solo i file cambiati e si cancellano quelli spariti.

Uso:  python esporta_drive.py [--dir CARTELLA_BANCA_DATI] [--out CARTELLA] [--campione N] [--senza-significato]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sqlite3
import sys
from collections import defaultdict
from datetime import date
from pathlib import Path

QUI = Path(__file__).resolve().parent
sys.path.insert(0, str(QUI))
import esporta_pagina as ep  # noqa: E402

RADICE = "Banca dati fiscale"
LIMITE = 35_000          # caratteri massimi per file (oltre si divide in parti)
MAX_VOCI_INDICE = 400    # atti elencati per scheda di argomento

MATERIE_NOME = {m[0]: m[1] for m in ep.MATERIE}
MATERIE_PADRE = {m[0]: (m[3] if len(m) > 3 else None) for m in ep.MATERIE}
INDICE_NOME = {i: n for i, n, _ in ep.INDICE}

PLURALE = {"circolare": "Circolari", "risoluzione": "Risoluzioni", "risposta-interpello": "Risposte a interpello",
           "principio-di-diritto": "Principi di diritto", "consulenza-giuridica": "Consulenze giuridiche",
           "provvedimento": "Provvedimenti", "inps-circolare": "Circolari", "inps-messaggio": "Messaggi",
           "inps-delibera": "Delibere", "inps-notaoperativa": "Note operative"}
FONTE_NOME = {"normattiva": "Normattiva (testo vigente)", "gu": "Gazzetta Ufficiale", "ministeri": "Sito del ministero",
              "inps": "INPS", "mef-delibere": "MEF - Dipartimento delle Finanze (elenchi delle delibere)",
              "mef": "MEF - Dipartimento delle Finanze", "sari": "SARI - Registro Imprese (CCIAA Napoli)",
              "ade-schede": "Agenzia delle Entrate - schede informative", "cndcec": "CNDCEC",
              "suap": "Impresainungiorno (SUAP)", "ader": "Agenzia Entrate-Riscossione", "ateco": "ISTAT/InfoCamere - ATECO 2025",
              "ade": "Agenzia delle Entrate", "anac": "ANAC (CC BY 4.0)", "inail": "INAIL",
              "lavoro": "Ministero del Lavoro e delle Politiche Sociali", "adm": "Agenzia delle Dogane e dei Monopoli",
              "ade-modelli": "Agenzia delle Entrate - modelli e istruzioni",
              "ecnews": "EC News - Euroconference (dottrina: titolo, sintesi e link)",
              "cortecost": "Corte costituzionale (open data, CC BY-SA 3.0)"}
STATO_VIG = {"abrogato": "ABROGATO", "parzialmente-abrogato": "parzialmente abrogato",
             "abrogazione-parziale-programmata": "abrogazione parziale programmata", "confluito": "confluito in altro atto",
             "non-su-normattiva": "non verificabile su Normattiva", "possibile-abrogazione": "possibile abrogazione (da verificare)"}
SIGLA_ESTESA = {"D.Lgs.": ["DLgs", "D.Lgs", "decreto legislativo"], "D.P.R.": ["DPR", "D.P.R", "decreto del Presidente della Repubblica"],
                "D.L.": ["DL", "D.L", "decreto-legge", "decreto legge"], "L.": ["legge", "L"], "D.P.C.M.": ["DPCM"],
                "R.D.": ["RD", "regio decreto"], "L. cost.": ["legge costituzionale"]}


def it(d: str) -> str:
    m = re.match(r"(\d{4})-(\d{2})-(\d{2})", d or "")
    return f"{m[3]}/{m[2]}/{m[1]}" if m else (d or "")


def pulisci_nome(s: str, n: int = 110) -> str:
    s = re.sub(r'[\\/:*?"<>|\x00-\x1f]', "-", s or "")
    s = re.sub(r"\s+", " ", s).strip(" .-")
    if len(s) > n:
        s = s[:n].rsplit(" ", 1)[0].rstrip(" ,.;-")
    return s or "senza titolo"


def testo_pulito(t: str) -> str:
    t = re.sub(r"[ \t]+", " ", t or "")
    t = re.sub(r"\n{3,}", "\n\n", t)
    return t.strip()


def base_pos(p: str) -> str:
    return re.sub(r"\s*\[parte \d+/\d+\]$", "", str(p or "")).strip()


def num_articolo(p: str) -> str:
    m = re.match(r"Art\.\s*([\w-]+)", p or "")
    return m.group(1) if m else ""


# ------------------------------------------------------------- descrizione dell'atto
def descrivi(did, tipo, titolo, oggetto, data, url, fonte, note, vig):
    """Restituisce dict con: cartella, nome, estremi, titolo, link, chiavi (varianti), fonte, cat."""
    titolo, oggetto = (titolo or "").strip(), (oggetto or "").strip()
    anno = (data or "")[:4]
    d = {"link": url if (url or "").startswith("http") else "", "chiavi": []}
    if tipo == "norma":
        sigla = ep.tipo_norma(titolo)
        m = re.search(r"n\.\s*(\d+)", titolo)
        num = m.group(1) if m else ""
        breve = ""
        if (fonte or "") == "Normattiva":          # norme fondamentali: titolo breve tipo "TUIR - DPR 917/1986"
            breve, estremi = titolo, oggetto or titolo
            sigla = ep.tipo_norma(oggetto or titolo)
            m = re.search(r"n\.\s*(\d+)", oggetto or "")
            num = m.group(1) if m else num
            coll = "00 Norme fondamentali"
        else:
            estremi = titolo
            coll = re.sub(r"^Normattiva - ", "", fonte or "Altre") or "Altre"
        rubrica = re.sub(r"\s*\(\w{8,9}\)\s*$", "", oggetto if not breve else "").strip().rstrip(".")
        dec = f"{anno[:3]}0-{anno[:3]}9" if anno else "senza data"
        alt = not ep.classifica("norma", titolo, oggetto) and not ep.argomenti(titolo, oggetto) \
            and not ep.FISCALE_NORMA.search(ep.senza_accenti(f"{titolo} {oggetto}"))
        cart = ["Norme", coll] + (["Atti non fiscali"] if alt else []) + ([] if breve else [dec])
        corto = f"{sigla} {num}-{anno}" if num else f"{sigla} {it(data)}"
        nome = f"{breve.replace('/', '-')}" if breve else f"{corto} - {rubrica}"
        d.update(cartella=cart, nome=nome, estremi=estremi, titolo=rubrica or breve, fonte="normattiva", cat="Norma")
        if num and anno:
            d["chiavi"] += [f"{sigla} {num}/{anno}", f"{sigla} n. {num} del {anno}"] + \
                [f"{v} {num}/{anno}" for v in SIGLA_ESTESA.get(sigla, [])]
        if breve:
            d["chiavi"].append(breve.split(" - ")[0])
    elif tipo.startswith("gu-") or tipo == "min-decreto":
        testa = re.sub(r" - .*$", "", titolo)
        sigla = ep.tipo_norma(testa) if tipo == "gu-norma" else ep.TIPO_LABEL.get(tipo, "Atto (GU)")
        m = re.search(r"n\.\s*(\d+)", testa)
        num = m.group(1) if m else ""
        cart = ["Gazzetta Ufficiale", anno or "senza data"] if tipo != "min-decreto" else ["Decreti ministeriali", anno or "senza data"]
        nome = f"{data or ''} {pulisci_nome(testa, 60)} - {oggetto}"
        d.update(cartella=cart, nome=nome, estremi=titolo, titolo=oggetto, fonte="gu" if tipo != "min-decreto" else "ministeri",
                 cat=ep.TIPO_LABEL.get(tipo, "Atto"))
        if note:
            d["pubblicazione"] = note
        if num and anno and tipo == "gu-norma":
            sigla_n = ep.tipo_norma(testa)
            d["chiavi"] += [f"{sigla_n} {num}/{anno}"] + [f"{v} {num}/{anno}" for v in SIGLA_ESTESA.get(sigla_n, [])]
    else:
        lab, num = ep.estremi_prassi(tipo, titolo)
        fid = ep.fonte_id(tipo, fonte or "")
        cat = lab
        if tipo == "delibere-comunali":
            m = re.search(r"Comune di (.+?) \((\w+)\)", titolo)
            comune, pr = (m.group(1), m.group(2)) if m else (titolo, "")
            regione = oggetto.split(" - ")[0].strip() or "Altro"
            cart, nome = ["Delibere comunali", regione], f"{comune} ({pr}) - delibere tributi locali"
            d["link"] = note or ""
            d["chiavi"] += [f"Comune di {comune}", f"{comune} IMU", f"{comune} TARI", f"{comune} addizionale IRPEF"]
            estremi, tit = titolo, oggetto
        elif tipo in ep.SCHEDE_OP:
            cart = ["Schede operative", ep.TIPO_LABEL.get(tipo, tipo)]
            nome, estremi, tit = titolo, titolo, oggetto
            if tipo == "sari-scheda" and num:
                d["chiavi"].append(f"scheda SARI {num}")
        elif tipo == "ateco":
            cart, nome, estremi, tit = ["ATECO 2025"], titolo.replace("ATECO 2025 - ", ""), titolo, oggetto
            if num:
                d["chiavi"] += [f"codice ATECO {num}", f"ATECO {num}"]
        elif tipo.startswith("inps"):
            cart = ["INPS", PLURALE.get(tipo, lab), anno or "senza data"]
            nome, estremi, tit = f"{titolo.replace('INPS ', '')} - {oggetto}", titolo, oggetto
            if num and anno:
                d["chiavi"] += [f"{lab.replace(' INPS', '')} INPS {num}/{anno}", f"{lab} n. {num} del {anno}"]
        elif tipo.startswith(("anac-", "inail-", "lavoro-", "adm-")):
            ente = {"anac": "ANAC", "inail": "INAIL", "lavoro": "Ministero del Lavoro",
                    "adm": "Agenzia Dogane e Monopoli"}[tipo.split("-")[0]]
            cart = [ente, lab, anno or "senza data"]
            breve = re.sub(r"^(ANAC|INAIL|Ministero del Lavoro|ADM(?: \w+)?) - ", "", titolo)
            nome, estremi, tit = (f"{breve} - {oggetto}" if oggetto else breve), titolo, oggetto or titolo
            if num and anno:
                d["chiavi"] += [f"{lab} {num}/{anno}", f"{lab} n. {num} del {anno}"]
        elif tipo.startswith("dottrina-"):
            area = "Lavoro" if tipo == "dottrina-lavoro" else "Fiscale"
            cart = ["Dottrina EC News", area, anno or "senza data"]
            nome, estremi, tit = titolo, titolo, oggetto
            cat = "Dottrina"
        elif tipo.startswith("corte-cost"):
            cart = ["Giurisprudenza", "Corte costituzionale", anno or "senza data"]
            nome, estremi, tit = f"{titolo} - {oggetto}", titolo, oggetto
            cat = "Giurisprudenza"
            m = re.search(r"n\. (\d+)/(\d{4})", titolo)
            if m:
                d["chiavi"] += [f"Corte cost. {m[1]}/{m[2]}", f"sentenza {m[1]}/{m[2]}", f"C. cost. n. {m[1]} del {m[2]}"]
        elif tipo == "modello-istruzioni":
            cart = ["Istruzioni modelli dichiarativi", anno or "senza data"]
            nome, estremi, tit = titolo, titolo, oggetto
        elif tipo.startswith("mef"):
            cart = ["MEF Dipartimento Finanze", lab, anno or "senza data"]
            nome, estremi, tit = f"{titolo} - {oggetto}", titolo, re.sub(r"^\d{2}\.\d{2}\.\d{4}\s*", "", oggetto)
            if num and anno:
                d["chiavi"] += [f"{lab} {num}/{anno}", f"{lab.split()[0]} {num.split('/')[0]}/{anno}/DF"]
        else:  # prassi AdE
            cart = ["Prassi Agenzia Entrate", PLURALE.get(tipo, lab), anno or "senza data"]
            nome, estremi, tit = f"{titolo} - {oggetto}", titolo, oggetto
            if num and anno:
                n0 = num.split("/")[0]
                d["chiavi"] += [f"{lab} {num}/{anno}" if "/" not in num else f"{lab} {num} {anno}",
                                f"{lab} {n0}/{anno}", f"{lab} n. {n0} del {anno}"]
                if tipo == "risposta-interpello":
                    d["chiavi"] += [f"interpello {n0}/{anno}", f"risposta {n0}/{anno}"]
                if tipo == "circolare":
                    d["chiavi"] += [f"circ. {n0}/E/{anno}", f"circ. {n0}/{anno}"]
                if tipo == "risoluzione":
                    d["chiavi"] += [f"ris. {n0}/E/{anno}", f"ris. {n0}/{anno}"]
        d.update(cartella=cart, nome=nome, estremi=estremi, titolo=tit, fonte=fid, cat=cat)
    if vig and vig[0] == "abrogato":
        d["nome"] = d["nome"] + " [ABROGATO]"
    d["nome"] = pulisci_nome(d["nome"])
    return d


def intestazione(did, d, data, materie, idx, vig, note, parte, parti, etichetta):
    r = ["=== SCHEDA DELL'ATTO ===",
         f"Estremi: {d['estremi']}"]
    if d.get("titolo") and d["titolo"] != d["estremi"]:
        r.append(f"Oggetto: {d['titolo']}")
    r.append(f"Tipo: {d['cat']}   |   Fonte: {FONTE_NOME.get(d['fonte'], d['fonte'])}")
    if data and d["cat"] not in ("Delibere comunali", "ATECO 2025"):
        r.append(f"Data: {it(data)}")
    if d.get("pubblicazione"):
        r.append(f"Pubblicazione: {d['pubblicazione']}")
    if d.get("link"):
        r.append(f"Link ufficiale: {d['link']}")
    if vig:
        st, da, dett, conv, quando = vig
        if st != "vigente":
            v = f"Vigenza: {STATO_VIG.get(st, st)}"
            if da:
                v += f" - da: {re.sub(chr(10), ' ', da)}"
            if dett:
                v += f" ({dett})"
            # niente data del controllo nel file: cambierebbe ogni volta e costringerebbe a ricaricare tutto su Drive
            r.append(v)
        else:
            r.append("Vigenza: vigente secondo Normattiva")
        if conv:
            r.append(f"Conversione: {conv}")
    if note and d["cat"] == "Norma":
        r.append(f"Testo: {note}")
    if materie:
        r.append("Materie: " + "; ".join(dict.fromkeys(
            (f"{MATERIE_NOME[MATERIE_PADRE[m]]} > {MATERIE_NOME[m]}" if MATERIE_PADRE.get(m) else MATERIE_NOME.get(m, m))
            for m in materie if m in MATERIE_NOME)))
    if idx:
        r.append("Argomenti: " + "; ".join(INDICE_NOME.get(i, i) for i in idx))
    if d["chiavi"]:
        r.append("Parole chiave: " + "; ".join(dict.fromkeys(d["chiavi"])))
    r.append(f"ID archivio: d{did}")
    if parti > 1:
        r.append(f"Parte {parte} di {parti}" + (f" ({etichetta})" if etichetta else "") +
                 " - le altre parti hanno lo stesso nome con il numero di parte diverso")
    r.append("=== TESTO ===\n")
    return "\n".join(r)


def spezza(t: str, limite: int = LIMITE - 2000) -> list[str]:
    """Divide un testo troppo lungo in pezzi <= limite, preferibilmente a fine riga."""
    out = []
    while len(t) > limite:
        taglio = t.rfind("\n", limite // 2, limite)
        if taglio < 0:
            taglio = t.rfind(" ", limite // 2, limite)
        if taglio < 0:
            taglio = limite
        out.append(t[:taglio])
        t = t[taglio:].lstrip("\n")
    out.append(t)
    return out


def scrivi_a_pezzi(sc, rel: str, testa: str, righe: list[str], limite: int = 33_000):
    """Scrive un indice; se supera il limite lo divide in file 'parte N' con la stessa intestazione."""
    blocchi, cur, dim = [], [], 0
    for r in righe:
        if cur and dim + len(r) > limite:
            blocchi.append(cur)
            cur, dim = [], 0
        cur.append(r)
        dim += len(r) + 1
    blocchi.append(cur)
    if len(blocchi) == 1:
        sc.scrivi(rel, testa + "\n".join(blocchi[0]) + "\n")
        return
    for k, b in enumerate(blocchi, 1):
        sc.scrivi(re.sub(r"\.txt$", f" - parte {k} di {len(blocchi)}.txt", rel),
                  testa.replace("\n", f" - parte {k} di {len(blocchi)}\n", 1) + "\n".join(b) + "\n")


def dividi(frammenti, norma: bool):
    """Raggruppa i frammenti [(pos, testo)] in parti <= LIMITE, senza spezzare un articolo/pagina."""
    blocchi = []  # (pos_base, testo)
    for pos, t in frammenti:
        b = base_pos(pos)
        t = testo_pulito(t)
        if not t:
            continue
        if blocchi and blocchi[-1][0] == b:
            blocchi[-1][1].append(t)
        else:
            blocchi.append((b, [t]))
    # unità indivisibili: un articolo/pagina intero; se da solo supera il limite (es. leggi di bilancio
    # con un articolo di centinaia di commi) si divide per frammenti, che iniziano con il numero di comma
    unita = []  # (pos_base, testo, primo dell'articolo?, comma iniziale)
    for b, ts in blocchi:
        if sum(len(t) for t in ts) > LIMITE:
            k = 0
            for t in ts:
                for pezzo_t in spezza(t):
                    m = re.match(r"\s*(\d+(?:-\w+)?)\.\s", pezzo_t)
                    unita.append((b, pezzo_t, k == 0, m.group(1) if m else ""))
                    k += 1
        else:
            unita.append((b, "\n".join(ts), True, ""))
    parti, cur, dim = [], [], 0
    for b, corpo, primo, comma in unita:
        if not primo:
            pezzo = corpo + "\n"
        elif norma and b:
            pezzo = f"\n-----\n{corpo}\n" if corpo.startswith(b) else f"\n----- {b} -----\n{corpo}\n"
        elif b and len(blocchi) > 1:
            pezzo = f"\n[{b}]\n{corpo}\n"
        else:
            pezzo = corpo + "\n"
        if cur and dim + len(pezzo) > LIMITE:
            parti.append(cur)
            cur, dim = [], 0
        if not primo and not cur and norma:   # parte che riprende un articolo spezzato
            pezzo = f"\n----- {b} (segue) -----\n" + pezzo
        cur.append((b, pezzo, comma))
        dim += len(pezzo)
    if cur:
        parti.append(cur)
    out = []
    for p in parti:
        et = ""
        if norma:
            arts = list(dict.fromkeys(num_articolo(b) for b, _, _ in p if num_articolo(b)))
            commi = [c for _, _, c in p if c]
            if len(arts) == 1 and commi:
                et = f"Art. {arts[0]}, commi {commi[0]}-{commi[-1]}" if commi[-1] != commi[0] else f"Art. {arts[0]}, comma {commi[0]}"
            elif arts:
                et = f"Art. {arts[0]}" + (f" - Art. {arts[-1]}" if arts[-1] != arts[0] else "")
        else:
            if p[0][0] and p[-1][0] != p[0][0]:
                et = f"{p[0][0]} - {p[-1][0]}"
            elif p[0][0] and len(p) > 1:
                et = p[0][0]
        out.append((et, "".join(x for _, x, _ in p)))
    return out or [("", "")]


# ------------------------------------------------------------- scrittura incrementale
class Scrittore:
    def __init__(self, out: Path, manifesto: Path):
        self.out, self.manifesto = out, manifesto
        try:
            self.vecchio = json.loads(manifesto.read_text(encoding="utf-8"))
        except Exception:
            self.vecchio = {}
        self.nuovo, self.scritti, self.uguali = {}, 0, 0
        self.usati: set[str] = set()

    def unico(self, rel: str) -> str:
        base, k = rel, 2
        while rel.lower() in self.usati:
            rel = re.sub(r"\.txt$", f" ({k}).txt", base)
            k += 1
        self.usati.add(rel.lower())
        return rel

    def scrivi(self, rel: str, testo: str):
        h = hashlib.sha1(testo.encode("utf-8")).hexdigest()[:16]
        self.nuovo[rel] = h
        p = self.out / rel
        if self.vecchio.get(rel) == h and p.exists():
            self.uguali += 1
            return
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(testo, encoding="utf-8", newline="\n")
        self.scritti += 1

    def chiudi(self, pulisci=True):
        tolti = 0
        if pulisci:
            for rel in set(self.vecchio) - set(self.nuovo):
                try:
                    (self.out / rel).unlink()
                    tolti += 1
                except FileNotFoundError:
                    pass
            for cart, _, files in sorted(os.walk(self.out), key=lambda x: -len(x[0])):
                if not files and Path(cart) != self.out:
                    try:
                        os.rmdir(cart)
                    except OSError:
                        pass
        self.manifesto.write_text(json.dumps(self.nuovo, ensure_ascii=False, indent=0, sort_keys=True), encoding="utf-8")
        return tolti


# ------------------------------------------------------------- principale
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", default=os.environ.get("BANCA_DATI_FISCALE", str(Path.home() / "Documents" / "BancaDatiFiscale")))
    ap.add_argument("--out", default=None, help="cartella di uscita (default: <dir>/drive)")
    ap.add_argument("--campione", type=int, default=0, help="solo N atti per tipo (prova)")
    ap.add_argument("--senza-significato", action="store_true", help="non calcola gli atti correlati per significato")
    a = ap.parse_args()
    base = Path(a.dir)
    uscita = Path(a.out) if a.out else base / "drive"
    out = uscita / RADICE
    out.mkdir(parents=True, exist_ok=True)
    sc = Scrittore(out, uscita / ("drive_manifest_campione.json" if a.campione else "drive_manifest.json"))
    db = sqlite3.connect(base / "indice.sqlite")

    righe = db.execute("SELECT id,tipo,titolo,oggetto,data,url,fonte,note FROM documenti WHERE tipo!='news' "
                       "ORDER BY tipo, data DESC, id DESC").fetchall()
    if a.campione:
        per_tipo = defaultdict(int)
        sel = []
        for r in righe:
            if per_tipo[r[1]] < a.campione:
                per_tipo[r[1]] += 1
                sel.append(r)
        righe = sel
        # in prova includi anche le norme fondamentali (TUIR, IVA, ...)
        righe += db.execute("SELECT id,tipo,titolo,oggetto,data,url,fonte,note FROM documenti "
                            "WHERE tipo='norma' AND fonte='Normattiva' LIMIT 5").fetchall()
    ids = {r[0] for r in righe}
    print(f"{len(righe)} atti da esportare", flush=True)

    vig = {r[0]: r[1:] for r in db.execute("SELECT doc_id, stato, abrogato_da, dettaglio, conversione, verificato FROM vigenza")}
    ix_testo: dict[int, set] = defaultdict(set)
    for i, q in ep.INDICE_TESTO.items():
        for (did,) in db.execute("SELECT DISTINCT doc_id FROM frammenti WHERE frammenti MATCH ?", (q,)):
            ix_testo[int(did)].add(i)

    testi: dict[int, list] = defaultdict(list)
    for did, pos, t in db.execute("SELECT doc_id, posizione, testo FROM frammenti ORDER BY rowid"):
        did = int(did)
        if did in ids:
            testi[did].append((pos, t))
    print("testi letti", flush=True)

    elenco = []   # per gli indici: (did, tipo, data, d, materie, idx, vig, percorso prima parte, n parti)
    for n, (did, tipo, titolo, oggetto, data, url, fonte, note) in enumerate(righe, 1):
        v = vig.get(did)
        d = descrivi(did, tipo, titolo, oggetto, data, url, fonte, note, v)
        materie = ep.classifica(tipo, titolo or "", oggetto or "")
        idx = []
        if tipo not in ("delibere-comunali", "ateco"):
            idx = ep.argomenti(titolo or "", oggetto or "")
            idx += [i for i in sorted(ix_testo.get(did, ())) if i not in idx]
        parti = dividi(testi.get(did, []), tipo == "norma" or tipo.startswith("gu-"))
        cart = "/".join(pulisci_nome(c, 60) for c in d["cartella"])
        primo = None
        for k, (et, corpo) in enumerate(parti, 1):
            suff = f" - parte {k} di {len(parti)}" + (f" ({pulisci_nome(et, 40)})" if et else "") if len(parti) > 1 else ""
            rel = sc.unico(f"{cart}/{d['nome']}{suff}.txt")
            primo = primo or rel
            testo = intestazione(did, d, data, materie, idx, v, note, k, len(parti), et) + \
                (corpo if corpo.strip() else "(testo non disponibile nell'archivio: aprire il link ufficiale)\n")
            sc.scrivi(rel, testo)
        elenco.append((did, tipo, data or "", d, materie, idx, v, primo, len(parti)))
        if n % 2000 == 0:
            print(f"  {n}/{len(righe)} atti", flush=True)
    del testi

    scrivi_indici(sc, db, base, elenco, a)
    tolti = sc.chiudi()
    print(f"File: {len(sc.nuovo)} in totale, {sc.scritti} scritti, {sc.uguali} invariati, {tolti} eliminati")
    print(f"Cartella: {out}")


# ------------------------------------------------------------- indici
def riga_atto(e, con_oggetto=True):
    did, tipo, data, d, materie, idx, v, primo, np_ = e
    s = f"- {d['estremi']}"
    if con_oggetto and d.get("titolo") and d["titolo"] != d["estremi"]:
        s += f" - {d['titolo'][:160]}"
    if v and v[0] not in ("vigente",):
        s += f" [{STATO_VIG.get(v[0], v[0])}]"
    s += f"\n    file: {primo}" + (f" (+ altre {np_ - 1} parti)" if np_ > 1 else "")
    return s


ORDINE_CAT = {"Norma": 0}


def ordina(voci):
    # prima le norme (vigenti prima delle abrogate), poi la prassi dalla più recente
    def chiave(e):
        _, tipo, data, d, _, _, v, _, _ = e
        norma = tipo == "norma" or tipo == "gu-norma"
        abr = 1 if (v and v[0] == "abrogato") else 0
        return (0 if norma else 1, abr, "".join(chr(0x10FFFF - ord(c)) for c in data))
    return sorted(voci, key=chiave)


def scheda_indice(titolo, descr, voci, correlati=None):
    voci = ordina(voci)
    t = [f"=== INDICE: {titolo} ===", descr,
         f"Atti trovati: {len(voci)}" + (f" (elencati i primi {MAX_VOCI_INDICE})" if len(voci) > MAX_VOCI_INDICE else ""),
         "Per leggere un atto apri il file indicato (percorso dentro la cartella 'Banca dati fiscale').", ""]
    r = []
    norme = [e for e in voci if e[1] in ("norma", "gu-norma")]
    prassi = [e for e in voci if e[1] not in ("norma", "gu-norma")]
    lim = MAX_VOCI_INDICE
    if norme:
        r.append(f"## Norme ({len(norme)})")
        r += [riga_atto(e) for e in norme[:min(len(norme), lim // 3 if prassi else lim)]]
        r.append("")
    if prassi:
        r.append(f"## Prassi e documenti ({len(prassi)}), dal più recente")
        r += [riga_atto(e) for e in prassi[:lim - min(len(norme), lim // 3)]]
        r.append("")
    if correlati:
        r.append("## Altri atti collegati per significato (ricerca semantica, da verificare)")
        r += [riga_atto(e) for e in correlati]
    return "\n".join(t) + "\n", r


def scrivi_indici(sc, db, base, elenco, a):
    oggi = date.today().strftime("%d/%m/%Y")
    per_id = {e[0]: e for e in elenco}
    per_arg, per_mat = defaultdict(list), defaultdict(list)
    for e in elenco:
        for i in e[5]:
            per_arg[i].append(e)
        for m in e[4]:
            per_mat[m].append(e)
            if MATERIE_PADRE.get(m):
                per_mat[MATERIE_PADRE[m]].append(e)

    semantica = None
    if not a.senza_significato:
        try:
            import vettori
            def semantica(q, esclusi, n=25):
                trovati, visti = [], set(esclusi)
                for rid, _ in vettori.cerca_significato(base, db, q, 300):
                    row = db.execute("SELECT doc_id FROM frammenti WHERE rowid=?", (rid,)).fetchone()
                    did = int(row[0]) if row else None
                    if did in per_id and did not in visti and per_id[did][1] != "delibere-comunali":
                        visti.add(did)
                        trovati.append(per_id[did])
                        if len(trovati) >= n:
                            break
                return trovati
        except SystemExit as ex:
            print(f"ricerca semantica non disponibile: {ex}")
            semantica = None
        except Exception as ex:  # modello o numpy mancanti
            print(f"ricerca semantica non disponibile: {ex}")
            semantica = None

    def sem(q, voci):
        if not semantica:
            return None
        try:
            return semantica(q, {e[0] for e in voci})
        except SystemExit as ex:
            print(f"ricerca semantica non disponibile: {ex}")
            return None

    for i, nome, _ in ep.INDICE:
        voci = per_arg.get(i, [])
        if voci:
            scrivi_a_pezzi(sc, f"_Indici/Argomenti/{pulisci_nome(nome)}.txt", *scheda_indice(nome, "Atti il cui titolo o oggetto riguarda l'argomento (indice A-Z della banca dati).",
                                    voci, sem(nome, voci)))
    print("indici per argomento scritti", flush=True)
    for m, nome, *_ in ep.MATERIE:
        voci = list({e[0]: e for e in per_mat.get(m, [])}.values())
        if voci:
            padre = MATERIE_PADRE.get(m)
            tit = f"{MATERIE_NOME[padre]} - {nome}" if padre else nome
            scrivi_a_pezzi(sc, f"_Indici/Materie/{pulisci_nome(tit)}.txt", *scheda_indice(tit, "Atti classificati nella materia (tassonomia della banca dati).", voci))

    # tabelle degli estremi
    gruppi = defaultdict(list)
    for e in elenco:
        tipo = e[1]
        anno = (e[2] or "")[:4]
        if tipo == "norma":
            g = f"Norme {anno[:3]}0-{anno[:3]}9" if anno else "Norme senza data"
        elif tipo.startswith("gu-") or tipo == "min-decreto":
            g = "Gazzetta Ufficiale e decreti"
        elif tipo.startswith("inps"):
            g = f"INPS {anno or 'senza data'}"
        elif tipo.startswith(("anac-", "inail-", "lavoro-", "adm-")):
            g = f"{e[3]['cartella'][0]} {anno[:3] + '0-' + anno[:3] + '9' if anno else 'senza data'}"
        elif tipo.startswith("corte-cost"):
            g = f"Corte costituzionale {anno[:3] + '0-' + anno[:3] + '9' if anno else 'senza data'}"
        elif tipo == "modello-istruzioni":
            g = "Istruzioni modelli dichiarativi"
        elif tipo.startswith("dottrina-"):
            g = f"Dottrina EC News {e[3]['cartella'][1]} {anno or 'senza data'}"
        elif tipo.startswith("mef"):
            g = "MEF Dipartimento Finanze"
        elif tipo == "delibere-comunali":
            g = f"Comuni - {e[3]['cartella'][1]}"
        elif tipo in ep.SCHEDE_OP or tipo == "ateco":
            g = "Schede operative e ATECO"
        else:
            g = f"Prassi AdE - {PLURALE.get(tipo, tipo)} {anno or 'senza data'}"
        gruppi[g].append(e)
    for g, voci in gruppi.items():
        voci.sort(key=lambda e: (e[2], e[3]["estremi"]), reverse=not g.startswith("Comuni"))
        if g.startswith("Comuni"):
            voci.sort(key=lambda e: e[3]["estremi"])
        testa = (f"=== ESTREMI: {g} === ({len(voci)} atti, aggiornato al {oggi})\n"
                 "Formato: data | estremi | oggetto | vigenza | file\n\n")
        r = []
        for did, tipo, data, d, _, _, v, primo, np_ in voci:
            r.append(" | ".join([it(data), d["estremi"], (d.get("titolo") or "")[:120].replace("|", "/"),
                                 STATO_VIG.get(v[0], "vigente") if v else "", primo + (f" (+{np_ - 1} parti)" if np_ > 1 else "")]))
        scrivi_a_pezzi(sc, f"_Indici/Estremi/{pulisci_nome(g)}.txt", testa, r)

    # norme abrogate o modificate
    abr = [e for e in elenco if e[6] and e[6][0] not in ("vigente", "non-su-normattiva")]
    per_dec = defaultdict(list)
    for e in abr:
        per_dec[f"{e[2][:3]}0-{e[2][:3]}9" if e[2] else "senza data"].append(e)
    for dec, voci in per_dec.items():
        testa = f"=== NORME ABROGATE, CONFLUITE O MODIFICATE - atti del {dec} === ({len(voci)} atti, verifica su Normattiva)\n\n"
        r = []
        for e in sorted(voci, key=lambda e: e[2], reverse=True):
            st, da, dett, conv, q = e[6]
            r.append(f"- {e[3]['estremi']}: {STATO_VIG.get(st, st)}" + (f" - da: {da}" if da else "") +
                     (f" ({dett[:200]})" if dett else "") + f"\n    file: {e[7]}")
        scrivi_a_pezzi(sc, f"_Indici/Norme abrogate o modificate/Atti del {dec}.txt", testa, r)

    # leggimi
    conta = defaultdict(int)
    for e in elenco:
        conta[e[1]] += 1
    stato = "\n".join(f"- {ep.TIPO_LABEL.get(t, 'Norma' if t == 'norma' else t)}: {n}" for t, n in
                      sorted(conta.items(), key=lambda x: -x[1]))
    sc.scrivi("_Indici/LEGGIMI - come cercare in questo archivio.txt", f"""=== BANCA DATI FISCALE DI STUDIO - COME CERCARE ===
Aggiornata al {oggi}. Copia in testo della banca dati fiscale dello studio (fonti pubbliche ufficiali).

COME È ORGANIZZATA
- Norme/: testo vigente da Normattiva, un file per atto. Le norme lunghe sono divise in parti per gruppi di
  articoli: il nome del file indica "parte N di M (Art. X - Art. Y)". "00 Norme fondamentali" contiene TUIR,
  DPR IVA, DPR 600/73, 602/73, Statuto del contribuente, sanzioni, contenzioso e le altre norme base.
  Gli atti abrogati hanno [ABROGATO] nel nome del file.
- Prassi Agenzia Entrate/: circolari, risoluzioni, risposte a interpello, principi di diritto, consulenze
  giuridiche e provvedimenti, per tipo e anno.
- INPS/ (solo gestioni artigiani e commercianti, autonomi e professionisti, Gestione separata),
  MEF Dipartimento Finanze/ (tributi locali e fiscalità), Gazzetta Ufficiale/ (testo originario degli atti),
  Schede operative/ (schede AdE, SARI, SUAP, AdER, CNDCEC), ATECO 2025/, Delibere comunali/ (elenchi MEF
  delle delibere IMU, TARI, addizionale IRPEF di ogni comune; per le aliquote IMU aprire il link MEF).

OGNI FILE INIZIA CON UNA SCHEDA: estremi, data, link ufficiale, vigenza (verificata su Normattiva),
materie, argomenti, parole chiave con le varianti degli estremi (es. "circ. 9/E/2026", "DPR 917/1986")
e l'ID archivio. Poi il testo.

COME CERCARE
1. Per argomento: apri _Indici/Argomenti/<argomento>.txt (o _Indici/Materie/...). Elenca norme e prassi con il
   percorso del file; in fondo, gli atti collegati per significato.
2. Per estremi: cerca "circolare 9/E 2026", "interpello 238/2026", "DPR 633/1972" oppure apri
   _Indici/Estremi/<gruppo e anno>.txt (es. "Prassi AdE - Circolari 2026", "Norme 2020-2029", "Comuni - Campania").
3. Per parole del testo: la ricerca di Google Drive cerca nel contenuto dei file; usa più formulazioni e sinonimi.
4. Vigenza: _Indici/Norme abrogate o modificate/Atti del <decennio>.txt. Il testo delle norme è quello vigente alla data del download:
   per le versioni storiche e le modifiche più recenti verificare su Normattiva.

CONTENUTO
{stato}

Avvertenza: strumento di studio; la prassi non vincola il contribuente né il giudice. Verificare sempre le fonti
ufficiali sul caso concreto.
""")


if __name__ == "__main__":
    main()
