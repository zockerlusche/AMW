"""A1966 (Marcel W2465/W2466): Gesamtlauf parallel – Verteilen nach Dauer, Browser-Tests in einem Prozess, Ausgabe wie
unittest (Ran N tests / OK / FAILED), rc, Dauer-Messung außerhalb des Repos."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import io
import json
import os
import tempfile
import time
import unittest
from unittest import mock

from amw import testlauf

GRUEN = "import unittest\n\nclass T(unittest.TestCase):\n" + "".join(f"    def test_{i}(self):\n        pass\n" for i in range(3))
ROT = "import unittest\n\nclass T(unittest.TestCase):\n    def test_rot(self):\n        self.assertEqual(1, 2)\n\n" \
      "    @unittest.skip('weg')\n    def test_weg(self):\n        pass\n"


class Verteilen(unittest.TestCase):
    def test_laengstes_zuerst_an_den_leichtesten_browser_extra(self):
        mods = [(n, f"/x/{n}.py") for n in ("test_a", "test_b", "test_c", "test_d", "test_web1", "test_web2")]
        d = {"test_a": 10, "test_b": 8, "test_c": 3, "test_d": 2, "test_web1": 30, "test_web2": 1}
        g = testlauf.verteilen(mods, 3, d, {"test_web1", "test_web2"}, spuren=1)
        self.assertEqual(g[0][:2], ["test_web1", "test_web2"])                       # eine Browser-Spur: zusammen, Prozess 0
        self.assertEqual(sorted(g[1] + g[2]), ["test_a", "test_b", "test_c", "test_d"])
        self.assertEqual((g[1], g[2]), (["test_a", "test_d"], ["test_b", "test_c"]))  # 10+2 / 8+3
        self.assertEqual(testlauf.verteilen(mods, 1, d, {"test_web1"})[0][0], "test_web1")   # N = 1: alles in einem
        ohne = testlauf.verteilen(mods[:4], 2, d, set())
        self.assertEqual(ohne, [["test_a", "test_d"], ["test_b", "test_c"]])

    def test_zwei_browser_spuren(self):
        """A2324: Browser-Module längstes zuerst auf zwei Prozesse; die übrigen an den leichtesten, ein Prozess bleibt ohne Browser."""
        mods = [(n, f"/x/{n}.py") for n in ("test_a", "test_b", "test_c", "test_d", "test_web1", "test_web2", "test_web3")]
        d = {"test_a": 10, "test_b": 8, "test_c": 3, "test_d": 2, "test_web1": 30, "test_web2": 20, "test_web3": 5}
        web = {"test_web1", "test_web2", "test_web3"}
        g = testlauf.verteilen(mods, 4, d, web, spuren=2)
        self.assertEqual((g[0], g[1]), (["test_web1"], ["test_web2", "test_web3"]))  # 30 / 20+5
        self.assertEqual(sorted(g[2] + g[3]), ["test_a", "test_b", "test_c", "test_d"])
        self.assertEqual([len(set(x) & web) for x in testlauf.verteilen(mods, 2, d, web, spuren=2)], [3, 0])   # N = 2: eine Spur, einer ohne
        with mock.patch.dict(os.environ, {"AMW_BROWSER_SPUREN": "3"}):
            self.assertEqual([len(set(x) & web) for x in testlauf.verteilen(mods, 4, d, web)], [1, 1, 1, 0])
        with mock.patch.dict(os.environ, {"AMW_BROWSER_SPUREN": "kaputt"}),                 mock.patch.object(testlauf, "messen", return_value=(8, 32.0, 20.0, 0.0)):
            self.assertEqual(testlauf.browser_spuren(), testlauf.rechnung(8, 32.0, 20.0)["browser"])   # A2441: aus dem Rechner

    def test_jeder_browser_prozess_mit_normaler_prioritaet(self):
        """A2324: nicht nur p0 – jeder Prozess mit Browser-Tests rechnet ohne BELOW_NORMAL (sie warten auf Zeichnen und Zeitgeber)."""
        s = testlauf._Steuerung(".", io.StringIO(), {"test_web1", "test_web2"}, 3)
        flags = []
        with mock.patch.object(testlauf.subprocess, "Popen", side_effect=lambda *a, **k: flags.append(k["creationflags"]) or mock.Mock()):
            for nr, namen in ((0, ["test_web1"]), (1, ["test_web2", "test_a"]), (2, ["test_a"])):
                s.starten(nr, namen)
        unten = getattr(testlauf.subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0)
        self.assertEqual([bool(f & unten) for f in flags], [False, False, bool(unten)])
        for w in s.laufend:
            w["logf"].close()

    def test_ergebnis_zeile_wie_unittest(self):
        s = {"ran": 5, "failures": 0, "errors": 0, "skipped": 4, "expected_failures": 0, "unexpected_successes": 0}
        self.assertEqual(testlauf.ergebnis_zeile(s), "OK (skipped=4)")
        self.assertEqual(testlauf.ergebnis_zeile(dict(s, failures=1, errors=2)), "FAILED (failures=1, errors=2, skipped=4)")
        self.assertEqual(testlauf.ergebnis_zeile(dict(s, skipped=0)), "OK")

    def test_prozesse_aus_der_umgebung(self):
        with mock.patch.dict(os.environ, {"AMW_TESTPROZESSE": "3"}):
            self.assertEqual(testlauf.prozesse(), 3)
        with mock.patch.dict(os.environ, {"AMW_TESTPROZESSE": "x"}):
            self.assertGreaterEqual(testlauf.prozesse(), 2)


KLICK_UMGEBUNG = ("AMW_KLICK_BASIS", "AMW_KLICK_ROT", "AMW_KLICK_DATEIEN", "AMW_NUR_MODULE")   # A2437: auch die Modul-Liste der Hälften


def ohne_klick_umgebung(test):
    """A2379 (L5150 rot): im Bündel-Lauf setzt die AMW AMW_KLICK_* – Tests dürfen sie nicht vom umgebenden Lauf erben."""
    u = mock.patch.dict(os.environ)
    u.start()
    test.addCleanup(u.stop)
    for k in KLICK_UMGEBUNG:
        os.environ.pop(k, None)


class LaufGrund(unittest.TestCase):
    """Hilfen für Läufe in einem eigenen Ordner – ohne eigene Tests."""

    def setUp(self):
        ohne_klick_umgebung(self)
        self.ordner = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.ordner.cleanup)
        self.tests = os.path.join(self.ordner.name, "tests")
        os.makedirs(self.tests)
        self.dauer = os.path.join(self.ordner.name, "dauer.json")

    def datei(self, name, text):
        with open(os.path.join(self.tests, name), "w", encoding="utf-8") as f:
            f.write(text)

    def lauf(self, n, **kw):
        aus = io.StringIO()
        rc = testlauf.steuern(n=n, wurzel=self.ordner.name, aus=aus, dauer_datei=self.dauer, **kw)
        return rc, aus.getvalue()


class Lauf(LaufGrund):
    def test_gruen_parallel_gleiche_zahl_wie_seriell_und_dauer_gemessen(self):
        for i in range(4):
            self.datei(f"test_m{i}.py", GRUEN)
        self.datei("hilfe.py", "x = 1\n")                                             # kein Testmodul
        rc, aus = self.lauf(2)
        self.assertEqual(rc, 0, aus)
        self.assertRegex(aus, r"Ran 12 tests in \d+\.\d{3}s\n\nOK\n?$")
        self.assertIn("4 Module auf 2 Prozesse", aus)
        with open(self.dauer, encoding="utf-8") as f:
            self.assertEqual(sorted(json.load(f)), [f"test_m{i}" for i in range(4)])
        rc1, aus1 = self.lauf(1)
        self.assertEqual((rc1, aus1.splitlines()[-1]), (0, "OK"))
        self.assertIn("Ran 12 tests in", aus1)

    def test_rot_mit_fehlerbericht_und_rc_1(self):
        self.datei("test_gut.py", GRUEN)
        self.datei("test_schlecht.py", ROT)
        self.datei("test_kaputt.py", "import gibt_es_nicht_xyz\n")
        rc, aus = self.lauf(3)
        self.assertEqual(rc, 1)
        self.assertIn("FAIL: test_rot (test_schlecht.T.test_rot)", aus)
        self.assertIn("AssertionError: 1 != 2", aus)
        self.assertIn("gibt_es_nicht_xyz", aus)
        self.assertIn("Ran 6 tests in", aus)                                          # 3 + 2 + 1 (Modul lädt nicht)
        self.assertEqual(aus.splitlines()[-1], "FAILED (failures=1, errors=1, skipped=1)")


class WaechterZuerst(LaufGrund):
    """A2103: die schnellen Wächter vor allen anderen; rot → sofort Ende (25.11.: zweimal je 50 min verloren)."""
    def merkt(self, name):
        z = os.path.join(self.ordner.name, name)
        self.datei(f"{name}.py", f"import unittest\n\nclass M(unittest.TestCase):\n    def test_merkt(self):\n        open({z!r}, 'w').close()\n")

    def lief(self, name):
        return os.path.exists(os.path.join(self.ordner.name, name))

    def test_rot_bricht_sofort_ab(self):
        self.datei("test_sperrliste.py", ROT)
        self.merkt("test_hilfen")                                                     # die anderen Wächter laufen noch
        self.merkt("test_lang")
        rc, aus = self.lauf(2)
        self.assertEqual((rc, self.lief("test_hilfen"), self.lief("test_lang")), (1, True, False), aus)
        for teil in ("Wächter zuerst: 2 Module", "!! Wächter rot – Gesamtlauf nach", "1 Module nicht gelaufen", "FAIL: test_rot (test_sperrliste.T.test_rot)"):
            self.assertIn(teil, aus)
        self.assertEqual(aus.splitlines()[-1], "FAILED (failures=1, skipped=1)")

    def test_gruen_laeuft_alles_einmal(self):
        for n in ("test_sperrliste", "test_zeilenenden", "test_a", "test_b"):
            self.datei(f"{n}.py", GRUEN)
        rc, aus = self.lauf(2)
        self.assertEqual(rc, 0, aus)
        self.assertRegex(aus, r"Ran 12 tests in")
        reihe = [z.split()[1] for z in aus.splitlines() if z.startswith("[")]
        self.assertEqual((sorted(reihe[:2]), sorted(reihe[2:])), (["test_sperrliste", "test_zeilenenden"], ["test_a", "test_b"]))

    def test_anderes_modul_rot_bricht_nicht_ab(self):
        self.datei("test_sperrliste.py", GRUEN)
        self.datei("test_a.py", ROT)
        self.merkt("test_b")
        rc, aus = self.lauf(1)
        self.assertEqual((rc, self.lief("test_b")), (1, True))
        self.assertNotIn("Wächter rot", aus)

    def test_jeder_waechter_ist_da_und_kein_browser_test(self):
        da = dict(testlauf.module(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
        for n in testlauf.WAECHTER:
            self.assertIn(n, da)
            self.assertFalse(testlauf.ist_browser(da[n]), n)


# A2386: ein Hänger hält den ganzen Prozess fest (PyDLL gibt den Interpreter nicht frei) – sonst schriebe der Arbeiter weiter Lebenszeichen
STUMM_120 = ("ctypes.PyDLL('kernel32').Sleep(120000) if os.name == 'nt' else ctypes.PyDLL(None).usleep(120000000)")
SCHLAEFT = ("import ctypes\nimport os\nimport unittest\n\nclass S(unittest.TestCase):\n    def test_vorher(self):\n        print('vor dem Hänger')\n\n"
            "    def test_haengt(self):\n        print('jetzt hänge ich', flush=True)\n        " + STUMM_120 + "\n")


class Zeitgrenze(LaufGrund):
    """A2051/A2386: ein hängender Arbeiter (ohne Lebenszeichen) wird beendet, sein Modul rot mit Testmethode gemeldet, die restlichen Module laufen weiter."""

    def test_haenger_beendet_rest_laeuft_weiter(self):
        self.datei("test_a_schlaeft.py", SCHLAEFT)
        for i in range(3):
            self.datei(f"test_m{i}.py", GRUEN)
        t0 = time.monotonic()
        rc, aus = self.lauf(1, grenze_s=3, ende=0)                                  # ein Prozess: schlaeft zuerst, dann m0–m2
        self.assertLess(time.monotonic() - t0, 60, aus)                              # nicht 120 s gewartet
        self.assertEqual(rc, 1, aus)
        self.assertIn("!! Kein Lebenszeichen: test_a_schlaeft (test_a_schlaeft.S.test_haengt) in p0", aus)
        self.assertIn("weiter mit 3 Modulen", aus)
        self.assertIn("ERROR: test_a_schlaeft.S.test_haengt (Kein Lebenszeichen: Prozess p0", aus)
        self.assertIn("jetzt hänge ich", aus)                                        # Ausgabe des Arbeiters gerettet (-u)
        for i in range(3):
            self.assertRegex(aus, rf"\[\d/4\] test_m{i} ok \d+\.\ds \(p0\)")         # Fortschritt je Modul
        self.assertIn("Ran 10 tests in", aus)                                        # 9 grün + der Hänger (test_haengt läuft vor test_vorher)
        self.assertEqual(aus.splitlines()[-1], "FAILED (errors=1)")
        with open(self.dauer, encoding="utf-8") as f:
            self.assertNotIn("test_a_schlaeft", json.load(f))                        # keine falsche Dauer gemessen

    def test_gegenprobe_ohne_haenger_keine_zeitgrenze(self):
        self.datei("test_m0.py", GRUEN)
        rc, aus = self.lauf(2, grenze_s=30, ende=0)
        self.assertEqual(rc, 0, aus)
        self.assertNotIn("Kein Lebenszeichen:", aus)
        self.assertIn("[1/1] test_m0 ok", aus)

    def test_frist_haelt_stand_fest_rc_124(self):
        self.datei("test_a_schlaeft.py", SCHLAEFT)
        self.datei("test_m0.py", GRUEN)
        rc, aus = self.lauf(2, grenze_s=600, ende=time.time() + testlauf.RESERVE_S + 4)
        self.assertEqual(rc, 124, aus)
        self.assertIn("=== Frist erreicht – Stand der Arbeiter", aus)
        self.assertIn("Läuft gerade: p", aus)
        self.assertIn("test_a_schlaeft · test_a_schlaeft.S.test_haengt", aus)
        self.assertIn("jetzt hänge ich", aus)
        self.assertTrue(aus.splitlines()[-1].startswith("FAILED"))
        self.assertEqual(testlauf.haenger(aus)[0][:len("Läuft gerade: p")], "Läuft gerade: p")

    def test_zeitgrenze_und_frist_aus_der_umgebung(self):
        with mock.patch.dict(os.environ, {"AMW_LEBENSZEICHEN_S": "45", "AMW_LAUF_ENDE": "1700000000"}):
            self.assertEqual((testlauf.stille_grenze(), testlauf.lauf_ende()), (90.0, 1700000000.0))
        with mock.patch.dict(os.environ, {"AMW_LEBENSZEICHEN_S": "x", "AMW_LAUF_ENDE": ""}):
            self.assertEqual((testlauf.stille_grenze(), testlauf.lauf_ende()), (2 * testlauf.LEBENSZEICHEN_S, None))
        self.assertEqual(testlauf.haenger("[3/9] test_x ok 1.0s (p1)\nRan 3 tests"),["zuletzt fertig: [3/9] test_x ok 1.0s (p1)"])


class Baum(LaufGrund):
    """A2055: ändert sich der Baum während des Laufs (HEAD oder Dateien, ohne daten/), ist der Lauf kein Beleg: rc 3, FAILED."""

    def git(self, *a):
        import subprocess
        subprocess.run(["git", "-C", self.ordner.name, *a], check=True, capture_output=True,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))

    def setUp(self):
        super().setUp()
        self.datei("test_m0.py", GRUEN)
        with open(os.path.join(self.ordner.name, ".gitignore"), "w", encoding="utf-8") as f:
            f.write("__pycache__/\ndauer.json\n")
        self.git("init", "-q")
        self.git("-c", "user.name=t", "-c", "user.email=t@t", "add", "-A")
        self.git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "x")

    def test_unveraendert_gruen(self):
        rc, aus = self.lauf(1, ende=0)
        self.assertEqual(rc, 0, aus)
        self.assertNotIn("Baum während", aus)

    def test_datei_im_baum_geaendert_kein_beleg(self):
        self.datei("test_m1.py", "import os\nimport unittest\n\nclass B(unittest.TestCase):\n    def test_baut(self):\n"
                                 "        open(os.path.join(os.getcwd(), 'halb.js'), 'w').write('x')\n"
                                 "        os.makedirs(os.path.join(os.getcwd(), 'daten'), exist_ok=True)\n"
                                 "        open(os.path.join(os.getcwd(), 'daten', 'egal.txt'), 'w').write('x')\n")
        vorher = testlauf.baum_stand(self.ordner.name)
        rc, aus = self.lauf(1, ende=0)
        self.assertEqual(rc, testlauf.RC_BAUM, aus)
        self.assertIn("!! Baum während des Laufs geändert: halb.js – dieser Lauf gilt nicht als Beleg", aus)   # daten/ zählt nicht
        self.assertEqual(aus.splitlines()[-1], "FAILED (baum geaendert)")
        self.assertIsNotNone(vorher)
        self.assertIsNone(testlauf.baum_stand(os.path.join(self.ordner.name, "gibt-es-nicht")))   # ohne Git: keine Prüfung


if __name__ == "__main__":
    unittest.main()


class Rechner(unittest.TestCase):
    """A2441 (B2994 Punkt 8, Marcel 14:37 „Fixier dich nicht an meine Hardware“): Prozesse je Lauf und Browser-Spuren aus Kernen,
    freiem Speicher und Last des Rechners, auf dem der Lauf startet – keine feste Zahl, kein Rechnerwissen im Code."""
    def test_simulierte_rechner(self):
        for kerne in (4, 8, 16, 32):
            for gb in (16, 48, 128):
                for last in (0.05, 0.9):
                    with self.subTest(kerne=kerne, gb=gb, last=last):
                        r = testlauf.rechnung(kerne, gb, gb * 0.7, last)
                        self.assertGreaterEqual(r["prozesse"], 1)                        # ein eingelassener Lauf rechnet immer
                        self.assertLessEqual(r["prozesse"], kerne)                       # nie mehr Prozesse als Kerne
                        self.assertLessEqual(r["prozesse"] * testlauf.PROZESS_GB, gb * 0.7 - gb * testlauf.RESERVE_ANTEIL + testlauf.PROZESS_GB)
                        self.assertGreaterEqual(r["browser"], 1)
                        self.assertLessEqual(r["browser"], r["prozesse"])
        ruhig, voll = testlauf.rechnung(16, 48, 34, 0.05), testlauf.rechnung(16, 48, 34, 0.9)
        self.assertGreater(ruhig["prozesse"], voll["prozesse"])                          # Last bremst
        self.assertGreater(testlauf.rechnung(32, 128, 90, 0.05)["prozesse"], testlauf.rechnung(8, 128, 90, 0.05)["prozesse"])   # Kerne zählen
        self.assertGreater(testlauf.rechnung(16, 128, 90, 0.05)["prozesse"], testlauf.rechnung(16, 16, 6, 0.05)["prozesse"])    # Speicher zählt
        self.assertGreater(testlauf.rechnung(32, 128, 90, 0.05)["browser"], testlauf.rechnung(4, 16, 11, 0.05)["browser"])

    def test_browser_spuren_gedeckelt(self):
        """P1270: dynamisch, aber ein Drittel der Prozesse, mindestens 2 – unter Volllast wackeln Browser-Tests."""
        self.assertEqual([testlauf.rechnung(k, 128, 100, 0.0)["browser"] for k in (6, 12, 32)], [2, 3, 8])   # A2445: Prozesse + Spuren ≤ Kerne
        self.assertEqual(testlauf.rechnung(1, 128, 100, 0.0)["browser"], 1)                  # nie mehr als Prozesse
        self.assertEqual(testlauf.rechnung(32, 16, 6, 0.0)["browser"], 1)                    # Speicher bremst

    def test_belegte_kerne_zaehlen(self):
        self.assertEqual(testlauf.rechnung(6, 64, 50, 0.0, belegt=6)["frei_kerne"], 0)       # 6 Prozesse auf 6 Kernen: voll
        self.assertEqual(testlauf.rechnung(8, 64, 50, 0.0, belegt=3)["frei_kerne"], 5)
        self.assertEqual(testlauf.rechnung(8, 64, 50, 0.5, belegt=3)["frei_kerne"], 4)       # Last 50 % > 3 belegte: es gilt das Größere

    def test_prozesse_aus_dem_rechner(self):
        with mock.patch.dict(os.environ, {"AMW_TESTPROZESSE": ""}), \
                mock.patch.object(testlauf, "messen", return_value=(12, 64.0, 40.0, 0.25)), \
                mock.patch.object(testlauf, "belegt_von_anderen", return_value=0):
            self.assertEqual(testlauf.prozesse(), testlauf.rechnung(12, 64.0, 40.0, 0.25)["prozesse"])
            self.assertEqual(testlauf.browser_spuren(), testlauf.rechnung(12, 64.0, 40.0, 0.25)["browser"])
        with mock.patch.dict(os.environ, {"AMW_TESTPROZESSE": "3", "AMW_BROWSER_SPUREN": "1"}):
            self.assertEqual((testlauf.prozesse(), testlauf.browser_spuren()), (3, 1))           # ausdrücklich gesetzt: gilt

    def test_messen_liefert_werte(self):
        kerne, gesamt, frei, last = testlauf.messen()
        self.assertGreaterEqual(kerne, 1)
        self.assertLessEqual(kerne, os.cpu_count() or 1)                                  # A2445: physische Kerne, nie mehr als logische
        self.assertTrue(0.0 <= last <= 1.0)
        self.assertTrue(gesamt is None or frei is None or 0 <= frei <= gesamt)


class PhysischeKerne(unittest.TestCase):
    """A2445 (B2994, TL #40597): Prozesse nach PHYSISCHEN Kernen; die Summe aller schweren Läufe – Testprozesse und Browser-Spuren –
    bleibt ≤ physische Kerne. Befund: L5727 lief mit 24 Prozessen auf 16 physischen (32 logischen) Kernen, Module brachen ein."""
    def test_summe_aller_laeufe_bleibt_unter_den_kernen(self):
        for kerne in (2, 4, 6, 8, 12, 16, 24, 32, 64):
            belegt = 0
            for _ in range(6):                                                      # Läufe nacheinander, solange Kerne frei sind
                r = testlauf.rechnung(kerne, 512, 400, 0.0, belegt)
                if r["frei_kerne"] < 1:
                    break
                with self.subTest(kerne=kerne, belegt=belegt):
                    if r["frei_kerne"] >= 2:
                        self.assertLessEqual(r["prozesse"] + r["browser"], r["frei_kerne"])
                    self.assertGreaterEqual(r["prozesse"], 1)
                belegt += r["prozesse"] + r["browser"]
            with self.subTest(kerne=kerne, summe=belegt):
                self.assertLessEqual(belegt, kerne + 1)                           # höchstens der letzte Ein-Prozess-Lauf ragt über

    def test_l5727_heute(self):
        r = testlauf.rechnung(16, 47.9, 34.7, 0.0)                                   # der Rechner aus dem Befund, ohne andere Läufe
        self.assertEqual((r["kerne"], r["belegt"]), (16, 0))
        self.assertLessEqual(r["prozesse"] + r["browser"], 16)
        zweiter = testlauf.rechnung(16, 47.9, 30.0, 0.0, belegt=r["prozesse"] + r["browser"])
        self.assertEqual(zweiter["frei_kerne"], 0)                                   # ein zweiter schwerer Lauf bekommt keinen Kern dazu

    def test_physische_kerne_gemessen(self):
        n = testlauf.physische_kerne()
        self.assertTrue(1 <= n <= (os.cpu_count() or 1))

    def test_unbekannt_halb_so_viele(self):
        with mock.patch.object(testlauf, "_PHYSISCH", []), mock.patch.object(testlauf, "_physisch_windows", return_value=None),                 mock.patch.object(testlauf, "_physisch_linux", return_value=None), mock.patch.object(testlauf, "_physisch_mac", return_value=None),                 mock.patch.object(testlauf.os, "cpu_count", return_value=32):
            self.assertEqual(testlauf.physische_kerne(), 16)

    def test_andere_laeufe_mit_browser(self):
        from amw import belegung
        liste = ([{"pid": 10, "eltern": 1, "name": "python", "gb": 0.1, "seit": None}]               # Lauf-Prozess
                 + [{"pid": 11 + i, "eltern": 10, "name": "python", "gb": 0.5, "seit": None} for i in range(4)]   # 4 Testprozesse
                 + [{"pid": 30 + i, "eltern": 11 + i, "name": n, "gb": 0.3, "seit": None} for i, n in enumerate(("chrome", "chromium"))]
                 + [{"pid": 40, "eltern": 30, "name": "chrome", "gb": 0.1, "seit": None}]                # Kind des Browsers: keine Spur
                 + [{"pid": os.getpid(), "eltern": 50, "name": "python", "gb": 0.1, "seit": None},       # dieser Prozess, eigener Lauf
                    {"pid": 50, "eltern": 1, "name": "python", "gb": 0.1, "seit": None}])
        self.assertEqual(belegung.lauf_kerne(liste, 10), 4 + 2)                       # 4 Testprozesse + 2 Browser-Spuren
        self.assertEqual(belegung.lauf_kerne(liste, 99), 1)                           # unbekannt = 1
        with mock.patch.object(belegung, "prozesse", return_value=liste), mock.patch.object(belegung, "lauf_prozesse", return_value={10, 50, 77}):
            self.assertEqual(testlauf.belegt_von_anderen(), 6)                        # der eigene Lauf (50) und Überbleibsel (77) zählen nicht
            with mock.patch.dict(os.environ, {"AMW_TESTPROZESSE": ""}), mock.patch.object(testlauf, "messen", return_value=(16, 64.0, 50.0, 0.0)):
                self.assertEqual(testlauf.prozesse(), testlauf.rechnung(16, 64.0, 50.0, 0.0, 6)["prozesse"])
                self.assertEqual((testlauf.RECHNER["kerne"], testlauf.RECHNER["belegt"]), (16, 6))


    def test_eine_rechnung_fuer_prozesse_und_spuren(self):
        """L5755: die Belegung änderte sich zwischen zwei Rechnungen – 11 Prozesse (2 belegt) und 3 Spuren (3 belegt), zusammen 14
        auf 13 freien Kernen. aufteilung() rechnet beides aus einem Stand."""
        belegt = iter([2, 3, 3, 3])
        with mock.patch.dict(os.environ, {"AMW_TESTPROZESSE": "", "AMW_BROWSER_SPUREN": ""}), \
                mock.patch.object(testlauf, "messen", return_value=(16, 64.0, 50.0, 0.0)), \
                mock.patch.object(testlauf, "belegt_von_anderen", side_effect=lambda: next(belegt)):
            n, spuren, vom_rechner = testlauf.aufteilung()
        self.assertTrue(vom_rechner)
        self.assertLessEqual(n + spuren, 16 - 2)
        self.assertEqual((testlauf.RECHNER["belegt"], testlauf.RECHNER["prozesse"], testlauf.RECHNER["browser"]), (2, n, spuren))
        with mock.patch.dict(os.environ, {"AMW_TESTPROZESSE": "4", "AMW_BROWSER_SPUREN": "1"}):
            self.assertEqual(testlauf.aufteilung(), (4, 1, False))                        # ausdrücklich gesetzt: gilt


# A2355 (CCamwTL #41586): ein Modul, das ein Browser-Testmodul importiert (test_leitstand_scroll → test_a2214_jetzt_seite), ist selbst
# Browser – sonst lief es im Kurztest mit und scheiterte unter Last an Zeitüberschreitungen. Eine Ebene reicht. Die Muster hier stückweise,
# damit diese Datei selbst kein Browser-Modul wird (L5826).
RUNDGANG = "from tests." + "rundgang import Rundgang\n"


class BrowserUeberImport(unittest.TestCase):
    def setUp(self):
        self.ordner = tempfile.TemporaryDirectory()
        self.addCleanup(self.ordner.cleanup)
        os.makedirs(os.path.join(self.ordner.name, "tests"))

    def datei(self, name, text):
        pfad = os.path.join(self.ordner.name, "tests", name)
        with open(pfad, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        return pfad

    def test_import_eines_browser_moduls_zaehlt(self):
        self.datei("test_seite.py", RUNDGANG)
        self.datei("test_schnell.py", GRUEN)
        faelle = {"from tests import test_seite as s\n": True, "from tests.test_seite import Klasse\n": True,
                  "import tests.test_seite\n": True, "from tests import test_schnell, test_seite\n": True,
                  "from tests import test_schnell\n": False, "import tests.abschotten\nfrom amw import testlauf\n": False,
                  "from tests import test_fehlt\n": False}
        for i, (text, browser) in enumerate(faelle.items()):
            with self.subTest(text=text):
                self.assertEqual(testlauf.ist_browser(self.datei(f"test_x{i}.py", text)), browser)

    def test_nur_eine_ebene(self):
        self.datei("test_seite.py", RUNDGANG)
        self.datei("test_mitte.py", "from tests import test_seite\n")
        self.assertTrue(testlauf.ist_browser(self.datei("test_mitte2.py", "from tests import test_seite\n")))
        self.assertFalse(testlauf.ist_browser(self.datei("test_oben.py", "from tests import test_mitte\n")))

    def test_leitstand_scroll_ist_browser(self):
        wurzel = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        da = dict(testlauf.module(wurzel))
        self.assertTrue(testlauf.ist_browser(da["test_leitstand_scroll"]))
        self.assertFalse(testlauf.ist_browser(da["test_testlauf"]))                     # diese Datei bleibt schnell
