"""OCR dei PDF senza testo (scansioni): pagine renderizzate con pypdfium2 e lette in locale.
Su Windows con l'OCR di sistema (Windows.Media.Ocr, lingua italiana del profilo) tramite ocr_windows.ps1;
altrove (GitHub Actions, Linux) con Tesseract e la lingua italiana (pacchetti tesseract-ocr e tesseract-ocr-ita).
Nessun dato esce dalla macchina che esegue lo script.

Uso: python ocr_senza_testo.py [--dir CARTELLA_DATI] [--id 123 --id 456]
Senza --id elabora i documenti con la nota "PDF senza testo". Il testo viene indicizzato per pagina e la nota
del documento segnala che deriva da OCR (possibili errori di lettura).
"""
import argparse
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import bdf  # noqa: E402
import pypdfium2 as pdfium  # noqa: E402

PS = Path(__file__).parent / "ocr_windows.ps1"


def ocr_pdf(dati: bytes) -> list[str]:
    tmp = Path(tempfile.mkdtemp(prefix="ocr_"))
    try:
        pdf = pdfium.PdfDocument(dati)
        for i in range(len(pdf)):
            pdf[i].render(scale=2.5).to_pil().convert("L").save(tmp / f"p_{i + 1:03d}.png")
        if os.name == "nt":
            subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(PS), "-Dir", str(tmp)],
                           check=True, capture_output=True)
        else:
            for img in sorted(tmp.glob("p_*.png")):
                r = subprocess.run(["tesseract", str(img), "stdout", "-l", "ita"], capture_output=True, check=True)
                img.with_suffix(".txt").write_text(r.stdout.decode("utf-8", "replace"), encoding="utf-8")
        return [(tmp / f"p_{i + 1:03d}.txt").read_text(encoding="utf-8-sig") if (tmp / f"p_{i + 1:03d}.txt").exists()
                else "" for i in range(len(pdf))]
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir")
    ap.add_argument("--id", type=int, action="append")
    a = ap.parse_args()
    base = bdf.cartella_dati(a.dir)
    db = bdf.apri_db(base)
    if a.id:
        righe = db.execute(f"SELECT id, titolo, file, tipo FROM documenti WHERE id IN ({','.join('?' * len(a.id))})", a.id).fetchall()
    else:
        righe = db.execute("SELECT id, titolo, file, tipo FROM documenti WHERE note LIKE '%PDF senza testo%' "
                           # prima gli atti ufficiali: una scansione lunga dello studio non deve togliere loro il tempo
                           "ORDER BY tipo='documento-studio', id").fetchall()
    fatti = assenti = 0
    for did, titolo, file, tipo in righe:
        # documenti caricati dallo studio: il titolo (nome del file) non va nei registri pubblici di GitHub
        etichetta = "documento dello studio" if tipo == "documento-studio" else titolo
        f = base / (file or "")
        if not file or not f.exists():
            assenti += 1  # nel cloud ci sono solo i PDF scaricati in questa esecuzione
            continue
        dati = f.read_bytes()
        pagine = bdf.testo_pdf(dati)  # prima l'estrazione normale (es. PDF cifrati letti ora)
        nota = ""
        if sum(len(p.strip()) for p in pagine) < 100:
            try:
                pagine = ocr_pdf(dati)
            except Exception as e:  # noqa: BLE001 - un PDF rotto o protetto non deve fermare gli altri
                print(f"  - OCR non riuscito [{did}]: {type(e).__name__}")
                continue
            nota = "Testo ottenuto con OCR locale da PDF scansionato: possibili errori di lettura"
        if sum(len(p.strip()) for p in pagine) < 100:
            print(f"  - OCR senza esito [{did}] {etichetta}")
            continue
        bdf.indicizza(db, did, titolo, [(f"pag. {i}", p) for i, p in enumerate(pagine, 1) if p.strip()])
        db.execute("UPDATE documenti SET note=? WHERE id=?", (nota, did))
        db.commit()
        fatti += 1
        print(f"  + [{did}] {etichetta}: {len(pagine)} pagine, {sum(len(p) for p in pagine)} caratteri", flush=True)
    print(f"OCR completato: {fatti} documenti su {len(righe)}" + (f" ({assenti} senza il file PDF su questa macchina)" if assenti else ""))


if __name__ == "__main__":
    main()
