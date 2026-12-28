#!/usr/bin/env python3
"""Banca dati fiscale locale: scarica prassi dell'Agenzia delle Entrate e norme da
Normattiva, le indicizza in SQLite FTS5 e permette ricerche con citazione della fonte.

Uso:
  python bdf.py scarica --sezioni circolari,risoluzioni --anni 2024-2026
  python bdf.py legge --urn "urn:nir:stato:legge:2000-07-27;212" --nome "Statuto del contribuente"
  python bdf.py leggi-base
  python bdf.py cerca "abuso del diritto" --tipo circolare --n 10
  python bdf.py mostra 123            (testo completo di un frammento)
  python bdf.py documento 45          (metadati e frammenti di un documento)
  python bdf.py stato

Cartella dati: --dir, oppure variabile BANCA_DATI_FISCALE, oppure ~/Documents/BancaDatiFiscale
"""
from __future__ import annotations

import argparse
import hashlib
import html
import http.cookiejar
import io
import json
import os
import re
import sqlite3
import sys
import time
import urllib.parse
import urllib.request
from collections import deque
from datetime import datetime
from html.parser import HTMLParser
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
except Exception:
    pass

AE = "https://www.agenziaentrate.gov.it"
NORMATTIVA = "https://www.normattiva.it"
UA = "Mozilla/5.0 (compatible; BancaDatiFiscale/1.0; uso professionale)"
PAUSA = 1.0  # secondi tra le richieste, per non sovraccaricare i siti

SEZIONI = {
    "circolari": ("circolare", [
        "/portale/normativa-e-prassi/circolari",
        "/portale/web/guest/normativa-e-prassi/circolari/archivio-circolari",
    ]),
    "risoluzioni": ("risoluzione", [
        "/portale/normativa-e-prassi/risoluzioni",
        "/portale/normativa-e-prassi/risoluzioni/archivio-risoluzioni",
    ]),
    "interpelli": ("risposta-interpello", [
        "/portale/normativa-e-prassi/risposte-agli-interpelli/interpelli",
        "/portale/normativa-e-prassi/risposte-agli-interpelli/interpelli/archivio-interpelli",
    ]),
    "principi": ("principio-di-diritto", [
        "/portale/normativa-e-prassi/risposte-agli-interpelli/principi-di-diritto",
        "/portale/normativa-e-prassi/risposte-agli-interpelli/principi-di-diritto/archivio-principi-di-diritto",
    ]),
    "consulenza": ("consulenza-giuridica", [
        "/portale/normativa-e-prassi/risposte-agli-interpelli/risposte-alle-istanze-di-consulenza-giuridica",
        "/portale/normativa-e-prassi/risposte-agli-interpelli/risposte-alle-istanze-di-consulenza-giuridica/"
        "archivio-risposte-alle-istanze-di-consulenza-giuridica",
    ]),
    "provvedimenti": ("provvedimento", [
        "/portale/normativa-e-prassi/provvedimenti",
        "/portale/web/guest/archivio/normativa-prassi-archivio-documentazione/provvedimenti/provvedimenti-soggetti",
    ]),
}

PAROLA_SEZIONE = {"circolari": "circolar", "risoluzioni": "risoluz", "interpelli": "interpell",
                  "principi": "principi", "consulenza": "consulenza", "provvedimenti": "provvediment"}

# Norme fiscali fondamentali (URN Normattiva)
LEGGI_BASE = [
    ("TUIR - DPR 917/1986", "urn:nir:stato:decreto.del.presidente.della.repubblica:1986-12-22;917"),
    ("IVA - DPR 633/1972", "urn:nir:stato:decreto.del.presidente.della.repubblica:1972-10-26;633"),
    ("Accertamento - DPR 600/1973", "urn:nir:stato:decreto.del.presidente.della.repubblica:1973-09-29;600"),
    ("Riscossione - DPR 602/1973", "urn:nir:stato:decreto.del.presidente.della.repubblica:1973-09-29;602"),
    ("Imposta di registro - DPR 131/1986", "urn:nir:stato:decreto.del.presidente.della.repubblica:1986-04-26;131"),
    ("Statuto del contribuente - L. 212/2000", "urn:nir:stato:legge:2000-07-27;212"),
    ("Sanzioni tributarie non penali - D.Lgs. 471/1997", "urn:nir:stato:decreto.legislativo:1997-12-18;471"),
    ("Sanzioni amministrative tributarie - D.Lgs. 472/1997", "urn:nir:stato:decreto.legislativo:1997-12-18;472"),
    ("Reati tributari - D.Lgs. 74/2000", "urn:nir:stato:decreto.legislativo:2000-03-10;74"),
    ("Processo tributario - D.Lgs. 546/1992", "urn:nir:stato:decreto.legislativo:1992-12-31;546"),
    ("Versamenti e compensazioni - D.Lgs. 241/1997", "urn:nir:stato:decreto.legislativo:1997-07-09;241"),
    ("IRAP - D.Lgs. 446/1997", "urn:nir:stato:decreto.legislativo:1997-12-15;446"),
    ("Regime forfettario e altro - L. 190/2014", "urn:nir:stato:legge:2014-12-23;190"),
    ("Accertamento con adesione - D.Lgs. 218/1997", "urn:nir:stato:decreto.legislativo:1997-06-19;218"),
    ("Codice della crisi d'impresa - D.Lgs. 14/2019", "urn:nir:stato:decreto.legislativo:2019-01-12;14"),
    # area CAF e prestazioni INPS
    ("ISEE - DPCM 159/2013", "urn:nir:presidente.consiglio.ministri:decreto:2013-12-05;159"),
    ("Assegno unico e universale - D.Lgs. 230/2021", "urn:nir:stato:decreto.legislativo:2021-12-29;230"),
    ("Assegno per il nucleo familiare - DL 69/1988", "urn:nir:stato:decreto.legge:1988-03-13;69"),
    ("Tributi locali (ICI) - D.Lgs. 504/1992", "urn:nir:stato:decreto.legislativo:1992-12-30;504"),
    ("SUAP - DPR 160/2010", "urn:nir:stato:decreto.del.presidente.della.repubblica:2010-09-07;160"),
    # riscossione, definizioni agevolate e condoni (le leggi di bilancio e la riforma della riscossione
    # arrivano dalle collezioni Normattiva)
    ("Rottamazione - DL 193/2016", "urn:nir:stato:decreto.legge:2016-10-22;193"),
    ("Rottamazione-bis - DL 148/2017", "urn:nir:stato:decreto.legge:2017-10-16;148"),
    ("Pace fiscale e rottamazione-ter - DL 119/2018", "urn:nir:stato:decreto.legge:2018-10-23;119"),
    ("Stralcio fino a 5.000 euro - DL 41/2021", "urn:nir:stato:decreto.legge:2021-03-22;41"),
    ("Tregua fiscale, proroghe - DL 51/2023", "urn:nir:stato:decreto.legge:2023-05-10;51"),
    ("Decreto alluvione - DL 61/2023", "urn:nir:stato:decreto.legge:2023-06-01;61"),
    ("Rottamazione-quinquies enti territoriali - DL 38/2026", "urn:nir:stato:decreto.legge:2026-03-27;38"),
    ("Condono edilizio - L. 47/1985", "urn:nir:stato:legge:1985-02-28;47"),
    ("Terzo condono edilizio - DL 269/2003", "urn:nir:stato:decreto.legge:2003-09-30;269"),
    ("Salva casa - DL 69/2024", "urn:nir:stato:decreto.legge:2024-05-29;69"),
    # testi unici della riforma fiscale (si applicano dal 1° gennaio 2027): arrivano anche dalla collezione
    # "Testi Unici", ma lì un atto già presente non si riscarica; qui si aggiornano ogni notte
    ("Testo unico sanzioni tributarie amministrative e penali - D.Lgs. 173/2024", "urn:nir:stato:decreto.legislativo:2024-11-05;173"),
    ("Testo unico tributi erariali minori - D.Lgs. 174/2024", "urn:nir:stato:decreto.legislativo:2024-11-05;174"),
    ("Testo unico giustizia tributaria (processo tributario) - D.Lgs. 175/2024", "urn:nir:stato:decreto.legislativo:2024-11-14;175"),
    ("Testo unico versamenti e riscossione - D.Lgs. 33/2025", "urn:nir:stato:decreto.legislativo:2025-03-24;33"),
    ("Testo unico imposta di registro e altri tributi indiretti - D.Lgs. 123/2025", "urn:nir:stato:decreto.legislativo:2025-08-01;123"),
    ("Testo unico IVA (imposta sul valore aggiunto) - D.Lgs. 10/2026", "urn:nir:stato:decreto.legislativo:2026-01-19;10"),
    ("Testo unico imposte sui redditi - D.Lgs. 117/2026", "urn:nir:stato:decreto.legislativo:2026-06-19;117"),
    ("Testo unico adempimenti e accertamento - D.Lgs. 141/2026", "urn:nir:stato:decreto.legislativo:2026-08-05;141"),
]


