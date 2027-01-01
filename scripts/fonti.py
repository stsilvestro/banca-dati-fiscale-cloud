"""Fonti aggiuntive della banca dati fiscale: INPS, Dipartimento delle Finanze (MEF),
delibere comunali dal Portale del federalismo fiscale, SARI (InfoCamere) e ATECO 2025.

I comandi sono registrati da bdf.py (inps, mef, delibere, comune, sari, ateco).
"""
from __future__ import annotations

import csv
import hashlib
import html
import io
import json
import re
import sqlite3
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime

import bdf
from bdf import (Rete, apri_db, cartella_dati, comprimi_bytes, comprimi_disponibile, estrai_data,
                 html_a_testo, indicizza, nome_file, testo_pdf, url_chiave)


def _anni(s: str | None, default: tuple[int, int]) -> tuple[int, int]:
    if not s:
        return default
    p = s.split("-")
    return int(p[0]), int(p[-1])


def _ora() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _testo_json(rete: Rete, url: str, headers: dict | None = None):
    if headers:
        attesa = bdf.PAUSA - (time.time() - rete.ultima)
        if attesa > 0:
            time.sleep(attesa)
        rete.ultima = time.time()
        req = urllib.request.Request(url, headers={"User-Agent": bdf.UA, **headers})
        with rete.opener.open(req, timeout=90) as r:
            return json.loads(r.read())
    return json.loads(rete.get(url))


def _inserisci(db, tipo, titolo, oggetto, data, url, file, fonte, pezzi, pagine=None, note=None, sostituisci=False,
               anno=None):
    """Inserisce (o aggiorna) un documento e ne indicizza il testo. Restituisce l'id."""
    anno = int(data[:4]) if data else anno
    riga = db.execute("SELECT id FROM documenti WHERE url=?", (url,)).fetchone()
    if riga and not sostituisci:
        return riga[0]
    if riga:
        doc_id = riga[0]
        db.execute("UPDATE documenti SET tipo=?,titolo=?,oggetto=?,data=?,anno=?,file=?,fonte=?,scaricato_il=?,"
                   "pagine=?,note=? WHERE id=?",
                   (tipo, titolo, oggetto, data, anno, file, fonte, _ora(), pagine, note, doc_id))
    else:
        doc_id = db.execute(
            "INSERT INTO documenti(tipo,titolo,oggetto,data,anno,url,file,fonte,scaricato_il,pagine,note)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (tipo, titolo, oggetto, data, anno, url, file, fonte, _ora(), pagine, note)).lastrowid
    intest = f"{titolo} - {oggetto}" if oggetto else titolo
    indicizza(db, doc_id, intest[:600], pezzi, nuovo=riga is None)
    return doc_id


# ===================================================================== INPS
INPS = "https://www.inps.it"
INPS_SEARCH = INPS + "/content/scorporati/search/jcr:content"
INPS_PATH = "/content/dam/inps-site/it/scorporati/circolari-e-messaggi"


# Gestioni di interesse dello studio: artigiani e commercianti (IVS), lavoratori autonomi e
# professionisti, Gestione separata. Si applica all'oggetto dell'atto (presente già nell'elenco).
FILTRO_INPS = re.compile(
    r"artigian|commercian|gestion[ei] special[ie]|gestione separata|parasubordinat|"
    r"collaborazion[ei] coordinat|co\.?co\.?co|collaborator[ei] (coordinat|e continuativ)|"
    r"lavorator[ei] (autonom|indipendent)|gestioni autonome|lavoro autonomo|"
    r"professionist|liber[ei] profession|partit[ae] iva|\biscro\b|continuit[aà] reddituale|"
    r"amministratori (di societ|e sindaci)|sindac[io] di societ|dottorand|assegnist|venditori a domicilio|"
    r"coadiuvant|coadiutor|familiar[ei] collaborator|soci (di s|lavorator|accomandatar)|"
    r"minimale (contributivo|di reddito|imponibile)|eccedenza del massimale|reddito d.impresa|redditi d.impresa|"
    r"anno bianco|"
    r"forfett?ari|\bivs\b|quadro rr|\bredditi pf\b|"
    r"cassett[oa] previdenzial[ei] (per )?(artigian|commercian|autonom)|"
    r"indennit[aà] (una tantum )?(per i |a favore dei )?lavorator[ei] autonom|"
    # area CAF: ISEE, RED e solleciti, 730
    r"\bisee\b|\bdsu\b|dichiarazion[ei] sostitutiv[ae] unic|indicatore della situazione economica|"
    r"\bred\b|dichiarazion[ei] reddituali|verifica reddituale|verifiche reddituali|campagna red|"
    r"\b730\b|assistenza fiscale|\bcaf\b|"
    # NASpI e prestazioni per i figli
    r"\bnaspi\b|nuova prestazione di assicurazione sociale|dis-?coll|indennit[aà] di disoccupazione|"
    r"assegno unico|\bauu\b|assegn[oi] (per il |al )?nucleo familiare|\banf\b|assegni familiari|"
    r"assegno temporaneo per i figli",
    re.I)


def _hex(s: str) -> str:
    return s.encode().hex()


def cmd_inps(args):
    """Circolari, messaggi e delibere INPS: elenco dall'API del portale, testo integrale dal content fragment."""
    base = cartella_dati(args.dir)
    db = apri_db(base)
    rete = Rete()
    bdf.PAUSA = 0.5
    a_da, a_a = _anni(args.anni, (2010, 2100))
    filtra = not args.tutte_le_gestioni
    if args.pulisci:
        fuori = [i for i, o in db.execute("SELECT id, oggetto FROM documenti WHERE fonte='INPS'")
                 if not FILTRO_INPS.search(o or "")]
        # una sola passata sull'indice full-text (doc_id non è indicizzato: un DELETE per atto sarebbe lentissimo)
        db.execute("CREATE TEMP TABLE via(id INTEGER PRIMARY KEY)")
        db.executemany("INSERT INTO via VALUES (?)", [(i,) for i in fuori])
        db.execute("DELETE FROM frammenti WHERE rowid IN "
                   "(SELECT f.rowid FROM frammenti f JOIN via v ON v.id = f.doc_id)")
        db.execute("DELETE FROM documenti WHERE id IN (SELECT id FROM via)")
        db.commit()
        resta = db.execute("SELECT COUNT(*) FROM documenti WHERE fonte='INPS'").fetchone()[0]
        print(f"INPS: tolti {len(fuori)} atti fuori dalle gestioni di interesse, ne restano {resta}")
        return
    noti = {u for (u,) in db.execute("SELECT url FROM documenti WHERE fonte='INPS'")}
    nuovi, esclusi, pagina, passo, fine = 0, 0, 0, 100, False
    print(f"=== INPS circolari e messaggi ({a_da}-{a_a})"
          + (": autonomi e Gestione separata, ISEE, RED, 730, NASpI, assegno unico e ANF" if filtra else "") + " ===")
    while not fine:
        u = (f"{INPS_SEARCH}.search.{_hex(INPS_PATH)}.{_hex(str(pagina))}.{_hex(str(passo))}."
             f"{_hex('giorno')}.{_hex('DESC')}.{_hex('circolari-e-messaggi')}.695f.json")
        try:
            risultati = _testo_json(rete, u)["data"]["results"]
        except Exception as e:  # noqa: BLE001
            print(f"  ! elenco non disponibile (pagina {pagina}): {e}")
            break
        if not risultati:
            break
        for r in risultati:
            m = re.search(r"del-(\d{1,2})-(\d{1,2})-(\d{4})", r["path"])
            data = f"{m.group(3)}-{int(m.group(2)):02d}-{int(m.group(1)):02d}" if m else None
            anno = int(data[:4]) if data else None
            if anno and anno < a_da:
                fine = True
                break
            if anno and anno > a_a:
                continue
            url = INPS + "/it/it/inps-comunica/atti/circolari-messaggi-e-normativa/dettaglio." + r["selectors"] + ".html"
            if url in noti and not args.aggiorna:
                continue
            if filtra and r.get("oggetto") and not FILTRO_INPS.search(r["oggetto"]):
                esclusi += 1
                continue
            try:
                f = _testo_json(rete, INPS + r["path"] + "/jcr:content/data/master.json")
            except Exception as e:  # noqa: BLE001
                print(f"  ! testo non disponibile {r['path']}: {e}")
                continue
            tipo_atto = (f.get("tipo") or r.get("tipo") or "Atto").strip()
            numero = str(f.get("numero") or r.get("numero") or "").strip()
            titolo = f"INPS {tipo_atto} n. {numero}" + (f" del {data[8:]}/{data[5:7]}/{data[:4]}" if data else "")
            oggetto = (f.get("oggettoPlainText") or html_a_testo(f.get("oggetto") or "") or r.get("oggetto") or "").strip()
            if filtra and not FILTRO_INPS.search(oggetto):
                esclusi += 1
                continue
            pezzi = []
            somm = html_a_testo(f.get("sommario") or "")
            if somm:
                pezzi.append(("sommario", somm))
            testo = html_a_testo(f.get("testoCompleto") or "")
            if testo:
                pezzi.append(("testo", testo))
            mitt = html_a_testo(f.get("mittenti") or "")
            note = f"Mittente: {mitt}" if mitt else None
            _inserisci(db, "inps-" + tipo_atto.lower().replace(" ", "-"), titolo, oggetto, data, url, None, "INPS",
                       pezzi, note=note, sostituisci=args.aggiorna)
            db.commit()
            noti.add(url)
            nuovi += 1
            print(f"  + {titolo}")
            if args.max and nuovi >= args.max:
                fine = True
                break
        pagina += 1
    print(f"  {nuovi} documenti INPS nuovi o aggiornati" + (f", {esclusi} esclusi dal filtro gestioni" if filtra else ""))


# ===================================================== MEF - Dipartimento delle Finanze
DF = "https://www.finanze.gov.it"
DF_ARCHIVIO = DF + "/it/archivi/circolari-e-risoluzioni/"
DF_PRASSI_LOCALE = DF + "/it/fiscalita/fiscalita-regionale-e-locale/prassi-amministrativa-circolari-risoluzioni-note-faq-e-comunicati/index.html?selectedYear="


def _tipo_mef(titolo: str) -> str:
    t = titolo.lower()
    for k, v in (("circolare", "mef-circolare"), ("risoluzione", "mef-risoluzione"), ("comunicato", "mef-comunicato"),
                 ("faq", "mef-faq"), ("linee guida", "mef-linee-guida"), ("nota", "mef-nota"),
                 ("decreto", "mef-decreto"), ("regolamento", "mef-regolamento")):
        if t.startswith(k) or f" {k} " in f" {t[:40]} ":
            return v
    return "mef-documento"


def _pulisci(s: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s))).strip()


def _salva_pdf_mef(rete, db, base, pdf_url, titolo, oggetto, comprimi, noti, anno_pagina=None):
    if url_chiave(pdf_url) in noti:
        return False
    data = estrai_data(titolo.replace("°", "").replace("1º", "1")) or estrai_data(oggetto.replace("°", "")) \
        or estrai_data(urllib.parse.unquote(pdf_url).replace("-", " "))
    try:
        dati = rete.get(pdf_url)
    except Exception as e:  # noqa: BLE001
        print(f"  ! download fallito {titolo}: {e}")
        return False
    if not dati.startswith(b"%PDF"):
        print(f"  ! non è un PDF, salto: {titolo}")
        return False
    anno = data[:4] if data else str(anno_pagina or "senza-data")
    cart = base / "prassi" / "mef" / anno
    cart.mkdir(parents=True, exist_ok=True)
    f = cart / (nome_file(titolo, 100) + "_" + hashlib.md5(url_chiave(pdf_url).encode()).hexdigest()[:6] + ".pdf")
    salvati = dati
    if comprimi:
        salvati, esito = comprimi_bytes(dati)
        db.execute("INSERT OR REPLACE INTO compressione VALUES (?,?,?,?,?)",
                   (str(f.relative_to(base)), len(dati), len(salvati), esito, _ora()))
    f.write_bytes(salvati)
    pagine = testo_pdf(dati)
    vuoto = sum(len(x.strip()) for x in pagine) < 200
    doc_id = _inserisci(db, _tipo_mef(titolo), titolo, oggetto, data, url_chiave(pdf_url), str(f.relative_to(base)),
                        "MEF - Dipartimento delle Finanze", [(f"pag. {i}", t) for i, t in enumerate(pagine, 1)],
                        pagine=len(pagine), note="PDF senza testo (scansione?)" if vuoto else None, anno=anno_pagina)
    db.commit()
    noti.add(url_chiave(pdf_url))
    print(f"  + [{doc_id}] {titolo}" + ("  (senza testo)" if vuoto else ""))
    return True


