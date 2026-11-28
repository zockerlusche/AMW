"""A2221 (Abschlussprüfung M16, D2167, TH164): „Weiter“ beendet eine aktive Pause über denselben Weg wie der Pause-Knopf – Ereignis
pause_aus, Verlauf „Pause aufgehoben“, Zeitplan und Ausfall-Prüfung ohne Pause. Ein Halt ohne Pause bleibt wie bisher."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import os
import tempfile
import unittest
from unittest import mock

from amw import aktionen, db, kern, pause, verlauf_quellen, zeitplan

ARTEN = (pause.AN, pause.AUS)


class WeiterBeendetPause(unittest.TestCase):
    def setUp(self):
        self.ordner = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.ordner.cleanup)
        u = mock.patch.dict(os.environ, {"AMW_DB": os.path.join(self.ordner.name, "amw.db"), "LOCALAPPDATA": os.path.join(self.ordner.name, "lad")})
        u.start()
        self.addCleanup(u.stop)
        self.con = db.anlegen(os.environ["AMW_DB"])
        self.addCleanup(self.con.close)
        with db.schreiben(self.con):
            self.pid = db.einfuegen(self.con, "projekt", name="P", angelegt_utc=db.jetzt())
        kern.agent_neu(self.con, self.pid, "TL", rolle="lead")
        kern.agent_neu(self.con, self.pid, "CC1")

    def pausen_verlauf(self):
        return [(e["art"], e["von"], e["text"]) for e in verlauf_quellen.gesamt(self.con, self.pid, [], lambda e: "umsetzung") if e["art"] in ARTEN]

    def offene_halte(self):
        return self.con.execute("SELECT count(*) FROM sperre WHERE projekt_id = ? AND art = 'halt' AND aufgehoben_utc IS NULL",
                                (self.pid,)).fetchone()[0]

    def test_weiter_beendet_die_pause(self):
        pause.an(self.con, self.pid, kern.ENTWICKLER, grund="Mittag")
        self.assertTrue(pause.zustand(self.con, self.pid)["an"])
        self.assertEqual(zeitplan.pause_lage(self.con, self.pid)[0], True)
        n = kern.weiter(self.con, self.pid, kern.ENTWICKLER, "alle")
        self.assertEqual(n, 1)
        self.assertEqual(self.offene_halte(), 0)
        self.assertIsNone(pause._letzte(self.con, self.pid))                 # pause_an gilt nicht mehr – Verteilung und Ausfall-Prüfung
        self.assertEqual(pause.zustand(self.con, self.pid), {"an": False})
        self.assertEqual(zeitplan.pause_lage(self.con, self.pid), (False, None))
        self.assertEqual(self.pausen_verlauf(), [("pause_an", kern.ENTWICKLER, "Pause für alles – Mittag"),
                                                 ("pause_aus", kern.ENTWICKLER, "Pause aufgehoben")])
        pause.an(self.con, self.pid, "TL", grund="wieder")                  # danach lässt sich die Pause wieder einschalten
        self.assertTrue(pause.zustand(self.con, self.pid)["an"])

    def test_weiter_ueber_die_workbench(self):
        pause.an(self.con, self.pid, "TL", bis="2099-01-01T12:00:00Z", grund="Update")
        r = aktionen.ausfuehren(self.con, self.pid, "/api/weiter", {"fuer": "alle"}, kanal="seite")
        self.assertEqual(r, {"aufgehoben": 1})
        self.assertIsNone(pause._letzte(self.con, self.pid))
        self.assertEqual([x[0] for x in self.pausen_verlauf()], ["pause_an", "pause_aus"])

    def test_weiter_hebt_pause_und_weitere_halte_auf(self):
        kern.halt(self.con, self.pid, "TL", "alle", "Umbau")
        pause.an(self.con, self.pid, "TL", grund="Mittag")
        self.assertEqual(kern.weiter(self.con, self.pid, "TL", "alle"), 2)
        self.assertEqual(self.offene_halte(), 0)
        self.assertIsNone(pause._letzte(self.con, self.pid))

    def test_weiter_fuer_einen_agenten_laesst_die_pause(self):
        pause.an(self.con, self.pid, "TL", grund="Mittag")
        kern.halt(self.con, self.pid, "TL", "CC1", "nur CC1")
        self.assertEqual(kern.weiter(self.con, self.pid, "TL", "CC1"), 1)
        self.assertTrue(pause.zustand(self.con, self.pid)["an"])
        self.assertEqual([x[0] for x in self.pausen_verlauf()], ["pause_an"])

    def test_gegenprobe_halt_ohne_pause(self):
        kern.halt(self.con, self.pid, "TL", "alle", "Umbau")
        self.assertEqual(kern.weiter(self.con, self.pid, "TL", "alle"), 1)
        self.assertEqual(self.offene_halte(), 0)
        self.assertEqual(self.pausen_verlauf(), [])
        self.assertEqual(self.con.execute("SELECT count(*) FROM plan_ereignis WHERE projekt_id = ? AND art IN (?, ?)",
                                          (self.pid, *ARTEN)).fetchone()[0], 0)

    def test_weiter_ohne_halt(self):
        self.assertEqual(kern.weiter(self.con, self.pid, "TL", "alle"), 0)
        self.assertEqual(self.pausen_verlauf(), [])


if __name__ == "__main__":
    unittest.main()
