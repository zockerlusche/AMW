"""A2561: Haltepunkte mit Wirkung – Backup, Volltest jetzt, Pause.

- backup: `amw sichern` an der Stelle, hebt sich bei grün selbst auf; rot bleibt stehen, bis der Mensch weiter sagt.
- volltest: der Nacht-Volltest läuft sofort; rot geht in den Fehlerweg (TH188, A2463), der Haltepunkt bleibt rot bis behoben (neuer
  Volltest grün, sobald main weiter ist) oder zurückgerollt.
- pause: Pause für alles über pause.py (A2138) mit bis; endet mit bis oder weiter (A2188).
"""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import datetime
import json
import os
import tempfile
import unittest
from unittest import mock

from amw import db, haltepunkte as hp, kern, pause, zurueckrollen

PLAN = [{"zeile": 1, "pakete": [10, 11]}, {"zeile": 2, "pakete": [20, 21]}, {"zeile": 3, "pakete": [30]}]
DAVOR = {10, 11}                                         # alles vor „hinter Zeile 1“ fertig
MENSCH = kern.ENTWICKLER


class Grund(unittest.TestCase):
    def setUp(self):
        self.ordner = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.ordner.cleanup)
        self.pfad = os.path.join(self.ordner.name, "amw.db")
        u = mock.patch.dict(os.environ, {"AMW_DB": self.pfad, "LOCALAPPDATA": os.path.join(self.ordner.name, "lad")})
        u.start()
        self.addCleanup(u.stop)
        for k in ("AMW_AGENT", "AMW_PROJEKT"):
            os.environ.pop(k, None)
        self.con = db.anlegen(self.pfad)
        self.addCleanup(self.con.close)
        with db.schreiben(self.con):
            self.pid = db.einfuegen(self.con, "projekt", name="Produkt", angelegt_utc=db.jetzt())
        kern.agent_neu(self.con, self.pid, "TL", rolle="lead")
        kern.agent_neu(self.con, self.pid, "CC1")
        for name in ("pause_an", "weiter"):
            w = mock.patch(f"amw.waechter.{name}")
            w.start()
            self.addCleanup(w.stop)

    def setze(self, art, bis=None, zeile=1):
        return hp.setzen(self.con, self.pid, PLAN, {"zeile": zeile}, art, MENSCH, bis=bis)["id"]

    def ev(self):
        return hp.lesen(self.con, self.pid)

    def zustand(self, hid, fertig=DAVOR):
        return next(h for h in hp.zustaende(PLAN, self.ev(), fertig) if h["id"] == hid)

    def wirken(self, fertig=DAVOR):
        return hp.wirken(self.con, self.pid, PLAN, fertig)


class Setzen(Grund):
    def test_arten_und_bis(self):
        for art in ("backup", "volltest"):
            self.setze(art)
            with self.assertRaises(hp.HaltepunktFehler):           # bis nur bei der Pause
                self.setze(art, bis="2h", zeile=2)
        with self.assertRaises(hp.HaltepunktFehler):               # Pause ohne Ende geht nicht
            self.setze("pause")
        with self.assertRaises(hp.HaltepunktFehler):
            self.setze("pause", bis="irgendwann")
        self.setze("pause", bis="90min")
        with self.assertRaises(hp.HaltepunktFehler):               # jede Art einmal je Stelle
            self.setze("backup")

    def test_wirkung_haelt_wie_ein_stopp(self):
        h = self.setze("volltest")
        w = hp.wartegruende(PLAN, self.ev())
        self.assertEqual(sorted(w), [20, 21, 30])
        self.assertEqual(w[20][0]["schritt"], "start")
        self.assertIn("Volltest hinter Zeile 1", hp.wartegrund(PLAN, self.ev(), 20, "start"))
        self.assertEqual(self.zustand(h, fertig=())["zustand"], hp.AKTIV)
        with mock.patch.object(hp, "_volltest_rechnen") as v:      # nicht erreicht: nichts geschieht
            self.assertEqual(self.wirken(fertig={10}), [])
        v.assert_not_called()


class Backup(Grund):
    def test_gruen_hebt_sich_selbst_auf(self):
        h = self.setze("backup")
        with mock.patch.object(hp, "_sichern", return_value="C:/s/sicherung.db") as s:
            z = self.wirken()
            self.assertEqual(self.wirken(), [])                     # verbraucht: kein zweites Backup
        s.assert_called_once()
        self.assertIn("Backup grün", z[0])
        e = self.zustand(h)
        self.assertEqual(e["zustand"], hp.GELAUFEN)
        self.assertEqual(e["durch"], "Backup grün")
        self.assertEqual(hp.wartegruende(PLAN, self.ev(), DAVOR), {})

    def test_rot_bleibt_bis_der_mensch_weiter_sagt(self):
        h = self.setze("backup")
        with mock.patch.object(hp, "_sichern", side_effect=OSError("Platte voll")) as s:
            self.wirken()
            self.wirken()
        s.assert_called_once()
        self.assertEqual(self.zustand(h)["zustand"], hp.ROT)
        self.assertIn("Platte voll", hp.wartegrund(PLAN, self.ev(), 20, "start", DAVOR))
        hp.weiter(self.con, self.pid, h, MENSCH, "mensch")
        self.assertEqual(self.zustand(h)["zustand"], hp.GELAUFEN)

    def test_echte_sicherung(self):
        h = self.setze("backup")
        self.wirken()
        w = self.zustand(h)["wirkung"]
        self.assertEqual(w["ergebnis"], "gruen")
        self.assertTrue(os.path.isfile(w["ziel"]))


