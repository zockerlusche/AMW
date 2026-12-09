"""A2741 (F5578 A, CCamwTL #44366): Sind alle Gründe eines Pakets erledigt, während derselbe Agent ein anderes Paket laufen hat, hieß
die Meldung immer „als Nächstes dran, sobald A<laufendes> fertig ist“ – auch bei Prio sofort (A2738). Bei Prio sofort hat der Mensch
(oder der Lead in seinem Auftrag) schon entschieden: die Meldung sagt „zuerst dieses (Prio sofort) – das laufende A… mit
amw aufgabe wartet <nr> --auf A<dieses> beiseite“, ohne „amw aufgabe dazwischen“ (das fragte den Menschen noch einmal, F5577).
Ohne Prio sofort bleibt es bei „eins nach dem anderen“ (test_umfrage)."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner

from amw import db, kern, wartegrund
from tests.test_leitstand_daten import Grund


class Meldung(Grund):
    def melden(self, prio):
        lauf = kern.aufgabe_neu(self.con, self.pid, "TL", "Laufendes Stück", agent="CC1", rang=50)
        kern.aufgabe_status(self.con, self.pid, "CC1", lauf, "start")
        a = kern.aufgabe_neu(self.con, self.pid, "TL", "Eilig", agent="CC1", rang=1, prio=prio)
        kern.aufgabe_status(self.con, self.pid, "CC1", a, "wartet", auf="Monitor:Prüfung")
        wartegrund.von_hand(self.con, self.pid, "TL", a, "Monitor:Prüfung")             # der Grund ist erledigt
        with db.schreiben(self.con):
            wartegrund._melden(self.con, self.pid, self.con.execute("SELECT * FROM aufgabe WHERE id = ?", (a,)).fetchone(), "Prüfung grün")
        post = [r["kurz"] for r in kern.offene(self.con, self.pid, "CC1") if r["kurz"].startswith(f"A{a}: Prüfung grün")]
        self.assertTrue(post, "keine Meldung")
        return lauf, a, post[-1]

    def test_prio_sofort_zuerst_dieses(self):
        lauf, a, m = self.melden("sofort")
        self.assertIn("zuerst dieses (Prio sofort)", m)
        self.assertIn(f"das laufende A{lauf} mit amw aufgabe wartet {lauf} --auf A{a} beiseite", m)
        self.assertNotIn("dazwischen", m)                                              # keine zweite Frage an den Menschen
        self.assertNotIn("sobald", m)

    def test_ohne_prio_sofort_eins_nach_dem_anderen(self):
        lauf, a, m = self.melden(None)                                                  # Rang 1 vor 50, aber keine Prio sofort
        self.assertIn(f"als Nächstes dran, sobald A{lauf} fertig ist", m)
        self.assertNotIn("Prio sofort", m)


if __name__ == "__main__":
    import unittest
    unittest.main()
