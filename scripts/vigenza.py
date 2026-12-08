"""Date di vigenza degli articoli delle norme principali (API Open Data di Normattiva, licenza CC BY 4.0).

Per ogni articolo delle norme salvate in norme/*.xml chiede a Normattiva da quando è in vigore
il testo attuale (articoloDataInizioVigenza). Serve a capire se un documento di prassi è anteriore
all'ultima modifica dell'articolo che commenta.

Uscita: <cartella dati>/vigenza_articoli.json
  {"aggiornato": "AAAA-MM-GG", "atti": {urn: {"nome": ..., "art": {"11": ["2026-01-01", commi], ...}}}}

Comando: bdf.py vigenza-articoli [--atto TESTO] [--tutti] [--max N]
Incrementale: rifà solo gli atti il cui XML è cambiato o con una versione già scaduta.
"""
from __future__ import annotations

import hashlib
import json
import re
import time
import urllib.request
from datetime import date
from pathlib import Path

from bdf import OPENDATA_API, cartella_dati

RE_ART = re.compile(r'<article eId="art_([1-9]\d*(?:-[a-z]+)?)"(.*?)</article>', re.S)


def _articoli(xml: str):
    for m in RE_ART.finditer(xml):
        commi = len(re.findall(r'<paragraph eId=', m.group(2)))
        yield m.group(1), commi


def _urn(xml: str) -> str | None:
    m = re.search(r'name="urn:nir" value="([^"]+)"', xml)
    return m.group(1) if m else None


def _data(s):
    s = str(s or "")
    return f"{s[:4]}-{s[4:6]}-{s[6:8]}" if re.fullmatch(r"\d{8}", s) else None


def _chiedi(urn_art: str):
    corpo = json.dumps({"urn": urn_art}).encode()
    for n in range(5):
        try:
            req = urllib.request.Request(OPENDATA_API + "/atto/dettaglio-atto-urn", data=corpo,
                                         headers={"Content-Type": "application/json", "Accept": "application/json"})
            with urllib.request.urlopen(req, timeout=60) as r:
                d = json.loads(r.read()).get("data") or {}
            a = d.get("atto") or {}
            ini = _data(a.get("articoloDataInizioVigenza"))
            return (ini, _data(a.get("articoloDataFineVigenza"))) if ini else None
        except urllib.error.HTTPError as e:  # articolo non trovato o non gestito: si salta
            if e.code in (400, 404, 422):
                return None
            time.sleep(10 * 2 ** n)
        except Exception:  # noqa: BLE001
            time.sleep(10 * 2 ** n)
    return None


def cmd_vigenza(args):
    base = cartella_dati(args.dir)
    out = base / "vigenza_articoli.json"
    prec = json.loads(out.read_text(encoding="utf-8")) if out.exists() else {"atti": {}}
    atti = prec.get("atti", {})
    file = sorted((base / "norme").glob("*.xml"))
    if args.atto:
        file = [f for f in file if args.atto.lower() in f.stem.lower()]
    fatte = 0
    oggi = date.today().isoformat()
    for f in file:
        xml = f.read_text(encoding="utf-8", errors="replace")
        urn = _urn(xml)
        if not urn:
            continue
        nome = f.stem.replace("_", " ")
        arts = list(_articoli(xml))
        if not arts:
            continue
        impronta = hashlib.sha1(xml.encode("utf-8")).hexdigest()
        vecchia = atti.get(urn)
        # incrementale: si rifà l'atto solo se il testo è cambiato o se una versione salvata è già scaduta
        if (not args.tutti and vecchia and vecchia.get("xml") == impronta
                and not any(v[1] and v[1] < oggi for v in vecchia.get("art", {}).values())):
            continue
        print(f"{nome}: {len(arts)} articoli", flush=True)
        voce = {"nome": nome, "xml": impronta, "art": {}}
        for num, commi in arts:
            d = _chiedi(f"{urn}~art{num.replace('-', '')}!vig={oggi}")
            if d:
                voce["art"][num] = [d[0], d[1], commi]
            fatte += 1
            time.sleep(0.5)
            if args.max and fatte >= args.max:
                break
        if voce["art"]:
            atti[urn] = voce
        prec = {"aggiornato": date.today().isoformat(), "fonte": "Normattiva Open Data (CC BY 4.0)", "atti": atti}
        out.write_text(json.dumps(prec, ensure_ascii=False), encoding="utf-8")
        if args.max and fatte >= args.max:
            break
    print(f"Fatto: {sum(len(v['art']) for v in atti.values())} articoli di {len(atti)} atti in {out}")


def registra(sp):
    s = sp.add_parser("vigenza-articoli", help="date di inizio vigenza del testo attuale di ogni articolo delle norme principali")
    s.add_argument("--atto", help="solo i file di norme/ il cui nome contiene questo testo")
    s.add_argument("--tutti", action="store_true", help="richiede di nuovo tutti gli atti, anche quelli non cambiati")
    s.add_argument("--max", type=int, default=0, help="numero massimo di articoli (prova)")
    s.set_defaults(f=cmd_vigenza)
