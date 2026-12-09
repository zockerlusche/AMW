"""A2590 (TH163 Endzustand, Nacharbeit M23): Reste älter als 24 h meldet die AMW dem Lead – alle Arten, nicht nur Prüfbitten.
Ein Rest ist ein offener Eintrag der AMW, dessen Anlass seit über 24 h erledigt ist: Prüfbitte (seit über 24 h offen), Wartegrund und
Weckruf der AMW zu einem Paket, das seit über 24 h fertig oder verworfen ist. Gesammelt in einer Meldung (Art, Paket, Alter), jeder Rest
nur einmal, die Meldung schließt sich, sobald ihre Reste zu sind. Feste Uhr."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import os
import tempfile
import time
import unittest

from amw import betrieb, db, kern, wartegrund

JETZT = 1_800_000_000.0


def iso(stunden_vorher):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(JETZT - stunden_vorher * 3600))


class Reste(unittest.TestCase):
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
        self.frisch = kern.aufgabe_neu(self.con, self.pid, "TL", "Eben fertig", "CC1")
        self.offen = kern.aufgabe_neu(self.con, self.pid, "TL", "Noch offen", "CC1")

    def fertig(self, aid, stunden, status="fertig"):
        with db.schreiben(self.con):
            self.con.execute("UPDATE aufgabe SET status = ?, beleg = 'abc1234', fertig_utc = ? WHERE id = ?", (status, iso(stunden), aid))

    def bitte(self, aid, stunden):
        with db.schreiben(self.con):
            return db.einfuegen(self.con, "pruefung", projekt_id=self.pid, aufgabe_id=aid, zweig=f"a{aid}", sha="1" * 40, bauer="CC1",
                                pruefer="TL", angefragt_utc=iso(stunden))

    def grund(self, aid, bezug="Monitor: Probe"):            # A2725: einen Grund „Entwickler“ nimmt die AMW nicht mehr an
        with db.schreiben(self.con):
            wartegrund.anlegen(self.con, self.pid, "CC1", aid, bezug)
        return self.con.execute("SELECT max(id) FROM wartegrund WHERE aufgabe_id = ?", (aid,)).fetchone()[0]

    def weckruf(self, aid, an="CC1"):
        with db.schreiben(self.con):
            return kern._posten(self.con, self.pid, "AMW", an, "info", f"A{aid}: etwas zu tun", aufgabe_id=aid)[0]

    def meldungen(self):
        return self.con.execute("SELECT n.id, n.kurz, n.text, e.status FROM nachricht n JOIN empfang e ON e.nachricht_id = n.id"
                                " WHERE e.agent = 'TL' AND n.kurz LIKE 'Reste älter als%' ORDER BY n.id").fetchall()

    def test_unter_und_ueber_24_h_und_alle_arten(self):
        p_alt, p_neu = self.bitte(self.offen, 25), self.bitte(self.offen, 2)
        w_alt, w_frisch = self.grund(self.alt), self.grund(self.frisch)
        self.grund(self.offen)
        n_alt, n_frisch, n_offen = self.weckruf(self.alt), self.weckruf(self.frisch), self.weckruf(self.offen)
        self.fertig(self.alt, 30)
        self.fertig(self.frisch, 3, "verworfen")
        aus = betrieb.reste_alt(self.con, self.pid, JETZT)
        self.assertEqual(sorted(aus), sorted([f"P{p_alt} seit über 24 h offen", f"W{w_alt} seit über 24 h offen",
                                              f"N{n_alt}:CC1 seit über 24 h offen"]))
        (nid, kurz, text, status), = self.meldungen()
        self.assertEqual((kurz, status), ("Reste älter als 24 h: 1 Prüfbitte, 1 Wartegrund, 1 Weckruf", "offen"))
        self.assertIn(f"P{p_alt} a{self.offen}@11111111 · CC1 → TL · A{self.offen} · seit", text)
        self.assertIn(f"Wartegrund monitor Monitor: Probe (A{self.alt} fertig) · A{self.alt} · seit {iso(30)[:16].replace('T', ' ')} UTC (30 h)", text)
        self.assertIn(f"#{n_alt} an CC1: A{self.alt}: etwas zu tun (A{self.alt} fertig)", text)
        for nicht in (f"P{p_neu} ", f"W{w_frisch}", f"#{n_frisch} ", f"#{n_offen} "):                 # Anlass offen oder jünger
            self.assertNotIn(nicht, text)
        self.assertNotIn(f"Monitor: Probe (A{self.offen}", text)

    def test_kein_doppel_auch_nicht_altbestand_aus_a2169(self):
        p1, p2 = self.bitte(self.offen, 30), self.bitte(self.offen, 26)
        with db.schreiben(self.con):                                                                    # vor A2590 schon gemeldet
            db.einfuegen(self.con, "plan_ereignis", projekt_id=self.pid, zeit_utc=db.jetzt(), von="AMW", art=betrieb.ALT_ART, text=f"P{p1}")
        self.assertEqual(betrieb.reste_alt(self.con, self.pid, JETZT), [f"P{p2} seit über 24 h offen"])
        self.assertEqual(betrieb.reste_alt(self.con, self.pid, JETZT + 3600), [])
        self.assertEqual(len(self.meldungen()), 1)

    def test_meldung_schliesst_sich_wenn_alle_reste_zu_sind(self):
        p1 = self.bitte(self.offen, 30)
        n1 = self.weckruf(self.alt)
        self.fertig(self.alt, 48)
        betrieb.reste_alt(self.con, self.pid, JETZT)
        betrieb.pruefung_ergebnis(self.con, self.pid, "TL", p1, "gruen")
        self.assertEqual(betrieb.reste_alt(self.con, self.pid, JETZT), [])                             # Weckruf noch offen
        self.assertEqual(self.meldungen()[0]["status"], "offen")
        kern.erledigt(self.con, self.pid, "CC1", [n1])
        self.assertEqual(betrieb.reste_alt(self.con, self.pid, JETZT), [f"Rest-Meldung #{self.meldungen()[0]['id']} geschlossen"])
        self.assertEqual(self.meldungen()[0]["status"], "erledigt")

    def test_ohne_lead_nichts(self):
        with db.schreiben(self.con):
            self.con.execute("UPDATE agent SET rolle = 'coder' WHERE kennung = 'TL'")
        self.bitte(self.offen, 30)
        self.assertEqual(betrieb.reste_alt(self.con, self.pid, JETZT), [])

    def test_viele_reste_eine_meldung_gekuerzt(self):
        for _ in range(betrieb.REST_ZEILEN + 5):
            self.weckruf(self.alt)
        self.fertig(self.alt, 40)
        self.assertEqual(len(betrieb.reste_alt(self.con, self.pid, JETZT)), betrieb.REST_ZEILEN + 5)
        (_n, kurz, text, _s), = self.meldungen()
        self.assertEqual(kurz, f"Reste älter als 24 h: {betrieb.REST_ZEILEN + 5} Weckrufe")
        self.assertIn("… und 5 weitere", text)


if __name__ == "__main__":
    unittest.main()
