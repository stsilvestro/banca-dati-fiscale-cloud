"""Ricerca per significato (vettori) e ricerca ibrida per la banca dati fiscale.

Ogni frammento dell'indice full-text riceve un vettore calcolato in locale con il modello
multilingue "minishlab/potion-multilingual-128M" (fastembed, nessun testo esce dal PC).
I vettori stanno nella cartella <banca dati>/vettori/, separati da indice.sqlite:
  meta.json   modello, dimensione, numero di vettori, data dell'ultimo calcolo
  ids.npy     rowid dei frammenti (int64)
  hash.npy    impronta del testo di ogni frammento (int64), per ricalcolare i frammenti cambiati
  emb.npy     vettori normalizzati, quantizzati in int8 (valore x 127, N x dim);
              i file più vecchi in float16 restano leggibili

Comandi:
  bdf.py vettori [--rifai]          calcola i vettori dei frammenti nuovi o cambiati
  bdf.py cerca "..." --ibrida       ricerca per parole + per significato, unite con RRF
  bdf.py cerca "..." --significato  solo ricerca per significato
"""
import hashlib, json, sqlite3, sys, time
from datetime import datetime
from pathlib import Path

MODELLO = "minishlab/potion-multilingual-128M"
MAX_CARATTERI = 2000   # il modello tronca comunque a 512 token
RRF_K = 60             # costante standard della Reciprocal Rank Fusion


def _np():
    try:
        import numpy as np
        return np
    except ImportError:
        sys.exit("Manca numpy: python -m pip install numpy fastembed")


_modello = None


def modello():
    global _modello
    if _modello is None:
        try:
            from fastembed import TextEmbedding
        except ImportError:
            sys.exit("Manca fastembed: python -m pip install fastembed")
        import warnings
        warnings.filterwarnings("ignore")
        _modello = TextEmbedding(MODELLO)
    return _modello


def cartella(base: Path) -> Path:
    c = base / "vettori"
    c.mkdir(exist_ok=True)
    return c


def impronta(titolo: str, testo: str) -> int:
    return int.from_bytes(hashlib.sha1(f"{titolo}\n{testo}".encode("utf-8", "replace")).digest()[:8], "little", signed=True)


def testo_da_vettorizzare(titolo: str, testo: str) -> str:
    return f"{titolo or ''}\n{(testo or '')[:MAX_CARATTERI]}"


def carica(base: Path):
    """Restituisce (meta, ids, hash, emb) oppure None se i vettori non sono ancora stati calcolati."""
    np = _np()
    c = base / "vettori"
    if not (c / "meta.json").exists():
        return None
    meta = json.loads((c / "meta.json").read_text(encoding="utf-8"))
    return meta, np.load(c / "ids.npy"), np.load(c / "hash.npy"), np.load(c / "emb.npy", mmap_mode="r")


SCALA = 127.0


def a_float(emb):
    """Vettori come float32, qualunque sia il formato salvato (int8 quantizzato o float16)."""
    np = _np()
    a = np.asarray(emb)
    if a.dtype == np.int8:
        return a.astype(np.float32) / SCALA
    return a.astype(np.float32)


def quantizza(emb):
    np = _np()
    a = np.asarray(emb)
    if a.dtype == np.int8:
        return a
    return np.clip(np.rint(a.astype(np.float32) * SCALA), -127, 127).astype(np.int8)


def salva(base: Path, ids, hs, emb, dim):
    np = _np()
    c = cartella(base)
    emb = quantizza(emb)
    for nome, arr in (("ids", ids), ("hash", hs), ("emb", emb)):
        tmp = c / f"{nome}.tmp.npy"
        np.save(tmp, arr)
        for n in range(10):  # il file appena scritto può restare bloccato qualche secondo (antivirus)
            try:
                tmp.replace(c / f"{nome}.npy")
                break
            except PermissionError:
                if n == 9:
                    raise
                import time
                time.sleep(3 * (n + 1))
    (c / "meta.json").write_text(json.dumps({"modello": MODELLO, "dim": int(dim), "vettori": int(len(ids)),
                                             "formato": "int8", "scala": SCALA,
                                             "aggiornato": datetime.now().isoformat(timespec="seconds")},
                                            ensure_ascii=False, indent=1), encoding="utf-8")


