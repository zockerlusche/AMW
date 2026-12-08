"""A2441 (B2994 Punkt 8, Marcel 14:37): schwere Läufe ohne Fenster zugleich – nach dem Rechner, nicht nach einer festen Zahl.
Ein schwerer Lauf darf starten, solange Kerne frei sind: belegt sind die Prozesse der laufenden schweren Läufe (gezählt in ihrem
Prozessbaum) bzw. die gemessene Last, wenn die höher ist. cpu_laeufe ist nur noch eine Obergrenze (0 = keine)."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import os
import tempfile
from unittest import mock

from amw import belegung, betrieb, einstellungen, kern, testlauf
from tests.test_betrieb_wissen import Grund


def baum(wurzel, python):
    """Prozessliste: ein Lauf-Prozess mit `python` Python-Kindern (Testprozesse) und einem Kind ohne Python."""
    return ([{"pid": wurzel, "eltern": 1, "name": "python", "gb": 0.2, "seit": None}]
            + [{"pid": wurzel + 1 + i, "eltern": wurzel, "name": "python", "gb": 0.5, "seit": None} for i in range(python)]
            + [{"pid": wurzel + 50, "eltern": wurzel + 1, "name": "chrome", "gb": 0.3, "seit": None}])


class Einlass(Grund):
    def setUp(self):
        super().setUp()
        # A2711: eigener Ordner für Lauf-PIDs und Kern-Buchungen (belegung._ordner) – der gemeinsame der Testläufe trägt Reste anderer Tests
        u = mock.patch.dict(os.environ, {"LOCALAPPDATA": os.path.join(self.ordner.name, "lad")})
        u.start()
        self.addCleanup(u.stop)
        self.liste = []
        for ziel, name, wert in ((betrieb, "cpu_laeufe", lambda: 0), (testlauf, "messen", lambda: (6, 64.0, 50.0, 0.0)),
                                 (belegung, "prozesse", lambda: self.liste)):
            p = mock.patch.object(ziel, name, wert)
            p.start()
            self.addCleanup(p.stop)

    def start(self, agent):
        return betrieb.lauf_start(self.con, self.pid, agent, "Tests " + agent, speicher_frei=40)

    def test_sechs_prozesse_auf_sechs_kernen_lassen_keinen_zweiten_zu(self):
        l1 = self.start("CC1")
        self.liste = baum(100, 6)
        with mock.patch.object(belegung, "lauf_pid", lambda lid: 100 if lid == l1 else None):
            with self.assertRaises(kern.AmwFehler) as e:
                self.start("CC2")
            self.assertIn("Kerne", str(e.exception))
            self.assertIn(f"L{l1}", str(e.exception))

    def test_kleiner_lauf_laesst_platz(self):
        l1 = self.start("CC1")
        self.liste = baum(100, 2)
        with mock.patch.object(belegung, "lauf_pid", lambda lid: 100 if lid == l1 else None):
            self.start("CC2")                                                          # 2 von 6 Kernen belegt: der zweite darf

    def test_last_zaehlt_wenn_hoeher(self):
        self.start("CC1")                                                              # ohne Prozessbaum: zählt als 1
        with mock.patch.object(testlauf, "messen", lambda: (6, 64.0, 50.0, 0.95)):
            with self.assertRaises(kern.AmwFehler) as e:
                self.start("CC2")
            self.assertIn("Kerne", str(e.exception))

    def test_ohne_obergrenze_viele_auf_grossem_rechner(self):
        with mock.patch.object(testlauf, "messen", lambda: (32, 128.0, 100.0, 0.0)):
            for k in ("CC1", "CC2", "TL"):
                self.start(k)                                                          # keine feste Zahl bremst

    def test_cpu_laeufe_bleibt_obergrenze(self):
        with mock.patch.object(betrieb, "cpu_laeufe", lambda: 1), mock.patch.object(testlauf, "messen", lambda: (32, 128.0, 100.0, 0.0)):
            l1 = self.start("CC1")
            with self.assertRaises(kern.AmwFehler) as e:
                self.start("CC2")
            self.assertIn(f"CPU-Spur voll (1 von 1 Läufen ohne Fenster: L{l1})", str(e.exception))

    def test_einstellung_ist_optional(self):
        self.assertEqual(einstellungen.FELDER["cpu_laeufe"][0], 0)                # Vorgabe: keine Obergrenze


class FremdeBuchung(Einlass):
    """A2711 (L6616, L7203): Kern-Buchungen liegen als Datei <LOCALAPPDATA>/amw/laeufe/<lid>.kerne – im Testlauf ein Ordner für alle
    Testprozesse. Ein anderer Test, der Lauf 1 eingelassen hat, ließ „1.kerne“ liegen: dann sah dieser Test 11 belegte Kerne für L1."""
    def setUp(self):
        # Rest eines anderen Tests – in einem eigenen Ordner „fremd“ statt im gemeinsamen (Befund P1692: sonst sähen parallele Tests ihn)
        fremd = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(fremd.cleanup)
        u = mock.patch.dict(os.environ, {"LOCALAPPDATA": fremd.name})
        u.start()
        self.addCleanup(u.stop)
        belegung.kerne_buchen(1, 11)
        super().setUp()                                                                # Einlass nimmt dann seinen eigenen Ordner

    def test_kleiner_lauf_laesst_platz_trotz_fremder_buchung(self):
        self.test_kleiner_lauf_laesst_platz()
