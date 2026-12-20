"""Prova in cloud dell'API SDMX dell'ISTAT per gli indici FOI (calcoli dello studio).

Salva in una cartella i dataflow FOI, la struttura (dimensioni e codelist) dei dataflow trovati
e un piccolo estratto dei dati in SDMX-CSV, per individuare la serie «senza tabacchi»
e la variazione tendenziale. Gira solo in cloud (GitHub Actions). Solo libreria standard.

Uso: python scripts/prova_istat.py cartella_uscita
"""
import json
import re
import sys
import time
import urllib.request
from pathlib import Path

BASE = "https://esploradati.istat.it/SDMXWS/rest/"
UA = "Mozilla/5.0 (compatible; BancaDatiFiscale/1.0; uso professionale)"
PAUSA = 13  # l'ISTAT accetta poche richieste al minuto per indirizzo
NOTI = ["DCSP_FOI1B2015", "169_748_DF_DCSP_FOI1B2025_1"]


def prendi(url, accept="application/xml"):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": accept})
    t = time.time()
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            dati = r.read()
            return {"url": url, "stato": r.status, "byte": len(dati), "secondi": round(time.time() - t, 1)}, dati
    except Exception as e:  # noqa: BLE001 - nessun errore deve fermare le altre richieste
        return {"url": url, "errore": f"{type(e).__name__}: {e}", "secondi": round(time.time() - t, 1)}, b""
    finally:
        time.sleep(PAUSA)


SERIE = "M.IT..4+7.00ST"  # mensile, Italia, indice e var. tendenziale, indice generale senza tabacchi
STORICO = ["169_748_DF_DCSP_FOI1B2025_1", "169_748_DF_DCSP_FOI1B2025_2", "169_745_DF_DCSP_FOI1B2015_1"]


def main(argv):
    """Seconda prova: storico della serie senza tabacchi nelle varie basi."""
    out = Path(argv[1] if len(argv) > 1 else "istat")
    out.mkdir(parents=True, exist_ok=True)
    log = []
    csv_h = "application/vnd.sdmx.data+csv;version=1.0.0"
    for fid in STORICO:
        info, dati = prendi(BASE + f"data/{fid}/{SERIE}?startPeriod=2016-01", csv_h)
        log.append(info)
        if not dati:
            info, dati = prendi(BASE + f"data/{fid}/all?startPeriod=2025-10&endPeriod=2025-12", csv_h)
            log.append(info)
            info, xml = prendi(BASE + f"dataflow/IT1/{fid}/latest?references=all&detail=full")
            log.append(info)
            (out / f"struttura_{fid}.xml").write_bytes(xml)
        (out / f"storico_{fid}.csv").write_bytes(dati)
    (out / "risultati_istat.json").write_text(
        json.dumps({"richieste": log}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(log, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
