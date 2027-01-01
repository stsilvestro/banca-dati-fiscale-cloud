"""Aggiornamento della banca dati fiscale in cloud (GitHub Actions).

Esegue gli stessi download dell'attività settimanale del PC, poi aggiorna i vettori ed esporta
i file di testo per Google Drive. Scrive un riepilogo in Markdown (riepilogo.md e, se disponibile,
nel riepilogo del job di GitHub Actions).

Uso:  python aggiorna_cloud.py [--mensile auto|si|no] [--solo-notizie] [--solo-delibere] [--solo-lente] [--minuti N]
Le due fonti più lente (vigenza; schede e AdER) hanno dal 01/01/2027 un secondo giro tutto loro (--solo-lente),
avviato ogni notte alla fine del primo: girano tutte e due ogni notte, ciascun giro con il suo tempo;
le delibere comunali hanno un'esecuzione a parte (--solo-delibere), il sabato mattina.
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
import urllib.error
import urllib.request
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


SONDA_URL = "https://api.normattiva.it/t/normattiva.api/bff-opendata/v1/api/v1/collections/collection-predefinite"
UA = "Mozilla/5.0 (compatible; BancaDatiFiscale/1.0; uso professionale)"
SONDA_TENTATIVI, SONDA_TIMEOUT, SONDA_PAUSA = 2, 20, 10
_SONDA = {"quando": 0.0, "esito": None}


def normattiva_risponde(url=SONDA_URL, tentativi=2, timeout=20, pausa=10):
    """True se Normattiva risponde da questa macchina. Le notti del 21 e 22/12/2026 non rispondeva ai server di
    GitHub: ogni passo aspettava per ore e il tempo dei download finiva prima di arrivare alla Corte costituzionale.
    Una risposta qualsiasi sotto il 500 vale come «raggiungibile»: qui si controlla la rete, non i contenuti."""
    for n in range(tentativi):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                r.read(1)
                return True
        except urllib.error.HTTPError as e:
            if e.code < 500:
                return True
        except Exception:  # noqa: BLE001 (timeout, connessione rifiutata, DNS)
            pass
        if n < tentativi - 1:
            time.sleep(pausa)
    return False


def normattiva_pronto(forza=False):
    """Come normattiva_risponde, ma ricorda l'esito per 10 minuti (non si interroga a ogni passo)."""
    if forza or _SONDA["esito"] is None or time.time() - _SONDA["quando"] > 10 * 60:
        _SONDA["esito"] = normattiva_risponde(SONDA_URL, SONDA_TENTATIVI, SONDA_TIMEOUT, SONDA_PAUSA)
        _SONDA["quando"] = time.time()
        print(f"Controllo Normattiva: {'raggiungibile' if _SONDA['esito'] else 'NON raggiungibile da GitHub'}", flush=True)
    return _SONDA["esito"]


def novita_normattiva():
    """Quanti atti Normattiva segnala come nuovi o aggiornati dall'ultima esecuzione, senza scaricarli.
    None se Normattiva non risponde (diverso da 0 = «nessuna novità»)."""
    if not normattiva_pronto():
        return None
    try:
        sys.path.insert(0, str(QUI / "scripts"))
        import bdf
        import normattiva
        db = sqlite3.connect(BASE / "indice.sqlite")
        try:
            dal = normattiva.data_ultimo_aggiornamento(db)
        finally:
            db.close()
        return normattiva.conta_novita(bdf.Rete(), dal)
    except Exception as e:  # noqa: BLE001 (timeout, risposta non valida)
        print(f"! controllo novità Normattiva non riuscito: {type(e).__name__}: {e}", flush=True)
        return None


def elenco_nuovi(db, max_id):
    """Atti arrivati in questa esecuzione per il riepilogo, più il numero di notizie e di documenti dello studio.
    Il riepilogo finisce nel registro pubblico di GitHub: dei documenti dello studio si dà solo il numero."""
    nuovi = db.execute("SELECT tipo, titolo, oggetto FROM documenti WHERE id > ? AND tipo NOT IN ('news', 'documento-studio') "
                       "ORDER BY tipo, data DESC", (max_id,)).fetchall()
    n_news = db.execute("SELECT COUNT(*) FROM documenti WHERE id > ? AND tipo = 'news'", (max_id,)).fetchone()[0]
    n_studio = db.execute("SELECT COUNT(*) FROM documenti WHERE id > ? AND tipo = 'documento-studio'", (max_id,)).fetchone()[0]
    return nuovi, n_news, n_studio


