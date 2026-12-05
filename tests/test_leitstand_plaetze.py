"""A2230: Leitstand v4 – je Headless-Platz „belegt seit“ (Paket, Projekt) oder „frei ab“ mit Grund (amw/leitstand_plaetze.py).
Nur Werte, keine Texte; nur lesend; Plätze und Belegung werden nicht angefasst."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import datetime
import json
import os
import tempfile
import unittest
from unittest import mock

from amw import arbeitspaket as ap, db, disponent, kern, leitstand_plaetze as lp, pause, planung, waechter

JETZT = datetime.datetime(2026, 11, 24, 10, 0, tzinfo=datetime.timezone.utc)


def um(minuten):
    return (JETZT + datetime.timedelta(minutes=minuten)).strftime("%Y-%m-%dT%H:%M:%SZ")


class Grund(unittest.TestCase):
    def setUp(self):
        self.ordner = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.ordner.cleanup)
        lokal = os.path.join(self.ordner.name, "lokal")
        os.makedirs(os.path.join(lokal, "amw"))
        u = mock.patch.dict(os.environ, {"AMW_DB": os.path.join(self.ordner.name, "amw.db"), "LOCALAPPDATA": lokal})
        u.start()
        self.addCleanup(u.stop)
        self.con = db.anlegen(os.environ["AMW_DB"])
        self.addCleanup(self.con.close)
        self.pid = self.projekt("Laden", plaetze=2)

    def projekt(self, name, plaetze=0, **einst):
        if plaetze:
            einst.update(platz_wurzel=os.path.join(self.ordner.name, "plaetze"), plaetze=plaetze)
        with db.schreiben(self.con):
            pid = db.einfuegen(self.con, "projekt", name=name, angelegt_utc=db.jetzt(), einstellungen=json.dumps(einst))
        kern.agent_neu(self.con, pid, "TL", rolle="lead")
        kern.agent_neu(self.con, pid, "CC1")
        return pid

    def einstellen(self, **werte):
        e = json.loads(self.con.execute("SELECT einstellungen FROM projekt WHERE id = ?", (self.pid,)).fetchone()[0] or "{}")
        e.update(werte)
        with db.schreiben(self.con):
            self.con.execute("UPDATE projekt SET einstellungen = ? WHERE id = ?", (json.dumps(e), self.pid))

    def belegen(self, titel, nr, seit, zustand="laeuft"):
        aid = planung.schritt_setzen(self.con, self.pid, "TL", titel=titel, groesse="S", art="mechanisch")
        ap.setzen(self.con, self.pid, "TL", aid, art="p")
        with db.schreiben(self.con):
            self.con.execute("UPDATE paket SET zustand = ? WHERE aufgabe_id = ?", (zustand, aid))
            self.con.execute("UPDATE aufgabe SET status = ? WHERE id = ?", (ap.spiegel(zustand), aid))
            db.einfuegen(self.con, "plan_ereignis", projekt_id=self.pid, zeit_utc=seit, von="AMW", art=disponent.VERMERK, aufgabe_id=aid,
                         text=json.dumps({"platz": nr, "basis": "abc", "zweig": f"paket-A{aid}", "starter_pid": None, "start_utc": seit}))
        return aid

    def sitzung(self, prozent, reset):
        aid = self.con.execute("SELECT id FROM agent WHERE projekt_id = ? AND kennung = 'CC1'", (self.pid,)).fetchone()[0]
        with db.schreiben(self.con):
            db.einfuegen(self.con, "sitzung", agent_id=aid, gestartet_utc=um(-120), status_utc=um(-1), limit_5h=prozent, limit_5h_reset_utc=reset)

    def d(self, lage=None, pid=None):
        return lp.plaetze(self.con, pid or self.pid, jetzt=JETZT, lage=lage or {})

    def frei(self, lage=None):
        x = self.d(lage)[0]
        self.assertFalse(x["belegt"])
        return x["frei_ab_utc"], x["grund"], x["art"]


class Plaetze(Grund):
    def test_ohne_plaetze_leer(self):
        self.assertEqual(self.d(pid=self.projekt("Ohne")), [])

    def test_alle_frei_sofort(self):
        d = self.d()
        self.assertEqual([x["nr"] for x in d], [1, 2])
        for x in d:
            self.assertEqual((x["belegt"], x["frei_ab_utc"], x["grund"], x["art"], x["seit_utc"], x["aufgabe"]),
                             (False, um(0), None, None, None, None))
            self.assertEqual((x["projekt_id"], x["projekt"]), (self.pid, "Laden"))
        json.dumps(d)

    def test_belegt_seit_mit_paket_und_projekt(self):
        aid = self.belegen("Anmeldung bauen", 2, um(-30))
        eins, zwei = self.d()
        self.assertFalse(eins["belegt"])
        self.assertEqual({k: zwei[k] for k in ("nr", "belegt", "seit_utc", "aufgabe", "nummer", "titel", "zustand", "projekt_id", "projekt",
                                                 "frei_ab_utc", "grund")},
                         {"nr": 2, "belegt": True, "seit_utc": um(-30), "aufgabe": aid, "nummer": f"A{aid}", "titel": "Anmeldung bauen",
                          "zustand": "laeuft", "projekt_id": self.pid, "projekt": "Laden", "frei_ab_utc": None, "grund": None})

    def test_merge_reihe_haelt_den_platz(self):
        self.belegen("Fertig gebaut", 1, um(-90), zustand="merge_reihe")
        self.assertTrue(self.d()[0]["belegt"])
        self.assertEqual(self.d()[0]["zustand"], "merge_reihe")

    def test_schalter_aus_sperrt_nicht(self):
        """A2430 (B2985): Schalter aus oder probe – die Plätze rechnen wie bei an."""
        an = self.frei()
        for stufe in ("aus", "probe"):
            self.einstellen(schalter=stufe)
            self.assertEqual(self.frei(), an)
        self.assertEqual(an, (um(0), None, None))

    def test_wartung(self):
        waechter.wartung_an("Auslieferung")
        self.assertEqual(self.frei(), (None, lp.GESPERRT, lp.WARTUNG))

    def test_pause_mit_ende(self):
        pause.an(self.con, self.pid, kern.ENTWICKLER, bis=um(45), grund="Mittag")
        self.assertEqual(self.frei(), (um(45), lp.GESPERRT, lp.PAUSE))

    def test_pause_ohne_ende(self):
        waechter.pause_an("zweimal unklar")
        self.assertEqual(self.frei(), (None, lp.GESPERRT, lp.PAUSE))

    def test_wochenlimit_bis_zum_reset(self):
        reset = JETZT + datetime.timedelta(days=2)
        self.assertEqual(self.frei({"wert": 97.0, "reset_utc": reset}), (um(2 * 24 * 60), lp.WOCHENLIMIT, None))
        self.assertEqual(self.frei({"wert": 50.0, "reset_utc": reset})[1], None)          # unter der Grenze (95)

    def test_wochenlimit_strengere_grenze_des_projekts(self):
        self.einstellen(limit_halt=60)
        self.assertEqual(self.frei({"wert": 61.0, "reset_utc": None}), (None, lp.WOCHENLIMIT, None))

    def test_zeitlimit_bis_zum_reset(self):
        self.sitzung(100.0, um(90))
        self.assertEqual(self.frei(), (um(90), lp.ZEITLIMIT, None))

    def test_zeitlimit_vorbei_oder_nicht_voll(self):
        self.sitzung(100.0, um(-5))
        self.assertEqual(self.frei()[1], None)
        self.sitzung(80.0, um(90))
        self.assertEqual(self.frei()[1], None)

    def test_pc_grenze(self):
        with mock.patch("amw.waechter.pc_belegt", return_value={"grenze": 1, "arbeiten": [("Anders", 7)]}):
            self.assertEqual(self.frei(), (None, lp.GESPERRT, lp.PC_GRENZE))

    def test_reihenfolge_der_gruende(self):
        self.sitzung(100.0, um(90))
        lage = {"wert": 99.0, "reset_utc": JETZT + datetime.timedelta(days=1)}
        self.assertEqual(self.frei(lage)[1], lp.WOCHENLIMIT)
        waechter.pause_an("Test")
        self.assertEqual(self.frei(lage)[2], lp.PAUSE)

    def test_belegter_platz_ohne_grund(self):
        self.belegen("Läuft", 1, um(-10))
        waechter.wartung_an("Auslieferung")
        eins, zwei = self.d()
        self.assertEqual((eins["belegt"], eins["grund"]), (True, None))
        self.assertEqual((zwei["grund"], zwei["art"]), (lp.GESPERRT, lp.WARTUNG))

    def test_nur_lesend(self):
        self.belegen("Läuft", 1, um(-10))
        vorher = self.con.total_changes
        lp.plaetze(self.con, self.pid, jetzt=JETZT)
        self.assertEqual(self.con.total_changes, vorher)
        self.assertFalse(self.con.in_transaction)


if __name__ == "__main__":
    unittest.main()
