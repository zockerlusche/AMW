"""A2347 (TH177 F7 P5f, Marcel W2525/W2526): Chat und Maske passen 1:1 zusammen.

Je Schritt eine Feld-Beschreibung (oa.MASKE) als EINZIGE Quelle: Feld, Art, erlaubte Werte mit festen Wörtern, Pflicht,
Hilfesatz, Bedienelement. felder_lesen liefert genau diese Beschreibung; die Ansicht baut Felder und Wahl-Knöpfe daraus.
Das Werkzeug bedienelement_anbieten (Wahl-Knöpfe, Ordner wählen, Feld bestätigen) bietet nur an – geklickt wird vom Menschen,
das Ergebnis geht als Antwort an den Agenten. feld_vorschlagen und bedienelement_anbieten lehnen ab, was die Beschreibung nicht
kennt. Der Skill (Auftrag des Agenten) beschreibt nur die Methode, nie eigene Felder oder Werte."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import os
import re
import tempfile
import unittest
from unittest import mock

from amw import db, kern
from amw import onboarding_agent as oa
from tests.test_onboarding_agent import Attrappe

HIER = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ANSICHT = os.path.join(HIER, "amw", "workbench", "skript", "03-onboarding-ansicht.js")


def lesen(p):
    with open(p, encoding="utf-8") as f:
        return f.read()


class Grund(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        u = mock.patch.dict(os.environ, {"AMW_DB": os.path.join(self.tmp.name, "amw.db")})
        u.start()
        self.addCleanup(u.stop)
        self.con = db.anlegen()
        self.addCleanup(self.con.close)
        with db.schreiben(self.con):
            self.pid = db.einfuegen(self.con, "projekt", name="AMW", angelegt_utc=db.jetzt())
        self.z = oa.neu()

    def frage(self, text, attrappe):
        return oa.frage(self.con, self.pid, self.z["id"], text, attrappe.laeufer())

    def antwort(self, daten, attrappe):
        with mock.patch.object(oa, "_zug_im_prozess", lambda py, z, text: attrappe.laeufer()(py, z, text)), \
             mock.patch.object(oa, "_sdk_python", lambda con, pid: None):
            return oa.api(self.con, self.pid, "/api/onboarding/antwort", {"id": self.z["id"], **daten})


class Beschreibung(Grund):
    def test_eine_beschreibung_je_schritt_mit_allem(self):
        self.assertTrue(oa.MASKE)
        for s in oa.MASKE:
            self.assertTrue(s["schritt"] and s["titel"]["de"] and s["titel"]["en"], s)
            for f in s["felder"]:
                self.assertIn(f["art"], ("text", "wahl", "ordner"), f)
                self.assertIn(f["element"], oa.ELEMENTE, f)
                self.assertIsInstance(f["pflicht"], bool)
                self.assertTrue(f["hilfe"]["de"] and f["hilfe"]["en"], f)
                if f["art"] == "wahl":
                    self.assertGreaterEqual(len(f["werte"]), 2)
                    for w in f["werte"]:
                        self.assertTrue(w["wert"] and w["wort"]["de"] and w["wort"]["en"], w)
        namen = [f["feld"] for s in oa.MASKE for f in s["felder"]]
        self.assertEqual(len(namen), len(set(namen)))                                   # jedes Feld genau einmal
        self.assertEqual(oa.FELDER, tuple(namen))                                       # die Felder kommen nur von hier

    def test_felder_lesen_liefert_genau_diese_beschreibung(self):
        d = oa.Werkzeuge().felder_lesen()
        self.assertIs(d["maske"], oa.MASKE)
        self.assertEqual(set(d["werte"]), set(oa.FELDER))

    def test_ansicht_bekommt_die_beschreibung_und_baut_daraus(self):
        self.assertIs(oa.sicht(self.z)["maske"], oa.MASKE)
        js = lesen(ANSICHT)
        self.assertNotIn("OB_FELDER = [", js)                                          # keine eigene Feldliste mehr
        for f in oa.FELDER:
            self.assertNotIn(f'"{f}"', js, f)                                           # kein Feldname fest im Code
        for s in oa.MASKE:
            for f in s["felder"]:
                for w in f.get("werte", []):
                    self.assertNotIn(w["wort"]["de"], js)                               # keine Wörter fest im Code

    def test_skill_nennt_keine_eigenen_felder_oder_werte(self):
        skill = lesen(oa.PROMPT)
        for s in oa.MASKE:
            for f in s["felder"]:
                for w in f.get("werte", []):
                    self.assertNotIn(w["wort"]["de"], skill)
        self.assertNotRegex(skill, r"(?i)\(Name, Kennung|Kennung `")
        self.assertIn("felder_lesen", skill)
        self.assertIn("bedienelement_anbieten", skill)


class Erreichbar(Grund):
    def test_jedes_feld_der_maske_im_chat_erreichbar(self):
        bestand = os.path.join(self.tmp.name, "bestand")
        os.makedirs(bestand)
        for s in oa.MASKE:
            for f in s["felder"]:
                w = oa.Werkzeuge()
                if f["art"] == "text":
                    r = w.feld_vorschlagen(f["feld"], "sternenfall" if f["feld"] == "kennung" else "Sternenfall")   # Kennung: Regeln aus A2202
                elif f["art"] == "wahl":
                    r = w.bedienelement_anbieten("wahl", f["feld"], "Wie gehen wir vor?")
                else:
                    r = w.bedienelement_anbieten("ordner", f["feld"], "Wähl den Ordner.")
                self.assertTrue(r["ok"], (f["feld"], r))

    def test_wahl_knoepfe_mit_den_woertern_der_beschreibung(self):
        f = oa.feld_beschreibung("lage")
        assert f is not None
        z = self.frage("Hallo", Attrappe(lambda w: w.bedienelement_anbieten("wahl", "lage", "Sag mir kurz, wie es steht.")))
        a = z["verlauf"][-1]["angebot"]
        self.assertEqual((a["art"], a["feld"], a["hinweis"]), ("wahl", "lage", "Sag mir kurz, wie es steht."))
        self.assertNotIn("werte", a)                                                    # Knöpfe baut die Ansicht aus der Beschreibung
        zeilen = oa.wahl_zeilen("lage", "de")
        self.assertEqual(zeilen, [f"{n} = {w['wort']['de']}" for n, w in enumerate(f["werte"], 1)])

    def test_woerter_in_frage_und_knopf_gleich(self):
        r = oa.Werkzeuge().bedienelement_anbieten("wahl", "lage", "Wie steht es?")
        self.assertEqual(r["zeilen"]["de"], oa.wahl_zeilen("lage", "de"))               # der Agent übernimmt genau diese Zeilen
        self.assertEqual(r["zeilen"]["en"], oa.wahl_zeilen("lage", "en"))
        frage = "Wie steht es?\n" + "\n".join(r["zeilen"]["de"])
        z = self.frage("Hallo", Attrappe(lambda w: w.bedienelement_anbieten("wahl", "lage", "Wie steht es?"), antwort=frage))
        self.assertTrue(z["verlauf"][-1]["angebot"]["gleich"])                          # alle Knopf-Wörter stehen in der Frage
        z = self.frage("Nochmal", Attrappe(lambda w: w.bedienelement_anbieten("wahl", "lage", "Wie steht es?"),
                                           antwort="Neu oder schon was da?"))
        self.assertFalse(z["verlauf"][-1]["angebot"]["gleich"])                         # eigene Worte: die Ansicht merkt es


class Ablehnen(Grund):
    def test_erfundener_wert_abgelehnt(self):
        w = oa.Werkzeuge()
        self.assertFalse(w.feld_vorschlagen("lage", "irgendwie")["ok"])                 # nicht unter den erlaubten Werten
        self.assertTrue(w.feld_vorschlagen("lage", "bestand")["ok"])
        self.assertFalse(w.feld_vorschlagen("lead", "TL")["ok"])                        # kein Feld der Maske
        self.assertFalse(w.feld_vorschlagen("kennung", "Sternen Fall")["ok"])           # A2342: Kennung nach ihren Regeln geprüft

    def test_erfundenes_bedienelement_abgelehnt(self):
        w = oa.Werkzeuge()
        for args in (("knopf", "lage", "x"),                                            # unbekannte Art
                     ("wahl", "farbe", "x"),                                            # unbekanntes Feld
                     ("wahl", "name", "x"),                                             # Name ist kein Wahl-Feld
                     ("ordner", "name", "x"),                                           # Name ist kein Ordner-Feld
                     ("bestaetigen", "name", "x")):                                     # kein Vorschlag zum Bestätigen
            r = w.bedienelement_anbieten(*args)
            self.assertFalse(r["ok"], args)
            self.assertTrue(r["fehler"])
        r = w.bedienelement_anbieten("wahl", "lage", "x", werte=["1 = vielleicht", "2 = später"])
        self.assertFalse(r["ok"])                                                       # eigene Knöpfe: nein
        self.assertIn("Beschreibung", r["fehler"])
        self.assertIsNone(w.angebot)

    def test_hinweis_ist_ein_satz(self):
        w = oa.Werkzeuge()
        self.assertFalse(w.bedienelement_anbieten("wahl", "lage", "")["ok"])
        self.assertFalse(w.bedienelement_anbieten("wahl", "lage", "x" * 301)["ok"])

    def test_anbieten_aendert_nichts(self):
        w = oa.Werkzeuge()
        w.feld_vorschlagen("name", "Sternenfall")
        vorher = (dict(w.felder), dict(w.vorschlaege), w.wurzel)
        self.assertTrue(w.bedienelement_anbieten("bestaetigen", "name", "Passt der Name?")["ok"])
        self.assertTrue(w.bedienelement_anbieten("ordner", "projektordner", "Wo soll der Code liegen?")["ok"])
        self.assertEqual((dict(w.felder), dict(w.vorschlaege), w.wurzel), vorher)
        self.assertIn("bedienelement_anbieten", oa.WERKZEUGE)
        self.assertTrue(oa.erlaubt("mcp__onboarding__bedienelement_anbieten"))
        self.assertFalse(oa.erlaubt("mcp__onboarding__bedienelement_klicken"))


class Klick(Grund):
    def test_wahl_klick_geht_als_antwort_an_den_agenten(self):
        self.frage("Hallo", Attrappe(lambda w: w.bedienelement_anbieten("wahl", "lage", "Wie steht es?")))
        a = Attrappe(lambda w: w.bedienelement_anbieten("ordner", "bestandsordner", "Wähl den Ordner mit dem Bestand."))
        z = self.antwort({"feld": "lage", "wert": "bestand"}, a)
        self.assertEqual(z["felder"]["lage"], "bestand")
        self.assertEqual(a.aufrufe[0]["text"], oa.wahl_zeilen("lage", "de")[1])        # „2 = es besteht schon ein Projekt“
        self.assertEqual(z["verlauf"][-2]["text"], a.aufrufe[0]["text"])                # im Chat wie getippt
        self.assertEqual(z["verlauf"][-1]["angebot"]["art"], "ordner")                  # danach: Knopf „Ordner wählen“

    def test_ordner_klick(self):
        bestand = os.path.join(self.tmp.name, "bestand")
        os.makedirs(bestand)
        self.frage("Hallo", Attrappe(lambda w: w.bedienelement_anbieten("ordner", "bestandsordner", "Wähl den Ordner.")))
        a = Attrappe()
        z = self.antwort({"feld": "bestandsordner", "wert": bestand}, a)
        self.assertEqual(z["ordner"], os.path.realpath(bestand))
        self.assertEqual(a.aufrufe[0]["wurzel"], os.path.realpath(bestand))
        self.assertIn(os.path.realpath(bestand), a.aufrufe[0]["text"])
        z = self.antwort({"feld": "projektordner", "wert": bestand}, Attrappe())
        self.assertEqual(z["felder"]["projektordner"], os.path.realpath(bestand))

    def test_bestaetigen_klick_uebernimmt_den_vorschlag(self):
        self.frage("Hallo", Attrappe(lambda w: (w.feld_vorschlagen("name", "Sternenfall"),
                                                w.bedienelement_anbieten("bestaetigen", "name", "Passt der Name?"))))
        self.assertEqual(oa.laden(self.z["id"])["verlauf"][-1]["angebot"]["art"], "bestaetigen")
        a = Attrappe()
        z = self.antwort({"feld": "name", "bestaetigen": True}, a)
        self.assertEqual(z["felder"]["name"], "Sternenfall")
        self.assertEqual(z["vorschlaege"], {})
        self.assertIn("Sternenfall", a.aufrufe[0]["text"])

    def test_klick_ausserhalb_der_beschreibung_abgelehnt(self):
        self.frage("Hallo", Attrappe(lambda w: w.bedienelement_anbieten("wahl", "lage", "Wie steht es?")))
        a = Attrappe()
        for daten in ({"feld": "lage", "wert": "vielleicht"}, {"feld": "lead", "wert": "TL"}, {"feld": "name", "bestaetigen": True}):
            with self.assertRaises(kern.AmwFehler, msg=daten):
                self.antwort(daten, a)
        self.assertEqual(a.aufrufe, [])                                                 # nichts an den Agenten

    def test_freie_antwort_bleibt_moeglich(self):
        self.frage("Hallo", Attrappe(lambda w: w.bedienelement_anbieten("wahl", "lage", "Wie steht es?")))
        z = self.frage("Ich habe schon ein paar Skizzen.", Attrappe())
        self.assertEqual(z["verlauf"][-2]["text"], "Ich habe schon ein paar Skizzen.")
        self.assertNotIn("angebot", z["verlauf"][-1])                                   # das alte Angebot gilt nicht mehr

    def test_neu_mit_weg_setzt_die_lage(self):
        z = oa.api(self.con, self.pid, "/api/onboarding/neu", {"weg": "bestand"})
        self.assertEqual(z["felder"]["lage"], "bestand")
        z = oa.api(self.con, self.pid, "/api/onboarding/neu", {"weg": "leer"})
        self.assertEqual(z["felder"]["lage"], "neu")


class Texte(unittest.TestCase):
    def test_bedienelement_texte_in_beiden_sprachen(self):
        js = lesen(ANSICHT)
        schluessel = set(re.findall(r'\bt\("(ob_[a-z0-9_]+)"', js))
        texte = os.path.join(HIER, "amw", "workbench", "texte")
        for sprache in ("de", "en"):
            alle = "".join(lesen(os.path.join(texte, n)) for n in os.listdir(texte) if n.startswith(sprache))
            for k in sorted(schluessel):
                self.assertIn(f'"{k}"', alle, (sprache, k))


if __name__ == "__main__":
    unittest.main()
