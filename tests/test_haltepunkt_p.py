"""A2891 (TH180 OP4, Nacharbeit M28 #47085): ein Haltepunkt lässt nichts dahinter starten – auch keine p-Pakete. Der Wächter
(waechter.pruefen, über den der Disponent p-Pakete startet) fragt verteilen.haltepunkt_grund(con, pid, aid, "start"): Stopp und die
Haltepunkte mit Wirkung (Backup, Volltest, Pause) halten den Start mit eigener Regel und eigenem Text, ein Prüfpunkt hält ihn nicht
(er hält nur den Live-Schritt). Nach dem „weiter“ des Menschen startet das Paket."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
from unittest import mock

from amw import haltepunkte as hp, kern, verteilen, waechter
from tests import test_hand_pause as th


class Grund(th.Grund):
    def setUp(self):
        super().setUp()
        self.vor = kern.aufgabe_neu(self.con, self.pid, "TL", "Vorher", "TL", auftrag="noch nicht fertig")
        self.plan = [{"zeile": 1, "pakete": [self.vor]}, {"zeile": 2, "pakete": [self.aid]}]
        p = mock.patch.object(verteilen, "haltepunkt_weg", lambda con, pid, ereignisse=None: self.plan)
        p.start()
        self.addCleanup(p.stop)

    def setzen(self, art):
        return hp.setzen(self.con, self.pid, self.plan, {"paket": self.vor}, art, kern.ENTWICKLER)["id"]


class Halten(Grund):
    def test_ohne_haltepunkt_startet(self):
        self.assertTrue(self.pruefen()["ok"], self.pruefen())

    def test_stopp_hinter_vorher_haelt_p_paket_bis_weiter(self):
        h = self.setzen("stopp")
        r = self.pruefen()
        self.assertFalse(r["ok"])
        self.assertEqual(r["regel"], waechter.HALTEPUNKT)
        self.assertTrue(r["grund"].startswith(waechter.REGELN[waechter.HALTEPUNKT]), r["grund"])
        self.assertIn("Stopp", r["grund"])
        self.assertTrue(r["warten"])                                                        # vorübergehend: später wieder prüfen
        hp.weiter(self.con, self.pid, h, kern.ENTWICKLER, "mensch")
        self.assertTrue(self.pruefen()["ok"], self.pruefen())

    def test_backup_und_volltest_halten_auch(self):
        for art in ("backup", "volltest"):
            h = self.setzen(art)
            r = self.pruefen()
            self.assertEqual(r["regel"], waechter.HALTEPUNKT, art)
            hp.weiter(self.con, self.pid, h, kern.ENTWICKLER, "mensch")

    def test_pruefpunkt_haelt_den_start_nicht(self):
        self.setzen("pruefpunkt")
        self.assertTrue(self.pruefen()["ok"], self.pruefen())

    def test_eigene_regel_mit_eigenem_text(self):
        self.assertNotIn(waechter.HALTEPUNKT, range(1, 21))                                 # 1–20 sind vergeben
        self.assertIn("Haltepunkt", waechter.REGELN[waechter.HALTEPUNKT])
        self.assertIn(waechter.HALTEPUNKT, waechter.WARTEN)