def passi_completi(anno, mensile, lente=False):
    """Passi dell'aggiornamento completo, nell'ordine in cui girano: (nome, argomenti, opzioni di esegui()).
    Con `lente=True` i passi del secondo giro: solo vigenza e schede (più OCR e vettori).
    `normattiva=True` segna i passi che dipendono da api.normattiva.it: se Normattiva non risponde vengono
    saltati tutti subito, così non tolgono tempo alle altre fonti. La Corte costituzionale (altro sito) e le fonti
    che non usano Normattiva stanno PRIMA dei passi lunghi di Normattiva."""
    P = []

    def passo(nome, argomenti, **opz):
        P.append((nome, argomenti, opz))

    if lente:
        # secondo giro della notte: prima la vigenza (al massimo 2 ore), poi le schede con tutto il tempo rimasto
        passo("vigenza", ["bdf.py", "vigenza"], normattiva=True, timeout=2 * 3600)
        passo("schede", ["bdf.py", "schede"], timeout=5 * 3600)
        passo("ocr pdf scansionati", ["ocr_senza_testo.py"], timeout=15 * 60, finale=True)
        passo("vettori", ["bdf.py", "vettori"], timeout=30 * 60, finale=True)
        return P
    passo("news", ["bdf.py", "news"])
    passo("scarica prassi AdE", ["bdf.py", "scarica", "--anni", f"{anno - 1}-{anno}", "--non-comprimere"])
    passo("inps", ["bdf.py", "inps", "--anni", str(anno), "--tutte-le-gestioni"])
    passo("normattiva aggiornati", ["bdf.py", "normattiva", "--incrementale"], normattiva=True, novita=True,
          timeout=30 * 60)
    passo("prassi enti (INAIL, Lavoro, ADM, istruzioni modelli)", ["bdf.py", "prassi-enti"])
    passo("mef", ["bdf.py", "mef", "--anni", f"{anno - 1}-{anno}", "--non-comprimere"])
    passo("dottrina EC News (titolo, sintesi e link)", ["bdf.py", "dottrina"])
    # sentenze e ordinanze della Corte costituzionale (open data, CC BY-SA 3.0): solo le nuove
    passo("corte costituzionale", ["bdf.py", "corte-costituzionale"], timeout=2 * 3600)
    if mensile:
        passo("sari", ["bdf.py", "sari", "--camera", "na", "--aggiorna"])
        passo("ateco", ["bdf.py", "ateco"])
        passo("leggi-base", ["bdf.py", "leggi-base", "--aggiorna"], normattiva=True, timeout=30 * 60)
        passo("normattiva collezioni", ["bdf.py", "normattiva", "--solo-collezioni", "--rinnova"],
              normattiva=True, timeout=5 * 3600)
        # date di vigenza per articolo delle norme principali (incrementale: solo gli atti cambiati)
        passo("vigenza articoli", ["bdf.py", "vigenza-articoli"], normattiva=True, timeout=60 * 60)
        # le due fonti lente (vigenza; schede e AdER) sono nel secondo giro (--solo-lente)
        # (le delibere comunali girano a parte, il sabato mattina: --solo-delibere)
    # documenti caricati dal sito e copiati su Drive (cartella scaricata in dati/documenti_studio da aggiorna.yml):
    # prima dell'OCR, che legge anche le loro scansioni; gira anche a tempo scaduto
    passo("documenti dello studio", ["documenti_studio.py", "importa", "--dir", str(BASE),
                                     "--cartella", str(BASE / "documenti_studio")], timeout=15 * 60, finale=True)
    # OCR (Tesseract, italiano) dei PDF scansionati scaricati in questa esecuzione: prima toccava al PC
    passo("ocr pdf scansionati", ["ocr_senza_testo.py"], timeout=15 * 60, finale=True)
    passo("vettori", ["bdf.py", "vettori"], timeout=30 * 60, finale=True)
    # la copia dei testi su Google Drive non si fa più (19/12/2026): sito e chat leggono i dati dal sito
    return P


