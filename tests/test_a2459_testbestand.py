"""A2459 (B3000, Marcel 06.12. 05:55–05:58, W2604): Testbestand schlank.
1. Kurztest je Paket ohne Browser-Tests, harte Grenze kurztest_min: an ihr endet er (kein Fehler), was nicht fertig war, steht mit
   Namen da und läuft im Nachtlauf.
2. Nachtlauf: ab 06:00 haben die Tagesläufe Vorrang – er startet nicht mehr, wartet er noch, startet er nicht, rechnet er, endet er
   an der Frist und die Meldung am Morgen nennt den Stand.
3. Paket-Tests test_aNNNN löscht die AMW im Nacht-Bündel (git rm, in Git bleiben sie; B3001, KR14 neu), sobald das Paket fertig ist
   und drei Nachtläufe für sie grün waren; was ein anderer Test oder die AMW beim Namen nennt, bleibt. Kein Archiv-Ordner."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import os
import subprocess
import tempfile
import time
import types
import unittest
from unittest import mock

from amw import buendel, buendel_auslieferung as ba, db, kern, nachtlauf, testlauf
from tests.test_nachtlauf_klick import Basis, zeit
from tests.test_testlauf import GRUEN, LaufGrund

WURZEL = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PFADE = dict(testlauf.module(WURZEL))
LANGSAM = "import time\nimport unittest\n\nclass T(unittest.TestCase):\n    def test_lang(self):\n        time.sleep(120)\n"
KLICK = "import unittest\nfrom tests import rundgang  # noqa\n\nclass T(unittest.TestCase):\n    def test_k(self):\n        pass\n"


class KurzOhneBrowser(unittest.TestCase):
    def test_keine_browser_module_je_paket(self):
        namen, weg = testlauf.kurz_plan(["amw/testlauf.py"], WURZEL)
        browser = {n for n, p in PFADE.items() if testlauf.ist_browser(p)}
        self.assertTrue(browser)
        self.assertFalse(set(namen) & browser)
        self.assertTrue(set(weg) & browser)                                              # genannt, nicht still weggelassen
        b = sorted(browser)[0]
        namen, weg = testlauf.kurz_plan([f"tests/{b}.py"], WURZEL, dauern={}, budget_s=300, prozesse=4)   # auch der eigene Klick-Test
        self.assertNotIn(b, namen)
        self.assertIn(b, weg)


class HarteGrenze(LaufGrund):
    def test_an_der_grenze_endet_er_und_nennt_den_rest(self):
        """A3017: test_langsam ist ein geändertes Testmodul (direkt) – offen an der Grenze heißt nicht grün; offene Füller:
        test_kurztest_zeitgrenze."""
        self.datei("test_schnell.py", GRUEN)
        self.datei("test_langsam.py", LANGSAM)
        self.datei("test_klick.py", KLICK)
        t0 = time.monotonic()
        with mock.patch.object(testlauf, "kurz_budget_s", return_value=testlauf.KURZ_RESERVE_S + 6):
            rc, aus = self.lauf(2, kurz_dateien=["tests/test_schnell.py", "tests/test_langsam.py", "tests/test_klick.py"])
        self.assertLess(time.monotonic() - t0, 60, aus)                                  # nicht die 120 s des langsamen Tests
        self.assertEqual(rc, testlauf.RC_OFFEN, aus)
        self.assertIn("1 Browser-Module erst im Nachtlauf", aus)
        self.assertIn("harte Grenze", aus.splitlines()[0])
        self.assertRegex(aus, r"!! Zeitgrenze .* erreicht – 1 Module nicht gelaufen, erst im Nachtlauf: test_langsam")
        self.assertIn("Ran 3 tests", aus)                                                # test_schnell lief ganz
        self.assertEqual(aus.splitlines()[-1], "FAILED (nicht gelaufen=1)")
        self.assertNotIn("test_klick ", aus)

    def test_rote_module_bleiben_rot_wenn_die_wiederholung_nicht_mehr_laeuft(self):
        s = types.SimpleNamespace(rote=["test_x"], summe={k: 0 for k in testlauf.ZAEHLER}, je_modul={"test_x": {"failures": 1, "ran": 2}},
                                  berichte=["FAIL"], gesamt=3, aus=open(os.devnull, "w", encoding="utf-8"), offen=[])
        self.addCleanup(s.aus.close)
        s.summe.update(failures=1, ran=5)
        s.starten = lambda nr, namen: None

        def warten():                                                                    # die Grenze kommt, bevor test_x fertig ist
            s.offen.append("test_x")
            return False
        frist, wackler = testlauf.wiederholen(s, warten)  # type: ignore[arg-type]
        self.assertEqual((frist, wackler, s.rote), (False, [], ["test_x"]))
        self.assertEqual(s.summe["failures"], 1)                                         # kein falsches Grün


class NachtBis6(Basis):
    def test_ab_6_uhr_startet_keiner(self):
        self.assertTrue(nachtlauf.faellig(self.con, self.pid, zeit(5, 59)))
        self.assertFalse(nachtlauf.faellig(self.con, self.pid, zeit(6, 0)))
        with self.assertRaises(kern.AmwFehler):
            kern.projekt_einstellen(self.con, self.pid, kern.ENTWICKLER, klick_nacht="06:30")

    def test_ende_ist_6_uhr_dieser_nacht(self):
        self.assertEqual(nachtlauf.ende_ts(zeit(2, 5)), zeit(6, 0).timestamp())
        self.assertEqual(nachtlauf.ende_ts(zeit(23, 0, tag=1)), zeit(6, 0).timestamp())

    def test_rechnen_gibt_6_uhr_mit_und_haelt_den_stand_fest(self):
        aufrufe = []
        ausgabe = "".join(f"[{i}/5] test_m{i} ok 1.0s (p0)\n" for i in range(1, 3)) + "\n=== Frist erreicht – Stand der Arbeiter (1 laufen noch)\n"
        pfad = os.path.join(self.ordner.name, "L11.txt")
        with open(pfad, "w", encoding="utf-8") as f:
            f.write(ausgabe)
        with db.schreiben(self.con):
            lid = db.einfuegen(self.con, "lauf", projekt_id=self.pid, agent="TL", beschreibung="x", status="fertig", angemeldet_utc=db.jetzt())
        with mock.patch.object(nachtlauf.kern, "projekt_ordner", return_value=self.ordner.name), \
                mock.patch("amw.buendel.baum_auf"), mock.patch("amw.buendel._git", return_value=(0, "b" * 40)), \
                mock.patch("amw.laufdienst.ergebnis_pfad", return_value=pfad), \
                mock.patch("amw.buendel.gesamtlauf_rechnen", side_effect=lambda *a, **k: aufrufe.append(k) or (124, lid, None)):
            e = nachtlauf.rechnen(self.con, self.pid, zeit(2, 5))
        self.assertEqual(aufrufe[0]["ende_ts"], zeit(6, 0).timestamp())
        self.assertEqual(e["ende"], {"gerechnet": 2, "gesamt": 5})
        kurz = nachtlauf.melden(self.con, self.pid, zeit(7, 0)) or ""
        self.assertIn("um 06:00 beendet: 2 von 5 Modulen", kurz)
        text = self.con.execute("SELECT text FROM nachricht ORDER BY id DESC").fetchone()[0]
        self.assertIn("3 nicht gelaufen", text)

    def test_wartet_er_um_6_noch_startet_er_nicht(self):
        enden = []
        with mock.patch.object(buendel, "einstellungen", return_value={"gesamtlauf_befehl": "python -m amw.testlauf"}), \
                mock.patch("amw.betrieb.lauf_start", return_value=9), mock.patch("amw.belegung.lauf_merken"), \
                mock.patch("amw.belegung.lauf_vergessen"), mock.patch("amw.betrieb.lauf_zeile", return_value={"status": "angemeldet"}), \
                mock.patch("amw.betrieb.lauf_ende", side_effect=lambda *a, **k: enden.append((a, k))):
            rc, lid, grund = buendel.gesamtlauf_rechnen(self.con, self.pid, self.ordner.name, "b" * 40, "t", None, warte=lambda s: None,
                                                        klick_basis=None, ende_ts=time.time() - 1)
        self.assertEqual((rc, lid), (None, 9))
        self.assertIn("Tagesläufe haben Vorrang", grund or "")
        self.assertTrue(enden[0][1]["abgebrochen"])


class PaketTestsReif(Basis):
    def setUp(self):
        super().setUp()
        self.baum = os.path.join(self.ordner.name, "baum")
        os.makedirs(os.path.join(self.baum, "tests"))
        os.makedirs(os.path.join(self.baum, "amw"))
        self.a = {}
        for name, status in (("alt", "fertig"), ("jung", "fertig"), ("offen", "laeuft"), ("genannt", "fertig")):
            with db.schreiben(self.con):
                aid = db.einfuegen(self.con, "aufgabe", projekt_id=self.pid, titel=name, angelegt_von="TL", status=status,
                                   angelegt_utc=db.jetzt())
            self.a[name] = f"test_a{aid:04d}_{name}"
            self.schreiben(f"tests/{self.a[name]}.py", GRUEN)
        self.schreiben("tests/test_fach.py", f"from tests.{self.a['genannt']} import T  # noqa\n")
        for rc, rot in ((0, []), (0, []), (124, []), (1, [self.a["jung"]])):
            self.ereignis(rc=rc, rot=[{"modul": m, "zeile": "x"} for m in rot])

    def schreiben(self, pfad, text):
        with open(os.path.join(self.baum, *pfad.split("/")), "w", encoding="utf-8", newline="\n") as f:
            f.write(text)

    def test_nur_fertig_drei_naechte_gruen_und_ungenannt(self):
        self.assertEqual(nachtlauf.paket_tests_reif(self.con, self.pid, self.baum, hat=lambda sha, p: True), [self.a["alt"]])

    def test_nacht_auf_einem_stand_ohne_die_datei_zaehlt_nicht(self):
        self.assertEqual(nachtlauf.paket_tests_reif(self.con, self.pid, self.baum, hat=lambda sha, p: False), [])


class LoeschenImBuendel(unittest.TestCase):
    def setUp(self):
        self.ordner = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.ordner.cleanup)
        self.baum = self.ordner.name
        os.makedirs(os.path.join(self.baum, "tests"))
        for n in ("test_a0001_alt", "test_fach"):
            with open(os.path.join(self.baum, "tests", f"{n}.py"), "w", encoding="utf-8", newline="\n") as f:
                f.write(GRUEN)
        self.git("init", "-q")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "start")
        self.schritte = []

    def git(self, *a, ok=(0,)):
        r = subprocess.run(["git", "-C", self.baum, "-c", "user.name=t", "-c", "user.email=t@t", *a], capture_output=True, text=True,
                           stdin=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        self.assertIn(r.returncode, ok, r.stderr)
        return r.returncode, r.stdout

    def lauf(self, stufe):
        return types.SimpleNamespace(stufe=stufe, con=None, pid=1, ziel=self.baum, git=self.git,
                                     schritt=lambda text, **w: self.schritte.append((text, w)))

    def test_nachts_geloescht_eigener_commit_mit_protokoll(self):
        with mock.patch.object(nachtlauf, "paket_tests_reif", return_value=["test_a0001_alt"]):
            self.assertEqual(ba.Lauf.paket_tests_loeschen(self.lauf("nacht")), ["test_a0001_alt"])  # type: ignore[arg-type]
        self.assertFalse(os.path.exists(os.path.join(self.baum, "tests", "test_a0001_alt.py")))
        self.assertFalse(os.path.exists(os.path.join(self.baum, "tests", "archiv")))                      # kein Archiv-Ordner
        self.assertIn("Paket-Tests gelöscht: 1", self.git("log", "-1", "--format=%s")[1])
        self.assertEqual(self.git("show", "--name-status", "--format=", "HEAD")[1].split(), ["D", "tests/test_a0001_alt.py"])
        self.assertEqual(self.git("status", "--porcelain")[1], "")
        self.assertEqual([n for n, _ in testlauf.module(self.baum)], ["test_fach"])
        self.assertEqual(self.git("show", "HEAD~1:tests/test_a0001_alt.py")[1], GRUEN)                   # in Git bleibt er
        text, w = self.schritte[0]
        self.assertEqual((w["schritt"], w["module"], w["bytes"]), ("paket_tests", ["test_a0001_alt"], len(GRUEN.encode())))

    def test_fix_und_hand_loeschen_nicht(self):
        with mock.patch.object(nachtlauf, "paket_tests_reif", return_value=["test_a0001_alt"]) as r:
            self.assertEqual(ba.Lauf.paket_tests_loeschen(self.lauf("fix")), [])  # type: ignore[arg-type]
        r.assert_not_called()

    def test_fehler_haelt_das_buendel_nicht_auf(self):
        with mock.patch.object(nachtlauf, "paket_tests_reif", return_value=["test_gibt_es_nicht"]):
            self.assertEqual(ba.Lauf.paket_tests_loeschen(self.lauf("nacht")), [])  # type: ignore[arg-type]
        self.assertEqual(self.git("status", "--porcelain")[1], "")
        self.assertEqual(self.schritte[0][1]["schritt"], "paket_tests")
        self.assertIn("nicht gelöscht", self.schritte[0][0])


if __name__ == "__main__":
    unittest.main()
