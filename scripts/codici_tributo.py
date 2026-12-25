"""Elenco dei codici tributo F24 ricavato dalle risoluzioni dell'Agenzia delle Entrate già nell'archivio.

Non scarica nulla: legge archivio/atti.json.gz.txt e archivio/testi/NNN.json.gz.txt (scritti da esporta_pagina.py)
e scrive archivio/codici_tributo.json.gz.txt per lo strumento «Codici tributo F24» del sito.
Si rifà da zero a ogni esecuzione, quindi le risoluzioni arrivate nella notte entrano da sole.

Per ogni codice: la denominazione più recente trovata nei testi e tutte le risoluzioni che lo citano
(anche quelle di soppressione o di ridenominazione), dalla più recente. Lo stato del codice (in uso,
soppresso, rinominato) non viene calcolato: si legge dal titolo delle risoluzioni.

Se c'è archivio/tabelle_tributi.json.gz.txt (le tabelle ufficiali dell'Agenzia, scritte da tabelle_tributi.py),
ogni codice riceve anche le righe ufficiali [tabella, tipo tributo, modalità, descrizione(, nota)] e la descrizione
ufficiale diventa il nome principale (prima le tabelle del modello F24 ordinario, poi INPS, Accise e F24 EP); entrano anche i codici presenti solo nelle tabelle. Senza quel file
il risultato resta quello delle sole risoluzioni.

Lancio: python scripts/codici_tributo.py <cartella archivio>
"""
import base64
import datetime
import gzip
import json
import re
import sys
from pathlib import Path

NOME_FILE = "codici_tributo.json.gz.txt"
FILE_TABELLE = "tabelle_tributi.json.gz.txt"
# prima le tabelle del modello F24 ordinario (danno il nome principale), poi INPS, Accise e F24 EP
ORDINE_TABELLE = ["erel", "elide", "36bis", "locali", "inps", "accise", "ep", "casse"]
MAX_DESCR = 700

# codice tra virgolette: 4 caratteri, lettere maiuscole e cifre ("6830", "PF11", "994I"); di sole lettere ("NRPP", "TEFA")
# solo subito dopo «codice tributo» o prima di «denominato», per non prendere sigle come “IRAP”;
# mai le quattro cifre che cominciano con 0 (rate come “0101”)
_QUOTATO = re.compile(r"[“\"«]\s*([0-9A-Z]{4})\s*[”\"»]")
_FORTE = re.compile(r"^\s*,?\s*(?:(?:[–—-]\s*)?denominat[oa]\b|[–—-])\s*")
_APRE, _CHIUDE = "“\"«", "”\"»"
# intestazioni e piè di pagina delle risoluzioni che finiscono dentro le tabelle
_FINE = re.compile(r"\.?\s*(?:Divisione (?:Servizi|Contribuenti)|Direzione Centrale|Tipo Modello|IL (?:CAPO|DIRETTORE)|_{3,}"
                   r"|In sede di compilazione|Codic[ei] tributo|Corrispondenti codici"
                   r"|(?:I|Il) (?:suddett|predett|citat)[io] codic).*$")
# parole con cui comincia una frase del testo: dopo un codice non sono una denominazione
_INIZI = (r"(?:Il|La|Lo|Le|I|Gli|In|Per|Nel|Nella|Nei|Si|Tale|Tali|Con|Pertanto|Inoltre|Al|Ai|Alla|Dal|Dalla|Ciò|"
          r"Considerato|Tanto|Detti|Detto|Come|Qualora|A tal fine|Ai fini)[\s,]|L[’']|Nell[’']")
# fine della denominazione: una frase nuova dopo il punto, il testo dopo l'oggetto («Con la risoluzione…»), una nota a piè di pagina
_FRASE = re.compile(r"(?:\.\s+(?:" + _INIZI + r")|\s+Con\s|\s+\d{1,2}\s+(?:Il|La|L[’'])\s).*$")
_CODA = re.compile(r"(?<=[A-Z])\s+\d{1,2}\s*$|(?:\s+[0-9A-Z]{4})?\s+F24(?:\s+(?:EP|ELIDE|Enti pubblici|Accise))?\s*$|\s+[”\"»H]\s*$|[\s;,:]+(?:e|ed|nonché)?\s*$")


