"""A2324 (Gesamtlauf entstauen, ersetzt A2100): neben einem Gesamtlauf rechnen leichte Läufe immer und schwere, wenn sie kurz sind
(--dauer bis NEBEN_MIN – Bilder eines Pakets, Einzeltests mit Browser). Nur Gesamtläufe untereinander bleiben exklusiv (A1979),
längere schwere Läufe warten weiter (A2151). P1042: kurz zählt nur mit Frist bis NEBEN_FRIST_MIN – lauf ausfuehren setzt sie. Speicher- und Plattengrenzen gelten unverändert."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import contextlib
import io
import os
import sys
import unittest
from unittest import mock

from amw import betrieb, cli
from tests import test_rechner_schlange

GESAMT = ["cd x && python -X utf8 -m amw.testlauf"]
TESTS = ["python -X utf8 -m unittest tests.test_kern"]
BILDER = ["python -X utf8 bilder.py --headless"]                 # Browser im Befehl: die AMW trägt ihn schwer ein (A2151)


class Grund(test_rechner_schlange.Grund):
    def setUp(self):
        super().setUp()
        for name, wert in (("leichte_laeufe", 6), ("cpu_laeufe", 4)):
            p = mock.patch.object(betrieb, name, return_value=wert)
            p.start()
            self.addCleanup(p.stop)

    def gesamt(self, projekt="Eins", agent="A", **k):
        return self.start(projekt, agent, "Gesamtlauf", schwer=False, befehl=GESAMT, **k)

    def leicht(self, agent="B", projekt="Eins", **k):
        return self.start(projekt, agent, "Teil", **{"schwer": False, "befehl": TESTS, **k})

    def schwer(self, agent="B", dauer=None, befehl=None, frist: "int | None" = getattr(betrieb, "NEBEN_FRIST_MIN", 20), **k):
        return self.start("Eins", agent, "Bilder", schwer=True, befehl=befehl or TESTS, erwartet_min=dauer, frist_min=frist, **k)

    def grund(self, lid):
        return betrieb.wartegrund(self.con, self.p["Eins"], self.con.execute(
            "SELECT l.*, r.braucht_speicher_gb FROM lauf l LEFT JOIN rezept r ON r.id = l.rezept_id WHERE l.id = ?", (lid,)).fetchone(), 32.0)

    def ende(self, lid, agent="A", rc=0):
        return betrieb.lauf_ende(self.con, self.p["Eins"], agent, lid, rc, speicher_frei=32.0)


class Leicht(Grund):
    def test_rechnet_neben_dem_laufenden_gesamtlauf(self):
        g = self.gesamt()
        lid = self.leicht()
        self.assertEqual((self.status(g), self.status(lid)), ("laeuft", "laeuft"))

    def test_rechnet_neben_dem_wartenden_gesamtlauf(self):
        g1, g2 = self.gesamt(), self.gesamt(agent="C")
        lid = self.leicht()
        self.assertEqual((self.status(g1), self.status(g2), self.status(lid)), ("laeuft", "angemeldet", "laeuft"))
        self.assertNotIn("Gesamtlauf", self.grund(lid) or "")

    def test_leichte_halten_den_gesamtlauf_nicht_auf(self):
        a, b = self.leicht("B"), self.leicht("C")
        g = self.gesamt()
        self.assertEqual([self.status(x) for x in (a, b, g)], ["laeuft"] * 3)

    def test_kein_vortritt_mehr_ohne_befehl(self):
        self.start("Eins", "A", "Gesamtlauf 1.2.3", schwer=False)                       # von Hand angemeldet
        self.assertEqual(self.status(self.leicht()), "laeuft")


class Schwer(Grund):
    def test_kurz_rechnet_daneben(self):
        g = self.gesamt()
        lid = self.schwer(dauer=betrieb.NEBEN_MIN)
        self.assertEqual((self.status(g), self.status(lid)), ("laeuft", "laeuft"))

    def test_lang_oder_ohne_dauer_wartet(self):
        g = self.gesamt()
        for agent, dauer in (("B", betrieb.NEBEN_MIN + 1), ("C", None)):
            lid = self.schwer(agent, dauer)
            self.assertEqual(self.status(lid), "angemeldet", dauer)
            self.assertIn("ein schwerer Lauf wartet", self.grund(lid))
        self.ende(g)
        self.assertEqual(self.status(lid), "laeuft")

    def test_kurz_nur_mit_begrenzter_frist(self):
        """P1042: --dauer ist eine Selbstangabe – kurz zählt nur, wenn die AMW den Lauf spätestens nach NEBEN_FRIST_MIN beendet."""
        self.gesamt()
        for agent, frist in (("B", None), ("C", betrieb.NEBEN_FRIST_MIN + 1)):
            lid = self.schwer(agent, 5, frist=frist)
            self.assertEqual(self.status(lid), "angemeldet", frist)
            self.assertIn("ein schwerer Lauf wartet", self.grund(lid))

    def test_wartender_kurzer_rechnet_nach_dem_wechsel(self):
        """Der eingereihte kurze Lauf wird über die Zeile der Schlange (frist_min aus der Datenbank) neu bewertet."""
        with mock.patch.object(betrieb, "cpu_laeufe", return_value=1):
            g = self.gesamt()
            lid = self.schwer(dauer=5)
            self.assertEqual(self.status(lid), "angemeldet")
            self.assertNotIn("ein schwerer Lauf wartet", self.grund(lid))
        self.ende(g)
        self.assertEqual(self.status(lid), "laeuft")

    def test_bilder_mit_browser_kurz_daneben(self):
        g = self.gesamt()
        lid = self.start("Eins", "B", "Bilder A1", schwer=False, befehl=BILDER, erwartet_min=5,
                         frist_min=betrieb.NEBEN_FRIST_MIN)                                    # als leicht angemeldet
        self.assertEqual(self.con.execute("SELECT schwer FROM lauf WHERE id = ?", (lid,)).fetchone()[0], 1)    # A2151 bleibt
        self.assertEqual((self.status(g), self.status(lid)), ("laeuft", "laeuft"))

    def test_speicher_gilt_weiter(self):
        self.gesamt()
        lid = self.schwer(dauer=5, braucht_gb=64)
        self.assertEqual(self.status(lid), "angemeldet")
        self.assertIn("GB", self.grund(lid))

    def test_cpu_spur_gilt_weiter(self):
        with mock.patch.object(betrieb, "cpu_laeufe", return_value=1):
            self.gesamt()
            lid = self.schwer(dauer=5)
            self.assertEqual(self.status(lid), "angemeldet")
            self.assertIn("CPU-Spur voll", self.grund(lid))


class Gesamt(Grund):
    def test_zwei_gesamtlaeufe_bleiben_exklusiv(self):
        g1 = self.gesamt()
        g2 = self.gesamt("Zwei", "C")
        self.assertEqual(self.status(g2), "angemeldet")
        self.assertIn("höchstens einer zur Zeit", betrieb.wartegrund(self.con, self.p["Zwei"], self.con.execute(
            "SELECT l.*, r.braucht_speicher_gb FROM lauf l LEFT JOIN rezept r ON r.id = l.rezept_id WHERE l.id = ?", (g2,)).fetchone(), 32.0))
        self.ende(g1)
        self.assertEqual(self.status(g2), "laeuft")

    def test_kurzer_gesamtlauf_bleibt_exklusiv(self):
        self.gesamt(erwartet_min=5)
        self.assertEqual(self.status(self.gesamt(agent="C", erwartet_min=5)), "angemeldet")


class UeberDieBefehlszeile(Grund):
    """Der echte Weg: amw lauf start|ausfuehren mit dem Parser, AMW_DB auf die Testdatenbank."""
    def cli(self, *a):
        u = mock.patch.dict(os.environ, {"AMW_DB": os.path.join(self.ordner.name, "t.db")})
        u.start()
        self.addCleanup(u.stop)
        with contextlib.redirect_stdout(io.StringIO()) as o, contextlib.redirect_stderr(io.StringIO()) as f:
            try:
                rc = cli.main(["--projekt", "Eins", "--von", "B", *a])
            except SystemExit as e:                                                     # argparse: unbekannte Option
                rc = e.code
        return rc, o.getvalue() + f.getvalue()

    def test_start_laeuft_gleich(self):
        self.gesamt()
        rc, aus = self.cli("lauf", "start", "--leicht", "--beschreibung", "Teil")
        self.assertFalse(rc, aus)
        self.assertIn("läuft", aus)

    def test_ausfuehren_rechnet_neben_dem_gesamtlauf(self):
        g = self.gesamt()
        rc, aus = self.cli("lauf", "ausfuehren", "--leicht", "--hoechstens", "0.05", "--beschreibung", "Teil",   # wartet er: rc 200 statt hängen
                           "--", sys.executable, "-c", "print('gerechnet')")
        self.assertEqual(rc, 0, aus)
        self.assertIn("gerechnet", aus)
        self.assertEqual(self.status(g), "laeuft")

    def test_ausfuehren_setzt_die_frist_fuer_kurze_schwere(self):
        """P1042: lauf ausfuehren --schwer --dauer bis NEBEN_MIN ohne --frist bekommt NEBEN_FRIST_MIN – und rechnet daneben."""
        g = self.gesamt()
        rc, aus = self.cli("lauf", "ausfuehren", "--schwer", "--dauer", "5", "--hoechstens", "0.05", "--beschreibung", "Bilder",
                           "--", sys.executable, "-c", "print('gerechnet')")
        self.assertEqual(rc, 0, aus)
        self.assertIn("gerechnet", aus)
        self.assertEqual(self.status(g), "laeuft")
        self.assertEqual(self.con.execute("SELECT frist_min FROM lauf WHERE beschreibung = 'Bilder'").fetchone()[0],
                         betrieb.NEBEN_FRIST_MIN)

    def test_ausfuehren_laengere_frist_wartet(self):
        self.gesamt()
        rc, aus = self.cli("lauf", "ausfuehren", "--schwer", "--dauer", "5", "--frist", "60", "--hoechstens", "0.05",
                           "--beschreibung", "Bilder", "--", sys.executable, "-c", "print('gerechnet')")
        self.assertNotEqual(rc, 0, aus)
        self.assertNotIn("gerechnet", aus)

    def test_neben_gibt_es_nicht_mehr(self):
        rc, aus = self.cli("lauf", "start", "--leicht", "--neben", "Ausfall", "--beschreibung", "Teil")
        self.assertTrue(rc)
        self.assertIn("--neben", aus)


if __name__ == "__main__":
    unittest.main()
