"""A2727 (Marcel 09.12. 06:42 „ja umsetzen bitte“, TL #44036 Punkt 3): Stillstand 03:13–06:20 – alle Agenten frei, A2301 lag im Pool,
der Leerlauf sah „nichts offen“ (er zählt nur aktiv eingestufte Pakete), niemand wurde geweckt. Neu: liegt nichts offen, aber der Pool
ist nicht leer und mindestens ein Agent ist frei, schreibt die AMW nach LEERLAUF_MIN genau EINE Meldung an den Lead des Projekts – mit
Pool-Liste und freien Agenten. Je Pool-Stand nur einmal; ändert sich der Pool, wieder. Kein Ziehen aus dem Pool, keine Frage an den
Menschen, nichts Neues im Leitstand. Global: jedes Projekt für sich."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
from unittest import mock

from amw import db, ueberwachung, wissen
from tests import test_leitstand_daten as daten_test

MIN = ueberwachung.LEERLAUF_MIN


class LeerlaufPool(daten_test.Grund):
    def setUp(self):
        super().setUp()
        self.frei = {self.pid: [("CC1", "s1")]}
        p = mock.patch("amw.verteilen.freie_agenten", side_effect=lambda con, pid: self.frei.get(pid, []))
        p.start()
        self.addCleanup(p.stop)
        self.start = db.utc_sek(db.jetzt())
        self.m = self.meilenstein("Bauen")
        self.pool_a = self.paket("Liegt im Pool", bogen=self.m)
        wissen.einstufen(self.con, self.pid, "TL", self.pool_a, "pool")

    def runde(self, minuten, pid=None):
        return ueberwachung.leerlauf(self.con, pid or self.pid, jetzt=self.start + minuten * 60)

    def an_lead(self, pid=None):
        return self.con.execute("SELECT n.art, n.kurz, n.text FROM nachricht n JOIN empfang e ON e.nachricht_id = n.id"
                                " WHERE e.agent = 'TL' AND n.von = 'AMW' AND n.projekt_id = ? ORDER BY n.id", (pid or self.pid,)).fetchall()

    def test_nach_leerlauf_min_genau_eine_meldung(self):
        self.assertEqual(self.runde(0), [])                                                     # erkannt, die Uhr läuft
        self.assertEqual(self.runde(MIN - 1), [])
        self.assertEqual(self.an_lead(), [])
        aus = self.runde(MIN + 1)
        self.assertEqual(len(aus), 1, aus)
        n = self.an_lead()
        self.assertEqual(len(n), 1)
        self.assertIn(f"A{self.pool_a}", n[0]["text"])
        self.assertIn("Liegt im Pool", n[0]["text"])
        self.assertIn("CC1", n[0]["text"])                                                     # freie Agenten
        for m in (MIN + 5, 3 * MIN, 10 * MIN):
            self.assertEqual(self.runde(m), [])
        self.assertEqual(len(self.an_lead()), 1)                                               # je Pool-Stand nur einmal
        self.assertEqual(self.con.execute("SELECT einstufung FROM aufgabe WHERE id = ?", (self.pool_a,)).fetchone()[0], "pool")   # nichts gezogen
        self.assertEqual(self.con.execute("SELECT count(*) FROM frage WHERE von = 'AMW'").fetchone()[0], 0)                    # keine Frage

    def test_neuer_pool_stand_neue_meldung(self):
        self.runde(0)
        self.runde(MIN + 1)
        self.assertEqual(len(self.an_lead()), 1)
        neu = self.paket("Noch eins", bogen=self.m)
        wissen.einstufen(self.con, self.pid, "TL", neu, "pool")
        self.assertEqual(self.runde(MIN + 2), [])                                               # neuer Stand: die Uhr beginnt neu
        self.runde(2 * MIN + 3)
        n = self.an_lead()
        self.assertEqual(len(n), 2)
        self.assertIn(f"A{neu}", n[1]["text"])

    def test_ohne_freien_agenten_nichts(self):
        self.frei = {}
        self.runde(0)
        self.runde(MIN + 1)
        self.runde(5 * MIN)
        self.assertEqual(self.an_lead(), [])

    def test_laeuft_etwas_nichts(self):
        a = self.paket("Läuft", agent="CC1", bogen=self.m)
        self.setzen(a, status="laeuft")
        self.runde(0)
        self.runde(MIN + 1)
        self.assertEqual(self.an_lead(), [])

    def test_zwei_projekte_getrennt(self):
        p2 = self.projekt("Zweites")
        m2 = self.meilenstein("Dort", pid=p2)
        wissen.einstufen(self.con, p2, "TL", self.paket("Dort im Pool", pid=p2, bogen=m2), "pool")
        self.frei[p2] = []                                                                      # dort ist keiner frei
        for pid in (self.pid, p2):
            self.runde(0, pid)
            self.runde(MIN + 1, pid)
        self.assertEqual(len(self.an_lead()), 1)
        self.assertEqual(self.an_lead(p2), [])
        self.frei[p2] = [("CC2", "s2")]
        self.runde(MIN + 2, p2)
        self.runde(2 * MIN + 3, p2)
        n = self.an_lead(p2)
        self.assertEqual(len(n), 1)
        self.assertIn("Dort im Pool", n[0]["text"])
        self.assertNotIn("Liegt im Pool", n[0]["text"])
