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


def main(argv):
    out = Path(argv[1] if len(argv) > 1 else "istat")
    out.mkdir(parents=True, exist_ok=True)
    log = []
    info, xml = prendi(BASE + "dataflow/IT1")
    log.append(info)
    testo = xml.decode("utf-8", "replace")
    flussi = []
    for m in re.finditer(r'<(?:\w+:)?Dataflow\b[^>]*\bid="([^"]+)"(.*?)</(?:\w+:)?Dataflow>', testo, re.S):
        nomi = re.findall(r'<(?:\w+:)?Name[^>]*xml:lang="it"[^>]*>(.*?)</', m.group(2), re.S)
        nome = nomi[0].strip() if nomi else ""
        if "FOI" in m.group(1).upper() or "FOI" in nome.upper() or "tabacchi" in nome.lower():
            flussi.append({"id": m.group(1), "nome": nome})
    ids = list(dict.fromkeys(NOTI + [f["id"] for f in flussi]))[:8]
    for fid in ids:
        info, xml = prendi(BASE + f"dataflow/IT1/{fid}/latest?references=all&detail=full")
        log.append(info)
        (out / f"struttura_{fid}.xml").write_bytes(xml)
        info, csv = prendi(BASE + f"data/{fid}/all?startPeriod=2025-11&endPeriod=2026-01",
                           "application/vnd.sdmx.data+csv;version=1.0.0")
        log.append(info)
        (out / f"dati_{fid}.csv").write_bytes(csv)
    (out / "risultati_istat.json").write_text(
        json.dumps({"flussi_foi": flussi, "richieste": log}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(log, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
