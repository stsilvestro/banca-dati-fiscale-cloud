"""Aggiornamento della banca dati fiscale in cloud (GitHub Actions).

Esegue gli stessi download dell'attività settimanale del PC, poi aggiorna i vettori ed esporta
i file di testo per Google Drive. Scrive un riepilogo in Markdown (riepilogo.md e, se disponibile,
nel riepilogo del job di GitHub Actions).

Uso:  python aggiorna_cloud.py [--mensile auto|si|no] [--solo-notizie] [--minuti N]
Le tre fonti più lente (delibere, vigenza, schede e AdER) girano a turno, una per notte.
--minuti è il tempo massimo dei download: allo scadere i passi restanti vengono saltati (o interrotti)
e restano solo OCR, vettori ed esportazione, così il workflow salva sempre il lavoro fatto.
La cartella dati è in BANCA_DATI_FISCALE (deve contenere indice.sqlite scaricato da Drive).
Un comando che fallisce non ferma gli altri: l'errore finisce nel riepilogo.
"""
import argparse
import os
import sqlite3
import subprocess
import sys
import threading
import time
from datetime import date, datetime
from zoneinfo import ZoneInfo
from pathlib import Path

QUI = Path(__file__).resolve().parent
S = QUI / "scripts"
BASE = Path(os.environ.get("BANCA_DATI_FISCALE", "dati"))
LOG = BASE / "log"
FINE = None          # ora limite dei download (time.time()), impostata da --minuti
RISERVA = 25 * 60    # tempo tenuto da parte per OCR, vettori ed esportazione


