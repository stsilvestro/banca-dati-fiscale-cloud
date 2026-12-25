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
PAG_INDICE = _TABELLE_PAG
PAG_ACCISE = _TABELLE_PAG + "/tabella-codici-tributo-accise-monopoli-altri-versamenti-non-ammessi-in-compensazione"
PAG_INPS = _TABELLE_PAG + "/tabelle-codici-inps-e-enti-previdenziali-ed-assicurativi"
PAG_ALTRI = PAG_INPS + "/altri-enti-previdenziali_assicurativi"

# id, nome mostrato sul sito, pagina, nome del file nel link (le date nel nome cambiano), formato, modello F24
TABELLE = [
    ("erel", "Codici tributo erariali e regionali", PAG_ERARIALI,
     r"TABELLA_EREL[^\"/]*codice_tributo\.xlsx", "xlsx", "F24"),
    ("elide", "Codici tributo F24 con elementi identificativi (F24 ELIDE)", PAG_ERARIALI,
     r"Tabella_versamenti_con_elementi_identificativi[^\"/]*codice_tributo\.xlsx", "xlsx", "F24 ELIDE"),
    ("36bis", "Codici tributo da controlli 36-bis/36-ter e tasse automobilistiche", PAG_ERARIALI,
     r"Tabella_TRIBUTI_36bis[^\"/]*\.xlsx", "xlsx", "F24"),
    ("locali", "Codici tributo IMU e altri tributi locali", PAG_LOCALI,
     r"Tabella_IMU[^\"/]*\.pdf", "pdf", "F24"),
    ("inps", "Causali contributo INPS (sezione INPS del modello F24)", PAG_INPS,
     r"Causali_INPS[^\"/]*\.xls/", "xls", "F24 sezione INPS"),
    ("accise", "Codici tributo F24 Accise/Monopoli e altri versamenti non ammessi in compensazione", PAG_ACCISE,
     r"TABELLA_ACCISE[^\"/]*\.xlsx", "xlsx", "F24 Accise"),
    ("ep", "Codici tributo e causali del modello F24 EP (enti pubblici)", PAG_INDICE,
     r"Tabella[+ _]codici[+ _]tributo[+ _]F24[+ _]?EP[^\"/]*\.pdf", "ep", "F24 EP"),
    ("casse", "Causali delle casse di previdenza e di altri enti (sezione «Altri enti previdenziali e assicurativi»)",
     PAG_ALTRI, None, "casse", "F24 sezione Altri enti"),
]
MIN_QUOTA = 0.7          # sotto il 70% delle righe del giorno prima la tabella nuova si scarta
VERSIONE = 2             # da aumentare quando cambia la lettura: le tabelle già lette si rileggono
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
    t = t.replace("\uffc2\uff96", " \u2013 ").replace("\xa0", " ")   # trattino salvato male (tabella accise)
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
                           "tipo": next((k for k, v in testa.items() if v.startswith("TIPO TRIBUTO")),
                                        next((k for k, v in testa.items() if v == "ENTE"), None)),   # tabella accise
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


# ------------------------------------------------------------------ causali INPS (vecchio formato .xls)

_CAUSALE = re.compile(r"^[A-Z0-9]{2,4}$")


def leggi_righe_inps(righe: list) -> list:
    """[[causale, "INPS", modalità, descrizione]] dalle righe della tabella delle causali INPS.
    Le celle con più causali («AF-CF», «DMDP-DMDD») danno una riga per causale; le righe finiscono alle NOTE."""
    righe = [[str(c).strip() for c in r] for r in righe]
    i_testa = next((i for i, r in enumerate(righe) if r and r[0].upper() == "CAUSALE"), None)
    if i_testa is None:
        raise ValueError("intestazione «Causale» non trovata")
    testa = [c.upper() for c in righe[i_testa]]
    i_des = next((i for i, c in enumerate(testa) if c.startswith("TIPO SOGGETTO")), 1)
    i_mod = next((i for i, c in enumerate(testa) if c.startswith("MODALIT")), None)
    out = []
    for r in righe[i_testa + 1:]:
        if not r or not r[0]:
            continue
        if r[0].upper() == "NOTE":
            break
        descr = ripara(r[i_des] if len(r) > i_des else "")
        mod = r[i_mod] if i_mod is not None and len(r) > i_mod else ""
        for c in r[0].split("-"):
            c = c.strip()
            if _CAUSALE.match(c) and descr:
                out.append([c, "INPS", mod if mod in ("D", "R", "E") else "", descr])
    return out