def cmd_mef(args):
    """Circolari e risoluzioni del Dipartimento delle Finanze e prassi sulla fiscalità regionale e locale."""
    base = cartella_dati(args.dir)
    db = apri_db(base)
    rete = Rete()
    a_da, a_a = _anni(args.anni, (2010, 2100))
    comprimi = not args.non_comprimere and comprimi_disponibile()
    db.execute("CREATE TABLE IF NOT EXISTS compressione (file TEXT PRIMARY KEY, prima INTEGER, dopo INTEGER, esito TEXT, quando TEXT)")
    noti = {url_chiave(u) for (u,) in db.execute("SELECT url FROM documenti")}
    nuovi = 0
    print(f"=== MEF - circolari e risoluzioni DF ({a_da}-{a_a}) ===")
    pagina = 1
    while True:
        try:
            h = rete.get(DF_ARCHIVIO + f"?page={pagina}").decode("utf-8", "replace")
        except Exception as e:  # noqa: BLE001
            print(f"  ! archivio non raggiungibile (pagina {pagina}): {e}")
            break
        voci = re.findall(r'href="(/it/archivi/circolari-e-risoluzioni/circolari/[^"]+)"[^>]*>(.*?)</a>', h, re.S)
        if not voci:
            break
        vecchie = 0
        for href, t in dict(voci).items():
            titolo = _pulisci(t)
            d = estrai_data(titolo.replace("°", "").replace("1º", "1"))
            if d and int(d[:4]) < a_da:
                vecchie += 1
                continue
            if d and int(d[:4]) > a_a:
                continue
            try:
                det = rete.get(DF + href).decode("utf-8", "replace")
            except Exception as e:  # noqa: BLE001
                print(f"  ! pagina non raggiungibile {href}: {e}")
                continue
            m = re.search(r"<main.*?</main>", det, re.S)
            corpo = m.group(0) if m else det
            pdfs = re.findall(r'href="([^"]+\.pdf)"', corpo, re.I)
            if not pdfs:
                continue
            oggetto = _pulisci(corpo)
            oggetto = re.sub(r"^.*?\d{4}\s+\w{3} \w{3} \d{2} [\d:]+ \w+ \d{4}\s*", "", oggetto)  # toglie data di pubblicazione
            oggetto = oggetto.replace(titolo, "").replace("Vai all'archivio", "").strip(" -")[:600]
            if _salva_pdf_mef(rete, db, base, urllib.parse.urljoin(DF, pdfs[0]), titolo, oggetto, comprimi, noti):
                nuovi += 1
        if vecchie == len(dict(voci)):
            break
        pagina += 1
    print(f"=== MEF - prassi sulla fiscalità regionale e locale ({max(a_da, 2010)}-{min(a_a, datetime.now().year)}) ===")
    for anno in range(min(a_a, datetime.now().year), max(a_da, 2010) - 1, -1):
        try:
            h = rete.get(DF_PRASSI_LOCALE + str(anno)).decode("utf-8", "replace")
        except Exception as e:  # noqa: BLE001
            print(f"  ! anno {anno} non raggiungibile: {e}")
            continue
        m = re.search(r"<main.*?</main>", h, re.S)
        corpo = m.group(0) if m else h
        for href, t in re.findall(r'<a[^>]+href="([^"]+\.pdf)"[^>]*>(.*?)</a>', corpo, re.S | re.I):
            titolo = re.sub(r"\s*-\s*pdf$", "", _pulisci(t), flags=re.I)
            if not titolo or re.match(r"(?i)allegat", titolo):
                continue
            if _salva_pdf_mef(rete, db, base, urllib.parse.urljoin(DF, href), titolo, "",
                              comprimi, noti, anno_pagina=anno):
                nuovi += 1
    print(f"  {nuovi} nuovi documenti MEF")


# ================================================= delibere comunali (federalismo fiscale)
FL = "https://www1.finanze.gov.it/finanze2/dipartimentopolitichefiscali/fiscalitalocale/"
SCHEMA_DELIBERE = """
CREATE TABLE IF NOT EXISTS delibere_locali (
  cc TEXT, comune TEXT, pr TEXT, regione TEXT, anno INTEGER, tributo TEXT, atto TEXT,
  numero TEXT, data_atto TEXT, data_pubblicazione TEXT, aliquote TEXT, note TEXT, file TEXT,
  PRIMARY KEY (cc, anno, tributo, atto, numero, file)
);
CREATE INDEX IF NOT EXISTS delibere_comune ON delibere_locali(comune);
"""


def _csv(rete: Rete, url: str) -> list[dict]:
    b = rete.get(url)
    t = b.decode("utf-8") if b[:3] == b"\xef\xbb\xbf" or _utf8(b) else b.decode("latin-1")
    return list(csv.DictReader(io.StringIO(t.lstrip("﻿")), delimiter=";"))


def _utf8(b: bytes) -> bool:
    try:
        b.decode("utf-8")
        return True
    except UnicodeDecodeError:
        return False


def _d(s: str | None) -> str:
    s = (s or "").strip()
    m = re.match(r"(\d{1,2})/(\d{1,2})/(\d{4})", s)
    return f"{m.group(3)}-{int(m.group(2)):02d}-{int(m.group(1)):02d}" if m else s


def _aliquote_addirpef(r: dict) -> str:
    parti = []
    for i in range(1, 13):
        k = "" if i == 1 else f"_{i}"
        a, f = (r.get("ALIQUOTA" + k) or "").strip(), (r.get("FASCIA" + k) or "").strip()
        if not a and not f:
            continue
        a = a.replace(",", "0,", 1) if a.startswith(",") else a
        parti.append(f"{a}%" + (f" ({f})" if f else ""))
    es = (r.get("IMPORTO_ESENTE") or "").strip()
    s = "; ".join(parti)
    if es and es != "0":
        s += f"; soglia di esenzione € {es}"
    return s


def link_comune_imu(cc: str, comune: str, anno: int) -> str:
    q = urllib.parse.urlencode({"anno": anno, "lista": 1, "r": 2, "pagina": "sceltaregione.htm",
                                "cm": comune.lower(), "pr": "", "cc": cc, "DOWNLOAD": "Procedi"})
    return FL + "nuova_imu/risultato.htm?" + q


def cmd_delibere(args):
    """Elenchi MEF delle delibere comunali (IMU, TARI e altri tributi, addizionale comunale IRPEF) di tutti i comuni."""
    base = cartella_dati(args.dir)
    db = apri_db(base)
    db.executescript(SCHEMA_DELIBERE)
    rete = Rete()
    oggi = datetime.now().year
    a_da, a_a = _anni(args.anni, (2014, oggi + 1))
    tot = 0
    for anno in range(a_da, min(a_a, oggi + 1) + 1):
        fonti = [
            ("IMU", "delibera", FL + f"nuova_imu/dati/download_csv_IMU.php?tipo=D&anno={anno}"),
            ("IMU", "regolamento", FL + f"nuova_imu/dati/download_csv_IMU.php?tipo=R&anno={anno}"),
            (None, "delibera", FL + f"nuova_at/dati/download_csv_nuova_at.php?tipo=D&anno={anno}"),
            (None, "regolamento", FL + f"nuova_at/dati/download_csv_nuova_at.php?tipo=R&anno={anno}"),
            ("Addizionale comunale IRPEF", "delibera", FL + f"nuova_addcomirpef/download/download.php?anno={anno}"),
        ]
        for tributo_fisso, atto, url in fonti:
            try:
                righe = _csv(rete, url)
            except Exception as e:  # noqa: BLE001
                print(f"  ! {anno} {tributo_fisso or 'altri tributi'} {atto}: {e}")
                continue
            if tributo_fisso:
                db.execute("DELETE FROM delibere_locali WHERE anno=? AND tributo=? AND atto=?", (anno, tributo_fisso, atto))
            else:
                db.execute("DELETE FROM delibere_locali WHERE anno=? AND atto=? AND tributo NOT IN "
                           "('IMU','Addizionale comunale IRPEF')", (anno, atto))
            n = 0
            for r in righe:
                cc = (r.get("CODICE_CATASTALE") or "").strip()
                if not cc:
                    continue
                tributo = tributo_fisso or (r.get("DESCRIZIONE_TRIBUTO") or "").strip() or "altro"
                aliquote = _aliquote_addirpef(r) if tributo == "Addizionale comunale IRPEF" else ""
                numero = (r.get("NUMERO") or r.get("NUMERO_DELIBERA") or "").strip()
                if tributo == "Addizionale comunale IRPEF" and not numero and aliquote.startswith("0*"):
                    aliquote = "nessuna delibera trasmessa"
                file = (r.get("FILE_DELIBERA") or r.get("FILE_REGOLAMENTO") or r.get("NOME_DOCO") or "").strip()
                db.execute("INSERT OR REPLACE INTO delibere_locali VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                           (cc, (r.get("COMUNE") or "").strip(), (r.get("PR") or "").strip(),
                            (r.get("REGIONE") or "").strip(), anno, tributo, atto, numero,
                            _d(r.get("DATA_DELIBERA") or r.get("DATA_REGOLAMENTO")), _d(r.get("DATA_PUBBLICAZIONE")),
                            aliquote, (r.get("NOTE") or "").strip(' "'), file))
                n += 1
            db.commit()
            tot += n
            print(f"  {anno} {tributo_fisso or 'TARI e altri tributi'} ({atto}): {n} righe")
    print(f"Righe elenchi: {tot}. Aggiorno le schede per comune...")
    _schede_comuni(db)


def _schede_comuni(db):
    """Un documento per comune che riassume delibere e aliquote, così la ricerca full-text li trova."""
    comuni = db.execute("SELECT cc, MAX(comune), MAX(pr), MAX(regione) FROM delibere_locali GROUP BY cc").fetchall()
    reg_pr = dict(db.execute("SELECT pr, MAX(regione) FROM delibere_locali WHERE regione<>'' GROUP BY pr").fetchall())
    for i, (cc, comune, pr, regione) in enumerate(comuni, 1):
        if i % 200 == 0:
            db.commit()  # transazioni brevi: altri download possono scrivere nel frattempo
        regione = regione or reg_pr.get(pr, "")
        righe = db.execute("SELECT anno, tributo, atto, numero, data_atto, data_pubblicazione, aliquote, note "
                           "FROM delibere_locali WHERE cc=? ORDER BY anno DESC, tributo, atto", (cc,)).fetchall()
        pezzi, per_anno = [], {}
        for anno, tributo, atto, numero, d_atto, d_pub, aliq, note in righe:
            if aliq == "nessuna delibera trasmessa":
                continue
            s = f"- {tributo}, {atto}" + (f" n. {numero}" if numero else "") + (f" del {d_atto}" if d_atto else "") \
                + (f", pubblicata il {d_pub}" if d_pub else "") + (f": aliquote {aliq}" if aliq else "") \
                + (f" ({note})" if note and note != '""' else "")
            per_anno.setdefault(anno, []).append(s)
        for anno in sorted(per_anno, reverse=True):
            pezzi.append((f"anno {anno}", f"Comune di {comune} ({pr}) - atti {anno} trasmessi al MEF:\n" + "\n".join(per_anno[anno])))
        if not pezzi:
            continue
        ultimo = max(per_anno)
        _inserisci(db, "delibere-comunali", f"Delibere tributi locali - Comune di {comune} ({pr})",
                   f"{regione} - codice catastale {cc} - IMU, TARI, addizionale comunale IRPEF e altri tributi",
                   f"{ultimo}-12-31", "mef-delibere:" + cc, None, "MEF - Portale del federalismo fiscale", pezzi,
                   note=link_comune_imu(cc, comune, ultimo), sostituisci=True)
    db.commit()
    print(f"  schede comuni aggiornate: {len(comuni)}")


