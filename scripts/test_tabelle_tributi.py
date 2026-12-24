"""Prove della lettura delle tabelle ufficiali dei codici tributo dell'Agenzia delle Entrate.

Lancio: python -m unittest scripts.test_tabelle_tributi -v   (dalla radice del repository)
Nessun accesso a internet: i file dell'Agenzia sono sostituiti da piccoli esempi costruiti qui.
"""
import io
import sys
import unittest
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import tabelle_tributi as tt  # noqa: E402

ROVINATA_A = "\u00ef\u00bf\u0192\u00ef\u00be\u017d"        # «À» salvata male nei file dell'Agenzia
ROVINATO_APOS = "\u00ef\u00bf\u201a\u00ef\u00be\u2019"     # apostrofo salvato male


def xlsx(righe: list) -> bytes:
    """Piccolo file Excel: righe = liste di valori per le colonne A, B, C…; None = cella vuota chiusa (<c …/>)."""
    stringhe, xml_righe = [], []
    for n, r in enumerate(righe, 1):
        celle = []
        for i, v in enumerate(r):
            col = "ABCDEFGHIJ"[i]
            if v is None:
                celle.append(f'<c r="{col}{n}" s="3"/>')
            else:
                stringhe.append(v)
                celle.append(f'<c r="{col}{n}" t="s"><v>{len(stringhe) - 1}</v></c>')
        xml_righe.append(f'<row r="{n}">{"".join(celle)}</row>')
    esc = lambda s: s.replace("&", "&amp;").replace("<", "&lt;")  # noqa: E731
    ss = "<sst>" + "".join(f"<si><t>{esc(s)}</t></si>" for s in stringhe) + "</sst>"
    foglio = f'<worksheet><sheetData>{"".join(xml_righe)}</sheetData></worksheet>'
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("xl/sharedStrings.xml", ss)
        z.writestr("xl/worksheets/sheet1.xml", foglio)
    return b.getvalue()


EREL = xlsx([
    ["TRIBUTO", "MODALITA' DI UTILIZZO (1)", "TIPO TRIBUTO", "RIFERIMENTO TRIBUTO", "3", None, "CODICE ATTO    (5)",
     "ANNO MASSIMO DI RIFERIMENTO (6)", "DESCRIZIONE"],
    ["1999", None, None, None, "ANNO DI RIFERIMENTO  (3)"],
    ["1001", "D", "Erario", "00MM", "AAAA", None, None, "0", "RITENUTE SU RETRIBUZIONI  PENSIONI"],
    ["6830", "E", "Erario", "0000", "AAAA", None, None, "0", f"CREDITO D{ROVINATO_APOS}IMPOSTA ENERGIVORE"],
    ["1301", "D", "Regioni", "0000", "AAAA", None, None, "0", f"MENSILIT{ROVINATA_A} AGGIUNTIVE"],
    ["NOTE", "(1)", 'L\'indicazione del termine "D" nella colonna MODALITA\' DI UTILIZZO…'],
    ["ABCD", "D", "Erario", None, None, None, None, None, "riga dopo le note: non è un codice"],
])
ELIDE = xlsx([
    ["TRIBUTO", "TIPO TRIBUTO", "ANNO DI RIFERIMENTO  (1)", "CODICE UFFICIO  (2)", "CODICE ATTO    (3)",
     "ELEMENTI IDENTIFICATIVI (4)", "ANNO MASSIMO DI RIFERIMENTO (5)", "DESCRIZIONE"],
    ["1501", "Erario", "AAAA", None, None, "4 ID telematico", "1", f"IMPOSTA DI REGISTRO PER ANNUALIT{ROVINATA_A} SUCCESSIVE"],
    ["1001", "Erario", "AAAA", None, None, None, "0", "RITENUTE (anche nella tabella ELIDE)"],
])
TESTO_LOCALI = """ RATEAZIONE/
MESE RIF. (2)
T4 3918 D IMU 0000 AAAA FA 0 IMU - IMPOSTA MUNICIPALE PROPRIA PER GLI ALTRI FABBRICATI - COMUNE
T5 3926 D IMPOSTA DI SCOPO 0000 AAAA FA 0
IMPOSTA DI SCOPO PER LA REALIZZAZIONE DI OPERE PUBBLICHE,
N. 296 - RISOLUZIONE N. 156 DEL 16 APRILE 2008
T4 T2 3932 D TOSAP/COSAP FFFF AAAA FA 0 TASSA/CANONE PER L'OCCUPAZIONE TEMPORANEA
CODICE
ENTE/CODICE
COMUNE (*)
ANNO MASSIMO DI
UTILIZZO (1) TIPO TRIBUTO
(4)
ATTO (5)
T4 3944 D TARES-TARI 0000 AAAA FA 0 TARI - TASSA SUI RIFIUTI
La presenza del termine "(C)" nella colonna MODALITA' DI UTILIZZO significa che…
NOTE
T4 9999 D FINTO 0000 AAAA FA 0 dopo le note"""

