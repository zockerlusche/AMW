"""A2522 (Nachtrag zu A2433, Marcels Bilder 12:46 nach 1.231.1, TL #41460):
(2) Der Kopf zeigte „Dienst aus“, obwohl der Dienst lief: Nach einem Neustart hatte die Hauptschleife bis zum Ende ihrer ersten Runde
    keinen Eintrag – herzschlag.zustand sagte „aus“. Jetzt meldet sie sich beim Start an.
(3) „1 Version heute“ (es waren 12) und „Heute fertig“ sprang von 10 auf 8: Die Seite zählte aus „zuletzt“ (die letzten 10 Einträge) –
    Pause, Halt und Wartung verdrängten fertige Pakete, Versionen ohne Release-Eintrag (von Hand) fehlten. Jetzt zählt der Server „heute“
    ohne Grenze, Versionen aus Release-Einträgen und Versions-Tags von heute."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import inspect
import os
import subprocess
import unittest
from unittest import mock

from amw import dienst, herzschlag, kern, pause, waechter
from tests.rundgang import Rundgang
from tests.test_leitstand_daten import Grund, um


def git(ordner, *args, zeit=None):
    env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}
    if zeit:
        env.update(GIT_AUTHOR_DATE=zeit, GIT_COMMITTER_DATE=zeit)
    subprocess.run(["git", "-C", ordner, *args], check=True, capture_output=True, env=env,
                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


class Heute(Grund):
    def test_heute_fertig_ohne_grenze_trotz_pause_und_wartung(self):
        for i in range(12):
            self.fertig(f"T{i}", -100 + i)
        self.fertig("gestern", -24 * 60)                                                  # zählt nicht
        pause.an(self.con, self.pid, kern.ENTWICKLER, grund="Mittag")                     # Betrieb nach den Paketen: verdrängt sie aus zuletzt
        pause.aus(self.con, self.pid, kern.ENTWICKLER)
        waechter.wartung_an("Auslieferung")
        waechter.wartung_aus()
        d = self.d()
        self.assertLess(sum(x["art"] == "paket" for x in d["zuletzt"]), 12)            # so zählte die Seite bisher (10 → 8)
        self.assertEqual([x["titel"] for x in d["heute"]["fertig"]], [f"T{i}" for i in range(12)])
        self.assertEqual(d["heute"]["versionen"], 0)

    def test_versionen_heute_mit_tags_ohne_release_eintrag(self):
        repo = os.path.join(self.ordner.name, "repo")
        os.makedirs(repo)
        git(repo, "init", "-q", "-b", "main")
        for v, minute in (("1.3.9", -24 * 60), ("1.4.0", -20), ("1.5.0", -10)):
            with open(os.path.join(repo, "VERSION"), "w", encoding="utf-8", newline="\n") as f:
                f.write(v)
            git(repo, "add", "VERSION")
            git(repo, "commit", "-q", "-m", v, zeit=um(minute))
            git(repo, "tag", f"v{v}", zeit=um(minute))
        kern.projekt_ordner_setzen(self.con, self.pid, repo)
        self.version("1.3.9", -24 * 60)                                                   # gestern
        self.version("1.4.0", -20)                                                        # heute mit Release-Eintrag (und Tag)
        h = self.d()["heute"]
        self.assertEqual(h["versionen"], 2)                                               # 1.4.0 und 1.5.0 (von Hand, nur Tag)
        self.assertEqual([(x["art"], x["nummer"]) for x in h["fertig"]], [("version", "1.4.0"), ("version", "1.5.0")])

    def test_ohne_projektordner_nur_release_eintraege(self):
        self.version("1.4.0", -20)
        self.assertEqual(self.d()["heute"]["versionen"], 1)


class Herz(unittest.TestCase):
    def setUp(self):
        herzschlag._zuruecksetzen()
        self.addCleanup(herzschlag._zuruecksetzen)

    def hauptschleife(self, jetzt=None):
        with mock.patch.object(herzschlag, "pfad", return_value=os.path.join(os.path.dirname(__file__), "gibt-es-nicht.json")):
            return next(t for t in herzschlag.gesundheit(jetzt)["teile"] if t["teil"] == "hauptschleife")["zustand"]

    def test_vor_der_ersten_runde_nicht_aus(self):
        herzschlag.strang("ki", lambda stop: stop.wait(5))                              # der Dienst läuft: andere Teile sind da
        self.assertEqual(self.hauptschleife(), "aus")                                     # so war es: bis zum Ende der ersten Runde
        herzschlag.anmelden("hauptschleife")
        self.assertEqual(self.hauptschleife(), "gruen")
        import time
        self.assertEqual(self.hauptschleife(time.time() + 200), "gelb")                   # die erste Runde dauert zu lange: gelb, nicht aus

    def test_dienst_meldet_die_hauptschleife_vor_der_schleife_an(self):
        q = inspect.getsource(dienst.main)
        self.assertIn('herzschlag.anmelden("hauptschleife")', q)
        self.assertLess(q.index('herzschlag.anmelden("hauptschleife")'), q.index("while True"))
        self.assertIn('\n    herzschlag.anmelden("hauptschleife")', q)                  # nicht im Block ohne --einmal/--ohne-web
        self.assertLess(q.index('herzschlag.anmelden("hauptschleife")'), q.index("    if a.einmal:\n        return 0"))


class Seite(Rundgang):
    def daten(self):
        pass

    def test_zahlen_und_heute_fertig_aus_heute(self):
        self.groesse("pc")
        self.oeffnen("start", "typeof lsZahlen === 'function'")
        fertig = [{"zeit_utc": "2026-12-06T08:00:00Z", "art": "paket", "titel": f"T{i}", "nummer": f"A{i}", "wer": "CC1"} for i in range(15)]
        l = {"fortschritt": {}, "zuletzt": [], "heute": {"versionen": 12, "fertig": fertig}, "als_naechstes": [], "amw": None}
        zahlen = self.tab.js(f"lsZahlen({{}}, {l!r}, null).textContent".replace("None", "null"))
        self.assertIn(self.tab.js("t('lst_z_versionen', { n: 12 })"), zahlen)
        pakete = self.tab.js(f"(k => [k.querySelectorAll('.ls-heute li').length, k.textContent])(lsPakete({l!r}, []))".replace("None", "null"))
        self.assertEqual(pakete[0], 10)                                                   # die jüngsten 10 stehen da …
        self.assertIn(self.tab.js("t('lp_heute', { n: 15 })"), pakete[1])                 # … gezählt sind alle 15

    def test_takt_ueberfaellig_runde_laeuft_statt_haengen(self):
        """TL #41505: kommt nach Ablauf des Takts kein neuer (lange Runde der Hauptschleife), steht „Runde läuft … seit n s“."""
        self.groesse("pc")
        self.oeffnen("start", "typeof lsTaktText === 'function'")
        self.tab.js("zustand.lsTakt = { zeit: new Date().toISOString(), s: 30, bis: Date.now() + 20000, zeit_ms: Date.now() - 10000 }; true")
        self.assertIn("20", self.tab.js("lsTaktText()"))                                  # im Takt: „nächster Takt in 20 s“
        self.assertFalse(self.tab.js("lsRing().classList.contains('ueber')"))
        self.tab.js("zustand.lsTakt = { zeit: new Date().toISOString(), s: 30, bis: Date.now() - 5000, zeit_ms: Date.now() - 35000 }; true")
        self.assertEqual(self.tab.js("lsTaktText()"), self.tab.js("t('amw_runde_laeuft', { n: 35 })"))
        self.assertTrue(self.tab.js("lsRing().classList.contains('ueber')"))


if __name__ == "__main__":
    unittest.main()
