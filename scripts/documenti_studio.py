"""Documenti dello studio: dal pulsante «Carica documenti» del sito alla banca dati.

Percorso di un documento:
1. il sito (sito/functions/documenti/carica.js) lo tiene da parte in Cloudflare KV (spazio «bdf-documenti-studio»);
2. il primo giro notturno lo preleva dal KV (preleva), lo copia con rclone nella cartella Drive
   «Banca dati fiscale - Documenti dello studio» e, solo se la copia è riuscita, lo toglie dal KV (svuota);
3. la cartella Drive viene scaricata in dati/documenti_studio/ e allineata al database (importa):
   nuovi e cambiati entrano come tipo «documento-studio», quelli cancellati da Drive escono dalla banca dati.

Sottocomandi:
  prepara-kv                     crea lo spazio KV (se manca) e lo collega al sito come DOCUMENTI
  preleva --cartella DIR         scarica i documenti del KV in DIR (elenco delle chiavi in DIR/.prelevati.json)
  svuota  --cartella DIR         toglie dal KV le chiavi prelevate
  importa --dir DATI --cartella DATI/documenti_studio

Variabili: CLOUDFLARE_API_TOKEN, CLOUDFLARE_ACCOUNT_ID (mai stampate).
Il repository è pubblico e i registri di GitHub si leggono da fuori: qui si stampano solo numeri e id,
mai i nomi dei documenti (potrebbero contenere nomi di persone).
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from datetime import datetime
from pathlib import Path
from xml.etree import ElementTree

import bdf

TITOLO_KV = "bdf-documenti-studio"
PROGETTO = "banca-dati-studio"
BINDING = "DOCUMENTI"
AMMESSE = (".pdf", ".docx", ".txt")
TIPO = "documento-studio"
FONTE = "Documenti dello studio"
PRELEVATI = ".prelevati.json"
CF = "https://api.cloudflare.com/client/v4"


# ------------------------------------------------------------------ funzioni pure
def nome_sicuro(s: str) -> str:
    """Stesse regole di nomeSicuro in sito/functions/documenti/carica.js."""
    n = re.split(r"[\\/]", str(s or ""))[-1]
    n = re.sub(r"[\x00-\x1f\x7f]", "", n)
    n = re.sub(r"\.\.+", ".", n).strip()
    n = n.lstrip(".").strip()
    if not n:
        return ""
    i = n.rfind(".")
    est = n[i:] if i > 0 and len(n) - i <= 10 else ""
    if len(n) > 120:
        n = n[:120 - len(est)] + est
    # al massimo 200 byte: i nomi di file più lunghi di 255 byte non si possono scrivere su disco
    while len(n.encode("utf-8")) > 200:
        n = n[:len(n) - len(est) - 1] + est
    return n


def testo_docx(dati: bytes) -> list[str]:
    """Paragrafi di un file Word (.docx), dal testo di word/document.xml."""
    w = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    try:
        with zipfile.ZipFile(io.BytesIO(dati)) as z:
            xml = z.read("word/document.xml")
        if b"<!DOCTYPE" in xml or b"<!ENTITY" in xml:  # un vero .docx non ne ha: niente entità espandibili
            return []
        radice = ElementTree.fromstring(xml)
    except Exception:  # noqa: BLE001
        return []
    out = []
    for p in radice.iter(w + "p"):
        parti = []
        for el in p.iter():
            if el.tag == w + "t" and el.text:
                parti.append(el.text)
            elif el.tag == w + "tab":
                parti.append(" ")
            elif el.tag in (w + "br", w + "cr"):
                parti.append("\n")
        t = "".join(parti).strip()
        if t:
            out.append(t)
    return out


def _estensione(nome: str) -> str:
    i = nome.rfind(".")
    return nome[i:].lower() if i >= 0 else ""


# ------------------------------------------------------------------ Cloudflare
class ErroreApi(Exception):
    def __init__(self, stato: int, messaggio: str):
        super().__init__(f"{stato}: {messaggio}")
        self.stato = stato


def api(metodo: str, percorso: str, corpo=None):
    """Chiamata all'API di Cloudflare. Restituisce il JSON oppure i byte (valori del KV)."""
    token = os.environ.get("CLOUDFLARE_API_TOKEN", "")
    dati, tipo = None, None
    if corpo is not None:
        dati, tipo = json.dumps(corpo).encode(), "application/json"
    req = urllib.request.Request(CF + percorso, data=dati, method=metodo)
    req.add_header("Authorization", "Bearer " + token)
    if tipo:
        req.add_header("Content-Type", tipo)
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            grezzo = r.read()
            if "/values/" in percorso:  # contenuto di un documento: sempre i byte, così com'è
                return grezzo
            if "json" in (r.headers.get("content-type") or ""):
                return json.loads(grezzo)
            return grezzo
    except urllib.error.HTTPError as e:
        msg = ""
        try:
            msg = "; ".join(x.get("message", "") for x in json.loads(e.read()).get("errors", []))
        except Exception:  # noqa: BLE001
            pass
        raise ErroreApi(e.code, msg or e.reason) from None


