"""Normativa italiana vigente completa da Normattiva (licenza CC BY 4.0).

Tre passi:
1. elenco degli atti abrogati (collezione "Atti normativi abrogati"): servono solo i codici, il testo non si legge;
2. tutte le collezioni preconfezionate in versione vigente: si indicizzano gli atti non abrogati;
3. gli atti che non stanno in nessuna collezione (soprattutto leggi ordinarie): elenco dalla ricerca
   avanzata delle API Open Data, poi testo vigente atto per atto (pagina di dettaglio + XML Akoma Ntoso).

Ogni atto ha una riga in `normattiva_atti` (codice redazionale, stato, doc_id), così le esecuzioni
successive riprendono da dove si erano fermate. Con --incrementale si riscaricano solo gli atti
che Normattiva segnala come aggiornati dall'ultima esecuzione.
"""
from __future__ import annotations

import base64
import html
import time
import json
import re
import sqlite3
import urllib.parse
import urllib.request
import zipfile
from datetime import datetime, timedelta

import bdf
from bdf import NORMATTIVA, OPENDATA_API, Rete, apri_db, articoli_akn, cartella_dati, indicizza, meta_akn, nome_file

ABROGATI = "Atti normativi abrogati (in originale)"
SEGNO_ABROGATO = re.compile(rb"\(\(\s*PROVVEDIMENTO\s+ABROGATO", re.I)
TIPI_DESCR = {
    "PLE": "Leggi", "PRL": "Regi decreti-legge", "PLU": "Decreti luogotenenziali", "PDL": "Decreti-legge",
    "PLL": "Decreti legislativi", "DCT": "Decreti", "DCS": "Decreti legislativi del Capo provvisorio dello Stato",
    "DLL": "Decreti-legge luogotenenziali", "PCS": "Decreti del Capo provvisorio dello Stato",
    "PLG": "Decreti legislativi luogotenenziali", "PDM": "Decreti ministeriali", "PRD": "Regi decreti",
    "PPR": "DPR", "RDL": "Regi decreti legislativi", "PLC": "Leggi costituzionali",
}

SCHEMA = """
CREATE TABLE IF NOT EXISTS normattiva_atti (
  codice TEXT PRIMARY KEY, data_gu TEXT, tipo TEXT, stato TEXT, doc_id INTEGER, verificato TEXT
);
CREATE TABLE IF NOT EXISTS normattiva_meta (chiave TEXT PRIMARY KEY, valore TEXT);
"""


def _ora() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _post(rete: Rete, percorso: str, corpo: dict, tentativi: int = 5, timeout: int = 60) -> dict:
    import time
    attesa = bdf.PAUSA - (time.time() - rete.ultima)
    if attesa > 0:
        time.sleep(attesa)
    rete.ultima = time.time()
    req = urllib.request.Request(OPENDATA_API + percorso, data=json.dumps(corpo).encode(),
                                 headers={"User-Agent": bdf.UA, "Content-Type": "application/json"})
    # 5 tentativi con pause brevi (10, 20, 40, 60 s): se Normattiva non risponde si rinuncia in pochi minuti,
    # invece di tenere occupato per ore il tempo dei download (notti del 21 e 22/12/2026)
    for n in range(tentativi):
        try:
            with rete.opener.open(req, timeout=timeout) as r:
                return json.loads(r.read())
        except Exception as e:  # noqa: BLE001
            if n == tentativi - 1:
                raise
            pausa = min(60, 10 * 2 ** n)
            print(f"  ! errore API ({e}), riprovo tra {pausa} s...", flush=True)
            time.sleep(pausa)
    return {}


def _codice(nome_zip: str) -> tuple[str, str] | None:
    """'LEGGE_19530411_328/1953-05-12_053U0328_VIGENZA_..._V0.xml' -> ('1953-05-12', '053U0328')."""
    parti = nome_zip.split("/")
    if len(parti) < 2:
        return None
    p = parti[1].split("_")
    if len(p) < 2 or not re.match(r"\d{4}-\d{2}-\d{2}$", p[0]):
        return None
    return p[0], p[1]