def leggi_xls_inps(dati: bytes) -> list:
    import xlrd                                   # solo dove si scarica (aggiorna.yml): requirements.txt
    foglio = xlrd.open_workbook(file_contents=dati).sheet_by_index(0)
    return leggi_righe_inps([foglio.row_values(i) for i in range(foglio.nrows)])


# ------------------------------------------------------------------ tabella del modello F24 EP (PDF)

# Il PDF è una tabella: ogni riga ha la sezione (es. «ERARIO (F)») a sinistra e le celle sono centrate in
# verticale sulla riga. Si leggono i pezzi di testo con la loro posizione (x, y) e si assegnano alle righe.
_EP_SEZIONE = re.compile(r"^(.+?)\s*\(([A-Z0-9])\)$")
_EP_CODICE = re.compile(r"^([0-9A-Z]{2,6})\s*(\(\*+\)|\*+)?\s*-?\s*(.*)$")
_EP_ASTERISCHI = {
    2: "indicare anche il «codice atto» reperibile nella comunicazione ricevuta",
    3: "indicare anche «codice ufficio» e «codice atto» reperibili nell'atto dell'Agenzia delle entrate",
    4: "indicare anche il codice dell'ufficio di riferimento dell'Agenzia delle entrate",
}
_EP_X_SEZ, _EP_X_COD, _EP_X_DES, _EP_X_FINE_DES = 100, 186, 186, 270
_EP_X_MOD = (650, 700)


def _celle_centrate(linee: list, righe_y: list) -> list:
    """Divide le linee di una colonna (dall'alto in basso) fra le righe della pagina: ogni riga riceve un
    gruppo di linee consecutive che la «copre» (cima sopra, fondo sotto la riga). Fra le divisioni possibili
    si sceglie quella con le celle più centrate sulla riga e i tagli negli spazi più larghi fra le linee.
    Ogni riga deve avere almeno una linea e tutte le linee devono andare a una riga, altrimenti ValueError."""
    L = sorted(linee, key=lambda s: (-s[1], s[0]))
    ys = sorted({round(s[1], 1) for s in L}, reverse=True)          # linee alla stessa altezza vanno insieme
    n, m = len(ys), len(righe_y)
    if m == 0:
        return []
    INF = float("inf")
    # costo[j][k]: righe 0..j-1 sistemate con le altezze 0..k-1
    costo = [[INF] * (n + 1) for _ in range(m + 1)]
    da = [[0] * (n + 1) for _ in range(m + 1)]
    costo[0][0] = 0.0
    for j, y in enumerate(righe_y, 1):
        for k in range(1, n + 1):
            fondo = ys[k - 1]
            if fondo > y + 2 or y - fondo > 80:
                continue
            spazio = (fondo - ys[k]) if k < n else 0.0
            for i in range(k - 1, -1, -1):
                cima = ys[i]
                if cima - y > 80:
                    break
                if cima < y - 2 or costo[j - 1][i] == INF:
                    continue
                c = costo[j - 1][i] + abs(cima + fondo - 2 * y) - spazio
                if c < costo[j][k]:
                    costo[j][k], da[j][k] = c, i
    if costo[m][n] == INF:
        raise ValueError("linee non divisibili fra le righe")
    tagli, k = [], n
    for j in range(m, 0, -1):
        tagli.append((da[j][k], k))
        k = da[j][k]
    celle = []
    for i, k in reversed(tagli):
        quote = set(ys[i:k])
        celle.append([s for s in L if round(s[1], 1) in quote])
    return celle


