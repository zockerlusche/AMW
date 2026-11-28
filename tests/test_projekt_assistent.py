import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import json
import os
import tempfile
import unittest

from amw import projekt_assistent as pa
from amw.projekt_assistent import (GEPRUEFT, OFFEN, UEBERSPRUNGEN, AssistentFehler,
                                   GeheimnisFehler, ProjektAssistent)

# Erfundene Werte, zur Laufzeit zusammengesetzt – kein Schlüsselmuster im Quelltext.
FALSCH_ANTHROPIC = "sk-" + "ant-api03-" + "x" * 40
FALSCH_GITHUB = "gh" + "p_" + "x" * 36
FALSCH_PRIVAT = "-----BEGIN " + "OPENSSH PRIVATE KEY-----\nabc\n"


class SchritteTest(unittest.TestCase):
    def test_zehn_schritte_nach_plan(self):
        self.assertEqual(
            [n for _, n, _ in pa.SCHRITTE],
            ["grunddaten", "ordner", "git", "technik", "agenten", "regeln",
             "rang_kosten", "zugang", "benutzer_rechte", "abschluss"])
        self.assertEqual([nr for nr, _, _ in pa.SCHRITTE], list(range(1, 11)))
        phasen = {n: p for _, n, p in pa.SCHRITTE}
        self.assertEqual(phasen["grunddaten"], "P2")
        self.assertEqual(phasen["ordner"], "P2")
        self.assertEqual(phasen["git"], "P3")
        self.assertEqual(phasen["technik"], "P4")
        self.assertEqual(phasen["agenten"], "P4")
        self.assertEqual(phasen["regeln"], "P5")
        self.assertEqual(phasen["rang_kosten"], "P5")
        self.assertEqual(phasen["benutzer_rechte"], "P5")
        self.assertEqual(phasen["zugang"], "P6")
        self.assertEqual(phasen["abschluss"], "P9")

    def test_start_alles_offen(self):
        a = ProjektAssistent()
        self.assertEqual(a.aktuell, 1)
        self.assertTrue(all(s["status"] == OFFEN for s in a.schritte()))
        self.assertEqual(len(a.schritte()), 10)
        self.assertFalse(a.fertig())


class WeiterTest(unittest.TestCase):
    def test_weiter_erst_nach_pruefung(self):
        a = ProjektAssistent()
        a.eingabe_setzen(1, {"name": "Demo"})
        self.assertFalse(a.kann_weiter())
        with self.assertRaises(AssistentFehler):
            a.weiter()
        self.assertEqual(a.aktuell, 1)
        a.pruefen()
        self.assertTrue(a.kann_weiter())
        self.assertEqual(a.weiter(), 2)

    def test_pruefung_ungueltig_bleibt_offen(self):
        a = ProjektAssistent()
        self.assertEqual(a.pruefen(gueltig=False), OFFEN)
        with self.assertRaises(AssistentFehler):
            a.weiter()

    def test_ueberspringen_erlaubt_weiter(self):
        a = ProjektAssistent()
        self.assertEqual(a.ueberspringen(), UEBERSPRUNGEN)
        self.assertEqual(a.weiter(), 2)

    def test_aendern_setzt_auf_offen(self):
        a = ProjektAssistent()
        a.eingabe_setzen("grunddaten", {"name": "A"})
        a.pruefen()
        a.eingabe_setzen("grunddaten", {"name": "B"})
        self.assertEqual(a.status["grunddaten"], OFFEN)

    def test_ende_und_fertig(self):
        a = ProjektAssistent()
        for _ in range(9):
            a.pruefen()
            a.weiter()
        self.assertEqual(a.aktueller_name, "abschluss")
        a.pruefen()
        self.assertTrue(a.fertig())
        with self.assertRaises(AssistentFehler):
            a.weiter()

    def test_unbekannter_schritt(self):
        a = ProjektAssistent()
        for s in (0, 11, "gibtsnicht", True):
            with self.assertRaises(AssistentFehler):
                a.eingabe_setzen(s, {})


class SpeichernTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.pfad = os.path.join(self.tmp.name, "sub", "assistent.json")

    def tearDown(self):
        self.tmp.cleanup()

    def test_unterbrechen_und_fortsetzen(self):
        a = ProjektAssistent()
        a.eingabe_setzen(1, {"name": "Demo", "ziel": "Test"})
        a.pruefen()
        a.weiter()
        a.eingabe_setzen(2, {"pfad": "F:/demo"})
        a.speichern(self.pfad)

        b = ProjektAssistent.laden(self.pfad)
        self.assertEqual(b.aktuell, 2)
        self.assertEqual(b.status["grunddaten"], GEPRUEFT)
        self.assertEqual(b.status["ordner"], OFFEN)
        self.assertEqual(b.eingaben["grunddaten"], {"name": "Demo", "ziel": "Test"})
        self.assertEqual(b.eingaben["ordner"], {"pfad": "F:/demo"})
        with self.assertRaises(AssistentFehler):
            b.weiter()

    def test_fehlende_oder_kaputte_datei_neu(self):
        self.assertEqual(ProjektAssistent.laden(self.pfad).aktuell, 1)
        os.makedirs(os.path.dirname(self.pfad))
        with open(self.pfad, "w", encoding="utf-8") as f:
            f.write("{kaputt")
        b = ProjektAssistent.laden(self.pfad)
        self.assertEqual(b.aktuell, 1)
        self.assertTrue(all(s == OFFEN for s in b.status.values()))

    def test_unbekannte_werte_beim_laden_ignoriert(self):
        os.makedirs(os.path.dirname(self.pfad))
        with open(self.pfad, "w", encoding="utf-8") as f:
            json.dump({"aktuell": 99, "schritte": [
                {"name": "git", "status": "komisch"},
                {"name": "fremd", "status": GEPRUEFT}]}, f)
        b = ProjektAssistent.laden(self.pfad)
        self.assertEqual(b.aktuell, 1)
        self.assertEqual(b.status["git"], OFFEN)


class KeineSchluesselTest(unittest.TestCase):
    def test_schluesselwerte_abgewiesen(self):
        a = ProjektAssistent()
        for wert in (FALSCH_ANTHROPIC, FALSCH_GITHUB, FALSCH_PRIVAT):
            with self.assertRaises(GeheimnisFehler):
                a.eingabe_setzen("zugang", {"notiz": wert})
            with self.assertRaises(GeheimnisFehler):
                a.eingabe_setzen("zugang", {"liste": [{"x": wert}]})
        self.assertEqual(a.eingaben["zugang"], {})

    def test_geheime_feldnamen_abgewiesen(self):
        a = ProjektAssistent()
        for feld in ("api_key", "token", "passwort", "Schluessel"):
            with self.assertRaises(GeheimnisFehler):
                a.eingabe_setzen("zugang", {feld: "irgendwas"})
        # leer ist erlaubt (z. B. „wird später eingetragen“)
        a.eingabe_setzen("zugang", {"token": ""})

    def test_zustandsdatei_ohne_schluessel(self):
        with tempfile.TemporaryDirectory() as d:
            pfad = os.path.join(d, "assistent.json")
            a = ProjektAssistent()
            a.eingabe_setzen("zugang", {"anbieter": "anthropic", "schluessel_ort": "Umgebung"})
            # wer am Modul vorbei schreibt, wird beim Speichern gestoppt
            a.eingaben["git"] = {"notiz": FALSCH_GITHUB}
            with self.assertRaises(GeheimnisFehler):
                a.speichern(pfad)
            self.assertFalse(os.path.exists(pfad))
            del a.eingaben["git"]["notiz"]
            a.speichern(pfad)
            with open(pfad, encoding="utf-8") as f:
                text = f.read()
            self.assertNotIn("sk-", text)
            self.assertNotIn("PRIVATE KEY", text)

    def test_schluessel_in_datei_beim_laden_verworfen(self):
        with tempfile.TemporaryDirectory() as d:
            pfad = os.path.join(d, "assistent.json")
            with open(pfad, "w", encoding="utf-8") as f:
                json.dump({"aktuell": 1, "schritte": [
                    {"name": "zugang", "status": GEPRUEFT,
                     "eingaben": {"notiz": FALSCH_ANTHROPIC}}]}, f)
            b = ProjektAssistent.laden(pfad)
            self.assertEqual(b.eingaben["zugang"], {})
            self.assertEqual(b.status["zugang"], OFFEN)


if __name__ == "__main__":
    unittest.main()
