"""A2235 (Leitstand v4, TL #36107): die neuen Bausteine kommen an EINER Stelle zusammen (leitstand.system) und über einen eigenen Weg
/api/leitstand_system – mit eigener fester Obergrenze, gleich bei 20 und 400 Paketen. /api/leitstand bleibt bei höchstens 60 (test_a2006).
leitstand_warten fragt für alle Pakete gemeinsam (vorher 39 → 603 Abfragen). Fehlt ein Baustein, kommen die übrigen trotzdem.
Online wie am PC; belegte Plätze anderer Projekte ohne Namen. Zeitplan (Vorgabe 1): jeder aktive Meilenstein, geplante „wartet auf Freigabe“."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import inspect
import unittest
from unittest import mock

from amw import abgleich, einmal, leitstand, leitstand_daten, leitstand_warten, workbench
from tests import test_a2006_leitstand as t6
from tests.test_leitstand_daten import Grund

OBERGRENZE = 70           # gemessen L4454: 60 bei 20, 59 bei 400 Paketen; wichtig ist: wächst nicht mit den Paketen
BAUSTEINE = {"status", "sync", "version", "protokoll", "warten", "plaetze", "abschluss", "konzept", "kosten"}


class Grenze(t6.Obergrenze):
    def test_gleich_viele_bei_20_und_400(self):
        self.skipTest("geerbt – läuft in test_a2006_leitstand")

    def zaehlen(self, f):
        n = []
        self.con.set_trace_callback(n.append)
        try:
            with einmal.merken(self.con, schnappschuss=True):              # wie der Dienst je Anfrage (workbench._get, A2081)
                f()
        finally:
            self.con.set_trace_callback(None)
        return len(n)

    def test_system_gleich_viele_bei_20_und_400_mit_fester_obergrenze(self):
        self.fuellen(20)
        klein = self.zaehlen(lambda: workbench.daten_leitstand_system(self.con, self.pid))
        self.fuellen(380)
        gross = self.zaehlen(lambda: workbench.daten_leitstand_system(self.con, self.pid))
        self.assertLessEqual(gross, klein, (klein, gross))                              # wächst nicht mit den Paketen; die Messung
        self.assertGreaterEqual(gross, klein - 2, (klein, gross))                       # des Wochenlimits merkt sich eine (wie test_a2006)
        self.assertLessEqual(gross, OBERGRENZE, (klein, gross))

    def test_warten_gemeinsam_fuer_alle_pakete(self):
        self.fuellen(20)
        klein = self.zaehlen(lambda: leitstand_warten.daten(self.con, self.pid))
        self.fuellen(380)
        d = leitstand_warten.daten(self.con, self.pid)
        gross = self.zaehlen(lambda: leitstand_warten.daten(self.con, self.pid))
        self.assertLessEqual(gross, klein, (klein, gross))                              # wächst nicht mit den Paketen; die Messung
        self.assertGreaterEqual(gross, klein - 2, (klein, gross))                       # des Wochenlimits merkt sich eine (wie test_a2006)
        self.assertTrue(d["aktiv"])
        self.assertIn("platz", {g["art"] for g in d["gruende"]})                     # alle Plätze belegt, startklare warten

    def test_alle_bausteine_und_ohne_fehler(self):
        self.fuellen(20)
        d = leitstand.system(self.con, self.pid)
        self.assertEqual(set(d) - {"fehlt"}, BAUSTEINE)
        self.assertEqual(d["fehlt"], [])
        self.assertEqual(d["status"]["zustand"], "arbeitet")
        self.assertTrue(d["protokoll"])
        self.assertEqual(len(d["plaetze"]), 1)


class Ausfall(Grund):
    def test_ein_baustein_scheitert_die_anderen_kommen(self):
        with mock.patch("amw.leitstand_protokoll.strom", side_effect=RuntimeError("kaputt")):
            d = leitstand.system(self.con, self.pid)
        self.assertEqual(d["fehlt"], ["protokoll"])
        self.assertIsNone(d["protokoll"])
        self.assertIsNotNone(d["status"])
        self.assertIsNotNone(d["kosten"])


class Wege(Grund):
    def test_am_pc_und_online(self):
        self.assertIn('"/api/leitstand_system": lambda c, p: stand.lesen(c, p, "leitstand_system")', inspect.getsource(workbench))   # am PC (A2154: aus dem fertigen Stand)
        a = abgleich.ansichten(self.con, self.pid)
        self.assertEqual(set(a["/api/leitstand_system"]) - {"fehlt"}, BAUSTEINE)

    def test_online_belegte_plaetze_anderer_projekte_ohne_namen(self):
        d = {"plaetze": [{"nr": 1, "belegt": True, "projekt_id": self.pid, "projekt": "Laden", "aufgabe": 5, "nummer": "A5", "titel": "Kasse"},
                         {"nr": 2, "belegt": True, "projekt_id": -1, "projekt": "Geheim", "aufgabe": 6, "nummer": "A6", "titel": "X"}]}
        o = abgleich._leitstand_system_online(d, self.pid)["plaetze"]
        self.assertEqual((o[0]["projekt"], o[0]["nummer"]), ("Laden", "A5"))
        self.assertEqual((o[1]["projekt"], o[1]["nummer"], o[1]["titel"], o[1]["aufgabe"]), (None, None, None, None))

    def test_sync_alter_loest_kein_hochladen_aus(self):
        a = {"sync": {"zustand": "ok", "letzte_utc": "2026-11-28T10:00:00Z", "alter_s": 30, "grenze_s": 900, "fehler_seit_utc": None}}
        b = {"sync": {"zustand": "ok", "letzte_utc": "2026-11-28T10:00:40Z", "alter_s": 75, "grenze_s": 900, "fehler_seit_utc": None}}
        self.assertEqual(abgleich._pruef(a), abgleich._pruef(b))
        self.assertNotEqual(abgleich._pruef(a), abgleich._pruef({"sync": {**b["sync"], "zustand": "fehler"}}))


class Zeitplan(Grund):
    def test_jeder_aktive_und_geplante_wartet_auf_freigabe(self):
        from amw import db
        aktiv, geplant, fertig = self.meilenstein("Laden"), self.meilenstein("Kasse", status="geplant"), self.meilenstein("Alt")
        self.paket("Laden 1", "CC1", bogen=aktiv)
        self.paket("Kasse 1", "CC1", bogen=geplant)
        with db.schreiben(self.con):
            self.con.execute("UPDATE bogen SET status = 'fertig' WHERE id = ?", (fertig,))
        nr = {r[0]: r[1] for r in self.con.execute("SELECT id, nr FROM bogen")}
        z = {x["nr"]: x for x in leitstand_daten.daten(self.con, self.pid)["zeitplan"]}
        self.assertEqual(set(z), {nr[aktiv], nr[geplant]})                                     # fertige fehlen
        g = z[nr[geplant]]
        self.assertTrue(g["wartet_freigabe"])
        self.assertEqual((g["p50"], g["p85"], g["start"], g["ziel"], g["verzug_tage"]), (None, None, None, None, None))
        self.assertFalse(z[nr[aktiv]]["wartet_freigabe"])

    def test_aktiver_ohne_prognose_steht_trotzdem_da(self):
        m = self.meilenstein("Leer")                                                          # ohne Pakete: keine Prognose
        nr = self.con.execute("SELECT nr FROM bogen WHERE id = ?", (m,)).fetchone()[0]
        z = [x for x in leitstand_daten.daten(self.con, self.pid)["zeitplan"] if x["nr"] == nr]
        self.assertEqual(len(z), 1)
        self.assertIsNone(z[0]["p50"])
        self.assertFalse(z[0]["wartet_freigabe"])


if __name__ == "__main__":
    unittest.main()
