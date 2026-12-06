"""A2521 (CCamwTL #41649): Prüfung C der p-Pakete A2514/A2515 rechnete die volle Suite (regression_befehl des Projekts AMW =
„python -X utf8 -m amw.testlauf“, 310 Module) bis zur Frist – A2468 Punkt 12 griff nur für Fenster-Pakete und nur ohne eigene
Einstellung. Jetzt eine Regel für beide Wege (pruefung_c.regression_fuer): die feste Auswahl und ein voller amw.testlauf werden zum
Kurztest dieser Änderung gegen die Basis; andere eigene Befehle bleiben, „aus“ bleibt aus, ohne Basis wie bisher."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import unittest
from typing import Any
from unittest import mock

from amw import disponent, fensterpruefung, pruefung_c

VOLL = "python -X utf8 -m amw.testlauf"


class Regel(unittest.TestCase):
    def test_voller_testlauf_wird_kurztest(self):
        for r in (VOLL, pruefung_c.REGRESSION, "cd x && python -m amw.testlauf --frist 120"):
            self.assertEqual(pruefung_c.regression_fuer({"regression": r}, "abc1234"),
                             "python -X utf8 -m amw.testlauf --kurz --basis abc1234", r)

    def test_kurztest_und_fremde_befehle_bleiben(self):
        for r in ("python -m amw.testlauf --kurz --basis x", "npm test", None):
            self.assertEqual(pruefung_c.regression_fuer({"regression": r}, "abc1234"), r)
        self.assertEqual(pruefung_c.regression_fuer({"regression": VOLL}, ""), VOLL)            # ohne Basis wie bisher

    def test_fenster_weg_dieselbe_regel(self):
        self.assertIn("--kurz --basis abc1234", fensterpruefung.regression({"regression": VOLL}, "abc1234"))


class PPaketWeg(unittest.TestCase):
    def test_disponent_gibt_den_kurztest_an_pruefung_c(self):
        """Der Disponent ruft pruefung_c.pruefen mit regression_fuer(…, Basis des Platzes) – nie mit dem rohen Projekt-Befehl."""
        import inspect
        quelle = inspect.getsource(disponent)
        self.assertIn('regression=pruefung_c.regression_fuer(ab, v["basis"])', quelle)
        self.assertNotIn('regression=ab["regression"]', quelle)
        with mock.patch.object(pruefung_c, "regression_fuer", wraps=pruefung_c.regression_fuer) as w:
            self.assertEqual(w({"regression": VOLL}, "b"), "python -X utf8 -m amw.testlauf --kurz --basis b")


from tests import test_waechter as _w  # noqa: E402 – nur Aufbau und Hilfen, nicht die Klasse (sonst liefen ihre Tests hier mit)


class NieStartklar(unittest.TestCase):
    """A2521 (TL #41460 Punkt 4): der Wächter wollte das verworfene A2173 starten. Verworfene, fertige und geparkte Pakete sind
    nie startklar – weder in der Startfolge noch in pruefen()."""
    con: Any
    pid: int
    setUp, paket = _w.Waechter.setUp, _w.Waechter.paket                 # nur der Aufbau, nicht die Tests der Wächter-Klasse

    def test_verworfen_fertig_geparkt_nie(self):
        from amw import db, waechter
        a, b, c, d = (self.paket(t, bereiche=f"web/{t}/") for t in ("a", "b", "c", "d"))
        with db.schreiben(self.con):
            self.con.execute("UPDATE aufgabe SET status = 'verworfen', beleg = 'x' WHERE id = ?", (a,))
            self.con.execute("UPDATE aufgabe SET status = 'fertig', beleg = 'x' WHERE id = ?", (b,))
            self.con.execute("UPDATE aufgabe SET einstufung = 'geparkt' WHERE id = ?", (c,))
        self.assertEqual([x["id"] for x in waechter.reihenfolge(self.con, self.pid)], [d])
        for aid, wort in ((a, "verworfen"), (b, "fertig"), (c, "geparkt")):
            r = waechter.pruefen(self.con, self.pid, aid)
            self.assertFalse(r["ok"])
            self.assertIn(wort, r["grund"])


if __name__ == "__main__":
    unittest.main()
