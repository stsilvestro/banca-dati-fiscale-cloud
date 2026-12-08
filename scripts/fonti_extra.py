"""Prassi di altri enti: ANAC, INAIL, Ministero del Lavoro, Agenzia delle Dogane e dei Monopoli,
e istruzioni ufficiali dei modelli dichiarativi dell'Agenzia delle Entrate.

Condizioni d'uso verificate il 07/12/2026:
- ANAC: licenza CC BY 4.0;
- Ministero del Lavoro: testi pubblicati per consultazione e informazione;
- INAIL, ADM: nessun divieto di riproduzione (ADM vieta solo il deep linking);
- Agenzia delle Entrate: fonte già in uso.
Circolari, delibere e provvedimenti sono atti ufficiali (art. 5 L. 633/1941).

Comando: bdf.py prassi-enti [--enti inail,lavoro,adm,modelli] [--max N] [--aggiorna]
Ogni ente si ferma quando trova una pagina d'elenco senza atti nuovi (aggiornamento incrementale),
salvo --completo, che scorre tutto l'elenco.
"""
from __future__ import annotations

import html
import re
import urllib.parse
from datetime import datetime

import bdf
from bdf import Rete, apri_db, cartella_dati, html_a_testo, testo_pdf
from fonti import _inserisci

MESI = {m: i for i, m in enumerate(["gennaio", "febbraio", "marzo", "aprile", "maggio", "giugno", "luglio", "agosto",
                                     "settembre", "ottobre", "novembre", "dicembre"], 1)}
MESI.update({m[:3]: i for m, i in list(MESI.items())})


def data_da_testo(s: str) -> str | None:
    s = (s or "").lower()
    m = re.search(r"(\d{1,2})[./-](\d{1,2})[./-](\d{4})", s)
    if m:
        g, me, a = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if 1 <= me <= 12 and 1 <= g <= 31:
            return f"{a}-{me:02d}-{g:02d}"
    m = re.search(r"(\d{1,2})\s*(?:°|º)?\s*(gennaio|febbraio|marzo|aprile|maggio|giugno|luglio|agosto|settembre|ottobre|"
                  r"novembre|dicembre|gen|feb|mar|apr|mag|giu|lug|ago|set|ott|nov|dic)\w*\.?\s+(\d{4})", s)
    if m:
        return f"{m.group(3)}-{MESI[m.group(2)]:02d}-{int(m.group(1)):02d}"
    m = re.search(r"(\d{2})(\d{2})(20\d{2})(?!\d)", s)  # 27102026
    if m and 1 <= int(m.group(2)) <= 12 and 1 <= int(m.group(1)) <= 31:
        return f"{m.group(3)}-{m.group(2)}-{m.group(1)}"
    return None


def pulisci(s: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s or ""))).strip()


def pezzi_pdf(dati: bytes, etichetta: str = "") -> list[tuple[str, str]]:
    pag = testo_pdf(dati)
    pre = f"{etichetta} - " if etichetta else ""
    return [(f"{pre}pag. {i}", t) for i, t in enumerate(pag, 1) if t and t.strip()]


def contenuto_principale(pagina: str) -> str:
    m = re.search(r"(?is)<main\b.*?</main>", pagina) or re.search(r"(?is)<article\b.*?</article>", pagina)
    return html_a_testo(m.group(0) if m else pagina)


class Ente:
    """Base comune: noti (url già in banca dati), contatori, inserimento."""
    nome = ""
    fonte = ""

    def __init__(self, db, rete: Rete, args):
        self.db, self.rete, self.args = db, rete, args
        self.noti = {u for (u,) in db.execute("SELECT url FROM documenti WHERE fonte=?", (self.fonte,))}
        self.nuovi = 0

    def basta(self) -> bool:
        return bool(self.args.max and self.nuovi >= self.args.max)

    def get(self, url: str) -> bytes | None:
        try:
            return self.rete.get(url)
        except Exception as e:  # noqa: BLE001
            print(f"  ! {url}: {e}")
            return None

    def salva(self, tipo, titolo, oggetto, data, url, pezzi, note=None):
        if not pezzi:
            print(f"  ! senza testo: {titolo}")
            return
        _inserisci(self.db, tipo, titolo, oggetto, data, url, None, self.fonte, pezzi, pagine=len(pezzi), note=note,
                   sostituisci=self.args.aggiorna)
        self.db.commit()
        self.noti.add(url)
        self.nuovi += 1
        print(f"  + {titolo}"[:160])


