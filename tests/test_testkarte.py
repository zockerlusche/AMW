"""A2439 (B2993 Punkt 1, Zuarbeit für A2440): die Datei → Tests-Karte. tests_fuer(dateien) nennt die Testmodule, die eine geänderte
Datei prüfen: (a) das Testmodul importiert das Modul, (b) es nennt die Datei per Name im Quelltext, (c) die Wächter aus testlauf.WAECHTER
immer, (d) Workbench-Skripte, -Stile und -Texte → die Seitentests, die die Seite laden (testlauf.klick_auswahl). dauer(module) zählt
die Sekunden aus dem letzten Volltest (daten/laeufe/L….txt, Zeilen „[n/m] modul ok 12.3s“)."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import os
import tempfile
import unittest

from amw import testkarte, testlauf

WURZEL = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def karte(*dateien):
    return set(testkarte.tests_fuer(list(dateien), wurzel=WURZEL))


class Karte(unittest.TestCase):
    def test_import_findet_das_testmodul(self):
        self.assertIn("test_grobplan", karte("amw/grobplan.py"))
        self.assertIn("test_testkarte", karte("amw/testkarte.py"))
        self.assertNotIn("test_grobplan", karte("amw/testkarte.py"))

    def test_waechter_immer(self):
        for d in ("amw/grobplan.py", "README.md", "amw/workbench/skript/17-leitstand.js"):
            self.assertTrue(set(testlauf.WAECHTER) <= karte(d), d)
        nie = "gibt/es/" + "nie" + "_da.txt"                                               # zusammengesetzt: kein Test nennt den Namen
        self.assertEqual(karte(nie), set(testlauf.WAECHTER))                               # nichts sonst: nur die Wächter

    def test_skript_der_workbench_die_seitentests(self):
        k = karte("amw/workbench/skript/17-leitstand.js")
        for m in ("test_leitstand_takt", "test_leitstand_amw_karte"):                   # öffnen „start“, rufen lsTakt… / lsAmw… auf
            self.assertIn(m, k)
        self.assertNotIn("test_grobplan", k)
        self.assertIn("test_leitstand_takt", karte("amw/workbench/stil/05-leitstand.css"))   # Stil: über den Dateinamen (Seiten)

    def test_name_im_quelltext(self):
        k = karte("amw/schema.sql")                                                       # wird nicht importiert, aber im Test genannt
        nennen = set()
        for n, p in testlauf.module(WURZEL):
            with open(p, encoding="utf-8", errors="replace") as f:
                if "schema.sql" in f.read():
                    nennen.add(n)
        self.assertTrue(nennen and nennen <= k, nennen - k)

    def test_testdatei_und_hilfe(self):
        self.assertIn("test_grobplan", karte("tests/test_grobplan.py"))                 # die Testdatei selbst
        k = karte("tests/rundgang.py")                                                   # Hilfe für Tests: wer sie lädt
        self.assertIn("test_leitstand_takt", k)
        self.assertNotIn("test_grobplan", k)

    def test_sortiert_ohne_doppel(self):
        x = testkarte.tests_fuer(["amw/grobplan.py", "amw/grobplan.py", "tests/test_grobplan.py"], wurzel=WURZEL)
        self.assertEqual(x, sorted(set(x)))


class Dauer(unittest.TestCase):
    def setUp(self):
        self.ordner = tempfile.mkdtemp()
        self.addCleanup(lambda: [os.remove(os.path.join(self.ordner, f)) for f in os.listdir(self.ordner)])

    def datei(self, name, kopf, zeilen):
        with open(os.path.join(self.ordner, name), "w", encoding="utf-8", newline="\n") as f:
            f.write(kopf + "\n" + "\n".join(zeilen) + "\n")

    def test_summe_aus_dem_letzten_volltest(self):
        self.datei("L10.txt", "# AMW L10 · CCamwTL · Gesamtlauf Bündel 1.0.0 @abc", ["[1/3] test_a ok 1.5s (pw)", "[2/3] test_b ok 10.0s (pw)",
                                                                                     "[3/3] test_c rot 4.0s (b1)"])
        self.datei("L11.txt", "# AMW L11 · CCamw3 · A2439 Teil-Lauf", ["[1/1] test_a ok 99.0s (pw)"])      # kein Volltest
        self.datei("L9.txt", "# AMW L9 · CCamwTL · Gesamtlauf Bündel 0.9.0 @def", ["[1/1] test_a ok 50.0s (pw)"])   # älter
        self.assertEqual(testkarte.letzter_volltest(self.ordner), os.path.join(self.ordner, "L10.txt"))
        self.assertEqual(testkarte.zeiten(self.ordner), {"test_a": 1.5, "test_b": 10.0, "test_c": 4.0})
        self.assertAlmostEqual(testkarte.dauer(["test_a", "test_b"], ordner=self.ordner), 11.5)
        self.assertAlmostEqual(testkarte.dauer(["test_a", "test_neu"], ordner=self.ordner), 1.5 + testkarte.OHNE_MESSUNG_S)   # ungemessen: vorsichtig

    def test_ohne_volltest(self):
        self.assertIsNone(testkarte.letzter_volltest(self.ordner))
        self.assertAlmostEqual(testkarte.dauer(["test_a"], ordner=self.ordner), testkarte.OHNE_MESSUNG_S)


if __name__ == "__main__":
    unittest.main()