def _codici_quotati(t: str) -> list:
    """Le occorrenze dei codici tra virgolette nel testo già normalizzato."""
    out = []
    for m in _QUOTATO.finditer(t):
        c = m.group(1)
        if re.fullmatch(r"0\d{3}", c):
            continue
        if (re.search(r"\d", c) or re.search(r"tribut[oi]\s*$", t[max(0, m.start() - 12):m.start()], re.I)
                or re.match(r"\s*,?\s*denominat", t[m.end():m.end() + 20])):
            out.append(m)
    return out


def _pulisci(d: str) -> str:
    d = _FRASE.sub("", _FINE.sub("", d))
    prima = None
    while prima != d:
        prima, d = d, _CODA.sub("", d)
    d = d.strip().strip(_APRE + _CHIUDE).strip()
    if len(d) > MAX_DESCR:
        d = d[:MAX_DESCR].rstrip() + "…"
    return d


def codici_del_testo(testo: str) -> dict:
    """{codice: denominazione} per i codici definiti nel testo (la prima definizione vale).

    Forme riconosciute: “6830” denominato “…”, “6830” – “…” (anche senza virgolette sulla denominazione)
    e le tabelle “994I” DENOMINAZIONE … fino al codice successivo. Le semplici citazioni non contano.
    """
    t = re.sub(r"\s+", " ", testo or "")
    trovati = _codici_quotati(t)
    out: dict = {}
    for i, m in enumerate(trovati):
        c = m.group(1)
        if c in out:
            continue
        fine = trovati[i + 1].start() if i + 1 < len(trovati) else min(len(t), m.end() + 800)
        seg = t[m.end():fine]
        f = _FORTE.match(seg)
        if f:
            resto = seg[f.end():]
            if resto[:1] in _APRE:
                chiusa = re.search("[" + _CHIUDE + "]", resto[1:])
                resto = resto[1:1 + chiusa.start()] if chiusa else resto[1:]
            d = _pulisci(resto)
        else:  # tabella: la denominazione comincia in maiuscolo, dopo eventuali segni spuri dell'impaginazione
            seg = re.sub(r"^\s*(?:[A-Z]\s*)?[”\"»]\s*", " ", seg)
            if not re.match(r"\s*[A-ZÀ-Ý][A-Za-zÀ-ÿ’']", seg) or re.match(r"\s*(?:" + _INIZI + ")", seg):
                continue
            d = _pulisci(seg)
        if len(d) >= 5:
            out[c] = d
    return out


def _codici_citati(testo: str) -> set:
    return {m.group(1) for m in _codici_quotati(re.sub(r"\s+", " ", testo or ""))}


def _dopo_codice_tributo(testo: str) -> set:
    """Codici che sono codici anche se il testo non li descrive: scritti subito dopo «codice tributo»
    oppure fatti di lettere e cifre insieme ("999I", "PF11"), che non possono essere anni o importi."""
    t = re.sub(r"\s+", " ", testo or "")
    return {m.group(1) for m in _codici_quotati(t)
            if re.search(r"tribut[oi]\s*$", t[max(0, m.start() - 12):m.start()], re.I)
            or (re.search(r"\d", m.group(1)) and re.search(r"[A-Z]", m.group(1)))}


