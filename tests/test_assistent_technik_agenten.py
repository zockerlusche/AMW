"""Projekt-Assistent Schritt 4 und 5 (A2204): Technik (Sprache, Sprach-Server, Abnahme, Kurzsuite mit Zeitlimit,
Sperrliste, Werkzeug-Umgebung) und Agenten (Lead, Fenster-Agenten, Headless-Plätze, lokale KI). Startprofile und
Startskript über den Weg aus A1865 – für interaktive Agenten nur der Startbefehl zum Kopieren, gestartet wird nichts."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import importlib
import json
import os
import re
import tempfile
import unittest
from unittest import mock

from amw import db, kern, steuerung
from amw import projekt_assistent_technik as t
from amw.projekt_assistent import GEPRUEFT, OFFEN, ProjektAssistent


def _datei(ordner, name, text=""):
    pfad = os.path.join(ordner, *name.split("/"))
    os.makedirs(os.path.dirname(pfad), exist_ok=True)
    with open(pfad, "w", encoding="utf-8") as f:
        f.write(text)


class Ordner(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.ordner = self._tmp.name


class TechnikVorschlag(Ordner):
    def test_python_aus_pyproject(self):
        _datei(self.ordner, "pyproject.toml")
        v = t.technik_vorschlag(self.ordner)
        self.assertEqual((v["sprache"], v["sprachpruefung"], v["erkannt"]), ("Python", "pyright", "pyproject.toml"))
        self.assertIn("unittest", v["abnahme_befehl"])
        self.assertTrue(v["kurzsuite"])
        self.assertEqual(v["zeitlimit_min"], t.ZEITLIMIT_VORGABE)
        self.assertIn(".env", v["sperrmuster"])

    def test_engine_vor_sprache(self):
        _datei(self.ordner, "ProjectSettings/ProjectVersion.txt")
        _datei(self.ordner, "Spiel.csproj")
        v = t.technik_vorschlag(self.ordner)
        self.assertEqual((v["engine"], v["sprache"]), ("Unity", "C#"))
        self.assertIn("ProjectSettings/*", v["sperrmuster"])

    def test_godot_und_java_mit_umgebung(self):
        _datei(self.ordner, "project.godot")
        self.assertEqual(t.technik_vorschlag(self.ordner)["engine"], "Godot")
        anders = tempfile.mkdtemp(dir=self.ordner)
        _datei(anders, "pom.xml")
        self.assertEqual(t.technik_vorschlag(anders)["umgebung"], {"variablen": ["JAVA_HOME"]})

    def test_leerer_ordner_ohne_vorschlag_fuer_befehle(self):
        v = t.technik_vorschlag(self.ordner)
        self.assertEqual((v["sprache"], v["abnahme_befehl"], v["kurzsuite"], v["erkannt"]), ("", "", "", None))
        self.assertFalse(t.technik_pruefen(v)["ok"])

    def test_vorschlag_besteht_die_pruefung(self):
        _datei(self.ordner, "pyproject.toml")
        r = t.technik_pruefen(t.technik_vorschlag(self.ordner), self.ordner)
        self.assertTrue(r["ok"], r["fehler"])


class TechnikPruefen(unittest.TestCase):
    GUT = {"sprache": "Python", "sprachpruefung": "pyright", "abnahme_befehl": "python -m unittest tests.test_a",
           "kurzsuite": "python -m unittest tests.test_kurz", "zeitlimit_min": 5, "sperrmuster": ["src/sicher/*"],
           "umgebung": {"variablen": ["JAVA_HOME"]}}

    def pruefen(self, **anders):
        return t.technik_pruefen(dict(self.GUT, **anders))

    def test_gute_eingaben(self):
        r = self.pruefen()
        self.assertTrue(r["ok"], r["fehler"])
        self.assertEqual(r["werte"]["zeitlimit_min"], 5)
        self.assertEqual(r["werte"]["umgebung"], {"variablen": ["JAVA_HOME"]})

    def test_einzelner_befehl_ohne_cd_verkettung_umleitung(self):
        for b in ("cd tests && python -m unittest", "python -m unittest; echo ok", "python -m unittest > aus.txt",
                  "python a.py | more", "Set-Location x"):
            with self.subTest(befehl=b):
                r = self.pruefen(abnahme_befehl=b)
                self.assertFalse(r["ok"])
                self.assertTrue(any("einzelner Befehl" in f for f in r["fehler"]), r["fehler"])
        self.assertFalse(self.pruefen(kurzsuite="a\nb")["ok"])
        self.assertFalse(self.pruefen(kurzsuite="")["ok"])

    def test_zeitlimit_und_sprach_server(self):
        for z in (0, 721, "x"):
            self.assertFalse(self.pruefen(zeitlimit_min=z)["ok"], z)
        self.assertEqual(self.pruefen(zeitlimit_min=None)["werte"]["zeitlimit_min"], t.ZEITLIMIT_VORGABE)
        self.assertFalse(self.pruefen(sprachpruefung="clangd")["ok"])
        r = self.pruefen(sprache="Rust", sprachpruefung="pyright")
        self.assertTrue(r["ok"])
        self.assertTrue(any("pyright" in h for h in r["hinweise"]))

    def test_sperrliste_und_umgebung_mit_den_regeln_der_einstellungen(self):
        self.assertFalse(self.pruefen(sperrmuster=["../aussen"])["ok"])
        self.assertFalse(self.pruefen(sperrmuster=["/abs"])["ok"])
        self.assertFalse(self.pruefen(umgebung={"variablen": ["GITHUB_PAT_X", "MEIN_SECRET"]})["ok"])
        self.assertFalse(self.pruefen(umgebung={"pfade": ["relativ"]})["ok"])

    def test_fehlendes_programm_ist_ein_hinweis(self):
        r = self.pruefen(kurzsuite="gibtsnicht-xyz-42 test")
        self.assertTrue(r["ok"])
        self.assertTrue(any("gibtsnicht-xyz-42" in h for h in r["hinweise"]))

    def test_einstellungen_fuer_das_projekt(self):
        e = t.technik_einstellungen(self.pruefen()["werte"])
        self.assertEqual(e, {"regression_befehl": "python -m unittest tests.test_kurz", "abnahme_frist_min": 5,
                             "sprachpruefung": "pyright", "sperrmuster": ["src/sicher/*"],
                             "arbeiter_umgebung": {"variablen": ["JAVA_HOME"]}})


class AgentenPruefen(Ordner):
    def daten(self, **anders):
        d = {"lead": {"kennung": "SpTL", "arbeitsweise": "chat", "denkstufe": "high"},
             "fenster": [{"kennung": "Sp1", "rolle": "Code", "modell": "opus", "denkstufe": "xhigh", "ordner": self.ordner,
                          "startsatz": "Du bist Sp1."},
                         {"kennung": "Sp2", "rolle": "Grafik", "arbeitsweise": "desktop"}],
             "headless": {"plaetze": 2, "platz_wurzel": os.path.join(os.path.dirname(self.ordner), "plaetze-x")},
             "lokale_ki": [{"name": "Ollama", "schnittstelle": "ollama"}]}
        d.update(anders)
        return d

    def test_gute_auswahl_mit_startbefehl_nur_fuer_terminal(self):
        r = t.agenten_pruefen(self.daten(), "Spiel")
        self.assertTrue(r["ok"], r["fehler"])
        self.assertEqual(list(r["startbefehle"]), ["Sp1"])                 # Chat und Desktop startet der Mensch selbst
        z = r["startbefehle"]["Sp1"]
        for teil in ("Set-Location", "$env:AMW_AGENT = 'Sp1'", "$env:AMW_PROJEKT = 'Spiel'", "--model opus", "--effort xhigh",
                     "'Du bist Sp1.'"):
            self.assertIn(teil, z)
        self.assertEqual(r["werte"]["lokale_ki"], [{"name": "Ollama", "schnittstelle": "ollama", "art": "sprache",
                                                    "endpunkt": "http://127.0.0.1:11434"}])
        self.assertEqual(r["werte"]["headless"]["plaetze"], 2)

    def test_lead_pflicht_und_kennungen_eindeutig(self):
        self.assertTrue(any(f.startswith("lead:") for f in t.agenten_pruefen(self.daten(lead=None))["fehler"]))
        d = self.daten()
        d["fenster"][1]["kennung"] = "sp1"
        self.assertTrue(any("doppelt" in f for f in t.agenten_pruefen(d)["fehler"]))
        d = self.daten()
        d["fenster"][0]["kennung"] = "1 falsch"
        self.assertFalse(t.agenten_pruefen(d)["ok"])

    def test_modell_denkstufe_rechte_ordner(self):
        for feld, wert in (("denkstufe", "riesig"), ("rechte", "alles"), ("modell", "opus; rm"),
                           ("ordner", os.path.join(self.ordner, "weg")), ("ordner", ""), ("arbeitsweise", "web")):
            with self.subTest(feld=feld, wert=wert):
                d = self.daten()
                d["fenster"][0][feld] = wert
                self.assertFalse(t.agenten_pruefen(d)["ok"])
        d = self.daten()
        d["fenster"][0]["rechte"] = "umgehen"
        r = t.agenten_pruefen(d)
        self.assertTrue(r["ok"])
        self.assertTrue(any("umgehen" in h for h in r["hinweise"]))
        self.assertIn("--dangerously-skip-permissions", r["startbefehle"]["Sp1"])

    def test_headless_plaetze(self):
        for h in ({"plaetze": 9, "platz_wurzel": "D:\\p"}, {"plaetze": 1, "platz_wurzel": ""},
                  {"plaetze": 1, "platz_wurzel": "relativ"}, {"plaetze": 1, "platz_wurzel": os.path.join(self.ordner, "plaetze")}):
            with self.subTest(h=h):
                self.assertFalse(t.agenten_pruefen(self.daten(headless=h))["ok"])
        self.assertTrue(t.agenten_pruefen(self.daten(headless={"plaetze": 0}))["ok"])

    def test_lokale_ki_nur_lokal(self):
        for ki in ({"name": "X", "schnittstelle": "ollama", "endpunkt": "http://beispiel.de:11434"},
                   {"name": "X", "schnittstelle": "openai"}, {"name": "", "schnittstelle": "ollama"},
                   {"name": "X", "schnittstelle": "comfyui", "art": "musik"}):
            with self.subTest(ki=ki):
                self.assertFalse(t.agenten_pruefen(self.daten(lokale_ki=[ki]))["ok"])
        r = t.agenten_pruefen(self.daten(lokale_ki=[{"name": "Bild", "schnittstelle": "comfyui", "endpunkt": "localhost:9000"}]))
        self.assertEqual(r["werte"]["lokale_ki"][0], {"name": "Bild", "schnittstelle": "comfyui", "art": "bild",
                                                      "endpunkt": "http://localhost:9000"})

    def test_vorschlag_und_vorschau_ohne_start(self):
        v = t.agenten_vorschlag("Mein Spiel!", self.ordner)
        self.assertEqual(v["lead"]["kennung"], "MeinSpTL")
        with mock.patch("subprocess.Popen") as popen, mock.patch("subprocess.run") as run:
            r = t.agenten_pruefen(v, "Mein Spiel!")
        self.assertTrue(r["ok"], r["fehler"])
        self.assertIn("MeinSp1", r["startbefehle"])
        popen.assert_not_called()
        run.assert_not_called()


def schritt_2(a, basis):
    """Schritt 1 und 2 wie im echten Assistenten (A2202 schritt_grunddaten/schritt_ordner). Liegt A2202 nicht im selben Stand
    (eigener Paket-Zweig), dieselben Eingaben, wie schritt_ordner sie setzt (refs/amw/paket-A2202 ea6da3fd) – CCamwTL #37251:
    kein handgebautes Feld, das es im Assistenten nicht gibt. Rückgabe: der Projektordner, den Schritt 2 angelegt hat."""
    try:
        g = importlib.import_module("amw.projekt_assistent_grunddaten")
    except ImportError:
        g = None
    if g is not None:
        g.schritt_grunddaten(a, {"name": "Spiel", "kennung": "spiel", "beschreibung": "Ein Test.", "sprache": "de"})
        g.schritt_ordner(a, basis, agenten=["lead"], headless_plaetze=1, min_frei=1)
        return a.eingaben["ordner"]["vorschlag"]["projekt"]
    a.eingabe_setzen("grunddaten", {"name": "Spiel", "kennung": "spiel", "beschreibung": "Ein Test.", "sprache": "de"})
    stamm = os.path.join(os.path.abspath(basis), "spiel-arbeit")
    vorschlag = {"projekt": os.path.join(os.path.abspath(basis), "spiel"), "arbeit_stamm": stamm,
                 "arbeit": {"lead": os.path.join(stamm, "lead"), "platz1": os.path.join(stamm, "platz1")}}
    for d in (vorschlag["projekt"], *vorschlag["arbeit"].values()):
        os.makedirs(d)
    a.eingabe_setzen("ordner", {"basis": os.path.abspath(basis), "agenten": ["lead"], "headless_plaetze": 1, "vorschlag": vorschlag,
                                "angelegt": True})
    return vorschlag["projekt"]


class ImAssistenten(Ordner):
    def test_projektordner_aus_schritt_2(self):
        a = ProjektAssistent()
        self.assertIsNone(t.projektordner(a))
        ordner = schritt_2(a, self.ordner)
        self.assertTrue(os.path.isdir(ordner))
        self.assertEqual(t.projektordner(a), ordner)

    def test_schritte_4_und_5_pruefen_und_merken(self):
        a = ProjektAssistent()
        self.ordner = schritt_2(a, self.ordner)
        _datei(self.ordner, "pyproject.toml")
        self.assertEqual(t.projektordner(a), self.ordner)
        v = t.technik_vorschlag(t.projektordner(a))
        v.pop("erkannt")
        a.eingabe_setzen("technik", v)
        self.assertTrue(t.schritt_technik(a)["ok"])
        self.assertEqual(a.status["technik"], GEPRUEFT)
        a.eingabe_setzen("agenten", t.agenten_vorschlag("Spiel", self.ordner))
        r = t.schritt_agenten(a)
        self.assertEqual(a.status["agenten"], GEPRUEFT)
        self.assertIn("$env:AMW_PROJEKT = 'Spiel'", r["startbefehle"]["Spiel1"])
        a.eingabe_setzen("technik", dict(v, kurzsuite="cd x && y"))
        self.assertFalse(t.schritt_technik(a)["ok"])
        self.assertEqual(a.status["technik"], OFFEN)
        pfad = os.path.join(self.ordner, "zustand.json")
        a.speichern(pfad)
        b = ProjektAssistent.laden(pfad)
        self.assertEqual(b.eingaben["agenten"]["fenster"][0]["kennung"], "Spiel1")


class Anwenden(Ordner):
    """Startprofile und Startskript über den Weg aus A1865 – gestartet wird nichts."""

    def setUp(self):
        super().setUp()
        self.con = db.anlegen(os.path.join(self.ordner, "t.db"))
        self.addCleanup(self.con.close)
        with db.schreiben(self.con):
            self.pid = db.einfuegen(self.con, "projekt", name="Spiel", angelegt_utc=db.jetzt())
        self.arbeit = os.path.join(self.ordner, "arbeit")
        os.makedirs(self.arbeit)
        p = mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": os.path.join(self.ordner, "claude-benutzer")})
        p.start()
        self.addCleanup(p.stop)
        self.mensch = kern.ENTWICKLER

    def test_agenten_profile_startbefehle_und_startskript(self):
        werte = {"lead": {"kennung": "SpTL", "arbeitsweise": "chat"},
                 "fenster": [{"kennung": "Sp1", "rolle": "Code", "modell": "sonnet", "denkstufe": "medium", "ordner": self.arbeit,
                              "startsatz": "Du bist Sp1."}]}
        with mock.patch("subprocess.Popen") as popen:
            aus = t.agenten_anwenden(self.con, self.pid, self.mensch, werte)
        popen.assert_not_called()
        self.assertEqual(aus["agenten"], ["SpTL", "Sp1"])
        lead = self.con.execute("SELECT rolle, arbeitsweise FROM agent WHERE kennung = 'SpTL'").fetchone()
        self.assertEqual((lead["rolle"], lead["arbeitsweise"]), ("lead", "chat"))
        sp1 = self.con.execute("SELECT fachgebiet, arbeitsweise FROM agent WHERE kennung = 'Sp1'").fetchone()
        self.assertEqual((sp1["fachgebiet"], sp1["arbeitsweise"]), ("Code", "terminal"))
        p = steuerung.profil(self.con, self.pid, "Sp1")
        self.assertEqual((p["ordner"], p["modell"], p["denkstufe"], p["startsatz"]), (self.arbeit, "sonnet", "medium", "Du bist Sp1."))
        self.assertEqual(list(aus["startbefehle"]), ["Sp1"])                   # der Lead im Chat: kein Startbefehl
        neu = aus["startbefehle"]["Sp1"]["powershell"]["neu"]
        self.assertIn("--session-id", neu)
        self.assertIn("--model sonnet", neu)
        self.assertIsNone(aus["startbefehle"]["Sp1"]["powershell"]["fortsetzen"])
        self.assertIn("rem --- Sp1 ---", aus["startskript"])
        self.assertNotIn("SpTL", aus["startskript"])
        self.assertFalse(self.con.execute("SELECT 1 FROM plan_ereignis WHERE art = ?", (steuerung.START_EREIGNIS,)).fetchone())

    def test_zweimal_anwenden_legt_nicht_doppelt_an(self):
        werte = {"lead": {"kennung": "SpTL", "arbeitsweise": "chat"},
                 "fenster": [{"kennung": "Sp1", "rolle": "Code", "ordner": self.arbeit}]}
        t.agenten_anwenden(self.con, self.pid, self.mensch, werte, skript=False)
        werte["fenster"][0]["denkstufe"] = "max"
        aus = t.agenten_anwenden(self.con, self.pid, self.mensch, werte, skript=False)
        self.assertIsNone(aus["startskript"])
        self.assertEqual(self.con.execute("SELECT count(*) FROM agent WHERE projekt_id = ?", (self.pid,)).fetchone()[0], 2)
        self.assertEqual(steuerung.profil(self.con, self.pid, "Sp1")["denkstufe"], "max")

    def test_ungueltige_auswahl_schreibt_nichts(self):
        with self.assertRaisesRegex(kern.AmwFehler, "Agenten:"):
            t.agenten_anwenden(self.con, self.pid, self.mensch, {"fenster": [{"kennung": "Sp1", "ordner": self.arbeit}]})
        self.assertEqual(self.con.execute("SELECT count(*) FROM agent").fetchone()[0], 0)

    def test_headless_plaetze_ueber_die_projekt_einstellungen(self):
        wurzel = os.path.join(self.ordner, "plaetze")
        werte = {"lead": {"kennung": "SpTL", "arbeitsweise": "chat"}, "headless": {"plaetze": 2, "platz_wurzel": wurzel}}
        t.agenten_anwenden(self.con, self.pid, self.mensch, werte)
        e = json.loads(self.con.execute("SELECT einstellungen FROM projekt WHERE id = ?", (self.pid,)).fetchone()[0])
        self.assertEqual((e["plaetze"], e["platz_wurzel"]), (2, wurzel))

    def test_technik_in_die_projekt_einstellungen(self):
        werte = {"sprache": "Python", "sprachpruefung": "pyright", "abnahme_befehl": "python -m unittest tests.test_a",
                 "kurzsuite": "python -m unittest tests.test_kurz", "zeitlimit_min": 7, "sperrmuster": ["src/sicher/*"],
                 "umgebung": {"variablen": ["JAVA_HOME"]}}
        kern.agent_neu(self.con, self.pid, "SpTL", rolle="lead")
        aus = t.technik_anwenden(self.con, self.pid, "SpTL", werte)
        self.assertEqual(aus["abnahme_befehl"], "python -m unittest tests.test_a")
        e = json.loads(self.con.execute("SELECT einstellungen FROM projekt WHERE id = ?", (self.pid,)).fetchone()[0])
        self.assertEqual((e["regression_befehl"], e["abnahme_frist_min"], e["sprachpruefung"], e["sperrmuster"], e["arbeiter_umgebung"]),
                         ("python -m unittest tests.test_kurz", 7, "pyright", ["src/sicher/*"], {"variablen": ["JAVA_HOME"]}))
        with self.assertRaisesRegex(kern.AmwFehler, "Technik:"):
            t.technik_anwenden(self.con, self.pid, "SpTL", dict(werte, kurzsuite="a && b"))


class Sperrliste(unittest.TestCase):
    def test_modul_ohne_rechte_merkmale(self):
        """Das Modul vergibt keine Rechte selbst (P274): keine Merkmale, die test_sperrliste als Rechte-Modul zählt."""
        pfad = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "amw", "projekt_assistent_technik.py")
        with open(pfad, encoding="utf-8") as f:
            self.assertIsNone(re.search(r"ist_lead|ENTWICKLER|\bkanal\b|KANAL|token|settings\.local", f.read()))


if __name__ == "__main__":
    unittest.main()
