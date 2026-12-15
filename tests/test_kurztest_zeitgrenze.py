"""A3017 (L9692, TL #50062/#50069): der automatische Kurztest von P2159 war grün, obwohl test_hilfesaetze_kurz auf dem Stand rot war –
das Modul lief gar nicht: die harte Zeitgrenze (kurztest_min) traf es, und was an ihr offen ist, galt als kein Fehler. Die Liste in
L9692.txt war die der nicht gelaufenen Module; ihre Kopfzeile fehlte, weil die Ausgabe vorn abgeschnitten war.

1. Die direkten Module (Wächter/Immer, übergreifende, geänderte Testmodule, direkte Tests, Funktions-Treffer) laufen je Prozess vor
   den Füllern – die Zeitgrenze trifft nur Füller (offen, kein Fehler, Nachtlauf).
2. Bleibt ein direktes Modul an der Grenze offen: nicht grün (rc RC_OFFEN, „FAILED (nicht gelaufen=…)“); die Vorprüfung macht daraus
   den Befund Technik mit der Zeile als Grund.
3. Die Ausgabe des automatischen Kurztests steht ungekürzt in L<nr>.txt (testlauf --ausgabe, die Vorprüfung liest die Datei)."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import io
import os
import shlex
import tempfile
import time
from contextlib import redirect_stdout
from unittest import mock

from amw import pruefung_c, testlauf, vorpruefung
from tests.test_a2459_testbestand import LANGSAM
from tests.test_pruefbitte_kurztest import Kurztest
from tests.test_testlauf import GRUEN, LaufGrund

FUELLER = LANGSAM + "# " + "x" * 4000 + "\n"           # groß: geschätzt länger als das direkte Modul – ohne A3017 lief es zuerst


class Zeitgrenze(LaufGrund):
    def kurz(self, direkt, fueller, n=1):
        with mock.patch.object(testlauf, "kurz_budget_s", return_value=testlauf.KURZ_RESERVE_S + 6), \
                mock.patch.object(testlauf, "kurz_teile", return_value=(direkt, fueller, [])):
            return self.lauf(n, kurz_dateien=["amw/workbench/texte/de.json"])

    def test_direkte_module_laufen_vor_den_fuellern(self):
        self.datei("test_direkt.py", GRUEN)
        self.datei("test_fueller.py", FUELLER)
        t0 = time.monotonic()
        rc, aus = self.kurz(["test_direkt"], ["test_fueller"])
        self.assertLess(time.monotonic() - t0, 60, aus)
        self.assertEqual(rc, 0, aus)                                                     # nur ein Füller offen: kein Fehler
        self.assertIn("Ran 3 tests", aus)                                                # das direkte Modul lief ganz
        self.assertRegex(aus, r"!! Zeitgrenze .* erreicht – 1 Module nicht gelaufen, erst im Nachtlauf: test_fueller")
        self.assertNotIn(testlauf.ZEITGRENZE_DIREKT, aus)
        self.assertEqual(aus.splitlines()[-1], "OK")

    def test_offenes_direktes_modul_ist_nicht_gruen(self):
        self.datei("test_schnell.py", GRUEN)
        self.datei("test_direkt_lang.py", LANGSAM)
        rc, aus = self.kurz(["test_direkt_lang", "test_schnell"], [], n=2)
        self.assertEqual(rc, testlauf.RC_OFFEN, aus)
        self.assertIn(f"!! {testlauf.ZEITGRENZE_DIREKT}: 1 – test_direkt_lang", aus)
        self.assertEqual(aus.splitlines()[-1], "FAILED (nicht gelaufen=1)")
        self.assertIn("Ran 3 tests", aus)

    def test_ausgabe_ganz_auch_in_der_datei(self):
        self.datei("test_direkt.py", GRUEN)
        datei = os.path.join(self.ordner.name, "ausgabe.txt")
        vorher = os.getcwd()
        os.chdir(self.ordner.name)
        self.addCleanup(os.chdir, vorher)
        out = io.StringIO()
        with mock.patch.object(testlauf, "kurz_teile", return_value=(["test_direkt"], [], [])), \
                mock.patch.object(testlauf, "DAUER_DATEI", os.path.join(self.ordner.name, "dauer.json")), \
                mock.patch.dict(os.environ), redirect_stdout(out):                    # main setzt Umgebung für seine Kindprozesse
            rc = testlauf.main(["--kurz", "--dateien", "amw/x.py", "--ausgabe", datei])
        self.assertEqual(rc, 0, out.getvalue())
        with open(datei, encoding="utf-8") as f:
            text = f.read()
        self.assertEqual(text, out.getvalue())
        self.assertTrue(text.startswith("Kurztest: 1 von 1 Modulen"), text[:200])
        self.assertIn("Ran 3 tests", text)


class Vorpruefung(Kurztest):
    def rechnen(self, rc, ganz):
        fix, prid = self.gestellt()
        basis = vorpruefung._kurz_angestossen(self.con, self.a, prid)[1]["basis"]
        gesehen = {}

        def laufen(q, befehl, frist, werkzeuge=None, extra=None):
            teile = shlex.split(befehl, posix=False)
            gesehen["datei"] = teile[teile.index("--ausgabe") + 1]
            with open(gesehen["datei"], "w", encoding="utf-8") as f:
                f.write(ganz)
            return {"rc": rc, "ausgabe": ganz[-100:], "befund": "C/rot" if rc else None}
        with tempfile.TemporaryDirectory() as arbeit, mock.patch.object(pruefung_c, "_laufen", laufen):
            r = vorpruefung.kurztest_rechnen(self.con, self.a, fix, basis, arbeit, 5)
            self.assertEqual(os.path.dirname(gesehen["datei"]), arbeit)                  # im Arbeitsordner des Laufs
        return r

    def test_ausgabe_ungekuerzt(self):
        ganz = "!! Zeitgrenze 5 min erreicht – 2 Module nicht gelaufen, erst im Nachtlauf: test_a, test_b\n" + "x" * 9000 + "\nOK\n"
        r = self.rechnen(0, ganz)
        self.assertEqual(r["ausgabe"], ganz)
        self.assertIsNone(r["befund"])

    def test_offenes_direktes_modul_ist_technik(self):
        zeile = f"!! {testlauf.ZEITGRENZE_DIREKT}: 1 – test_hilfesaetze_kurz"
        r = self.rechnen(testlauf.RC_OFFEN, "Kurztest: …\n" + zeile + "\nRan 1476 tests in 299.860s\n\nFAILED (nicht gelaufen=1)\n")
        self.assertEqual(r["befund"], "C/technik")
        self.assertEqual(r["grund"], zeile)


if __name__ == "__main__":
    import unittest
    unittest.main()
