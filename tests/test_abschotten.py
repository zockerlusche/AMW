"""Automatismus statt Gebot: Jede Testdatei importiert tests.abschotten als Erstes – sonst schlägt dieser Test fehl."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import ast
import glob
import os
import unittest

HIER = os.path.dirname(os.path.abspath(__file__))
ZEILE = "import tests.abschotten"


class Abschotten(unittest.TestCase):
    def test_jede_testdatei_importiert_es_zuerst(self):
        fehlt = []
        for p in sorted(glob.glob(os.path.join(HIER, "test_*.py"))):
            with open(p, encoding="utf-8") as f:
                baum = ast.parse(f.read())
            importe = [n for n in baum.body if isinstance(n, (ast.Import, ast.ImportFrom))]
            if not importe or ast.unparse(importe[0]) != ZEILE:
                fehlt.append(os.path.basename(p))
        self.assertEqual(fehlt, [], f"als ersten Import „{ZEILE}  # noqa: F401“ ergänzen")

    def test_zugangs_ordner_ist_der_eigene(self):
        self.assertEqual(os.environ["LOCALAPPDATA"], tests.abschotten.ORDNER)
        self.assertIn("amw-test-lokal-", tests.abschotten.ORDNER)

    def test_git_fragt_nie_nach_anmeldung_und_erreicht_github_nicht(self):
        """Ein Testlauf öffnete beim Menschen das Anmeldefenster von git (Credential Manager) und stand still: ein Test rief git gegen
        origin = GitHub. In Tests fragt git nie (kein Fenster, keine Eingabe), und GitHub-Adressen zeigen auf einen Ordner, den es
        nicht gibt – ein solcher Aufruf scheitert sofort und lokal, statt zu warten."""
        import subprocess
        import time
        self.assertEqual((os.environ.get("GIT_TERMINAL_PROMPT"), os.environ.get("GCM_INTERACTIVE")), ("0", "never"))
        t0 = time.monotonic()
        r = subprocess.run(["git", "ls-remote", "https://github.com/beispiel/gibt-es-nicht.git"], capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=60, stdin=subprocess.DEVNULL,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        self.assertNotEqual(r.returncode, 0)
        self.assertIn(tests.abschotten.KEIN_REMOTE.rstrip("/"), (r.stdout + r.stderr).replace("\\", "/"))   # umgelenkt, nicht im Netz
        self.assertLess(time.monotonic() - t0, 20)

    def test_startskript_nie_ins_repo(self):
        """A1883: das Startskript (agenten-start.bat) landet in Tests im Temp-Ordner, nie im Arbeitsordner oder Prüfklon –
        auch über die Vorgaben von schnell() und startskript_fuer()."""
        from amw import assistent, db, einrichtung
        ordner = os.path.normcase(tests.abschotten.ORDNER)
        self.assertTrue(os.path.normcase(assistent.STARTSKRIPT).startswith(ordner), assistent.STARTSKRIPT)
        self.assertFalse(os.path.normcase(assistent.STARTSKRIPT).startswith(os.path.normcase(einrichtung.WURZEL) + os.sep))
        con = db.anlegen(os.path.join(tests.abschotten.ORDNER, "startskript-probe.db"))
        self.addCleanup(con.close)
        with db.schreiben(con):
            pid = db.einfuegen(con, "projekt", name="Probe", angelegt_utc=db.jetzt())
        self.assertEqual(assistent.startskript_fuer(con, pid), assistent.STARTSKRIPT)   # Vorgabe erst beim Aufruf


if __name__ == "__main__":
    unittest.main()
