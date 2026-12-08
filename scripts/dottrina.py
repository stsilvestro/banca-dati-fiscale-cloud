"""Dottrina: articoli di EC News (Euroconference News, www.ecnews.it), aree fiscale e lavoro.

Scelta dello studio (08/12/2026, "soluzione A"): come per le notizie si archiviano SOLO titolo, autore,
data, area, categoria, argomenti, sintesi pubblicata dal sito e link. Il testo integrale degli articoli
NON si scarica e non si salva (contenuti protetti da copyright © Gruppo Euroconference S.p.A.).
Le guide e i servizi in abbonamento (Euroconference in Pratica) sono esclusi: sono a pagamento.

Fonte: interfaccia pubblica del sito (WordPress REST API), 100 articoli per richiesta, 1 s tra le richieste.
Comando: bdf.py dottrina [--aree fiscale,lavoro] [--completo] [--max N] [--aggiorna]
Senza --completo si ferma alla prima pagina senza articoli nuovi (aggiornamento quotidiano).
"""
from __future__ import annotations

import html
import json
import re
import urllib.parse

from bdf import Rete, apri_db, cartella_dati
from fonti import _inserisci

BASE = "https://www.ecnews.it"
AREE = {"fiscale": "Fiscale", "lavoro": "Lavoro"}
FONTE = "EC News - Euroconference"
CAMPI = ("id,date,link,title,excerpt,categories,tags,"
         "yoast_head_json.description,yoast_head_json.author")


def _testo(s: str) -> str:
    s = html.unescape(re.sub(r"<[^>]+>", " ", s or ""))
    s = s.replace("[…]", "").replace("[...]", "")
    return re.sub(r"\s+", " ", s).strip()


def _json(rete: Rete, url: str):
    return json.loads(rete.get(url).decode("utf-8", "replace"))


def _nomi(rete: Rete, area: str, cosa: str) -> dict[int, str]:
    """Nomi di categorie o argomenti (tag) dell'area: id -> nome."""
    out, pag = {}, 1
    while True:
        d = _json(rete, f"{BASE}/{area}/wp-json/wp/v2/{cosa}?per_page=100&page={pag}&_fields=id,name")
        if not d:
            break
        out.update({x["id"]: _testo(x["name"]) for x in d})
        if len(d) < 100:
            break
        pag += 1
    return out


def scarica_area(db, rete: Rete, area: str, args) -> int:
    tipo = f"dottrina-{area}"
    noti = {u for (u,) in db.execute("SELECT url FROM documenti WHERE fonte=? AND tipo=?", (FONTE, tipo))}
    print(f"  {AREE[area]}: {len(noti)} articoli già in banca dati; leggo categorie e argomenti…", flush=True)
    cat, tag = _nomi(rete, area, "categories"), _nomi(rete, area, "tags")
    nuovi, pag = 0, 1
    while True:
        q = urllib.parse.urlencode({"per_page": 100, "page": pag, "orderby": "date", "order": "desc", "_fields": CAMPI})
        try:
            d = _json(rete, f"{BASE}/{area}/wp-json/wp/v2/posts?{q}")
        except Exception as e:  # noqa: BLE001  (oltre l'ultima pagina WordPress risponde 400)
            if "400" in str(e):
                break
            raise
        if not d:
            break
        nuovi_pag = 0
        for a in d:
            url = a.get("link") or ""
            if not url or (url in noti and not args.aggiorna):
                continue
            titolo = _testo((a.get("title") or {}).get("rendered"))
            y = a.get("yoast_head_json") or {}
            sintesi = _testo(y.get("description")) or _testo((a.get("excerpt") or {}).get("rendered"))
            autore = _testo(y.get("author"))
            data = (a.get("date") or "")[:10]
            cats = [cat.get(c, "") for c in a.get("categories") or []]
            args_ = [tag.get(t, "") for t in a.get("tags") or []]
            cats, args_ = [c.capitalize() for c in cats if c], [t for t in args_ if t]
            oggetto = sintesi[:500]
            testo = "\n".join(x for x in [
                titolo,
                f"Dottrina - EC News (Euroconference), area {AREE[area].lower()}"
                + (f", {', '.join(cats)}" if cats else "") + (f" - di {autore}" if autore else "") + f" - {data}",
                f"Sintesi: {sintesi}" if sintesi else "",
                f"Argomenti: {', '.join(args_)}" if args_ else "",
                f"Testo integrale sul sito: {url}",
                "Nota: è un commento di dottrina, non una fonte ufficiale; per scelta dello studio in banca dati "
                "ci sono solo titolo, sintesi e link."] if x)
            titolo_doc = f"EC News - {titolo}"[:250]
            note = "; ".join(x for x in [f"Autore: {autore}" if autore else "", f"Area: {AREE[area]}",
                                         f"Categoria: {', '.join(cats)}" if cats else ""] if x)
            _inserisci(db, tipo, titolo_doc, oggetto, data or None, url, None, FONTE, [("sintesi", testo)],
                       pagine=1, note=note, sostituisci=args.aggiorna)
            noti.add(url)
            nuovi += 1
            nuovi_pag += 1
            if args.max and nuovi >= args.max:
                db.commit()
                return nuovi
        db.commit()
        if pag % 10 == 0:
            print(f"    ... pagina {pag}: {nuovi} articoli nuovi", flush=True)
        if not nuovi_pag and not args.completo:
            break
        if len(d) < 100:
            break
        pag += 1
    return nuovi


def cmd_dottrina(args):
    base = cartella_dati(args.dir)
    db = apri_db(base)
    rete = Rete()
    print("\n=== Dottrina: EC News (titolo, sintesi e link) ===")
    for area in [a.strip() for a in (args.aree or ",".join(AREE)).split(",") if a.strip()]:
        if area not in AREE:
            print(f"  ! area sconosciuta: {area}")
            continue
        try:
            n = scarica_area(db, rete, area, args)
        except KeyboardInterrupt:
            raise
        except Exception as e:  # noqa: BLE001
            print(f"  ! {AREE[area]}: interrotto per errore: {e}")
            continue
        print(f"  {AREE[area]}: {n} articoli nuovi o aggiornati", flush=True)


def registra(sp):
    s = sp.add_parser("dottrina", help="dottrina EC News (Euroconference): titolo, sintesi e link degli articoli")
    s.add_argument("--aree", help="elenco separato da virgole: " + ",".join(AREE))
    s.add_argument("--completo", action="store_true", help="scorre tutto l'archivio (primo caricamento)")
    s.add_argument("--aggiorna", action="store_true", help="riscrive anche gli articoli già presenti")
    s.add_argument("--max", type=int, default=0, help="limite di articoli per area (prove)")
    s.set_defaults(f=cmd_dottrina)
