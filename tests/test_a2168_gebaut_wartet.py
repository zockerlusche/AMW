"""A2168 (TL #34174): Ein gebautes Paket, das nur noch auf eine Prüfung oder auf Stapel/Bündel wartet, zeigt in der Agenten-Leiste des
Leitstands und im Agenten-Fenster „wartet auf Prüfung“ bzw. „gebaut, wartet auf Bündel“ – die Zeit seit Beginn ist keine Arbeitszeit."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import unittest

from amw import db, kern
from tests.rundgang import Rundgang
from tests import test_gerade   # A2442: Modul, nicht die Klasse – sonst läuft Gerade hier noch einmal

vor = test_gerade.vor


def gebaut_warten(con, pid, aid, bezug):
    with db.schreiben(con):
        con.execute("UPDATE aufgabe SET status = 'wartet', begonnen_utc = ? WHERE id = ?", (vor(900), aid))
        db.einfuegen(con, "wartegrund", projekt_id=pid, aufgabe_id=aid, art="monitor", bezug=bezug, angelegt_utc=db.jetzt(),
                     angelegt_von="CC1")                                    # wie wartegrund.anlegen, ohne die Prüfung P5 anzulegen


class Daten(test_gerade.Gerade):
    def test_pruefung_stapel_und_anderes(self):
        for bezug, erwartet in (("pruefung:P5", "pruefung"), ("stapel:ccamw-st66", "buendel"), ("Monitor: Kaffee", None)):
            with self.subTest(bezug=bezug):
                a = kern.aufgabe_neu(self.con, self.pid, "TL", f"Paket {bezug}", agent="CC1")
                kern._posten(self.con, self.pid, "CC1", "TL", "info", f"A{a} fertig gebaut", "", aufgabe_id=a)
                gebaut_warten(self.con, self.pid, a, bezug)
                g = self.g()
                self.assertEqual((g["aufgabe"], g["gebaut"]), (a, erwartet))

    def test_laufende_aufgabe_ist_nicht_gebaut(self):
        a = self.aufgabe("Läuft noch")
        self.assertIsNone(self.g()["gebaut"])
        self.assertEqual(self.g()["aufgabe"], a)



for _name in [n for n in vars(test_gerade.Gerade) if n.startswith("test_")]:     # A2442: die geerbten Fälle laufen in test_gerade
    setattr(Daten, _name, lambda self: self.skipTest("geerbt – läuft in test_gerade"))

class Seite(Rundgang):
    def daten(self):
        kern.agent_neu(self.con, self.pid, "CC1")
        gid = self.con.execute("SELECT id FROM agent WHERE projekt_id = ? AND kennung = 'CC1'", (self.pid,)).fetchone()[0]
        with db.schreiben(self.con):
            db.einfuegen(self.con, "sitzung", agent_id=gid, claude_sitzung="s1", gestartet_utc=vor(950), letzter_puls_utc=vor(1))
        self.a = kern.aufgabe_neu(self.con, self.pid, "TL", "Rückfrage als Dialog", agent="CC1")
        kern._posten(self.con, self.pid, "CC1", "TL", "info", f"A{self.a} fertig gebaut, Prüfbitte auf dem Stapel", "", aufgabe_id=self.a)
        gebaut_warten(self.con, self.pid, self.a, "stapel:ccamw-st66")

    def test_leiste_und_fenster(self):
        kachel = "document.querySelector('.ls-agent[data-k=CC1]')"
        self.oeffnen("start", kachel)
        zeilen = self.tab.js(f"[...{kachel}.children].map(e => e.textContent)")
        self.assertEqual(zeilen[2], "gebaut, wartet auf Bündel")                            # ganz lesbar, die Nummer steht darunter
        self.assertIn(f"A{self.a}", zeilen[3])
        self.assertNotRegex(self.tab.js(f"{kachel}.innerText"), r"\d+ h")                  # keine Arbeitszeit
        self.tab.js(f"{kachel}.click()")
        self.warten("document.querySelector('.agent-dialog .macht')")
        self.assertIn("gebaut, wartet auf Bündel", self.tab.js("document.querySelector('.agent-dialog .macht').innerText"))

    def test_bilder(self):
        self.ueberall("start", "a2168-leiste", bereit="document.querySelector('.ls-agent[data-k=CC1]') && !document.getElementById('ladeanzeige')")


if __name__ == "__main__":
    unittest.main()
