"""Tabelle ufficiali dei codici tributo F24 dell'Agenzia delle Entrate.

Uso: python scripts/tabelle_tributi.py <cartella archivio> [--precedente FILE]

Ogni notte (solo in cloud, GitHub Actions) legge le due pagine pubbliche dell'Agenzia con le tabelle
dei codici tributo, trova i link ai file (cambiano a ogni aggiornamento) e ne ricava codice, tipo
tributo, modalità di utilizzo e descrizione ufficiale. Scrive archivio/tabelle_tributi.json.gz.txt
(base64 + gzip), che poi codici_tributo.py unisce ai codici ricavati dalle risoluzioni.

Se una tabella non si scarica, non si legge o ha molte righe in meno del giorno prima, resta la
versione del giorno prima (--precedente). Un file già letto con lo stesso link non si riscarica.
"""
import argparse
import base64
import datetime
import gzip
import html
import io
import json
import re
import sys
import time
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path

UA = "Mozilla/5.0 (compatible; BancaDatiFiscale/1.0; uso professionale)"
NOME_FILE = "tabelle_tributi.json.gz.txt"
_TABELLE_PAG = ("https://www.agenziaentrate.gov.it/portale/strumenti/codici-attivita-e-tributo/"
                "f24-codici-tributo-per-i-versamenti/tabelle-dei-codici-tributo-e-altri-codici-per-il-modello-f24")
PAG_ERARIALI = ("https://www.agenziaentrate.gov.it/portale/Strumenti/Codici+attivita+e+tributo/"
                "F24+Codici+tributo+per+i+versamenti/Tabelle+dei+codici+tributo+e+altri+codici+per+il+modello+F24/"
                "Tabella+codici+tributo+erariali+e+regionali/")
PAG_LOCALI = _TABELLE_PAG + "/tabelle-codici-per-tributi-locali"

# id, nome mostrato sul sito, pagina, nome del file nel link (le date nel nome cambiano), formato
TABELLE = [
    ("erel", "Codici tributo erariali e regionali", PAG_ERARIALI,
     r"TABELLA_EREL[^\"/]*codice_tributo\.xlsx", "xlsx"),
    ("elide", "Codici tributo F24 con elementi identificativi (F24 ELIDE)", PAG_ERARIALI,
     r"Tabella_versamenti_con_elementi_identificativi[^\"/]*codice_tributo\.xlsx", "xlsx"),
    ("36bis", "Codici tributo da controlli 36-bis/36-ter e tasse automobilistiche", PAG_ERARIALI,
     r"Tabella_TRIBUTI_36bis[^\"/]*\.xlsx", "xlsx"),
    ("locali", "Codici tributo IMU e altri tributi locali", PAG_LOCALI,
     r"Tabella_IMU[^\"/]*\.pdf", "pdf"),
]
MIN_QUOTA = 0.7          # sotto il 70% delle righe del giorno prima la tabella nuova si scarta
VERSIONE = 1             # da aumentare quando cambia la lettura: le tabelle già lette si rileggono
_CODICE = re.compile(r"^[0-9A-Z]{4}$")

# ------------------------------------------------------------------ lettere rovinate nei file

# Nei file dell'Agenzia alcune lettere accentate e segni sono salvati male (sequenze come «Ã¯Â¿Æ’Ã¯Â¾Å½»).
# La sequenza è sempre ï + ¿/¾ + X + ï + ¾/¿ + Y: la coppia (X, Y) dice qual era il carattere.
_ROVINATI = {
    ("\u201a", "\u2019"): "'", ("\u0192", "\u2020"): "'", ("\u0192", "\xa6"): "'",
    ("\u201a", "\u201c"): "\u201c", ("\u201a", "\u201d"): "\u201d",
    ("\u201a", "\u2013"): " \u2013 ", ("\u0192", "\u203a"): " \u2013 ",
    ("\u201a", "\u0178"): "\xc9", ("\u0192", "\xa0"): "\xe0", ("\u0192", "\xa8"): "\xe8",
    ("\u0192", "\xbe"): "\xc8", ("\u0192", "\xa7"): "/", ("\u0192", "\u2021"): " \u20ac ",
}
_SEQ = re.compile("\u00ef[\u00bf\u00be](.)\u00ef[\u00bf\u00be](.)?")


def ripara(testo: str) -> str:
    """Rimette a posto le lettere accentate e i segni rovinati; toglie gli spazi doppi."""
    def sost(m):
        x, y = m.group(1), m.group(2) or ""
        prima = testo[:m.start()][-2:]
        if (x, y) == ("\u0192", "\u017d"):          # À dopo una lettera, altrimenti trattino
            return "\xc0" if prima[-1:].isalpha() else " \u2013 "
        r = _ROVINATI.get((x, y), " - " if (x, y) == ("\u0192", "\xbb") else "'")
        # un «trattino» attaccato a «…et»/«…it» è una à finale (es. «solidarietà»)
        if r.strip() in ("-", "\u2013") and prima.lower() in ("et", "it") and prima.isalpha():
            return "\xc0" if prima.isupper() else "\xe0"
        return r
    t = _SEQ.sub(sost, testo or "")
    t = t.replace("\xa0", " ")
    return re.sub(r"\s+", " ", t).strip()


