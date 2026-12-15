"""A2904: eine Zustandsfunktion für Leitstand und Umsetzung – wartet, gesperrt (mit Grund), programmiert, testet, Durchsicht,
nachbessern und live aus Prüfung, Lauf und Auslieferung (amw.zustand.zustand, reine Funktion).
A3027: der Leitstand zeigt sie auch – für dasselbe Paket derselbe Zustand wie die Umsetzung (LeitstandWieUmsetzung).
"""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import json
import unittest

from amw import db, fein_umsetzung_daten as fu, leitstand_amw, zustand as zs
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
