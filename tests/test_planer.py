"""K4 / A1940 (Vorbereitung, #30112): Grobplanung aus Themen – Schema des Planer-Ergebnisses, Prüfung mit allen Funden,
Entwurf eintragen (Auftrag an den Lead), Übernehmen erst mit Ja: Meilensteine, Pakete mit Größe/Art/Ausführung/Modell,
Abnahme-Befehl, Abhängigkeiten, Verweis aufs Thema; „nichts zu bauen“ mit Grund. Feste Planer-Ergebnisse, kein echter Lauf."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import copy
import json
import os
import tempfile
import unittest
from unittest import mock

from amw import db, kern, planer, planung, themen
from tests import mit_thema

ERGEBNIS = {
    "meilensteine": [{"schluessel": "M1", "titel": "Anmelden online", "endet_mit": "vorfuehrung"}],
    "pakete": [
        {"schluessel": "P1", "meilenstein": "M1", "titel": "Anmeldung mit Firmen-Konto", "auftrag": "SSO-Anmeldung bauen.",
         "groesse": "m", "art": "sicherheit", "ausfuehrung": "agent", "interaktiv_grund": "gesperrter Bereich", "fertig_quelle": "release"},
        {"schluessel": "P2", "meilenstein": "M1", "titel": "Tests für die Anmeldung", "auftrag": "Tests ergänzen.",
         "groesse": "S", "art": "mechanisch", "ausfuehrung": "p", "modell": "sonnet", "effort": "medium", "fertig_quelle": "commit",
         "nach": ["P1"], "abnahme_befehl": "python -m unittest tests.test_anmeldung", "bereiche": "tests/test_anmeldung.py",
         "pakettyp": "test-schreiben"},
    ]}


class Grund(unittest.TestCase):
    def setUp(self):
        self.ordner = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.ordner.cleanup)
        u = mock.patch.dict(os.environ, {"AMW_DB": os.path.join(self.ordner.name, "amw.db")})
        u.start()
        self.addCleanup(u.stop)
        self.con = db.anlegen(os.environ["AMW_DB"])
        self.addCleanup(self.con.close)
        with db.schreiben(self.con):
            self.pid = db.einfuegen(self.con, "projekt", name="Produkt", angelegt_utc=db.jetzt())
        kern.agent_neu(self.con, self.pid, "TL", rolle="lead")
        kern.agent_neu(self.con, self.pid, "CC1")
        self.tid = themen.neu(self.con, self.pid, "TL", "Anmeldung", pfleger="CC1")
        themen.pflegen(self.con, self.pid, "CC1", self.tid, "Wer die Online-Seite öffnet, meldet sich mit dem Firmen-Konto an.")

    def post(self, an):
        return [(r["art"], r["kurz"]) for r in self.con.execute(
            "SELECT n.art, n.kurz FROM nachricht n JOIN empfang e ON e.nachricht_id = n.id WHERE e.agent = ? AND n.von = 'AMW'"
            " ORDER BY n.id", (an,))]

    def funde(self, daten):
        with self.assertRaises(planer.PlanFehler) as f:
            planer.pruefen(daten, self.con, self.pid)
        return f.exception.fehler


class Schema(Grund):
    def test_gueltig_und_vereinheitlicht(self):
        e = planer.pruefen(json.dumps(ERGEBNIS), self.con, self.pid)                     # auch als JSON-Text
        self.assertFalse(e["nichts_zu_bauen"])
        self.assertEqual([p["groesse"] for p in e["pakete"]], ["M", "S"])                 # Größe groß geschrieben
        self.assertEqual(e["pakete"][0]["modell"], None)
        self.assertEqual(e["pakete"][1]["nach"], ["P1"])

    def test_alle_funde_auf_einmal(self):
        d = copy.deepcopy(ERGEBNIS)
        d["pakete"][0].update(groesse="riesig", art="malen", fertig_quelle="irgendwann", meilenstein="M9")
        d["pakete"][1].update(ausfuehrung="p", abnahme_befehl=None, nach=["P1", "P7"])
        d["extra"] = 1
        f = self.funde(d)
        for teil in ("unbekannte Felder: extra", "groesse „riesig“", "art „malen“", "fertig_quelle „irgendwann“",
                     "Meilenstein „M9“", "p-Paket braucht einen Abnahme-Befehl", "nach „P7“"):
            self.assertTrue(any(teil in x for x in f), (teil, f))

    def test_meilenstein_ohne_pakete(self):
        d = copy.deepcopy(ERGEBNIS)
        d["meilensteine"].append({"schluessel": "M2", "titel": "Leer", "endet_mit": "bericht"})
        self.assertIn("neue Meilensteine ohne Pakete: M2", self.funde(d))
        d["meilensteine"][1].update(ziel="Freitext", endet_mit="feier")                     # TH164: kein Freitext, Vorführung|Bericht
        f = self.funde(d)
        self.assertTrue(any("ziel/abnahme nicht als Text" in x for x in f) and any("endet_mit „feier“" in x for x in f), f)

    def test_kreis_und_selbst(self):
        d = copy.deepcopy(ERGEBNIS)
        d["pakete"][0]["nach"] = ["P2"]
        self.assertTrue(any("im Kreis: P1 → P2 → P1" in x or "im Kreis: P2 → P1 → P2" in x for x in self.funde(d)))
        d["pakete"][0]["nach"] = ["P1"]
        self.assertTrue(any("hängt von sich selbst ab" in x for x in self.funde(d)))

    def test_verweise_ins_projekt(self):
        d = copy.deepcopy(ERGEBNIS)
        d["pakete"][0]["nach"] = ["A999"]
        d["meilensteine"].append({"schluessel": "M2", "bestehend": 7})
        f = self.funde(d)
        self.assertTrue(any("nach A999 – die Aufgabe gibt es im Projekt nicht" in x for x in f))
        self.assertTrue(any("Meilenstein 7 gibt es im Projekt nicht" in x for x in f))

    def test_a1976_schon_gebaut_oberflaeche_und_nur_offene_meilensteine(self):
        """Ein Vorschlag, der einem fertigen Paket desselben Themas gleicht → „schon gebaut: A…“; Oberfläche nie als p;
        „bestehend“ nur ein offener Meilenstein. Ähnliche Pakete anderer Themen oder offene stören nicht."""
        gebaut = kern.aufgabe_neu(self.con, self.pid, "TL", "Release-Modus je Projekt einstellbar (gesammelt/sofort)", "CC1")
        offen = kern.aufgabe_neu(self.con, self.pid, "TL", "Anmeldung mit dem Firmen-Konto", "CC1")
        anderes = themen.neu(self.con, self.pid, "TL", "Betrieb", pfleger="CC1")
        fremd = kern.aufgabe_neu(self.con, self.pid, "TL", "Tests für die Anmeldung", "CC1")
        themen.verweise_setzen(self.con, self.pid, "TL", gebaut, [f"TH{self.tid}"])
        themen.verweise_setzen(self.con, self.pid, "TL", offen, [f"TH{self.tid}"])
        themen.verweise_setzen(self.con, self.pid, "TL", fremd, [f"TH{anderes}"])
        with db.schreiben(self.con):
            self.con.execute("UPDATE aufgabe SET status = 'fertig', beleg = 'abc1234' WHERE id IN (?, ?)", (gebaut, fremd))
        fertig = mit_thema.bogen_neu(self.con, self.pid, "TL", "Alt")
        planung.bogen_status(self.con, self.pid, kern.ENTWICKLER, fertig, "fertig")
        d = copy.deepcopy(ERGEBNIS)
        d["pakete"].append({**ERGEBNIS["pakete"][0], "schluessel": "P3", "titel": "Release-Modus je Projekt"})
        d["pakete"].append({**ERGEBNIS["pakete"][1], "schluessel": "P4", "titel": "Knopf auf der Seite", "art": "oberflaeche", "nach": []})
        d["meilensteine"].append({"schluessel": "M2", "bestehend": planung.bogen_zeile(self.con, self.pid, fertig)["nr"]})
        self.assertEqual(planer.pruefen(copy.deepcopy(ERGEBNIS), self.con, self.pid, self.tid)["pakete"][0]["titel"],
                         "Anmeldung mit Firmen-Konto")                    # offen verknüpft / fertig in anderem Thema: kein Fund
        with self.assertRaises(planer.PlanFehler) as f:
            planer.pruefen(d, self.con, self.pid, self.tid)
        funde = f.exception.fehler
        self.assertIn(f"Paket P3: schon gebaut: A{gebaut} „Release-Modus je Projekt einstellbar (gesammelt/sofort)“", funde)
        self.assertEqual([x for x in funde if "schon gebaut" in x and "P3" not in x], [])
        self.assertTrue(any("Paket P4: ein Oberflächen-Paket nie als p" in x for x in funde), funde)
        self.assertTrue(any("ist fertig – „bestehend“ nur ein offener Meilenstein" in x for x in funde), funde)

    def test_a1976_aehnlich(self):
        for a, b in (("Release-Modus je Projekt", "Release-Modus je Projekt einstellbar"),
                     ("Disponent über Projekte", "Disponent über alle Projekte hinweg"),
                     ("Anmeldung mit Firmen-Konto", "Anmeldung mit Firmenkonto")):
            self.assertTrue(planer.aehnlich(a, b), (a, b))
        for a, b in (("Login-Maske", "Release-Modus je Projekt"), ("Tests für die Anmeldung", "Anmeldung mit Firmen-Konto"),
                     ("Seite", "Seite drucken und teilen"), ("", "x")):
            self.assertFalse(planer.aehnlich(a, b), (a, b))

    def test_nichts_zu_bauen(self):
        self.assertEqual(planer.pruefen({"nichts_zu_bauen": True, "grund": "Nur ein Begriff, schon erfüllt."}),
                         {"nichts_zu_bauen": True, "grund": "Nur ein Begriff, schon erfüllt."})
        self.assertTrue(any("grund fehlt" in x for x in self.funde({"nichts_zu_bauen": True})))
        self.assertTrue(any("aber Meilensteine oder Pakete" in x for x in self.funde({"nichts_zu_bauen": True, "grund": "x",
                                                                                      "pakete": ERGEBNIS["pakete"]})))

    def test_kein_json(self):
        self.assertTrue(self.funde("{kaputt")[0].startswith("kein JSON"))


class GesperrtWirdAgent(Grund):
    """A2591 (Befund TL, dreimal am 06.12.): Ein vorgeschlagenes p-Paket mit gesperrten Pfaden stellt die AMW selbst auf agent mit
    interaktiv_grund „gesperrter Bereich: <Pfade>“ um (Hinweis im Entwurf), statt den ganzen Entwurf abzulehnen – gilt für Grob-,
    Delta- und Feinplan/Nacharbeit (alle über planer.pruefen)."""

    def plan(self, bereiche, abnahme: str | None = "python -m unittest tests.test_dienst"):
        d = copy.deepcopy(ERGEBNIS)
        d["pakete"][1].update(bereiche=bereiche, abnahme_befehl=abnahme, pakettyp=None)
        return d

    def test_umgestellt_mit_grund_und_im_entwurf_sichtbar(self):
        e = planer.pruefen(self.plan("amw/dienst.py, amw/betrieb_kette.py, amw/buendel.py, amw/zurueckrollen.py, tests/test_kern.py"), self.con, self.pid)
        p2 = e["pakete"][1]
        self.assertEqual(p2["ausfuehrung"], "agent")
        self.assertEqual(p2["interaktiv_grund"], "gesperrter Bereich: amw/dienst.py, amw/betrieb_kette.py, amw/buendel.py (+1)"
                                                 " – von der AMW auf agent umgestellt")
        text = planer.zusammenfassung(e)
        self.assertIn("Interaktiv, Grund: gesperrter Bereich: amw/dienst.py", text)

    def test_ohne_abnahme_befehl_kein_p_fund_mehr(self):
        p2 = planer.pruefen(self.plan("amw/dienst.py", abnahme=None), self.con, self.pid)["pakete"][1]
        self.assertEqual(p2["ausfuehrung"], "agent")                                       # p-Regeln gelten für agent nicht

    def test_tests_allein_bleiben_p(self):
        p2 = planer.pruefen(self.plan("tests/test_anmeldung.py"), self.con, self.pid)["pakete"][1]
        self.assertEqual((p2["ausfuehrung"], p2["pakettyp"]), ("p", "test-schreiben"))


class Tagesgrenze(Grund):
    def test_a1970_einstellung(self):
        kern.projekt_einstellen(self.con, self.pid, "TL", planer_tagesgrenze_usd="2,5")
        self.assertEqual(planer.tagesgrenze(self.con, self.pid), 2.5)
        for falsch in ("viel", "-1", "5000"):
            with self.assertRaises(kern.AmwFehler):
                kern.projekt_einstellen(self.con, self.pid, "TL", planer_tagesgrenze_usd=falsch)
        with self.assertRaises(kern.AmwFehler):
            kern.projekt_einstellen(self.con, self.pid, "CC1", planer_tagesgrenze_usd="9")          # nur Lead oder Mensch
        kern.projekt_einstellen(self.con, self.pid, kern.ENTWICKLER, planer_tagesgrenze_usd="")     # leer = Vorgabe
        self.assertEqual(planer.tagesgrenze(self.con, self.pid), planer.TAGESGRENZE_USD)

    def test_json_aus_text(self):
        self.assertEqual(json.loads(planer.json_aus_text("```json\n{\"a\": 1}\n```")), {"a": 1})
        self.assertEqual(planer.json_aus_text("kein JSON"), "kein JSON")


class OhnePlanerJeThema(Grund):
    """A2950 (KR28): den Planer je Thema und den Delta-Weg gibt es nicht mehr – keine Befehle, keine Funktionen, keine Module."""

    def test_funktionen_weg(self):
        for name in ("anstossen", "uebernehmen", "_anlegen", "nachholen", "stille_themen", "plan_zustand", "neues_projekt", "laeuft",
                     "einstellung", "entwurf_eintragen", "letzter_entwurf", "ausfuehren", "planen", "STARTER", "_wartet"):
            self.assertFalse(hasattr(planer, name), name)
        for name in ("pruefen", "reihenfolge", "zusammenfassung", "tagesgrenze", "heute_usd", "weiter_heute", "wartende", "json_aus_text"):
            self.assertTrue(hasattr(planer, name), name)

    def test_module_weg(self):
        import importlib.util
        for m in ("planer_delta", "delta_start", "delta_halt", "entwurf_warten", "leitstand_konzeptaenderung"):
            self.assertIsNone(importlib.util.find_spec(f"amw.{m}"), m)

    def test_befehle_weg(self):
        from amw import cli
        import contextlib
        import io
        for aktion in ("planen", "plan", "plan-ja", "entwurf-warten", "entwurf-weiter"):
            fehler = io.StringIO()
            with contextlib.redirect_stderr(fehler), self.assertRaises(SystemExit):
                cli.main(["thema", aktion, f"TH{self.tid}", "--projekt", "Produkt", "--von", "TL"])
            self.assertIn("invalid choice", fehler.getvalue())

    def test_einstellung_themen_planer_weg(self):
        with self.assertRaises(kern.AmwFehler):
            kern.projekt_einstellen(self.con, self.pid, "TL", themen_planer="sonnet")

    def test_hilfe_und_automatismen_ohne_alten_weg(self):
        """P2062: Hilfe (auch online gebaut), Automatismen und der Quelltext des Planers beschreiben den entfernten Weg nicht mehr."""
        import inspect
        wurzel = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        alt = ("amw thema planen", "plan-ja TH", "amw thema plan TH", "entwurf-warten", "entwurf-weiter", "themen_planer",
               "Planer je Thema", "Delta-Planer", "topic's plan", "Plan eines Themas")
        for datei in ("doc/automatismen.md", "doc/hilfe/themen.md", "doc/hilfe/en/themen.md", "web/hilfe/themen.de.json",
                      "web/hilfe/themen.en.json"):
            s = open(os.path.join(wurzel, datei), encoding="utf-8").read()
            for w in alt:
                self.assertNotIn(w, s, (datei, w))
        quelle = inspect.getsource(planer)
        self.assertNotIn("amw thema planen", quelle)
        self.assertNotIn("themen_planer = sonnet", quelle)

    def test_einstieg_nur_grob_fein_abschluss(self):
        with self.assertRaises(SystemExit):
            planer.main(["--projekt-id", str(self.pid), "--thema", str(self.tid), "--fassung", "1"])


if __name__ == "__main__":
    unittest.main()
