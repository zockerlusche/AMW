"""A2443 (Fix-Fenster B2994, B2993 Punkt 1 „≤ 5 min“): der Kurztest hält sein Zeitbudget.
- Budget je Kurztest: Projekt-Einstellung kurztest_min (Vorgabe 5), `amw lauf ausfuehren` gibt sie als AMW_KURZTEST_MIN weiter; gerechnet
  nach den gemessenen Dauern, verteilt auf die Prozesse des Laufs.
- Reihenfolge nach Nähe: (i) Wächter/Immer-Tests, (ii) geänderte/neue Testmodule und die direkten Tests der geänderten Dateien
  (test_<modul>*, Tests, die die Datei im Namen nennen) – immer; (iii) die übrigen Treffer der Karte nach Dauer aufsteigend, solange das
  Budget reicht.
- Was nicht passt, nennt die Kopfzeile mit Zahl („n Module erst im Nachtlauf“) – kein stilles Weglassen; der Volltest rechnet alles."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import io
import json
import os
import tempfile
import types
import unittest
from unittest import mock

from amw import cli, kern, rechte, testlauf
from tests.test_projekte import ZweiProjekte

WURZEL = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PFADE = dict(testlauf.module(WURZEL))


class Budget(unittest.TestCase):
    def setUp(self):
        self.voll, nichts = testlauf.kurz_plan(["amw/testlauf.py"], WURZEL)             # ohne Budget: alle Treffer wie bisher …
        self.assertTrue(all(testlauf.ist_browser(PFADE[n]) for n in nichts))             # … außer den Browser-Modulen (A2459)
        self.browser = nichts
        self.direkt = set(testlauf.IMMER) | {"test_testlauf"}
        self.dauern = {n: (1.0 if n in self.direkt else 10.0) for n in PFADE}            # gemessene Dauern als Attrappe

    def test_kern_modul_bleibt_im_budget_direkte_tests_immer_drin(self):
        namen, weg = testlauf.kurz_plan(["amw/testlauf.py"], WURZEL, dauern=self.dauern, budget_s=60, prozesse=1)
        self.assertIn("test_testlauf", namen)                                            # direkter Test
        self.assertTrue(set(testlauf.IMMER) <= set(namen))
        self.assertLessEqual(sum(self.dauern[n] for n in namen), 60)
        self.assertTrue(weg)                                                             # testlauf laden fast alle – zu viel
        self.assertEqual(sorted(set(namen) | set(weg)), sorted(set(self.voll) | set(self.browser)))   # nichts still weggelassen
        self.assertFalse(set(namen) & set(weg))

    def test_schnellste_treffer_zuerst(self):
        dauern = dict(self.dauern)
        rest = [n for n in self.voll if n not in self.direkt]
        schnell = rest[-1]
        dauern[schnell] = 2.0
        namen, weg = testlauf.kurz_plan(["amw/testlauf.py"], WURZEL, dauern=dauern, budget_s=40, prozesse=1)
        self.assertIn(schnell, namen)
        self.assertTrue(max((dauern[n] for n in namen if n not in self.direkt), default=0) <= min(dauern[n] for n in weg))

    def test_budget_auf_die_prozesse_verteilt(self):
        eins = testlauf.kurz_plan(["amw/testlauf.py"], WURZEL, dauern=self.dauern, budget_s=60, prozesse=1)[0]
        vier = testlauf.kurz_plan(["amw/testlauf.py"], WURZEL, dauern=self.dauern, budget_s=60, prozesse=4)[0]
        self.assertGreater(len(vier), len(eins))

    def test_prozesse_zaehlen_nur_mit_ihrem_gemessenen_anteil(self):                    # L5729: 24 Prozesse ≈ 8–9 volle
        namen, _ = testlauf.kurz_plan(["amw/testlauf.py"], WURZEL, dauern=self.dauern, budget_s=60, prozesse=24)
        self.assertLessEqual(sum(self.dauern[n] for n in namen), 60 * 24 * testlauf.KURZ_ANTEIL)
        self.assertLess(testlauf.KURZ_ANTEIL, 0.5)

    def test_direkte_tests_auch_ueber_dem_budget(self):
        # A3035: 100 s – über dem Budget, unter KURZ_GRENZE_S × KURZ_ANTEIL (darüber rechnet ein direktes Modul der Nachtlauf)
        namen, weg = testlauf.kurz_plan(["amw/testlauf.py"], WURZEL, dauern={n: 100.0 for n in PFADE}, budget_s=60, prozesse=1)
        self.assertIn("test_testlauf", namen)
        self.assertTrue(set(testlauf.IMMER) <= set(namen))
        self.assertTrue(weg)

    def test_datei_im_testnamen_ist_direkt(self):
        self.assertTrue(testlauf.nennt_datei("test_kern", "kern"))
        self.assertTrue(testlauf.nennt_datei("test_a2440_kurztest", "kurztest"))
        self.assertTrue(testlauf.nennt_datei("test_testlauf_klick", "testlauf"))
        self.assertFalse(testlauf.nennt_datei("test_kernzeit", "kern"))
        self.assertFalse(testlauf.nennt_datei("test_cli_x", "li"))

    def test_randdatei_unveraendert_alle_treffer(self):
        namen, weg = testlauf.kurz_plan(["amw/grobplan.py"], WURZEL, dauern={}, budget_s=300, prozesse=4)
        self.assertTrue(all(testlauf.ist_browser(PFADE[n]) for n in weg))                # A2459: nur Browser-Module fehlen
        self.assertEqual(namen, testlauf.kurz_auswahl(["amw/grobplan.py"], WURZEL))

    def test_neue_testdatei_ist_direkt(self):
        namen, _ = testlauf.kurz_plan(["amw/testlauf.py", "tests/test_a2443_kurz_budget.py"], WURZEL,
                                      dauern={n: 100.0 for n in PFADE}, budget_s=60, prozesse=1)   # A3035: unter der Grenze
        self.assertIn("test_a2443_kurz_budget", namen)

    def test_budget_aus_der_umgebung(self):
        with mock.patch.dict(os.environ, {"AMW_KURZTEST_MIN": "8"}):
            self.assertEqual(testlauf.kurz_budget_s(), 480)
        with mock.patch.dict(os.environ, {"AMW_KURZTEST_MIN": "x"}):
            self.assertEqual(testlauf.kurz_budget_s(), 300)
        with mock.patch.dict(os.environ):
            os.environ.pop("AMW_KURZTEST_MIN", None)
            self.assertEqual(testlauf.kurz_budget_s(), 300)                               # Vorgabe 5 min


class Kopfzeile(unittest.TestCase):
    def test_kopfzeile_nennt_die_verschobenen_module(self):
        with tempfile.TemporaryDirectory() as t:
            datei = os.path.join(t, "testdauer.json")
            with open(datei, "w", encoding="utf-8") as f:
                json.dump({n: 100.0 for n in PFADE}, f)
            aus = io.StringIO()
            with mock.patch.object(testlauf, "geaendert_seit", return_value=["amw/testlauf.py"]), \
                    mock.patch.object(testlauf, "_Steuerung") as st, mock.patch.object(testlauf, "verteilen", return_value=[]) as v, \
                    mock.patch.dict(os.environ, {"AMW_KURZTEST_MIN": "5"}):
                st.return_value.laufend = False
                st.return_value.summe = {"failures": 0, "errors": 0, "unexpected_successes": 0, "ran": 0}
                st.return_value.rote = []
                try:
                    testlauf.steuern(n=2, wurzel=WURZEL, aus=aus, kurz="main", dauer_datei=datei)
                except Exception:                                                        # noqa: BLE001 – nur Auswahl und Kopfzeile zählen
                    pass
        kopf = aus.getvalue()
        self.assertRegex(kopf, r"\d+ Module erst im Nachtlauf")
        self.assertIn("5 min", kopf)
        gewaehlt = {n for n, _ in v.call_args[0][0]}
        self.assertIn("test_testlauf", gewaehlt)
        self.assertNotIn("Gesamtlauf", kopf.splitlines()[0])


class Einstellung(ZweiProjekte):
    def test_kurztest_min_setzt_der_lead(self):
        kern.projekt_einstellen(self.con, self.a, "TL", kurztest_min=8)
        e = json.loads(self.con.execute("SELECT einstellungen FROM projekt WHERE id = ?", (self.a,)).fetchone()[0])
        self.assertEqual(e["kurztest_min"], 8)
        with self.assertRaises(kern.AmwFehler):
            kern.projekt_einstellen(self.con, self.a, "TL", kurztest_min=500)
        with self.assertRaises(kern.AmwFehler):
            kern.projekt_einstellen(self.con, self.a, "Shop1", kurztest_min=3)
        self.assertIn("kurztest_min", rechte.RECHTE_EINSTELLUNGEN)   # seit A2301 in rechte.py

    def test_fix_im_buendel_haelt_dasselbe_budget(self):                                 # TL #40591: buendel_auslieferung.fix_module
        from amw import buendel_auslieferung as ba
        kern.projekt_einstellen(self.con, self.a, "TL", kurztest_min=7)
        schritte = []
        lauf = types.SimpleNamespace(con=self.con, pid=self.a, ziel=WURZEL, schritt=lambda text, **w: schritte.append((text, w)),
                                     git=lambda *a, **k: (0, "amw/testlauf.py\n" if a[0] == "diff" else ""))
        with mock.patch.object(testlauf, "kurz_plan", return_value=(["test_testlauf", "test_sperrliste"], ["test_x", "test_y"])) as p, \
                mock.patch.object(testlauf, "prozesse", return_value=24):
            namen = ba.Lauf.fix_module(lauf, "abc")  # type: ignore[arg-type]  # nur was fix_module braucht
        self.assertEqual(namen, ["test_sperrliste", "test_testlauf"])
        args = p.call_args[0]
        self.assertEqual((args[0], args[3], args[4]), (["amw/testlauf.py"], 420, 24))
        self.assertEqual(schritte[0][1]["verschoben"], ["test_x", "test_y"])
        self.assertIn("2 Testmodule erst im Nachtlauf", schritte[0][0])

    def test_projekt_ohne_python_tests_wie_vor_dem_fix(self):                          # Marcel 20:52 (TL #40666)
        from amw import buendel_auslieferung as ba
        baum = os.path.join(self.ordner.name, "spiel")
        os.makedirs(os.path.join(baum, "held"))
        with open(os.path.join(baum, "held", "held.gd"), "w", encoding="utf-8") as f:
            f.write("extends Node\n")
        self.assertEqual(testlauf.kurz_plan(["held/held.gd"], baum, dauern={}, budget_s=300, prozesse=4), ([], []))
        schritte = []
        lauf = types.SimpleNamespace(con=self.con, pid=self.b, ziel=baum, schritt=lambda text, **w: schritte.append(text),
                                     git=lambda *a, **k: (0, "held/held.gd\n" if a[0] == "diff" else ""))
        self.assertIsNone(ba.Lauf.fix_module(lauf, "abc"))  # type: ignore[arg-type]  # None = der Fix rechnet den ganzen gesamtlauf_befehl
        self.assertEqual(schritte, [])

    def test_lauf_gibt_das_budget_weiter(self):
        self.assertNotIn("AMW_KURZTEST_MIN", cli._lauf_projekt_umgebung(self.con, self.a))
        kern.projekt_einstellen(self.con, self.a, "TL", kurztest_min=8, gesamtlauf_prozesse=3)
        u = cli._lauf_projekt_umgebung(self.con, self.a)
        self.assertEqual(u["AMW_KURZTEST_MIN"], "8")
        self.assertEqual(u["AMW_TESTPROZESSE"], "3")


if __name__ == "__main__":
    unittest.main()
