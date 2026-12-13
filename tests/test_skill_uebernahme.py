"""A2870: Übernahme eines Skills aus dem Katalog – Prüfung, Freigabe, fester Stand (amw/skill_uebernahme.py).

Reine Logik (die Seite kommt in P13). Ein Katalog-Skill (P4) kommt nur in die Sammlung (P1), wenn die Lizenz- und Skript-Prüfung
(P3) bestanden ist und der Mensch ausdrücklich freigibt – die Freigabe gilt genau für den gezeigten Vorschlag (Fingerabdruck),
bei Skripten nur mit „Skripte gelesen“. Gespeichert werden Lizenztext, Urheber und Commit als fester Stand. Ein Update gibt es nur
auf Wunsch und zeigt vorher den Unterschied. Die AMW schlägt nur vor: nichts wird von selbst übernommen, nichts ausgeführt,
nichts kopiert; aus einer Agenten-Sitzung wird nicht übernommen. Alles gegen einen lokalen Katalog-Ordner – ohne Netz, ohne git."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import os
import shutil
import tempfile
import unittest
from unittest import mock

from amw import db, skill_quellen, skill_sammlung as ss, skill_uebernahme as su

QUELLE = "https://github.com/anthropics/skills"
STAND_1 = "1" * 40
STAND_2 = "2" * 40
APACHE = "                                 Apache License\n                           Version 2.0, January 2004\n"
MIT_TEXT = ("MIT License\n\nCopyright (c) 2025 Beispiel GmbH\n\n"
            "Permission is hereby granted, free of charge, to any person obtaining a copy\n")
SITZUNG = ("AMW_AGENT", "CLAUDECODE", "CLAUDE_CODE_MESSAGING_SOCKET")


def _schreiben(wurzel, rel, text):
    pfad = os.path.join(wurzel, *rel.split("/"))
    os.makedirs(os.path.dirname(pfad), exist_ok=True)
    with open(pfad, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


def _skill(wurzel, rel, name, beschreibung, lizenz=None, lizenzdatei=None, extra=None, anleitung="So geht es."):
    kopf = f"---\nname: {name}\ndescription: {beschreibung}\n" + (f"license: {lizenz}\n" if lizenz else "") + "---\n"
    _schreiben(wurzel, rel + "/SKILL.md", kopf + f"# {name}\n\n{anleitung}\n")
    if lizenzdatei:
        _schreiben(wurzel, rel + "/LICENSE.txt", lizenzdatei)
    for datei, text in (extra or {}).items():
        _schreiben(wurzel, rel + "/" + datei, text)


def als(agent=None):
    env = {k: v for k, v in os.environ.items() if k not in SITZUNG}
    if agent:
        env.update(AMW_AGENT=agent, CLAUDECODE="1")
    return mock.patch.dict(os.environ, env, clear=True)


class Grund(unittest.TestCase):
    def setUp(self):
        p = als(None)                                            # Vorgabe: der Mensch im eigenen Terminal
        p.start()
        self.addCleanup(p.stop)
        self.tmp = tempfile.mkdtemp(prefix="amw-skill-uebernahme-")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.daten = os.path.join(self.tmp, "daten")
        self.pfad = os.path.join(self.daten, "amw.db")
        self.con = db.anlegen(self.pfad)
        self.addCleanup(self.con.close)
        p = mock.patch.object(db, "db_pfad", lambda: self.pfad)
        p.start()
        self.addCleanup(p.stop)
        self.ordner = os.path.join(self.tmp, "bezug")
        _skill(self.ordner, "skills/protokoll", "protokoll-schreiben",
               "Schreibt ein Protokoll. Wenn eine Sitzung endet, fasst er zusammen.", "Complete terms in LICENSE.txt", APACHE)
        _skill(self.ordner, "skills/farben", "farben-waehlen", "Wählt Farben.", None, MIT_TEXT,
               extra={"scripts/palette.py": "print(1)\n"})
        _skill(self.ordner, "skills/ohne-lizenz", "ohne-lizenz", "Hat keine Lizenz.")

    def katalog(self, stand=STAND_1, quelle=QUELLE):
        return skill_quellen.katalog_lesen(self.ordner, {"quelle": quelle, "stand": stand})

    def freigeben(self, katalog, name, **art):
        v = su.vorschlagen(self.con, katalog, name)
        self.assertTrue(v.uebernehmbar, v.gruende)
        return v, su.uebernehmen(self.con, katalog, su.freigabe(v, **art))


class Vorschlag(Grund):
    def test_vorschlag_zeigt_lizenz_urheber_und_festen_stand(self):
        v = su.vorschlagen(self.con, self.katalog(), "protokoll-schreiben")
        self.assertEqual(v.art, "neu")
        self.assertTrue(v.uebernehmbar)
        self.assertEqual(v.gruende, [])
        self.assertEqual(v.lizenz, "Apache-2.0")
        self.assertIn("Apache License", v.lizenztext)
        self.assertEqual(v.urheber, "anthropics")              # ohne Angabe im Ordner: der Eigentümer der Quelle
        self.assertEqual(v.stand, STAND_1)
        self.assertEqual(v.quelle, QUELLE)
        self.assertEqual(v.pfad, "skills/protokoll")
        self.assertEqual(v.wofuer, "Schreibt ein Protokoll.")  # ein Satz aus der Beschreibung
        self.assertTrue(v.inhalt.startswith("---\nname: protokoll-schreiben"))
        self.assertEqual(v.skripte, [])
        self.assertTrue(v.fingerabdruck)

    def test_urheber_aus_der_lizenzdatei(self):
        v = su.vorschlagen(self.con, self.katalog(), "farben-waehlen")
        self.assertEqual(v.urheber, "Beispiel GmbH")
        self.assertEqual(v.lizenz, "MIT")
        self.assertIn("Copyright (c) 2025 Beispiel GmbH", v.lizenztext)

    def test_urheber_nicht_aus_dem_listenpunkt_der_apache_lizenz(self):
        """A2878 (Fund am echten Bestand: pdf, docx, pptx, xlsx, skill-creator): der volle Apache-Text hat keine eigene Copyright-Zeile,
        aber den Listenpunkt „(c) You must retain …“ – das ist kein Urheber; richtig ist der Eigentümer der Quelle."""
        _schreiben(self.ordner, "skills/protokoll/LICENSE.txt",
                   APACHE + "\n   TERMS AND CONDITIONS FOR USE, REPRODUCTION, AND DISTRIBUTION\n\n"
                   "      (b) You must cause any modified files to carry prominent notices\n\n"
                   "      (c) You must retain, in the Source form of any Derivative Works\n"
                   "          that You distribute, all copyright, patent, trademark, and\n\n"
                   "   Copyright [yyyy] [name of copyright owner]\n")
        self.assertEqual(su.vorschlagen(self.con, self.katalog(), "protokoll-schreiben").urheber, "anthropics")

    def test_urheber_mit_zeichen_und_jahr(self):
        for zeile in ("(c) 2024 Muster AG", "© 2023-2025 Muster AG. All rights reserved."):
            with self.subTest(zeile=zeile):
                _schreiben(self.ordner, "skills/farben/LICENSE.txt", "MIT License\n\n" + zeile + "\n\nPermission is hereby granted.\n")
                self.assertEqual(su.vorschlagen(self.con, self.katalog(), "farben-waehlen").urheber, "Muster AG")

    def test_urheber_aus_dem_kopf(self):
        _schreiben(self.ordner, "skills/protokoll/SKILL.md",
                   "---\nname: protokoll-schreiben\ndescription: Schreibt ein Protokoll.\nlicense: Apache 2.0\n"
                   "metadata:\n  author: Muster AG\n---\n# P\n\nText.\n")
        self.assertEqual(su.vorschlagen(self.con, self.katalog(), "protokoll-schreiben").urheber, "Muster AG")

    def test_vorschlagen_schreibt_und_fuehrt_nichts_aus(self):
        k = self.katalog()
        vorher = sorted(os.listdir(self.tmp))
        with mock.patch("subprocess.run") as lauf, mock.patch("subprocess.Popen") as auf:
            for name in ("protokoll-schreiben", "farben-waehlen"):
                su.vorschlagen(self.con, k, name)
        lauf.assert_not_called()
        auf.assert_not_called()
        self.assertEqual(ss.liste(self.con), [])                 # die AMW schlägt nur vor
        self.assertEqual(sorted(os.listdir(self.tmp)), vorher)

    def test_nicht_im_katalog(self):
        with self.assertRaises(LookupError):
            su.vorschlagen(self.con, self.katalog(), "ohne-lizenz")     # abgelehnt (E4) – steht nicht im Katalog
        with self.assertRaises(LookupError):
            su.vorschlagen(self.con, self.katalog(), "gibt-es-nicht")

    def test_pruefung_wird_beim_vorschlag_wiederholt(self):
        k = self.katalog()
        os.remove(os.path.join(self.ordner, "skills", "protokoll", "LICENSE.txt"))   # nach dem Katalog verändert
        v = su.vorschlagen(self.con, k, "protokoll-schreiben")
        self.assertFalse(v.uebernehmbar)
        self.assertTrue(any("Lizenz" in g for g in v.gruende), v.gruende)

    def test_ohne_festen_stand_keine_uebernahme(self):
        for stand in (None, "", "main", "abc123"):
            with self.subTest(stand=stand):
                v = su.vorschlagen(self.con, self.katalog(stand=stand), "protokoll-schreiben")
                self.assertFalse(v.uebernehmbar)
                self.assertTrue(any("Stand" in g for g in v.gruende), v.gruende)

    def test_ohne_urheber_keine_uebernahme(self):
        lokal = os.path.join(self.tmp, "spiegel")
        os.makedirs(lokal)
        v = su.vorschlagen(self.con, self.katalog(quelle=lokal), "protokoll-schreiben")
        self.assertFalse(v.uebernehmbar)
        self.assertTrue(any("Urheber" in g for g in v.gruende), v.gruende)

    def test_skripte_werden_gemeldet(self):
        v = su.vorschlagen(self.con, self.katalog(), "farben-waehlen")
        self.assertTrue(v.uebernehmbar)
        self.assertEqual(v.skripte, ["scripts/palette.py"])
        self.assertTrue(any("Skripte" in h for h in v.hinweise))

    def test_name_schon_in_der_sammlung(self):
        self.freigeben(self.katalog(), "protokoll-schreiben")
        v = su.vorschlagen(self.con, self.katalog(), "protokoll-schreiben")
        self.assertFalse(v.uebernehmbar)
        self.assertTrue(any("Update" in g for g in v.gruende), v.gruende)


class Freigabe(Grund):
    def test_uebernahme_mit_freigabe_speichert_festen_stand(self):
        v, sid = self.freigeben(self.katalog(), "protokoll-schreiben",
                                kategorien={"taetigkeit": ["doku"], "rolle": [], "projektart": []})
        s = ss.lesen(self.con, "protokoll-schreiben")
        assert s is not None
        self.assertEqual(s["id"], sid)
        self.assertEqual(s["art"], "fach")
        self.assertEqual(s["stand"], STAND_1)
        self.assertEqual(s["quelle"], QUELLE)
        self.assertEqual(s["lizenz"], "Apache-2.0")
        self.assertEqual(s["lizenztext"], v.lizenztext)
        self.assertEqual(s["urheber"], "anthropics")
        self.assertEqual(s["inhalt"], v.inhalt)
        self.assertEqual(s["wofuer"], "Schreibt ein Protokoll.")
        self.assertEqual(s["kategorien"]["taetigkeit"], ["doku"])

    def test_ohne_freigabe_nichts(self):
        k = self.katalog()
        v = su.vorschlagen(self.con, k, "protokoll-schreiben")
        for falsch in (None, "ja", su.Freigabe(name="protokoll-schreiben", fingerabdruck="x" * 64),
                       su.Freigabe(name="farben-waehlen", fingerabdruck=v.fingerabdruck)):
            with self.subTest(freigabe=falsch), self.assertRaises(su.FreigabeFehlt):
                su.uebernehmen(self.con, k, falsch)
        self.assertEqual(ss.liste(self.con), [])

    def test_agent_und_lead_uebernehmen_nicht(self):
        k = self.katalog()
        v = su.vorschlagen(self.con, k, "protokoll-schreiben")
        for rolle in ("CC1", "CCamwTL"):
            with self.subTest(rolle=rolle), als(rolle):
                with self.assertRaises(su.NurMensch) as e:
                    su.uebernehmen(self.con, k, su.freigabe(v))
                self.assertIn("nur der Mensch", str(e.exception))
        self.assertEqual(ss.liste(self.con), [])

    def test_skripte_nur_nach_lesen(self):
        k = self.katalog()
        v = su.vorschlagen(self.con, k, "farben-waehlen")
        with self.assertRaises(su.FreigabeFehlt) as e:
            su.uebernehmen(self.con, k, su.freigabe(v))
        self.assertIn("Skripte", str(e.exception))
        self.assertEqual(ss.liste(self.con), [])
        su.uebernehmen(self.con, k, su.freigabe(v, skripte_gelesen=True))
        self.assertIsNotNone(ss.lesen(self.con, "farben-waehlen"))

    def test_nicht_bestandene_pruefung_trotz_freigabe(self):
        k = self.katalog(stand=None)
        v = su.vorschlagen(self.con, k, "protokoll-schreiben")
        with self.assertRaises(ValueError):
            su.uebernehmen(self.con, k, su.freigabe(v))
        self.assertEqual(ss.liste(self.con), [])

    def test_geaenderter_ordner_nach_dem_vorschlag(self):
        k = self.katalog()
        v = su.vorschlagen(self.con, k, "protokoll-schreiben")
        _schreiben(self.ordner, "skills/protokoll/SKILL.md",
                   "---\nname: protokoll-schreiben\ndescription: Schreibt ein Protokoll.\n---\n# P\n\nAnders.\n")
        with self.assertRaises(su.StandGeaendert):
            su.uebernehmen(self.con, k, su.freigabe(v))
        self.assertEqual(ss.liste(self.con), [])

    def test_geaendertes_skript_nach_dem_vorschlag(self):
        k = self.katalog()
        v = su.vorschlagen(self.con, k, "farben-waehlen")
        _schreiben(self.ordner, "skills/farben/scripts/palette.py", "import os\n")
        with self.assertRaises(su.StandGeaendert):
            su.uebernehmen(self.con, k, su.freigabe(v, skripte_gelesen=True))

    def test_uebernahme_fuehrt_nichts_aus_und_kopiert_nichts(self):
        k = self.katalog()
        v = su.vorschlagen(self.con, k, "farben-waehlen")
        vorher = sorted(os.listdir(self.tmp))
        with mock.patch("subprocess.run") as lauf, mock.patch("subprocess.Popen") as auf:
            su.uebernehmen(self.con, k, su.freigabe(v, skripte_gelesen=True))
        lauf.assert_not_called()
        auf.assert_not_called()
        self.assertEqual(sorted(os.listdir(self.tmp)), vorher)

    def test_modul_installiert_nie_selbst(self):
        with open(su.__file__, encoding="utf-8") as f:
            text = f.read()
        for verboten in ("subprocess", "shutil", "os.system", "holen(", "katalog_holen", "\"w\"", "'w'"):
            with self.subTest(verboten=verboten):
                self.assertNotIn(verboten, text)


class Update(Grund):
    def neuer_stand(self):
        _skill(self.ordner, "skills/protokoll", "protokoll-schreiben", "Schreibt ein Protokoll.",
               "Complete terms in LICENSE.txt", APACHE, anleitung="So geht es jetzt besser.")
        return self.katalog(stand=STAND_2)

    def test_kein_update_von_selbst(self):
        self.freigeben(self.katalog(), "protokoll-schreiben")
        k = self.neuer_stand()
        su.vorschlagen(self.con, k, "protokoll-schreiben")
        su.update_vorschlagen(self.con, k, "protokoll-schreiben")
        s = ss.lesen(self.con, "protokoll-schreiben")
        assert s is not None
        self.assertEqual((s["fassung"], s["stand"]), (1, STAND_1))

    def test_update_zeigt_vorher_den_unterschied(self):
        self.freigeben(self.katalog(), "protokoll-schreiben")
        v = su.update_vorschlagen(self.con, self.neuer_stand(), "protokoll-schreiben")
        self.assertEqual(v.art, "update")
        self.assertTrue(v.uebernehmbar, v.gruende)
        self.assertEqual(v.basis_fassung, 1)
        self.assertIn("-So geht es.", v.unterschied)
        self.assertIn("+So geht es jetzt besser.", v.unterschied)
        self.assertIn(STAND_1, v.unterschied)
        self.assertIn(STAND_2, v.unterschied)

    def test_update_mit_freigabe_gibt_neue_fassung(self):
        self.freigeben(self.katalog(), "protokoll-schreiben", ebene="projektart",
                       kategorien={"taetigkeit": [], "rolle": [], "projektart": ["web"]})
        k = self.neuer_stand()
        v = su.update_vorschlagen(self.con, k, "protokoll-schreiben")
        nr = su.uebernehmen(self.con, k, su.freigabe(v))
        self.assertEqual(nr, 2)
        neu, alt = ss.lesen(self.con, "protokoll-schreiben"), ss.lesen(self.con, "protokoll-schreiben", 1)
        assert neu is not None and alt is not None
        self.assertEqual(neu["stand"], STAND_2)
        self.assertIn("jetzt besser", neu["inhalt"])
        self.assertEqual(neu["ebene"], "projektart")             # Einordnung bleibt
        self.assertEqual(neu["kategorien"]["projektart"], ["web"])
        self.assertEqual(alt["stand"], STAND_1)                  # alte Fassung bleibt unverändert
        self.assertNotIn("jetzt besser", alt["inhalt"])

    def test_update_ohne_unterschied(self):
        self.freigeben(self.katalog(), "protokoll-schreiben")
        v = su.update_vorschlagen(self.con, self.katalog(), "protokoll-schreiben")
        self.assertFalse(v.uebernehmbar)
        self.assertTrue(any("kein Unterschied" in g for g in v.gruende), v.gruende)

    def test_update_ohne_skill_in_der_sammlung(self):
        v = su.update_vorschlagen(self.con, self.katalog(), "protokoll-schreiben")
        self.assertFalse(v.uebernehmbar)
        self.assertTrue(any("nicht in der Sammlung" in g for g in v.gruende), v.gruende)

    def test_update_nach_aenderung_in_der_sammlung(self):
        self.freigeben(self.katalog(), "protokoll-schreiben")
        k = self.neuer_stand()
        v = su.update_vorschlagen(self.con, k, "protokoll-schreiben")
        ss.aendern(self.con, "protokoll-schreiben", wofuer="Schreibt ein kurzes Protokoll.")
        with self.assertRaises(su.StandGeaendert):
            su.uebernehmen(self.con, k, su.freigabe(v))
        s = ss.lesen(self.con, "protokoll-schreiben")
        assert s is not None
        self.assertEqual(s["stand"], STAND_1)

    def test_update_eines_eigenen_regel_skills_nicht(self):
        ss.anlegen(self.con, "protokoll-schreiben", "Eigene Regel.", "regel", "# Regel")
        v = su.update_vorschlagen(self.con, self.katalog(), "protokoll-schreiben")
        self.assertFalse(v.uebernehmbar)


if __name__ == "__main__":
    unittest.main()
