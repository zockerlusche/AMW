"""A3074 (Folge A3021, KR28): die Schalter in kern.GLEICH_FUER_ALLE haben eine Vorgabe für alle Projekte – die Wege der übrigen Werte
sind weg. Jeder Schalter (außer der Regel thema_freigabe) hat in PROJEKT_WAHL genau einen Wert, die Rechte-Listen nennen keinen davon,
und die Test-Hilfe schreibt keine alten Werte mehr in die Test-DB."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import unittest

from amw import kern, rechte
from tests import gleich_schalter

GLEICH = [k for k in kern.GLEICH_FUER_ALLE if k != "thema_freigabe"]


class ToteSchalterWeg(unittest.TestCase):
    def test_ein_wert_je_schalter(self):
        for k in GLEICH:
            with self.subTest(k):
                self.assertEqual(len(kern.PROJEKT_WAHL[k]), 1, kern.PROJEKT_WAHL[k])

    def test_rechte_listen_ohne_gleiche_schalter(self):
        for name in ("NUR_MENSCH_WAHL", "RECHTE_EINSTELLUNGEN"):
            with self.subTest(name):
                self.assertFalse(set(getattr(rechte, name, ())) & set(GLEICH))

    def test_test_hilfe_ohne_alte_werte(self):
        for name in ("ALT", "alt", "setzen"):
            with self.subTest(name):
                self.assertFalse(hasattr(gleich_schalter, name))


if __name__ == "__main__":
    unittest.main()
