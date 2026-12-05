"""Schede operative: schede informative dell'Agenzia delle Entrate (testo integrale, per sottopagina)
e documenti di studio operativi del CNDCEC (solo titolo, dati e link ai PDF).

Comandi registrati da bdf.py: `schede` (scarica/aggiorna) e `scheda` (consulta).
"""
from __future__ import annotations

import hashlib
import html
import json
import re
import urllib.parse
from collections import deque
from datetime import datetime

import bdf
from bdf import Rete, apri_db, cartella_dati

AE = "https://www.agenziaentrate.gov.it"
AE_AREE = {  # slug nel percorso /portale/schede/<slug>/ -> etichetta
    "agevolazioni": "Agevolazioni",
    "dichiarazioni": "Dichiarazioni",
    "pagamenti": "Pagamenti",
    "rimborsi": "Rimborsi",
    "fabbricatiterreni": "Fabbricati e terreni",
    "accertamenti": "Accertamenti e regolarizzazioni",
    "istanze": "Istanze",
    "comunicazioni": "Comunicazioni",
    "registrazione": "Registrazione contratti e atti",
}
AE_PUBBLICO = ["cittadini", "imprese", "professionisti", "intermediari", "enti-e-pa"]
# pagine di menu del portale (per tipo di utente) e indici di area che elencano le schede
AE_MENU = ["agevolazioni", "dichiarazioni", "pagamenti", "rimborsi", "fabbricati-e-terreni",
           "accertamenti-e-regolarizzazioni", "istanze", "comunicazioni", "registrazione-contratti-atti"]
AE_MENU_CITTADINI = ["agevolazioni", "dichiarazioni", "pagamenti-e-rimborsi", "fabbricati-e-terreni",
                     "accertamenti-e-regolarizzazioni", "istanze-e-comunicazioni", "registrazione-contratti-atti"]
AE_INDICI = ["agevolazioni", "dichiarazioni", "pagamenti", "rimborsi", "istanze", "comunicazioni"]
MESI = {m: i for i, m in enumerate(["gennaio", "febbraio", "marzo", "aprile", "maggio", "giugno", "luglio", "agosto",
                                    "settembre", "ottobre", "novembre", "dicembre"], 1)}

CNDCEC = "https://commercialisti.it/documenti-studio/"
# Documenti di studio tenuti: solo quelli di taglio operativo (check list, modelli, schemi, linee guida...).
OPERATIVO = re.compile(
    r"check.?list|modelli di|fac.?simile|formulari|modulistic|linee.guida|vademecum|guida|bozz[ae] di|"
    r"schem[ai] di (bilancio|relazione|parere|verbale|atto)|relazione dell.organo|prospett|procedur|manual|"
    r"istruzion|norme di comportamento|operativ|esempi|casi pratici|adempiment|certificazion|verbal|"
    r"principi di (revisione|redazione)|principi consolidati|faq|domande e risposte|prime indicazioni|"
    r"applicativ|template|kit|starting guide", re.I)
NON_OPERATIVO = re.compile(r"^(osservazioni|audizione|relazione del consiglio)", re.I)

SCHEMA = """
CREATE TABLE IF NOT EXISTS schede_pagine (
  url TEXT PRIMARY KEY, scheda_url TEXT, area TEXT, scheda TEXT, titolo TEXT,
  aggiornato TEXT, testo TEXT, hash TEXT, visto_il TEXT
);
CREATE TABLE IF NOT EXISTS schede_link (doc_url TEXT, etichetta TEXT, url TEXT);
CREATE TABLE IF NOT EXISTS schede_sezioni (doc_url TEXT, ordine INTEGER, titolo TEXT, url TEXT);
"""


def _ora() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _pulisci(s: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s or ""))).strip()


def html_md(s: str, base: str = AE) -> str:
    """HTML -> testo leggero con titoli (##), elenchi (-) e paragrafi."""
    s = re.sub(r"(?is)<(script|style|svg|button|form)[^>]*>.*?</\1>", " ", s)
    s = re.sub(r"(?is)<h[1-3][^>]*>(.*?)</h[1-3]>", lambda m: "\n\n## " + _pulisci(m.group(1)) + "\n\n", s)
    s = re.sub(r"(?is)<h[4-6][^>]*>(.*?)</h[4-6]>", lambda m: "\n\n### " + _pulisci(m.group(1)) + "\n\n", s)
    s = re.sub(r"(?is)<a[^>]+href=[\"']([^\"']+)[\"'][^>]*>(.*?)</a>",
               lambda m: _link_md(m.group(2), m.group(1), base), s)
    s = re.sub(r"(?i)<li[^>]*>", "\n- ", s)
    s = re.sub(r"(?i)<br\s*/?>", "\n", s)
    s = re.sub(r"(?i)</(p|div|li|tr|ul|ol|table|section)>", "\n", s)
    s = re.sub(r"(?i)</t[dh]>", " | ", s)
    s = re.sub(r"<[^>]+>", " ", s)
    s = html.unescape(s).replace("\xa0", " ")
    s = re.sub(r"[ \t]+", " ", s)
    s = re.sub(r" *\n *", "\n", s)
    s = re.sub(r"\n-\s*\n", "\n", s)
    s = re.sub(r"\n{3,}", "\n\n", s)
    return s.strip()


