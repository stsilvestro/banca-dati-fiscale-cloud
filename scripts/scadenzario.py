"""Scadenzario fiscale dell'Agenzia delle Entrate per la pagina Scadenze del sito.

Legge le pagine pubbliche dello Scadenzario (www1.agenziaentrate.gov.it/servizi/scadenzario)
e salva solo titolo, descrizione breve, tipologia, categorie di contribuenti e i codici
che servono a ricostruire il link alla scheda. Gira solo in cloud (GitHub Actions).
"""
import html
import re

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