# ------------------------------------------------------------------------- ANAC
class Anac(Ente):
    nome, fonte = "ANAC", "ANAC"
    BASE = "https://www.anticorruzione.it"
    TIPI = {  # codice tipologia del portale -> tipo in banca dati
        "119152": ("anac-linee-guida", "Linee guida"), "119157": ("anac-regolamento", "Regolamenti"),
        "71645901": ("anac-orientamento", "Orientamenti"), "119174": ("anac-bando-tipo", "Bandi tipo"),
        "119175": ("anac-comunicato", "Comunicati del Presidente"), "119212": ("anac-determinazione", "Determinazioni"),
        "119167": ("anac-parere", "Pareri sulla normativa"), "2475285": ("anac-atto-presidente", "Atti a firma del Presidente"),
        "119160": ("anac-delibera", "Delibere"),
    }

    def esegui(self):
        for cod, (tipo, descr) in self.TIPI.items():
            print(f"\n--- ANAC: {descr} ---")
            start = 1
            while not self.basta():
                u = (f"{self.BASE}/consulta-i-documenti?isDocumentSearchPortlet=true&type={cod}&delta=50"
                     f"&sort=_modifiedDESC&start={start}")
                b = self.get(u)
                if not b:
                    break
                s = b.decode("utf-8", "replace")
                voci = []
                for h, t in re.findall(r'<a[^>]+href="(/-/[^"]+)"[^>]*>(.*?)</a>', s, re.S):
                    t = pulisci(t)
                    if t and (self.BASE + h) not in [v[0] for v in voci]:
                        voci.append((self.BASE + h, t))
                voci = [v for v in voci if not re.search(r"/-/(biblioteca|codice-contratti-digitale|digitalizzazione|"
                                                         r"gestione-contributi|piattaforma|portale-de|pubblicit|segnalazioni|"
                                                         r"servizio-di-registrazione|trasparenza-dei-servizi|whistleblowing)", v[0])]
                if not voci:
                    break
                nuove = [v for v in voci if v[0] not in self.noti or self.args.aggiorna]
                for url, titolo in nuove:
                    self.atto(url, titolo, tipo)
                    if self.basta():
                        break
                if not nuove and not self.args.completo:
                    break
                start += 1

    def atto(self, url, titolo, tipo):
        b = self.get(url)
        if not b:
            return
        s = b.decode("utf-8", "replace")
        tt = re.search(r"<title>(.*?)</title>", s, re.S)
        titolo = pulisci(tt.group(1)).replace(" - www.anticorruzione.it", "") if tt else titolo
        pezzi = []
        pagina = contenuto_principale(s)
        m = re.search(re.escape(titolo[:40]), pagina)
        corpo = pagina[m.start():] if m else pagina
        corpo = re.split(r"Ultimo aggiornamento|Condividi|Argomenti\s+Anticorruzione", corpo)[0]
        if len(corpo) > 80:
            pezzi.append(("scheda", corpo[:20000]))
        pdf = []
        for h in re.findall(r'href="(/documents/[^"]+?\.pdf[^"]*)"', s):
            if h not in pdf:
                pdf.append(h)
        for h in pdf[:4]:
            d = self.get(self.BASE + html.unescape(h))
            if d and d[:4] == b"%PDF":
                nome = urllib.parse.unquote_plus(h.split("/")[4]) if len(h.split("/")) > 4 else "documento"
                pezzi += pezzi_pdf(d, nome[:80])
        self.salva(tipo, f"ANAC - {titolo}", "", data_da_testo(titolo) or data_da_testo(corpo[:600]), url, pezzi)


