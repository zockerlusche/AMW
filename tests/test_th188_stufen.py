"""A2514 (TH188 Abschnitt 8): Stufe je Paket als Daten – programmiert, testet, Durchsicht, live oder zurückgerollt mit Grund.

Eine reine Funktion (amw.paketstufe.stufe) leitet aus den echten Zuständen des Pakets – jüngste Prüfung (offen/grün), Lauf läuft,
auto_fertig, Rücknahme des Fehlerwegs (A2463) – den Wert ab, den der Leitstand zeigt: Stufe, Chipfarbe, Grund.
"""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import unittest

from amw import paketstufe as ps

ALTE_WERTE = ("Start", "Bündel", "wartet auf Bündel", "Test als 1.", "02:00")


class Stufen(unittest.TestCase):
    def pruef(self, wert, stufe, farbe, grund=None):
        self.assertEqual(wert, {"stufe": stufe, "farbe": farbe, "grund": grund})
        for alt in ALTE_WERTE:
            self.assertNotIn(alt, " ".join(str(v) for v in wert.values()))

    def test_programmiert(self):
        self.pruef(ps.stufe(), "programmiert", "grau")

    def test_testet(self):
        self.pruef(ps.stufe(lauf_laeuft=True), "testet", "blau")

    def test_durchsicht(self):
        self.pruef(ps.stufe(pruefung="offen"), "durchsicht", "gelb")
        self.pruef(ps.stufe(pruefung="offen", lauf_laeuft=True), "durchsicht", "gelb")

    def test_live(self):
        self.pruef(ps.stufe(pruefung="gruen"), "live", "gruen")
        self.pruef(ps.stufe(pruefung="gruen", auto_fertig=True), "live", "gruen")
        self.pruef(ps.stufe(auto_fertig=True), "live", "gruen")

    def test_zurueckgerollt_mit_grund(self):
        self.pruef(ps.stufe(pruefung="gruen", auto_fertig=True, ruecknahme="Gesundheits-Check rot"),
                   "zurueckgerollt", "rot", "Gesundheits-Check rot")

    def test_zurueckgerollt_ohne_grundtext(self):
        """Eine Rücknahme ohne Text bleibt zurückgerollt – der Grund ist dann leer, aber vorhanden."""
        self.pruef(ps.stufe(ruecknahme=""), "zurueckgerollt", "rot", "")

    def test_rote_pruefung_ist_kein_eigener_zustand(self):
        """Keine erfundenen Zustände: eine rote Prüfung geht zurück ans Programmieren."""
        self.pruef(ps.stufe(pruefung="rot"), "programmiert", "grau")

    def test_stufen_und_farben(self):
        self.assertEqual(ps.STUFEN, ("programmiert", "testet", "durchsicht", "live", "zurueckgerollt"))
        self.assertEqual(set(ps.FARBE), set(ps.STUFEN))

    def test_aus_der_zustandsfunktion(self):
        """A2904: die Stufe kommt aus amw.zustand.zustand – gleiche Eingänge, gleiche Antwort wie die Zustandsfunktion."""
        from amw import zustand as zs
        for pr in (None, "offen", "gruen", "rot"):
            for lauf in (False, True):
                for auto in (False, True):
                    z = zs.zustand(status="laeuft", pruefung=pr, lauf_laeuft=lauf, auto_fertig=auto)
                    s = ps.stufe(pruefung=pr, lauf_laeuft=lauf, auto_fertig=auto)["stufe"]
                    self.assertEqual(s, "programmiert" if z["zustand"] == "nachbessern" else z["zustand"])


if __name__ == "__main__":
    unittest.main()
