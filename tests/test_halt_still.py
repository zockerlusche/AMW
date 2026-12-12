"""Halt und Pause stillen auch die Leads (Paket 2852, Marcel 12.12. 06:40 über TL #46628; Befund 586 Weckrufe an CCamwTL im Halt, 570 davon
Abbruch rate_limit). Während des Wochenlimit-Halts oder der Pause für alles weckt die AMW keinen Agenten – auch nicht den Lead – außer mit
stopp und freigabe. Frage und Ablehnung an den Lead gehen stattdessen einmal an den Menschen (Für dich, Push); Meldungen und der Rest
bleiben offen und wecken nach dem Halt. Eine Stelle: dienst.still()."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import sqlite3
import tempfile
import unittest

from amw import db, dienst, kern, limithalt, pause
from tests import test_dienst


class HaltStill(unittest.TestCase):
    con: sqlite3.Connection                                                    # gesetzt vom Gerüst aus test_dienst.Wecker.setUp
    pid: int
    d: dienst.Dienst
    ordner: tempfile.TemporaryDirectory

    def setUp(self):
        test_dienst.Wecker.setUp(self)   # type: ignore[arg-type]  # nur das Gerüst, nicht seine Tests
        self.anmelden("TL")

    def tearDown(self):
        test_dienst.Wecker.tearDown(self)   # type: ignore[arg-type]

    def anmelden(self, kennung):
        test_dienst.Wecker.anmelden(self, kennung)   # type: ignore[arg-type]

    def geweckt(self):
        return test_dienst.Wecker.geweckt(self)   # type: ignore[arg-type]

    def wochenlimit_halt(self):
        with db.schreiben(self.con):
            for k in ("CC1", "CC2"):                                           # limithalt.coder: der Lead ist nicht dabei
                db.einfuegen(self.con, "sperre", projekt_id=self.pid, art="halt", gilt_fuer=k, von="AMW",
                             text=f"{limithalt.TEXT} bei 99 % (Schwelle 99 %)", seit_utc=db.jetzt())

    def an_mensch(self):
        return [r["kurz"] for r in self.con.execute("SELECT n.kurz FROM nachricht n JOIN empfang e ON e.nachricht_id = n.id"
                                                    " WHERE e.agent = ? AND n.von = 'AMW' ORDER BY n.id", (kern.ENTWICKLER,))]

    def test_wochenlimit_halt_weckt_den_lead_nicht(self):
        self.wochenlimit_halt()
        self.assertFalse(kern.halt_gilt(self.con, self.pid, "TL"))            # der Lead hat selbst keinen Halt …
        self.assertTrue(dienst.still(self.con, self.pid, "TL"))               # … ist aber still
        n, _ = kern.posten(self.con, self.pid, "CC1", "TL", "auftrag", "bitte prüfen")
        self.assertEqual(self.d.zustellen(), 0)
        self.assertNotIn((n, "TL"), self.geweckt())

    def test_stopp_und_freigabe_kommen_durch(self):
        self.wochenlimit_halt()
        s, _ = kern.posten(self.con, self.pid, "AMW", "TL", "stopp", "HALT")
        f, _ = kern.posten(self.con, self.pid, "AMW", "TL", "freigabe", "WEITER")
        self.assertEqual(self.d.zustellen(), 1)
        self.assertTrue({(s, "TL"), (f, "TL")} <= self.geweckt())

    def test_pause_fuer_alles_stillt_ebenso(self):
        pause.an(self.con, self.pid, kern.ENTWICKLER)
        self.assertTrue(dienst.still(self.con, self.pid, "TL"))
        self.d.zustellen()                                                    # das STOPP der Pause selbst kommt durch
        n, _ = kern.posten(self.con, self.pid, "CC1", "TL", "auftrag", "bitte prüfen")
        self.assertEqual(self.d.zustellen(), 0)
        self.assertNotIn((n, "TL"), self.geweckt())

    def test_frage_einmal_an_den_menschen_meldung_und_rest_bleiben_offen(self):
        self.wochenlimit_halt()
        f, _ = kern.posten(self.con, self.pid, "CC1", "TL", "frage", "Welcher Schlüssel?")
        m, _ = kern.posten(self.con, self.pid, "AMW", "TL", "meldung", "Frist abgelaufen: A7")
        a, _ = kern.posten(self.con, self.pid, "CC1", "TL", "auftrag", "bitte prüfen")
        self.d.zustellen()
        self.d.zustellen()
        self.assertEqual(len([k for k in self.an_mensch() if "Welcher Schlüssel?" in k]), 1)   # Frage: genau einmal, nicht je Runde
        self.assertFalse([k for k in self.an_mensch() if "Frist abgelaufen" in k])            # Befund P1829: Meldungen nicht (Flut)
        self.assertFalse([k for k in self.an_mensch() if "bitte prüfen" in k])                # Aufträge nicht
        offen = {r[0] for r in self.con.execute("SELECT nachricht_id FROM empfang WHERE agent = 'TL' AND status = 'offen'")}
        self.assertTrue({f, m, a} <= offen)

    def test_nach_dem_aufheben_wecken_die_offenen(self):
        self.wochenlimit_halt()
        n, _ = kern.posten(self.con, self.pid, "CC1", "TL", "auftrag", "bitte prüfen")
        self.d.zustellen()
        with db.schreiben(self.con):
            self.con.execute("UPDATE sperre SET aufgehoben_utc = ? WHERE aufgehoben_utc IS NULL", (db.jetzt(),))
        self.assertFalse(dienst.still(self.con, self.pid, "TL"))
        self.assertEqual(self.d.zustellen(), 1)
        self.assertIn((n, "TL"), self.geweckt())

    def test_fremder_halt_eines_coders_stillt_den_lead_nicht(self):
        kern.halt(self.con, self.pid, "TL", "CC1", "Bitte warten")
        self.assertFalse(dienst.still(self.con, self.pid, "TL"))


if __name__ == "__main__":
    unittest.main()