class Volltest(Grund):
    def fehlerweg(self, zurueck=()):
        with db.schreiben(self.con):
            return db.einfuegen(self.con, "plan_ereignis", projekt_id=self.pid, zeit_utc=db.jetzt(), von="AMW", art=zurueckrollen.ART,
                                text=json.dumps({"quelle": "nacht", "version": "1.2.0", "commits": {"12": ["c1"], "13": ["c2"]},
                                                 "entschieden": {}, "zurueck": list(zurueck), "erledigt": False}))

    def zurueck(self, fid, nrs):
        d = json.loads(self.con.execute("SELECT text FROM plan_ereignis WHERE id = ?", (fid,)).fetchone()[0])
        d.update(zurueck=nrs, versionen=["1.2.1"], erledigt=True)
        with db.schreiben(self.con):
            self.con.execute("UPDATE plan_ereignis SET text = ? WHERE id = ?", (json.dumps(d), fid))

    def test_gruen_hebt_sich_selbst_auf(self):
        h = self.setze("volltest")
        with mock.patch.object(hp, "_volltest_rechnen", return_value={"gruen": True, "sha": "a" * 40, "rc": 0, "lauf": 5, "rot": []}), \
                mock.patch.object(hp, "_fehlerweg") as f:
            self.wirken()
        f.assert_not_called()
        self.assertEqual(self.zustand(h)["zustand"], hp.GELAUFEN)
        self.assertEqual(self.zustand(h)["durch"], "Volltest grün")

    def rot(self, h, fid):
        rot = {"gruen": False, "sha": "b" * 40, "rc": 1, "lauf": 6, "rot": ["test_x"]}
        with mock.patch.object(hp, "_volltest_rechnen", return_value=rot), \
                mock.patch.object(hp, "_fehlerweg", return_value=({"status": "frist"}, fid)) as f:
            self.wirken()
        f.assert_called_once_with(self.con, self.pid, "b" * 40, ["test_x"])
        self.assertEqual(self.zustand(h)["zustand"], hp.ROT)

    def test_rot_fehlerweg_bleibt_rot_bis_zurueckgerollt(self):
        h = self.setze("volltest")
        fid = self.fehlerweg()
        self.rot(h, fid)
        self.assertIn("bis behoben oder zurückgerollt", hp.wartegrund(PLAN, self.ev(), 20, "start", DAVOR))
        with self.assertRaises(hp.HaltepunktFehler):               # auch der Mensch hebt ihn nicht auf
            hp.weiter(self.con, self.pid, h, MENSCH, "mensch")
        with mock.patch.object(hp, "_main_stand", return_value="b" * 40), mock.patch.object(hp, "_volltest_rechnen") as v:
            self.wirken()                                          # main unverändert: kein neuer Volltest
            self.zurueck(fid, [12])
            self.wirken()                                          # erst eins von zwei zurück
            self.assertEqual(self.zustand(h)["zustand"], hp.ROT)
            self.zurueck(fid, [12, 13])
            self.wirken()
        v.assert_not_called()
        e = self.zustand(h)
        self.assertEqual(e["zustand"], hp.GELAUFEN)
        self.assertIn("zurückgerollt (1.2.1)", e["durch"])

    def test_rot_bis_behoben(self):
        h = self.setze("volltest")
        self.rot(h, self.fehlerweg())
        gruen = {"gruen": True, "sha": "c" * 40, "rc": 0, "lauf": 7, "rot": []}
        nochmal_rot = dict(gruen, gruen=False, sha="d" * 40, rc=1)
        with mock.patch.object(hp, "_main_stand", return_value="d" * 40), \
                mock.patch.object(hp, "_volltest_rechnen", return_value=nochmal_rot), mock.patch.object(hp, "_fehlerweg") as f:
            self.wirken()                                          # main weiter, Volltest noch rot: kein zweiter Fehlerweg
        f.assert_not_called()
        self.assertEqual(self.zustand(h)["zustand"], hp.ROT)
        with mock.patch.object(hp, "_main_stand", return_value="c" * 40), mock.patch.object(hp, "_volltest_rechnen", return_value=gruen):
            self.wirken()
        self.assertEqual(self.zustand(h)["zustand"], hp.GELAUFEN)
        self.assertIn("behoben", self.zustand(h)["durch"])

    def test_sofort_zurueck_hebt_gleich_auf(self):
        h = self.setze("volltest")
        fid = self.fehlerweg(zurueck=[12, 13])
        with mock.patch.object(hp, "_volltest_rechnen", return_value={"gruen": False, "sha": "b" * 40, "rc": 1, "lauf": 6, "rot": []}), \
                mock.patch.object(hp, "_fehlerweg", return_value=({"status": "zurueck"}, fid)):
            self.wirken()
        self.assertEqual(self.zustand(h)["zustand"], hp.GELAUFEN)

    def test_lief_nicht_rot_ohne_fehlerweg(self):
        h = self.setze("volltest")
        with mock.patch.object(hp, "_volltest_rechnen", side_effect=hp.HaltepunktFehler("Arbeitsbaum verschoben")), \
                mock.patch.object(hp, "_main_stand", return_value="e" * 40), mock.patch.object(hp, "_fehlerweg") as f:
            self.wirken()
            self.wirken()                                          # main unverändert: nicht gleich nochmal
        f.assert_not_called()
        self.assertEqual(self.zustand(h)["zustand"], hp.ROT)
        hp.weiter(self.con, self.pid, h, MENSCH, "mensch")         # ohne Fehlerweg darf der Mensch weiter sagen

    def test_fehlerweg_ueber_nacht_rot_ab_letztem_gruenen(self):
        with db.schreiben(self.con):
            db.einfuegen(self.con, "plan_ereignis", projekt_id=self.pid, zeit_utc=db.jetzt(), von="AMW", art="klick_nacht",
                         text=json.dumps({"sha": "g" * 40, "rc": 0}))
        fid = self.fehlerweg()                                     # ein älterer Fehler zählt nicht als neuer

        def nacht_rot(con, pid, repo, gruen, rot, rote):
            self.fehlerweg()
            return {"status": "frist", "pakete": [12, 13]}
        with mock.patch.object(hp, "_repo", return_value="C:/repo"), \
                mock.patch.object(zurueckrollen, "nacht_rot", side_effect=nacht_rot) as n:
            r, neu = hp._fehlerweg(self.con, self.pid, "b" * 40, ["test_x"])
        n.assert_called_once_with(self.con, self.pid, "C:/repo", "g" * 40, "b" * 40, ["test_x"])
        self.assertEqual(r["status"], "frist")
        self.assertGreater(neu, fid)


