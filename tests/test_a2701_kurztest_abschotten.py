"""A2701: test_abschotten gehört zu den Wächtern (testlauf.WAECHTER) – jeder Kurztest und jede Prüfung C rechnet es mit. Sonst kam
eine neue Testdatei ohne „import tests.abschotten“ als ersten Import erst auf main auf (A2514/A2515, A2584)."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import os
import tempfile
import unittest
from unittest import mock

from amw import testlauf
from tests import test_abschotten

WURZEL = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class Waechter(unittest.TestCase):
    def test_ist_ein_waechter(self):
        self.assertIn("test_abschotten", testlauf.WAECHTER)
        self.assertIn("test_abschotten", testlauf.IMMER)

    def test_kurztest_nur_fuer_eine_neue_testdatei_rechnet_es_mit(self):
        namen, nacht = testlauf.kurz_plan(["tests/test_neu.py"], WURZEL, budget_s=60)
        self.assertIn("test_abschotten", namen)
        self.assertNotIn("test_abschotten", nacht)

    def test_ist_rot_fuer_eine_testdatei_ohne_pflicht_import(self):
        with tempfile.TemporaryDirectory() as ordner:
            with open(os.path.join(ordner, "test_neu.py"), "w", encoding="utf-8", newline="\n") as f:
                f.write("import unittest\n\n\nclass Neu(unittest.TestCase):\n    pass\n")
            fall = test_abschotten.Abschotten("test_jede_testdatei_importiert_es_zuerst")
            with mock.patch.object(test_abschotten, "HIER", ordner):
                ergebnis = unittest.TestResult()
                fall.run(ergebnis)
        self.assertEqual(len(ergebnis.failures), 1, ergebnis.errors)
        self.assertIn("test_neu.py", ergebnis.failures[0][1])


if __name__ == "__main__":
    unittest.main()
