"""Pipe-rc (A2182): Ein Lauf über sh -c '… | grep …' meldete den Rückgabewert des letzten Gliedes – ein roter unittest wurde so zu rc 0.
laufdienst.mit_pipefail setzt vor das Skript einer sh/bash -c-Zeile „set -o pipefail;“. Hier nur die reinen Fälle ohne echten Prozess
(die sh-Umgebung eines Gesamtlaufs ist eine andere als die der Entwicklung: WSL-bash statt Git-sh)."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import unittest

from amw import laufdienst

PIPE = "python -m unittest tests.test_x 2>&1 | grep -v Warnung"


class MitPipefail(unittest.TestCase):
    def test_sh_und_bash_bekommen_pipefail_vorn(self):
        for shell in ("sh", "bash", "/bin/sh", "/usr/bin/bash", "C:\\Program Files\\Git\\bin\\sh.exe", "bash.exe", "BASH.EXE"):
            with self.subTest(shell=shell):
                self.assertEqual(laufdienst.mit_pipefail([shell, "-c", PIPE]), [shell, "-c", "set -o pipefail; " + PIPE])

    def test_weitere_argumente_bleiben(self):
        self.assertEqual(laufdienst.mit_pipefail(["sh", "-c", PIPE, "arg0", "x"]), ["sh", "-c", "set -o pipefail; " + PIPE, "arg0", "x"])

    def test_andere_shells_und_programme_bleiben(self):
        for befehl in (["pwsh", "-c", PIPE], ["powershell.exe", "-c", PIPE], ["cmd", "/c", PIPE], ["python", "-c", PIPE],
                       ["zsh", "-c", PIPE], ["shx", "-c", PIPE]):
            with self.subTest(befehl=befehl):
                self.assertEqual(laufdienst.mit_pipefail(befehl), befehl)

    def test_ohne_dash_c_bleibt(self):
        for befehl in (["sh", "skript.sh"], ["sh", "-e", "-c"], ["bash"], [], ["sh", "-lc", PIPE]):
            with self.subTest(befehl=befehl):
                self.assertEqual(laufdienst.mit_pipefail(befehl), befehl)

    def test_schon_mit_pipefail_bleibt_einmal(self):
        befehl = ["bash", "-c", "set -o pipefail; " + PIPE]
        self.assertEqual(laufdienst.mit_pipefail(befehl), befehl)
        self.assertEqual(laufdienst.mit_pipefail(laufdienst.mit_pipefail(["sh", "-c", PIPE]))[2].count("pipefail"), 1)

    def test_eingabe_wird_nicht_veraendert(self):
        befehl = ["sh", "-c", PIPE]
        laufdienst.mit_pipefail(befehl)
        self.assertEqual(befehl, ["sh", "-c", PIPE])

    def test_die_shells(self):
        self.assertEqual(set(laufdienst.SHELLS), {"sh", "bash"})


if __name__ == "__main__":
    unittest.main()
