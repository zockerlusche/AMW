"""A2722 (CCamw #43511, AMW #43914/#43920): ein Paket, das auf seinen eigenen laufenden Lauf wartet (offener Wartegrund L…, Lauf
angemeldet oder laufend), zählt im Leerlauf unter „läuft“ – nicht als offen ohne Bewegung. Ein Nachfolger, der nur an so einem Paket
hängt, ist auch kein Leerlauf. Ein fertiger oder abgebrochener Lauf zählt nicht mehr."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner

from amw import db, kern, ueberwachung
from tests import test_leitstand_daten as daten_test


class EigenerLauf(daten_test.Grund):
    def setUp(self):
        super().setUp()
        self.m = self.meilenstein("Bauen")
        self.a = self.paket("Kurztest abwarten", agent="CC1", bogen=self.m)
        kern.aufgabe_status(self.con, self.pid, "CC1", self.a, "start")
        with db.schreiben(self.con):
            self.lauf = db.einfuegen(self.con, "lauf", projekt_id=self.pid, agent="CC1", aufgabe_id=self.a, beschreibung="Kurztest",
                                     status="laeuft", angemeldet_utc=db.jetzt(), start_utc=db.jetzt())
        kern.aufgabe_status(self.con, self.pid, "CC1", self.a, "wartet", auf=f"L{self.lauf}")

    def lage(self):
        return ueberwachung.leerlauf_lage(self.con, self.pid)

    def lauf_status(self, status):
        with db.schreiben(self.con):
            self.con.execute("UPDATE lauf SET status = ? WHERE id = ?", (status, self.lauf))

    def test_wartet_auf_eigenen_laufenden_lauf_zaehlt_als_laeuft(self):
        for status in ("laeuft", "angemeldet"):
            self.lauf_status(status)
            lage = self.lage()
            self.assertIn(self.a, lage["laeuft"], status)
            self.assertNotIn(self.a, [x["id"] for x in lage["offen"]], status)
        self.assertEqual(ueberwachung.leerlauf(self.con, self.pid), [])
        self.assertIsNone(self.con.execute("SELECT 1 FROM plan_ereignis WHERE art = 'leerlauf'").fetchone())   # die Uhr läuft nicht an

    def test_fertiger_oder_abgebrochener_lauf_zaehlt_nicht(self):
        for status in ("fertig", "abgebrochen"):
            self.lauf_status(status)
            lage = self.lage()
            self.assertNotIn(self.a, lage["laeuft"], status)
            self.assertIn(self.a, [x["id"] for x in lage["offen"]], status)

    def test_nachfolger_der_nur_daran_haengt_ist_kein_leerlauf(self):
        b = self.paket("Danach", agent="CC2", bogen=self.m)
        kern.aufgabe_status(self.con, self.pid, "CC2", b, "start")
        kern.aufgabe_status(self.con, self.pid, "CC2", b, "wartet", auf=f"A{self.a}")
        self.assertNotIn(b, [x["id"] for x in self.lage()["offen"]])
        self.lauf_status("fertig")                                                    # Lauf vorbei: beide sind wieder offen
        self.assertEqual(sorted(x["id"] for x in self.lage()["offen"]), sorted([self.a, b]))

    def test_nachfolger_mit_weiterem_grund_bleibt_offen(self):
        anderes = self.paket("Fremd", agent="CC1", bogen=self.m)
        b = self.paket("Danach", agent="CC2", bogen=self.m)
        kern.aufgabe_status(self.con, self.pid, "CC2", b, "start")
        kern.aufgabe_status(self.con, self.pid, "CC2", b, "wartet", auf=f"A{self.a},A{anderes}")
        self.assertIn(b, [x["id"] for x in self.lage()["offen"]])

    def test_eine_abfrage_fuer_alle_laufenden_laeufe(self):
        n = []
        self.con.set_trace_callback(n.append)
        self.lage()
        self.con.set_trace_callback(None)
        self.assertEqual(sum(1 for q in n if "JOIN lauf" in q), 1)


if __name__ == "__main__":
    import unittest
    unittest.main()