def leggi_segmenti_ep(pagine: list) -> list:
    """[[codice, sezione, modalità, descrizione(, nota)]] dai pezzi di testo (x, y, testo) di ogni pagina.
    Se una riga resta senza codice o descrizione, si ferma con errore (meglio la tabella di ieri che una sbagliata)."""
    out, problemi = [], []
    for n, seg in enumerate(pagine, 1):
        testa = [s[1] for s in seg if s[0] < _EP_X_SEZ and s[2].startswith(("Sezione", "1 byte", "lettera/numero"))]
        limite = min(testa) - 2 if testa else 10 ** 6            # sotto l'intestazione della tabella
        seg = [s for s in seg if s[1] < limite]
        sinistra = [s for s in seg if s[0] < _EP_X_SEZ]
        mod = [s for s in seg if _EP_X_MOD[0] <= s[0] < _EP_X_MOD[1] and s[2] in ("D", "R", "E")]
        sez = []
        for s in sinistra:
            if not _EP_SEZIONE.match(s[2]):
                continue
            # sezione su due linee («CONTRIBUTI FONDI» / «PENSIONE T.AA. (W)»): si unisce la linea sopra
            sopra = [t for t in sinistra if 0 < t[1] - s[1] < 9 and not _EP_SEZIONE.match(t[2])]
            nome = (sopra[0][2] + " " + s[2]) if sopra else s[2]
            # la riga è all'altezza della modalità (D/R/E), se c'è; altrimenti a quella della sezione
            m = min(mod, key=lambda t: abs(t[1] - s[1]), default=None)
            y = m[1] if m and abs(m[1] - s[1]) < 6 else s[1]
            sez.append((s[0], y, nome))
        sez.sort(key=lambda s: -s[1])
        if not sez:
            continue
        righe_y = [s[1] for s in sez]
        fine = righe_y[-1] - 80                                  # note in fondo all'ultima pagina: escluse
        cod = [s for s in seg if _EP_X_SEZ <= s[0] < _EP_X_COD and s[1] > fine]
        des = [s for s in seg if _EP_X_DES <= s[0] < _EP_X_FINE_DES and s[1] > fine]
        try:
            celle_cod = _celle_centrate(cod, righe_y)
            celle_des = _celle_centrate(des, righe_y)
        except ValueError as e:
            problemi.append(f"pag. {n}: {e}")
            continue
        for s, cc, cd in zip(sez, celle_cod, celle_des):
            testo_cod = " ".join(x[2] for x in cc)
            m = _EP_CODICE.match(testo_cod)
            descr = ripara(" ".join(x[2] for x in cd))
            if not m or not descr:
                problemi.append(f"pag. {n}: riga senza codice o descrizione ({testo_cod!r}, {descr[:30]!r})")
                continue
            codice, stelle, resto = m.group(1), m.group(2) or "", ripara(m.group(3))
            note = [resto] if resto else []
            if stelle.count("*") in _EP_ASTERISCHI:
                note.append(_EP_ASTERISCHI[stelle.count("*")])
            mm = next((x[2] for x in mod if abs(x[1] - s[1]) < 2), "")
            riga = [codice, _EP_SEZIONE.match(s[2]).group(1).strip(), mm, descr]
            if note:
                riga.append("; ".join(note))
            out.append(riga)
    if problemi:
        raise ValueError(f"{len(problemi)} righe non lette: " + "; ".join(problemi[:3]))
    return out


def leggi_pdf_ep(dati: bytes) -> list:
    from pypdf import PdfReader
    pagine = []
    for p in PdfReader(io.BytesIO(dati)).pages:
        seg = []

        def vedi(testo, cm, tm, *_):
            if testo.strip():
                seg.append((tm[4] * cm[0] + cm[4], tm[5] * cm[3] + cm[5], testo.strip()))
        p.extract_text(visitor_text=vedi)
        pagine.append(seg)
    return leggi_segmenti_ep(pagine)



# ------------------------------------------------------------------ causali delle casse e di altri enti (xls e pdf)

# id, ente, codice ente (dalla tabella «Codici altri enti» dell'Agenzia), nome del file nel link, formato,
# forma dei codici, pagina che contiene il link
_P_ENPALS = PAG_ALTRI + "/enpals"
ENTI_CASSE = [
    ("enpaia", "ENPAIA", "0014", r"Causali_ENPAIA[^\"/]*\.xls/", "xls", r"E\d{3}", PAG_ALTRI),
    ("enpals", "ENPALS", "0001", r"Causali_contributo_ENPALS[^\"/]*\.pdf", "pdf", r"[A-Z]{4}", _P_ENPALS),
    ("enpacl", "ENPACL", "0006", r"Causali[+_]ENPACL[^\"/]*\.pdf", "pdf", r"E\d{3}", PAG_ALTRI),
    ("enpap", "ENPAP", "0007", r"Causali_ENPAP[^\"/]*\.pdf", "pdf", r"E[A-Z0-9]{3}", PAG_ALTRI),
    ("epap", "EPAP", "0008", r"Causali[+_]EPAP[^\"/]*\.pdf", "pdf", r"E\d{3}", PAG_ALTRI),
    ("eppi", "EPPI", "0009", r"Causali_EPPI[^\"/]*\.xls/", "xls", r"E\d{3}", PAG_ALTRI),
    ("cnpr", "CNPR", "0010", r"Causali[+_]CNPR[^\"/]*\.pdf", "pdf", r"E\d{3}", PAG_ALTRI),
    ("inarcassa", "INARCASSA", "0011", r"Causali_INARCASSA[^\"/]*\.xls/", "xls", r"E\d{3}", PAG_ALTRI),
    ("enpab", "ENPAB", "0012", r"Causali_ENPAB[^\"/]*\.pdf", "pdf", r"E\d{3}", PAG_ALTRI),
    ("forense", "Cassa Forense", "0013", r"Causali_CASSA_FORENSE[^\"/]*\.pdf", "pdf", r"E\d{3}", PAG_ALTRI),
    ("cnpadc", "CNPADC - dottori commercialisti", "0015", r"Causali_CNPADC[^\"/]*\.pdf", "pdf", r"E\d{3}", PAG_ALTRI),
]
# dove, nei file in PDF, finisce la descrizione e comincia la colonna dei periodi di riferimento
_FINE_DESCR = re.compile(r"\s*(?:Formato\s|MM/AAAA|=\s*01/AAAA|Valorizzato)")


