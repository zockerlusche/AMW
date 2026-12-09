"""A2732 (aus Bericht D3673, A2685): die Ansichten projekte, start, projektweg und betrieb rechnet ein Hintergrund-Faden des Dienstes neu,
wenn sich die Datenbank geändert hat; ein Abruf liefert immer den letzten fertigen Stand und rechnet nie selbst (nur der allererste, wenn
es noch keinen Eintrag gibt). Der Abgleich nimmt denselben Stand (auch mit geliehener Verbindung keine zweite Rechnung), dazu
/api/projekte und /api/betrieb. Nach einer eigenen Handlung der Seite (POST) wartet der nächste Abruf wie bisher auf eine Rechnung."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import os
from unittest import mock

from amw import abgleich, db, kern, stand
from tests.test_stand import Grund


class Vorrechnen(Grund):
    """Probe-Ansicht „vor“ unter den vorgerechneten Ansichten, mit gezählten Rechnungen."""

    def setUp(self):
        super().setUp()
        b = mock.patch.dict(stand.BAUSTEINE, {}, clear=True)
        b.start()
        self.addCleanup(b.stop)
        v = mock.patch.object(stand, "VORRECHNEN", frozenset({"vor"}), create=True)
        v.start()
        self.addCleanup(v.stop)
        r = mock.patch.dict(os.environ, {"AMW_STAND_RUHE_S": "0.001"})          # wie im Dienst eine Ruhe > 0 (Tests sonst 0: sofort frisch)
        r.start()
        self.addCleanup(r.stop)
        self.n = 0

        def agenten(con, pid):
            self.n += 1
            return [r[0] for r in con.execute("SELECT kennung FROM agent WHERE projekt_id = ? AND entfernt_utc IS NULL ORDER BY id", (pid,))]
        stand.baustein("vor", "agenten")(agenten)

    def lesen(self):
        return stand.lesen(self.con, self.pid, "vor")

    def test_abruf_rechnet_nicht_selbst(self):
        self.assertEqual(self.lesen()["agenten"], ["TL", "CC1"])                # der erste Abruf darf einmal rechnen
        kern.agent_neu(self.con, self.pid, "CC2")                                 # die Datenbank ändert sich (Puls, Agent …)
        d = self.lesen()
        self.assertEqual(self.n, 1)                                               # kein zweites Rechnen im Abruf
        self.assertEqual(d["agenten"], ["TL", "CC1"])                             # der letzte fertige Stand
        self.assertEqual(d["_stand"]["quelle"], "stand")

    def test_der_takt_erneuert_den_stand(self):
        self.lesen()
        kern.agent_neu(self.con, self.pid, "CC2")
        stand.vorrechnen_runde()                                                  # der Hintergrund-Takt des Dienstes
        self.assertEqual(self.n, 2)
        self.assertEqual(self.lesen()["agenten"], ["TL", "CC1", "CC2"])
        self.assertEqual(self.n, 2)
        stand.vorrechnen_runde()                                                  # unverändert: keine Rechnung
        self.assertEqual(self.n, 2)

    def test_mit_ruhe_null_wie_bisher(self):
        """Tests (abschotten: Ruhe 0) schreiben und lesen sofort – dort rechnet der Abruf wie bisher."""
        with mock.patch.dict(os.environ, {"AMW_STAND_RUHE_S": "0"}):
            self.lesen()
            kern.agent_neu(self.con, self.pid, "CC2")
            self.assertEqual(self.lesen()["agenten"], ["TL", "CC1", "CC2"])

    def test_nur_gefragte_ansichten(self):
        stand.vorrechnen_runde()                                                  # noch nie gefragt: nichts zu tun
        self.assertEqual(self.n, 0)

    def test_abgleich_mit_geliehener_verbindung_rechnet_nicht(self):
        self.lesen()
        kern.agent_neu(self.con, self.pid, "CC2")
        con = db.verbinde(nur_lesen=True)
        self.addCleanup(con.close)
        with stand.leihen(con, stand.fassung()):
            zustand = {}
            d = stand.lesen(con, self.pid, "vor", zustand)
        self.assertEqual(self.n, 1)
        self.assertEqual(d["agenten"], ["TL", "CC1"])
        self.assertTrue(zustand["veraltet"])                                      # der Abgleich holt in der nächsten Runde nach

    def test_nach_eigener_handlung_wartet_der_abruf(self):
        self.lesen()
        kern.agent_neu(self.con, self.pid, "CC2")
        stand.handlung()                                                          # POST der Seite: sie will ihre Änderung sehen
        self.assertEqual(self.lesen()["agenten"], ["TL", "CC1", "CC2"])
        self.assertEqual(self.n, 2)


class Angemeldet(Grund):
    def test_die_vier_ansichten_und_der_abgleich(self):
        from amw import workbench  # noqa: F401 – meldet die Bausteine an
        self.assertEqual(set(stand.VORRECHNEN), {"projekte", "start", "projektweg", "betrieb"})
        self.assertIn("betrieb", stand.BAUSTEINE)                                 # /api/betrieb kommt aus dem Stand
        self.assertEqual(abgleich.STAND_WEGE.get("/api/projekte"), "projekte")
        self.assertEqual(abgleich.STAND_WEGE.get("/api/betrieb"), "betrieb")
        self.assertTrue(callable(getattr(stand, "vorrechnen_starten", None)))


if __name__ == "__main__":
    import unittest
    unittest.main()
