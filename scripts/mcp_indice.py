"""Indice a piccoli pezzi per il connettore MCP del sito (sito/functions/mcp.js).

Uso: python scripts/mcp_indice.py <cartella archivio esportata> <cartella di uscita>
     es. python scripts/mcp_indice.py pubblica/archivio pubblica/mcp-dati

Il piano gratuito di Cloudflare concede circa 10 ms di calcolo per richiesta: il connettore non può
leggere tutto l'archivio a ogni ricerca. Qui si prepara un indice diviso in file piccoli:
  i/NNNN.json  parola -> elenco "id,peso,categoria,anno,tipo" (indice invertito, 4096 pezzi)
  m/NNN.json   id -> estremi dell'atto (256 pezzi)
  t/NNNN.json  id -> testo dell'atto, a sezioni (4096 pezzi); i testi lunghi: id -> numero di parti, in t/x/
  info.json    categorie, tipi, data di aggiornamento, conteggi
  ct/          codici tributo F24 per lo strumento cerca_codice_tributo (da archivio/codici_tributo.json.gz.txt):
               ct/info.json tabelle ufficiali lette; ct/c/NN.json codice -> voce (64 pezzi); ct/i/NNNN.json parola -> codici (512 pezzi);
               ct/n/NN.json codice -> [denominazione breve, modelli] per l'elenco dei risultati (64 pezzi)
  bandi.json   bandi aperti o futuri per lo strumento elenco_bandi (senza descrizione); bandi.rpc.txt lo stesso testo
               già pronto per la risposta del connettore
Le parole sono normalizzate (minuscole, senza accenti) e troncate a 7 caratteri, così
"detrazione" e "detrazioni" coincidono. Il connettore usa le stesse regole (vedi mcp.js).
"""
import base64, gzip, json, re, shutil, sys, unicodedata
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

NI, NM, NT = 4096, 256, 4096
GRANDE = 120_000  # oltre questa misura un testo va in file suoi, a parti (t/x/<id>-<n>.json)
TRONCA = 7
TESTA = 2500  # caratteri di testo indicizzati per atto, oltre a titolo, sintesi ed estremi
VUOTE = set("""a ad al alla alle allo agli ai anche che chi ci con da dal dalla dalle dallo dagli dai
de dei del della delle dello degli di e ed fra gli i il in la le lo ma ne nei nel nella nelle nello negli
non o per piu poi quale quali quando se si sia sono su sul sulla sulle sullo sugli sui tra un una uno
art artt comma commi n nr lett""".split())


def fnv(s: str) -> int:
    h = 0x811C9DC5
    for b in s.encode("utf-8"):
        h ^= b
        h = (h * 0x01000193) & 0xFFFFFFFF
    return h


def norm(s: str) -> str:
    s = unicodedata.normalize("NFD", str(s or "").lower())
    return "".join(c for c in s if unicodedata.category(c) != "Mn")


def parole(s: str):
    for w in re.findall(r"[a-z0-9]+", norm(s)):
        if w in VUOTE or (len(w) < 2 and not w.isdigit()):
            continue
        yield w if w.isdigit() else w[:TRONCA]


def carica(p: Path):
    if p.exists():
        return json.loads(p.read_text(encoding="utf-8"))
    g = p.with_name(p.name + ".gz.txt")
    return json.loads(gzip.decompress(base64.b64decode(g.read_text())))


