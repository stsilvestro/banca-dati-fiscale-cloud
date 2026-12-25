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
PAGINA_INDICE = ('<a href="/portale/documents/20143/448330/T2_prov_ita_24_11_2026.pdf/17?t=1">T2</a>'
                 '<a href="/portale/documents/20143/448330/Tabella+codici+tributo+F24EP+aggiornata+al+1+ottobre+2026.pdf'
                 '/319e?t=1">F24 EP</a>')
PAGINA_ACCISE = ('<a href="/portale/documents/20143/10418342/TABELLA_ACCISE_MONOPOLI_ALTRI_VERSAMENTI_27_10_2026.xlsx'
                 '/dc8c?t=1">accise</a>')
PAGINA_INPS = ('<a href="/portale/documents/20143/448438/Causali_INPS_11_11_2026.xls/3b09?t=1">causali</a>'
               '<a href="/portale/documents/20143/448438/sedi+inail+16_11_2022.pdf/f3b7?t=1">sedi</a>')
BIS36 = xlsx([
    ["TRIBUTO", "MODALITA' DI UTILIZZO (1)", "TIPO TRIBUTO", "RIFERIMENTO TRIBUTO", None, None, None, None, "DESCRIZIONE"],
    ["999I", "D", "Erario", "0000", "AAAA", None, "SI", "0", "36-BIS Imp sost SANZION"],
])


ACCISE = xlsx([
    ["ENTE", "CODICE ENTE", "TRIBUTO", "DESCRIZIONE", "ANNO"],
    ["Imposta sulle assicurazioni", "A", "3385", "Contributo SSN RC Auto \uffc2\uff96 Friuli-Venezia Giulia", "AAAA"],
    ["Accise", "D", "RUOL", "PAGAMENTO MEDIANTE COMPENSAZIONE DELLE SOMME ISCRITTE A RUOLO", None],
])
RIGHE_INPS = [
    ["Causale", "Tipo Soggetto", "Matricola INPS (cfr. tabella)", "Inizio riferimento", "Fine riferimento",
     "Modalit\xe0 di utilizzo (1)"],
    ["DM10", "DM10 attivi, passivi, insoluti", "Formato 1", "MM/AAAA", "0.0", "E"],
    ["AF-CF", "Artigiani e Commercianti - contributi sul minimale", "Formato 3", "", "", "E"],
    ["SSDP-SSDD ", "Recupero crediti sanitari", "Formato 1", "", "", "D"],
    ["Errata", "Non identificato", "Formati 1/2/3", "", "", "D"],
    ["", "", "", "", "", ""],
    ["NOTE", "(1)", "L'indicazione del termine D..."],
    ["ZZZZ", "dopo le note", "", "", "", "D"],
]


def seg_ep(righe: list) -> list:
    """Segmenti (x, y, testo) di una pagina della tabella F24 EP: per ogni riga la sezione, la modalità
    e le linee delle celle «codice» e «descrizione», centrate in verticale sulla riga come nel PDF."""
    out = [(42, 503, "Sezione (Tipo Riga)"), (111, 503, "Codice Tributo/Causale (*)"), (137, 480, "6 bytes"),
           (43, 483, "1 byte (indicare la"), (31, 476, "lettera/numero in parentesi)")]
    y = 460.0
    for sez, codice, descr, mod in righe:
        alt = max(len(codice), len(descr)) * 7.6
        centro = y - alt / 2
        out.append((51, centro, sez))
        if mod:
            out.append((676, centro, mod))
        for col, x in ((codice, 140), (descr, 190)):
            for i, t in enumerate(col):
                out.append((x if col is descr or i == 0 else 108, centro + (len(col) - 1) * 3.8 - i * 7.6, t))
        out.append((288, centro, "NON COMPILARE"))
        y -= alt
    return out