def _link_md(testo: str, href: str, base: str = AE) -> str:
    t = _pulisci(testo)
    if not t:
        return " "
    href = html.unescape(href)
    if href.startswith("/"):
        href = base + href
    if not href.startswith("http"):
        return t
    return f"[{t}]({href})"


def _data_it(s: str) -> str | None:
    m = re.search(r"(\d{1,2})\s+([a-zA-Z]+)\s+(\d{4})", s or "")
    if m and m.group(2).lower() in MESI:
        return f"{m.group(3)}-{MESI[m.group(2).lower()]:02d}-{int(m.group(1)):02d}"
    m = re.search(r"(\d{1,2})/(\d{1,2})/(\d{4})", s or "")
    if m:
        return f"{m.group(3)}-{int(m.group(2)):02d}-{int(m.group(1)):02d}"
    return None


def _norm(url: str) -> str | None:
    """URL canonico di una pagina di scheda AdE, o None se non è una scheda."""
    u = urllib.parse.urljoin(AE + "/", html.unescape(url)).split("#")[0].split("?")[0].rstrip("/")
    u = u.replace("/portale/web/guest/schede/", "/portale/schede/").replace("http://", "https://")
    if not u.startswith(AE + "/portale/schede/"):
        return None
    parti = u[len(AE + "/portale/schede/"):].split("/")
    if len(parti) < 2 or not parti[1] or re.search(r"\.(pdf|zip|xls|xlsx|doc|docx|p7m|exe|jar)$", u, re.I):
        return None
    return u


def _radice(u: str) -> str:
    """Radice della scheda (area/scheda), senza il suffisso del tipo di utente (moss-imprese -> moss)."""
    p = u[len(AE + "/portale/schede/"):].split("/")
    return AE + "/portale/schede/" + p[0] + "/" + re.sub(SUFF_PUBBLICO, "", p[1])


SUFF_PUBBLICO = r"-(cittadini|imprese|professionisti|intermediari|enti-e-pa)$"


def _link_schede(b: str) -> set[str]:
    out = set()
    for h in re.findall(r'href=["\']([^"\'#]+)["\']', b):
        u = _norm(h)
        if u:
            out.add(u)
    return out


def _pagina_ae(b: str) -> dict:
    """Titolo, data di aggiornamento, briciole di pane e testo di una pagina di scheda AdE."""
    tit = re.search(r'data-analytics-asset-title="([^"]*)"', b)
    h1 = re.search(r"(?is)<h1[^>]*>(.*?)</h1>", b)
    titolo = _pulisci(html.unescape(tit.group(1)) if tit else (h1.group(1) if h1 else ""))
    bric = []  # [(etichetta, url canonico o None)]
    m = re.search(r'(?is)<(?:ol|ul)[^>]+class="[^"]*breadcrumb[^"]*"[^>]*>(.*?)</(?:ol|ul)>', b)
    if m:
        for li in re.findall(r"(?is)<li[^>]*>(.*?)</li>", m.group(1)):
            x = _pulisci(li)
            if x and not x.lower().startswith("ti trovi in"):
                h = re.search(r'href=["\']([^"\']+)["\']', li)
                bric.append((x, _norm(h.group(1)) if h else None))
    i = b.find('class="journal-content-article')
    testo = ""
    if i >= 0:
        i = b.find(">", i) + 1
        fine = len(b)
        for marca in ("<footer", 'id="footer', 'class="footer', "it-footer"):
            j = b.find(marca, i)
            if 0 < j < fine:
                fine = j
        corpo = b[i:fine]
        corpo = re.sub(r"(?is)<h1[^>]*>.*?</h1>", " ", corpo, count=1)
        corpo = re.sub(r"(?is)<nav[^>]*>.*?</nav>", " ", corpo)
        testo = html_md(corpo)
        testo = re.sub(r"^\s*Ultimo aggiornamento:[^\n]*\n?", "", testo).strip()
        # code della pagina (condivisione, valutazione) che seguono il contenuto
        testo = re.split(r"\n(?:Valuta questo sito|Condividi|Torna su|Hai trovato utile)", testo)[0].strip()
    agg = re.search(r"Ultimo aggiornamento:\s*([^<\n]{6,30})", b)
    return {"titolo": titolo, "aggiornato": _data_it(agg.group(1)) if agg else None, "bric": bric, "testo": testo}