def leggi_righe_causali_xls(righe: list, ente: str, cod_ente: str, rx: str) -> list:
    """[[causale, «ente (codice ente NNNN)», «», descrizione]] dalle righe di una tabella in Excel (colonne Codice, Descrizione)."""
    righe = [[str(c).strip() for c in r] for r in righe]
    i = next((n for n, r in enumerate(righe) if r and r[0].lower() == "codice"), None)
    if i is None:
        raise ValueError("intestazione «Codice» non trovata")
    des = next((k for k, c in enumerate(righe[i]) if c.lower().startswith("descrizione")), 1)
    out = []
    for r in righe[i + 1:]:
        if not r or not r[0]:
            break
        d = ripara(r[des] if len(r) > des else "")
        if not re.fullmatch(rx, r[0]) or not d:
            raise ValueError(f"riga non leggibile ({r[0]!r})")
        out.append([r[0], f"{ente} (codice ente {cod_ente})", "", d])
    return out


def leggi_righe_causali_pdf(linee: list, ente: str, cod_ente: str, rx: str) -> list:
    """Come sopra, dal testo di un PDF: una causale comincia a inizio linea, la descrizione può occupare più linee
    e finisce dove comincia la colonna dei periodi («Formato MMAAAA…», «MM/AAAA…»)."""
    inizio = next((n for n, l in enumerate(linee) if l.strip().lower().startswith("codice")), None)
    if inizio is None:
        raise ValueError("intestazione «Codice» non trovata")
    voci, chiusa = [], True
    for l in linee[inizio + 1:]:
        m = re.match(rf"^({rx})(?:\s+(.*))?$", l.strip())
        if m:
            voci.append([m.group(1), m.group(2) or ""])
            chiusa = False
        elif voci and not chiusa:
            voci[-1][1] += " " + l.strip()
        else:
            continue
        taglio = _FINE_DESCR.search(voci[-1][1])
        if taglio:
            voci[-1][1] = voci[-1][1][:taglio.start()]
            chiusa = True
    out = []
    for c, d in voci:
        d = ripara(d)
        if not d:
            raise ValueError(f"causale {c} senza descrizione")
        out.append([c, f"{ente} (codice ente {cod_ente})", "", d])
    if len({r[0] for r in out}) != len(out):
        raise ValueError("causali ripetute: tabella letta male")
    return out


def _leggi_xls_righe(dati: bytes) -> list:
    import xlrd                                   # solo dove si scarica (aggiorna.yml): requirements.txt
    f = xlrd.open_workbook(file_contents=dati).sheet_by_index(0)
    return [f.row_values(i) for i in range(f.nrows)]


def _leggi_pdf_linee(dati: bytes) -> list:
    from pypdf import PdfReader
    return [l for p in PdfReader(io.BytesIO(dati)).pages for l in (p.extract_text() or "").splitlines()]


def leggi_casse(trovati: list, scarica, vecchie: list) -> tuple:
    """(righe, problemi). trovati = [(riga di ENTI_CASSE, link o None)]. Se un ente non si legge restano le sue righe del
    giorno prima (vecchie), se ce n'erano; gli altri enti si aggiornano comunque."""
    righe, problemi = [], []
    for (eid, ente, cod, _s, fmt, rx, _p), url in trovati:
        tipo = f"{ente} (codice ente {cod})"
        try:
            if not url:
                raise ValueError("link al file non trovato")
            dati = scarica(url)
            r = (leggi_righe_causali_xls(_leggi_xls_righe(dati), ente, cod, rx) if fmt == "xls"
                 else leggi_righe_causali_pdf(_leggi_pdf_linee(dati), ente, cod, rx))
            if not r:
                raise ValueError("nessuna causale letta")
            d = data_del_link(url)
            if d:
                r = [x + [f"tabella dell'ente aggiornata al {d[8:]}/{d[5:7]}/{d[:4]}"] for x in r]
            righe += r
        except Exception as e:
            problemi.append(f"{ente}: {e}")
            righe += [x for x in vecchie if x[1] == tipo]
    return righe, problemi


