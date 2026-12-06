"""A2458 (Nachtrag A2454, Befund 06.12. #40900/#40906): ein Kurztest buchte alle 16 physischen Kerne („22 von 16“), liefen trotzdem drei
schwere Läufe zugleich, brauchte ein Modul 62–133 s statt 6 s. Jetzt: die Zulassung BUCHT die Kerne eines Testlaufs – höchstens die
Hälfte der physischen Kerne, mindestens 2, ein Gesamtlauf alle freien –, der nächste Lauf sieht die Buchung schon, bevor die Prozesse
des ersten stehen; der Testlauf richtet seine Arbeiter (Prozesse + Browser-Spuren) nach genau dieser Buchung. Summe ≤ Kerne."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import contextlib
import io
import json
import os
from unittest import mock

from amw import belegung, betrieb, cli, kern, testlauf
from tests.test_betrieb_wissen import Grund

KURZ = ["python", "-X", "utf8", "-m", "amw.testlauf", "--kurz", "--basis", "main"]
GESAMT = ["python", "-X", "utf8", "-m", "amw.testlauf"]


class Buchung(Grund):
    def setUp(self):
        super().setUp()
        self.liste = []                                                    # noch kein Prozess eines Laufs zu sehen
        for ziel, name, wert in ((betrieb, "cpu_laeufe", lambda: 0), (testlauf, "messen", lambda: (16, 64.0, 50.0, 0.0)),
                                 (belegung, "prozesse", lambda: self.liste)):
            p = mock.patch.object(ziel, name, wert)
            p.start()
            self.addCleanup(p.stop)

    def start(self, agent, befehl=KURZ, warten=False):
        return betrieb.lauf_start(self.con, self.pid, agent, "Kurztest " + agent, speicher_frei=40, befehl=befehl, warten=warten)

    def status(self, lid):
        return self.con.execute("SELECT status FROM lauf WHERE id = ?", (lid,)).fetchone()[0]

    def test_zwei_kurztests_auf_16_kernen_zusammen_hoechstens_16(self):
        a, b = self.start("CC1"), self.start("CC2")
        self.assertEqual((self.status(a), self.status(b)), ("laeuft", "laeuft"))       # beide laufen
        self.assertEqual((belegung.kerne_gebucht(a), belegung.kerne_gebucht(b)), (8, 8))
        with self.assertRaises(kern.AmwFehler) as e:                                    # ein dritter: keine 2 Kerne frei
            self.start("TL")
        self.assertIn("16 von 16", str(e.exception))

    def test_in_der_schlange_bucht_jeder_beim_einlass(self):
        """Eine Runde der Warteschlange lässt zwei zu – der zweite sieht die Buchung des ersten, nicht dessen (noch fehlende) Prozesse."""
        with mock.patch.object(betrieb, "_besetzt", lambda *a, **k: ("blockiert", "cpu")):
            l = [self.start(k, warten=True) for k in ("CC1", "CC2", "TL")]
        betrieb.warteschlange(self.con, speicher_frei=40)
        self.assertEqual([self.status(x) for x in l], ["laeuft", "laeuft", "angemeldet"])
        self.assertEqual(sum(belegung.kerne_gebucht(x) or 0 for x in l), 16)

    def test_gesamtlauf_bucht_alle_freien(self):
        g = self.start("TL", GESAMT)
        self.assertEqual(belegung.kerne_gebucht(g), 16)

    def test_anderer_schwerer_lauf_bucht_nicht(self):
        x = self.start("CC1", ["godot", "--headless", "--export"])
        self.assertIsNone(belegung.kerne_gebucht(x))

    def test_laufende_prozesse_ueber_der_buchung_zaehlen(self):
        a = self.start("CC1")
        self.liste = [{"pid": 100, "eltern": 1, "name": "python", "gb": 0.2, "seit": None}] + [
            {"pid": 101 + i, "eltern": 100, "name": "python", "gb": 0.5, "seit": None} for i in range(15)]   # 15 statt 8
        with mock.patch.object(belegung, "lauf_pid", lambda lid: 100 if lid == a else None):
            with self.assertRaises(kern.AmwFehler):
                self.start("CC2")

    def test_ende_gibt_frei(self):
        a = self.start("CC1")
        betrieb.lauf_ende(self.con, self.pid, "CC1", a, 0, "fertig")
        self.assertIsNone(belegung.kerne_gebucht(a))

    def test_lauf_zeige_nennt_die_kerne(self):
        a = self.start("CC1")
        aus, fehler = io.StringIO(), io.StringIO()
        pfad = self.con.execute("PRAGMA database_list").fetchone()[2]
        with contextlib.redirect_stdout(aus), contextlib.redirect_stderr(fehler), mock.patch.dict(os.environ, {"AMW_DB": pfad}):
            rc = cli.main(["--projekt", self.con.execute("SELECT name FROM projekt WHERE id = ?", (self.pid,)).fetchone()[0],
                      "--von", "CC1", "lauf", "zeige", str(a)])
        self.assertEqual(rc, 0, fehler.getvalue())
        self.assertIn("8 von 16 Kernen", aus.getvalue())


class Testlauf(Grund):
    """Der Testlauf findet seinen Lauf (eigener Prozess oder ein Vorfahr ist gemerkt) und teilt dessen Buchung auf Prozesse und
    Browser-Spuren auf."""

    def setUp(self):
        super().setUp()
        for k in ("AMW_TESTPROZESSE", "AMW_BROWSER_SPUREN"):
            p = mock.patch.dict(os.environ, {k: ""})
            p.start()
            self.addCleanup(p.stop)
        p = mock.patch.object(testlauf, "messen", lambda: (16, 64.0, 50.0, 0.0))
        p.start()
        self.addCleanup(p.stop)

    def test_arbeiter_nach_der_buchung(self):
        belegung.lauf_merken(4711, os.getpid())
        self.addCleanup(belegung.lauf_vergessen, 4711)
        belegung.kerne_buchen(4711, 8)
        n, spuren, vom_rechner = testlauf.aufteilung()
        self.assertTrue(vom_rechner)
        self.assertLessEqual(n + spuren, 8)
        self.assertEqual(testlauf.RECHNER["kerne"], 8)
        self.assertEqual(testlauf.rechner_text(), " (8 von 16 Kernen gebucht)")    # Kopfzeile

    def test_ohne_buchung_wie_bisher(self):
        with mock.patch.object(testlauf, "belegt_von_anderen", lambda: 6):
            n, spuren, _ = testlauf.aufteilung()
        self.assertLessEqual(n + spuren + 6, 16)

    def test_buchung_als_datei_neben_der_prozessnummer(self):
        belegung.kerne_buchen(4712, 5)
        self.addCleanup(belegung.lauf_vergessen, 4712)
        with open(os.path.join(belegung._ordner(), "4712.kerne"), encoding="ascii") as f:
            self.assertEqual(json.loads(f.read()), 5)
