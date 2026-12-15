"""Prova sugli open data di Incentivi.gov.it (MIMIT, licenza IODL 2.0).

Scarica la pagina open data, trova i file (CSV/JSON/ZIP), li scarica e descrive:
colonne, numero di incentivi, valori più frequenti dei campi utili (ente, territorio,
ATECO, dimensione, stato/date). Non salva i dati: scrive solo un riepilogo in JSON.
Uso: python prova_incentivi.py --json risultati.json
"""
import argparse, collections, csv, gzip, io, json, re, ssl, sys, urllib.request, zipfile

PAGINA = "https://www.incentivi.gov.it/it/open-data"
UA = {"User-Agent": "Mozilla/5.0 (banca-dati-studio; prova open data)"}
R = {"pagina": PAGINA, "link": [], "file": [], "errori": []}


def scarica(url, limite=200_000_000):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read(limite), r.headers.get("Content-Type", ""), r.geturl()


def testo(b):
    if b[:2] == b"\x1f\x8b":
        b = gzip.decompress(b)
    for enc in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            return b.decode(enc)
        except UnicodeDecodeError:
            pass


def interessanti(col):
    c = col.lower()
    return any(k in c for k in ("ente", "soggett", "regio", "territ", "ambito", "provinc", "comun", "ateco",
                                "settor", "dimension", "benefic", "stato", "data", "forma", "livello", "tipo"))


def descrivi_righe(righe, nome):
    d = {"nome": nome, "righe": len(righe)}
    if not righe:
        return d
    cols = list(righe[0].keys())
    d["colonne"] = cols
    d["esempio"] = {k: str(v)[:300] for k, v in righe[0].items()}
    d["valori"] = {}
    for c in cols:
        if not interessanti(c):
            continue
        cnt = collections.Counter()
        vuoti = 0
        for r in righe:
            v = r.get(c)
            if isinstance(v, (list, dict)):
                v = json.dumps(v, ensure_ascii=False)
            v = (str(v) if v is not None else "").strip()
            if not v:
                vuoti += 1
                continue
            for parte in re.split(r"\s*[;|]\s*", v)[:50]:
                cnt[parte[:120]] += 1
        d["valori"][c] = {"vuoti": vuoti, "distinti": len(cnt), "piu_frequenti": cnt.most_common(25)}
    return d


def analizza(b, nome):
    if b[:2] == b"PK":
        z = zipfile.ZipFile(io.BytesIO(b))
        R["file"].append({"nome": nome, "zip": z.namelist()})
        for n in z.namelist():
            if n.lower().endswith((".csv", ".json")):
                analizza(z.read(n), n)
        return
    t = testo(b)
    if t is None:
        R["errori"].append(f"{nome}: non leggibile")
        return
    s = t.lstrip()
    if s.startswith("[") or s.startswith("{"):
        dati = json.loads(s)
        if isinstance(dati, dict):
            lista = next((v for v in dati.values() if isinstance(v, list)), [dati])
        else:
            lista = dati
        righe = [x for x in lista if isinstance(x, dict)]
    else:
        sep = max([";", ",", "\t", "|"], key=lambda x: s[:5000].count(x))
        righe = list(csv.DictReader(io.StringIO(t), delimiter=sep))
    R["file"].append(descrivi_righe(righe, nome))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", default="risultati.json")
    a = ap.parse_args()
    try:
        b, ct, url = scarica(PAGINA, 5_000_000)
        html = testo(b) or ""
        R["pagina_ok"] = True
        hrefs = set(re.findall(r'href="([^"]+)"', html)) | set(re.findall(r'"(https?://[^"\s]+?\.(?:csv|json|zip|gz)[^"\s]*)"', html))
        link = sorted(h for h in hrefs if re.search(r"(\.csv|\.json|\.zip|\.gz|open-?data|download|export)", h, re.I))
        R["link"] = link[:80]
        R["testo_pagina"] = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html))[:4000]
    except ssl.SSLError as e:
        R["errori"].append(f"pagina: certificato non valido ({e})")
        link = []
    except Exception as e:  # noqa: BLE001
        R["errori"].append(f"pagina: {type(e).__name__}: {e}")
        link = []
    # file ufficiali indicati nel catalogo dati.gov.it (MIMIT, "Open Data Incentivi")
    link = ["https://www.incentivitalia.gov.it/open-data/incentivi/OpenData_Incentivi.json",
            "https://www.incentivitalia.gov.it/open-data/incentivi/OpenData_Incentivi.csv"] + link
    visti = 0
    for h in link:
        if not re.search(r"(\.csv|\.json|\.zip|\.gz|download|export)", h, re.I):
            continue
        u = urllib.request.urljoin(PAGINA, h)
        try:
            b, ct, fin = scarica(u)
            if b.lstrip()[:15].lower().startswith((b"<!doctype", b"<html")):
                continue
            analizza(b, u)
            visti += 1
        except Exception as e:  # noqa: BLE001
            R["errori"].append(f"{u}: {type(e).__name__}: {e}")
        if visti >= 1:
            break
    # Ricerca del portale (Solr, stessi dati pubblici): un incentivo intero e i conteggi per campo
    SOLR = "https://www.incentivi.gov.it/solr/coredrupal/select"
    facet = ["zs_field_subject_grant", "zm_field_regions_value", "zs_field_dimensions_value",
             "zs_field_subject_type_value", "zs_field_support_form_value", "zs_field_scopes_value"]
    for q, nome in (("rows=1&fl=*", "solr_esempio"),
                    ("rows=0&facet=true&facet.limit=60&facet.mincount=1&" + "&".join("facet.field=" + f for f in facet), "solr_conteggi"),
                    ("rows=0&fq=zs_field_close_date:[NOW TO *]", "solr_aperti")):
        u = SOLR + "?q=*:*&wt=json&fq=index_id:incentivi&" + q.replace(" ", "%20")
        try:
            b, ct, fin = scarica(u, 20_000_000)
            R[nome] = json.loads(b)
        except Exception as e:  # noqa: BLE001
            R["errori"].append(f"{nome}: {type(e).__name__}: {e}")
    json.dump(R, open(a.json, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(json.dumps({"link": len(R["link"]), "file": [(f.get("nome"), f.get("righe")) for f in R["file"]],
                      "errori": R["errori"]}, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    sys.exit(main())