def esegui(nome, argomenti, esiti, timeout=3 * 3600, finale=False):
    LOG.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    if FINE and not finale:
        resto = FINE - RISERVA - t0
        if resto < 5 * 60:
            print(f"\n! {nome}: saltato, tempo massimo dei download raggiunto (riprova la prossima notte)", flush=True)
            esiti.append((nome, -2, 0, [f"! saltato per tempo"], "saltato: tempo massimo raggiunto"))
            return -2
        timeout = min(timeout, resto)
    print(f"\n::group::{nome}", flush=True)
    with open(LOG / f"{nome.split()[0]}.log", "a", encoding="utf-8") as f:
        f.write(f"\n===== {date.today()} {' '.join(argomenti)}\n")
        try:
            p = subprocess.Popen([sys.executable, *argomenti], cwd=S, stdout=subprocess.PIPE,
                                 stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace")
            righe = []
            # il limite di tempo vale davvero: allo scadere il comando viene interrotto
            scaduto = threading.Timer(timeout, p.kill)
            scaduto.daemon = True
            scaduto.start()
            for riga in p.stdout:
                print(riga, end="")
                f.write(riga)
                righe.append(riga.rstrip())
            p.wait()
            scaduto.cancel()
            codice = p.returncode
            if codice != 0 and time.time() - t0 >= timeout - 5:
                righe.append(f"! interrotto dopo {round(timeout / 60)} minuti (tempo massimo)")
        except Exception as e:  # timeout o errore di avvio
            codice, righe = -1, [f"! {type(e).__name__}: {e}"]
    print("::endgroup::", flush=True)
    errori = [r for r in righe if r.lstrip().startswith("!")]
    esiti.append((nome, codice, round((time.time() - t0) / 60, 1), errori[-5:], righe[-1] if righe else ""))
    return codice


def conta(db):
    return dict(db.execute("SELECT tipo, COUNT(*) FROM documenti GROUP BY tipo").fetchall())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mensile", choices=["auto", "si", "no"], default="auto")
    ap.add_argument("--solo-notizie", action="store_true", help="solo notizie e Gazzetta Ufficiale (RSS)")
    ap.add_argument("--minuti", type=int, default=0, help="tempo massimo dei download (0 = nessun limite)")
    a = ap.parse_args()
    global FINE
    if a.minuti:
        FINE = time.time() + a.minuti * 60
    # data italiana; la pianificazione notturna passa --mensile si (tutto ogni notte)
    oggi = datetime.now(ZoneInfo("Europe/Rome")).date()
    anno = oggi.year
    mensile = a.mensile == "si" or (a.mensile == "auto" and oggi.day <= 7 and oggi.weekday() == 0)  # con --mensile auto: primo lunedì del mese

    db = sqlite3.connect(BASE / "indice.sqlite")
    prima, max_id = conta(db), db.execute("SELECT COALESCE(MAX(id),0) FROM documenti").fetchone()[0]
    db.close()

    esiti = []
    if a.solo_notizie:
        esegui("news", ["bdf.py", "news"], esiti)
    else:
        # anche l'aggiornamento completo (ogni notte) prende notizie e Gazzetta Ufficiale
        esegui("news", ["bdf.py", "news"], esiti)
        esegui("scarica prassi AdE", ["bdf.py", "scarica", "--anni", f"{anno - 1}-{anno}", "--non-comprimere"], esiti)
        esegui("inps", ["bdf.py", "inps", "--anni", str(anno), "--tutte-le-gestioni"], esiti)
        esegui("normattiva aggiornati", ["bdf.py", "normattiva", "--incrementale"], esiti)
        esegui("prassi enti (INAIL, Lavoro, ADM, istruzioni modelli)", ["bdf.py", "prassi-enti"], esiti)
        esegui("mef", ["bdf.py", "mef", "--anni", f"{anno - 1}-{anno}", "--non-comprimere"], esiti)
        esegui("dottrina EC News (titolo, sintesi e link)", ["bdf.py", "dottrina"], esiti)
        if mensile:
            esegui("leggi-base", ["bdf.py", "leggi-base", "--aggiorna"], esiti)
            esegui("normattiva collezioni", ["bdf.py", "normattiva", "--solo-collezioni", "--rinnova"], esiti,
                   timeout=5 * 3600)
            esegui("sari", ["bdf.py", "sari", "--camera", "na", "--aggiorna"], esiti)
            esegui("ateco", ["bdf.py", "ateco"], esiti)
            # date di vigenza per articolo delle norme principali (incrementale: solo gli atti cambiati)
            esegui("vigenza articoli", ["bdf.py", "vigenza-articoli"], esiti, timeout=3 * 3600)
            # le tre fonti lente (da 1 a oltre 2 ore ciascuna) insieme superano il tempo di GitHub: una per notte, a turno
            turno = oggi.toordinal() % 3
            print(f"Fonte lenta di stanotte: {['delibere', 'vigenza', 'schede e AdER'][turno]}", flush=True)
            if turno == 0:
                esegui("delibere", ["bdf.py", "delibere", "--anni", f"{anno}-{anno + 1}"], esiti)
            elif turno == 1:
                esegui("vigenza", ["bdf.py", "vigenza"], esiti)
            else:
                esegui("schede", ["bdf.py", "schede"], esiti, timeout=4 * 3600)
        # sentenze e ordinanze della Corte costituzionale (open data, CC BY-SA 3.0): solo le nuove, ogni settimana
        esegui("corte costituzionale", ["bdf.py", "corte-costituzionale"], esiti, timeout=2 * 3600)
        # OCR (Tesseract, italiano) dei PDF scansionati scaricati in questa esecuzione: prima toccava al PC
        esegui("ocr pdf scansionati", ["ocr_senza_testo.py"], esiti, timeout=15 * 60, finale=True)
        esegui("vettori", ["bdf.py", "vettori"], esiti, timeout=30 * 60, finale=True)
        esegui("esporta drive", ["esporta_drive.py"], esiti, finale=True)

    db = sqlite3.connect(BASE / "indice.sqlite")
    db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    dopo = conta(db)
    nuovi = db.execute("SELECT tipo, titolo, oggetto FROM documenti WHERE id > ? AND tipo != 'news' "
                       "ORDER BY tipo, data DESC", (max_id,)).fetchall()
    n_news = db.execute("SELECT COUNT(*) FROM documenti WHERE id > ? AND tipo = 'news'", (max_id,)).fetchone()[0]
    db.close()

    r = [f"# Aggiornamento banca dati del {oggi.strftime('%d/%m/%Y')}",
         "Solo notizie e Gazzetta Ufficiale" if a.solo_notizie else
         ("Completo (con le fonti mensili)" if mensile else "Completo senza le fonti mensili"), "",
         "| Passo | Esito | Minuti | Ultima riga |", "|---|---|---|---|"]
    for nome, codice, minuti, errori, ultima in esiti:
        r.append(f"| {nome} | {'ok' if codice == 0 else 'saltato (tempo)' if codice == -2 else f'ERRORE ({codice})'} | {minuti} | {ultima[:120].replace('|', '/')} |")
    errori = [(n, e) for n, _, _, ee, _ in esiti for e in ee]
    if errori:
        r += ["", "## Avvisi e errori"] + [f"- {n}: {e.strip()[:200]}" for n, e in errori]
    r += ["", f"## Nuovi atti: {len(nuovi)}" + (f" (più {n_news} notizie)" if n_news else "")]
    for tipo, titolo, oggetto in nuovi[:300]:
        r.append(f"- [{tipo}] {titolo}" + (f" - {(oggetto or '')[:150]}" if oggetto and oggetto != titolo else ""))
    variati = {t: dopo.get(t, 0) - prima.get(t, 0) for t in set(prima) | set(dopo) if dopo.get(t, 0) != prima.get(t, 0)}
    if variati:
        r += ["", "## Variazioni per tipo"] + [f"- {t}: {v:+d}" for t, v in sorted(variati.items())]
    r.append(f"\nTotale atti: {sum(dopo.values())}")
    testo = "\n".join(r) + "\n"
    (BASE / "riepilogo.md").write_text(testo, encoding="utf-8")
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write(testo)
    print(testo)
    # l'esportazione per Drive è indispensabile: se fallisce, il workflow non sincronizza Drive
    if not a.solo_notizie and any(n == "esporta drive" and c != 0 for n, c, *_ in esiti):
        sys.exit(1)


if __name__ == "__main__":
    main()
