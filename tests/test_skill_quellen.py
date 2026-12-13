"""A2869: Quellen-Liste für Skills und Katalog-Bezug per Git (amw/skill_quellen.py).

Die Quellen-Liste ist eine gespeicherte Einstellung dieses PCs (Vorgabe: github.com/anthropics/skills, E3). Den Bezug macht
die AMW selbst, nur auf ausdrücklichen Befehl des Menschen: git clone der Quelle in einen eigenen, leeren Ordner – vorher wird
geprüft, dass die Quelle in der Quellen-Liste steht. Gelesen wird .claude-plugin/marketplace.json oder, wenn sie fehlt, jede
SKILL.md. In den Katalog kommt nur, was skill_format.pruefen nach E4 zulässt (Name, Beschreibung, Lizenz, Herkunft).
Alles läuft gegen ein lokales Fixture-Repo, das der Test selbst anlegt – ohne Netz.
Lead 12.12. (Prüfung C E4): holen und die Quellen-Liste ändern nur der Mensch im eigenen Terminal – aus einer Agenten-Sitzung
(AMW_AGENT, CLAUDECODE) abgewiesen mit Klartext, auch für den Lead (Test je Rolle); geändert wird die Liste per Befehl
(python -m amw.skill_quellen dazu/weg), nicht von Hand."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from unittest import mock

from amw import skill_quellen

APACHE = "                                 Apache License\n                           Version 2.0, January 2004\n"
MIT_TEXT = "MIT License\n\nPermission is hereby granted, free of charge, to any person obtaining a copy\n"


def _schreiben(wurzel, rel, text):
    pfad = os.path.join(wurzel, *rel.split("/"))
    os.makedirs(os.path.dirname(pfad), exist_ok=True)
    with open(pfad, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


def _skill(wurzel, rel, name, beschreibung, lizenz=None, lizenzdatei=None, extra=None):
    kopf = f"---\nname: {name}\ndescription: {beschreibung}\n" + (f"license: {lizenz}\n" if lizenz else "") + "---\n"
    _schreiben(wurzel, rel + "/SKILL.md", kopf + f"# {name}\n\nSo geht es.\n")
    if lizenzdatei:
        _schreiben(wurzel, rel + "/LICENSE.txt", lizenzdatei)
    for datei, text in (extra or {}).items():
        _schreiben(wurzel, rel + "/" + datei, text)


def _git(ordner, *args):
    subprocess.run(["git", "-c", "user.name=Test", "-c", "user.email=test@amw.invalid", "-c", "commit.gpgsign=false",
                    "-c", "core.autocrlf=false", *args], cwd=ordner, check=True, capture_output=True, stdin=subprocess.DEVNULL)


def _repo(wurzel, mit_marketplace=True):
    """Lokales Fixture-Repo nach dem Muster von anthropics/skills."""
    os.makedirs(wurzel)
    _skill(wurzel, "skills/protokoll", "protokoll-schreiben", "Schreibt ein Protokoll.", "Complete terms in LICENSE.txt", APACHE)
    _skill(wurzel, "skills/farben", "farben-waehlen", "Wählt Farben.", "MIT", extra={"scripts/palette.py": "print(1)\n"})
    _skill(wurzel, "skills/geschlossen", "geschlossen", "Proprietär.", "Proprietary. LICENSE.txt has complete terms",
           "© Anthropic. All rights reserved.\n")
    _skill(wurzel, "skills/ohne-lizenz", "ohne-lizenz", "Hat keine Lizenz.")
    _skill(wurzel, "nebenbei/extra", "extra-skill", "Steht nicht im Marketplace.", "MIT")
    if mit_marketplace:
        _schreiben(wurzel, ".claude-plugin/marketplace.json", json.dumps({
            "name": "fixture-skills", "owner": {"name": "Test"},
            "plugins": [
                {"name": "beispiel-skills", "description": "Beispiele", "source": "./", "strict": False,
                 "skills": ["./skills/protokoll", "./skills/farben", "./skills/ohne-lizenz"]},
                {"name": "dokument-skills", "source": "./", "skills": ["./skills/geschlossen", "../ausserhalb"]},
            ]}, indent=2))
    _git(wurzel, "init", "-q")
    _git(wurzel, "add", "-A")
    _git(wurzel, "commit", "-q", "-m", "Fixture")
    return wurzel


SITZUNG = ("AMW_AGENT", "CLAUDECODE", "CLAUDE_CODE_MESSAGING_SOCKET")


def als(agent=None):
    """Umgebung wie im Terminal des Menschen (agent=None) oder in der Sitzung eines Agenten."""
    env = {k: v for k, v in os.environ.items() if k not in SITZUNG}
    if agent:
        env.update(AMW_AGENT=agent, CLAUDECODE="1")
    return mock.patch.dict(os.environ, env, clear=True)


class Basis(unittest.TestCase):
    def setUp(self):
        p = als(None)                                            # Vorgabe: der Mensch im eigenen Terminal
        p.start()
        self.addCleanup(p.stop)
        self.tmp = tempfile.mkdtemp(prefix="amw-skill-quellen-")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.einstellung = os.path.join(self.tmp, "einstellung", "skill_quellen.json")


class QuellenListe(Basis):
    def test_vorgabe_ist_anthropics_skills(self):
        self.assertEqual(skill_quellen.laden(self.einstellung), ["https://github.com/anthropics/skills"])
        self.assertEqual(skill_quellen.VORGABE, ("https://github.com/anthropics/skills",))

    def test_standardort_liegt_bei_den_einstellungen_dieses_pcs(self):
        self.assertEqual(skill_quellen.pfad(),
                         os.path.join(os.environ["LOCALAPPDATA"], "amw", "skill_quellen.json"))

    def test_speichern_und_laden(self):
        liste = skill_quellen.speichern(["https://github.com/anthropics/skills/", "https://github.com/beispiel/mehr.git"],
                                        self.einstellung)
        self.assertEqual(liste, ["https://github.com/anthropics/skills", "https://github.com/beispiel/mehr"])
        self.assertEqual(skill_quellen.laden(self.einstellung), liste)

    def test_leere_liste_bleibt_leer(self):
        skill_quellen.speichern([], self.einstellung)
        self.assertEqual(skill_quellen.laden(self.einstellung), [])

    def test_ungueltige_quellen_werden_abgelehnt(self):
        for falsch in ("", "ftp://github.com/a/b", "http://github.com/a/b", "github.com/a/b", "https://github.com/a/b;rm",
                       "-uhttps://github.com/a/b", "ext::sh -c x", "relativer/ordner"):
            with self.subTest(falsch=falsch):
                with self.assertRaises(ValueError):
                    skill_quellen.speichern([falsch], self.einstellung)

    def test_lokaler_ordner_als_quelle(self):
        ordner = os.path.join(self.tmp, "repo")
        os.makedirs(ordner)
        self.assertEqual(skill_quellen.speichern([ordner], self.einstellung), [os.path.normpath(ordner)])

    def test_kaputte_datei_gibt_vorgabe(self):
        os.makedirs(os.path.dirname(self.einstellung))
        with open(self.einstellung, "w", encoding="utf-8") as f:
            f.write("kein json")
        self.assertEqual(skill_quellen.laden(self.einstellung), list(skill_quellen.VORGABE))


class Bezug(Basis):
    def setUp(self):
        super().setUp()
        self.repo = _repo(os.path.join(self.tmp, "fixture-repo"))
        self.ablage = os.path.join(self.tmp, "ablage")

    def test_quelle_muss_in_der_liste_stehen(self):
        skill_quellen.speichern(["https://github.com/anthropics/skills"], self.einstellung)
        with mock.patch("subprocess.run") as lauf, self.assertRaises(skill_quellen.NichtInListe):
            skill_quellen.holen(self.repo, einstellung=self.einstellung, ablage=self.ablage)
        lauf.assert_not_called()
        self.assertFalse(os.path.exists(self.ablage))

    def test_holen_in_eigenen_leeren_ordner(self):
        skill_quellen.speichern([self.repo], self.einstellung)
        b = skill_quellen.holen(self.repo, einstellung=self.einstellung, ablage=self.ablage)
        self.assertTrue(os.path.isfile(os.path.join(b.ordner, "skills", "protokoll", "SKILL.md")))
        self.assertEqual(os.path.dirname(os.path.dirname(b.ordner)), self.ablage)
        self.assertEqual(len(b.stand), 40)
        self.assertEqual(b.quelle, os.path.normpath(self.repo))
        zweiter = skill_quellen.holen(self.repo, einstellung=self.einstellung, ablage=self.ablage)
        self.assertNotEqual(zweiter.ordner, b.ordner)          # jedes Holen bekommt einen neuen, leeren Ordner

    def test_belegter_zielordner_wird_nicht_benutzt(self):
        skill_quellen.speichern([self.repo], self.einstellung)
        ziel = os.path.join(self.tmp, "belegt")
        _schreiben(ziel, "da.txt", "schon da")
        with mock.patch("subprocess.run") as lauf, self.assertRaises(FileExistsError):
            skill_quellen.holen(self.repo, einstellung=self.einstellung, ziel=ziel)
        lauf.assert_not_called()

    def test_katalog_aus_marketplace(self):
        skill_quellen.speichern([self.repo], self.einstellung)
        k = skill_quellen.katalog_holen(self.repo, einstellung=self.einstellung, ablage=self.ablage)
        self.assertEqual([e.name for e in k.eintraege], ["protokoll-schreiben", "farben-waehlen"])
        p, f = k.eintraege
        self.assertEqual(p.beschreibung, "Schreibt ein Protokoll.")
        self.assertEqual(p.lizenz, "Apache-2.0")
        self.assertEqual(f.lizenz, "MIT")
        self.assertEqual(p.herkunft["quelle"], os.path.normpath(self.repo))
        self.assertEqual(p.herkunft["pfad"], "skills/protokoll")
        self.assertEqual(p.herkunft["plugin"], "beispiel-skills")
        self.assertEqual(len(p.herkunft["stand"]), 40)
        self.assertEqual(f.skripte, ["scripts/palette.py"])     # KR23: Skripte gemeldet, nicht ausgeführt
        self.assertTrue(any("Skripte" in h for h in f.hinweise))
        abgelehnt = {a.pfad: a.grund for a in k.abgelehnt}
        self.assertIn("skills/geschlossen", abgelehnt)
        self.assertIn("skills/ohne-lizenz", abgelehnt)
        self.assertIn("keine Lizenz", abgelehnt["skills/ohne-lizenz"])
        self.assertIn("../ausserhalb", abgelehnt)              # nie außerhalb des geholten Ordners lesen
        self.assertNotIn("extra-skill", [e.name for e in k.eintraege])   # mit marketplace.json zählt nur, was dort steht

    def test_katalog_ohne_marketplace_aus_allen_skill_md(self):
        repo = _repo(os.path.join(self.tmp, "ohne-marketplace"), mit_marketplace=False)
        skill_quellen.speichern([repo], self.einstellung)
        k = skill_quellen.katalog_holen(repo, einstellung=self.einstellung, ablage=self.ablage)
        self.assertEqual(sorted(e.name for e in k.eintraege), ["extra-skill", "farben-waehlen", "protokoll-schreiben"])
        self.assertEqual(sorted(a.pfad for a in k.abgelehnt), ["skills/geschlossen", "skills/ohne-lizenz"])
        self.assertTrue(all(e.herkunft["plugin"] is None for e in k.eintraege))

    def test_katalog_als_daten(self):
        skill_quellen.speichern([self.repo], self.einstellung)
        k = skill_quellen.katalog_holen(self.repo, einstellung=self.einstellung, ablage=self.ablage)
        d = k.als_dict()
        self.assertEqual(set(d["eintraege"][0]) >= {"name", "beschreibung", "lizenz", "herkunft"}, True)
        json.dumps(d)                                           # speicherbar


class KatalogZugriff(Basis):
    """A2870: die Übernahme findet einen Eintrag per Name und seinen Skill-Ordner – nur innerhalb des geholten Ordners."""
    def setUp(self):
        super().setUp()
        self.ordner = os.path.join(self.tmp, "bezug")
        _skill(self.ordner, "skills/protokoll", "protokoll-schreiben", "Schreibt ein Protokoll.", "MIT")
        _skill(self.ordner, "wurzel-skill", "wurzel", "Liegt oben.", "MIT")
        self.k = skill_quellen.katalog_lesen(self.ordner, {"quelle": "https://github.com/anthropics/skills", "stand": "a" * 40})

    def test_eintrag_per_name(self):
        e = self.k.eintrag("protokoll-schreiben")
        self.assertEqual(e.herkunft["pfad"], "skills/protokoll")
        with self.assertRaises(LookupError):
            self.k.eintrag("gibt-es-nicht")

    def test_skill_ordner(self):
        self.assertEqual(self.k.skill_ordner(self.k.eintrag("protokoll-schreiben")),
                         os.path.join(self.ordner, "skills", "protokoll"))

    def test_skill_ordner_nie_ausserhalb(self):
        e = self.k.eintrag("protokoll-schreiben")
        for falsch in ("../ausserhalb", "/etc", "C:/Windows", ".."):
            with self.subTest(pfad=falsch):
                e.herkunft["pfad"] = falsch
                with self.assertRaises(ValueError):
                    self.k.skill_ordner(e)

    def test_katalog_aus_daten_zurueck(self):
        k = skill_quellen.Katalog.aus_dict(self.k.als_dict())
        self.assertEqual(k.eintrag("wurzel").herkunft["pfad"], "wurzel-skill")
        self.assertEqual(k.stand, "a" * 40)


class NurAufBefehl(Basis):
    def test_import_und_liste_rufen_nichts_auf(self):
        with mock.patch("subprocess.run") as lauf, mock.patch("subprocess.Popen") as auf:
            skill_quellen.laden(self.einstellung)
            skill_quellen.speichern(list(skill_quellen.VORGABE), self.einstellung)
            skill_quellen.katalog_lesen(self.tmp, {"quelle": "x", "stand": None})
        lauf.assert_not_called()
        auf.assert_not_called()

    def test_kein_anderes_modul_ruft_den_bezug(self):
        amw = os.path.dirname(os.path.abspath(skill_quellen.__file__))
        for name in sorted(os.listdir(amw)):
            if not name.endswith(".py") or name == "skill_quellen.py":
                continue
            with open(os.path.join(amw, name), encoding="utf-8", errors="replace") as f:
                text = f.read()
            with self.subTest(datei=name):
                if name == "workbench.py":         # A2878 (F5626): nur der Knopf der Workbench am PC – jeder Aufruf mit am_pc=True
                    aufrufe = re.findall(r"sq\.(holen|katalog_holen|dazu|weg|speichern)\(([^\n]*)", text)
                    self.assertTrue(aufrufe)
                    for fn, rest in aufrufe:
                        self.assertIn("am_pc=True", rest, fn)
                    continue
                self.assertNotIn("skill_quellen", text)

    def test_befehl_nennt_zielort_und_befehl(self):
        doc = skill_quellen.__doc__ or ""
        self.assertIn("git clone", doc)
        self.assertIn("https://github.com/anthropics/skills", doc)
        self.assertIn("skill_quellen", doc)                      # Zielort: %LOCALAPPDATA%\amw\skill_quellen\…
        self.assertIn("python -m amw.skill_quellen holen", doc)

    def test_befehl_holen(self):
        repo = _repo(os.path.join(self.tmp, "repo"))
        skill_quellen.speichern([repo], self.einstellung)
        with mock.patch("builtins.print") as aus:
            code = skill_quellen.main(["holen", repo, "--einstellung", self.einstellung, "--ablage", os.path.join(self.tmp, "a")])
        self.assertEqual(code, 0)
        text = "\n".join(str(c.args[0]) for c in aus.call_args_list if c.args)
        self.assertIn("protokoll-schreiben", text)
        self.assertIn("Apache-2.0", text)

    def test_befehl_holen_ausserhalb_der_liste(self):
        with mock.patch("builtins.print"), mock.patch("subprocess.run") as lauf:
            code = skill_quellen.main(["holen", "https://github.com/fremd/repo", "--einstellung", self.einstellung,
                                       "--ablage", os.path.join(self.tmp, "a")])
        self.assertNotEqual(code, 0)
        lauf.assert_not_called()


class NurDerMensch(Basis):
    """Test je Rolle: Mensch (Terminal ohne Sitzung) darf, Agent und Lead aus ihrer Sitzung nicht – mit Klartext, ohne git."""
    def setUp(self):
        super().setUp()
        self.repo = _repo(os.path.join(self.tmp, "fixture-repo"))
        skill_quellen.speichern([self.repo], self.einstellung)
        self.ablage = os.path.join(self.tmp, "ablage")

    def test_mensch_holt(self):
        self.assertEqual(len(skill_quellen.holen(self.repo, einstellung=self.einstellung, ablage=self.ablage).stand), 40)

    def test_agent_und_lead_werden_abgewiesen(self):
        for rolle in ("CC1", "CCamwTL"):
            with self.subTest(rolle=rolle), als(rolle), mock.patch("subprocess.run") as lauf:
                with self.assertRaises(skill_quellen.NurMensch) as e:
                    skill_quellen.holen(self.repo, einstellung=self.einstellung, ablage=self.ablage)
                self.assertIn("nur der Mensch", str(e.exception))
                self.assertIn(rolle, str(e.exception))
                lauf.assert_not_called()
                with self.assertRaises(skill_quellen.NurMensch):
                    skill_quellen.speichern(["https://github.com/fremd/repo"], self.einstellung)
        self.assertFalse(os.path.exists(self.ablage))
        self.assertEqual(skill_quellen.laden(self.einstellung), [os.path.normpath(self.repo)])

    def test_mensch_mit_claudecode_ist_eine_sitzung(self):
        with mock.patch.dict(os.environ, {"CLAUDECODE": "1"}), self.assertRaises(skill_quellen.NurMensch):
            skill_quellen.holen(self.repo, einstellung=self.einstellung, ablage=self.ablage)

    def test_befehl_holen_aus_der_sitzung(self):
        with als("CC1"), mock.patch("builtins.print") as aus, mock.patch("subprocess.run") as lauf:
            code = skill_quellen.main(["holen", self.repo, "--einstellung", self.einstellung, "--ablage", self.ablage])
        self.assertEqual(code, 1)
        self.assertIn("nur der Mensch", " ".join(str(c.args[0]) for c in aus.call_args_list if c.args))
        lauf.assert_not_called()

    def test_liste_lesen_darf_jeder(self):
        with als("CC1"), mock.patch("builtins.print") as aus:
            self.assertEqual(skill_quellen.main(["liste", "--einstellung", self.einstellung]), 0)
        self.assertEqual([c.args[0] for c in aus.call_args_list], [os.path.normpath(self.repo)])


class ListeAendern(Basis):
    """Die Quellen-Liste ändert der Mensch per Befehl (dazu / weg), nicht von Hand in der Datei."""
    def befehl(self, *args):
        with mock.patch("builtins.print") as aus:
            code = skill_quellen.main([*args, "--einstellung", self.einstellung])
        return code, " ".join(str(c.args[0]) for c in aus.call_args_list if c.args)

    def test_dazu_und_weg(self):
        code, _ = self.befehl("dazu", "https://github.com/beispiel/mehr.git")
        self.assertEqual(code, 0)
        self.assertEqual(skill_quellen.laden(self.einstellung), ["https://github.com/anthropics/skills", "https://github.com/beispiel/mehr"])
        code, _ = self.befehl("weg", "https://github.com/anthropics/skills/")
        self.assertEqual(code, 0)
        self.assertEqual(skill_quellen.laden(self.einstellung), ["https://github.com/beispiel/mehr"])

    def test_weg_was_nicht_drin_ist_und_ungueltig(self):
        self.assertEqual(self.befehl("weg", "https://github.com/gibt/es-nicht")[0], 1)
        code, text = self.befehl("dazu", "http://github.com/a/b")
        self.assertEqual(code, 1)
        self.assertIn("ungültig", text)
        self.assertEqual(skill_quellen.laden(self.einstellung), list(skill_quellen.VORGABE))

    def test_agent_aendert_nicht(self):
        for rolle in ("CC1", "CCamwTL"):
            with self.subTest(rolle=rolle), als(rolle):
                code, text = self.befehl("dazu", "https://github.com/fremd/repo")
                self.assertEqual(code, 1)
                self.assertIn("nur der Mensch", text)
                self.assertEqual(self.befehl("weg", "https://github.com/anthropics/skills")[0], 1)
        self.assertFalse(os.path.exists(self.einstellung))


if __name__ == "__main__":
    unittest.main()