PAGINA_ERARIALI = (
    '<a href="/portale/documents/20143/448357/TABELLA_EREL.24_11_2026_descrizione.xlsx/aa?t=1">per descrizione</a>'
    '<a href="/portale/documents/20143/448357/TABELLA_EREL24_11_2026_codice_tributo.xlsx/bb?t=2">per codice</a>'
    '<a href="/portale/documents/20143/448357/Tabella_TRIBUTI_36bis_36ter_tasseAuto_02_10_2026.xlsx/cc?t=3">36bis</a>'
    '<a href="/portale/documents/20143/448357/Tabella_versamenti_con_elementi_identificativi_24_11_2026_codice_tributo.xlsx/dd?t=4">elide</a>')
PAGINA_LOCALI = '<a href="/portale/documents/20143/448384/Tabella_IMU_ICI+e+altri+tributi+comunali_27_03_2026.pdf/ee?t=5">IMU</a>'
BIS36 = xlsx([
    ["TRIBUTO", "MODALITA' DI UTILIZZO (1)", "TIPO TRIBUTO", "RIFERIMENTO TRIBUTO", None, None, None, None, "DESCRIZIONE"],
    ["999I", "D", "Erario", "0000", "AAAA", None, "SI", "0", "36-BIS Imp sost SANZION"],
])


class Lettura(unittest.TestCase):
    def test_excel_colonne_note_e_celle_vuote(self):
        r = tt.leggi_xlsx(EREL)
        self.assertEqual([x[0] for x in r], ["1001", "6830", "1301"])          # niente intestazioni né righe dopo NOTE
        self.assertEqual(r[0], ["1001", "Erario", "D", "RITENUTE SU RETRIBUZIONI PENSIONI"])
        self.assertEqual(r[1][3], "CREDITO D'IMPOSTA ENERGIVORE")
        self.assertEqual(r[2][1:], ["Regioni", "D", "MENSILIT\xc0 AGGIUNTIVE"])

    def test_excel_con_colonne_diverse(self):
        r = tt.leggi_xlsx(ELIDE)
        self.assertEqual(r[0], ["1501", "Erario", "", "IMPOSTA DI REGISTRO PER ANNUALIT\xc0 SUCCESSIVE"])

    def test_excel_senza_intestazione_e_errore(self):
        with self.assertRaises(ValueError):
            tt.leggi_xlsx(xlsx([["1001", "D", "Erario"]]))

    def test_pdf_righe_su_piu_linee_e_intestazioni(self):
        r = {x[0]: x for x in tt.leggi_testo_pdf(TESTO_LOCALI.splitlines())}
        self.assertEqual(sorted(r), ["3918", "3926", "3932", "3944"])
        self.assertEqual(r["3918"][1:3], ["IMU", "D"])
        self.assertEqual(r["3926"][3], "IMPOSTA DI SCOPO PER LA REALIZZAZIONE DI OPERE PUBBLICHE, "
                                       "N. 296 - RISOLUZIONE N. 156 DEL 16 APRILE 2008")
        self.assertEqual(r["3932"][3], "TASSA/CANONE PER L'OCCUPAZIONE TEMPORANEA")   # intestazioni di pagina saltate
        self.assertEqual(r["3944"][3], "TARI - TASSA SUI RIFIUTI")                    # le note non si attaccano

    def test_ripara(self):
        self.assertEqual(tt.ripara("SOLIDARIET\u00ef\u00bf\u0192\u00ef\u00be\u017d TEMP"), "SOLIDARIET\xc0 TEMP")
        self.assertEqual(tt.ripara("CONSTATAZIONE \u00ef\u00bf\u0192\u00ef\u00be\u017d ART. 5"), "CONSTATAZIONE \u2013 ART. 5")
        self.assertEqual(tt.ripara("NONCH\u00ef\u00bf\u201a\u00ef\u00be\u0178 SU"), "NONCH\xc9 SU")
        self.assertEqual(tt.ripara("MAX 5.000\u00ef\u00bf\u0192\u00ef\u00be\u2021XVEIC"), "MAX 5.000 \u20ac XVEIC")

    def test_trattino_attaccato_e_una_a_finale(self):
        self.assertEqual(tt.ripara("Contributo solidariet\u00ef\u00bf\u201a\u00ef\u00be\u2013 temp 2023"),
                         "Contributo solidariet\xe0 temp 2023")
        self.assertEqual(tt.ripara("ZES Unica \u00ef\u00bf\u201a\u00ef\u00be\u2013 articolo 16"), "ZES Unica \u2013 articolo 16")

    def test_link_e_data(self):
        u = tt.trova_link(PAGINA_ERARIALI, tt.PAG_ERARIALI, tt.TABELLE[0][3])
        self.assertIn("TABELLA_EREL24_11_2026_codice_tributo.xlsx", u)
        self.assertTrue(u.startswith("https://www.agenziaentrate.gov.it/portale/documents/"))
        self.assertEqual(tt.data_del_link(u), "2026-11-24")
        self.assertEqual(tt.data_del_link(tt.trova_link(PAGINA_LOCALI, tt.PAG_LOCALI, tt.TABELLE[3][3])), "2026-03-27")


