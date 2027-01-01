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


class ControlloFinale(unittest.TestCase):
    """Punti emersi dal controllo indipendente del ramo."""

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
            r = f(*a)
        return b.getvalue(), r

    def test_vigenza_ignora_i_documenti_dello_studio(self):
        import fonti
        (self.cart / "Cliente Rossi.txt").write_text(
            "Il decreto ministeriale del 5 marzo 2024 è abrogato e non si applica più.", encoding="utf-8")
        ds.importa(self.base, self.cart)
        db = bdf.apri_db(self.base)
        try:
            self.assertIsNone(fonti._v_dm_locale(db, "2024-03-05", "", set()))
        finally:
            db.close()

    def test_vigenza_trova_ancora_la_prassi(self):
        import fonti
        frase = "Il decreto ministeriale del 5 marzo 2024 è abrogato e non si applica più."
        (self.cart / "Cliente Rossi.txt").write_text(frase, encoding="utf-8")
        ds.importa(self.base, self.cart)
        db = bdf.apri_db(self.base)
        fonti._inserisci(db, "circolare", "Circolare 9/E", "", "2026-01-01", "https://x/9", None, "AdE", [("p", frase)])
        db.commit()
        try:
            r = fonti._v_dm_locale(db, "2024-03-05", "", set())
        finally:
            db.close()
        self.assertIsNotNone(r)
        self.assertEqual(r[0], "Circolare 9/E")

    def test_importa_un_file_difettoso_non_ferma_gli_altri(self):
        (self.cart / "A difettoso.txt").write_text("uno", encoding="utf-8")
        (self.cart / "B buono.txt").write_text("due", encoding="utf-8")
        (self.cart / "C buono.txt").write_text("tre", encoding="utf-8")
        vecchio = ds._pezzi

        def pezzi(f, dati):
            if f.name.startswith("A"):
                raise ValueError("file difettoso: A difettoso.txt")
            return vecchio(f, dati)
        ds._pezzi = pezzi
        try:
            out, _ = self.uscita(ds.importa, self.base, self.cart)
        finally:
            ds._pezzi = vecchio
        self.assertNotIn("difettoso", out)
        self.assertIn("ValueError", out)
        db = bdf.apri_db(self.base)
        n = db.execute("SELECT COUNT(*) FROM documenti WHERE tipo=?", (ds.TIPO,)).fetchone()[0]
        db.close()
        self.assertEqual(n, 2)

    def test_ocr_prima_gli_atti_ufficiali(self):
        import fonti
        (self.cart / "Scansione.pdf").write_bytes(pdf_vuoto())
        ds.importa(self.base, self.cart)
        (self.base / "circ.pdf").write_bytes(pdf_vuoto())
        db = bdf.apri_db(self.base)
        fonti._inserisci(db, "circolare", "Circolare 4/E", "", "2026-01-01", "https://x/4", "circ.pdf", "AdE", [],
                         note="PDF senza testo")
        db.commit()
        db.close()
        out = self._ocr(lambda dati: [])
        self.assertLess(out.index("Circolare 4/E"), out.index("documento dello studio"))

    def _ocr(self, finto):
        import ocr_senza_testo as ocr
        vecchio, vecchi_arg = ocr.ocr_pdf, sys.argv
        ocr.ocr_pdf = finto
        sys.argv = ["ocr_senza_testo.py", "--dir", str(self.base)]
        try:
            return self.uscita(ocr.main)[0]
        finally:
            ocr.ocr_pdf, sys.argv = vecchio, vecchi_arg

    def test_ocr_conserva_il_titolo_per_la_ricerca(self):
        (self.cart / "Cliente Rossi.pdf").write_bytes(pdf_vuoto())
        ds.importa(self.base, self.cart)
        out = self._ocr(lambda dati: ["Testo letto con OCR " * 10])
        self.assertNotIn("Rossi", out)
        db = bdf.apri_db(self.base)
        titoli = {t for (t,) in db.execute("SELECT titolo FROM frammenti")}
        db.close()
        self.assertEqual(titoli, {"Cliente Rossi"})

    def test_ocr_un_pdf_rotto_non_ferma_gli_altri(self):
        (self.cart / "A rotto.pdf").write_bytes(pdf_vuoto())
        (self.cart / "B buono.pdf").write_bytes(pdf_vuoto())
        ds.importa(self.base, self.cart)
        chiamate = []

        def finto(dati):
            chiamate.append(1)
            if len(chiamate) == 1:
                raise RuntimeError("PDF rotto: A rotto.pdf")
            return ["Testo letto con OCR " * 10]
        out = self._ocr(finto)
        self.assertEqual(len(chiamate), 2)
        self.assertIn("OCR completato: 1 documenti su 2", out)
        self.assertNotIn("rotto.pdf", out)

    def test_nome_lungo_in_byte_accorciato(self):
        n = ds.nome_sicuro("è" * 150 + ".pdf")
        self.assertLessEqual(len(n.encode("utf-8")), 200)
        self.assertTrue(n.endswith(".pdf"))

    def test_preleva_un_errore_non_blocca_gli_altri(self):
        ds.api = FintaApi({"doc:1-a": ({"nome": "Cliente Rossi.pdf"}, ds.ErroreApi(500, "errore")),
                           "doc:2-b": ({"nome": "Bianchi.pdf"}, b"%PDF")})
        out, n = self.uscita(ds.preleva, self.base / "nuovi")
        self.assertEqual(n, 1)
        self.assertEqual(json.loads((self.base / "nuovi" / ds.PRELEVATI).read_text(encoding="utf-8")), ["doc:2-b"])
        self.assertNotIn("Rossi", out)
        self.assertIn("doc:1-a", out)

    def test_nomi_uguali_nella_stessa_notte_restano_entrambi(self):
        ds.api = FintaApi({"doc:1-a": ({"nome": "verbale.pdf"}, b"%PDF-1"),
                           "doc:2-b": ({"nome": "verbale.pdf"}, b"%PDF-2")})
        self.uscita(ds.preleva, self.base / "nuovi")
        self.assertEqual((self.base / "nuovi" / "verbale.pdf").read_bytes(), b"%PDF-1")
        self.assertEqual((self.base / "nuovi" / "verbale (2).pdf").read_bytes(), b"%PDF-2")

    def test_errore_imprevisto_senza_nomi(self):
        vecchio = ds.importa

        def rotto(base, cartella):
            raise OSError("File name too long: Cliente Rossi.pdf")
        ds.importa = rotto
        try:
            out, r = self.uscita(ds.main, ["importa", "--dir", str(self.base), "--cartella", str(self.cart)])
        finally:
            ds.importa = vecchio
        self.assertEqual(r, 1)
        self.assertNotIn("Rossi", out)
        self.assertIn("OSError", out)

    def test_si_cancellano_solo_i_documenti_dello_studio(self):
        import fonti
        db = bdf.apri_db(self.base)
        did = fonti._inserisci(db, "circolare", "Circolare 3/E", "", "2026-01-01", "https://x/3", None, "AdE",
                               [("p", "testo della circolare")])
        db.execute("CREATE TABLE IF NOT EXISTS documenti_studio(nome TEXT PRIMARY KEY, impronta TEXT, doc_id INTEGER)")
        db.execute("INSERT INTO documenti_studio VALUES ('vecchio.txt','x',?)", (did,))  # id riusato da un altro atto
        db.commit()
        db.close()
        ds.importa(self.base, self.cart)
        db = bdf.apri_db(self.base)
        n = db.execute("SELECT COUNT(*) FROM frammenti WHERE doc_id=?", (did,)).fetchone()[0]
        db.close()
        self.assertGreater(n, 0)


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
            v = self.chiavi[unquote(percorso.rsplit("/values/", 1)[1])][1]
            if isinstance(v, Exception):
                raise v
            return v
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
