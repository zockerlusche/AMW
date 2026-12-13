"""A2976 (Marcel 13.12. 15:00): nie ein Anmeldefenster aus der AMW. Um 13:27:04 UTC öffneten sich mehrere Fenster des Git Credential
Manager, als ein Testlauf stand – Läufe und Auslieferung riefen git ohne Abfrage-Sperre. Jetzt:
1. jeder Lauf (Schlange, amw lauf ausfuehren, Gesamtlauf, Prüfung C – alle über laufdienst.temp_an/temp_bei) und amw.testlauf geben
   ihren Kindprozessen GIT_TERMINAL_PROMPT=0 und GCM_INTERACTIVE=never;
2. Auslieferung und Veröffentlichung ebenso; ohne gespeicherte Anmeldung scheitert der Push sauber mit „Anmeldung fehlt“;
3. die Werte stehen an einer Stelle: sicherung.ohne_anmeldung (sicherung.umgebung nutzt sie)."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import json
import os
import subprocess
import tempfile
import unittest
from unittest import mock

from amw import auslieferung, laufdienst, sicherung, testlauf, veroeffentlichung
from tests import test_leitstand_daten as daten_test

SPERRE = {"GIT_TERMINAL_PROMPT": "0", "GCM_INTERACTIVE": "never"}
OHNE = "fatal: could not read Username for 'https://github.com': terminal prompts disabled"


def hat_sperre(env):
    return {k: env.get(k) for k in SPERRE} == SPERRE


class EineStelle(unittest.TestCase):
    def test_ohne_anmeldung_und_umgebung(self):
        self.assertTrue(hat_sperre(sicherung.ohne_anmeldung({"PATH": "x"})))
        self.assertEqual(sicherung.ohne_anmeldung({"PATH": "x"})["PATH"], "x")
        self.assertTrue(hat_sperre(sicherung.umgebung()))


class Laeufe(unittest.TestCase):
    def test_temp_ordner_des_laufs_traegt_die_sperre(self):
        with tempfile.TemporaryDirectory() as d:
            env, ordner = laufdienst.temp_bei(d, {"PATH": "x"})
            self.assertTrue(ordner)
            self.assertTrue(hat_sperre(env))

    def test_auch_wenn_der_temp_ordner_nicht_geht(self):
        with mock.patch("os.makedirs", side_effect=OSError("voll")):
            env, ordner = laufdienst.temp_bei("Q:/gibt-es-nicht", {"PATH": "x"})
        self.assertIsNone(ordner)
        self.assertTrue(hat_sperre(env))

    def test_testlauf_gibt_sie_allen_kindern(self):
        gesehen = {}
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, {}, clear=False):
            for k in SPERRE:
                os.environ.pop(k, None)
            liste = os.path.join(d, "module.json")
            with open(liste, "w", encoding="utf-8") as f:
                json.dump([], f)
            with mock.patch.object(testlauf, "arbeiter", side_effect=lambda namen, bericht: gesehen.update(os.environ) or 0):
                testlauf.main(["--arbeiter", liste, os.path.join(d, "bericht.json")])
        self.assertTrue(hat_sperre(gesehen))


class Auslieferung(unittest.TestCase):
    def umgebung_von(self, aufruf):
        with mock.patch("subprocess.run", return_value=subprocess.CompletedProcess([], 0, "", "")) as run:
            aufruf()
        return run.call_args.kwargs.get("env") or {}

    def test_laufen_der_kette_und_der_veroeffentlichung(self):
        self.assertTrue(hat_sperre(self.umgebung_von(lambda: auslieferung._laufen(["git", "push"], "."))))
        self.assertTrue(hat_sperre(self.umgebung_von(lambda: veroeffentlichung._laufen(["git", "push"], "."))))

    def test_push_ohne_anmeldung_haelt_mit_klarem_grund(self):
        k = auslieferung.Kette.__new__(auslieferung.Kette)
        k.repo, k.erledigt, k.extern = ".", [], lambda befehl, ordner: (128, OHNE)
        with self.assertRaisesRegex(auslieferung.Stopp, "Anmeldung fehlt"):
            k.git("push", "-q", "origin", "main", schritt="Push")


class Veroeffentlichung(daten_test.Grund):
    def test_meldet_fehlende_anmeldung_an_den_lead(self):
        def lauf(befehl, repo):
            if befehl[:2] == ["git", "ls-remote"]:
                return 0, ""
            if befehl[:2] == ["git", "tag"]:
                return 0, ""
            return 128, OHNE
        with self.assertRaisesRegex(Exception, "Anmeldung fehlt"):
            veroeffentlichung.veroeffentlichen(self.con, self.pid, "TL", lauf=lauf, repo=self.ordner.name)
        kurz = [r[0] for r in self.con.execute("SELECT n.kurz FROM nachricht n JOIN empfang e ON e.nachricht_id = n.id"
                                               " WHERE e.agent = 'TL' AND n.von = 'AMW'")]
        self.assertTrue(any("Anmeldung fehlt" in k for k in kurz), kurz)


if __name__ == "__main__":
    unittest.main()