class Pause(Grund):
    def test_pause_mit_bis_endet_mit_weiter(self):
        h = self.setze("pause", bis="2h")
        self.wirken(fertig={10})                                   # nicht erreicht: keine Pause
        self.assertIsNone(pause.aktuell(self.con, self.pid))
        z = self.wirken()
        self.assertIn("Pause an", z[0])
        p = pause.aktuell(self.con, self.pid)
        self.assertEqual(p["haltepunkt"], h)
        jetzt = datetime.datetime.now(datetime.timezone.utc)
        bis = datetime.datetime.strptime(p["bis"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=datetime.timezone.utc)
        self.assertAlmostEqual((bis - jetzt).total_seconds(), 7200, delta=120)   # 2h ab dem Erreichen
        self.assertEqual(self.zustand(h)["zustand"], hp.ERREICHT)
        self.assertIn(20, hp.wartegruende(PLAN, self.ev(), DAVOR))
        self.assertEqual(self.wirken(), [])                         # keine zweite Pause
        hp.weiter(self.con, self.pid, h, MENSCH, "mensch")
        self.assertIsNone(pause.aktuell(self.con, self.pid))
        self.assertEqual(self.zustand(h)["zustand"], hp.GELAUFEN)
        self.assertEqual(len([e for e in self.ev() if e["art"] == hp.WEITER]), 1)

    def test_pause_endet_mit_bis(self):
        bis = (datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(minutes=30)).strftime("%Y-%m-%dT%H:%M:%SZ")
        h = self.setze("pause", bis=bis)
        self.wirken()
        self.assertEqual(pause.aktuell(self.con, self.pid)["bis"], bis)
        with mock.patch("amw.db.jetzt", return_value="2099-01-01T00:00:00Z"):
            self.assertEqual(pause.runde(self.con), [(self.pid, "Pause vorbei")])
        self.assertIsNone(pause.aktuell(self.con, self.pid))
        e = self.zustand(h)
        self.assertEqual(e["zustand"], hp.GELAUFEN)
        self.assertIn("Pause vorbei", e["durch"])

    def test_pause_aus_von_hand_macht_ihn_gelaufen(self):
        h = self.setze("pause", bis="1h")
        self.wirken()
        pause.aus(self.con, self.pid, "TL")
        self.assertEqual(self.zustand(h)["zustand"], hp.GELAUFEN)

    def test_schon_eine_pause_an_wartet(self):
        h = self.setze("pause", bis="1h")
        pause.an(self.con, self.pid, "TL", grund="von Hand")
        self.assertEqual(self.wirken(), [])
        self.assertIsNone(self.zustand(h)["wirkung"])
        pause.aus(self.con, self.pid, "TL")
        self.wirken()
        self.assertEqual(pause.aktuell(self.con, self.pid)["haltepunkt"], h)

    def test_ende_schon_vorbei(self):
        h = self.setze("pause", bis="2020-01-01T00:00Z")
        self.wirken()
        self.assertIsNone(pause.aktuell(self.con, self.pid))
        self.assertEqual(self.zustand(h)["zustand"], hp.GELAUFEN)


if __name__ == "__main__":
    unittest.main()
