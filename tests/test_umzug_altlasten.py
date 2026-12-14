"""A2940 (TH200 B5/K3): Umzug Altlast – M18 wird Laufende Pflege neben dem Projektweg, nie abgenommen; vorher gesichert, nur auf
Kommando. Der Teil „Leitbild nach Rahmen“ entfällt (Lead 13.12., TH200 F9 D6/K4): das Leitbild bleibt unberührt."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import glob
import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from unittest import mock

from amw import abschlusslage, db, kern, umzug_altlasten as ua


class Grund(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        p = mock.patch.dict(os.environ, {"AMW_WORK": os.path.join(self.tmp.name, "work")})
        p.start()
        self.addCleanup(p.stop)
        self.pfad = os.path.join(self.tmp.name, "daten", "amw.db")
        self.con = db.anlegen(self.pfad)
        self.addCleanup(lambda: self.con.close())
        p = mock.patch.object(db, "db_pfad", lambda: self.pfad)
        p.start()
        self.addCleanup(p.stop)
        with db.schreiben(self.con):
            pid = db.einfuegen(self.con, "projekt", name="Shop", angelegt_utc=db.jetzt(),
                               leitbild=json.dumps({"ziel": "Ein Shop"}))
        assert pid is not None
        self.pid: int = pid
        kern.agent_neu(self.con, self.pid, "TL", rolle="lead")

    def bogen(self, nr, titel="Wartung", status="aktiv", pid=None):
        with db.schreiben(self.con):
            return db.einfuegen(self.con, "bogen", projekt_id=pid or self.pid, nr=nr, titel=titel, ziel="", status=status,
                                angelegt_von="TL", angelegt_utc=db.jetzt())

    def sicherungen(self):
        return glob.glob(os.path.join(os.path.dirname(self.pfad), "sicherung*.db"))

    def ereignisse(self, bid, art):
        return self.con.execute("SELECT * FROM plan_ereignis WHERE bogen_id = ? AND art = ? ORDER BY id", (bid, art)).fetchall()


class Umzug(Grund):
    def test_m18_wird_laufende_pflege(self):
        self.bogen(17, "Anderer")
        m = self.bogen(18)
        aus = ua.umziehen(self.con, self.pid)
        self.assertEqual(aus["bogen"], m)
        self.assertTrue(abschlusslage.laufend(self.con, m))
        self.assertTrue(ua.pflege(self.con, m))
        b = self.con.execute("SELECT * FROM bogen WHERE id = ?", (m,)).fetchone()
        self.assertTrue(abschlusslage.ruht(self.con, b))                    # kommt nicht zur Abnahme
        self.assertEqual(b["status"], "aktiv")                              # Status bleibt
        self.assertEqual(self.ereignisse(m, ua.PFLEGE)[0]["von"], "AMW")

    def test_nur_m18_wird_angefasst(self):
        m17 = self.bogen(17, "Anderer")
        self.bogen(18)
        ua.umziehen(self.con, self.pid)
        self.assertFalse(abschlusslage.laufend(self.con, m17))
        self.assertFalse(ua.pflege(self.con, m17))

    def test_fruehere_vorlage_gilt_nicht_mehr(self):
        m = self.bogen(18)
        with db.schreiben(self.con):
            abschlusslage._ereignis(self.con, self.pid, "TL", abschlusslage.LAUFEND, m, an=True)
            b = self.con.execute("SELECT * FROM bogen WHERE id = ?", (m,)).fetchone()
            abschlusslage._ereignis(self.con, self.pid, "TL", abschlusslage.VORGELEGT, m, stand=abschlusslage.stand(self.con, b))
        self.assertFalse(abschlusslage.ruht(self.con, b))                   # vorgelegt – wartete auf die Abnahme
        aus = ua.umziehen(self.con, self.pid)
        self.assertTrue(aus["war_laufend"])
        self.assertTrue(abschlusslage.ruht(self.con, b))                    # nie abgenommen

    def test_zweimal_markiert_nur_einmal(self):
        m = self.bogen(18)
        ua.umziehen(self.con, self.pid)
        aus = ua.umziehen(self.con, self.pid)
        self.assertTrue(aus["war_pflege"])
        self.assertEqual(len(self.ereignisse(m, ua.PFLEGE)), 1)

    def test_anderer_meilenstein_waehlbar(self):
        m = self.bogen(5)
        self.assertEqual(ua.umziehen(self.con, self.pid, nr=5)["bogen"], m)
        self.assertTrue(ua.pflege(self.con, m))

    def test_leitbild_bleibt(self):
        self.bogen(18)
        vorher = self.con.execute("SELECT leitbild, einstellungen FROM projekt WHERE id = ?", (self.pid,)).fetchone()
        ua.umziehen(self.con, self.pid)
        nachher = self.con.execute("SELECT leitbild, einstellungen FROM projekt WHERE id = ?", (self.pid,)).fetchone()
        self.assertEqual(tuple(vorher), tuple(nachher))


class Sicherung(Grund):
    def test_vorher_gesichert(self):
        m = self.bogen(18)
        aus = ua.umziehen(self.con, self.pid)
        self.assertTrue(os.path.exists(aus["sicherung"]))
        self.assertEqual(len(self.sicherungen()), 1)
        import sqlite3
        s = sqlite3.connect(aus["sicherung"])
        try:                                                                # der Stand VOR dem Umzug
            self.assertEqual(s.execute("SELECT count(*) FROM plan_ereignis WHERE bogen_id = ? AND art = ?", (m, ua.PFLEGE)).fetchone()[0], 0)
        finally:
            s.close()

    def test_ohne_sicherung_kein_umzug(self):
        m = self.bogen(18)
        with mock.patch.object(db, "sichern", side_effect=OSError("voll")):
            with self.assertRaises(OSError):
                ua.umziehen(self.con, self.pid)
        self.assertFalse(abschlusslage.laufend(self.con, m))
        self.assertFalse(ua.pflege(self.con, m))


class Abgelehnt(Grund):
    def pruefe_abgelehnt(self, *args, **kw):
        with self.assertRaises(kern.AmwFehler):
            ua.umziehen(self.con, *args, **kw)
        self.assertEqual(self.sicherungen(), [])                           # nichts gesichert, nichts geändert
        self.assertEqual(self.con.execute("SELECT count(*) FROM plan_ereignis WHERE art IN (?, ?)",
                                          (ua.PFLEGE, abschlusslage.LAUFEND)).fetchone()[0], 0)

    def test_ohne_m18(self):
        self.bogen(17)
        self.pruefe_abgelehnt(self.pid)

    def test_projekt_gibt_es_nicht(self):
        self.pruefe_abgelehnt(self.pid + 99)

    def test_abgeschlossener_wird_nicht_angefasst(self):
        for status in ("fertig", "verworfen", "zurueckgestellt"):
            with self.subTest(status=status):
                with db.schreiben(self.con):
                    self.con.execute("DELETE FROM bogen")
                self.bogen(18, status=status)
                self.pruefe_abgelehnt(self.pid)

    def test_m18_eines_anderen_projekts_zaehlt_nicht(self):
        with db.schreiben(self.con):
            anderes = db.einfuegen(self.con, "projekt", name="Anderes", angelegt_utc=db.jetzt())
        self.bogen(18, pid=anderes)
        self.pruefe_abgelehnt(self.pid)


class Kommando(Grund):
    def test_main_sichert_und_meldet(self):
        m = self.bogen(18, "Wartung")
        self.con.close()
        f = io.StringIO()
        with redirect_stdout(f):
            rc = ua.main(["--db", self.pfad, "--projekt", str(self.pid)])
        self.con = db.verbinde(self.pfad)
        self.assertEqual(rc, 0, f.getvalue())
        self.assertIn("Sicherung:", f.getvalue())
        self.assertIn("M18 „Wartung“ ist Laufende Pflege", f.getvalue())
        self.assertTrue(ua.pflege(self.con, m))

    def test_main_fehler(self):
        self.con.close()
        f = io.StringIO()
        with redirect_stdout(f):
            rc = ua.main(["--db", self.pfad, "--projekt", str(self.pid)])
        self.con = db.verbinde(self.pfad)
        self.assertEqual(rc, 1)
        self.assertIn("Fehler: M18 gibt es", f.getvalue())

    def test_projekt_ist_pflicht(self):
        with redirect_stdout(io.StringIO()), mock.patch("sys.stderr", io.StringIO()):
            with self.assertRaises(SystemExit):
                ua.main(["--db", self.pfad])


if __name__ == "__main__":
    unittest.main()
