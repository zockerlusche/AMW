"""A2360 (Marcel 01.12. 13:40, TL #37835, B2949): der Gesamtlauf beim Bündel rechnet die schnellen Tests ganz, von den Klick-Tests
(Browser) nur die, die die geänderten Bereiche berühren. Zuordnung Datei → Klick-Modul automatisch: ein amw-Modul über seinen Namen im
Testmodul (Import), eine Workbench-Datei über die Seiten, die sie zeichnet (function sichtX) und die das Testmodul besucht; gemeinsame
Bausteine und die Testlauf-Mechanik nehmen alle Klick-Module mit. Gesteuert über AMW_KLICK_BASIS – der Befehl bleibt derselbe, damit
der Lauf weiter als Gesamtlauf zählt."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import os
import subprocess
from unittest import mock

from amw import testlauf
from tests import test_testlauf as tt

KLICK = "# Klick-Test (tests." + "rundgang)\nimport unittest\n\nclass K(unittest.TestCase):\n    def test_k(self):\n        pass\n"   # zusammengesetzt: dieses Modul ist kein Klick-Test


class Auswahl(tt.LaufGrund):
    def setUp(self):
        super().setUp()
        self.datei("test_betrieb_seite.py", KLICK + "# oeffnen('betrieb')\n")
        self.datei("test_fuer_dich_seite.py", KLICK.replace("import unittest", "import unittest\nfrom amw import fuer_dich") + "# oeffnen('start')\n")
        self.datei("test_projektweg_seite.py", KLICK + "# oeffnen(\"projektweg\")\n")
        self.datei("test_schnell.py", tt.GRUEN)
        self.datei("hilfe_seite.py", "x = 1\n")
        skript = os.path.join(self.ordner.name, "amw", "workbench", "skript")
        os.makedirs(skript)
        for name, text in (("00-anfang.js", "const API = '';\n"), ("05-start.js", "function sichtStart() {}\n"),
                           ("13-betrieb.js", "async function sichtBetrieb() {}\n"), ("18-projektweg-ansichten.js", "function pwKarte() {}\n"),
                           ("08-wissen.js", "function sichtThemen() {}\nfunction sichtProjektweg() {}\n")):
            with open(os.path.join(skript, name), "w", encoding="utf-8") as f:
                f.write(text)

    def wahl(self, *dateien):
        return testlauf.klick_auswahl(list(dateien), self.ordner.name)[0]

    def test_nur_ein_amw_modul_keine_fremden_klick_tests(self):
        self.assertEqual(self.wahl("amw/x.py"), set())
        self.assertEqual(self.wahl("amw/fuer_dich.py"), {"test_fuer_dich_seite"})
        self.assertEqual(self.wahl("doc/hilfe/planung.md"), set())

    def test_workbench_datei_nimmt_ihre_seite_mit(self):
        self.assertEqual(self.wahl("amw/workbench/skript/13-betrieb.js"), {"test_betrieb_seite"})
        self.assertEqual(self.wahl("amw/workbench/skript/08-wissen.js"), {"test_projektweg_seite"})
        self.assertEqual(self.wahl("amw/workbench/skript/18-projektweg-ansichten.js"), {"test_projektweg_seite"})   # Name der Datei

    def test_testlauf_mechanik_und_gemeinsame_bausteine_nehmen_alle(self):
        for d in ("tests/rundgang.py", "tests/test_aktualisieren.py", "amw/testlauf.py", "amw/workbench/skript/00-anfang.js",
                  "amw/workbench/stil/02-bausteine.css", "amw/workbench.py", "amw/workbench/seite.html",
                  "amw/workbench/texte/de.json", "amw/workbench/texte/en.json", "amw/workbench/bild/logo.svg"):   # Texte: Klick-Tests lesen textContent
            namen, grund = testlauf.klick_auswahl([d], self.ordner.name)
            self.assertIsNone(namen, d)
            self.assertIn(d, grund)

    def test_geaendertes_klick_modul_und_seine_hilfe(self):
        self.assertEqual(self.wahl("tests/test_betrieb_seite.py"), {"test_betrieb_seite"})
        self.assertEqual(self.wahl("tests/test_schnell.py"), set())                   # schnelle Tests laufen ohnehin ganz


class Lauf(tt.LaufGrund):
    def git(self, *a):
        subprocess.run(["git", "-C", self.ordner.name, "-c", "user.name=t", "-c", "user.email=t@t", *a], check=True, capture_output=True,
                       stdin=subprocess.DEVNULL)

    def test_basis_schnelle_ganz_klick_nur_betroffene(self):
        self.datei("test_schnell.py", tt.GRUEN)
        self.datei("test_betrieb_seite.py", KLICK.replace("pass", "open('lief-betrieb', 'w').close()") + "# 'betrieb'\n")
        self.datei("test_start_seite.py", KLICK.replace("pass", "open('lief-start', 'w').close()") + "# 'start'\n")
        os.makedirs(os.path.join(self.ordner.name, "amw", "workbench", "skript"))
        js = os.path.join(self.ordner.name, "amw", "workbench", "skript", "13-betrieb.js")
        with open(js, "w", encoding="utf-8") as f:
            f.write("function sichtBetrieb() {}\n")
        with open(os.path.join(self.ordner.name, ".gitignore"), "w", encoding="utf-8") as f:
            f.write("dauer.json\nlief-*\n__pycache__/\n")
        self.git("init", "-q")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "basis")
        basis = subprocess.run(["git", "-C", self.ordner.name, "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
        with open(js, "a", encoding="utf-8") as f:
            f.write("// geändert\n")
        self.git("commit", "-qam", "paket")
        with mock.patch.dict(os.environ, {"AMW_KLICK_BASIS": basis}):
            rc, aus = self.lauf(2)
        self.assertEqual(rc, 0, aus)
        self.assertIn("Klick-Tests nur für geänderte Bereiche: 1 von 2", aus)
        self.assertIn("test_start_seite", aus)                                          # genannt als nicht gelaufen
        self.assertIn("Ran 4 tests", aus)                                               # 3 schnelle + 1 Klick
        self.assertTrue(os.path.exists(os.path.join(self.ordner.name, "lief-betrieb")))
        self.assertFalse(os.path.exists(os.path.join(self.ordner.name, "lief-start")))
        rc, aus = self.lauf(2)                                                          # ohne Basis: alles wie bisher
        self.assertEqual(rc, 0, aus)
        self.assertIn("Ran 5 tests", aus)
        self.assertNotIn("Klick-Tests nur", aus)
