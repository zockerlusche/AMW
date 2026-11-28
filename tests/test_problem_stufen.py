"""A2267: Stufenwechsel S1 bis S4 nach Fristablauf (reine Logik)."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import unittest

from amw import problem_stufen as ps


class Stufenwechsel(unittest.TestCase):
    def test_neuer_fall_auf_s1(self):
        f = ps.eroeffnen("frage", jetzt=0)
        self.assertEqual(f.stufe, "S1")
        self.assertEqual(len(f.verlauf), 1)
        self.assertTrue(f.verlauf[0].grund)

    def test_fristablauf_genau_eine_stufe_mit_verlauf(self):
        f = ps.eroeffnen("frage", jetzt=0)
        self.assertIs(ps.nach_frist(f, 59, 60), f)
        f = ps.nach_frist(f, 60, 60)
        self.assertEqual(f.stufe, "S2")
        f = ps.nach_frist(f, 120, 60)
        self.assertEqual(f.stufe, "S3")
        f = ps.nach_frist(f, 180, 60)
        self.assertEqual(f.stufe, "S4")
        self.assertEqual([(w.von, w.nach) for w in f.verlauf],
                         [(None, "S1"), ("S1", "S2"), ("S2", "S3"), ("S3", "S4")])
        self.assertTrue(all(w.grund for w in f.verlauf))
        self.assertEqual(f.seit, 180)

    def test_lead_ist_nicht_das_ende_s4_bleibt(self):
        self.assertEqual(ps.naechste("S2"), "S3")
        self.assertIsNone(ps.naechste("S4"))
        f = ps.Fall(stufe="S4", seit=0)
        self.assertIs(ps.nach_frist(f, 10 ** 6, 60), f)

    def test_s1_misslingt_sofort_s2(self):
        f = ps.misslungen(ps.eroeffnen("frage", jetzt=0), jetzt=5)
        self.assertEqual(f.stufe, "S2")
        self.assertEqual(f.verlauf[-1].von, "S1")
        self.assertIn("misslungen", f.verlauf[-1].grund)
        self.assertIs(ps.misslungen(f, 6), f)

    def test_online_sync_ueberspringt_s2(self):
        f = ps.eroeffnen("sync", jetzt=0, online_sync=True)
        g = ps.nach_frist(f, 60, 60)
        self.assertEqual(g.stufe, "S3")
        self.assertIn("Online-Sync", g.verlauf[-1].grund)
        self.assertEqual(ps.misslungen(f, 1).stufe, "S3")
        self.assertEqual(ps.nach_frist(g, 120, 60).stufe, "S4")

    def test_freigabe_wartet_nach_15_min_an_s4(self):
        f = ps.eroeffnen(ps.FREIGABE_WARTET, jetzt=0)
        self.assertEqual(f.stufe, "S1")
        self.assertIs(ps.nach_frist(f, 15 * 60 - 1, 10 ** 6), f)
        g = ps.nach_frist(f, 15 * 60, 10 ** 6)
        self.assertEqual(g.stufe, "S4")
        self.assertIn("15 min", g.verlauf[-1].grund)

    def test_direkt_an_s4(self):
        for anlass in ("loeschen", "daten", "kosten_grenzen_lockern", "rechte_sicherheit", "aussenwirkung",
                       "freigabe_im_fenster", "agent_neustart", "anbieter_freigeben"):
            with self.subTest(anlass=anlass):
                f = ps.eroeffnen(anlass, jetzt=0)
                self.assertEqual(f.stufe, "S4")
                self.assertTrue(f.verlauf[0].grund)
        self.assertIn("G12", ps.DIREKT_S4["aussenwirkung"])

    def test_keine_anderen_spruenge(self):
        f = ps.eroeffnen("irgendwas", jetzt=0)
        for t in (100, 200, 300):
            vorher = f.stufe
            f = ps.nach_frist(f, t, 100)
            self.assertEqual(ps.STUFEN.index(f.stufe), ps.STUFEN.index(vorher) + 1)

    def test_unbekannte_stufe(self):
        with self.assertRaises(ValueError):
            ps.naechste("S5")


if __name__ == "__main__":
    unittest.main()
