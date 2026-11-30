"""A2329: ergänzende Tests für amw/leitstand_abschluss.py – ergebnis_wert und test_wert (Code unverändert, nur gelesen)."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import unittest
from unittest import mock

from amw import leitstand_abschluss as la


class ErgebnisWert(unittest.TestCase):
    def test_fehler_gesetzt_geht_vor(self):
        # fehler sticht alles andere, auch ok=True
        self.assertEqual(la.ergebnis_wert({"ok": True, "fehler": "Frist von 1200 s überschritten"}), "fehler")
        self.assertEqual(la.ergebnis_wert({"ok": False, "fehler": "x", "themen": [{"erfuellt": False}]}), "fehler")

    def test_fehler_leer_zaehlt_nicht(self):
        self.assertEqual(la.ergebnis_wert({"ok": True, "fehler": ""}), "erfuellt")
        self.assertEqual(la.ergebnis_wert({"ok": True, "fehler": None}), "erfuellt")

    def test_jedes_wort_aus_der_tabelle(self):
        self.assertEqual(set(la._WORT), {"erfüllt", "nicht erfüllt", "nicht prüfbar"})
        for wort, wert in la._WORT.items():
            with self.subTest(wort=wort), mock.patch.object(la.abschluss, "wort", return_value=wort):
                self.assertEqual(la.ergebnis_wert({}), wert)

    def test_jedes_wort_aus_echten_ergebnissen(self):
        faelle = [
            ({"ok": True}, "erfuellt"),
            ({"ok": False, "themen": [{"thema": "TH1", "erfuellt": False}]}, "nicht_erfuellt"),
            ({"ok": False, "test": {"befehl": None, "rc": None},
              "themen": [{"thema": "TH1", "erfuellt": False, "zustand": "nicht_pruefbar"}]}, "nicht_pruefbar"),
        ]
        for d, wert in faelle:
            with self.subTest(d=d):
                self.assertEqual(la.ergebnis_wert(d), wert)

    def test_unbekanntes_wort_ist_nicht_erfuellt(self):
        for wort in ("vielleicht", "", None):
            with self.subTest(wort=wort), mock.patch.object(la.abschluss, "wort", return_value=wort):
                self.assertEqual(la.ergebnis_wert({}), "nicht_erfuellt")


class TestWert(unittest.TestCase):
    def test_ohne_test(self):
        self.assertIsNone(la.test_wert({}))
        self.assertIsNone(la.test_wert({"test": None}))
        self.assertIsNone(la.test_wert({"test": {}}))

    def test_ohne_befehl(self):
        self.assertIsNone(la.test_wert({"test": {"rc": 0}}))
        self.assertIsNone(la.test_wert({"test": {"befehl": None, "rc": 0}}))
        self.assertIsNone(la.test_wert({"test": {"befehl": "", "rc": 1}}))

    def test_rc_0_ist_gruen(self):
        self.assertEqual(la.test_wert({"test": {"befehl": "pytest", "rc": 0, "lauf": 4}}), "gruen")

    def test_rc_1_oder_none_ist_rot(self):
        self.assertEqual(la.test_wert({"test": {"befehl": "pytest", "rc": 1}}), "rot")
        self.assertEqual(la.test_wert({"test": {"befehl": "pytest", "rc": None}}), "rot")
        self.assertEqual(la.test_wert({"test": {"befehl": "pytest"}}), "rot")


if __name__ == "__main__":
    unittest.main()
