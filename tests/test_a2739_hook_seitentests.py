"""A2739 (heute dreimal Seitentests direkt statt über die Schlange – KR16): der Lauf-Hook (amw/schwer.py) erkannte bei „-m unittest“
nur test_bedienung als Browser-Test. Jetzt kommt die Erkennung aus derselben Quelle wie amw.testlauf (amw/browsertest.py: BROWSER,
ist_browser – keine zweite Handliste), auch für mehrere Module in einem Aufruf, „tests/test_x.py“ und „cd <pfad> && …“; abgewiesen wird
mit dem fertigen Ersatz-Befehl wie bisher. Der Hook bleibt schnell: amw.schwer lädt weder amw.testlauf noch unittest."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import os
import subprocess
import sys
import unittest

from amw import betrieb, browsertest, schwer, testlauf

WURZEL = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def hook(befehl, cwd=WURZEL):
    return schwer.entscheide({"hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_input": {"command": befehl}, "cwd": cwd})


class Hook(unittest.TestCase):
    def abgewiesen(self, befehl, cwd=WURZEL):
        a = hook(befehl, cwd)
        self.assertIsNotNone(a, befehl)
        grund = a["hookSpecificOutput"]["permissionDecisionReason"]
        self.assertEqual(a["hookSpecificOutput"]["permissionDecision"], "deny")
        self.assertIn("Browser-Tests", grund)
        self.assertIn("lauf ausfuehren", grund)
        self.assertIn(befehl.split("&&")[-1].strip(), grund)                                 # der fertige Ersatz-Befehl
        return grund

    def test_seitentest_direkt_abgewiesen(self):
        self.abgewiesen("python -X utf8 -m unittest tests.test_projektweg_seite")

    def test_mehrere_module_eines_davon_mit_browser(self):
        self.abgewiesen("python -m unittest tests.test_wartegrund tests.test_projektweg_seite.Seite")

    def test_als_datei_und_mit_cd(self):
        self.abgewiesen("python -X utf8 tests/test_projektweg_seite.py")
        self.abgewiesen(f'cd "{WURZEL}" && python -m unittest tests.test_projektweg_seite', cwd=os.path.dirname(WURZEL))

    def test_reiner_datentest_laeuft(self):
        self.assertIsNone(hook("python -X utf8 -m unittest tests.test_wartegrund"))
        self.assertIsNone(hook("python -m unittest tests.test_wartegrund.Verweise.test_verweise_lesen"))

    def test_ueber_lauf_ausfuehren_laeuft(self):
        self.assertIsNone(hook("python amw-cli.py lauf ausfuehren --schwer -- python -m unittest tests.test_projektweg_seite"))

    def test_nur_text_zaehlt_nicht(self):
        self.assertIsNone(hook('git commit -m "test_projektweg_seite angepasst"'))


class EineQuelle(unittest.TestCase):
    def test_testlauf_und_betrieb_nutzen_dieselbe_erkennung(self):
        self.assertIs(testlauf.ist_browser, browsertest.ist_browser)
        self.assertIs(testlauf.BROWSER, browsertest.BROWSER)
        seite = os.path.join(WURZEL, "tests", "test_projektweg_seite.py")
        self.assertTrue(browsertest.ist_browser(seite))
        self.assertTrue(betrieb.mit_browser("python -m unittest tests.test_projektweg_seite", WURZEL))
        self.assertFalse(betrieb.mit_browser("python -m unittest tests.test_wartegrund", WURZEL))

    def test_hook_laedt_keine_schweren_module(self):
        r = subprocess.run([sys.executable, "-c", "import sys; sys.path.insert(0, sys.argv[1]); import amw.schwer; "
                            "print('amw.testlauf' in sys.modules, 'unittest' in sys.modules)", WURZEL],
                           capture_output=True, text=True, timeout=60, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        self.assertEqual(r.stdout.split(), ["False", "False"], r.stderr)


if __name__ == "__main__":
    unittest.main()
