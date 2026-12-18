"""Novità sui bandi dai siti degli enti (MIMIT, Invitalia, Regione Campania, Camera di Commercio di Napoli).

Aggiunge la chiave "enti" al file archivio/bandi.json.gz.txt preparato da bandi.py: per ogni segnalazione
solo ente, titolo, data, una riga di descrizione e il link ufficiale (nessun testo dei bandi).
Le segnalazioni dei feed si accumulano per un anno partendo dal file del giorno prima (--precedente);
gli elenchi "attuali" (Invitalia, Sviluppo Campania) valgono per come sono oggi.
Gira nel workflow aggiorna.yml (cloud): i siti degli enti non bloccano i server di GitHub.

Uso: python scripts/bandi_enti.py <archivio> [--precedente pagina_bandi.json.gz.txt]
"""
import argparse, base64, datetime, email.utils, gzip, html, json, re, sys, time, urllib.request
from pathlib import Path

UA = "Mozilla/5.0 (compatible; BancaDatiFiscale/1.0; uso professionale)"
OGGI = datetime.date.today().isoformat()
GIORNI = 365

MIMIT = "Ministero delle Imprese e del made in Italy"
CAMPANIA = "Regione Campania"
CCIAA_NA = "Camera di Commercio di Napoli"

PAROLE_BANDO = re.compile(r"\b(band[oi]|avvis[oi]|contribut|voucher|agevolaz|incentiv|finanziam|fondo perduto)", re.I)
NON_BANDO = re.compile(r"\b(graduatori|liquidazion|rendicontazion|ammess[ei] in|esit[oi]|approvazion|elenco (delle )?domande|webinar|seminario|convegno|evento|gara|appalt|concorso|selezione di personale)", re.I)


def scarica(url: str) -> str:
    for i in range(3):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=40) as r:
                return r.read().decode("utf-8", "replace")
        except Exception as e:  # noqa: BLE001
            err = e
            time.sleep(5 * (i + 1))
    raise RuntimeError(f"{url}: {err}")


def pulisci(t: str, n: int = 220) -> str:
    t = html.unescape(re.sub(r"<[^>]+>", " ", html.unescape(t or "")))
    t = re.sub(r"\s+", " ", t).strip()
    if len(t) > n:
        t = t[:n].rsplit(" ", 1)[0] + "…"
    return t


def data_rss(s: str) -> str:
    try:
        return email.utils.parsedate_to_datetime(s.strip()).date().isoformat()
    except Exception:  # noqa: BLE001
        return ""


MESI = {m: i for i, m in enumerate("gennaio febbraio marzo aprile maggio giugno luglio agosto settembre ottobre novembre dicembre".split(), 1)}


def data_it(s: str) -> str:
    m = re.search(r"(\d{1,2})\s+([a-zà]+)\s+(\d{4})", s or "", re.I)
    if m and m.group(2).lower() in MESI:
        return f"{m.group(3)}-{MESI[m.group(2).lower()]:02d}-{int(m.group(1)):02d}"
    m = re.search(r"(\d{1,2})/(\d{1,2})/(\d{4})", s or "")
    return f"{m.group(3)}-{int(m.group(2)):02d}-{int(m.group(1)):02d}" if m else ""


def rss(url: str):
    x = scarica(url)
    for it in re.findall(r"<item\b.*?</item>", x, re.S):
        g = lambda tag: (re.search(rf"<{tag}\b[^>]*>(.*?)</{tag}>", it, re.S) or [None, ""])[1]  # noqa: E731
        cd = lambda s: re.sub(r"^\s*<!\[CDATA\[(.*)\]\]>\s*$", r"\1", s, flags=re.S)  # noqa: E731
        t = pulisci(cd(g("title")), 300)
        yield {"t": t, "l": cd(g("link")).strip(), "dp": data_rss(g("pubDate")),
               "d": senza_titolo(pulisci(cd(g("description")), 600), t)[:220]}