def scarica_a_pezzi(rete: Rete, url: str, destinazione, tentativi: int = 8, pausa: float = 5, timeout: int = 60):
    """Scarica `url` in `destinazione` a blocchi. Se la connessione cade a metà (Normattiva lo fa con i file
    grandi: IncompleteRead) riprende da dove era arrivato con un'intestazione Range, invece di ricominciare.
    Un file incompleto non viene mai lasciato al posto di quello buono: si scrive in `.part` e si rinomina alla fine.
    `tentativi` conta solo i tentativi di fila SENZA avanzare: finché il file cresce si continua."""
    import http.client
    import urllib.error
    from pathlib import Path
    dest = Path(destinazione)
    parte = dest.with_name(dest.name + ".part")
    parte.unlink(missing_ok=True)
    finale = None          # indirizzo definitivo dopo il reindirizzamento (è lì che vale Range)
    totale = None
    ultimo = None
    senza_progresso = 0
    while True:
        scritti = parte.stat().st_size if parte.exists() else 0
        attesa = bdf.PAUSA - (time.time() - rete.ultima)
        if attesa > 0:
            time.sleep(attesa)
        rete.ultima = time.time()
        intest = {"User-Agent": bdf.UA}
        indirizzo = url
        if scritti and finale:
            indirizzo = finale
            intest["Range"] = f"bytes={scritti}-"
        try:
            with rete.opener.open(urllib.request.Request(indirizzo, headers=intest), timeout=timeout) as r:
                if r.status == 206 and scritti:
                    modo = "ab"
                else:
                    modo, scritti = "wb", 0          # il server ha mandato tutto da capo
                finale = r.geturl()
                lung = r.headers.get("Content-Length")
                if lung is not None:
                    totale = scritti + int(lung)
                with open(parte, modo) as f:
                    while True:
                        blocco = r.read(1 << 20)
                        if not blocco:
                            break
                        f.write(blocco)
            dim = parte.stat().st_size
            if totale is not None and dim != totale:
                raise http.client.IncompleteRead(b"", totale - dim)
            parte.replace(dest)
            return dest
        except urllib.error.HTTPError as e:
            ultimo = e
            if e.code == 416:                         # ripresa oltre la fine: ricomincia da capo
                parte.unlink(missing_ok=True)
        except Exception as e:  # noqa: BLE001 (IncompleteRead, timeout, connessione chiusa)
            ultimo = e
        ora = parte.stat().st_size if parte.exists() else 0
        senza_progresso = 0 if ora > scritti else senza_progresso + 1
        if senza_progresso >= tentativi:
            parte.unlink(missing_ok=True)
            raise RuntimeError(f"download non riuscito dopo {tentativi} tentativi senza avanzare: {ultimo}")
        durata = min(60, pausa * (senza_progresso + 1))
        print(f"  ! download interrotto ({type(ultimo).__name__}), "
              f"ripresa da {ora / 1e6:.1f} MB tra {durata:.0f} s...", flush=True)
        time.sleep(durata)


def _scarica_zip(rete: Rete, base, nome: str, formato: str, rinnova: bool):
    cart = base / "norme" / "collezioni"
    cart.mkdir(parents=True, exist_ok=True)
    f = cart / (nome_file(nome) + ("" if formato == "V" else f"_{formato}") + ".zip")
    if f.exists() and not rinnova:
        return f
    q = urllib.parse.urlencode({"nome": nome, "formato": "AKN", "formatoRichiesta": formato})
    print(f"  scarico la collezione '{nome}'...", flush=True)
    tmp = f.with_name(f.name + ".nuovo")
    try:
        scarica_a_pezzi(rete, f"{OPENDATA_API}/collections/download/collection-preconfezionata?{q}", tmp)
        with open(tmp, "rb") as g:
            if g.read(2) != b"PK":
                raise RuntimeError(f"risposta non valida per la collezione {nome}")
        tmp.replace(f)
    finally:
        tmp.unlink(missing_ok=True)
    print(f"  ZIP {f.stat().st_size / 1e6:.1f} MB")
    return f


