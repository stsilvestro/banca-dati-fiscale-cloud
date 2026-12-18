"""Bandi e incentivi per la pagina: dagli open data MIMIT (incentivitalia.gov.it, licenza IODL 2.0)
al file archivio/bandi.json.gz.txt (JSON compresso con gzip e salvato in base64, come gli altri file).

Uso: python scripts/bandi.py <OpenData_Incentivi.json> <cartella archivio> [--oggi AAAA-MM-GG]

Il file sorgente lo scarica il PC dello studio (i server MIMIT non rispondono al cloud GitHub)
e lo mette su Drive; il workflow lo prende da lì.
"""
import argparse, base64, datetime, gzip, json, re, sys
from pathlib import Path

REGIONI = ["Abruzzo", "Basilicata", "Calabria", "Campania", "Emilia-Romagna", "Friuli-Venezia Giulia",
           "Lazio", "Liguria", "Lombardia", "Marche", "Molise", "Piemonte", "Puglia", "Sardegna", "Sicilia",
           "Toscana", "Trentino-Alto Adige", "Umbria", "Valle d'Aosta", "Veneto"]
ENTI_LOCALI = re.compile(r"^(comune|regione|provincia|citt[aà] metropolitana|camera di commercio|cciaa|"
                         r"gal\b|gruppo di azione locale|unione dei comuni|comunit[aà] montana)", re.I)


def lista(x):
    vals = x if isinstance(x, list) else [x]
    out = []
    for v in vals:
        for s in (str(v).split(";") if v else []):
            s = s.strip()
            if s and s not in out:
                out.append(s)
    return out


def regione_breve(r: str) -> str:
    r = r.split("/")[0].strip()          # "Trentino-Alto Adige/Südtirol" -> "Trentino-Alto Adige"
    return r


def num(x):
    try:
        v = float(x)
        return int(v) if v == int(v) else v
    except (TypeError, ValueError):
        return None


def data(x):
    x = (x or "").strip()[:10]
    return x if re.fullmatch(r"\d{4}-\d{2}-\d{2}", x) else ""


def converti(b: dict, oggi: str) -> dict:
    ente = (b.get("Soggetto_Concedente") or "").strip()
    regioni = [regione_breve(r) for r in lista(b.get("Regioni"))]
    comuni = lista(b.get("Comuni"))
    locale = 0
    if len([r for r in regioni if r in REGIONI]) >= 20 and ENTI_LOCALI.match(ente):
        # bando di un ente locale segnato con tutte le Regioni: l'ambito vero va dedotto
        m = re.match(r"^regione\s+(.+)$", ente, re.I)
        trovata = [r for r in REGIONI if m and r.lower() in m.group(1).lower()]
        regioni, locale = (trovata, 0) if trovata else ([], 1)
    if len(set(r for r in regioni if r in REGIONI)) >= 20:
        regioni = ["*"]                    # tutta Italia
    if len(comuni) > 400:
        comuni = []                        # elenchi lunghissimi: vale l'ambito regionale
    ateco_raw = b.get("Codici_ATECO") or ""
    ateco = "*" if (not ateco_raw or "Tutti" in str(ateco_raw)) else sorted(set(lista(ateco_raw)))
    da, dc = data(b.get("Data_apertura")), data(b.get("Data_chiusura"))
    if dc >= "2090":
        dc = ""                            # date fittizie (2099...): nessuna scadenza indicata
    aperto_o_futuro = not dc or dc >= oggi
    desc = re.sub(r"\s+", " ", (b.get("Descrizione") or "")).strip()
    if not aperto_o_futuro and len(desc) > 400:
        desc = desc[:400].rsplit(" ", 1)[0] + "…"
    r = {
        "id": str(b.get("idBando") or ""),
        "t": (b.get("Titolo") or "").strip(),
        "e": ente,
        "r": regioni,
        "da": da, "dc": dc,
        "f": lista(b.get("Forma_agevolazione")),
        "dim": lista(b.get("Dimensione_beneficiari")),
        "sog": lista(b.get("Tipologia_Soggetto")),
        "ob": lista(b.get("Obiettivo_Finalita")),
        "set": lista(b.get("Settore_Attivita")),
        "amb": [a for a in lista(b.get("Ambito_territoriale")) if a != "Non applicabile"],
        "at": ateco,
        "d": desc,
        "l": (b.get("Link_istituzionale") or "").strip(),
        "lp": (b.get("Link_piattaforma_domande") or "").strip(),
    }
    for k, src in (("smin", "Spesa_Ammessa_Min"), ("smax", "Spesa_Ammessa_Max"),
                   ("amin", "Agevolazione_Concedibile_Min"), ("amax", "Agevolazione_Concedibile_Max"),
                   ("st", "Stanziamento_incentivo")):
        v = num(b.get(src))
        if v:
            r[k] = v
    if comuni and aperto_o_futuro:
        r["c"] = comuni
    if not aperto_o_futuro:
        r.pop("at")                        # ATECO e Comuni servono solo per i bandi ancora aperti
    if locale:
        r["loc"] = 1
    return {k: v for k, v in r.items() if v not in ("", [], None)}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("sorgente")
    p.add_argument("archivio")
    p.add_argument("--oggi", default=datetime.date.today().isoformat())
    a = p.parse_args()
    src = Path(a.sorgente)
    if not src.exists():
        print(f"Bandi: {src} non trovato, file non generato")
        return 0
    dati = json.loads(src.read_text(encoding="utf-8"))
    bandi = [converti(b, a.oggi) for b in dati if b.get("Titolo")]
    bandi.sort(key=lambda x: (x.get("dc") or "9999", x["t"]))
    aggiornato = datetime.datetime.fromtimestamp(src.stat().st_mtime, datetime.timezone.utc)
    out = {
        "aggiornato": aggiornato.astimezone(datetime.timezone(datetime.timedelta(hours=1))).strftime("%d/%m/%Y"),
        "fonte": "Open data incentivi del Ministero delle Imprese e del made in Italy (incentivi.gov.it), licenza IODL 2.0",
        "bandi": bandi,
    }
    raw = json.dumps(out, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    dest = Path(a.archivio) / "bandi.json.gz.txt"
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(base64.b64encode(gzip.compress(raw, compresslevel=9, mtime=0)))
    aperti = sum(1 for b in bandi if b.get("da", "") <= a.oggi and (not b.get("dc") or b["dc"] >= a.oggi))
    print(f"Bandi: {len(bandi)} ({aperti} aperti oggi), {len(raw) / 1e6:.1f} MB -> {dest.stat().st_size / 1e6:.1f} MB in {dest}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
