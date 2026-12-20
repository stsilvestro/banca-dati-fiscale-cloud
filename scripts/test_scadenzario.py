"""Prove dello scaricamento dello Scadenzario dell'Agenzia delle Entrate.

Lancio: python -m unittest scripts.test_scadenzario -v   (dalla radice del repository)
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from scadenzario import (  # noqa: E402
    leggi_giorno, leggi_mese, leggi_mesi_pubblicati, leggi_scheda, materia,
    pulisci, tipo_adempimento, unisci_voci_giorno,
)

CAMPIONI = Path(__file__).parent / "test_dati" / "scadenzario"


def campione(nome: str) -> str:
    return (CAMPIONI / nome).read_text(encoding="utf-8")


class Lettura(unittest.TestCase):
    def test_leggi_mese(self):
        g = leggi_mese(campione("mese_2026-12.html"))
        self.assertIn("2026-12-16", g)
        self.assertTrue(g["2026-12-16"].startswith("a1:8|a10:16|"))
        self.assertEqual(g["2026-12-16"].count("|"), 8)

    def test_leggi_mese_tipologie_non_a(self):  # es. 15-01-2027: solo «Comunicazioni», tipologia=c1
        t = ('<a href="main.php?op=2&amp;entroil=15-01-2027&amp;vista=0">15</a>'
             '<li><a href="main.php?op=3&amp;entroil=15-01-2027&amp;tipologia=c1&amp;vista=0">Comunicazioni (2)</a> </li>')
        self.assertEqual(leggi_mese(t), {"2027-01-15": "c1:2"})

    def test_leggi_mesi_pubblicati(self):
        mesi = leggi_mesi_pubblicati(campione("mese_2026-12.html"))
        self.assertEqual(mesi[-1], "2027-01")
        self.assertIn("2026-12", mesi)
        self.assertEqual(mesi, sorted(mesi))

    def test_leggi_giorno(self):
        voci, pagine = leggi_giorno(campione("giorno_16-12-2026_p1.html"))
        self.assertEqual(pagine, 14)
        self.assertEqual(len(voci), 2)
        self.assertEqual(voci[1]["k"], "1-10863-507")
        self.assertEqual(voci[1]["tp"], "Imposte sostitutive")
        self.assertIn("produttività", voci[1]["t"])
        self.assertIn("produttività", voci[1]["s"])

    def test_giorno_senza_paginazione(self):
        self.assertEqual(leggi_giorno("<html><body></body></html>"), ([], 1))

    def test_giorno_doppioni(self):  # stessa k in due pagine: tenuta una volta, tipologie unite
        a = {"k": "1-2-3", "t": "X", "tp": "ritenute", "s": ""}
        b = dict(a, tp="Imposte sostitutive")
        self.assertEqual(unisci_voci_giorno([[a], [b]]),
                         [dict(a, tp=["ritenute", "Imposte sostitutive"])])

    def test_leggi_scheda(self):
        self.assertEqual(leggi_scheda(campione("scheda_1-10863-507.html")), "BCDEFG")

    def test_scheda_senza_categorie(self):
        self.assertEqual(leggi_scheda("<p>niente</p>"), "")

    def test_materia(self):
        self.assertEqual(materia(["Iva"]), "iva")
        self.assertEqual(materia(["Imposte sostitutive", "ritenute"]), "lav")  # priorità lav > iva > loc > red > alt
        self.assertEqual(materia(["Imposta di bollo"]), "alt")
        self.assertEqual(materia(["tipologia nuova"]), "alt")
        self.assertEqual(materia(["Irpef", "Imposta di registro"]), "loc")

    def test_tipo_adempimento(self):
        self.assertEqual(tipo_adempimento("Regime forfetario agevolato: versamento imposta sostitutiva"), "V")
        self.assertEqual(tipo_adempimento("Presentazione della dichiarazione IVA"), "D")
        self.assertEqual(tipo_adempimento("Comunicazione dei dati delle liquidazioni periodiche"), "C")
        self.assertEqual(tipo_adempimento("Richiesta di rimborso"), "I")
        self.assertEqual(tipo_adempimento("Adeguamento del registro"), "X")

    def test_pulisci_testo(self):
        self.assertEqual(pulisci("produttivit&agrave;,  <b>qualit&agrave;</b>"), "produttività, qualità")
        self.assertEqual(pulisci("l&#146;anno &quot;x&quot;"), "l’anno \"x\"")


if __name__ == "__main__":
    unittest.main()
