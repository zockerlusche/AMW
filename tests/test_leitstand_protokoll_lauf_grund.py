"""A2311: Live-Protokoll – die Lauf-Zeile „fertig“ zeigt nur bei rot einen lesbaren Grund. Bei rc 0 kein Grund (früher stand
dort eine einsame „0“), bei rc != 0 „Rückgabewert N“, bei abgebrochen „abgebrochen“."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import unittest

from amw import db, leitstand_protokoll as lp
from tests.test_leitstand_daten import Grund, um


class LaufGrund(Grund):
    def fertig(self, rc, status="fertig", aufgabe=None):
        l = self.lauf("Gesamtlauf", 60, aufgabe=aufgabe)
        with db.schreiben(self.con):
            self.con.execute("UPDATE lauf SET status = ?, ende_utc = ?, rc = ? WHERE id = ?", (status, um(-10), rc, l))
        e = [x for x in lp.strom(self.con, self.pid) if x["art"] == "lauf" and x["was"] == "fertig" and x["gegenstand"] == f"L{l}"]
        self.assertEqual(len(e), 1)
        return e[0]

    def test_gruener_lauf_ohne_grund(self):
        e = self.fertig(0)
        self.assertIsNone(e["grund"])                                   # alter Stand: "0"
        self.assertEqual((e["rc"], e["status"]), (0, "fertig"))

    def test_roter_lauf_mit_lesbarem_grund(self):
        e = self.fertig(1)
        self.assertEqual(e["grund"], "Rückgabewert 1")                  # alter Stand: "1"
        self.assertEqual(e["rc"], 1)
        self.assertEqual(self.fertig(-9)["grund"], "Rückgabewert -9")

    def test_abgebrochen(self):
        self.assertEqual(self.fertig(None, status="abgebrochen")["grund"], "abgebrochen")
        self.assertEqual(self.fertig(137, status="abgebrochen")["grund"], "abgebrochen")

    def test_fertig_ohne_rc_ohne_grund(self):
        self.assertIsNone(self.fertig(None)["grund"])

    def test_gegenprobe_grund_nie_nackte_zahl(self):
        for rc in (0, 1, 2, 255):
            grund = self.fertig(rc)["grund"]
            self.assertFalse(grund is not None and grund.lstrip("-").isdigit(), f"rc {rc}: {grund!r}")


if __name__ == "__main__":
    unittest.main()