def cmd_schede(args):
    base = cartella_dati(args.dir)
    db = apri_db(base)
    db.executescript(SCHEMA)
    rete = Rete()
    bdf.PAUSA = args.pausa
    if args.ricostruisci:
        _documenti_ade(db)
        return
    fonti = [f.strip().lower() for f in (args.fonti or "ade,cndcec,suap,ader").split(",") if f.strip()]
    if "ader" in fonti:
        _ader(db, rete, args)
    if "ade" in fonti:
        _schede_ade(db, rete, args)
    if "cndcec" in fonti:
        _cndcec(db, rete, args)
    if "suap" in fonti:
        _suap(db, rete, args)
    db.commit()


def _get(rete, url, tentativi=2) -> tuple[str, str] | None:
    try:
        return url, rete.get(url, tentativi=tentativi).decode("utf-8", "replace")
    except Exception as e:  # noqa: BLE001
        if "404" not in str(e):
            print(f"  ! {url}: {e}")
        return None


def _schede_ade(db, rete, args):
    print("=== Schede informative dell'Agenzia delle Entrate ===")
    semi = [f"{AE}/portale/web/guest/schede/{a}" for a in AE_INDICI]
    for p in AE_PUBBLICO:
        voci = AE_MENU_CITTADINI if p == "cittadini" else AE_MENU
        semi += [f"{AE}/portale/{p}/{m}" for m in voci]
    coda: deque[str] = deque()
    viste: set[str] = set()
    for u in semi:
        r = _get(rete, u, tentativi=1)
        if r:
            for l in sorted(_link_schede(r[1])):
                if l not in viste:
                    viste.add(l)
                    coda.append(l)
    # anche le pagine già note, così l'aggiornamento non perde le schede non più nei menu
    for (u,) in db.execute("SELECT url FROM schede_pagine"):
        if u not in viste:
            viste.add(u)
            coda.append(u)
    print(f"  {len(coda)} pagine di partenza dai menu")
    n = cambiate = 0
    pagine_viste = set()
    while coda and n < args.max_pagine:
        u = coda.popleft()
        r = _get(rete, u)
        n += 1
        if not r:
            continue
        b = r[1]
        for l in _link_schede(b):
            if l not in viste:
                viste.add(l)
                coda.append(l)
        p = _pagina_ae(b)
        # pagine indice ("In questa sezione, che puoi navigare utilizzando il menu...") e pagine vuote
        if len(p["testo"]) < 40 or (len(p["testo"]) < 400 and p["testo"].startswith("In questa sezione")):
            continue
        pagine_viste.add(u)
        rad = _radice(u)
        area_slug = rad.split("/")[-2]
        # nome della scheda: la voce delle briciole che punta alla radice della scheda
        # (tra area e scheda può esserci un gruppo, es. "Regimi opzionali")
        bric = p["bric"]
        con_link = [e for e, l in bric[:-1] if l]
        if con_link:
            scheda = con_link[-1]
        elif bric:
            scheda = bric[-1][0] if u == rad or len(bric) <= 4 else bric[-2][0]
        else:
            scheda = p["titolo"]
        h = hashlib.sha1(p["testo"].encode()).hexdigest()
        vecchio = db.execute("SELECT hash FROM schede_pagine WHERE url=?", (u,)).fetchone()
        if not vecchio or vecchio[0] != h:
            cambiate += 1
        db.execute("INSERT OR REPLACE INTO schede_pagine VALUES (?,?,?,?,?,?,?,?,?)",
                   (u, rad, AE_AREE.get(area_slug, area_slug.capitalize()), scheda, p["titolo"],
                    p["aggiornato"], p["testo"], h, _ora()))
        if n % 50 == 0:
            db.commit()
            print(f"  ... {n} pagine lette, {len(coda)} in coda, {cambiate} nuove o cambiate")
    db.commit()
    print(f"  {n} pagine lette, {len(pagine_viste)} con contenuto, {cambiate} nuove o cambiate")
    _documenti_ade(db)


