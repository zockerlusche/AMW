"""A2354 (CCamw #37810, L4898/L4901): ein Lauf zählt nur dann als Browser-Lauf, wenn sein Befehl Tests AUSFÜHRT. Prüfer wie
pyright, node --check, git oder grep mit einem Browser-Testmodul als Argument bleiben leicht; unittest, pytest, testlauf und
„python tests/…“ mit einem Browser-Modul werden wie bisher schwer, ein Gesamtlauf ebenso."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import os

from amw import betrieb
from tests.test_a2151_gesamtlauf_schwer import GESAMT
from tests.test_rechner_schlange import Grund


class Erkennung(Grund):
    def setUp(self):
        super().setUp()
        self.baum = os.path.join(self.ordner.name, "baum")
        os.makedirs(os.path.join(self.baum, "tests"))
        with open(os.path.join(self.baum, "tests", "test_seite.py"), "w", encoding="utf-8") as f:
            f.write("from tests.rundgang import Rundgang\n")

    def test_pruefer_mit_browsermodul_bleiben_leicht(self):
        for befehl in ("pyright tests/test_seite.py", "pyright amw/betrieb.py tests/test_seite.py tests/test_rechnen.py",
                       "node --check amw/workbench/skript/08-wissen.js tests/test_seite.py", "git diff main -- tests/test_seite.py",
                       "grep -n Rundgang tests/test_seite.py", "python -m pyflakes tests/test_seite.py"):
            self.assertFalse(betrieb.mit_browser([befehl], self.baum), befehl)

    def test_ausfuehrende_befehle_bleiben_schwer(self):
        for befehl in ("python -m unittest tests.test_seite", "python -X utf8 -m unittest tests.test_seite",
                       "python tests/test_seite.py", "python -X utf8 tests/test_seite.py", "pytest tests/test_seite.py",
                       "python -m amw.testlauf test_seite", "pyright tests/test_seite.py && python -m unittest tests.test_seite",
                       f"cd /d {self.baum} && python -m unittest tests/test_seite.py"):
            self.assertTrue(betrieb.mit_browser([befehl], self.baum), befehl)

    def test_anmeldung_leicht_bleibt_leicht_und_gesamtlauf_schwer(self):
        a = self.start("Eins", "A", "pyright", schwer=False, befehl=["pyright tests/test_seite.py"], ordner=self.baum)
        b = self.start("Eins", "B", "Seite", schwer=False, befehl=["python -m unittest tests.test_seite"], ordner=self.baum)
        g = self.start("Zwei", "C", "Gesamtlauf", schwer=False, befehl=GESAMT)
        schwer = lambda lid: self.con.execute("SELECT schwer FROM lauf WHERE id = ?", (lid,)).fetchone()[0]
        self.assertEqual((schwer(a), schwer(b), schwer(g)), (0, 1, 1))