def conta(db):
    return dict(db.execute("SELECT tipo, COUNT(*) FROM documenti GROUP BY tipo").fetchall())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mensile", choices=["auto", "si", "no"], default="auto")
    ap.add_argument("--solo-notizie", action="store_true", help="solo notizie e Gazzetta Ufficiale (RSS)")
    ap.add_argument("--solo-delibere", action="store_true", help="solo le delibere comunali (sabato mattina)")
    ap.add_argument("--solo-lente", action="store_true", help="secondo giro della notte: solo vigenza e schede")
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
    elif a.solo_delibere:
        # delibere comunali IMU, TARI e addizionale IRPEF (elenchi MEF): una volta a settimana, il sabato alle 9
        esegui("delibere", ["bdf.py", "delibere", "--anni", f"{anno}-{anno + 1}"], esiti)
        esegui("vettori", ["bdf.py", "vettori"], esiti, timeout=30 * 60, finale=True)
    else:
        # anche l'aggiornamento completo (ogni notte) prende notizie e Gazzetta Ufficiale
        passi = passi_completi(anno, mensile, a.solo_lente)
        saltati = []
        for nome, argomenti, opz in (p for p in passi if not p[2].get("finale")):
            serve = opz.pop("normattiva", False)
            if opz.pop("novita", False) and serve and normattiva_pronto():
                # controllo leggero prima del download: se non c'è niente di nuovo il passo si ferma qui
                n = novita_normattiva()
                if n == 0:
                    print("\nNormattiva: nessuna normativa e/o atto nuovo dall'ultimo aggiornamento", flush=True)
                    esiti.append((nome, 0, 0, [], "Nessuna normativa e/o atto nuovo"))
                    continue
                if n:
                    print(f"\nNormattiva: {n} atti nuovi o aggiornati da scaricare", flush=True)
                else:
                    _SONDA["esito"] = False   # il controllo non è riuscito: stesso trattamento di «non raggiungibile»
            if serve and not normattiva_pronto():
                print(f"\n! {nome}: saltato, Normattiva non raggiungibile da GitHub", flush=True)
                esiti.append((nome, -3, 0, ["! Normattiva non raggiungibile da GitHub: passo saltato"],
                              "saltato: Normattiva non raggiungibile"))
                saltati.append((nome, argomenti, opz))
                continue
            esegui(nome, argomenti, esiti, **opz)
        # seconda possibilità: se Normattiva è tornata e c'è ancora tempo, si recuperano i passi saltati
        for nome, argomenti, opz in saltati:
            if FINE and FINE - RISERVA - time.time() < 10 * 60:
                break
            if not normattiva_pronto(forza=True):
                break
            print(f"\nSeconda possibilità: Normattiva risponde di nuovo, rifaccio «{nome}»", flush=True)
            esiti[:] = [e for e in esiti if e[0] != nome]
            esegui(nome, argomenti, esiti, **opz)
        for nome, argomenti, opz in (p for p in passi if p[2].get("finale")):
            esegui(nome, argomenti, esiti, **opz)

    db = sqlite3.connect(BASE / "indice.sqlite")
    db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    dopo = conta(db)
    nuovi, n_news, n_studio = elenco_nuovi(db, max_id)
    db.close()

    r = [f"# Aggiornamento banca dati del {oggi.strftime('%d/%m/%Y')}",
         "Solo notizie e Gazzetta Ufficiale" if a.solo_notizie else
         "Solo delibere comunali (sabato)" if a.solo_delibere else
         "Fonti lente (vigenza e schede): secondo giro della notte" if a.solo_lente else
         ("Completo (con le fonti mensili)" if mensile else "Completo senza le fonti mensili"), "",
         "| Passo | Esito | Minuti | Ultima riga |", "|---|---|---|---|"]
    for nome, codice, minuti, errori, ultima in esiti:
        r.append(f"| {nome} | {'ok' if codice == 0 else 'saltato (tempo)' if codice == -2 else 'saltato (Normattiva non raggiungibile)' if codice == -3 else f'ERRORE ({codice})'} | {minuti} | {ultima[:120].replace('|', '/')} |")
    errori = [(n, e) for n, _, _, ee, _ in esiti for e in ee]
    if errori:
        r += ["", "## Avvisi e errori"] + [f"- {n}: {e.strip()[:200]}" for n, e in errori]
    r += ["", f"## Nuovi atti: {len(nuovi)}" + (f" (più {n_news} notizie)" if n_news else "")
          + (f" (più {n_studio} documenti dello studio)" if n_studio else "")]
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


if __name__ == "__main__":
    main()
