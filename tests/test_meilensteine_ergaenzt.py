"""A2326: ergänzende Tests für amw/meilensteine.py – typ, typ_projektnummer, zu_id, unbekannt (Code unverändert)."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import argparse
import os
import tempfile
import unittest
from unittest import mock

from amw import db, kern, meilensteine, planung


class Typ(unittest.TestCase):
    """typ: M<nr> = Projektnummer, nackte Zahl (auch mit Vorsilbe wie B57) = interne Nummer, Unsinn = argparse-Fehler."""

    def test_m_nummer_ist_projektnummer(self):
        for text in ("M19", "m19", " M19 ", "M019"):
            with self.subTest(text=text):
                a = meilensteine.typ(text)
                self.assertIsInstance(a, meilensteine.Angabe)
                self.assertEqual((a.zahl, a.projektnummer), (19, True))
                self.assertEqual(repr(a), "M19")

    def test_nackte_zahl_ist_intern(self):
        for text in ("57", " 57 ", "B57", "b57", "#57"):
            with self.subTest(text=text):
                a = meilensteine.typ(text)
                self.assertEqual((a.zahl, a.projektnummer), (57, False))
                self.assertEqual(repr(a), "57")

    def test_zahl_als_int(self):
        a = meilensteine.typ(57)
        self.assertEqual((a.zahl, a.projektnummer), (57, False))

    def test_unsinn_wird_abgelehnt(self):
        for text in ("", "M", "Mx", "abc", "M1.5", "12a", "ABC5", "-3", "M 19"):
            with self.subTest(text=text):
                with self.assertRaises(argparse.ArgumentTypeError) as f:
                    meilensteine.typ(text)
                self.assertIn("keine Nummer", str(f.exception))


class TypProjektnummer(unittest.TestCase):
    """typ_projektnummer: auch die nackte Zahl ist die Projektnummer."""

    def test_m_nummer(self):
        a = meilensteine.typ_projektnummer("M19")
        self.assertEqual((a.zahl, a.projektnummer), (19, True))
        self.assertEqual(repr(a), "M19")

    def test_nackte_zahl_wird_projektnummer(self):
        for text in ("19", " 19 ", "B19"):
            with self.subTest(text=text):
                a = meilensteine.typ_projektnummer(text)
                self.assertEqual((a.zahl, a.projektnummer), (19, True))
                self.assertEqual(repr(a), "M19")

    def test_unsinn_wird_abgelehnt(self):
        for text in ("", "M", "abc", "M-1"):
            with self.subTest(text=text):
                with self.assertRaises(argparse.ArgumentTypeError):
                    meilensteine.typ_projektnummer(text)


class ZuId(unittest.TestCase):
    """zu_id: Projektnummer → interne Nummer im Projekt; sonst AmwFehler, wenn möglich mit der richtigen Nummer."""

    def setUp(self):
        self.ordner = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.ordner.cleanup)
        u = mock.patch.dict(os.environ, {"AMW_DB": os.path.join(self.ordner.name, "amw.db"), "AMW_AGENT": "", "AMW_PROJEKT": "",
                                         "CLAUDECODE": "", "CLAUDE_CODE_MESSAGING_SOCKET": ""})
        u.start()
        self.addCleanup(u.stop)
        self.con = db.anlegen(os.environ["AMW_DB"])
        self.addCleanup(self.con.close)
        self.pid = {}
        with db.schreiben(self.con):
            for p in ("Alt", "Neu"):
                self.pid[p] = db.einfuegen(self.con, "projekt", name=p, angelegt_utc="2026-01-01T00:00:00Z")
        for p in self.pid.values():
            kern.agent_neu(self.con, p, "TL", rolle="lead")
        self.lang = "Ein sehr langer Titel " + "x" * 80
        self.alt = [planung.bogen_neu(self.con, self.pid["Alt"], "TL", f"Alt {i}", ziel="Z", abnahme="V") for i in (1, 2, 3)]
        self.neu = [planung.bogen_neu(self.con, self.pid["Neu"], "TL", t, ziel="Z", abnahme="V")
                    for t in ("Neu 1", "Neu 2", "Neu 3", self.lang)]
        self.assertEqual((self.alt, self.neu), ([1, 2, 3], [4, 5, 6, 7]))

    def test_vorhandene_nummer(self):
        self.assertEqual(meilensteine.zu_id(self.con, self.pid["Neu"], 1), 4)
        self.assertEqual(meilensteine.zu_id(self.con, self.pid["Neu"], 4), 7)   # Projektnummer gewinnt, auch wenn intern 4 existiert
        self.assertEqual(meilensteine.zu_id(self.con, self.pid["Alt"], 1), 1)
        self.assertEqual(meilensteine.zu_id(self.con, self.pid["Alt"], 3), 3)

    def test_fehlende_nummer_nennt_die_richtige(self):
        with self.assertRaises(kern.AmwFehler) as f:
            meilensteine.zu_id(self.con, self.pid["Neu"], 5)
        self.assertEqual(str(f.exception),
                         "M5 gibt es in diesem Projekt nicht – meinst du M2 „Neu 2“? (5 ist nur die interne Nummer.)")

    def test_langer_titel_wird_gekuerzt(self):
        with self.assertRaises(kern.AmwFehler) as f:
            meilensteine.zu_id(self.con, self.pid["Neu"], 7)
        self.assertIn(f"meinst du M4 „{self.lang[:60]}“?", str(f.exception))
        self.assertNotIn(self.lang[:61], str(f.exception))

    def test_fehlende_nummer_ohne_vorschlag(self):
        with self.assertRaises(kern.AmwFehler) as f:
            meilensteine.zu_id(self.con, self.pid["Neu"], 99)
        self.assertEqual(str(f.exception), "M99 gibt es in diesem Projekt nicht")

    def test_interne_nummer_eines_anderen_projekts_wird_nicht_vorgeschlagen(self):
        with self.assertRaises(kern.AmwFehler) as f:
            meilensteine.zu_id(self.con, self.pid["Alt"], 6)   # intern 6 gehört zu Neu
        self.assertEqual(str(f.exception), "M6 gibt es in diesem Projekt nicht")
        self.assertNotIn("Neu", str(f.exception))


class Unbekannt(unittest.TestCase):
    def test_text(self):
        self.assertEqual(meilensteine.unbekannt(57), "Meilenstein gibt es nicht (interne Nummer 57)")

    def test_nummer_und_text_werden_zur_zahl(self):
        n = meilensteine.Nummer(57)
        n.nackt = True
        self.assertEqual(meilensteine.unbekannt(n), "Meilenstein gibt es nicht (interne Nummer 57)")
        self.assertEqual(meilensteine.unbekannt("57"), "Meilenstein gibt es nicht (interne Nummer 57)")


if __name__ == "__main__":
    unittest.main()
