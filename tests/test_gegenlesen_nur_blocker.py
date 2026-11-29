"""A2307 (Haltepunkt aus A2314, TH163 F6, gegen Overengineering): der Auftrag des Themen-Gegenlesers nennt nur Blocker –
Widerspruch (auch zu einem Beschluss), Abweichung von einem Beschluss, fehlender Endzustand/Aufräumen, Entscheidung, die nur der
Mensch trifft (Löschen, Daten, Kosten, Außenwirkung). Keine Zahlengrenze, aber keine Randfälle, Formulierungen, Stilfragen.
Sonst genau „Keine Einwände.“."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import re
import unittest
from unittest import mock

from amw import arbeiter, gegenlesen, themen
from tests.test_gegenlesen import Basis

AUFTRAG = gegenlesen.ROLLEN["gegenlesen"]["auftrag"]


class NurBlocker(unittest.TestCase):
    def test_blocker_arten(self):
        for wort in ("nur Blocker", "Widerspruch", "zu einem Beschluss", "Abweichung von einem geltenden Beschluss",
                     "fehlender Endzustand", "Aufräumen", "nur der Mensch", "Löschen", "Daten", "Kosten", "Außenwirkung"):
            with self.subTest(wort=wort):
                self.assertIn(wort, AUFTRAG)

    def test_keine_randfaelle_formulierungen_stil(self):
        for wort in ("Keine Randfälle", "keine Formulierungen", "keine Stilfragen"):
            with self.subTest(wort=wort):
                self.assertIn(wort, AUFTRAG)
        for alt in ("Lücken", "Unklares", "Behauptungen ohne Grundlage", "verschlechtert"):       # die alte, weite Liste ist weg
            with self.subTest(alt=alt):
                self.assertNotIn(alt, AUFTRAG)

    def test_ohne_zahlengrenze_und_genaue_antwort(self):
        self.assertIn("keine Höchstzahl", AUFTRAG)
        self.assertIsNone(re.search(r"höchstens \d|maximal \d|bis zu \d", AUFTRAG))
        self.assertIn("antworte genau „Keine Einwände.“", AUFTRAG)
        self.assertTrue(gegenlesen.keine_einwaende("Keine Einwände."))


class Weitergegeben(Basis):
    def test_lesen_gibt_den_auftrag_weiter(self):
        nr = themen.pflegen(self.con, self.pid, "CC1", self.tid, "Anmeldung mit Firmen-Konto.")
        t = self.con.execute("SELECT * FROM thema WHERE id = ?", (self.tid,)).fetchone()
        with mock.patch.object(arbeiter, "laufen", return_value={"rc": 0, "ergebnis": {"result": "Keine Einwände."}}) as laufen:
            gegenlesen.lesen(self.con, self.pid, t, nr, "opus")
        self.assertTrue(laufen.call_args.args[1].startswith(AUFTRAG))
        self.assertIn("Dateien: beschluesse.md, thema.md", laufen.call_args.args[1])


if __name__ == "__main__":
    unittest.main()
