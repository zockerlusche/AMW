import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import unittest
from datetime import datetime, timedelta

from amw import problem_s4 as s4

T0 = datetime(2026, 11, 1, 8, 0)


def h(n):
    return T0 + timedelta(hours=n)


def fall(**kw):
    werte = {"id": "F1", "seit": T0, "empfehlung": "zurückstellen", "ruecknehmbar": True}
    werte.update(kw)
    return s4.Fall(**werte)


class Nachfassen(unittest.TestCase):
    def test_vor_24h_nicht(self):
        self.assertFalse(s4.nachfassen_faellig(fall(), h(23.9)))

    def test_nach_24h_zweiter_push(self):
        self.assertTrue(s4.nachfassen_faellig(fall(), h(24)))

    def test_nur_einmal(self):
        self.assertFalse(s4.nachfassen_faellig(fall(zweiter_push=h(24)), h(30)))

    def test_beantwortet_nicht(self):
        self.assertFalse(s4.nachfassen_faellig(fall(beantwortet=True), h(30)))


class Entscheidung72h(unittest.TestCase):
    def test_vor_72h_nicht(self):
        self.assertFalse(s4.co_lead_darf_entscheiden(fall(), h(71)))
        with self.assertRaises(s4.S4Fehler):
            s4.co_lead_entscheiden(fall(), h(71), True, True)

    def test_nach_72h_mit_beiden_ja(self):
        e = s4.co_lead_entscheiden(fall(), h(72), True, True)
        self.assertEqual(e["entscheidung"], "zurückstellen")
        self.assertEqual(e["regel_von"], "B2913")

    def test_ein_ja_reicht_nicht(self):
        for co, lead in ((True, False), (False, True), (False, False)):
            with self.assertRaises(s4.S4Fehler):
                s4.co_lead_entscheiden(fall(), h(80), co, lead)

    def test_g12_nie(self):
        f = fall(g12=True)
        self.assertFalse(s4.co_lead_darf_entscheiden(f, h(1000)))
        with self.assertRaises(s4.S4Fehler) as k:
            s4.co_lead_entscheiden(f, h(1000), True, True)
        self.assertIn("G12", str(k.exception))

    def test_nicht_ruecknehmbar_nie(self):
        f = fall(ruecknehmbar=False)
        self.assertFalse(s4.co_lead_darf_entscheiden(f, h(1000)))
        with self.assertRaises(s4.S4Fehler):
            s4.co_lead_entscheiden(f, h(1000), True, True)

    def test_ohne_empfehlung_nicht(self):
        with self.assertRaises(s4.S4Fehler):
            s4.co_lead_entscheiden(fall(empfehlung=""), h(80), True, True)

    def test_beantwortet_nicht(self):
        self.assertFalse(s4.co_lead_darf_entscheiden(fall(beantwortet=True), h(80)))


class LeadStill(unittest.TestCase):
    def test_ohne_weckruf_nicht(self):
        self.assertFalse(s4.lead_still(None, None, h(10)))

    def test_vor_2h_nicht(self):
        self.assertFalse(s4.lead_still(h(0), None, h(1.9)))

    def test_nach_2h_still(self):
        self.assertTrue(s4.lead_still(h(0), None, h(2)))

    def test_antwort_nach_weckruf(self):
        self.assertFalse(s4.lead_still(h(0), h(1), h(5)))

    def test_alte_antwort_zaehlt_nicht(self):
        self.assertTrue(s4.lead_still(h(1), h(0), h(3)))

    def test_buendeln(self):
        faelle = [fall(id="A", lead="L1"), fall(id="B", lead="L1", beantwortet=True),
                  fall(id="C", lead="L2"), fall(id="D", lead="L1", g12=True)]
        q = s4.lead_still_buendeln(faelle, "L1")
        assert q is not None
        self.assertEqual(q["frage"], "Lead reagiert nicht – Agent neu starten?")
        self.assertEqual(q["an"], "mensch")
        self.assertEqual(q["faelle"], ["A", "D"])

    def test_buendeln_leer(self):
        self.assertIsNone(s4.lead_still_buendeln([fall(beantwortet=True)], ""))


class Regeln(unittest.TestCase):
    def test_gesamt(self):
        faelle = [fall(id="A", seit=h(0)), fall(id="B", seit=h(0), g12=True),
                  fall(id="C", seit=h(50)), fall(id="D", seit=h(0), zweiter_push=h(24))]
        s = s4.regeln(faelle, h(75), weckruf=h(72), lead_antwort=None)
        self.assertEqual(s.nachfassen, ["A", "B", "C"])
        self.assertEqual(s.entscheidbar, ["A", "D"])
        self.assertEqual(s.nur_marcel, ["B"])
        assert s.frage is not None
        self.assertEqual(s.frage["faelle"], ["A", "B", "C", "D"])

    def test_ohne_stillen_lead_keine_frage(self):
        s = s4.regeln([fall()], h(1), weckruf=h(0), lead_antwort=h(0.5))
        self.assertIsNone(s.frage)


if __name__ == "__main__":
    unittest.main()