# ------------------------------------------------------------------ pagine e link


def trova_link(pagina_html: str, base: str, schema: str) -> str | None:
    for h in re.findall(r'href="([^"]+)"', pagina_html):
        if re.search(schema, urllib.parse.unquote(h), re.I):
            return urllib.parse.urljoin(base, html.unescape(h))
    return None


_MESI = ["gennaio", "febbraio", "marzo", "aprile", "maggio", "giugno", "luglio", "agosto",
         "settembre", "ottobre", "novembre", "dicembre"]


def data_del_link(url: str) -> str:
    """AAAA-MM-GG dalla data nel nome del file (es. …_24_11_2026_…, …_27_03_2026.pdf, …al+1+ottobre+2026.pdf)."""
    nome = urllib.parse.unquote(url)
    m = re.search(r"(\d{2})_(\d{2})_(\d{4})", nome)
    if m:
        return f"{m.group(3)}-{m.group(2)}-{m.group(1)}"
    m = re.search(r"(?i)\b(\d{1,2})[+ _](" + "|".join(_MESI) + r")[+ _](\d{4})", nome)
    if m:
        return f"{m.group(3)}-{_MESI.index(m.group(2).lower()) + 1:02d}-{int(m.group(1)):02d}"
    return ""


_LETTORI = {"xlsx": lambda d: leggi_xlsx(d), "pdf": lambda d: leggi_pdf(d),
            "xls": lambda d: leggi_xls_inps(d), "ep": lambda d: leggi_pdf_ep(d)}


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
    for tid, nome, pag, schema, formato, modello in TABELLE:
        vecchia = prec.get(tid)
        try:
            if pag not in pagine:
                try:
                    pagine[pag] = scarica(pag).decode("utf-8", "replace")
                except Exception as e:
                    pagine[pag] = e
            if isinstance(pagine[pag], Exception):
                raise pagine[pag]
            if formato == "casse":
                trovati = []
                for ente in ENTI_CASSE:
                    pg = ente[6]
                    if pg not in pagine:
                        try:
                            pagine[pg] = scarica(pg).decode("utf-8", "replace")
                        except Exception as e:
                            pagine[pg] = e
                    trovati.append((ente, None if isinstance(pagine[pg], Exception) else trova_link(pagine[pg], pg, ente[3])))
                url = "|".join(u or "-" for _, u in trovati)
                if all(u is None for _, u in trovati):
                    raise ValueError("nessun link ai file delle casse trovato")
            else:
                url = trova_link(pagine[pag], pag, schema)
                if not url:
                    raise ValueError("link al file non trovato nella pagina")
            if vecchia and vecchia.get("url") == url and vecchia.get("codici") and vecchia.get("v") == VERSIONE:
                tabelle[tid] = {**vecchia, "controllata": oggi}   # stesso file del giorno prima
                continue
            if formato == "casse":
                righe, problemi = leggi_casse(trovati, scarica, (vecchia or {}).get("codici", []))
                avvisi += [f"{nome}: {p}" for p in problemi]
                if problemi:
                    url += "|incompleta"                  # così domani si riprova a leggere anche l'ente che non si è letto
            else:
                dati = scarica(url)
                righe = _LETTORI[formato](dati)
            if not righe:
                raise ValueError("nessun codice letto")
            if vecchia and len(righe) < MIN_QUOTA * len(vecchia.get("codici", [])):
                raise ValueError(f"solo {len(righe)} codici contro {len(vecchia['codici'])} del giorno prima")
            data_tabella = data_del_link(url)
            if formato == "casse":
                gen = trova_link(pagine[pag], pag, r"Codici_ALTRI_ENTI[^\"/]*\.pdf") if not isinstance(pagine[pag], Exception) else None
                data_tabella = data_del_link(gen) if gen else max((data_del_link(u or "") for _, u in trovati), default="")
            tabelle[tid] = {"nome": nome, "modello": modello, "url": url, "pagina": pag, "data": data_tabella,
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
