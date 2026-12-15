"""A2904: eine Zustandsfunktion für Leitstand und Umsetzung – wartet, gesperrt (mit Grund), programmiert, testet, Durchsicht,
nachbessern und live aus Prüfung, Lauf und Auslieferung (amw.zustand.zustand, reine Funktion).
A3027: der Leitstand zeigt sie auch – für dasselbe Paket derselbe Zustand wie die Umsetzung (LeitstandWieUmsetzung).
A3030: ebenso die Zone „läuft“ im Ablauf – Ablauf, Leitstand und Umsetzung liefern für dasselbe Paket denselben Zustand (AblaufWieUmsetzung).
"""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import json
import unittest
from unittest import mock

from amw import ablauf_api, db, fein_umsetzung_daten as fu, leitstand_amw, zustand as zs
from tests import test_fein_umsetzung_daten as fud_test


class Zustaende(unittest.TestCase):
    def pruef(self, wert, zustand, grund=None):
        self.assertEqual(wert, {"zustand": zustand, "grund": grund})

    def test_liste(self):
        self.assertEqual(zs.ZUSTAENDE, ("wartet", "gesperrt", "programmiert", "testet", "durchsicht", "nachbessern", "live"))

    def test_wartet(self):
        self.pruef(zs.zustand(), "wartet")
        self.pruef(zs.zustand(status="wartet"), "wartet")

    def test_gesperrt_mit_grund(self):
        self.pruef(zs.zustand(status="wartet", sperre="F12"), "gesperrt", "F12")
        self.pruef(zs.zustand(status="laeuft", sperre="Lauf L7"), "gesperrt", "Lauf L7")
        self.pruef(zs.zustand(sperre=""), "gesperrt", "")

    def test_programmiert(self):
        self.pruef(zs.zustand(status="laeuft"), "programmiert")

    def test_testet(self):
        self.pruef(zs.zustand(status="laeuft", lauf_laeuft=True), "testet")
        self.pruef(zs.zustand(lauf_laeuft=True, sperre="F12"), "testet")

    def test_durchsicht(self):
        self.pruef(zs.zustand(pruefung="offen"), "durchsicht")
        self.pruef(zs.zustand(pruefung="offen", lauf_laeuft=True, sperre="Prüfung"), "durchsicht")

    def test_nachbessern_nach_roter_pruefung(self):
        self.pruef(zs.zustand(status="laeuft", pruefung="rot"), "nachbessern", "rot")
        self.pruef(zs.zustand(pruefung="rot", lauf_laeuft=True), "nachbessern", "rot")

    def test_nachbessern_nach_ruecknahme(self):
        self.pruef(zs.zustand(pruefung="gruen", auto_fertig=True, ruecknahme="Gesundheits-Check rot"),
                   "nachbessern", "Gesundheits-Check rot")
        self.pruef(zs.zustand(ruecknahme=""), "nachbessern", "")

    def test_live(self):
        self.pruef(zs.zustand(pruefung="gruen"), "live")
        self.pruef(zs.zustand(auto_fertig=True), "live")
        self.pruef(zs.zustand(auto_fertig=True, pruefung="offen", sperre="F12"), "live")

    def test_immer_ein_bekannter_zustand(self):
        for st in (None, "wartet", "laeuft", "blockiert"):
            for sp in (None, "F1"):
                for pr in (None, "offen", "gruen", "rot"):
                    for lauf in (False, True):
                        for auto in (False, True):
                            for rn in (None, "x"):
                                w = zs.zustand(st, sp, pr, lauf, auto, rn)
                                self.assertIn(w["zustand"], zs.ZUSTAENDE)
                                if w["zustand"] in ("gesperrt", "nachbessern"):
                                    self.assertIsNotNone(w["grund"])
                                else:
                                    self.assertIsNone(w["grund"])


if __name__ == "__main__":
    unittest.main()



