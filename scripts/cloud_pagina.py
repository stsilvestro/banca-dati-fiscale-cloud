"""Per le attività pianificate in cloud (claude.ai/code): prende da Google Drive i dati della pagina
"Banca dati fiscale di studio" preparati dal workflow aggiorna.yml e li prepara per la pubblicazione.

L'accesso a Drive usa la variabile d'ambiente RCLONE_CONF (stesso contenuto del secret GitHub),
sezione [gdrive_b]: con il refresh token si chiede a Google un accesso temporaneo. Il programma
rclone non serve. Le chiavi non vengono mai stampate.

Uso:
  python scripts/cloud_pagina.py notizie [--out pagina]
      scarica archivio/notizie.json.gz.txt e, se c'è, archivio/bandi.json.gz.txt
  python scripts/cloud_pagina.py archivio --pubblicato <manifest pubblicato.json> [--out pagina]
      scarica l'archivio completo, lo confronta con il manifest di ciò che è già sulla pagina
      e scrive pagina/lotto0.json, lotto1.json, ... con i soli file cambiati
      (liste {"as", "path"}), più pagina/archivio/manifest.json da pubblicare per ultimo.
      Senza --pubblicato (o con un file assente) considera cambiati tutti i file.
  python scripts/cloud_pagina.py rassegna [--giorni 1] [--out pagina]
      stampa le notizie degli ultimi N giorni (dal file già scaricato) per scrivere la rassegna

Esce con codice 1 e un messaggio chiaro se Drive non è raggiungibile o i dati mancano.
"""
import argparse
import base64
import configparser
import gzip
import hashlib
import io
import json
import os
import sys
import tarfile
import urllib.parse
import urllib.request
from datetime import date, timedelta
from pathlib import Path

CARTELLA = "Banca dati fiscale - motore"
F_TAR, F_MAN, F_NOT = "pagina_archivio.tar", "pagina_manifest.json", "pagina_notizie.json.gz.txt"
F_BAN = "pagina_bandi.json.gz.txt"


def esci(msg):
    print("ERRORE:", msg)
    sys.exit(1)


def accesso():
    conf = os.environ.get("RCLONE_CONF", "")
    b64 = os.environ.get("RCLONE_CONF_B64", "").strip()
    if b64 and not conf.strip():
        try:
            conf = base64.b64decode(b64).decode("utf-8")
        except Exception:
            esci("la variabile RCLONE_CONF_B64 non è leggibile (va copiata di nuovo dall'utente)")
    if not conf.strip():
        esci("manca la variabile d'ambiente RCLONE_CONF_B64 nell'ambiente cloud (va aggiunta dall'utente)")
    c = configparser.ConfigParser()
    c.read_string(conf)
    if "gdrive_b" not in c:
        esci("in RCLONE_CONF manca la sezione [gdrive_b]")
    s = c["gdrive_b"]
    try:
        rt = json.loads(s["token"])["refresh_token"]
    except Exception:
        esci("in RCLONE_CONF il token di gdrive_b non è leggibile")
    dati = urllib.parse.urlencode({"client_id": s.get("client_id", ""), "client_secret": s.get("client_secret", ""),
                                   "refresh_token": rt, "grant_type": "refresh_token"}).encode()
    try:
        with urllib.request.urlopen("https://oauth2.googleapis.com/token", dati, timeout=60) as r:
            return json.load(r)["access_token"]
    except Exception as e:
        esci(f"Google non ha concesso l'accesso a Drive ({type(e).__name__})")


def api(tok, url, raw=False):
    req = urllib.request.Request(url, headers={"Authorization": "Bearer " + tok})
    try:
        r = urllib.request.urlopen(req, timeout=600)
    except Exception as e:
        esci(f"richiesta a Drive non riuscita ({type(e).__name__}: {getattr(e, 'code', '')})")
    return r if raw else json.load(r)


def cerca(tok, q):
    url = "https://www.googleapis.com/drive/v3/files?" + urllib.parse.urlencode(
        {"q": q, "fields": "files(id,name,size,modifiedTime)", "pageSize": 50})
    return api(tok, url)["files"]


def file_drive(tok, nome):
    cart = cerca(tok, f"name = '{CARTELLA}' and mimeType = 'application/vnd.google-apps.folder' and 'root' in parents and trashed = false")
    if not cart:
        esci(f"cartella '{CARTELLA}' non trovata su Drive")
    f = cerca(tok, f"name = '{nome}' and '{cart[0]['id']}' in parents and trashed = false")
    if not f:
        esci(f"file {nome} non trovato su Drive: il workflow aggiorna.yml non lo ha ancora salvato")
    f = sorted(f, key=lambda x: x["modifiedTime"])[-1]
    print(f"{nome}: {int(f.get('size', 0)) / 1e6:.1f} MB, salvato su Drive il {f['modifiedTime'][:16].replace('T', ' ')} UTC")
    return api(tok, f"https://www.googleapis.com/drive/v3/files/{f['id']}?alt=media", raw=True).read()


