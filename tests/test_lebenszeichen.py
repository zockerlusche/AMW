"""A2386 (Marcel W2564, TH167): keine feste Testzeit – Lebenszeichen statt Uhr. Je Testmethode eine Protokollzeile; spätestens nach
einem Takt (5 min, hier im Zeitraffer) ein Lebenszeichen, auch mitten in einer langen Methode und in der Wiederholung. Bleibt das
fällige Lebenszeichen aus: Gnadenfrist gleich lang, erst dann Abbruch (insgesamt 10 min Stille). Das Bündel rechnet ohne Frist."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import inspect
import os
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

from amw import buendel, laufdienst, testlauf
from tests.test_testlauf import LaufGrund

GRENZE = 3.0                                              # Zeitraffer: 10 min Stille → 3 s, Lebenszeichen fällig nach 1,5 s
LANG = 2.4 * GRENZE / 2                                   # „12 min“ bei einem Takt von „5 min“

LEBT_LANG = ("import time\nimport unittest\n\nclass T(unittest.TestCase):\n    def test_kurz(self):\n        pass\n\n"
             f"    def test_schlaeft_lange(self):\n        time.sleep({LANG})\n")

# Eine stumme Methode hält den ganzen Prozess fest (PyDLL gibt den Interpreter nicht frei) – auch der Faden fürs Lebenszeichen steht
STUMM = ("import ctypes\nimport os\nimport unittest\n\n\ndef stumm(s):\n    if os.name == 'nt':\n"
         "        ctypes.PyDLL('kernel32').Sleep(int(s * 1000))\n    else:\n        ctypes.PyDLL(None).usleep(int(s * 1000000))\n\n\n"
         "class S(unittest.TestCase):\n    def test_stumm(self):\n        print('jetzt stumm', flush=True)\n        stumm(120)\n\n"
         "    def test_vorher(self):\n        pass\n")

GRUEN = "import unittest\n\nclass T(unittest.TestCase):\n    def test_a(self):\n        pass\n"


def erst_rot_dann_lang(marke):
    """Rot beim ersten Mal; in der Wiederholung schläft die Methode „12 min“ und lebt dabei."""
    return (f"import os, time, unittest\n\nM = {marke!r}\n\nclass W(unittest.TestCase):\n    def test_w(self):\n"
            f"        if not os.path.exists(M):\n            open(M, 'w').close()\n            self.fail('erst rot')\n"
            f"        time.sleep({LANG})\n")


class Lebenszeichen(LaufGrund):
    def test_lange_methode_die_lebt_wird_nicht_abgebrochen(self):
        self.datei("test_lang.py", LEBT_LANG)
        rc, aus = self.lauf(1, grenze_s=GRENZE, ende=0)
        self.assertEqual(rc, 0, aus)
        self.assertNotIn(testlauf.KEIN_LEBEN, aus)
        self.assertNotIn("Gnadenfrist:", aus)
        self.assertIn("· lebt: p0 test_lang test_lang.T.test_schlaeft_lange", aus)       # Lebenszeichen auch in der Ausgabe des Laufs
        self.assertIn("Abbruch nach 3 s ohne Lebenszeichen (Lebenszeichen spätestens 1.5 s nach der letzten Zeile, dann 1.5 s Gnadenfrist)",
                      aus.splitlines()[0])                                               # Kopfzeile nennt die Regel
        self.assertEqual(aus.splitlines()[-1], "OK")

    def test_stumme_methode_nach_gnadenfrist_beendet_rest_laeuft(self):
        self.datei("test_a_stumm.py", STUMM)
        self.datei("test_m0.py", GRUEN)
        t0 = time.monotonic()
        rc, aus = self.lauf(1, grenze_s=GRENZE, ende=0)
        self.assertLess(time.monotonic() - t0, 60, aus)                                  # nicht 120 s gewartet
        self.assertEqual(rc, 1, aus)
        gnade = aus.find("?? Gnadenfrist: p0 test_a_stumm.S.test_stumm – fälliges Lebenszeichen fehlt")
        ende = aus.find(f"!! {testlauf.KEIN_LEBEN}: test_a_stumm (test_a_stumm.S.test_stumm) in p0")
        self.assertTrue(0 <= gnade < ende, aus)                                          # erst die Gnadenfrist, dann das Ende
        self.assertIn("Gnadenfrist um – Prozess beendet, weiter mit 1 Modulen", aus)
        self.assertIn(f"ERROR: test_a_stumm.S.test_stumm ({testlauf.KEIN_LEBEN}: Prozess p0", aus)   # Modul rot mit Grund
        self.assertIn("Letzte Zeilen des Protokolls:", aus)
        self.assertRegex(aus, r"\d\d:\d\d:\d\d test_a_stumm test_a_stumm\.S\.test_stumm\n")      # je Methode eine Protokollzeile
        self.assertIn("jetzt stumm", aus)
        self.assertRegex(aus, r"\[\d/\d\] test_m0 ok")
        self.assertEqual(testlauf.haenger(aus)[0][:len(f"!! {testlauf.KEIN_LEBEN}:")], f"!! {testlauf.KEIN_LEBEN}:")

    def test_lebenszeichen_auch_in_der_wiederholung(self):
        self.datei("test_w.py", erst_rot_dann_lang(os.path.join(self.ordner.name, "marke")))
        rc, aus = self.lauf(1, grenze_s=GRENZE, ende=0)
        self.assertEqual(rc, 0, aus)
        self.assertIn("=== Wiederholung", aus)
        self.assertIn("· lebt: pr test_w test_w.W.test_w", aus)
        self.assertEqual(testlauf.wackler(aus), ["test_w"])

    def test_takt_aus_der_umgebung(self):
        with mock.patch.dict(os.environ, {"AMW_LEBENSZEICHEN_S": "2"}):
            self.assertEqual((testlauf.lebenszeichen_s(), testlauf.stille_grenze()), (2.0, 4.0))
        with mock.patch.dict(os.environ, {"AMW_LEBENSZEICHEN_S": "x"}):
            self.assertEqual((testlauf.lebenszeichen_s(), testlauf.stille_grenze()), (300, 600))   # 5 min, Abbruch nach 10 min


class OhneFesteFrist(unittest.TestCase):
    def setUp(self):
        self.ordner = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.ordner.cleanup)

    def rechnen(self, code):
        befehl = f'"{sys.executable}" -c "{code}"'
        with open(os.path.join(self.ordner.name, "aus.txt"), "w", encoding="utf-8") as aus, \
                mock.patch.dict(os.environ, {"AMW_LAUF_STILLE_S": "1.5"}):
            t0 = time.monotonic()
            rc, grund = laufdienst.befehl_mit_stille(befehl, self.ordner.name, dict(os.environ), aus)
        return rc, grund, time.monotonic() - t0

    def test_ausgabe_lebt_laeuft_bis_zum_ende(self):
        # A2978: unter Last brauchte schon der Start von Shell und Python länger als die Stille-Grenze im Zeitraffer (rc 124, „seit 0
        # min still“) – die Stille zählt hier erst ab der ersten Ausgabe (der Befehl läuft), danach mit echter Uhr wie bisher
        echt = laufdienst.still_seit

        def still_seit(pfad, start):
            try:
                begonnen = os.path.getsize(pfad) > 0
            except OSError:
                begonnen = True
            return echt(pfad, start) if begonnen else 0.0
        with mock.patch.object(laufdienst, "still_seit", still_seit):
            rc, grund, dauer = self.rechnen("import time;[print(i, flush=True) or time.sleep(0.25) for i in range(16)]")
        self.assertEqual((rc, grund), (0, None))
        self.assertGreater(dauer, 3)                                                     # länger als die Stille-Grenze, kein Abbruch

    def test_stille_ausgabe_beendet_mit_rc_124(self):
        rc, grund, dauer = self.rechnen("import time;time.sleep(60)")
        self.assertEqual(rc, laufdienst.RC_FRIST)
        self.assertIn("still (kein Lebenszeichen)", grund or "")
        self.assertLess(dauer, 30)

    def test_buendel_und_vorgabe_ohne_frist(self):
        for f in (buendel.lauf_und_meldung, buendel.gesamtlauf_rechnen):
            self.assertIsNone(inspect.signature(f).parameters["frist_s"].default, f.__name__)   # vorher 7200 s → rc 124 nach 2 h
        self.assertEqual(laufdienst.FRIST_GESAMTLAUF_MIN, 0)
        self.assertEqual(laufdienst.STILLE_S, 15 * 60)

    def test_stille_aus_der_umgebung(self):
        with mock.patch.dict(os.environ, {"AMW_LAUF_STILLE_S": "kaputt"}):
            self.assertEqual(laufdienst.stille_s(), laufdienst.STILLE_S)


class FadenOhneSchlaf(unittest.TestCase):
    def test_ersetztes_time_sleep_laesst_den_faden_nicht_drehen(self):
        """A2393 (L5406): Der Lebenszeichen-Faden schlief mit time.sleep. Ersetzte ein Test time.sleep (test_umfrage), drehte er
        ohne Pause und füllte die Aufrufliste des Ersatzes (18894 Aufrufe in 0,3 s) – wie die Wartemeldung in L1718.
        A2978 (a2952_suite4: 68 != 0): gezählt werden nur Aufrufe aus dem Faden, den _Leben startet. Andere Fäden im Prozess (etwa
        „stand-vorrechnen“, den workbench.starten in früheren Tests startet und der nie endet) schlafen beim Ersatz echt weiter."""
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as ordner:
            vorher = set(threading.enumerate())
            leben = testlauf._Leben(os.path.join(ordner, "leben.txt"), os.path.join(ordner, "stand.txt"), 0.5)
            self.addCleanup(lambda: getattr(leben, "halt", None) and leben.halt.set())
            eigene = set(threading.enumerate()) - vorher
            self.assertTrue(eigene)                               # der Faden des Lebenszeichens läuft
            echt, aufrufe = time.sleep, []

            def schlaf(*a, **k):
                if threading.current_thread() in eigene:
                    aufrufe.append(a)
                return echt(*a, **k)                              # ohne Drehen – auch der eigene Faden fiele schon auf
            with mock.patch.object(time, "sleep", schlaf):
                threading.Event().wait(0.3)
            self.assertEqual(aufrufe, [])


if __name__ == "__main__":
    unittest.main()