# ------------------------------------------------------------------------ INAIL
class Inail(Ente):
    nome, fonte = "INAIL", "INAIL"
    BASE = "https://www.inail.it"
    ELENCHI = [("normativa-circolari-inail", "inail-circolare"), ("istruzioni-operative", "inail-istruzione-operativa")]

    def esegui(self):
        for pagina_el, tipo in self.ELENCHI:
            print(f"\n--- INAIL: {pagina_el} ---")
            p = 1
            visti_prima: set[str] = set()
            while not self.basta():
                u = f"{self.BASE}/portale/it/atti-e-documenti/note-provvedimenti-e-istruzioni-operative/{pagina_el}.html" \
                    + (f"?page={p}" if p > 1 else "")
                b = self.get(u)
                if not b:
                    break
                s = b.decode("utf-8", "replace")
                voci = []
                for h, t in re.findall(r'<a[^>]+href="([^"]*/dettaglio\.[^"]+\.html)"[^>]*>(.*?)</a>', s, re.S):
                    h = h if h.startswith("http") else self.BASE + h
                    if h not in [v[0] for v in voci]:
                        voci.append((h, pulisci(t)))
                chiavi = {v[0] for v in voci}
                if not voci or chiavi <= visti_prima:
                    break
                visti_prima |= chiavi
                nuove = [v for v in voci if v[0] not in self.noti or self.args.aggiorna]
                for url, titolo in nuove:
                    self.atto(url, titolo, tipo)
                    if self.basta():
                        break
                if not nuove and not self.args.completo:
                    break
                p += 1

    def atto(self, url, titolo, tipo):
        b = self.get(url)
        if not b:
            return
        s = b.decode("utf-8", "replace")
        tt = re.search(r"<h1[^>]*>(.*?)</h1>", s, re.S)
        titolo = pulisci(tt.group(1)) if tt and pulisci(tt.group(1)) else (titolo or url.rsplit("/", 1)[-1])
        pezzi = []
        pdf = []
        for h in re.findall(r'href="(/content/dam/[^"]+?\.pdf)"', s):
            if h not in pdf:
                pdf.append(h)
        for h in pdf[:6]:
            d = self.get(self.BASE + h)
            if d and d[:4] == b"%PDF":
                pezzi += pezzi_pdf(d, urllib.parse.unquote(h.rsplit("/", 1)[-1])[:80])
        if not pezzi:
            corpo = contenuto_principale(s)
            if len(corpo) > 200:
                pezzi = [("testo", corpo[:30000])]
        data = data_da_testo(titolo) or data_da_testo(url)
        self.salva(tipo, f"INAIL - {titolo}", "", data, url, pezzi)


