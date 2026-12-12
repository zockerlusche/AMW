"""Grün des Leads bei „Lead liest“ gilt als Merge-OK – kein zweiter Schritt (Paket 2858; Lead-Memo 29.11. und 12.12.: ein Paket lag
drei Tage grün in stapel:buendel, weil nach dem GRÜN des Leads zusätzlich amw freigabe merge nötig war und vergessen wurde).
Gibt der Lead selbst GRÜN auf ein Paket mit „Lead liest“, vermerkt die AMW im selben Schritt das Merge-OK für genau diesen Stand
(wie amw freigabe merge). Gibt ein anderer Prüfer grün, bleibt alles wie heute – und die Grün-Rückmeldung nennt den fehlenden Schritt."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import unittest

from amw import betrieb, riskant
from tests.test_buendel_merge_ok import KETTE, Fall
from tests.test_buendel_zusammensetzen import T2


class LeadGruenMerge(Fall):
    def merge_oks(self, a):
        return [(r["von"], r["text"]) for r in self.con.execute(
            "SELECT von, text FROM plan_ereignis WHERE aufgabe_id = ? AND art = 'merge_ok' ORDER BY id", (a,))]

    def gruen_text(self, prid):
        r = self.con.execute("SELECT kurz, text FROM nachricht WHERE kurz LIKE ? ORDER BY id DESC LIMIT 1", (f"P{prid} GRUEN%",)).fetchone()
        return f"{r['kurz']}\n{r['text'] or ''}"

    def test_lead_gruen_auf_lead_liest_vermerkt_das_merge_ok(self):
        a, prid, _ = self.offen("Kette", KETTE)
        betrieb.pruefung_ergebnis(self.con, self.pid, "TL", prid, "gruen")
        self.assertTrue(riskant.lead_liest(self.con, a))
        self.assertEqual(self.merge_oks(a), [("TL", f"fenster-A{a}")])                   # genau dieser Zweig, im selben Schritt
        self.assertTrue(betrieb.merge_ok(self.con, self.pid, a, f"fenster-A{a}"))
        self.assertEqual(self.meldungen("TL", "Merge-OK?"), [])                           # keine Frage nach dem zweiten Schritt

    def test_neuer_stand_braucht_neues_gruen(self):
        a, prid, _ = self.offen("Kette", KETTE)
        betrieb.pruefung_ergebnis(self.con, self.pid, "TL", prid, "gruen")
        self.pruefung(a, f"fenster-A{a}", self.commit(f"neu-A{a}", {"amw/auslieferung.py": "X = 2\n"}), T2, ergebnis="offen", pruefer="CC2")
        self.assertIsNone(betrieb.merge_ok(self.con, self.pid, a, f"fenster-A{a}"))      # genau dieser Stand – nicht der nächste

    def test_anderer_pruefer_kein_merge_ok_hinweis_im_gruen(self):
        a, prid, _ = self.offen("Kette", KETTE, pruefer="CC2")
        betrieb.pruefung_ergebnis(self.con, self.pid, "CC2", prid, "gruen")
        self.assertTrue(riskant.lead_liest(self.con, a))
        self.assertEqual(self.merge_oks(a), [])
        self.assertIn(f"amw freigabe merge A{a}", self.gruen_text(prid))                 # die Rückmeldung nennt den fehlenden Schritt

    def test_lead_gruen_ohne_lead_liest_vermerkt_nichts(self):
        a, prid, _ = self.offen("harmlos", {"lib/h.py": "H = 1\n"})
        betrieb.pruefung_ergebnis(self.con, self.pid, "TL", prid, "gruen")
        self.assertFalse(riskant.lead_liest(self.con, a))
        self.assertEqual(self.merge_oks(a), [])                                           # harmlos: das OK gibt die AMW, kein Vermerk
        self.assertNotIn("freigabe merge", self.gruen_text(prid))


if __name__ == "__main__":
    unittest.main()
