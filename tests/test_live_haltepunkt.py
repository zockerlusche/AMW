"""A2584: Haltepunkt vor Live – „Live erst nach Freigabe des Menschen“ (Projekteinstellung live_freigabe) und Prüfpunkt im Ablauf
(TH180, Haltepunkt-Ereignisse aus A2560) halten grüne Pakete vor dem Live an; nach der Freigabe geht das Paket weiter."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import json
import os
import tempfile
import unittest

from amw import db
from amw import haltepunkte as hp
from amw import live_haltepunkt as lh

PLAN = [{"zeile": 1, "pakete": [10, 11]}, {"zeile": 2, "pakete": [20, 21]}]


class Grund(unittest.TestCase):
    def setUp(self):
        self.ordner = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.ordner.cleanup)
        pfad = os.path.join(self.ordner.name, "t.db")
        db.anlegen(pfad).close()
        self.con = db.verbinde(pfad)
        self.addCleanup(self.con.close)
        with db.schreiben(self.con):
            self.pid = db.einfuegen(self.con, "projekt", name="P", angelegt_utc=db.jetzt())

    def einstellen(self, **werte):
        with db.schreiben(self.con):
            self.con.execute("UPDATE projekt SET einstellungen = ? WHERE id = ?", (json.dumps(werte), self.pid))

    def frage(self, aid, fertig=()):
        return lh.entscheidung(self.con, self.pid, aid, plan=PLAN, fertig=fertig)


class OhneHaltepunkt(Grund):
    def test_ohne_einstellung_und_ohne_pruefpunkt_weiter(self):
        e = self.frage(21)
        self.assertEqual(e["entscheidung"], lh.WEITER)
        self.assertFalse(e["halten"])
        self.assertIsNone(e["grund"])

    def test_einstellung_aus_haelt_nicht(self):
        self.einstellen(live_freigabe="aus")
        self.assertFalse(self.frage(21)["halten"])
        self.einstellen(live_freigabe="unsinn")                                    # unbekannt = Vorgabe aus
        self.assertFalse(self.frage(21)["halten"])


class FreigabeDesMenschen(Grund):
    def test_einstellung_haelt_bis_zur_freigabe(self):
        self.einstellen(live_freigabe="mensch")
        self.assertTrue(lh.einstellung_an(self.con, self.pid))
        e = self.frage(21)
        self.assertEqual(e["entscheidung"], lh.HALTEN)
        self.assertTrue(e["halten"])
        self.assertEqual(e["wegen"], "einstellung")
        self.assertIn("Freigabe des Menschen", e["grund"])
        self.assertTrue(self.frage(10)["halten"])                                 # gilt für jedes grüne Paket
        lh.freigeben(self.con, self.pid, 21, "Entwickler", "mensch")
        self.assertFalse(self.frage(21)["halten"])                                # nach der Freigabe weiter
        self.assertTrue(self.frage(10)["halten"])                                 # die Freigabe gilt nur für ihr Paket

    def test_freigabe_nur_vom_menschen(self):
        self.einstellen(live_freigabe="mensch")
        for rolle in ("lead", "amw", "agent"):
            with self.assertRaises(lh.LiveHaltFehler):
                lh.freigeben(self.con, self.pid, 21, "x", rolle)
        self.assertTrue(self.frage(21)["halten"])

    def test_freigabe_ist_ein_ereignis(self):
        lh.freigeben(self.con, self.pid, 21, "Entwickler", "mensch")
        r = self.con.execute("SELECT art, aufgabe_id, text FROM plan_ereignis WHERE projekt_id = ?", (self.pid,)).fetchall()
        self.assertEqual([(x[0], x[1]) for x in r], [(lh.FREIGABE, 21)])
        self.assertEqual(json.loads(r[0][2]), {"paket": 21})
        with self.assertRaises(lh.LiveHaltFehler):                                # einmal je Paket
            lh.freigeben(self.con, self.pid, 21, "Entwickler", "mensch")


class PruefpunktImAblauf(Grund):
    def test_pruefpunkt_haelt_live_bis_weiter(self):
        h = hp.setzen(self.con, self.pid, PLAN, {"zeile": 1}, "pruefpunkt", "Entwickler")["id"]
        e = self.frage(21)
        self.assertTrue(e["halten"])
        self.assertEqual(e["wegen"], "haltepunkt")
        self.assertEqual(e["haltepunkt"], h)
        self.assertIn("Prüfpunkt hinter Zeile 1", e["grund"])
        self.assertFalse(self.frage(11)["halten"])                                # davor hält er nichts
        hp.weiter(self.con, self.pid, h, "Entwickler", "mensch")
        self.assertFalse(self.frage(21)["halten"])                                # nach dem weiter des Menschen weiter

    def test_stopp_haelt_auch_live(self):
        hp.setzen(self.con, self.pid, PLAN, {"paket": 20}, "stopp", "Entwickler")
        self.assertTrue(self.frage(21)["halten"])

    def test_beides_erst_haltepunkt_dann_einstellung(self):
        self.einstellen(live_freigabe="mensch")
        h = hp.setzen(self.con, self.pid, PLAN, {"paket": 20}, "pruefpunkt", "Entwickler")["id"]
        lh.freigeben(self.con, self.pid, 21, "Entwickler", "mensch")
        self.assertEqual(self.frage(21)["wegen"], "haltepunkt")                   # die Freigabe hebt den Prüfpunkt nicht auf
        hp.weiter(self.con, self.pid, h, "Entwickler", "mensch")
        self.assertFalse(self.frage(21)["halten"])

    def test_fertige_warten_nicht(self):
        hp.setzen(self.con, self.pid, PLAN, {"paket": 10}, "pruefpunkt", "Entwickler")
        self.assertFalse(self.frage(11, fertig={11})["halten"])


class Rein(unittest.TestCase):
    def test_entscheiden_ohne_datenbank(self):
        self.assertFalse(lh.entscheiden(PLAN, [], 21)["halten"])
        self.assertTrue(lh.entscheiden(PLAN, [], 21, einstellung=True)["halten"])
        self.assertFalse(lh.entscheiden(PLAN, [], 21, einstellung=True, freigegeben={21})["halten"])


if __name__ == "__main__":
    unittest.main()
