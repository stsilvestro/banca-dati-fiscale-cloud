"""Prove dei file dei codici tributo per il connettore MCP (scripts/mcp_indice.py, funzione codici_connettore).

Uso: python -m unittest scripts.test_mcp_codici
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


DATI = {
    "agg": "2026-12-25", "n": 2,
    "atti": {"d64": ["46", "2026-11-23", "https://esempio.it/r46", "Istituzione dei codici tributo per l'IRAP"],
             "d10": ["12", "2016-12-01", "https://esempio.it/r12", "Soppressione del codice 111E"]},
    "codici": [
        ["111E", "Ritenute IRPEF enti pubblici", [["d10", "Ritenute IRPEF"]],
         [["ep", "", "D", "Ritenute IRPEF enti pubblici", "dal 1° gennaio 2017 soppresso e confluito nel codice tributo 100E"]]],
        ["3800", "IRAP saldo", [["d64", "IRAP – saldo"]],
         [["erel", "Erario", "D", "IRAP saldo"], ["elide", "Erario", "D", "Imposta regionale sulle attività produttive saldo"]]],
        ["9999", "Solo nelle risoluzioni", [["d64", "Solo nelle risoluzioni"]], []],
        ["COLL", "Versamento collettivo", [], [["ep", "", "D", "Versamento collettivo"]]],
    ] + [[f"R{i:03d}", f"Codice di prova numero {i}", [["d64", ""]] * 30 if i == 0 else [], []] for i in range(3)],
    "senza": [],
    "tabelle": {"erel": {"nome": "Codici tributo erariali e regionali", "modello": "F24", "url": "https://x/erel.xlsx",
                         "pagina": "https://x/erel", "data": "2026-11-24", "letta": "2026-12-25", "n": 1},
                "ep": {"nome": "Codici tributo F24 EP", "url": "https://x/ep.pdf", "pagina": "https://x/ep",
                       "data": "2026-10-01", "letta": "2026-12-25", "n": 1}},
}


class CodiciConnettore(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.arch, self.out = Path(self.tmp.name) / "arch", Path(self.tmp.name) / "out"
        self.arch.mkdir()
        self.out.mkdir()

    def tearDown(self):
        self.tmp.cleanup()

    def _leggi(self, rel):
        return json.loads((self.out / "ct" / rel).read_text(encoding="utf-8"))

    def _voce(self, codice):
        return self._leggi(f"c/{mi.fnv(codice) % mi.NCT:02d}.json")[codice]

    def test_senza_file_non_scrive_nulla(self):
        self.assertIsNone(mi.codici_connettore(self.arch, self.out))
        self.assertFalse((self.out / "ct").exists())

    def test_info_con_tabelle_e_modelli(self):
        _scrivi_gz(self.arch / "codici_tributo.json.gz.txt", DATI)
        self.assertEqual(mi.codici_connettore(self.arch, self.out), 7)
        info = self._leggi("info.json")
        self.assertEqual(info["agg"], "2026-12-25")
        self.assertEqual(info["codici"], 7)
        self.assertEqual(info["lettere"], ["COLL"])  # codici di sole lettere: la ricerca sa che «COLL» è un codice e «IRAP» no
        self.assertEqual(info["pezzi"], [mi.NCT, mi.NCI, mi.NCN])
        self.assertEqual(info["tabelle"]["erel"]["modello"], "F24")
        self.assertEqual(info["tabelle"]["ep"]["modello"], "F24 EP")  # dal file manca: si usa quello predefinito
        self.assertEqual(info["tabelle"]["ep"]["data"], "2026-10-01")
        self.assertNotIn("url", info["tabelle"]["ep"])

    def test_voce_con_nota_e_risoluzioni(self):
        _scrivi_gz(self.arch / "codici_tributo.json.gz.txt", DATI)
        mi.codici_connettore(self.arch, self.out)
        v = self._voce("111E")
        self.assertEqual(v["n"], "Ritenute IRPEF enti pubblici")
        self.assertEqual(v["u"][0][0], "ep")
        self.assertIn("soppresso e confluito", v["u"][0][4])
        self.assertEqual(v["r"][0], ["d10", "12", "2016-12-01", "Soppressione del codice 111E", "https://esempio.it/r12", "Ritenute IRPEF"])
        self.assertEqual(v["rt"], 1)

    def test_risoluzioni_al_massimo_dieci(self):
        _scrivi_gz(self.arch / "codici_tributo.json.gz.txt", DATI)
        mi.codici_connettore(self.arch, self.out)
        v = self._voce("R000")
        self.assertEqual(len(v["r"]), mi.MAX_RIS)
        self.assertEqual(v["rt"], 30)

    def test_indice_delle_parole(self):
        _scrivi_gz(self.arch / "codici_tributo.json.gz.txt", DATI)
        mi.codici_connettore(self.arch, self.out)

        def post(w):
            return self._leggi(f"i/{mi.fnv(w) % mi.NCI:04d}.json").get(w, [])
        irap = dict(x.split(",") for x in post("irap"))
        self.assertIn("3800", irap)
        self.assertEqual(int(irap["3800"]), 3)        # nel nome principale
        attiv = dict(x.split(",") for x in post("attivit"))  # «attività» senza accento e troncata a 7
        self.assertEqual(int(attiv["3800"]), 1)       # solo in un'altra descrizione ufficiale
        self.assertIn("9999", dict(x.split(",") for x in post("risoluz")))


    def test_parole_troppo_comuni_escluse(self):
        _scrivi_gz(self.arch / "codici_tributo.json.gz.txt", DATI)
        mi.codici_connettore(self.arch, self.out)
        # «codice» è nella denominazione di 3 codici su 7: oltre un quarto, non aiuta a cercare
        self.assertNotIn("codice", self._leggi(f"i/{mi.fnv('codice') % mi.NCI:04d}.json"))
        self.assertIn("irap", self._leggi(f"i/{mi.fnv('irap') % mi.NCI:04d}.json"))

    def test_elenco_breve_per_i_risultati(self):
        _scrivi_gz(self.arch / "codici_tributo.json.gz.txt", DATI)
        mi.codici_connettore(self.arch, self.out)

        def breve(c):
            return self._leggi(f"n/{mi.fnv(c) % mi.NCN:02d}.json")[c]
        self.assertEqual(breve("3800"), ["IRAP saldo", ["F24", "F24 ELIDE"]])
        self.assertEqual(breve("111E"), ["Ritenute IRPEF enti pubblici", ["F24 EP"]])
        self.assertEqual(breve("9999"), ["Solo nelle risoluzioni", []])


if __name__ == "__main__":
    unittest.main()