# ----------------------------------------------------------- Ministero del Lavoro
class Lavoro(Ente):
    nome, fonte = "Ministero del Lavoro", "Ministero del Lavoro"
    BASE = "https://www.lavoro.gov.it"
    TIPI = ["Circolare", "Circolare congiunta", "Circolare Congiunta", "Lettera circolare", "Nota",
            "Decreto Ministeriale", "Decreto Interministeriale", "Direttiva"]

    def esegui(self):
        for tip in self.TIPI:
            print(f"\n--- Lavoro: {tip} ---")
            self.elenco(f"{self.BASE}/documenti-e-norme/normative/Pagine/Normativa?tip={urllib.parse.quote(tip)}",
                        "lavoro-" + tip.lower().replace(" ", "-"))
        print("\n--- Lavoro: interpelli ---")
        self.elenco(f"{self.BASE}/documenti-e-norme/interpelli/Pagine/default?", "lavoro-interpello")

    def elenco(self, base_url, tipo):
        p = 0
        while not self.basta():
            sep = "&" if "?" in base_url and not base_url.endswith("?") else ""
            b = self.get(f"{base_url}{sep}page={p}")
            if not b:
                return
            s = b.decode("utf-8", "replace")
            voci = []
            for blocco in re.findall(r'(?s)<div class="views-row">(.*?)</div>\s*</div>\s*</div>', s):
                m = re.search(r'href="([^"]+)"', blocco)
                t = re.search(r"<h2[^>]*>(.*?)</h2>", blocco, re.S) or re.search(r'aria-label="Vai a ([^"]+)"', blocco)
                o = re.search(r"<p>(.*?)</p>", blocco, re.S)
                if m and t:
                    h = m.group(1) if m.group(1).startswith("http") else self.BASE + m.group(1)
                    voci.append((h, pulisci(t.group(1)), pulisci(o.group(1)) if o else ""))
            if not voci:
                for h in sorted(set(re.findall(r'href="(/documenti-e-norme/interpelli/(?!Pagine)[^"]+)"', s))):
                    voci.append((self.BASE + h, h.rsplit("/", 1)[-1].replace("-", " ").replace(".pdf", "").capitalize(), ""))
            if not voci:
                return
            nuove = [v for v in voci if v[0] not in self.noti or self.args.aggiorna]
            for url, titolo, oggetto in nuove:
                d = self.get(url)
                if d and d[:4] == b"%PDF":
                    pezzi = pezzi_pdf(d)
                elif d:
                    s2 = d.decode("utf-8", "replace")
                    pezzi = []
                    for h in re.findall(r'href="([^"]+\.pdf)"', s2)[:3]:
                        dd = self.get(h if h.startswith("http") else self.BASE + h)
                        if dd and dd[:4] == b"%PDF":
                            pezzi += pezzi_pdf(dd)
                    if not pezzi:
                        pezzi = [("testo", contenuto_principale(s2)[:30000])]
                else:
                    continue
                self.salva(tipo, f"Ministero del Lavoro - {titolo}", oggetto, data_da_testo(titolo) or data_da_testo(url),
                           url, pezzi)
                if self.basta():
                    return
            if not nuove and not self.args.completo:
                return
            p += 1


# ------------------------------------------------- Agenzia delle Dogane e dei Monopoli
class Adm(Ente):
    nome, fonte = "Agenzia delle Dogane e dei Monopoli", "ADM"
    BASE = "https://www.adm.gov.it"
    PAGINE = [("circolari-dogane", "adm-circolare", "Dogane"), ("circolari-energie-alcoli", "adm-circolare", "Accise"),
              ("energie-alcoli-circolari-determinazioni-note", "adm-circolare", "Accise"),
              ("circolari-giochi", "adm-circolare", "Giochi"), ("circolari-tabacchi", "adm-circolare", "Tabacchi"),
              ("dispone-determinazioni-direttoriali", "adm-determinazione", ""), ("dispone-risoluzioni", "adm-risoluzione", "")]

    def esegui(self):
        for pag, tipo, area in self.PAGINE:
            print(f"\n--- ADM: {pag} ---")
            b = self.get(f"{self.BASE}/portale/{pag}")
            if not b:
                continue
            s = b.decode("utf-8", "replace")
            for h, t in re.findall(r'<a[^>]+href="(/portale/(?:documents/[^"]+?\.pdf[^"]*|-[^"]+|[0-9][^"]+))"[^>]*>(.*?)</a>',
                                   s, re.S):
                t = pulisci(t)
                if len(t) < 15 or "Sostituita" in t[:12]:
                    continue
                url = self.BASE + html.unescape(h).split("?")[0]
                if url in self.noti and not self.args.aggiorna:
                    continue
                d = self.get(self.BASE + html.unescape(h))
                if not d:
                    continue
                if d[:4] == b"%PDF":
                    pezzi = pezzi_pdf(d)
                else:
                    s2 = d.decode("utf-8", "replace")
                    pezzi = []
                    for hh in re.findall(r'href="(/portale/documents/[^"]+?\.pdf[^"]*)"', s2)[:3]:
                        dd = self.get(self.BASE + html.unescape(hh))
                        if dd and dd[:4] == b"%PDF":
                            pezzi += pezzi_pdf(dd)
                    if not pezzi:
                        pezzi = [("testo", contenuto_principale(s2)[:30000])]
                titolo = re.sub(r"^\[[^\]]*\]\s*[-–]\s*", "", t)
                self.salva(tipo, f"ADM{' ' + area if area else ''} - {titolo}"[:300], "", data_da_testo(t), url, pezzi,
                           note=f"Area: {area}" if area else None)
                if self.basta():
                    return


