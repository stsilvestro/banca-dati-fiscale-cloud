"""«Il Quotidiano dello Studio»: la rivista giornaliera scritta dall'agente di claude.ai e pubblicata nel
Notiziario del sito (al posto del pulsante «Giornaliero»).

Il flusso:
  1. ogni notte il workflow aggiorna.yml salva su Drive (cartella «Banca dati fiscale - motore») il file
     rivista_materiale.json: gli atti arrivati negli ultimi giorni, con un estratto del testo;
  2. alle 7:00 l'agente di claude.ai esegue `prepara` (scarica materiale, notizie e uscite già pubblicate,
     scarta gli atti già trattati), scrive l'uscita in JSON ed esegue `salva` (controlla e carica su Drive,
     sottocartella «rivista»);
  3. alle 7:30 il workflow copia la sottocartella «rivista» nel sito (`indice` prepara l'elenco delle uscite).

Comandi:
  python scripts/rivista.py materiale <indice.sqlite> <uscita.json> [--giorni 3]     (workflow)
  python scripts/rivista.py prepara [--out _rivista]                                  (agente)
  python scripts/rivista.py salva <uscita.json> [--prova] [--out _rivista]            (agente)
  python scripts/rivista.py indice <cartella rivista del sito>                        (workflow)

L'accesso a Drive dell'agente usa RCLONE_CONF / RCLONE_CONF_B64 come scripts/cloud_pagina.py.
"""
from __future__ import annotations

import argparse
import json
import re
import sqlite3
import sys
import urllib.parse
import urllib.request
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent))

TESTATA = "Il Quotidiano dello Studio"
RUBRICHE = ["In primo piano", "Notizie in breve", "Imposte e IVA", "Adempimenti e scadenze",
            "Lavoro e previdenza", "Agevolazioni e bandi"]
MATERIALE = "rivista_materiale.json"
SOTTOCARTELLA = "rivista"
MIN_NOVITA = 3
try:
    ROMA = ZoneInfo("Europe/Rome")
except Exception:  # noqa: BLE001  (Windows senza tzdata)
    from datetime import timezone
    ROMA = timezone(timedelta(hours=1))
# tipi esclusi dal materiale: notizie e dottrina (solo titolo e sintesi delle testate: sono spunti, non fonti),
# atti locali (la rubrica dei tributi locali non c'è)
ESCLUSI = re.compile(r"^(news|dottrina|delibera|regolamento|atto-locale|documento-studio)")


def oggi() -> str:
    return datetime.now(ROMA).date().isoformat()


# ------------------------------------------------------------------ workflow: materiale dal database
def materiale(a):
    db = sqlite3.connect(f"file:{a.db}?mode=ro", uri=True)
    da = (datetime.now(ROMA) - timedelta(days=a.giorni)).strftime("%Y-%m-%dT%H:%M:%S")
    righe = db.execute("SELECT id, tipo, titolo, oggetto, data, url, fonte, scaricato_il FROM documenti "
                       "WHERE scaricato_il >= ? ORDER BY scaricato_il DESC, id DESC", (da,)).fetchall()
    atti, spunti = [], []
    recenti = (datetime.now(ROMA) - timedelta(days=45)).date().isoformat()
    for did, tipo, titolo, oggetto, data, url, fonte, quando in righe:
        tipo = tipo or ""
        r = {"atto": f"d{did}", "tipo": tipo, "titolo": titolo or "", "oggetto": (oggetto or "")[:600],
             "data": data or "", "url": url or "", "fonte": fonte or "", "arrivato": (quando or "")[:16]}
        if tipo.startswith("dottrina"):
            spunti.append(r)
            continue
        if ESCLUSI.match(tipo):
            continue
        # atti vecchi caricati in blocco (es. il primo caricamento della Corte costituzionale) non sono novità
        if data and data < recenti:
            continue
        atti.append(r)
    atti = atti[:80]
    # testi: i frammenti degli atti appena arrivati sono in fondo alla tabella (doc_id non è indicizzato,
    # una ricerca per atto la leggerebbe tutta): si scorre dall'ultimo frammento all'indietro
    voluti = {int(x["atto"][1:]): [] for x in atti}
    mancano, letti, ultimo = set(voluti), 0, 0
    for rid, did, t in db.execute("SELECT rowid, doc_id, testo FROM frammenti ORDER BY rowid DESC"):
        letti += 1
        did = int(did)
        if did in voluti:
            voluti[did].append((rid, t))
            mancano.discard(did)
            ultimo = letti
        # i frammenti di un atto sono consecutivi: trovati tutti, ci si ferma dopo 1000 righe senza atti voluti
        if (not mancano and letti - ultimo > 1000) or letti > 600000:
            break
    for x in atti:
        pezzi = [t for _, t in sorted(voluti[int(x["atto"][1:])])]
        x["testo"] = re.sub(r"\s+\n", "\n", "\n".join(pezzi))[:a.caratteri]
    out = {"generato": datetime.now(ROMA).isoformat(timespec="minutes"), "giorni": a.giorni,
           "atti": atti, "dottrina": spunti[:60]}
    Path(a.uscita).write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
    print(f"Materiale della rivista: {len(atti)} atti e {len(spunti)} articoli di dottrina negli ultimi {a.giorni} giorni")