def _documenti_ade(db):
    """Un documento ricercabile per scheda, con un frammento per sottopagina (testi uguali uniti)."""
    from fonti import _inserisci
    righe = db.execute("SELECT url, scheda_url, area, scheda, titolo, aggiornato, testo, hash FROM schede_pagine "
                       "ORDER BY scheda_url, url").fetchall()
    schede: dict[str, list] = {}
    tenuti: set[str] = set()
    for r in righe:
        schede.setdefault(r[1], []).append(r)
    for rad, pagine in schede.items():
        # ordine: la radice, poi "che cos'è / informazioni", poi le altre
        def chiave(r):
            t = (r[4] or "").lower()
            return (r[0] != rad, not re.search(r"che cos|informazioni|scheda informativa|infogen|cosa", t + r[0]), r[0])
        pagine.sort(key=chiave)
        nomi = [r[3] for r in pagine if r[3]]
        nome = max(set(nomi), key=nomi.count) if nomi else pagine[0][4]
        pezzi, visti, sez = [], set(), []
        for r in pagine:
            if r[7] in visti:
                continue
            visti.add(r[7])
            sotto = re.sub(r"^" + re.escape(nome) + r"\s*[-–:]\s*", "", r[4] or "").strip() or r[4]
            sotto = re.sub(r"^Titolo\s+", "", sotto)
            pezzi.append((sotto[:120], r[6]))
            sez.append((sotto[:120], r[0]))
        date = [r[5] for r in pagine if r[5]]
        data = max(date) if date else None
        area = pagine[0][2]
        note = (f"Scheda informativa dell'Agenzia delle Entrate, area {area}: {len(pezzi)} sezioni. "
                "Testo delle pagine del sito alla data del download.")
        link = rad if any(r[0] == rad for r in pagine) else pagine[0][0]
        _inserisci(db, "scheda-ade", nome, f"Agenzia delle Entrate · {area}", data, link, None,
                   "Agenzia delle Entrate - Schede informative", pezzi, note=note, sostituisci=True,
                   anno=datetime.now().year)
        tenuti.add(link)
        db.execute("DELETE FROM schede_sezioni WHERE doc_url=?", (link,))
        db.executemany("INSERT INTO schede_sezioni VALUES (?,?,?,?)",
                       [(link, i, t, u) for i, (t, u) in enumerate(sez)])
    for (u,) in db.execute("SELECT url FROM documenti WHERE tipo='scheda-ade'").fetchall():
        if u not in tenuti:
            _togli(db, u)
    db.commit()
    print(f"  {len(schede)} schede AdE nella banca dati")


def _cndcec(db, rete, args):
    print("=== Documenti di studio operativi del CNDCEC ===")
    elenco = {}
    for suff in ["", "?consiliatura_=2026-2030", "?consiliatura_=2022-2026", "?consiliatura_=2017-2021"]:
        r = _get(rete, CNDCEC + suff)
        if not r:
            continue
        for h, t in re.findall(r'(?is)<a[^>]+href=["\'](https://commercialisti\.it/documenti-studio/[^"\'/?#]+/)["\'][^>]*>(.*?)</a>', r[1]):
            t = _pulisci(t)
            if t and len(t) > len(elenco.get(h, "")):
                elenco[h] = t
    presenti = {u for (u,) in db.execute("SELECT url FROM documenti WHERE tipo='cndcec-documento'")}
    print(f"  {len(elenco)} documenti nell'elenco, {len(presenti)} già presenti")
    from fonti import _inserisci
    nuovi = scartati = 0
    for u, t in sorted(elenco.items()):
        if u in presenti and not args.aggiorna:
            continue
        r = _get(rete, u)
        if not r:
            continue
        b = r[1]
        h1 = re.search(r"(?is)<h1[^>]*>(.*?)</h1>", b)
        titolo = _pulisci(h1.group(1)) if h1 else t
        if not OPERATIVO.search(titolo) or NON_OPERATIVO.search(titolo):
            scartati += 1
            _togli(db, u)
            continue
        area = re.search(r"(?is)Area di delega:\s*</strong>\s*(.*?)</div>", b)
        area = _pulisci(area.group(1)) if area else ""
        data = re.search(r"(?is)Data pubblicazione:\s*</strong>\s*<span>([^<]+)</span>", b)
        data = _data_it(data.group(1)) if data else None
        # lo stesso documento pubblicato sotto due aree di delega: lo tengo una volta sola
        doppio = db.execute("SELECT url FROM documenti WHERE tipo='cndcec-documento' AND titolo=? AND data IS ? "
                            "AND url<>?", (titolo, data, u)).fetchone()
        if doppio:
            _togli(db, u)
            continue
        allegati = []
        for href, lab in re.findall(r'(?is)<a[^>]+href=["\'](https?://[^"\']+\.pdf)["\'][^>]*?aria-label=["\']([^"\']*)["\']', b):
            allegati.append((html.unescape(lab).strip() or href.rsplit("/", 1)[-1], href))
        if not allegati:
            for href in re.findall(r'href=["\'](https?://commercialisti\.it/wp-content/uploads/[^"\']+\.pdf)["\']', b):
                allegati.append((href.rsplit("/", 1)[-1], href))
        allegati = list(dict.fromkeys(allegati))
        i = b.find("Data pubblicazione")
        descr = ""
        if i > 0:
            pezzo = b[i:i + 20000]
            par = [p for p in (_pulisci(x) for x in re.findall(r"(?is)<p[^>]*>(.*?)</p>", pezzo)) if len(p) > 60]
            descr = " ".join(par)[:800]
        db.execute("DELETE FROM schede_link WHERE doc_url=?", (u,))
        db.executemany("INSERT INTO schede_link VALUES (?,?,?)", [(u, e, l) for e, l in allegati])
        righe = [titolo, f"Area di delega: {area}" if area else "", descr,
                 "Allegati: " + "; ".join(e for e, _ in allegati) if allegati else ""]
        testo = "\n".join(x for x in righe if x)
        note = ("Documento di studio del Consiglio nazionale dei dottori commercialisti: solo titolo, dati e link; "
                "il testo integrale è nel PDF sul sito del CNDCEC.")
        _inserisci(db, "cndcec-documento", titolo, area or "CNDCEC", data, u, None, "CNDCEC - Documenti di studio",
                   [("documento", testo)], note=note, sostituisci=True, anno=int(data[:4]) if data else None)
        db.commit()
        nuovi += 1
        print(f"  + {titolo[:100]}")
    print(f"  {nuovi} documenti operativi nuovi o aggiornati, {scartati} non operativi scartati")


