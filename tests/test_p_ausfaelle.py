"""A2289 (TH166, Nacharbeit M12): Endet ein p-Lauf an abgelaufener Anmeldung, fehlendem Netz oder erreichtem Limit, bleiben Paket
und Platz unverändert stehen, es starten keine neuen p-Läufe (Wächter-Regel 17), der Mensch bekommt eine Meldung, und der Lauf zählt
nicht zur Fehlserie. Nach `amw waechter weiter` läuft das stehende Paket auf seinem Platz neu an. Je Ausfallart ein Lauf mit Attrappe
(arbeiter.laufen gibt zurück, was Claude Code in diesem Fall schreibt)."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from unittest import mock

from amw import arbeiter, arbeitspaket, db, disponent, kern, platz, waechter

OHNE = getattr(subprocess, "CREATE_NO_WINDOW", 0)
PRUEF = "python -X utf8 -m unittest tests.test_rechnen"
INIT = {"type": "system", "subtype": "init", "session_id": "00000000-0000-4000-8000-000000000009"}

# Was Claude Code bei dem Ausfall ins Protokoll schreibt (stream-json, dazu Fehlerausgabe ohne JSON) und wie der Lauf endet
AUSFAELLE = {
    "Anmeldung": ([INIT, {"type": "assistant", "error": "authentication_failed",
                          "message": {"content": [{"type": "text", "text": "Invalid API key · Please run /login"}]}},
                   {"type": "result", "subtype": "success", "is_error": True, "result": "Invalid API key · Please run /login"}], 1),
    "Netz": (["Error: getaddrinfo ENOTFOUND api.anthropic.com"], 1),
    "Limit": ([INIT, {"type": "result", "subtype": "success", "is_error": True, "api_error_status": 429,
                      "result": "Claude AI usage limit reached|1764331200"}], 1),
}


def protokoll(pfad, zeilen):
    with open(pfad, "w", encoding="utf-8", newline="\n") as f:
        for z in zeilen:
            f.write((z if isinstance(z, str) else json.dumps(z)) + "\n")


def lauf_aus(pfad, zeilen, rc):
    """Wie arbeiter.laufen es zurückgibt."""
    protokoll(pfad, zeilen)
    ereignisse = [z for z in zeilen if isinstance(z, dict)]
    init = next((z for z in ereignisse if z.get("type") == "system"), None)
    return {"rc": rc, "abweichungen": [] if init else ["kein init-Ereignis"], "init": init,
            "ergebnis": next((z for z in ereignisse if z.get("type") == "result"), None), "sitzung": None, "protokoll": pfad,
            "dauer_s": 1.0, "fehler": None, "meldung": None, "meldeversuche": 0}


class Erkennen(unittest.TestCase):
    """arbeiter.ausfall: nur, was Claude Code selbst meldet – nie, was der Arbeiter schreibt."""
    def setUp(self):
        self.ordner = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.ordner.cleanup)
        self.pfad = os.path.join(self.ordner.name, "lauf.jsonl")

    def test_je_art(self):
        for art, (zeilen, rc) in AUSFAELLE.items():
            with self.subTest(art=art):
                self.assertEqual((arbeiter.ausfall(lauf_aus(self.pfad, zeilen, rc)) or {}).get("art"), art)

    def test_weitere_formen(self):
        for art, zeilen in (("Anmeldung", [INIT, {"type": "result", "subtype": "success", "is_error": True, "api_error_status": 401,
                                                  "result": "API Error: 401 OAuth token has expired"}]),
                            ("Limit", [INIT, {"type": "assistant", "error": "rate_limit", "message": {"content": [
                                {"type": "text", "text": "You've hit your limit · resets 3pm"}]}}]),
                            ("Limit", [INIT, {"type": "rate_limit_event", "rate_limit_info": {"status": "rejected",
                                                                                              "rateLimitType": "five_hour"}},
                                       {"type": "result", "subtype": "success", "is_error": True, "result": ""}]),
                            ("Netz", [INIT, {"type": "result", "subtype": "success", "is_error": True,
                                             "result": "API Error: Connection error."}])):
            with self.subTest(art=art):
                self.assertEqual((arbeiter.ausfall(lauf_aus(self.pfad, zeilen, 1)) or {}).get("art"), art)

    def test_sauberes_ende_nie(self):
        zeilen = [INIT, {"type": "assistant", "message": {"content": [{"type": "text", "text": "API Error: rate limit – im Code behandelt"}]}},
                  {"type": "result", "subtype": "success", "is_error": False, "result": "fertig"}]
        self.assertIsNone(arbeiter.ausfall(lauf_aus(self.pfad, zeilen, 0)))

    def test_text_des_arbeiters_zaehlt_nicht(self):
        """Ein abgebrochener Lauf, dessen Arbeiter über Limits und Netz schrieb, ist ein gewöhnlicher Abbruch (E1)."""
        zeilen = [INIT, {"type": "assistant", "message": {"content": [{"type": "text", "text": "Ich baue den rate limit und prüfe ECONNREFUSED"}]}},
                  {"type": "assistant", "message": {"content": [{"type": "tool_use", "id": "t", "name": "Write",
                                                                 "input": {"content": "usage limit reached"}}]}},
                  {"type": "result", "subtype": "error_max_turns", "is_error": True, "result": ""}]
        self.assertIsNone(arbeiter.ausfall(lauf_aus(self.pfad, zeilen, 1)))


def g(ordner, *args):
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "-C", ordner, *args], check=True, capture_output=True,
                          text=True, creationflags=OHNE).stdout.strip()


@unittest.skipUnless(shutil.which("git"), "git fehlt")
class Stehenlassen(unittest.TestCase):
    def setUp(self):
        self.ordner = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.ordner.cleanup)
        o = self.ordner.name
        self.pfad = os.path.join(o, "amw.db")
        u = mock.patch.dict(os.environ, {"AMW_DB": self.pfad, "LOCALAPPDATA": os.path.join(o, "lad")})
        u.start()
        self.addCleanup(u.stop)
        for k in ("AMW_AGENT", "AMW_PROJEKT"):
            os.environ.pop(k, None)
        self.con = db.anlegen(self.pfad)
        self.addCleanup(self.con.close)
        with db.schreiben(self.con):
            self.pid = db.einfuegen(self.con, "projekt", name="Spiel", angelegt_utc=db.jetzt())
        kern.agent_neu(self.con, self.pid, "TL", rolle="lead")
        kern.agent_neu(self.con, self.pid, "CC1")
        self.repo = os.path.join(o, "projekt")
        for rel, text in {"lib/__init__.py": "", "lib/rechnen.py": "def plus(a, b):\n    return a - b\n", "tests/__init__.py": "",
                          "tests/test_rechnen.py": "import unittest\n"}.items():
            p = os.path.join(self.repo, *rel.split("/"))
            os.makedirs(os.path.dirname(p), exist_ok=True)
            with open(p, "w", encoding="utf-8", newline="\n") as f:
                f.write(text)
        g(o, "init", "-q", "-b", "main", self.repo)
        g(self.repo, "add", "-A")
        g(self.repo, "commit", "-q", "-m", "basis")
        kern.projekt_ordner_setzen(self.con, self.pid, self.repo)
        kern.projekt_einstellen(self.con, self.pid, kern.ENTWICKLER, platz_wurzel=os.path.join(o, "plaetze"), plaetze=1)

    def paket(self, titel="plus reparieren", bereiche="lib/"):
        aid = kern.aufgabe_neu(self.con, self.pid, "TL", titel, "CC1", auftrag="plus soll addieren.")
        with db.schreiben(self.con):
            self.con.execute("UPDATE aufgabe SET pruefbefehl = ?, dateibereich = ? WHERE id = ?", (PRUEF, bereiche, aid))
        arbeitspaket.setzen(self.con, self.pid, "TL", aid, art="p", modell="haiku", effort="low")
        arbeitspaket.zustand_setzen(self.con, self.pid, "TL", aid, "startklar")
        return aid

    def vorbereitet(self, aid):
        p = platz.plaetze(self.con, self.pid)[0]
        r = platz.vorbereiten(p, self.repo, f"paket-A{aid}", aufgabe=aid)
        arbeitspaket.zustand_setzen(self.con, self.pid, "AMW", aid, "laeuft")
        with db.schreiben(self.con):
            vid = db.einfuegen(self.con, "plan_ereignis", projekt_id=self.pid, zeit_utc=db.jetzt(), von="AMW", art=disponent.VERMERK,
                               aufgabe_id=aid, text=json.dumps({"platz": 1, "basis": r["basis"], "zweig": f"paket-A{aid}",
                                                                "starter_pid": 999999, "start_utc": db.jetzt()}))
        return p, r["basis"], vid

    def ausfall_lauf(self, art):
        aid = self.paket()
        p, basis, vid = self.vorbereitet(aid)
        with open(os.path.join(p["klon"], "lib", "rechnen.py"), "w", encoding="utf-8", newline="\n") as f:
            f.write("def plus(a, b):\n    return a + b  # halb fertig\n")                       # Arbeit im Klon, die bleiben muss
        zeilen, rc = AUSFAELLE[art]
        os.makedirs(arbeiter.ordner(p), exist_ok=True)
        lauf = lauf_aus(os.path.join(arbeiter.ordner(p), "lauf.jsonl"), zeilen, rc)
        with mock.patch.object(arbeiter, "laufen", return_value=lauf) as laufen:
            self.assertEqual(disponent.starter(self.pid, aid, 1, lauf_schlange=False, basis=basis, vid=vid), "Ausfall")
        laufen.assert_called_once()                                                          # kein zweiter Lauf, keine Prüfung C
        return aid, p, basis, vid

    def pruefe(self, art):
        aid, p, basis, vid = self.ausfall_lauf(art)
        # Paket und Platz stehen unverändert: laeuft, Platz belegt, Vermerk unverändert, Arbeit im Klon
        self.assertEqual(arbeitspaket.lesen(self.con, aid)["zustand"], "laeuft")
        self.assertEqual(disponent.belegte_plaetze(self.con, self.pid), {1: aid})
        self.assertEqual((disponent.vermerk(self.con, self.pid, aid) or {})["basis"], basis)
        with open(os.path.join(p["klon"], "lib", "rechnen.py"), encoding="utf-8") as f:
            self.assertIn("halb fertig", f.read())
        self.assertFalse(self.con.execute("SELECT 1 FROM plan_ereignis WHERE aufgabe_id = ? AND art = 'paket_entscheidung'",
                                          (aid,)).fetchone())                       # keine Entscheidung → nichts archiviert
        # zählt nicht zur Fehlserie: kein Ende aus „laeuft“
        self.assertEqual(waechter._letzte_enden(self.con, self.pid, nach=0), [])
        # der Mensch bekommt Bescheid, mit dem Grund und dem Weg weiter
        n = self.con.execute("SELECT n.kurz, n.text, group_concat(e.agent) AS an FROM nachricht n JOIN empfang e ON e.nachricht_id = n.id"
                             " WHERE n.aufgabe_id = ? GROUP BY n.id ORDER BY n.id DESC", (aid,)).fetchone()
        self.assertEqual(n["an"], kern.ENTWICKLER)
        self.assertEqual(n["kurz"], f"Headless angehalten: {art} (A{aid})")
        self.assertIn("amw waechter weiter", n["text"])
        self.assertEqual((disponent.ausfall_offen(self.con, self.pid, aid) or {}).get("art"), art)
        # keine neuen Starts: Regel 17 für jedes andere Paket
        b = self.paket("anderes", bereiche="doc/")
        antwort = waechter.pruefen(self.con, self.pid, b, limit=0)
        self.assertEqual((antwort["regel"], antwort["warten"]), (17, True))
        self.assertIn(f"Ausfall {art} bei A{aid}", antwort["grund"])

    def test_anmeldung(self):
        self.pruefe("Anmeldung")

    def test_netz(self):
        self.pruefe("Netz")

    def test_limit(self):
        self.pruefe("Limit")

    def test_runde_laesst_stehen_und_weiter_stoesst_neu_an(self):
        aid, p, basis, vid = self.ausfall_lauf("Limit")
        with mock.patch("subprocess.Popen") as popen:
            aus = disponent.runde(self.con)
        popen.assert_not_called()                                                            # nicht verwaist, nicht E1, kein Start
        self.assertFalse(any("E1" in x or "gestartet" in x for x in aus), aus)
        self.assertEqual(arbeitspaket.lesen(self.con, aid)["zustand"], "laeuft")
        waechter.weiter(self.con, self.pid, kern.ENTWICKLER)                                 # so gibt der Mensch die Starts wieder frei
        proc = mock.Mock(pid=4343)
        with mock.patch("subprocess.Popen", return_value=proc) as popen:
            aus = disponent.runde(self.con)
        self.assertIn(f"A{aid}: nach dem Ausfall neu angestoßen auf Headless 1 (Starter 4343)", aus)
        befehl = popen.call_args[0][0]
        self.assertNotIn("--nachholen", befehl)
        self.assertEqual(befehl[befehl.index("--basis") + 1], basis)                          # gleicher Vermerk, gleiche Basis
        self.assertEqual(befehl[befehl.index("--vermerk") + 1], str(vid))
        self.assertEqual((disponent.vermerk(self.con, self.pid, aid) or {})["starter_pid"], 4343)
        self.assertIsNone(disponent.ausfall_offen(self.con, self.pid, aid))
        self.assertEqual(waechter._letzte_enden(self.con, self.pid, nach=0), [])

    def test_auslieferung_wartet_nicht_auf_ein_stehendes_paket(self):
        """P941: ein Paket, das nach einem Ausfall steht, hat keinen Prozess – die Auslieferung zählt es nicht als laufend; ein
        anderes laufendes p-Paket zählt weiter."""
        aid, p, basis, vid = self.ausfall_lauf("Netz")
        self.assertEqual(waechter.vor_auslieferung(self.con, frist_s=0, schlafen=lambda s: None), (True, []))
        b = self.paket("anderes", bereiche="doc/")
        arbeitspaket.zustand_setzen(self.con, self.pid, "AMW", b, "laeuft")
        self.assertEqual(waechter.vor_auslieferung(self.con, frist_s=0, schlafen=lambda s: None), (False, [b]))

    def test_gewoehnlicher_abbruch_bleibt_e1(self):
        """Gegenprobe: ein Absturz ohne Ausfall-Zeichen ist weiter E1 (zählt zur Fehlserie), keine Regel 17."""
        aid = self.paket()
        p, basis, vid = self.vorbereitet(aid)
        os.makedirs(arbeiter.ordner(p), exist_ok=True)
        lauf = lauf_aus(os.path.join(arbeiter.ordner(p), "lauf.jsonl"),
                        [INIT, {"type": "result", "subtype": "error_during_execution", "is_error": True, "result": ""}], 1)
        with mock.patch.object(arbeiter, "laufen", return_value=lauf):
            self.assertEqual(disponent.starter(self.pid, aid, 1, lauf_schlange=False, basis=basis, vid=vid), "E1")
        self.assertIsNone(waechter.zustand()["pause"])
        self.assertEqual(waechter._letzte_enden(self.con, self.pid, nach=0), ["abgebrochen"])


if __name__ == "__main__":
    unittest.main()