# --------------------------------------------------------------------------- rete
class Rete:
    def __init__(self):
        self.cj = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.cj))
        self.ultima = 0.0

    def get(self, url: str, tentativi: int = 3) -> bytes:
        for n in range(tentativi):
            attesa = PAUSA - (time.time() - self.ultima)
            if attesa > 0:
                time.sleep(attesa)
            self.ultima = time.time()
            try:
                req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "it-IT,it"})
                with self.opener.open(req, timeout=90) as r:
                    return r.read()
            except Exception as e:  # noqa: BLE001
                if n == tentativi - 1:
                    raise
                print(f"  ! errore ({e}), riprovo...", file=sys.stderr)
                time.sleep(3 * (n + 1))
        raise RuntimeError("irraggiungibile")


# ----------------------------------------------------------------------- database
SCHEMA = """
CREATE TABLE IF NOT EXISTS documenti (
  id INTEGER PRIMARY KEY,
  tipo TEXT, titolo TEXT, oggetto TEXT, data TEXT, anno INTEGER,
  url TEXT UNIQUE, file TEXT, fonte TEXT, scaricato_il TEXT, pagine INTEGER, note TEXT
);
CREATE VIRTUAL TABLE IF NOT EXISTS frammenti USING fts5(
  testo, titolo, doc_id UNINDEXED, posizione UNINDEXED,
  tokenize = 'unicode61 remove_diacritics 2'
);
"""


def cartella_dati(arg: str | None) -> Path:
    d = arg or os.environ.get("BANCA_DATI_FISCALE") or str(Path.home() / "Documents" / "BancaDatiFiscale")
    p = Path(d).expanduser().resolve()
    p.mkdir(parents=True, exist_ok=True)
    return p


def apri_db(base: Path) -> sqlite3.Connection:
    db = sqlite3.connect(base / "indice.sqlite", timeout=300)
    # WAL: download e compressione possono lavorare insieme senza bloccarsi
    db.execute("PRAGMA journal_mode=WAL")
    db.executescript(SCHEMA)
    return db


def url_chiave(url: str) -> str:
    """URL senza parametro ?t= (timestamp che cambia)."""
    return url.split("?")[0]


def nome_file(s: str, maxlen: int = 120) -> str:
    s = re.sub(r"[^\w\s.-]", "", s, flags=re.UNICODE)
    s = re.sub(r"\s+", "_", s.strip())
    return (s[:maxlen] or "documento").strip("._")


