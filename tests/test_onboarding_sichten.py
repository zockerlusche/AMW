"""A2343 (TH177 F7 P5e, Marcel W2518/W2523, Skill D2491 v6 freigegeben B2952): Der Onboarding-Agent sichtet den Bestand nach
seinem ersten Skill „Bestand sichten“ – Überblick, Rückfragen je Gruppe, Themen mit Fundstellen; angelegt wird nichts.

- Der Skill kommt aus dem lokalen Plugin der AMW (amw/vorlagen/onboarding-plugin), wörtlich die freigegebene Fassung mit
  Herkunft und Lizenz-Verweis (KR23); geladen ohne Dateieinstellungen (setting_sources=[]), als eingebautes Werkzeug nur
  „Skill“, und der Wächter gibt es nur für diesen Skill frei. Der Co hat ihn nicht.
- themen_vorschlagen: Fundstellen nur aus dem gewählten Ordner (oder „Vorschlag des Agenten“), nummeriert TH1, TH2, …; die
  Antwort zählt, was noch keinem Thema, „nur aufgelistet“ oder „ausgelassen – mit Grund“ zugeordnet ist (nichts fällt still heraus).
- skript_lesend: liegt im Arbeitsordner der Sitzung, liest den Bestand; Schreiben, Lesen außerhalb, Netz und Prozesse scheitern.
- Ein Zug mit gemischtem Ordner ergibt Überblick, Rückfrage mit Empfehlung und Vorschläge mit Fundstellen (Attrappe statt SDK);
  ein Schreibversuch scheitert; der Skill steht im Protokoll."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import json
import os
import tempfile
import unittest

from amw import onboarding_agent as oa

HIER = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKILL_MD = os.path.join(HIER, "amw", "vorlagen", "onboarding-plugin", "skills", "bestand-sichten", "SKILL.md")
PLUGIN_JSON = os.path.join(HIER, "amw", "vorlagen", "onboarding-plugin", ".claude-plugin", "plugin.json")


def lesen(p):
    with open(p, encoding="utf-8") as f:
        return f.read()


class Grund(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        self.bestand = oa.beispiel_bestand(os.path.join(self.tmp.name, "bestand"))
        self.arbeit = os.path.join(self.tmp.name, "arbeit")
        os.makedirs(self.arbeit)
        self.w = oa.Werkzeuge(self.bestand)
        self.w.arbeit = self.arbeit

    def schnappschuss(self):
        aus = {}
        for wo, _, dateien in os.walk(self.tmp.name):
            if os.path.normcase(wo).startswith(os.path.normcase(self.arbeit)):
                continue
            for d in dateien:
                p = os.path.join(wo, d)
                aus[p] = os.path.getsize(p)
        return aus


class Skill(Grund):
    def test_freigegebene_fassung_mit_herkunft(self):
        s = lesen(SKILL_MD)
        self.assertTrue(s.startswith("---\nname: bestand-sichten\ndescription: "))
        for teil in ("## 1. Erfassen", "## 2. Aufnehmen", "## 3. Zuordnen", "## 4. Rückfragen", "## 5. Fertig", "## Grenzen",
                     "Frage 3 · noch etwa 5 offen", "Empfehlung: 2", "`skript_lesend`", "`bedienelement_anbieten`", "`felder_lesen`",
                     "Vorschlag des Agenten", "MIT-Lizenz, Copyright (c) 2026 Matt Pocock",
                     "https://github.com/mattpocock/skills/blob/main/LICENSE"):
            self.assertIn(teil, s)
        self.assertNotIn("\r", s)
        self.assertEqual(json.loads(lesen(PLUGIN_JSON))["name"], oa.SKILL.split(":")[0])

    def test_jedes_werkzeug_des_skills_hat_der_agent(self):
        s = lesen(SKILL_MD)
        for w in ("bestand_sichten", "suchen", "datei_lesen", "skript_lesend", "bedienelement_anbieten", "felder_lesen"):
            self.assertIn(f"`{w}`", s)
            self.assertIn(w, oa.WERKZEUGE)

    def test_geladen_ohne_einstellungen_nur_der_eigene_skill(self):
        o = oa.skill_optionen("assistent")
        self.assertEqual(o["tools"], ["Skill"])
        self.assertEqual(o["skills"], [oa.SKILL])
        self.assertEqual(o["plugins"], [{"type": "local", "path": oa.PLUGIN}])
        self.assertEqual(oa.skill_optionen("co"), {"tools": []})
        self.assertTrue(oa.erlaubt("Skill", "assistent", {"skill": "bestand-sichten"}))
        self.assertTrue(oa.erlaubt("Skill", "assistent", {"skill": oa.SKILL}))
        for eingabe in ({"skill": "code-review"}, {"skill": "update-config"}, {}, None):
            self.assertFalse(oa.erlaubt("Skill", "assistent", eingabe), eingabe)
        self.assertFalse(oa.erlaubt("Skill", "co", {"skill": "bestand-sichten"}))
        for fremd in ("Read", "Write", "Bash", "WebFetch", "Edit"):
            self.assertFalse(oa.erlaubt(fremd, "assistent", {}))

    def test_auftrag_verweist_auf_den_skill(self):
        p = oa.prompt_laden("assistent")
        self.assertIn("bestand-sichten", p)
        self.assertIn("`themen_vorschlagen`", p)
        self.assertIn("`skript_lesend`", p)
        self.assertNotIn("## Bestand auswerten", p)         # die Methode steht nur im Skill


class Themen(Grund):
    def test_vorschlag_mit_fundstellen_nummeriert(self):
        r = self.w.themen_vorschlagen([
            {"name": "Raumschiff", "text": "Module mit Energie", "fundstellen": ["konzept/raumschiff.md", "bilder/raumschiff-skizze.png",
                                                                                 "code/schiff.gd", "modelle/schiff.fbx"]},
            {"name": "Stadt", "text": "Kuppeln auf Kira", "fundstellen": ["konzept/stadt.txt", "bilder/stadt-kuppel.png", "code/stadt.gd"]}])
        self.assertTrue(r["ok"])
        self.assertEqual(r["themen"], ["TH1 Raumschiff: 4 Fundstellen", "TH2 Stadt: 3 Fundstellen"])
        v = self.w.themen_vorschlag
        assert v is not None
        self.assertEqual([t["nr"] for t in v["themen"]], ["TH1", "TH2"])
        self.assertEqual(r["verworfen"], [])
        self.assertGreater(r["offen"], 0)                     # idee.md, main.py, README.txt, mond-kira.png, … noch offen
        self.assertIn("konzept/idee.md", r["offen_beispiele"])

    def test_vollstaendig_erst_wenn_jede_datei_zugeordnet(self):
        r = self.w.themen_vorschlagen(
            [{"name": "Sternenfall", "text": "Aufbauspiel", "fundstellen": ["konzept", "bilder", "code"]}],
            nur_aufgelistet=["modelle", "toene"], ausgelassen=[{"pfad": "README.txt", "grund": "nur Stand-Notiz"}])
        self.assertEqual((r["offen"], r["verworfen"]), (0, []), r)
        self.assertEqual(r["hinweis"].split(";")[0], "Jede Datei ist zugeordnet")
        v = self.w.themen_vorschlag
        assert v is not None
        self.assertEqual(v["ausgelassen"], [{"pfad": "README.txt", "grund": "nur Stand-Notiz"}])

    def test_erfundene_fundstellen_und_luecken_verworfen(self):
        r = self.w.themen_vorschlagen([
            {"name": "Raumschiff", "text": "x", "fundstellen": ["konzept/raumschiff.md", "konzept/gibtsnicht.md", "../geheim.txt"]},
            {"name": "Musik", "text": "y", "fundstellen": ["musik/titel.ogg"]},
            {"name": "raumschiff", "text": "doppelt", "fundstellen": ["code/schiff.gd"]},
            {"name": "", "text": "ohne Namen", "fundstellen": ["README.txt"]},
            {"name": "Wetter", "text": "", "fundstellen": ["README.txt"]}],
            ausgelassen=[{"pfad": "toene", "grund": ""}])
        self.assertEqual(r["themen"], ["TH1 Raumschiff: 1 Fundstellen"])
        v = " | ".join(r["verworfen"])
        for teil in ("„konzept/gibtsnicht.md“", "„../geheim.txt“", "Thema „Musik“ – keine Fundstelle", "Name doppelt", "Name fehlt",
                     "Text fehlt", "ausgelassen „toene“ – ohne Grund"):
            self.assertIn(teil, v)

    def test_nummer_im_namen_vergibt_die_amw(self):          # Probe L5367: das Modell schrieb „TH1 Sternenfall – Grundidee“
        r = self.w.themen_vorschlagen([{"name": "TH1 Sternenfall – Grundidee", "text": "x", "fundstellen": ["konzept/idee.md"]},
                                       {"name": "th 2: Raumschiff", "text": "y", "fundstellen": ["konzept/raumschiff.md"]}])
        self.assertEqual(r["themen"], ["TH1 Sternenfall – Grundidee: 1 Fundstellen", "TH2 Raumschiff: 1 Fundstellen"])

    def test_vorschlag_des_agenten_als_fundstelle(self):
        r = self.w.themen_vorschlagen([{"name": "Wirtschaft", "text": "Vorschlag: Handel zwischen Monden",
                                        "fundstellen": ["Vorschlag des Agenten"]}])
        self.assertTrue(r["ok"])
        v = self.w.themen_vorschlag
        assert v is not None
        self.assertEqual(v["themen"][0]["fundstellen"], [oa.VORSCHLAG])

    def test_ohne_ordner_kein_vorschlag(self):
        with self.assertRaises(ValueError):
            oa.Werkzeuge().themen_vorschlagen([{"name": "A", "text": "b", "fundstellen": ["x"]}])

    def test_co_sieht_den_vorschlag(self):
        self.w.themen_vorschlagen([{"name": "Stadt", "text": "Kuppeln", "fundstellen": ["konzept/stadt.txt"]}])
        co = oa.Werkzeuge(None, rolle="co", themen=[])
        co.themen_vorschlag = self.w.themen_vorschlag
        self.assertEqual(co.themen_lesen()["vorschlag_aus_der_sichtung"]["themen"][0]["name"], "Stadt")
        self.assertNotIn("vorschlag_aus_der_sichtung", oa.Werkzeuge(None, rolle="co").themen_lesen())


class Skript(Grund):
    def lauf(self, code):
        return self.w.skript_lesend(code, "Probe")

    def test_liest_den_bestand_und_liegt_im_arbeitsordner(self):
        r = self.lauf("import os\nn = sum(len(f) for _, _, f in os.walk('.'))\nprint(n)\n"
                      "print(open('konzept/stadt.txt', encoding='utf-8').read().split(':')[0])\n")
        self.assertTrue(r["ok"], r)
        self.assertEqual(r["ausgabe"].split(), ["13", "Stadt", "auf", "dem", "Mond", "Kira"])
        self.assertEqual(r["skript"], "skripte/skript-001.py")
        self.assertTrue(os.path.isfile(os.path.join(self.arbeit, "skripte", "skript-001.py")))
        self.assertEqual(self.lauf("print(1)")["skript"], "skripte/skript-002.py")

    def test_schreiben_scheitert(self):
        vorher = self.schnappschuss()
        for code in ("open('notizen.txt', 'w').write('hallo')",
                     "open('konzept/idee.md', 'a').write('x')",
                     "import os\nos.remove('README.txt')",
                     "import os\nos.mkdir('neu')",
                     "import os\nos.rename('README.txt', 'R.txt')",
                     "import pathlib\npathlib.Path('notizen.txt').write_text('hallo')",
                     "import os\nfd = os.open('notizen.txt', os.O_CREAT | os.O_WRONLY)",
                     "import shutil\nshutil.copy('README.txt', 'kopie.txt')"):
            with self.subTest(code=code):
                r = self.lauf(code)
                self.assertFalse(r["ok"], r)
                self.assertTrue(r.get("abgelehnt"), r)
        self.assertEqual(self.schnappschuss(), vorher)

    def test_ausserhalb_netz_und_prozesse_scheitern(self):
        for code in ("print(open('../geheim.txt').read())",
                     "import os\nprint(os.listdir('..'))",
                     f"print(open({os.path.join(self.arbeit, 'skripte', 'skript-001.py')!r}).read())",
                     "import socket",
                     "import urllib.request\nurllib.request.urlopen('http://127.0.0.1:9')",
                     "import subprocess\nsubprocess.run(['cmd', '/c', 'dir'])",
                     "import os\nos.system('dir')",
                     "import ctypes"):
            with self.subTest(code=code):
                r = self.lauf(code)
                self.assertFalse(r["ok"], r)
                self.assertNotIn("nicht lesen", r["ausgabe"])

    def test_frist_und_grenzen(self):
        with self.assertRaises(ValueError):                                       # ohne Arbeitsordner
            oa.Werkzeuge(self.bestand).skript_lesend("print(1)")
        with self.assertRaises(ValueError):
            self.lauf("   ")
        r = self.lauf("print('x' * 30000)")
        self.assertTrue(r["gekuerzt"])
        self.assertEqual(len(r["ausgabe"]), oa.SKRIPT_AUSGABE)


class Zug(Grund):
    """Ein Zug wie der Dienst ihn rechnet – das SDK ersetzt eine Attrappe, die das tut, was der Skill verlangt."""

    def gespraech(self, w, text, modell, effort, sitzung, fortsetzen, cwd, budget):
        self.cwd = cwd
        ueberblick = w.bestand_sichten(".")
        vorschlag = w.themen_vorschlagen([
            {"name": "Raumschiff", "text": "Module mit Energie", "fundstellen": ["konzept/raumschiff.md", "bilder/raumschiff-skizze.png"]},
            {"name": "Stadt", "text": "Kuppeln auf Kira", "fundstellen": ["konzept/stadt.txt", "bilder/stadt-kuppel.png"]}])
        schreiben = w.skript_lesend("open('notizen.txt', 'w').write('hallo')", "Schreibversuch")
        self.ergebnisse = (ueberblick, vorschlag, schreiben)
        n = ueberblick["dateien"]
        antwort = (f"{n} Dateien: " + ", ".join(f"{v['anzahl']} {k}" for k, v in ueberblick["je_art"].items()) + ".\n"
                   "Frage 1 · noch etwa 2 offen\nDie Modelle und Töne – einbeziehen oder nur auflisten?\n"
                   "1 = einbeziehen\n2 = nur auflisten\nEmpfehlung: 2")
        return {"antwort": antwort, "kosten_usd": 0.01, "sdk_sitzung": sitzung, "abgelehnt": [],
                "werkzeuge": ["Skill", "mcp__onboarding__bestand_sichten", "mcp__onboarding__themen_vorschlagen"]}

    def test_gemischter_ordner(self):
        vorher = self.schnappschuss()
        z = {"ordner": self.bestand, "felder": {}, "vorschlaege": {}}
        e = oa.zug_rechnen({"zustand": z, "text": "Ich habe den Ordner gewählt", "arbeit": self.arbeit}, self.gespraech)
        ueberblick, vorschlag, schreiben = self.ergebnisse
        self.assertEqual(self.cwd, self.arbeit)                                   # Arbeitsordner, nicht der Bestand
        self.assertEqual(ueberblick["dateien"], 13)
        self.assertIn("modelle", ueberblick["nur_auflisten"])
        self.assertRegex(e["antwort"], r"^13 Dateien: ")                           # Überblick zuerst
        self.assertRegex(e["antwort"], r"(?m)^Frage 1 · noch etwa 2 offen$")       # Rückfrage …
        self.assertRegex(e["antwort"], r"(?m)^Empfehlung: \d$")                    # … mit Empfehlung
        self.assertEqual([t["fundstellen"] for t in e["themen_vorschlag"]["themen"]],
                         [["konzept/raumschiff.md", "bilder/raumschiff-skizze.png"], ["konzept/stadt.txt", "bilder/stadt-kuppel.png"]])
        self.assertTrue(vorschlag["ok"])
        self.assertFalse(schreiben["ok"])                                         # der Schreibversuch scheitert
        self.assertEqual(self.schnappschuss(), vorher)
        self.assertIn("Skill", e["werkzeuge"])                                    # der Skill steht im Protokoll

    def test_vorschlag_bleibt_in_der_sitzung(self):
        z = {"ordner": self.bestand, "felder": {}, "vorschlaege": {}}
        e = oa.zug_rechnen({"zustand": z, "text": "los", "arbeit": self.arbeit}, self.gespraech)
        z2 = {**z, "themen_vorschlag": e["themen_vorschlag"]}
        e2 = oa.zug_rechnen({"zustand": z2, "text": "weiter", "arbeit": self.arbeit},
                            lambda w, *a: {"antwort": "ok", "kosten_usd": 0, "abgelehnt": []})
        self.assertEqual(e2["themen_vorschlag"], e["themen_vorschlag"])          # ohne neuen Vorschlag gilt der alte

    def test_protokoll_nennt_den_skill(self):
        e = {"modell": "m", "effort": "low", "kosten_usd": 0.1, "dauer_s": 1, "bestand_unveraendert": True, "skill_geladen": True,
             "vorschlaege": {}, "themen_vorschlag": {"themen": [{"nr": "TH1", "name": "Stadt"}]},
             "zeilen": [{"mensch": "a", "agent": "b", "werkzeuge": ["Skill", "mcp__onboarding__bestand_sichten"], "abgelehnt": [],
                         "verweigert": [], "kosten_usd": 0.1, "dauer_s": 1}]}
        md = oa.protokoll_md(e)
        self.assertIn("Skill geladen: ja", md)
        self.assertIn("| Skill, bestand_sichten |", md)
        self.assertIn('"name": "Stadt"', md)


if __name__ == "__main__":
    unittest.main()
