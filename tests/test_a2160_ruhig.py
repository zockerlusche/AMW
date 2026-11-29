"""A2160 (TH157 Ausfälle): Ein Agent (nicht Lead) mit lebender Sitzung und laufendem Paket, der seit `ruhe_min` (A2316: Vorgabe 15 statt
90) weder einen Commit zur Aufgabe noch einen Lauf, eine Nachricht oder ein Hook-Ereignis hat und nicht gerade arbeitet, bekommt eine Frage
der AMW (A2316: „Weiter mit A… oder Übergabe-Notiz?“); die Meldung an den Lead ist seit A2316 die zweite Stufe (tests/test_kernmotor.py).
Einmal je Paket und Ruhephase, nie im Halt oder in der Pause. Danach greift A2147 (die Frage weckt). Feste Uhr: jede Runde bekommt ihre
Zeit (`jetzt`)."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import sqlite3
import time
import unittest
from unittest import mock

from amw import db, dienst, kern, pause, verteilen
from tests import test_dienst as td


def iso(t):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))


class Ruhig(unittest.TestCase):
    con: sqlite3.Connection
    pid: int
    d: dienst.Dienst
    gesendet: list
    t0: float
    aid: int
    setUp, tearDown, anmelden = td.Wecker.setUp, td.Wecker.tearDown, td.Wecker.anmelden   # ohne die Tests dort erneut

    def uhr(self, minuten):
        return self.t0 + minuten * 60

    def vorbereiten(self, wer="CC1"):
        self.t0 = time.time()
        self.anmelden(wer)
        self.aid = kern.aufgabe_neu(self.con, self.pid, "TL", "Speichern bauen", wer)
        kern.aufgabe_status(self.con, self.pid, wer, self.aid, "start")

    def an(self, wer, kurz):
        return [r[0] for r in self.con.execute("SELECT n.art FROM nachricht n JOIN empfang e ON e.nachricht_id = n.id WHERE e.agent = ?"
                                               " AND n.von = 'AMW' AND n.kurz LIKE ?", (wer, kurz + "%"))]

    def test_nach_der_frist_frage_an_den_agenten_lead_erst_in_stufe_2(self):
        self.vorbereiten()
        self.assertEqual(verteilen.ruhig(self.con, self.pid, self.uhr(10)), [])                  # Frist (15 min, A2316) läuft noch
        r = verteilen.ruhig(self.con, self.pid, self.uhr(16))
        self.assertEqual(len(r), 1)
        self.assertTrue(r[0].startswith(f"Ruhig CC1: A{self.aid} seit "))
        self.assertIn("(Beginn)", r[0])
        self.assertEqual(self.an("CC1", f"Weiter mit A{self.aid} oder Übergabe-Notiz?"), ["frage"])
        self.assertEqual(self.an("TL", "Steht: CC1"), [])                                        # A2316: der Lead erst in Stufe 2
        text = self.con.execute("SELECT text FROM nachricht WHERE kurz LIKE 'Weiter mit%'").fetchone()[0]
        self.assertIn(f"amw aufgabe wartet {self.aid} --auf", text)
        self.assertEqual(verteilen.ruhig(self.con, self.pid, self.uhr(25)), [])                  # einmal je Stufe
        self.assertEqual(self.con.execute("SELECT status FROM aufgabe WHERE id = ?", (self.aid,)).fetchone()[0], "laeuft")   # nichts geändert

    def test_die_frage_weckt_den_agenten(self):
        self.vorbereiten()
        verteilen.ruhig(self.con, self.pid, self.uhr(16))
        self.d.zustellen()
        self.assertTrue(any("Übergabe-Notiz" in t for _, t in self.gesendet))                     # A2147 übernimmt ab hier

    def test_neue_aktivitaet_beginnt_eine_neue_ruhephase(self):
        self.vorbereiten()
        self.assertEqual(len(verteilen.ruhig(self.con, self.pid, self.uhr(16))), 1)
        with db.schreiben(self.con):                                                               # er antwortet bei Minute 20
            db.einfuegen(self.con, "nachricht", projekt_id=self.pid, zeit_utc=iso(self.uhr(20)), von="CC1", art="info", kurz="bin dran")
        self.assertEqual(verteilen.ruhig(self.con, self.pid, self.uhr(32)), [])
        r = verteilen.ruhig(self.con, self.pid, self.uhr(36))
        self.assertEqual(len(r), 1)
        self.assertIn("(Nachricht)", r[0])

    def test_commit_zaehlt_als_aktivitaet(self):
        self.vorbereiten()
        with mock.patch.object(verteilen, "_commit_zeit", return_value=iso(self.uhr(10))):
            self.assertEqual(verteilen.ruhig(self.con, self.pid, self.uhr(16)), [])
            self.assertIn("(Commit)", verteilen.ruhig(self.con, self.pid, self.uhr(26))[0])

    def test_lauf_und_sitzung_zaehlen_als_aktivitaet(self):
        self.vorbereiten("CC2")
        with db.schreiben(self.con):
            db.einfuegen(self.con, "lauf", projekt_id=self.pid, agent="CC2", beschreibung="Tests", status="fertig",
                         angemeldet_utc=iso(self.uhr(50)), start_utc=iso(self.uhr(50)), ende_utc=iso(self.uhr(70)))
        self.assertEqual(verteilen.ruhig(self.con, self.pid, self.uhr(80)), [])
        with db.schreiben(self.con):
            self.con.execute("UPDATE sitzung SET ereignis = 'halt', ereignis_utc = ? WHERE agent_id = (SELECT id FROM agent WHERE kennung = 'CC2')",
                             (iso(self.uhr(100)),))
        self.assertEqual(verteilen.ruhig(self.con, self.pid, self.uhr(110)), [])
        self.assertIn("(Sitzung)", verteilen.ruhig(self.con, self.pid, self.uhr(116))[0])

    def test_wer_gerade_arbeitet_wird_nicht_gefragt(self):
        self.vorbereiten()
        with mock.patch.object(dienst, "arbeitet_gerade", return_value=True):
            self.assertEqual(verteilen.ruhig(self.con, self.pid, self.uhr(16)), [])

    def test_nie_in_der_pause_und_nie_im_halt(self):
        self.vorbereiten()
        pause.an(self.con, self.pid, "TL", grund="Probe")
        self.assertEqual(verteilen.ruhig(self.con, self.pid, self.uhr(16)), [])
        with mock.patch.object(kern, "halt_gilt", return_value=False):                           # die Pause allein (ohne ihren Halt) reicht
            self.assertEqual(verteilen.ruhig(self.con, self.pid, self.uhr(16)), [])
        pause.aus(self.con, self.pid, "TL")
        kern.halt(self.con, self.pid, "TL", "CC1", "Probe")
        self.assertEqual(verteilen.ruhig(self.con, self.pid, self.uhr(16)), [])
        kern.weiter(self.con, self.pid, "TL", "CC1")
        self.assertEqual(len(verteilen.ruhig(self.con, self.pid, self.uhr(16))), 1)

    def test_lead_und_ohne_sitzung_nicht(self):
        self.vorbereiten("TL")
        self.assertEqual(verteilen.ruhig(self.con, self.pid, self.uhr(16)), [])                  # der Lead nicht
        self.t0 = time.time()
        kern.agent_neu(self.con, self.pid, "CC3")
        aid = kern.aufgabe_neu(self.con, self.pid, "TL", "Ohne Sitzung", "CC3")
        kern.aufgabe_status(self.con, self.pid, "CC3", aid, "start")
        self.assertEqual(verteilen.ruhig(self.con, self.pid, self.uhr(16)), [])                  # keine lebende Sitzung: das ist der Ausfall

    def test_eigene_frist(self):
        self.vorbereiten()
        kern.projekt_einstellen(self.con, self.pid, "TL", ruhe_min=30)
        self.assertEqual(len(verteilen.ruhig(self.con, self.pid, self.uhr(35))), 1)
        with self.assertRaises(kern.AmwFehler):
            kern.projekt_einstellen(self.con, self.pid, "TL", ruhe_min=5)

    def test_runde_fragt_mit(self):
        self.vorbereiten()
        self.assertTrue(any(x.startswith("Ruhig CC1") for x in verteilen.runde(self.con, self.uhr(16))))

    def test_git_nur_wenn_alles_billige_aelter_als_die_frist_ist(self):
        self.vorbereiten()
        with mock.patch.object(verteilen, "_commit_zeit", return_value=None) as git:
            self.assertEqual(verteilen.ruhig(self.con, self.pid, self.uhr(10)), [])               # Beginn ist jünger: kein git
            self.assertEqual(git.call_count, 0)
            self.assertEqual(len(verteilen.ruhig(self.con, self.pid, self.uhr(16))), 1)
            self.assertEqual(git.call_count, 1)


class Muster(unittest.TestCase):
    """CCamwTL P788: A<n> trifft als ganzes Wort – nicht A<n>0, nicht XA<n> (git ohne -E kennt \\b nicht überall)."""

    def test_nur_das_ganze_wort(self):
        import os
        import subprocess
        import tempfile
        ordner = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(ordner.cleanup)
        git = lambda *a, t=None: subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "-C", ordner.name, *a], check=True,   # noqa: E731
                                                capture_output=True, env={**os.environ, **({"GIT_COMMITTER_DATE": t} if t else {})})
        git("init", "-q")
        for betreff in ("A21600: andere Aufgabe", "XA2160 kein Verweis", "A2160x auch nicht"):
            git("commit", "-q", "--allow-empty", "-m", betreff, t="2026-11-20T10:00:00Z")
        con = db.anlegen(os.path.join(ordner.name, "t.db"))
        self.addCleanup(con.close)
        with db.schreiben(con):
            pid = db.einfuegen(con, "projekt", name="P", angelegt_utc=db.jetzt())
        kern.projekt_ordner_setzen(con, pid, ordner.name)
        self.assertIsNone(verteilen._commit_zeit(con, pid, 2160))
        git("commit", "-q", "--allow-empty", "-m", "A2160: das ist es", t="2026-11-21T09:30:00Z")
        git("commit", "-q", "--allow-empty", "-m", "Nachtrag (A2160)", t="2026-11-22T08:15:00Z")
        self.assertEqual(verteilen._commit_zeit(con, pid, 2160), "2026-11-22T08:15:00Z")


if __name__ == "__main__":
    unittest.main()