# -------------------------------------------------------------------- parser AdE
class ParserAdE(HTMLParser):
    """Estrae i blocchi <div class="indcart_gn"> (elenchi di documenti/cartelle) e tutti i link PDF."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.blocchi: list[dict] = []
        self.pdf_pagina: list[tuple[str, str]] = []
        self.titolo_pagina = ""
        self._in_title = False
        self._depth = 0          # profondità div dentro un blocco
        self._blocco = None
        self._in_strong = False
        self._link = None        # [href, testo]

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "title":
            self._in_title = True
        if tag == "div":
            if self._blocco is not None:
                self._depth += 1
            elif "indcart_gn" in (a.get("class") or "").split():
                self._blocco = {"strong": "", "links": [], "testo": ""}
                self._depth = 1
        if tag == "strong" and self._blocco is not None:
            self._in_strong = True
        if tag == "a" and a.get("href"):
            self._link = [a["href"], ""]

    def handle_endtag(self, tag):
        if tag == "title":
            self._in_title = False
        if tag == "strong":
            self._in_strong = False
        if tag == "a" and self._link is not None:
            href, testo = self._link[0], " ".join(self._link[1].split())
            if self._blocco is not None:
                self._blocco["links"].append((href, testo))
            if ".pdf" in href.lower():
                self.pdf_pagina.append((href, testo))
            self._link = None
        if tag == "div" and self._blocco is not None:
            self._depth -= 1
            if self._depth == 0:
                self._blocco["strong"] = " ".join(self._blocco["strong"].split())
                self._blocco["testo"] = " ".join(self._blocco["testo"].split())
                self.blocchi.append(self._blocco)
                self._blocco = None

    def handle_data(self, data):
        if self._in_title:
            self.titolo_pagina += data
        if self._blocco is not None:
            self._blocco["testo"] += data
            if self._in_strong:
                self._blocco["strong"] += data
        if self._link is not None:
            self._link[1] += data


RE_DATA = re.compile(r"(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{4})")
MESI = {m: i for i, m in enumerate(["gennaio", "febbraio", "marzo", "aprile", "maggio", "giugno", "luglio",
                                    "agosto", "settembre", "ottobre", "novembre", "dicembre"], 1)}
RE_DATA_LETTERE = re.compile(r"(\d{1,2})\s+(" + "|".join(MESI) + r")\s+(\d{4})", re.I)
RE_ANNO = re.compile(r"(?<!\d)(19[89]\d|20[0-4]\d)(?!\d)")


def estrai_data(s: str) -> str | None:
    m = RE_DATA.search(s)
    if m:
        g, me, a = m.groups()
        return f"{a}-{int(me):02d}-{int(g):02d}"
    m = RE_DATA_LETTERE.search(s)
    if m:
        g, me, a = m.groups()
        return f"{a}-{MESI[me.lower()]:02d}-{int(g):02d}"
    return None


def data_compatta(url: str) -> str | None:
    """Data GGMMAAAA attaccata nel nome del file (es. 'Territorio+15022012_Allegato')."""
    parti = [p for p in url.split("?")[0].split("/") if p]
    nome = urllib.parse.unquote_plus(next((p for p in reversed(parti) if p.lower().endswith(".pdf")), parti[-1]))
    for g, me, a in re.findall(r"(?<!\d)(\d{2})(\d{2})((?:19|20)\d{2})(?!\d)", nome):
        if 1 <= int(g) <= 31 and 1 <= int(me) <= 12:
            return f"{a}-{me}-{g}"
    return None


def titolo_da_url(url: str) -> str:
    """Titolo leggibile dal nome del PDF, per i documenti pubblicati senza titolo (es. allegati ex Territorio)."""
    parti = [p for p in url.split("?")[0].split("/") if p]
    nome = next((p for p in reversed(parti) if p.lower().endswith(".pdf")), parti[-1])
    nome = urllib.parse.unquote_plus(nome)[:-4] if nome.lower().endswith(".pdf") else urllib.parse.unquote_plus(nome)
    nome = re.sub(r"(?<!\d)(\d{2})(\d{2})((?:19|20)\d{2})(?!\d)", r"\1/\2/\3", nome)
    return re.sub(r"\s+", " ", nome.replace("_", " - ")).strip()


def anni_in(s: str) -> set[int]:
    return {int(x) for x in RE_ANNO.findall(s)}


def is_pdf(href: str) -> bool:
    h = href.lower()
    return ".pdf" in h


def is_ae_pagina(url: str) -> bool:
    p = urllib.parse.urlparse(url)
    return p.netloc.endswith("agenziaentrate.gov.it") and p.path.startswith("/portale") and "/documents/" not in p.path


# ------------------------------------------------------------ compressione PDF
# Riduce i font TrueType incorporati per intero ai soli glifi usati ("subsetting").
# Il risultato viene accettato solo se testo estratto e pagine renderizzate sono identici.

def _chiave(o):
    ir = getattr(o, "indirect_reference", None)
    return (ir.idnum, ir.generation) if ir is not None else id(o)


def _font_dicts(writer):
    visti = set()

    def da_risorse(res):
        if not res:
            return
        res = res.get_object()
        for v in (res.get("/Font") or {}).values():
            o = v.get_object()
            if _chiave(o) not in visti:
                visti.add(_chiave(o))
                yield o
        for v in (res.get("/XObject") or {}).values():
            o = v.get_object()
            if o.get("/Subtype") == "/Form" and _chiave(o) not in visti:
                visti.add(_chiave(o))
                yield from da_risorse(o.get("/Resources"))
    for pg in writer.pages:
        yield from da_risorse(pg.get("/Resources"))


def _gid_dal_contenuto(writer):
    """Per ogni font Type0, i codici a 2 byte usati negli operatori di testo."""
    from pypdf.generic import ContentStream
    usati: dict = {}
    fatti = set()

    def scan(contenuto, risorse):
        if risorse is None:
            return
        risorse = risorse.get_object()
        fonts = {k: v.get_object() for k, v in (risorse.get("/Font") or {}).items()}
        corrente = None
        for operandi, op in ContentStream(contenuto, writer).operations:
            if op == b"Tf":
                corrente = fonts.get(operandi[0])
            elif op in (b"Tj", b"TJ", b"'", b'"') and corrente is not None and corrente.get("/Subtype") == "/Type0":
                s = usati.setdefault(_chiave(corrente), set())
                for x in (operandi[0] if op == b"TJ" else [operandi[-1]]):
                    if hasattr(x, "original_bytes"):
                        b = x.original_bytes
                    elif isinstance(x, bytes):
                        b = x
                    elif isinstance(x, str):
                        b = x.encode("latin1", "ignore")
                    else:
                        continue
                    s.update(int.from_bytes(b[i:i + 2], "big") for i in range(0, len(b) - 1, 2))
        for v in (risorse.get("/XObject") or {}).values():
            o = v.get_object()
            if o.get("/Subtype") == "/Form" and _chiave(o) not in fatti:
                fatti.add(_chiave(o))
                scan(o, o.get("/Resources"))

    for pg in writer.pages:
        c = pg.get_contents()
        if c is not None:
            scan(c, pg.get("/Resources"))
    return usati


def _unicode_da_codici(font):
    from fontTools import agl
    from pypdf.generic import DictionaryObject
    first, last = int(font.get("/FirstChar", 0)), int(font.get("/LastChar", 255))
    diff = {}
    enc = font.get("/Encoding")
    enc = enc.get_object() if enc is not None else None
    if isinstance(enc, DictionaryObject) and "/Differences" in enc:
        cod = 0
        for x in enc["/Differences"]:
            if isinstance(x, int) or hasattr(x, "as_numeric"):
                cod = int(x)
            else:
                diff[cod] = str(x)[1:]
                cod += 1
    uni, nomi = set(), set()
    for c in range(first, last + 1):
        if c in diff:
            nomi.add(diff[c])
            u = agl.toUnicode(diff[c])
            uni.update(ord(ch) for ch in (u or ""))
        else:
            try:
                uni.add(ord(bytes([c]).decode("cp1252")))
            except UnicodeDecodeError:
                uni.add(c)
    return uni, nomi


def _subset(dati_font, unicodes=None, glifi=None, gids=None):
    import logging
    from fontTools import subset
    from fontTools.ttLib import TTFont
    logging.getLogger("fontTools").setLevel(logging.ERROR)
    f = TTFont(io.BytesIO(dati_font))
    opt = subset.Options()
    opt.notdef_outline = True
    opt.name_IDs = ["*"]
    opt.name_languages = ["*"]
    opt.legacy_cmap = True
    opt.symbol_cmap = True
    opt.layout_features = []
    opt.glyph_names = True
    opt.hinting = True
    opt.recalc_bounds = False
    opt.drop_tables += ["DSIG"]
    s = subset.Subsetter(opt)
    if gids is not None:
        opt.retain_gids = True
        s.populate(gids=sorted(g for g in gids if g < f["maxp"].numGlyphs))
    else:
        s.populate(unicodes=unicodes, glyphs=[n for n in glifi if n in f.getGlyphOrder()])
    s.subset(f)
    out = io.BytesIO()
    f.save(out)
    return out.getvalue()


def _riduci_font(dati: bytes) -> tuple[bytes, int]:
    from pypdf import PdfWriter
    from pypdf.generic import NameObject, NumberObject
    w = PdfWriter(clone_from=io.BytesIO(dati))
    usati = _gid_dal_contenuto(w)
    n = 0
    for font in _font_dicts(w):
        base = str(font.get("/BaseFont", ""))
        if len(base) > 8 and base[7] == "+":
            continue  # già ridotto
        st = font.get("/Subtype")
        if st == "/Type0":
            df = font["/DescendantFonts"][0].get_object()
            if df.get("/Subtype") != "/CIDFontType2" or str(df.get("/CIDToGIDMap", "/Identity")) != "/Identity":
                continue
            fd, gids = df.get("/FontDescriptor"), usati.get(_chiave(font))
            if fd is None or not gids:
                continue
            ff = fd.get_object().get("/FontFile2")
            fare = lambda orig, g=gids: _subset(orig, gids=g | {0})  # noqa: E731
        elif st == "/TrueType":
            fd = font.get("/FontDescriptor")
            if fd is None or int(fd.get_object().get("/Flags", 32)) & 4:
                continue  # font simbolici: non toccare
            ff = fd.get_object().get("/FontFile2")
            uni, nomi = _unicode_da_codici(font)
            fare = lambda orig, u=uni, nm=nomi: _subset(orig, unicodes=u, glifi=nm)  # noqa: E731
        else:
            continue
        if ff is None:
            continue
        ff = ff.get_object()
        orig = ff.get_data()
        nuovo = fare(orig)
        if len(nuovo) < len(orig) * 0.8:
            ff.set_data(nuovo)
            ff[NameObject("/Length1")] = NumberObject(len(nuovo))
            n += 1
    if not n:
        return dati, 0
    w.compress_identical_objects(remove_duplicates=True, remove_unreferenced=True)
    out = io.BytesIO()
    w.write(out)
    return out.getvalue(), n


def _pagine_identiche(a: bytes, b: bytes) -> bool:
    import pypdfium2 as pdfium
    from PIL import ImageChops
    da, db = pdfium.PdfDocument(a), pdfium.PdfDocument(b)
    try:
        if len(da) != len(db):
            return False
        for i in range(len(da)):
            ia = da[i].render(scale=1.5).to_pil().convert("L")
            ib = db[i].render(scale=1.5).to_pil().convert("L")
            if ia.size != ib.size or ImageChops.difference(ia, ib).point(lambda x: 255 if x > 40 else 0).getbbox():
                return False
        return True
    finally:
        da.close()
        db.close()


def comprimi_bytes(dati: bytes) -> tuple[bytes, str]:
    """Restituisce (pdf, esito). Se qualcosa non torna restituisce l'originale."""
    if b"/ByteRange" in dati:
        return dati, "firmato digitalmente: non modificato"
    try:
        nuovo, n = _riduci_font(dati)
    except Exception as e:  # noqa: BLE001
        return dati, f"errore riduzione: {str(e)[:80]}"
    if not n or len(nuovo) >= len(dati) * 0.95:
        return dati, "nessun guadagno"
    try:
        if testo_pdf(dati) != testo_pdf(nuovo):
            return dati, "testo diverso: scartato"
        if not _pagine_identiche(dati, nuovo):
            return dati, "aspetto diverso: scartato"
    except Exception as e:  # noqa: BLE001
        return dati, f"errore verifica: {str(e)[:80]}"
    return nuovo, "compresso"


def comprimi_disponibile() -> bool:
    try:
        import fontTools  # noqa: F401
        import PIL  # noqa: F401
        import pypdfium2  # noqa: F401
        return True
    except ImportError:
        return False


def _lavora(percorso: str):
    p = Path(percorso)
    dati = p.read_bytes()
    nuovo, esito = comprimi_bytes(dati)
    if nuovo is not dati:
        tmp = p.with_suffix(".tmp")
        tmp.write_bytes(nuovo)
        os.replace(tmp, p)
    return percorso, len(dati), len(nuovo), esito


