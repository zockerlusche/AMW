"""A2904: eine Zustandsfunktion für Leitstand und Umsetzung – wartet, gesperrt (mit Grund), programmiert, testet, Durchsicht,
nachbessern und live aus Prüfung, Lauf und Auslieferung (amw.zustand.zustand, reine Funktion).
"""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import unittest

from amw import zustand as zs


class Zustaende(unittest.TestCase):
    def pruef(self, wert, zustand, grund=None):
        self.assertEqual(wert, {"zustand": zustand, "grund": grund})

    def test_liste(self):
        self.assertEqual(zs.ZUSTAENDE, ("wartet", "gesperrt", "programmiert", "testet", "durchsicht", "nachbessern", "live"))

    def test_wartet(self):
        self.pruef(zs.zustand(), "wartet")
        self.pruef(zs.zustand(status="wartet"), "wartet")

    def test_gesperrt_mit_grund(self):
        self.pruef(zs.zustand(status="wartet", sperre="F12"), "gesperrt", "F12")
        self.pruef(zs.zustand(status="laeuft", sperre="Lauf L7"), "gesperrt", "Lauf L7")
        self.pruef(zs.zustand(sperre=""), "gesperrt", "")

    def test_programmiert(self):
        self.pruef(zs.zustand(status="laeuft"), "programmiert")

    def test_testet(self):
        self.pruef(zs.zustand(status="laeuft", lauf_laeuft=True), "testet")
        self.pruef(zs.zustand(lauf_laeuft=True, sperre="F12"), "testet")

    def test_durchsicht(self):
        self.pruef(zs.zustand(pruefung="offen"), "durchsicht")
        self.pruef(zs.zustand(pruefung="offen", lauf_laeuft=True, sperre="Prüfung"), "durchsicht")

    def test_nachbessern_nach_roter_pruefung(self):
        self.pruef(zs.zustand(status="laeuft", pruefung="rot"), "nachbessern", "rot")
        self.pruef(zs.zustand(pruefung="rot", lauf_laeuft=True), "nachbessern", "rot")

    def test_nachbessern_nach_ruecknahme(self):
        self.pruef(zs.zustand(pruefung="gruen", auto_fertig=True, ruecknahme="Gesundheits-Check rot"),
                   "nachbessern", "Gesundheits-Check rot")
        self.pruef(zs.zustand(ruecknahme=""), "nachbessern", "")

    def test_live(self):
        self.pruef(zs.zustand(pruefung="gruen"), "live")
        self.pruef(zs.zustand(auto_fertig=True), "live")
        self.pruef(zs.zustand(auto_fertig=True, pruefung="offen", sperre="F12"), "live")

    def test_immer_ein_bekannter_zustand(self):
        for st in (None, "wartet", "laeuft", "blockiert"):
            for sp in (None, "F1"):
                for pr in (None, "offen", "gruen", "rot"):
                    for lauf in (False, True):
                        for auto in (False, True):
                            for rn in (None, "x"):
                                w = zs.zustand(st, sp, pr, lauf, auto, rn)
                                self.assertIn(w["zustand"], zs.ZUSTAENDE)
                                if w["zustand"] in ("gesperrt", "nachbessern"):
                                    self.assertIsNotNone(w["grund"])
                                else:
                                    self.assertIsNone(w["grund"])


if __name__ == "__main__":
    unittest.main()
