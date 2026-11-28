import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import os
import shutil
import sqlite3
import tempfile
import unittest

from amw import projekt_assistent_grunddaten as g
from amw.projekt_assistent import GEPRUEFT, OFFEN, AssistentFehler, ProjektAssistent

GUT = {"name": "Mein Projekt", "kennung": "mein-projekt", "beschreibung": "Ein Test.", "sprache": "de"}


class GrunddatenTest(unittest.TestCase):
    def test_gueltig(self):
        erg = g.grunddaten_pruefen(GUT)
        self.assertTrue(erg["ok"], erg["fehler"])
        self.assertEqual(erg["werte"]["kennung"], "mein-projekt")

    def test_name_pflicht_und_laenge(self):
        self.assertIn("name", g.grunddaten_pruefen({**GUT, "name": "  "})["fehler"])
        self.assertIn("name", g.grunddaten_pruefen({**GUT, "name": "x" * 81})["fehler"])
        self.assertIn("name", g.grunddaten_pruefen({**GUT, "name": "a\nb"})["fehler"])

    def test_kennung_zeichen(self):
        for schlecht in ("Mein", "mein projekt", "1abc", "abc-", "a--b", "a", "ab_c", "ä-b",
                         "x" * 41, "con", "lpt1", "demo-arbeit"):
            with self.subTest(kennung=schlecht):
                self.assertIn("kennung", g.grunddaten_pruefen({**GUT, "kennung": schlecht})["fehler"])
        for gut in ("ab", "demo-2", "a1-b2-c3"):
            with self.subTest(kennung=gut):
                self.assertTrue(g.grunddaten_pruefen({**GUT, "kennung": gut})["ok"])

    def test_kennung_eindeutig(self):
        erg = g.grunddaten_pruefen(GUT, vorhandene={"Mein-Projekt"})
        self.assertIn("schon", erg["fehler"]["kennung"])

    def test_vorhandene_aus_datenbank(self):
        con = sqlite3.connect(":memory:")
        con.execute("CREATE TABLE projekt (id INTEGER PRIMARY KEY, name TEXT UNIQUE)")
        con.execute("INSERT INTO projekt (name) VALUES ('mein-projekt')")
        self.assertEqual(g.vorhandene_kennungen(con), {"mein-projekt"})
        self.assertFalse(g.grunddaten_pruefen(GUT, g.vorhandene_kennungen(con))["ok"])

    def test_kennung_aus_name(self):
        self.assertEqual(g.kennung_vorschlagen("Größte Übung 2"), "groesste-uebung-2")
        erg = g.grunddaten_pruefen({**GUT, "kennung": ""})
        self.assertTrue(erg["ok"])
        self.assertEqual(erg["werte"]["kennung"], "mein-projekt")

    def test_beschreibung(self):
        self.assertTrue(g.grunddaten_pruefen({**GUT, "beschreibung": None})["ok"])
        self.assertIn("beschreibung", g.grunddaten_pruefen({**GUT, "beschreibung": "x" * 2001})["fehler"])
        self.assertIn("beschreibung", g.grunddaten_pruefen({**GUT, "beschreibung": 5})["fehler"])
        self.assertTrue(g.grunddaten_pruefen({**GUT, "beschreibung": "Zeile 1\nZeile 2"})["ok"])

    def test_sprache(self):
        self.assertTrue(g.grunddaten_pruefen({**GUT, "sprache": "EN"})["ok"])
        for s in ("fr", "", None):
            self.assertIn("sprache", g.grunddaten_pruefen({**GUT, "sprache": s})["fehler"])

    def test_schritt_setzt_status(self):
        a = ProjektAssistent()
        self.assertFalse(g.schritt_grunddaten(a, {**GUT, "sprache": "xx"})["ok"])
        self.assertEqual(a.status["grunddaten"], OFFEN)
        self.assertTrue(g.schritt_grunddaten(a, GUT)["ok"])
        self.assertEqual(a.status["grunddaten"], GEPRUEFT)
        self.assertEqual(a.eingaben["grunddaten"]["kennung"], "mein-projekt")
        self.assertEqual(a.weiter(), 2)


