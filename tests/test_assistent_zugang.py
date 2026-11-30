"""A2206: Schritt 8 des Projekt-Assistenten – Projekt-Schlüssel nur lokal, Connector-Eintrag für die Desktop-App."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import json
import os
import tempfile
import unittest
from unittest import mock

from amw import mcp_schluessel
from amw import projekt_assistent_zugang as zugang
from amw.projekt_assistent import ProjektAssistent, GEPRUEFT

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class Basis(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = self._tmp.name
        self.lokal = os.path.join(self.tmp, "local")
        self.app = os.path.join(self.tmp, "roaming")
        os.makedirs(os.path.join(self.app, "Claude"))
        self.konfig = os.path.join(self.app, "Claude", "claude_desktop_config.json")
        p = mock.patch.dict(os.environ, {"LOCALAPPDATA": self.lokal, "APPDATA": self.app})
        p.start()
        self.addCleanup(p.stop)
        self.addCleanup(self._tmp.cleanup)


class SchluesselNurLokal(Basis):
    def test_schluessel_in_keiner_repo_datei(self):
        a = ProjektAssistent()
        r = zugang.schritt_ausfuehren(a, "Testprojekt A2206", "Lead", konfig_pfad=self.konfig, wurzel=REPO)
        s = r["schluessel"]
        self.assertTrue(s.startswith("amw-") and len(s) > 20)
        self.assertEqual(zugang.schluessel_in_dateien(s, REPO), [])

    def test_ablage_nur_hash_ausserhalb_des_repos(self):
        s = zugang.schluessel_erzeugen("P1", wurzel=REPO)
        p = mcp_schluessel.pfad("P1")
        self.assertTrue(os.path.isfile(p))
        self.assertFalse(zugang._im_ordner(p, REPO))
        with open(p, encoding="utf-8") as f:
            self.assertNotIn(s, f.read())
        self.assertTrue(mcp_schluessel.pruefen("P1", s))
        self.assertFalse(mcp_schluessel.pruefen("P1", s + "x"))

    def test_ablage_im_repo_wird_abgewiesen(self):
        with mock.patch.dict(os.environ, {"LOCALAPPDATA": os.path.join(self.tmp, "repo", "x")}):
            with self.assertRaises(ValueError):
                zugang.schluessel_erzeugen("P1", wurzel=os.path.join(self.tmp, "repo"))

    def test_suche_findet_schluessel_in_datei(self):
        wurzel = os.path.join(self.tmp, "repo")
        os.makedirs(os.path.join(wurzel, "sub"))
        with open(os.path.join(wurzel, "sub", "a.txt"), "w", encoding="utf-8") as f:
            f.write("x amw-geheim123 y")
        self.assertEqual(len(zugang.schluessel_in_dateien("amw-geheim123", wurzel)), 1)
        self.assertEqual(zugang.schluessel_in_dateien("amw-anderer", wurzel), [])

    def test_schluessel_nicht_im_zustand(self):
        a = ProjektAssistent()
        r = zugang.schritt_ausfuehren(a, "P2", "Lead", konfig_pfad=self.konfig, wurzel=REPO)
        zustand = os.path.join(self.tmp, "zustand.json")
        a.speichern(zustand)
        with open(zustand, encoding="utf-8") as f:
            text = f.read()
        self.assertNotIn(r["schluessel"], text)
        self.assertEqual(a.status["zugang"], GEPRUEFT)
        self.assertTrue(a.eingaben["zugang"]["schluessel_da"])
        self.assertTrue(a.eingaben["zugang"]["eingetragen"])


class ConnectorEintrag(Basis):
    def test_eintrag_ohne_schluessel_und_andere_bleiben(self):
        with open(self.konfig, "w", encoding="utf-8") as f:
            json.dump({"mcpServers": {"anderer": {"command": "x"}}, "sonst": 1}, f)
        s = zugang.schluessel_erzeugen("Mein Projekt", wurzel=REPO)
        r = zugang.eintragen("Mein Projekt", "Lead", konfig_pfad=self.konfig, wurzel="C:\\repo")
        self.assertTrue(r["eingetragen"])
        with open(self.konfig, encoding="utf-8") as f:
            text = f.read()
        self.assertNotIn(s, text)
        d = json.loads(text)
        self.assertEqual(d["sonst"], 1)
        self.assertIn("anderer", d["mcpServers"])
        e = d["mcpServers"]["amw-mein-projekt"]
        self.assertEqual(e["command"], "python")
        self.assertEqual(e["args"], ["C:/repo/amw-mcp.py", "--projekt", "Mein Projekt", "--von", "Lead"])

    def test_neue_datei_wird_angelegt(self):
        r = zugang.eintragen("P", "Lead", konfig_pfad=self.konfig)
        self.assertTrue(r["eingetragen"])
        with open(self.konfig, encoding="utf-8") as f:
            self.assertIn("amw-p", json.load(f)["mcpServers"])

    def test_standardpfad_unter_appdata(self):
        if os.name == "nt":
            self.assertEqual(zugang.desktop_konfig_pfad(), self.konfig)
        self.assertTrue(zugang.desktop_konfig_pfad().endswith("claude_desktop_config.json"))

    def test_ohne_zugriff_anleitung(self):
        fehlt = os.path.join(self.tmp, "gibtsnicht", "claude_desktop_config.json")
        r = zugang.eintragen("P", "Lead", konfig_pfad=fehlt, wurzel="/r")
        self.assertFalse(r["eingetragen"])
        self.assertFalse(os.path.exists(fehlt))
        self.assertIn(fehlt, r["anleitung"])
        self.assertIn('"amw-p"', r["anleitung"])
        self.assertIn("/r/amw-mcp.py", r["anleitung"])

    def test_kaputte_datei_bleibt_und_anleitung(self):
        with open(self.konfig, "w", encoding="utf-8") as f:
            f.write("{kaputt")
        r = zugang.eintragen("P", "Lead", konfig_pfad=self.konfig)
        self.assertFalse(r["eingetragen"])
        self.assertIn("mcpServers", r["anleitung"])
        with open(self.konfig, encoding="utf-8") as f:
            self.assertEqual(f.read(), "{kaputt")

    def test_schreibgeschuetzt_anleitung(self):
        with open(self.konfig, "w", encoding="utf-8") as f:
            f.write("{}")
        with mock.patch("amw.projekt_assistent_zugang.os.replace", side_effect=PermissionError("Zugriff verweigert")):
            r = zugang.eintragen("P", "Lead", konfig_pfad=self.konfig)
        self.assertFalse(r["eingetragen"])
        self.assertIn("Zugriff verweigert", r["anleitung"])
        self.assertEqual([n for n in os.listdir(os.path.dirname(self.konfig)) if n.endswith(".tmp")], [])

    def test_schritt_ohne_zugriff_bleibt_mit_anleitung(self):
        a = ProjektAssistent()
        fehlt = os.path.join(self.tmp, "nix", "c.json")
        r = zugang.schritt_ausfuehren(a, "P", "Lead", konfig_pfad=fehlt, wurzel=REPO)
        self.assertFalse(r["eintrag"]["eingetragen"])
        self.assertIn("anleitung", r["eintrag"])
        self.assertNotIn(r["schluessel"], r["eintrag"]["anleitung"])
        self.assertFalse(a.eingaben["zugang"]["eingetragen"])



class ErneuterLauf(Basis):
    """CCamwTL #37251: ein zweiter Lauf von Schritt 8 ersetzt den Schlüssel nicht still – der eingetragene Connector bricht sonst."""

    def test_zweiter_lauf_behaelt_den_schluessel(self):
        a = ProjektAssistent()
        alt = zugang.schritt_ausfuehren(a, "P3", "Lead", konfig_pfad=self.konfig, wurzel=REPO)["schluessel"]
        r = zugang.schritt_ausfuehren(a, "P3", "Lead", konfig_pfad=self.konfig, wurzel=REPO)
        self.assertIsNone(r["schluessel"])
        self.assertEqual(r["hinweis"], zugang.BLEIBT)
        self.assertTrue(mcp_schluessel.pruefen("P3", alt))
        self.assertTrue(r["eintrag"]["eingetragen"])
        self.assertEqual(a.status["zugang"], GEPRUEFT)

    def test_neu_ersetzt_mit_hinweis(self):
        a = ProjektAssistent()
        alt = zugang.schritt_ausfuehren(a, "P4", "Lead", konfig_pfad=self.konfig, wurzel=REPO)
        self.assertIsNone(alt["hinweis"])                                      # erster Schlüssel: nichts zu ersetzen
        r = zugang.schritt_ausfuehren(a, "P4", "Lead", konfig_pfad=self.konfig, wurzel=REPO, neu=True)
        self.assertNotEqual(r["schluessel"], alt["schluessel"])
        self.assertEqual(r["hinweis"], zugang.ERSETZT)
        self.assertFalse(mcp_schluessel.pruefen("P4", alt["schluessel"]))
        self.assertTrue(mcp_schluessel.pruefen("P4", r["schluessel"]))

    def test_erzeugen_ohne_neu_abgewiesen(self):
        s = zugang.schluessel_erzeugen("P5", wurzel=REPO)
        with self.assertRaises(ValueError) as f:
            zugang.schluessel_erzeugen("P5", wurzel=REPO)
        self.assertIn("--neu", str(f.exception))
        self.assertTrue(mcp_schluessel.pruefen("P5", s))
        self.assertTrue(mcp_schluessel.pruefen("P5", zugang.schluessel_erzeugen("P5", wurzel=REPO, neu=True)))


if __name__ == "__main__":
    unittest.main()