# ------------------------------------------------ Istruzioni dei modelli dichiarativi
class Modelli(Ente):
    nome, fonte = "Agenzia delle Entrate - modelli dichiarativi", "Agenzia Entrate - Modelli"
    BASE = "https://www.agenziaentrate.gov.it"
    MODELLI = ["730", "770", "certificazione-unica", "redditi-persone-fisiche", "redditi-societa-di-persone",
               "redditi-societa-di-capitali", "redditi-enti-non-commerciali-enc", "dichiarazione-irap", "iva",
               "consolidato-nazionale-e-mondiale", "isa"]

    def esegui(self):
        anno = datetime.now().year
        for a in (anno, anno - 1):
            for mod in self.MODELLI:
                b = self.get(f"{self.BASE}/portale/{mod}-{a}")
                if not b:
                    continue
                s = b.decode("utf-8", "replace")
                link = re.search(r'href="([^"]+/modello-e-istruzioni[^"]*)"', s)
                pagine = [link.group(1)] if link else [f"{self.BASE}/portale/{mod}-{a}"]
                for pg in pagine:
                    pg = pg if pg.startswith("http") else self.BASE + pg
                    b2 = self.get(pg) if pg != f"{self.BASE}/portale/{mod}-{a}" else b
                    if not b2:
                        continue
                    s2 = b2.decode("utf-8", "replace")
                    for h, t in re.findall(r'<a[^>]+href="([^"]*/documents/[^"]+)"[^>]*>(.*?)</a>', s2, re.S):
                        t = pulisci(t)
                        if not re.search(r"istruzion", t, re.I) or re.search(r"specifiche tecniche", t, re.I):
                            continue
                        url = (h if h.startswith("http") else self.BASE + h).split("?")[0]
                        if url in self.noti and not self.args.aggiorna:
                            continue
                        d = self.get(url)
                        if not d or d[:4] != b"%PDF":
                            continue
                        nome_mod = mod.replace("-", " ").upper() if mod in ("730", "770", "iva", "isa") \
                            else mod.replace("-", " ").capitalize()
                        self.salva("modello-istruzioni", f"Istruzioni {nome_mod} {a} - {t.replace(' - pdf', '')}"[:250],
                                   f"Istruzioni ufficiali per la compilazione del modello {nome_mod} {a}",
                                   f"{a}-01-01", url, pezzi_pdf(d), note=f"Pagina: {pg}")
                        if self.basta():
                            return


# ANAC tolta il 07/12/2026 su richiesta dello studio (sito lento e non pertinente): la classe resta ma non si usa
ENTI = {"inail": Inail, "lavoro": Lavoro, "adm": Adm, "modelli": Modelli}


def cmd_prassi_enti(args):
    base = cartella_dati(args.dir)
    db = apri_db(base)
    rete = Rete()
    scelti = [e.strip() for e in (args.enti or ",".join(ENTI)).split(",") if e.strip()]
    for e in scelti:
        ente = ENTI[e](db, rete, args)
        print(f"\n=== {ente.nome} ===")
        try:
            ente.esegui()
        except KeyboardInterrupt:
            raise
        except Exception as ex:  # noqa: BLE001
            print(f"  ! {ente.nome}: interrotto per errore: {ex}")
        print(f"  {ente.nome}: {ente.nuovi} atti nuovi o aggiornati")


def registra(sp):
    s = sp.add_parser("prassi-enti", help="prassi di INAIL, Ministero del Lavoro, ADM e istruzioni dei modelli")
    s.add_argument("--enti", help="elenco separato da virgole: " + ",".join(ENTI))
    s.add_argument("--completo", action="store_true", help="scorre tutto l'elenco (primo caricamento)")
    s.add_argument("--aggiorna", action="store_true", help="riscarica anche gli atti già presenti")
    s.add_argument("--max", type=int, default=0, help="limite di atti per ente (prove)")
    s.set_defaults(f=cmd_prassi_enti)