class OrdnerTest(unittest.TestCase):
    def setUp(self):
        self.basis = tempfile.mkdtemp(prefix="amw-a2202-")
        self.addCleanup(shutil.rmtree, self.basis, True)

    def test_vorschlag_muster(self):
        v = g.ordner_vorschlagen("demo", self.basis, agenten=["Entwickler"], headless_plaetze=2)
        self.assertEqual(v["projekt"], os.path.join(self.basis, "demo"))
        stamm = os.path.join(self.basis, "demo-arbeit")
        self.assertEqual(v["arbeit_stamm"], stamm)
        self.assertEqual(v["arbeit"], {"entwickler": os.path.join(stamm, "entwickler"),
                                       "platz1": os.path.join(stamm, "platz1"),
                                       "platz2": os.path.join(stamm, "platz2")})
        for p in v["arbeit"].values():
            self.assertFalse(p.startswith(v["projekt"] + os.sep))

    def test_vorschlag_ungueltig(self):
        with self.assertRaises(AssistentFehler):
            g.ordner_vorschlagen("Böse Kennung", self.basis)
        with self.assertRaises(AssistentFehler):
            g.ordner_vorschlagen("demo", self.basis, agenten=["a b", "a-b"])
        with self.assertRaises(AssistentFehler):
            g.ordner_vorschlagen("demo", self.basis, headless_plaetze=-1)

    def test_pruefen_und_anlegen(self):
        v = g.ordner_vorschlagen("demo", self.basis, agenten=["lead"], headless_plaetze=1)
        erg = g.ordner_pruefen(v, min_frei=1)
        self.assertTrue(erg["ok"], erg["fehler"])
        self.assertTrue(erg["frei"])
        angelegt = g.ordner_anlegen(v, min_frei=1)
        for p in [v["projekt"], v["arbeit_stamm"], *v["arbeit"].values()]:
            self.assertTrue(os.path.isdir(p))
            self.assertIn(p, angelegt)
        self.assertEqual([n for n in os.listdir(self.basis) if n.startswith(".")], [])

    def test_zu_wenig_platz(self):
        v = g.ordner_vorschlagen("demo", self.basis, headless_plaetze=1)
        erg = g.ordner_pruefen(v, min_frei=10, platz=lambda p: 5)
        self.assertFalse(erg["ok"])
        self.assertTrue(any("freier Platz" in f for f in erg["fehler"]))
        with self.assertRaises(g.OrdnerFehler):
            g.ordner_anlegen(v, min_frei=10, platz=lambda p: 5)
        self.assertFalse(os.path.exists(v["projekt"]))

    def test_kein_schreibrecht(self):
        v = g.ordner_vorschlagen("demo", self.basis, headless_plaetze=1)
        erg = g.ordner_pruefen(v, min_frei=1, schreibbar=lambda p: False)
        self.assertFalse(erg["ok"])
        self.assertTrue(any("Schreibrecht" in f for f in erg["fehler"]))
        with self.assertRaises(g.OrdnerFehler):
            g.ordner_anlegen(v, min_frei=1, schreibbar=lambda p: False)
        self.assertFalse(os.path.exists(v["arbeit_stamm"]))

    def test_schreibprobe_echt(self):
        self.assertTrue(g._schreibbar(self.basis))
        self.assertFalse(g._schreibbar(os.path.join(self.basis, "gibt-es-nicht")))

    def test_nicht_getrennt(self):
        v = g.ordner_vorschlagen("demo", self.basis, headless_plaetze=1)
        v["arbeit"]["platz1"] = os.path.join(v["projekt"], "platz1")
        erg = g.ordner_pruefen(v, min_frei=1)
        self.assertFalse(erg["ok"])
        self.assertTrue(any("getrennt" in f for f in erg["fehler"]))

    def test_vorhanden_nicht_leer_oder_datei(self):
        v = g.ordner_vorschlagen("demo", self.basis)
        os.makedirs(v["projekt"])
        self.assertTrue(g.ordner_pruefen(v, min_frei=1)["ok"])   # leer: darf bleiben
        open(os.path.join(v["projekt"], "x.txt"), "w").close()
        self.assertFalse(g.ordner_pruefen(v, min_frei=1)["ok"])
        v2 = g.ordner_vorschlagen("andere", self.basis)
        open(v2["projekt"], "w").close()
        self.assertTrue(any("Datei" in f for f in g.ordner_pruefen(v2, min_frei=1)["fehler"]))

    def test_schritt_ordner(self):
        a = ProjektAssistent()
        with self.assertRaises(AssistentFehler):
            g.schritt_ordner(a, self.basis)
        g.schritt_grunddaten(a, GUT)
        erg = g.schritt_ordner(a, self.basis, agenten=["lead"], headless_plaetze=2, min_frei=1, platz=lambda p: 0)
        self.assertEqual(erg["status"], OFFEN)
        self.assertEqual(erg["angelegt"], [])
        erg = g.schritt_ordner(a, self.basis, agenten=["lead"], headless_plaetze=2, min_frei=1)
        self.assertEqual(erg["status"], GEPRUEFT)
        self.assertTrue(os.path.isdir(os.path.join(self.basis, "mein-projekt-arbeit", "platz2")))
        self.assertTrue(a.eingaben["ordner"]["angelegt"])
        pfad = os.path.join(self.basis, "zustand.json")
        a.speichern(pfad)
        b = ProjektAssistent.laden(pfad)
        self.assertEqual(b.status["ordner"], GEPRUEFT)
        self.assertEqual(b.eingaben["ordner"]["vorschlag"]["projekt"], os.path.join(self.basis, "mein-projekt"))


if __name__ == "__main__":
    unittest.main()
