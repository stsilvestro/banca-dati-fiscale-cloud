"""Prove dello scaricamento dello Scadenzario dell'Agenzia delle Entrate.

Lancio: python -m unittest scripts.test_scadenzario -v   (dalla radice del repository)
"""
import base64
import datetime
import gzip
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from scadenzario import (  # noqa: E402
    aggiorna, main, leggi_giorno, leggi_mese, leggi_mesi_pubblicati, leggi_scheda, materia,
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


OGGI = datetime.date(2026, 12, 20)
VUOTA = "<html><body></body></html>"


class Finto:
    """Finto sito dell'Agenzia: restituisce i campioni e conta le richieste."""

    def __init__(self, extra=None, errore=False):
        self.chiamate = []
        self.errore = errore
        self.pagine = {
            "?mesesel=12-2026&vista=0": campione("mese_2026-12.html"),
            "npag=1&op=2&entroil=16-12-2026": campione("giorno_16-12-2026_p1.html"),
            "op=4&chi=1&cosa=10863&come=507": campione("scheda_1-10863-507.html"),
        }
        self.pagine.update(extra or {})

    def __call__(self, url):
        self.chiamate.append(url)
        if self.errore:
            raise RuntimeError("non raggiungibile")
        for chiave, testo in self.pagine.items():
            if chiave in url:
                return testo
        return VUOTA

    def giorno(self, gg_mm_aaaa):
        return [u for u in self.chiamate if "op=2&entroil=" + gg_mm_aaaa in u]


def voce(d, k="9-9-9", t="Vecchia voce"):
    return {"d": d, "k": k, "t": t, "tp": ["Iva"], "m": "iva", "a": "V", "c": "B", "s": ""}


FIRMA_16 = "a1:8|a10:16|a12:26|a13:4|a14:30|a2:17|a3:8|a4:6|a9:17"


class Scaricamento(unittest.TestCase):
    def test_primo_giro(self):
        dati, avvisi = aggiorna(None, Finto(), OGGI, scadenza=float("inf"), pausa=0)
        del16 = [v for v in dati["voci"] if v["d"] == "2026-12-16"]
        self.assertEqual({v["k"] for v in del16}, {"4077-10732-507", "1-10863-507"})
        v = next(v for v in del16 if v["k"] == "1-10863-507")
        self.assertEqual((v["m"], v["a"], v["c"]), ("red", "V", "BCDEFG"))
        self.assertEqual(v["tp"], ["Imposte sostitutive"])
        self.assertEqual(dati["giorni"]["2026-12-16"], FIRMA_16)
        self.assertEqual(dati["schede"]["1-10863-507"], "BCDEFG")
        self.assertEqual(dati["ultimo_mese"], "2027-01")
        self.assertEqual(dati["aggiornato"], "2026-12-20")
        self.assertIn("Agenzia delle Entrate", dati["fonte"])

    def test_giorno_invariato_non_riscarica(self):
        prec = {"voci": [voce("2026-12-16")], "giorni": {"2026-12-16": FIRMA_16},
                "schede": {"9-9-9": "B"}, "mesi": ["2026-12"]}
        finto = Finto()
        dati, _ = aggiorna(prec, finto, OGGI, scadenza=float("inf"), pausa=0)
        self.assertEqual(finto.giorno("16-12-2026"), [])
        self.assertIn(voce("2026-12-16"), dati["voci"])

    def test_giorno_vuoto_tiene_precedente(self):
        prec = {"voci": [voce("2026-12-16")], "giorni": {"2026-12-16": "vecchia"},
                "schede": {"9-9-9": "B"}, "mesi": ["2026-12"]}
        finto = Finto({"npag=1&op=2&entroil=16-12-2026": VUOTA})
        dati, avvisi = aggiorna(prec, finto, OGGI, scadenza=float("inf"), pausa=0)
        self.assertIn(voce("2026-12-16"), dati["voci"])
        self.assertEqual(dati["giorni"]["2026-12-16"], "vecchia")
        self.assertIn("giorno 2026-12-16: nessuna voce letta", avvisi)

    def test_tempo_finito(self):
        prec = {"voci": [voce("2026-12-16")], "giorni": {"2026-12-16": "vecchia"},
                "schede": {"9-9-9": "B"}, "mesi": ["2026-12"], "ultimo_mese": "2026-12"}
        dati, _ = aggiorna(prec, Finto(), OGGI, scadenza=0, pausa=0)
        self.assertEqual(dati["voci"], [voce("2026-12-16")])
        self.assertEqual(dati["giorni"]["2026-12-16"], "vecchia")
        self.assertEqual(dati["ultimo_mese"], "2027-01")

    def test_agenzia_non_risponde(self):
        prec = {"voci": [voce("2026-12-16")], "giorni": {}, "schede": {}, "mesi": ["2026-12"]}
        dati, avvisi = aggiorna(prec, Finto(errore=True), OGGI, scadenza=float("inf"), pausa=0)
        self.assertIs(dati, prec)
        self.assertIn("Scadenzario dell'Agenzia non raggiungibile", avvisi)
        dati, _ = aggiorna(None, Finto(errore=True), OGGI, scadenza=float("inf"), pausa=0)
        self.assertIsNone(dati)

    def test_mesi_vecchi_tolti(self):
        prec = {"voci": [voce("2025-11-17", "1-1-1"), voce("2025-12-16", "2-2-2")],
                "giorni": {"2025-11-17": "x", "2025-12-16": "y"}, "schede": {"1-1-1": "B", "2-2-2": "B"},
                "mesi": ["2025-11", "2025-12"]}
        dati, _ = aggiorna(prec, Finto(), OGGI, scadenza=float("inf"), pausa=0)
        date = {v["d"] for v in dati["voci"]}
        self.assertNotIn("2025-11-17", date)
        self.assertIn("2025-12-16", date)
        self.assertNotIn("2025-11", dati["mesi"])
        self.assertIn("2025-12", dati["mesi"])

    def test_mese_vuoto_tiene_precedente(self):  # pagina del mese senza giorni: errore, non si cancella niente
        prec = {"voci": [voce("2027-01-18")], "giorni": {"2027-01-18": "x"}, "schede": {"9-9-9": "B"},
                "mesi": ["2027-01"]}
        dati, avvisi = aggiorna(prec, Finto(), OGGI, scadenza=float("inf"), pausa=0)
        self.assertIn(voce("2027-01-18"), dati["voci"])
        self.assertTrue(any("2027-01" in a for a in avvisi))

    def test_mese_con_giorno_non_letto_non_e_pubblicato(self):  # il 28/12 del campione risulta vuoto
        dati, _ = aggiorna(None, Finto(), OGGI, scadenza=float("inf"), pausa=0)
        self.assertNotIn("2026-12", dati["mesi"])
        pagina_28 = campione("giorno_16-12-2026_p1.html").replace("16-12-2026", "28-12-2026")
        dati, _ = aggiorna(None, Finto({"npag=1&op=2&entroil=28-12-2026": pagina_28}), OGGI,
                           scadenza=float("inf"), pausa=0)
        self.assertIn("2026-12", dati["mesi"])

    def test_file_compresso(self):
        with tempfile.TemporaryDirectory() as cartella:
            esito = main([cartella, "--minuti", "1"], scarica=Finto(), pausa=0, oggi=OGGI)
            self.assertEqual(esito, 0)
            raw = (Path(cartella) / "scadenzario.json.gz.txt").read_bytes()
            dati = json.loads(gzip.decompress(base64.b64decode(raw)))
            self.assertTrue(any(v["k"] == "1-10863-507" for v in dati["voci"]))
            # rilancio con il file appena scritto come precedente: il 16 non si riscarica
            finto = Finto()
            main([cartella, "--precedente", str(Path(cartella) / "scadenzario.json.gz.txt")],
                 scarica=finto, pausa=0, oggi=OGGI)
            self.assertEqual(finto.giorno("16-12-2026"), [])

    def test_main_senza_rete_esce_zero(self):
        with tempfile.TemporaryDirectory() as cartella:
            self.assertEqual(main([cartella], scarica=Finto(errore=True), pausa=0, oggi=OGGI), 0)
            self.assertFalse((Path(cartella) / "scadenzario.json.gz.txt").exists())


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--campione":
        # file di prova per l'anteprima della pagina: mai nel commit
        pagina_28 = campione("giorno_16-12-2026_p1.html").replace("16-12-2026", "28-12-2026")
        main([sys.argv[2], "--minuti", "1"], scarica=Finto({"npag=1&op=2&entroil=28-12-2026": pagina_28}),
             pausa=0, oggi=OGGI)
    else:
        unittest.main()