PAGINA_EP = seg_ep([
    ("ERARIO (F)", ["181E"], ["Imposta sostitutiva dell'IRPEF e", "delle addizionali regionali e", "comunali sul trattamento",
                             "economico accessorio erogato al", "personale non dirigenziale delle",
                             "amministrazioni pubbliche versata", "in Valle d'Aosta e dovuta fuori",
                             "dalla regione - Sostituto di", "imposta - articolo 1, comma 237,",
                             "legge 30 dicembre 2025, n. 199"], "D"),
    ("ERARIO (F)", ["192E"], ["Ritenute operate su trattamenti", "pensionistici e redditi da lavoro"], "D"),
    ("ERARIO (F)", ["608E"], ["VERSAMENTO IVA MENSILE", "AGOSTO"], "D"),
    ("ERARIO (F)", ["609E"], ["VERSAMENTO IVA MENSILE", "SETTEMBRE"], "D"),
    ("ERARIO (F)", ["111E -", "dal 1\xb0 gennaio 2017 soppresso e", "confluito nel codice tributo", "100E"],
     ["RITENUTE SU CONGUAGLIO", "EFFETTUATO NEI PRIMI", "DUE MESI DELL'ANNO", "SUCCESSIVO"], None),
    ("ERARIO (F)", ["700E(***)"], ["Sanzione per omesso versamento"], "D"),
    ("INPS (I)", ["DM10"], ["Contributi dipendenti"], "E"),
])


# ---- casse e altri enti: esempi del testo vero (prova in cloud del 25/12/2026)
FORM = "Formato MMAAAA = mese/anno di inizio del periodo di riferimento - Non pu\xf2 essere superiore a \u201cfine periodo di riferimento\u201d"
LINEE_FORENSE = [
    "Codice Descrizione Tipo inizio periodo riferimento Tipo fine periodo di riferimento",
    "E100 CASSA FORENSE - CONTRIBUTO SOGGETTIVO MINIMO " + FORM,
    "E102", "CASSA FORENSE - CONTRIBUTO", "SOGGETTIVO AUTOLIQUIDAZIONE", "(MOD. 5)",
    "Formato MMAAAA = mese/anno di inizio del ", "periodo di riferimento - Non pu\xf2 essere superiore ", "a \u201cfine periodo di riferimento\u201d",
    "E107 CASSA FORENSE \u2013 CONTRIBUTO MINIMO GARANTITO " + FORM,
    "Causali CASSA FORENSE",
]
LINEE_ENPAP = [
    "Codice Descrizione Tipo inizio periodo riferimento",
    "ECTR ENPAP - Contributi (Acconto/Saldo) Formato AAAA >= 1996 e <= anno di riscossione",
    "EAPR", "ENPAP - Riscatto anni di esercizio ", "professionale precedenti la fondazione ", "dell'Ente",
    "Formato AAAA >= 1996 e <= anno di ", "riscossione",
    "ERC2 ENPAP \u2013 regolarizzazione contributiva Formato AAAA >= 1996 e <= anno di riscossione",
    "Causali ENPAP",
]
LINEE_ENPALS = [
    "Codice Descrizione Tipo inizio periodo riferimento Tipo fine periodo di riferimento",
    "RCSP Recupero Contributi Sportivi Professionisti MM/AAAA con AAAA<=AAAA fine periodo riferimento  (E) MM/AAAA>=MM/AAAA",
    "CALS Versamento deposito cauzionale MM/AAAA Valorizzato a 0",
    "RTSP Sportivi professionisti: versamento ", "pregiudiziale alla domanda di rateazione ", "e versamento rate provvisorie e ", "definitive ",
    "MM/AAAA MM/AAAA>=MM/AAAA inizio periodo di riferimento",
    "TPLS Lavoratori dello spettacolo: trattenute ai ", "pensionati MM/AAAA Valorizzato a 0",
    "Causali contributo ENPALS",
]
RIGHE_INARCASSA = [
    ["Causali INARCASSA", "", "", ""],
    ["Codice", "Descrizione", "Tipo inizio periodo riferimento", "Tipo fine periodo di riferimento"],
    ["E085", "INARCASSA - CONTRIBUZIONE SOGGETTIVA MINIMA        ", FORM, ""],
    ["E089", "INARCASSA - CONTRIBUZIONE PER MATERNITA'/PATERNITA'", FORM, ""],
    ["", "", "", ""],
    ["E999", "dopo la tabella", "", ""],
]
PAGINA_ALTRI = "".join(f'<a href="/portale/documents/20143/448465/{n}?t=1">x</a>' for n in [
    "Causali_ENPAIA_01_07_2025_.xls/a1", "Codici_ALTRI_ENTI_28_04_2026.pdf/a2", "Causali+ENPACL_Causali_ENPACL_30_05_2014.pdf/a3",
    "Causali_ENPAP_21_01_2022.pdf/a4", "Causali+EPAP_Causali_EPAP_13_02_2015.pdf/a5", "Causali_EPPI_26_06_2024.xls/a6",
    "Causali+CNPR_Causali_CNPR_06_12_2016.pdf/a7", "Causali_INARCASSA_05_12_2023.xls/a8", "Causali_ENPAB_30_07_2020.pdf/a9",
    "Causali_CASSA_FORENSE_05_06_2023.pdf/b1", "Causali_CNPADC+-+codice++0015.pdf/b2"])
