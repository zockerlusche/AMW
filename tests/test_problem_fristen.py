import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import unittest

from amw import problem_fristen as pf


def _weg(art: str) -> pf.Sonderweg:
    weg = pf.sonderweg(art)
    assert weg is not None, art
    return weg


class VorgabeTest(unittest.TestCase):
    def test_rollen_vorgabe(self):
        self.assertEqual(pf.frist("irgendwas", "bauer"), 60)
        self.assertEqual(pf.frist("irgendwas", "pruefer"), 240)
        self.assertEqual(pf.frist("irgendwas", "lead"), 240)
        self.assertIsNone(pf.frist("irgendwas", "marcel"))

    def test_unbekannte_art_vorgabe_der_rolle(self):
        self.assertEqual(pf.frist("gibt_es_nicht", "bauer"), 60)
        self.assertEqual(pf.frist("gibt_es_nicht", "lead"), 240)
        self.assertIsNone(pf.s1("gibt_es_nicht"))
        self.assertFalse(pf.direkt_s4("gibt_es_nicht"))
        self.assertIsNone(pf.sonderweg("gibt_es_nicht"))

    def test_ausnahmen_bauer(self):
        self.assertEqual(pf.frist("pruefbitte_rot", "bauer"), 120)
        self.assertEqual(pf.frist("gesamtlauf_rot", "bauer"), 120)
        self.assertEqual(pf.frist("speichergrenze", "bauer"), 15)

    def test_ausnahmen_pruefer(self):
        self.assertEqual(pf.frist("headless_annahme", "pruefer"), 1440)
        self.assertEqual(pf.frist("nachbesserung_erfolglos", "pruefer"), 1440)

    def test_ausnahmen_lead(self):
        for art in ("planentwurf", "delta_freigabe", "abnahme_empfehlung", "thema_ohne_paket"):
            self.assertEqual(pf.frist(art, "lead"), 1440, art)
        self.assertEqual(pf.frist("main_rot", "lead"), 120)
        self.assertEqual(pf.frist("freigabe_fenster", "lead"), 15)
        self.assertTrue(pf.direkt_s4("freigabe_fenster"))

    def test_ausnahme_gilt_nur_fuer_ihre_rolle(self):
        self.assertEqual(pf.frist("speichergrenze", "lead"), 240)
        self.assertEqual(pf.frist("main_rot", "bauer"), 60)

    def test_unbekannte_rolle(self):
        with self.assertRaises(ValueError):
            pf.frist("main_rot", "gast")


class MarcelTest(unittest.TestCase):
    def test_zweiter_push(self):
        self.assertFalse(pf.marcel_zweiter_push(1439))
        self.assertTrue(pf.marcel_zweiter_push(1440))

    def test_co_und_lead(self):
        self.assertFalse(pf.co_und_lead_duerfen(4319, True, False))
        self.assertTrue(pf.co_und_lead_duerfen(4320, True, False))
        self.assertFalse(pf.co_und_lead_duerfen(5000, False, False))
        self.assertFalse(pf.co_und_lead_duerfen(5000, True, True))