class LeitstandWieUmsetzung(fud_test.Grund):
    """A3027 (TH200 G4/L): der Leitstand zeigt je Paket denselben Zustand wie die Umsetzung – eine Abbildung, kein Stufen-Sonderweg."""

    def zustand_leitstand(self, aid):
        return (leitstand_amw.team(self.con, self.pid, lambda i: f"A{i}")["pakete"].get(f"A{aid}") or {}).get("zustand")

    def gleich(self, aid, erwartet):
        u = fu.zustaende(self.con, self.pid, self.con.execute("SELECT id, status FROM aufgabe WHERE id = ?", (aid,)).fetchall())[aid]
        self.assertEqual(u["zustand"], erwartet)
        self.assertEqual(self.zustand_leitstand(aid), u)

    def test_rot_geprueft(self):
        a = self.ag("rot", self.bogen("läuft", 1, status="aktiv"), status="laeuft")
        self.pruefung(a, "rot")
        self.gleich(a, zs.NACHBESSERN)

    def test_zurueckgenommen(self):
        a = self.ag("zurück", self.bogen("läuft", 1, status="aktiv"))
        self.pruefung(a, "gruen")
        with db.schreiben(self.con):
            db.einfuegen(self.con, "plan_ereignis", projekt_id=self.pid, zeit_utc="2999-01-01T00:00:00Z", von="AMW", art="fehlerweg",
                         text=json.dumps({"zurueck": [a], "grund": "Gesamtlauf rot"}))
        self.gleich(a, zs.NACHBESSERN)
        z = self.zustand_leitstand(a)
        assert z is not None
        self.assertEqual(z["grund"], "Gesamtlauf rot")

    def test_gesperrt(self):
        a = self.ag("gesperrt", self.bogen("läuft", 1, status="aktiv"), status="laeuft")
        self.sperre(a, "F12")
        self.gleich(a, zs.GESPERRT)
        z = self.zustand_leitstand(a)
        assert z is not None
        self.assertEqual(z["grund"], "wartet auf F12")

    def test_wartend_ohne_spur_ohne_chip(self):
        """A2516 Regel 8 bleibt (Lead #50129): ein wartendes Paket ohne Prüfung, Lauf, Live oder Rücknahme bekommt keinen Chip."""
        a = self.ag("wartet", self.bogen("läuft", 1, status="aktiv"))
        self.sperre(a, "F12")
        self.assertIsNone(self.zustand_leitstand(a))

    def test_live(self):
        a = self.ag("grün", self.bogen("läuft", 1, status="aktiv"))
        self.pruefung(a, "gruen")
        self.gleich(a, zs.LIVE)

    def test_keine_zweite_abbildung(self):
        import importlib.util
        self.assertIsNone(importlib.util.find_spec("amw.paketstufe"))
        self.assertFalse(hasattr(leitstand_amw, "_stufen"))


class AblaufWieUmsetzung(fud_test.Grund):
    """A3030 (TH200 G4/L, KR28): die Zone „läuft“ im Ablauf zeigt je Paket denselben Zustand (mit Grund) wie Umsetzung und Leitstand –
    keine eigene Stufen-Abbildung (ablauf_api._stufen) mehr."""

    def setUp(self):
        super().setUp()
        k = mock.patch("amw.betrieb._kerne_rechnung", return_value=({"frei_kerne": 6}, 16, 0.1))
        k.start()
        self.addCleanup(k.stop)

    def dreimal(self, aid, erwartet, grund=None):
        u = fu.zustaende(self.con, self.pid, self.con.execute("SELECT id, status FROM aufgabe WHERE id = ?", (aid,)).fetchall())[aid]
        self.assertEqual(u, {"zustand": erwartet, "grund": grund})
        laeuft = {c["aid"]: c for c in ablauf_api.ansicht(self.con, self.pid)["laeuft"]}
        self.assertIn(aid, laeuft, "steht in der Zone „läuft“")
        self.assertEqual({k: laeuft[aid][k] for k in ("zustand", "grund")}, u, "Ablauf wie Umsetzung")
        self.assertNotIn("stufe", laeuft[aid])
        self.assertEqual((leitstand_amw.team(self.con, self.pid, lambda i: f"A{i}")["pakete"].get(f"A{aid}") or {}).get("zustand"), u,
                         "Leitstand wie Umsetzung")

    def test_programmiert(self):
        self.dreimal(self.ag("läuft", self.bogen("läuft", 1, status="aktiv"), status="laeuft"), zs.PROGRAMMIERT)

    def test_testet(self):
        a = self.ag("im Test", self.bogen("läuft", 1, status="aktiv"), status="laeuft")
        with db.schreiben(self.con):
            db.einfuegen(self.con, "lauf", projekt_id=self.pid, agent="CC1", beschreibung="Kurztest ccamw-x@abc gegen main",
                         status="angemeldet", angemeldet_utc=db.jetzt(), aufgabe_id=a)
        self.dreimal(a, zs.TESTET)

    def test_durchsicht(self):
        a = self.ag("Prüfbitte offen", self.bogen("läuft", 1, status="aktiv"))
        self.pruefung(a, "offen")
        self.dreimal(a, zs.DURCHSICHT)

    def test_live(self):
        a = self.ag("grün", self.bogen("läuft", 1, status="aktiv"))
        self.pruefung(a, "rot")
        self.pruefung(a, "gruen")
        self.dreimal(a, zs.LIVE)

    def test_nachbessern_mit_grund(self):
        a = self.ag("rot", self.bogen("läuft", 1, status="aktiv"), status="laeuft")
        self.pruefung(a, "rot")
        self.dreimal(a, zs.NACHBESSERN, "rot")

    def test_gesperrt_mit_grund(self):
        a = self.ag("gesperrt", self.bogen("läuft", 1, status="aktiv"), status="laeuft")
        self.sperre(a, "F12")
        self.dreimal(a, zs.GESPERRT, "wartet auf F12")

    def test_keine_eigene_abbildung_mehr(self):
        self.assertFalse(hasattr(ablauf_api, "_stufen"))
