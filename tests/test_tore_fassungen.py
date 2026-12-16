"""A2192: die Tore Grobplanung, Feinplanung, Umsetzung und Abschluss halten beim Schließen fest, mit welchen Themen und Fassungen
sie schlossen – wie das Konzept-Tor (themen.tor_geschlossen), am selben Ort (plan_ereignis, Ereignis tor_stand)."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import json

from amw import db, kern, planansicht, planung, themen, tore
from tests import gleich_schalter
from tests.test_tore import Basis


class ToreFassungen(Basis):
    def geschlossen(self, tor) -> dict:
        """Das jüngste tor_stand-Ereignis „zu“ des Tors (Test schlägt fehl, wenn es keins gibt)."""
        e = [json.loads(r[0]) for r in self.con.execute(
            "SELECT text FROM plan_ereignis WHERE projekt_id = ? AND art = ? ORDER BY id", (self.pid, tore.STAND))]
        zu = [x for x in e if x.get("tor") == tor and x.get("zu")]
        self.assertTrue(zu, f"kein tor_stand „zu“ für {tor}")
        return zu[-1]

    def fassung(self):
        return themen.status(self.con, themen.finden(self.con, self.pid, self.th))["fassung"]

    def erwartet(self):
        return [{"thema": themen.finden(self.con, self.pid, self.th)["id"], "fassung": self.fassung()}]

    def grob_zu(self):
        themen.freigeben(self.con, self.pid, kern.ENTWICKLER, self.th)
        for b in (self.m1, self.m2):
            planansicht.freigeben(self.con, self.pid, kern.ENTWICKLER, b, "grob")

    def m1_fertig(self):
        with db.schreiben(self.con):
            self.con.execute("UPDATE aufgabe SET status = 'fertig', fertig_utc = ?, beleg = 'abc1234' WHERE bogen_id = ?",
                             (db.jetzt(), self.m1))
        gleich_schalter.ausgeliefert(self.con, self.pid)                          # A3074: Versionen sind Pflicht
        planung.bogen_status(self.con, self.pid, kern.ENTWICKLER, self.m1, "fertig")

    def test_grobplanung(self):
        self.grob_zu()
        self.assertIn("Schritt Grobplanung abgeschlossen", tore.runde(self.con, self.pid))
        e = self.geschlossen("grobplanung")
        self.assertEqual(e["themen"], self.erwartet())
        self.assertIsNotNone(e["themen"][0]["fassung"])
        erste = self.fassung()
        themen.pflegen(self.con, self.pid, "CC1", self.th, "Neue Fassung.")        # neue Fassung: Tor auf, dann wieder zu
        self.assertIn("Schritt Grobplanung wieder offen", tore.runde(self.con, self.pid))
        themen.freigeben(self.con, self.pid, kern.ENTWICKLER, self.th)
        self.assertIn("Schritt Grobplanung abgeschlossen", tore.runde(self.con, self.pid))
        self.assertNotEqual(self.fassung(), erste)
        self.assertEqual(self.geschlossen("grobplanung")["themen"], self.erwartet())

    def test_feinplanung(self):
        self.bis_umsetzung()
        self.assertIn("Schritt Feinplanung abgeschlossen", tore.runde(self.con, self.pid))
        self.assertEqual(self.geschlossen("feinplanung")["themen"], self.erwartet())

    def test_umsetzung(self):
        self.bis_umsetzung()
        self.m1_fertig()
        self.assertIn("Schritt Umsetzung abgeschlossen", tore.runde(self.con, self.pid))
        self.assertEqual(self.geschlossen("umsetzung")["themen"], self.erwartet())

    def test_abschluss(self):
        self.bis_umsetzung()
        self.m1_fertig()
        tore.runde(self.con, self.pid)                                             # Abschlussbericht
        planansicht.freigeben(self.con, self.pid, kern.ENTWICKLER, self.m1, "abschluss")
        self.assertIn("Schritt Abschluss abgeschlossen", tore.runde(self.con, self.pid))
        self.assertEqual(self.geschlossen("abschluss")["themen"], self.erwartet())

    def test_wieder_offen_ohne_themen(self):
        self.grob_zu()
        tore.runde(self.con, self.pid)
        planansicht.zurueck(self.con, self.pid, kern.ENTWICKLER, self.m2, "grob", "anders")
        tore.runde(self.con, self.pid)
        r = self.con.execute("SELECT text FROM plan_ereignis WHERE art = ? ORDER BY id DESC LIMIT 1", (tore.STAND,)).fetchone()
        x = json.loads(r[0])
        self.assertEqual((x["tor"], x["zu"]), ("grobplanung", False))
        self.assertNotIn("themen", x)


if __name__ == "__main__":
    import unittest
    unittest.main()
