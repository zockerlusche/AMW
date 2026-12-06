"""A2592 (Befund aus A2590, Meldung #42230): Weckrufe der AMW zu fertigen oder verworfenen Paketen schließt die AMW selbst. Beim Ende
eines Pakets tut das seit A2172 paketende; den Altbestand (271 Weckrufe aus der Zeit davor) räumt ein einmaliger Nachlauf je Projekt
mit derselben Regel – nur Nachrichten der AMW, nie die von Agenten oder dem Menschen; Sammel-Einträge erst mit dem letzten Paket."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import os
import tempfile
import unittest

from amw import db, kern


class WeckrufZu(unittest.TestCase):
    def setUp(self):
        self.ordner = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.ordner.cleanup)
        self.con = db.anlegen(os.path.join(self.ordner.name, "t.db"))
        self.addCleanup(self.con.close)
        with db.schreiben(self.con):
            self.pid = db.einfuegen(self.con, "projekt", name="P", angelegt_utc=db.jetzt())
        kern.agent_neu(self.con, self.pid, "TL", rolle="lead")
        kern.agent_neu(self.con, self.pid, "CC1")
        self.alt = kern.aufgabe_neu(self.con, self.pid, "TL", "Lange fertig", "CC1")
        self.weg = kern.aufgabe_neu(self.con, self.pid, "TL", "Verworfen", "CC1")
        self.offen = kern.aufgabe_neu(self.con, self.pid, "TL", "Noch offen", "CC1")

    def post(self, von, an, aid, kurz=None):
        with db.schreiben(self.con):
            return kern._posten(self.con, self.pid, von, an, "info", kurz or f"A{aid}: alle Gründe erledigt – weiter", aufgabe_id=aid)[0]

    def altbestand(self, aid, status):
        """Wie vor A2172: Status direkt gesetzt, ohne paketende – die Weckrufe bleiben offen."""
        with db.schreiben(self.con):
            self.con.execute("UPDATE aufgabe SET status = ?, beleg = 'abc1234', fertig_utc = ? WHERE id = ?", (status, db.jetzt(), aid))

    def status(self, nid, an="CC1"):
        r = self.con.execute("SELECT status, bemerkung FROM empfang WHERE nachricht_id = ? AND agent = ?", (nid, an)).fetchone()
        return (r["status"], r["bemerkung"])

    def test_nachlauf_schliesst_den_altbestand_einmal(self):
        amw_alt, amw_weg, amw_offen = self.post("AMW", "CC1", self.alt), self.post("AMW", "CC1", self.weg), self.post("AMW", "CC1", self.offen)
        vom_lead = self.post("TL", "CC1", self.alt, "Bitte noch die Hilfe")                      # nie die Nachricht eines Agenten
        sammel = self.post("AMW", "TL", None, f"A{self.alt}, A{self.offen} freigabereif")         # Sammel-Eintrag: erst mit dem letzten
        self.altbestand(self.alt, "fertig")
        self.altbestand(self.weg, "verworfen")
        self.assertEqual(kern.bezuege_erledigen(self.con), [(f"Nachlauf P{self.pid}", "2 Weckrufe zu fertigen oder verworfenen Paketen")])
        self.assertEqual(self.status(amw_alt), ("erledigt", f"von der AMW geschlossen: A{self.alt} fertig (Nachlauf)"))
        self.assertEqual(self.status(amw_weg), ("erledigt", f"von der AMW geschlossen: A{self.weg} verworfen (Nachlauf)"))
        self.assertEqual(self.status(amw_offen)[0], "offen")                                       # Paket offen
        self.assertEqual(self.status(vom_lead)[0], "offen")
        self.assertEqual(self.status(sammel, "TL")[0], "offen")
        neu = self.post("AMW", "CC1", self.alt, "A{}: zurückgerollt".format(self.alt))             # nach dem Nachlauf: bleibt offen
        self.assertEqual(kern.bezuege_erledigen(self.con), [])                                    # einmal je Projekt
        self.assertEqual(self.status(neu)[0], "offen")
        self.assertEqual(self.con.execute("SELECT text FROM plan_ereignis WHERE art = ?", (kern.WECKRUFE_NACHLAUF,)).fetchall()[0][0],
                         "2 Weckrufe zu fertigen oder verworfenen Paketen geschlossen")

    def test_ohne_altbestand_nur_der_merker(self):
        self.post("AMW", "CC1", self.offen)
        self.assertEqual(kern.bezuege_erledigen(self.con), [])
        self.assertEqual(kern.weckrufe_nachlauf(self.con), [])                                    # schon gelaufen
        self.assertEqual(self.con.execute("SELECT count(*) FROM plan_ereignis WHERE art = ?", (kern.WECKRUFE_NACHLAUF,)).fetchone()[0], 1)

    def test_beim_ende_schliesst_paketende_wie_bisher(self):
        nid = self.post("AMW", "CC1", self.alt)
        kern.aufgabe_status(self.con, self.pid, "TL", self.alt, "fertig", beleg="abc1234")
        self.assertEqual(self.status(nid)[0], "erledigt")


if __name__ == "__main__":
    unittest.main()
