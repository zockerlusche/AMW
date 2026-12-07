"""A2560: Haltepunkte als Ereignis (Stopp, Prüfpunkt) mit Regeln."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import sqlite3
import unittest

from amw import haltepunkte as hp

PLAN = [{"zeile": 1, "pakete": [10, 11]}, {"zeile": 2, "pakete": [20, 21]}, {"zeile": 3, "pakete": [30]}]
PID = 1


def db():
    con = sqlite3.connect(":memory:")
    con.execute("CREATE TABLE plan_ereignis (id INTEGER PRIMARY KEY, projekt_id INTEGER NOT NULL, zeit_utc TEXT NOT NULL,"
                " von TEXT NOT NULL, art TEXT NOT NULL, bogen_id INTEGER, aufgabe_id INTEGER, text TEXT)")
    return con


class Wartegrund(unittest.TestCase):
    def setUp(self):
        self.con = db()

    def ev(self):
        return hp.lesen(self.con, PID)

    def test_stopp_haelt_alle_dahinter(self):
        hp.setzen(self.con, PID, PLAN, {"zeile": 1}, "stopp", "mensch")
        w = hp.wartegruende(PLAN, self.ev())
        self.assertEqual(sorted(w), [20, 21, 30])
        self.assertTrue(all(g[0]["schritt"] == "start" for g in w.values()))
        self.assertIsNotNone(hp.wartegrund(PLAN, self.ev(), 20, "start"))
        self.assertIsNone(hp.wartegrund(PLAN, self.ev(), 11, "start"))
        self.assertIn("Stopp hinter Zeile 1", hp.wartegrund(PLAN, self.ev(), 30, "live") or "")

    def test_pruefpunkt_haelt_nur_live(self):
        hp.setzen(self.con, PID, PLAN, {"paket": 20}, "pruefpunkt", "mensch")
        self.assertEqual(sorted(hp.wartegruende(PLAN, self.ev())), [21, 30])
        self.assertIsNone(hp.wartegrund(PLAN, self.ev(), 21, "start"))
        self.assertIn("Prüfpunkt hinter A20", hp.wartegrund(PLAN, self.ev(), 21, "live") or "")
        self.assertIsNone(hp.wartegrund(PLAN, self.ev(), 20, "live"))

    def test_fertige_warten_nicht(self):
        hp.setzen(self.con, PID, PLAN, {"paket": 10}, "stopp", "mensch")
        self.assertNotIn(11, hp.wartegruende(PLAN, self.ev(), fertig={11}))

    def test_weiter_nur_vom_menschen_und_dann_gelaufen(self):
        h = hp.setzen(self.con, PID, PLAN, {"zeile": 1}, "stopp", "mensch")["id"]
        self.assertEqual(hp.zustaende(PLAN, self.ev())[0]["zustand"], hp.AKTIV)
        self.assertEqual(hp.zustaende(PLAN, self.ev(), fertig={10, 11})[0]["zustand"], hp.ERREICHT)
        self.assertIn(20, hp.wartegruende(PLAN, self.ev(), fertig={10, 11}))     # erreicht hält, bis der Mensch weiter sagt
        for rolle in ("lead", "amw", "agent"):
            with self.assertRaises(hp.HaltepunktFehler):
                hp.weiter(self.con, PID, h, "x", rolle)
        hp.weiter(self.con, PID, h, "mensch", "mensch")
        self.assertEqual(hp.zustaende(PLAN, self.ev(), fertig={10, 11})[0]["zustand"], hp.GELAUFEN)
        self.assertEqual(hp.wartegruende(PLAN, self.ev(), fertig={10, 11}), {})
        with self.assertRaises(hp.HaltepunktFehler):                              # verbraucht: kein zweites weiter
            hp.weiter(self.con, PID, h, "mensch", "mensch")
        hp.setzen(self.con, PID, PLAN, {"zeile": 1}, "stopp", "mensch")           # gelaufen zählt nicht mehr als „steht schon“

    def test_weiter_unbekannt(self):
        with self.assertRaises(hp.HaltepunktFehler):
            hp.weiter(self.con, PID, 99, "mensch", "mensch")


class Regeln(unittest.TestCase):
    def setUp(self):
        self.con = db()

    def ev(self):
        return hp.lesen(self.con, PID)

    def test_jede_art_einmal_je_stelle(self):
        hp.setzen(self.con, PID, PLAN, {"paket": 11}, "pruefpunkt", "mensch")
        with self.assertRaises(hp.HaltepunktFehler):
            hp.setzen(self.con, PID, PLAN, {"paket": 11}, "pruefpunkt", "mensch")
        hp.setzen(self.con, PID, PLAN, {"paket": 11}, "stopp", "mensch")          # andere Art an derselben Stelle geht
        with self.assertRaises(hp.HaltepunktFehler):
            hp.setzen(self.con, PID, PLAN, {"paket": 11}, "stopp", "mensch")

    def test_fuer_alle_entfernt_dieselbe_art_am_chip_davor(self):
        p = hp.setzen(self.con, PID, PLAN, {"paket": 21}, "pruefpunkt", "mensch")["id"]
        s = hp.setzen(self.con, PID, PLAN, {"paket": 21}, "stopp", "mensch")["id"]
        anderer = hp.setzen(self.con, PID, PLAN, {"paket": 20}, "pruefpunkt", "mensch")["id"]
        r = hp.setzen(self.con, PID, PLAN, {"zeile": 2}, "pruefpunkt", "mensch")
        self.assertEqual(r["entfernt"], [p])
        z = {h["id"]: h["zustand"] for h in hp.zustaende(PLAN, self.ev())}
        self.assertEqual(z[p], hp.ENTFERNT)
        self.assertEqual(z[s], hp.AKTIV)                 # andere Art bleibt
        self.assertEqual(z[anderer], hp.AKTIV)           # nicht der Chip davor
        with self.assertRaises(hp.HaltepunktFehler):     # entfernt: weiter geht nicht mehr
            hp.weiter(self.con, PID, p, "mensch", "mensch")

    def test_fuer_alle_stopp_ersetzt_stopp_am_chip(self):
        s = hp.setzen(self.con, PID, PLAN, {"paket": 11}, "stopp", "mensch")["id"]
        r = hp.setzen(self.con, PID, PLAN, {"zeile": 1}, "stopp", "mensch")
        self.assertEqual(r["entfernt"], [s])
        self.assertEqual([g["haltepunkt"] for g in hp.wartegruende(PLAN, self.ev())[20]], [r["id"]])

    def test_kein_stopp_auf_stopp(self):
        hp.setzen(self.con, PID, PLAN, {"zeile": 1}, "stopp", "mensch")
        with self.assertRaises(hp.HaltepunktFehler):     # letzter Chip der Zeile: dieselbe Stelle im Weg
            hp.setzen(self.con, PID, PLAN, {"paket": 11}, "stopp", "mensch")
        hp.setzen(self.con, PID, PLAN, {"paket": 11}, "pruefpunkt", "mensch")     # Prüfpunkt dort geht
        hp.setzen(self.con, PID, PLAN, {"paket": 20}, "stopp", "mensch")          # Stopp an anderer Stelle geht

    def test_ungueltig(self):
        for nach, art in (({"zeile": 9}, "stopp"), ({"paket": 99}, "stopp"), ({"paket": 10}, "pause"), ({"x": 1}, "stopp")):
            with self.assertRaises(hp.HaltepunktFehler):
                hp.setzen(self.con, PID, PLAN, nach, art, "mensch")
        with self.assertRaises(hp.HaltepunktFehler):
            hp.wartegrund(PLAN, [], 10, "bau")

    def test_ereignis_im_text(self):
        hp.setzen(self.con, PID, PLAN, {"paket": 10}, "stopp", "mensch")
        e = self.ev()[0]
        self.assertEqual(e["art"], "haltepunkt")
        self.assertIn('"nach": {"paket": 10}', e["text"])
        self.assertIn('"art": "stopp"', e["text"])


if __name__ == "__main__":
    unittest.main()
