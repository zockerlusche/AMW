"""A2376 (Marcel 02.12. 06:16, TL #38331, Beschluss zu TH158 „ja 1, los“): Wer anlegt, räumt weg. In <platz_wurzel> (heute
F:\\amw-work) lagen Hunderte alte Arbeitsordner. Ist ein Paket fertig (live) oder verworfen, entfernt die AMW seine Arbeitsordner
selbst – Worktrees mit git worktree remove + prune, Ordner ohne git (bilder-*, *-probe …) als Ganzes. Nur ohne ungesicherte Änderungen,
ohne Commit, den nur dieser Ordner hat, ohne laufenden oder wartenden Lauf; nie main, der Live-Ordner, buendel/nachtlauf oder der
Arbeitsordner eines Agenten. Im Zweifel bleibt der Ordner und steht mit Grund im Ergebnis. Die Altlast räumt die erste Runde – vorher
die Liste mit Größe je Ordner und Summe als Dokument, danach „frei auf F: vorher/nachher“ an den Lead. Die Größe des Work-Verzeichnisses
je Projekt misst jede Runde (die Anzeige im Betrieb folgt nach dem neuen Leitstand)."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import json
import os
import subprocess
import tempfile
import unittest
from unittest import mock

from amw import db, dokumente, kern, work_aufraeumen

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
        self.ordner = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.ordner.cleanup)
        o = self.ordner.name
        self.repo = os.path.join(o, "live")                  # der Live-Ordner des Projekts (main)
        self.work = os.path.join(o, "work")                  # platz_wurzel
        os.makedirs(self.work)
        u = mock.patch.dict(os.environ, {"AMW_DB": os.path.join(o, "amw.db"), "AMW_WORK": self.work,
                                         "LOCALAPPDATA": os.path.join(o, "lokal")})
        u.start()
        self.addCleanup(u.stop)
        git(o, "init", "-q", "-b", "main", self.repo)
        schreiben(os.path.join(self.repo, "a.txt"))
        git(self.repo, "add", "a.txt")
        git(self.repo, "commit", "-q", "-m", "eins")
        self.con = db.anlegen(os.environ["AMW_DB"])
        self.addCleanup(self.con.close)
        with db.schreiben(self.con):
            self.pid = db.einfuegen(self.con, "projekt", name="Mein Spiel", angelegt_utc=db.jetzt(), pfad_repo=self.repo,
                                    einstellungen=json.dumps({"platz_wurzel": self.work}))
        kern.agent_neu(self.con, self.pid, "TL", rolle="lead")
        kern.agent_neu(self.con, self.pid, "CC1")
        self.fertig = self.aufgabe("fertig")
        self.verworfen = self.aufgabe("verworfen")
        self.offen = self.aufgabe("laeuft")

    def aufgabe(self, status):
        nr = kern.aufgabe_neu(self.con, self.pid, "TL", f"Paket {status}", agent="CC1")
        with db.schreiben(self.con):
            self.con.execute("UPDATE aufgabe SET status = ?, beleg = 'abc1234' WHERE id = ?", (status, nr))
        return nr

    def baum(self, name, zweig=None, detached=False):
        """Worktree des Live-Repos unter work/<name> – eigener Zweig oder losgelöst."""
        pfad = os.path.join(self.work, name)
        if detached:
            git(self.repo, "worktree", "add", "-q", "--detach", pfad, "main")
        else:
            git(self.repo, "worktree", "add", "-q", "-b", zweig or f"zweig-{name}", pfad, "main")
        return pfad

    def ordner_ohne_git(self, name, kb=4):
        pfad = os.path.join(self.work, name)
        schreiben(os.path.join(pfad, "bild.png"), "0", kb * 1024)
        return pfad

    def runde(self, **kw):
        return work_aufraeumen.runde(self.con, **kw)

    def gruende(self, erg):
        return {os.path.basename(b["pfad"]): b["grund"] for b in erg["projekte"][str(self.pid)]["bleibt"]}

    def entfernt(self, erg):
        return {os.path.basename(e["pfad"]) for e in erg["projekte"][str(self.pid)]["entfernt"]}


class Wegraeumen(Grund):
    def test_fertiges_paket_mit_sauberem_worktree_wird_entfernt(self):
        pfad = self.baum(f"a{self.fertig}")
        erg = self.runde()
        self.assertFalse(os.path.exists(pfad))
        self.assertIn(f"a{self.fertig}", self.entfernt(erg))
        self.assertNotIn(pfad.replace("\\", "/").lower(), git(self.repo, "worktree", "list").replace("\\", "/").lower())
        self.assertIn(f"zweig-a{self.fertig}", git(self.repo, "branch", "--list"))     # der Zweig bleibt – nur der Ordner geht

    def test_verworfenes_paket_und_alle_namensformen(self):
        n = self.verworfen
        namen = [f"a{n}-gegen", f"a{n}-v2-gegen-alt-3", f"ccamw-a{n}", f"a{n}-probe"]
        for name in namen:
            self.baum(name)
        bilder = self.ordner_ohne_git(f"bilder-a{n}-bestand-1")
        erg = self.runde()
        self.assertEqual(self.entfernt(erg), set(namen) | {f"bilder-a{n}-bestand-1"})
        self.assertFalse(os.path.exists(bilder))

    def test_zuordnung_ueber_den_zweig(self):
        pfad = self.baum("probe-x", zweig=f"ccamw-a{self.fertig}")
        self.runde()
        self.assertFalse(os.path.exists(pfad))

    def test_worktree_mit_geaenderter_datei_bleibt(self):
        pfad = self.baum(f"a{self.fertig}")
        schreiben(os.path.join(pfad, "a.txt"), "geändert")
        erg = self.runde()
        self.assertTrue(os.path.isdir(pfad))
        self.assertIn("ungesicherte Änderungen", self.gruende(erg)[f"a{self.fertig}"])

    def test_worktree_mit_neuer_datei_bleibt(self):
        pfad = self.baum(f"a{self.fertig}")
        schreiben(os.path.join(pfad, "neu.txt"))
        erg = self.runde()
        self.assertTrue(os.path.isdir(pfad))
        self.assertIn("ungesicherte Änderungen", self.gruende(erg)[f"a{self.fertig}"])

    def test_commit_nur_in_diesem_ordner_bleibt(self):
        pfad = self.baum(f"a{self.fertig}", detached=True)
        schreiben(os.path.join(pfad, "b.txt"))
        git(pfad, "add", "b.txt")
        git(pfad, "commit", "-q", "-m", "nur hier")
        erg = self.runde()
        self.assertTrue(os.path.isdir(pfad))
        self.assertIn("Commit", self.gruende(erg)[f"a{self.fertig}"])

    def test_losgeloester_stand_auf_main_wird_entfernt(self):
        pfad = self.baum(f"a{self.fertig}-rot", detached=True)
        self.runde()
        self.assertFalse(os.path.exists(pfad))

    def test_ordner_mit_laufendem_oder_wartendem_lauf_bleibt(self):
        for status, name in (("laeuft", f"a{self.fertig}"), ("angemeldet", f"a{self.fertig}-gegen")):
            pfad = self.baum(name)
            with db.schreiben(self.con):
                db.einfuegen(self.con, "lauf", projekt_id=self.pid, agent="CC1", beschreibung="Probe", status=status,
                             angemeldet_utc=db.jetzt(), ordner=os.path.join(pfad, "tests"))
        erg = self.runde()
        g = self.gruende(erg)
        for name in (f"a{self.fertig}", f"a{self.fertig}-gegen"):
            self.assertTrue(os.path.isdir(os.path.join(self.work, name)))
            self.assertIn("Lauf", g[name])

    def test_fertiger_lauf_haelt_nicht_auf(self):
        """… wenn er älter als 24 h ist (A2460, LEHRE aus A2461: ein Lauf der letzten 24 h hält den Ordner)."""
        pfad = self.baum(f"a{self.fertig}")
        with db.schreiben(self.con):
            db.einfuegen(self.con, "lauf", projekt_id=self.pid, agent="CC1", beschreibung="Probe", status="fertig",
                         angemeldet_utc="2020-01-01T00:00:00Z", ordner=pfad)
        self.runde()
        self.assertFalse(os.path.exists(pfad))

    def test_ordner_ohne_paket_zuordnung_bleibt(self):
        namen = ["dev2", "tl-probe", "bestand-probe-1638", "ccamw3-proben", "basis-1213", "platz1", "platz1-daten"]
        kopien = {"dev2", "tl-probe", "basis-1213"}                    # A2460: Kopien – vor der Freigabe nur Vorschlag
        for name in namen:
            self.ordner_ohne_git(name)
        erg = self.runde()
        g = self.gruende(erg)
        vorschlag = {os.path.basename(x["pfad"]) for x in erg["projekte"][str(self.pid)]["vorschlag"]}
        self.assertEqual(vorschlag, kopien)
        for name in namen:
            self.assertTrue(os.path.isdir(os.path.join(self.work, name)), name)
            if name not in kopien:
                self.assertIn("kein Paket", g[name])

    def test_paket_noch_offen_bleibt(self):
        pfad = self.baum(f"a{self.offen}")
        erg = self.runde()
        self.assertTrue(os.path.isdir(pfad))
        self.assertIn("offen", self.gruende(erg)[f"a{self.offen}"])

    def test_paket_eines_anderen_projekts_bleibt(self):
        with db.schreiben(self.con):
            anderes = db.einfuegen(self.con, "projekt", name="Anderes", angelegt_utc=db.jetzt())
            self.con.execute("UPDATE aufgabe SET projekt_id = ? WHERE id = ?", (anderes, self.fertig))
        pfad = self.baum(f"a{self.fertig}")
        self.runde()
        self.assertTrue(os.path.isdir(pfad))

    def test_unbekannte_nummer_bleibt(self):
        pfad = self.ordner_ohne_git("a99999")
        erg = self.runde()
        self.assertTrue(os.path.isdir(pfad))
        self.assertIn("kein Paket", self.gruende(erg)["a99999"])

    def test_arbeitsordner_eines_agenten_bleibt(self):
        pfad = self.baum(f"a{self.fertig}")
        with db.schreiben(self.con):
            self.con.execute("UPDATE agent SET ordner = ? WHERE kennung = 'CC1'", (pfad,))
        erg = self.runde()
        self.assertTrue(os.path.isdir(pfad))
        self.assertIn("Agent", self.gruende(erg)[f"a{self.fertig}"])

    def test_zusatzordner_eines_agenten_bleibt(self):
        pfad = self.ordner_ohne_git(f"bilder-a{self.fertig}-1")
        with db.schreiben(self.con):
            self.con.execute("UPDATE agent SET zusatzordner = ? WHERE kennung = 'CC1'", (json.dumps([os.path.join(pfad, "x")]),))
        self.runde()
        self.assertTrue(os.path.isdir(pfad))

    def test_eigener_klon_bleibt(self):
        pfad = os.path.join(self.work, f"a{self.fertig}-klon")
        git(self.ordner.name, "clone", "-q", self.repo, pfad)
        erg = self.runde()
        self.assertTrue(os.path.isdir(pfad))
        self.assertIn("Klon", self.gruende(erg)[f"a{self.fertig}-klon"])

    def test_ordner_ohne_git_mit_worktree_darin_bleibt(self):
        aussen = os.path.join(self.work, f"bilder-a{self.fertig}-2")
        git(self.repo, "worktree", "add", "-q", "--detach", os.path.join(aussen, "innen"), "main")
        erg = self.runde()
        self.assertTrue(os.path.isdir(aussen))
        self.assertIn("git", self.gruende(erg)[f"bilder-a{self.fertig}-2"])

    def test_nie_live_ordner_buendel_nachtlauf(self):
        with db.schreiben(self.con):                       # Live-Ordner unter der Wurzel (Fehleinstellung): bleibt trotzdem
            self.con.execute("UPDATE projekt SET pfad_repo = ? WHERE id = ?", (os.path.join(self.work, f"a{self.fertig}-live"), self.pid))
        for name in (f"a{self.fertig}-live", "buendel", "nachtlauf", "_archiv"):
            self.ordner_ohne_git(name)
        self.runde()
        for name in (f"a{self.fertig}-live", "buendel", "nachtlauf", "_archiv"):
            self.assertTrue(os.path.isdir(os.path.join(self.work, name)), name)

    def test_dateien_auf_oberster_ebene_bleiben(self):
        schreiben(os.path.join(self.work, f"erhebung-a{self.fertig}-1.jsonl"))
        self.runde()
        self.assertTrue(os.path.isfile(os.path.join(self.work, f"erhebung-a{self.fertig}-1.jsonl")))

    def test_ohne_platz_wurzel_nichts(self):
        with db.schreiben(self.con):
            self.con.execute("UPDATE projekt SET einstellungen = '{}' WHERE id = ?", (self.pid,))
        pfad = self.baum(f"a{self.fertig}")
        erg = self.runde()
        self.assertTrue(os.path.isdir(pfad))
        self.assertNotIn(str(self.pid), erg["projekte"])


class Altlast(Grund):
    def test_erste_runde_liste_als_dokument_vorher_dann_meldung(self):
        weg = self.baum(f"a{self.fertig}")
        bleibt = self.ordner_ohne_git("notizen", kb=8)                  # A2460: dev2 ist jetzt eine Kopie (Vorschlag)
        reihe = []
        echt_ablegen, echt_entfernen = dokumente.ablegen, work_aufraeumen.entfernen

        def ablegen(*a, **k):
            reihe.append(("dokument", os.path.isdir(weg)))
            return echt_ablegen(*a, **k)

        def entfernen(e):
            reihe.append(("weg", e["pfad"]))
            return echt_entfernen(e)
        with mock.patch.object(dokumente, "ablegen", ablegen), mock.patch.object(work_aufraeumen, "entfernen", entfernen):
            erg = self.runde()
        self.assertEqual(reihe[0], ("dokument", True))                 # die Liste liegt, bevor etwas weggeräumt wird
        self.assertEqual([r[0] for r in reihe[1:]], ["weg"])
        p = erg["projekte"][str(self.pid)]
        self.assertTrue(p["altlast"])
        d = dokumente.liste(self.con, self.pid)
        self.assertEqual(len(d), 1)
        with open(p["liste"], encoding="utf-8") as f:
            md = f.read()
        self.assertIn(f"a{self.fertig}", md)
        self.assertIn("notizen", md)
        self.assertIn("Summe", md)
        self.assertIn("kein Paket", md)
        self.assertTrue(os.path.isdir(bleibt))
        m = self.con.execute("SELECT kurz, text FROM nachricht n JOIN empfang e ON e.nachricht_id = n.id WHERE e.agent = 'TL'"
                             " AND n.kurz LIKE 'Arbeitsordner%'").fetchall()
        self.assertEqual(len(m), 1)
        self.assertIn("vorher", m[0][0])
        self.assertIn("nachher", m[0][0])
        self.assertIsNotNone(p["frei_vorher"])
        self.assertIsNotNone(p["frei_nachher"])

    def test_zweite_runde_ohne_liste_und_ohne_meldung(self):
        self.runde()
        pfad = self.baum(f"a{self.verworfen}")
        erg = self.runde()
        self.assertFalse(os.path.exists(pfad))
        self.assertFalse(erg["projekte"][str(self.pid)]["altlast"])
        self.assertEqual(len([d for d in dokumente.liste(self.con, self.pid) if "A2376" in (d["titel"] or "")]), 1)   # A2460: KR14-Liste zählt nicht
        n = self.con.execute("SELECT count(*) FROM nachricht WHERE kurz LIKE 'Arbeitsordner%'").fetchone()[0]
        self.assertEqual(n, 1)

    def test_probe_raeumt_nichts(self):
        pfad = self.baum(f"a{self.fertig}")
        erg = self.runde(probe=True)
        self.assertTrue(os.path.isdir(pfad))
        self.assertIn(f"a{self.fertig}", {os.path.basename(e["pfad"]) for e in erg["projekte"][str(self.pid)]["weg"]})
        self.assertTrue(work_aufraeumen.altlast_offen(self.pid))


class Ausserhalb(Grund):
    """A2659: Worktrees des Projekts außerhalb von platz_wurzel (früher neben dem Projektordner angelegt) – gemeldet, nie angefasst."""
    def test_worktree_neben_dem_projektordner_gemeldet_und_bleibt(self):
        draussen = os.path.join(self.ordner.name, f"live-a{self.fertig}")         # fertiges Paket – trotzdem nicht anfassen
        git(self.repo, "worktree", "add", "-q", "-b", f"a{self.fertig}", draussen, "main")
        drinnen = self.baum(f"a{self.offen}")
        erg = self.runde()
        p = erg["projekte"][str(self.pid)]
        self.assertTrue(os.path.isdir(draussen))
        self.assertEqual([(os.path.normcase(x["pfad"]), x["zweig"], x["grund"]) for x in p["ausserhalb"]],
                         [(os.path.normcase(os.path.normpath(draussen)), f"a{self.fertig}", "außerhalb – bleibt")])
        self.assertTrue(os.path.isdir(drinnen))                                    # unter platz_wurzel: nicht „außerhalb“
        zeilen = [z for z in work_aufraeumen.protokoll() if z["art"] == "ausserhalb"]
        self.assertEqual(len(zeilen), 1, zeilen)
        self.assertEqual(zeilen[0]["grund"], "außerhalb – bleibt")
        self.assertIn(f"live-a{self.fertig}", work_aufraeumen.uebersicht_md(erg))

    def test_probe_meldet_ohne_protokoll(self):
        draussen = os.path.join(self.ordner.name, "live-x")
        git(self.repo, "worktree", "add", "-q", "-b", "x", draussen, "main")
        erg = self.runde(probe=True)
        self.assertEqual(len(erg["projekte"][str(self.pid)]["ausserhalb"]), 1)
        self.assertEqual([z for z in work_aufraeumen.protokoll() if z["art"] == "ausserhalb"], [])
        self.assertTrue(os.path.isdir(draussen))

    def test_ohne_fremde_worktrees_leer(self):
        self.assertEqual(self.runde()["projekte"][str(self.pid)]["ausserhalb"], [])


class Groesse(Grund):
    def test_groesse_je_projekt_gemessen_und_gemerkt(self):
        self.ordner_ohne_git("dev2", kb=64)
        self.assertIsNone(work_aufraeumen.groesse(self.pid))
        self.runde()
        g = work_aufraeumen.groesse(self.pid)
        self.assertGreaterEqual(g, 64 * 1024)
        self.assertLess(g, 10 * 2 ** 20)


if __name__ == "__main__":
    unittest.main()
