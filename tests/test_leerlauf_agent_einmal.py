"""A2990 (Marcel 13.12. 19:10, TL #48733): Der Leerlauf-Weckruf an einen Agenten kommt für dieselbe Arbeitsliste nur einmal. GW2 meldete
16:00 seinen Endstand und wurde danach alle 10 min mit „Leerlauf: … Arbeit liegt vor – A2785 [wartet] …“ geweckt – die Sperre galt nur
je Ruhephase, und der Weckruf selbst beginnt eine neue. Die Liste nannte p-Pakete, die der Arbeiter der AMW rechnet, nie der Agent.
(1) Gleiche Liste → kein zweiter Weckruf; erst eine geänderte Liste weckt wieder. (2) Endstand seit der letzten Zuteilung und nichts
gestartet → der Agent wird nicht geweckt, der Lead bekommt einmal die Meldung. (3) freie_arbeit nennt nur Startbares (wie
verteilen.kandidaten: kein p-Paket, kein Haltepunkt, kein offener Bündel-Vorgänger)."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import os
import tempfile
import time
import unittest

from amw import db, kern, wartegrund


def utc(sek):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(sek))


class LeerlaufAgentEinmal(unittest.TestCase):
    def setUp(self):
        self.ordner = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.ordner.cleanup)
        self.con = db.anlegen(os.path.join(self.ordner.name, "t.db"))
        self.addCleanup(self.con.close)
        with db.schreiben(self.con):
            self.pid = db.einfuegen(self.con, "projekt", name="P", angelegt_utc=db.jetzt())
        for k, r in (("TL", "lead"), ("CC2", None)):
            kern.agent_neu(self.con, self.pid, k, rolle=r)
        self.jetzt = time.time()
        with db.schreiben(self.con):
            self.cc2 = self.con.execute("SELECT id FROM agent WHERE kennung = 'CC2'").fetchone()[0]
            self.sitzung = db.einfuegen(self.con, "sitzung", agent_id=self.cc2, gestartet_utc=utc(self.jetzt - 7200),
                                        schluessel_datei="x.key", ereignis="frei", ereignis_utc=utc(self.jetzt - 12 * 60))
            self.bogen = db.einfuegen(self.con, "bogen", projekt_id=self.pid, nr=7, titel="Stufe 1", status="aktiv", angelegt_von="TL",
                                      angelegt_utc=db.jetzt())
            self.con.execute("DROP TRIGGER aufgabe_geaendert")   # nur im Test: die Zeit der Zuteilung steht fest, nicht die Uhrzeit

    def aufgabe(self, titel, p=False, zeit=None):
        """Wartende Aufgabe von CC2 ohne Grund im aktiven Meilenstein; p: ein p-Paket (rechnet der Arbeiter der AMW)."""
        aid = kern.aufgabe_neu(self.con, self.pid, "TL", titel, agent="CC2")
        with db.schreiben(self.con):
            self.con.execute("UPDATE aufgabe SET bogen_id = ?, status = 'wartet', geaendert_utc = ? WHERE id = ?",
                             (self.bogen, utc(zeit or self.jetzt - 3600), aid))
            if p:
                db.einfuegen(self.con, "paket", aufgabe_id=aid, art="p", geaendert_utc=db.jetzt())
        return aid

    def endstand(self, zeit):
        with db.schreiben(self.con):
            nid, _ = kern._posten(self.con, self.pid, "CC2", "TL", "antwort", "Endstand CC2: FERTIG, nichts offen")
            self.con.execute("UPDATE nachricht SET zeit_utc = ? WHERE id = ?", (utc(zeit), nid))

    def runde(self, t):
        """Dienst-Runde zur Zeit t; der Agent ist seit 12 min frei (nach jedem Weckruf beginnt eine neue Ruhephase)."""
        with db.schreiben(self.con):
            self.con.execute("UPDATE sitzung SET ereignis = 'frei', ereignis_utc = ? WHERE id = ?", (utc(t - 12 * 60), self.sitzung))
            self.con.execute("UPDATE empfang SET status = 'erledigt' WHERE agent = 'CC2'")
        return wartegrund.leerlauf(self.con, t)

    def weckrufe(self):
        return [r["kurz"] for r in self.con.execute(
            "SELECT n.kurz FROM nachricht n JOIN empfang e ON e.nachricht_id = n.id WHERE n.von = 'AMW' AND e.agent = 'CC2'"
            " AND n.kurz LIKE 'Leerlauf:%'")]

    def an_lead(self):
        return [r["kurz"] for r in self.con.execute(
            "SELECT n.kurz FROM nachricht n JOIN empfang e ON e.nachricht_id = n.id WHERE n.von = 'AMW' AND e.agent = 'TL'"
            " AND n.kurz LIKE 'Leerlauf:%'")]

    def test_endstand_und_nur_wartende_kein_weckruf_in_30_min(self):
        self.aufgabe("Traumtext je Bewohner", p=True)
        self.aufgabe("Traumblitz-Quelle", p=True)
        self.endstand(self.jetzt - 15 * 60)
        for i in range(3):
            self.runde(self.jetzt + i * 600)
        self.assertEqual(self.weckrufe(), [])

    def test_p_paket_ist_keine_freie_arbeit(self):
        self.aufgabe("Rechnet der Arbeiter", p=True)
        selbst = self.aufgabe("Baut CC2 selbst")
        self.assertEqual([a["id"] for a in wartegrund.freie_arbeit(self.con, self.pid, "CC2")], [selbst])

    def test_gleiche_liste_einmal_geaenderte_genau_einmal_mehr(self):
        self.aufgabe("Liste schneller machen")
        for i in range(3):
            self.runde(self.jetzt + i * 600)
        self.assertEqual(len(self.weckrufe()), 1)
        self.aufgabe("Neu zugeteilt", zeit=self.jetzt + 1500)
        for i in range(3, 6):
            self.runde(self.jetzt + i * 600)
        self.assertEqual(len(self.weckrufe()), 2)

    def test_endstand_mit_startbarer_arbeit_lead_einmal(self):
        self.aufgabe("Liegt noch da")
        self.endstand(self.jetzt - 15 * 60)
        for i in range(3):
            self.runde(self.jetzt + i * 600)
        self.assertEqual(self.weckrufe(), [])
        lead = self.an_lead()
        self.assertEqual(len(lead), 1, lead)
        self.assertIn("CC2", lead[0])
        self.aufgabe("Danach zugeteilt", zeit=self.jetzt + 1500)                               # neue Zuteilung nach dem Endstand
        self.runde(self.jetzt + 1800)
        self.assertEqual(len(self.weckrufe()), 1)


if __name__ == "__main__":
    unittest.main()