def cmd_comune(args):
    base = cartella_dati(args.dir)
    db = apri_db(base)
    db.executescript(SCHEMA_DELIBERE)
    q = args.nome.strip()
    sql = ("SELECT cc, comune, pr, anno, tributo, atto, numero, data_atto, data_pubblicazione, aliquote, note "
           "FROM delibere_locali WHERE (comune LIKE ? OR cc = ?)")
    par = [q + "%" if not args.esatto else q, q.upper()]
    if args.anno:
        sql += " AND anno=?"
        par.append(args.anno)
    if args.tributo:
        sql += " AND tributo LIKE ?"
        par.append(f"%{args.tributo}%")
    sql += " ORDER BY comune, anno DESC, tributo, atto"
    righe = db.execute(sql, par).fetchall()
    if not righe:
        print("Nessuna delibera trovata. Scarica gli elenchi con: bdf.py delibere")
        return
    corrente = None
    for cc, comune, pr, anno, tributo, atto, numero, d_atto, d_pub, aliq, note in righe:
        if (cc, anno) != corrente:
            corrente = (cc, anno)
            print(f"\n{comune} ({pr}) [{cc}] - {anno}   {link_comune_imu(cc, comune, anno)}")
        print(f"  {tributo:<34} {atto:<11} n. {numero or '-':<6} del {d_atto or '-':<10} pubbl. {d_pub or '-':<10}"
              + (f"  aliquote: {aliq}" if aliq else "") + (f"  [{note}]" if note else ""))


# ======================================================================= SARI
SARI = "https://supportospecialisticori.infocamere.it/sariWeb/"
SARI_CAMPI = [("forma_giuridica", "Forma giuridica"), ("capitolo", "Capitolo"), ("norma", "Norma"),
              ("obbligato", "Obbligato"), ("legittimato", "Legittimato"), ("termine", "Termine"),
              ("importi", "Importi"), ("allegati", "Atti e documenti da allegare"), ("forma_atti", "Forma dei documenti"),
              ("pratica", "Pratica Registro Imprese da istruire"), ("modulistica", "Modulistica"),
              ("ade", "Agenzia delle Entrate"), ("inps", "INPS"), ("inail", "INAIL"), ("albi", "Albi e ruoli"),
              ("note", "Note"), ("contenuto", "Contenuto")]


def cmd_sari(args):
    """Schede SARI (Supporto specialistico Registro Imprese) di una Camera di Commercio."""
    base = cartella_dati(args.dir)
    db = apri_db(base)
    rete = Rete()
    bdf.PAUSA = 0.5
    cam = args.camera.lower()
    xhr = {"X-Requested-With": "XMLHttpRequest", "Accept": "application/json"}
    rete.get(SARI + cam)
    _testo_json(rete, SARI + f"cameraHasChanged/?camera={cam}&userRole=mypageUD", xhr)
    # L'ordinamento dell'elenco non è stabile tra una pagina e l'altra: ripeto il giro
    # finché non compaiono schede nuove (o ho raggiunto il totale dichiarato).
    elenco, totale = {}, None
    for giro in range(6):
        prima, start = len(elenco), 0
        while totale is None or start < totale:
            d = _testo_json(rete, SARI + f"faq/get/?userRole=mypageUD&facetnode=&start={start}&pageType=search&query=", xhr)["result"]
            totale = d["_numDocs"]
            if not d["_listdocs"]:
                break
            for x in d["_listdocs"]:
                elenco[x["id_scheda"]] = x
            start += len(d["_listdocs"])
        print(f"  elenco giro {giro + 1}: {len(elenco)}/{totale} schede")
        if len(elenco) >= totale or (giro and len(elenco) == prima):
            break
    print(f"=== SARI Camera '{cam}': {len(elenco)} schede ===")
    presenti = {u: dt for u, dt in db.execute("SELECT url, data FROM documenti WHERE tipo='sari-scheda'")}
    nuovi = 0
    for sid, x in elenco.items():
        url = f"{SARI}{cam}?scheda={sid}"
        dt = (x.get("dt_ultima_modifica") or "")[:10] or None
        if url in presenti and (presenti[url] == dt or not args.aggiorna):
            continue
        try:
            det = _testo_json(rete, SARI + f"card/get_dettaglio/{urllib.parse.quote(sid)}?userRole=mypageUD", xhr)
        except Exception as e:  # noqa: BLE001
            print(f"  ! scheda {sid}: {e}")
            continue
        titolo = (det.get("titolo") or x.get("titolo") or sid).strip()
        sezioni = []
        for k, etichetta in SARI_CAMPI:
            v = det.get(k)
            if isinstance(v, str) and v.strip():
                t = html_a_testo(v)
                if t:
                    sezioni.append(f"{etichetta}:\n{t}")
        for k, v in det.items():  # campi non previsti
            if k not in dict(SARI_CAMPI) and k != "titolo" and isinstance(v, str) and len(v) > 20:
                t = html_a_testo(v)
                if t:
                    sezioni.append(f"{k.replace('_', ' ').capitalize()}:\n{t}")
        percorso = []
        nodo = (x.get("_listfacets") or [None])[0]
        while nodo:
            percorso.append(nodo.get("description", ""))
            nodo = (nodo.get("children") or [None])[0]
        oggetto = " › ".join(p for p in percorso if p)
        if not sezioni:
            sezioni = ["Scheda senza testo strutturato: consultarla sul sito SARI."]
        _inserisci(db, "sari-scheda", f"SARI {sid} - {titolo}", oggetto, dt, url, None,
                   f"InfoCamere SARI - CCIAA {cam.upper()}", [("scheda", "\n\n".join(sezioni))], sostituisci=True)
        db.commit()
        nuovi += 1
        print(f"  + {sid} {titolo[:90]}")
    print(f"  {nuovi} schede SARI nuove o aggiornate")


# ====================================================================== ATECO
ATECO = "https://ateco.infocamere.it/api/public/codice-ateco/"


def _fmt_ateco(c: str) -> str:
    c = c.strip()
    if len(c) <= 2:
        return c
    if len(c) == 3:
        return f"{c[:2]}.{c[2]}"
    if len(c) == 4:
        return f"{c[:2]}.{c[2:]}"
    if len(c) == 5:
        return f"{c[:2]}.{c[2:4]}.{c[4]}"
    return f"{c[:2]}.{c[2:4]}.{c[4:]}"


def cmd_ateco(args):
    """Classificazione ATECO 2025 con note di inclusione/esclusione: un documento per divisione."""
    base = cartella_dati(args.dir)
    db = apri_db(base)
    rete = Rete()
    bdf.PAUSA = 0.5
    sezioni = _testo_json(rete, ATECO + "sezioni")
    n = 0
    for s in sezioni:
        sez = s["chiave"]
        albero = _testo_json(rete, ATECO + f"tree?sezione={urllib.parse.quote(sez)}")
        for radice in albero:
            for div in radice.get("figli") or []:
                righe = []

                def visita(nodo, liv=0):
                    cod = _fmt_ateco(nodo.get("codiceAteco") or "")
                    righe.append(("  " * liv) + f"{cod} {nodo.get('declaratoria', '').strip()}")
                    for k, lab in (("inclusione", "Include"), ("esclusione", "Esclude")):
                        v = nodo.get(k)
                        if v:
                            t = html_a_testo(v).replace("\n\n", "\n")
                            righe.append(("  " * liv) + f"   {lab}: {t}")
                    for f in nodo.get("figli") or []:
                        visita(f, liv + 1)

                visita(div)
                cod = div.get("codiceAteco", "")
                titolo = f"ATECO 2025 - Divisione {cod} - {div.get('declaratoria', '').strip()}"
                oggetto = f"Sezione {sez} - {radice.get('declaratoria', '').strip()}"
                _inserisci(db, "ateco", titolo, oggetto, "2025-01-01", f"https://ateco.infocamere.it/#divisione-{cod}", None,
                           "ATECO 2025 (InfoCamere/ISTAT)", [(f"divisione {cod}", "\n".join(righe))], sostituisci=True)
                n += 1
        db.commit()
        print(f"  sezione {sez}: fatta")
    print(f"  {n} divisioni ATECO indicizzate")


# ===================================================================== NOTIZIE
# Quotidiani e portali di informazione fiscale. Per ogni notizia si salvano solo titolo, data, sezione,
# la sintesi pubblicata dalla testata (nel feed RSS o nei metadati della pagina) e il link: il testo
# integrale degli articoli è protetto da diritto d'autore e si legge sul sito della testata.
FIO = "https://www.fiscooggi.it/portale/o/fisco-oggi/rss/"
NEWS_FONTI = [
    # (testata, modo, url, sezione). NT+ Fisco è stato tolto per scelta dello studio (dicembre 2026).
    ("IPSOA Quotidiano", "rss", "https://www.ipsoa.it/RSS-Feeds/Fisco.aspx", "Fisco"),
    ("IPSOA Quotidiano", "rss", "https://www.ipsoa.it/RSS-Feeds/Lavoro.aspx", "Lavoro"),
    ("IPSOA Quotidiano", "rss", "https://www.ipsoa.it/RSS-Feeds/Impresa.aspx", "Impresa"),
    ("IPSOA Quotidiano", "rss", "https://www.ipsoa.it/RSS-Feeds/Bilancio.aspx", "Bilancio"),
    ("IPSOA Quotidiano", "rss", "https://www.ipsoa.it/RSS-Feeds/Finanziamenti.aspx", "Finanziamenti"),
    ("FiscoOggi", "rss", FIO + "attualit", "Attualità"),
    ("FiscoOggi", "rss", FIO + "normativa-e-prassi", "Normativa e prassi"),
    ("FiscoOggi", "rss", FIO + "giurisprudenza", "Giurisprudenza"),
    ("FiscoOggi", "rss", FIO + "analisi-e-commenti", "Analisi e commenti"),
    ("FiscoOggi", "rss", FIO + "notizie-flash", "Notizie flash"),
    ("FiscoOggi", "rss", FIO + "riscossione", "Riscossione"),
    ("FiscoOggi", "rss", FIO + "immobili", "Immobili"),
    ("FiscoOggi", "rss", FIO + "dal-mondo", "Dal mondo"),
    ("FiscoOggi", "rss", FIO + "dossier", "Dossier"),
    ("FiscoOggi", "rss", FIO + "dati-e-statistiche", "Dati e statistiche"),
    ("FiscoOggi", "rss", FIO + "avviso-ai-litiganti", "Avviso ai litiganti"),
    ("FiscoOggi", "rss", FIO + "dalle-regioni", "Dalle regioni"),
    ("Eutekne.info", "rss", "https://www.eutekne.info/rss.ashx", ""),
    ("FiscoeTasse", "rss", "https://www.fiscoetasse.com/feed", ""),
    ("Il Sole 24 Ore - Norme e Tributi", "rss", "https://www.ilsole24ore.com/rss/norme-e-tributi.xml", "Norme e Tributi"),
    ("Commercialista Telematico", "rss", "https://www.commercialistatelematico.com/feed", ""),
    ("Informazione Fiscale", "rss", "https://www.informazionefiscale.it/spip.php?page=backend", ""),
    # Adnkronos è un'agenzia generalista: si tengono solo le notizie di fisco, lavoro, previdenza e impresa (ADN_TEMA).
    ("Adnkronos", "adn", "https://www.adnkronos.com/RSS_Economia.xml", "Economia"),
    ("Adnkronos", "adn", "https://www.adnkronos.com/RSS_Labitalia.xml", "Lavoro"),
    # Gazzetta Ufficiale: sommario dell'ultimo fascicolo della Serie Generale, filtrato sugli atti fiscali,
    # previdenziali e d'impresa (stesso filtro del comando gu). Solo estremi, oggetto e link ELI all'atto.
    ("Gazzetta Ufficiale", "gu", "https://www.gazzettaufficiale.it/rss/SG", "Serie Generale"),
]
NEWS_PRIMA = {"IPSOA Quotidiano": "https://www.ipsoa.it/"}  # pagina da aprire prima (cookie di sessione)
SINTESI_MAX = 500


