"""Prove dell'elenco dei codici tributo F24 ricavato dalle risoluzioni dell'archivio.

Lancio: python -m unittest scripts.test_codici_tributo -v   (dalla radice del repository)
"""
import base64
import gzip
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from codici_tributo import codici_del_testo, costruisci, main  # noqa: E402


def scrivi(p: Path, dati) -> None:
    p.write_bytes(base64.b64encode(gzip.compress(json.dumps(dati, ensure_ascii=False).encode("utf-8"))))


def leggi(p: Path):
    return json.loads(gzip.decompress(base64.b64decode(p.read_bytes())).decode("utf-8"))


class Testo(unittest.TestCase):
    def test_elenco_con_trattino_e_codici_vicini(self):
        t = ("Si istituiscono i seguenti codici tributo: “6830” – “Credito d’imposta per le imprese "
             "energivore – art. 1 DL n. 4/2022”; “6831” – “Credito d’imposta per le imprese gasivore”.")
        d = codici_del_testo(t)
        self.assertEqual(d["6830"], "Credito d’imposta per le imprese energivore – art. 1 DL n. 4/2022")
        self.assertEqual(d["6831"], "Credito d’imposta per le imprese gasivore")

    def test_denominato_su_piu_righe(self):
        t = "è istituito il codice tributo\n“PF11” denominato “Imposta sostitutiva\nsui premi di produttività”."
        self.assertEqual(codici_del_testo(t)["PF11"], "Imposta sostitutiva sui premi di produttività")

    def test_tabella_senza_virgolette_di_chiusura(self):
        t = ("Tipo Modello Codici tributo\nF24 “994I”\nART. 36-BIS D.P.R. 600/73 – Imposta sostitutiva – IMPOSTA\n"
             "1069 F24 “995I”\nART. 36-BIS D.P.R. 600/73 – Imposta sostitutiva – INTERESSI\n"
             "Divisione Servizi\n______________\nDirezione Centrale Servizi")
        d = codici_del_testo(t)
        self.assertEqual(d["994I"], "ART. 36-BIS D.P.R. 600/73 – Imposta sostitutiva – IMPOSTA")
        self.assertEqual(d["995I"], "ART. 36-BIS D.P.R. 600/73 – Imposta sostitutiva – INTERESSI")

    def test_citazione_non_e_definizione(self):
        t = "solo per i codici tributo “973I”, “974I” e “975I” nel campo anno va indicato “2025”."
        self.assertEqual(codici_del_testo(t), {})

    def test_codice_di_sole_lettere_dopo_codice_tributo(self):
        t = "è stato istituito il codice tributo “NRPP” denominato “Imposta sostitutiva neo residenti”. Imposta “IRAP” – “non è un codice”."
        self.assertEqual(codici_del_testo(t), {"NRPP": "Imposta sostitutiva neo residenti"})

    def test_tabella_seguita_da_istruzioni(self):
        t = ("Tipo Modello Codici tributo F24 “A502” Addizionale erariale – Interessi – ATTO DI ACCERTAMENTO. "
             "In sede di compilazione del modello F24 sono indicati i dati.")
        self.assertEqual(codici_del_testo(t)["A502"], "Addizionale erariale – Interessi – ATTO DI ACCERTAMENTO")

    def test_tabella_con_segni_spuri(self):
        t = "F24 “998I” ART. 36-BIS – INTERESSI F24 “999I” H ” ART. 36-BIS – SANZIONI"
        self.assertEqual(codici_del_testo(t)["999I"], "ART. 36-BIS – SANZIONI")

    def test_sole_lettere_con_denominato(self):
        t = "è istituito il codice “TEFA” denominato “Tributo per l’esercizio delle funzioni ambientali”."
        self.assertEqual(codici_del_testo(t)["TEFA"], "Tributo per l’esercizio delle funzioni ambientali")

    def test_frase_dopo_il_codice_non_e_denominazione(self):
        t = "codice “1673”. La legge 28 dicembre 2015, n. 208, ha introdotto un regime. “1674” La legge di bilancio prevede"
        self.assertEqual(codici_del_testo(t), {})

    def test_denominazione_si_ferma_alla_frase_successiva(self):
        t = "F24 “1702” Imposta sostitutiva – art. 1, comma 398. Il comma 398 del citato articolo prevede che il sostituto compensi."
        self.assertEqual(codici_del_testo(t)["1702"], "Imposta sostitutiva – art. 1, comma 398")

    def test_oggetto_seguito_dal_testo(self):
        t = ("OGGETTO: Ridenominazione del codice tributo “1908” – Imposta sostitutiva – legge n. 208 "
             "Con risoluzioni nn. 287/E e 115/E sono stati istituiti i codici tributo.")
        self.assertEqual(codici_del_testo(t)["1908"], "Imposta sostitutiva – legge n. 208")

    def test_rata_0101_non_e_un_codice(self):
        t = "nel campo rateazione “0101” – “prima rata” e codice “1990” denominato “Interessi”."
        self.assertEqual(codici_del_testo(t), {"1990": "Interessi"})

    def test_descrizione_lunga_tagliata(self):
        lunga = "Credito d’imposta " + "per investimenti " * 60
        d = codici_del_testo(f"il codice “6999” denominato “{lunga.strip()}”.")
        self.assertLessEqual(len(d["6999"]), 701)
        self.assertTrue(d["6999"].endswith("…"))


