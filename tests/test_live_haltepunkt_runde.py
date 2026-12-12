"""A2890 (TH180 OP4/OP6, Nacharbeit M28 #47085): der Live-Schritt fragt live_haltepunkt.entscheidung (A2584). In
buendel_auslieferung.runde gehen gehaltene grüne Pakete nicht live; ihr Grund steht als Wartegrund („Monitor: Live: …“), die übrigen
gehen weiter. Ein Prüfpunkt hält bis zum „weiter“ des Menschen, die Einstellung „Live erst nach Freigabe“ bis zur Freigabe –
dafür `amw aufgabe live-freigeben N` (nur der Mensch im eigenen Terminal)."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import contextlib
import io
import json
import os
from unittest import mock

from amw import cli, db, haltepunkte as hp, kern, live_haltepunkt as lh, verteilen, wartegrund
from tests import test_b3010_sofort_live as b3010
from tests.test_buendel_zusammensetzen import T1, T2


class Grund(b3010.Grund):
    kurztest, gruen, anstoesse = b3010.SofortLive.kurztest, b3010.SofortLive.gruen, b3010.SofortLive.anstoesse   # ohne die Tests dort erneut

    def setUp(self):
        super().setUp()
        self.an()
        self.vor = kern.aufgabe_neu(self.con, self.pid, "TL", "Vorher", "CC1", auftrag="noch nicht fertig")

    def einstellen(self, **werte):
        with db.schreiben(self.con):
            e = json.loads(self.con.execute("SELECT einstellungen FROM projekt WHERE id = ?", (self.pid,)).fetchone()[0] or "{}")
            e.update(werte)
            self.con.execute("UPDATE projekt SET einstellungen = ? WHERE id = ?", (json.dumps(e), self.pid))

    def weg(self, *pakete):
        """Der Weg der Haltepunkte: das noch offene Paket „Vorher“, dahinter die grünen."""
        plan = [{"zeile": 1, "pakete": [self.vor]}, {"zeile": 2, "pakete": list(pakete)}]
        p = mock.patch.object(verteilen, "haltepunkt_weg", lambda con, pid, ereignisse=None: plan)
        p.start()
        self.addCleanup(p.stop)
        return plan

    def live_gruende(self, aid):
        return [g["bezug"] for g in wartegrund.offene(self.con, aid) if g["bezug"].startswith("Monitor: Live:")]

    def amw(self, *args, von="Entwickler"):
        aus = io.StringIO()
        with mock.patch.dict(os.environ, {"AMW_AGENT": "", "CLAUDECODE": "", "CLAUDE_CODE_MESSAGING_SOCKET": ""}), \
                contextlib.redirect_stdout(aus), contextlib.redirect_stderr(aus):
            rc = cli.main(["--projekt", self.projekt_name(), "--von", von, *args])
        return rc, aus.getvalue()

    def projekt_name(self):
        return self.con.execute("SELECT name FROM projekt WHERE id = ?", (self.pid,)).fetchone()[0]


class Pruefpunkt(Grund):
    def test_pruefpunkt_hinter_vorher_haelt_gruenes_bis_weiter(self):
        a, _ = self.gruen("Brett", T1, {"lib/a.py": "A = 1\n"})
        plan = self.weg(a)
        h = hp.setzen(self.con, self.pid, plan, {"paket": self.vor}, "pruefpunkt", "Entwickler")["id"]
        self.assertEqual(self.runde(), [])
        self.assertEqual(self.anstoesse(), [])
        (g,) = self.live_gruende(a)
        self.assertIn("Prüfpunkt", g)
        self.runde()
        self.assertEqual(len(self.live_gruende(a)), 1)                                     # nicht je Runde neu
        hp.weiter(self.con, self.pid, h, "Entwickler", "mensch")
        self.assertEqual(len(self.runde()), 1)
        self.assertEqual(self.anstoesse()[-1]["pakete"], [a])
        self.assertEqual(self.live_gruende(a), [])                                          # Grund erledigt


class Freigabe(Grund):
    def test_einstellung_mensch_haelt_bis_zur_freigabe(self):
        self.einstellen(live_freigabe="mensch")
        a, _ = self.gruen("Brett", T1, {"lib/a.py": "A = 1\n"})
        self.assertEqual(self.runde(), [])
        (g,) = self.live_gruende(a)
        self.assertIn("Freigabe des Menschen", g)
        with db.schreiben(self.con):
            lh.freigeben(self.con, self.pid, a, "Entwickler", "mensch")
        self.assertEqual(len(self.runde()), 1)
        self.assertEqual(self.anstoesse()[-1]["pakete"], [a])
        self.assertEqual(self.live_gruende(a), [])

    def test_gehaltene_bleiben_der_rest_geht_live(self):
        self.einstellen(live_freigabe="mensch")
        a, _ = self.gruen("Brett", T1, {"lib/a.py": "A = 1\n"})
        b, _ = self.gruen("Menü", T2, {"lib/b.py": "B = 1\n"})
        with db.schreiben(self.con):
            lh.freigeben(self.con, self.pid, b, "Entwickler", "mensch")
        self.assertEqual(len(self.runde()), 1)
        self.assertEqual(self.anstoesse()[-1]["pakete"], [b])
        self.assertEqual(len(self.live_gruende(a)), 1)

    def test_ohne_einstellung_wie_bisher(self):
        a, _ = self.gruen("Brett", T1, {"lib/a.py": "A = 1\n"})
        self.assertEqual(len(self.runde()), 1)
        self.assertEqual(self.live_gruende(a), [])


class Befehl(Grund):
    def test_live_freigeben_nur_der_mensch(self):
        self.einstellen(live_freigabe="mensch")
        a, _ = self.gruen("Brett", T1, {"lib/a.py": "A = 1\n"})
        rc, text = self.amw("aufgabe", "live-freigeben", str(a), von="CC1")
        self.assertNotEqual(rc, 0, text)
        self.assertNotIn(a, lh.freigegeben(self.con, self.pid))
        rc, text = self.amw("aufgabe", "live-freigeben", str(a))
        self.assertEqual(rc, 0, text)
        self.assertIn(a, lh.freigegeben(self.con, self.pid))
        self.assertEqual(len(self.runde()), 1)

    def test_aus_einer_agenten_sitzung_nicht(self):
        self.einstellen(live_freigabe="mensch")
        a, _ = self.gruen("Brett", T1, {"lib/a.py": "A = 1\n"})
        with mock.patch.dict(os.environ, {"CLAUDECODE": "1"}):
            aus = io.StringIO()
            with contextlib.redirect_stdout(aus), contextlib.redirect_stderr(aus):
                rc = cli.main(["--projekt", self.projekt_name(), "--von", "Entwickler", "aufgabe", "live-freigeben", str(a)])
        self.assertNotEqual(rc, 0)
        self.assertNotIn(a, lh.freigegeben(self.con, self.pid))