def _conto() -> str:
    return os.environ.get("CLOUDFLARE_ACCOUNT_ID", "")


def kv_ns(crea: bool = False) -> str | None:
    conto = _conto()
    r = api("GET", f"/accounts/{conto}/storage/kv/namespaces?per_page=100")
    for ns in r.get("result") or []:
        if ns.get("title") == TITOLO_KV:
            return ns["id"]
    if not crea:
        return None
    r = api("POST", f"/accounts/{conto}/storage/kv/namespaces", {"title": TITOLO_KV})
    print(f"Creato lo spazio {TITOLO_KV} su Cloudflare")
    return r["result"]["id"]


def _valore(chiave: str) -> str:
    return urllib.parse.quote(chiave, safe="")


def prepara_kv() -> None:
    conto = _conto()
    ns = kv_ns(crea=True)
    p = api("GET", f"/accounts/{conto}/pages/projects/{PROGETTO}")["result"]
    prod = ((p.get("deployment_configs") or {}).get("production") or {})
    kvs = dict(prod.get("kv_namespaces") or {})
    if (kvs.get(BINDING) or {}).get("namespace_id") == ns:
        print("KV dei documenti già collegato al sito")
        return
    kvs[BINDING] = {"namespace_id": ns}
    api("PATCH", f"/accounts/{conto}/pages/projects/{PROGETTO}",
        {"deployment_configs": {"production": {"kv_namespaces": kvs}}})
    print("KV dei documenti collegato al sito: vale dalla prossima pubblicazione")


def preleva(cartella: Path) -> int:
    cartella.mkdir(parents=True, exist_ok=True)
    conto = _conto()
    ns = kv_ns()
    if not ns:
        print("Nessuno spazio dei documenti su Cloudflare: niente da prelevare")
        return 0
    chiavi, cursore = [], ""
    while True:
        q = f"/accounts/{conto}/storage/kv/namespaces/{ns}/keys?prefix=doc%3A&limit=1000"
        r = api("GET", q + (f"&cursor={urllib.parse.quote(cursore)}" if cursore else ""))
        chiavi += r.get("result") or []
        cursore = (r.get("result_info") or {}).get("cursor") or ""
        if not cursore:
            break
    prelevate, nomi = [], set()
    for k in sorted(chiavi, key=lambda x: x["name"]):  # in ordine di caricamento
        nome = nome_sicuro((k.get("metadata") or {}).get("nome", ""))
        if not nome or _estensione(nome) not in AMMESSE:
            print(f"::warning::documento con nome non valido lasciato sul KV ({k['name']})")
            continue
        # due documenti con lo stesso nome nella stessa notte: il secondo diventa «nome (2).pdf»
        # (tra notti diverse, invece, lo stesso nome vale come nuova versione del documento)
        base, est = nome[:-len(_estensione(nome))], _estensione(nome)
        n = 2
        while nome in nomi:
            nome = f"{base} ({n}){est}"
            n += 1
        try:
            dati = api("GET", f"/accounts/{conto}/storage/kv/namespaces/{ns}/values/{_valore(k['name'])}")
            (cartella / nome).write_bytes(dati if isinstance(dati, bytes) else json.dumps(dati).encode())
        except (ErroreApi, OSError, urllib.error.URLError, TimeoutError) as e:
            # solo la chiave nel registro (pubblico), mai il nome: il documento resta sul KV e si riprova
            print(f"::warning::documento non prelevato, resta sul KV ({k['name']}: {type(e).__name__})")
            continue
        prelevate.append(k["name"])
        nomi.add(nome)
    if prelevate:
        (cartella / PRELEVATI).write_text(json.dumps(prelevate), encoding="utf-8")
    print(f"Documenti caricati dal sito: {len(nomi)}")
    return len(nomi)


