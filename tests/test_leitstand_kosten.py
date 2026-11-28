"""A2234 (Leitstand v4, Lücke aus D2179): Kosten heute und in der laufenden Woche, je Projekt und gesamt – aus tokens_kosten
(A2233), damit Leitstand und Tokens dieselbe Zahl zeigen; fehlende Werte None, nie 0."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import datetime
import unittest

from amw import db, leitstand_kosten as lk, tokens_kosten as tk
from tests import test_tokens_kosten as basis
from tests.test_tokens_kosten import lauf, z

UTC = datetime.timezone.utc
JETZT = datetime.datetime(2026, 11, 26, 15, 0, tzinfo=UTC)      # Donnerstag, ISO-Woche 48 (Montag = 23.11.)


class LeitstandKosten(basis.TokensKosten):                     # erbt setUp und Hilfen von A2233
    def befuellen(self):
        a = self.aufgabe("eins", z(20, 8), z(26, 16))
        b = self.aufgabe("zwei", z(23, 8), z(26, 16), pid=self.pid2)
        self.erfassen(a, z(22, 23, 30), json_text=lauf(9.0))            # Sonntag, Woche 47: zählt nicht
        self.erfassen(a, z(23, 0, 10), json_text=lauf(1.0))             # Montag 00:10: Woche 48
        self.erfassen(a, z(26, 9), json_text=lauf(2.0))                 # heute
        self.erfassen(a, z(26, 9, 30), unbekannt=True)                  # heute, Kosten unbekannt
        self.erfassen(b, z(25, 9), pid=self.pid2, json_text=lauf(4.0))  # gestern, anderes Projekt
        self.erfassen(b, z(26, 10), pid=self.pid2, json_text=lauf(0.5))
        self.erfassen(a, z(26, 16), json_text=lauf(7.0))                # nach „jetzt“: zählt nicht
        return a, b

    def test_heute_und_woche_je_projekt_und_gesamt(self):
        self.befuellen()
        k = lk.kosten(self.con, self.pid, jetzt=JETZT, zone=UTC)
        self.assertEqual((k["tag"], k["woche"], k["projekt_id"]), ("2026-11-26", "2026-W48", self.pid))
        self.assertEqual(k["projekt"]["heute"]["usd"], 2.0)
        self.assertEqual(k["projekt"]["woche"]["usd"], 3.0)
        self.assertEqual(k["gesamt"]["heute"]["usd"], 2.5)
        self.assertEqual(k["gesamt"]["woche"]["usd"], 7.5)
        self.assertEqual(k["projekt"]["heute"]["luecken"]["kosten_unbekannt"], 1)   # die Lücke bleibt benannt
        self.assertEqual(k["projekt"]["heute"]["eingabe"], 100)
        zwei = lk.kosten(self.con, self.pid2, jetzt=JETZT, zone=UTC)
        self.assertEqual((zwei["projekt"]["heute"]["usd"], zwei["projekt"]["woche"]["usd"]), (0.5, 4.5))
        self.assertEqual(zwei["gesamt"], k["gesamt"])

    def test_dieselbe_zahl_wie_tokens(self):
        self.befuellen()
        alle = [x for x in tk.posten(self.con) if db.utc_lesen(x["zeit_utc"]) <= JETZT]
        k = lk.kosten(self.con, self.pid, jetzt=JETZT, zone=UTC)
        self.assertEqual(k["gesamt"]["woche"], tk.auswerten(alle, "woche", zone=UTC)["2026-W48"])
        self.assertEqual(k["gesamt"]["heute"], tk.auswerten(alle, "tag", zone=UTC)["2026-11-26"])
        self.assertEqual(k["projekt"]["woche"], tk.auswerten(alle, ("woche", "projekt"), zone=UTC)[("2026-W48", self.pid)])

    def test_sitzungs_zaehler_zaehlt_mit(self):
        self.aufgabe("fenster", z(26, 8), z(26, 16))
        self.messen([(z(26, 8, 5), 1.0), (z(26, 9), 4.0), (z(26, 10), 6.5)])
        k = lk.kosten(self.con, self.pid, jetzt=JETZT, zone=UTC)
        self.assertEqual(k["projekt"]["heute"]["usd"], 5.5)
        self.assertEqual(k["projekt"]["heute"]["quellen"], {"zaehler": 5.5})
        self.assertIsNone(k["projekt"]["heute"]["eingabe"])             # der Zähler kennt keine Rohwerte: None, nicht 0

    def test_ortszeit_bestimmt_tag_und_wochenbeginn(self):
        a = self.aufgabe("eins", z(20, 8), z(26, 16))
        self.erfassen(a, z(22, 23, 30), json_text=lauf(9.0))            # UTC Sonntag 23:30 = Montag 00:30 in UTC+1
        plus_eins = datetime.timezone(datetime.timedelta(hours=1))
        self.assertEqual(lk.kosten(self.con, self.pid, jetzt=JETZT, zone=plus_eins)["projekt"]["woche"]["usd"], 9.0)
        self.assertIsNone(lk.kosten(self.con, self.pid, jetzt=JETZT, zone=UTC)["projekt"]["woche"]["usd"])

    def test_ohne_kosten_none_und_ohne_projekt(self):
        k = lk.kosten(self.con, self.pid, jetzt=JETZT, zone=UTC)
        for teil in ("projekt", "gesamt"):
            for zeit in ("heute", "woche"):
                self.assertEqual((k[teil][zeit]["n"], k[teil][zeit]["usd"]), (0, None))
        self.assertIsNone(lk.kosten(self.con, None, jetzt=JETZT, zone=UTC)["projekt"])


for _n in [n for n in vars(basis.TokensKosten) if n.startswith("test_")]:
    setattr(LeitstandKosten, _n, None)                           # die Tests von A2233 laufen dort, nicht ein zweites Mal


if __name__ == "__main__":
    unittest.main()
