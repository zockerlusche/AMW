"""A2437 (Teststufen 1/4, B2993 Punkt 4, Marcel 05.12. 14:34): ist der Volltest eines Bündels rot, rechnet das Teilen auf den Hälften NUR
die roten Testmodule dieses Volltests – nie ein neuer Volltest zur Fehlersuche. Das schuldige Paket bleibt draußen, der Rest geht mit dem
grünen Ergebnis live; welche Module, welches Paket: Ereignis „geteilt“ und Meldung an den Lead. Der Testlauf kennt dafür AMW_NUR_MODULE."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import os
from unittest import mock

from amw import buendel, buendel_auslieferung as ba, testlauf
from tests.test_a2123_buendel_ohne_agent import T1, T2, T3, Grund
from tests.test_testlauf import GRUEN, ROT, LaufGrund, ohne_klick_umgebung

ROTE = ["test_bestellung", "test_lager"]


class NurModule(LaufGrund):
    def test_nur_die_genannten_module_laufen(self):
        for name in ("test_m0", "test_m1", "test_m2", "test_sperrliste"):                # auch ein Wächter läuft nicht mit
            self.datei(f"{name}.py", GRUEN)
        self.datei("test_rot.py", ROT)
        with mock.patch.dict(os.environ, {testlauf.NUR_MODULE: "test_m1, test_m2,test_gibt_es_nicht"}):
            rc, aus = self.lauf(2)
        self.assertEqual(rc, 0, aus)
        self.assertIn("2 Module auf", aus)
        self.assertIn("Ran 6 tests in", aus)

    def test_testprozesse_erben_die_liste_nicht(self):
        """P1273: ein Test der Hälfte, der selbst testlauf.module() ruft (testkarte, kurz_auswahl), sieht alle Module – sonst wäre er
        falsch rot und ein falscher Schuldiger raus."""
        wurzel = os.path.dirname(os.path.dirname(os.path.abspath(testlauf.__file__)))
        for name in ("test_m0", "test_m1"):
            self.datei(f"{name}.py", GRUEN)
        self.datei("test_karte.py", "import sys\nimport unittest\n\nsys.path.insert(0, " + repr(wurzel) + ")\nfrom amw import testlauf\n\n\n"
                   "class K(unittest.TestCase):\n    def test_sieht_alle(self):\n"
                   "        self.assertEqual(len(testlauf.module(" + repr(self.ordner.name) + ")), 3)\n")
        with mock.patch.dict(os.environ, {testlauf.NUR_MODULE: "test_karte"}):
            rc, aus = self.lauf(1)
        self.assertEqual(rc, 0, aus)
        self.assertIn("Ran 1 test", aus)


class TeilenNurRote(Grund):
    def test_haelften_rechnen_nur_die_roten_module(self):
        self.an()
        a = self.p_paket("Gut", T1, {"lib/a.py": "A = 1\n"})
        b = self.p_paket("Auch gut", T2, {"lib/b.py": "B = 1\n"})
        c = self.p_paket("Böse", T3, {"lib/boese.py": "C = 1\n"})
        aufrufe, orig = [], buendel.gesamtlauf_rechnen

        def rechnen(*x, **k):
            aufrufe.append(k.get("nur_module"))
            return orig(*x, **k)
        with mock.patch.object(buendel, "gesamtlauf_rechnen", rechnen), mock.patch.object(ba, "rote_module", return_value=list(ROTE)):
            self.assertEqual(self.los(), "ausgeliefert")
        self.assertIsNone(aufrufe[0])                                                        # der Volltest des Bündels
        self.assertGreaterEqual(len(aufrufe), 2)
        self.assertEqual(aufrufe[1:], [ROTE] * (len(aufrufe) - 1))                           # kein Volltest zur Fehlersuche
        (_, _, sha), = self.ausgeliefert
        self.assertNotIn("lib/boese.py", self.git("ls-tree", "-r", "--name-only", sha))      # Schuldiger raus, Rest live
        self.assertEqual(self.git("show", f"{sha}:lib/b.py"), "B = 1")
        g = next(e for e in self.ereignisse() if e["schritt"] == "geteilt")
        self.assertEqual((sorted(g["frei"]), g["befunde"], g["module"]), (sorted([a, b]), [c], ROTE))
        m = [k for k in self.an_lead() if k.startswith("Bündel geteilt")]
        self.assertEqual(len(m), 1, self.an_lead())
        self.assertIn(f"A{c} raus", m[0])
        self.assertIn("test_bestellung, test_lager", m[0])

    def test_ohne_erkennbare_rote_module_wie_bisher(self):
        """Ohne Liste (z. B. ein anderer Testbefehl als amw.testlauf): die Hälften rechnen den Befehl ganz – wie vor A2437."""
        self.an()
        self.p_paket("Gut", T1, {"lib/a.py": "A = 1\n"})
        self.p_paket("Böse", T2, {"lib/boese.py": "B = 1\n"})
        aufrufe, orig = [], buendel.gesamtlauf_rechnen

        def rechnen(*x, **k):
            aufrufe.append(k.get("nur_module"))
            return orig(*x, **k)
        with mock.patch.object(buendel, "gesamtlauf_rechnen", rechnen), mock.patch.object(ba, "rote_module", return_value=[]):
            self.assertEqual(self.los(), "ausgeliefert")
        self.assertEqual(set(aufrufe), {None})

    def test_umgebung_des_teillaufs(self):
        """gesamtlauf_rechnen mit nur_module: AMW_NUR_MODULE gesetzt, keine Klick-Auswahl (die Module stehen fest)."""
        ohne_klick_umgebung(self)                         # L5693: im Bündel-Lauf erbt der Test AMW_KLICK_* – abschotten
        sah = {}
        from amw import betrieb, laufdienst

        def run(befehl, ordner, env, aus):
            sah.update({x: env.get(x) for x in (testlauf.NUR_MODULE, testlauf.KLICK_BASIS, testlauf.KLICK_ROT)})
            return 0, None
        lid = betrieb.lauf_start(self.con, self.pid, "TL", "x", warten=True, speicher_frei=32.0, braucht_gb=1, waechter=2 ** 22 + 7)
        with ba.db.schreiben(self.con):
            self.con.execute("UPDATE lauf SET status = 'laeuft' WHERE id = ?", (lid,))
        with mock.patch.object(betrieb, "pruefstand", return_value=("main", "c" * 40, True)), \
                mock.patch.object(betrieb, "lauf_uebernehmen", return_value=True), \
                mock.patch.object(betrieb, "lauf_start", return_value=lid), mock.patch.object(laufdienst, "befehl_mit_stille", run):
            buendel.gesamtlauf_rechnen(self.con, self.pid, self.repo, "c" * 40, "Gesamtlauf Bündel 1.2.4 x@cccccccc", None, lambda s: None,
                                       nur_module=ROTE)
        self.assertEqual(sah, {testlauf.NUR_MODULE: "test_bestellung,test_lager", testlauf.KLICK_BASIS: None, testlauf.KLICK_ROT: None})
