"""Sperrliste aufteilen (3), Paket 2728: Release-Kette und Merge-OK (fremde A-Nummern im Betreff, Abnahme-Kette, merge_ok,
freigabe_merge, Gesamtlauf-Ausnahme) stehen in betrieb_kette.py (gesperrt); betrieb.py ist frei und reicht die Namen weiter."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import unittest

from amw import abnahme, betrieb

NAMEN = ("fremde_a_nummern", "merge_dienst", "kette_an", "merge_ok", "buendel_beendet", "gesamtlauf_ausnahme", "freigabe_merge")


class Kette(unittest.TestCase):
    def test_kette_gesperrt_betrieb_frei(self):
        from amw import betrieb_kette                                         # noqa: F401 – das Modul gibt es
        self.assertTrue(abnahme.gesperrt(["amw/betrieb_kette.py"]))
        self.assertEqual(abnahme.gesperrt(["amw/betrieb.py"]), [])

    def test_namen_kommen_aus_der_kette(self):
        from amw import betrieb_kette
        for n in NAMEN:
            with self.subTest(n=n):
                self.assertIs(getattr(betrieb, n), getattr(betrieb_kette, n))
                self.assertEqual(getattr(betrieb_kette, n).__module__, "amw.betrieb_kette")


if __name__ == "__main__":
    unittest.main()