# ===================================================================== SUAP - impresainungiorno.gov.it
SUAP = "https://www.impresainungiorno.gov.it"
SUAP_SEZ = {  # primo segmento dopo /web/ -> etichetta
    "l-impresa-e-il-comune": "L'impresa e il Comune (SUAP)",
    "l-impresa-e-la-pa-centrale": "L'impresa e la PA centrale",
    "l-impresa-e-l-europa": "L'impresa e l'Europa",
    "helpdesk": "Help Desk",
    "regole-tecniche": "Regole tecniche",
}
SUAP_SEMI = [SUAP + "/web/l-impresa-e-il-comune/home", SUAP + "/web/l-impresa-e-il-comune/requisiti-e-funzioni-del-suap",
             SUAP + "/web/l-impresa-e-la-pa-centrale/home", SUAP + "/web/l-impresa-e-l-europa/home",
             SUAP + "/web/helpdesk", SUAP + "/web/helpdesk/guide", SUAP + "/web/helpdesk/faq",
             SUAP + "/web/helpdesk/per-la-pa", SUAP + "/web/regole-tecniche"]
SUAP_SALTA = re.compile(r"/(login|agenda|agenda-pa|news|search|contatti|privacy|informativa-privacy|note-legali|"
                        r"mappe-del-sito|test-login|prova1|suap-collaudo)(/|$)|/-/|/c/portal", re.I)


def _suap_norm(h: str) -> str | None:
    u = urllib.parse.urljoin(SUAP + "/", html.unescape(h)).split("#")[0].split("?")[0].rstrip("/")
    u = u.replace("http://", "https://")
    if not u.startswith(SUAP + "/web/") or SUAP_SALTA.search(u[len(SUAP):]):
        return None
    if u.split("/")[4] not in SUAP_SEZ or re.search(r"\.(pdf|zip|xls|xlsx|doc|docx|p7m|xml|xsd|jpg|png)$", u, re.I):
        return None
    return u


def _div(b: str, i: int) -> str:
    """Contenuto del <div> che si apre in posizione i (conta le aperture e chiusure annidate)."""
    j, liv = b.find(">", i) + 1, 1
    for m in re.finditer(r"(?i)<(/?)div\b", b[j:]):
        liv += -1 if m.group(1) else 1
        if liv == 0:
            return b[j:j + m.start()]
    return b[j:]


