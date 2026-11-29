"""A2182: Ein Lauf über sh -c '… | grep …' meldete rc 0, obwohl der Test rot war – der Rückgabewert war der von grep/cut.
Jetzt setzt die AMW vor das Skript einer sh/bash -c-Zeile „set -o pipefail;“ – im Terminal (amw lauf ausfuehren) und wenn der
Dienst den Lauf rechnet. Ein roter Test bleibt rot, ein grüner bleibt grün."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import contextlib
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

from amw import betrieb, db, kern, laufdienst

TOT = 2 ** 22 + 7
SH = shutil.which("sh") or shutil.which("bash")
SKRIPT = """import sys
print("Ran 3 tests")
print("FAILED (failures=1)" if sys.argv[1] == "1" else "OK")
sys.exit(int(sys.argv[1]))
"""


class Umschreiben(unittest.TestCase):
    def test_sh_c_bekommt_pipefail(self):
        self.assertEqual(laufdienst.mit_pipefail(["sh", "-c", "python -m unittest x 2>&1 | grep OK"]),
                         ["sh", "-c", "set -o pipefail; python -m unittest x 2>&1 | grep OK"])
        self.assertEqual(laufdienst.mit_pipefail([r"C:\Program Files\Git\usr\bin\bash.exe", "-c", "a | b"])[2], "set -o pipefail; a | b")

    def test_andere_befehle_bleiben(self):
        for b in (["python", "-m", "unittest"], ["python -m unittest | grep x"], ["cmd", "/c", "a | b"], ["sh", "skript.sh"],
                  ["sh", "-c", "set -o pipefail; a | b"]):
            self.assertEqual(laufdienst.mit_pipefail(b), b)


@unittest.skipUnless(SH, "keine sh/bash auf diesem Rechner")
class EchterWeg(unittest.TestCase):
    def setUp(self):
        self.ordner = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.ordner.cleanup)
        u = mock.patch.dict(os.environ, {"AMW_DB": os.path.join(self.ordner.name, "amw.db"), "LOCALAPPDATA": os.path.join(self.ordner.name, "lad")})
        u.start()
        self.addCleanup(u.stop)
        self.con = db.anlegen(os.environ["AMW_DB"])
        self.addCleanup(self.con.close)
        with open(os.path.join(self.ordner.name, "suite.py"), "w", encoding="utf-8") as f:
            f.write(SKRIPT)
        with db.schreiben(self.con):
            self.pid = db.einfuegen(self.con, "projekt", name="P", angelegt_utc=db.jetzt(), einstellungen=json.dumps({}))
        kern.agent_neu(self.con, self.pid, "TL", rolle="lead")
        kern.agent_neu(self.con, self.pid, "CC1")
        with db.schreiben(self.con):                     # der Dienst rechnet nur im Arbeitsordner des Agenten (D982)
            self.con.execute("UPDATE agent SET ordner = ? WHERE kennung = 'CC1'", (self.ordner.name,))
        mock.patch.object(laufdienst, "PRUEF_S", 0.2).start()
        self.addCleanup(mock.patch.stopall)

    def befehl(self, rc):
        python = sys.executable.replace("\\", "/")
        return [SH, "-c", f'"{python}" suite.py {rc} 2>&1 | grep -E "Ran|OK|FAILED" | cut -c1-80']

    def terminal(self, rc):
        from amw import cli
        alt = os.getcwd()
        os.chdir(self.ordner.name)
        self.addCleanup(os.chdir, alt)
        with mock.patch.dict(os.environ, {"AMW_AGENT": "", "AMW_PROJEKT": ""}), contextlib.redirect_stdout(io.StringIO()):
            return cli.main(["lauf", "ausfuehren", "--leicht", "--beschreibung", "Probe", "--projekt", "P", "--von", "CC1", "--",
                             *self.befehl(rc)])

    def dienst(self, rc):
        lid = betrieb.lauf_start(self.con, self.pid, "CC1", "Probe Dienst", warten=True, speicher_frei=32.0, braucht_gb=1,
                                 befehl=self.befehl(rc), ordner=self.ordner.name,
                                 ergebnis_datei=os.path.join(self.ordner.name, "aus.txt"), waechter=TOT)
        laufdienst.Laufdienst(self.con, starten=lambda ziel, *args: ziel(*args)).runde()
        return self.con.execute("SELECT rc FROM lauf WHERE id = ?", (lid,)).fetchone()["rc"]

    def test_roter_test_hinter_pipe_ist_rot_im_terminal(self):
        self.assertNotEqual(self.terminal(1), 0)

    def test_roter_test_hinter_pipe_ist_rot_im_dienst(self):
        rc = self.dienst(1)
        self.assertIsNotNone(rc)                                       # der Dienst hat den Lauf wirklich gerechnet
        self.assertNotEqual(rc, 0)

    def test_gegenprobe_gruen_bleibt_gruen_im_terminal(self):
        self.assertEqual(self.terminal(0), 0)

    def test_gegenprobe_gruen_bleibt_gruen_im_dienst(self):
        self.assertEqual(self.dienst(0), 0)


if __name__ == "__main__":
    unittest.main()
