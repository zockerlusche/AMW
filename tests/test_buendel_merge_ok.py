"""A2375: Merge-OK ohne Henne-Ei. Ein Paket, das das Bündel als „Lead liest“ einstuft (gesperrter Bereich, Release-Kette), fiel nach dem
GRÜN des Leads still aus dem Bündel: „Lead liest, Merge-OK fehlt“ – und freigabe merge hatte das OK vorher abgelehnt, weil das Paket
noch nicht markiert war (A2154, A2347, A2240-Runde am 02.12.).
Soll: (1) die Einstufung läuft schon beim GRÜN, freigabe merge stuft ein nicht markiertes Paket selbst ein; (2) das GRÜN des Leads
auf genau dem Stand gilt als Merge-OK, die Rücknahme bleibt möglich; (3) fehlt das OK, bekommt der Lead eine Meldung mit dem Befehl."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import unittest

from amw import betrieb, buendel_auslieferung, kern, riskant
from tests.test_buendel_zusammensetzen import T1, T2, Grund

KETTE = {"amw/auslieferung.py": "X = 1\n"}               # Release-Kette → „Lead liest“


class Fall(Grund):
    def setUp(self):
        super().setUp()
        kern.agent_neu(self.con, self.pid, "CC2")
        kern.projekt_einstellen(self.con, self.pid, kern.ENTWICKLER, **{buendel_auslieferung.SCHALTER: "an"})

    def offen(self, titel, dateien, pruefer="TL"):
        """Fenster-Paket mit offener Prüfbitte – (Aufgabe, Prüfung, Kopf)."""
        aid = kern.aufgabe_neu(self.con, self.pid, "TL", titel, "CC1")
        kopf = self.commit(f"fenster-A{aid}", dateien)
        return aid, self.pruefung(aid, f"fenster-A{aid}", kopf, T1, ergebnis="offen", pruefer=pruefer), kopf

    def meldungen(self, an, text):
        return [r["kurz"] for r in self.con.execute("SELECT n.kurz FROM nachricht n JOIN empfang e ON e.nachricht_id = n.id"
                                                    " WHERE n.projekt_id = ? AND e.agent = ? ORDER BY n.id", (self.pid, an))
                if text in (r["kurz"] or "")]


class HeutigerFall(Fall):
    def test_gruen_des_leads_auf_dem_stand_ist_das_merge_ok(self):
        a, prid, _ = self.offen("Kette", KETTE)
        betrieb.pruefung_ergebnis(self.con, self.pid, "TL", prid, "gruen")
        self.assertTrue(riskant.lead_liest(self.con, a))                                 # (1) schon beim GRÜN eingestuft
        r = self.los()
        self.assertEqual([(p["id"], p["abnahme"]) for p in r["drin"]], [(a, "Lead")])   # (2) ohne weiteren Schritt dabei
        self.assertEqual(self.meldungen("TL", "Merge-OK"), [])                           # keine Frage nach dem OK, das schon da ist

    def test_freigabe_merge_nimmt_ein_noch_nicht_markiertes_paket_an(self):
        a, prid, _ = self.offen("Kette", KETTE, pruefer="CC2")
        betrieb.pruefung_ergebnis(self.con, self.pid, "CC2", prid, "gruen")
        with self.con:
            self.con.execute("DELETE FROM plan_ereignis WHERE aufgabe_id = ? AND art = ?", (a, riskant.LEAD_LIEST))   # Lage vor A2375
        self.assertFalse(riskant.lead_liest(self.con, a))
        betrieb.freigabe_merge(self.con, self.pid, "TL", a)                              # vorher: „der Lead gibt es nur bei ‚Lead liest‘“
        self.assertTrue(riskant.lead_liest(self.con, a))
        self.assertEqual(self.drin(self.los()), [a])

    def test_freigabe_merge_lehnt_harmloses_weiter_ab(self):
        a, prid, _ = self.offen("harmlos", {"lib/h.py": "H = 1\n"}, pruefer="CC2")
        betrieb.pruefung_ergebnis(self.con, self.pid, "CC2", prid, "gruen")
        with self.assertRaises(kern.AmwFehler):
            betrieb.freigabe_merge(self.con, self.pid, "TL", a)
        self.assertFalse(riskant.lead_liest(self.con, a))


class Ruecknahme(Fall):
    def test_zurueckgenommen_bleibt_draussen_mit_meldung(self):
        a, prid, _ = self.offen("Kette", KETTE)
        betrieb.pruefung_ergebnis(self.con, self.pid, "TL", prid, "gruen")
        betrieb.freigabe_merge(self.con, self.pid, "TL", a, zurueck=True)
        r = self.los()
        self.assertEqual(self.drin(r), [])
        self.assertIn("zurückgenommen", self.raus(r)[a])
        m = self.meldungen("TL", f"A{a}")
        self.assertEqual(len(m), 1, m)
        self.assertIn(f"amw freigabe merge A{a}", m[0])


class GruenEinesAnderen(Fall):
    def test_gruen_eines_pruefers_ist_kein_merge_ok_meldung_einmal(self):
        a, prid, _ = self.offen("Kette", KETTE, pruefer="CC2")
        betrieb.pruefung_ergebnis(self.con, self.pid, "CC2", prid, "gruen")
        vorher = len(self.meldungen("TL", f"A{a}"))                                      # die Frage beim GRÜN
        r = self.los()
        self.assertEqual(self.drin(r), [])
        self.assertIn("Merge-OK fehlt", self.raus(r)[a])
        self.los()                                                                        # zweiter Anlauf: nicht noch einmal
        m = self.meldungen("TL", f"A{a}")[vorher:]
        self.assertEqual(len(m), 1, m)                                                    # (3) nicht still weggelassen
        self.assertIn(f"amw freigabe merge A{a}", m[0])
        betrieb.freigabe_merge(self.con, self.pid, "TL", a)
        self.assertEqual(self.drin(self.los()), [a])

    def test_gruen_des_leads_auf_einem_alten_stand_gilt_nicht(self):
        a, prid, _ = self.offen("Kette", KETTE)
        betrieb.pruefung_ergebnis(self.con, self.pid, "TL", prid, "gruen")
        self.pruefung(a, f"fenster-A{a}", self.commit(f"neu-A{a}", {"amw/auslieferung.py": "X = 2\n"}), T2, pruefer="CC2")
        r = self.los()
        self.assertEqual(self.drin(r), [])                                                # das neue GRÜN ist nicht vom Lead
        self.assertIn("Merge-OK fehlt", self.raus(r)[a])


if __name__ == "__main__":
    unittest.main()
