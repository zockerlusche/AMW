"""A2325: ein verworfener Vorgänger zählt beim Bündeln wie ein fertiger – er hält seinen Nachfolger nicht aus dem Bündel (B2942:
A2171 hielt A2172, A2185 hielt A2186 aus 1.206.0). Ein offener Vorgänger hält ihn weiter heraus."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import unittest

from amw import buendel_zusammensetzen as bz, db, kern
from tests.test_buendel_zusammensetzen import T1, T2, Grund


class Ordnen(unittest.TestCase):
    def test_erledigt_vorgaenger_haelt_nicht(self):
        b = {"id": 2, "abgenommen": T1}
        self.assertEqual(bz.ordnen([b], {2: [1]}, {1}), ([b], []))
        reihe, raus = bz.ordnen([b], {2: [1]}, set())
        self.assertEqual((reihe, [p["id"] for p in raus]), ([], [2]))
        self.assertIn("A1", raus[0]["grund"])


class Verworfen(Grund):
    def status(self, aid, status):
        with db.schreiben(self.con):
            self.con.execute("UPDATE aufgabe SET status = ?, beleg = 'Test' WHERE id = ?", (status, aid))

    def test_verworfener_vorgaenger_haelt_nicht(self):
        a = kern.aufgabe_neu(self.con, self.pid, "TL", "verworfen", "CC1")
        b = self.fenster("Nachfolger", T1, {"lib/b.py": "B = 1\n"})
        c = self.fenster("unabhängig", T2, {"lib/c.py": "C = 1\n"})
        self.nach(a, b)
        self.status(a, "verworfen")
        r = self.los()
        self.assertTrue(r["ok"], r)
        self.assertEqual((self.drin(r), self.raus(r)), ([b, c], {}))

    def test_offener_vorgaenger_haelt_weiter(self):
        a = kern.aufgabe_neu(self.con, self.pid, "TL", "wartet noch", "CC1")
        b = self.fenster("Nachfolger", T1, {"lib/b.py": "B = 1\n"})
        self.nach(a, b)
        self.status(a, "wartet")
        r = self.los()
        self.assertEqual(self.drin(r), [])
        self.assertIn(f"A{a}", self.raus(r)[b])
        self.assertIn("nicht fertig und nicht im Bündel", self.raus(r)[b])


if __name__ == "__main__":
    unittest.main()
