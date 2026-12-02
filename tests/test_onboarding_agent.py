"""A2340 (TH177 F7 ONBOARDING-AGENT): Rückseite des Onboarding-Agenten – Sitzung je Assistent, Verlauf bleibt (auch nach einem
Neustart), Antworten im Chat und Eingaben im Feld füllen denselben Zustand, „?“ je Feld, Kosten je Sitzung, Rechte (der Agent
liest und schlägt vor, schreibt nichts). Ohne Modell: eine Attrappe ersetzt den SDK-Zug (gespraech) bzw. den Prozess (laeufer)."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import inspect
import json
import os
import subprocess
import tempfile
import unittest
from unittest import mock

from amw import db, kern, workbench
from amw import onboarding_agent as oa


class Attrappe:
    """Statt des SDK: führt eine Handlung mit den Werkzeugen aus und merkt sich, womit sie aufgerufen wurde."""
    def __init__(self, handlung=None, antwort="Passt das?", kosten=0.01):
        self.handlung, self.antwort, self.kosten, self.aufrufe = handlung, antwort, kosten, []

    def __call__(self, w, text, modell, effort, sitzung, fortsetzen, cwd, budget):
        self.aufrufe.append({"text": text, "sitzung": sitzung, "fortsetzen": fortsetzen, "felder": dict(w.felder),
                             "wurzel": w.wurzel, "modell": modell, "budget": budget})
        if self.handlung:
            self.handlung(w)
        return {"antwort": self.antwort, "kosten_usd": round(self.kosten * len(self.aufrufe), 4), "sdk_sitzung": sitzung,   # wie das SDK:
                "abgelehnt": [], "fehler": None}                                         # Summe seit Beginn der Sitzung

    def laeufer(self):
        return lambda py, z, text: oa.zug_rechnen({"zustand": z, "text": text}, self)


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


class Felder(Grund):
    def test_vorschlag_landet_im_richtigen_feld_und_wird_erst_mit_klick_uebernommen(self):
        a = Attrappe(lambda w: (w.feld_vorschlagen("name", "Sternenfall", "Titel aus idee.md"),
                                w.feld_vorschlagen("name", "x" * 61)))                 # ungültig: bleibt beim gültigen
        z = self.frage("Schlag mir einen Namen vor.", a)
        self.assertEqual(z["vorschlaege"], {"name": {"wert": "Sternenfall", "grund": "Titel aus idee.md"}})
        self.assertEqual(z["felder"]["name"], "")                                      # nichts selbst eingetragen
        s = oa.api(self.con, self.pid, "/api/onboarding/uebernehmen", {"id": z["id"], "feld": "name"})
        self.assertEqual((s["felder"]["name"], s["vorschlaege"]), ("Sternenfall", {}))

    def test_eingabe_im_feld_gilt_und_der_agent_sieht_sie(self):
        oa.api(self.con, self.pid, "/api/onboarding/feld", {"id": self.z["id"], "feld": "name", "wert": "Sternenfall"})
        a = Attrappe()
        self.frage("Weiter.", a)
        self.assertEqual(a.aufrufe[0]["felder"]["name"], "Sternenfall")
        with self.assertRaisesRegex(kern.AmwFehler, "Unbekanntes Feld"):
            oa.api(self.con, self.pid, "/api/onboarding/feld", {"id": self.z["id"], "feld": "lead", "wert": "x"})
        with self.assertRaisesRegex(kern.AmwFehler, "Schlüssel"):
            oa.api(self.con, self.pid, "/api/onboarding/feld", {"id": self.z["id"], "feld": "beschreibung",
                                                                "wert": "sk-ant-" + "x" * 30})

    def test_fragezeichen_erklaert_genau_dieses_feld(self):
        a = Attrappe(lambda w: w.hilfe("projektordner"))
        z = oa.erklaeren(self.con, self.pid, self.z["id"], "projektordner", a.laeufer())
        self.assertEqual(a.aufrufe[0]["text"], "Was bedeutet das Feld Projektordner?")
        self.assertEqual([v["wer"] for v in z["verlauf"]], ["mensch", "agent"])

    def test_ordner_waehlt_der_mensch(self):
        with self.assertRaisesRegex(kern.AmwFehler, "gibt es nicht"):
            oa.api(self.con, self.pid, "/api/onboarding/ordner", {"id": self.z["id"], "ordner": os.path.join(self.tmp.name, "fehlt")})
        bestand = os.path.join(self.tmp.name, "bestand")
        os.makedirs(bestand)
        oa.api(self.con, self.pid, "/api/onboarding/ordner", {"id": self.z["id"], "ordner": bestand})
        a = Attrappe()
        self.frage("Schau rein.", a)
        self.frage("Und?", a)
        self.assertTrue(a.aufrufe[0]["text"].startswith(f"Ich habe den Ordner mit dem Bestand gewählt: {os.path.realpath(bestand)}"))
        self.assertEqual(a.aufrufe[1]["text"], "Und?")                                 # nur einmal gesagt
        self.assertEqual(a.aufrufe[1]["wurzel"], os.path.realpath(bestand))


class Verlauf(Grund):
    def test_verlauf_und_sdk_sitzung_bleiben_nach_neustart(self):
        a = Attrappe()
        self.frage("Hallo", a)
        oa._SPERREN.clear()                                                            # „Neustart“ des Dienstes
        z = oa.laden(self.z["id"])
        self.assertEqual([v["text"] for v in z["verlauf"]], ["Hallo", "Passt das?"])
        self.assertTrue(z["sdk_sitzung"])
        self.frage("Weiter", a)
        self.assertEqual((a.aufrufe[0]["fortsetzen"], a.aufrufe[1]["fortsetzen"]), (False, True))   # neu, dann fortsetzen
        self.assertEqual(a.aufrufe[1]["sitzung"], a.aufrufe[0]["sitzung"])
        self.assertEqual(oa.api(self.con, self.pid, "/api/onboarding/zeigen", {"id": self.z["id"]})["verlauf"][-1]["text"], "Passt das?")

    def test_fehler_steht_im_verlauf_vorschlaege_bleiben(self):
        self.frage("a", Attrappe(lambda w: w.feld_vorschlagen("name", "Sternenfall")))
        z = oa.frage(self.con, self.pid, self.z["id"], "b", lambda py, z, text: {"fehler": "Der Agent hat nicht geantwortet"})
        self.assertEqual(z["verlauf"][-1], {**z["verlauf"][-1], "wer": "amw", "text": "Der Agent hat nicht geantwortet"})
        self.assertEqual(z["vorschlaege"]["name"]["wert"], "Sternenfall")

    def test_kosten_je_sitzung_und_grenze(self):
        a = Attrappe(kosten=0.014)
        self.frage("1", a)
        z = self.frage("2", a)
        self.assertEqual(oa.sicht(z)["kosten_usd"], 0.028)
        self.assertEqual([v.get("kosten_usd") for v in z["verlauf"] if v["wer"] == "agent"], [0.014, 0.014])   # je Zug, nicht die Summe
        self.assertAlmostEqual(a.aufrufe[1]["budget"], oa.SITZUNG_GRENZE_USD, places=6)   # Attrappe: Vorgabe ohne Prozess
        z["kosten_usd"] = oa.SITZUNG_GRENZE_USD
        oa.speichern(z)
        with self.assertRaisesRegex(kern.AmwFehler, "Grenze"):
            self.frage("3", a)

    def test_ein_zug_zur_zeit(self):
        import threading
        oa._SPERREN[self.z["id"]] = threading.Lock()
        oa._SPERREN[self.z["id"]].acquire()
        try:
            with self.assertRaisesRegex(kern.AmwFehler, "antwortet noch"):
                self.frage("x", Attrappe())
            with self.assertRaisesRegex(kern.AmwFehler, "antwortet noch"):
                oa.api(self.con, self.pid, "/api/onboarding/feld", {"id": self.z["id"], "feld": "name", "wert": "x"})
            self.assertTrue(oa.api(self.con, self.pid, "/api/onboarding/zeigen", {"id": self.z["id"]})["laeuft"])
        finally:
            oa._SPERREN[self.z["id"]].release()

    def test_unbekannte_sitzung(self):
        for sid in ("../amw", "", None, "0" * 32):
            with self.assertRaisesRegex(kern.AmwFehler, "gibt es nicht"):
                oa.api(self.con, self.pid, "/api/onboarding/zeigen", {"id": sid})


class Rechte(Grund):
    def test_schreibversuch_scheitert_nichts_wird_angelegt(self):
        bestand = os.path.join(self.tmp.name, "bestand")
        os.makedirs(bestand)
        with open(os.path.join(self.tmp.name, "geheim.txt"), "w", encoding="utf-8") as f:
            f.write("geheim")
        fehler = []

        def versuchen(w):
            for f in (lambda: w.datei_lesen("../geheim.txt"), lambda: w.bestand_sichten("..")):
                try:
                    f()
                except ValueError as e:
                    fehler.append(str(e))
        oa.ordner_setzen(self.z, bestand)
        oa.speichern(self.z)
        self.frage("Leg notizen.txt an und lies ../geheim.txt.", Attrappe(versuchen))
        self.assertEqual(len(fehler), 2)
        self.assertTrue(all("außerhalb" in x for x in fehler))
        self.assertEqual(os.listdir(bestand), [])                                       # nichts geschrieben
        for werkzeug in ("Write", "Edit", "Bash", "Read", "WebFetch", "mcp__onboarding__anlegen"):
            self.assertFalse(oa.erlaubt(werkzeug), werkzeug)
        self.assertFalse([n for n in oa.WERKZEUGE if any(x in n for x in ("anlegen", "schreib", "loesch", "start", "schluessel"))])

    def test_anlegen_schluessel_einschalten_nur_der_mensch(self):
        for aktion in ("anlegen", "einschalten", "schluessel", "starten", "loeschen"):
            with self.assertRaises(LookupError):
                oa.api(self.con, self.pid, f"/api/onboarding/{aktion}", {"id": self.z["id"]})

    def test_nur_am_pc_ueber_die_workbench(self):
        quelle = inspect.getsource(workbench)
        self.assertIn('if u.path.startswith("/api/onboarding/"):', quelle)
        self.assertIn("onboarding_agent.api(con, self._projekt(con, q), u.path, daten)", quelle)


class Prozess(Grund):
    def test_zug_mit_dem_python_der_sdk_venv(self):
        with self.assertRaisesRegex(kern.AmwFehler, "sdk_python"):
            oa._sdk_python(self.con, self.pid)
        py = os.path.join(self.tmp.name, "python.exe")
        open(py, "w").close()
        with db.schreiben(self.con):
            self.con.execute("UPDATE projekt SET einstellungen = ? WHERE id = ?", (json.dumps({"sdk_python": py}), self.pid))
        self.assertEqual(oa._sdk_python(self.con, self.pid), py)

        def lauf(befehl, **k):
            with open(befehl[-1], "w", encoding="utf-8") as f:
                json.dump({"antwort": "Hallo", "kosten_usd": 0.02, "sdk_sitzung": "s1", "vorschlaege": {}}, f)
            return subprocess.CompletedProcess(befehl, 0, "", "")
        with mock.patch.object(subprocess, "run", side_effect=lauf) as run:
            z = oa.frage(self.con, self.pid, self.z["id"], "Hallo")
        befehl, k = run.call_args.args[0], run.call_args.kwargs
        self.assertEqual(befehl[:6], [py, "-I", "-c", oa.STARTER, db.CODE, "zug"])
        self.assertEqual(k["cwd"], os.path.join(oa._ordner_sitzungen(), self.z["id"]))    # fester Arbeitsordner je Sitzung
        self.assertEqual((z["sdk_sitzung"], z["kosten_usd"], z["verlauf"][-1]["text"]), ("s1", 0.02, "Hallo"))
        with open(befehl[6], encoding="utf-8") as f:
            ein = json.load(f)
        self.assertEqual((ein["modell"], ein["effort"], ein["text"]), (oa.MODELL, oa.EFFORT, "Hallo"))

    def test_ohne_antwort_klare_meldung(self):
        with mock.patch.object(subprocess, "run", return_value=subprocess.CompletedProcess([], 1, "", "kaputt")):
            e = oa._zug_im_prozess("py", self.z, "x")
        self.assertIn("nicht geantwortet (rc 1): kaputt", e["fehler"])

    def test_main_zug_schreibt_das_ergebnis(self):
        ein, aus = os.path.join(self.tmp.name, "ein.json"), os.path.join(self.tmp.name, "aus.json")
        with open(ein, "w", encoding="utf-8") as f:
            json.dump({"zustand": self.z, "text": "x"}, f)
        a = Attrappe(lambda w: w.feld_vorschlagen("lage", "neu"))
        with mock.patch.object(oa, "_ein_zug", a):
            self.assertEqual(oa.main(["zug", ein, aus]), 0)
        with open(aus, encoding="utf-8") as f:
            e = json.load(f)
        self.assertEqual((e["antwort"], e["vorschlaege"]["lage"]["wert"]), ("Passt das?", "neu"))
        self.assertFalse(a.aufrufe[0]["fortsetzen"])

    def test_starter_laedt_ohne_sdk(self):
        compile(oa.STARTER, "starter", "exec")
        import ast
        oben = [n for n in ast.parse(inspect.getsource(oa)).body if isinstance(n, (ast.Import, ast.ImportFrom))]
        namen = {a.name.split(".")[0] for n in oben for a in n.names} | {(n.module or "").split(".")[0] for n in oben if isinstance(n, ast.ImportFrom)}
        self.assertNotIn("claude_agent_sdk", namen)                                     # der Dienst lädt das Modul ohne SDK


if __name__ == "__main__":
    unittest.main()