def sha(b):
    return hashlib.sha256(b).hexdigest()


def notizie(a):
    tok = accesso()
    b = file_drive(tok, F_NOT)
    d = json.loads(gzip.decompress(base64.b64decode(b)))
    p = Path(a.out) / "archivio" / "notizie.json.gz.txt"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(b)
    print(f"Notizie: {len(d.get('notizie', []))}, aggiornate al {d.get('aggiornato')} -> {p}")
    try:  # bandi e incentivi (open data MIMIT), se presenti su Drive
        bb = file_drive(tok, F_BAN)
        db = json.loads(gzip.decompress(base64.b64decode(bb)))
        pb = Path(a.out) / "archivio" / "bandi.json.gz.txt"
        pb.write_bytes(bb)
        print(f"Bandi: {len(db.get('bandi', []))}, aggiornati al {db.get('aggiornato')} -> {pb}")
    except (SystemExit, Exception):
        print("Bandi: file non trovato su Drive, si pubblicano solo le notizie")


def archivio(a):
    tok = accesso()
    man = json.loads(file_drive(tok, F_MAN))
    tb = file_drive(tok, F_TAR)
    out = Path(a.out)
    with tarfile.open(fileobj=io.BytesIO(tb)) as t:
        for m in t.getmembers():
            if not m.isfile() or m.name.startswith("/") or ".." in Path(m.name).parts or not m.name.startswith("archivio/"):
                continue
            p = out / m.name
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(t.extractfile(m).read())
    for nome, h in man.items():
        p = out / nome
        if not p.is_file() or sha(p.read_bytes()) != h:
            esci(f"{nome} nel pacchetto non corrisponde al manifest: dati su Drive incompleti")
    prima = {}
    if a.pubblicato and Path(a.pubblicato).is_file():
        try:
            prima = json.loads(Path(a.pubblicato).read_text(encoding="utf-8"))
        except Exception:
            print("Manifest pubblicato non leggibile: considero cambiati tutti i file")
    else:
        print("Nessun manifest pubblicato: considero cambiati tutti i file")
    ch = sorted(n for n, h in man.items() if prima.get(n) != h)
    via = sorted(n for n in prima if n not in man and n != "archivio/manifest.json")
    for v in out.glob("lotto*.json"):
        v.unlink()
    lotti, s = [[]], 0
    for n in ch:
        z = (out / n).stat().st_size
        if lotti[-1] and (s + z > 50e6 or len(lotti[-1]) >= 250):
            lotti.append([])
            s = 0
        lotti[-1].append(n)
        s += z
    k = 0
    for b in lotti:
        if b:
            f = out / f"lotto{k}.json"
            f.write_text(json.dumps([{"as": n, "path": str((out / n).resolve())} for n in b]), encoding="utf-8")
            print(f"lotto{k}: {len(b)} file, {sum((out / n).stat().st_size for n in b) / 1e6:.1f} MB -> {f}")
            k += 1
    (out / "archivio" / "manifest.json").write_text(json.dumps(man, sort_keys=True), encoding="utf-8")
    print(f"File nell'archivio: {len(man)}; da pubblicare: {len(ch)} in {k} lotti; "
          f"non più presenti (da NON togliere, solo segnalare): {via}")
    print(f"Dopo i lotti pubblica {out / 'archivio' / 'manifest.json'} come archivio/manifest.json")


def rassegna(a):
    p = Path(a.out) / "archivio" / "notizie.json.gz.txt"
    if not p.is_file():
        esci("prima esegui: python scripts/cloud_pagina.py notizie")
    d = json.loads(gzip.decompress(base64.b64decode(p.read_bytes())))
    da = (date.today() - timedelta(days=a.giorni - 1)).isoformat()
    sel = [n for n in d.get("notizie", []) if n.get("data", "") >= da]
    print(f"{len(sel)} notizie dal {da} (aggiornamento del {d.get('aggiornato')})")
    for n in sorted(sel, key=lambda n: (n.get("testata", ""), n.get("data", ""))):
        r = {k: n.get(k) for k in ("data", "testata", "sezione", "titolo", "sintesi", "url", "materie") if n.get(k)}
        print(json.dumps(r, ensure_ascii=False))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("comando", choices=["notizie", "archivio", "rassegna"])
    ap.add_argument("--out", default="pagina")
    ap.add_argument("--pubblicato", default=None)
    ap.add_argument("--giorni", type=int, default=1)
    a = ap.parse_args()
    {"notizie": notizie, "archivio": archivio, "rassegna": rassegna}[a.comando](a)


if __name__ == "__main__":
    main()