def scrivi(p: Path, d):
    p.write_text(json.dumps(d, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


NCT, NCI, NCN, MAX_RIS, BREVE = 64, 512, 64, 10, 180
# modello F24 di ogni tabella ufficiale, se il file non lo dice (come nella pagina del sito)
MODELLI = {"erel": "F24", "elide": "F24 ELIDE", "36bis": "F24", "locali": "F24", "inps": "F24 sezione INPS",
           "accise": "F24 Accise", "ep": "F24 EP", "casse": "F24 sezione Altri enti"}


def codici_connettore(arch: Path, out: Path):
    """Scrive out/ct/ dai codici tributo del sito (lo stesso file, così sito e chat dicono la stessa cosa).
    Voce: {"n": denominazione, "u": [[tabella, tipo, modalità, descrizione(, nota)]],
           "r": [[id, numero, data, titolo, link, denominazione nella risoluzione]] (al massimo MAX_RIS, dalla più recente),
           "rt": risoluzioni in tutto}. Restituisce il numero di codici, oppure None se il file manca."""
    f = arch / "codici_tributo.json.gz.txt"
    if not f.exists():
        return None
    d = json.loads(gzip.decompress(base64.b64decode(f.read_text(encoding="utf-8"))))
    ct = out / "ct"
    for s in ("c", "i", "n"):
        (ct / s).mkdir(parents=True, exist_ok=True)
    atti = d.get("atti") or {}
    tabelle = d.get("tabelle") or {}
    modello = {tid: t.get("modello") or MODELLI.get(tid, "") for tid, t in tabelle.items()}
    brevi = [dict() for _ in range(NCN)]
    voci = [dict() for _ in range(NCT)]
    indice = [defaultdict(list) for _ in range(NCI)]
    for c in d.get("codici", []):
        cod, nome, ris, uff = c[0], c[1] or "", c[2] or [], c[3] or []
        r = []
        for aid, den in ris[:MAX_RIS]:
            num, data, url, titolo = (list(atti.get(aid) or []) + ["", "", "", ""])[:4]
            r.append([aid, num, data, titolo, url, den])
        voci[fnv(cod) % NCT][cod] = {"n": nome, "u": uff, "r": r, "rt": len(ris)}
        mod = list(dict.fromkeys(modello.get(u[0]) or MODELLI.get(u[0], "") for u in uff))
        brevi[fnv(cod) % NCN][cod] = [nome if len(nome) <= BREVE else nome[:BREVE - 1] + "…", [m for m in mod if m]]
        pesi = {}
        for w in parole(nome):
            pesi[w] = 3
        altri = [u[3] for u in uff if len(u) > 3] + [den for _, den in ris] + [u[1] for u in uff if len(u) > 1]
        for t in altri:
            for w in parole(t):
                pesi.setdefault(w, 1)
        for w, p in pesi.items():
            indice[fnv(w) % NCI][w].append(f"{cod},{p}")
    for i, b in enumerate(voci):
        scrivi(ct / "c" / f"{i:02d}.json", b)
    df = {w: len(v) for b in indice for w, v in b.items()}
    troppo = len(d.get("codici", [])) * 0.25  # parole presenti in moltissimi codici: non aiutano a cercare (come per gli atti)
    for i, b in enumerate(indice):
        scrivi(ct / "i" / f"{i:04d}.json", {w: v for w, v in b.items() if df[w] <= troppo or w.isdigit()})
    for i, b in enumerate(brevi):
        scrivi(ct / "n" / f"{i:02d}.json", b)
    tab = {tid: {k: t[k] for k in ("nome", "data", "letta", "pagina", "n") if t.get(k)} | {"modello": modello[tid]}
           for tid, t in tabelle.items()}
    n = len(d.get("codici", []))
    lettere = sorted(c[0] for c in d.get("codici", []) if not re.search(r"\d", c[0]))
    scrivi(ct / "info.json", {"agg": d.get("agg", ""), "codici": n, "risoluzioni": d.get("n", 0), "tabelle": tab, "lettere": lettere,
                              "attese": list(MODELLI), "pezzi": [NCT, NCI, NCN]})
    return n


CAMPI_BANDO = ("id", "t", "e", "r", "c", "loc", "da", "dc", "f", "dim", "sog", "at", "amin", "amax", "l", "lp")


def bandi_connettore(arch: Path, out: Path, oggi: str):
    """Scrive out/bandi.json per lo strumento elenco_bandi: solo i bandi non chiusi (dc vuota o >= oggi),
    con i soli campi di CAMPI_BANDO (niente descrizione). "n" sta in testa al file: il connettore lo legge
    dai primi caratteri senza aprire tutto. Restituisce il numero di bandi, oppure None se il file manca."""
    f = arch / "bandi.json.gz.txt"
    if not f.exists():
        return None
    d = json.loads(gzip.decompress(base64.b64decode(f.read_text(encoding="utf-8"))))
    bandi = [{k: b[k] for k in CAMPI_BANDO if k in b} for b in d.get("bandi", [])
             if b.get("id") and (not b.get("dc") or b["dc"] >= oggi)]
    testo = json.dumps({"n": len(bandi), "oggi": oggi, "aggiornato": d.get("aggiornato", ""),
                        "fonte": d.get("fonte", ""), "bandi": bandi}, ensure_ascii=False, separators=(",", ":"))
    (out / "bandi.json").write_text(testo, encoding="utf-8")
    # lo stesso testo già scritto come stringa JSON (senza virgolette esterne): il connettore lo mette nella
    # risposta così com'è, perché preparare 1 MB di testo per la risposta supera i 10 ms di calcolo
    (out / "bandi.rpc.txt").write_text(json.dumps(testo, ensure_ascii=False)[1:-1], encoding="utf-8")
    return len(bandi)


def main():
    arch, out = Path(sys.argv[1]), Path(sys.argv[2])
    if out.exists():
        shutil.rmtree(out)
    for s in ("i", "m", "t", "t/x"):
        (out / s).mkdir(parents=True)
    atti = carica(arch / "atti.json")
    base = json.loads((arch / "base.json").read_text(encoding="utf-8")) if (arch / "base.json").exists() else {}
    cats = sorted({a.get("cat", "") for a in atti})
    tipi = sorted({a.get("tipo", "") for a in atti})
    ci, ti = {c: i for i, c in enumerate(cats)}, {t: i for i, t in enumerate(tipi)}

    # testi per blocco k (come nella pagina)
    per_k = defaultdict(list)
    for a in atti:
        per_k[a.get("k")].append(a["id"])
    teste, testi = {}, [dict() for _ in range(NT)]
    for k in sorted(x for x in per_k if isinstance(x, int)):
        try:
            blocco = carica(arch / "testi" / f"{k:03d}.json")
        except FileNotFoundError:
            continue
        for did, sez in blocco.items():
            if len(json.dumps(sez, ensure_ascii=False)) > GRANDE:
                parti, cur, n = [], [], 0
                pezzi = []
                for x in sez:  # una sezione molto lunga si spezza in più pezzi con la stessa posizione
                    t = str(x[1])
                    for c in range(0, max(len(t), 1), GRANDE // 2):
                        pezzi.append([x[0], t[c:c + GRANDE // 2]])
                for x in pezzi:
                    cur.append(x); n += len(x[1])
                    if n > GRANDE // 2:
                        parti.append(cur); cur, n = [], 0
                if cur:
                    parti.append(cur)
                for j, pt in enumerate(parti):
                    scrivi(out / "t" / "x" / f"{did}-{j}.json", pt)
                testi[fnv(did) % NT][did] = len(parti)
            else:
                testi[fnv(did) % NT][did] = sez
            teste[did] = " ".join(str(x[1]) for x in sez)[:TESTA]

    indice = [defaultdict(list) for _ in range(NI)]
    meta = [dict() for _ in range(NM)]
    df = defaultdict(int)
    for a in atti:
        did = a["id"]
        anno = (re.search(r"(19|20)\d\d", a.get("data", "")) or re.search(r"(19|20)\d\d", a.get("num", "") + " " + a.get("titolo", "")))
        anno = int(anno.group(0)) if anno else 0
        pesi = defaultdict(int)
        for campo, p in ((a.get("titolo"), 4), (a.get("rif"), 3), (a.get("num"), 12), (str(anno or ""), 4), (a.get("tipo"), 4), (a.get("sintesi"), 2), (teste.get(did, ""), 1)):
            for w in parole(campo or ""):
                if p == 1 and w.isdigit():
                    continue  # i numeri si indicizzano solo da titolo ed estremi, non dal testo
                pesi[w] = min(pesi[w] + p, 20)
        for w, p in pesi.items():
            df[w] += 1
            indice[fnv(w) % NI][w].append(f"{did},{p},{ci[a.get('cat', '')]},{anno},{ti[a.get('tipo', '')]}")
        meta[fnv(did) % NM][did] = {k: a.get(k) for k in ("cat", "tipo", "num", "data", "titolo", "sintesi", "rif", "url", "fonte", "vig") if a.get(k)} | {"testo": did in teste}

    troppo = len(atti) * 0.25  # parole presenti in quasi tutti gli atti: non aiutano a cercare
    for i, b in enumerate(indice):
        scrivi(out / "i" / f"{i:04d}.json", {w: v for w, v in b.items() if df[w] <= troppo or w.isdigit()})
    for i, b in enumerate(meta):
        scrivi(out / "m" / f"{i:03d}.json", b)
    for i, b in enumerate(testi):
        scrivi(out / "t" / f"{i:04d}.json", b)
    scrivi(out / "info.json", {"aggiornato": base.get("aggiornato", ""), "atti": len(atti), "con_testo": len(teste),
                               "categorie": cats, "tipi": tipi, "troncamento": TRONCA, "pezzi": [NI, NM, NT]})
    # notizie per lo strumento cerca_notizie: solo i campi utili, sintesi accorciata (file piccolo per il limite di calcolo di Cloudflare)
    nf = arch / "notizie.json.gz.txt"
    if nf.exists():
        try:
            nz = json.loads(gzip.decompress(base64.b64decode(nf.read_text(encoding="utf-8"))))
            righe = [[n.get("id", ""), n.get("data", ""), n.get("testata", ""), n.get("titolo", ""), (n.get("sintesi") or "")[:220], n.get("url", "")]
                     for n in nz.get("notizie", []) if n.get("id")]
            scrivi(out / "notizie.json", {"aggiornato": nz.get("aggiornato", ""), "giorni": nz.get("giorni", 0), "n": righe})
            print(f"Notizie per il connettore: {len(righe)}")
        except Exception as e:
            print(f"Notizie per il connettore non preparate: {e}")
    try:
        nc = codici_connettore(arch, out)
        print(f"Codici tributo per il connettore: {nc}" if nc is not None else "Codici tributo per il connettore: file non trovato")
    except Exception as e:
        print(f"::warning::codici tributo per il connettore non preparati: {e}")
        shutil.rmtree(out / "ct", ignore_errors=True)
    try:
        oggi = datetime.now(ZoneInfo("Europe/Rome")).strftime("%Y-%m-%d")
        nb = bandi_connettore(arch, out, oggi)
        print(f"Bandi per il connettore: {nb}" if nb is not None else "Bandi per il connettore: file non trovato")
    except Exception as e:
        print(f"::warning::bandi per il connettore non preparati: {e}")
        (out / "bandi.json").unlink(missing_ok=True)
        (out / "bandi.rpc.txt").unlink(missing_ok=True)
    tot = sum(f.stat().st_size for f in out.rglob("*.json"))
    print(f"Indice MCP: {len(atti)} atti ({len(teste)} con testo), {len(df)} parole, {tot / 1e6:.0f} MB in {out}")


if __name__ == "__main__":
    main()
