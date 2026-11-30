"""Ergänzte Tests für amw/termine.py (A2330): naechster_test, kontext_zeile, kurzliste – mit fester Uhrzeit.

„Jetzt“ ist in amw.termine fest auf JETZT gestellt (datetime.now gepatcht); Termine und Aufgaben liegen direkt in einer
frischen Test-DB, ihre Zeiten sind UTC-Zeitstempel relativ zu JETZT. Erwartete Ortszeit-Texte entstehen mit termine.lokal,
damit die Zeitzone des PCs keine Rolle spielt.
"""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import datetime as _datetime
import os
import tempfile
import unittest
from unittest import mock

from amw import db, kern, termine

JETZT = _datetime.datetime(2026, 11, 30, 12, 0, tzinfo=_datetime.timezone.utc)


class _FesteZeit(_datetime.datetime):
    @classmethod
    def now(cls, tz=None):
        return JETZT if tz is None else JETZT.astimezone(tz)


def utc(**delta):
    return (JETZT + _datetime.timedelta(**delta)).strftime("%Y-%m-%dT%H:%M:%SZ")


class Grund(unittest.TestCase):
    def setUp(self):
        self.ordner = tempfile.TemporaryDirectory()
        self.con = db.anlegen(os.path.join(self.ordner.name, "t.db"))
        with db.schreiben(self.con):
            self.pid = db.einfuegen(self.con, "projekt", name="P", angelegt_utc=db.jetzt())
            self.pid2 = db.einfuegen(self.con, "projekt", name="Q", angelegt_utc=db.jetzt())
        p = mock.patch.object(termine, "datetime", _FesteZeit)
        p.start()
        self.addCleanup(p.stop)

    def tearDown(self):
        self.con.close()
        self.ordner.cleanup()

    def naechster(self):
        v = termine.naechster_test(self.con, self.pid)
        self.assertIsNotNone(v)
        assert v is not None
        return v

    def zeile(self):
        z = termine.kontext_zeile(self.con, self.pid)
        self.assertIsNotNone(z)
        assert z is not None
        return z

    def termin(self, beginn_utc, art="test", titel="Testabend", vorlauf_h=None, pid=None, status="geplant"):
        with db.schreiben(self.con):
            return db.einfuegen(self.con, "termin", projekt_id=pid or self.pid, titel=titel, art=art, beginn_utc=beginn_utc,
                                woechentlich=0, vorlauf_h=vorlauf_h, status=status, angelegt_von=kern.ENTWICKLER,
                                angelegt_utc=utc(days=-30))

    def aufgabe(self, titel, fertig_utc, status="fertig", agent="CC1", pid=None):
        with db.schreiben(self.con):
            return db.einfuegen(self.con, "aufgabe", projekt_id=pid or self.pid, titel=titel, agent=agent,
                                angelegt_von="TL", status=status, fertig_utc=fertig_utc, angelegt_utc=utc(days=-40))


class NaechsterTest(Grund):
    def test_kein_termin_none(self):
        self.assertIsNone(termine.naechster_test(self.con, self.pid))
        self.assertIsNone(termine.kontext_zeile(self.con, self.pid))

    def test_nur_andere_termine_none(self):
        self.termin(utc(days=2), art="frist", titel="Abgabe")          # keine Testtermine
        self.termin(utc(days=-1))                                     # vorbei
        self.termin(utc(days=3), status="abgesagt")                   # abgesagt
        self.termin(utc(days=61))                                     # jenseits der 60 Tage
        self.termin(utc(days=1), pid=self.pid2)                       # anderes Projekt
        self.assertIsNone(termine.naechster_test(self.con, self.pid))
        self.assertIsNone(termine.kontext_zeile(self.con, self.pid))

    def test_zukunft_wird_gefunden_der_naechste_zuerst(self):
        spaeter = self.termin(utc(days=5), titel="Später")
        frueher = self.termin(utc(days=2), titel="Früher")
        v = self.naechster()
        self.assertEqual((v["termin_id"], v["titel"], v["am_utc"], v["art"]), (frueher, "Früher", utc(days=2), "test"))
        self.assertNotEqual(v["termin_id"], spaeter)


