"""A3019 (Marcel 15.12., W2720/B3091 Teil 1): AMW gleich für alle Projekte – Belege, automatischer Kurztest und Rückschritt-Test der
Prüfung C gelten nicht mehr nur im Projekt, das die AMW selbst ist (ist_amw).

- Prüfbitte in einem Projekt ≠ AMW: rot/grün-Belege verlangt (betrieb.laeufe_fehlen) und der Kurztest-Lauf angestoßen (A3011).
- Kurztest-Befehl für jedes Projekt in derselben Reihenfolge: Einstellung kurztest_befehl, sonst gesamtlauf_befehl
  (cli._kurz_vorgabe, cli._kurztest_befehl).
- Prüfung C eines p-Pakets in einem Projekt ≠ AMW hat einen Rückschritt-Befehl (regression_befehl, sonst dieselbe Regel) –
  „ohne Rückschritt-Tests“ nur, wenn das Projekt gar keinen Befehl hat."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import json
import os
from unittest import mock

from amw import buendel, cli, db, einrichtung, pruefung_c, vorpruefung
from tests.test_pruefbitte_kurztest import Kurztest
from tests.test_pruefbitte_laeufe import Grund

KURZ = "godot --headless -s tests/kurz.gd"
GESAMT = "godot --headless -s tests/alle.gd"


class Fremd(Grund):
    """Projektordner ist nicht der AMW-Ordner: ein Projekt wie jedes andere."""
    def setUp(self):
        super().setUp()
        p = mock.patch.object(einrichtung, "WURZEL", os.path.join(self.ordner.name, "amw-selbst"))
        p.start()
        self.addCleanup(p.stop)
        self.assertFalse(buendel.ist_amw(self.con, self.a))

    def einstellen(self, **werte):
        e = json.loads(self.con.execute("SELECT einstellungen FROM projekt WHERE id = ?", (self.a,)).fetchone()[0] or "{}")
        with db.schreiben(self.con):
            self.con.execute("UPDATE projekt SET einstellungen = ? WHERE id = ?", (json.dumps({**e, **werte}), self.a))


class Belege(Fremd):
    def test_ohne_belege_abgewiesen(self):
        test, fix = self.code_paket()
        text = self.abgewiesen(fix)
        self.assertIn("--gruen", text)
        self.assertIn("--rot", text)

    def test_mit_belegen_angenommen(self):
        test, fix = self.code_paket()
        self.angenommen(fix, rot=f"L{self.lauf(test, rc=1)}", gruen=f"L{self.lauf(fix)}")


class KurztestLauf(Kurztest, Fremd):
    def test_pruefbitte_meldet_kurztest_an_pruefer_still(self):
        self.einstellen(gesamtlauf_befehl=GESAMT)
        fix, prid = self.gestellt()
        self.assertEqual(self.gestartet, [(self.a, prid)])
        self.assertTrue(vorpruefung.kurztest_offen(self.con, self.a, prid))
        self.assertEqual(self.an("TL", "pruefbitte"), [])


class Befehl(Fremd):
    def test_reihenfolge_kurztest_dann_gesamtlauf(self):
        self.einstellen(gesamtlauf_befehl=GESAMT)
        self.assertEqual(cli._kurz_vorgabe(self.con, self.a), GESAMT)
        self.einstellen(kurztest_befehl=KURZ)
        self.assertEqual(cli._kurz_vorgabe(self.con, self.a), KURZ)
        self.assertEqual(cli._kurztest_befehl(self.con, self.a), KURZ)


class Rueckschritt(Fremd):
    def test_ohne_regression_befehl_gilt_die_regel(self):
        self.einstellen(gesamtlauf_befehl=GESAMT)
        a = pruefung_c.projekt_abnahme(self.con, self.a)
        self.assertEqual((a["regression"], a["hinweis"]), (GESAMT, None))
        self.einstellen(kurztest_befehl=KURZ)
        self.assertEqual(pruefung_c.projekt_abnahme(self.con, self.a)["regression"], KURZ)

    def test_eigener_befehl_und_aus_bleiben(self):
        self.einstellen(kurztest_befehl=KURZ, regression_befehl="godot -s tests/rueck.gd")
        self.assertEqual(pruefung_c.projekt_abnahme(self.con, self.a)["regression"], "godot -s tests/rueck.gd")
        self.einstellen(regression_befehl="aus")
        self.assertEqual(pruefung_c.projekt_abnahme(self.con, self.a)["hinweis"], pruefung_c.AUS_REGRESSION)


if __name__ == "__main__":
    import unittest
    unittest.main()
