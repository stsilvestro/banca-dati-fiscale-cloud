"""Prove della resilienza dell'aggiornamento notturno (si lanciano con: python -m unittest scripts/test_resilienza.py).

Usano un piccolo server locale che si comporta come Normattiva nelle notti andate male:
interrompe i download a metà e, in certi casi, ignora le richieste di ripresa.
"""
import http.client
import http.server
import argparse
import json
import time
import socket
import sqlite3
import sys
import tempfile
import threading
import unittest
from pathlib import Path

QUI = Path(__file__).resolve().parent
sys.path.insert(0, str(QUI))
sys.path.insert(0, str(QUI.parent))

import aggiorna_cloud  # noqa: E402
import bdf  # noqa: E402
import fonti  # noqa: E402
import normattiva  # noqa: E402
import vigenza  # noqa: E402

BLOB = (bytes(range(256)) * 12000)[:3_000_000]   # finto ZIP di 3 MB
TAGLIO = 1_000_000                               # il server chiude dopo questi byte


class Server(http.server.ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, tagli=0, rispetta_range=True, taglio=TAGLIO):
        self.tagli = tagli                 # quante risposte consecutive interrompere a metà
        self.taglio = taglio               # dopo quanti byte di corpo si chiude (0 = nessun progresso)
        self.rispetta_range = rispetta_range
        self.richieste = []                # (percorso, intestazione Range)
        self.servito = 0                   # byte di corpo inviati in tutto
        super().__init__(("127.0.0.1", 0), Gestore)
        threading.Thread(target=self.serve_forever, daemon=True).start()

    def chiudi(self):
        self.shutdown()
        self.server_close()

    @property
    def url(self):
        return f"http://127.0.0.1:{self.server_address[1]}"


