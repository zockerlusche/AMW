"""A2943: Ein Thema mit angenommenem Plan wird nicht ein zweites Mal ganz angelegt (TH200: nach dem Ja lief der Planer erneut, der
neue Entwurf nannte „bestehender Meilenstein …“, war aber kein Delta – das Ja legte alle Pakete doppelt an). Ein Nicht-Delta-Entwurf
wird abgewiesen, solange ein früheres Ja angelegte, noch offene Pakete hat; schon beim Einreichen geht er nicht als
Ja-oder-ändern-Auftrag an den Lead. Ein Thema ohne früheres Ja und ein Delta bleiben möglich."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import copy
import unittest
from typing import Any

from amw import db, kern, planer, planer_delta, themen
from tests import test_planer as tp
from tests import test_planer_delta as tpd


def zweiter_voller_plan():
    """Wie bei TH200: der bestehende Meilenstein, die schon angelegten (offenen) Pakete noch einmal – ohne Delta."""
    d: dict[str, Any] = copy.deepcopy(tpd.PLAN)
    d["meilensteine"] = [{"schluessel": "M1", "bestehend": 1}]
    d["pakete"] = [p for p in d["pakete"] if p["schluessel"] != "P1"]      # P1 ist fertig – das fiele schon als „schon gebaut“ auf
    return d


def entwurf(con, pid, tid) -> dict[str, Any]:
    e = planer.letzter_entwurf(con, pid, tid)
    assert e is not None
    return e


class Doppelplan(tpd.Grund):
    def anzahl(self):
        return self.con.execute("SELECT count(*) FROM aufgabe").fetchone()[0]

    def test_zweiter_nicht_delta_entwurf_wird_abgewiesen(self):
        eid = planer.entwurf_eintragen(self.con, self.pid, self.tid, 1, zweiter_voller_plan())
        self.assertTrue((planer.letzter_entwurf(self.con, self.pid, self.tid) or {}).get("entwurf"))   # der Entwurf selbst ist gültig
        vorher = self.anzahl()
        with self.assertRaises(kern.AmwFehler) as f:
            planer.uebernehmen(self.con, self.pid, "TL", self.tid)
        text = str(f.exception)
        for teil in (f"TH{self.tid} hat schon einen angenommenen Plan", "Ja von TL am ", "Meilensteine M1", f"A{self.p2}", f"A{self.p3}",
                     "kein Delta", "Änderungen nur als Delta (neu planen lassen)"):
            self.assertIn(teil, text)
        self.assertNotIn(f"A{self.p1}", text)                                       # fertig zählt nicht als offen
        self.assertEqual(self.anzahl(), vorher)                                     # keine neue Aufgabe
        self.assertFalse(planer.erledigt(self.con, self.pid, eid))                  # kein Ja vermerkt
        with self.assertRaisesRegex(kern.AmwFehler, "schon einen angenommenen Plan"):      # auch nicht vom Menschen
            planer.uebernehmen(self.con, self.pid, kern.ENTWICKLER, self.tid)
        with self.assertRaisesRegex(kern.AmwFehler, "schon einen angenommenen Plan"):      # und nicht als geänderter Entwurf
            planer.uebernehmen(self.con, self.pid, "TL", self.tid, geaendert=zweiter_voller_plan())
        self.assertEqual(self.anzahl(), vorher)

    def test_beim_einreichen_als_schon_geplant_markiert_kein_auftrag(self):
        vorher = len(self.post("TL"))
        planer.entwurf_eintragen(self.con, self.pid, self.tid, 1, zweiter_voller_plan())
        e = entwurf(self.con, self.pid, self.tid)
        self.assertEqual((e["schon_geplant"]["von"], e["schon_geplant"]["meilensteine"]), ("TL", ["M1"]))
        neu = self.post("TL")[vorher:]
        self.assertEqual([x[0] for x in neu], ["meldung"])                          # kein Ja-oder-ändern-Auftrag
        self.assertIn("Thema schon geplant", neu[0][1])
        self.assertNotIn("Ja oder ändern", neu[0][1])
        self.assertIn("Änderungen nur als Delta", neu[0][2])

    def test_delta_bleibt_moeglich(self):
        self.aendern()
        d = planer_delta.kontext(self.con, self.pid, self.tid)
        planer.entwurf_eintragen(self.con, self.pid, self.tid, 2, self.delta_plan(), delta=d)
        self.assertNotIn("schon_geplant", entwurf(self.con, self.pid, self.tid))
        vorher = self.anzahl()
        a = planer.uebernehmen(self.con, self.pid, kern.ENTWICKLER, self.tid)
        self.assertIn("N1", a)
        self.assertEqual(self.anzahl(), vorher + 1)

    def test_alles_erledigt_dann_wieder_ein_voller_plan(self):
        with db.schreiben(self.con):
            self.con.execute("UPDATE aufgabe SET status = 'fertig', beleg = 'abc1234' WHERE id = ?", (self.p2,))
            self.con.execute("UPDATE aufgabe SET status = 'verworfen', beleg = 'entfällt' WHERE id = ?", (self.p3,))
        d: dict[str, Any] = copy.deepcopy(tpd.PLAN)
        d["meilensteine"][0]["titel"] = "Sprache"
        d["pakete"] = [{**tpd.PLAN["pakete"][1], "schluessel": "P1", "titel": "Sprache umschalten", "auftrag": "Umschalter oben."}]
        planer.entwurf_eintragen(self.con, self.pid, self.tid, 1, d)
        self.assertNotIn("schon_geplant", entwurf(self.con, self.pid, self.tid))
        self.assertIn("P1", planer.uebernehmen(self.con, self.pid, "TL", self.tid))


class OhneFrueheresJa(tp.Grund):
    def test_erster_plan_geht_wie_bisher(self):
        themen.freigeben(self.con, self.pid, kern.ENTWICKLER, self.tid)
        planer.entwurf_eintragen(self.con, self.pid, self.tid, 1, tp.ERGEBNIS)
        self.assertNotIn("schon_geplant", entwurf(self.con, self.pid, self.tid))
        self.assertIn("Ja oder ändern", self.post("TL")[-1][1])
        self.assertEqual(sorted(planer.uebernehmen(self.con, self.pid, "TL", self.tid)), ["M1", "P1", "P2"])


if __name__ == "__main__":
    unittest.main()