def _xml_testo(s: str) -> str:
    s = re.sub(r"(?s)<!\[CDATA\[(.*?)\]\]>", r"\1", s or "")
    s = html.unescape(s)
    if "<" in s:
        s = html_a_testo(s)
    s = html.unescape(s)
    return re.sub(r"\s+", " ", s).strip()


def _sintesi(s: str) -> str:
    s = _xml_testo(s)
    if len(s) > SINTESI_MAX:
        s = s[:SINTESI_MAX].rsplit(" ", 1)[0].rstrip(",;:") + "…"
    return s


def _data_news(s: str) -> str | None:
    from email.utils import parsedate_to_datetime
    s = (s or "").strip()
    if not s:
        return None
    try:
        d = parsedate_to_datetime(s)
    except (TypeError, ValueError):
        try:
            d = datetime.fromisoformat(s.replace("Z", "+00:00"))
        except ValueError:
            m = re.search(r"(\d{4})-(\d{2})-(\d{2})", s)
            return f"{m.group(1)}-{m.group(2)}-{m.group(3)}" if m else None
    if d.tzinfo:
        from datetime import timezone, timedelta
        d = d.astimezone(timezone(timedelta(hours=1)))  # ora italiana (approssimata), per non spostare la data
    return d.strftime("%Y-%m-%d")


def _voci_rss(xml: str) -> list[dict]:
    voci = []
    for blocco in re.findall(r"(?is)<(?:item|entry)\b[^>]*>(.*?)</(?:item|entry)>", xml):
        def campo(*nomi):
            for n in nomi:
                m = re.search(rf"(?is)<{n}\b[^>]*>(.*?)</{n}>", blocco)
                if m and m.group(1).strip():
                    return m.group(1)
            return ""
        link = _xml_testo(campo("link", "guid"))
        if not link:
            m = re.search(r'(?is)<link[^>]+href=["\']([^"\']+)', blocco)
            link = m.group(1) if m else ""
        voci.append({"titolo": _xml_testo(campo("title")), "link": link.strip(),
                     "sintesi": _sintesi(campo("description", "summary", "content:encoded")),
                     "data": _data_news(campo("pubDate", "dc:date", "published", "updated")),
                     "categoria": _xml_testo(campo("category"))})
    return voci


def _voci_gu(voci: list[dict]) -> list[dict]:
    """Voci del feed della Gazzetta Ufficiale: tiene solo gli atti pertinenti (filtro di cmd_gu)."""
    tenute = []
    for v in voci:
        tit = re.sub(r"\s+", " ", v["titolo"]).strip()
        m = re.match(r"(.+?) - ((?:DECRETO|PROVVEDIMENTO|COMUNICATO|DELIBERA|CIRCOLARE|ORDINANZA|DETERMINA|"
                     r"REGOLAMENTO|AVVISO|ERRATA|TESTO)\b.*)$", tit)
        emett, testa = (m.group(1), m.group(2)) if m else ("", tit)
        oggetto = re.sub(r"\s*\(\s*\w{8,10}\s*\)\s*\.?$", "", v["sintesi"]).strip()
        if not _gu_tieni({"rubrica": "", "emettitore": emett, "testa": testa, "oggetto": oggetto}):
            continue
        tenute.append({**v, "titolo": testa + (f" - {emett.capitalize()}" if emett else ""), "sintesi": oggetto,
                       "link": v["link"].replace("http://", "https://").replace("/SG", "/sg")})
    return tenute


ADN_TEMA = re.compile(
    r"\b(fisc\w+|tass[ae]|tribut\w+|impost[ae]|irpef|ires|irap|iva|imu|tari|f24|redditi|agenzia delle entrate|"
    r"riscossione|rottamazione|cartelle esattoriali|evasione|detrazion\w+|deduzion\w+|credito d.imposta|bonus|"
    r"manovra|legge di bilancio|milleproroghe|inps|inail|pension\w+|contribut\w+|previdenz\w+|busta paga|"
    r"stipend\w+|ccnl|contratt[oi] collettiv\w+|partit[ae] iva|forfettari\w*|commercialist\w+|bancarotta|"
    r"crisi d.impresa|assegno unico|cassa integrazione|naspi|isee)\b", re.I)


def _voci_adn(voci: list[dict]) -> list[dict]:
    """Voci dei feed Adnkronos: tiene solo quelle sui temi dello studio (titolo o sintesi)."""
    return [v for v in voci if ADN_TEMA.search(v["titolo"] + " " + v["sintesi"])]


def cmd_news(args):
    """Notizie quotidiane da quotidiani e portali fiscali: titolo, data, sintesi e link."""
    base = cartella_dati(args.dir)
    db = apri_db(base)
    rete = Rete()
    bdf.PAUSA = 1.0
    scelte = [t.strip().lower() for t in (args.testate or "").split(",") if t.strip()]
    noti = {u for (u,) in db.execute("SELECT url FROM documenti WHERE tipo='news'")}
    aperte, totale = set(), 0
    print("=== Notizie da quotidiani e portali ===")
    for testata, modo, url, sezione in NEWS_FONTI:
        if scelte and not any(s in testata.lower() for s in scelte):
            continue
        if testata in NEWS_PRIMA and testata not in aperte:
            try:
                rete.get(NEWS_PRIMA[testata])
            except Exception:  # noqa: BLE001
                pass
            aperte.add(testata)
        try:
            voci = _voci_rss(rete.get(url).decode("utf-8", "replace"))
        except Exception as e:  # noqa: BLE001
            print(f"  ! {testata} {sezione}: non disponibile ({e})")
            continue
        if modo == "gu":
            voci = _voci_gu(voci)
        elif modo == "adn":
            voci = _voci_adn(voci)
        nuove = 0
        for v in voci:
            if not v["link"] or not v["titolo"] or v["link"] in noti:
                continue
            sez = sezione or v["categoria"]
            note = f"Notizia di stampa: {testata}" + (f", sezione {sez}" if sez else "") + \
                   ". Solo titolo e sintesi: l'articolo completo è sul sito della testata."
            if modo == "gu":
                note = ("Gazzetta Ufficiale, Serie Generale: estremi e oggetto dell'atto appena pubblicato; "
                        "il testo è sul sito della Gazzetta (link ELI).")
            pezzi = [("sintesi", v["titolo"] + ("\n" + v["sintesi"] if v["sintesi"] else ""))]
            _inserisci(db, "news", v["titolo"], v["sintesi"], v["data"], v["link"], None, testata, pezzi,
                       note=note, anno=datetime.now().year)
            noti.add(v["link"])
            nuove += 1
            if args.max and nuove >= args.max:
                break
        db.commit()
        totale += nuove
        print(f"  {testata}{' · ' + sezione if sezione else ''}: {nuove} nuove su {len(voci)}")
    print(f"  {totale} notizie nuove")


def cmd_notizie(args):
    """Elenca le notizie degli ultimi giorni già scaricate."""
    from datetime import date, timedelta
    db = apri_db(cartella_dati(args.dir))
    da = (date.today() - timedelta(days=max(args.giorni, 1) - 1)).isoformat()
    sql = "SELECT data, fonte, titolo, oggetto, url FROM documenti WHERE tipo='news' AND data>=?"
    par = [da]
    if args.testata:
        sql += " AND lower(fonte) LIKE ?"
        par.append(f"%{args.testata.lower()}%")
    if args.cerca:
        for t in args.cerca.split():
            sql += " AND lower(titolo || ' ' || coalesce(oggetto,'')) LIKE ?"
            par.append(f"%{t.lower()}%")
    righe = db.execute(sql + " ORDER BY data DESC, fonte, titolo", par).fetchall()
    if args.json:
        print(json.dumps([dict(zip(["data", "testata", "titolo", "sintesi", "url"], r)) for r in righe],
                         ensure_ascii=False, indent=1))
        return
    print(f"{len(righe)} notizie dal {da[8:]}/{da[5:7]}/{da[:4]}")
    for d, f, t, o, u in righe:
        print(f"\n[{d}] {f}\n  {t}" + (f"\n  {o}" if o else "") + f"\n  {u}")


# ============================================================ Gazzetta Ufficiale
GU = "https://www.gazzettaufficiale.it"

# Atti normativi (leggi, DL, D.Lgs., DPR, testi coordinati): filtro fiscale di bdf.py sul titolo.
# Altri atti (decreti ministeriali, provvedimenti, comunicati, delibere): devono riguardare un tema
# fiscale, previdenziale o di adempimenti d'impresa e non essere tra gli atti di routine esclusi.
GU_TEMA = re.compile(
    r"impost|\btribut|fiscal|\biva\b|valore aggiunto|accis|irpef|\bires\b|irap|redditi|"
    r"dichiarazion[ei] (dei redditi|iva|annual|precompilat|sostitutiv|dei sostituti|integrativ|di successione)|"
    r"\bf24\b|versament|riscossion|cartell[ae] di pagamento|definizion[ei] agevolat|rottamazion|"
    r"condon|sanatori|credit[oi] d.imposta|agevolazion|detrazion|deduzion|catast|estimi|"
    r"interesse legale|saggio degli interessi|tass[oi] di interesse|interessi (di mora|moratori|legali)|tasso di riferimento|"
    r"sanzion[ei] (amministrative )?tributari|indici sintetici|\bisa\b|concordato preventivo biennale|"
    r"fattur|corrispettiv|scontrin|imposta di registro|imposta di bollo|\bbollo\b|successioni|donazioni|ipotecari|"
    r"contribut[io] (previdenzial|obbligator|integrativ)|contribuzion|aliquot|minimal[ei]|massimal|"
    r"cassa integrazione|ammortizzator|assegno (unico|di inclusione|per il nucleo)|\bisee\b|naspi|"
    r"esonero contributiv|decontribuzion|perequazion|rivalutazion|coefficient|speranza di vita|"
    r"requisiti (pensionistic|di accesso al pensionamento)|trattamento di fine rapporto|\btfr\b|"
    r"cinque per mille|5 per mille|due per mille|2 per mille|otto per mille|8 per mille|"
    r"terzo settore|\bets\b|\brunts\b|antiriciclaggio|titolar[ei] effettiv|registro delle imprese|"
    r"diritto annuale|camere di commercio|crisi d.impresa|composizione negoziata|transazione fiscale|"
    r"adempimento collaborativo|cooperative compliance|superbonus|ecobonus|sismabonus|bonus edilizi|"
    r"transizione (4\.0|5\.0)|zona economica speciale|\bzes\b|zone franche|patent box|"
    r"dogan|deposit[oi] fiscal|prelievo erariale|tasse automobilistiche|\btari\b|\bimu\b|\btasi\b|"
    r"addizional|fabbisogni standard|federalismo fiscale|fondo di solidariet[aà] comunale|"
    r"pagamenti elettronici|split payment|reverse charge|intrastat|cripto|global minimum tax|imposizione minima|"
    r"stabile organizzazion|prezzi di trasferimento|transfer pricing|regimi fiscali privilegiati|"
    r"scambio automatico|\bdac\s?\d|fatca|common reporting|startup innovativ|pmi innovativ|"
    r"dottori commercialisti|esperti contabili|revisori legali|revisione legale|"
    r"cambi.*fini fiscali|tass[io] di cambio|valori? normal|"
    r"agenzia delle entrate|agenzia delle dogane|entrate-riscossione|contribuent|"
    r"economia sommersa|evasione",
    re.I)
