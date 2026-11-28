"""Tests für Schritt 3 des Projekt-Assistenten: Git (A2203). Alles in temporären Ordnern, ohne Netz."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import os
import tempfile
import unittest
from unittest import mock

from amw import projekt_assistent as pa
from amw import projekt_assistent_git as pg

NIE_FRAGEN = lambda konto, repo: (_ for _ in ()).throw(AssertionError("keine Sichtbarkeitsfrage erwartet"))  # noqa: E731


def _commit(ordner, datei="a.txt", text="x"):
    with open(os.path.join(ordner, datei), "w", encoding="utf-8") as f:
        f.write(text)
    pg.git(ordner, "add", datei)
    rc, aus = pg.git(ordner, "-c", "user.name=Test", "-c", "user.email=test@example.invalid", "-c", "commit.gpgsign=false",
                     "commit", "-m", "eins")
    assert rc == 0, aus


@unittest.skipUnless(pg.git_vorhanden(), "git fehlt")
class GitSchritt(unittest.TestCase):
    def setUp(self):
        self._t = tempfile.TemporaryDirectory()
        self.addCleanup(self._t.cleanup)
        self.basis = os.path.realpath(self._t.name)
        self.ordner = os.path.join(self.basis, "projekt")

    # --- Repo -----------------------------------------------------------------
    def test_neues_repo_mit_startzweig_und_changelog(self):
        r = pg.ausfuehren({"repo": "neu", "zweig": "haupt", "changelog_format": "keepachangelog"}, self.ordner, "Demo",
                          sichtbarkeit=NIE_FRAGEN)
        self.assertTrue(r["ok"], r["fehler"])
        self.assertEqual(r["info"]["art"], "repo")
        self.assertEqual(r["info"]["zweig"], "haupt")
        with open(os.path.join(self.ordner, "CHANGELOG.md"), encoding="utf-8") as f:
            self.assertIn("## [Unreleased]", f.read())
        self.assertTrue(any("angelegt" in a for a in r["aenderungen"]))
        nochmal = pg.pruefen({"repo": "neu"}, self.ordner)
        self.assertFalse(nochmal["ok"])
        self.assertIn("schon ein Git-Repo", " ".join(nochmal["fehler"]))
        with self.assertRaises(pg.GitSchrittFehler):
            pg.neu_anlegen(self.ordner)

    def test_vorhandenes_repo_wird_erkannt_und_eingebunden(self):
        os.makedirs(self.ordner)
        pg.git(self.ordner, "init")
        _commit(self.ordner)
        pg.git(self.ordner, "tag", "v1.2.0")
        pg.git(self.ordner, "tag", "v1.10.0")
        pg.git(self.ordner, "tag", "kein-release")
        pg.git(self.ordner, "remote", "add", "sicherung", os.path.join(self.basis, "ziel.git"))
        with open(os.path.join(self.ordner, "CHANGELOG.md"), "w", encoding="utf-8") as f:
            f.write("EIGEN\n")
        info = pg.erkennen(self.ordner)
        self.assertEqual((info["art"], info["commits"], info["sauber"]), ("repo", 1, False))
        self.assertIn("sicherung", info["remotes"])
        r = pg.ausfuehren({"repo": "vorhanden", "release_modus": "tag", "sicherung_ziel": "sicherung"}, self.ordner,
                          sichtbarkeit=NIE_FRAGEN)
        self.assertTrue(r["ok"], r["fehler"])
        self.assertEqual(r["ergebnis"]["version"], "1.10.0")                         # höchster Tag numerisch
        self.assertEqual(r["ergebnis"]["sichtbarkeit"], pg.PRIVAT)                    # Ordner = privat
        self.assertIn("nicht eingecheckte", " ".join(r["hinweise"]))
        self.assertEqual(r["aenderungen"], ["vorhandenes Git-Repo eingebunden"])
        with open(os.path.join(self.ordner, "CHANGELOG.md"), encoding="utf-8") as f:
            self.assertEqual(f.read(), "EIGEN\n")                                     # nie überschrieben
        self.assertEqual(pg.einstellungen(r["ergebnis"]),
                         {"release_modus": "tag", "changelog_format": "amw", "changelog_datei": "CHANGELOG.md",
                          "sicherung_ziel": "sicherung"})

    def test_kein_repo_und_unterordner(self):
        os.makedirs(self.ordner)
        r = pg.pruefen({"repo": "vorhanden"}, self.ordner)
        self.assertFalse(r["ok"])
        self.assertIn("kein Git-Repo", " ".join(r["fehler"]))
        with self.assertRaises(pg.GitSchrittFehler):
            pg.einbinden(self.ordner)
        with self.assertRaises(pg.GitSchrittFehler):
            pg.einbinden(os.path.join(self.basis, "gibtsnicht"))
        pg.neu_anlegen(self.ordner)
        unter = os.path.join(self.ordner, "sub")
        os.makedirs(unter)
        self.assertEqual(pg.erkennen(unter)["art"], "unterordner")
        with self.assertRaises(pg.GitSchrittFehler):
            pg.einbinden(unter)
        with self.assertRaises(pg.GitSchrittFehler):
            pg.neu_anlegen(unter)                                                    # kein Repo im Repo
        with self.assertRaises(pg.GitSchrittFehler):
            pg.neu_anlegen(os.path.join(self.ordner, "neu", "tief"))
        self.assertFalse(os.path.exists(os.path.join(self.ordner, "neu")))
        self.assertFalse(pg.pruefen({"repo": "neu"}, unter)["ok"])

    def test_ungueltiges_aendert_nichts(self):
        r = pg.ausfuehren({"repo": "neu", "zweig": "a..b", "release_modus": "xyz"}, self.ordner)
        self.assertFalse(r["ok"])
        self.assertEqual(r["aenderungen"], [])
        self.assertFalse(os.path.exists(self.ordner))
        self.assertFalse(pg.pruefen({"repo": "irgendwas"}, self.ordner)["ok"])

    # --- Release-Modus und CHANGELOG ------------------------------------------------
    def test_release_modus_datei(self):
        pg.neu_anlegen(self.ordner)
        with open(os.path.join(self.ordner, "VERSION"), "w", encoding="utf-8") as f:
            f.write("2.3.4\n")
        info = pg.erkennen(self.ordner)
        self.assertEqual(pg.release_pruefen("datei", "VERSION", info)["version"], "2.3.4")
        self.assertIsNone(pg.release_pruefen("datei", "src/version.py", info)["version"])
        for schlecht in ("", "../VERSION", "/etc/VERSION", "C:/x", ".git/HEAD", "a//b"):
            with self.assertRaises(pg.GitSchrittFehler, msg=schlecht):
                pg.release_pruefen("datei", schlecht, info)
        with self.assertRaises(pg.GitSchrittFehler):
            pg.release_pruefen("zahl", "VERSION", info)
        self.assertEqual(pg.release_pruefen("tag", None, info), {"release_modus": "tag", "version_datei": None, "version": None})
        r = pg.pruefen({"repo": "vorhanden", "release_modus": "tag"}, self.ordner)
        self.assertIn("noch kein Tag", " ".join(r["hinweise"]))
        self.assertNotIn("version_datei", pg.einstellungen(r["ergebnis"]))

    def test_changelog_formate(self):
        self.assertIn("Keep a Changelog", pg.changelog_vorlage("keepachangelog"))
        self.assertTrue(pg.changelog_vorlage("amw", "Demo").startswith("# CHANGELOG – Demo"))
        with self.assertRaises(pg.GitSchrittFehler):
            pg.changelog_vorlage("markdown")
        with self.assertRaises(pg.GitSchrittFehler):
            pg.changelog_pruefen("amw", "../CHANGELOG.md")
        os.makedirs(self.ordner)
        self.assertTrue(pg.changelog_anlegen(self.ordner, "amw", "doc/CHANGES.md", "Demo"))
        self.assertFalse(pg.changelog_anlegen(self.ordner, "keepachangelog", "doc/CHANGES.md"))
        with open(os.path.join(self.ordner, "doc", "CHANGES.md"), encoding="utf-8") as f:
            self.assertIn("Demo", f.read())

    # --- Sicherungsziel ----------------------------------------------------------
    def test_sicherungsziel_github_privat_oeffentlich_unbekannt(self):
        gefragt = []

        def frage(antwort):
            return lambda konto, repo: gefragt.append((konto, repo)) or antwort

        r = pg.sicherungsziel_pruefen("git@github.com:konto/repo.git", sichtbarkeit=frage(pg.PRIVAT))
        self.assertEqual(r["sichtbarkeit"], pg.PRIVAT)
        self.assertEqual(gefragt, [("konto", "repo")])
        with self.assertRaises(pg.GitSchrittFehler) as f:
            pg.sicherungsziel_pruefen("https://github.com/konto/offen", sichtbarkeit=frage(pg.OEFFENTLICH))
        self.assertIn("öffentlich", str(f.exception))
        self.assertEqual(pg.sicherungsziel_pruefen("https://github.com/k/r.git", sichtbarkeit=frage(None))["sichtbarkeit"],
                         pg.UNBEKANNT)
        self.assertEqual(pg.sicherungsziel_pruefen("https://example.org/k/r.git", sichtbarkeit=NIE_FRAGEN)["sichtbarkeit"],
                         pg.UNBEKANNT)
        self.assertEqual(pg.sicherungsziel_pruefen("", sichtbarkeit=NIE_FRAGEN)["sicherung_ziel"], "")
        for schlecht in ("https://nutzer:passwort@github.com/k/r.git", "irgend was", "fehlt"):
            with self.assertRaises(pg.GitSchrittFehler, msg=schlecht):
                pg.sicherungsziel_pruefen(schlecht, info={"remotes": {}}, sichtbarkeit=NIE_FRAGEN)
        with self.assertRaises(pg.GitSchrittFehler):                                 # Remote mit Zugangsdaten
            pg.sicherungsziel_pruefen("origin", info={"remotes": {"origin": "https://u:p@example.org/r.git"}},
                                      sichtbarkeit=NIE_FRAGEN)

    def test_unbekannte_sichtbarkeit_braucht_bestaetigung(self):
        ziel = "https://example.org/k/r.git"
        r = pg.pruefen({"repo": "neu", "sicherung_ziel": ziel}, self.ordner, sichtbarkeit=NIE_FRAGEN)
        self.assertFalse(r["ok"])
        self.assertIn("bestätigen", " ".join(r["fehler"]))
        r = pg.pruefen({"repo": "neu", "sicherung_ziel": ziel, "sicherung_privat_bestaetigt": True}, self.ordner,
                       sichtbarkeit=NIE_FRAGEN)
        self.assertTrue(r["ok"], r["fehler"])
        self.assertIn("kein Sicherungsziel", " ".join(pg.pruefen({"repo": "neu"}, self.ordner)["hinweise"]))

    def test_github_sichtbarkeit_ueber_gh(self):
        with mock.patch.object(pg, "_lauf", return_value=(0, "true")) as lauf:
            self.assertEqual(pg.github_sichtbarkeit("k", "r"), pg.PRIVAT)
        self.assertEqual(lauf.call_args[0][0][:3], ["gh", "api", "repos/k/r"])
        with mock.patch.object(pg, "_lauf", return_value=(0, "false")):
            self.assertEqual(pg.github_sichtbarkeit("k", "r"), pg.OEFFENTLICH)
        with mock.patch.object(pg, "_lauf", return_value=(127, "gh nicht gefunden")):
            self.assertEqual(pg.github_sichtbarkeit("k", "r"), pg.UNBEKANNT)

    # --- Im Assistenten -----------------------------------------------------------
    def test_schritt_im_assistenten(self):
        a = pa.ProjektAssistent()
        with self.assertRaises(pa.GeheimnisFehler):
            pg.schritt(a, self.ordner, {"repo": "neu", "token": "abc"})
        r = pg.schritt(a, self.ordner, {"repo": "neu", "release_modus": "xyz"})
        self.assertFalse(r["ok"])
        self.assertEqual(a.status["git"], pa.OFFEN)
        r = pg.schritt(a, self.ordner, {"repo": "neu"}, projekt="Demo", anwenden=True, sichtbarkeit=NIE_FRAGEN)
        self.assertTrue(r["ok"], r["fehler"])
        self.assertEqual(a.status["git"], pa.GEPRUEFT)
        self.assertTrue(os.path.isdir(os.path.join(self.ordner, ".git")))
        pfad = os.path.join(self.basis, "zustand.json")
        a.speichern(pfad)
        self.assertEqual(pa.ProjektAssistent.laden(pfad).eingaben["git"], {"repo": "neu"})


if __name__ == "__main__":
    unittest.main()
