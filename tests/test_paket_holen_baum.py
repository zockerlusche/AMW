"""A2659: „amw paket holen“ legt den Arbeitsbaum selbst an – im Ordner baum_wurzel, sonst im Ordner der Arbeitsplätze
(platz_wurzel), wo auch das Aufräumen sucht. Nur ohne beides ein Hinweis, und der nennt den vollen Zielpfad, nie einen Platzhalter."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import json
import os

from amw import db
from tests.test_startwissen import Grund, g


class Holen(Grund):
    def einstellen(self, **werte):                    # platz_wurzel setzt sonst nur der Mensch (und nie auf C:) – hier direkt
        e = json.loads(self.con.execute("SELECT einstellungen FROM projekt WHERE id = ?", (self.pid,)).fetchone()[0] or "{}")
        with db.schreiben(self.con):
            self.con.execute("UPDATE projekt SET einstellungen = ? WHERE id = ?", (json.dumps(e | werte), self.pid))

    def test_nur_platz_wurzel_baum_dort_angelegt(self):
        a = self.aufgabe("plus genauer", rang=10)
        work = os.path.join(self.ordner.name, "P-work")
        os.makedirs(work)
        self.einstellen(platz_wurzel=work)
        rc, aus = self.cli("paket", "holen", "--von", "CC1")
        self.assertEqual(rc, 0, aus)
        baum = os.path.join(work, f"a{a}")
        self.assertTrue(os.path.isdir(baum), aus)
        self.assertIn(f"Arbeitsbaum {baum}", aus)
        self.assertEqual(g(baum, "rev-parse", "--abbrev-ref", "HEAD"), f"a{a}")
        self.assertFalse(os.path.exists(os.path.join(self.ordner.name, f"repo-a{a}")))      # nicht neben dem Projektordner

    def test_baum_wurzel_geht_vor(self):
        a = self.aufgabe("plus genauer", rang=10)
        work, baeume = os.path.join(self.ordner.name, "P-work"), os.path.join(self.ordner.name, "baeume")
        os.makedirs(work)
        os.makedirs(baeume)
        self.einstellen(platz_wurzel=work, baum_wurzel=baeume)
        rc, aus = self.cli("paket", "holen", "--von", "CC1")
        self.assertEqual(rc, 0, aus)
        self.assertTrue(os.path.isdir(os.path.join(baeume, f"a{a}")), aus)
        self.assertFalse(os.path.exists(os.path.join(work, f"a{a}")))

    def test_ohne_beides_hinweis_mit_vollem_pfad(self):
        a = self.aufgabe("plus genauer", rang=10)
        rc, aus = self.cli("paket", "holen", "--von", "CC1")
        self.assertEqual(rc, 0, aus)
        self.assertNotIn("<eigener Ordner>", aus)
        self.assertIn(os.path.join(f"{os.path.normpath(self.repo)}-work", f"a{a}"), aus)
        self.assertIn("platz_wurzel", aus)
        self.assertFalse(os.path.exists(os.path.join(f"{self.repo}-work", f"a{a}")))   # nur der Hinweis, nichts angelegt


if __name__ == "__main__":
    import unittest
    unittest.main()