_ULTIMO_COMMIT = [time.monotonic()]


def _forse_commit(db, ogni=2.0):
    """Transazioni brevi: chiude la scrittura almeno ogni `ogni` secondi, così gli altri
    download (INPS, prassi degli enti) possono scrivere nello stesso database."""
    if time.monotonic() - _ULTIMO_COMMIT[0] >= ogni:
        db.commit()
        # pausa breve: lascia il turno agli altri download in attesa di scrivere
        time.sleep(0.3)
        _ULTIMO_COMMIT[0] = time.monotonic()


def _registra(db, codice, data_gu, tipo, stato, doc_id=None):
    db.execute("INSERT INTO normattiva_atti(codice,data_gu,tipo,stato,doc_id,verificato) VALUES (?,?,?,?,?,?) "
               "ON CONFLICT(codice) DO UPDATE SET data_gu=excluded.data_gu, tipo=excluded.tipo, stato=excluded.stato,"
               " doc_id=COALESCE(excluded.doc_id, normattiva_atti.doc_id), verificato=excluded.verificato",
               (codice, data_gu, tipo, stato, doc_id, _ora()))


def _salva_atto(db, xml: bytes, fonte: str, rel: str, nota: str, aggiorna: bool) -> tuple[str, int | None]:
    """Indicizza un atto vigente. Restituisce (esito, doc_id): esito = nuovo|aggiornato|presente|vuoto."""
    m = meta_akn(xml)
    pezzi = articoli_akn(xml)
    if not pezzi:
        return "vuoto", None
    urn = m.get("urn")
    url = f"{NORMATTIVA}/uri-res/N2Ls?{urn}" if urn else f"{NORMATTIVA}/#{rel}"
    titolo = " ".join(x for x in [m.get("docType", "").upper(), m.get("docDate", "")] if x)
    if m.get("docNumber"):
        titolo += f", n. {m['docNumber']}"
    titolo = titolo or rel
    oggetto = m.get("docTitle", "")
    riga = db.execute("SELECT id FROM documenti WHERE url=?", (url,)).fetchone()
    if riga and not aggiorna:
        return "presente", riga[0]
    oggi = datetime.now().date().isoformat()
    if riga:
        doc_id = riga[0]
        db.execute("UPDATE documenti SET file=?, scaricato_il=?, pagine=?, note=? WHERE id=?",
                   (rel, oggi, len(pezzi), nota, doc_id))
        esito = "aggiornato"
    else:
        data = m.get("data")
        cur = db.execute(
            "INSERT INTO documenti(tipo,titolo,oggetto,data,anno,url,file,fonte,scaricato_il,pagine,note)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            ("norma", titolo, oggetto, data, int(data[:4]) if data else None, url, rel, fonte, oggi, len(pezzi), nota))
        doc_id = cur.lastrowid
        esito = "nuovo"
    indicizza(db, doc_id, f"{titolo} - {oggetto}"[:400], pezzi, nuovo=(esito == "nuovo"))
    return esito, doc_id


def _xml(z: zipfile.ZipFile, n: str) -> bytes:
    xml = z.read(n).strip()
    if not xml.startswith(b"<"):
        try:
            xml = base64.b64decode(xml)
        except Exception:  # noqa: BLE001
            pass
    # alcuni atti storici contengono byte nulli o caratteri di controllo non ammessi in XML
    return re.sub(rb"[\x00-\x08\x0b\x0c\x0e-\x1f]", b"", xml)


def _abrogati_in_archivio(db) -> set[str]:
    return {r[0] for r in db.execute("SELECT codice FROM normattiva_atti WHERE stato = 'abrogato'")}


def passo_abrogati(rete, db, base, rinnova) -> set[str]:
    """Codici degli atti abrogati. La collezione di Normattiva è un unico ZIP di oltre 300 MB che il server
    spesso interrompe a metà: si scarica solo la domenica (cambia poco) e, se non arriva intera,
    si usa l'elenco già registrato in archivio dai controlli precedenti invece di fermare tutto."""
    print("\n=== 1. Elenco degli atti abrogati ===")
    in_archivio = _abrogati_in_archivio(db)
    f = base / "norme" / "collezioni" / (nome_file(ABROGATI) + "_O.zip")
    if in_archivio and not f.exists() and datetime.now().weekday() != 6:
        print(f"  uso l'elenco in archivio: {len(in_archivio)} atti abrogati (il file completo si scarica la domenica)")
        return in_archivio
    try:
        f = _scarica_zip(rete, base, ABROGATI, "O", rinnova)
    except Exception as e:  # noqa: BLE001
        if not in_archivio:
            raise
        print(f"  ! collezione degli abrogati non scaricata ({str(e)[:120]}): uso l'elenco in archivio, "
              f"{len(in_archivio)} atti abrogati")
        return in_archivio
    codici = set()
    with zipfile.ZipFile(f) as z:
        for n in z.namelist():
            c = _codice(n)
            if c:
                codici.add(c[1])
    print(f"  {len(codici)} atti abrogati")
    return codici


def passo_collezioni(rete, db, base, abrogati, rinnova, aggiorna, massimo) -> set[str]:
    print("\n=== 2. Collezioni preconfezionate (testo vigente) ===")
    elenco = json.loads(rete.get(OPENDATA_API + "/collections/collection-predefinite"))
    nomi = sorted({c["nomeCollezione"] for c in elenco if c["descrizioneFormatoCollezione"] == "VIGENTE"
                   and c["nomeCollezione"] != ABROGATI})
    coperti: set[str] = set()
    for nome in nomi:
        try:
            f = _scarica_zip(rete, base, nome, "V", rinnova)
        except Exception as e:  # noqa: BLE001
            print(f"  ! collezione '{nome}' non scaricata: {e}")
            continue
        oggi = datetime.now().date().isoformat()
        conta = {"nuovo": 0, "aggiornato": 0, "presente": 0, "vuoto": 0, "abrogato": 0, "doppio": 0}
        with zipfile.ZipFile(f) as z:
            per_atto: dict[str, str] = {}
            for n in z.namelist():
                if not n.lower().endswith(".xml"):
                    continue
                cart = n.split("/")[0]
                v = int((re.search(r"_V(\d+)\.xml$", n) or [0, 0])[1])
                if cart not in per_atto or v > int((re.search(r"_V(\d+)\.xml$", per_atto[cart]) or [0, 0])[1]):
                    per_atto[cart] = n
            fatti = 0
            for cart, n in sorted(per_atto.items()):
                _forse_commit(db)
                c = _codice(n)
                if not c:
                    continue
                data_gu, codice = c
                if codice in coperti:
                    conta["doppio"] += 1
                    continue
                coperti.add(codice)
                if codice in abrogati:
                    conta["abrogato"] += 1
                    _registra(db, codice, data_gu, f"collezione: {nome}", "abrogato")
                    continue
                xml = _xml(z, n)
                if SEGNO_ABROGATO.search(xml[:200000]):
                    conta["abrogato"] += 1
                    _registra(db, codice, data_gu, f"collezione: {nome}", "abrogato")
                    continue
                vig = re.search(r"VIGENZA_(\d{4}-\d{2}-\d{2})", n)
                nota = (f"testo vigente (versione Normattiva del {vig.group(1)}), collezione '{nome}' scaricata il {oggi}"
                        if vig else f"testo originale (atto mai modificato), collezione '{nome}' scaricata il {oggi}")
                try:
                    esito, doc_id = _salva_atto(db, xml, f"Normattiva - {nome}", f"{f.relative_to(base)}::{n}",
                                                nota, aggiorna)
                except Exception as e:  # noqa: BLE001
                    print(f"  ! XML non leggibile {n}: {e}")
                    continue
                conta[esito] += 1
                _registra(db, codice, data_gu, f"collezione: {nome}", "vigente" if doc_id else "vuoto", doc_id)
                fatti += 1
                if fatti % 500 == 0:
                    db.commit()
                if massimo and fatti >= massimo:
                    break
        db.commit()
        print(f"  {nome}: " + ", ".join(f"{v} {k}" for k, v in conta.items() if v), flush=True)
    return coperti


def _elenco_tipo(rete, tipo: str, per_pagina: int = 100):
    pag = 1
    while True:
        d = _post(rete, "/ricerca/avanzata", {"filtriMap": {"codice_tipo_provvedimento": tipo},
                                               "orderType": "recente",
                                               "paginazione": {"paginaCorrente": pag, "numeroElementiPerPagina": per_pagina}})
        atti = d.get("listaAtti") or []
        for a in atti:
            yield a
        if not atti or pag >= (d.get("numeroPagine") or 0):
            return
        pag += 1


def _scarica_singolo(rete: Rete, data_gu: str, codice: str) -> bytes | None:
    pagina = rete.get(f"{NORMATTIVA}/atto/caricaDettaglioAtto?atto.dataPubblicazioneGazzetta={data_gu}"
                      f"&atto.codiceRedazionale={codice}").decode("utf-8", "replace")
    m = re.search(r'(/do/atto/caricaAKN\?[^"\'\s<>]+)', pagina)
    if not m:
        return None
    url = NORMATTIVA + html.unescape(m.group(1))
    url = re.sub(r"dataVigenza=\d*", "dataVigenza=" + datetime.now().strftime("%Y%m%d"), url)
    xml = rete.get(url)
    return xml if xml.lstrip().startswith(b"<?xml") or xml.lstrip().startswith(b"<akomaNtoso") else None


def passo_singoli(rete, db, base, abrogati, coperti, aggiorna, massimo, tipi=None):
    print("\n=== 3. Atti fuori dalle collezioni (leggi ordinarie e altri) ===")
    d = _post(rete, "/ricerca/avanzata", {"paginazione": {"paginaCorrente": 1, "numeroElementiPerPagina": 1}})
    faccette = {x["codice"]: x["valore"] for x in (d.get("facetMap") or {}).get("codice_tipo_provvedimento", [])}
    noti = {r[0]: r[1] for r in db.execute("SELECT codice, stato FROM normattiva_atti")}
    cart = base / "norme" / "singoli"
    cart.mkdir(parents=True, exist_ok=True)
    fatti = 0
    for tipo, quanti in sorted(faccette.items(), key=lambda x: -x[1]):
        if tipi and tipo not in tipi:
            continue
        descr = TIPI_DESCR.get(tipo, tipo)
        conta = {"nuovo": 0, "aggiornato": 0, "presente": 0, "vuoto": 0, "abrogato": 0, "in collezione": 0,
                 "già visto": 0, "errore": 0}
        print(f"  {descr} ({tipo}): {quanti} atti in Normattiva", flush=True)
        for a in _elenco_tipo(rete, tipo):
            _forse_commit(db)
            codice, data_gu = a.get("codiceRedazionale"), (a.get("dataGU") or "")[:10]
            if not codice or not data_gu:
                continue
            if codice in coperti:
                conta["in collezione"] += 1
                continue
            if codice in abrogati:
                conta["abrogato"] += 1
                if codice not in noti:
                    _registra(db, codice, data_gu, descr, "abrogato")
                continue
            if codice in noti and not aggiorna:
                conta["già visto"] += 1
                continue
            try:
                xml = _scarica_singolo(rete, data_gu, codice)
            except Exception as e:  # noqa: BLE001
                print(f"  ! {codice} del {data_gu}: {e}")
                conta["errore"] += 1
                continue
            if not xml:
                conta["vuoto"] += 1
                _registra(db, codice, data_gu, descr, "vuoto")
                continue
            if SEGNO_ABROGATO.search(xml[:200000]):
                conta["abrogato"] += 1
                _registra(db, codice, data_gu, descr, "abrogato")
                db.commit()
                continue
            f = cart / f"{data_gu}_{codice}.xml"
            f.write_bytes(xml)
            oggi = datetime.now().date().isoformat()
            try:
                esito, doc_id = _salva_atto(db, xml, f"Normattiva - {descr}", str(f.relative_to(base)),
                                            f"testo vigente al {oggi} (Normattiva, atto singolo)", aggiorna)
            except Exception as e:  # noqa: BLE001
                print(f"  ! XML non leggibile {codice}: {e}")
                conta["errore"] += 1
                continue
            conta[esito] += 1
            _registra(db, codice, data_gu, descr, "vigente" if doc_id else "vuoto", doc_id)
            db.commit()
            fatti += 1
            if fatti % 200 == 0:
                print(f"    ... {fatti} atti scaricati singolarmente", flush=True)
            if massimo and fatti >= massimo:
                print("  (limite --max raggiunto)")
                return
        print(f"    " + ", ".join(f"{v} {k}" for k, v in conta.items() if v), flush=True)


def conta_novita(rete, dal: str, tentativi: int = 2, timeout: int = 30) -> int:
    """Quanti atti Normattiva segnala come nuovi o aggiornati dalla data indicata (solo l'elenco: non scarica nulla).
    Solleva un errore se Normattiva non risponde: «nessuna novità» e «non raggiungibile» non vanno confusi."""
    inizio, fine, n = datetime.fromisoformat(dal[:10]), datetime.now(), 0
    while inizio < fine:
        tratto = min(inizio + timedelta(days=7), fine)
        d = _post(rete, "/ricerca/aggiornati", {"dataInizioAggiornamento": inizio.strftime("%Y-%m-%dT00:00:00.000Z"),
                                                 "dataFineAggiornamento": tratto.strftime("%Y-%m-%dT23:59:59.000Z")},
                  tentativi=tentativi, timeout=timeout)
        n += sum(1 for a in d.get("listaAtti") or [] if a.get("codiceRedazionale") and a.get("dataGU"))
        inizio = tratto
    return n


def data_ultimo_aggiornamento(db) -> str:
    """Data (AAAA-MM-GG) dell'ultimo aggiornamento incrementale riuscito; in mancanza, 8 giorni fa."""
    try:
        riga = db.execute("SELECT valore FROM normattiva_meta WHERE chiave='ultimo'").fetchone()
    except sqlite3.OperationalError:
        riga = None
    return (riga[0] if riga and riga[0] else (datetime.now() - timedelta(days=8)).isoformat(timespec="seconds"))[:10]


def passo_incrementale(rete, db, base, dal: str):
    """Riscarica gli atti segnalati come aggiornati da Normattiva dalla data indicata."""
    print(f"\n=== Atti aggiornati su Normattiva dal {dal} ===")
    inizio = datetime.fromisoformat(dal)
    fine = datetime.now()
    cart = base / "norme" / "singoli"
    cart.mkdir(parents=True, exist_ok=True)
    conta = {"nuovo": 0, "aggiornato": 0, "presente": 0, "vuoto": 0, "abrogato": 0, "errore": 0}
    while inizio < fine:
        tratto = min(inizio + timedelta(days=7), fine)
        d = _post(rete, "/ricerca/aggiornati", {"dataInizioAggiornamento": inizio.strftime("%Y-%m-%dT00:00:00.000Z"),
                                                 "dataFineAggiornamento": tratto.strftime("%Y-%m-%dT23:59:59.000Z")})
        for a in d.get("listaAtti") or []:
            _forse_commit(db)
            codice, data_gu = a.get("codiceRedazionale"), (a.get("dataGU") or "")[:10]
            if not codice or not data_gu:
                continue
            try:
                xml = _scarica_singolo(rete, data_gu, codice)
            except Exception as e:  # noqa: BLE001
                print(f"  ! {codice}: {e}")
                conta["errore"] += 1
                continue
            descr = TIPI_DESCR.get(a.get("codiceTipoProvvedimento", ""), (a.get("denominazioneAtto") or "Atti").title())
            if not xml:
                conta["vuoto"] += 1
                continue
            if SEGNO_ABROGATO.search(xml[:200000]):
                conta["abrogato"] += 1
                riga = db.execute("SELECT doc_id FROM normattiva_atti WHERE codice=?", (codice,)).fetchone()
                _registra(db, codice, data_gu, descr, "abrogato", riga[0] if riga else None)
                db.commit()
                continue
            f = cart / f"{data_gu}_{codice}.xml"
            f.write_bytes(xml)
            oggi = datetime.now().date().isoformat()
            esito, doc_id = _salva_atto(db, xml, f"Normattiva - {descr}", str(f.relative_to(base)),
                                        f"testo vigente al {oggi} (Normattiva, aggiornamento)", True)
            conta[esito] += 1
            _registra(db, codice, data_gu, descr, "vigente", doc_id)
            db.commit()
        inizio = tratto
    print("  " + ", ".join(f"{v} {k}" for k, v in conta.items() if v))


def cmd_normattiva(args):
    base = cartella_dati(args.dir)
    db = apri_db(base)
    db.executescript(SCHEMA)
    rete = Rete()
    inizio = _ora()
    if args.verifica_novita:
        dal = data_ultimo_aggiornamento(db)
        n = conta_novita(rete, dal)
        print(f"Normattiva: {n} atti nuovi o aggiornati dal {dal}" if n else
              f"Nessuna normativa e/o atto nuovo su Normattiva dal {dal}")
        return
    if args.incrementale:
        dal = (db.execute("SELECT valore FROM normattiva_meta WHERE chiave='ultimo'").fetchone() or [None])[0]
        dal = dal or (datetime.now() - timedelta(days=8)).isoformat(timespec="seconds")
        passo_incrementale(rete, db, base, dal[:10])
    else:
        abrogati = passo_abrogati(rete, db, base, args.rinnova)
        coperti = set()
        if not args.solo_singoli:
            coperti = passo_collezioni(rete, db, base, abrogati, args.rinnova, args.aggiorna, args.max)
        else:
            coperti = {r[0] for r in db.execute("SELECT codice FROM normattiva_atti WHERE tipo LIKE 'collezione:%'")}
        if not args.solo_collezioni:
            passo_singoli(rete, db, base, abrogati, coperti, args.aggiorna, args.max,
                          set(args.tipi.split(",")) if args.tipi else None)
    db.execute("INSERT OR REPLACE INTO normattiva_meta VALUES ('ultimo', ?)", (inizio,))
    db.commit()
    stati = dict(db.execute("SELECT stato, COUNT(*) FROM normattiva_atti GROUP BY stato").fetchall())
    print(f"\nRiepilogo atti Normattiva in banca dati: {stati}")


def registra(sp):
    s = sp.add_parser("normattiva", help="normativa italiana vigente completa da Normattiva (CC BY 4.0)")
    s.add_argument("--incrementale", action="store_true", help="solo gli atti aggiornati dall'ultima esecuzione")
    s.add_argument("--verifica-novita", action="store_true",
                   help="dice solo se ci sono atti nuovi o aggiornati dall'ultima esecuzione (non scarica nulla)")
    s.add_argument("--solo-collezioni", action="store_true", help="solo le collezioni preconfezionate (passi 1-2)")
    s.add_argument("--solo-singoli", action="store_true", help="solo gli atti fuori dalle collezioni (passo 3)")
    s.add_argument("--tipi", help="codici tipo atto per il passo 3, es. PLE,PDM (default: tutti)")
    s.add_argument("--rinnova", action="store_true", help="riscarica gli ZIP delle collezioni")
    s.add_argument("--aggiorna", action="store_true", help="reindicizza anche gli atti già presenti")
    s.add_argument("--max", type=int, default=0, help="limite di atti per collezione e per il passo 3 (prove)")
    s.set_defaults(f=cmd_normattiva)
