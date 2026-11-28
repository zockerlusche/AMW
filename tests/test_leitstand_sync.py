"""A2226: Leitstand v4 – Zeit der letzten erfolgreichen Online-Synchronisierung und ihr Zustand (ok, verspätet, Fehler)."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import unittest
from unittest import mock

from amw import herzschlag, leitstand_sync

T0 = 1_800_000_000.0                       # 2027-01-15T08:00:00Z


def gesund(alter=None, fehler=None, runden=3, quelle="dienst", zustand="gruen"):
    teile = [{"teil": "hauptschleife", "zustand": "gruen", "alter_s": 5, "runden": 9}]
    if alter is not None:
        teile.append({"teil": "synchronisierung", "zustand": zustand, "alter_s": alter, "fehler": fehler, "runden": runden})
    return {"quelle": quelle, "teile": teile}


class LeitstandSync(unittest.TestCase):
    def setUp(self):
        leitstand_sync._zuruecksetzen()
        self.addCleanup(leitstand_sync._zuruecksetzen)

    def test_ok(self):
        d = leitstand_sync.daten(T0, gesund(20))
        self.assertEqual(d["zustand"], "ok")
        self.assertEqual(d["letzte_utc"], "2027-01-15T07:59:40Z")
        self.assertEqual(d["alter_s"], 20)
        self.assertEqual(d["grenze_s"], 900)
        self.assertIsNone(d["fehler_seit_utc"])

    def test_verspaetet_ueber_der_grenze(self):
        d = leitstand_sync.daten(T0, gesund(901))
        self.assertEqual(d["zustand"], "verspaetet")
        self.assertEqual(d["alter_s"], 901)

    def test_verspaetet_wenn_der_dienst_nicht_mehr_schreibt(self):
        self.assertEqual(leitstand_sync.daten(T0, gesund(30, quelle="alt", zustand="rot"))["zustand"], "verspaetet")

    def test_fehler_behaelt_den_letzten_erfolg(self):
        leitstand_sync.daten(T0, gesund(10))                                       # Erfolg um T0-10
        d = leitstand_sync.daten(T0 + 100, gesund(5, fehler="ConnectionError: weg", zustand="gelb"))
        self.assertEqual(d["zustand"], "fehler")
        self.assertEqual(d["letzte_utc"], "2027-01-15T07:59:50Z")
        self.assertEqual(d["alter_s"], 110)
        self.assertEqual(d["fehler_seit_utc"], "2027-01-15T08:01:35Z")

    def test_fehler_ohne_bekannten_erfolg(self):
        d = leitstand_sync.daten(T0, gesund(5, fehler="Timeout"))
        self.assertEqual(d["zustand"], "fehler")
        self.assertIsNone(d["letzte_utc"])
        self.assertIsNone(d["alter_s"])

    def test_wieder_ok_nach_fehler(self):
        leitstand_sync.daten(T0, gesund(5, fehler="Timeout"))
        d = leitstand_sync.daten(T0 + 60, gesund(2))
        self.assertEqual(d["zustand"], "ok")
        self.assertEqual(d["alter_s"], 2)

    def test_aus_ohne_synchronisierung(self):
        d = leitstand_sync.daten(T0, gesund())
        self.assertEqual(d, {"zustand": "aus", "letzte_utc": None, "alter_s": None, "grenze_s": 900, "fehler_seit_utc": None})
        self.assertEqual(leitstand_sync.daten(T0, gesund(5, runden=0))["zustand"], "aus")   # gestartet, noch keine Runde
        self.assertEqual(leitstand_sync.daten(T0, {"quelle": "keine", "teile": []})["zustand"], "aus")

    def test_nur_werte_keine_texte(self):
        d = leitstand_sync.daten(T0, gesund(5, fehler="ConnectionError: Online-Speicher nicht erreichbar"))
        self.assertEqual(set(d), {"zustand", "letzte_utc", "alter_s", "grenze_s", "fehler_seit_utc"})
        self.assertIn(d["zustand"], ("ok", "verspaetet", "fehler", "aus"))

    def test_liest_den_herzschlag_des_dienstes(self):
        herzschlag._zuruecksetzen()
        self.addCleanup(herzschlag._zuruecksetzen)
        with mock.patch.object(herzschlag.time, "time", return_value=T0):
            herzschlag.schlag("synchronisierung", 1.2)
        d = leitstand_sync.daten(T0 + 30)
        self.assertEqual((d["zustand"], d["letzte_utc"], d["alter_s"]), ("ok", "2027-01-15T08:00:00Z", 30))
        with mock.patch.object(herzschlag.time, "time", return_value=T0 + 60):
            herzschlag.schlag("synchronisierung", 2.0, ConnectionError("weg"))
        d = leitstand_sync.daten(T0 + 70)
        self.assertEqual((d["zustand"], d["letzte_utc"], d["fehler_seit_utc"]), ("fehler", "2027-01-15T08:00:00Z", "2027-01-15T08:01:00Z"))


if __name__ == "__main__":
    unittest.main()
