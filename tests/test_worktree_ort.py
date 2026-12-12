"""git worktree add nur im Arbeitsordner (Paket 2850, Marcel 12.12. 06:20/06:25, TL #46595): Im Projektordner wird das Projekt erstellt,
im Arbeitsordner liegt alles Temporäre – sonst nirgends. Der PreToolUse-Hook (amw/hook.py) blockiert `git worktree add` mit einem Ziel
außerhalb des Arbeitsordners des Projekts und nennt den richtigen Pfad (<Arbeitsordner>/<name>); fehlt der Arbeitsordner, blockiert er
jedes worktree add mit Hinweis. Pfadprüfung über amw/ordnerregeln.py. Headless: der Arbeiter darf überhaupt kein git (Sperrliste)."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import json
import os
import tempfile
import unittest
from unittest import mock

from amw import arbeiter, db, hook

ARBEIT = "F:\\amw-work"


class Pruefen(unittest.TestCase):
    def nein(self, befehl, cwd="F:\\amw", arbeit=ARBEIT):
        """Der Grund der Abweisung – „“ heißt erlaubt."""
        return hook.worktree_pruefen(befehl, cwd, arbeit) or ""

    def test_innen_erlaubt(self):
        for befehl in ("git worktree add F:/amw-work/sdk/a1 -b a1 main", 'git worktree add "F:\\amw-work\\sdk\\a1" main',
                       "git worktree add --detach F:\\amw-work\\sdk\\a1-rot abc123", "git -C F:/amw worktree add F:/amw-work/x main"):
            with self.subTest(befehl=befehl):
                self.assertFalse(self.nein(befehl))

    def test_aussen_blockiert_mit_richtigem_pfad(self):
        for befehl in ("git worktree add F:/anderes/a1 -b a1 main", "git worktree add -b a1 C:\\temp\\a1 main",
                       "cd F:/amw && git worktree add F:/amw-workx/a1 main"):
            with self.subTest(befehl=befehl):
                grund = self.nein(befehl)
                self.assertTrue(grund)
                self.assertIn("F:\\amw-work\\a1", grund)                       # <Arbeitsordner>/<name>

    def test_relativ_gegen_den_ordner_des_befehls(self):
        self.assertTrue(self.nein("git worktree add ../a1 main", cwd="F:\\amw"))          # F:\a1 – Wurzel
        self.assertFalse(self.nein("git worktree add sdk/a1 main", cwd=ARBEIT))

    def test_laufwerkswurzel_blockiert(self):
        grund = self.nein("git worktree add F:/a1 main")
        self.assertTrue(grund)
        self.assertIn("F:\\amw-work\\a1", grund)

    def test_fehlender_arbeitsordner_blockiert_jedes(self):
        grund = self.nein("git worktree add F:/amw-work/sdk/a1 main", arbeit="")
        self.assertTrue(grund)
        self.assertIn("Arbeitsordner", grund)

    def test_anderes_bleibt_unberuehrt(self):
        for befehl in ("git worktree list", "git worktree remove --force F:/amw-work/sdk/a1", "git status", "python -m unittest"):
            with self.subTest(befehl=befehl):
                self.assertFalse(self.nein(befehl))


class Hook(unittest.TestCase):
    def setUp(self):
        self.ordner = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.ordner.cleanup)
        u = mock.patch.dict(os.environ, {"AMW_DB": os.path.join(self.ordner.name, "amw.db")})
        u.start()
        self.addCleanup(u.stop)
        con = db.anlegen(os.environ["AMW_DB"])
        with db.schreiben(con):
            self.pid = db.einfuegen(con, "projekt", name="P", angelegt_utc=db.jetzt(), einstellungen=json.dumps({"platz_wurzel": ARBEIT}))
        con.close()

    def antwort(self, befehl):
        e = {"hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_input": {"command": befehl}, "cwd": "F:\\amw"}
        with mock.patch.object(hook, "projekt_der_sitzung", return_value=self.pid):
            a = hook.worktree_ort(e)
        return (a or {}).get("hookSpecificOutput") or {}                     # {} heißt erlaubt

    def test_hook_weist_ab_mit_deny(self):
        a = self.antwort("git worktree add F:/anderes/a1 main")
        self.assertEqual(a["permissionDecision"], "deny")
        self.assertIn("F:\\amw-work\\a1", a["permissionDecisionReason"])
        self.assertEqual(self.antwort("git worktree add F:/amw-work/sdk/a1 main"), {})

    def test_arbeitsordner_ist_die_platz_wurzel_sonst_pfad_arbeit(self):
        con = db.verbinde()
        try:
            with db.schreiben(con):
                con.execute("UPDATE projekt SET einstellungen = '{}', pfad_arbeit = ? WHERE id = ?", ("F:\\P-Arbeit", self.pid))
        finally:
            con.close()
        a = self.antwort("git worktree add F:/amw-work/sdk/a1 main")        # ohne platz_wurzel: pfad_arbeit (eine Quelle, A2849)
        self.assertIn("F:\\P-Arbeit\\a1", a["permissionDecisionReason"])
        self.assertEqual(self.antwort("git worktree add F:/P-Arbeit/a1 main"), {})
        with open(hook.__file__, encoding="utf-8") as f:
            self.assertNotIn('"arbeitsordner"', f.read())                     # kein zweites Feld (TH156 Regel 13)


class Headless(unittest.TestCase):
    def test_arbeiter_darf_kein_git(self):
        gesperrt = arbeiter.befehl_sperren()
        self.assertIn("Bash(git *)", gesperrt)                                 # jedes git, also auch worktree add
        self.assertIn("Bash(git)", gesperrt)


if __name__ == "__main__":
    unittest.main()
