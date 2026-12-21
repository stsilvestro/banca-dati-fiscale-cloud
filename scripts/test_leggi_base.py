"""Prove del passo leggi-base quando Normattiva non risponde.

Lancio: python -X utf8 -m unittest scripts.test_leggi_base -v   (dalla radice del repository)
"""
import io
import sys
import types
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parent))
import bdf  # noqa: E402

ARGS = types.SimpleNamespace(dir=None, aggiorna=True)


def lancia(esiti):
    """Esegue cmd_leggi_base con scarica_legge finta che restituisce gli esiti dati, in ordine."""
    chiamate = []
    seq = iter(esiti)

    def finta(rete, db, base, nome, urn, aggiorna=False):
        chiamate.append(nome)
        return next(seq, True)

    out = io.StringIO()
    with mock.patch.object(bdf, "cartella_dati", return_value=Path(".")), \
            mock.patch.object(bdf, "apri_db", return_value=None), \
            mock.patch.object(bdf, "Rete", return_value=None), \
            mock.patch.object(bdf, "scarica_legge", side_effect=finta), \
            redirect_stdout(out):
        bdf.cmd_leggi_base(ARGS)
    return chiamate, out.getvalue()


class LeggiBase(unittest.TestCase):
    def test_si_ferma_dopo_tre_errori_di_fila(self):
        chiamate, out = lancia([False] * 100)
        self.assertEqual(len(chiamate), 3)
        self.assertIn("Normattiva non risponde", out)

    def test_errori_sparsi_non_fermano_il_passo(self):
        esiti = [False, False, True] * 20
        chiamate, _ = lancia(esiti)
        self.assertEqual(len(chiamate), len(bdf.LEGGI_BASE))

    def test_tutto_bene_scarica_tutte(self):
        chiamate, out = lancia([True] * 100)
        self.assertEqual(len(chiamate), len(bdf.LEGGI_BASE))
        self.assertIn(f"{len(bdf.LEGGI_BASE)}/{len(bdf.LEGGI_BASE)} norme disponibili", out)


if __name__ == "__main__":
    unittest.main()
