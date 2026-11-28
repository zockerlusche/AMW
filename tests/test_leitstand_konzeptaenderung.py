"""A2232: Leitstand v4 – die AMW erkennt selbst, ob für das Projekt eine Konzeptänderung läuft (Entwurf, Freigabe, angehaltene Pakete),
mit Thema und seit. Nur Werte, nur lesend."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import unittest
from unittest import mock

from amw import db, delta_halt, kern,leitstand_konzeptaenderung as lk, planer, planer_delta
from tests import test_a2140_delta_halt


class Grund(test_a2140_delta_halt.Grund):
    def daten(self):
        return lk.daten(self.con, self.pid)

    def thema(self):
        t = self.daten()["themen"]
        self.assertEqual([x["thema"] for x in t], [self.tid])
        return t[0]

    def zeit(self, eid):
        return self.con.execute("SELECT zeit_utc FROM plan_ereignis WHERE id = ?", (eid,)).fetchone()[0]


class OhneAenderung(Grund):
    def test_nur_neue_textfassung_laeuft_nicht(self):
        self.assertEqual(self.daten(), {"laeuft": False, "seit_utc": None, "themen": []})
        self.assertFalse(lk.laeuft(self.con, self.pid))

    def test_nach_dem_ja_laeuft_nichts_mehr(self):
        self.delta([self.p3], [self.p])
        self.ja()
        self.assertEqual(self.daten(), {"laeuft": False, "seit_utc": None, "themen": []})

    def test_nichts_zu_bauen_vermerkt_laeuft_nicht(self):
        eid = self.delta([self.p3])
        with db.schreiben(self.con):
            planer._ereignis(self.con, self.pid, kern.ENTWICKLER, planer.NICHTS, self.tid, entwurf=eid)
        t = self.thema()                                                             # bis zum Abgleich bleibt das Paket angehalten
        self.assertEqual((t["stufe"], t["freigabe"]), ("angehalten", None))
        delta_halt.abgleichen(self.con, self.pid, self.tid)
        self.assertFalse(lk.daten(self.con, self.pid)["laeuft"])


class Freigabe(Grund):
    def test_offener_entwurf_mit_angehaltenen(self):
        eid = self.delta([self.p3], [self.p])
        d = self.daten()
        t = self.thema()
        self.assertTrue(d["laeuft"])
        self.assertEqual((t["nummer"], t["name"], t["stufe"], t["entwurf"]), (f"TH{self.tid}", "Anmeldung", "freigabe", None))
        f = t["freigabe"]
        self.assertEqual((f["entwurf"], f["seit_utc"], f["nichts_zu_bauen"]), (eid, self.zeit(eid), False))
        self.assertEqual((f["aendern"], f["verwerfen"], f["zu_ende"]), ([f"A{self.p3}"], [f"A{self.p}"], [f"A{self.p2}"]))
        self.assertEqual((f["wer"], f["ja_von"], f["wartet_auf"]), ([kern.entwickler_name(self.con, self.pid)], [], [kern.entwickler_name(self.con, self.pid)]))
        self.assertEqual(sorted(x["nummer"] for x in t["angehalten"]), sorted([f"A{self.p3}", f"A{self.p}"]))
        self.assertTrue(all(x["titel"] and x["seit_utc"] for x in t["angehalten"]))
        seit = min([f["seit_utc"]] + [x["seit_utc"] for x in t["angehalten"]])
        self.assertEqual((t["seit_utc"], d["seit_utc"]), (seit, seit))

    def test_entwurf_ohne_angehaltene(self):
        self.entwurf(neu=False)                                                     # nur neue Pakete: nichts angehalten
        t = self.thema()
        self.assertEqual((t["stufe"], t["angehalten"]), ("freigabe", []))
        self.assertEqual((t["freigabe"]["aendern"], t["freigabe"]["verwerfen"]), ([], []))

    def test_co_und_lead_stimmen(self):
        kern.projekt_einstellen(self.con, self.pid, kern.ENTWICKLER, feinplan_freigabe="co+lead")
        self.delta([self.p3])
        self.assertEqual(self.thema()["freigabe"]["wartet_auf"], ["Co", "TL"])
        self.assertEqual(planer.uebernehmen(self.con, self.pid, "Co", self.tid), {"ja_fehlt": "Lead"})
        f = self.thema()["freigabe"]
        self.assertEqual((f["wer"], f["ja_von"], f["wartet_auf"]), (["Co", "TL"], ["Co"], ["TL"]))

    def test_nur_lesend(self):
        self.delta([self.p3], [self.p])
        vorher = self.con.total_changes
        self.daten()
        self.assertEqual(self.con.total_changes, vorher)


class Entwurf(Grund):
    def anstossen(self):
        with db.schreiben(self.con):
            return planer._ereignis(self.con, self.pid, "AMW", planer.ANGESTOSSEN, self.tid, fassung=2, modell="opus")

    def test_planer_plant_das_delta(self):
        an = self.anstossen()
        t = self.thema()
        self.assertEqual((t["stufe"], t["entwurf"], t["freigabe"], t["angehalten"]), ("entwurf", {"seit_utc": self.zeit(an), "fassung": 2}, None, []))
        self.assertEqual(t["seit_utc"], self.zeit(an))

    def test_neuer_lauf_ueber_offenem_entwurf(self):
        self.delta([self.p3])
        self.anstossen()
        t = self.thema()
        self.assertEqual(t["stufe"], "entwurf")
        self.assertIsNotNone(t["freigabe"])
        self.assertEqual([x["nummer"] for x in t["angehalten"]], [f"A{self.p3}"])

    def test_gewoehnlicher_plan_ist_keine_aenderung(self):
        self.anstossen()
        with mock.patch.object(planer_delta, "kontext", return_value=None):
            self.assertFalse(self.daten()["laeuft"])

    def test_entwurf_beendet_den_lauf(self):
        self.anstossen()
        self.delta([self.p3])
        self.assertEqual(self.thema()["stufe"], "freigabe")


class Angehalten(Grund):
    def test_von_hand_bleibt_bis_zum_loesen(self):
        self.delta([self.p3])
        with db.schreiben(self.con):                                               # Entwurf geklärt, der Grund aber noch nicht gelöst
            self.con.execute("UPDATE plan_ereignis SET art = 'x' WHERE art = ?", (planer.ENTWURF,))
        t = self.thema()
        self.assertEqual((t["stufe"], t["freigabe"], [x["nummer"] for x in t["angehalten"]]), ("angehalten", None, [f"A{self.p3}"]))
        self.assertEqual(t["seit_utc"], t["angehalten"][0]["seit_utc"])

    def test_fremdes_projekt_zaehlt_nicht(self):
        self.delta([self.p3])
        with db.schreiben(self.con):
            anderes = db.einfuegen(self.con, "projekt", name="Anderes", angelegt_utc=db.jetzt())
        self.assertFalse(lk.daten(self.con, anderes)["laeuft"])


if __name__ == "__main__":
    unittest.main()
