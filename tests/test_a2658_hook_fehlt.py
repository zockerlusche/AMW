"""A2658 (Marcel 07.12. 17:06, Lead #42698): CCamw3 arbeitete sichtbar an A2657, der Leitstand warnte „still seit 18,6 h“. Befund: der
Puls war frisch, aber Hook-Ereignisse kamen seit dem Vortag nicht an; verteilen.aktivitaet_agent zählt den Puls bewusst nicht (A2316).

Soll:
1. Dateiänderung im Arbeitsbaum des Pakets (git worktree, Zweig a<Nummer>…, jüngste mtime, billig und kurz gemerkt) zählt als
   Aktivität – „still“ nur, wenn alle Fakten alt sind (Hook-Ereignis, Commit, Lauf, Nachricht, Datei).
2. Hook-Ereignisse fehlen: der Agent hat nach seinem letzten Hook-Ereignis nachweislich etwas getan (Nachricht, Lauf,
   Datei – länger als HOOK_MIN danach), während der Prozess lebt (Puls frisch). Dann zeigt der Leitstand statt „still“ „Hook-Ereignisse
   fehlen – Hook prüfen“, und der Lead bekommt es einmal je Sitzung – keine Rückfrage an den Agenten, kein Push an den Menschen.
   Nur Puls frisch und sonst nichts nach dem letzten Ereignis heißt: er wartet am Prompt – das bleibt „still“ (der Puls kommt vom
   Dienst, solange der Prozess lebt, auch im Leerlauf).
Eine Stelle: verteilen.aktivitaet_agent / ruhig und workbench.aktiv_felder lesen dasselbe."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import json
import os
import subprocess
import time
from unittest import mock

from amw import db, verteilen, workbench
from tests.test_kernmotor import Grund, iso

KEIN_FENSTER = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def git(*args, cwd):
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, stdin=subprocess.DEVNULL, creationflags=KEIN_FENSTER)


class HookFehlt(Grund):
    def setUp(self):
        super().setUp()
        leeren = getattr(verteilen, "merker_leeren", lambda: None)    # Test zuerst: ohne den Bau prüfen die Asserts, nicht das Fehlen
        leeren()
        self.addCleanup(leeren)
        self.leeren = leeren
        self.aid = self.paket("CC1", "Wächter-Test")
        with db.schreiben(self.con):                                 # Beginn vor 10 h – sonst zählt der Beginn als Aktivität
            self.con.execute("UPDATE aufgabe SET begonnen_utc = ? WHERE id = ?", (iso(time.time() - 36000), self.aid))
        repo = os.path.join(self.ordner.name, "repo")
        os.makedirs(repo)
        git("init", "-q", "-b", "main", cwd=repo)
        git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", "start", cwd=repo)
        self.baum = os.path.join(self.ordner.name, f"a{self.aid}")
        git("worktree", "add", "-q", "-b", f"a{self.aid}-v2", self.baum, cwd=repo)
        self.datei = os.path.join(self.baum, "x.py")
        with open(self.datei, "w", encoding="utf-8") as f:
            f.write("x = 1\n")
        with db.schreiben(self.con):
            self.con.execute("UPDATE projekt SET einstellungen = ? WHERE id = ?", (json.dumps({"co_entwickler": "CO", "ordner": repo}), self.pid))
        self.datei_alter(600)

    def datei_alter(self, minuten):
        t = time.time() - minuten * 60
        for p in (self.datei, self.baum):
            os.utime(p, (t, t))
        self.leeren()

    def s(self, puls_vor_min=0, ereignis_vor_min=600):
        sid = self.sitzung("CC1", "prompt", vor_min=ereignis_vor_min)
        with db.schreiben(self.con):
            self.con.execute("UPDATE sitzung SET letzter_puls_utc = ? WHERE id = ?", (iso(time.time() - puls_vor_min * 60), sid))
        return self.con.execute("SELECT * FROM sitzung WHERE id = ?", (sid,)).fetchone()

    def nachricht(self, vor_min):
        with db.schreiben(self.con):
            db.einfuegen(self.con, "nachricht", projekt_id=self.pid, von="CC1", art="info", kurz="Stand", zeit_utc=iso(time.time() - vor_min * 60))

    def ruhig(self):
        return verteilen.ruhig(self.con, self.pid, time.time())

    def an(self, k):
        return [r["kurz"] for r in self.con.execute("SELECT n.kurz FROM nachricht n JOIN empfang e ON e.nachricht_id = n.id"
                                                    " WHERE n.projekt_id = ? AND e.agent = ? AND n.von = 'AMW'", (self.pid, k))]

    def test_baum_des_pakets_aus_git(self):
        self.assertEqual([os.path.normcase(os.path.abspath(p)) for p in verteilen.paket_baeume(self.con, self.pid).get(self.aid, [])],
                         [os.path.normcase(os.path.abspath(self.baum))])
        porzellan = "worktree F:/r\nHEAD 1\nbranch refs/heads/main\n\nworktree F:/w/a12\nHEAD 2\nbranch refs/heads/a12-v3\n\n" \
                    "worktree F:/w/x\nHEAD 3\nbranch refs/heads/a123x\n\nworktree F:/w/d\nHEAD 4\ndetached\n"
        self.assertEqual(verteilen.paket_baeume_aus(porzellan), {12: ["F:/w/a12"]})

    def test_zweig_mit_praefix(self):
        """P1563 (Lead): CCamw nennt seine Zweige ccamw-a2653 … – auch <Präfix>-a<Nummer> zählt; tl-live-1.231.0 und main nicht."""
        porzellan = "".join(f"worktree F:/w/{n}\nHEAD 1\nbranch refs/heads/{z}\n\n" for n, z in (
            ("c", "ccamw-a2653"), ("d", "ccamw-a2656-v2"), ("t", "tl-live-1.231.0"), ("m", "main"), ("x", "ccamw-a26x"), ("y", "dev-ba12")))
        self.assertEqual(verteilen.paket_baeume_aus(porzellan), {2653: ["F:/w/c"], 2656: ["F:/w/d"]})

    def test_datei_frisch_nicht_still(self):
        s = self.s()
        self.datei_alter(2)
        t, was, _ = verteilen.aktivitaet_agent(self.con, self.pid, "CC1", s)
        self.assertEqual(was, "Datei")
        self.assertLess(time.time() - verteilen.wartegrund._sek(t), 300)
        self.assertFalse([x for x in self.ruhig() if x.startswith(("Ruhig", "Steht"))])   # nicht still (der Hook-Hinweis darf kommen)
        self.assertFalse(workbench.aktiv_felder(self.con, self.pid, "CC1", s)["still_lang"])

    def test_alles_alt_still(self):
        s = self.s(puls_vor_min=0)                                  # Puls frisch: der Prozess lebt, wartet am Prompt
        r = self.ruhig()
        self.assertEqual(len(r), 1)
        self.assertIn("Ruhig CC1", r[0])                            # still wie bisher – kein Hook-Hinweis
        f = workbench.aktiv_felder(self.con, self.pid, "CC1", s)
        self.assertTrue(f["still_lang"])
        self.assertFalse(f["hook_fehlt"])

    def test_tut_etwas_ohne_hook_ereignis_hook_hinweis(self):
        s = self.s(puls_vor_min=0, ereignis_vor_min=1100)            # Ereignis von gestern
        self.nachricht(vor_min=60)                                   # danach hat er geschrieben – das Ereignis dazu fehlt
        f = workbench.aktiv_felder(self.con, self.pid, "CC1", s)
        self.assertTrue(f["hook_fehlt"])
        self.assertFalse(f["still_lang"])                            # statt „still“
        r = self.ruhig()
        self.assertEqual(len(r), 1)
        self.assertIn("Hook", r[0])
        self.assertEqual(self.an("CC1"), [])                         # keine Rückfrage an den Agenten
        self.assertEqual(len([k for k in self.an("TL") if "Hook-Ereignisse fehlen" in k]), 1)
        self.assertFalse(self.con.execute("SELECT 1 FROM plan_ereignis WHERE art = 'ruhig_push'").fetchone())
        self.assertEqual(self.ruhig(), [])                           # einmal je Sitzung
        self.assertEqual(len([k for k in self.an("TL") if "Hook-Ereignisse fehlen" in k]), 1)

    def test_prozess_weg_kein_hook_hinweis(self):
        s = self.s(puls_vor_min=120, ereignis_vor_min=1100)          # Puls alt: kein lebender Prozess – das ist kein Hook-Fehler
        self.nachricht(vor_min=60)
        self.assertFalse(workbench.aktiv_felder(self.con, self.pid, "CC1", s)["hook_fehlt"])


class EinrichtungFehlt(HookFehlt):
    """Ergänzung (Lead #42730, Marcel 17:12 „das Problem hatten wir gestern schon“): bei CCamw3 war der Arbeitsordner beim Aufräumen
    geleert – .claude/settings.local.json mit Hooks und Statuszeile fehlte. Erkennt die AMW „Hook-Ereignisse fehlen“, prüft sie den
    Agentenordner (agent.ordner, sonst sitzung.arbeitsordner) mit einrichtung.agenten_ordner_einrichten(schreiben=False). Fehlen Hooks
    oder Statuszeile: EINMAL eine Frage mit Knopf an den Menschen (A einrichten → die AMW richtet ein und bittet den Agenten um
    Neustart, B lassen); ohne Ja schreibt sie nichts. Ist alles da: nur der Hinweis an den Lead."""

    def setUp(self):
        super().setUp()
        self.agent_ordner = os.path.join(self.ordner.name, "dev-cc1")
        os.makedirs(self.agent_ordner)
        with db.schreiben(self.con):
            self.con.execute("UPDATE agent SET ordner = ? WHERE projekt_id = ? AND kennung = 'CC1'", (self.agent_ordner, self.pid))

    def test_tut_etwas_ohne_hook_ereignis_hook_hinweis(self):
        self.skipTest("hier fehlt die Einrichtung im Ordner: Frage statt Lead-Meldung (Tests unten)")

    def fragen(self):
        return [r["kurz"] for r in self.con.execute("SELECT kurz FROM frage WHERE projekt_id = ? AND von = 'AMW'", (self.pid,))]

    def test_ordner_ohne_einrichtung_frage_einmal(self):
        self.s(puls_vor_min=0, ereignis_vor_min=1100)
        self.nachricht(vor_min=60)
        r = self.ruhig()
        self.assertEqual(len(r), 1)
        (f,) = self.fragen()
        self.assertIn("CC1: AMW-Einrichtung im Ordner fehlt", f)
        self.assertFalse(os.path.exists(os.path.join(self.agent_ordner, ".claude")))   # ohne Ja schreibt die AMW nichts
        self.assertEqual(self.an("CC1"), [])
        self.assertEqual(self.ruhig(), [])
        self.assertEqual(len(self.fragen()), 1)                      # einmal

    def test_vollstaendig_eingerichtet_keine_frage(self):
        self.s(puls_vor_min=0, ereignis_vor_min=1100)
        self.nachricht(vor_min=60)
        with mock.patch("amw.einrichtung.agenten_ordner_einrichten", return_value=[]) as e:
            self.ruhig()
        self.assertFalse(e.call_args.kwargs.get("schreiben", True))
        self.assertEqual(self.fragen(), [])
        self.assertEqual(len([k for k in self.an("TL") if "Hook-Ereignisse fehlen" in k]), 1)

    def test_antwort_a_richtet_ein_und_bittet_um_neustart(self):
        from amw import kern
        self.s(puls_vor_min=0, ereignis_vor_min=1100)
        self.nachricht(vor_min=60)
        self.ruhig()
        fid = self.con.execute("SELECT id FROM frage WHERE projekt_id = ? AND von = 'AMW'", (self.pid,)).fetchone()[0]
        with mock.patch("amw.einrichtung.agenten_ordner_einrichten", return_value=["Hook Stop"]) as e:
            kern.frage_antworten(self.con, self.pid, fid, "option", "A", "seite")
        self.assertEqual(e.call_args.args[0], self.agent_ordner)
        self.assertTrue(e.call_args.kwargs.get("schreiben", True))
        self.assertTrue([k for k in self.an("CC1") if "neu starten" in k])