def senza_titolo(d: str, t: str) -> str:
    """Toglie da una descrizione la data iniziale e il titolo ripetuto (feed di Drupal e WordPress)."""
    d = re.sub(r"^(lun|mar|mer|gio|ven|sab|dom)[a-zì]*\.?\s+\d{1,2}\s+\w+,?\s+\d{4}\s*", "", d, flags=re.I)
    tt = t.rstrip("…").strip()
    if tt and d.lower().startswith(tt.lower()[:60]):
        d = d[len(tt):].lstrip(" .:–-")
    return "" if len(d) < 25 else d


def assoluto(base: str, h: str) -> str:
    h = html.unescape(h)
    return h if h.startswith("http") else base.rstrip("/") + "/" + h.lstrip("/")


# ---------- fonti ----------

def mimit():
    for v in rss("https://www.mimit.gov.it/it/incentivi?format=feed&type=rss"):
        yield {**v, "e": MIMIT, "r": ["*"], "f": "mimit"}


def invitalia():
    visti = set()
    for pagina in ("https://www.invitalia.it/per-le-imprese/incentivi-e-strumenti",
                   "https://www.invitalia.it/per-chi-vuole-fare-impresa/incentivi-e-strumenti"):
        s = scarica(pagina)
        pezzi = re.split(r'(?=<a[^>]+class="[^"]*read-more[^"]*"[^>]*href="/incentivi-e-strumenti/)', s)
        for p in pezzi[1:]:
            m = re.search(r'href="(/incentivi-e-strumenti/[^"#?]+)"', p)
            if not m or m.group(1) in visti:
                continue
            h = m.group(1)
            if h in visti:
                continue
            seg = [x for x in (pulisci(t, 400) for t in re.split(r"<[^>]+>", p[:6000])) if x]
            titolo = next((x[3:] for x in seg if x.startswith("su ")), "")
            if not titolo:
                continue
            stato = next((x for x in seg if x in ("Attivo", "In arrivo", "Chiuso", "Sospeso", "Prossima apertura", "Aperto")), "")
            if stato in ("Chiuso", "Sospeso"):
                continue
            try:
                desc = seg[seg.index(titolo, seg.index("su " + titolo) + 1) + 1]
            except (ValueError, IndexError):
                desc = ""
            if desc.startswith("Data ") or desc in ("Attivo", "In arrivo"):
                desc = ""
            da = next((data_it(seg[i + 1]) for i, x in enumerate(seg[:-1]) if x.startswith("Data apertura")), "")
            dc = next((data_it(seg[i + 1]) for i, x in enumerate(seg[:-1]) if x.startswith("Data chiusura")), "")
            visti.add(h)
            v = {"t": titolo, "l": assoluto("https://www.invitalia.it", h), "d": pulisci(desc), "e": "Invitalia",
                 "r": ["*"], "f": "invitalia", "stato": stato, "elenco": 1}
            if da:
                v["da"] = da
            if dc:
                v["dc"] = dc
            yield v


def campania_fesr():
    for v in rss("https://prfesr2127.regione.campania.it/category/opportunita-e-bandi/feed/"):
        yield {**v, "e": CAMPANIA + " – PR FESR 2021-27", "r": ["Campania"], "f": "campania"}


def sviluppo_campania():
    base = "https://bandi.sviluppocampania.it"
    s = scarica(base + "/Pagine/Home-Portale.aspx")
    i = s.find("Bandi in corso")
    j = s.find("Archivio Bandi", i + 1)
    if i < 0:
        return
    blocco = s[i: j if j > 0 else i + 40000]
    for h, t in re.findall(r'<a[^>]+href="([^"]+)"[^>]*>(.*?)</a>', blocco, re.S):
        t = pulisci(t, 300)
        if len(t) < 15 or not re.search(r"avvis|band|fondo|contribut|voucher|aiut|sostegn", t, re.I):
            continue
        yield {"t": t, "l": assoluto(base, h), "d": "", "e": CAMPANIA + " – Sviluppo Campania", "r": ["Campania"],
               "f": "campania", "elenco": 1}


def cciaa_napoli():
    for v in rss("https://na.camcom.it/rss.xml"):
        if PAROLE_BANDO.search(v["t"]) and not NON_BANDO.search(v["t"]):
            yield {**v, "e": CCIAA_NA, "r": ["Campania"], "f": "cciaa-na"}


