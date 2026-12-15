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
import json
import os
import shlex
import tempfile
import time
import unittest
from contextlib import redirect_stdout
from unittest import mock

from amw import pruefung_c, testlauf, vorpruefung
from tests.test_a2459_testbestand import LANGSAM
from tests.test_pruefbitte_kurztest import Kurztest
from tests.test_testlauf import GRUEN, LaufGrund

WURZEL = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FUELLER = LANGSAM + "# " + "x" * 4000 + "\n"           # groß: geschätzt länger als das direkte Modul – ohne A3017 lief es zuerst


class Auswahl(unittest.TestCase):
    def test_direkt_ist_was_die_aenderung_waehlt_nicht_immer(self):
        """TL #50077 (C): direkt = übergreifende, geänderte/neue Testmodule, direkte Tests, Funktions-Treffer; IMMER ist Füller,
        läuft aber unabhängig vom Budget immer mit."""
        direkt, fueller, weg = testlauf.kurz_teile(["README.md"], WURZEL, dauern={}, budget_s=1, prozesse=1)
        self.assertIn("test_hilfesaetze_kurz", direkt)
        self.assertIn("test_sperrliste", direkt)                                         # Wächter und übergreifend: gewählt
        for n in ("test_platz", "test_ohne_fenster", "test_speicher_eigen", "test_claude_start"):   # nur IMMER, von README nicht gewählt
            self.assertIn(n, fueller)
            self.assertNotIn(n, direkt + weg)
        self.assertIn("test_platz", testlauf.kurz_teile(["tests/test_platz.py"], WURZEL, dauern={}, budget_s=1)[0])   # geändert: gewählt


class ZuLang(unittest.TestCase):
    """A3035 (15.12., P2186/L9843): ein direktes Modul, das allein länger braucht als KURZ_GRENZE_S × KURZ_ANTEIL, kann den Kurztest
    nie bestehen – es steht vorab unter „erst im Nachtlauf“ und zählt nicht als offenes direktes Modul; ohne Messwert bleibt es direkt."""

    def test_direktes_modul_mit_messwert_400_s_steht_unter_nachtlauf(self):
        direkt, fueller, weg = testlauf.kurz_teile(["README.md"], WURZEL, dauern={"test_hilfesaetze_kurz": 400.0}, budget_s=300,
                                                   prozesse=4)
        self.assertIn("test_hilfesaetze_kurz", weg)
        self.assertNotIn("test_hilfesaetze_kurz", direkt + fueller)
        self.assertIn("test_sperrliste", direkt)                                         # die übrigen direkten bleiben direkt
        self.assertEqual(testlauf.kurz_zu_lang(["test_hilfesaetze_kurz", "test_sperrliste"], {"test_hilfesaetze_kurz": 400.0}),
                         ["test_hilfesaetze_kurz"])

    def test_direktes_modul_ohne_messwert_bleibt_direkt(self):
        direkt, _, weg = testlauf.kurz_teile(["README.md"], WURZEL, dauern={}, budget_s=300, prozesse=4)
        self.assertIn("test_hilfesaetze_kurz", direkt)
        self.assertNotIn("test_hilfesaetze_kurz", weg)
        self.assertEqual(testlauf.kurz_zu_lang(["test_hilfesaetze_kurz"], {}), [])

    def test_grenze_ist_kurz_grenze_mal_anteil(self):
        g = testlauf.KURZ_GRENZE_S * testlauf.KURZ_ANTEIL
        self.assertEqual(testlauf.kurz_zu_lang(["test_a", "test_b"], {"test_a": g, "test_b": g - 1}), ["test_a"])


