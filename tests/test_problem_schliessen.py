import tests.abschotten  # noqa: F401  (muss der erste Import sein)

import unittest

from amw.problem_schliessen import erledigt, schliessen, verwerfen, weiter

NAME = "Testperson"


def fall(**k):
    f = {"art": "halt", "gegenstand": "haengt", "g12": False, "grund_weg": False, "von_mensch": False}
    f.update(k)
    return f


class Absage(unittest.TestCase):
    def nein(self, ergebnis, *muss):
        darf, text = ergebnis
        self.assertFalse(darf)
        self.assertTrue(text.strip())
        for m in muss:
            self.assertIn(m, text)

    def ja(self, ergebnis):
        darf, text = ergebnis
        self.assertTrue(darf)


class Erledigt(Absage):
    def test_laeuft_und_fertig(self):
        self.assertTrue(erledigt(fall(gegenstand="laeuft")))
        self.assertTrue(erledigt(fall(gegenstand="fertig")))

    def test_anderes(self):
        self.assertFalse(erledigt(fall(gegenstand="haengt")))
        self.assertFalse(erledigt({}))

    def test_schliessen_ja(self):
        self.ja(schliessen(fall(gegenstand="fertig")))

    def test_schliessen_nein(self):
        self.nein(schliessen(fall(), mensch=NAME), "Lead", NAME)
        self.nein(schliessen(fall(g12=True), mensch=NAME), NAME)


class Verwerfen(Absage):
    def test_lead_mit_grund_ja(self):
        self.ja(verwerfen(fall(), "lead", "doppelt", mensch=NAME))

    def test_ohne_grund_nein(self):
        self.nein(verwerfen(fall(), "lead", "", mensch=NAME), "Grund", NAME)
        self.nein(verwerfen(fall(), "mensch", "  ", mensch=NAME), "Grund")

    def test_g12_mensch_ja(self):
        self.ja(verwerfen(fall(g12=True), "mensch", "erledigt sich", mensch=NAME))

    def test_g12_lead_nein(self):
        self.nein(verwerfen(fall(g12=True), "lead", "doppelt", mensch=NAME), NAME)

    def test_fremde_rolle_nein(self):
        self.nein(verwerfen(fall(), "arbeiter", "doppelt", mensch=NAME), "Lead", NAME)


class Weiter(Absage):
    def test_mensch_darf_immer(self):
        self.ja(weiter(fall(art="grenze", g12=True, von_mensch=True), "mensch", mensch=NAME))

    def test_grenze_lead_nein(self):
        self.nein(weiter(fall(art="grenze", grund_weg=True), "lead", mensch=NAME), NAME)

    def test_g12_lead_nein(self):
        self.nein(weiter(fall(g12=True, grund_weg=True), "lead", mensch=NAME), NAME)

    def test_von_mensch_mit_grund_weg_lead_nein(self):
        self.nein(weiter(fall(von_mensch=True, grund_weg=True), "lead", mensch=NAME), NAME)

    def test_von_mensch_mensch_ja(self):
        self.ja(weiter(fall(von_mensch=True), "mensch", mensch=NAME))

    def test_lead_grund_weg_ja(self):
        self.ja(weiter(fall(grund_weg=True), "lead", mensch=NAME))

    def test_lead_grund_besteht_nein(self):
        self.nein(weiter(fall(), "lead", mensch=NAME), "Lead", NAME)

    def test_fremde_rolle_nein(self):
        self.nein(weiter(fall(grund_weg=True), "arbeiter", mensch=NAME), NAME)

    def test_name_nicht_fest(self):
        darf, text = weiter(fall(art="grenze"), "lead", mensch="Jemand Anderes")
        self.assertIn("Jemand Anderes", text)
        darf, text = weiter(fall(art="grenze"), "lead")
        self.assertIn("der Mensch", text)


if __name__ == "__main__":
    unittest.main()
