"""A2556 (Marcel 17:40 über TL #41996): Temp-Ordner nie direkt unter einer Laufwerkswurzel – die AMW gibt jedem Agenten im
Pflicht-Kontext seinen Temp-Pfad im Arbeitsordner des Projekts vor (<Work>/<projekt>/temp/agenten/<kennung>, mit Marke) und räumt
ihn weg, sobald der Agent keine aktive oder ruhende Sitzung mehr hat. Dazu G22 Fassung 7 (Worktrees nur per git worktree remove)."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import os
import tempfile
import unittest
from unittest import mock

from amw import db, kern, laufdienst, regelwerk


class AgentTemp(unittest.TestCase):
    def setUp(self):
        self.ordner = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.ordner.cleanup)
        self.work = os.path.join(self.ordner.name, "work")
        p = mock.patch.dict(os.environ, {"AMW_WORK": self.work})
        p.start()
        self.addCleanup(p.stop)
        self.con = db.anlegen(os.path.join(self.ordner.name, "t.db"))
        self.addCleanup(lambda: self.con.close())
        with db.schreiben(self.con):
            self.pid = db.einfuegen(self.con, "projekt", name="Mein Shop", angelegt_utc=db.jetzt())
        kern.agent_neu(self.con, self.pid, "CC1")
        self.soll = os.path.join(self.work, "mein-shop", "temp", "agenten", "cc1")

    def sitzung(self, zustand):
        aid = kern.agent_zeile(self.con, self.pid, "CC1")["id"]
        with db.schreiben(self.con):
            self.con.execute("UPDATE sitzung SET zustand = 'beendet' WHERE agent_id = ?", (aid,))
            db.einfuegen(self.con, "sitzung", agent_id=aid, gestartet_utc=db.jetzt(), zustand=zustand)

    def test_pflichtkontext_nennt_den_temp_pfad_und_legt_ihn_an(self):
        with db.schreiben(self.con):                 # A2847: der Satz nennt den Temp-Ordner im Arbeitsordner des Projekts
            self.con.execute("UPDATE projekt SET einstellungen = ? WHERE id = ?", ('{"platz_wurzel": "%s"}' % self.work.replace("\\", "\\\\"), self.pid))
        text = kern.kontext(self.con, self.pid, "CC1")
        self.assertIn(f"Dein Temp-Ordner darin: {os.path.join(self.work, 'temp', 'agenten', 'cc1')}", text)
        self.assertIn("nie daneben oder unter einer Laufwerkswurzel", text)
        self.assertIn("git worktree remove --force", text)
        self.assertTrue(os.path.isfile(os.path.join(self.work, "temp", "agenten", "cc1", laufdienst.AGENT_MARKE)))
        self.assertNotEqual(os.path.splitdrive(self.soll)[1].strip("\/").count(os.sep), 0)    # nie direkt unter der Wurzel

    def test_aufraeumen_nur_ohne_aktive_sitzung_und_nur_mit_marke(self):
        self.sitzung("aktiv")
        laufdienst.agent_temp(self.con, self.pid, "CC1")
        with open(os.path.join(self.soll, "probe.txt"), "w", encoding="utf-8") as f:
            f.write("x")
        fremd = os.path.join(os.path.dirname(self.soll), "fremd")             # ohne Marke: nie anfassen
        os.makedirs(fremd)
        self.assertEqual(laufdienst.temp_aufraeumen(self.con), 0)
        self.assertTrue(os.path.isfile(os.path.join(self.soll, "probe.txt")))
        self.sitzung("ruht")
        self.assertEqual(laufdienst.temp_aufraeumen(self.con), 0)
        self.sitzung("beendet")
        self.assertEqual(laufdienst.temp_aufraeumen(self.con), 1)
        self.assertFalse(os.path.exists(self.soll))
        self.assertTrue(os.path.isdir(fremd))


class G14Fassung9(unittest.TestCase):
    """A3041 (B3092): G22 „Rekursiv löschen nur abgesichert“ ist in G14 „Löschen“ aufgegangen (Fassung 9) – Worktrees nur per
    git worktree remove --force, rekursiv nur im Temp-Pfad der AMW."""

    def test_g14_nennt_worktree_remove_und_den_temp_pfad(self):
        for sprache, temp in (("de", "Temp-Pfad"), ("en", "temp path")):
            v = regelwerk.vorlage(sprache)
            g14 = next(r for r in v["regeln"] if r["nr"] == "G14")
            self.assertEqual((v["nummer"], g14["geaendert"]), (9, 9))
            self.assertIn("git worktree remove --force", g14["text"])
            self.assertIn("${VAR:?}", g14["text"])
            self.assertIn(temp, g14["text"])
            self.assertNotIn("G22", [r["nr"] for r in v["regeln"]])
        self.assertEqual(regelwerk.pruefen(), [])

    def test_aeltere_g14_ist_neue_fassung(self):
        g14 = next(r for r in regelwerk.vorlage()["regeln"] if r["nr"] == "G14")
        self.assertTrue(regelwerk._veraltet("G14/8", g14))
        self.assertFalse(regelwerk._veraltet("G14/9", g14))


if __name__ == "__main__":
    unittest.main()
