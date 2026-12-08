"""A2515 (TH188): der letzte Nacht-Volltest als eine Zeile für den Leitstand – grün, rot mit zurückgenommenem Paket, rot mit offener Suche.

Die Schuldsuche ist zurueckrollen.nacht_rot → fehler(): {"status": "zurueck"|"frist"|"ohne_paket", "pakete": [A-Nummern], ...}.
"""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import unittest

from amw.nachtzeile import nachtzeile


class Nachtzeile(unittest.TestCase):
    def test_gruen(self):
        self.assertEqual(nachtzeile(0), "grün")
        self.assertEqual(nachtzeile(0, {"status": "zurueck", "pakete": [2400]}), "grün")      # grün schlägt alte Suche

    def test_rot_zurueckgenommen(self):
        self.assertEqual(nachtzeile(1, {"status": "zurueck", "pakete": [2467], "version": "1.242.6"}), "rot: A2467 zurückgenommen")
        self.assertEqual(nachtzeile(1, {"status": "zurueck", "pakete": [2467, 2468]}), "rot: A2467, A2468 zurückgenommen")

    def test_rot_suche_laeuft(self):
        self.assertEqual(nachtzeile(1), "rot: Suche läuft")
        self.assertEqual(nachtzeile(1, None), "rot: Suche läuft")
        self.assertEqual(nachtzeile(1, {"status": "frist", "pakete": [2467], "frist_utc": "2026-12-08T08:00:00Z"}), "rot: Suche läuft")
        self.assertEqual(nachtzeile(1, {"status": "ohne_paket", "pakete": []}), "rot: Suche läuft")
        self.assertEqual(nachtzeile(1, {"status": "zurueck", "pakete": []}), "rot: Suche läuft")


if __name__ == "__main__":
    unittest.main()