def svuota(cartella: Path) -> None:
    f = cartella / PRELEVATI
    if not f.exists():
        print("Nessun documento da togliere dal KV")
        return
    chiavi = json.loads(f.read_text(encoding="utf-8"))
    conto = _conto()
    ns = kv_ns()
    if not ns:
        return
    for k in chiavi:
        api("DELETE", f"/accounts/{conto}/storage/kv/namespaces/{ns}/values/{_valore(k)}")
    f.unlink()
    print(f"Tolti dal KV {len(chiavi)} documenti già copiati su Drive")


# ------------------------------------------------------------------ database
def _pezzi(f: Path, dati: bytes) -> tuple[list[tuple[str, str]], int | None, str | None]:
    est = _estensione(f.name)
    if est == ".pdf":
        pagine = bdf.testo_pdf(dati)
        vuoto = sum(len(p.strip()) for p in pagine) < 100
        return ([(f"pag. {i}", p) for i, p in enumerate(pagine, 1) if p.strip()], len(pagine),
                "PDF senza testo (scansione?)" if vuoto else None)
    if est == ".docx":
        return [("testo", "\n\n".join(testo_docx(dati)))], None, None
    try:
        t = dati.decode("utf-8-sig")
    except UnicodeDecodeError:
        t = dati.decode("cp1252", errors="replace")
    return [("testo", t)], None, None