GU_ESCLUDI = re.compile(
    r"medicinal|farmac|scioglimento|liquidazione coatta|commissari[oa] (liquidator|straordinari|ad acta)|"
    r"buoni (ordinari )?del tesoro|\bbtp\b|\bbot\b|\bctz\b|certificati di credito del tesoro|"
    r"emissione (e corso legale )?(della |delle |di )?monet|conio|francobollo|carte valori postali|"
    r"cambi di riferimento|prezzi di vendita al pubblico|tabacchi lavorati|lotteri[ae] (nazional|istantane)|"
    r"denominazione di origine|disciplinare di produzione|indicazione geografica|variet[aà] (vegetal|di specie)|"
    r"parrocchia|confraternita|chiesa|ente ecclesiastic|consiglio comunale|consiglio provinciale|"
    r"onorificenz|designazione del laboratorio|immissione in commercio|"
    r"protezione civile|stato di emergenza|calamit|graduatori|bando|concorso|"
    r"dichiarazione (di notevole interesse|dell.esistenza del carattere)|ruol[oi] de(i|l) (dirigenti|personale)|"
    r"riscossione coattiva (mediante|tramite|a mezzo) (il )?ruolo|\bnomina\b|autonoma sistemazione|disagio abitativo|"
    r"usura|dirigenti di (prima|seconda) fascia",
    re.I)
GU_SEMPRE = re.compile(r"agenzia delle entrate|agenzia delle dogane|istituto nazionale della previdenza sociale",
                       re.I)
# Termini che bastano da soli, chiunque sia l'emettitore.
GU_FORTE = re.compile(r"impost|\btribut|fiscal|\biva\b|accis|irpef|\bires\b|irap|\bimu\b|"
                      r"credit[oi] d.imposta|contribut[io] previdenzial|indici sintetici", re.I)
# Per gli altri termini l'atto deve venire da un'amministrazione economica o previdenziale.
GU_EMETT = re.compile(r"economia e delle finanze|lavoro e delle politiche sociali|imprese e del made in italy|"
                      r"sviluppo economico|^presidenza del consiglio dei ministri$|ministero della giustizia|"
                      r"agenzia delle|istituto nazionale|banca d.italia|dottori commercialisti|"
                      r"commissione di vigilanza sui fondi pensione|ragioneria generale", re.I)
GU_ATTO = re.compile(r'<span class="(rubrica|emettitore)">(.*?)</span>|'
                     r'<a href="(/atto/serie_generale/caricaDettaglioAtto/originario\?[^"]+)">\s*'
                     r'<span class="data">(.*?)</span>\s*</a>\s*<a href="[^"]+">(.*?)(?:<span class="riferimento"|</a>)',
                     re.S)


def _spazi(s: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s))).strip()


def _gu_tipo(rubrica: str, testa: str) -> str:
    t = testa.upper()
    if t.startswith("TESTO COORDINATO"):
        return "gu-testo-coordinato"
    if "LEGGI ED ALTRI ATTI NORMATIVI" in rubrica.upper() or re.match(
            r"(LEGGE|DECRETO-LEGGE|DECRETO LEGISLATIVO|DECRETO DEL PRESIDENTE DELLA REPUBBLICA)\b", t):
        return "gu-norma"
    for k, v in (("PROVVEDIMENTO", "gu-provvedimento"), ("COMUNICATO", "gu-comunicato"), ("DELIBERA", "gu-delibera"),
                 ("CIRCOLARE", "gu-circolare"), ("DECRETO", "gu-decreto"), ("ORDINANZA", "gu-ordinanza")):
        if t.startswith(k):
            return v
    return "gu-atto"


def _gu_sommario(b: str) -> list[dict]:
    """Atti di un fascicolo, con rubrica ed emettitore della sezione in cui compaiono."""
    atti, rubrica, emett = [], "", ""
    for m in GU_ATTO.finditer(b):
        if m.group(1) == "rubrica":
            rubrica, emett = _spazi(m.group(2)), ""
        elif m.group(1) == "emettitore":
            emett = _spazi(m.group(2))
        else:
            cod = re.search(r"codiceRedazionale=([^&]+)", m.group(3))
            if not cod:
                continue
            oggetto = re.sub(r"\s*\(\s*\w{8,10}\s*\)\s*$", "", _spazi(m.group(5)))
            atti.append({"rubrica": rubrica, "emettitore": emett, "cod": cod.group(1), "testa": _spazi(m.group(4)),
                         "oggetto": oggetto})
    return atti


def _gu_tieni(a: dict) -> bool:
    if a["oggetto"] and GU_ESCLUDI.search(a["oggetto"]) and not GU_SEMPRE.search(a["emettitore"]):
        return False
    tipo = _gu_tipo(a["rubrica"], a["testa"])
    if tipo in ("gu-norma", "gu-testo-coordinato"):
        if re.search(r"dimissioni|stella al merito|decorazion|monumento nazionale|carriera diplomatica|"
                     r"requisiti minimi di sicurezza|croce rossa", a["oggetto"], re.I):
            return False
        return bool(bdf.FILTRO_FISCALE.search(a["oggetto"])) and not re.search(
            r"ratifica ed esecuzione(?!.*(doppie imposizioni|fiscal|imposte|evasione))", a["oggetto"], re.I)
    if GU_SEMPRE.search(a["emettitore"]):
        return True
    if GU_FORTE.search(a["oggetto"]):
        return True
    return bool(GU_EMETT.search(a["emettitore"]) and GU_TEMA.search(a["oggetto"]))


def _gu_testo(rete: Rete, data: str, cod: str) -> str:
    """Testo integrale dell'atto, dalla funzione 'stampa atto completo' del sito. Per gli atti senza
    articoli (comunicati, estratti, molti decreti brevi) la stampa non è disponibile: si usa il testo
    del riquadro dell'atto (caricaArticoloDefault), che per questi atti è l'intero testo."""
    t = _gu_testo_stampa(rete, data, cod)
    if len(t) >= 200:
        return t
    try:
        d = rete.get(f"{GU}/atto/serie_generale/caricaDettaglioAtto/originario?atto.dataPubblicazioneGazzetta={data}"
                     f"&atto.codiceRedazionale={cod}").decode("utf-8", "replace")
        src = re.search(r'src="(/atto/serie_generale/caricaArticoloDefault/originario\?[^"]+)"', d)
        if not src:
            return t
        h = rete.get(GU + html.unescape(src.group(1)).replace(" ", "%20")).decode("utf-8", "replace")
    except Exception:  # noqa: BLE001
        return t
    i = h.find('class="dettaglio_atto_testo"')
    if i < 0:
        i = h.find('id="dettaglio_atto_testo"')
    if i >= 0:
        h = h[h.find(">", i) + 1:]
    righe = [r.strip() for r in html_a_testo(h).splitlines()]
    out, buf = [], ""
    for r in righe:
        if not r:
            if buf:
                out.append(buf)
            buf = ""
            continue
        buf = f"{buf} {r}" if buf else r
    if buf:
        out.append(buf)
    t2 = "\n".join(re.sub(r"\s{2,}", " ", x) for x in out).strip()
    return t2 if len(t2) > len(t) else t


def _gu_testo_stampa(rete: Rete, data: str, cod: str) -> str:
    m = rete.get(f"{GU}/atto/vediMenuHTML?atto.dataPubblicazioneGazzetta={data}&atto.codiceRedazionale={cod}"
                 f"&tipoSerie=serie_generale&tipoVigenza=originario").decode("utf-8", "replace")
    form = re.search(r'<form id="menuExportForm" action="([^"]+)"(.*?)</form>', m, re.S)
    if not form:
        return ""
    campi = []
    for tag in re.findall(r"<input[^>]*>", form.group(2)):
        n, v = re.search(r'name="([^"]+)"', tag), re.search(r'value="([^"]*)"', tag)
        if n and not ('type="checkbox"' in tag and "checked" not in tag and n.group(1) != "articoliSelected"):
            campi.append((n.group(1), html.unescape(v.group(1) if v else "")))
    attesa = bdf.PAUSA - (time.time() - rete.ultima)
    if attesa > 0:
        time.sleep(attesa)
    rete.ultima = time.time()
    req = urllib.request.Request(GU + form.group(1), data=urllib.parse.urlencode(campi).encode(),
                                 headers={"User-Agent": bdf.UA, "Content-Type": "application/x-www-form-urlencoded"})
    with rete.opener.open(req, timeout=120) as r:
        b = r.read().decode("utf-8", "replace")
    i = b.find('id="testa_atto_preview"')
    b = b[b.find(">", i) + 1:] if i >= 0 else b
    for fine in ('<div class="wrap_footer"', "<script"):
        j = b.find(fine)
        if j > 0:
            b = b[:j]
    righe = html_a_testo(b).splitlines()
    # il testo GU è "a colonna fissa": riunisce le righe dei capoversi (che iniziano con un rientro)
    out, buf = [], ""
    for r in righe:
        if not r.strip():
            if buf:
                out.append(buf)
            buf = ""
            continue
        if buf and (r.startswith(" ") or re.match(r"\s*(Art\.|ART\.|Allegato|\d+\.\s|[a-z]\)\s)", r)):
            out.append(buf)
            buf = ""
        buf = (buf + " " + r.strip()) if buf else r.strip()
    if buf:
        out.append(buf)
    return "\n".join(re.sub(r"\s{2,}", " ", x) for x in out)


def _gu_pezzi(testo: str) -> list[tuple[str, str]]:
    """Divide il testo per articoli e allegati (premessa a parte), come le norme di Normattiva."""
    pezzi, nome, buf = [], "premessa", []
    for r in testo.splitlines():
        m = re.match(r"(Art\.|ART\.|Articolo)\s*(\d+(?:-?[a-z]+)?)\.?\s*$|(Allegato|ALLEGATO|Tabella|TABELLA)\s*([\w.\-]*)\s*$", r.strip())
        if m:
            if buf:
                pezzi.append((nome, "\n".join(buf)))
            nome = f"art. {m.group(2)}" if m.group(1) else f"{m.group(3).capitalize()} {m.group(4)}".strip()
            buf = []
        buf.append(r)
    if buf:
        pezzi.append((nome, "\n".join(buf)))
    return pezzi


