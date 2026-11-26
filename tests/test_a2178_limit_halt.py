"""A2178 (Marcel 26.11.): Wächter-Regel 8 und der Disponent halten Headless an der Grenze limit_halt an (Vorgabe 95 %, PC-weit; ein Projekt
nur strenger; aus = keine Grenze) – nicht mehr fest bei 80 %."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import sqlite3
import unittest
from unittest import mock

from amw import disponent, einstellungen, waechter
from tests import test_waechter as tw                   # Modul statt Klasse: dessen Tests laufen hier nicht noch einmal


class LimitHalt(unittest.TestCase):
    con: sqlite3.Connection
    pid: int
    setUp, paket, regel = tw.Waechter.setUp, tw.Waechter.paket, tw.Waechter.regel          # nur die Hilfen
    def test_95_verbrauch_85_startet_96_wartet(self):
        einstellungen.speichern({"limit_halt": 95})
        a = self.paket()
        self.assertIsNone(self.regel(a, limit=85))
        r = waechter.pruefen(self.con, self.pid, a, limit=96)
        self.assertEqual(r["regel"], 8)
        self.assertIn("96 % verbraucht, Grenze 95 %", r["grund"])

    def test_strenger_im_projekt_und_aus(self):
        from amw import kern
        a = self.paket()
        kern.projekt_einstellen(self.con, self.pid, "TL", limit_halt=80)                       # strenger: gilt
        self.assertEqual(self.regel(a, limit=85), 8)
        kern.projekt_einstellen(self.con, self.pid, "TL", limit_halt=0)
        einstellungen.speichern({"limit_halt": 0})                                              # aus: keine Grenze
        self.assertIsNone(self.regel(a, limit=99))

    def test_disponent_dieselbe_grenze(self):
        einstellungen.speichern({"limit_halt": 95})
        with mock.patch("amw.tokenprognose.lage_gemerkt", return_value={"wert": 85.0}):
            self.assertIsNone(disponent._regel_7_8(self.con, self.pid))                        # früher fest 80 %: hielt hier an
        with mock.patch("amw.tokenprognose.lage_gemerkt", return_value={"wert": 96.0}):
            r = disponent._regel_7_8(self.con, self.pid)
        assert r is not None
        self.assertEqual(r[0], 8)
        self.assertIn("96 % von 95 %", r[1])


if __name__ == "__main__":
    unittest.main()