def _suap(db, rete, args):
    print("=== SUAP - portale impresainungiorno.gov.it ===")
    from fonti import _inserisci
    coda, visti, tenuti, hash_visti = deque(SUAP_SEMI), set(SUAP_SEMI), set(), set()
    lette = nuovi = 0
    completo = True
    while coda:
        if lette >= args.max_pagine:
            completo = False
            break
        u = coda.popleft()
        r = _get(rete, u, tentativi=1 if u in SUAP_SEMI else 2)
        lette += 1
        if not r:
            continue
        b = r[1]
        for h in re.findall(r'href=["\']([^"\'#]+)["\']', b):
            v = _suap_norm(h)
            if v and v not in visti:
                visti.add(v)
                coda.append(v)
        # blocchi di contenuto della pagina, senza banner, box e menu ripetuti su più pagine
        blocchi = [_div(b, m.start()) for m in re.finditer(
            r'<div class="journal-content-article[^>]*?(?:data-analytics-asset-title="([^"]*)")?[^>]*>', b)
            if not re.match(r"(?i)\s*(banner|box|men[uù]|highlights?|footer)\b", html.unescape(m.group(1) or ""))]
        tit = re.search(r"(?is)<title>(.*?)</title>", b)
        titolo = _pulisci(html.unescape(tit.group(1))).split(" - ")[0].strip() if tit else ""
        if not titolo or titolo.lower() in ("lombardia", "home"):
            t2 = re.search(r'data-analytics-asset-title="([^"]*)"', b)
            titolo = _pulisci(html.unescape(t2.group(1))) if t2 else u.rsplit("/", 1)[-1].replace("-", " ").capitalize()
        testo = "\n\n".join(t for t in (html_md(x, SUAP) for x in blocchi) if len(t) >= 150)
        testo = re.sub(r"\n(?:Torna su|Condividi)\b.*$", "", testo, flags=re.S).strip()
        if len(testo) < 200:
            continue  # pagine di menu o di servizio
        hs = hashlib.sha1(testo.encode()).hexdigest()
        if hs in hash_visti:
            continue  # stessa pagina pubblicata in due sezioni
        hash_visti.add(hs)
        sez = SUAP_SEZ[u.split("/")[4]]
        allegati = []
        for x in blocchi:
            for href, lab in re.findall(r'(?is)<a[^>]+href=["\']([^"\']*/documents/[^"\']+)["\'][^>]*>(.*?)</a>', x):
                allegati.append((_pulisci(lab) or href.rsplit("/", 2)[-2], urllib.parse.urljoin(SUAP + "/", html.unescape(href))))
        allegati = list(dict.fromkeys(allegati))
        agg = re.search(r"(?i)(?:aggiornat[oa]|ultimo aggiornamento)\s*(?:al|il)?\s*:?\s*(\d{1,2}[/ ]\w+[/ ]\d{4})", testo)
        data = _data_it(agg.group(1)) if agg else None
        db.execute("DELETE FROM schede_link WHERE doc_url=?", (u,))
        db.executemany("INSERT INTO schede_link VALUES (?,?,?)", [(u, e, l) for e, l in allegati])
        note = ("Pagina del portale nazionale impresainungiorno.gov.it (Camere di commercio, Comuni e MIMIT) "
                "alla data del download: prima di applicarla controlla la pagina ufficiale.")
        _inserisci(db, "suap-scheda", titolo or u.rsplit("/", 1)[-1], f"Impresainungiorno · {sez}", data, u, None,
                   "Impresainungiorno - SUAP", [(titolo[:120], testo)], note=note, sostituisci=True,
                   anno=int(data[:4]) if data else datetime.now().year)
        tenuti.add(u)
        nuovi += 1
        if nuovi % 20 == 0:
            db.commit()
        print(f"  + {sez} · {titolo[:90]}")
    if completo:
        for (u,) in db.execute("SELECT url FROM documenti WHERE tipo='suap-scheda'").fetchall():
            if u not in tenuti:
                _togli(db, u)
    db.commit()
    print(f"  {lette} pagine lette, {nuovi} pagine SUAP con contenuto nella banca dati")


# ===================================================================== Agenzia delle entrate-Riscossione
ADER = "https://www.agenziaentrateriscossione.gov.it"
ADER_SEZ = [  # (prefisso del percorso, etichetta)
    ("/it/Per-saperne-di-piu/", "Per saperne di più"), ("/it/cittadini/", "Cittadini"),
    ("/it/imprese/", "Imprese e professionisti"), ("/it/enti/", "Enti creditori"),
    ("/it/prossime-scadenze/", "Scadenze"), ("/it/modulistica/", "Modulistica"),
    ("/it/il-gruppo/lagenzia-comunica/novita/", "Novità"),
    ("/it/il-gruppo/lagenzia-comunica/comunicati-stampa/", "Comunicati stampa"),
]
# PDF di cui conservare il testo: FAQ, guide, vademecum, provvedimenti e comunicati
ADER_PDF_TESTO = re.compile(r"faq|guida|vademecum|domande|prospetto|provvediment|direttiv|circolar|comunicat|"
                            r"definizione|rottamazion|stralcio|rateizz", re.I)


def _ader_norm(h: str) -> str | None:
    u = urllib.parse.urljoin(ADER + "/", html.unescape(h)).split("#")[0].split("?")[0]
    u = u.replace("http://", "https://")
    if not u.startswith(ADER + "/it/"):
        return None
    p = u[len(ADER):]
    if not any(p.startswith(s) for s, _ in ADER_SEZ) or re.search(r"\.(pdf|zip|xls|xlsx|doc|docx|p7m|jpg|png)$", p, re.I):
        return None
    return u if u.endswith("/") else u + "/"