def cmd_vettori(args, apri_db, cartella_dati):
    np = _np()
    base = cartella_dati(args.dir)
    db = apri_db(base)
    t0 = time.time()
    att = None if args.rifai else carica(base)
    if att and att[0].get("modello") != MODELLO:
        print("Modello cambiato: ricalcolo tutti i vettori.")
        att = None
    vecchi = {}
    if att:
        _, ids0, hs0, emb0 = att
        vecchi = {int(i): (int(h), k) for k, (i, h) in enumerate(zip(ids0, hs0))}
    print("Leggo i frammenti dall'indice…")
    righe = db.execute("SELECT rowid, titolo, testo FROM frammenti ORDER BY rowid").fetchall()
    tieni, nuovi = [], []
    for rid, tit, tes in righe:
        h = impronta(tit, tes)
        v = vecchi.get(rid)
        if v and v[0] == h:
            tieni.append((rid, h, v[1]))
        else:
            nuovi.append((rid, h, testo_da_vettorizzare(tit, tes)))
    rimossi = len(vecchi) - len(tieni)
    print(f"{len(righe)} frammenti: {len(tieni)} già calcolati, {len(nuovi)} da calcolare, {rimossi} vettori obsoleti da togliere.")
    if not nuovi and not rimossi:
        print("Vettori già aggiornati.")
        return
    m = modello()
    parti, fatti = [], 0
    passo = 5000
    for i in range(0, len(nuovi), passo):
        blocco = [t for _, _, t in nuovi[i:i + passo]]
        v = np.array(list(m.embed(blocco, batch_size=256)), dtype=np.float32)
        v /= np.linalg.norm(v, axis=1, keepdims=True) + 1e-9
        parti.append(v.astype(np.float16))
        fatti += len(blocco)
        print(f"  {fatti}/{len(nuovi)} ({fatti / max(time.time() - t0, 1):.0f} frammenti/s)", flush=True)
    dim = parti[0].shape[1] if parti else att[3].shape[1]
    emb_n = np.concatenate(parti) if parti else np.zeros((0, dim), np.float16)
    if tieni:
        idx = np.array([k for _, _, k in tieni])
        emb_t = a_float(att[3][idx]).astype(np.float16)
    else:
        emb_t = np.zeros((0, dim), np.float16)
    ids = np.array([r for r, _, _ in tieni] + [r for r, _, _ in nuovi], dtype=np.int64)
    hs = np.array([h for _, h, _ in tieni] + [h for _, h, _ in nuovi], dtype=np.int64)
    emb = np.concatenate([emb_t, emb_n])
    ordine = np.argsort(ids)
    # Windows non lascia sostituire un file aperto in memoria (np.load mmap): chiudo il vecchio emb.npy prima di salvare
    if att is not None:
        mm = att[3]
        att = emb0 = None
        if getattr(mm, "_mmap", None) is not None:
            mm._mmap.close()
        del mm
        import gc
        gc.collect()
    salva(base, ids[ordine], hs[ordine], emb[ordine], dim)
    print(f"Fatto in {time.time() - t0:.0f} s: {len(ids)} vettori in {base / 'vettori'}")


def cerca_significato(base: Path, db, query: str, limite: int, filtro_sql: str = "", filtro_par=()):
    """Restituisce [(rowid, somiglianza)] ordinati, rispettando i filtri su documenti (alias d)."""
    np = _np()
    att = carica(base)
    if not att:
        sys.exit("Vettori non ancora calcolati: esegui prima  python bdf.py vettori")
    meta, ids, _, emb = att
    if meta.get("modello") != MODELLO:
        sys.exit("I vettori sono stati calcolati con un altro modello: esegui  python bdf.py vettori --rifai")
    q = np.array(list(modello().query_embed([query]))[0], dtype=np.float32)
    q /= np.linalg.norm(q) + 1e-9
    # prodotto a blocchi: con milioni di frammenti evita di convertire tutto in float32 insieme
    sim = np.empty(len(emb), dtype=np.float32)
    for i in range(0, len(emb), 200_000):
        sim[i:i + 200_000] = a_float(emb[i:i + 200_000]) @ q
    # prende molti candidati e poi applica i filtri (tipo, anni) sul database
    k = min(len(sim), max(limite * 20, 2000) if filtro_sql else limite)
    top = np.argpartition(-sim, k - 1)[:k]
    top = top[np.argsort(-sim[top])]
    cand = [(int(ids[i]), float(sim[i])) for i in top]
    if not filtro_sql:
        return cand[:limite]
    ok = set()
    for i in range(0, len(cand), 900):
        pezzo = [c[0] for c in cand[i:i + 900]]
        segnaposto = ",".join("?" * len(pezzo))
        ok.update(r[0] for r in db.execute(
            f"SELECT f.rowid FROM frammenti f JOIN documenti d ON d.id=f.doc_id WHERE f.rowid IN ({segnaposto}){filtro_sql}",
            [*pezzo, *filtro_par]))
    return [c for c in cand if c[0] in ok][:limite]


def rrf(liste, k=RRF_K):
    """Reciprocal Rank Fusion: somma 1/(k + posizione) delle varie classifiche."""
    punti = {}
    for lista in liste:
        for pos, rid in enumerate(lista):
            punti[rid] = punti.get(rid, 0.0) + 1.0 / (k + pos + 1)
    return sorted(punti, key=punti.get, reverse=True), punti


def registra(sp, apri_db, cartella_dati):
    s = sp.add_parser("vettori", help="calcola i vettori per la ricerca per significato (in locale)")
    s.add_argument("--rifai", action="store_true", help="ricalcola tutti i vettori da capo")
    s.set_defaults(f=lambda a: cmd_vettori(a, apri_db, cartella_dati))