def cmd_comprimi(args):
    if not comprimi_disponibile():
        sys.exit("Servono alcune librerie. Installa con:  python -m pip install fonttools pypdfium2 pillow")
    from concurrent.futures import ProcessPoolExecutor
    base = cartella_dati(args.dir)
    db = apri_db(base)
    db.execute("CREATE TABLE IF NOT EXISTS compressione (file TEXT PRIMARY KEY, prima INTEGER, dopo INTEGER, esito TEXT, quando TEXT)")
    fatti = {f for (f,) in db.execute("SELECT file FROM compressione")}
    pdf = [p for p in sorted((base / "prassi").rglob("*.pdf")) if str(p.relative_to(base)) not in fatti]
    if args.limite:
        pdf = pdf[:args.limite]
    print(f"{len(pdf)} PDF da elaborare ({len(fatti)} già elaborati in precedenza)")
    tot_prima = tot_dopo = 0
    esiti: dict[str, int] = {}
    with ProcessPoolExecutor(max_workers=args.processi or max(1, (os.cpu_count() or 2) - 1)) as ex:
        for i, (perc, prima, dopo, esito) in enumerate(ex.map(_lavora, map(str, pdf), chunksize=4), 1):
            rel = str(Path(perc).relative_to(base))
            db.execute("INSERT OR REPLACE INTO compressione VALUES (?,?,?,?,?)",
                       (rel, prima, dopo, esito, datetime.now().isoformat(timespec="seconds")))
            tot_prima += prima
            tot_dopo += dopo
            chiave_esito = esito.split(":")[0]
            esiti[chiave_esito] = esiti.get(chiave_esito, 0) + 1
            db.commit()  # transazioni brevi: non bloccare un download in corso
            if i % 50 == 0 or i == len(pdf):
                print(f"  {i}/{len(pdf)}  {tot_prima / 1e6:,.0f} MB -> {tot_dopo / 1e6:,.0f} MB")
    db.commit()
    print(f"\nRisultato: {tot_prima / 1e6:,.1f} MB -> {tot_dopo / 1e6:,.1f} MB "
          f"(risparmiati {(tot_prima - tot_dopo) / 1e6:,.1f} MB)")
    for k, v in sorted(esiti.items(), key=lambda x: -x[1]):
        print(f"  {k}: {v}")
    if args.vacuum:
        print("Compatto il database...")
        db.execute("INSERT INTO frammenti(frammenti) VALUES('optimize')")
        db.commit()
        db.execute("VACUUM")
        print(f"  indice.sqlite: {(base / 'indice.sqlite').stat().st_size / 1e6:,.1f} MB")


# ------------------------------------------------------------- estrazione testo
def testo_pdf(dati: bytes) -> list[str]:
    try:
        from pypdf import PdfReader
    except ImportError:
        sys.exit("Manca la libreria pypdf. Installa con:  python -m pip install pypdf")
    try:
        r = PdfReader(io.BytesIO(dati))
        pagine = []
        for p in r.pages:
            try:
                pagine.append(p.extract_text() or "")
            except Exception:  # noqa: BLE001
                pagine.append("")
        return pagine
    except Exception as e:  # noqa: BLE001
        print(f"  ! PDF illeggibile: {e}", file=sys.stderr)
        return []


def indicizza(db, doc_id: int, titolo: str, pezzi: list[tuple[str, str]], nuovo: bool = False):
    """pezzi = [(posizione, testo)]; spezza testi lunghi in frammenti da ~2500 caratteri.
    nuovo=True: documento appena inserito, senza frammenti da cancellare. La DELETE su doc_id
    (colonna non indicizzata della tabella FTS) scorre tutto l'indice: ~2 s a documento."""
    if not nuovo:
        db.execute("DELETE FROM frammenti WHERE doc_id = ?", (doc_id,))
    for pos, testo in pezzi:
        testo = re.sub(r"[ \t]+", " ", testo).strip()
        if not testo:
            continue
        if len(testo) <= 3500:
            db.execute("INSERT INTO frammenti(testo, titolo, doc_id, posizione) VALUES (?,?,?,?)",
                       (testo, titolo, doc_id, pos))
            continue
        parti, buf = [], ""
        for par in re.split(r"\n\s*\n|\n(?=\d+\.\s)", testo):
            if len(buf) + len(par) > 2500 and buf:
                parti.append(buf)
                buf = ""
            buf += par + "\n"
        if buf.strip():
            parti.append(buf)
        # un paragrafo troppo lungo (tabelle, articoli di sole modifiche ad altre leggi) resterebbe un pezzo
        # enorme, che il connettore non riesce a mostrare: si taglia a ~2500 caratteri, a fine frase se possibile
        tagliate = []
        for p in parti:
            while len(p) > 3500:
                c = -1
                for sep in (". ", "; ", " "):  # prima a fine frase, poi a fine voce, poi tra due parole
                    i = p.rfind(sep, 500, 2500)
                    while sep == ". " and i > 0 and re.search(r"(?i)\b(art|artt|n|nn|lett|co|cfr)$", p[max(0, i - 5):i]):
                        i = p.rfind(sep, 500, i)  # non dopo «art.», «n.», «lett.»
                    if i > 0:
                        c = i + 1
                        break
                c = c if c > 0 else 2500
                tagliate.append(p[:c])
                p = p[c:]
            tagliate.append(p)
        parti = tagliate
        for i, p in enumerate(parti, 1):
            db.execute("INSERT INTO frammenti(testo, titolo, doc_id, posizione) VALUES (?,?,?,?)",
                       (p.strip(), titolo, doc_id, f"{pos} [parte {i}/{len(parti)}]"))


# --------------------------------------------------------------- scarica prassi
def scarica_prassi(args):
    base = cartella_dati(args.dir)
    db = apri_db(base)
    rete = Rete()
    a_da, a_a = 1900, 2100
    if args.anni:
        parti = args.anni.split("-")
        a_da = int(parti[0])
        a_a = int(parti[-1])
    noti = {url_chiave(u) for (u,) in db.execute("SELECT url FROM documenti")}
    comprimi = not args.non_comprimere and comprimi_disponibile()
    if comprimi:
        db.execute("CREATE TABLE IF NOT EXISTS compressione (file TEXT PRIMARY KEY, prima INTEGER, dopo INTEGER, esito TEXT, quando TEXT)")
    elif not args.non_comprimere:
        print("(compressione dei PDF disattivata: manca fonttools/pypdfium2/pillow)")
    sezioni = [s.strip() for s in args.sezioni.split(",") if s.strip()]
    tot_nuovi = 0
    for sez in sezioni:
        if sez not in SEZIONI:
            print(f"Sezione sconosciuta: {sez}. Disponibili: {', '.join(SEZIONI)}")
            continue
        tipo, semi = SEZIONI[sez]
        print(f"\n=== {sez} ({a_da}-{a_a}) ===")
        coda = deque((AE + s, 0, None) for s in semi)
        visitate: set[str] = set()
        nuovi = 0
        while coda:
            url, prof, contesto = coda.popleft()
            if url in visitate:
                continue
            visitate.add(url)
            try:
                pagina = rete.get(url).decode("utf-8", "replace")
            except Exception as e:  # noqa: BLE001
                print(f"  ! pagina non raggiungibile {url}: {e}")
                continue
            p = ParserAdE()
            p.feed(pagina)
            candidati = []  # (pdf_url, titolo, oggetto)
            for b in p.blocchi:
                pdfs = [(h, t) for h, t in b["links"] if is_pdf(h)]
                if pdfs:
                    h, t = pdfs[0]
                    titolo = b["strong"] or t
                    candidati.append((urllib.parse.urljoin(url, h), titolo, t if t != titolo else ""))
                    continue
                for h, t in b["links"]:
                    nu = urllib.parse.urljoin(url, h).split("#")[0]
                    if not is_ae_pagina(nu) or nu in visitate or prof >= 5:
                        continue
                    # Dalle pagine di partenza (che linkano anche altre sezioni) segue solo i link della
                    # sezione; dentro gli archivi per anno segue tutto, perché alcuni mesi hanno
                    # indirizzi irregolari (es. "novembre-2022-intepelli", "agosto-20222", "maggio2022").
                    if prof == 0 and PAROLA_SEZIONE[sez] not in (nu + " " + t).lower():
                        continue
                    anni = anni_in(nu + " " + t + " " + b["strong"])
                    if anni and not any(a_da <= a <= a_a for a in anni):
                        continue
                    ctx = (b["strong"] or t, t) if "/-/" in nu else None
                    coda.append((nu, prof + 1, ctx))
            if not candidati and contesto and p.pdf_pagina:
                # pagina di dettaglio (es. provvedimenti): primo PDF della pagina
                h, t = p.pdf_pagina[0]
                candidati.append((urllib.parse.urljoin(url, h), contesto[0], contesto[1]))
            for pdf_url, titolo, oggetto in candidati:
                if url_chiave(pdf_url) in noti:
                    continue
                if not titolo or titolo.strip().lower() in ("null", "none", "undefined"):
                    titolo = titolo_da_url(pdf_url)
                data = (estrai_data(titolo) or estrai_data(oggetto) or estrai_data(pdf_url.replace("+", " "))
                        or data_compatta(pdf_url))
                anno = int(data[:4]) if data else None
                if anno and not (a_da <= anno <= a_a):
                    continue
                if args.filtro and not re.search(args.filtro, f"{titolo} {oggetto}", re.I):
                    continue
                if args.max and nuovi >= args.max:
                    break
                try:
                    dati = rete.get(pdf_url)
                except Exception as e:  # noqa: BLE001
                    print(f"  ! download fallito {titolo}: {e}")
                    continue
                if not dati.startswith(b"%PDF"):
                    print(f"  ! non è un PDF, salto: {titolo}")
                    continue
                cart = base / "prassi" / tipo / str(anno or "senza-data")
                cart.mkdir(parents=True, exist_ok=True)
                f = cart / (nome_file(titolo) + "_" + hashlib.md5(url_chiave(pdf_url).encode()).hexdigest()[:6] + ".pdf")
                if comprimi:
                    salvati, esito = comprimi_bytes(dati)
                    db.execute("INSERT OR REPLACE INTO compressione VALUES (?,?,?,?,?)",
                               (str(f.relative_to(base)), len(dati), len(salvati), esito,
                                datetime.now().isoformat(timespec="seconds")))
                    f.write_bytes(salvati)
                else:
                    f.write_bytes(dati)
                pagine = testo_pdf(dati)
                vuoto = sum(len(x.strip()) for x in pagine) < 200
                cur = db.execute(
                    "INSERT INTO documenti(tipo,titolo,oggetto,data,anno,url,file,fonte,scaricato_il,pagine,note)"
                    " VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                    (tipo, titolo, oggetto, data, anno, url_chiave(pdf_url), str(f.relative_to(base)),
                     "Agenzia delle Entrate", datetime.now().isoformat(timespec="seconds"), len(pagine),
                     "PDF senza testo (scansione?)" if vuoto else None))
                doc_id = cur.lastrowid
                intest = f"{titolo} - {oggetto}" if oggetto else titolo
                indicizza(db, doc_id, intest, [(f"pag. {i}", t) for i, t in enumerate(pagine, 1)])
                db.commit()
                noti.add(url_chiave(pdf_url))
                nuovi += 1
                print(f"  + [{doc_id}] {titolo}" + ("  (senza testo)" if vuoto else ""))
            if args.max and nuovi >= args.max:
                print(f"  (raggiunto il limite --max {args.max})")
                break
        print(f"  {nuovi} nuovi documenti in {sez}")
        tot_nuovi += nuovi
    print(f"\nTotale nuovi documenti: {tot_nuovi}. Banca dati: {base}")


