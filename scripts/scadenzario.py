"""Scadenzario fiscale dell'Agenzia delle Entrate per la pagina Scadenze del sito.

Legge le pagine pubbliche dello Scadenzario (www1.agenziaentrate.gov.it/servizi/scadenzario)
e salva solo titolo, descrizione breve, tipologia, categorie di contribuenti e i codici
che servono a ricostruire il link alla scheda. Gira solo in cloud (GitHub Actions).
"""
import argparse
import base64
import datetime
import gzip
import html
import json
import re
import sys
import time
import urllib.request
from pathlib import Path

BASE = "https://www1.agenziaentrate.gov.it/servizi/scadenzario/main.php"
UA = "Mozilla/5.0 (compatible; BancaDatiFiscale/1.0; uso professionale)"
FONTE = "Agenzia delle Entrate · Scadenzario fiscale"

# ---------------------------------------------------------------- lettura delle pagine


def pulisci(t: str) -> str:
    """Toglie i tag, decodifica le entità HTML e riduce gli spazi."""
    t = re.sub(r"<[^>]+>", " ", t or "")
    t = html.unescape(t)
    return re.sub(r"\s+", " ", t).strip()


_AMP = r"&(?:amp;)?"


def _iso(gg_mm_aaaa: str) -> str:
    g, m, a = gg_mm_aaaa.split("-")
    return f"{a}-{m}-{g}"


def leggi_mese(testo: str) -> dict:
    """{"AAAA-MM-GG": firma} dalla pagina del mese; la firma elenca i conteggi per tipologia."""
    giorni: dict = {}
    for d in re.findall(r"op=2" + _AMP + r"entroil=(\d\d-\d\d-\d{4})", testo):
        giorni.setdefault(_iso(d), {})
    patt = (r"op=3" + _AMP + r"entroil=(\d\d-\d\d-\d{4})" + _AMP + r"tipologia=([a-z]\d+)[^>]*>"
            r"[^<]*?\((\d+)\)\s*</a>")
    for d, tp, n in re.findall(patt, testo):
        conti = giorni.setdefault(_iso(d), {})
        conti[tp] = conti.get(tp, 0) + int(n)
    return {g: "|".join(f"{tp}:{conti[tp]}" for tp in sorted(conti)) for g, conti in giorni.items()}


def leggi_mesi_pubblicati(testo: str) -> list:
    """I mesi del menu «Seleziona il mese», come "AAAA-MM", ordinati."""
    m = re.search(r'<select[^>]*id="mesesel".*?</select>', testo, re.S)
    if not m:
        return []
    mesi = {f"{a}-{mm}" for mm, a in re.findall(r'<option value="(\d\d)-(\d{4})"', m.group(0))}
    return sorted(mesi)


def leggi_giorno(testo: str) -> tuple:
    """(voci, numero di pagine) da una pagina del giorno."""
    voci = []
    for blocco in testo.split('<div class="div_blocco_giorno">')[1:]:
        h = re.search(r"<h2>\s*<a[^>]*chi=(\d+)" + _AMP + r"cosa=(\d+)" + _AMP + r"come=(\d+)[^>]*>(.*?)</a>",
                      blocco, re.S)
        if not h:
            continue
        tp = re.search(r"Adempimento:\s*<a[^>]*>(.*?)</a>\s*</p>\s*(?:<p>(.*?)</p>)?", blocco, re.S)
        voci.append({
            "k": f"{h.group(1)}-{h.group(2)}-{h.group(3)}",
            "t": pulisci(h.group(4)),
            "tp": pulisci(tp.group(1)) if tp else "",
            "s": pulisci(tp.group(2)) if tp and tp.group(2) else "",
        })
    pag = re.search(r'<div class="paginazione">(.*?)</div>', testo, re.S)
    numeri = [int(n) for n in re.findall(r"npag=(\d+)", pag.group(1))] if pag else []
    return voci, max(numeri + [1])


def unisci_voci_giorno(pagine: list) -> list:
    """Unisce le voci di tutte le pagine del giorno: una per chiave, tipologie in lista."""
    per_k: dict = {}
    for voci in pagine:
        for v in voci:
            if v["k"] not in per_k:
                per_k[v["k"]] = dict(v, tp=[])
            tps = per_k[v["k"]]["tp"]
            if v["tp"] and v["tp"] not in tps:
                tps.append(v["tp"])
    return list(per_k.values())


_CATEGORIE = [
    ("A", ("dipendenti", "pensionati")),
    ("B", ("imprenditori",)),
    ("C", ("lavoratori autonomi", "professionisti")),
    ("D", ("societa' di persone",)),
    ("E", ("societa' di capitali",)),
    ("F", ("istituti di credito",)),
    ("G", ("enti che non svolgono",)),
    ("H", ("organi e amministrazioni",)),
    ("I", ("altri soggetti",)),
]


