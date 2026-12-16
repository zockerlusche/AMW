"""A3090: Die Abbruch-Meldung des Bündels sagt nur, was nach dem Aufräumen gilt – Wartungsmodus der Kette aufgehoben: kein „bleibt an“;
Wartungsmodus von Hand (bleibt an): kein „aufgehoben“; nach dem Fast-Forward nicht „main unverändert“, sondern wo main steht (P2246).
Der Wartungsgrund vor der Auslieferung ist projektneutral (waechter.vor_auslieferung)."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import os

from amw import auslieferung, waechter
from tests.test_a2123_buendel_ohne_agent import Grund
from tests.test_buendel_zusammensetzen import T1


class AbbruchMeldung(Grund):
    def meldung(self):
        r = self.con.execute("SELECT text FROM nachricht WHERE kurz LIKE 'Bündel ohne Agent abgebrochen%' ORDER BY id DESC").fetchone()
        self.assertIsNotNone(r)
        return r[0]

    def test_wartung_der_kette_aufgehoben_ohne_bleibt_an(self):
        self.p_paket("Plus", T1, {"lib/a.py": "A = 1\n"})

        def kaputt(zweig, lid):
            waechter.wartung_an("Auslieferung von P", kette=os.getpid())
            k = auslieferung.Kette(self.con, self.pid, "AMW", self.repo, ausgabe=lambda _: None)
            k.wartung_an = True                                           # wie nach dem Setzen des Wartungsmodus in der Kette
            k.stopp("Dienst neu", "meldet nicht 1.2.4")
        self.assertEqual(self.los(kette=kaputt), "abgebrochen")
        self.assertIsNone(waechter.zustand()["wartung"])
        text = self.meldung()
        self.assertIn("Dienst neu", text)
        self.assertIn("aufgehoben", text)
        self.assertNotIn("bleibt an", text)
        self.assertNotIn("amw waechter weiter", text)

    def test_wartung_von_hand_bleibt_ohne_aufgehoben(self):
        self.p_paket("Plus", T1, {"lib/a.py": "A = 1\n"})
        waechter.wartung_an("von Hand")
        self.assertEqual(self.los(), "abgebrochen")
        self.assertEqual((waechter.zustand()["wartung"] or {}).get("grund"), "von Hand")
        text = self.meldung()
        self.assertNotIn("aufgehoben", text)
        self.assertIn("amw waechter weiter", text)

    def test_abbruch_nach_dem_fast_forward_nennt_main(self):
        self.p_paket("Plus", T1, {"lib/a.py": "A = 1\n"})

        def nach_ff(zweig, lid):
            k = auslieferung.Kette(self.con, self.pid, "AMW", self.repo, ausgabe=lambda _: None)
            v = k.pruefen(zweig, gesamtlauf=lid)
            self.git("merge", "--ff-only", "-q", v["sha"])
            self.git("tag", f"v{v['version']}", v["sha"])
            k.stopp("Dienst neu", "meldet nicht 1.2.4")
        self.assertEqual(self.los(kette=nach_ff), "abgebrochen")
        text = self.meldung()
        main = self.git("rev-parse", "main")
        self.assertNotEqual(main, self.main)
        self.assertNotIn("main unverändert", text)
        self.assertIn(f"main steht auf {main[:8]}", text)
        self.assertIn("Tag v1.2.4", text)
        self.assertIn("nicht erledigt: ab „Dienst neu“", text)

    def test_wartungsgrund_vor_der_auslieferung_projektneutral(self):
        self.assertEqual(waechter.vor_auslieferung(self.con, frist_s=0), (True, []))
        self.assertEqual((waechter.zustand()["wartung"] or {}).get("grund"), "Auslieferung")
        waechter.wartung_aus()


if __name__ == "__main__":
    import unittest
    unittest.main()