ATTI = [
    {"id": "d1", "fonte": "ade", "tipo": "Risoluzione", "num": "49", "data": "2025-09-17", "k": 0, "url": "https://ade/49",
     "titolo": "Soppressione dei codici tributo “1632” e “162E” per l’utilizzo in compensazione", "sintesi": ""},
    {"id": "d2", "fonte": "ade", "tipo": "Risoluzione", "num": "13", "data": "2015-02-10", "k": 0, "url": "https://ade/13",
     "titolo": "Istituzione del codice tributo per l’utilizzo del credito per famiglie numerose", "sintesi": ""},
    {"id": "d3", "fonte": "ade", "tipo": "Risoluzione", "num": "3", "data": "2025-01-13", "k": 1, "url": "https://ade/3",
     "titolo": "Soppressione dei codici tributo “6787” e “6788”", "sintesi": ""},
    {"id": "d4", "fonte": "ade", "tipo": "Risoluzione", "num": "7", "data": "2020-01-01", "k": 1, "url": "https://ade/7",
     "titolo": "Istituzione dei codici tributo per altro", "sintesi": ""},
    {"id": "d5", "fonte": "ade", "tipo": "Circolare", "num": "1", "data": "2020-01-01", "k": 1, "url": "",
     "titolo": "Circolare che non parla di versamenti", "sintesi": ""},
    {"id": "d6", "fonte": "ade", "tipo": "Risoluzione", "num": "9", "data": "2023-03-01", "k": 1, "url": "https://ade/9",
     "titolo": "Istituzione del codice tributo per la compensazione", "sintesi": ""},
]
TESTI = {
    0: {"d1": [["pag. 1", "Con la presente si sopprimono i codici tributo “1632” e “162E” istituiti con risoluzione n. 13/E."]],
        "d2": [["pag. 1", "Si istituisce il codice tributo “1632” denominato “Credito per famiglie numerose”."]]},
    1: {"d3": [["pag. 1", "Si sopprimono i codici “6787” e “6788” istituiti nel 2005."]],
        "d4": [["pag. 1", "Il testo non contiene codici leggibili."]],
        "d6": [["pag. 1", "con la risoluzione n. 44/E è stato istituito il codice tributo “NRPP” per il versamento."]]},
}


class Elenco(unittest.TestCase):
    def setUp(self):
        self.dati = costruisci(ATTI, lambda a: TESTI[a["k"]][a["id"]], oggi="2026-12-24")
        self.cod = {c[0]: c for c in self.dati["codici"]}

    def test_soppressione_visibile_sotto_il_codice(self):
        rif = [r[0] for r in self.cod["1632"][2]]
        self.assertEqual(rif, ["d1", "d2"])  # la più recente prima
        self.assertEqual(self.cod["1632"][1], "Credito per famiglie numerose")

    def test_codice_solo_nel_titolo(self):
        self.assertIn("6787", self.cod)
        self.assertEqual(self.cod["6787"][1], "")
        self.assertEqual([r[0] for r in self.cod["6787"][2]], ["d3"])

    def test_codice_citato_dopo_codice_tributo(self):
        self.assertEqual([r[0] for r in self.cod["NRPP"][2]], ["d6"])

    def test_atti_e_risoluzioni_da_consultare(self):
        self.assertEqual(self.dati["atti"]["d1"], ["49", "2025-09-17", "https://ade/49", ATTI[0]["titolo"]])
        self.assertNotIn("d5", self.dati["atti"])
        self.assertEqual(self.dati["senza"], ["d4"])
        self.assertEqual(self.dati["agg"], "2026-12-24")

    def test_senza_tabelle_ufficiali_nessuna_riga_ufficiale(self):
        self.assertNotIn("tabelle", self.dati)
        self.assertEqual(self.cod["1632"][3], [])


TABELLE = {"agg": "2026-12-24", "tabelle": {
    "erel": {"nome": "Codici tributo erariali e regionali", "url": "https://ade/erel.xlsx", "data": "2026-11-24",
             "codici": [["1001", "Erario", "D", "RITENUTE SU RETRIBUZIONI"], ["NRPP", "Erario", "E", "NOME UFFICIALE NRPP"]]},
    "elide": {"nome": "F24 ELIDE", "url": "https://ade/elide.xlsx", "data": "2026-11-24",
              "codici": [["1001", "Erario", "", "RITENUTE (ELIDE)"]]}}}