def cmd_gu(args):
    """Gazzetta Ufficiale, Serie Generale: atti in materia fiscale, previdenziale e d'impresa con testo integrale."""
    base = cartella_dati(args.dir)
    db = apri_db(base)
    rete = Rete()
    bdf.PAUSA = 0.7
    oggi = datetime.now()
    a_da, a_a = _anni(args.anni, (oggi.year - 4, oggi.year))
    noti = {u for (u,) in db.execute("SELECT url FROM documenti WHERE fonte='Gazzetta Ufficiale'")}
    fatti = {r for (r,) in db.execute("SELECT chiave FROM gu_fascicoli")} if db.execute(
        "SELECT name FROM sqlite_master WHERE name='gu_fascicoli'").fetchone() else set()
    db.execute("CREATE TABLE IF NOT EXISTS gu_fascicoli(chiave TEXT PRIMARY KEY, letto_il TEXT)")
    nuovi = visti = 0
    print(f"=== Gazzetta Ufficiale - Serie Generale ({a_da}-{a_a}) ===")
    for anno in range(a_a, a_da - 1, -1):
        try:
            elenco = rete.get(f"{GU}/ricercaArchivioCompleto/serie_generale/{anno}").decode("utf-8", "replace")
        except Exception as e:  # noqa: BLE001
            print(f"  ! archivio {anno} non disponibile: {e}")
            continue
        fascicoli = sorted(set(re.findall(r"dataPubblicazioneGazzetta=(\d{4}-\d\d-\d\d)&(?:amp;)?numeroGazzetta=(\d+)",
                                          elenco)), reverse=True)
        print(f"  {anno}: {len(fascicoli)} fascicoli")
        for data, num in fascicoli:
            chiave = f"{data}/{num}"
            # i fascicoli già letti si saltano, tranne quelli degli ultimi 10 giorni (supplementi tardivi)
            if chiave in fatti and not args.aggiorna and (oggi - datetime.fromisoformat(data)).days > 10:
                continue
            try:
                b = rete.get(f"{GU}/gazzetta/serie_generale/caricaDettaglio?dataPubblicazioneGazzetta={data}"
                             f"&numeroGazzetta={num}").decode("utf-8", "replace")
            except Exception as e:  # noqa: BLE001
                print(f"  ! fascicolo {chiave}: {e}")
                continue
            completo = True
            for a in _gu_sommario(b):
                visti += 1
                if not _gu_tieni(a):
                    continue
                y, mth, d = data.split("-")
                url = f"{GU}/eli/id/{y}/{mth}/{d}/{a['cod']}/sg"
                if url in noti and not args.aggiorna:
                    continue
                tipo = _gu_tipo(a["rubrica"], a["testa"])
                emett = a["emettitore"].capitalize() if a["emettitore"] else ""
                titolo = a["testa"] + (f" - {emett}" if emett and tipo not in ("gu-norma", "gu-testo-coordinato") else "")
                if args.prova:
                    print(f"  [{tipo}] {titolo} | {a['oggetto'][:110]}")
                    nuovi += 1
                    continue
                try:
                    testo = _gu_testo(rete, data, a["cod"])
                except Exception as e:  # noqa: BLE001
                    print(f"  ! testo {a['cod']}: {e}")
                    completo = False
                    continue
                data_atto = estrai_data(a["testa"]) or data
                note = f"GU Serie Generale n. {num} del {d}/{mth}/{y}" + (f" - {a['rubrica'].capitalize()}" if a["rubrica"] else "")
                pezzi = _gu_pezzi(testo) if testo else [("oggetto", a["oggetto"])]
                _inserisci(db, tipo, titolo, a["oggetto"], data_atto, url, None, "Gazzetta Ufficiale", pezzi,
                           note=note, sostituisci=args.aggiorna)
                db.commit()
                noti.add(url)
                nuovi += 1
                print(f"  + {titolo[:90]}")
                if args.max and nuovi >= args.max:
                    print(f"  {nuovi} atti nuovi (limite --max)")
                    return
            if completo and not args.prova:
                db.execute("INSERT OR REPLACE INTO gu_fascicoli VALUES (?,?)", (chiave, _ora()))
                db.commit()
    print(f"  {visti} atti esaminati, {nuovi} " + ("selezionati (prova, nulla salvato)" if args.prova else "nuovi o aggiornati"))


# ================================================================ decreti ministeriali richiamati
_MESI_N = "gennaio febbraio marzo aprile maggio giugno luglio agosto settembre ottobre novembre dicembre".split()
_MIN_EMETT = {"Finanze": r"finanze", "MEF": r"economia e (delle )?finanze|finanze|tesoro", "Tesoro": r"tesoro|economia",
              "Lavoro": r"lavoro", "MISE/MIMIT": r"sviluppo economico|imprese e del made|attivita' produttive|industria",
              "Industria": r"industria|attivita' produttive", "Lavori pubblici": r"lavori pubblici",
              "Infrastrutture": r"infrastrutture|lavori pubblici", "Salute": r"salute|sanita'", "Università": r"universita'|istruzione",
              "Giustizia": r"giustizia", "Interno": r"interno"}


def _gu_fascicoli_anno(rete: Rete, anno: int, cache: dict) -> list[tuple[str, str]]:
    if anno not in cache:
        b = rete.get(f"{GU}/ricercaArchivioCompleto/serie_generale/{anno}").decode("utf-8", "replace")
        cache[anno] = sorted(set(re.findall(r"dataPubblicazioneGazzetta=(\d{4}-\d\d-\d\d)&(?:amp;)?numeroGazzetta=(\d+)", b)))
    return cache[anno]


def _gu_trova_dm(rete: Rete, data_atto: str, numero: str = "", ministeri: list | None = None, gu: str = "",
                 parole: str = "", giorni: int = 150, cache: dict | None = None) -> tuple[dict, str] | None:
    """Cerca nei sommari della Gazzetta il decreto ministeriale con la data indicata.

    gu = "AAAA-MM-GG n.N" se la pubblicazione è nota; altrimenti scorre i fascicoli usciti nei `giorni` successivi."""
    cache = cache if cache is not None else {}
    a, m, g = data_atto.split("-")
    testa_re = re.compile(rf"^DECRETO(?: MINISTERIALE| INTERMINISTERIALE)? {int(g)}°? {_MESI_N[int(m) - 1]} {a}\b(?:, n\. ?(\d+))?", re.I)
    emett_re = re.compile("|".join(_MIN_EMETT[x] for x in (ministeri or []) if x in _MIN_EMETT), re.I) if ministeri else None
    voc = {w for w in re.findall(r"[a-zàèéìòù]{5,}", (parole or "").lower())}
    if gu:
        mm = re.match(r"(\d{4}-\d\d-\d\d) n\.(\d+)", gu)
        fascicoli = [(mm.group(1), mm.group(2))] if mm else []
    else:
        d0 = datetime.fromisoformat(data_atto)
        fascicoli = [f for y in (d0.year, d0.year + 1) for f in _gu_fascicoli_anno(rete, y, cache.setdefault("anni", {}))
                     if 0 <= (datetime.fromisoformat(f[0]) - d0).days <= giorni]
    migliore, punti_max, comuni_max = None, -1, 0
    for data, num in fascicoli:
        chiave = f"{data}/{num}"
        som = cache.setdefault("somm", {})
        if chiave not in som:
            try:
                som[chiave] = _gu_sommario(rete.get(f"{GU}/gazzetta/serie_generale/caricaDettaglio?dataPubblicazioneGazzetta="
                                                    f"{data}&numeroGazzetta={num}").decode("utf-8", "replace"))
            except Exception:  # noqa: BLE001
                som[chiave] = []
        for at in som[chiave]:
            t = testa_re.match(at["testa"])
            if not t:
                continue
            if numero and t.group(1) != numero:  # con il numero noto, deve coincidere
                continue
            punti = 1 + (3 if numero and t.group(1) == numero else 0)
            if emett_re and emett_re.search(at["emettitore"]):
                punti += 2
            comuni = len(voc & {w for w in re.findall(r"[a-zàèéìòù]{5,}", at["oggetto"].lower())})
            punti += comuni
            if punti > punti_max:
                migliore, punti_max, comuni_max = (dict(at), data, num), punti, comuni
        # ci si ferma prima della fine solo con un riscontro sicuro (numero, oppure ministero e parole dell'oggetto)
        if migliore and (punti_max >= 4 and (comuni_max >= 2 or not voc or numero)):
            break
    if not migliore:
        return None
    at, data, num = migliore
    at["data_gu"], at["num_gu"], at["punti"] = data, num, punti_max
    return at, data


def cmd_gu_dm(args):
    """Recupera dalla Gazzetta Ufficiale i decreti ministeriali indicati (da elenco CSV o singolarmente)."""
    base = cartella_dati(args.dir)
    db = apri_db(base)
    rete = Rete()
    bdf.PAUSA = 0.7
    voci = []
    if args.elenco:
        with open(args.elenco, encoding="utf-8-sig") as f:
            for r in csv.DictReader(f, delimiter=";"):
                if args.priorita and r.get("Priorità") != args.priorita:
                    continue
                if r.get("Già in banca dati", "no") != "no":
                    continue
                mm = re.match(r"D\.M\. (\d{1,2}) (\w+) (\d{4})", r["Decreto"])
                if not mm:
                    continue
                voci.append({"data": f"{mm.group(3)}-{_MESI_N.index(mm.group(2)) + 1:02d}-{int(mm.group(1)):02d}",
                             "numero": r.get("Numero", ""), "min": [x for x in r.get("Ministero", "").split(" / ") if x in _MIN_EMETT],
                             "gu": r.get("Gazzetta Ufficiale", ""), "parole": r.get("Contesto del rinvio", ""),
                             "rif": r.get("Norme che lo richiamano (esempi)", "") or r.get("Prassi che lo richiama (esempi)", "")})
    if args.data:
        voci.append({"data": args.data, "numero": args.numero or "", "min": args.ministero or [], "gu": "", "parole": args.parole or "", "rif": ""})
    if args.max:
        voci = voci[:args.max]
    cache: dict = {}
    trovati = 0
    print(f"=== Decreti ministeriali da recuperare: {len(voci)} ===")
    for v in voci:
        etich = f"D.M. {v['data']}" + (f" n. {v['numero']}" if v["numero"] else "")
        ris = _gu_trova_dm(rete, v["data"], v["numero"], v["min"], v["gu"], v["parole"], cache=cache)
        if not ris and v["gu"]:  # pubblicazione indicata non corretta: cerca nei fascicoli successivi
            ris = _gu_trova_dm(rete, v["data"], v["numero"], v["min"], "", v["parole"], cache=cache)
        if not ris:
            print(f"  ! non trovato in Gazzetta: {etich}")
            continue
        at, data_gu = ris
        y, mth, d = data_gu.split("-")
        url = f"{GU}/eli/id/{y}/{mth}/{d}/{at['cod']}/sg"
        if db.execute("SELECT 1 FROM documenti WHERE url=?", (url,)).fetchone():
            print(f"  = già presente: {at['testa']} ({at['oggetto'][:60]})")
            trovati += 1
            continue
        try:
            testo = _gu_testo(rete, data_gu, at["cod"])
        except Exception as e:  # noqa: BLE001
            print(f"  ! testo non disponibile per {etich}: {e}")
            testo = ""
        emett = at["emettitore"].capitalize() if at["emettitore"] else ""
        titolo = at["testa"] + (f" - {emett}" if emett else "")
        note = (f"GU Serie Generale n. {at['num_gu']} del {d}/{mth}/{y}" + (f" - {at['rubrica'].capitalize()}" if at["rubrica"] else "")
                + " - decreto richiamato dalle norme vigenti" + (f" (es. {v['rif'][:120]})" if v["rif"] else ""))
        pezzi = _gu_pezzi(testo) if testo else [("oggetto", at["oggetto"])]
        _inserisci(db, "gu-decreto", titolo, at["oggetto"], v["data"], url, None, "Gazzetta Ufficiale", pezzi, note=note)
        db.commit()
        trovati += 1
        print(f"  + {titolo[:80]} | {at['oggetto'][:70]}" + ("" if testo else " [solo oggetto]") + f" (affidabilità {at['punti']})")
    print(f"Trovati {trovati} decreti su {len(voci)}")


# ================================================================ vigenza (abrogazioni)
_V_PROVV = re.compile(r"\(\(\s*(?:PROVVEDIMENTO|ATTO|DECRETO|LEGGE)\s+(ABROGAT[OA]|DECADUT[OA]|NON CONVERTIT[OA]|SOPPRESS[OA])"
                      r"\s*(?:DA(?:L|LLA|LL'|GLI|I|LLE)?\s+([^)]*?))?\s*\)\)", re.I)
_V_ART = re.compile(r"\(\(\s*(ARTICOLO|CAPO|TITOLO|SEZIONE|PARTE|ALLEGATO)\s+ABROGAT[OA]\s*"
                    r"(?:DA(?:L|LLA|LL'|GLI|I|LLE)?\s+([^)]*?))?\s*\)\)", re.I)
_V_QUALSIASI = re.compile(r"\(\(\s*[A-Z ,'.]*ABROGAT[OAIE][^)]*\)\)")
_V_ESTREMI = re.compile(r"(LEGGE|DECRETO[- ]LEGGE|DECRETO LEGISLATIVO|DECRETO DEL PRESIDENTE DELLA REPUBBLICA)\s+"
                        r"(\d{1,2})\s+(\w+)\s+(\d{4}),\s*n\.\s*(\d+)", re.I)