def leggi_scheda(testo: str) -> str:
    """Le lettere A-I delle «Categorie contribuenti» della scheda, es. "BCDEFG"."""
    m = re.search(r"Categorie contribuenti:\s*</p>\s*<ul>(.*?)</ul>", testo, re.S)
    if not m:
        return ""
    lettere = set()
    for li in re.findall(r"<li>(.*?)</li>", m.group(1), re.S):
        t = pulisci(li).lower().replace("’", "'").replace("à", "a")
        for lettera, parole in _CATEGORIE:
            if any(p in t for p in parole):
                lettere.add(lettera)
                break
    return "".join(sorted(lettere))


_PRIORITA = ["lav", "iva", "loc", "red", "alt"]


def _gruppo(tipologia: str) -> str:
    t = tipologia.lower().strip()
    if t in ("irpef", "ires", "irap", "addizionali", "cedolare secca", "imposte sostitutive"):
        return "red"
    if re.search(r"\biva\b|intra", t):
        return "iva"
    if t == "ritenute":
        return "lav"
    if t == "imposta di registro":
        return "loc"
    return "alt"


def materia(tipologie: list) -> str:
    """Una di red|iva|lav|loc|alt; con più tipologie vince lav > iva > loc > red > alt."""
    gruppi = {_gruppo(t) for t in tipologie} or {"alt"}
    return min(gruppi, key=_PRIORITA.index)


_TIPI = [
    ("V", r"\bversament|\bpagament"),
    ("D", r"\bdichiarazion|\bmodell[oi] (730|redditi|770|iva)"),
    ("I", r"\b(richiest|domand|istanz|opzion)"),
    ("C", r"\b(comunicazion|trasmission|invio|presentazion|certificazion|registrazion|annotazion|emission|consegn)"),
]


def tipo_adempimento(titolo: str) -> str:
    """V versamento, D dichiarazione, C comunicazione, I istanza, X altro (dalle parole del titolo)."""
    t = (titolo or "").lower()
    for tipo, patt in _TIPI:
        if re.search(patt, t):
            return tipo
    return "X"


# ---------------------------------------------------------------- scaricamento a passi


def scarica_web(url: str) -> str:
    """Una pagina dell'Agenzia, decodificata da Windows-1252; 3 tentativi."""
    err = None
    for i in range(3):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=40) as r:
                return r.read().decode("cp1252", "replace")
        except Exception as e:  # noqa: BLE001
            err = e
            time.sleep(5 * (i + 1))
    raise RuntimeError(f"{url}: {err}")


def _gma(d_iso: str) -> str:
    a, m, g = d_iso.split("-")
    return f"{g}-{m}-{a}"


def url_mese(mese: str) -> str:
    a, m = mese.split("-")
    return f"{BASE}?mesesel={m}-{a}&vista=0"


def url_giorno(d_iso: str, pagina: int) -> str:
    return (f"{BASE}?npag={pagina}&op=2&entroil={_gma(d_iso)}&vista=0&mesesel={_gma(d_iso)[3:]}"
            "&tipologia=&cat_contrib=&chi=&cosa=&come=")


def url_scheda(k: str, d_iso: str) -> str:
    chi, cosa, come = k.split("-")
    return f"{BASE}?op=4&chi={chi}&cosa={cosa}&come={come}&entroil={_gma(d_iso)}"


def _mese_spostato(oggi: datetime.date, delta: int) -> str:
    n = oggi.year * 12 + oggi.month - 1 + delta
    return f"{n // 12}-{n % 12 + 1:02d}"


