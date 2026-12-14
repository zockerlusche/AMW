"""A3001: Edge startet in Tests nur an einer Stelle (tests/test_aktualisieren.edge_starten) und immer ohne Anmeldung.

Ein frisches Edge-Profil (--user-data-dir) versucht sonst die stille Anmeldung mit dem Windows-Konto über den Konto-Broker; viele
Starts in kurzer Zeit (ganze Testläufe) bringen das Windows-Fenster „zu viele Anfragen“ (0x80860010, 14.12.).
- Quelltext: kein Test und kein Modul der AMW startet Edge an der gemeinsamen Stelle vorbei.
- Befehl: die Schalter gegen die Anmeldung stehen in jedem Start, das Profil ist frisch und eigen.
"""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import os
import re
import unittest

from tests import test_aktualisieren

WURZEL = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# Zeichen eines eigenen Edge-Starts: das Profil oder der DevTools-Port im Befehl (jeder Start braucht ein eigenes Profil)
START = re.compile(r"--user-data-dir|--remote-debugging-port")
STELLE = os.path.join("tests", "test_aktualisieren.py")


def quellen():
    for ordner in ("tests", "amw"):
        for wurzel, _, dateien in os.walk(os.path.join(WURZEL, ordner)):
            for d in dateien:
                if d.endswith(".py"):
                    yield os.path.relpath(os.path.join(wurzel, d), WURZEL)
    for d in os.listdir(WURZEL):
        if d.endswith(".py"):
            yield d


class Quelltext(unittest.TestCase):
    def test_edge_nur_an_einer_stelle(self):
        vorbei = []
        for pfad in quellen():
            if pfad in (STELLE, os.path.join("tests", "test_edge_start.py")):
                continue
            with open(os.path.join(WURZEL, pfad), encoding="utf-8") as f:
                for nr, zeile in enumerate(f, 1):
                    if START.search(zeile):
                        vorbei.append(f"{pfad}:{nr}")
        self.assertEqual(vorbei, [], "Edge nur über tests/test_aktualisieren.edge_starten starten")

    def test_die_stelle_selbst_startet_ueber_den_befehl(self):
        with open(os.path.join(WURZEL, STELLE), encoding="utf-8") as f:
            text = f.read()
        self.assertEqual(len(re.findall(r"Popen\(\s*\[\s*EDGE\b", text)), 0, "nur edge_befehl baut den Befehl")


class Befehl(unittest.TestCase):
    def test_ohne_anmeldung(self):
        schalter = test_aktualisieren.OHNE_ANMELDUNG
        self.assertTrue(schalter)
        b = test_aktualisieren.edge_befehl("C:/x/edge", port=9333)
        for s in schalter:
            self.assertIn(s, b)
        self.assertIn("--user-data-dir=C:/x/edge", b)
        self.assertIn("--remote-debugging-port=9333", b)
        self.assertEqual(b[-1], "about:blank")

    def test_ohne_port_und_mit_zusatz(self):
        b = test_aktualisieren.edge_befehl("C:/x/edge", zusatz=["--hide-scrollbars"])
        self.assertFalse(any(a.startswith("--remote-debugging-port") for a in b))
        self.assertIn("--hide-scrollbars", b)
        self.assertLess(b.index("--hide-scrollbars"), b.index("about:blank"))


if __name__ == "__main__":
    unittest.main()
