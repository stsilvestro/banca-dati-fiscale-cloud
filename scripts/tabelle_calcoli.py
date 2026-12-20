"""Tabelle per i calcoli dello studio: variazioni ISTAT dell'indice FOI senza tabacchi.

Fonte: API SDMX dell'ISTAT (esploradati.istat.it), serie mensile per l'Italia
«indice generale senza tabacchi» (ECOICOP_2 = 00ST), misura 7 = variazione percentuale
tendenziale (sullo stesso mese dell'anno prima), come pubblicata dall'ISTAT (una cifra decimale).
Tipo dato 55 = base 2015 (fino a dicembre 2025), 101 = base 2025 (dal 2026): se un mese
compare in entrambe, vince la base 2025. Nessun raccordo calcolato in proprio.

Gira solo in cloud (GitHub Actions), ogni notte. Se l'ISTAT non risponde, si riscrive il file
del giorno prima; senza dati e senza file precedente non si scrive nulla.

Uso: python scripts/tabelle_calcoli.py cartella_uscita [--precedente PERCORSO]
"""
import argparse
import csv
import datetime
import io
import json
import sys
import time
import urllib.request
from pathlib import Path

BASE = "https://esploradati.istat.it/SDMXWS/rest/data/"
UA = "Mozilla/5.0 (compatible; BancaDatiFiscale/1.0; uso professionale)"
ACCEPT = "application/vnd.sdmx.data+csv;version=1.0.0"
SERIE = "M.IT..7.00ST"   # mensile . Italia . (tutti i tipi dato) . var. tendenziale . senza tabacchi
FLUSSI = ["169_748_DF_DCSP_FOI1B2025_1"]
INIZIO = "2016-01"
PAGINA = "https://esploradati.istat.it/databrowser/#/it/dw/categories/IT1,Z0400PRI,1.0/PRI_FOI"
FONTE = "ISTAT · Indice FOI senza tabacchi (variazione tendenziale)"
PRIORITA = {"101": 2, "55": 1}   # base 2025, poi base 2015


def leggi_csv(testo: str) -> dict:
    """Da SDMX-CSV a {tipo_dato: {AAAA-MM: variazione}}, solo Italia, 00ST, misura 7."""
    out = {}
    if not testo.strip():
        return out
    for r in csv.DictReader(io.StringIO(testo)):
        if (r.get("REF_AREA") != "IT" or r.get("ECOICOP_2") != "00ST" or r.get("MEASURE") != "7"
                or r.get("FREQ", "M") != "M"):
            continue
        try:
            v = float(r["OBS_VALUE"])
        except (KeyError, TypeError, ValueError):
            continue
        out.setdefault(r.get("DATA_TYPE", ""), {})[r["TIME_PERIOD"]] = v
    return out


def unisci_basi(per_tipo: dict) -> dict:
    """Un valore per mese: vince il tipo dato con priorità più alta (base 2025)."""
    out, prio = {}, {}
    for tipo, mesi in per_tipo.items():
        p = PRIORITA.get(tipo, 0)
        for m, v in mesi.items():
            if m not in out or p > prio[m]:
                out[m], prio[m] = v, p
    return dict(sorted(out.items()))


def scarica_web(url: str) -> str:
    """Una risposta SDMX-CSV dell'ISTAT; 3 tentativi con pause crescenti (l'ISTAT limita le richieste)."""
    err = None
    for i in range(3):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": ACCEPT})
            with urllib.request.urlopen(req, timeout=90) as r:
                return r.read().decode("utf-8", "replace")
        except Exception as e:  # noqa: BLE001
            err = e
            time.sleep(15 * (i + 1))
    raise RuntimeError(f"{url}: {err}")


def url_flusso(fid: str) -> str:
    return f"{BASE}{fid}/{SERIE}?startPeriod={INIZIO}"


def main(argv=None, scarica=scarica_web, oggi=None) -> int:
    ap = argparse.ArgumentParser(description="Tabelle dei calcoli dello studio (ISTAT FOI)")
    ap.add_argument("cartella_uscita")
    ap.add_argument("--precedente")
    a = ap.parse_args(argv)
    oggi = oggi or datetime.date.today()
    dest = Path(a.cartella_uscita)
    precedente = None
    if a.precedente and Path(a.precedente).is_file():
        try:
            precedente = json.loads(Path(a.precedente).read_text(encoding="utf-8"))
        except Exception as e:  # noqa: BLE001
            print(f"::warning::Tabelle calcoli: file precedente illeggibile ({e})")
    try:
        per_tipo = {}
        for fid in FLUSSI:
            for tipo, mesi in leggi_csv(scarica(url_flusso(fid))).items():
                per_tipo.setdefault(tipo, {}).update(mesi)
        var12 = unisci_basi(per_tipo)
        if not var12:
            raise RuntimeError("nessun valore della serie FOI senza tabacchi nella risposta ISTAT")
    except Exception as e:  # noqa: BLE001
        print(f"::warning::Tabelle calcoli: ISTAT non letto ({e})")
        if precedente:
            dest.mkdir(parents=True, exist_ok=True)
            (dest / "tabelle_calcoli.json").write_text(json.dumps(precedente, ensure_ascii=False), encoding="utf-8")
            print("Tabelle calcoli: riscritto il file del giorno prima")
        return 0
    vecchi = ((precedente or {}).get("foi") or {}).get("var12") or {}
    unione = dict(sorted({**vecchi, **var12}.items()))
    dati = {"aggiornato": oggi.isoformat(),
            "foi": {"fonte": FONTE, "url": PAGINA, "aggiornato": oggi.isoformat(),
                    "ultimo": max(unione), "var12": unione}}
    dest.mkdir(parents=True, exist_ok=True)
    (dest / "tabelle_calcoli.json").write_text(json.dumps(dati, ensure_ascii=False, separators=(",", ":")),
                                               encoding="utf-8")
    print(f"Tabelle calcoli: FOI senza tabacchi, {len(unione)} mesi, ultimo {dati['foi']['ultimo']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