# ---------------------------------------------------------------- Normattiva
def html_a_testo(s: str) -> str:
    s = re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", s)
    s = re.sub(r"(?i)<br\s*/?>|</(p|div|h\d|li|tr)>", "\n", s)
    s = re.sub(r"<[^>]+>", " ", s)
    s = html.unescape(s)
    s = re.sub(r"[ \t\xa0]+", " ", s)
    s = re.sub(r"\n\s*\n+", "\n\n", s)
    return s.strip()


def articoli_akn(xml: bytes) -> list[tuple[str, str]]:
    """Estrae gli articoli da un XML Akoma Ntoso di Normattiva."""
    import xml.etree.ElementTree as ET
    radice = ET.fromstring(xml)
    loc = lambda el: el.tag.rsplit("}", 1)[-1]  # noqa: E731
    pezzi = []
    for el in radice.iter():
        if loc(el) != "article":
            continue
        num = next((c for c in el if loc(c) == "num"), None)
        etichetta = " ".join("".join(num.itertext()).split()) if num is not None else (el.get("eId") or "articolo")
        righe = []
        for blocco in el:
            t = " ".join("".join(blocco.itertext()).split())
            if t:
                righe.append(t)
        testo = "\n".join(righe)
        if testo:
            pezzi.append((etichetta, testo))
    # Allegati scritti come documenti a parte, senza <article>: i testi unici della riforma fiscale
    # (un <attachment><doc name="Allegato-art. 64"> per ogni articolo), le tabelle del DPR 633/72,
    # gli allegati della L. 190/2014, la tariffa del DPR 131/86... Prima si perdevano.
    for allegato in radice.iter():
        if loc(allegato) != "attachment":
            continue
        for doc in allegato:
            if loc(doc) != "doc" or any(loc(e) == "article" for e in doc.iter()):
                continue  # gli allegati con <article> sono già stati letti sopra
            corpo = next((c for c in doc if loc(c) == "mainBody"), None)
            if corpo is None:
                continue
            # spesso un articolo dell'allegato è un solo <p> con gli «a capo» dentro: si tengono le righe,
            # così indicizza() può dividere i testi lunghi per comma
            righe = [t for t in (" ".join(r.split()) for r in "".join(corpo.itertext()).split("\n")) if t]
            if not righe:
                continue
            nome = " ".join((doc.get("name") or "Allegato").split())
            m = re.search(r"(?i)-\s*art\.?\s*(\S+)$", nome)
            etichetta = (f"Allegato, art. {m.group(1)}" if m
                         else nome if nome.lower().startswith("allegat") else f"Allegato, {nome}")
            pezzi.append((etichetta, "\n".join(righe)))
    return pezzi


def scarica_legge(rete: Rete, db, base: Path, nome: str, urn: str, aggiorna: bool = False) -> bool:
    url = f"{NORMATTIVA}/uri-res/N2Ls?{urn}"
    esistente = db.execute("SELECT id FROM documenti WHERE url = ?", (url,)).fetchone()
    if esistente and not aggiorna:
        print(f"  = già presente: {nome} (usa --aggiorna per riscaricare il testo vigente)")
        return True
    try:
        pagina = rete.get(url).decode("utf-8", "replace")
    except Exception as e:  # noqa: BLE001
        print(f"  ! Normattiva non raggiungibile per {nome}: {e}")
        return False
    titolo_atto = html.unescape(re.search(r"<title>([^<]*)", pagina).group(1)).replace(" - Normattiva", "").strip() \
        if "<title>" in pagina else nome
    cart = base / "norme"
    cart.mkdir(parents=True, exist_ok=True)
    pezzi: list[tuple[str, str]] = []
    # 1) XML Akoma Ntoso: testo completo (l'esportazione HTML viene troncata sugli atti lunghi)
    m = re.search(r'(/do/atto/caricaAKN\?[^"\'\s<>]+)', pagina)
    if m:
        akn_url = NORMATTIVA + html.unescape(m.group(1))
        akn_url = re.sub(r"dataVigenza=\d*", "dataVigenza=" + datetime.now().strftime("%Y%m%d"), akn_url)
        try:
            xml = rete.get(akn_url)
            pezzi = articoli_akn(xml)
            if pezzi:
                f = cart / (nome_file(nome) + ".xml")
                f.write_bytes(xml)
        except Exception as e:  # noqa: BLE001
            print(f"  ! XML non disponibile per {nome} ({e}), provo l'esportazione HTML")
    # 2) ripiego: esportazione HTML
    if not pezzi:
        m = re.search(r'href="(/esporta/attoCompleto\?[^"]+)"', pagina)
        if not m:
            print(f"  ! atto non trovato su Normattiva: {nome} ({urn})")
            return False
        try:
            completo = rete.get(NORMATTIVA + html.unescape(m.group(1))).decode("utf-8", "replace")
        except Exception as e:  # noqa: BLE001
            print(f"  ! esportazione fallita per {nome}: {e}")
            return False
        f = cart / (nome_file(nome) + ".html")
        f.write_text(completo, encoding="utf-8")
        blocchi = re.split(r'(?=<h2 class="article-num-akn")', completo)
        for b in blocchi[1:]:
            num = re.search(r'<h2 class="article-num-akn"[^>]*>(.*?)</h2>', b, re.S)
            etichetta = html_a_testo(num.group(1)) if num else "articolo"
            pezzi.append((etichetta, html_a_testo(b)))
        if not pezzi:
            pezzi = [("testo", html_a_testo(completo))]
        print(f"  ! attenzione: per {nome} solo esportazione HTML, che può essere incompleta sugli atti lunghi")
    oggi = datetime.now().date().isoformat()
    if esistente:
        doc_id = esistente[0]
        db.execute("UPDATE documenti SET titolo=?, oggetto=?, file=?, scaricato_il=?, pagine=?, note=? WHERE id=?",
                   (nome, titolo_atto, str(f.relative_to(base)), oggi, len(pezzi), f"testo vigente al {oggi}", doc_id))
    else:
        anno = int(re.search(r":(\d{4})-", urn).group(1)) if re.search(r":(\d{4})-", urn) else None
        cur = db.execute(
            "INSERT INTO documenti(tipo,titolo,oggetto,data,anno,url,file,fonte,scaricato_il,pagine,note)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            ("norma", nome, titolo_atto, (re.search(r":(\d{4}-\d{2}-\d{2});", urn) or [None, None])[1], anno, url,
             str(f.relative_to(base)), "Normattiva", oggi, len(pezzi), f"testo vigente al {oggi}"))
        doc_id = cur.lastrowid
    indicizza(db, doc_id, f"{nome} ({titolo_atto})", pezzi)
    db.commit()
    print(f"  + [{doc_id}] {nome}: {len(pezzi)} articoli (vigente al {oggi})")
    return True


