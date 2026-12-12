"""Selbst-Weiter beim Wochenlimit räumt auf (Paket 2854, Marcel 12.12. 06:40 über TL #46628; Befund 586 Weckrufe an den Lead im Halt):
hebt die AMW den Halt von selbst auf (Wochenwechsel, Wert unter der Schwelle, Halt aus), schließt sie im selben Schritt die offene
Wochenlimit-Frage an den Menschen mit dem Vermerk „von selbst weiter: <Grund>“ – damit verschwindet auch die Warnung dazu."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import unittest

from amw import menschfrage
from tests.test_limithalt import WOCHE2, Grund


class SelbstWeiter(Grund):
    def frage(self):
        return self.con.execute("SELECT * FROM frage WHERE projekt_id = ? AND von = 'AMW' AND an = 'entwickler' ORDER BY id DESC LIMIT 1",
                                (self.pid,)).fetchone()

    def test_frage_geschlossen_und_keine_warnung(self):
        self.runde(96.0)
        f = self.frage()
        self.assertEqual(f["status"], "offen")
        self.assertTrue(menschfrage.offene(self.con, self.pid))
        self.runde(3.0, reset=WOCHE2)
        f = self.frage()
        self.assertNotEqual(f["status"], "offen")
        self.assertIn("von selbst weiter", f["antwort"])
        self.assertEqual(menschfrage.offene(self.con, self.pid), [])          # die Warnung im Leitstand kommt aus diesen offenen Fragen

    def test_halt_aus_raeumt_ebenso(self):
        self.runde(99.0)
        from amw import einstellungen
        einstellungen.speichern({"limit_halt": 0})
        self.runde(99.0)
        self.assertNotEqual(self.frage()["status"], "offen")


if __name__ == "__main__":
    unittest.main()