def aggiorna(precedente, scarica, oggi, scadenza, pausa=1.0):
    """Aggiorna i dati dello Scadenzario. Restituisce (dati, avvisi); dati è None solo
    se l'Agenzia non risponde e non c'è un file precedente."""
    avvisi = []

    def prendi(url):
        try:
            return scarica(url)
        finally:
            if pausa:
                time.sleep(pausa)

    def tempo_finito():
        return time.monotonic() > scadenza

    mese_oggi = _mese_spostato(oggi, 0)
    try:
        pagina_oggi = prendi(url_mese(mese_oggi))
    except Exception:  # noqa: BLE001
        avvisi.append("Scadenzario dell'Agenzia non raggiungibile")
        return precedente, avvisi

    prec = precedente or {}
    limite = _mese_spostato(oggi, -12)          # si tengono 12 mesi prima del mese in corso
    inizio = _mese_spostato(oggi, -1)           # si rilegge dal mese precedente in poi
    menu = leggi_mesi_pubblicati(pagina_oggi)
    per_giorno: dict = {}
    for v in prec.get("voci", []):
        per_giorno.setdefault(v["d"], []).append(v)
    giorni = dict(prec.get("giorni", {}))
    schede = dict(prec.get("schede", {}))
    letti = set()

    for mese in [m for m in menu if m >= inizio]:
        if tempo_finito():
            break
        try:
            testo = pagina_oggi if mese == mese_oggi else prendi(url_mese(mese))
        except Exception as e:  # noqa: BLE001
            avvisi.append(f"mese {mese}: pagina non letta ({e})")
            continue
        firme = leggi_mese(testo)
        if not firme:
            avvisi.append(f"mese {mese}: nessun giorno letto")
            continue
        finito, errori = True, False
        for d in sorted(firme):
            if giorni.get(d) == firme[d]:
                continue
            if tempo_finito():
                finito = False
                break
            pagine, n, pag = [], 1, 1
            try:
                while pag <= n:
                    if tempo_finito():
                        raise TimeoutError
                    voci, ultima = leggi_giorno(prendi(url_giorno(d, pag)))
                    n = max(n, ultima)
                    pagine.append(voci)
                    pag += 1
            except TimeoutError:
                finito = False
                break
            except Exception as e:  # noqa: BLE001
                avvisi.append(f"giorno {d}: pagina {pag} non letta ({e})")
                errori = True
                continue
            nuove = unisci_voci_giorno(pagine)
            if not nuove and firme[d]:
                avvisi.append(f"giorno {d}: nessuna voce letta")
                errori = True
                continue
            per_giorno[d] = [{"d": d, "k": v["k"], "t": v["t"], "tp": v["tp"], "m": materia(v["tp"]),
                              "a": tipo_adempimento(v["t"]), "c": schede.get(v["k"], ""), "s": v["s"]}
                             for v in nuove]
            giorni[d] = firme[d]
        if finito:
            # giorni spariti dalla pagina del mese: tolti
            for d in [d for d in per_giorno if d.startswith(mese) and d not in firme]:
                del per_giorno[d]
                giorni.pop(d, None)
            if not errori:   # il mese conta come pubblicato solo se letto tutto senza errori
                letti.add(mese)

    # categorie dei contribuenti dalle schede non ancora lette: prima i giorni da oggi in poi
    da_leggere = {}
    ordine = sorted(per_giorno, key=lambda d: (d < oggi.isoformat(), d))
    for d in ordine:
        for v in per_giorno[d]:
            if not schede.get(v["k"]) and v["k"] not in da_leggere:
                da_leggere[v["k"]] = d
    for k, d in da_leggere.items():
        if tempo_finito():
            break
        try:
            schede[k] = leggi_scheda(prendi(url_scheda(k, d)))
        except Exception as e:  # noqa: BLE001
            avvisi.append(f"scheda {k}: non letta ({e})")

    voci = [dict(v, c=schede.get(v["k"], v.get("c", "")))
            for d in sorted(per_giorno) if d[:7] >= limite for v in per_giorno[d]]
    voci.sort(key=lambda v: (v["d"], v["t"]))
    usate = {v["k"] for v in voci}
    mesi = sorted({m for m in prec.get("mesi", []) if m >= limite} | {m for m in letti if m >= limite})
    dati = {
        "aggiornato": oggi.isoformat(),
        "fonte": FONTE,
        "mesi": mesi,
        "ultimo_mese": menu[-1] if menu else prec.get("ultimo_mese", mese_oggi),
        "voci": voci,
        "giorni": {d: f for d, f in giorni.items() if d[:7] >= limite},
        "schede": {k: c for k, c in schede.items() if k in usate},
    }
    return dati, avvisi


def leggi_file(p: Path):
    return json.loads(gzip.decompress(base64.b64decode(p.read_bytes())).decode("utf-8"))


def scrivi_file(p: Path, dati: dict) -> None:
    raw = json.dumps(dati, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    p.write_bytes(base64.b64encode(gzip.compress(raw, compresslevel=9, mtime=0)))


def main(argv=None, scarica=scarica_web, pausa=1.0, oggi=None) -> int:
    ap = argparse.ArgumentParser(description="Scadenzario fiscale dell'Agenzia delle Entrate")
    ap.add_argument("archivio")
    ap.add_argument("--precedente")
    ap.add_argument("--minuti", type=float, default=15)
    a = ap.parse_args(argv)
    try:
        precedente = None
        if a.precedente and Path(a.precedente).is_file():
            try:
                precedente = leggi_file(Path(a.precedente))
            except Exception as e:  # noqa: BLE001
                print(f"::warning::Scadenzario: file precedente illeggibile ({e})")
        scadenza = time.monotonic() + a.minuti * 60
        dati, avvisi = aggiorna(precedente, scarica, oggi or datetime.date.today(), scadenza, pausa)
        for av in avvisi:
            print(f"::warning::{av}")
        if dati is None:
            return 0
        dest = Path(a.archivio)
        dest.mkdir(parents=True, exist_ok=True)
        scrivi_file(dest / "scadenzario.json.gz.txt", dati)
        mancanti = sum(1 for v in dati["voci"] if not v["c"])
        print(f"Scadenzario: mesi {', '.join(dati['mesi']) or '-'}; ultimo mese {dati['ultimo_mese']}; "
              f"voci {len(dati['voci'])}; schede lette {len(dati['schede'])}; voci senza categorie {mancanti}")
    except Exception as e:  # noqa: BLE001
        print(f"::warning::Scadenzario non aggiornato: {e}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
