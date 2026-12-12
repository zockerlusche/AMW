"""Nachbesserung nach roter Teilprüfung (Paket 2899): Prüfung C gibt C/rot auch aus den Teilprüfungen test-schreiben bzw.
test-ergaenzen (pruefung_c: „test-schreiben: <grund>“) – bei grüner Abnahme. Der Nachbesserungs-Auftrag nahm nur die Ausgaben von
Abnahme, Kurzsuite und Sprachprüfung und war dann leer (»«); der Arbeiter musste zurückfragen. Jetzt steht der Grund der
Teilprüfung im Befund des Auftrags, mit einem Satz, was verlangt ist."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import unittest

from amw import disponent

AUFTRAG = "Baue X."
GRUEN = {"befund": None, "ausgabe": "Ran 3 tests\n\nOK\n"}


def befund(grund, **teile):
    return dict({"code": "C/rot", "grund": grund, "abnahme": GRUEN, "regression": None, "sprache": None}, **teile)


class Teilpruefung(unittest.TestCase):
    def auftrag(self, b):
        return disponent._nachbessern(AUFTRAG, disponent._fehler(b))

    def test_test_schreiben_nennt_grund_und_verlangtes(self):
        grund = "der neue Test ist schon gegen den alten Stand grün – er prüft nichts"
        a = self.auftrag(befund("test-schreiben: " + grund, test_schreiben={"ok": False, "grund": grund, "tests": 3}))
        self.assertNotIn("»«", a)
        self.assertIn("test-schreiben: " + grund, a)
        self.assertIn("auf dem Start-Commit rot", a)                          # was verlangt ist, in einem Satz

    def test_test_schreiben_ohne_testdatei(self):
        a = self.auftrag(befund("test-schreiben: keine Testdatei", test_schreiben={"ok": False, "grund": "keine Testdatei", "tests": 3}))
        self.assertIn("test-schreiben: keine Testdatei", a)
        self.assertIn("auf dem Start-Commit rot", a)

    def test_test_ergaenzen_nennt_grund_und_verlangtes(self):
        a = self.auftrag(befund("test-ergaenzen: kein Test ausgeführt (2 übersprungen)",
                                test_ergaenzen={"tests": 2, "uebersprungen": 2}))
        self.assertNotIn("»«", a)
        self.assertIn("test-ergaenzen: kein Test ausgeführt (2 übersprungen)", a)
        self.assertIn("mindestens einen Test wirklich aus", a)

    def test_rote_abnahme_wie_bisher(self):
        a = self.auftrag(befund("Abnahme rot", abnahme={"befund": "C/rot", "ausgabe": "FAIL: test_x\nAssertionError"}))
        self.assertIn("FAIL: test_x\nAssertionError", a)
        self.assertNotIn("Teilprüfung", a)

    def test_ausgaben_und_teilpruefung_zusammen(self):
        a = self.auftrag(befund("test-schreiben: kein Test ausgeführt; Sprachprüfung: 2 neu",
                                test_schreiben={"ok": True, "tests": 0}, sprache={"befund": "C/rot", "ausgabe": "x.py:1 error"}))
        self.assertIn("test-schreiben: kein Test ausgeführt", a)
        self.assertIn("x.py:1 error", a)

    def test_ohne_befund_leer_wie_bisher(self):
        self.assertEqual(disponent._fehler(None), "")


if __name__ == "__main__":
    unittest.main()
