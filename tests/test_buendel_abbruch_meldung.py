"""A3090: Die Abbruch-Meldung des Bündels sagt nur, was nach dem Aufräumen gilt – Wartungsmodus der Kette aufgehoben: kein „bleibt an“;
Wartungsmodus von Hand (bleibt an): kein „aufgehoben“."""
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
            waechter.wartung_an("Auslieferung der AMW", kette=os.getpid())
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


if __name__ == "__main__":
    import unittest
    unittest.main()
