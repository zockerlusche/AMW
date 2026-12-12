"""A2848 (Marcel 12.12., TL #46595): Liste je Projekt – Worktrees aller Projekt-Repos und Ordner in den Laufwerkswurzeln außerhalb
von Projekt- und Arbeitsordner, dazu der alte Temp-Ort <Work>/<projekt>/temp (vor A2847). Je Eintrag Pfad, Projekt, Paket mit Status,
Größe und „sicher wegräumbar“ nach den Regeln von work_aufraeumen (mit Grund). Ergebnis als Dokument (bericht) und Meldung an den
Lead. Nur lesend: nichts wird entfernt. Ordner im Temp-Pfad des Tests („laufwerk“ steht für die Laufwerkswurzel)."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import contextlib
import io
import json
import os
import subprocess
import tempfile
import unittest
from unittest import mock

from amw import ausserhalb, cli, db, dokumente, kern

OHNE_FENSTER = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def git(ordner, *args):
    r = subprocess.run(["git", "-C", ordner, *args], capture_output=True, text=True, stdin=subprocess.DEVNULL,
                       creationflags=OHNE_FENSTER, env={**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t",
                                                        "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"})
    assert r.returncode == 0, (args, r.stdout, r.stderr)
    return r.stdout.strip()


def schreiben(pfad, text="x", n=1):
    os.makedirs(os.path.dirname(pfad), exist_ok=True)
    with open(pfad, "w", encoding="utf-8", newline="\n") as f:
        f.write(text * n)


class Grund(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        self.lw = os.path.join(self.tmp.name, "laufwerk")
        self.repo = os.path.join(self.lw, "amw")                   # Projektordner (Live-Repo)
        self.work = os.path.join(self.lw, "amw-work")              # Arbeitsordner
        os.makedirs(self.work)
        u = mock.patch.dict(os.environ, {"AMW_DB": os.path.join(self.tmp.name, "amw.db"), "AMW_WORK": self.work,
                                         "LOCALAPPDATA": os.path.join(self.tmp.name, "lokal")})
        u.start()
        self.addCleanup(u.stop)
        for k in ("AMW_AGENT", "AMW_PROJEKT"):
            os.environ.pop(k, None)
        git(self.lw, "init", "-q", "-b", "main", self.repo)
        schreiben(os.path.join(self.repo, "a.txt"))
        git(self.repo, "add", "a.txt")
        git(self.repo, "commit", "-q", "-m", "eins")
        self.con = db.anlegen(os.environ["AMW_DB"])
        self.addCleanup(self.con.close)
        with db.schreiben(self.con):
            self.pid = db.einfuegen(self.con, "projekt", name="Mein Spiel", angelegt_utc=db.jetzt(), pfad_repo=self.repo,
                                    einstellungen=json.dumps({"ordner": self.repo, "platz_wurzel": self.work}))
        kern.agent_neu(self.con, self.pid, "TL", rolle="lead")
        kern.agent_neu(self.con, self.pid, "CC1")
        self.fertig = self.aufgabe("fertig")
        self.offen = self.aufgabe("laeuft")

    def aufgabe(self, status):
        nr = kern.aufgabe_neu(self.con, self.pid, "TL", f"Paket {status}", agent="CC1")
        with db.schreiben(self.con):
            self.con.execute("UPDATE aufgabe SET status = ?, beleg = 'abc1234' WHERE id = ?", (status, nr))
        return nr

    def baum(self, pfad, zweig):
        git(self.repo, "worktree", "add", "-q", "-b", zweig, pfad, "main")
        return pfad

    def je(self):
        return {os.path.normcase(os.path.normpath(x["pfad"])): x for x in ausserhalb.liste(self.con)}

    def eintrag(self, pfad):
        return self.je().get(os.path.normcase(os.path.normpath(pfad)))


class Liste(Grund):
    def test_worktree_im_arbeitsordner_zaehlt_nicht(self):
        self.baum(os.path.join(self.work, f"a{self.fertig}"), f"paket-A{self.fertig}")
        self.assertEqual(self.je(), {})

    def test_worktree_ausserhalb_fertiges_paket_sicher(self):
        draussen = os.path.join(self.tmp.name, "woanders", "baum")             # nicht in der Wurzel, nur über git worktree list
        self.baum(draussen, f"paket-A{self.fertig}")
        schreiben(os.path.join(draussen, "gross.bin"), "0", 2048)
        git(draussen, "add", "gross.bin")
        git(draussen, "commit", "-q", "-m", "gross")
        x = self.eintrag(draussen)
        self.assertIsNotNone(x)
        self.assertEqual((x["art"], x["projekt_id"], x["paket"], x["status"]), ("worktree", self.pid, self.fertig, "fertig"))
        self.assertGreaterEqual(x["bytes"], 2048)
        self.assertTrue(x["sicher"], x["grund"])
        self.assertIn(f"A{self.fertig}", x["grund"])

    def test_worktree_mit_aenderungen_nicht_sicher(self):
        draussen = self.baum(os.path.join(self.lw, f"a{self.fertig}-probe"), f"paket-A{self.fertig}")
        schreiben(os.path.join(draussen, "neu.txt"))
        x = self.eintrag(draussen)
        self.assertEqual(x["art"], "worktree")                                  # auch in der Wurzel: einmal, als Worktree
        self.assertEqual(len([k for k in self.je() if k == os.path.normcase(os.path.normpath(draussen))]), 1)
        self.assertFalse(x["sicher"])
        self.assertIn("ungesicherte Änderungen", x["grund"])

    def test_offenes_paket_nicht_sicher(self):
        draussen = self.baum(os.path.join(self.lw, "baum-offen"), f"paket-A{self.offen}")
        x = self.eintrag(draussen)
        self.assertEqual((x["paket"], x["status"]), (self.offen, "laeuft"))
        self.assertFalse(x["sicher"])
        self.assertIn("offen", x["grund"])

    def test_ordner_in_der_wurzel_aus_der_regel_wurzel(self):
        kram = os.path.join(self.lw, "kram")
        schreiben(os.path.join(kram, "datei.txt"), "x", 100)
        schreiben(os.path.join(self.lw, "lose.txt"))                            # eine Datei ist kein Ordner
        with mock.patch("amw.ordnerregeln.pruefen", wraps=ausserhalb.ordnerregeln.pruefen) as regeln:
            je = self.je()
        regeln.assert_called()                                                  # A2827 genutzt, nicht neu gesucht
        x = je[os.path.normcase(kram)]
        self.assertEqual((x["art"], x["paket"], x["bytes"]), ("wurzel", None, 100))
        self.assertFalse(x["sicher"])
        self.assertEqual(x["grund"], "kein Paket zugeordnet")
        self.assertNotIn(os.path.normcase(os.path.join(self.lw, "lose.txt")), je)
        self.assertNotIn(os.path.normcase(self.repo), je)
        self.assertNotIn(os.path.normcase(self.work), je)

    def test_ordner_in_der_wurzel_mit_git_nicht_sicher(self):
        klon = os.path.join(self.lw, f"a{self.fertig}-klon")
        git(self.lw, "init", "-q", klon)
        x = self.eintrag(klon)
        self.assertFalse(x["sicher"])
        self.assertIn("Klon", x["grund"])

    def test_alter_temp_ort(self):
        alt = os.path.join(self.work, "mein-spiel", "temp")
        schreiben(os.path.join(alt, "L5", "rest.txt"), "x", 300)
        schreiben(os.path.join(self.work, "temp", "L6", "neu.txt"))            # der heutige Ort (A2847) bleibt draußen
        je = self.je()
        x = je[os.path.normcase(alt)]
        self.assertEqual((x["art"], x["projekt_id"], x["bytes"]), ("temp", self.pid, 300))
        self.assertTrue(x["sicher"], x["grund"])
        self.assertNotIn(os.path.normcase(os.path.join(self.work, "temp")), je)

    def test_alter_temp_ort_mit_frischem_lauf_nicht_sicher(self):
        alt = os.path.join(self.work, "mein-spiel", "temp")
        schreiben(os.path.join(alt, "L5", "rest.txt"))
        with db.schreiben(self.con):
            db.einfuegen(self.con, "lauf", projekt_id=self.pid, agent="CC1", beschreibung="Probe", status="fertig",
                         angemeldet_utc=db.jetzt(), ordner=os.path.join(alt, "L5"))
        x = self.eintrag(alt)
        self.assertFalse(x["sicher"])
        self.assertIn("Lauf", x["grund"])

    def test_nur_lesen(self):
        draussen = self.baum(os.path.join(self.lw, f"a{self.fertig}"), f"paket-A{self.fertig}")
        alt = os.path.join(self.work, "mein-spiel", "temp")
        schreiben(os.path.join(alt, "x.txt"))
        self.assertTrue(all(x["sicher"] for x in ausserhalb.liste(self.con)))
        self.assertTrue(os.path.isdir(draussen))
        self.assertTrue(os.path.isfile(os.path.join(alt, "x.txt")))
        self.assertIn(os.path.basename(draussen), git(self.repo, "worktree", "list"))


class Bericht(Grund):
    def test_dokument_und_meldung_an_den_lead(self):
        draussen = self.baum(os.path.join(self.lw, f"a{self.fertig}"), f"paket-A{self.fertig}")
        did, nid, eintraege = ausserhalb.bericht(self.con, self.pid)
        self.assertEqual(len(eintraege), 1)
        d = dokumente.dokument(self.con, self.pid, did)
        self.assertEqual(d["art"], "bericht")
        roh, endung = dokumente.inhalt(self.con, self.pid, did)
        self.assertEqual(endung, ".md")
        text = roh.decode("utf-8")
        self.assertIn(draussen, text)
        self.assertIn("Mein Spiel", text)
        self.assertIn(f"A{self.fertig} (fertig)", text)
        n = self.con.execute("SELECT kurz, dokument_id FROM nachricht WHERE id = ?", (nid,)).fetchone()
        self.assertEqual(n["dokument_id"], did)
        self.assertIn("1 sicher wegräumbar", n["kurz"])
        an = [r[0] for r in self.con.execute("SELECT agent FROM empfang WHERE nachricht_id = ?", (nid,))]
        self.assertEqual(an, ["TL"])
        self.assertTrue(os.path.isdir(draussen))

    def test_befehl(self):
        kram = os.path.join(self.lw, "kram")
        schreiben(os.path.join(kram, "datei.txt"))
        aus = io.StringIO()
        with contextlib.redirect_stdout(aus), contextlib.redirect_stderr(io.StringIO()):
            rc = cli.main(["--projekt", "Mein Spiel", "--von", "CC1", "rechner", "ausserhalb"])
        self.assertEqual(rc, 0)
        self.assertIn(kram, aus.getvalue())
        self.assertIn("nichts entfernt", aus.getvalue())
        self.assertEqual(len(dokumente.liste(self.con, self.pid, "bericht")), 1)
        self.assertTrue(os.path.isdir(kram))


if __name__ == "__main__":
    unittest.main()
