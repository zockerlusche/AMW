"""A2352 (TH163 ENDZUSTAND): eine Frist-Meldung der AMW an den Entwickler schließt die AMW selbst, sobald ihr Gegenstand weg ist –
alle genannten Gründe erledigt oder die Aufgabe wartet nicht mehr. Geprüft in der echten Dienst-Runde (wartegrund.leerlauf → fristen);
Meldungen an Agenten (Lead, Besitzer) bleiben unberührt."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner

from amw import db, kern, wartegrund
from tests import test_frage_push_wartegrund_frist as tf

E = kern.ENTWICKLER


class Schliesst(tf.Grund):
    def empfang(self, an):
        return self.con.execute("SELECT n.id, n.kurz, e.status, e.bemerkung FROM nachricht n JOIN empfang e ON e.nachricht_id = n.id"
                                " WHERE e.agent = ? AND n.kurz LIKE 'Frist abgelaufen%' ORDER BY n.id", (an,)).fetchall()

    def test_grund_geloest_meldung_geschlossen(self):
        fid = self.frage()
        self.warten(f"F{fid}")
        self.runde(25)
        self.assertEqual(len(self.frist_meldungen(E)), 1)                     # offen in „Für dich“
        self.runde(26)
        self.assertEqual(len(self.frist_meldungen(E)), 1)                     # Grund noch offen: bleibt
        kern.frage_antworten(self.con, self.pid, fid, "option", "A", "seite")
        aus = self.runde(27)
        self.assertEqual(self.frist_meldungen(E), [])
        self.assertTrue([t for t in aus if t.startswith("Frist-Meldung #")], aus)
        r = self.empfang(E)[0]
        self.assertEqual(r["status"], "erledigt")
        self.assertEqual(r["bemerkung"], f"geschlossen von AMW: {wartegrund.FRIST_GESCHLOSSEN}")
        self.assertTrue(self.con.execute("SELECT 1 FROM plan_ereignis WHERE art = 'info_geschlossen' AND von = 'AMW' AND text LIKE ?",
                                         (f"#{r['id']} %",)).fetchone())
        self.assertEqual(len(self.frist_meldungen("TL")), 1)                  # Meldung an den Lead (Agent) bleibt unberührt

    def test_sammelmeldung_erst_wenn_alle_weg(self):
        f1, f2 = self.frage("Welche Farbe?"), self.frage("Welche Größe?")
        self.warten(f"F{f1},F{f2}")
        self.runde(25)
        self.assertEqual(self.frist_meldungen(E), ["Frist abgelaufen: 2 Wartegründe"])
        kern.frage_antworten(self.con, self.pid, f1, "option", "A", "seite")
        self.runde(26)
        self.assertEqual(self.frist_meldungen(E), ["Frist abgelaufen: 2 Wartegründe"])   # einer gelöst: bleibt
        kern.frage_antworten(self.con, self.pid, f2, "option", "B", "seite")
        self.runde(27)
        self.assertEqual(self.frist_meldungen(E), [])                                     # beide gelöst: geschlossen
        self.assertEqual(self.frist_meldungen("TL"), ["Frist abgelaufen: 2 Wartegründe"])

    def test_aufgabe_wartet_nicht_mehr(self):
        self.warten("Entwickler")
        self.runde(25)
        self.assertEqual(len(self.frist_meldungen(E)), 1)
        with db.schreiben(self.con):                                          # läuft wieder, der Grund selbst steht noch offen
            self.con.execute("UPDATE aufgabe SET status = 'laeuft' WHERE id = ?", (self.a,))
        self.assertEqual(len(wartegrund.offene(self.con, self.a)), 1)
        self.runde(26)
        self.assertEqual(self.frist_meldungen(E), [])

    def test_bestand_alte_meldung_ohne_zeilen(self):
        """Bestand: eine offene Frist-Meldung im alten Wortlaut (nur aufgabe_id) schließt die erste Runde, wenn ihr Grund erledigt ist."""
        self.warten("Entwickler")
        g = wartegrund.offene(self.con, self.a)[0]
        with db.schreiben(self.con):
            db.einfuegen(self.con, "plan_ereignis", projekt_id=self.pid, zeit_utc=db.jetzt(), von="AMW", art=wartegrund.FRIST_ART,
                         aufgabe_id=self.a, text=str(g["id"]))
            kern._posten(self.con, self.pid, "AMW", E, "meldung", f"Frist abgelaufen: A{self.a} wartet auf Entwickler", "alter Text",
                         aufgabe_id=self.a)
        self.runde(1)
        self.assertEqual(len(self.frist_meldungen(E)), 1)                     # Grund offen: bleibt
        kern.aufgabe_status(self.con, self.pid, "CC1", self.a, "wartet", erledigt="Entwickler")
        self.runde(2)
        self.assertEqual(self.frist_meldungen(E), [])

    def test_meldung_an_agenten_bleibt(self):
        b = kern.aufgabe_neu(self.con, self.pid, "TL", "Liste bauen", agent="CC2")
        self.warten(f"A{b}")
        self.runde(25)
        kern.aufgabe_status(self.con, self.pid, "CC1", self.a, "wartet", erledigt=f"A{b}")
        self.runde(26)
        self.assertEqual(len(self.frist_meldungen("CC2")), 1)
        self.assertEqual(len(self.frist_meldungen("TL")), 1)


if __name__ == "__main__":
    import unittest
    unittest.main()