class ConTabelleUfficiali(unittest.TestCase):
    def setUp(self):
        self.dati = costruisci(ATTI, lambda a: TESTI[a["k"]][a["id"]], oggi="2026-12-24", tabelle=TABELLE)
        self.cod = {c[0]: c for c in self.dati["codici"]}

    def test_codice_solo_nelle_tabelle_e_in_due_tabelle(self):
        self.assertEqual(self.cod["1001"][2], [])
        self.assertEqual([u[0] for u in self.cod["1001"][3]], ["erel", "elide"])
        self.assertEqual(self.cod["1001"][1], "RITENUTE SU RETRIBUZIONI")

    def test_nome_ufficiale_prima_delle_risoluzioni(self):
        self.assertEqual(self.cod["NRPP"][1], "NOME UFFICIALE NRPP")
        self.assertEqual([r[0] for r in self.cod["NRPP"][2]], ["d6"])

    def test_codice_assente_dalle_tabelle(self):
        self.assertEqual(self.cod["1632"][3], [])
        self.assertEqual(self.cod["1632"][1], "Credito per famiglie numerose")

    def test_f24_ordinario_prima_di_ep_e_nota_conservata(self):
        tab = {"agg": "2026-12-24", "tabelle": {
            "ep": {"nome": "F24 EP", "modello": "F24 EP", "codici": [
                ["2505", "ERARIO", "D", "BOLLO VIRTUALE - RATA (EP)", "indicare anche codice ufficio e codice atto"],
                ["111E", "ERARIO", "D", "RITENUTE SU CONGUAGLIO", "dal 1° gennaio 2017 soppresso"]]},
            "erel": {"nome": "Erariali", "modello": "F24", "codici": [["2505", "Erario", "D", "BOLLO VIRTUALE - RATA"]]},
            "inps": {"nome": "Causali INPS", "modello": "F24 sezione INPS", "codici": [["AF", "INPS", "E", "Artigiani"]]}}}
        cod = {c[0]: c for c in costruisci(ATTI, lambda a: TESTI[a["k"]][a["id"]], tabelle=tab)["codici"]}
        self.assertEqual([u[0] for u in cod["2505"][3]], ["erel", "ep"])         # prima il modello F24 ordinario
        self.assertEqual(cod["2505"][1], "BOLLO VIRTUALE - RATA")
        self.assertEqual(cod["111E"][3][0], ["ep", "ERARIO", "D", "RITENUTE SU CONGUAGLIO", "dal 1° gennaio 2017 soppresso"])
        self.assertEqual(cod["AF"][1], "Artigiani")                                 # causale INPS di 2 lettere

    def test_dati_delle_tabelle_senza_elenco(self):
        self.assertEqual(self.dati["tabelle"]["erel"], {"nome": "Codici tributo erariali e regionali",
                                                        "url": "https://ade/erel.xlsx", "data": "2026-11-24", "n": 2})


class Programma(unittest.TestCase):
    def test_main_scrive_il_file(self):
        with tempfile.TemporaryDirectory() as c:
            arch = Path(c)
            (arch / "testi").mkdir()
            scrivi(arch / "atti.json.gz.txt", ATTI)
            for k, v in TESTI.items():
                scrivi(arch / "testi" / f"{k:03d}.json.gz.txt", v)
            self.assertEqual(main([str(arch)]), 0)
            d = leggi(arch / "codici_tributo.json.gz.txt")
            self.assertIn("1632", [c[0] for c in d["codici"]])

    def test_main_usa_le_tabelle_se_ci_sono(self):
        with tempfile.TemporaryDirectory() as c:
            arch = Path(c)
            (arch / "testi").mkdir()
            scrivi(arch / "atti.json.gz.txt", ATTI)
            for k, v in TESTI.items():
                scrivi(arch / "testi" / f"{k:03d}.json.gz.txt", v)
            scrivi(arch / "tabelle_tributi.json.gz.txt", TABELLE)
            self.assertEqual(main([str(arch)]), 0)
            d = leggi(arch / "codici_tributo.json.gz.txt")
            self.assertEqual(sorted(d["tabelle"]), ["elide", "erel"])
            self.assertIn("1001", [c[0] for c in d["codici"]])

    def test_main_senza_archivio(self):
        with tempfile.TemporaryDirectory() as c:
            self.assertEqual(main([c]), 1)
            self.assertFalse((Path(c) / "codici_tributo.json.gz.txt").exists())


if __name__ == "__main__":
    unittest.main()