class DauerPlausibel(unittest.TestCase):
    """A3043 (15.12.): Zweige vor A3033 schrieben KNAPP = 10000 s je Modul in die Dauer-Datei – Werte ab DAUER_HOECHSTENS (1 h) sind
    unplausibel und werden weder gelesen noch (beim Zusammenführen oder neu) geschrieben."""

    def setUp(self):
        ordner = tempfile.TemporaryDirectory()
        self.addCleanup(ordner.cleanup)
        self.datei = os.path.join(ordner.name, "testdauer.json")
        with open(self.datei, "w", encoding="utf-8") as f:
            json.dump({"a": 10000, "b": 12}, f)

    def roh(self):
        with open(self.datei, encoding="utf-8") as f:
            return json.load(f)

    def test_grenze_ist_eine_stunde(self):
        self.assertEqual(testlauf.DAUER_HOECHSTENS, 3600)

    def test_lesen_verwirft_unplausible_werte(self):
        self.assertEqual(testlauf.dauern_lesen(self.datei), {"b": 12.0})

    def test_lesen_verwirft_genau_die_grenze(self):
        with open(self.datei, "w", encoding="utf-8") as f:
            json.dump({"a": testlauf.DAUER_HOECHSTENS, "b": testlauf.DAUER_HOECHSTENS - 1}, f)
        self.assertEqual(testlauf.dauern_lesen(self.datei), {"b": float(testlauf.DAUER_HOECHSTENS - 1)})

    def test_schreiben_laesst_gelesene_unplausible_werte_weg(self):
        testlauf.dauern_schreiben({"c": 5}, self.datei)
        self.assertEqual(self.roh(), {"b": 12.0, "c": 5})

    def test_schreiben_schreibt_neuen_unplausiblen_wert_nicht(self):
        testlauf.dauern_schreiben({"c": 10000, "d": 7.5}, self.datei)
        self.assertEqual(self.roh(), {"b": 12.0, "d": 7.5})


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

    def immer_und_uebergreifend(self, langsam):
        """Echte Auswahl (kurz_teile) für eine Änderung an README.md: test_platz (IMMER) und test_hilfesaetze_kurz (übergreifend)."""
        for name in ("test_platz", "test_hilfesaetze_kurz"):
            self.datei(f"{name}.py", LANGSAM if name == langsam else GRUEN)
        with mock.patch.object(testlauf, "kurz_budget_s", return_value=testlauf.KURZ_RESERVE_S + 6):
            return self.lauf(2, kurz_dateien=["README.md"])

    def test_immer_modul_offen_ist_gruen_mit_zeitgrenze_zeile(self):
        """TL #50077 (C, L9727): IMMER-Module laufen immer mit, offen zählen sie wie ein Füller."""
        rc, aus = self.immer_und_uebergreifend("test_platz")
        self.assertEqual(rc, 0, aus)
        self.assertRegex(aus, r"!! Zeitgrenze .* erreicht – 1 Module nicht gelaufen, erst im Nachtlauf: test_platz")
        self.assertNotIn(testlauf.ZEITGRENZE_DIREKT, aus)

    def test_uebergreifendes_modul_offen_ist_nicht_gruen(self):
        rc, aus = self.immer_und_uebergreifend("test_hilfesaetze_kurz")
        self.assertEqual(rc, testlauf.RC_OFFEN, aus)
        self.assertIn(f"!! {testlauf.ZEITGRENZE_DIREKT}: 1 – test_hilfesaetze_kurz", aus)

    def test_direktes_modul_zu_lang_fuer_den_kurztest_rechnet_der_nachtlauf(self):
        """A3035: gemessen 400 s – vorab unter „erst im Nachtlauf“ mit eigener Kopfzeile, kein rc 4."""
        with open(self.dauer, "w", encoding="utf-8") as f:
            json.dump({"test_hilfesaetze_kurz": 400.0}, f)
        rc, aus = self.immer_und_uebergreifend("test_hilfesaetze_kurz")
        self.assertNotEqual(rc, testlauf.RC_OFFEN, aus)
        self.assertEqual(rc, 0, aus)
        self.assertIn("\nzu lang für den Kurztest: test_hilfesaetze_kurz (gemessen 400 s) – rechnet der Nachtlauf\n", aus)
        self.assertNotIn(testlauf.ZEITGRENZE_DIREKT, aus)
        self.assertEqual(aus.splitlines()[-1], "OK")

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


