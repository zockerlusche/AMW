"""A2191: „Jetzt starten“ (planansicht.jetzt_starten) startet wie „Plan freigeben und starten“ über reihenfolge.starten –
p-Pakete startklar, Pflichtfelder geprüft, Plan-Stand gesetzt, Verteil-Runde. Der echte Weg, ohne Attrappe für reihenfolge.starten."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import json
import os
import tempfile
import unittest
from unittest import mock

from amw import arbeitspaket, db, fertigquelle, kern, planansicht, planung, reihenfolge, themen, verteilen
from tests import mit_thema


class JetztStarten(unittest.TestCase):
    def setUp(self):
        self.ordner = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.ordner.cleanup)
        u = mock.patch.dict(os.environ, {"AMW_DB": os.path.join(self.ordner.name, "amw.db")})
        u.start()
        self.addCleanup(u.stop)
        for k in ("AMW_AGENT", "AMW_PROJEKT"):
            os.environ.pop(k, None)
        self.con = db.anlegen(os.environ["AMW_DB"])
        self.addCleanup(self.con.close)
        with db.schreiben(self.con):
            self.pid = db.einfuegen(self.con, "projekt", name="P", angelegt_utc=db.jetzt())
        kern.agent_neu(self.con, self.pid, "TL", rolle="lead")
        kern.agent_neu(self.con, self.pid, "CC1")
        self.th = themen.neu(self.con, self.pid, "TL", "Anmeldung", pfleger="CC1")
        self.bid = mit_thema.bogen_neu(self.con, self.pid, "TL", "Anmelden", abnahme="Vorführung")
        self.voll = planung.schritt_setzen(self.con, self.pid, "TL", titel="SSO bauen", bogen_id=self.bid, agent="CC1",
                                           groesse="M", auftrag="Login mit Firmenkonto.")
        self.p = planung.schritt_setzen(self.con, self.pid, "TL", titel="Test", bogen_id=self.bid, groesse="S",
                                        auftrag="Test schreiben.", pruefbefehl="python -m unittest tests.test_x",
                                        dateibereich="amw/x.py")
        arbeitspaket.setzen(self.con, self.pid, "TL", self.p, art="p")
        self.luecke = planung.schritt_setzen(self.con, self.pid, "TL", titel="Lücke", bogen_id=self.bid, groesse="S")
        for aid in (self.voll, self.p):
            themen.verweise_setzen(self.con, self.pid, "TL", aid, [f"TH{self.th}"])
            fertigquelle.setzen(self.con, self.pid, "TL", aid, "commit")
        planansicht.freigeben(self.con, self.pid, kern.ENTWICKLER, self.bid, "grob")
        planansicht.freigeben(self.con, self.pid, kern.ENTWICKLER, self.bid, "plan")

    def test_jetzt_starten_geht_den_weg_von_reihenfolge_starten(self):
        runden = []
        echt_verteilen = verteilen.verteilen

        def runde(con, pid, *a, **k):
            runden.append(pid)
            return echt_verteilen(con, pid, *a, **k)

        with mock.patch.object(verteilen, "verteilen", runde):
            self.assertEqual(planansicht.jetzt_starten(self.con, self.pid, kern.ENTWICKLER), [1])
        self.assertEqual(runden, [self.pid])                                               # die Verteil-Runde lief an
        self.assertEqual(planung.bogen_zeile(self.con, self.pid, self.bid)["status"], "aktiv")
        self.assertEqual(arbeitspaket.lesen(self.con, self.p)["zustand"], "startklar")      # p-Paket startklar
        self.assertNotEqual(arbeitspaket.lesen(self.con, self.luecke)["zustand"], "startklar")   # Pflichtfelder fehlen
        stand = self.con.execute("SELECT text FROM plan_ereignis WHERE art = 'plan_stand' AND bogen_id = ?", (self.bid,)).fetchone()
        self.assertIsNotNone(stand)                                                        # Plan-Stand gesetzt
        self.assertIn(str(self.voll), json.loads(stand[0])["pakete"])
        info = self.con.execute("SELECT text FROM nachricht WHERE kurz LIKE 'M1 „%“ gestartet%'").fetchone()
        self.assertIsNotNone(info)                                                         # der Lead erfährt es
        self.assertIn(f"Noch nicht startklar: A{self.luecke}: Ziel (Auftrag), Thema, Fertig-Quelle", info[0])

    def test_ohne_attrappe_wie_plan_freigeben_und_starten(self):
        planansicht.jetzt_starten(self.con, self.pid, "TL")
        self.assertEqual(arbeitspaket.lesen(self.con, self.p)["zustand"], "startklar")
        self.assertIsNotNone(self.con.execute("SELECT 1 FROM plan_ereignis WHERE art = 'plan_stand' AND bogen_id = ?",
                                              (self.bid,)).fetchone())
        abw = reihenfolge.abweichung(self.con, self.pid, self.bid)
        assert abw is not None
        self.assertEqual(abw["bogen"], 0)


if __name__ == "__main__":
    unittest.main()