OPENDATA_API = "https://api.normattiva.it/t/normattiva.api/bff-opendata/v1/api/v1"
COLLEZIONI_CONSIGLIATE = ["Testi Unici", "Leggi finanziarie e di bilancio", "Codici"]
# Collezioni grandi e miste: si indicizzano solo gli atti in materia fiscale, contabile, societaria,
# previdenziale e del lavoro (filtro sul titolo dell'atto).
COLLEZIONI_FISCALI = ["Decreti Legislativi", "DL e leggi di conversione", "DL proroghe",
                      "Leggi delega e relativi provvedimenti delegati", "Regolamenti governativi",
                      "Regolamenti ministeriali"]
FILTRO_FISCALE = re.compile(
    r"fisc|tribut|impost|tass[ae]\b|tassazion|\biva\b|valore aggiunto|irpef|\bires\b|irap|redditi|dichiarazion|"
    r"accertament|riscossion|entrate|contribuent|agevolazion|credit[oi] d.imposta|dogan|accis|catast|"
    r"contribut|previdenz|pension|assicurazion[ei] (sociali|obbligatori)|\binps\b|\binail\b|lavor|occupazion|"
    r"ammortizzator|cassa integrazione|retribu|"
    r"impres[ae]|societ[aà]|bilanc|contabil|revisione legale|revisione contabile|revisor|sindac|"
    r"registro delle imprese|camer[ae] di commercio|"
    r"crisi d|insolvenz|fallim|concordat|sovraindebitament|antiriciclaggio|riciclaggio|"
    r"terzo settore|onlus|volontariato|cooperativ|professioni|commercialist|"
    r"adempiment|collaborativ|cooperazione amministrativa|scambio (automatico )?di informazioni|"
    r"2006/112|2011/16|\bdac\b|"
    r"\beconomia\b|attivit[aà]'? (economiche|produttive)|finanza pubblica|finanziari[ae]|finanziament|"
    r"sostegn|rilancio|crescita|investiment|semplificazion|proroga|"
    r"banc|intermediari|mercati finanziari|risparmio|credito",
    re.I)


def meta_akn(xml: bytes) -> dict:
    """Titolo, URN e data di un atto Akoma Ntoso."""
    import xml.etree.ElementTree as ET
    radice = ET.fromstring(xml)
    loc = lambda el: el.tag.rsplit("}", 1)[-1]  # noqa: E731
    m = {}
    for el in radice.iter():
        t = loc(el)
        if t == "FRBRalias" and el.get("name") == "urn:nir" and "urn" not in m:
            m["urn"] = el.get("value")
        elif t in ("docType", "docNumber", "docTitle") and t not in m:
            m[t] = " ".join("".join(el.itertext()).split())
        elif t == "docDate" and "docDate" not in m:
            m["docDate"] = " ".join("".join(el.itertext()).split())
            m["data"] = el.get("date")
    return m


def cmd_collezioni(args):
    rete = Rete()
    dati = json.loads(rete.get(OPENDATA_API + "/collections/collection-predefinite"))
    print(f"{'Collezione':<48} {'Versione':<13} {'Atti':>7}  Aggiornata")
    for c in dati:
        print(f"{c['nomeCollezione']:<48} {c['descrizioneFormatoCollezione']:<13} {c['numeroAtti']:>7}  {c['dataCreazione']}")
    print("\nConsigliate per lo studio fiscale: " + ", ".join(COLLEZIONI_CONSIGLIATE))


def cmd_collezione(args):
    import zipfile
    base = cartella_dati(args.dir)
    db = apri_db(base)
    rete = Rete()
    nomi = list(args.nome or [])
    if args.consigliate:
        nomi += COLLEZIONI_CONSIGLIATE
    if args.fiscali:
        nomi += COLLEZIONI_FISCALI
    filtro = args.filtro_fiscale or args.fiscali
    if not nomi:
        sys.exit("Indica --nome \"<collezione>\" (ripetibile), --consigliate o --fiscali. Elenco: bdf.py collezioni")
    cart = base / "norme" / "collezioni"
    cart.mkdir(parents=True, exist_ok=True)
    for nome in nomi:
        print(f"\n=== Collezione Normattiva: {nome} (vigente) ===")
        q = urllib.parse.urlencode({"nome": nome, "formato": "AKN", "formatoRichiesta": "V"})
        try:
            dati = rete.get(f"{OPENDATA_API}/collections/download/collection-preconfezionata?{q}", tentativi=2)
        except Exception as e:  # noqa: BLE001
            print(f"  ! download fallito: {e}")
            continue
        if not dati.startswith(b"PK"):
            print("  ! risposta non valida (non è uno ZIP). Controlla il nome con: bdf.py collezioni")
            continue
        fzip = cart / (nome_file(nome) + ".zip")
        fzip.write_bytes(dati)
        print(f"  ZIP {len(dati) / 1e6:.1f} MB salvato in {fzip}")
        oggi = datetime.now().date().isoformat()
        nuovi = aggiornati = saltati = esclusi = 0
        filtra = filtro and nome not in COLLEZIONI_CONSIGLIATE
        with zipfile.ZipFile(fzip) as z:
            # una cartella per atto; se ci sono più versioni prende l'ultima (V più alta)
            per_atto: dict[str, str] = {}
            for n in z.namelist():
                if not n.lower().endswith(".xml"):
                    continue
                cartella = n.split("/")[0]
                v = int((re.search(r"_V(\d+)\.xml$", n) or [0, 0])[1])
                if cartella not in per_atto or v > int((re.search(r"_V(\d+)\.xml$", per_atto[cartella]) or [0, 0])[1]):
                    per_atto[cartella] = n
            for cartella, n in sorted(per_atto.items()):
                xml = z.read(n).strip()
                if not xml.startswith(b"<"):  # alcuni atti arrivano codificati in base64
                    import base64
                    try:
                        xml = base64.b64decode(xml)
                    except Exception:  # noqa: BLE001
                        pass
                try:
                    m = meta_akn(xml)
                    pezzi = articoli_akn(xml)
                except Exception as e:  # noqa: BLE001
                    print(f"  ! XML non leggibile {n}: {e}")
                    continue
                urn = m.get("urn") or cartella
                url = f"{NORMATTIVA}/uri-res/N2Ls?{urn}"
                titolo = " ".join(x for x in [m.get("docType", "").upper(), m.get("docDate", "")] if x)
                if m.get("docNumber"):
                    titolo += f", n. {m['docNumber']}"
                titolo = titolo or cartella
                oggetto = m.get("docTitle", "")
                if filtra and not FILTRO_FISCALE.search(oggetto):
                    esclusi += 1
                    continue
                vig = re.search(r"VIGENZA_(\d{4}-\d{2}-\d{2})", n)
                nota = f"testo vigente (versione Normattiva del {vig.group(1)}), collezione '{nome}' scaricata il {oggi}" \
                    if vig else f"testo originale (atto mai modificato), collezione '{nome}' scaricata il {oggi}"
                esistente = db.execute("SELECT id, fonte FROM documenti WHERE url = ?", (url,)).fetchone()
                if esistente and not args.aggiorna:
                    saltati += 1
                    continue
                if not pezzi:
                    saltati += 1
                    continue
                rel = f"{fzip.relative_to(base)}::{n}"
                if esistente:
                    doc_id = esistente[0]
                    db.execute("UPDATE documenti SET file=?, scaricato_il=?, pagine=?, note=? WHERE id=?",
                               (rel, oggi, len(pezzi), nota, doc_id))
                    aggiornati += 1
                else:
                    data = m.get("data")
                    cur = db.execute(
                        "INSERT INTO documenti(tipo,titolo,oggetto,data,anno,url,file,fonte,scaricato_il,pagine,note)"
                        " VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                        ("norma", titolo, oggetto, data, int(data[:4]) if data else None, url, rel,
                         f"Normattiva - {nome}", oggi, len(pezzi), nota))
                    doc_id = cur.lastrowid
                    nuovi += 1
                indicizza(db, doc_id, f"{titolo} - {oggetto}"[:400], pezzi)
                db.commit()
        print(f"  {nuovi} nuovi atti, {aggiornati} aggiornati, {saltati} già presenti o senza articoli"
              + (f", {esclusi} esclusi dal filtro fiscale" if filtra else ""))


