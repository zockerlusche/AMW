import tests.abschotten  # noqa: F401
import unittest
from typing import Any, List

from amw import problem_regel_gesamtlauf as g
from amw.problem_regel_gesamtlauf import Testergebnis as T


def _fall(e) -> g.Fallvorschlag:
    assert e.fall is not None, "Fall erwartet"
    return e.fall


class WiederholungTest(unittest.TestCase):
    def test_ohne_rote_tests_gruen(self):
        e = g.nach_wiederholung("L1", [], [])
        self.assertTrue(e.gruen)
        self.assertEqual(e.wackelt, ())
        self.assertIsNone(e.fall)

    def test_wiederholung_gruen_lauf_gruen_test_wackelt(self):
        e = g.nach_wiederholung("L1", ["t_a"], [T("L1", "t_a", g.GRUEN)])
        self.assertTrue(e.gruen)
        self.assertEqual(e.wackelt, ("t_a",))
        self.assertEqual(e.rot, ())
        self.assertIsNone(e.fall)
        self.assertEqual(len(e.pakete), 1)
        p = e.pakete[0]
        self.assertEqual((p.titel, p.art, p.test, p.lauf),
                         ("Test stabilisieren", "headless", "t_a", "L1"))

    def test_bleibt_rot_fall_an_s2_bauer_2h(self):
        e = g.nach_wiederholung("L1", ["t_a"], [T("L1", "t_a", g.ROT)])
        self.assertFalse(e.gruen)
        self.assertEqual(e.rot, ("t_a",))
        self.assertEqual(e.pakete, ())
        f = _fall(e)
        self.assertEqual((f.stufe, f.rolle, f.frist_min, f.art),
                         ("S2", "bauer", 120, "gesamtlauf_rot"))
        self.assertEqual(f.tests, ("t_a",))
        self.assertIn("t_a", f.grund)

    def test_gemischt(self):
        e = g.nach_wiederholung("L1", ["t_b", "t_a"],
                                [T("L1", "t_a", g.GRUEN), T("L1", "t_b", g.ROT)])
        self.assertFalse(e.gruen)
        self.assertEqual(e.wackelt, ("t_a",))
        self.assertEqual(e.rot, ("t_b",))
        self.assertEqual([p.test for p in e.pakete], ["t_a"])
        self.assertEqual(_fall(e).rolle, "bauer")

    def test_gruen_aus_anderem_lauf_zaehlt_nicht(self):
        e = g.nach_wiederholung("L1", ["t_a"], [T("L2", "t_a", g.GRUEN)])
        self.assertFalse(e.gruen)
        self.assertEqual(e.wackelt, ())
        self.assertEqual(e.rot, ("t_a",))
        self.assertEqual(_fall(e).stufe, "S2")

    def test_rot_im_lauf_schlaegt_gruen_aus_anderem_lauf(self):
        e = g.nach_wiederholung("L1", ["t_a"],
                                [T("L1", "t_a", g.ROT), T("L2", "t_a", g.GRUEN)])
        self.assertFalse(e.gruen)

    def test_nicht_wiederholt_bleibt_rot(self):
        e = g.nach_wiederholung("L1", ["t_a"], [])
        self.assertFalse(e.gruen)
        self.assertEqual(e.rot, ("t_a",))

    def test_rot_in_wiederholung_bleibt_auch_bei_spaeterem_gruen(self):
        e = g.nach_wiederholung("L1", ["t_a"],
                                [T("L1", "t_a", g.ROT), T("L1", "t_a", g.GRUEN)])
        self.assertFalse(e.gruen)

    def test_einstellung_wirkt_auf_frist(self):
        e = g.nach_wiederholung("L1", ["t_a"], [], {"bauer:gesamtlauf_rot": 90})
        self.assertEqual(_fall(e).frist_min, 90)

    def test_unbekanntes_ergebnis(self):
        with self.assertRaises(ValueError):
            g.nach_wiederholung("L1", ["t_a"], [T("L1", "t_a", "gelb")])

    def test_lauf_ohne_kennung(self):
        with self.assertRaises(ValueError):
            g.nach_wiederholung("", ["t_a"], [])


class ZeitgrenzeTest(unittest.TestCase):
    def test_erste_zeitgrenze_neu_einreihen(self):
        z = g.nach_zeitgrenze("L1", 0)
        self.assertEqual(z.aktion, g.NEU_EINREIHEN)
        self.assertFalse(z.zaehlt_als_rot)
        self.assertIsNone(z.fall)

    def test_zweite_zeitgrenze_s3_lead_4h(self):
        z = g.nach_zeitgrenze("L1", 1)
        self.assertEqual(z.aktion, g.FALL)
        self.assertFalse(z.zaehlt_als_rot)
        f = _fall(z)
        self.assertEqual((f.stufe, f.rolle, f.frist_min, f.art),
                         ("S3", "lead", 240, "gesamtlauf_zeitgrenze"))

    def test_zeitgrenze_ist_nie_bauerfall(self):
        for n in (0, 1, 2):
            z = g.nach_zeitgrenze("L1", n)
            self.assertTrue(z.fall is None or z.fall.rolle == "lead")

    def test_ungueltige_anzahl(self):
        ungueltig: List[Any] = [-1, True, 1.0]
        for n in ungueltig:
            with self.assertRaises(ValueError):
                g.nach_zeitgrenze("L1", n)


if __name__ == "__main__":
    unittest.main()