# ------------------------------------------------------------------ lettura dei file Excel


def _celle(riga: str, stringhe: list) -> dict:
    d = {}
    for col, attr, corpo in re.findall(r'<c r="([A-Z]+)\d+"([^>]*?)(?:/>|>(.*?)</c>)', riga, re.S):
        v = re.search(r"<v>(.*?)</v>", corpo or "", re.S)
        if v:
            v = html.unescape(v.group(1))
            if 't="s"' in attr:
                v = stringhe[int(v)]
        else:
            t = re.search(r"<t[^>]*>(.*?)</t>", corpo or "", re.S)       # testo inline
            v = html.unescape(t.group(1)) if t else ""
        d[col] = v
    return d


def leggi_xlsx(dati: bytes) -> list:
    """[[codice, tipo tributo, modalità, descrizione]] dal primo foglio di una tabella dell'Agenzia.
    Le colonne si trovano dalla riga di intestazione (TRIBUTO … DESCRIZIONE); le righe finiscono alle NOTE."""
    z = zipfile.ZipFile(io.BytesIO(dati))
    nomi = z.namelist()
    stringhe = []
    if "xl/sharedStrings.xml" in nomi:
        ss = z.read("xl/sharedStrings.xml").decode("utf-8")
        stringhe = [html.unescape(re.sub(r"<[^>]+>", "", s)) for s in re.findall(r"<si>(.*?)</si>", ss, re.S)]
    foglio = "xl/worksheets/sheet1.xml" if "xl/worksheets/sheet1.xml" in nomi else \
        sorted(n for n in nomi if n.startswith("xl/worksheets/sheet"))[0]
    righe = re.findall(r"<row[ >].*?</row>", z.read(foglio).decode("utf-8"), re.S)
    colonne = None
    out = []
    for r in righe:
        c = _celle(r, stringhe)
        if colonne is None:
            testa = {k: re.sub(r"\s+", " ", v).strip().upper() for k, v in c.items()}
            cod = next((k for k, v in testa.items() if v == "TRIBUTO"), None)
            des = next((k for k, v in testa.items() if v.startswith("DESCRIZIONE")), None)
            if cod and des:
                colonne = {"cod": cod, "des": des,
                           "tipo": next((k for k, v in testa.items() if v.startswith("TIPO TRIBUTO")), None),
                           "mod": next((k for k, v in testa.items() if v.startswith("MODALITA")), None)}
            continue
        codice = (c.get(colonne["cod"]) or "").strip()
        if codice.upper() == "NOTE":
            break
        descr = ripara(c.get(colonne["des"], ""))
        if not _CODICE.match(codice) or not descr:
            continue
        tipo = ripara(c.get(colonne["tipo"], "")) if colonne["tipo"] else ""
        mod = (c.get(colonne["mod"], "") if colonne["mod"] else "").strip()
        out.append([codice, tipo, mod, descr])
    if colonne is None:
        raise ValueError("intestazione TRIBUTO/DESCRIZIONE non trovata")
    return out


# ------------------------------------------------------------------ lettura del PDF dei tributi locali

_RIGA_PDF = re.compile(
    r"^((?:T\d+\s+)+)([0-9A-Z]{4})\s+([DRE](?:\s*\(C\))?)\s+(.+?)\s+(\S{4})\s+(AAAA\S*|0000)\s+(SI|FA|NO)\s+(\d+)\s*(.*)$")
_TESTATA_PDF = re.compile(
    r"^(RATEAZIONE/|MESE RIF\.|ANNO DI\b|RIFERIMENTO \(|RIFERIMENTO TRIBUTO|CODICE\b|ENTE/CODICE|COMUNE \(\*\)|"
    r"ANNO MASSIMO DI\s*$|MODALITA' DI|UTILIZZO \(1\)|UFFICIO\s*$|ATTO \(5\)|\(\d\)\s*$|\(\*\)\s*$)")
_NOTE_PDF = re.compile(r"^(NOTE\s*$|L'indicazione del termine|La presenza del|Nella colonna|ANNO MASSIMO DI RIFERIMENTO indica)")


