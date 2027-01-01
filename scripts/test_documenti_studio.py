"""Prove dei documenti dello studio (scripts/documenti_studio.py).

Uso: PYTHONIOENCODING=utf-8 python -m unittest scripts/test_documenti_studio.py
"""
from __future__ import annotations

import io
import json
import os
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

QUI = Path(__file__).resolve().parent
sys.path.insert(0, str(QUI))

import bdf  # noqa: E402
import documenti_studio as ds  # noqa: E402


def docx(*paragrafi: str) -> bytes:
    corpo = "".join(f"<w:p><w:r><w:t>{p}</w:t></w:r></w:p>" for p in paragrafi)
    xml = ('<?xml version="1.0" encoding="UTF-8"?><w:document xmlns:w="http://schemas.openxmlformats.org/'
           f'wordprocessingml/2006/main"><w:body>{corpo}</w:body></w:document>')
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("word/document.xml", xml)
    return b.getvalue()


def pdf_vuoto() -> bytes:
    from pypdf import PdfWriter
    w = PdfWriter()
    w.add_blank_page(width=200, height=200)
    b = io.BytesIO()
    w.write(b)
    return b.getvalue()


class Importa(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.base = Path(self.tmp.name)
        self.cart = self.base / "documenti_studio"
        self.cart.mkdir()

    def tearDown(self):
        self.tmp.cleanup()

    def righe(self):
        db = bdf.apri_db(self.base)
        try:
            return db.execute("SELECT id, tipo, titolo, url, file, fonte, note FROM documenti").fetchall()
        finally:
            db.close()

    def cerca(self, parola):
        db = bdf.apri_db(self.base)
        try:
            return db.execute("SELECT doc_id FROM frammenti WHERE frammenti MATCH ?", (parola,)).fetchall()
        finally:
            db.close()

    def test_importa_nuovo_txt(self):
        (self.cart / "Nota interna.txt").write_text("Il ravvedimento speciale dello studio", encoding="utf-8")
        ds.importa(self.base, self.cart)
        r = self.righe()
        self.assertEqual(len(r), 1)
        _id, tipo, titolo, url, file, fonte, note = r[0]
        self.assertEqual(tipo, "documento-studio")
        self.assertEqual(titolo, "Nota interna")
        self.assertEqual(url, "studio:documenti/Nota interna.txt")
        self.assertEqual(file, "documenti_studio/Nota interna.txt")
        self.assertEqual(fonte, "Documenti dello studio")
        self.assertIsNone(note)
        self.assertEqual(self.cerca("ravvedimento"), [(_id,)])

    def test_importa_docx(self):
        (self.cart / "Procedura.docx").write_bytes(docx("Primo paragrafo sulle locazioni", "Secondo sulle cedolari"))
        ds.importa(self.base, self.cart)
        self.assertEqual(len(self.righe()), 1)
        self.assertEqual(len(self.cerca("locazioni")), 1)
        self.assertEqual(len(self.cerca("cedolari")), 1)

    def test_reimporto_uguale_non_duplica(self):
        (self.cart / "a.txt").write_text("contenuto uno", encoding="utf-8")
        ds.importa(self.base, self.cart)
        ds.importa(self.base, self.cart)
        self.assertEqual(len(self.righe()), 1)
        self.assertEqual(len(self.cerca("contenuto")), 1)

    def test_nuova_versione_sostituisce(self):
        f = self.cart / "a.txt"
        f.write_text("versione vecchia", encoding="utf-8")
        ds.importa(self.base, self.cart)
        id1 = self.righe()[0][0]
        f.write_text("versione aggiornata", encoding="utf-8")
        ds.importa(self.base, self.cart)
        r = self.righe()
        self.assertEqual(len(r), 1)
        self.assertEqual(r[0][0], id1)
        self.assertEqual(self.cerca("vecchia"), [])
        self.assertEqual(self.cerca("aggiornata"), [(id1,)])

    def test_file_tolto_sparisce(self):
        f = self.cart / "a.txt"
        f.write_text("testo da togliere", encoding="utf-8")
        ds.importa(self.base, self.cart)
        f.unlink()
        ds.importa(self.base, self.cart)
        self.assertEqual(self.righe(), [])
        self.assertEqual(self.cerca("togliere"), [])
        db = bdf.apri_db(self.base)
        self.assertEqual(db.execute("SELECT COUNT(*) FROM documenti_studio").fetchone()[0], 0)
        db.close()

    def test_cartella_assente_non_tocca_altro(self):
        # senza cartella (Drive non raggiungibile) non si tolgono documenti già importati
        (self.cart / "a.txt").write_text("resta qui", encoding="utf-8")
        ds.importa(self.base, self.cart)
        (self.cart / "a.txt").unlink()
        self.cart.rmdir()
        ds.importa(self.base, self.cart)
        self.assertEqual(len(self.righe()), 1)

    def test_pdf_senza_testo_nota(self):
        (self.cart / "Scansione.pdf").write_bytes(pdf_vuoto())
        ds.importa(self.base, self.cart)
        r = self.righe()
        self.assertEqual(len(r), 1)
        self.assertIn("PDF senza testo", r[0][6])

    def test_altri_documenti_intatti(self):
        db = bdf.apri_db(self.base)
        db.execute("INSERT INTO documenti(tipo,titolo,url) VALUES ('circolare','Circ. 1','https://x/1')")
        db.commit()
        db.close()
        (self.cart / "a.txt").write_text("uno", encoding="utf-8")
        ds.importa(self.base, self.cart)
        (self.cart / "a.txt").unlink()
        ds.importa(self.base, self.cart)
        self.assertEqual([r[1] for r in self.righe()], ["circolare"])


class Funzioni(unittest.TestCase):
    def test_nome_sicuro(self):
        self.assertEqual(ds.nome_sicuro("../../a/b\\c.pdf"), "c.pdf")
        self.assertEqual(ds.nome_sicuro("Nota ènte.docx"), "Nota ènte.docx")
        self.assertEqual(ds.nome_sicuro(".."), "")
        self.assertEqual(ds.nome_sicuro("a\x00b.txt"), "ab.txt")
        lungo = ds.nome_sicuro("x" * 300 + ".pdf")
        self.assertEqual(len(lungo), 120)
        self.assertTrue(lungo.endswith(".pdf"))

    def test_testo_docx(self):
        self.assertEqual(ds.testo_docx(docx("Uno", "Due")), ["Uno", "Due"])
        self.assertEqual(ds.testo_docx(b"non zip"), [])


class RegistriSenzaNomi(unittest.TestCase):
    """Il repository è pubblico: nei registri di GitHub (log e riepilogo) non devono comparire i nomi dei documenti."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.base = Path(self.tmp.name)
        self.cart = self.base / "documenti_studio"
        self.cart.mkdir()
        self.vecchia = ds.api
        os.environ["CLOUDFLARE_ACCOUNT_ID"] = "C"

    def tearDown(self):
        ds.api = self.vecchia
        self.tmp.cleanup()

    def uscita(self, f, *a):
        from contextlib import redirect_stdout
        b = io.StringIO()
        with redirect_stdout(b):
            f(*a)
        return b.getvalue()

    def test_importa_senza_nomi(self):
        (self.cart / "Cliente Rossi.txt").write_text("testo", encoding="utf-8")
        (self.cart / "Bianchi.docx").write_bytes(docx("uno"))
        (self.cart / "Verdi.jpg").write_bytes(b"x")
        (self.cart / "Neri.pdf").write_bytes(pdf_vuoto())
        out = self.uscita(ds.importa, self.base, self.cart)
        (self.cart / "Cliente Rossi.txt").unlink()
        out += self.uscita(ds.importa, self.base, self.cart)
        for n in ("Rossi", "Bianchi", "Verdi", "Neri"):
            self.assertNotIn(n, out)
        self.assertIn("1 tolti", out)

    def test_preleva_senza_nomi(self):
        ds.api = FintaApi({"doc:2027-01-01T100000.000Z-aaaaaa": ({"nome": "Cliente Rossi.pdf"}, b"%PDF")})
        out = self.uscita(ds.preleva, self.base / "nuovi")
        self.assertNotIn("Rossi", out)
        self.assertIn("1", out)

    def test_ocr_senza_nomi(self):
        import ocr_senza_testo as ocr
        (self.cart / "Cliente Rossi.pdf").write_bytes(pdf_vuoto())
        ds.importa(self.base, self.cart)
        vecchio, vecchi_arg = ocr.ocr_pdf, sys.argv
        ocr.ocr_pdf = lambda dati: []  # OCR senza esito: è il caso in cui si stampa il titolo
        sys.argv = ["ocr_senza_testo.py", "--dir", str(self.base)]
        try:
            out = self.uscita(ocr.main)
        finally:
            ocr.ocr_pdf, sys.argv = vecchio, vecchi_arg
        self.assertIn("OCR senza esito", out)
        self.assertNotIn("Rossi", out)

    def test_riepilogo_senza_titoli(self):
        import aggiorna_cloud
        (self.cart / "Cliente Rossi.txt").write_text("testo", encoding="utf-8")
        db = bdf.apri_db(self.base)
        db.execute("INSERT INTO documenti(tipo,titolo,url) VALUES ('circolare','Circolare 3/E','https://x/3')")
        db.commit()
        db.close()
        ds.importa(self.base, self.cart)
        db = bdf.apri_db(self.base)
        nuovi, n_news, n_studio = aggiorna_cloud.elenco_nuovi(db, 0)
        db.close()
        self.assertEqual([t for _, t, _ in nuovi], ["Circolare 3/E"])
        self.assertEqual((n_news, n_studio), (0, 1))


class Rivista(unittest.TestCase):
    def test_documenti_dello_studio_esclusi_dal_materiale(self):
        import argparse
        import fonti
        import rivista
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as t:
            base = Path(t)
            db = bdf.apri_db(base)
            oggi = __import__("datetime").date.today().isoformat()
            fonti._inserisci(db, "circolare", "Circolare 1/E", "", oggi, "https://x/1", None, "AdE", [("p", "testo")])
            fonti._inserisci(db, "documento-studio", "Nota interna", "", oggi, "studio:documenti/Nota interna.txt",
                             None, "Documenti dello studio", [("testo", "interno")])
            db.commit()
            db.close()
            usc = base / "m.json"
            rivista.materiale(argparse.Namespace(db=str(base / "indice.sqlite"), giorni=3, caratteri=500, uscita=str(usc)))
            tipi = [x["tipo"] for x in json.loads(usc.read_text(encoding="utf-8"))["atti"]]
        self.assertEqual(tipi, ["circolare"])


class Esportazione(unittest.TestCase):
    def test_voce_esportata(self):
        import esporta_pagina as ep
        v = ep.voce_studio("d5", "Nota interna", "2027-01-01")
        self.assertEqual(v["cat"], "Documenti dello studio")
        self.assertEqual(v["tipo"], "Documento dello studio")
        self.assertEqual(v["fonte"], "studio")
        self.assertEqual(v["url"], "")
        self.assertEqual(v["titolo"], "Nota interna")
        self.assertEqual(ep.fonte_id("documento-studio", "Documenti dello studio"), "studio")
        self.assertEqual(ep.TIPO_LABEL["documento-studio"], "Documento dello studio")


class FintaApi:
    """KV finto: chiavi doc: con metadata; registra le chiamate."""

    def __init__(self, chiavi, ns=True):
        self.chiavi = dict(chiavi)  # nome -> (metadata, byte)
        self.ns = ns
        self.chiamate = []

    def __call__(self, metodo, percorso, corpo=None):
        self.chiamate.append((metodo, percorso))
        if percorso.startswith("/accounts/C/storage/kv/namespaces?"):
            return {"success": True, "result": [{"id": "N1", "title": ds.TITOLO_KV}] if self.ns else []}
        if metodo == "GET" and "/keys" in percorso:
            return {"success": True, "result": [{"name": k, "metadata": m} for k, (m, _) in sorted(self.chiavi.items())],
                    "result_info": {"cursor": ""}}
        if metodo == "GET" and "/values/" in percorso:
            from urllib.parse import unquote
            return self.chiavi[unquote(percorso.rsplit("/values/", 1)[1])][1]
        if metodo == "DELETE" and "/values/" in percorso:
            return {"success": True}
        raise AssertionError(f"chiamata inattesa {metodo} {percorso}")


class PrelevaSvuota(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.cart = Path(self.tmp.name) / "nuovi"
        self.vecchia = ds.api
        os.environ["CLOUDFLARE_ACCOUNT_ID"] = "C"

    def tearDown(self):
        ds.api = self.vecchia
        self.tmp.cleanup()

    def test_preleva_e_svuota(self):
        ds.api = FintaApi({
            "doc:2027-01-01T100000.000Z-aaaaaa": ({"nome": "Circolare 1.pdf"}, b"%PDF uno"),
            "doc:2027-01-01T110000.000Z-bbbbbb": ({"nome": "Nota.txt"}, b"nota"),
        })
        n = ds.preleva(self.cart)
        self.assertEqual(n, 2)
        self.assertEqual((self.cart / "Circolare 1.pdf").read_bytes(), b"%PDF uno")
        self.assertEqual((self.cart / "Nota.txt").read_bytes(), b"nota")
        ds.svuota(self.cart)
        cancellate = [p for m, p in ds.api.chiamate if m == "DELETE"]
        self.assertEqual(len(cancellate), 2)
        self.assertTrue(all("/namespaces/N1/values/doc%3A2027-01-01T" in p for p in cancellate))

    def test_stesso_nome_vince_il_piu_recente(self):
        ds.api = FintaApi({
            "doc:2027-01-01T100000.000Z-aaaaaa": ({"nome": "a.txt"}, b"vecchio"),
            "doc:2027-01-02T100000.000Z-bbbbbb": ({"nome": "a.txt"}, b"nuovo"),
        })
        ds.preleva(self.cart)
        self.assertEqual((self.cart / "a.txt").read_bytes(), b"nuovo")
        self.assertEqual(len(json.loads((self.cart / ".prelevati.json").read_text(encoding="utf-8"))), 2)

    def test_nome_con_percorso_resta_in_cartella(self):
        ds.api = FintaApi({"doc:2027-01-01T100000.000Z-aaaaaa": ({"nome": "../../fuori.txt"}, b"x")})
        ds.preleva(self.cart)
        self.assertTrue((self.cart / "fuori.txt").exists())
        self.assertFalse((Path(self.tmp.name) / "fuori.txt").exists())

    def test_senza_namespace_nessun_file(self):
        ds.api = FintaApi({}, ns=False)
        self.assertEqual(ds.preleva(self.cart), 0)
        ds.svuota(self.cart)
        self.assertFalse([c for c in ds.api.chiamate if c[0] == "DELETE"])

    def test_svuota_senza_prelievo_non_cancella(self):
        ds.api = FintaApi({"doc:x": ({"nome": "a.txt"}, b"x")})
        ds.svuota(self.cart)
        self.assertFalse([c for c in ds.api.chiamate if c[0] == "DELETE"])


if __name__ == "__main__":
    unittest.main()
