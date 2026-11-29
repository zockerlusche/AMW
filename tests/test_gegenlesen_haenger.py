"""A2307 (TH163 F4, F5412): Wächter im Dienst für Gegenleser, deren Prozess ganz weggefallen ist.

Vorher galt ein Gegenleser ohne Ergebnis erst nach LAEUFT_H (2 h) als nicht mehr laufend – auch wenn sein Prozess längst tot war.
Jetzt: angestoßen, kein Ergebnis, Prozess tot (nach ANLAUF_S) → einmal neu angestoßen (Ereignis thema_gegenlesen_weggefallen);
fällt auch der zweite weg → Gegenlesen endet mit Fehler, Meldung an den Pfleger (Problem-Leiter TH178, bis dahin die Meldung aus
A2305). Ein lebender Prozess, ein fertiges Ergebnis, ein Anstoßen im Anlauf oder älter als LAEUFT_H bleiben unberührt."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import datetime
import inspect
import os
from unittest import mock

from amw import db, dienst, gegenlesen, kern, themen
from tests.test_gegenlesen import Basis

SPAETER = datetime.timedelta(seconds=gegenlesen.ANLAUF_S + 60)


class Waechter(Basis):
    def setUp(self):
        super().setUp()
        self.tot = set()
        s = mock.patch.object(gegenlesen, "LEBT", side_effect=lambda p: p not in self.tot)
        s.start()
        self.addCleanup(s.stop)

    def runde(self, nach=SPAETER):
        return gegenlesen.waechter(self.con, jetzt=datetime.datetime.now(datetime.timezone.utc) + nach)

    def eingereicht(self):
        return themen.pflegen(self.con, self.pid, "CC1", self.tid, "Anmeldung mit Firmen-Konto.")

    def weg(self):
        return [e for e in gegenlesen._ereignisse(self.con, self.pid, self.tid, gegenlesen.WEGGEFALLEN)]

    def test_toter_prozess_einmal_neu_dann_ein_fall(self):
        nr = self.eingereicht()
        self.assertEqual(len(self.gestartet), 1)
        self.tot.add(4711)
        aus = self.runde()
        self.assertEqual(len(aus), 1)
        self.assertIn("weggefallen – einmal neu angestoßen", aus[0])
        self.assertEqual(self.gestartet[-1], (self.pid, self.tid, nr))                         # einmal neu, über den Starter
        self.assertEqual(len(self.gestartet), 2)
        self.assertEqual([(e["fassung"], e["prozess"], e["neu"]) for e in self.weg()], [(nr, 4711, True)])
        l = gegenlesen.laeuft(self.con, self.pid, self.tid, nr)
        assert l is not None
        self.assertTrue(l["neustart"])
        self.assertEqual(l["prozess"], 4711)                                                    # Attrappe gibt wieder 4711
        self.assertEqual(self.st()["status"], "arbeit")                                         # liest wieder
        self.assertEqual(self.runde(datetime.timedelta(seconds=10)), [])                        # der neue ist im Anlauf
        aus = self.runde()                                                                      # auch der zweite ist weg
        self.assertEqual(len(aus), 1)
        self.assertIn("zweimal weggefallen", aus[0])
        self.assertEqual(len(self.gestartet), 2)                                                # kein drittes Mal
        self.assertIsNone(gegenlesen.laeuft(self.con, self.pid, self.tid, nr))
        e = gegenlesen.letztes(self.con, self.pid, self.tid)
        assert e is not None
        self.assertIn("zweimal weggefallen", e["fehler"])
        self.assertEqual(self.st()["status"], "dich")                                           # ein Fehler sperrt das Thema nicht
        art, kurz, text = self.post("CC1")[-1]
        self.assertEqual(art, "meldung")
        self.assertIn("Gegenlesen von Fassung 1 ging nicht", kurz)
        self.assertIn("Problem-Leiter (TH178)", text)
        self.assertEqual(self.runde(), [])                                                      # danach Ruhe

    def test_neue_runde_zaehlt_neu(self):
        nr = self.eingereicht()
        self.tot.add(4711)
        self.runde()
        gegenlesen.abschliessen(self.con, self.pid, self.tid, nr, {"einwaende": "Keine Einwände.", "usd": 0.01, "modell": "opus"})
        themen.zurueck(self.con, self.pid, kern.ENTWICKLER, self.tid, "anders")
        self.eingereicht()
        aus = self.runde()
        self.assertIn("einmal neu angestoßen", aus[0])                                          # die neue Fassung hat wieder einen Neustart

    def test_lebender_prozess_bleibt(self):
        self.eingereicht()
        self.assertEqual(self.runde(), [])
        self.assertEqual((len(self.gestartet), self.weg()), (1, []))

    def test_im_anlauf_nicht(self):
        self.eingereicht()
        self.tot.add(4711)
        self.assertEqual(self.runde(datetime.timedelta(seconds=10)), [])
        self.assertEqual(len(self.gestartet), 1)

    def test_fertig_nicht(self):
        nr = self.eingereicht()
        self.tot.add(4711)
        gegenlesen.abschliessen(self.con, self.pid, self.tid, nr, {"einwaende": "Keine Einwände.", "usd": 0.01, "modell": "opus"})
        self.assertEqual(self.runde(), [])
        self.assertEqual(len(self.gestartet), 1)

    def test_aelter_als_laeuft_h_nicht(self):
        self.eingereicht()
        self.tot.add(4711)
        with db.schreiben(self.con):
            self.con.execute("UPDATE plan_ereignis SET zeit_utc = '2026-11-01T08:00:00Z' WHERE art = ?", (gegenlesen.ANGESTOSSEN,))
        self.assertEqual(self.runde(), [])                                                      # kein Neustart alter Fälle
        self.assertEqual(len(self.gestartet), 1)

    def test_gegenlesen_inzwischen_aus(self):
        nr = self.eingereicht()
        self.tot.add(4711)
        os.environ["AMW_GEGENLESEN_AUS"] = "1"
        aus = self.runde()
        self.assertIn("inzwischen aus", aus[0])
        self.assertEqual(len(self.gestartet), 1)
        self.assertIsNone(gegenlesen.laeuft(self.con, self.pid, self.tid, nr))

    def test_neustart_geht_nicht(self):
        nr = self.eingereicht()
        self.tot.add(4711)
        with mock.patch.object(gegenlesen, "STARTER", side_effect=OSError("kein python")):
            aus = self.runde()
        self.assertIn("Neustart ging nicht", aus[0])
        self.assertIsNone(gegenlesen.laeuft(self.con, self.pid, self.tid, nr))
        self.assertIn("kein python", self.post("CC1")[-1][2])

    def test_dienst_ruft_den_waechter(self):
        self.assertIn("gegenlesen.waechter(self.con)", inspect.getsource(dienst.Dienst.aufsicht))


if __name__ == "__main__":
    import unittest
    unittest.main()
