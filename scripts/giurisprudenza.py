"""Giurisprudenza da fonti aperte.

Corte costituzionale: pronunce dagli open data ufficiali (dati.cortecostituzionale.it, licenza CC BY-SA 3.0).
Solo le pronunce in materia tributaria, previdenziale e d'impresa (filtro sull'epigrafe e sul dispositivo).
Il sito www.cortecostituzionale.it ha una protezione anti-bot: non viene mai interrogato; si usa solo il link
alla scheda ufficiale della pronuncia.

Comando: bdf.py corte-costituzionale [--periodi 2001_oggi,1981_2000] [--tutte]
"""
from __future__ import annotations

import io
import json
import re
import zipfile

from bdf import Rete, apri_db, cartella_dati

CC_ZIP = "https://dati.cortecostituzionale.it/opendata/distribuzione/pronunce/P_json{}.zip"
CC_URL = "https://www.cortecostituzionale.it/scheda-pronuncia/{anno}/{num}"
LICENZA = "Corte costituzionale, dati.cortecostituzionale.it, licenza CC BY-SA 3.0"

FILTRO_CC = re.compile(
    r"tribut|impost[ae]|\btass[ae]\b|\bimponibil|\birpef\b|\bires\b|\birap\b|\biva\b|valore aggiunto|accis[ae]|"
    r"redditi|fiscal|erario|agenzia delle entrate|riscossione|cartell[ae] di pagamento|accertament|"
    r"condono|definizione agevolata|ravvedimento|sanzioni amministrative tributarie|"
    r"\bimu\b|\bici\b|\btari\b|\btarsu\b|addizional|canone unico|contribut[oi] (previdenzial|unificat)|"
    r"\binps\b|gestione separata|previdenz|\bpension[ei]\b|pensionistic|crisi d.impresa|\bfallimen|concordato preventivo|"
    r"d\.?\s*p\.?\s*r\.?[^;]{0,40}\b(917|633|600|602|131)\b|decreto legislativo[^;]{0,60}\b(546|472|471|74|446|504)\b",
    re.I)


def _pulisci(s) -> str:
    s = str(s or "").replace("&#13;", "\n").replace("\r", "")
    s = re.sub(r"[ \t]+", " ", s)
    return re.sub(r"\n{3,}", "\n\n", s).strip()


def _data(s) -> str:
    m = re.match(r"(\d{2})/(\d{2})/(\d{4})", str(s or ""))
    return f"{m.group(3)}-{m.group(2)}-{m.group(1)}" if m else ""


def _oggetto(epigrafe: str) -> str:
    """'nel giudizio di legittimità costituzionale dell'art. ...' → norme impugnate, in breve."""
    e = re.sub(r"^.*?\b(ne[il] giudizi[oi]? )", r"\1", epigrafe, flags=re.S)
    e = re.split(r",? promoss[oi] |, sollevat", e)[0]
    e = re.sub(r"^ne[il] giudizi[oi]? di legittimit\S* costituzionale:?\s*", "Legittimità costituzionale ", e.strip())
    return re.sub(r"\s+", " ", e).strip()[:600]


def _pronunce(rete: Rete, periodo: str):
    raw = rete.get(CC_ZIP.format(periodo))
    z = zipfile.ZipFile(io.BytesIO(raw))
    for n in sorted(z.namelist()):
        dentro = z.read(n)
        if n.lower().endswith(".zip"):
            z2 = zipfile.ZipFile(io.BytesIO(dentro))
            for n2 in z2.namelist():
                yield from _leggi_json(z2.read(n2))
        elif n.lower().endswith(".json"):
            yield from _leggi_json(dentro)


def _leggi_json(b: bytes):
    for cod in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            t = b.decode(cod)
            break
        except UnicodeDecodeError:
            continue
    d = json.loads(t)
    yield from (d.get("elenco_pronunce") or [] if isinstance(d, dict) else d)


def cmd_corte_costituzionale(args):
    import fonti
    base = cartella_dati(args.dir)
    db = apri_db(base)
    rete = Rete()
    nuove = tenute = viste = 0
    for periodo in [p.strip() for p in args.periodi.split(",") if p.strip()]:
        print(f"Scarico le pronunce {periodo.replace('_', '-')}…", flush=True)
        for p in _pronunce(rete, periodo):
            viste += 1
            anno, num = str(p.get("anno_pronuncia") or ""), str(p.get("numero_pronuncia") or "")
            if not anno or not num:
                continue
            epi, disp, testo = _pulisci(p.get("epigrafe")), _pulisci(p.get("dispositivo")), _pulisci(p.get("testo"))
            if not args.tutte and not FILTRO_CC.search(epi[:4000] + " " + disp[:3000]):
                continue
            tenute += 1
            tipo_p = {"S": "sentenza", "O": "ordinanza"}.get(str(p.get("tipologia_pronuncia") or "").upper(), "pronuncia")
            titolo = f"Corte costituzionale, {tipo_p} n. {num}/{anno}"
            data = _data(p.get("data_deposito")) or _data(p.get("data_decisione"))
            url = CC_URL.format(anno=anno, num=num)
            pezzi = [("epigrafe", epi), ("ritenuto in fatto e considerato in diritto", testo), ("dispositivo", disp)]
            note = f"{p.get('ecli') or ''} · relatore {p.get('relatore_pronuncia') or 'n.d.'} · {LICENZA}"
            prima = db.execute("SELECT 1 FROM documenti WHERE url=?", (url,)).fetchone()
            fonti._inserisci(db, f"corte-cost-{tipo_p}", titolo, _oggetto(epi), data, url, None,
                             "Corte costituzionale", pezzi, note=note, anno=int(anno))
            nuove += 0 if prima else 1
        db.commit()
    print(f"Pronunce esaminate {viste}, in materia fiscale/previdenziale/d'impresa {tenute}, nuove {nuove}.")


def registra(sp):
    s = sp.add_parser("corte-costituzionale",
                      help="pronunce della Corte costituzionale in materia fiscale (open data, CC BY-SA 3.0)")
    s.add_argument("--periodi", default="2001_oggi", help="2001_oggi, 1981_2000, 1956_1980 (separati da virgola)")
    s.add_argument("--tutte", action="store_true", help="tutte le pronunce, senza filtro di materia")
    s.set_defaults(f=cmd_corte_costituzionale)
