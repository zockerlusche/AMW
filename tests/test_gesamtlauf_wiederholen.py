"""A2279 (M25 schlank, Marcel 00:42, Lead F5419 A): wackelnde Tests im Gesamtlauf.

- amw.testlauf wiederholt jedes rote Modul einmal im selben Lauf: grün dabei → der Lauf ist grün, die Ausgabe nennt das Modul
  „~~ wackelt: …“; rot auch dabei → rot wie bisher. Wächter (Sofort-Ende), Frist (rc 124) und geänderter Baum werden nicht wiederholt.
- Wackelt dasselbe Modul zum zweiten Mal (B2942), bekommt der Lead eine Meldung – kein Paket.
- Bündel: ein Gesamtlauf an der Frist zählt nicht als rot – einmal neu über die Schlange, beim zweiten Mal Abbruch mit Meldung.
  Ausgeliefert wird nur rc 0 – nie, wenn nur eine Wiederholung grün war und etwas anderes rot ist.
- Dienst: ein Gesamtlauf an der Frist wird einmal neu eingereiht; erst die zweite Frist geht an den Lead."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import json
import os
import sys
import time
import unittest

from amw import betrieb, db, kern, laufdienst, testlauf
from tests.test_a2051_gesamtlauf_frist import Grund as FristGrund, TOT
from tests.test_a2123_buendel_ohne_agent import Grund as BuendelGrund
from tests.test_buendel_zusammensetzen import T1
from tests.test_testlauf import GRUEN, ROT, LaufGrund


def wackelt(marke, haengt=False):
    """Ein Modul, das beim ersten Mal rot ist (bzw. hängt) und beim zweiten Mal grün – die Marke liegt außerhalb von tests/."""
    # A2386: ein Hänger hält den ganzen Prozess fest (PyDLL) – mit time.sleep schriebe der Arbeiter weiter Lebenszeichen
    erst = ("ctypes.PyDLL('kernel32').Sleep(120000) if os.name == 'nt' else ctypes.PyDLL(None).usleep(120000000)" if haengt
            else "self.fail('wackelt')")
    return (f"import ctypes, os, time, unittest\n\nM = {marke!r}\n\nclass W(unittest.TestCase):\n    def test_eins(self):\n        pass\n\n"
            f"    def test_zwei(self):\n        if not os.path.exists(M):\n            open(M, 'w').close()\n            {erst}\n")


class Wiederholen(LaufGrund):
    def marke(self, name="marke"):
        return os.path.join(self.ordner.name, name)

    def test_rot_dann_gruen_ist_gruen_mit_wackelt(self):
        self.datei("test_gut.py", GRUEN)
        self.datei("test_wackel.py", wackelt(self.marke()))
        rc, aus = self.lauf(2)
        self.assertEqual(rc, 0, aus)
        self.assertIn("=== Wiederholung: 1 rotes Modul einmal im selben Lauf: test_wackel", aus)
        self.assertIn("~~ wackelt: test_wackel – im ersten Durchgang rot, bei der Wiederholung grün", aus)
        self.assertIn("AssertionError: wackelt", aus)                                  # der Bericht des ersten Durchgangs bleibt
        self.assertIn("Ran 5 tests in", aus)                                           # 3 + 2: die Wiederholung ersetzt den ersten Durchgang
        self.assertEqual(aus.splitlines()[-1], "OK")
        self.assertEqual(testlauf.wackler(aus), ["test_wackel"])

    def test_rot_dann_rot_bleibt_rot(self):
        self.datei("test_gut.py", GRUEN)
        self.datei("test_schlecht.py", ROT)
        rc, aus = self.lauf(2)
        self.assertEqual(rc, 1, aus)
        self.assertIn("=== Wiederholung: 1 rotes Modul einmal im selben Lauf: test_schlecht", aus)
        self.assertIn("=== Wiederholung – noch rot: test_schlecht", aus)
        self.assertEqual(testlauf.wackler(aus), [])
        self.assertIn("Ran 5 tests in", aus)
        self.assertEqual(aus.splitlines()[-1], "FAILED (failures=1, skipped=1)")       # nicht doppelt gezählt

    def test_wackeln_und_anderes_rot_bleibt_rot(self):
        """Lead F5419: grün bei der Wiederholung macht einen Lauf nicht grün, wenn etwas anderes rot bleibt."""
        self.datei("test_wackel.py", wackelt(self.marke()))
        self.datei("test_schlecht.py", ROT)
        rc, aus = self.lauf(2)
        self.assertEqual(rc, 1, aus)
        self.assertEqual(testlauf.wackler(aus), ["test_wackel"])
        self.assertTrue(aus.splitlines()[-1].startswith("FAILED"))

    def test_waechter_rot_wird_nicht_wiederholt(self):
        self.datei("test_sperrliste.py", ROT)
        self.datei("test_a.py", GRUEN)
        rc, aus = self.lauf(2)
        self.assertEqual(rc, 1, aus)
        self.assertIn("!! Wächter rot", aus)
        self.assertNotIn("Wiederholung", aus)

    def test_modul_ohne_lebenszeichen_wird_wiederholt(self):
        self.datei("test_wackel.py", wackelt(self.marke(), haengt=True))
        self.datei("test_gut.py", GRUEN)
        t0 = time.monotonic()
        rc, aus = self.lauf(1, grenze_s=3, ende=0)
        self.assertLess(time.monotonic() - t0, 60, aus)
        self.assertEqual(rc, 0, aus)
        self.assertIn("!! Kein Lebenszeichen: test_wackel", aus)
        self.assertEqual(testlauf.wackler(aus), ["test_wackel"])
        self.assertEqual(aus.splitlines()[-1], "OK")

    def test_frist_wird_nicht_wiederholt(self):
        self.datei("test_wackel.py", wackelt(self.marke(), haengt=True))
        rc, aus = self.lauf(1, grenze_s=600, ende=time.time() + testlauf.RESERVE_S + 4)
        self.assertEqual(rc, 124, aus)
        self.assertNotIn("Wiederholung", aus)

    def test_gegenprobe_gruen_ohne_wiederholung(self):
        self.datei("test_gut.py", GRUEN)
        rc, aus = self.lauf(2)
        self.assertEqual(rc, 0, aus)
        self.assertNotIn("Wiederholung", aus)
        self.assertEqual(testlauf.wackler(aus), [])


class ZweitesWackeln(FristGrund):
    def gruen_mit_wackler(self, *module, rc=0):
        datei = os.path.join(self.ordner.name, f"aus-{time.monotonic_ns()}.txt")
        with open(datei, "w", encoding="utf-8") as f:
            f.write("".join(f"{testlauf.WACKELT} {m} – im ersten Durchgang rot, bei der Wiederholung grün\n" for m in module) + "Ran 3 tests\n\nOK\n")
        lid = betrieb.lauf_start(self.con, self.pid, "CC1", "Gesamtlauf", warten=True, speicher_frei=32.0, braucht_gb=1, ergebnis_datei=datei)
        betrieb.lauf_ende(self.con, self.pid, "CC1", lid, rc)
        return lid

    def ereignisse(self):
        return [json.loads(r[0]) for r in self.con.execute("SELECT text FROM plan_ereignis WHERE art = ? ORDER BY id", (betrieb.WACKELT,))]

    def test_erstes_wackeln_nur_gemerkt_zweites_an_den_lead(self):
        l1 = self.gruen_mit_wackler("test_a")
        self.assertEqual(self.ereignisse(), [{"modul": "test_a", "lauf": l1}])
        self.assertFalse([k for k, _ in self.an_tl() if "wackelt" in k])
        l2 = self.gruen_mit_wackler("test_b")                                         # anderes Modul: noch keine Meldung
        self.assertFalse([k for k, _ in self.an_tl() if "wackelt" in k])
        l3 = self.gruen_mit_wackler("test_a")
        m = [k for k, _ in self.an_tl() if "wackelt" in k]
        self.assertEqual(m, [f"Test test_a wackelt zum 2. Mal (L{l1}, L{l3})"])
        self.assertEqual(len(self.ereignisse()), 3)
        self.assertNotIn(l2, [e["lauf"] for e in self.ereignisse() if e["modul"] == "test_a"])
        n = self.con.execute("SELECT COUNT(*) FROM aufgabe").fetchone()[0]
        self.assertEqual(n, 0)                                                         # kein Paket „Test stabilisieren“

    def test_roter_lauf_merkt_nichts(self):
        self.gruen_mit_wackler("test_a", rc=1)
        self.assertEqual(self.ereignisse(), [])


class DienstFrist(FristGrund):
    def test_erste_frist_neu_eingereiht_zweite_an_den_lead(self):
        lid = self.dienst_lauf(124)
        neu = self.con.execute("SELECT * FROM lauf WHERE id > ? ORDER BY id", (lid,)).fetchall()
        self.assertEqual(len(neu), 1)
        self.assertEqual((json.loads(neu[0]["befehl"]), neu[0]["ordner"]), ([self.befehl], self.ordner.name))
        self.assertIn(f"(neu nach der Frist von L{lid})", neu[0]["beschreibung"])
        self.assertFalse([k for k, _ in self.an_tl() if "an der Frist" in k])           # die erste Frist ist nicht rot und keine Meldung
        an_cc1 = [r[0] for r in self.con.execute("SELECT n.kurz FROM nachricht n JOIN empfang e ON e.nachricht_id = n.id WHERE e.agent = 'CC1'")]
        self.assertIn(f"L{lid} an der Frist – als L{neu[0]['id']} einmal neu eingereiht", an_cc1)
        laufdienst.Laufdienst(self.con, starten=lambda ziel, *args: ziel(*args)).runde()   # der neue rechnet – wieder an der Frist
        z = self.con.execute("SELECT * FROM lauf WHERE id = ?", (neu[0]["id"],)).fetchone()
        self.assertEqual(z["rc"], laufdienst.RC_FRIST)
        self.assertEqual(self.con.execute("SELECT COUNT(*) FROM lauf WHERE id > ?", (neu[0]["id"],)).fetchone()[0], 0)   # kein drittes Mal
        m = [k for k, _ in self.an_tl() if f"L{neu[0]['id']} Gesamtlauf an der Frist" in k]
        self.assertEqual(len(m), 1, self.an_tl())

    def test_wartegrund_geht_mit(self):
        from amw import wartegrund
        self.rc(124)
        lid = betrieb.lauf_start(self.con, self.pid, "CC1", "Gesamtlauf Probe", warten=True, speicher_frei=32.0, braucht_gb=1,
                                 befehl=[self.befehl], ordner=self.ordner.name, ergebnis_datei=os.path.join(self.ordner.name, "aus.txt"),
                                 waechter=TOT)
        with db.schreiben(self.con):
            aid = db.einfuegen(self.con, "aufgabe", projekt_id=self.pid, titel="X", agent="CC1", status="wartet", angelegt_utc=db.jetzt(),
                                   angelegt_von="TL")
            wartegrund.anlegen(self.con, self.pid, "CC1", aid, f"L{lid}")
        laufdienst.Laufdienst(self.con, starten=lambda ziel, *args: ziel(*args)).runde()
        neu = self.con.execute("SELECT id FROM lauf WHERE id > ?", (lid,)).fetchone()[0]
        self.assertEqual([a["id"] for a in wartegrund.wartet_auf_lauf(self.con, self.pid, neu)], [aid])    # wartet jetzt auf den neuen
        self.assertEqual([a["id"] for a in wartegrund.wartet_auf_lauf(self.con, self.pid, lid)], [])

    def test_gegenprobe_rot_wird_nicht_neu_eingereiht(self):
        lid = self.dienst_lauf(1)
        self.assertEqual(self.con.execute("SELECT COUNT(*) FROM lauf WHERE id > ?", (lid,)).fetchone()[0], 0)


class BuendelFrist(BuendelGrund):
    def folge(self, *rcs):
        """rechnen-Attrappe: gibt die rc der Reihe nach, merkt jeden Aufruf."""
        self.gerechnet = []

        def rechnen(stand):
            self.gerechnet.append(stand["sha"])
            return rcs[min(len(self.gerechnet), len(rcs)) - 1], 900 + len(self.gerechnet), None
        return rechnen

    def test_erste_frist_neu_dann_gruen_ausgeliefert(self):
        self.an()
        self.p_paket("Plus", T1, {"lib/a.py": "A = 1\n"})
        geliefert = []
        self.assertEqual(self.los(rechnen=self.folge(124, 0), kette=lambda zweig, lid: geliefert.append(lid)), "ausgeliefert")
        self.assertEqual((len(self.gerechnet), len(set(self.gerechnet)), geliefert), (2, 1, [902]))   # derselbe Stand, der zweite Lauf
        g = [e for e in self.ereignisse() if e.get("schritt") == "gesamtlauf"]
        self.assertEqual([(e["lauf"], e["rc"], e.get("neu_eingereiht")) for e in g], [(901, 124, True), (902, 0, None)])
        self.assertNotIn("geteilt", [e.get("schritt") for e in self.ereignisse()])     # die Frist ist kein Rot – kein Teilen

    def test_zweite_frist_abbruch_mit_meldung_ohne_release(self):
        self.an()
        self.p_paket("Plus", T1, {"lib/a.py": "A = 1\n"})
        geliefert = []
        self.assertEqual(self.los(rechnen=self.folge(124, 124, 0), kette=lambda zweig, lid: geliefert.append(lid)), "abgebrochen")
        self.assertEqual((len(self.gerechnet), geliefert, self.git("rev-parse", "main")), (2, [], self.main))
        self.assertTrue([k for k in self.an_lead() if "zweimal an der Frist (L901, L902)" in k], self.an_lead())

    def test_wackeln_und_anderes_rot_liefert_nie(self):
        """Lead F5419: die echte Ausgabe eines Laufs, in dem ein Modul wackelte und ein anderes rot blieb (rc 1), liefert nicht aus."""
        rc, aus = self.mischlauf()
        self.assertEqual(rc, 1, aus)
        datei = os.path.join(self.ordner.name, "misch.txt")
        with open(datei, "w", encoding="utf-8") as f:
            f.write(aus)
        befehl = f"\"{sys.executable}\" -c \"import sys; sys.stdout.write(open(r'{datei}', encoding='utf-8').read()); sys.exit({rc})\""
        kern.projekt_einstellen(self.con, self.pid, "TL", gesamtlauf_befehl=befehl)
        self.an()
        self.p_paket("Plus", T1, {"lib/a.py": "A = 1\n"})
        self.assertNotEqual(self.los(), "ausgeliefert")
        self.assertEqual((self.ausgeliefert, self.git("rev-parse", "main")), ([], self.main))
        self.assertFalse(self.con.execute("SELECT 1 FROM pruefung WHERE bauer = 'AMW' AND ergebnis = 'gruen'").fetchone())
        self.assertFalse([k for k in self.an_lead() if "wackelt" in k])                # keine Bündel-Meldung „wackelt“ ohne Auslieferung

    def test_gruen_mit_wackler_ausgeliefert_und_gemeldet(self):
        datei = os.path.join(self.ordner.name, "wackel.txt")
        with open(datei, "w", encoding="utf-8") as f:
            f.write(f"{testlauf.WACKELT} test_x – im ersten Durchgang rot, bei der Wiederholung grün\nRan 3 tests\n\nOK\n")
        befehl = f"\"{sys.executable}\" -c \"import sys; sys.stdout.write(open(r'{datei}', encoding='utf-8').read())\""
        kern.projekt_einstellen(self.con, self.pid, "TL", gesamtlauf_befehl=befehl)
        self.an()
        self.p_paket("Plus", T1, {"lib/a.py": "A = 1\n"})
        self.assertEqual(self.los(), "ausgeliefert")
        self.assertTrue([k for k in self.an_lead() if k.startswith("Bündel 1.2.4 ausgeliefert – wackelt: test_x")], self.an_lead())

    def mischlauf(self):
        """Ein echter amw.testlauf in einem eigenen Ordner: test_wackel wackelt, test_schlecht bleibt rot."""
        import io
        import tempfile
        o = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(o.cleanup)
        t = os.path.join(o.name, "tests")
        os.makedirs(t)
        for name, text in (("test_wackel.py", wackelt(os.path.join(o.name, "marke"))), ("test_schlecht.py", ROT)):
            with open(os.path.join(t, name), "w", encoding="utf-8") as f:
                f.write(text)
        aus = io.StringIO()
        rc = testlauf.steuern(n=2, wurzel=o.name, aus=aus, dauer_datei=os.path.join(o.name, "dauer.json"))
        self.assertIn("~~ wackelt: test_wackel", aus.getvalue())
        return rc, aus.getvalue()


if __name__ == "__main__":
    unittest.main()
