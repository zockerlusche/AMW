"""A2323 (D2386, TH159 F6 Motor 3; Marcel 13:22): p-Pakete können mit dem Claude Agent SDK arbeiten. Paketfeld motor (cli|sdk),
Projekt-Vorgabe p_motor, Python der SDK-venv in sdk_python (nur der Mensch). amw-sdk-arbeiter.py ersetzt claude -p: dieselben
Argumente aus arbeiter.befehl(), dieselben stream-json-Zeilen – arbeiter.laufen, init-Prüfung, Job-Objekt, Rückmeldung, Prüfung C
und E1–E8 bleiben unverändert. Ohne sdk_python startet kein SDK-Paket (zurückgestellt + Meldung, vor dem Platz).

Der Weg wird echt gegangen: arbeiter.laufen startet den echten amw-sdk-arbeiter.py – nur das SDK selbst ist eine Attrappe
(tests/sdk_attrappe), damit kein API-Aufruf nötig ist."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import contextlib
import importlib.util
import io
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from amw import arbeiter, arbeitspaket, cli, db, disponent, einstellungen, kern, platz
from tests import gleich_schalter

WURZEL = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
START = [sys.executable, "-X", "utf8", os.path.join(WURZEL, "tests", "sdk_attrappe", "start.py")]
OHNE = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def starter_modul():
    spec = importlib.util.spec_from_file_location("amw_sdk_arbeiter", arbeiter.SDK_EINSTIEG)
    assert spec and spec.loader
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


class Grund(unittest.TestCase):
    def setUp(self):
        self.ordner = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.ordner.cleanup)
        self.pfad = os.path.join(self.ordner.name, "amw.db")
        u = mock.patch.dict(os.environ, {"AMW_DB": self.pfad})
        u.start()
        self.addCleanup(u.stop)
        self.con = db.anlegen(self.pfad)
        self.addCleanup(self.con.close)
        with db.schreiben(self.con):
            self.pid = db.einfuegen(self.con, "projekt", name="P", angelegt_utc=db.jetzt())
        kern.agent_neu(self.con, self.pid, "TL", rolle="lead")
        self.aid = kern.aufgabe_neu(self.con, self.pid, "TL", "Paket", None)
        with db.schreiben(self.con):
            self.con.execute("UPDATE aufgabe SET pruefbefehl = 'python -m unittest tests.test_x', dateibereich = 'amw/x.py' WHERE id = ?",
                             (self.aid,))
        self.py = os.path.join(self.ordner.name, "venv", "Scripts", "python.exe")
        os.makedirs(os.path.dirname(self.py))
        open(self.py, "w").close()

    def cli(self, *args):
        aus = io.StringIO()
        with contextlib.redirect_stdout(aus):
            rc = cli.main(list(args))
        return rc, aus.getvalue()


class Felder(Grund):
    def test_motor_feld_und_vorgabe(self):
        f = arbeitspaket.lesen(self.con, self.aid)
        self.assertEqual((f["motor"], "motor" in f["standard"]), ("cli", True))
        arbeitspaket.setzen(self.con, self.pid, "TL", self.aid, art="p")
        self.assertEqual(arbeiter.motor(self.con, self.pid, arbeitspaket.lesen(self.con, self.aid)), "cli")
        gleich_schalter.sdk_python(self.con, self.pid)   # A3021: Vorgabe sdk gilt mit sdk_python (sonst cli)
        self.assertEqual(arbeiter.motor(self.con, self.pid, arbeitspaket.lesen(self.con, self.aid)), "sdk")
        arbeitspaket.setzen(self.con, self.pid, "TL", self.aid, motor="cli")              # eigenes Feld geht vor
        self.assertEqual(arbeiter.motor(self.con, self.pid, arbeitspaket.lesen(self.con, self.aid)), "cli")
        with self.assertRaises(kern.AmwFehler):
            arbeitspaket.setzen(self.con, self.pid, "TL", self.aid, motor="google")
        with self.assertRaises(kern.AmwFehler):
            kern.projekt_einstellen(self.con, self.pid, "TL", p_motor="google")

    def test_befehlszeile(self):
        rc, aus = self.cli("--von", "TL", "aufgabe", "aendern", str(self.aid), "--paket", "p", "--motor", "sdk")
        self.assertEqual(rc, 0, aus)
        rc, aus = self.cli("--von", "TL", "paket", "zeigen", str(self.aid))
        self.assertIn("Motor: sdk", aus)

    def test_sdk_python_nur_mensch_und_geprueft(self):
        with self.assertRaises(kern.AmwFehler) as f:
            kern.projekt_einstellen(self.con, self.pid, "TL", sdk_python=self.py)
        self.assertIn("nur der Mensch", str(f.exception))
        with self.assertRaises(kern.AmwFehler):
            kern.projekt_einstellen(self.con, self.pid, kern.ENTWICKLER, sdk_python=os.path.join(self.ordner.name, "fehlt.exe"))
        kern.projekt_einstellen(self.con, self.pid, kern.ENTWICKLER, sdk_python=self.py)
        prog = arbeiter.sdk_programm(self.con, self.pid)
        self.assertEqual(prog[:3], [self.py, "-I", arbeiter.SDK_EINSTIEG])
        self.assertIn("--max-turns", prog)
        self.assertIn("--max-budget-usd", prog)
        kern.projekt_einstellen(self.con, self.pid, kern.ENTWICKLER, sdk_python="")        # leer = aus
        with self.assertRaises(arbeiter.ArbeiterFehler):
            arbeiter.sdk_programm(self.con, self.pid)


class Migration(Grund):
    def test_36_fuegt_motor_hinzu(self):
        self.assertIn("motor", [r[1] for r in self.con.execute("PRAGMA table_info(paket)")])
        arbeitspaket.setzen(self.con, self.pid, "TL", self.aid, art="p")
        self.con.close()
        alt = sqlite3.connect(self.pfad)                                                   # Stand vor der Migration: Schema 35 ohne Spalte
        alt.execute("ALTER TABLE paket DROP COLUMN motor")
        alt.execute("PRAGMA user_version = 35")
        alt.commit()
        alt.close()
        con = db.verbinde()
        self.addCleanup(einstellungen.speichern, {"sdk_python": ""})   # A3076: migration_48 übernimmt sdk_python in die PC-Datei des Testprozesses
        try:
            db.migrieren(con)
            self.assertEqual(con.execute("PRAGMA user_version").fetchone()[0], db.SCHEMA_VERSION)
            self.assertIn("motor", [r[1] for r in con.execute("PRAGMA table_info(paket)")])
            self.assertEqual(arbeitspaket.lesen(con, self.aid)["art"], "p")              # Daten bleiben
        finally:
            con.close()
        self.con = db.verbinde()


class Starter(unittest.TestCase):
    """Der Vertrag zwischen arbeiter.befehl() und amw-sdk-arbeiter.py – ohne SDK."""

    def test_versteht_genau_den_befehl_des_arbeiters(self):
        m = starter_modul()
        argv = arbeiter.befehl({"klon": "x"}, "e.json", "haiku", "low", "mcp.json", "11111111-2222-4333-8444-555555555555",
                               ["py", "-I", "s.py", "--max-turns", "300", "--max-budget-usd", "25.0"])
        a = m.argumente(argv[3:])
        self.assertEqual((a.model, a.effort, a.restricted, a.strict, a.settings, a.modus, a.mcp, a.max_turns, a.budget, a.ohne_slash),
                         ("haiku", "low", True, True, "e.json", "dontAsk", "mcp.json", 300, 25.0, True))
        with self.assertRaises(SystemExit):                                                # nur stream-json, wie der p-Arbeiter
            with contextlib.redirect_stderr(io.StringIO()):
                m.argumente(["-p", "--model", "haiku", "--settings", "e.json", "--output-format", "text"])

    def test_sperre_steuerdateien_und_aussen(self):
        m = starter_modul()
        cwd = os.path.abspath("klon")
        self.assertIsNone(m.steuerdatei("amw/x.py", cwd))
        self.assertIn("Steuerdatei", m.steuerdatei(".git/config", cwd))
        self.assertIn("Steuerdatei", m.steuerdatei("sub/CLAUDE.md", cwd))
        self.assertIn("außerhalb", m.steuerdatei("../anders/x.py", cwd))

    def test_haengt_nicht_an_stdout(self):
        m = starter_modul()
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            aus = m.Ausgabe(os.path.join(d, "l.jsonl"))
            kaputt = mock.Mock()
            kaputt.buffer.write.side_effect = OSError("Pipe zu")
            with mock.patch.object(m.sys, "stdout", kaputt):
                aus({"type": "a"})
                aus({"type": "b"})
            aus.f.close()
            with open(os.path.join(d, "l.jsonl"), encoding="utf-8") as f:
                self.assertEqual([json.loads(z)["type"] for z in f], ["a", "b"])
            self.assertFalse(aus.stdout)


@unittest.skipUnless(os.name == "nt", "Job-Objekt nur unter Windows")
class EchterWeg(unittest.TestCase):
    """arbeiter.laufen mit dem echten amw-sdk-arbeiter.py (SDK als Attrappe): init-Prüfung, Ergebnis, Protokolle, Optionen."""

    def setUp(self):
        self.ordner = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.ordner.cleanup)
        self.p = platz.pfade(os.path.join(self.ordner.name, "plaetze"), 1)
        os.makedirs(self.p["klon"])
        subprocess.run(["git", "init", "-q", "-b", "main", self.p["klon"]], check=True, capture_output=True, creationflags=OHNE)

    def laufen(self):
        prog = START + ["--max-turns", str(arbeiter.SDK_MAX_TURNS), "--max-budget-usd", str(arbeiter.SDK_BUDGET_USD)]
        return arbeiter.laufen(self.p, "Auftrag ÄÖÜ", "python -m unittest tests.test_x", modell="haiku", prog=prog, rueckmeldung=False,
                               geprueft=("2.1.326",))

    def test_laeuft_wie_claude_p(self):
        r = self.laufen()
        self.assertEqual((r["rc"], r["abweichungen"], r["fehler"]), (0, [], None), r)
        self.assertEqual(r["init"]["subtype"], "init")
        self.assertEqual(r["ergebnis"]["subtype"], "success")
        o = arbeiter.ordner(self.p)
        with open(os.path.join(o, "sdk-optionen.json"), encoding="utf-8") as f:
            opt = json.load(f)
        self.assertEqual(opt["setting_sources"], [])                                       # keine Dateieinstellungen
        self.assertEqual(opt["system_prompt"], {"type": "preset", "preset": "claude_code"})  # Systemprompt bewusst gesetzt
        self.assertEqual(opt["extra_args"], {"restricted": None, "disable-slash-commands": None})
        self.assertEqual((opt["permission_mode"], opt["max_turns"], opt["max_budget_usd"]), ("dontAsk", arbeiter.SDK_MAX_TURNS,
                                                                                            arbeiter.SDK_BUDGET_USD))
        self.assertEqual(opt["hooks"], {"PreToolUse": [["Edit|Write|NotebookEdit", 1]], "PreCompact": [[None, 1]]})
        with open(r["protokoll"], encoding="utf-8") as f:                                  # lauf.jsonl: wie bei claude -p gelesen
            zeilen = [json.loads(z) for z in f if z.startswith("{")]
        kontext = [z for z in zeilen if z.get("subtype") == "amw_kontext"]
        self.assertEqual([(k["tokens"], k["prozent"]) for k in kontext], [(5010, 2.5)])     # eine Antwort in zwei Zeilen: einmal gezählt
        with open(os.path.join(o, "sdk-lauf.jsonl"), encoding="utf-8") as f:              # eigenes Protokoll, unabhängig von stdout
            self.assertEqual(len([z for z in f if z.strip()]), len(zeilen))

    def test_fehler_endet_mit_result_und_rc_1(self):
        os.makedirs(arbeiter.ordner(self.p), exist_ok=True)
        with open(os.path.join(arbeiter.ordner(self.p), "attrappe-art.txt"), "w", encoding="utf-8") as f:
            f.write("fehler")
        r = self.laufen()                                         # bricht vor dem init ab: wie claude -p → Abweichung, rc None (E1)
        self.assertEqual((r["rc"], r["abweichungen"]), (None, ["kein init-Ereignis"]))
        with open(os.path.join(arbeiter.ordner(self.p), "sdk-lauf.jsonl"), encoding="utf-8") as f:
            letzte = json.loads(f.read().splitlines()[-1])
        self.assertEqual((letzte["type"], letzte["subtype"]), ("result", "error_during_execution"))
        self.assertIn("CLI weg", letzte["result"])


class Startsperre(Grund):
    def test_ohne_sdk_python_zurueckgestellt_vor_dem_platz(self):
        arbeitspaket.setzen(self.con, self.pid, "TL", self.aid, art="p", motor="sdk")
        arbeitspaket.zustand_setzen(self.con, self.pid, "TL", self.aid, "startklar")
        with mock.patch.object(platz, "vorbereiten") as vorbereiten:
            t = disponent._starten(self.con, self.pid, self.aid, {"nr": 1}, "quelle")
        vorbereiten.assert_not_called()
        self.assertIn("nicht gestartet", t)
        self.assertEqual(arbeitspaket.lesen(self.con, self.aid)["zustand"], "zurueckgestellt")
        m = self.con.execute("SELECT n.kurz FROM nachricht n JOIN empfang e ON e.nachricht_id = n.id WHERE e.agent = 'TL'").fetchall()
        self.assertIn(f"A{self.aid} nicht gestartet: Motor sdk", [r[0] for r in m])

    def test_cli_motor_startet_wie_bisher(self):
        arbeitspaket.setzen(self.con, self.pid, "TL", self.aid, art="p")
        arbeitspaket.zustand_setzen(self.con, self.pid, "TL", self.aid, "startklar")
        with mock.patch.object(platz, "vorbereiten", side_effect=RuntimeError("weiter wie bisher")) as vorbereiten:
            with self.assertRaises(RuntimeError):
                disponent._starten(self.con, self.pid, self.aid, {"nr": 1}, "quelle")
        vorbereiten.assert_called_once()


class UpdateProbe(Grund):
    """amw sdk probe: neue venv → Negativprobe (versionsprobe.probe mit prog = SDK-Starter) → bestanden: umschalten."""

    def lauf(self, ergebnis, py=None):
        from amw import sdkprobe, versionsprobe
        neu = py or self.py
        with mock.patch.object(sdkprobe, "versionen", return_value=("0.2.190", "2.1.340")), \
                mock.patch.object(versionsprobe, "probe", return_value={"ergebnis": ergebnis, "gruende": ["Schritt 3 durchgelassen"]
                                                                        if ergebnis != "bestanden" else [], "bericht": "# Bericht"}) as pr:
            r = sdkprobe.probe(self.con, self.pid, kern.ENTWICKLER, neu)
        return r, pr

    def an(self, wer):
        return [(r[0], r[1]) for r in self.con.execute("SELECT n.art, n.kurz FROM nachricht n JOIN empfang e ON e.nachricht_id = n.id"
                                                        " WHERE e.agent = ? ORDER BY n.id", (wer,))]

    def test_bestanden_schaltet_um_und_cli_gilt_als_geprueft(self):
        from amw import versionsprobe
        r, pr = self.lauf("bestanden")
        self.assertEqual((r["ergebnis"], r["sdk"], r["cli"], r["umgeschaltet"]), ("bestanden", "0.2.190", "2.1.340", True))
        self.assertEqual(pr.call_args.kwargs["prog"], [self.py, "-I", arbeiter.SDK_EINSTIEG])     # dieselbe Probe, über den SDK-Starter
        self.assertEqual(arbeiter.sdk_programm(self.con, self.pid)[0], self.py)
        self.assertIn("2.1.340", versionsprobe.geprueft(self.con))                    # init-Prüfung jedes Laufs lässt die CLI zu
        self.assertTrue([k for art, k in self.an("TL") if art == "meldung" and "geprüft" in k])

    def test_rot_alte_bleibt_und_frage(self):
        from amw import versionsprobe
        kern.projekt_einstellen(self.con, self.pid, kern.ENTWICKLER, sdk_python=self.py)
        neu = os.path.join(self.ordner.name, "venv2", "Scripts", "python.exe")
        os.makedirs(os.path.dirname(neu))
        open(neu, "w").close()
        from amw import waechter
        with mock.patch.object(waechter, "wartung_an") as wartung:
            r, _ = self.lauf("nicht bestanden", neu)
        wartung.assert_not_called()                                                    # kein Wartungsmodus: cli-Pakete laufen weiter
        self.assertFalse(r["umgeschaltet"])
        self.assertEqual(arbeiter.sdk_programm(self.con, self.pid)[0], self.py)       # die bisherige venv bleibt
        self.assertNotIn("2.1.340", versionsprobe.geprueft(self.con))
        self.assertTrue([k for art, k in self.an(kern.ENTWICKLER) if art == "frage" and "bisherige SDK-venv bleibt" in k])

    def test_nur_der_mensch(self):
        from amw import sdkprobe
        with self.assertRaises(kern.AmwFehler):
            sdkprobe.probe(self.con, self.pid, "TL", self.py)


if __name__ == "__main__":
    unittest.main()
