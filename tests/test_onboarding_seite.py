"""A2407 (TH177, B2980 Paket 2, Mockup D2814 abgenommen B2987): Onboarding als eigene Seite mit EINEM Fragemuster.

Rückseite ohne Browser:
- frage_stellen: jede Rückfrage mit Titel, Stand, Wahlen (Wort + Folge als Halbsatz, B9), Empfehlung; zu einem Wahl-Feld kommen
  die Wörter aus der Feld-Beschreibung (W2526). Kurze Wörter, keine Großbuchstaben-Sätze (B11/B23).
- Klick auf eine Wahl geht als „n = Wort“ an den Agenten; eine getippte Nummer, die zu den Knöpfen passt, gilt wie der Klick (B21a).
- Im Chat steht nur die Antwort – Planungstext vor einem Werkzeug-Aufruf nicht (B7).
- Team-Vorschlag aus dem Projektnamen (B18b) mit Kennung (B4); Stufe der Seite (B2: ein sichtbarer nächster Schritt).
Ohne Modell: die Attrappe aus test_onboarding_agent ersetzt den SDK-Zug."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import os
import tempfile
import unittest
from unittest import mock

from amw import db, kern
from amw import onboarding_agent as oa
from tests.test_onboarding_agent import Attrappe

FOLGE = [{"wort": "Eigenes Thema TH7", "folge": "wird mitgeplant und gepflegt"},
         {"wort": "Nur aufgelistet", "folge": "bleibt im Ordner, keiner plant es"}]


class Grund(unittest.TestCase):
    r: dict = {}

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
        self.z = oa.neu("bestand")

    def api(self, aktion, daten, attrappe=None):
        a = attrappe or Attrappe()
        with mock.patch.object(oa, "_zug_im_prozess", lambda py, z, text: a.laeufer()(py, z, text)), \
             mock.patch.object(oa, "_sdk_python", lambda con, pid: None):
            return oa.api(self.con, self.pid, "/api/onboarding/" + aktion, {"id": self.z["id"], **daten})

    def frage_stellen(self, **mehr):
        def h(w):
            self.r = w.frage_stellen(**{"titel": "Joker-Modus als eigenes Thema?", "wahlen": FOLGE, "empfehlung": 1,
                                        "stand": {"frage": 1, "offen": 2}, **mehr})
        return Attrappe(h, antwort="Zwei Texte beschreiben den Joker-Modus.")


class FrageStellen(Grund):
    def test_frage_mit_folge_und_empfehlung_steht_unter_der_antwort(self):
        s = self.api("frage", {"text": "sieh dir die Quellen an"}, self.frage_stellen(zitat="2 Texte: Brainstorming"))
        self.assertTrue(self.r["ok"], self.r)
        a = s["verlauf"][-1]["angebot"]
        self.assertEqual(a["art"], "frage")
        self.assertEqual(a["titel"], "Joker-Modus als eigenes Thema?")
        self.assertEqual([(x["wort"], x["folge"]) for x in a["wahlen"]], [(x["wort"], x["folge"]) for x in FOLGE])
        self.assertEqual((a["empfehlung"], a["stand"], a["zitat"]), (1, {"frage": 1, "offen": 2}, "2 Texte: Brainstorming"))

    def test_lehnt_ab_was_nicht_ins_muster_passt(self):
        w = oa.Werkzeuge()
        falsch = [dict(titel="", wahlen=FOLGE),                                                    # Titel fehlt
                  dict(titel="Wie weiter?", wahlen=FOLGE[:1]),                                     # nur eine Wahl
                  dict(titel="Wie weiter?", wahlen=FOLGE * 3),                                     # mehr als fünf
                  dict(titel="Wie weiter?", wahlen=[{"wort": "Ja"}, {"wort": "Nein", "folge": "x"}]),   # B9: Folge fehlt
                  dict(titel="Wie weiter?", wahlen=[{"wort": "DIE BESCHREIBUNG ÜBERNEHMEN", "folge": "x"}, FOLGE[1]]),  # B11
                  dict(titel="Wie weiter?", wahlen=[{"wort": "x" * 41, "folge": "y"}, FOLGE[1]]),   # Wort zu lang
                  dict(titel="Wie weiter?", wahlen=FOLGE, empfehlung=3),                           # Empfehlung ohne Wahl
                  dict(titel="Wie weiter?", wahlen=FOLGE, feld="name")]                            # kein Wahl-Feld
        for f in falsch:
            with self.subTest(f=f):
                r = w.frage_stellen(**f)
                self.assertFalse(r["ok"], r)
                self.assertIsNone(w.angebot)

    def test_ohne_empfehlung_geht_wenn_keine_begruendet_ist(self):
        w = oa.Werkzeuge()
        self.assertTrue(w.frage_stellen("Wie weiter?", FOLGE)["ok"])
        assert w.angebot
        self.assertIsNone(w.angebot["empfehlung"])

    def test_wahl_feld_nimmt_die_woerter_der_beschreibung(self):
        w = oa.Werkzeuge()
        r = w.frage_stellen("Sprache des Projekts?", [{"wort": "egal", "folge": "Themen auf Deutsch"},
                                                       {"wort": "egal", "folge": "Themen auf Englisch"}], 1, feld="sprache")
        self.assertTrue(r["ok"], r)
        b = oa.feld_beschreibung("sprache")
        assert b and w.angebot
        werte = b["werte"]
        self.assertEqual([x["wort"] for x in w.angebot["wahlen"]], [x["wort"]["de"] for x in werte])
        self.assertEqual([x["wert"] for x in w.angebot["wahlen"]], [x["wert"] for x in werte])
        self.assertEqual(w.angebot["wahlen"][1]["folge"], "Themen auf Englisch")
        self.assertFalse(w.frage_stellen("Sprache?", FOLGE + [{"wort": "dritte", "folge": "x"}], feld="sprache")["ok"])

    def test_werkzeug_beim_agenten_und_nicht_beim_co(self):
        self.assertIn("mcp__onboarding__frage_stellen", oa.ERLAUBT)
        self.assertNotIn("mcp__onboarding__frage_stellen", oa.ERLAUBT_CO)
        with open(oa.PROMPT, encoding="utf-8") as f:
            self.assertIn("frage_stellen", f.read())


class Antwort(Grund):
    def test_klick_geht_als_zeile_an_den_agenten(self):
        self.api("frage", {"text": "sieh dir die Quellen an"}, self.frage_stellen())
        weiter = Attrappe(antwort="Gut, nur aufgelistet.")
        s = self.api("antwort", {"wahl": 2}, weiter)
        self.assertEqual(weiter.aufrufe[-1]["text"], "2 = Nur aufgelistet")
        self.assertEqual(s["verlauf"][-2], {**s["verlauf"][-2], "wer": "mensch", "text": "2 = Nur aufgelistet"})

    def test_getippte_nummer_gilt_wie_der_klick(self):
        self.api("frage", {"text": "sieh dir die Quellen an"}, self.frage_stellen())
        weiter = Attrappe(antwort="Gut.")
        self.api("frage", {"text": " 1 "}, weiter)
        self.assertEqual(weiter.aufrufe[-1]["text"], "1 = Eigenes Thema TH7")

    def test_nummer_ohne_passende_knoepfe_bleibt_text(self):
        self.api("frage", {"text": "Hallo"}, Attrappe(antwort="Hallo."))                    # keine Frage offen
        weiter = Attrappe(antwort="?")
        self.api("frage", {"text": "3"}, weiter)
        self.assertEqual(weiter.aufrufe[-1]["text"], "3")
        self.api("frage", {"text": "sieh dir die Quellen an"}, self.frage_stellen())
        self.api("frage", {"text": "7"}, weiter)                                              # passt zu keinem Knopf
        self.assertEqual(weiter.aufrufe[-1]["text"], "7")

    def test_nummer_zur_wahl_eines_felds_setzt_das_feld(self):
        def h(w):
            w.frage_stellen("Sprache des Projekts?", [{"wort": "-", "folge": "Themen auf Deutsch"},
                                                      {"wort": "-", "folge": "Themen auf Englisch"}], 1, feld="sprache")
        self.api("frage", {"text": "Sprache?"}, Attrappe(h, antwort="Welche Sprache?"))
        weiter = Attrappe(antwort="Englisch.")
        s = self.api("frage", {"text": "2"}, weiter)
        self.assertEqual(s["felder"]["sprache"], "en")
        self.assertEqual(weiter.aufrufe[-1]["text"], "2 = Englisch")

    def test_alte_wahl_knoepfe_auch_per_nummer(self):
        self.api("frage", {"text": "Wie steht es?"}, Attrappe(lambda w: w.bedienelement_anbieten("wahl", "lage", "Ein Klick."),
                                                              antwort="\n".join(oa.wahl_zeilen("lage"))))
        weiter = Attrappe(antwort="Ordner?")
        s = self.api("frage", {"text": "1"}, weiter)
        self.assertEqual(s["felder"]["lage"], "neu")
        self.assertEqual(weiter.aufrufe[-1]["text"], oa.wahl_zeilen("lage")[0])

    def test_klick_ohne_offene_frage_wird_abgelehnt(self):
        with self.assertRaises(kern.AmwFehler):
            self.api("antwort", {"wahl": 1})


class NurDieAntwort(unittest.TestCase):
    def test_planungstext_vor_dem_werkzeug_steht_nicht_im_chat(self):
        bloecke = [("text", "Small set; read all texts with a script."), ("werkzeug", "skript_lesend"),
                   ("text", "Ich habe alle 26 Dateien gesichtet."), ("werkzeug", "themen_vorschlagen"),
                   ("text", "Sieben Themen."), ("text", "Frage 1 · noch etwa 2 offen")]
        self.assertEqual(oa.antwort_text(bloecke), "Sieben Themen.\nFrage 1 · noch etwa 2 offen")
        self.assertEqual(oa.antwort_text([("text", "Hallo.")]), "Hallo.")
        self.assertEqual(oa.antwort_text([("text", "Moment."), ("werkzeug", "suchen")]), "Moment.")   # nichts danach: das Letzte


class Team(Grund):
    def test_vorschlag_aus_dem_projektnamen(self):
        self.assertEqual(oa.team_vorschlag("SweepIt3D"), {"kennung": "sweepit3d", "lead": "CCswTL", "agenten": ["CCsw1", "CCsw2"]})
        self.assertEqual(oa.team_vorschlag("Größe Welt")["kennung"], "groesse-welt")
        self.assertEqual(oa.team_vorschlag("Größe Welt")["lead"], "CCgrTL")
        self.assertEqual(oa.team_vorschlag("3D Puzzle")["kennung"], "p3d-puzzle")
        for name in ("SweepIt3D", "Größe Welt", "3D Puzzle", "x"):
            self.assertIsNone(oa.kennung_fehler(oa.team_vorschlag(name)["kennung"]), name)

    def test_sicht_zeigt_vorschlag_bis_zur_bestaetigung(self):
        self.assertIsNone(oa.sicht(self.z)["team"])                                    # ohne Namen kein Vorschlag
        oa.feld_setzen(self.z, "name", "SweepIt3D")
        oa.speichern(self.z)
        t = oa.sicht(oa.laden(self.z["id"]))["team"]
        self.assertEqual((t["lead"], t["bestaetigt"]), ("CCswTL", False))
        s = self.api("team", {"lead": "CCswTL", "agenten": "CCsw1, CCsw2"})
        self.assertEqual(s["team"], {"lead": "CCswTL", "agenten": ["CCsw1", "CCsw2"], "kennung": "sweepit3d", "bestaetigt": True})
        self.assertEqual(s["felder"]["kennung"], "sweepit3d")                          # B4: Vorschlag übernommen

    def test_eigene_namen_und_kennung_werden_geprueft(self):
        oa.feld_setzen(self.z, "name", "SweepIt3D")
        oa.speichern(self.z)
        for daten in ({"lead": "", "agenten": "CC1"}, {"lead": "C C", "agenten": ""}, {"lead": "CCswTL", "agenten": "CCsw1,CCswTL"},
                      {"lead": "CCswTL", "agenten": "CCsw1", "kennung": "Sweep It"}):
            with self.subTest(daten=daten), self.assertRaises(kern.AmwFehler):
                self.api("team", daten)
        s = self.api("team", {"lead": "Chef", "agenten": [], "kennung": "sweep"})
        self.assertEqual((s["team"]["agenten"], s["felder"]["kennung"]), ([], "sweep"))


class Stufe(Grund):
    def test_ein_naechster_schritt_nach_dem_stand(self):
        stufe = lambda: oa.sicht(oa.laden(self.z["id"]))["stufe"]          # noqa: E731
        self.assertEqual(oa.sicht(self.z)["stufen"], list(oa.STUFEN))
        self.assertEqual(stufe(), "ordner")
        oa.ordner_setzen(self.z, self.tmp.name)
        oa.speichern(self.z)
        self.assertEqual(stufe(), "sichtung")
        self.z["themen_vorschlag"] = {"themen": [{"nr": "TH1", "name": "Regeln", "text": "x", "fundstellen": ["a.md"]}]}
        oa.speichern(self.z)
        self.assertEqual(stufe(), "grunddaten")
        for f, w in (("name", "SweepIt3D"), ("projektordner", self.tmp.name)):
            oa.feld_setzen(self.z, f, w)
        oa.speichern(self.z)
        self.assertEqual(stufe(), "team")
        self.api("team", {"lead": "CCswTL", "agenten": "CCsw1"})
        self.assertEqual(stufe(), "anlegen")

    def test_anlegen_nimmt_arbeitsordner_themen_und_auslieferung_mit(self):
        """Das Anlegen im Gespräch gibt /api/projekt/neu dasselbe mit wie früher der Assistent: Arbeitsordner, die Sitzung
        (Themen-Entwurf) und die im Gespräch gewählte Auslieferung – nur, was gesetzt ist."""
        for f, w in (("name", "SweepIt3D"), ("arbeitsordner", "D:/arbeit/sweep"), ("gesamtlauf_befehl", "godot --test")):
            oa.feld_setzen(self.z, f, w)
        a = oa.sicht(self.z)["anlegen"]
        self.assertEqual((a["arbeitsordner"], a["onboarding"], a["gesamtlauf_befehl"]), ("D:/arbeit/sweep", self.z["id"], "godot --test"))
        self.assertNotIn("live_befehl", a)

    def test_leer_beginnt_bei_den_grunddaten(self):
        self.assertEqual(oa.sicht(oa.neu("leer"))["stufe"], "grunddaten")


if __name__ == "__main__":
    unittest.main()
