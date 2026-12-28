"""Prove del file dei bandi per il connettore MCP (scripts/mcp_indice.py, funzione bandi_connettore).

Uso: python -m unittest scripts.test_mcp_bandi
"""
import base64
import gzip
import json
import tempfile
import unittest
from pathlib import Path

from scripts import mcp_indice as mi


def _scrivi_gz(p: Path, d):
    p.write_text(base64.b64encode(gzip.compress(json.dumps(d, ensure_ascii=False).encode())).decode())


def _bando(i, **k):
    return {"id": str(i), "t": f"Bando di prova {i}", "e": "Ente finto", "r": ["Campania"]} | k


DATI = {
    "aggiornato": "18/12/2026", "fonte": "Fonte di prova",
    "bandi": [
        _bando(1, dc="2026-12-27"),                      # chiuso ieri: fuori
        _bando(2, dc="2026-12-28"),                      # scade oggi: dentro
        _bando(3, dc=""),                                # senza scadenza: dentro
        _bando(4, da="2027-02-01", dc="2027-03-01"),     # apre in futuro: dentro
        _bando(5),                                       # nessuna data: dentro
        _bando(6, d="Descrizione lunga", ob=["x"], set=["y"], amb=["z"], smin=10, dc="2027-01-31",
               at=["47.71"], c=["Napoli"], loc=1, amin=1500, amax=9000, lp="https://esempio.it/domanda",
               l="https://esempio.it/bando", f=["Contributo"], dim=["Microimpresa"], sog=["Impresa"]),
    ],
}


class BandiConnettore(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.arch, self.out = Path(self.tmp.name) / "arch", Path(self.tmp.name) / "out"
        self.arch.mkdir()
        self.out.mkdir()

    def tearDown(self):
        self.tmp.cleanup()

    def _scrivi_e_leggi(self):
        n = mi.bandi_connettore(self.arch, self.out, "2026-12-28")
        testo = (self.out / "bandi.json").read_text(encoding="utf-8")
        return n, testo, json.loads(testo)

    def test_solo_aperti_e_futuri(self):
        _scrivi_gz(self.arch / "bandi.json.gz.txt", DATI)
        n, _, d = self._scrivi_e_leggi()
        ids = [b["id"] for b in d["bandi"]]
        self.assertEqual(ids, ["2", "3", "4", "5", "6"])
        self.assertEqual(n, 5)
        self.assertEqual(d["n"], 5)
        self.assertEqual(d["oggi"], "2026-12-28")
        self.assertEqual(d["aggiornato"], "18/12/2026")
        self.assertEqual(d["fonte"], "Fonte di prova")

    def test_campi_ridotti(self):
        _scrivi_gz(self.arch / "bandi.json.gz.txt", DATI)
        _, _, d = self._scrivi_e_leggi()
        b = next(x for x in d["bandi"] if x["id"] == "6")
        for k in ("d", "ob", "set", "amb", "smin"):
            self.assertNotIn(k, b)
        self.assertEqual(b["at"], ["47.71"])
        self.assertEqual(b["c"], ["Napoli"])
        self.assertEqual(b["loc"], 1)
        self.assertEqual(b["amin"], 1500)
        self.assertEqual(b["lp"], "https://esempio.it/domanda")

    def test_n_in_testa(self):
        _scrivi_gz(self.arch / "bandi.json.gz.txt", DATI)
        _, testo, _ = self._scrivi_e_leggi()
        self.assertTrue(testo.startswith('{"n":'), testo[:40])

    def test_versione_pronta_per_la_risposta(self):
        _scrivi_gz(self.arch / "bandi.json.gz.txt", DATI)
        _, testo, _ = self._scrivi_e_leggi()
        rpc = (self.out / "bandi.rpc.txt").read_text(encoding="utf-8")
        self.assertEqual(json.loads('"' + rpc + '"'), testo)

    def test_file_mancante(self):
        self.assertIsNone(mi.bandi_connettore(self.arch, self.out, "2026-12-28"))
        self.assertFalse((self.out / "bandi.json").exists())
        self.assertFalse((self.out / "bandi.rpc.txt").exists())


if __name__ == "__main__":
    unittest.main()
