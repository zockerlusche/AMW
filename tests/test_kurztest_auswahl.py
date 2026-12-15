"""A2865 (12.12.: drei grüne Pakete machten main rot – A2734 → test_a2006_leitstand, A2733 → test_nummern_ausgabe, A2849 →
test_hilfesaetze_kurz): der Kurztest (amw.testlauf --kurz) nimmt immer die übergreifenden Tests mit (eine Liste im Modul) und die
Tests, die eine im Diff geänderte oder neue Funktion aus amw/ nennen – auch, wenn das Zeitbudget sonst nichts mehr hergibt."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import io
import os
import tempfile
import unittest
from unittest import mock

from amw import testlauf

WURZEL = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ALLE = {n for n, _ in testlauf.module(WURZEL)}
# Budget reicht für keinen gewöhnlichen Treffer; A3035: 100 s liegt unter KURZ_GRENZE_S × KURZ_ANTEIL – die direkten bleiben direkt
KNAPP = {"budget_s": 1, "dauern": {n: 100.0 for n in ALLE}}


def _stand(datei):
    """Inhalt und Zeitstempel einer Datei – None, wenn es sie nicht gibt."""
    try:
        with open(datei, "rb") as f:
            return f.read(), os.stat(datei).st_mtime_ns
    except OSError:
        return None


def _zeile(datei, text):
    with open(os.path.join(WURZEL, *datei.split("/")), encoding="utf-8") as f:
        return next(i for i, z in enumerate(f.read().splitlines(), 1) if text in z)


def diff_nummern_karte():
    """Ein Diff (-U0), der eine Zeile im Rumpf von workbench._nummern_karte ändert – ohne def-Zeile im Diff selbst."""
    nr = _zeile("amw/workbench.py", "def _nummern_karte(") + 3
    return ("diff --git a/amw/workbench.py b/amw/workbench.py\n--- a/amw/workbench.py\n+++ b/amw/workbench.py\n"
            f"@@ -{nr} +{nr} @@\n-    from . import karte, nummern\n+    from . import karte, nummern  # geändert\n")


class Liste(unittest.TestCase):
    def test_die_uebergreifenden_tests_stehen_an_einer_stelle(self):
        for n in ("test_hilfesaetze_kurz", "test_a2006_leitstand", "test_sperrliste"):
            self.assertIn(n, testlauf.UEBERGREIFEND)
        self.assertIn("test_texte*", testlauf.UEBERGREIFEND)
        self.assertEqual(testlauf.uebergreifende({"test_texte_en", "test_a2089_texte", "test_textanker", "test_x"}),
                         {"test_texte_en", "test_a2089_texte"})

    def test_laufen_bei_jeder_aenderung_mit_auch_ohne_budget(self):
        for geaendert in (["amw/grobplan.py"], ["README.md"], ["tests/test_platz.py"]):
            namen = set(testlauf.kurz_plan(geaendert, WURZEL, **KNAPP)[0])
            for n in ("test_hilfesaetze_kurz", "test_a2006_leitstand", "test_sperrliste", "test_a2089_texte"):
                self.assertIn(n, namen, geaendert)


class NurText(unittest.TestCase):
    def test_diff_der_nur_einen_text_aendert_waehlt_test_hilfesaetze_kurz(self):
        diff = ('diff --git a/amw/workbench/texte/de.json b/amw/workbench/texte/de.json\n--- a/amw/workbench/texte/de.json\n'
                '+++ b/amw/workbench/texte/de.json\n@@ -10 +10 @@\n-  "x_h": "Alt.",\n+  "x_h": "Neu.",\n')
        self.assertEqual(testlauf.geaenderte_funktionen(diff, WURZEL), set())
        namen = testlauf.kurz_plan(["amw/workbench/texte/de.json"], WURZEL, diff=diff, **KNAPP)[0]
        self.assertIn("test_hilfesaetze_kurz", namen)
        self.assertIn("test_hilfesaetze_kurz", testlauf.kurz_auswahl(["amw/workbench/texte/de.json"], WURZEL, diff=diff))


class Funktionen(unittest.TestCase):
    def test_rumpf_geaendert_findet_die_funktion(self):
        self.assertIn("_nummern_karte", testlauf.geaenderte_funktionen(diff_nummern_karte(), WURZEL))

    def test_diff_der_workbench_nummern_karte_aendert_waehlt_test_nummern_ausgabe(self):
        diff = diff_nummern_karte()
        namen = testlauf.kurz_plan(["amw/workbench.py"], WURZEL, diff=diff, **KNAPP)[0]
        self.assertIn("test_nummern_ausgabe", namen)
        self.assertLess(len(namen), len(ALLE) / 2)                              # nicht die ganze Suite
        ohne = testlauf.kurz_plan(["amw/workbench.py"], WURZEL, **KNAPP)[0]
        self.assertNotIn("test_nummern_ausgabe", ohne)                          # ohne Diff fiele er dem Budget zum Opfer

    def test_neue_entfernte_und_kopf_funktionen(self):
        diff = ("diff --git a/amw/xyz_neu.py b/amw/xyz_neu.py\nnew file mode 100644\n--- /dev/null\n+++ b/amw/xyz_neu.py\n"
                "@@ -0,0 +1,4 @@\n+def ganz_neu(a):\n+    return a\n+    async def innen():\n+        pass\n"
                "diff --git a/amw/xyz_weg.py b/amw/xyz_weg.py\ndeleted file mode 100644\n--- a/amw/xyz_weg.py\n+++ /dev/null\n"
                "@@ -1,3 +0,0 @@\n-class K:\n-    def __init__(self):\n-        self.entfernt_x = 1\n-def entfernt(): pass\n"
                "diff --git a/amw/xyz_alt.py b/amw/xyz_alt.py\n--- a/amw/xyz_alt.py\n+++ b/amw/xyz_alt.py\n"
                "@@ -20 +20 @@ def aus_dem_kopf(x):\n-    y = 1\n+    y = 2\n"
                "diff --git a/tests/test_q.py b/tests/test_q.py\n--- a/tests/test_q.py\n+++ b/tests/test_q.py\n"
                "@@ -1 +1 @@\n-def test_nicht_aus_amw(): pass\n+def test_nicht_aus_amw(): 1\n")
        self.assertEqual(testlauf.geaenderte_funktionen(diff, WURZEL), {"ganz_neu", "innen", "entfernt", "aus_dem_kopf"})

    def test_haeufige_namen_zaehlen_nur_mit_budget(self):
        sicher, haeufig = testlauf.funktion_tests({"_nummern_karte", "main"}, WURZEL)
        self.assertIn("test_nummern_ausgabe", sicher)
        self.assertGreater(len(haeufig), testlauf.FUNKTION_HOECHSTENS)          # „main“ steht in fast jedem Modul
        self.assertFalse(sicher & haeufig)

    def test_kurztest_rechnet_den_diff_und_waehlt_die_tests(self):
        aus = io.StringIO()
        echt, geschrieben, schreiben = testlauf.DAUER_DATEI, [], testlauf.dauern_schreiben
        vorher = _stand(echt)

        def spion(neu, datei=echt):
            """A3033: merkt das Ziel; in die echte Testdauer-Datei schreibt der Test nie (auch nicht, wenn der Schutz fehlt)."""
            geschrieben.append(datei)
            if os.path.normcase(os.path.abspath(datei)) != os.path.normcase(os.path.abspath(echt)):
                schreiben(neu, datei)
        ordner = tempfile.TemporaryDirectory()
        self.addCleanup(ordner.cleanup)
        with mock.patch.object(testlauf, "DAUER_DATEI", os.path.join(ordner.name, "testdauer.json")), \
                mock.patch.object(testlauf, "dauern_schreiben", spion), \
                mock.patch.object(testlauf, "geaendert_seit", return_value=["amw/workbench.py"]), \
                mock.patch.object(testlauf, "funktion_diff", return_value=diff_nummern_karte()) as fd, \
                mock.patch.object(testlauf, "dauern_lesen", return_value=KNAPP["dauern"]), \
                mock.patch.object(testlauf, "kurz_budget_s", return_value=1), \
                mock.patch.object(testlauf, "_Steuerung") as st, mock.patch.object(testlauf, "verteilen", return_value=[]) as v:
            st.return_value.laufend = False
            st.return_value.summe = {"failures": 0, "errors": 0, "unexpected_successes": 0, "ran": 0}
            st.return_value.rote = []
            try:
                testlauf.steuern(n=2, wurzel=WURZEL, aus=aus, kurz="main")
            except Exception:                                                  # noqa: BLE001 – nur die Auswahl zählt
                pass
        self.assertEqual(fd.call_args[0][:1], ("main",))
        gewaehlt = {n for n, _ in v.call_args[0][0]}
        self.assertIn("test_nummern_ausgabe", gewaehlt)
        self.assertIn("test_hilfesaetze_kurz", gewaehlt)
        self.assertIn("test_a2006_leitstand", gewaehlt)
        self.assertTrue(geschrieben)                                            # steuern schreibt die Dauern am Ende
        self.assertNotIn(echt, geschrieben)                                     # A3033: nie die echte Datei (KNAPP: 100 s je Modul)
        self.assertEqual(_stand(echt), vorher)


if __name__ == "__main__":
    unittest.main()
