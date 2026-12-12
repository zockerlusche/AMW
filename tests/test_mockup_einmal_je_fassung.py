"""A2898 (F5619, F5620 nach F5617): Die Mockup-Abnahme fragt je Fassung genau einmal – ist die Frage zu dieser Fassung schon
beantwortet, legt ein weiteres „wartet“ der Aufgabe keine neue an; erst eine neue Fassung fragt neu (und ersetzt eine offene)."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import unittest

from amw import dokumente, kern
from tests.test_dokumente import Grund


class EinmalJeFassung(Grund):
    def setUp(self):
        super().setUp()
        self.aid = kern.aufgabe_neu(self.con, self.pid, "TL", "Anmeldeseite", agent="CC1")
        kern.aufgabe_status(self.con, self.pid, "CC1", self.aid, "laeuft")
        self.did = dokumente.ablegen(self.con, self.pid, "CC1", self.datei("m.html", "<p>Fassung 1</p>"), "Anmeldung", "mockup",
                                     aufgabe=self.aid)

    def abnahmen(self):
        return [dict(r) for r in self.con.execute(
            "SELECT id, status, kurz FROM frage WHERE projekt_id = ? AND von = 'AMW' AND aufgabe_id = ? ORDER BY id", (self.pid, self.aid))]

    def wartet(self, i):
        kern.aufgabe_status(self.con, self.pid, "CC1", self.aid, "laeuft")
        kern.aufgabe_status(self.con, self.pid, "CC1", self.aid, "wartet", wartet_auf=f"Probe {i}", auf=f"Monitor: Probe {i}")

    def test_abgenommen_dann_wartet_keine_neue_frage(self):
        (f1,) = self.abnahmen()
        self.assertEqual(f1["status"], "offen")
        self.assertIn("Fassung 1", f1["kurz"])
        kern.frage_antworten(self.con, self.pid, f1["id"], "option", dokumente.ABNEHMEN, "seite")
        for i in range(2):                                   # wie A2877: zweimal „wartet“ nach der Abnahme
            self.wartet(i)
        self.assertEqual([(f["id"], f["status"]) for f in self.abnahmen()], [(f1["id"], "beantwortet")])
        self.assertEqual(dokumente.mockup_vorlegen(self.con, self.pid, aid=self.aid), [])
        self.assertEqual(dokumente.mockup_vorlegen(self.con, self.pid, did=self.did), [])

    def test_aendern_dann_wartet_keine_neue_frage_erst_neue_fassung(self):
        (f1,) = self.abnahmen()
        kern.frage_antworten(self.con, self.pid, f1["id"], "option", dokumente.AENDERN, "seite", anmerkung="Knopf größer")
        self.wartet(0)
        self.assertEqual(len(self.abnahmen()), 1)            # dieselbe Fassung: nicht neu fragen
        dokumente.version(self.con, self.pid, "CC1", self.did, self.datei("m2.html", "<p>Fassung 2</p>"))
        f = self.abnahmen()
        self.assertEqual(len(f), 2)
        self.assertEqual((f[0]["status"], f[1]["status"]), ("beantwortet", "offen"))
        self.assertIn("Fassung 2", f[1]["kurz"])

    def test_wartet_bei_offener_frage_keine_zweite(self):
        self.wartet(0)
        self.assertEqual(len(self.abnahmen()), 1)

    def test_neue_fassung_ersetzt_offene(self):
        (f1,) = self.abnahmen()
        dokumente.version(self.con, self.pid, "CC1", self.did, self.datei("m2.html", "<p>Fassung 2</p>"))
        f = self.abnahmen()
        self.assertEqual([x["status"] for x in f], ["verworfen", "offen"])
        self.assertEqual(f[0]["id"], f1["id"])
        self.assertIn("Fassung 2", f[1]["kurz"])
        verlauf = self.con.execute("SELECT text FROM frage_verlauf WHERE frage_id = ? AND art = 'nachtrag'", (f1["id"],)).fetchall()
        self.assertTrue(any(f"Ersetzt durch F{f[1]['id']}" in r[0] for r in verlauf))
        self.wartet(0)
        self.assertEqual(len(self.abnahmen()), 2)            # die neue Fassung ist gefragt – kein drittes Mal


if __name__ == "__main__":
    unittest.main()
