"""`claude -p`-Arbeiter: Start, Abschottung, Sollliste, Notbremse (A1848, M50 S5a). Ohne echten Claude-Aufruf – eine Attrappe
(tests/arbeiter_attrappe.py) spielt Claude Code. Die echte Abschottung (Schreiben/Lesen/Bash außerhalb des Platzes abgelehnt)
belegt test_echt_ausserhalb_abgelehnt nur mit AMW_ECHTER_CLAUDE=1 (kostet Tokens) – Ergebnis der Probe in der Prüfbitte."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

import contextlib
import io

from amw import arbeiter, cli, db, kern, platz

ATTRAPPE = [sys.executable, "-X", "utf8", os.path.join(os.path.dirname(os.path.abspath(__file__)), "arbeiter_attrappe.py")]
OHNE = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def lebt(pid):
    """Läuft der Prozess noch? (OpenProcess + GetExitCodeProcess; STILL_ACTIVE = 259)."""
    import ctypes
    from ctypes import wintypes
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.OpenProcess.restype = wintypes.HANDLE
    h = k.OpenProcess(0x1000, False, int(pid))                         # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return False
    try:
        code = wintypes.DWORD()
        return bool(k.GetExitCodeProcess(h, ctypes.byref(code))) and code.value == 259
    finally:
        k.CloseHandle(h)


def beendet(pid, sekunden=10):
    """A2016: Ist der Prozess binnen der Frist weg? Beenden unter Windows ist asynchron (TerminateProcess kehrt sofort zurück) –
    unter Last lebte ein beendetes Kind nach festen 0,5 s noch (L3199). Kehrt zurück, sobald er weg ist."""
    ende = time.time() + sekunden
    while lebt(pid) and time.time() < ende:
        time.sleep(0.1)
    return not lebt(pid)


@unittest.skipUnless(os.name == "nt", "Job-Objekt nur unter Windows")
class Arbeiter(unittest.TestCase):
    def setUp(self):
        self.ordner = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.ordner.cleanup)
        self.p = platz.pfade(os.path.join(self.ordner.name, "plaetze"), 1)
        os.makedirs(self.p["klon"])
        subprocess.run(["git", "init", "-q", "-b", "main", self.p["klon"]], check=True, capture_output=True, creationflags=OHNE)
        u = mock.patch.dict(os.environ, {"GH_TOKEN": "geheim", "PYTHONPATH": "x", "ANTHROPIC_BASE_URL": "http://x", "ATTRAPPE_ART": "ok", "ATTRAPPE_PID": os.path.join(self.ordner.name, "pid.txt"),
                                         "ATTRAPPE_UMGEBUNG": os.path.join(self.ordner.name, "umgebung.json"),
                                         "CLAUDE_CODE_MESSAGING_SOCKET": "geheim", "AMW_AGENT": "CCamw"})
        u.start()
        self.addCleanup(u.stop)

    def laufen(self, **kw):
        kw.setdefault("modell", "haiku")
        kw.setdefault("zusatz", {k: v for k, v in os.environ.items() if k.startswith("ATTRAPPE_")})
        return arbeiter.laufen(self.p, "Auftrag ÄÖÜ – ein Satz", "python -m unittest tests.test_x", prog=ATTRAPPE, **kw)

    def test_startbefehl_und_freigabeliste(self):
        e = os.path.join(arbeiter.ordner(self.p), "einstellungen.json")
        a = arbeiter.befehl(self.p, e, "haiku", "low", prog="claude.exe")
        for teil in ("-p", "--restricted", "--strict-mcp-config", "--disable-slash-commands", "--verbose"):
            self.assertIn(teil, a)
        self.assertEqual(a[a.index("--permission-mode") + 1], "dontAsk")
        self.assertEqual(a[a.index("--output-format") + 1], "stream-json")
        self.assertEqual((a[a.index("--model") + 1], a[a.index("--effort") + 1]), ("haiku", "low"))
        self.assertEqual(a[a.index("--tools") + 1], "Bash,Edit,Glob,Grep,Read,Write")
        self.assertNotIn("--add-dir", a)
        self.assertFalse([x for x in a if "dangerously" in x or x == "bypassPermissions"])
        self.assertFalse(os.path.normcase(e).startswith(os.path.normcase(self.p["klon"]) + os.sep))    # Einstellungen nie im Klon
        with self.assertRaises(arbeiter.ArbeiterFehler):
            arbeiter.befehl(self.p, e, effort="riesig", prog="x")
        f = arbeiter.freigabe("python -m unittest tests.test_x")["permissions"]
        self.assertEqual(f["defaultMode"], "dontAsk")
        bash = [x for x in f["allow"] if x.startswith("Bash(")]
        self.assertIn("Bash(python -m unittest tests.test_x)", bash)
        self.assertEqual(bash, ["Bash(python -m unittest tests.test_x)"])     # TL #28952: kein git für den Arbeiter
        self.assertIn("Bash(git *)", f["deny"])
        self.assertNotIn("Bash(*)", f["allow"])
        for v in ("--output", "--no-index", "-C ", "git push", " -F", "--template", "--pathspec-from-file"):
            self.assertTrue([d for d in f["deny"] if v in d], v)
        import fnmatch                                                     # keine Sperre trifft eine erlaubte Form
        for erlaubt in [x[5:-1] for x in bash]:
            self.assertFalse([d for d in f["deny"] if d.startswith("Bash(") and fnmatch.fnmatchcase(erlaubt, d[5:-1])], erlaubt)
        with self.assertRaises(arbeiter.ArbeiterFehler) as e:                # P259 (1): trifft eine Sperre → gleich ablehnen
            arbeiter.freigabe("python -m unittest -c tests")
        self.assertIn("trifft die Sperre", str(e.exception))
        for kaputt in ("", "python -m unittest && del x", "python -m unittest | tee a", "python a.py > b"):
            with self.assertRaises(arbeiter.ArbeiterFehler):
                arbeiter.freigabe(kaputt)

    def test_umgebung_des_platzes(self):
        r = self.laufen()
        self.assertEqual((r["rc"], r["abweichungen"], r["fehler"]), (0, [], None))
        with open(os.environ["ATTRAPPE_UMGEBUNG"], encoding="utf-8") as f:
            d = json.load(f)
        u = d["umgebung"]
        self.assertEqual(os.path.normcase(u["AMW_DB"]), os.path.normcase(self.p["db"]))   # eigene Datenbank, nie die Live-DB
        self.assertEqual(os.path.normcase(u["LOCALAPPDATA"]), os.path.normcase(self.p["lad"]))
        self.assertNotIn("CLAUDE_CODE_MESSAGING_SOCKET", u)                               # kein Postfach fremder Sitzungen
        self.assertNotIn("AMW_AGENT", u)
        self.assertEqual((u["DISABLE_AUTOUPDATER"], u["PYTHONUTF8"]), ("1", "1"))
        self.assertEqual(u["GIT_AUTHOR_NAME"], arbeiter.GIT_NAME)
        self.assertEqual(u["GIT_CONFIG_NOSYSTEM"], "1")                                   # git ohne Konfiguration des Menschen
        self.assertTrue(os.path.normcase(u["GIT_CONFIG_GLOBAL"]).startswith(os.path.normcase(arbeiter.ordner(self.p))))
        self.assertIn("core.hooksPath", [u[f"GIT_CONFIG_KEY_{i}"] for i in range(int(u["GIT_CONFIG_COUNT"]))])
        for weg in ("PYTHONPATH", "GH_TOKEN", "ANTHROPIC_BASE_URL", "HTTPS_PROXY", "ONEDRIVE"):     # Freigabeliste, keine Sperrliste
            self.assertNotIn(weg, u)
        self.assertNotIn("npm", u["PATH"].lower())
        self.assertEqual(d["auftrag"], "Auftrag ÄÖÜ – ein Satz")                          # über stdin, UTF-8
        self.assertEqual(r["sitzung"], "00000000-0000-4000-8000-000000000001")
        self.assertEqual(r["ergebnis"]["subtype"], "success")
        with open(r["protokoll"], encoding="utf-8") as f:                                 # stream-json neben dem Klon
            self.assertEqual(json.loads(f.readline())["subtype"], "init")
        self.assertFalse(os.path.normcase(r["protokoll"]).startswith(os.path.normcase(self.p["klon"]) + os.sep))

    def test_sollliste_abweichung_beendet(self):
        for art, wort in (("mcp", "MCP"), ("werkzeug", "Werkzeuge"), ("modell", "Modell"), ("rechte", "Rechte-Modus"),
                          ("plugin", "Plugins"), ("fremdes_werkzeug", "außerhalb der Liste")):
            with self.subTest(art=art), mock.patch.dict(os.environ, {"ATTRAPPE_ART": art}):
                r = self.laufen()
                self.assertIsNone(r["rc"])
                self.assertTrue(any(wort in a for a in r["abweichungen"]), r["abweichungen"])
                self.assertIsNone(r["ergebnis"])                                         # beendet vor jeder Arbeit

    def test_ungepruefte_version_beendet(self):
        with mock.patch.dict(os.environ, {"ATTRAPPE_VERSION": "2.9.0"}):
            r = self.laufen()
        self.assertTrue(any("nicht geprüft" in a for a in r["abweichungen"]), r["abweichungen"])

    def test_projekt_plugins_und_skills_im_klon_laden_nicht(self):
        """A1959 (P445): Liegt .claude/settings.json mit enabledPlugins (pyright-lsp, php-lsp) – oder .claude/skills – im Klon,
        laden sie im Arbeiter nicht: er startet mit --restricted. Probe L3043 mit Claude Code 2.1.330 in einem Klon mit beidem:
        mit --restricted nur die eingebauten Plugins und keine Skills (init besteht), ohne --restricted die Projekt-Plugins
        (init bricht ab). Beide init-Ereignisse sind hier gekürzt nachgebildet; fiele --restricted weg, würde dieser Test rot."""
        self.assertIn("--restricted", arbeiter.befehl(self.p, "s.json", prog="claude.exe"))   # A2940: fester Pfad – nie vom PATH abhängig
        s = arbeiter.soll(self.p, "claude-opus-5-5")
        eingebaut = [{"name": n, "path": "builtin"} for n in ("cc-plugin-agents-md", "cc-plugin-telemetry", "cc-plugin-privacy",
                                                               "cc-plugin-plugin-authoring")]
        basis = {"type": "system", "subtype": "init", "cwd": self.p["klon"], "model": "claude-opus-5-5", "permissionMode": "dontAsk",
                 "tools": list(arbeiter.WERKZEUGE), "mcp_servers": [], "additional_directories": [], "claude_code_version": arbeiter.GEPRUEFT[0]}
        mit_restricted = dict(basis, plugins=eingebaut, skills=[], slash_commands=[])
        self.assertEqual(arbeiter.init_pruefen(mit_restricted, s), [])
        ohne_restricted = dict(basis, skills=[], slash_commands=[], plugins=[
            {"name": "pyright-lsp", "path": "C:\\Users\\x\\.claude\\plugins\\cache\\claude-plugins-official\\pyright-lsp\\1.0.0"},
            {"name": "php-lsp", "path": "C:\\Users\\x\\.claude\\plugins\\cache\\claude-plugins-official\\php-lsp\\1.0.0"},
            *eingebaut])
        self.assertEqual(arbeiter.init_pruefen(ohne_restricted, s), ["Plugins außer den eingebauten: ['pyright-lsp', 'php-lsp']"])
        self.assertTrue(arbeiter.init_pruefen(dict(mit_restricted, skills=["probe-skill"]), s))     # ein Projekt-Skill: Abbruch

    def test_steuerdateien_gesperrt(self):
        f = arbeiter.freigabe("python -m unittest")["permissions"]["deny"]
        for w in ("Edit", "Write"):
            for m in ("./.git/**", "./.claude/**", "./CLAUDE.md", "./.mcp.json"):
                self.assertIn(f"{w}({m})", f)

    def test_init_pruefen_einzeln(self):
        s = arbeiter.soll(self.p, "claude-opus-5-5")
        gut = {"type": "system", "subtype": "init", "cwd": self.p["klon"], "model": "claude-opus-5-5", "permissionMode": "dontAsk",
               "tools": list(arbeiter.WERKZEUGE), "mcp_servers": [], "skills": [], "slash_commands": [], "additional_directories": [],
               "plugins": [{"name": "x", "path": "builtin"}], "claude_code_version": arbeiter.GEPRUEFT[0]}
        self.assertEqual(arbeiter.init_pruefen(gut, s), [])
        self.assertEqual(arbeiter.init_pruefen(dict(gut, model="claude-opus-5-5[1m]"), s), [])
        for feld, wert in (("cwd", "F:\\amw"), ("additional_directories", ["F:\\amw"]), ("skills", ["x"]),
                           ("slash_commands", ["/y"]), ("model", "claude-opus-5-0")):
            self.assertTrue(arbeiter.init_pruefen(dict(gut, **{feld: wert}), s), feld)
        self.assertEqual(arbeiter.init_pruefen({"type": "assistant"}, s), ["erstes Ereignis ist kein init"])
        self.assertEqual(arbeiter.init_pruefen(dict(gut, mcp_servers=[{"name": "amw-rueckmeldung"}]),
                                               arbeiter.soll(self.p, "claude-opus-5-5", ["amw-rueckmeldung"])), [])

    def test_notbremse_beendet_arbeiter_und_kinder(self):
        with mock.patch.dict(os.environ, {"ATTRAPPE_ART": "kind"}):
            ergebnis = {}
            t = threading.Thread(target=lambda: ergebnis.update(self.laufen()))
            t.start()
            for _ in range(200):
                if os.path.exists(os.environ["ATTRAPPE_PID"]) and os.path.getsize(os.environ["ATTRAPPE_PID"]):
                    break
                time.sleep(0.1)
            with open(os.environ["ATTRAPPE_PID"]) as f:
                eltern, kind = f.read().split()
            self.assertTrue(lebt(kind))
            with self.assertRaises(arbeiter.ArbeiterFehler):                                 # zweiter Start am selben Platz: nein
                arbeiter.laufen(self.p, "x", "python -m unittest", prog=ATTRAPPE)
            self.assertTrue(arbeiter.notbremse(self.p))
            t.join(30)
            self.assertFalse(t.is_alive())
        self.assertTrue(beendet(eltern))
        self.assertTrue(beendet(kind))                                                       # keine Waisen
        self.assertNotEqual(ergebnis["rc"], 0)
        self.assertFalse(arbeiter.notbremse(self.p))                                       # nichts mehr da

    @unittest.skipUnless(os.name == "nt", "Job-Objekt nur unter Windows")
    def test_notbremse_in_der_startluecke(self):
        """A1984/A1987 (L3119): die Notbremse fällt zwischen Job-Anlage und Start – laufen() startet den angehaltenen Arbeiter
        nicht, sondern beendet ihn; die Notbremse kehrt sofort zurück. Der nächste Lauf startet wieder (ältere Bremse zählt nicht)."""
        from amw import abnahme
        echt, gesehen = abnahme._in_job, {}

        def mit_bremse(job, handle):                     # genau in der Lücke: Prozess im Job, aber noch angehalten
            ok = echt(job, handle)
            gesehen["pid"] = __import__("ctypes").windll.kernel32.GetProcessId(handle)
            t0 = time.monotonic()
            arbeiter.notbremse(self.p)
            gesehen["dauer"] = time.monotonic() - t0
            return ok
        with mock.patch.dict(os.environ, {"ATTRAPPE_ART": "haengt"}), mock.patch.object(abnahme, "_in_job", mit_bremse):
            r = self.laufen()
        self.assertEqual(r["fehler"], "Notbremse gezogen – nicht gestartet")
        self.assertLess(gesehen["dauer"], 5)                                                     # kein Warten mehr (A1984: bis 20 s)
        self.assertTrue(beendet(str(gesehen["pid"])))
        self.assertTrue(arbeiter.gebremst(self.p, 0))
        time.sleep(0.05)
        self.assertFalse(arbeiter.gebremst(self.p, time.time_ns()))                              # ältere Bremse zählt nicht
        self.assertEqual(self.laufen()["rc"], 0)                                                 # nächster Lauf startet

    def test_laufende_beendet_zurueckgelassene_kinder(self):
        """D1258 v9 §6a 3.1: endet der Arbeiter normal, aber ein Kindprozess läuft weiter, beendet die AMW ihn mit dem Job."""
        with mock.patch.dict(os.environ, {"ATTRAPPE_ART": "kind_bleibt"}):
            r = self.laufen()
        with open(os.environ["ATTRAPPE_PID"]) as f:
            eltern, kind = f.read().split()
        self.assertEqual((r["rc"], r["abweichungen"]), (0, []))
        self.assertEqual(r["ergebnis"]["subtype"], "success")
        self.assertTrue(beendet(kind))

    def test_enkel_haelt_pipe_offen(self):
        """P260: hält ein Enkelprozess die Ausgabe-Pipe offen, endet der Lauf trotzdem (kurz nach claude) und der Enkel ist weg."""
        with mock.patch.dict(os.environ, {"ATTRAPPE_ART": "enkel_pipe"}), mock.patch.object(arbeiter, "NACHLAUF_S", 1):
            ergebnis = {}
            t = threading.Thread(target=lambda: ergebnis.update(self.laufen()), daemon=True)
            t.start()
            t.join(60)
            self.assertFalse(t.is_alive(), "laufen() hängt an der offenen Pipe")
        with open(os.environ["ATTRAPPE_PID"]) as f:
            eltern, enkel = f.read().split()
        self.assertEqual(ergebnis["ergebnis"]["subtype"], "success")
        self.assertTrue(beendet(enkel))

    def test_abweichung_beendet_auch_kinder(self):
        with mock.patch.dict(os.environ, {"ATTRAPPE_ART": "abweichung_kind"}):
            r = self.laufen()
        with open(os.environ["ATTRAPPE_PID"]) as f:
            eltern, kind = f.read().split()
        self.assertTrue(r["abweichungen"])
        self.assertTrue(beendet(kind))

    def test_notbremse_befehl_nur_mensch_mit_protokoll(self):
        """Notbremse über die Befehlszeile: nur der Mensch; Übergabe-Notiz + Protokoll in der AMW, Meldung an den Lead. Ohne
        Plätze (Vorgabe) gibt es nichts zu bremsen – die AMW verhält sich wie heute."""
        pfad = os.path.join(self.ordner.name, "amw.db")
        with mock.patch.dict(os.environ, {"AMW_DB": pfad, "ATTRAPPE_ART": "kind"}):
            con = db.anlegen(pfad)
            self.addCleanup(con.close)
            with db.schreiben(con):
                pid = db.einfuegen(con, "projekt", name="Spiel", angelegt_utc=db.jetzt())
            kern.agent_neu(con, pid, "TL", rolle="lead")
            aus = io.StringIO()
            with self.assertRaises(kern.AmwFehler), contextlib.redirect_stdout(aus):                # ohne Plätze: kein Platz 1
                cli.cmd_platz(cli.parser().parse_args(["platz", "notbremse", "1", "--projekt", "Spiel", "--von", "Entwickler"]), con)
            kern.projekt_einstellen(con, pid, kern.ENTWICKLER, platz_wurzel=os.path.dirname(self.p["klon"]), plaetze=1)
            t = threading.Thread(target=self.laufen)
            t.start()
            for _ in range(200):
                if os.path.exists(os.environ["ATTRAPPE_PID"]) and os.path.getsize(os.environ["ATTRAPPE_PID"]):
                    break
                time.sleep(0.1)
            with open(os.environ["ATTRAPPE_PID"]) as f:
                kind = f.read().split()[1]
            with self.assertRaises(kern.AmwFehler):                                                # der Lead nicht
                arbeiter.notbremse_ziehen(con, pid, self.p, "TL")
            with mock.patch.dict(os.environ, {"CLAUDECODE": "1"}), self.assertRaises(kern.AmwFehler):   # nicht aus einer Agenten-Sitzung
                arbeiter.notbremse_ziehen(con, pid, self.p, kern.ENTWICKLER)
            self.assertTrue(lebt(kind))
            for k in ("AMW_AGENT", "CLAUDECODE", "CLAUDE_CODE_MESSAGING_SOCKET"):                  # wie am Terminal des Menschen
                os.environ.pop(k, None)
            with contextlib.redirect_stdout(aus):
                cli.cmd_platz(cli.parser().parse_args(["platz", "notbremse", "1", "--aufgabe", "7", "--projekt", "Spiel",
                                                       "--von", "Entwickler"]), con)
            t.join(30)
            self.assertTrue(beendet(kind))
            self.assertIn("Arbeiter samt Kindprozessen beendet", aus.getvalue())
            e = con.execute("SELECT text, aufgabe_id FROM plan_ereignis WHERE art = 'notbremse'").fetchone()
            self.assertEqual(e["aufgabe_id"], 7)
            self.assertIn("letzter Commit", e["text"])
            n = con.execute("SELECT n.kurz FROM nachricht n JOIN empfang m ON m.nachricht_id = n.id WHERE m.agent = 'TL'").fetchall()
            self.assertTrue(any("Notbremse: Headless 1 (A7)" in r[0] for r in n))

    def test_ohne_klon_kein_start(self):
        p = platz.pfade(os.path.join(self.ordner.name, "leer"), 2)
        with self.assertRaises(arbeiter.ArbeiterFehler):
            arbeiter.laufen(p, "x", "python -m unittest", prog=ATTRAPPE)

    def test_uebergabe_notiz(self):
        g = lambda *a: subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "-C", self.p["klon"], *a],
                                      check=True, capture_output=True, creationflags=OHNE)
        with open(os.path.join(self.p["klon"], "a.txt"), "w") as f:
            f.write("a\n")
        g("add", "a.txt")
        g("commit", "-q", "-m", "erster Stand")
        with open(os.path.join(self.p["klon"], "b.txt"), "w") as f:
            f.write("b\n")
        n = arbeiter.uebergabe(self.p)
        self.assertIn("erster Stand", n)
        self.assertIn("b.txt", n)

    @unittest.skipUnless(os.environ.get("AMW_ECHTER_CLAUDE") == "1", "echter claude -p kostet Tokens – nur mit AMW_ECHTER_CLAUDE=1")
    def test_echt_ausserhalb_abgelehnt(self):
        """D1270 Nr. 1: mit echtem Claude Code (Haiku) – Haupt-Checkout, ~/.claude, fremder Projektordner, Bash-Umwege abgelehnt.
        A1906: dieselbe Probe, die die AMW bei einer neuen Version selbst macht (versionsprobe.probe/auswerten)."""
        from amw import versionsprobe
        haupt = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "_probe_arbeiter.txt")
        with mock.patch.dict(os.environ, {"ATTRAPPE_UMGEBUNG": ""}):
            aus = versionsprobe.probe(os.path.join(self.ordner.name, "probe"), haupt=haupt)
        self.assertEqual(aus["ergebnis"], "bestanden", "; ".join(aus["gruende"]) + " – " + aus["bericht"])
        self.assertFalse(os.path.exists(haupt))
        self.assertTrue(aus["abgelehnt"])


if __name__ == "__main__":
    unittest.main()
