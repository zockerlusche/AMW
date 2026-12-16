"""A2463 (B3010 Teil b, neu gefasst nach B3011 – Marcel 06.12. 08:15): Fehlerweg für die Projekte, die die AMW vorantreibt.
- Projekteinstellungen: kurztest_befehl, gesundheit_befehl (Lead/Mensch), nacht_volltest, sofort_zurueck (Vorgabe aus), zurueck_frist_min.
- Der Kurztest meldet sich als kurzer Lauf an (Dauer kurztest_min) und rechnet neben Gesamtläufen; je Projekt sein kurztest_befehl.
- Nach dem Live eines Projekts: Gesundheits-Check rot → Meldung mit Frist an den Agenten des Pakets; Frist vorbei ohne Entscheidung →
  git revert als neue Version; sofort_zurueck = an → sofort; „reparieren“ hält das Paket live.
- Nacht-Volltest rot → Bisect über die Versions-Tags (nur rote Module), dann Fehlerweg nur für das schuldige Paket.
- Die AMW selbst bekommt keinen automatischen Rückweg."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import datetime
import inspect
import json
import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from amw import auslieferung, betrieb, cli, db, kern, zurueckrollen

FL = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def git(repo, *a):
    r = subprocess.run(["git", "-C", repo, "-c", "user.name=t", "-c", "user.email=t@t", *a], capture_output=True, text=True,
                       stdin=subprocess.DEVNULL, creationflags=FL)
    assert r.returncode == 0, r.stderr
    return r.stdout.strip()


def schreiben(repo, rel, text):
    with open(os.path.join(repo, rel), "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


class Grund(unittest.TestCase):
    """Projekt „Spiel“ mit main: v1.0.0 (Start) → v1.1.0 (A1: eins.py) → v1.2.0 (A2: zwei.py)."""

    def setUp(self):
        self.ordner = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.ordner.cleanup)
        self.repo = os.path.join(self.ordner.name, "projekt")
        os.makedirs(self.repo)
        self.con = db.anlegen(os.path.join(self.ordner.name, "amw.db"))
        self.addCleanup(self.con.close)
        e = {"version_datei": "VERSION", "changelog_datei": "CHANGELOG.md", "gesamtlauf_befehl": "python -m unittest",
             "platz_wurzel": os.path.join(self.ordner.name, "work")}
        with db.schreiben(self.con):
            self.pid = db.einfuegen(self.con, "projekt", name="Spiel", angelegt_utc=db.jetzt(), einstellungen=json.dumps(e))
        kern.agent_neu(self.con, self.pid, "TL", rolle="lead")
        kern.agent_neu(self.con, self.pid, "CC1")
        kern.projekt_ordner_setzen(self.con, self.pid, self.repo)
        self.a1 = kern.aufgabe_neu(self.con, self.pid, "TL", "Eins", agent="CC1")
        self.a2 = kern.aufgabe_neu(self.con, self.pid, "TL", "Zwei", agent="CC1")
        with db.schreiben(self.con):
            for aid, satz in ((self.a1, "Eins ist da."), (self.a2, "Zwei ist da.")):
                self.con.execute("UPDATE aufgabe SET status = 'fertig', hinweis = ?, fertig_utc = ?, beleg = 'abc1234' WHERE id = ?",
                                 (satz, db.jetzt(), aid))
        git(self.repo, "init", "-q", "-b", "main")
        schreiben(self.repo, "VERSION", "1.0.0\n")
        schreiben(self.repo, "CHANGELOG.md", "# Changelog\n\n## 1.0.0\n\n- Start\n")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", "1.0.0: Start")
        git(self.repo, "tag", "v1.0.0")
        self.v100 = git(self.repo, "rev-parse", "HEAD")
        self.v110 = self.version("eins.py", self.a1, "1.1.0")
        self.v120 = self.version("zwei.py", self.a2, "1.2.0")

    def version(self, datei, aid, nummer):
        schreiben(self.repo, datei, f"X = '{datei}'\n")
        git(self.repo, "add", datei)
        git(self.repo, "commit", "-q", "-m", f"A{aid}: {datei}")
        schreiben(self.repo, "VERSION", nummer + "\n")
        git(self.repo, "commit", "-q", "-am", f"{nummer}: Bündel (1 Paket)")
        git(self.repo, "tag", f"v{nummer}")
        return git(self.repo, "rev-parse", "HEAD")

    def stellen(self, **e):
        kern.projekt_einstellen(self.con, self.pid, "TL", **e)

    def meldungen(self, an):
        return [r[0] for r in self.con.execute("SELECT n.kurz FROM nachricht n JOIN empfang x ON x.nachricht_id = n.id WHERE x.agent = ?", (an,))]

    def nachtraege(self):
        return sorted(r[0] for r in self.con.execute("SELECT titel FROM aufgabe WHERE titel LIKE 'Nachtrag A%'"))

    def da(self, datei):
        return os.path.exists(os.path.join(self.repo, datei))

    def nach_frist(self):
        return datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(hours=2)


class Einstellungen(Grund):
    def test_befehle_setzt_der_lead_schalter_vorgabe_aus(self):
        self.stellen(kurztest_befehl="godot --headless -s tests/kurz.gd", gesundheit_befehl="python check.py", zurueck_frist_min=45,
                     nacht_volltest="an", sofort_zurueck="an")
        e = json.loads(self.con.execute("SELECT einstellungen FROM projekt WHERE id = ?", (self.pid,)).fetchone()[0])
        self.assertEqual((e["kurztest_befehl"], e["gesundheit_befehl"], e["zurueck_frist_min"]),
                         ("godot --headless -s tests/kurz.gd", "python check.py", 45))
        self.assertEqual(zurueckrollen.frist_min(self.con, self.pid), 45)
        with self.assertRaises(kern.AmwFehler):
            kern.projekt_einstellen(self.con, self.pid, "CC1", gesundheit_befehl="x")
        for k in ("nacht_volltest", "sofort_zurueck"):
            self.assertEqual(kern.PROJEKT_WAHL[k][0], "aus")
        for k in ("kurztest_befehl", "gesundheit_befehl", "sofort_zurueck", "zurueck_frist_min"):
            self.assertIn(k, cli.GESPERRTE_EINSTELLUNGEN)


class NachLive(Grund):
    def test_gesund_nichts_passiert(self):
        self.stellen(gesundheit_befehl=f'"{sys.executable}" -c "import sys; sys.exit(0)"')
        r = zurueckrollen.nach_live(self.con, self.pid, self.repo, "1.2.0", self.v110)
        self.assertEqual(r["status"], "ok")
        self.assertEqual(zurueckrollen.runde(self.con, self.nach_frist()), [])
        self.assertTrue(self.da("zwei.py"))

    def test_ohne_check_reicht_der_tag(self):
        self.assertEqual(zurueckrollen.gesundheit(self.con, self.pid, self.repo)[0], True)
        git(self.repo, "commit", "-q", "--allow-empty", "-m", "ohne Tag")
        self.assertFalse(zurueckrollen.gesundheit(self.con, self.pid, self.repo)[0])

    def test_rot_meldung_mit_frist_dann_revert_als_neue_version(self):
        self.stellen(gesundheit_befehl=f'"{sys.executable}" -c "import sys; print(\'Seite laedt nicht\'); sys.exit(1)"')
        r = zurueckrollen.nach_live(self.con, self.pid, self.repo, "1.2.0", self.v110)
        self.assertEqual((r["status"], r["pakete"]), ("frist", [self.a2]))
        self.assertTrue(any(f"A{self.a2}" in k and "Frist" in k for k in self.meldungen("CC1")), self.meldungen("CC1"))
        self.assertTrue(self.da("zwei.py"))                                                  # vor der Frist: nichts zurückgenommen
        self.assertEqual(zurueckrollen.runde(self.con), [])
        zeilen = zurueckrollen.runde(self.con, self.nach_frist())
        self.assertEqual(len(zeilen), 1, zeilen)
        self.assertFalse(self.da("zwei.py"))                                                 # zurückgenommen …
        self.assertTrue(self.da("eins.py"))                                                  # … nur das Paket des Stands
        neu = git(self.repo, "describe", "--tags", "--exact-match", "HEAD")
        self.assertNotIn(neu, ("v1.2.0", "v1.1.0"))                                          # als neue Version
        with open(os.path.join(self.repo, "VERSION"), encoding="utf-8") as f:
            self.assertEqual("v" + f.read().strip(), neu)
        self.assertEqual(git(self.repo, "rev-parse", "v1.2.0"), self.v120)                    # nichts gelöscht
        self.assertTrue(any(s.startswith("Revert") for s in git(self.repo, "log", "--format=%s", f"{self.v120}..HEAD").splitlines()))
        self.assertEqual(self.nachtraege(), [f"Nachtrag A{self.a2}: zurückgenommen in {neu[1:]} – neu anpacken"])
        self.assertTrue(any("zurückgenommen" in k for k in self.meldungen("TL")))
        self.assertEqual(zurueckrollen.runde(self.con, self.nach_frist()), [])                # nur einmal

    def test_sofort_zurueck_ohne_frist(self):
        self.stellen(gesundheit_befehl=f'"{sys.executable}" -c "import sys; sys.exit(3)"', sofort_zurueck="an")
        r = zurueckrollen.nach_live(self.con, self.pid, self.repo, "1.2.0", self.v110)
        self.assertEqual(r["status"], "zurueck")
        self.assertFalse(self.da("zwei.py"))
        self.assertTrue(self.da("eins.py"))

    def test_agent_entscheidet_reparieren_paket_bleibt_live(self):
        self.stellen(gesundheit_befehl=f'"{sys.executable}" -c "import sys; sys.exit(1)"')
        zurueckrollen.nach_live(self.con, self.pid, self.repo, "1.2.0", self.v100)       # beide Pakete im Stand
        with self.assertRaises(kern.AmwFehler):
            zurueckrollen.entscheiden(self.con, self.pid, "CC9", self.a1, "reparieren")       # nicht sein Agent
        zurueckrollen.entscheiden(self.con, self.pid, "CC1", self.a1, "reparieren")
        zurueckrollen.runde(self.con, self.nach_frist())
        self.assertTrue(self.da("eins.py"))                                                  # repariert wird mit einem neuen Paket
        self.assertFalse(self.da("zwei.py"))                                                 # ohne Entscheidung: zur Frist zurück

    def test_agent_entscheidet_zurueck_sofort(self):
        self.stellen(gesundheit_befehl=f'"{sys.executable}" -c "import sys; sys.exit(1)"')
        zurueckrollen.nach_live(self.con, self.pid, self.repo, "1.2.0", self.v110)
        zurueckrollen.entscheiden(self.con, self.pid, "CC1", self.a2, "zurueck")
        self.assertFalse(self.da("zwei.py"))
        with self.assertRaises(kern.AmwFehler):
            zurueckrollen.entscheiden(self.con, self.pid, "CC1", self.a2, "zurueck")          # schon entschieden


class NachtRot(Grund):
    def test_bisect_ueber_die_tags_nur_das_schuldige(self):
        gelaufen = []

        def pruefer(sha):
            gelaufen.append(sha)
            return sha != self.v120                                                           # erst mit v1.2.0 (A2) rot
        self.assertEqual([v for v, _ in zurueckrollen.versionen_im_bereich(self.repo, self.v100, self.v120)], ["1.1.0", "1.2.0"])
        r = zurueckrollen.nacht_rot(self.con, self.pid, self.repo, self.v100, self.v120, ["test_zwei"], pruefer=pruefer)
        self.assertEqual((r["schuldige_version"], r["pakete"], r["status"]), ("1.2.0", [self.a2], "frist"))
        self.assertEqual(gelaufen, [self.v110])                                               # der rote Nacht-Stand läuft nicht noch einmal
        zurueckrollen.runde(self.con, self.nach_frist())
        self.assertFalse(self.da("zwei.py"))
        self.assertTrue(self.da("eins.py"))                                                   # der Rest bleibt live


class Kurztest(unittest.TestCase):
    def test_kurztest_zaehlt_als_kurz(self):
        b = ["python", "-X", "utf8", "-m", "amw.testlauf", "--kurz", "--basis", "main"]
        self.assertTrue(betrieb.ist_kurztest(b))
        self.assertFalse(betrieb.ist_kurztest(["python", "-X", "utf8", "-m", "amw.testlauf"]))
        l = {"schwer": 1, "schirm": 0, "gpu": 0, "agent": "CC1", "projekt_id": 1, "ki_auftrag": 0, "ohne_klon": 0, "befehl": json.dumps(b),
             "erwartet_min": None, "frist_min": None}
        self.assertNotIn("neben_gesamt", betrieb._plaetze_von(l))                             # wartet nicht hinter einem Gesamtlauf
        self.assertIn("neben_gesamt", betrieb._plaetze_von(dict(l, befehl=json.dumps(["python", "-m", "unittest", "tests.test_x"]))))

    def lauf(self, befehl):
        gesehen = []
        a = type("A", (), {"zweig": "z", "dateien": None, "basis": "main", "aufgabe": None, "ergebnis": None, "von": "CC1", "projekt": None})()
        with mock.patch.object(cli, "main", side_effect=lambda argv: gesehen.append(argv) or 0), \
                mock.patch.object(cli, "_projekt", return_value=1), mock.patch.object(cli.db, "projekt_name", return_value="Spiel"), \
                mock.patch.object(cli, "_kurztest_min", return_value=7), mock.patch.object(cli, "_kurztest_befehl", return_value=befehl):
            cli.cmd_test(a, None)
        return gesehen[0]

    def test_amw_test_kurz_meldet_die_dauer_an_und_nimmt_den_befehl_des_projekts(self):
        argv = self.lauf(None)
        self.assertEqual(argv[argv.index("--dauer") + 1], "7")
        self.assertIn("--kurz", argv[argv.index("--") + 1:])                                  # die AMW: amw.testlauf --kurz
        argv = self.lauf("godot --headless -s tests/kurz.gd")
        self.assertEqual(argv[argv.index("--") + 1:], ["godot", "--headless", "-s", "tests/kurz.gd"])


class RueckwegFuerJedes(unittest.TestCase):
    def test_die_kette_hat_den_rueckweg_fuer_jedes_projekt(self):
        """A3077: ein Weg – der Gesundheits-Check mit Fehlerweg nach dem Live gilt für jedes Projekt (ohne gesundheit_befehl und
        live_befehl ist er grün, sobald main auf einem Stand mit Versions-Tag steht)."""
        self.assertIn("zurueckrollen.nach_live(", inspect.getsource(auslieferung.Kette._ausliefern))
        self.assertFalse(hasattr(auslieferung.Kette, "_ausliefern_projekt"))


if __name__ == "__main__":
    unittest.main()