def leggi_testo_pdf(righe: list) -> list:
    """[[codice, tipo tributo, modalità, descrizione]] dal testo della tabella dei tributi locali.
    La descrizione può continuare sulle righe seguenti; le intestazioni di pagina si saltano, le note chiudono."""
    out = []
    for r in righe:
        r = r.strip()
        if not r:
            continue
        if _NOTE_PDF.match(r):
            break
        m = _RIGA_PDF.match(r)
        if m:
            out.append([m.group(2), m.group(4).strip(), re.sub(r"\s+", "", m.group(3)), m.group(9).strip()])
        elif out and not _TESTATA_PDF.match(r):
            out[-1][3] = f"{out[-1][3]} {r}".strip()
    for x in out:
        x[1], x[3] = ripara(x[1]), ripara(x[3])
    return [x for x in out if x[3]]


def leggi_pdf(dati: bytes) -> list:
    from pypdf import PdfReader
    pagine = PdfReader(io.BytesIO(dati)).pages
    return leggi_testo_pdf("\n".join(p.extract_text() or "" for p in pagine).splitlines())


# ------------------------------------------------------------------ pagine e link


def trova_link(pagina_html: str, base: str, schema: str) -> str | None:
    for h in re.findall(r'href="([^"]+)"', pagina_html):
        if re.search(schema, urllib.parse.unquote(h), re.I):
            return urllib.parse.urljoin(base, html.unescape(h))
    return None


def data_del_link(url: str) -> str:
    """AAAA-MM-GG dalla data nel nome del file (es. …_24_11_2026_… o …_27_03_2026.pdf)."""
    m = re.search(r"(\d{2})_(\d{2})_(\d{4})", urllib.parse.unquote(url))
    return f"{m.group(3)}-{m.group(2)}-{m.group(1)}" if m else ""


def _scarica(url: str) -> bytes:
    for prova in range(2):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.read()
        except Exception:
            if prova == 1:
                raise
            time.sleep(5)
    raise RuntimeError("irraggiungibile")


def aggiorna(precedente: dict | None, scarica, oggi: str) -> tuple:
    """Nuovo contenuto del file e avvisi. scarica(url) -> bytes (si sostituisce nei test)."""
    prec = (precedente or {}).get("tabelle", {})
    pagine: dict = {}                                   # testo della pagina, oppure l'errore (ogni pagina si prova una volta)
    tabelle, avvisi = {}, []
    for tid, nome, pag, schema, formato in TABELLE:
        vecchia = prec.get(tid)
        try:
            if pag not in pagine:
                try:
                    pagine[pag] = scarica(pag).decode("utf-8", "replace")
                except Exception as e:
                    pagine[pag] = e
            if isinstance(pagine[pag], Exception):
                raise pagine[pag]
            url = trova_link(pagine[pag], pag, schema)
            if not url:
                raise ValueError("link al file non trovato nella pagina")
            if vecchia and vecchia.get("url") == url and vecchia.get("codici") and vecchia.get("v") == VERSIONE:
                tabelle[tid] = {**vecchia, "controllata": oggi}   # stesso file del giorno prima
                continue
            dati = scarica(url)
            righe = leggi_xlsx(dati) if formato == "xlsx" else leggi_pdf(dati)
            if not righe:
                raise ValueError("nessun codice letto")
            if vecchia and len(righe) < MIN_QUOTA * len(vecchia.get("codici", [])):
                raise ValueError(f"solo {len(righe)} codici contro {len(vecchia['codici'])} del giorno prima")
            tabelle[tid] = {"nome": nome, "url": url, "pagina": pag, "data": data_del_link(url),
                            "letta": oggi, "controllata": oggi, "v": VERSIONE, "codici": righe}
        except Exception as e:
            avvisi.append(f"{nome}: {e}")
            if vecchia:
                tabelle[tid] = vecchia
    return {"agg": oggi, "tabelle": tabelle}, avvisi


def leggi_file(p: Path) -> dict:
    return json.loads(gzip.decompress(base64.b64decode(p.read_bytes())).decode("utf-8"))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("archivio")
    ap.add_argument("--precedente")
    a = ap.parse_args(argv)
    precedente = None
    if a.precedente and Path(a.precedente).is_file():
        try:
            precedente = leggi_file(Path(a.precedente))
        except Exception as e:
            print(f"::warning::Tabelle codici tributo: file precedente illeggibile ({e})")
    dati, avvisi = aggiorna(precedente, _scarica, datetime.date.today().isoformat())
    for av in avvisi:
        print(f"::warning::Tabelle codici tributo - {av}")
    if not dati["tabelle"]:
        print("! nessuna tabella dei codici tributo disponibile: file non scritto")
        return 1
    raw = json.dumps(dati, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    dest = Path(a.archivio) / NOME_FILE
    dest.write_bytes(base64.b64encode(gzip.compress(raw, compresslevel=9, mtime=0)))
    for tid, t in dati["tabelle"].items():
        print(f"{tid}: {len(t['codici'])} codici (tabella del {t.get('data') or '?'}, letta il {t.get('letta')})")
    print(f"-> {dest}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