def cmd_legge(args):
    base = cartella_dati(args.dir)
    db = apri_db(base)
    urn = args.urn.strip()
    if not urn.startswith("urn:"):
        urn = "urn:nir:stato:" + urn
    scarica_legge(Rete(), db, base, args.nome or urn, urn, args.aggiorna)


def cmd_leggi_base(args):
    base = cartella_dati(args.dir)
    db = apri_db(base)
    rete = Rete()
    ok = 0
    di_fila = 0  # errori consecutivi: se Normattiva non risponde è inutile provare tutte le leggi
    for nome, urn in LEGGI_BASE:
        riuscita = scarica_legge(rete, db, base, nome, urn, args.aggiorna)
        ok += riuscita
        di_fila = 0 if riuscita else di_fila + 1
        if di_fila >= 3:
            print("  ! Normattiva non risponde per 3 leggi di fila: salto le restanti, "
                  "i testi già in banca dati restano invariati")
            break
    print(f"\n{ok}/{len(LEGGI_BASE)} norme disponibili. Banca dati: {base}")


# ------------------------------------------------------------------ ricerca
def query_fts(q: str) -> str:
    """Trasforma una domanda libera in query FTS5: frasi tra virgolette restano frasi,
    le parole diventano prefissi (detrazion* trova detrazione/detrazioni)."""
    if args_raw_fts:
        return q
    frasi = re.findall(r'"([^"]+)"', q)
    resto = re.sub(r'"[^"]+"', " ", q)
    stop = {"il", "lo", "la", "i", "gli", "le", "un", "una", "di", "a", "da", "in", "con", "su", "per", "tra",
            "fra", "e", "o", "che", "del", "della", "dei", "delle", "al", "alla", "ai", "alle", "nel", "nella",
            "come", "cosa", "quale", "quali", "quando", "si", "non", "è", "sono", "ad", "ed", "dal", "dalla"}
    termini = []
    for f in frasi:
        termini.append('"' + f.replace('"', "") + '"')
    for w in re.findall(r"[\wàèéìòù'-]+", resto, re.UNICODE):
        w = w.strip("'-").lower()
        if not w or w in stop:
            continue
        if w.isdigit() or "-" in w:
            termini.append('"' + w + '"')
        else:
            termini.append(('"' + w[:-1] + '"*') if len(w) > 5 else '"' + w + '"')
    return " OR ".join(termini) if args_or else " ".join(termini)


args_raw_fts = False
args_or = False


def query_fts_or(q: str) -> str:
    """Stessa trasformazione di query_fts, ma basta uno dei termini (per allargare i candidati)."""
    global args_or
    prima, args_or = args_or, True
    try:
        return query_fts(q)
    finally:
        args_or = prima


def cmd_cerca(args):
    global args_raw_fts, args_or
    args_raw_fts, args_or = args.fts, args.o
    base = cartella_dati(args.dir)
    db = apri_db(base)
    testo_q = args.query + "".join(f' "{f}"' for f in (args.frase or []))
    q = query_fts(testo_q)
    filtri, par = [], [q]
    if args.tipo:
        filtri.append("d.tipo LIKE ?")  # anche prefisso: "inps", "mef"
        par.append(args.tipo + "%")
    if args.anno_da:
        filtri.append("d.anno >= ?")
        par.append(args.anno_da)
    if args.anno_a:
        filtri.append("d.anno <= ?")
        par.append(args.anno_a)
    where = (" AND " + " AND ".join(filtri)) if filtri else ""
    sql = f"""SELECT f.rowid, d.id, d.tipo, d.titolo, d.oggetto, d.data, d.url, d.file, f.posizione,
                     snippet(frammenti, 0, '[[', ']]', ' … ', 40), bm25(frammenti, 1.0, 3.0)
              FROM frammenti f JOIN documenti d ON d.id = f.doc_id
              WHERE frammenti MATCH ?{where}
              ORDER BY bm25(frammenti, 1.0, 3.0) LIMIT ?"""
    origine = {}
    if args.ibrida or args.significato:
        import vettori
        fpar = par[1:]
        sem = [r for r, _ in vettori.cerca_significato(base, db, testo_q, 100, where, fpar)]
        liste = [sem]
        if args.ibrida:
            parole = []
            for qq in ([q] if args_raw_fts else [q, query_fts_or(testo_q)]):
                if len(parole) >= 30 or not qq:
                    continue
                try:
                    parole += [r[0] for r in db.execute(sql, [qq, *fpar, 100]) if r[0] not in parole]
                except sqlite3.OperationalError:
                    pass
            liste.insert(0, parole)
            for r in parole:
                origine[r] = "parole"
        for r in sem:
            origine[r] = "parole+significato" if origine.get(r) == "parole" else "significato"
        scelti = vettori.rrf(liste)[0][:args.n]
        righe = []
        for rid in scelti:
            r = None
            try:
                r = db.execute(sql.replace("WHERE frammenti MATCH ?", "WHERE frammenti MATCH ? AND f.rowid = ?"),
                               [q, rid, *fpar, 1]).fetchone()
            except sqlite3.OperationalError:
                pass
            if not r:
                r = db.execute("""SELECT f.rowid, d.id, d.tipo, d.titolo, d.oggetto, d.data, d.url, d.file, f.posizione,
                                         substr(f.testo, 1, 300), 0 FROM frammenti f JOIN documenti d ON d.id=f.doc_id
                                  WHERE f.rowid=?""", (rid,)).fetchone()
            righe.append(r)
    else:
        par.append(args.n)
        try:
            righe = db.execute(sql, par).fetchall()
        except sqlite3.OperationalError as e:
            sys.exit(f"Query non valida ({e}). Query FTS usata: {q}")
    if args.json:
        print(json.dumps([dict(frammento=r[0], doc=r[1], tipo=r[2], titolo=r[3], oggetto=r[4], data=r[5],
                               url=r[6], file=str(base / r[7]) if r[7] else None, posizione=r[8], estratto=r[9],
                               **({"trovato_per": origine.get(r[0])} if origine else {}))
                          for r in righe], ensure_ascii=False, indent=1))
        return
    modo = " (ricerca ibrida: parole + significato)" if args.ibrida else " (ricerca per significato)" if args.significato else ""
    print(f"Query FTS: {q}{modo}  |  {len(righe)} risultati\n")
    for r in righe:
        print(f"#frammento {r[0]}  doc {r[1]}  [{r[2]}] {r[3]}  ({r[5] or 's.d.'})  {r[8]}"
              + (f"  ← {origine[r[0]]}" if r[0] in origine else ""))
        if r[4]:
            print(f"   Oggetto: {r[4][:300]}")
        print(f"   Fonte: {r[6]}")
        print(f"   File:  {base / r[7] if r[7] else '-'}")
        print(f"   …{' '.join(r[9].split())}…\n")


def cmd_mostra(args):
    base = cartella_dati(args.dir)
    db = apri_db(base)
    for fid in args.id:
        r = db.execute("""SELECT f.testo, f.posizione, d.id, d.tipo, d.titolo, d.oggetto, d.data, d.url, d.file, d.note
                          FROM frammenti f JOIN documenti d ON d.id=f.doc_id WHERE f.rowid=?""", (fid,)).fetchone()
        if not r:
            print(f"Frammento {fid} non trovato")
            continue
        print(f"=== frammento {fid} | doc {r[2]} [{r[3]}] {r[4]} ({r[6] or 's.d.'}) | {r[1]}")
        if r[5]:
            print(f"Oggetto: {r[5]}")
        print(f"Fonte: {r[7]}\nFile: {base / r[8]}" + (f"\nNota: {r[9]}" if r[9] else ""))
        print("-" * 80)
        print(r[0])
        print()


def cmd_documento(args):
    base = cartella_dati(args.dir)
    db = apri_db(base)
    d = db.execute("SELECT id,tipo,titolo,oggetto,data,url,file,scaricato_il,pagine,note FROM documenti WHERE id=?",
                   (args.id,)).fetchone()
    if not d:
        sys.exit("Documento non trovato")
    print(f"Doc {d[0]} [{d[1]}] {d[2]}\nOggetto: {d[3]}\nData: {d[4]}\nFonte: {d[5]}\nFile: {base / d[6] if d[6] else '-'}\n"
          f"Scaricato il: {d[7]}  Pagine/articoli: {d[8]}" + (f"\nNota: {d[9]}" if d[9] else ""))
    if args.testo:
        for (t, pos) in db.execute("SELECT testo, posizione FROM frammenti WHERE doc_id=? ORDER BY rowid", (args.id,)):
            print(f"\n--- {pos} ---\n{t}")
    else:
        print("\nFrammenti:")
        for (fid, pos) in db.execute("SELECT rowid, posizione FROM frammenti WHERE doc_id=? ORDER BY rowid", (args.id,)):
            print(f"  {fid}: {pos}")