class Gestore(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        s = self.server
        rng = self.headers.get("Range")
        s.richieste.append((self.path, rng))
        if self.path == "/redirect":
            self.send_response(302)
            self.send_header("Location", "/file")
            self.end_headers()
            return
        if self.path == "/assente":
            self.send_response(404)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        if self.path == "/ok" and getattr(s, "giu", False):
            self.send_response(503)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        if self.path == "/ok":
            self.send_response(200)
            self.send_header("Content-Length", "2")
            self.end_headers()
            self.wfile.write(b"ok")
            return
        inizio = 0
        if rng and s.rispetta_range:
            inizio = int(rng.split("=")[1].rstrip("-"))
            self.send_response(206)
            self.send_header("Content-Range", f"bytes {inizio}-{len(BLOB) - 1}/{len(BLOB)}")
        else:
            self.send_response(200)
        corpo = BLOB[inizio:]
        self.send_header("Content-Length", str(len(corpo)))
        self.end_headers()
        if s.tagli > 0:
            s.tagli -= 1
            corpo = corpo[:s.taglio]
            self.close_connection = True
        self.wfile.write(corpo)
        s.servito += len(corpo)


class ScaricoAPezzi(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.rete = bdf.Rete()
        self.rete.ultima = 0.0

    def test_riprende_da_dove_si_era_interrotto(self):
        srv = Server(tagli=2)
        self.addCleanup(srv.chiudi)
        dest = self.tmp / "coll.zip"
        normattiva.scarica_a_pezzi(self.rete, srv.url + "/redirect", dest, tentativi=6, pausa=0)
        self.assertEqual(dest.read_bytes(), BLOB)
        self.assertTrue(any(r and r != "bytes=0-" for _, r in srv.richieste), "nessuna richiesta di ripresa")
        # niente ricominciare da zero: in tutto il server non deve aver mandato molto più di un file
        self.assertLess(srv.servito, len(BLOB) + 300_000)
        self.assertFalse((self.tmp / "coll.zip.part").exists())

    def test_server_che_ignora_la_ripresa(self):
        srv = Server(tagli=1, rispetta_range=False)
        self.addCleanup(srv.chiudi)
        dest = self.tmp / "coll.zip"
        normattiva.scarica_a_pezzi(self.rete, srv.url + "/file", dest, tentativi=4, pausa=0)
        self.assertEqual(dest.read_bytes(), BLOB)

    def test_continua_finche_il_file_avanza(self):
        # ogni connessione cade dopo 1 MB: con soli 2 tentativi "di fila senza avanzare" deve comunque finire
        srv = Server(tagli=99)
        self.addCleanup(srv.chiudi)
        dest = self.tmp / "coll.zip"
        normattiva.scarica_a_pezzi(self.rete, srv.url + "/file", dest, tentativi=2, pausa=0)
        self.assertEqual(dest.read_bytes(), BLOB)

    def test_si_arrende_se_non_avanza(self):
        srv = Server(tagli=99, taglio=0)
        self.addCleanup(srv.chiudi)
        dest = self.tmp / "coll.zip"
        with self.assertRaises((OSError, RuntimeError, http.client.HTTPException)):
            normattiva.scarica_a_pezzi(self.rete, srv.url + "/file", dest, tentativi=3, pausa=0)
        self.assertFalse(dest.exists(), "un file incompleto non deve passare per buono")


class ControlloNovita(unittest.TestCase):
    """normattiva.conta_novita: «nessuna novità» (0) e «Normattiva non risponde» (errore) restano distinti."""

    def setUp(self):
        self.salvata = normattiva._post
        self.addCleanup(lambda: setattr(normattiva, "_post", self.salvata))

    def test_zero_atti_e_zero(self):
        normattiva._post = lambda *a, **k: {"listaAtti": []}
        self.assertEqual(normattiva.conta_novita(None, "2099-01-01"), 0)

    def test_conta_gli_atti_validi_di_ogni_tratto(self):
        from datetime import datetime, timedelta
        dal = (datetime.now() - timedelta(days=15)).date().isoformat()   # 3 tratti da 7 giorni
        normattiva._post = lambda *a, **k: {"listaAtti": [{"codiceRedazionale": "X", "dataGU": "2026-12-01T00:00"},
                                                          {"codiceRedazionale": "", "dataGU": "2026-12-01"}]}
        self.assertEqual(normattiva.conta_novita(None, dal), 3)

    def test_rete_giu_solleva_errore(self):
        def giu(*a, **k):
            raise TimeoutError("timed out")
        normattiva._post = giu
        with self.assertRaises(TimeoutError):
            normattiva.conta_novita(None, "2020-01-01")

    def test_data_di_partenza(self):
        db = sqlite3.connect(":memory:")
        self.assertEqual(normattiva.data_ultimo_aggiornamento(db)[:2], "20")      # tabella assente: 8 giorni fa
        db.executescript(normattiva.SCHEMA)
        db.execute("INSERT INTO normattiva_meta VALUES ('ultimo', '2026-12-19T00:30:00')")
        self.assertEqual(normattiva.data_ultimo_aggiornamento(db), "2026-12-19")


class SondaNormattiva(unittest.TestCase):
    def test_risponde(self):
        srv = Server()
        self.addCleanup(srv.chiudi)
        self.assertTrue(aggiorna_cloud.normattiva_risponde(srv.url + "/ok", tentativi=1, timeout=5, pausa=0))

    def test_porta_chiusa_non_aspetta_ore(self):
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            porta = s.getsockname()[1]          # porta libera, nessuno in ascolto
        import time
        t0 = time.time()
        self.assertFalse(aggiorna_cloud.normattiva_risponde(f"http://127.0.0.1:{porta}/", tentativi=2, timeout=3, pausa=0))
        self.assertLess(time.time() - t0, 15)


def porta_chiusa():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]          # libera: nessuno in ascolto


class VigenzaConRete(unittest.TestCase):
    """Un errore di rete non deve diventare un verdetto sull'atto («non presente su Normattiva»)."""

    def setUp(self):
        bdf.PAUSA = 0

    def test_rete_giu_non_e_atto_assente(self):
        with self.assertRaises(fonti.ReteGiu):
            fonti._v_online(bdf.Rete(), f"http://127.0.0.1:{porta_chiusa()}/atto", "2027-12-31")

    def test_pagina_inesistente_resta_atto_assente(self):
        srv = Server()
        self.addCleanup(srv.chiudi)
        self.assertIsNone(fonti._v_online(bdf.Rete(), srv.url + "/assente", "2027-12-31"))

    def test_senza_rete_non_scrive_verdetti_e_si_ferma(self):
        base = Path(tempfile.mkdtemp())
        db = bdf.apri_db(base)
        porta = porta_chiusa()
        for i in range(6):
            db.execute("INSERT INTO documenti(tipo,titolo,url,fonte,scaricato_il) VALUES (?,?,?,?,?)",
                       ("norma", f"LEGGE n. {i}", f"http://127.0.0.1:{porta}/atto{i}", "Normattiva", "2026-12-20"))
        db.commit()
        db.close()
        args = argparse.Namespace(dir=str(base), al=None, solo_locale=False, solo_nuovi=False, max=None)
        with self.assertRaises(SystemExit) as c:
            fonti.cmd_vigenza(args)
        self.assertEqual(c.exception.code, 2)
        db = sqlite3.connect(base / "indice.sqlite")
        scritti = db.execute("SELECT stato FROM vigenza WHERE metodo='online'").fetchall()
        db.close()
        self.assertEqual(scritti, [], "un errore di rete è stato salvato come verdetto")


class VigenzaArticoli(unittest.TestCase):
    """Un atto non va salvato a metà (e quindi dato per «invariato» la volta dopo) se Normattiva non risponde."""

    def setUp(self):
        self.api = vigenza.OPENDATA_API
        self.pausa = vigenza.PAUSA_TENTATIVI
        vigenza.OPENDATA_API = f"http://127.0.0.1:{porta_chiusa()}"
        vigenza.PAUSA_TENTATIVI = 0
        self.addCleanup(lambda: (setattr(vigenza, "OPENDATA_API", self.api),
                                 setattr(vigenza, "PAUSA_TENTATIVI", self.pausa)))

    def test_chiedi_senza_rete_solleva_rete_giu(self):
        with self.assertRaises(vigenza.ReteGiu):
            vigenza._chiedi("urn:nir:stato:legge:2000-01-01;1~art1!vig=2026-12-22")

    def test_senza_rete_non_salva_atti_incompleti_e_si_ferma(self):
        base = Path(tempfile.mkdtemp())
        (base / "norme").mkdir()
        arts = "".join(f'<article eId="art_{n}"><paragraph eId="p{n}"/></article>' for n in range(1, 8))
        (base / "norme" / "legge_prova.xml").write_text(
            f'<akomaNtoso><meta name="urn:nir" value="urn:nir:stato:legge:2000-01-01;1"/>{arts}</akomaNtoso>',
            encoding="utf-8")
        args = argparse.Namespace(dir=str(base), atto=None, tutti=False, max=0)
        with self.assertRaises(SystemExit) as c:
            vigenza.cmd_vigenza(args)
        self.assertEqual(c.exception.code, 2)
        f = base / "vigenza_articoli.json"
        atti = json.loads(f.read_text(encoding="utf-8"))["atti"] if f.exists() else {}
        self.assertEqual(atti, {}, "atto salvato incompleto: la prossima volta sembrerebbe già fatto")


class NotteConNormattivaGiu(unittest.TestCase):
    """aggiorna_cloud.main() per intero, con script di scarico finti (registrano solo che sono stati chiamati)."""

    FINTO = (
        "import sys, time\n"
        "open('chiamate.txt', 'a').write(sys.argv[1] + '\\n')\n"
        "print('fatto', sys.argv[1])\n"
        "if sys.argv[1] == 'corte-costituzionale':\n"
        "    time.sleep(2)\n"
    )
    NORMATTIVA = {"normattiva", "leggi-base", "vigenza-articoli", "vigenza"}

    def setUp(self):
        self.fin = Path(tempfile.mkdtemp())
        (self.fin / "bdf.py").write_text(self.FINTO, encoding="utf-8")
        (self.fin / "ocr_senza_testo.py").write_text("print('ok')\n", encoding="utf-8")
        self.base = Path(tempfile.mkdtemp())
        bdf.apri_db(self.base).close()
        self.salvati = (aggiorna_cloud.S, aggiorna_cloud.BASE, aggiorna_cloud.LOG, aggiorna_cloud.SONDA_URL,
                        aggiorna_cloud.SONDA_PAUSA, aggiorna_cloud.SONDA_TENTATIVI, sys.argv)
        aggiorna_cloud.S, aggiorna_cloud.BASE, aggiorna_cloud.LOG = self.fin, self.base, self.base / "log"
        aggiorna_cloud.SONDA_PAUSA, aggiorna_cloud.SONDA_TENTATIVI = 0, 1
        aggiorna_cloud._SONDA.update(quando=0.0, esito=None)
        sys.argv = ["aggiorna_cloud.py", "--mensile", "si"]
        self.novita = 3                          # quanti atti nuovi «vede» il controllo leggero (None = non risponde)
        self.novita_vera = aggiorna_cloud.novita_normattiva
        aggiorna_cloud.novita_normattiva = lambda: self.novita
        self.addCleanup(self.ripristina)

    def ripristina(self):
        aggiorna_cloud.novita_normattiva = self.novita_vera
        (aggiorna_cloud.S, aggiorna_cloud.BASE, aggiorna_cloud.LOG, aggiorna_cloud.SONDA_URL,
         aggiorna_cloud.SONDA_PAUSA, aggiorna_cloud.SONDA_TENTATIVI, sys.argv) = self.salvati

    def chiamate(self):
        return (self.fin / "chiamate.txt").read_text().split()

    def test_normattiva_giu_per_tutta_la_notte(self):
        srv = Server()
        srv.giu = True
        self.addCleanup(srv.chiudi)
        aggiorna_cloud.SONDA_URL = srv.url + "/ok"
        t0 = time.time()
        aggiorna_cloud.main()
        self.assertLess(time.time() - t0, 30)
        fatti = set(self.chiamate())
        self.assertIn("corte-costituzionale", fatti)
        for altra in ("news", "inps", "mef", "sari", "ateco", "vettori"):
            self.assertIn(altra, fatti)
        self.assertFalse(fatti & self.NORMATTIVA, f"chiamati passi di Normattiva: {fatti & self.NORMATTIVA}")
        riep = (self.base / "riepilogo.md").read_text(encoding="utf-8")
        self.assertIn("| normattiva aggiornati | saltato (Normattiva non raggiungibile) |", riep)
        self.assertIn("| leggi-base | saltato (Normattiva non raggiungibile) |", riep)
        self.assertIn("| corte costituzionale | ok |", riep)

    def test_normattiva_torna_durante_la_notte(self):
        srv = Server()
        srv.giu = True
        self.addCleanup(srv.chiudi)
        aggiorna_cloud.SONDA_URL = srv.url + "/ok"
        threading.Timer(1.0, lambda: setattr(srv, "giu", False)).start()
        aggiorna_cloud.main()
        fatti = self.chiamate()
        self.assertTrue({"normattiva", "leggi-base", "vigenza-articoli"} <= set(fatti), fatti)
        riep = (self.base / "riepilogo.md").read_text(encoding="utf-8")
        self.assertEqual(riep.count("| leggi-base |"), 1, "un passo recuperato deve comparire una volta sola")
        self.assertIn("| leggi-base | ok |", riep)
        self.assertNotIn("non raggiungibile) |", riep)
        # i passi finali (OCR, vettori) girano dopo il recupero
        self.assertEqual(fatti[-1], "vettori")


    def test_nessuna_novita_non_scarica_gli_aggiornati(self):
        srv = Server()
        self.addCleanup(srv.chiudi)
        aggiorna_cloud.SONDA_URL = srv.url + "/ok"
        self.novita = 0
        aggiorna_cloud.main()
        # «normattiva» è chiamato solo dalle collezioni mensili, non dal passo degli aggiornati
        self.assertEqual(self.chiamate().count("normattiva"), 1)
        riep = (self.base / "riepilogo.md").read_text(encoding="utf-8")
        self.assertIn("| normattiva aggiornati | ok | 0 | Nessuna normativa e/o atto nuovo |", riep)
        self.assertIn("| corte costituzionale | ok |", riep)

    def test_con_novita_scarica_gli_aggiornati(self):
        srv = Server()
        self.addCleanup(srv.chiudi)
        aggiorna_cloud.SONDA_URL = srv.url + "/ok"
        self.novita = 4
        aggiorna_cloud.main()
        self.assertEqual(self.chiamate().count("normattiva"), 2)

    def test_controllo_non_riuscito_si_riprova_a_fine_notte(self):
        srv = Server()
        self.addCleanup(srv.chiudi)
        aggiorna_cloud.SONDA_URL = srv.url + "/ok"
        self.novita = None
        aggiorna_cloud.main()
        riep = (self.base / "riepilogo.md").read_text(encoding="utf-8")
        # trattato come «non raggiungibile»: la Corte costituzionale gira subito, i passi di Normattiva si
        # recuperano a fine notte (qui la sonda risponde) una volta sola
        self.assertEqual(riep.count("| normattiva aggiornati |"), 1)
        self.assertIn("| normattiva aggiornati | ok |", riep)
        self.assertEqual(self.chiamate().count("normattiva"), 2)
        self.assertLess(self.chiamate().index("corte-costituzionale"), self.chiamate().index("normattiva"))


class OrdineDeiPassi(unittest.TestCase):
    def nomi(self, lente=False):
        return [p[0] for p in aggiorna_cloud.passi_completi(2026, True, lente)]

    def test_corte_costituzionale_prima_dei_passi_lenti_di_normattiva(self):
        n = self.nomi()
        for lento in ("leggi-base", "normattiva collezioni", "vigenza articoli"):
            self.assertLess(n.index("corte costituzionale"), n.index(lento), lento)

    def test_passi_che_dipendono_da_normattiva(self):
        dip = {p[0] for p in aggiorna_cloud.passi_completi(2026, True) if p[2].get("normattiva")}
        self.assertEqual(dip, {"normattiva aggiornati", "leggi-base", "normattiva collezioni", "vigenza articoli"})
        for altro in ("corte costituzionale", "sari", "ateco", "news", "inps", "mef"):
            self.assertNotIn(altro, dip)

    def test_primo_giro_senza_fonti_lente(self):
        n = self.nomi()
        self.assertNotIn("vigenza", n)
        self.assertNotIn("schede", n)
        self.assertEqual(n[-2:], ["ocr pdf scansionati", "vettori"])

    def test_secondo_giro_solo_fonti_lente_ogni_notte(self):
        # vigenza e schede tutte e due, ogni notte (niente più turni): prima la vigenza (massimo 2 ore), poi le schede
        passi = aggiorna_cloud.passi_completi(2026, True, lente=True)
        self.assertEqual([p[0] for p in passi], ["vigenza", "schede", "ocr pdf scansionati", "vettori"])
        self.assertTrue(passi[0][2].get("normattiva"))
        self.assertFalse(passi[1][2].get("normattiva"))

    def test_documenti_dello_studio_nel_primo_giro(self):
        passi = aggiorna_cloud.passi_completi(2026, True)
        n = [p[0] for p in passi]
        self.assertLess(n.index("documenti dello studio"), n.index("ocr pdf scansionati"))
        # gira anche quando il tempo è finito: i documenti caricati non devono aspettare
        self.assertTrue(passi[n.index("documenti dello studio")][2].get("finale"))
        self.assertNotIn("documenti dello studio", self.nomi(lente=True))

    def test_senza_fonti_mensili_niente_passi_lenti(self):
        n = [p[0] for p in aggiorna_cloud.passi_completi(2026, False)]
        self.assertIn("corte costituzionale", n)
        self.assertNotIn("leggi-base", n)
        self.assertNotIn("vigenza", n)


class SecondoGiro(NotteConNormattivaGiu):
    """aggiorna_cloud.py --solo-lente: solo vigenza e schede, poi OCR e vettori."""

    def test_solo_fonti_lente(self):
        srv = Server()
        self.addCleanup(srv.chiudi)
        aggiorna_cloud.SONDA_URL = srv.url + "/ok"
        sys.argv = ["aggiorna_cloud.py", "--solo-lente"]
        aggiorna_cloud.main()
        self.assertEqual(self.chiamate(), ["vigenza", "schede", "vettori"])
        riep = (self.base / "riepilogo.md").read_text(encoding="utf-8")
        self.assertIn("Fonti lente", riep)
        self.assertIn("| schede | ok |", riep)

    def test_normattiva_giu_salta_solo_la_vigenza(self):
        srv = Server()
        srv.giu = True
        self.addCleanup(srv.chiudi)
        aggiorna_cloud.SONDA_URL = srv.url + "/ok"
        sys.argv = ["aggiorna_cloud.py", "--solo-lente"]
        aggiorna_cloud.main()
        self.assertEqual(self.chiamate(), ["schede", "vettori"])
        riep = (self.base / "riepilogo.md").read_text(encoding="utf-8")
        self.assertIn("| vigenza | saltato (Normattiva non raggiungibile) |", riep)

    # i test della notte intera non servono di nuovo qui
    test_normattiva_giu_per_tutta_la_notte = test_normattiva_torna_durante_la_notte = None
    test_nessuna_novita_non_scarica_gli_aggiornati = test_con_novita_scarica_gli_aggiornati = None
    test_controllo_non_riuscito_si_riprova_a_fine_notte = None


if __name__ == "__main__":
    unittest.main()