# ------------------------------------------------------------------ Drive (agente)
def _drive():
    import cloud_pagina as cp
    return cp


def _cartella_motore(cp, tok):
    c = cp.cerca(tok, f"name = '{cp.CARTELLA}' and mimeType = 'application/vnd.google-apps.folder' "
                      "and 'root' in parents and trashed = false")
    if not c:
        cp.esci(f"cartella '{cp.CARTELLA}' non trovata su Drive")
    return c[0]["id"]


def _sottocartella(cp, tok, crea=False):
    padre = _cartella_motore(cp, tok)
    c = cp.cerca(tok, f"name = '{SOTTOCARTELLA}' and '{padre}' in parents and "
                      "mimeType = 'application/vnd.google-apps.folder' and trashed = false")
    if c:
        return c[0]["id"]
    if not crea:
        return None
    meta = json.dumps({"name": SOTTOCARTELLA, "mimeType": "application/vnd.google-apps.folder", "parents": [padre]}).encode()
    req = urllib.request.Request("https://www.googleapis.com/drive/v3/files?fields=id", data=meta, method="POST",
                                 headers={"Authorization": "Bearer " + tok, "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=120) as r:
        return json.load(r)["id"]


def _carica(cp, tok, cartella, nome, dati: bytes):
    esistenti = cp.cerca(tok, f"name = '{nome}' and '{cartella}' in parents and trashed = false")
    confine = "confine_rivista_7f3a"
    meta = {"name": nome} if esistenti else {"name": nome, "parents": [cartella]}
    corpo = (f"--{confine}\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n{json.dumps(meta)}\r\n"
             f"--{confine}\r\nContent-Type: application/json\r\n\r\n").encode() + dati + f"\r\n--{confine}--".encode()
    if esistenti:
        url, metodo = f"https://www.googleapis.com/upload/drive/v3/files/{esistenti[0]['id']}?uploadType=multipart", "PATCH"
    else:
        url, metodo = "https://www.googleapis.com/upload/drive/v3/files?uploadType=multipart", "POST"
    req = urllib.request.Request(url, data=corpo, method=metodo, headers={
        "Authorization": "Bearer " + tok, "Content-Type": f"multipart/related; boundary={confine}"})
    try:
        with urllib.request.urlopen(req, timeout=300) as r:
            r.read()
    except Exception as e:  # noqa: BLE001
        cp.esci(f"caricamento su Drive non riuscito ({type(e).__name__}: {getattr(e, 'code', '')})")


def _uscite_drive(cp, tok, cartella):
    if not cartella:
        return []
    url = "https://www.googleapis.com/drive/v3/files?" + urllib.parse.urlencode(
        {"q": f"'{cartella}' in parents and trashed = false", "fields": "files(id,name)", "pageSize": 1000})
    return [f for f in cp.api(tok, url)["files"] if re.fullmatch(r"\d{4}-\d\d-\d\d\.json", f["name"])]


# ------------------------------------------------------------------ agente: prepara il materiale
def prepara(a):
    cp = _drive()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    tok = cp.accesso()
    mat = json.loads(cp.file_drive(tok, MATERIALE))
    cartella = _sottocartella(cp, tok)
    uscite = sorted(_uscite_drive(cp, tok, cartella), key=lambda f: f["name"])
    usati, ultime = set(), []
    for f in uscite[-10:]:
        u = json.loads(cp.api(tok, f"https://www.googleapis.com/drive/v3/files/{f['id']}?alt=media", raw=True).read())
        ultime.append((u.get("data"), u.get("copertina", {}).get("titolo", "")))
        for art in u.get("articoli", []):
            usati.update(x.get("atto") for x in art.get("fonti", []) if x.get("atto"))
    atti = [x for x in mat["atti"] if x["atto"] not in usati]
    # notizie delle testate degli ultimi 2 giorni (solo spunti)
    import base64
    import gzip
    nb = cp.file_drive(tok, cp.F_NOT)
    nd = json.loads(gzip.decompress(base64.b64decode(nb)))
    da = (datetime.now(ROMA).date() - timedelta(days=1)).isoformat()
    notizie = [{k: n.get(k) for k in ("data", "testata", "titolo", "sintesi", "url", "materie") if n.get(k)}
               for n in nd.get("notizie", []) if n.get("data", "") >= da]
    dottrina = [x for x in mat.get("dottrina", []) if x["atto"] not in usati]
    numero = len([f for f in uscite if f["name"] < f"{oggi()}.json"]) + 1
    (out / "materiale.json").write_text(json.dumps(
        {"data": oggi(), "numero": numero, "atti": atti, "notizie": notizie, "dottrina": dottrina,
         "uscite_precedenti": ultime}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"Materiale generato il {mat['generato']} (dal workflow della notte).")
    print(f"Uscita n. {numero} del {oggi()}: {len(atti)} atti nuovi non ancora trattati, {len(notizie)} notizie, "
          f"{len(dottrina)} articoli di dottrina -> {out / 'materiale.json'}")
    if not mat["generato"].startswith(oggi()):
        print("ATTENZIONE: il materiale non è di stanotte (l'aggiornamento notturno potrebbe non essere finito).")
    novita = len(atti) + min(len(notizie), 10)
    print(f"NOVITA: {novita} ({'sufficienti' if len(atti) + len(notizie) >= MIN_NOVITA else 'meno di 3: uscita da saltare'})")


# ------------------------------------------------------------------ controllo dell'uscita
def parole(s: str) -> int:
    return len(re.findall(r"\w+", s or ""))


def controlla(u: dict, ids_validi: set[str] | None) -> tuple[list[str], list[str]]:
    errori, avvisi = [], []
    for k in ("data", "copertina", "articoli"):
        if k not in u:
            errori.append(f"manca il campo «{k}»")
    if errori:
        return errori, avvisi
    if not re.fullmatch(r"\d{4}-\d\d-\d\d", str(u["data"])):
        errori.append("«data» deve essere AAAA-MM-GG")
    cop = u["copertina"]
    if not cop.get("titolo"):
        errori.append("manca il titolo di copertina")
    if not isinstance(cop.get("temi"), list) or not 2 <= len(cop["temi"]) <= 6:
        errori.append("la copertina deve avere da 2 a 6 temi")
    arts = u["articoli"]
    if not arts or arts[0].get("rubrica") != "In primo piano":
        errori.append("il primo articolo deve essere della rubrica «In primo piano»")
    if sum(1 for x in arts if x.get("rubrica") == "In primo piano") != 1:
        errori.append("serve esattamente un articolo «In primo piano»")
    for i, x in enumerate(arts, 1):
        nome = f"articolo {i} «{(x.get('titolo') or '')[:50]}»"
        if x.get("rubrica") not in RUBRICHE:
            errori.append(f"{nome}: rubrica «{x.get('rubrica')}» non ammessa ({', '.join(RUBRICHE)})")
        for k in ("titolo", "testo"):
            if not x.get(k):
                errori.append(f"{nome}: manca «{k}»")
        n = parole(x.get("testo", ""))
        lim = (600, 900) if x.get("rubrica") == "In primo piano" else (150, 250)
        if n < lim[0] * 0.85 or n > lim[1] * 1.15:
            avvisi.append(f"{nome}: {n} parole (previste {lim[0]}-{lim[1]})")
        if not x.get("fonti"):
            errori.append(f"{nome}: serve almeno una fonte ufficiale")
        for f in x.get("fonti", []):
            if not str(f.get("url", "")).startswith("https://"):
                errori.append(f"{nome}: fonte senza link https ({f.get('titolo', '')[:40]})")
            if f.get("atto") and ids_validi is not None and f["atto"] not in ids_validi:
                errori.append(f"{nome}: l'atto {f['atto']} non è nel materiale del giorno")
        for n_ in x.get("notizie", []) or []:
            if not str(n_.get("url", "")).startswith("https://"):
                errori.append(f"{nome}: notizia senza link https")
    return errori, avvisi


def salva(a):
    cp = _drive()
    u = json.loads(Path(a.file).read_text(encoding="utf-8"))
    u.setdefault("data", oggi())
    u["testata"] = TESTATA
    mat_f = Path(a.out) / "materiale.json"
    mat = json.loads(mat_f.read_text(encoding="utf-8")) if mat_f.exists() else {}
    ids = {x["atto"] for x in mat.get("atti", [])} | {x["atto"] for x in mat.get("dottrina", [])} if mat else None
    if mat:
        u["numero"] = mat.get("numero")
    errori, avvisi = controlla(u, ids)
    for x in avvisi:
        print("Avviso:", x)
    if errori:
        print("L'uscita NON è stata salvata. Correggi e riprova:")
        for x in errori:
            print(" -", x)
        sys.exit(1)
    u["redatto"] = datetime.now(ROMA).isoformat(timespec="minutes")
    nome = ("prova_" if a.prova else "") + f"{u['data']}.json"
    tok = cp.accesso()
    cartella = _sottocartella(cp, tok, crea=True)
    _carica(cp, tok, cartella, nome, json.dumps(u, ensure_ascii=False, indent=1).encode("utf-8"))
    print(f"Uscita salvata su Drive: {cp.CARTELLA}/{SOTTOCARTELLA}/{nome} "
          f"({len(u['articoli'])} articoli, {sum(parole(x['testo']) for x in u['articoli'])} parole)")


# ------------------------------------------------------------------ workflow: elenco delle uscite per il sito
def indice(a):
    d = Path(a.cartella)
    voci = []
    for f in sorted(d.glob("????-??-??.json"), reverse=True):
        try:
            u = json.loads(f.read_text(encoding="utf-8"))
        except Exception as e:  # noqa: BLE001
            print(f"! {f.name} non leggibile ({e}): tolto dal sito")
            f.unlink()
            continue
        voci.append({"data": u.get("data", f.stem), "numero": u.get("numero"), "titolo": u.get("copertina", {}).get("titolo", ""),
                     "temi": u.get("copertina", {}).get("temi", [])[:6], "articoli": len(u.get("articoli", []))})
    for f in d.glob("prova_*.json"):
        f.unlink()
    (d / "indice.json").write_text(json.dumps({"testata": TESTATA, "uscite": voci}, ensure_ascii=False), encoding="utf-8")
    print(f"Rivista: {len(voci)} uscite nel sito")


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("materiale"); p.add_argument("db"); p.add_argument("uscita")
    p.add_argument("--giorni", type=int, default=3); p.add_argument("--caratteri", type=int, default=7000)
    p.set_defaults(f=materiale)
    p = sub.add_parser("prepara"); p.add_argument("--out", default="_rivista"); p.set_defaults(f=prepara)
    p = sub.add_parser("salva"); p.add_argument("file"); p.add_argument("--prova", action="store_true")
    p.add_argument("--out", default="_rivista"); p.set_defaults(f=salva)
    p = sub.add_parser("indice"); p.add_argument("cartella"); p.set_defaults(f=indice)
    a = ap.parse_args()
    a.f(a)


if __name__ == "__main__":
    main()