def _ader(db, rete, args):
    print("=== Agenzia delle entrate-Riscossione ===")
    from fonti import _inserisci
    semi = [ADER + s for s, _ in ADER_SEZ]
    coda, visti, tenuti, hash_visti = deque(semi), set(semi), set(), set()
    pdf: dict[str, tuple[str, str]] = {}  # url pdf -> (etichetta, sezione)
    lette = nuovi = 0
    completo = True
    while coda:
        if lette >= args.max_pagine:
            completo = False
            break
        u = coda.popleft()
        r = _get(rete, u)
        lette += 1
        if not r:
            continue
        b = r[1]
        for h in re.findall(r'href=["\']([^"\'#]+)["\']', b):
            v = _ader_norm(h)
            if v and v not in visti:
                visti.add(v)
                coda.append(v)
        i = b.find('class="mainTitle"')
        if i < 0:
            continue
        j = b.find("<footer", i)
        corpo = b[b.rfind("<", 0, i):j if j > 0 else len(b)]
        h1 = re.search(r"(?is)<h1[^>]*>(.*?)</h1>", corpo)
        titolo = _pulisci(h1.group(1)) if h1 else u.rstrip("/").rsplit("/", 1)[-1]
        corpo = re.sub(r"(?is)<h1[^>]*>.*?</h1>", " ", corpo, count=1)
        testo = html_md(corpo, ADER)
        testo = re.split(r"\n(?:Condividi|Torna su|Valuta questa pagina|Questa pagina ti è stata utile)", testo)[0].strip()
        p = u[len(ADER):]
        sez = next(lab for s, lab in ADER_SEZ if p.startswith(s))
        # per gli approfondimenti il gruppo è l'argomento (es. Rottamazione-quinquies), dalle briciole di pane
        bric = [_pulisci(x) for x in re.findall(r'(?is)<li[^>]*class="[^"]*breadcrumb-item[^"]*"[^>]*>(.*?)</li>', b)]
        bric = [x for x in bric if x and not x.lower().startswith(("ti trovi", "home"))]
        if sez == "Per saperne di più" and len(bric) >= 2:
            sez = bric[1] if bric[1] != "Archivio" or len(bric) < 3 else "Archivio · " + bric[2]
        for href, lab in re.findall(r'(?is)<a[^>]+href=["\']([^"\']+\.pdf)["\'][^>]*>(.*?)</a>', corpo):
            pu = urllib.parse.urljoin(ADER + "/", html.unescape(href))
            if pu.startswith(ADER) and pu not in pdf:
                pdf[pu] = (_pulisci(lab) or pu.rsplit("/", 1)[-1], sez)
        allegati = list(dict.fromkeys((_pulisci(lab) or href.rsplit("/", 1)[-1], urllib.parse.urljoin(ADER + "/", html.unescape(href)))
                                      for href, lab in re.findall(r'(?is)<a[^>]+href=["\']([^"\']+\.pdf)["\'][^>]*>(.*?)</a>', corpo)))
        if len(testo) < 150:
            continue
        hs = hashlib.sha1(testo.encode()).hexdigest()
        if hs in hash_visti:
            continue  # stessa pagina per cittadini e imprese
        hash_visti.add(hs)
        data = _data_it(testo[:400]) if sez in ("Novità", "Comunicati stampa") else None
        db.execute("DELETE FROM schede_link WHERE doc_url=?", (u,))
        db.executemany("INSERT INTO schede_link VALUES (?,?,?)", [(u, e, l) for e, l in allegati[:40]])
        note = "Pagina del sito di Agenzia delle entrate-Riscossione alla data del download: verifica la pagina ufficiale."
        _inserisci(db, "ader-pagina", titolo, f"Agenzia Entrate-Riscossione · {sez}", data, u, None,
                   "Agenzia delle entrate-Riscossione", [(titolo[:120], testo)], note=note, sostituisci=True,
                   anno=int(data[:4]) if data else datetime.now().year)
        tenuti.add(u)
        nuovi += 1
        if nuovi % 20 == 0:
            db.commit()
        print(f"  + {sez} · {titolo[:90]}")
    # testo dei PDF informativi (FAQ, guide, comunicati, provvedimenti)
    npdf = 0
    for pu, (lab, sez) in sorted(pdf.items()):
        if not ADER_PDF_TESTO.search(pu + " " + lab) or re.search(r"(?i)tedesc|deutsch|[_-]de\.pdf$", pu + " " + lab):
            continue
        if len(lab) < 20 or re.match(r"(?i)(leggi|consulta|scarica|scopri|clicca|elenco|qui\b|vai|documentazione)", lab):
            lab = re.sub(r"[_-]+", " ", urllib.parse.unquote(pu.rsplit("/", 1)[-1])[:-4]).strip()  # nome del file
        tenuti.add(pu)
        if db.execute("SELECT 1 FROM documenti WHERE url=?", (pu,)).fetchone() and not args.aggiorna:
            continue
        try:
            pagine = bdf.testo_pdf(rete.get(pu))
        except Exception as e:  # noqa: BLE001
            print(f"  ! {pu}: {e}")
            continue
        pezzi = [(f"pag. {n}", t) for n, t in enumerate(pagine, 1) if t.strip()]
        if not pezzi:
            continue
        data = _data_it(pu) or _data_it(" ".join(t for _, t in pezzi[:1])[:600])
        m = re.search(r"_(\d{2})(\d{2})(20\d{2})\.pdf$", pu)  # comunicati: ..._26112026.pdf
        if m:
            data = f"{m.group(3)}-{m.group(2)}-{m.group(1)}"
        _inserisci(db, "ader-documento", lab[:200], f"Agenzia Entrate-Riscossione · {sez}", data, pu, None,
                   "Agenzia delle entrate-Riscossione", pezzi, pagine=len(pagine), sostituisci=True,
                   note="Testo del PDF pubblicato da Agenzia delle entrate-Riscossione.",
                   anno=int(data[:4]) if data else datetime.now().year)
        db.commit()
        npdf += 1
        print(f"  + PDF · {lab[:90]}")
    if completo:
        for (u,) in db.execute("SELECT url FROM documenti WHERE tipo IN ('ader-pagina','ader-documento')").fetchall():
            if u not in tenuti:
                _togli(db, u)
    db.commit()
    print(f"  {lette} pagine lette, {nuovi} pagine AdER e {npdf} PDF nuovi o aggiornati")


