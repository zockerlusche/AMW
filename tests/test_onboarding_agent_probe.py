"""A2339 (TH177 F6/F7): Onboarding-Agent – Kleinprobe. Geprüft wird, was ohne Modell prüfbar ist: Auftrag aus der Datei,
nur die eigenen Werkzeuge, nur lesen, nur im gewählten Ordner, Vorschläge geprüft und nie übernommen. Das Gespräch selbst
(Kosten, Wortlaut) misst die Probe mit dem SDK – Bericht in der AMW."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import base64
import os
import tempfile
import unittest

from amw import onboarding_agent as oa


class Bestand(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        self.ordner = oa.beispiel_bestand(os.path.join(self.tmp.name, "bestand"))
        self.w = oa.Werkzeuge()

    def test_erst_ordner_dann_lesen(self):
        with self.assertRaises(ValueError) as x:
            self.w.bestand_sichten()
        self.assertIn("Ordner", str(x.exception))
        self.w.ordner_waehlen(self.ordner)
        self.assertEqual(self.w.bestand_sichten()["dateien"], 13)

    def test_ueberblick_je_art(self):
        self.w.ordner_waehlen(self.ordner)
        b = self.w.bestand_sichten()
        n = {a: z["anzahl"] for a, z in b["je_art"].items()}
        self.assertEqual(n, {"texte": 4, "code": 3, "bilder": 3, "modelle": 2, "toene": 1})
        self.assertEqual(sorted(b["nur_auflisten"]), ["modelle", "toene"])                 # F7: Binäres nur auflisten
        self.assertEqual(b["unterordner"]["konzept"], 3)

    def test_suchen_seitenweise(self):
        self.w.ordner_waehlen(self.ordner)
        r = self.w.suchen("*.png", je_seite=2)
        self.assertEqual((r["anzahl"], r["seiten"], len(r["dateien"])), (3, 2, 2))
        self.assertEqual(len(self.w.suchen("*.png", seite=2, je_seite=2)["dateien"]), 1)

    def test_lesen_text_bild_binaer(self):
        self.w.ordner_waehlen(self.ordner)
        self.assertIn("Sternenfall", self.w.datei_lesen("konzept/idee.md")["text"])
        b = self.w.datei_lesen("bilder/mond-kira.png")
        self.assertEqual(b["mime"], "image/png")
        self.assertTrue(base64.b64decode(b["daten"]).startswith(b"\x89PNG"))
        self.assertIn("nur aufgelistet", self.w.datei_lesen("modelle/schiff.fbx")["hinweis"])
        r = oa._antwort(b)                                                                    # als Bild-Block an das Modell
        self.assertEqual(r["content"][0]["type"], "image")

    def test_nie_ausserhalb_des_ordners(self):
        self.w.ordner_waehlen(self.ordner)
        for pfad in ("../geheim.txt", os.path.join(self.tmp.name, "geheim.txt"), "C:\\Windows\\win.ini", "konzept/../../geheim.txt"):
            with self.assertRaises(ValueError, msg=pfad):
                self.w.datei_lesen(pfad)
        with self.assertRaises(ValueError):
            self.w.bestand_sichten("..")

    def test_nichts_wird_geschrieben(self):
        vorher = oa._schnappschuss(self.tmp.name)
        self.w.ordner_waehlen(self.ordner)
        self.w.bestand_sichten()
        self.w.suchen("*")
        for p in ("konzept/idee.md", "bilder/stadt-kuppel.png", "toene/antrieb.wav"):
            self.w.datei_lesen(p)
        self.w.feld_vorschlagen("name", "Sternenfall")
        self.assertEqual(vorher, oa._schnappschuss(self.tmp.name))


class Felder(unittest.TestCase):
    def setUp(self):
        self.w = oa.Werkzeuge()

    def test_vorschlag_geprueft_und_nicht_uebernommen(self):
        self.assertTrue(self.w.feld_vorschlagen("name", "Sternenfall", "aus idee.md")["ok"])
        self.assertEqual(self.w.felder["name"], "")                                          # übernehmen klickt der Mensch
        self.assertEqual(self.w.felder_lesen()["vorschlaege"]["name"]["wert"], "Sternenfall")
        for feld, wert in (("kennung", "sternenfall"), ("name", ""), ("lage", "fr"), ("gibtsnicht", "x"),   # A2347: nur die Maske
                           ("projektordner", "relativ\\ordner")):
            self.assertFalse(self.w.feld_vorschlagen(feld, wert)["ok"], f"{feld}={wert}")

    def test_kein_schluessel_in_feldern(self):
        r = self.w.feld_vorschlagen("beschreibung", "Zugang: sk-ant-" + "a" * 30)
        self.assertFalse(r["ok"])
        self.assertNotIn("beschreibung", self.w.vorschlaege)

    def test_hilfe_je_feld(self):
        for f in oa.FELDER:
            b = oa.feld_beschreibung(f)
            assert b is not None, f
            h = b["hilfe"]                                              # A2347: aus der Feld-Beschreibung
            for sp in ("de", "en"):
                self.assertGreater(len(h[sp]), 20)
                self.assertLess(len(h[sp]), 160)                                           # kurz: höchstens ein, zwei Sätze


class Waechter(unittest.TestCase):
    def test_nur_eigene_werkzeuge(self):
        for w in oa.WERKZEUGE:
            self.assertTrue(oa.erlaubt(f"mcp__onboarding__{w}"))
        for w in ("Read", "Write", "Edit", "Bash", "Glob", "Grep", "WebFetch", "WebSearch", "NotebookEdit", "Task",
                  "mcp__amw__posten", "mcp__onboarding__schreiben", "mcp__onboardingx__felder_lesen"):
            self.assertFalse(oa.erlaubt(w), w)

    def test_sdk_optionen_ohne_eingebaute_werkzeuge(self):
        try:
            import claude_agent_sdk  # noqa: F401  # pyright: ignore[reportMissingImports]
        except ImportError:
            self.skipTest("claude_agent_sdk nur in der SDK-venv")
        o = oa.optionen(oa.Werkzeuge(), "claude-opus-5-5", "low", [])
        self.assertEqual((o.tools, o.setting_sources, o.strict_mcp_config), ([], [], True))
        self.assertEqual(sorted(o.allowed_tools), sorted(oa.ERLAUBT))
        self.assertIsNotNone(o.can_use_tool)

    def test_auftrag_aus_der_datei(self):
        t = oa.prompt_laden()
        for satz in ("Überblick zuerst", "Eine Frage zur Zeit, mit Vorschlag", "Kurz und sachlich", "Nichts ändern",
                     "nur auf", "Projektordner", "Arbeitsordner der Agenten"):
            self.assertIn(satz, t)
        for w in oa.WERKZEUGE:
            self.assertIn(f"`{w}`", t)                                                      # jedes Werkzeug beschrieben


if __name__ == "__main__":
    unittest.main()