class Aggiornamento(unittest.TestCase):
    def scaricatore(self, rotti=(), log=None):
        def scarica(url):
            if log is not None:
                log.append(url)
            if any(r in url for r in rotti):
                raise OSError("timeout")
            if url == tt.PAG_ERARIALI:
                return PAGINA_ERARIALI.encode()
            if url == tt.PAG_LOCALI:
                return PAGINA_LOCALI.encode()
            if "EREL24" in url:
                return EREL
            if "elementi_identificativi" in url:
                return ELIDE
            if "36bis" in url:
                return BIS36
            if "Tabella_IMU" in url:
                return b"%PDF finto: lo legge leggi_pdf sostituito in setUp"
            raise AssertionError(url)
        return scarica

    def setUp(self):
        self._pdf = tt.leggi_pdf
        tt.leggi_pdf = lambda b: tt.leggi_testo_pdf(TESTO_LOCALI.splitlines())

    def tearDown(self):
        tt.leggi_pdf = self._pdf

    def test_tutte_le_tabelle(self):
        d, avvisi = tt.aggiorna(None, self.scaricatore(), "2026-12-24")
        self.assertEqual(avvisi, [])
        self.assertEqual(sorted(d["tabelle"]), ["36bis", "elide", "erel", "locali"])
        self.assertEqual(d["tabelle"]["erel"]["data"], "2026-11-24")
        self.assertEqual(len(d["tabelle"]["locali"]["codici"]), 4)

    def test_tabella_non_scaricata_resta_quella_di_ieri(self):
        ieri, _ = tt.aggiorna(None, self.scaricatore(), "2026-12-23")
        ieri["tabelle"]["erel"]["url"] = "vecchio"          # così oggi si riscaricherebbe
        oggi, avvisi = tt.aggiorna(ieri, self.scaricatore(rotti=("EREL24",)), "2026-12-24")
        self.assertEqual(len(avvisi), 1)
        self.assertEqual(oggi["tabelle"]["erel"], ieri["tabelle"]["erel"])   # anche «controllata» resta di ieri
        self.assertEqual(oggi["tabelle"]["elide"]["letta"], "2026-12-23")   # stesso link: non riletta
        self.assertEqual(oggi["tabelle"]["elide"]["controllata"], "2026-12-24")

    def test_pagina_irraggiungibile_si_prova_una_volta(self):
        ieri, _ = tt.aggiorna(None, self.scaricatore(), "2026-12-23")
        log = []
        oggi, avvisi = tt.aggiorna(ieri, self.scaricatore(rotti=("Tabella+codici+tributo+erariali",), log=log), "2026-12-24")
        self.assertEqual(log.count(tt.PAG_ERARIALI), 1)
        self.assertEqual(len(avvisi), 3)
        self.assertEqual(oggi["tabelle"]["erel"], ieri["tabelle"]["erel"])

    def test_versione_diversa_si_rilegge(self):
        ieri, _ = tt.aggiorna(None, self.scaricatore(), "2026-12-23")
        ieri["tabelle"]["erel"]["v"] = 0
        log = []
        oggi, _ = tt.aggiorna(ieri, self.scaricatore(log=log), "2026-12-24")
        self.assertEqual(oggi["tabelle"]["erel"]["letta"], "2026-12-24")
        self.assertEqual(sum("EREL24" in u for u in log), 1)

    def test_stesso_link_non_si_riscarica(self):
        ieri, _ = tt.aggiorna(None, self.scaricatore(), "2026-12-23")
        log = []
        tt.aggiorna(ieri, self.scaricatore(log=log), "2026-12-24")
        self.assertEqual(sorted(log), sorted([tt.PAG_ERARIALI, tt.PAG_LOCALI]))

    def test_troppe_righe_in_meno_si_scarta(self):
        ieri, _ = tt.aggiorna(None, self.scaricatore(), "2026-12-23")
        ieri["tabelle"]["erel"]["codici"] *= 5
        ieri["tabelle"]["erel"]["url"] = "vecchio"
        oggi, avvisi = tt.aggiorna(ieri, self.scaricatore(), "2026-12-24")
        self.assertIn("contro", avvisi[0])
        self.assertEqual(len(oggi["tabelle"]["erel"]["codici"]), 15)

    def test_agenzia_irraggiungibile_senza_precedente(self):
        d, avvisi = tt.aggiorna(None, self.scaricatore(rotti=("agenziaentrate",)), "2026-12-24")
        self.assertEqual(d["tabelle"], {})
        self.assertEqual(len(avvisi), 4)


if __name__ == "__main__":
    unittest.main()