def _togli(db, url):
    r = db.execute("SELECT id FROM documenti WHERE url=?", (url,)).fetchone()
    if r:
        db.execute("DELETE FROM frammenti WHERE doc_id=?", (r[0],))
        db.execute("DELETE FROM documenti WHERE id=?", (r[0],))
        db.execute("DELETE FROM schede_link WHERE doc_url=?", (url,))


def cmd_scheda(args):
    """Mostra le schede operative che contengono le parole indicate (titolo) o il testo di una scheda."""
    db = apri_db(cartella_dati(args.dir))
    db.executescript(SCHEMA)
    par = [f"%{t.lower()}%" for t in args.parole]
    sql = ("SELECT id, tipo, titolo, oggetto, data, url FROM documenti WHERE tipo IN "
           "('scheda-ade','cndcec-documento','sari-scheda','suap-scheda','ader-pagina','ader-documento')" + "".join(" AND lower(titolo) LIKE ?" for _ in par))
    righe = db.execute(sql + " ORDER BY tipo, titolo", par).fetchall()
    if args.testo and len(righe) == 1:
        d = righe[0]
        print(f"{d[2]}\n{d[3]} · aggiornata {d[4]}\n{d[5]}\n")
        if d[1] == "scheda-ade":
            for t, u, agg, testo in db.execute(
                    "SELECT titolo, url, aggiornato, testo FROM schede_pagine WHERE scheda_url="
                    "(SELECT scheda_url FROM schede_pagine WHERE url=?) ORDER BY url", (d[5],)):
                print(f"\n=== {t} ({agg or 's.d.'})\n{u}\n\n{testo}")
        else:
            for (t,) in db.execute("SELECT testo FROM frammenti WHERE doc_id=?", (d[0],)):
                print(t)
            for e, l in db.execute("SELECT etichetta, url FROM schede_link WHERE doc_url=?", (d[5],)):
                print(f"- {e}: {l}")
        return
    print(f"{len(righe)} schede")
    for i, tp, t, o, d, u in righe:
        print(f"[{i}] {tp} · {t}\n     {o} · {d or 's.d.'} · {u}")


def registra(sp):
    s = sp.add_parser("schede", help="schede operative: schede informative AdE, documenti operativi CNDCEC, "
                                     "pagine SUAP di impresainungiorno.gov.it")
    s.add_argument("--fonti", help="ade,cndcec,suap,ader (default tutte)")
    s.add_argument("--max-pagine", type=int, default=6000, help="limite di pagine da leggere per fonte (AdE, SUAP)")
    s.add_argument("--pausa", type=float, default=1.0, help="secondi tra le richieste")
    s.add_argument("--aggiorna", action="store_true", help="CNDCEC: rilegge anche i documenti già presenti")
    s.add_argument("--ricostruisci", action="store_true",
                   help="rigenera le schede AdE dalle pagine già scaricate, senza scaricare nulla")
    s.set_defaults(f=cmd_schede)

    s = sp.add_parser("scheda", help="cerca le schede operative per titolo; con --testo mostra la scheda")
    s.add_argument("parole", nargs="*")
    s.add_argument("--testo", action="store_true", help="se ne trova una sola, ne stampa tutto il testo")
    s.set_defaults(f=cmd_scheda)