_V_TIPI = {"legge": "legge", "decreto-legge": "decreto.legge", "decreto legge": "decreto.legge",
           "decreto legislativo": "decreto.legislativo",
           "decreto del presidente della repubblica": "decreto.del.presidente.della.repubblica"}
_MESI = {m: i for i, m in enumerate(["gennaio", "febbraio", "marzo", "aprile", "maggio", "giugno", "luglio", "agosto",
                                     "settembre", "ottobre", "novembre", "dicembre"], 1)}


def _v_pulisci(s: str | None) -> str:
    return re.sub(r"\s+", " ", s or "").strip(" ,.;")


def _v_articoli(pezzi: list[tuple[str, str]]) -> tuple[int, int, int, list[str]]:
    """(articoli, articoli abrogati per intero, articoli con commi abrogati, norme abroganti)."""
    tot = ab = parz = 0
    da: dict[str, int] = {}
    for etich, t in pezzi:
        if not (re.match(r"\s*(Art\.?|Articolo)\s*\d", etich or "") or re.match(r"\s*(Art\.?|Articolo)\s*\d", t)):
            continue
        corpo = re.sub(r"^\s*(Art\.?|Articolo)\s*[\w\-]+\.?\s*", "", t)
        tot += 1
        m = _V_ART.search(corpo)
        if m and len(re.sub(r"\s+", " ", _V_ART.sub("", corpo)).strip()) < 120:
            ab += 1
            if m.group(2):
                k = _v_pulisci(m.group(2))
                da[k] = da.get(k, 0) + 1
        elif _V_QUALSIASI.search(corpo):
            parz += 1
    return tot, ab, parz, [k for k, _ in sorted(da.items(), key=lambda x: -x[1])]


def _v_urn(titolo: str) -> str | None:
    m = _V_ESTREMI.search(titolo or "")
    if not m or m.group(3).lower() not in _MESI:
        return None
    tipo = _V_TIPI.get(m.group(1).lower().replace("  ", " "))
    if not tipo:
        return None
    return f"urn:nir:stato:{tipo}:{m.group(4)}-{_MESI[m.group(3).lower()]:02d}-{int(m.group(2)):02d};{m.group(5)}"


def _v_conv(testo: str) -> str:
    """Nota di conversione del decreto-legge nell'intestazione Normattiva: "convertito ... dalla L. ... (in G.U. ...)"."""
    m = re.search(r"(?i)convertito,? con(?: modificazioni)?,? dalla\s+L\.\s*[^()\n]{3,45}\(in G\.U\.\s*[\d/]+\)", testo or "")
    return _v_pulisci(m.group(0)) if m else ""


def _v_confluito(titolo: str, stato: str, da: str) -> tuple[str, str]:
    """Un DL abrogato da una legge (di conversione di un altro DL) è confluito in quel decreto, con gli effetti fatti salvi."""
    if stato == "abrogato" and re.match(r"(?i)\s*decreto[- ]legge", titolo or "") and re.match(r"(?i)\s*l(egge|\.)\s", da or ""):
        return "confluito", ("decreto-legge non convertito: abrogato dalla legge di conversione di un altro decreto-legge,"
                             " nel quale è confluito (di regola restano validi atti ed effetti)")
    return stato, ""


class ReteGiu(Exception):
    """Normattiva non risponde (timeout, connessione rifiutata, errore del server). Non è un verdetto sull'atto."""


def _v_online(rete: Rete, pagina_url: str, futuro: str) -> dict | None:
    """Stato di un atto su Normattiva: oggi e alla data futura (abrogazioni già programmate).
    None = la pagina c'è ma non contiene l'atto (o dà 400/404/410); ReteGiu = non si è potuto chiedere."""
    try:
        p = rete.get(pagina_url).decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        if e.code in (400, 404, 410):
            return None
        raise ReteGiu(f"HTTP {e.code}") from e
    except Exception as e:  # noqa: BLE001
        raise ReteGiu(f"{type(e).__name__}: {e}") from e
    m = re.search(r'(/do/atto/caricaAKN\?[^"\'\s<>]+)', p)
    if not m or "<title>" not in p:
        return None
    akn = bdf.NORMATTIVA + html.unescape(m.group(1))
    testo_p = html_a_testo(p)
    r = {"titolo_nrm": html.unescape(re.search(r"<title>([^<]*)", p).group(1)).replace(" - Normattiva", "").strip()}
    mm = re.search(r"ultimo aggiornamento all'atto:\s*(?:<[^>]+>\s*)*(\d\d/\d\d/\d{4})", p)
    r["aggiornato"] = mm.group(1) if mm else ""
    r["conversione"] = _v_conv(testo_p)
    for quando, data in (("oggi", datetime.now().strftime("%Y%m%d")), ("futuro", futuro.replace("-", ""))):
        if quando == "futuro":
            testo_p = ""
            if "/uri-res/N2Ls?" in pagina_url:
                try:
                    testo_p = html_a_testo(rete.get(pagina_url + "!vig=" + futuro).decode("utf-8", "replace"))
                except Exception:  # noqa: BLE001
                    pass
        mp = _V_PROVV.search(testo_p)
        try:
            pezzi = bdf.articoli_akn(rete.get(re.sub(r"dataVigenza=\d*", "dataVigenza=" + data, akn)))
        except Exception:  # noqa: BLE001
            pezzi = []
        tot, ab, parz, da = _v_articoli(pezzi)
        r[quando] = {"provv": (mp.group(1).upper(), _v_pulisci(mp.group(2))) if mp else None,
                     "art": tot, "ab": ab, "parz": parz, "da": da[:4]}
        if quando == "oggi" and (mp or (tot and ab == tot)):
            break
    return r


def _v_stato(o: dict, futuro: str) -> tuple[str, str, str]:
    """(stato, abrogato_da, dettaglio) a partire dal risultato di _v_online o dell'analisi locale."""
    g = o["oggi"]
    if g["provv"]:
        tipo = "decaduto" if "DECADUT" in g["provv"][0] or "CONVERTIT" in g["provv"][0] else "abrogato"
        return tipo, g["provv"][1], f"provvedimento {g['provv'][0].lower()}"
    if g["art"] and g["ab"] == g["art"]:
        return "abrogato", "; ".join(g["da"]), f"tutti gli articoli abrogati ({g['ab']})"
    f = o.get("futuro")
    if f and (f["provv"] or (f["art"] and f["ab"] == f["art"])):
        da = f["provv"][1] if f["provv"] else "; ".join(f["da"])
        return "abrogazione-programmata", da, f"abrogato nel testo vigente al {futuro[8:]}/{futuro[5:7]}/{futuro[:4]}"
    if f and f["art"] and f["ab"] > g["ab"]:
        nuovi = [d for d in f["da"] if d not in g["da"]] or f["da"]
        dett = f"{f['ab'] - g['ab']} articoli saranno abrogati entro il {futuro[8:]}/{futuro[5:7]}/{futuro[:4]}"
        if g["ab"] or g["parz"]:
            dett = f"{g['ab']} articoli abrogati, {g['parz']} con commi abrogati; " + dett
        return "abrogazione-parziale-programmata", "; ".join(nuovi), dett
    if g["ab"] or g["parz"]:
        return "parzialmente-abrogato", "; ".join(g["da"]), \
            f"{g['ab']} articoli abrogati su {g['art']}, {g['parz']} con commi o periodi abrogati"
    return "vigente", "", ""


def _v_dm_locale(db, data_atto: str, numero: str, escludi: set) -> tuple[str, str, str] | None:
    """Per un decreto ministeriale (non su Normattiva): cerca nella banca dati passi che lo dichiarano
    abrogato, sostituito o non più efficace. Restituisce (atto che lo dice, frase, tipo) o None."""
    a, m, g = data_atto.split("-")
    data_txt = f"{int(g)} {_MESI_N[int(m) - 1]} {a}"
    # solo decreti ministeriali: non decreti legislativi, decreti-legge o DPR della stessa data
    cit = re.compile(rf"(decreto\s+(?:del\s+Ministr[oi]|del\s+Ministero|ministeriale|interministeriale|attuativo)|d\.\s?m\.)"
                     rf"(?:(?!decreto)[^.;]){{0,160}}?\b{int(g)}°?\s+{_MESI_N[int(m) - 1]}\s+{a}"
                     + (rf"(?:,?\s*n\.\s*{numero}\b)?" if numero else ""), re.I)
    verbo = re.compile(r"\b(abrogat[oaie]|e' sostituito|è sostituito|sono sostituit|cessa(no)? di avere efficacia|"
                       r"non trova(no)? più applicazione|non si applica(no)? più|superat[oaie])\b", re.I)
    try:
        # i documenti caricati dallo studio non provano un'abrogazione (e il loro titolo non va nei registri pubblici)
        righe = db.execute("SELECT testo, doc_id FROM frammenti WHERE frammenti MATCH ? AND doc_id NOT IN "
                           "(SELECT id FROM documenti WHERE tipo='documento-studio')",
                           (f'"{data_txt}" AND (abrogat* OR sostituit* OR cessa OR superat* OR applicazione)',)).fetchall()
    except sqlite3.Error:
        return None
    for testo, did in righe:
        if did in escludi:
            continue
        for frase in re.split(r"(?<=[.;])\s+(?=[A-Z(«\"])", testo):
            c = cit.search(frase)
            if not c or _V_QUALSIASI.search(frase):
                continue
            # la citazione non deve essere introdotta da "dal/dalla/con il" (sarebbe l'atto che abroga, non quello abrogato)
            if re.search(r"(?i)\b(dal|dalla|dall'|dall’)\s*$", frase[max(0, c.start() - 14):c.start()]):
                continue
            v = None
            for vv in verbo.finditer(frase):
                tra = frase[c.end():vv.start()] if vv.start() >= c.end() else frase[vv.end():c.start()]
                altri = re.search(r"(?i)\b(decreto|d\.\s?m\.|articol|art\.|legge|tuir|circolare)\b", tra) or (
                    vv.start() >= c.end() and re.search(r"(?i)(?:^|[\s,;(])(il|lo|la|gli|le|l['’])\s?[a-zàèéìòù]", tra))  # altro soggetto
                attivo = re.search(r"(?i)\bha(nno)?\s+(già\s+)?$", frase[max(0, vv.start() - 12):vv.start()])
                if vv.start() >= c.end() and len(tra) < 90 and not altri and not attivo:
                    v = vv  # "il decreto ... X è abrogato / è sostituito" (non "che ha abrogato")
                elif vv.end() <= c.start() and len(tra) < 30:
                    v = vv  # "abroga il decreto ... X"
                if v:
                    break
            if v:
                tit = db.execute("SELECT titolo FROM documenti WHERE id=?", (did,)).fetchone()
                # "gli articoli 9 e 10 ... del decreto X sono abrogati", "la lettera c) è abrogata": abrogazione parziale
                # parziale solo se la parte citata regge direttamente il decreto ("l'articolo 16 del decreto ...")
                parziale = bool(re.search(r"(?i)\b(articol[oi]|art\.|comm[ai]|letter[ae]|allegat[oi]|punt[oi]|tabell[ae])\b"
                                          r"[^()]{0,90}?\b(del|della|di cui al|di cui alla|dell['’])\s*$",
                                          frase[max(0, c.start() - 140):c.start()])
                                or re.search(r"(?i)\b(la|le) letter[ae]|il comma|i commi", frase[c.end():v.start()] if v.start() > c.end() else ""))
                return (tit[0] if tit else str(did)), re.sub(r"\s+", " ", frase)[:400], v.group(1).lower() + (" (in parte)" if parziale else "")
    return None


