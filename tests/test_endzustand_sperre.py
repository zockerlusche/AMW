"""Endzustand (A2175): Eine fertige oder verworfene Aufgabe wird nicht wieder zu wartet/blockiert/läuft – Folgearbeit ist ein Nachtrag
(neue Aufgabe mit Bezug). Gilt für den Befehl wie für die AMW selbst (automatik)."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import os
import tempfile
import unittest

from amw import db, kern


class Endzustand(unittest.TestCase):
    def setUp(self):
        self.ordner = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.ordner.cleanup)
        self.con = db.anlegen(os.path.join(self.ordner.name, "t.db"))
        self.addCleanup(self.con.close)
        with db.schreiben(self.con):
            self.pid = db.einfuegen(self.con, "projekt", name="P", angelegt_utc=db.jetzt())
        kern.agent_neu(self.con, self.pid, "TL", rolle="lead")
        kern.agent_neu(self.con, self.pid, "CC1")
        self.aid = kern.aufgabe_neu(self.con, self.pid, "TL", "Speichern bauen", "CC1")

    def status(self):
        return self.con.execute("SELECT status FROM aufgabe WHERE id = ?", (self.aid,)).fetchone()[0]

    def beenden(self, wie):
        if wie == "fertig":
            kern.aufgabe_status(self.con, self.pid, "AMW", self.aid, "fertig", beleg="abc1234", automatik=True)
        else:
            kern.aufgabe_status(self.con, self.pid, "TL", self.aid, "verwerfen", beleg="A99")
        self.assertEqual(self.status(), "fertig" if wie == "fertig" else "verworfen")

    def test_wartet_blockiert_start_werden_abgelehnt(self):
        for wie in ("fertig", "verwerfen"):
            with self.subTest(wie=wie):
                if self.status() not in ("fertig", "verworfen"):
                    self.beenden(wie)
                ende = self.status()
                for neu in ("wartet", "blockiert", "start"):
                    with self.subTest(neu=neu), self.assertRaises(kern.AmwFehler) as f:
                        kern.aufgabe_status(self.con, self.pid, "CC1", self.aid, neu, auf="Entwickler")
                    self.assertIn(f"A{self.aid} ist {ende}", str(f.exception))
                    self.assertIn("nachtrag", str(f.exception))               # der Weg weiter wird genannt
                    self.assertEqual(self.status(), ende)                     # und nichts hat sich bewegt

    def test_verworfen_bleibt_verworfen(self):
        self.beenden("verwerfen")
        for neu in ("wartet", "blockiert", "start"):
            with self.subTest(neu=neu), self.assertRaises(kern.AmwFehler):
                kern.aufgabe_status(self.con, self.pid, "CC1", self.aid, neu, auf="Entwickler")
        self.assertEqual(self.status(), "verworfen")

    def test_auch_die_amw_selbst_wird_abgelehnt(self):
        self.beenden("fertig")
        for neu in ("wartet", "blockiert", "start"):
            with self.subTest(neu=neu), self.assertRaises(kern.AmwFehler):
                kern.aufgabe_status(self.con, self.pid, "AMW", self.aid, neu, auf="Entwickler", automatik=True)
        self.assertEqual(self.status(), "fertig")

    def test_nachtrag_bleibt_moeglich(self):
        self.beenden("fertig")
        neu = kern.aufgabe_nachtrag(self.con, self.pid, "CC1", self.aid, "Nachbessern", auftrag="Rand fehlt noch")
        self.assertNotEqual(neu, self.aid)
        self.assertEqual(self.status(), "fertig")

    def test_offene_aufgabe_wechselt_weiter_frei(self):
        kern.aufgabe_status(self.con, self.pid, "CC1", self.aid, "wartet", auf="Monitor: Probe")
        self.assertEqual(self.status(), "wartet")
        kern.aufgabe_status(self.con, self.pid, "CC1", self.aid, "blockiert", auf="Monitor: Probe")
        self.assertEqual(self.status(), "blockiert")


if __name__ == "__main__":
    unittest.main()
