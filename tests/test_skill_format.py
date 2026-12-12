"""A2868: Skill-Ordner lesen und prüfen (amw/skill_format.py).

Ein Skill-Ordner hat eine SKILL.md mit YAML-Kopf (name, description, optional license) und der Anleitung darunter, optional
Beispiele, Vorlagen und Skripte. Übernommen wird nur, was nach E4 unter Apache 2.0, MIT oder CC-BY steht – ohne Lizenz nichts.
Die Lizenz wird je Skill-Ordner gelesen (eine Lizenz im Elternordner gilt nicht). Skripte im Ordner meldet die Prüfung als
Sicherheitshinweis (KR23). Geprüft wird an den Fixture-Ordnern in tests/fixtures/skills."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import os
import shutil
import tempfile
import unittest

from amw import skill_format

FIXTURES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "skills")


def ordner(name):
    return os.path.join(FIXTURES, *name.split("/"))


class Lesen(unittest.TestCase):
    def test_kopf_und_anleitung(self):
        s = skill_format.lesen(ordner("mit_lizenz"))
        self.assertEqual(s.name, "protokoll-schreiben")
        self.assertTrue(s.beschreibung.startswith("Schreibt ein Besprechungsprotokoll"))
        self.assertTrue(s.anleitung.startswith("# Protokoll schreiben"))
        self.assertIn("templates/protokoll.md", s.anleitung)
        self.assertEqual(s.lizenz_angabe, "MIT")

    def test_beispiele_vorlagen_skripte(self):
        s = skill_format.lesen(ordner("mit_lizenz"))
        self.assertEqual(s.beispiele, ["examples/beispiel.md"])
        self.assertEqual(s.vorlagen, ["templates/protokoll.md"])
        self.assertEqual(s.skripte, [])
        a = skill_format.lesen(ordner("apache_datei"))
        self.assertEqual(a.beispiele, [])
        self.assertEqual(a.vorlagen, [])
        self.assertEqual(a.skripte, ["scripts/auslesen.py"])

    def test_gefaltete_beschreibung_und_anfuehrungszeichen(self):
        a = skill_format.lesen(ordner("apache_datei"))
        self.assertEqual(a.beschreibung, "Liest Text und Tabellen aus PDF-Dateien. Verwenden bei PDF-Anhängen.")
        c = skill_format.lesen(ordner("cc_by"))
        self.assertEqual(c.name, "farben-waehlen")
        self.assertEqual(c.beschreibung, "Wählt eine Farbpalette für Folien.")

    def test_formatfehler(self):
        for name, teil in (("ohne_kopf", "Kopf"), ("ohne_beschreibung", "description"), ("ohne_anleitung", "Anleitung"),
                           ("falscher_name", "name"), ("kein_skill", "SKILL.md")):
            with self.subTest(name=name):
                with self.assertRaises(skill_format.SkillFehler) as f:
                    skill_format.lesen(ordner(name))
                self.assertIn(teil, str(f.exception))

    def test_crlf_und_bom(self):
        with tempfile.TemporaryDirectory() as t:
            with open(os.path.join(t, "SKILL.md"), "wb") as f:
                f.write("﻿---\r\nname: crlf\r\ndescription: Mit CRLF.\r\nlicense: MIT\r\n---\r\nZeile eins\r\n".encode("utf-8"))
            s = skill_format.lesen(t)
            self.assertEqual((s.name, s.beschreibung, s.anleitung), ("crlf", "Mit CRLF.", "Zeile eins"))


class Lizenz(unittest.TestCase):
    def test_kurzangaben(self):
        for angabe, erwartet in (("MIT", "MIT"), ("MIT License", "MIT"), ("Apache 2.0", "Apache-2.0"),
                                 ("Apache-2.0", "Apache-2.0"), ("Apache License, Version 2.0", "Apache-2.0"),
                                 ("CC-BY-4.0", "CC-BY-4.0"), ("CC BY 4.0", "CC-BY-4.0"), ("CC-BY", "CC-BY"),
                                 ("Creative Commons Attribution 4.0 International", "CC-BY-4.0")):
            with self.subTest(angabe=angabe):
                self.assertEqual(skill_format.lizenz_erkennen(angabe), erwartet)

    def test_nicht_zugelassen(self):
        for angabe in ("GPL-3.0", "CC-BY-SA-4.0", "CC BY-NC 4.0", "CC-BY-ND-4.0", "CC0-1.0", "Apache 1.1", "proprietär",
                       "SUBMITTED", "", None):
            with self.subTest(angabe=angabe):
                self.assertIsNone(skill_format.lizenz_erkennen(angabe))

    def test_lizenztexte(self):
        with open(os.path.join(ordner("apache_datei"), "LICENSE.txt"), encoding="utf-8") as f:
            self.assertEqual(skill_format.lizenz_erkennen(f.read()), "Apache-2.0")
        with open(os.path.join(ordner("nur_datei"), "LICENSE.md"), encoding="utf-8") as f:
            self.assertEqual(skill_format.lizenz_erkennen(f.read()), "MIT")
        with open(os.path.join(ordner("widerspruch"), "LICENSE"), encoding="utf-8") as f:
            self.assertIsNone(skill_format.lizenz_erkennen(f.read()))


class Pruefen(unittest.TestCase):
    def test_zugelassen(self):
        for name, lizenz in (("mit_lizenz", "MIT"), ("apache_datei", "Apache-2.0"), ("cc_by", "CC-BY-4.0"),
                             ("nur_datei", "MIT"), ("skripte_lose", "Apache-2.0")):
            with self.subTest(name=name):
                p = skill_format.pruefen(ordner(name))
                self.assertEqual(p.lizenz, lizenz)
                self.assertTrue(p.zugelassen)
                self.assertTrue(p.uebernehmen)
                self.assertEqual(p.fehler, [])
                self.assertIsNotNone(p.skill)

    def test_ohne_lizenz_nichts(self):
        p = skill_format.pruefen(ordner("ohne_lizenz"))
        self.assertIsNone(p.lizenz)
        self.assertFalse(p.zugelassen)
        self.assertFalse(p.uebernehmen)
        self.assertTrue(any("keine Lizenz" in h for h in p.hinweise))

    def test_nicht_zugelassene_lizenz(self):
        for name in ("gpl", "cc_by_sa"):
            with self.subTest(name=name):
                p = skill_format.pruefen(ordner(name))
                self.assertFalse(p.zugelassen)
                self.assertFalse(p.uebernehmen)
                self.assertTrue(any("nicht zugelassen" in h for h in p.hinweise))

    def test_widerspruch_kopf_und_datei(self):
        p = skill_format.pruefen(ordner("widerspruch"))
        self.assertFalse(p.zugelassen)
        self.assertFalse(p.uebernehmen)

    def test_lizenz_je_skill_ordner(self):
        p = skill_format.pruefen(ordner("sammlung/kind"))     # LICENSE liegt nur im Elternordner
        self.assertIsNone(p.lizenz)
        self.assertFalse(p.uebernehmen)

    def test_formatfehler_nie_uebernehmen(self):
        for name in ("ohne_kopf", "ohne_beschreibung", "ohne_anleitung", "falscher_name", "kein_skill"):
            with self.subTest(name=name):
                p = skill_format.pruefen(ordner(name))
                self.assertTrue(p.fehler)
                self.assertFalse(p.uebernehmen)
        self.assertEqual(skill_format.pruefen(ordner("ohne_kopf")).lizenz, "MIT")   # Lizenzdatei gilt trotzdem

    def test_skripte_mit_sicherheitshinweis(self):
        p = skill_format.pruefen(ordner("apache_datei"))
        self.assertTrue(p.hat_skripte)
        self.assertEqual(p.skripte, ["scripts/auslesen.py"])
        self.assertTrue(any("KR23" in h and "scripts/auslesen.py" in h for h in p.hinweise))
        lose = skill_format.pruefen(ordner("skripte_lose"))
        self.assertEqual(lose.skripte, ["aufraeumen.sh", "werkzeuge/start"])   # Endung oder #!-Zeile; notiz.txt nicht
        self.assertTrue(lose.hat_skripte)
        ohne = skill_format.pruefen(ordner("mit_lizenz"))
        self.assertFalse(ohne.hat_skripte)
        self.assertFalse(any("KR23" in h for h in ohne.hinweise))

    def test_skripte_auch_ohne_skill_md(self):
        with tempfile.TemporaryDirectory() as t:
            shutil.copy(os.path.join(ordner("skripte_lose"), "aufraeumen.sh"), t)
            p = skill_format.pruefen(t)
            self.assertTrue(p.fehler)
            self.assertEqual(p.skripte, ["aufraeumen.sh"])

    def test_alle_skill_ordner(self):
        alle = skill_format.pruefen_alle(FIXTURES)
        self.assertIn("sammlung/kind", alle)
        self.assertNotIn("sammlung", alle)
        self.assertNotIn("kein_skill", alle)
        self.assertTrue(alle["mit_lizenz"].uebernehmen)
        self.assertFalse(alle["sammlung/kind"].uebernehmen)
        self.assertFalse(alle["ohne_lizenz"].uebernehmen)


if __name__ == "__main__":
    unittest.main()
