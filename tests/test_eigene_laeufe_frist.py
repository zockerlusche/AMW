"""A2531 (Kern von A2521, TL #41455, Marcel 12:42): eigene schwere Läufe der Agenten waren unbegrenzt (L5946: 38 min). Jetzt bekommt ein
schwerer Lauf eines Agenten tagsüber die harte Frist kurztest_min (Vorgabe 5 min) – nicht der Kurztest, nicht die AMW selbst, nicht vom
Menschen vorgezogen, nicht nachts (KI-Fenster, sonst 22–06). Länger nur mit --nacht: der Lauf wartet dann bis zur Nacht.
A3011 (Marcel 15.12., Lead #49838): auch die ganze Suite eines Agenten – die Ausnahme „Gesamtlauf“ gilt nur noch für die AMW selbst
(Bündel-Gesamtlauf, Nachtlauf)."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import datetime
import os
import tempfile
import unittest
from typing import Any
from unittest import mock

from amw import betrieb, db, kern

TAG = datetime.datetime(2026, 12, 6, 14, 0).astimezone()
NACHT = datetime.datetime(2026, 12, 6, 23, 30).astimezone()
TEST = ["python", "-m", "unittest", "tests.test_x"]


class Grund(unittest.TestCase):
    def setUp(self):
        self.ordner = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.ordner.cleanup)
        u = mock.patch.dict(os.environ, {"AMW_DB": os.path.join(self.ordner.name, "amw.db"), "LOCALAPPDATA": os.path.join(self.ordner.name, "lad")})
        u.start()
        self.addCleanup(u.stop)
        self.con = db.anlegen(os.environ["AMW_DB"])
        self.addCleanup(self.con.close)
        with db.schreiben(self.con):
            self.pid = db.einfuegen(self.con, "projekt", name="P", angelegt_utc=db.jetzt())
        kern.agent_neu(self.con, self.pid, "CC1")

    def frist(self, befehl=TEST, jetzt=TAG, **k):
        werte = {"schwer": True, "nacht": False, "rang": 0, "von": "CC1"} | k
        return betrieb.eigene_frist(self.con, self.pid, befehl, jetzt=jetzt, **werte)


class Regel(Grund):
    def test_tagsueber_schwer_fuenf_minuten(self):
        self.assertEqual(self.frist(), 5)

    def test_projekt_einstellung_kurztest_min(self):
        kern.projekt_einstellen(self.con, self.pid, "Entwickler", kurztest_min=8)
        self.assertEqual(self.frist(), 8)

    def test_ausnahmen(self):
        self.assertIsNone(self.frist(schwer=False))
        self.assertIsNone(self.frist(["python", "-X", "utf8", "-m", "amw.testlauf", "--kurz", "--basis", "main"]))
        self.assertIsNone(self.frist(von="AMW"))
        self.assertIsNone(self.frist(nacht=True))
        self.assertIsNone(self.frist(rang=betrieb.MENSCH_RANG))                     # vom Menschen vorgezogen
        self.assertIsNone(self.frist(jetzt=NACHT))

    def test_nacht_ohne_ki_fenster_22_bis_6(self):
        with mock.patch("amw.ki.fenster", return_value=None):
            self.assertFalse(betrieb.ist_nacht(TAG))
            self.assertTrue(betrieb.ist_nacht(NACHT))


SUITE = ["python", "-X", "utf8", "-m", "amw.testlauf"]


class GanzeSuite(Grund):
    """A3011: die ganze Suite eines Agenten fällt tagsüber unter kurztest_min; die AMW selbst, nachts und --nacht nicht."""
    def test_agenten_suite_tagsueber_frist(self):
        self.assertTrue(betrieb.ist_gesamt(SUITE))
        self.assertEqual(self.frist(SUITE), 5)
        self.assertEqual(self.frist(SUITE, von="TL"), 5)                                    # auch der Lead ist ein Agent

    def test_gesamtlauf_der_amw_keine(self):
        self.assertIsNone(self.frist(SUITE, von="AMW"))

    def test_nachts_keine(self):
        self.assertIsNone(self.frist(SUITE, jetzt=NACHT))
        self.assertIsNone(self.frist(SUITE, nacht=True))
        self.assertIsNone(self.frist(SUITE, rang=betrieb.MENSCH_RANG))


class NachtLauf(Grund):
    def test_mit_nacht_wartet_er_tagsueber(self):
        lid = betrieb.lauf_start(self.con, self.pid, "CC1", "lange Suite", None, True, False, None, warten=True, befehl=TEST, ordner=".")
        betrieb.nacht_merken(self.con, self.pid, lid)
        self.assertTrue(betrieb.nacht_lauf(self.con, lid))
        with mock.patch.object(betrieb, "ist_nacht", return_value=False):
            self.assertIn("Nacht", betrieb.nacht_sperre_lauf(self.con, lid) or "")
        with mock.patch.object(betrieb, "ist_nacht", return_value=True):
            self.assertIsNone(betrieb.nacht_sperre_lauf(self.con, lid))


from tests import test_a2051_gesamtlauf_frist as _g  # noqa: E402 – Aufbau mit echtem Skript (Klasse nicht übernehmen: sonst liefen ihre Tests)


class Ausfuehren(unittest.TestCase):
    """Der echte Weg: amw lauf ausfuehren --schwer eines Agenten tagsüber – Hinweis beim Anmelden, Frist gespeichert, AMW_LAUF_ENDE gesetzt;
    mit --nacht tagsüber nie gestartet (wartet)."""
    setUp, rc, ende = _g.Grund.setUp, _g.Grund.rc, _g.Grund.ende
    con: Any
    pid: int
    ordner: Any
    befehl: str

    def ausfuehren(self, *mehr):
        import contextlib
        import io
        from amw import cli
        self.rc(0)
        aus = io.StringIO()
        alt = os.getcwd()
        os.chdir(self.ordner.name)
        self.addCleanup(os.chdir, alt)
        with mock.patch.dict(os.environ, {"AMW_AGENT": "", "AMW_PROJEKT": ""}), contextlib.redirect_stdout(aus),                 mock.patch.object(betrieb, "ist_nacht", return_value=False):
            rc = cli.main(["lauf", "ausfuehren", "--schwer", *mehr, "--hoechstens", "0.05", "--beschreibung", "Teil-Suite", "--projekt", "P",
                           "--von", "CC1", "--", self.befehl + " -k teil"])
        return rc, aus.getvalue()

    def test_tagsueber_frist_und_hinweis(self):
        rc, aus = self.ausfuehren()
        self.assertEqual(rc, 0, aus)
        self.assertIn("Frist 5 min", aus)
        self.assertIn("--nacht", aus)
        l = self.con.execute("SELECT * FROM lauf ORDER BY id DESC LIMIT 1").fetchone()
        self.assertEqual(l["frist_min"], 5)
        self.assertGreater(float(self.ende()), 0)                                            # AMW_LAUF_ENDE gesetzt

    def test_ganze_suite_tagsueber_frist_statt_gesamtlauf_frist(self):
        """A3011: die Vorgabe-Frist des Gesamtlaufs (gesamtlauf_frist_min) hebt die Grenze eines Agenten tagsüber nicht auf."""
        kern.projekt_einstellen(self.con, self.pid, "Entwickler", gesamtlauf_frist_min=60)
        import contextlib
        import io
        from amw import cli
        self.rc(0)
        aus = io.StringIO()
        alt = os.getcwd()
        os.chdir(self.ordner.name)
        self.addCleanup(os.chdir, alt)
        with mock.patch.dict(os.environ, {"AMW_AGENT": "", "AMW_PROJEKT": ""}), contextlib.redirect_stdout(aus),                 mock.patch.object(betrieb, "ist_nacht", return_value=False):
            rc = cli.main(["lauf", "ausfuehren", "--schwer", "--hoechstens", "0.05", "--beschreibung", "Ganze Suite", "--projekt", "P",
                           "--von", "CC1", "--", self.befehl])
        self.assertEqual(rc, 0, aus.getvalue())
        self.assertIn("Frist 5 min", aus.getvalue())
        self.assertEqual(self.con.execute("SELECT frist_min FROM lauf ORDER BY id DESC LIMIT 1").fetchone()[0], 5)

    def test_nacht_wartet_tagsueber(self):
        rc, aus = self.ausfuehren("--nacht")
        self.assertNotIn("Frist 5 min", aus)
        self.assertIn("wartet auf die Nacht", aus)
        self.assertNotEqual(rc, 0)                                                           # nie gestartet (--hoechstens)


if __name__ == "__main__":
    unittest.main()