class KontextZeile(Grund):
    def test_ohne_frist(self):
        tid = self.termin(utc(days=2), vorlauf_h=None)
        self.assertNotIn("frist_utc", self.naechster())
        self.assertEqual(self.zeile(),
                         f"Nächster Testtermin T{tid}: Testabend {termine.lokal(utc(days=2))}")

    def test_mit_frist(self):
        tid = self.termin(utc(days=2), vorlauf_h=4)
        v = self.naechster()
        self.assertEqual(v["frist_utc"], utc(days=2, hours=-4))
        self.assertEqual(self.zeile(),
                         f"Nächster Testtermin T{tid}: Testabend {termine.lokal(utc(days=2))}"
                         f" – Testbuild fertig bis {termine.lokal(utc(days=2, hours=-4))}")

    def test_gemeldet(self):
        tid = self.termin(utc(days=2), vorlauf_h=4)
        with db.schreiben(self.con):
            db.einfuegen(self.con, "termin_meldung", termin_id=tid, am_utc=utc(days=2), art="bereit",
                         von=kern.ENTWICKLER, zeit_utc=utc(hours=-1), text="neu")
        self.assertTrue(self.zeile().endswith(" (gemeldet)"))


class Kurzliste(Grund):
    def test_seit_letztem_testtermin(self):
        self.termin(utc(days=-3), titel="Letzter Test")
        tid = self.termin(utc(days=2), titel="Nächster Test")
        vorher = self.aufgabe("vor dem letzten Test", utc(days=-4))
        drin = self.aufgabe("seit dem letzten Test", utc(days=-1))
        grenze = self.aufgabe("genau zum letzten Test", utc(days=-3))
        danach = self.aufgabe("nach dem Termin", utc(days=3))
        offen = self.aufgabe("noch offen", utc(days=-1), status="laeuft")
        fremd = self.aufgabe("anderes Projekt", utc(days=-1), pid=self.pid2)
        z = termine.kurzliste(self.con, self.pid, tid).split("\n")
        self.assertEqual(z[0], f"Seit {termine.lokal(utc(days=-3))}: 2 Aufgaben fertig, 0 Merges")
        self.assertEqual(z[1:], [f"- A{grenze} (CC1) genau zum letzten Test", f"- A{drin} (CC1) seit dem letzten Test"])
        text = "\n".join(z)
        for a in (vorher, danach, offen, fremd):
            self.assertNotIn(f"A{a} ", text)

    def test_ohne_frueheren_test_sieben_tage(self):
        self.termin(utc(days=-3), art="frist", titel="keine Testart")   # zählt nicht als letzter Test
        tid = self.termin(utc(days=2))
        alt = self.aufgabe("älter als 7 Tage", utc(days=-6))            # 8 Tage vor dem Termin
        drin = self.aufgabe("innerhalb 7 Tage", utc(days=-4))           # 6 Tage vor dem Termin
        z = termine.kurzliste(self.con, self.pid, tid).split("\n")
        self.assertEqual(z[0], f"Seit {termine.lokal(utc(days=-5))}: 1 Aufgaben fertig, 0 Merges")
        self.assertEqual(z[1:], [f"- A{drin} (CC1) innerhalb 7 Tage"])
        self.assertNotIn(f"A{alt} ", "\n".join(z))

    def test_letzter_test_vor_mehr_als_60_tagen_zaehlt_nicht(self):
        self.termin(utc(days=-70), titel="Uralt")
        tid = self.termin(utc(days=2))
        z = termine.kurzliste(self.con, self.pid, tid).split("\n")
        self.assertEqual(z, [f"Seit {termine.lokal(utc(days=-5))}: 0 Aufgaben fertig, 0 Merges"])


if __name__ == "__main__":
    unittest.main()