def cmd_elenco(args):
    base = cartella_dati(args.dir)
    db = apri_db(base)
    sql, par = "SELECT id,tipo,data,titolo,oggetto FROM documenti WHERE 1=1", []
    if args.tipo:
        sql += " AND tipo=?"
        par.append(args.tipo)
    if args.filtro:
        sql += " AND (titolo LIKE ? OR oggetto LIKE ?)"
        par += [f"%{args.filtro}%"] * 2
    sql += " ORDER BY data DESC LIMIT ?"
    par.append(args.n)
    for r in db.execute(sql, par):
        print(f"[{r[0]}] {r[1]:<20} {r[2] or 's.d.':<10} {r[3]} — {(r[4] or '')[:150]}")


def cmd_stato(args):
    base = cartella_dati(args.dir)
    db = apri_db(base)
    print(f"Banca dati: {base}\n")
    tot = 0
    for tipo, n, amin, amax, ultimo in db.execute(
            "SELECT tipo, COUNT(*), MIN(anno), MAX(anno), MAX(scaricato_il) FROM documenti GROUP BY tipo ORDER BY tipo"):
        print(f"  {tipo:<22} {n:>6} documenti  anni {amin}-{amax}  ultimo download {ultimo}")
        tot += n
    nf = db.execute("SELECT COUNT(*) FROM frammenti").fetchone()[0]
    nv = db.execute("SELECT COUNT(*) FROM documenti WHERE note LIKE 'PDF senza testo%'").fetchone()[0]
    print(f"\n  Totale: {tot} documenti, {nf} frammenti indicizzati, {nv} PDF senza testo estraibile")
    try:
        n, prima, dopo = db.execute("SELECT COUNT(*), SUM(prima), SUM(dopo) FROM compressione WHERE esito='compresso'").fetchone()
        if n:
            print(f"  PDF compressi: {n} ({prima / 1e6:,.0f} MB -> {dopo / 1e6:,.0f} MB)")
    except sqlite3.OperationalError:
        pass
    disco = sum(f.stat().st_size for f in base.rglob("*") if f.is_file())
    print(f"  Spazio su disco: {disco / 1e9:,.2f} GB")


# --------------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser(description="Banca dati fiscale locale (Agenzia Entrate + Normattiva)")
    ap.add_argument("--dir", help="cartella della banca dati")
    sp = ap.add_subparsers(dest="cmd", required=True)

    s = sp.add_parser("scarica", help="scarica prassi dell'Agenzia delle Entrate")
    s.add_argument("--sezioni", default="circolari,risoluzioni,interpelli,principi,provvedimenti",
                   help="elenco separato da virgole: " + ",".join(SEZIONI))
    s.add_argument("--anni", help="es. 2024-2026 oppure 2025")
    s.add_argument("--max", type=int, help="massimo nuovi documenti per sezione")
    s.add_argument("--filtro", help="espressione regolare su titolo e oggetto: scarica solo gli atti che la "
                                    "contengono (es. \"condon|definizione\")")
    s.add_argument("--non-comprimere", action="store_true", help="salva i PDF così come scaricati")
    s.set_defaults(f=scarica_prassi)

    s = sp.add_parser("comprimi", help="riduce i PDF già scaricati senza perdita (font ridotti ai glifi usati)")
    s.add_argument("--limite", type=int, help="elabora al massimo N file")
    s.add_argument("--processi", type=int, help="processi in parallelo (default: CPU-1)")
    s.add_argument("--vacuum", action="store_true", help="alla fine compatta anche il database")
    s.set_defaults(f=cmd_comprimi)

    s = sp.add_parser("legge", help="scarica una norma da Normattiva tramite URN")
    s.add_argument("--urn", required=True, help='es. "urn:nir:stato:legge:2000-07-27;212"')
    s.add_argument("--nome", help="nome breve, es. 'Statuto del contribuente'")
    s.add_argument("--aggiorna", action="store_true", help="riscarica il testo vigente")
    s.set_defaults(f=cmd_legge)

    s = sp.add_parser("leggi-base", help="scarica le principali norme tributarie (TUIR, IVA, 600, 602, ...)")
    s.add_argument("--aggiorna", action="store_true")
    s.set_defaults(f=cmd_leggi_base)

    s = sp.add_parser("collezioni", help="elenca le collezioni Open Data di Normattiva")
    s.set_defaults(f=cmd_collezioni)

    s = sp.add_parser("collezione", help="scarica e indicizza collezioni Normattiva (testo vigente)")
    s.add_argument("--nome", action="append", help='es. "Testi Unici" (ripetibile)')
    s.add_argument("--consigliate", action="store_true", help="Testi Unici, Leggi finanziarie e di bilancio, Codici")
    s.add_argument("--fiscali", action="store_true",
                   help="Decreti legislativi, DL e leggi di conversione, DL proroghe, leggi delega, regolamenti "
                        "governativi e ministeriali, con il filtro fiscale")
    s.add_argument("--filtro-fiscale", action="store_true",
                   help="indicizza solo gli atti in materia fiscale, contabile, societaria, previdenziale e del lavoro")
    s.add_argument("--aggiorna", action="store_true", help="reindicizza anche gli atti già presenti")
    s.set_defaults(f=cmd_collezione)

    s = sp.add_parser("cerca", help="ricerca full-text")
    s.add_argument("query", nargs="?", default="")
    s.add_argument("--frase", action="append", help="frase esatta (ripetibile), es. --frase \"valore normale\"")
    s.add_argument("--tipo", help="circolare, risoluzione, risposta-interpello, principio-di-diritto, "
                                  "consulenza-giuridica, provvedimento, norma, inps-circolare, inps-messaggio, "
                                  "mef-circolare, mef-risoluzione, delibere-comunali, sari-scheda, ateco")
    s.add_argument("--anno-da", type=int)
    s.add_argument("--anno-a", type=int)
    s.add_argument("--n", type=int, default=10)
    s.add_argument("--o", action="store_true", help="basta che compaia uno dei termini (OR)")
    s.add_argument("--fts", action="store_true", help="passa la query così com'è a FTS5")
    s.add_argument("--ibrida", action="store_true",
                   help="unisce ricerca per parole e per significato (richiede: bdf.py vettori)")
    s.add_argument("--significato", action="store_true", help="solo ricerca per significato")
    s.add_argument("--json", action="store_true")
    s.set_defaults(f=cmd_cerca)

    s = sp.add_parser("mostra", help="testo completo di uno o più frammenti")
    s.add_argument("id", type=int, nargs="+")
    s.set_defaults(f=cmd_mostra)

    s = sp.add_parser("documento", help="metadati e frammenti di un documento")
    s.add_argument("id", type=int)
    s.add_argument("--testo", action="store_true", help="stampa tutto il testo")
    s.set_defaults(f=cmd_documento)

    s = sp.add_parser("elenco", help="elenca documenti")
    s.add_argument("--tipo")
    s.add_argument("--filtro", help="testo da cercare in titolo/oggetto")
    s.add_argument("--n", type=int, default=50)
    s.set_defaults(f=cmd_elenco)

    s = sp.add_parser("stato", help="riepilogo della banca dati")
    s.set_defaults(f=cmd_stato)

    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import fonti  # INPS, MEF, delibere comunali, SARI, ATECO
    fonti.registra(sp)
    import schede  # schede operative AdE e CNDCEC
    schede.registra(sp)
    import normattiva  # normativa vigente completa
    normattiva.registra(sp)
    import fonti_extra  # ANAC, INAIL, Lavoro, ADM, istruzioni modelli
    fonti_extra.registra(sp)
    import dottrina  # EC News: titolo, sintesi e link
    dottrina.registra(sp)
    import vigenza  # date di vigenza degli articoli (Normattiva Open Data)
    vigenza.registra(sp)
    import giurisprudenza  # Corte costituzionale (open data CC BY-SA 3.0)
    giurisprudenza.registra(sp)
    import vettori  # ricerca per significato e ibrida
    vettori.registra(sp, apri_db, cartella_dati)

    args = ap.parse_args()
    args.f(args)


if __name__ == "__main__":
    main()