PAGINA_ENPALS = '<a href="/portale/documents/20143/448492/Causali_contributo_ENPALS_20_10_2025.pdf/c1?t=1">x</a>'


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

    def test_excel_accise_ente_come_tipo(self):
        r = tt.leggi_xlsx(ACCISE)
        self.assertEqual(r[0], ["3385", "Imposta sulle assicurazioni", "", "Contributo SSN RC Auto \u2013 Friuli-Venezia Giulia"])
        self.assertEqual(r[1][:2], ["RUOL", "Accise"])

    def test_inps_causali_raggruppate_si_dividono(self):
        r = tt.leggi_righe_inps(RIGHE_INPS)
        self.assertEqual([x[0] for x in r], ["DM10", "AF", "CF", "SSDP", "SSDD"])      # niente «Errata» né righe dopo NOTE
        self.assertEqual(r[0], ["DM10", "INPS", "E", "DM10 attivi, passivi, insoluti"])
        self.assertEqual(r[2], ["CF", "INPS", "E", "Artigiani e Commercianti - contributi sul minimale"])

    def test_inps_senza_intestazione_e_errore(self):
        with self.assertRaises(ValueError):
            tt.leggi_righe_inps([["DM10", "x", "", "", "", "E"]])

    def test_ep_celle_centrate_sulla_riga(self):
        r = {x[0]: x for x in tt.leggi_segmenti_ep([PAGINA_EP])}
        self.assertEqual(sorted(r), ["111E", "181E", "192E", "608E", "609E", "700E", "DM10"])
        self.assertTrue(r["181E"][3].endswith("legge 30 dicembre 2025, n. 199"))       # cella alta: tutte le 10 linee
        self.assertEqual(r["192E"][3], "Ritenute operate su trattamenti pensionistici e redditi da lavoro")
        self.assertEqual(r["608E"][3], "VERSAMENTO IVA MENSILE AGOSTO")                # righe strette non si mescolano
        self.assertEqual(r["609E"][3], "VERSAMENTO IVA MENSILE SETTEMBRE")
        self.assertEqual(r["608E"][1:3], ["ERARIO", "D"])
        self.assertEqual(r["DM10"][1:3], ["INPS", "E"])

    def test_ep_nota_soppresso_e_asterischi(self):
        r = {x[0]: x for x in tt.leggi_segmenti_ep([PAGINA_EP])}
        self.assertEqual(r["111E"][2], "")
        self.assertEqual(r["111E"][4], "dal 1\xb0 gennaio 2017 soppresso e confluito nel codice tributo 100E")
        self.assertIn("codice ufficio", r["700E"][4])
        self.assertEqual(len(r["608E"]), 4)                                           # nessuna nota: 4 elementi

    def test_ep_righe_incomplete_errore(self):
        rotta = [s for s in PAGINA_EP if s[2] != "VERSAMENTO IVA MENSILE"]
        rotta = [s for s in rotta if s[2] != "AGOSTO"]                                 # 608E senza descrizione
        with self.assertRaises(ValueError):
            tt.leggi_segmenti_ep([rotta])

    def test_casse_pdf_descrizione_su_piu_linee_e_periodi_esclusi(self):
        r = tt.leggi_righe_causali_pdf(LINEE_FORENSE, "Cassa Forense", "0013", r"E\d{3}")
        self.assertEqual([x[0] for x in r], ["E100", "E102", "E107"])
        self.assertEqual(r[0], ["E100", "Cassa Forense (codice ente 0013)", "", "CASSA FORENSE - CONTRIBUTO SOGGETTIVO MINIMO"])
        self.assertEqual(r[1][3], "CASSA FORENSE - CONTRIBUTO SOGGETTIVO AUTOLIQUIDAZIONE (MOD. 5)")
        self.assertEqual(r[2][3], "CASSA FORENSE \u2013 CONTRIBUTO MINIMO GARANTITO")      # niente «Causali CASSA FORENSE» in fondo

    def test_casse_pdf_codici_con_lettere(self):
        r = tt.leggi_righe_causali_pdf(LINEE_ENPAP, "ENPAP", "0007", r"E[A-Z0-9]{3}")
        self.assertEqual([x[0] for x in r], ["ECTR", "EAPR", "ERC2"])
        self.assertEqual(r[1][3], "ENPAP - Riscatto anni di esercizio professionale precedenti la fondazione dell'Ente")
        r = tt.leggi_righe_causali_pdf(LINEE_ENPALS, "ENPALS", "0001", r"[A-Z]{4}")
        self.assertEqual([x[0] for x in r], ["RCSP", "CALS", "RTSP", "TPLS"])
        self.assertEqual(r[2][3], "Sportivi professionisti: versamento pregiudiziale alla domanda di rateazione e versamento rate provvisorie e definitive")
        self.assertEqual(r[3][3], "Lavoratori dello spettacolo: trattenute ai pensionati")

    def test_casse_pdf_errori(self):
        with self.assertRaises(ValueError):
            tt.leggi_righe_causali_pdf(["niente intestazione"], "X", "0001", r"E\d{3}")
        with self.assertRaises(ValueError):                    # causale senza descrizione
            tt.leggi_righe_causali_pdf(["Codice Descrizione", "E100 Formato MMAAAA"], "X", "0001", r"E\d{3}")
        with self.assertRaises(ValueError):                    # causale ripetuta
            tt.leggi_righe_causali_pdf(["Codice Descrizione", "E100 uno", "E100 due"], "X", "0001", r"E\d{3}")

    def test_casse_excel_righe_fino_alla_prima_vuota(self):
        r = tt.leggi_righe_causali_xls(RIGHE_INARCASSA, "INARCASSA", "0011", r"E\d{3}")
        self.assertEqual([x[0] for x in r], ["E085", "E089"])
        self.assertEqual(r[0][3], "INARCASSA - CONTRIBUZIONE SOGGETTIVA MINIMA")
        with self.assertRaises(ValueError):
            tt.leggi_righe_causali_xls([["Codice", "Descrizione"], ["XX", "codice strano"]], "X", "0001", r"E\d{3}")
        with self.assertRaises(ValueError):
            tt.leggi_righe_causali_xls([["niente"]], "X", "0001", r"E\d{3}")

    def test_data_con_mese_in_lettere(self):
        u = ("https://www.agenziaentrate.gov.it/portale/documents/20143/448330/"
             "Tabella+codici+tributo+F24EP+aggiornata+al+1+ottobre+2026.pdf/319e?t=1")
        self.assertEqual(tt.data_del_link(u), "2026-10-01")
        pag = f'<a href="{u[len("https://www.agenziaentrate.gov.it"):]}">EP</a>'
        ep = next(t for t in tt.TABELLE if t[0] == "ep")
        self.assertEqual(tt.trova_link(pag, ep[2], ep[3]), u)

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
            if url == tt.PAG_INDICE:
                return PAGINA_INDICE.encode()
            if url == tt.PAG_ACCISE:
                return PAGINA_ACCISE.encode()
            if url == tt.PAG_INPS:
                return PAGINA_INPS.encode()
            if url == tt.PAG_ALTRI:
                return PAGINA_ALTRI.encode()
            if url == tt.PAG_ALTRI + "/enpals":
                return PAGINA_ENPALS.encode()
            if "Causali_" in url and ("ENPAIA" in url or "EPPI" in url or "INARCASSA" in url):
                return b"xls finto: lo legge _leggi_xls_righe sostituito in setUp"
            if "Causali" in url and ".pdf" in url and "Codici_ALTRI" not in url:
                return b"%PDF finto " + url.encode()
            if "Tabella_IMU" in url:
                return b"%PDF finto: lo legge leggi_pdf sostituito in setUp"
            if "F24EP" in url:
                return b"%PDF finto: lo legge leggi_pdf_ep sostituito in setUp"
            if "TABELLA_ACCISE" in url:
                return ACCISE
            if "Causali_INPS" in url:
                return b"xls finto: lo legge leggi_xls_inps sostituito in setUp"
            raise AssertionError(url)
        return scarica

    def setUp(self):
        self._orig = tt.leggi_pdf, tt.leggi_pdf_ep, tt.leggi_xls_inps, tt._leggi_xls_righe, tt._leggi_pdf_linee
        tt._leggi_xls_righe = lambda b: RIGHE_INARCASSA
        tt._leggi_pdf_linee = lambda b: (LINEE_ENPALS if b"ENPALS" in b else LINEE_ENPAP if b"ENPAP" in b else LINEE_FORENSE)
        tt.leggi_pdf = lambda b: tt.leggi_testo_pdf(TESTO_LOCALI.splitlines())
        tt.leggi_pdf_ep = lambda b: tt.leggi_segmenti_ep([PAGINA_EP])
        tt.leggi_xls_inps = lambda b: tt.leggi_righe_inps(RIGHE_INPS)

    def tearDown(self):
        tt.leggi_pdf, tt.leggi_pdf_ep, tt.leggi_xls_inps, tt._leggi_xls_righe, tt._leggi_pdf_linee = self._orig

    def test_tutte_le_tabelle(self):
        d, avvisi = tt.aggiorna(None, self.scaricatore(), "2026-12-24")
        self.assertEqual(avvisi, [])
        self.assertEqual(sorted(d["tabelle"]), ["36bis", "accise", "casse", "elide", "ep", "erel", "inps", "locali"])
        self.assertEqual(d["tabelle"]["erel"]["data"], "2026-11-24")
        self.assertEqual(d["tabelle"]["ep"]["data"], "2026-10-01")
        self.assertEqual(len(d["tabelle"]["locali"]["codici"]), 4)
        self.assertEqual(len(d["tabelle"]["inps"]["codici"]), 5)
        self.assertEqual(d["tabelle"]["ep"]["modello"], "F24 EP")
        self.assertEqual(d["tabelle"]["erel"]["modello"], "F24")

    def test_casse_tutti_gli_enti_con_data_della_tabella(self):
        d, avvisi = tt.aggiorna(None, self.scaricatore(), "2026-12-25")
        self.assertEqual(avvisi, [])
        t = d["tabelle"]["casse"]
        self.assertEqual(t["modello"], "F24 sezione Altri enti")
        self.assertEqual(t["data"], "2026-04-28")                       # data del file «Codici altri enti»
        tipi = {r[1] for r in t["codici"]}
        self.assertEqual(len(tipi), len(tt.ENTI_CASSE))
        forense = [r for r in t["codici"] if r[1] == "Cassa Forense (codice ente 0013)"]
        self.assertEqual(forense[0][4], "tabella dell'ente aggiornata al 05/06/2023")

    def test_casse_un_ente_non_letto_resta_quello_di_ieri(self):
        ieri, _ = tt.aggiorna(None, self.scaricatore(), "2026-12-24")
        ieri["tabelle"]["casse"]["url"] = "vecchio"                  # così oggi si rilegge
        tt._leggi_pdf_linee = lambda b: ["pagina cambiata"] if b"FORENSE" in b else LINEE_ENPAP if b"ENPAP" in b else LINEE_ENPALS if b"ENPALS" in b else LINEE_FORENSE
        oggi, avvisi = tt.aggiorna(ieri, self.scaricatore(), "2026-12-25")
        self.assertTrue(any("Cassa Forense" in a for a in avvisi))
        forense = [r for r in oggi["tabelle"]["casse"]["codici"] if r[1] == "Cassa Forense (codice ente 0013)"]
        self.assertEqual(forense, [r for r in ieri["tabelle"]["casse"]["codici"] if r[1] == "Cassa Forense (codice ente 0013)"])
        self.assertTrue(oggi["tabelle"]["casse"]["url"].endswith("|incompleta"))      # domani si riprova

    def test_casse_pagina_senza_link(self):
        sc = self.scaricatore()
        d, avvisi = tt.aggiorna(None, lambda u: b"<html></html>" if u.startswith(tt.PAG_ALTRI) else sc(u), "2026-12-25")
        self.assertNotIn("casse", d["tabelle"])
        self.assertTrue(any("casse" in a.lower() for a in avvisi))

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
        self.assertEqual(sorted(log), sorted([tt.PAG_ERARIALI, tt.PAG_LOCALI, tt.PAG_INDICE, tt.PAG_ACCISE, tt.PAG_INPS,
                                              tt.PAG_ALTRI, tt.PAG_ALTRI + "/enpals"]))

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
        self.assertEqual(len(avvisi), 8)


if __name__ == "__main__":
    unittest.main()