def importa(base: Path, cartella: Path) -> None:
    import fonti  # qui per non caricarlo nei sottocomandi che parlano solo con Cloudflare
    if not cartella.is_dir():
        print("Cartella dei documenti dello studio assente: nessuna modifica alla banca dati")
        return
    db = bdf.apri_db(base)
    db.execute("CREATE TABLE IF NOT EXISTS documenti_studio(nome TEXT PRIMARY KEY, impronta TEXT, doc_id INTEGER)")
    presenti, ignorati = {}, 0
    for f in sorted(cartella.iterdir()):
        if not f.is_file() or f.name.startswith("."):
            continue
        if _estensione(f.name) not in AMMESSE:
            ignorati += 1
            continue
        presenti[f.name] = f
    nuovi = errori = 0
    for pos, (nome, f) in enumerate(presenti.items(), 1):
        try:
            dati = f.read_bytes()
            imp = hashlib.sha256(dati).hexdigest()
            r = db.execute("SELECT impronta, doc_id FROM documenti_studio WHERE nome=?", (nome,)).fetchone()
            if r and r[0] == imp and db.execute("SELECT 1 FROM documenti WHERE id=? AND tipo=?", (r[1], TIPO)).fetchone():
                continue
            pezzi, pagine, nota = _pezzi(f, dati)
            data = datetime.fromtimestamp(f.stat().st_mtime).date().isoformat()
            titolo = nome[:nome.rfind(".")] if "." in nome else nome
            doc_id = fonti._inserisci(db, TIPO, titolo, "", data, f"studio:documenti/{nome}", f"documenti_studio/{nome}",
                                      FONTE, pezzi, pagine=pagine, note=nota, sostituisci=True)
            db.execute("INSERT OR REPLACE INTO documenti_studio(nome, impronta, doc_id) VALUES (?,?,?)", (nome, imp, doc_id))
            db.commit()
        except Exception as e:  # noqa: BLE001 - un file difettoso non ferma gli altri; resta in «presenti» (non è cancellato)
            db.rollback()
            errori += 1
            # niente nome (registro pubblico): posizione in ordine alfabetico e tipo di errore
            print(f"::warning::documento dello studio n. {pos} non importato ({type(e).__name__}): si riprova la prossima notte")
            continue
        nuovi += 1
        print(f"  + d{doc_id}" + (" (PDF senza testo: lo legge il passo OCR)" if nota else ""))
    tolti = 0
    for nome, doc_id in db.execute("SELECT nome, doc_id FROM documenti_studio").fetchall():
        if nome in presenti:
            continue
        if db.execute("SELECT 1 FROM documenti WHERE id=? AND tipo=?", (doc_id, TIPO)).fetchone():  # mai altri atti
            db.execute("DELETE FROM frammenti WHERE doc_id=?", (doc_id,))
            db.execute("DELETE FROM documenti WHERE id=? AND tipo=?", (doc_id, TIPO))
        db.execute("DELETE FROM documenti_studio WHERE nome=?", (nome,))
        tolti += 1
        print(f"  - d{doc_id} tolto (cancellato da Drive)")
    db.commit()
    db.close()
    print(f"Documenti dello studio: {nuovi} nuovi o aggiornati, {tolti} tolti, {len(presenti)} in tutto"
          + (f" ({ignorati} file di formato non ammesso ignorati)" if ignorati else "")
          + (f", {errori} non importati" if errori else ""))


# ------------------------------------------------------------------ comando
def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("prepara-kv")
    for c in ("preleva", "svuota"):
        sub.add_parser(c).add_argument("--cartella", required=True)
    i = sub.add_parser("importa")
    i.add_argument("--dir")
    i.add_argument("--cartella", required=True)
    a = ap.parse_args(argv)
    if a.cmd == "importa":
        try:
            importa(bdf.cartella_dati(a.dir), Path(a.cartella))
        except Exception as e:  # noqa: BLE001 - il messaggio può contenere nomi di file: solo il tipo di errore
            print(f"::warning::Documenti dello studio (importa) non riuscito: {type(e).__name__}")
            return 1
        return 0
    if not os.environ.get("CLOUDFLARE_API_TOKEN") or not os.environ.get("CLOUDFLARE_ACCOUNT_ID"):
        print(f"::warning::Documenti dello studio ({a.cmd}): mancano i secret di Cloudflare")
        return 1 if a.cmd == "svuota" else 0
    try:
        if a.cmd == "prepara-kv":
            prepara_kv()
        elif a.cmd == "preleva":
            preleva(Path(a.cartella))
        else:
            svuota(Path(a.cartella))
    except ErroreApi as e:
        if e.stato in (401, 403):
            print(f"::warning::Il token di Cloudflare non può usare lo spazio dei documenti ({e}): serve il permesso "
                  "Account → Workers KV Storage → Modifica. Il caricamento dei documenti dal sito resta sospeso.")
        else:
            print(f"::warning::Documenti dello studio ({a.cmd}): {e}")
        return 1 if a.cmd == "svuota" else 0
    except (urllib.error.URLError, TimeoutError) as e:
        print(f"::warning::Documenti dello studio ({a.cmd}): Cloudflare non raggiungibile ({type(e).__name__})")
        return 1 if a.cmd == "svuota" else 0
    except Exception as e:  # noqa: BLE001 - il messaggio può contenere nomi di file: solo il tipo di errore
        print(f"::warning::Documenti dello studio ({a.cmd}) non riuscito: {type(e).__name__}")
        return 1 if a.cmd == "svuota" else 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
