"""A2562 (TH180 Teil 1, Fassung 4): Erledigungen und Prio.
1. Aufgabenart „Erledigung“ (Handgriff ohne Code): kein Kurztest, keine Prüfbitte, nie live, nie im Bündel – fertig mit einem Satz.
2. Prio beim Ablegen (amw aufgabe neu … --prio sofort|normal|irgendwann), nur für neue, noch nicht von Hand gesetzte Aufgaben:
   sofort vor alle anderen offenen, irgendwann ganz unten – gleich in reihenfolge.berechnen und planung.naechster. Zieht jemand die
   Aufgabe von Hand (Liste ordnen/schieben, früher/später), gilt nur noch diese Stelle.
Ohne Schema: Ereignisse aufgabe_art / aufgabe_prio (das neueste gilt); kern.merkmale liest alle Aufgaben eines Projekts in EINER Abfrage."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import io
import re
from contextlib import redirect_stdout

from amw import arbeitsliste, betrieb, cli, db, kern, planung, reihenfolge
from tests.test_leitstand_daten import Grund


class Merkmale(Grund):
    def test_vorgabe_und_gesetzt(self):
        a = kern.aufgabe_neu(self.con, self.pid, "TL", "Normal", agent="CC1")
        b = kern.aufgabe_neu(self.con, self.pid, "TL", "Zugang beim Anbieter verlängern", agent="CC1", erledigung=True, prio="sofort")
        m = kern.merkmale(self.con, self.pid)
        self.assertEqual(m.get(a, kern.MERKMAL_VORGABE), {"erledigung": False, "prio": "normal"})
        self.assertEqual(m[b], {"erledigung": True, "prio": "sofort"})
        self.assertTrue(kern.ist_erledigung(self.con, b))
        self.assertFalse(kern.ist_erledigung(self.con, a))

    def test_eine_abfrage_fuer_alle(self):
        for i in range(5):
            kern.aufgabe_neu(self.con, self.pid, "TL", f"P{i}", agent="CC1", prio="irgendwann" if i % 2 else "sofort")
        abfragen = []
        self.con.set_trace_callback(lambda s: abfragen.append(s) if s.lstrip().upper().startswith("SELECT") else None)
        try:
            kern.merkmale(self.con, self.pid)
        finally:
            self.con.set_trace_callback(None)
        self.assertEqual(len(abfragen), 1, abfragen)

    def test_falsche_prio(self):
        with self.assertRaisesRegex(kern.AmwFehler, "sofort"):
            kern.aufgabe_neu(self.con, self.pid, "TL", "X", agent="CC1", prio="dringend")


class Erledigung(Grund):
    def setUp(self):
        super().setUp()
        self.aid = kern.aufgabe_neu(self.con, self.pid, "TL", "Zugang verlängern", agent="CC1", erledigung=True)
        kern.aufgabe_status(self.con, self.pid, "CC1", self.aid, "start")

    def test_fertig_mit_einem_satz(self):
        kern.aufgabe_status(self.con, self.pid, "CC1", self.aid, "fertig", beleg="Zugang bis 2027 verlängert, Bestätigung im Postfach")
        self.assertEqual(self.con.execute("SELECT status FROM aufgabe WHERE id = ?", (self.aid,)).fetchone()[0], "fertig")

    def test_pruefbitte_abgewiesen_nie_live(self):
        with self.assertRaisesRegex(kern.AmwFehler, "fertig mit einem Satz"):
            betrieb.pruefbitte(self.con, self.pid, "CC1", "TL", "ccamw-x", "0" * 40, aufgabe_id=self.aid)
        self.assertIsNone(self.con.execute("SELECT 1 FROM pruefung WHERE aufgabe_id = ?", (self.aid,)).fetchone())   # nie live, nie im Bündel
        from amw import buendel_zusammensetzen
        self.assertNotIn(self.aid, [p["id"] for p in buendel_zusammensetzen.kandidaten(self.con, self.pid)])


class Prio(Grund):
    def setUp(self):
        super().setUp()
        self.m1 = self.meilenstein("M1")
        self.m2 = self.meilenstein("M2")
        self.a = self.paket("Erstes", "CC1", bogen=self.m1)
        self.b = self.paket("Zweites", "CC1", bogen=self.m1)

    def neu(self, titel, prio, bogen=None):
        aid = kern.aufgabe_neu(self.con, self.pid, "TL", titel, agent="CC1", prio=prio)
        self.setzen(aid, groesse="S", **({"bogen_id": bogen} if bogen else {}))         # gleich lang wie die anderen: die Prio entscheidet
        return aid

    def folge(self):
        return [z["aid"] for z in reihenfolge.berechnen(self.con, self.pid)]

    def test_sofort_vorn_irgendwann_hinten_auch_ueber_meilensteine(self):
        spaeter = self.neu("Irgendwann aufräumen", "irgendwann", self.m1)
        jetzt = self.neu("Sofort: Zugang verlängern", "sofort", self.m2)                   # späterer Meilenstein – trotzdem vorn
        normal = self.neu("Normal", "normal", self.m1)
        f = self.folge()
        self.assertEqual(f[0], jetzt)
        self.assertEqual(f[-1], spaeter)
        self.assertLess(f.index(self.a), f.index(normal))
        n = planung.naechster(self.con, self.pid, "CC1")
        assert n is not None
        self.assertEqual(n["id"], jetzt)                                                   # dieselbe Regel beim Verteilen

    def test_laufendes_irgendwann_rutscht_nicht_nach_hinten(self):
        spaeter = self.neu("Irgendwann", "irgendwann", self.m1)
        kern.aufgabe_status(self.con, self.pid, "CC1", spaeter, "start")                   # was läuft, zählt als normal
        self.assertEqual(self.folge()[0], spaeter)                                          # läuft vor wartend (bisherige Regel)

    def test_von_hand_gezogen_gilt_nur_die_hand(self):
        jetzt = self.neu("Sofort", "sofort", self.m1)
        arbeitsliste.schieben(self.con, self.pid, "TL", jetzt, unten=True, grund="erst die anderen")
        self.assertEqual(kern.merkmale(self.con, self.pid)[jetzt]["prio"], "normal")         # die Prio wirkt nicht mehr
        self.assertNotEqual(self.folge()[0], jetzt)


class Befehl(Grund):
    def cli(self, *args):
        aus = io.StringIO()
        with redirect_stdout(aus):
            rc = cli.main([*args, "--von", "TL", "--projekt", db.projekt_name(self.con, self.pid)])
        return rc, aus.getvalue()

    def test_neu_mit_prio_und_erledigung(self):
        rc, aus = self.cli("aufgabe", "neu", "--titel", "Zugang verlängern", "--agent", "CC1", "--erledigung", "--prio", "sofort",
                           "--ohne-thema-grund", "Handgriff")
        self.assertEqual(rc, 0, aus)
        m = re.search(r"A(\d+) angelegt", aus)
        assert m is not None, aus
        aid = int(m.group(1))
        self.assertEqual(kern.merkmale(self.con, self.pid)[aid], {"erledigung": True, "prio": "sofort"})
        self.assertIn("Erledigung", aus)
        rc, aus = self.cli("aufgabe", "zeige", str(aid))
        self.assertIn("Erledigung", aus)
        self.assertIn("prio: sofort", aus)


if __name__ == "__main__":
    import unittest
    unittest.main()
