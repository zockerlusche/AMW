"""A2175 (TH163 F2, Endzustand): wartet, blockiert und start auf einer fertigen oder verworfenen Aufgabe lehnt die AMW mit einem
Satz ab („A… ist fertig – Folgearbeit: aufgabe nachtrag“), wie schon beim Posten. Anlass 26.11.: die Kette setzte A2153 auf fertig,
20 s später setzte ein Agent „aufgabe wartet“, und die Aufgabe stand wieder auf wartet."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import contextlib
import io
import unittest

from amw import db, kern
from tests.test_wartegrund import Grund


class FertigBleibt(Grund):
    def abschliessen(self, status):
        with db.schreiben(self.con):                     # wie die Kette (auto_fertig): fertig mit Beleg
            self.con.execute("UPDATE aufgabe SET status = ?, beleg = 'x', fertig_utc = ? WHERE id = ?", (status, db.jetzt(), self.a))

    def status(self):
        return self.con.execute("SELECT status FROM aufgabe WHERE id = ?", (self.a,)).fetchone()[0]

    def test_fertig_und_verworfen_bleiben(self):
        for ende in ("fertig", "verworfen"):
            self.abschliessen(ende)
            for befehl, extra in (("wartet", {"auf": "Monitor: stapel:st66"}), ("blockiert", {"auf": "CC2"}), ("start", {})):
                for wer in ("CC1", "TL"):                                       # Besitzer und Lead gleich
                    with self.subTest(ende=ende, befehl=befehl, wer=wer):
                        with self.assertRaises(kern.AmwFehler) as f:
                            kern.aufgabe_status(self.con, self.pid, wer, self.a, befehl, **extra)
                        self.assertIn(f"A{self.a} ist {ende}", str(f.exception))
                        self.assertIn("aufgabe nachtrag", str(f.exception))
                        self.assertEqual(self.status(), ende)
            self.assertFalse(self.con.execute("SELECT 1 FROM wartegrund WHERE aufgabe_id = ? AND erledigt_utc IS NULL",
                                              (self.a,)).fetchone())           # kein Wartegrund blieb hängen

    def test_befehlszeile_lehnt_ab(self):
        self.abschliessen("fertig")
        fehler = io.StringIO()
        with contextlib.redirect_stderr(fehler):
            rc, aus = self.cli("--von", "CC1", "aufgabe", "wartet", str(self.a), "--auf", "Monitor: stapel:st66")
        self.assertNotEqual(rc, 0)
        self.assertIn(f"A{self.a} ist fertig", aus + fehler.getvalue())
        self.assertEqual(self.status(), "fertig")

    def test_offene_aufgabe_wie_bisher(self):
        kern.aufgabe_status(self.con, self.pid, "CC1", self.a, "wartet", auf="CC2")
        self.assertEqual(self.status(), "wartet")
        kern.aufgabe_status(self.con, self.pid, "CC1", self.a, "start")
        self.assertEqual(self.status(), "laeuft")


if __name__ == "__main__":
    unittest.main()