def ausfuehren_als(rc, ganz, gesehen):
    """Ersatz für abnahme.ausfuehren: schreibt `ganz` in die Datei hinter --ausgabe (falls im Befehl) und gibt wie abnahme nur das
    Ende zurück – pruefung_c._laufen selbst läuft echt."""
    def ausfuehren(befehl, ordner, umgebung, frist=None, stdout_datei=None):
        teile = shlex.split(befehl, posix=False)
        gesehen["befehl"] = befehl
        if "--ausgabe" in teile:
            gesehen["datei"] = teile[teile.index("--ausgabe") + 1]
            with open(gesehen["datei"], "w", encoding="utf-8") as f:
                f.write(ganz)
        return {"rc": rc, "ausgabe": ganz[-4000:], "zeitlimit": False, "dauer_s": 1.0}
    return ausfuehren


OFFEN_ZEILE = f"!! {testlauf.ZEITGRENZE_DIREKT}: 1 – test_hilfesaetze_kurz"
OFFEN_AUSGABE = "Kurztest: …\n" + OFFEN_ZEILE + "\nRan 1476 tests in 299.860s\n\nFAILED (nicht gelaufen=1)\n"


class PruefungC(unittest.TestCase):
    """P2164: die Regressions-Kurzsuite der Prüfung C (pruefung_c.KURZTEST) läuft auch über _laufen – rc RC_OFFEN ist dort Technik,
    nicht ROT „Regressions-Kurzsuite rot“; ein anderer Befehl mit rc 4 bleibt rot."""

    def laufen(self, befehl, rc, ganz):
        with tempfile.TemporaryDirectory() as ordner, \
                mock.patch.object(pruefung_c.abnahme, "ausfuehren", ausfuehren_als(rc, ganz, {})), \
                mock.patch("amw.arbeiter.umgebung", return_value={}):
            os.makedirs(os.path.join(ordner, "stand"))
            return pruefung_c._laufen({"klon": os.path.join(ordner, "stand")}, befehl, 60)

    def test_kurzsuite_mit_offenem_direktem_modul_ist_technik(self):
        r = self.laufen(pruefung_c.KURZTEST.format(basis="main"), testlauf.RC_OFFEN, OFFEN_AUSGABE)
        self.assertEqual(r["befund"], "C/technik")
        self.assertEqual(r["grund"], OFFEN_ZEILE)

    def test_kurzsuite_rot_bleibt_rot(self):
        self.assertEqual(self.laufen(pruefung_c.KURZTEST.format(basis="main"), 1, "FAILED (failures=1)\n")["befund"], "C/rot")

    def test_anderer_befehl_mit_rc_4_bleibt_rot(self):
        self.assertEqual(self.laufen("godot --headless -s tests/kurz.gd", testlauf.RC_OFFEN, "4 Fehler\n")["befund"], "C/rot")


class Vorpruefung(Kurztest):
    def rechnen(self, rc, ganz):
        fix, prid = self.gestellt()
        basis = vorpruefung._kurz_angestossen(self.con, self.a, prid)[1]["basis"]
        gesehen = {}
        with tempfile.TemporaryDirectory() as arbeit, \
                mock.patch.object(pruefung_c.abnahme, "ausfuehren", ausfuehren_als(rc, ganz, gesehen)), \
                mock.patch("amw.arbeiter.umgebung", return_value={}):
            r = vorpruefung.kurztest_rechnen(self.con, self.a, fix, basis, arbeit, 5)
            self.assertEqual(os.path.dirname(gesehen["datei"]), arbeit)                  # im Arbeitsordner des Laufs
        return r

    def test_ausgabe_ungekuerzt(self):
        ganz = "!! Zeitgrenze 5 min erreicht – 2 Module nicht gelaufen, erst im Nachtlauf: test_a, test_b\n" + "x" * 9000 + "\nOK\n"
        r = self.rechnen(0, ganz)
        self.assertEqual(r["ausgabe"], ganz)
        self.assertIsNone(r["befund"])

    def test_offenes_direktes_modul_ist_technik(self):
        r = self.rechnen(testlauf.RC_OFFEN, OFFEN_AUSGABE)
        self.assertEqual(r["befund"], "C/technik")
        self.assertEqual(r["grund"], OFFEN_ZEILE)


if __name__ == "__main__":
    unittest.main()
