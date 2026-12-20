"""Prove delle tabelle dei calcoli dello studio (indici ISTAT FOI senza tabacchi).

Lancio: python -X utf8 -m unittest scripts.test_tabelle_calcoli -v   (dalla radice del repository)
"""
import datetime
import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from tabelle_calcoli import leggi_csv, main, unisci_basi  # noqa: E402

CAMPIONI = Path(__file__).parent / "test_dati" / "istat"
OGGI = datetime.date(2026, 12, 20)


def campione(nome: str) -> str:
    return (CAMPIONI / nome).read_text(encoding="utf-8")


class Lettura(unittest.TestCase):
    def test_leggi_csv(self):
        v = leggi_csv(campione("foi_b2025.csv"))
        # solo la serie senza tabacchi (00ST), Italia, variazione tendenziale (misura 7)
        self.assertEqual(v["101"]["2026-01"], 0.8)
        self.assertEqual(v["101"]["2026-10"], 5.4)   # 5,2 è l'indice generale con i tabacchi
        self.assertEqual(v["101"]["2026-11"], 5.2)
        self.assertEqual(v["55"]["2025-12"], 1.1)
        self.assertEqual(v["55"]["2025-11"], 1.0)    # 1,1 è l'indice generale con i tabacchi
        self.assertEqual(len(v["101"]), 11)

    def test_leggi_csv_base_2015(self):
        # storico in base 2015 dallo stesso flusso: uguale al flusso 169_745 (base 2015), verificato in cloud
        v = leggi_csv(campione("foi_b2015.csv"))
        self.assertEqual(set(v), {"55"})
        self.assertEqual(v["55"]["2019-05"], 0.7)
        self.assertEqual(v["55"]["2016-01"], 0.3)
        self.assertEqual(v["55"]["2024-12"], 1.1)

    def test_leggi_csv_vuoto(self):
        self.assertEqual(leggi_csv(""), {})

    def test_unione_basi(self):
        per_tipo = {"55": {"2025-11": 1.0, "2025-12": 1.1, "2026-01": 9.9},
                    "101": {"2026-01": 0.8, "2026-02": 1.1}}
        self.assertEqual(unisci_basi(per_tipo),
                         {"2025-11": 1.0, "2025-12": 1.1, "2026-01": 0.8, "2026-02": 1.1})


def finto(risposte):
    def scarica(url):
        for chiave, testo in risposte.items():
            if chiave in url:
                if isinstance(testo, Exception):
                    raise testo
                return testo
        raise RuntimeError("404 " + url)
    return scarica


class Main(unittest.TestCase):
    def test_scrive_tabella(self):
        with tempfile.TemporaryDirectory() as d:
            out = io.StringIO()
            with redirect_stdout(out):
                rc = main([d], scarica=finto({"FOI1B2025_1": campione("foi_b2025.csv")}), oggi=OGGI)
            self.assertEqual(rc, 0)
            t = json.loads((Path(d) / "tabelle_calcoli.json").read_text(encoding="utf-8"))
            self.assertEqual(t["aggiornato"], "2026-12-20")
            self.assertEqual(t["foi"]["ultimo"], "2026-11")
            self.assertEqual(t["foi"]["var12"]["2026-10"], 5.4)
            self.assertEqual(t["foi"]["var12"]["2025-12"], 1.1)
            self.assertIn("senza tabacchi", t["foi"]["fonte"])
            self.assertTrue(t["foi"]["url"].startswith("https://"))

    def test_precedente_se_errore(self):
        with tempfile.TemporaryDirectory() as d:
            prec = Path(d) / "prec.json"
            vecchio = {"aggiornato": "2026-11-30", "foi": {"fonte": "x", "url": "https://x", "aggiornato": "2026-11-30",
                                                          "ultimo": "2026-10", "var12": {"2026-10": 5.4}}}
            prec.write_text(json.dumps(vecchio), encoding="utf-8")
            out = io.StringIO()
            with redirect_stdout(out):
                rc = main([str(Path(d) / "esce"), "--precedente", str(prec)],
                          scarica=finto({"ISTAT": RuntimeError("timeout")}), oggi=OGGI)
            self.assertEqual(rc, 0)
            self.assertEqual(json.loads((Path(d) / "esce" / "tabelle_calcoli.json").read_text(encoding="utf-8")), vecchio)
            self.assertIn("::warning::", out.getvalue())

    def test_nessun_file_se_vuoto(self):
        with tempfile.TemporaryDirectory() as d:
            out = io.StringIO()
            with redirect_stdout(out):
                rc = main([d], scarica=finto({}), oggi=OGGI)
            self.assertEqual(rc, 0)
            self.assertFalse((Path(d) / "tabelle_calcoli.json").exists())
            self.assertIn("::warning::", out.getvalue())

    def test_unione_con_precedente(self):
        # se l'ISTAT risponde ma con meno mesi, i mesi già noti restano (i nuovi valori vincono)
        with tempfile.TemporaryDirectory() as d:
            prec = Path(d) / "prec.json"
            prec.write_text(json.dumps({"aggiornato": "2026-11-30", "foi": {"var12": {"2019-05": 0.8, "2026-10": 9.9}}}),
                            encoding="utf-8")
            with redirect_stdout(io.StringIO()):
                main([d, "--precedente", str(prec)], scarica=finto({"FOI1B2025_1": campione("foi_b2025.csv")}), oggi=OGGI)
            v = json.loads((Path(d) / "tabelle_calcoli.json").read_text(encoding="utf-8"))["foi"]["var12"]
            self.assertEqual(v["2019-05"], 0.8)
            self.assertEqual(v["2026-10"], 5.4)


if __name__ == "__main__":
    unittest.main()