class SonderwegTest(unittest.TestCase):
    def test_wartung_kette(self):
        self.assertEqual(pf.s1("wartung_kette"), (30, "S2", "starter"))
        self.assertEqual(pf.frist("wartung_kette", "starter"), 60)

    def test_versionsprobe(self):
        self.assertEqual(pf.s1("versionsprobe"), (30, "S3", "lead"))
        weg = _weg("versionsprobe")
        self.assertTrue(weg.einmal_neu)
        self.assertEqual(weg.frist, 240)
        self.assertEqual((weg.danach, weg.danach_nur_bei), ("S4", "sicherheit"))
        self.assertEqual(pf.frist("versionsprobe", "lead"), 240)

    def test_platz_reset(self):
        self.assertEqual(pf.s1("platz_reset"), (10, "S3", "lead"))
        self.assertEqual(pf.frist("platz_reset", "lead"), 240)

    def test_schlange_passt_nicht(self):
        self.assertIsNone(pf.s1("schlange_passt_nicht"))
        weg = _weg("schlange_passt_nicht")
        self.assertEqual((weg.stufe, weg.rolle, weg.frist), ("S2", "laufbesitzer", 60))
        self.assertEqual(pf.frist("schlange_passt_nicht", "laufbesitzer"), 60)

    def test_headless_und_co(self):
        erwartet = {
            "headless_haengt": "pruefer",
            "headless_start_3x": "schneider",
            "waechter_absage": "schneider",
            "fehlserie": "pruefer",
        }
        for art, rolle in erwartet.items():
            weg = _weg(art)
            self.assertEqual((weg.stufe, weg.rolle, weg.frist), ("S2", rolle, 240), art)
            self.assertEqual(pf.frist(art, rolle), 240, art)
            self.assertIsNone(pf.s1(art))

    def test_online_sync(self):
        self.assertEqual(pf.s1("online_sync"), (60, "S3", "lead"))
        weg = _weg("online_sync")
        self.assertEqual(weg.danach, "S4")
        self.assertEqual(pf.frist("online_sync", "lead"), 240)

    def test_gesamtlauf_zeitgrenze(self):
        weg = _weg("gesamtlauf_zeitgrenze")
        self.assertTrue(weg.einmal_neu)
        self.assertEqual((weg.stufe, weg.rolle, weg.frist), ("S3", "lead", 240))
        self.assertIsNone(pf.s1("gesamtlauf_zeitgrenze"))

    def test_gesamtlauf_rot(self):
        weg = _weg("gesamtlauf_rot")
        self.assertEqual((weg.stufe, weg.rolle, weg.frist), ("S2", "bauer", 120))

    def test_anbieter(self):
        weg = _weg("anbieter")
        self.assertEqual(weg.stufe, "S4")
        self.assertEqual(weg.parallel, ("S2", "lead"))
        self.assertTrue(pf.direkt_s4("anbieter"))

    def test_direkt_s4(self):
        for art in (
            "loeschen", "daten", "kosten", "rechte", "sicherheit", "aussen",
            "freigabe_fenster", "agent_neustart", "anbieter", "sicherung_2x", "platte_rot",
        ):
            self.assertTrue(pf.direkt_s4(art), art)
        self.assertFalse(pf.direkt_s4("main_rot"))


class EinstellungTest(unittest.TestCase):
    def test_rolle_ueberschreibt_vorgabe(self):
        e = {"bauer": 90}
        self.assertEqual(pf.frist("irgendwas", "bauer", e), 90)
        self.assertEqual(pf.frist("irgendwas", "pruefer", e), 240)

    def test_rolle_art_ueberschreibt_ausnahme(self):
        e = {"pruefer:headless_annahme": 720, "pruefer": 100}
        self.assertEqual(pf.frist("headless_annahme", "pruefer", e), 720)
        self.assertEqual(pf.frist("anderes", "pruefer", e), 100)

    def test_genaue_vorgabe_schlaegt_allgemeine_einstellung(self):
        self.assertEqual(pf.frist("speichergrenze", "bauer", {"bauer": 90}), 15)

    def test_einstellung_fuer_marcel(self):
        self.assertEqual(pf.frist("x", "marcel", {"marcel": 60}), 60)

    def test_leere_einstellung(self):
        self.assertEqual(pf.frist("main_rot", "lead", {}), 120)
        self.assertEqual(pf.frist("main_rot", "lead", None), 120)

    def test_ungueltige_einstellung(self):
        for e in ({"gast": 10}, {"bauer": 0}, {"bauer": "60"}, {"bauer:": 10}, {"bauer": True}):
            with self.assertRaises(ValueError, msg=repr(e)):
                pf.frist("x", "bauer", e)


class AendernTest(unittest.TestCase):
    def test_kuerzen(self):
        self.assertTrue(pf.darf_aendern("lead", 240, 120))
        self.assertTrue(pf.darf_aendern("marcel", 240, 120))
        self.assertFalse(pf.darf_aendern("bauer", 240, 120))

    def test_verlaengern_nur_marcel(self):
        self.assertTrue(pf.darf_aendern("marcel", 60, 120))
        self.assertFalse(pf.darf_aendern("lead", 60, 120))
        self.assertFalse(pf.darf_aendern("pruefer", 60, 120))

    def test_ungueltiger_neuer_wert(self):
        self.assertFalse(pf.darf_aendern("marcel", 60, 0))


if __name__ == "__main__":
    unittest.main()
