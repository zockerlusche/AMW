"""A3034 (15.12., drittes Auftreten: A3030 um 16:23 und 16:30, A2884 um 18:02): der Disponent startete startklare p-Pakete, obwohl
ein Wartegrund offen war – der Arbeiter blockierte sofort (≈0,30 $ je Fehlstart) und zählte für die Wächter-Pause. waechter.reihenfolge
schloss nur offene Abhängigkeiten aus. Soll: ein startklares p-Paket mit offenem Wartegrund (gleich welcher Art – ein startklares Paket
hat noch keinen eigenen Lauf, auf den es warten könnte) ist kein Kandidat; ist der Grund erledigt, ist es wieder dabei."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import unittest
from typing import Any

from amw import db, kern, waechter, wartegrund
from tests import test_waechter


class Grund(unittest.TestCase):
    con: Any
    pid: int
    setUp = test_waechter.Waechter.setUp                 # Datenbank, Projekt, Lead TL, ein Platz – ohne die Tests von test_waechter
    paket = test_waechter.Waechter.paket

    def kandidaten(self):
        return [x["id"] for x in waechter.reihenfolge(self.con, self.pid)]

    def grund(self, aid, auf):
        with db.schreiben(self.con):
            wartegrund.anlegen(self.con, self.pid, "TL", aid, auf)


class Wartegrund(Grund):
    def test_ohne_grund_kandidat(self):
        a = self.paket("Frei")
        self.assertEqual(self.kandidaten(), [a])

    def test_offener_grund_auf_eine_aufgabe(self):
        vor = kern.aufgabe_neu(self.con, self.pid, "TL", "Vorher", "TL")
        a, b = self.paket("Wartet"), self.paket("Frei")
        self.grund(a, f"A{vor}")
        self.assertEqual(self.kandidaten(), [b])

    def test_offener_grund_auf_einen_agenten(self):
        a = self.paket("Wartet auf TL")
        self.grund(a, "TL")
        self.assertEqual(self.kandidaten(), [])

    def test_grund_erledigt_wieder_dabei(self):
        vor = kern.aufgabe_neu(self.con, self.pid, "TL", "Vorher", "TL")
        a = self.paket("Wartet")
        self.grund(a, f"A{vor}")
        self.assertEqual(self.kandidaten(), [])
        with db.schreiben(self.con):
            wartegrund.erledige(self.con, self.pid, "aufgabe", f"A{vor}", "TL", leise=True)
        self.assertEqual(self.kandidaten(), [a])


if __name__ == "__main__":
    unittest.main()