FONTI = [("MIMIT", mimit), ("Invitalia", invitalia), ("Regione Campania FESR", campania_fesr),
         ("Sviluppo Campania", sviluppo_campania), ("CCIAA Napoli", cciaa_napoli)]


# ---------- unione e confronto con l'archivio del Ministero ----------

STOP = set("di a da in con su per tra fra il lo la i gli le un una uno e ed o del della dei degli delle al alla ai agli alle dal dalla nel nella nei sul sulla anno bando avviso pubblico misura".split())


def parole(t: str) -> set:
    t = re.sub(r"[^a-z0-9àèéìòù ]", " ", t.lower())
    return {w for w in t.split() if len(w) > 2 and w not in STOP}


def gia_presente(v: dict, indice) -> str:
    pv = parole(v["t"])
    if len(pv) < 2:
        return ""
    for bid, pb, link in indice:
        if v["l"] and link and v["l"].rstrip("/") == link.rstrip("/"):
            return bid
        comuni = len(pv & pb)
        if comuni >= 3 and comuni / len(pv | pb) >= 0.5:
            return bid
    return ""


def leggi(p: Path) -> dict:
    return json.loads(gzip.decompress(base64.b64decode(p.read_bytes())).decode("utf-8"))


def main():
    a = argparse.ArgumentParser()
    a.add_argument("archivio")
    a.add_argument("--precedente", default="")
    a = a.parse_args()
    dest = Path(a.archivio) / "bandi.json.gz.txt"
    if not dest.exists():
        print("Novità dagli enti: bandi.json.gz.txt assente, salto")
        return 0
    dati = leggi(dest)
    prima = []
    if a.precedente and Path(a.precedente).exists():
        try:
            prima = leggi(Path(a.precedente)).get("enti", [])
        except Exception as e:  # noqa: BLE001
            print(f"::warning::file precedente non leggibile: {e}")

    nuovi, esito, ok = [], [], set()
    for nome, f in FONTI:
        try:
            L = [v for v in f() if v.get("t") and v.get("l", "").startswith("http")]
            nuovi += L
            ok.add(L[0]["f"] if L else nome)
            esito.append(f"{nome} {len(L)}")
        except Exception as e:  # noqa: BLE001
            esito.append(f"{nome} ERRORE")
            print(f"::warning::Novità dagli enti, {nome}: {e}")
    fonti_ok = {v["f"] for v in nuovi}

    per_link = {}
    for v in prima:
        # gli elenchi "attuali" di una fonte letta oggi si sostituiscono; i feed si accumulano
        if v.get("elenco") and v.get("f") in fonti_ok:
            continue
        per_link[v["l"]] = v
    for v in nuovi:
        vecchio = per_link.get(v["l"], {})
        v["vista"] = vecchio.get("vista") or OGGI
        v["dp"] = v.get("dp") or vecchio.get("dp") or ""
        per_link[v["l"]] = {k: x for k, x in v.items() if x not in ("", [], None)}

    limite = (datetime.date.today() - datetime.timedelta(days=GIORNI)).isoformat()
    indice = [(b["id"], parole(b["t"]), b.get("l", "")) for b in dati.get("bandi", []) if b.get("id")]
    enti = []
    for v in per_link.values():
        if (v.get("dp") or v.get("vista", OGGI)) < limite:
            continue
        v.pop("dup", None)
        bid = gia_presente(v, indice)
        if bid:
            v["dup"] = bid
        enti.append(v)
    enti.sort(key=lambda v: (v.get("dp") or v.get("vista") or "", v["t"]), reverse=True)

    dati["enti"] = enti
    dati["enti_aggiornato"] = datetime.date.today().strftime("%d/%m/%Y")
    raw = json.dumps(dati, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    dest.write_bytes(base64.b64encode(gzip.compress(raw, compresslevel=9, mtime=0)))
    print(f"Novità dagli enti: {len(enti)} ({sum(1 for v in enti if v.get('dup'))} già nell'archivio del Ministero) – "
          + ", ".join(esito))
    return 0


if __name__ == "__main__":
    sys.exit(main())
