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


def _ist_wsl(pfad):
    """A2332: C:\\WINDOWS\\system32\\bash.exe (und der Store-Starter unter WindowsApps) ist WSL – dort läuft der Windows-Python-Pfad
    nicht, auch der grüne Fall endet mit rc ≠ 0. Solche Shells nimmt der Test nie."""
    teile = str(pfad).replace("/", "\\").lower().split("\\")
    return any(t in ("system32", "sysnative", "windowsapps") for t in teile)


def git_sh():
    """A2332: Git-sh suchen – sh (bzw. bash) im PATH, sofern nicht WSL; sonst neben git: <Git>\\usr\\bin\\sh.exe bzw. <Git>\\bin\\sh.exe
    (git liegt in <Git>\\cmd, <Git>\\bin oder <Git>\\mingw64\\bin). Ohne Git-sh: None."""
    for name in ("sh", "bash"):
        pfad = shutil.which(name)
        if pfad and not _ist_wsl(pfad):
            return pfad
    git = shutil.which("git")
    if not git:
        return None
    ordner = os.path.dirname(os.path.realpath(git))
    for _ in range(3):
        ordner = os.path.dirname(ordner)
        for kandidat in (os.path.join(ordner, "usr", "bin", "sh.exe"), os.path.join(ordner, "bin", "sh.exe"),
                         os.path.join(ordner, "usr", "bin", "sh"), os.path.join(ordner, "bin", "sh")):
            if os.path.isfile(kandidat) and not _ist_wsl(kandidat):
                return kandidat
    return None


SH = git_sh()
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


def _pfad_ohne_sh():
    """PATH wie nach dem Dienst-Neustart (A2332): ohne jeden Ordner, in dem ein sh liegt (also ohne Git\\usr\\bin)."""
    return os.pathsep.join(o for o in os.environ.get("PATH", "").split(os.pathsep)
                           if o and not (os.path.isfile(os.path.join(o, "sh.exe")) or os.path.isfile(os.path.join(o, "sh"))))


class ShSuche(unittest.TestCase):
    """A2332: Fehlt Git\\usr\\bin im PATH, nahm der Test system32\\bash (WSL) – auch der grüne Fall wurde rot."""

    def setUp(self):
        self.ordner = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.ordner.cleanup)

    def git_baum(self, basis, git_unter, sh_unter):
        git = os.path.join(basis, "Git", *git_unter, "git.exe")
        sh = os.path.join(basis, "Git", *sh_unter, "sh.exe")
        for datei in (git, sh):
            os.makedirs(os.path.dirname(datei), exist_ok=True)
            open(datei, "wb").close()
        return git, sh

    def test_wsl_bash_wird_erkannt(self):
        self.assertTrue(_ist_wsl(r"C:\WINDOWS\system32\bash.EXE"))
        self.assertTrue(_ist_wsl(r"C:\Users\x\AppData\Local\Microsoft\WindowsApps\bash.exe"))
        self.assertFalse(_ist_wsl(r"C:\Program Files\Git\usr\bin\sh.exe"))
        self.assertFalse(_ist_wsl("/usr/bin/sh"))

    def test_ohne_sh_im_pfad_git_sh_neben_git_statt_wsl(self):
        for nr, (git_unter, sh_unter) in enumerate(((["cmd"], ["usr", "bin"]), (["cmd"], ["bin"]), (["mingw64", "bin"], ["usr", "bin"]))):
            with self.subTest(git=git_unter, sh=sh_unter):
                git, sh = self.git_baum(os.path.join(self.ordner.name, str(nr)), git_unter, sh_unter)
                wege = {"sh": None, "bash": r"C:\WINDOWS\system32\bash.EXE", "git": git}
                with mock.patch.object(shutil, "which", side_effect=lambda n, *a, **k: wege.get(n)):
                    self.assertEqual(os.path.normcase(os.path.realpath(git_sh())), os.path.normcase(os.path.realpath(sh)))

    def test_nur_wsl_und_kein_git_heisst_ueberspringen(self):
        wege = {"sh": None, "bash": r"C:\WINDOWS\system32\bash.EXE", "git": None}
        with mock.patch.object(shutil, "which", side_effect=lambda n, *a, **k: wege.get(n)):
            self.assertIsNone(git_sh())

    def test_sh_im_pfad_hat_vorrang(self):
        wege = {"sh": r"C:\Program Files\Git\usr\bin\sh.EXE", "bash": r"C:\WINDOWS\system32\bash.EXE", "git": None}
        with mock.patch.object(shutil, "which", side_effect=lambda n, *a, **k: wege.get(n)):
            self.assertEqual(git_sh(), wege["sh"])

    @unittest.skipUnless(shutil.which("git"), "kein git auf diesem Rechner")
    def test_echter_pfad_ohne_git_usr_bin(self):
        with mock.patch.dict(os.environ, {"PATH": _pfad_ohne_sh()}):
            if not shutil.which("git"):
                self.skipTest("git liegt nur neben sh im PATH")
            sh = git_sh()
        if sh is None:
            self.skipTest("kein Git-sh neben git")
        self.assertFalse(_ist_wsl(sh), sh)
        self.assertTrue(os.path.isfile(sh), sh)


@unittest.skipUnless(SH, "keine Git-sh auf diesem Rechner")
class EchterWeg(unittest.TestCase):
    @staticmethod
    def sh_ordner():
        """A2332: Ordner der Git-sh (und Git\\usr\\bin) vorn in den PATH – sonst findet die sh grep/cut nicht, wenn Git\\usr\\bin fehlt."""
        ordner = os.path.dirname(SH)
        wege = [ordner]
        usr_bin = os.path.join(os.path.dirname(ordner), "usr", "bin")
        if os.path.basename(ordner).lower() == "bin" and os.path.isdir(usr_bin):
            wege.append(usr_bin)
        return wege

    def setUp(self):
        self.ordner = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.ordner.cleanup)
        u = mock.patch.dict(os.environ, {"AMW_DB": os.path.join(self.ordner.name, "amw.db"), "LOCALAPPDATA": os.path.join(self.ordner.name, "lad"),
                                         "PATH": os.pathsep.join([*self.sh_ordner(), os.environ.get("PATH", "")])})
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