def costruisci(atti: list, testo_di, oggi: str | None = None, tabelle: dict | None = None) -> dict:
    """Dati del file: atti {id: [num, data, url, titolo]}, codici [[codice, denominazione, [[id, denominazione], …],
    [[tabella, tipo, modalità, descrizione], …]]], senza [id delle risoluzioni da cui non si ricava nessun codice],
    tabelle {id: {nome, url, pagina, data, letta, n}} (solo se ci sono le tabelle ufficiali)."""
    scelti = [a for a in atti if a.get("fonte") == "ade"
              and re.search(r"codic[ei] tribut", f"{a.get('titolo', '')} {a.get('sintesi', '')}", re.I)]
    scelti.sort(key=lambda a: (a.get("data") or "", a["id"]), reverse=True)
    testi, definiti, nel_titolo = {}, {}, {}
    for a in scelti:
        testi[a["id"]] = " ".join(t for _, t in testo_di(a)) if "k" in a else ""
        definiti[a["id"]] = codici_del_testo(testi[a["id"]])
        nel_titolo[a["id"]] = _codici_citati(a.get("titolo", ""))
    noti = set().union(*definiti.values(), *nel_titolo.values(), *map(_dopo_codice_tributo, testi.values())) if scelti else set()
    rif: dict = {}
    senza = []
    for a in scelti:  # dalla più recente
        aid = a["id"]
        citati = (_codici_citati(testi[aid]) & noti) | nel_titolo[aid] | set(definiti[aid])
        if not citati:
            senza.append(aid)
        for c in sorted(citati):
            rif.setdefault(c, []).append([aid, definiti[aid].get(c, "")])
    uff: dict = {}
    tabs = ((tabelle or {}).get("tabelle") or {}).items()
    for tid, tab in sorted(tabs, key=lambda x: ORDINE_TABELLE.index(x[0]) if x[0] in ORDINE_TABELLE else 99):
        for riga in tab.get("codici", []):                 # [codice, tipo, modalità, descrizione(, nota)]
            uff.setdefault(riga[0], []).append([tid, *riga[1:]])
    codici = []
    for c in sorted(set(rif) | set(uff)):
        r, u = rif.get(c, []), uff.get(c, [])
        nome = u[0][3] if u else next((d for _, d in r if d), "")
        codici.append([c, nome, r, u])
    dati = {"agg": oggi or datetime.date.today().isoformat(), "n": len(scelti),
            "atti": {a["id"]: [a.get("num", ""), a.get("data", ""), a.get("url", ""), a.get("titolo", "")] for a in scelti},
            "codici": codici, "senza": senza}
    if uff:
        dati["tabelle"] = {tid: {**{k: v for k, v in tab.items() if k != "codici"}, "n": len(tab.get("codici", []))}
                           for tid, tab in tabelle["tabelle"].items()}
    return dati


def _leggi(p: Path):
    return json.loads(gzip.decompress(base64.b64decode(p.read_bytes())).decode("utf-8"))


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) != 1:
        print(__doc__)
        return 2
    arch = Path(argv[0])
    fa = arch / "atti.json.gz.txt"
    if not fa.is_file():
        print(f"! {fa} non trovato: codici tributo non preparati")
        return 1
    blocchi: dict = {}

    def testo_di(a):
        k = a["k"]
        if k not in blocchi:
            p = arch / "testi" / f"{k:03d}.json.gz.txt"
            blocchi[k] = _leggi(p) if p.is_file() else {}
        return blocchi[k].get(a["id"], [])

    tabelle = None
    ft = arch / FILE_TABELLE
    if ft.is_file():
        try:
            tabelle = _leggi(ft)
        except Exception as e:
            print(f"::warning::tabelle ufficiali dei codici tributo illeggibili ({e}): uso solo le risoluzioni")
    dati = costruisci(_leggi(fa), testo_di, tabelle=tabelle)
    if not dati["codici"]:
        print("! nessun codice tributo trovato: file non scritto")
        return 1
    raw = json.dumps(dati, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    (arch / NOME_FILE).write_bytes(base64.b64encode(gzip.compress(raw, compresslevel=9, mtime=0)))
    con = sum(1 for c in dati["codici"] if c[1])
    print(f"{len(dati['codici'])} codici tributo ({con} con denominazione) da {dati['n']} risoluzioni; "
          f"{len(dati['senza'])} risoluzioni senza codici leggibili -> {arch / NOME_FILE}")
    if "tabelle" in dati:
        solo_uff = sum(1 for c in dati["codici"] if c[3] and not c[2])
        solo_ris = sum(1 for c in dati["codici"] if c[2] and not c[3])
        entrambi = sum(1 for c in dati["codici"] if c[2] and c[3])
        elenco = ", ".join(f"{k} {v['n']}" for k, v in dati["tabelle"].items())
        print(f"tabelle ufficiali: {elenco}; "
              f"codici solo nelle tabelle {solo_uff}, solo nelle risoluzioni {solo_ris}, in entrambe {entrambi}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