def cmd_vigenza(args):
    """Verifica quali norme della banca dati sono abrogate, decadute o sostituite (marcature di Normattiva)."""
    base = cartella_dati(args.dir)
    db = apri_db(base)
    db.execute("CREATE TABLE IF NOT EXISTS vigenza(doc_id INTEGER PRIMARY KEY, stato TEXT, abrogato_da TEXT,"
               " dettaglio TEXT, conversione TEXT, verificato TEXT, metodo TEXT)")
    oggi = datetime.now().date().isoformat()
    futuro = args.al or f"{datetime.now().year + 1}-12-31"
    rete = Rete()
    bdf.PAUSA = 0.7
    conta: dict[str, int] = {}

    def salva(did, stato, da, dett, conv, metodo):
        db.execute("INSERT OR REPLACE INTO vigenza VALUES (?,?,?,?,?,?,?)", (did, stato, da, dett, conv, oggi, metodo))
        conta[stato] = conta.get(stato, 0) + 1

    # 1) online: norme fondamentali (leggi-base) e atti della Gazzetta Ufficiale
    online = []
    if not args.solo_locale:
        for did, tipo, tit, url, fonte in db.execute(
                "SELECT id, tipo, titolo, url, fonte FROM documenti WHERE (fonte='Normattiva' AND tipo='norma')"
                " OR (fonte='Gazzetta Ufficiale' AND tipo NOT IN ('gu-comunicato'))").fetchall():
            if fonte == "Normattiva":
                online.append((did, tit, url))
                continue
            urn = _v_urn(tit) if tipo == "gu-testo-coordinato" else None
            if urn:
                online.append((did, tit, f"{bdf.NORMATTIVA}/uri-res/N2Ls?{urn}"))
                continue
            m = re.search(r"/eli/id/(\d{4})/(\d\d)/(\d\d)/([^/]+)/", url or "")
            if m:
                online.append((did, tit, f"{bdf.NORMATTIVA}/atto/caricaDettaglioAtto?atto.dataPubblicazioneGazzetta="
                                         f"{m.group(1)}-{m.group(2)}-{m.group(3)}&atto.codiceRedazionale={m.group(4)}"))
        if args.solo_nuovi:
            gia = {d for (d,) in db.execute("SELECT doc_id FROM vigenza")}
            online = [x for x in online if x[0] not in gia]
        if args.max:
            online = online[:args.max]
        esclusi = {d for (d,) in db.execute("SELECT doc_id FROM vigenza WHERE stato IN ('abrogato','confluito','decaduto')")}
        interrotta = False
        print(f"=== Vigenza su Normattiva: {len(online)} atti (oggi e al {futuro}) ===")
        guasti = 0
        for i, (did, tit, url) in enumerate(online, 1):
            try:
                o = _v_online(rete, url, futuro)
            except ReteGiu as e:
                # un errore di rete non è un verdetto: non si scrive nulla per quest'atto (resta com'era).
                # Dopo 3 atti di fila senza risposta si smette: continuare per ore toglie tempo alle altre fonti.
                guasti += 1
                print(f"  ! Normattiva non risponde per «{(tit or '')[:60]}»: {e}", flush=True)
                if guasti >= 3:
                    interrotta = True
                    break
                continue
            guasti = 0
            if not o:
                dm = None
                info = db.execute("SELECT tipo, data FROM documenti WHERE id=?", (did,)).fetchone()
                if info and info[0] == "gu-decreto" and info[1]:
                    num = re.search(r", n\. ?(\d+)", tit or "")
                    dm = _v_dm_locale(db, info[1], num.group(1) if num else "", esclusi | {did})
                if dm:
                    salva(did, "parzialmente-abrogato" if "(in parte)" in dm[2] else "possibile-abrogazione", dm[0], f"«{dm[1]}» (passo che lo dichiara {dm[2]}: verificare)", "", "banca dati")
                    print(f"  [{'parzialmente-abrogato' if '(in parte)' in dm[2] else 'possibile-abrogazione'}] {tit[:70]} <- {dm[0][:70]}")
                else:
                    salva(did, "non-su-normattiva", "", "atto non presente su Normattiva (di regola decreti ministeriali,"
                                                         " provvedimenti e comunicati); nessuna abrogazione trovata nelle norme"
                                                         " e nella prassi in banca dati: vigenza da verificare", "", "online")
                continue
            stato, da, dett = _v_stato(o, futuro)
            stato, nota = _v_confluito(tit, stato, da)
            dett = nota or dett
            if o["aggiornato"]:
                dett = (dett + "; " if dett else "") + f"ultimo aggiornamento su Normattiva {o['aggiornato']}"
            salva(did, stato, da, dett, o["conversione"], "online")
            if stato != "vigente":
                print(f"  [{stato}] {tit[:70]} <- {da[:80]}")
            if i % 25 == 0:
                db.commit()
                print(f"  ... {i}/{len(online)}")
        db.commit()
        if interrotta:
            print("! vigenza interrotta: Normattiva non risponde (3 atti di fila). Gli atti già verificati sono salvati; "
                  "il resto si rifà alla prossima esecuzione.", flush=True)
            sys.exit(2)
    if args.solo_nuovi:
        db.commit()
        print("Risultato: " + ", ".join(f"{k} {v}" for k, v in sorted(conta.items(), key=lambda x: -x[1])))
        return
    fatti = {d for d, _, _ in online}
    if args.solo_locale:  # non sovrascrive i risultati già verificati online
        fatti |= {d for (d,) in db.execute("SELECT doc_id FROM vigenza WHERE metodo='online'")}
    # 2) locale: testo vigente salvato al momento del download (collezioni Normattiva)
    docs = {d: s for d, s in db.execute("SELECT id, scaricato_il FROM documenti WHERE tipo='norma'") if d not in fatti}
    titoli = {d: (t or o or "") for d, t, o in db.execute("SELECT id, titolo, oggetto FROM documenti WHERE tipo='norma'")}
    per_doc: dict[int, list] = {}
    for testo, did, pos in db.execute("SELECT testo, doc_id, posizione FROM frammenti"):
        if did in docs:
            per_doc.setdefault(did, []).append((pos or 0, testo))
    print(f"=== Vigenza dal testo salvato: {len(docs)} norme ===")
    for did, scaricato in docs.items():
        pezzi = [("", t) for _, t in sorted(per_doc.get(did, []), key=lambda x: x[0])]
        mp = None
        for _, t in pezzi:
            mp = _V_PROVV.search(t)
            if mp:
                break
        tot, ab, parz, da = _v_articoli(pezzi)
        o = {"oggi": {"provv": (mp.group(1).upper(), _v_pulisci(mp.group(2))) if mp else None,
                      "art": tot, "ab": ab, "parz": parz, "da": da[:4]}}
        stato, da_s, dett = _v_stato(o, futuro)
        stato, nota = _v_confluito(titoli.get(did, ""), stato, da_s)
        dett = (nota or dett) + ("; " if (nota or dett) else "") + f"testo vigente al {scaricato}"
        salva(did, stato, da_s, dett, "", "locale")
    db.commit()
    print("Risultato: " + ", ".join(f"{k} {v}" for k, v in sorted(conta.items(), key=lambda x: -x[1])))


# ================================================================ registrazione
def registra(sp):
    s = sp.add_parser("gu-dm", help="recupera dalla Gazzetta Ufficiale decreti ministeriali richiamati (singoli o da elenco CSV)")
    s.add_argument("--elenco", help="CSV prodotto dall'analisi dei rinvii (colonne Decreto, Numero, Ministero, Gazzetta Ufficiale...)")
    s.add_argument("--priorita", help="nel CSV, solo questa priorità (es. alta)")
    s.add_argument("--data", help="data del decreto AAAA-MM-GG (ricerca singola)")
    s.add_argument("--numero")
    s.add_argument("--ministero", action="append", help="es. MEF, Finanze, Lavoro, MISE/MIMIT")
    s.add_argument("--parole", help="parole dell'oggetto per scegliere tra decreti della stessa data")
    s.add_argument("--max", type=int)
    s.set_defaults(f=cmd_gu_dm)

    s = sp.add_parser("vigenza",help="verifica abrogazioni e sostituzioni delle norme in banca dati (Normattiva)")
    s.add_argument("--al", help="data futura per le abrogazioni programmate (AAAA-MM-GG, default 31/12 dell'anno prossimo)")
    s.add_argument("--solo-locale", action="store_true", help="usa solo i testi già salvati, senza collegarsi")
    s.add_argument("--solo-nuovi", action="store_true", help="controlla solo gli atti non ancora verificati")
    s.add_argument("--max", type=int, help="limita i controlli online (prova)")
    s.set_defaults(f=cmd_vigenza)

    s = sp.add_parser("gu", help="Gazzetta Ufficiale, Serie Generale: atti fiscali, previdenziali e d'impresa (testo integrale)")
    s.add_argument("--anni", help="es. 2020-2026 (default: ultimi 5 anni)")
    s.add_argument("--max", type=int)
    s.add_argument("--aggiorna", action="store_true", help="rilegge tutti i fascicoli e riscarica gli atti")
    s.add_argument("--prova", action="store_true", help="mostra solo gli atti che verrebbero scaricati")
    s.set_defaults(f=cmd_gu)

    s = sp.add_parser("news", help="notizie quotidiane da quotidiani e portali fiscali (titolo, sintesi, link)")
    s.add_argument("--testate", help="solo alcune testate, separate da virgola (es. eutekne,fiscooggi)")
    s.add_argument("--max", type=int, help="al massimo N notizie nuove per feed (prova)")
    s.set_defaults(f=cmd_news)

    s = sp.add_parser("notizie", help="elenca le notizie già scaricate degli ultimi giorni")
    s.add_argument("--giorni", type=int, default=1, help="quanti giorni (default 1 = oggi)")
    s.add_argument("--testata")
    s.add_argument("--cerca", help="parole nel titolo o nella sintesi")
    s.add_argument("--json", action="store_true")
    s.set_defaults(f=cmd_notizie)

    s = sp.add_parser("inps", help="circolari, messaggi e delibere INPS (testo integrale)")
    s.add_argument("--anni", help="es. 2010-2026 (default dal 2010)")
    s.add_argument("--max", type=int)
    s.add_argument("--aggiorna", action="store_true", help="riscarica anche quelli già presenti")
    s.add_argument("--tutte-le-gestioni", action="store_true",
                   help="non filtrare: scarica tutti gli atti, non solo artigiani/commercianti, autonomi e "
                        "professionisti, Gestione separata")
    s.add_argument("--pulisci", action="store_true",
                   help="toglie dalla banca dati gli atti INPS già scaricati che non rientrano nel filtro, poi esce")
    s.set_defaults(f=cmd_inps)

    s = sp.add_parser("mef", help="circolari e risoluzioni del Dipartimento delle Finanze e prassi sui tributi locali")
    s.add_argument("--anni", help="es. 2010-2026 (default dal 2010)")
    s.add_argument("--non-comprimere", action="store_true")
    s.set_defaults(f=cmd_mef)

    s = sp.add_parser("delibere", help="elenchi MEF delle delibere comunali (IMU, TARI, addizionale IRPEF...)")
    s.add_argument("--anni", help="es. 2014-2027 (default dal 2014 all'anno prossimo)")
    s.set_defaults(f=cmd_delibere)

    s = sp.add_parser("comune", help="delibere e aliquote di un comune (dagli elenchi già scaricati)")
    s.add_argument("nome", help="nome del comune (anche parziale) o codice catastale")
    s.add_argument("--anno", type=int)
    s.add_argument("--tributo", help="es. IMU, TARI, Addizionale")
    s.add_argument("--esatto", action="store_true", help="nome esatto, non solo iniziale")
    s.set_defaults(f=cmd_comune)

    s = sp.add_parser("sari", help="schede SARI del Registro Imprese (InfoCamere)")
    s.add_argument("--camera", default="na", help="sigla della Camera di Commercio nel sito SARI (default: na = Napoli)")
    s.add_argument("--aggiorna", action="store_true", help="riscarica le schede modificate")
    s.set_defaults(f=cmd_sari)

    s = sp.add_parser("ateco", help="classificazione ATECO 2025 con note esplicative")
    s.set_defaults(f=cmd_ateco)
