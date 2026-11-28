"""A2195: Fragen der AMW (Planer) lassen sich beantworten. Vorher brach `frage antworten` ab („Agent „AMW“ gibt es im Projekt
nicht“), weil die Antwort den Fragesteller benachrichtigen wollte – hier die AMW selbst. Jetzt: keine Nachricht an „AMW“, die Antwort
steht bei der Frage, der Planer liest sie beim nächsten Feinplan (hinweise.md), der Lead bekommt sie als Info."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import os
import tempfile
import unittest
from unittest import mock

from amw import db, feinplanung, kern, planung


class FrageVonAmw(unittest.TestCase):
    def setUp(self):
        self.ordner = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.ordner.cleanup)
        u = mock.patch.dict(os.environ, {"AMW_DB": os.path.join(self.ordner.name, "amw.db")})
        u.start()
        self.addCleanup(u.stop)
        self.con = db.anlegen(os.environ["AMW_DB"])
        self.addCleanup(self.con.close)
        with db.schreiben(self.con):
            self.pid = db.einfuegen(self.con, "projekt", name="P", angelegt_utc=db.jetzt())
        kern.agent_neu(self.con, self.pid, "TL", rolle="lead")
        kern.agent_neu(self.con, self.pid, "TL2", rolle="lead")
        kern.agent_neu(self.con, self.pid, "CC1")
        self.m1 = planung.bogen_neu(self.con, self.pid, "TL", "Anmelden", abnahme="Vorführung")
        self.m2 = planung.bogen_neu(self.con, self.pid, "TL", "Sicherung", abnahme="Bericht")
        self.nr1, self.nr2 = (self.con.execute("SELECT nr FROM bogen WHERE id = ?", (b,)).fetchone()[0] for b in (self.m1, self.m2))

    def frage(self, kurz, an="tl"):
        return kern.frage_neu(self.con, self.pid, "AMW", an, kurz, [("A", "ja, beides"), ("B", "nein")], empfehlung="A",
                              grund="weil", pruefen=False)

    def info(self, an):
        return [r[0] for r in self.con.execute("SELECT n.kurz FROM nachricht n JOIN empfang e ON e.nachricht_id = n.id"
                                               " WHERE e.agent = ? ORDER BY n.id", (an,))]

    def test_lead_beantwortet_planer_frage(self):
        fid = self.frage(f"Feinplan M{self.nr1}: P4 auch für den Feinplaner?")
        self.assertEqual(kern.frage_antworten(self.con, self.pid, fid, "option", "A", "cli", von="TL"), "beantwortet")
        f = self.con.execute("SELECT status, antwort FROM frage WHERE id = ?", (fid,)).fetchone()
        self.assertEqual(tuple(f), ("beantwortet", "A"))
        a = kern.antworten_an_amw(self.con, self.pid)
        self.assertEqual([(x["id"], x["antwort"], x["von"]) for x in a], [(fid, "A) ja, beides", "TL")])
        self.assertEqual(self.info("AMW"), [])                                      # keine Nachricht an die AMW
        self.assertTrue(any(f"hat F{fid} der AMW beantwortet" in k for k in self.info("TL2")))   # der andere Lead als Info
        self.assertFalse(any(f"hat F{fid} der AMW beantwortet" in k for k in self.info("TL")))   # wer antwortet: keine Info von sich

    def test_mensch_beantwortet_frage_der_amw(self):
        fid = self.frage("Kommst du voran?", an="entwickler")
        self.assertEqual(kern.frage_antworten(self.con, self.pid, fid, "text", "ja, gleich fertig", "seite"), "beantwortet")
        self.assertTrue(any(f"hat F{fid} der AMW beantwortet" in k for k in self.info("TL")))
        self.assertEqual(self.info("AMW"), [])

    def test_rueckfrage_bleibt_offen(self):
        fid = self.frage(f"Feinplan M{self.nr1}: was genau?")
        self.assertEqual(kern.frage_antworten(self.con, self.pid, fid, "rueckfrage", "welcher Teil?", "cli", von="TL"), "offen")
        self.assertEqual(kern.antworten_an_amw(self.con, self.pid), [])

    def test_planer_liest_die_antwort_beim_naechsten_feinplan(self):
        f1 = self.frage(f"Feinplan M{self.nr1}: P4 auch für den Feinplaner?")
        f2 = self.frage(f"Feinplan M{self.nr2}: Schema freigeben?")
        f3 = self.frage(f"Feinplan M{self.nr1}0: anderer Meilenstein mit ähnlicher Nummer?")
        for fid in (f1, f2, f3):
            kern.frage_antworten(self.con, self.pid, fid, "option", "A", "cli", von="TL")
        ordner = os.path.join(self.ordner.name, "plan")
        os.makedirs(ordner)
        feinplanung._dateien(self.con, self.pid, feinplanung._zeilen(self.con, self.pid, [self.m1]), "mein Hinweis", ordner)
        with open(os.path.join(ordner, "hinweise.md"), encoding="utf-8") as d:
            text = d.read()
        self.assertIn("mein Hinweis", text)
        self.assertIn(f"F{f1} ", text)
        self.assertIn("A) ja, beides", text)
        self.assertNotIn(f"F{f2} ", text)                                           # anderer Meilenstein
        self.assertNotIn(f"F{f3} ", text)

    def test_ohne_antworten_bleibt_hinweise_wie_bisher(self):
        ordner = os.path.join(self.ordner.name, "plan")
        os.makedirs(ordner)
        feinplanung._dateien(self.con, self.pid, feinplanung._zeilen(self.con, self.pid, [self.m1]), None, ordner)
        with open(os.path.join(ordner, "hinweise.md"), encoding="utf-8") as d:
            self.assertEqual(d.read(), "# Hinweise des Menschen\n\n(keine)\n")

    def test_frage_eines_agenten_weckt_ihn_wie_bisher(self):
        fid = kern.frage_neu(self.con, self.pid, "CC1", "tl", "Darf ich?", [("A", "ja")], "A", "g", pruefen=False)
        kern.frage_antworten(self.con, self.pid, fid, "option", "A", "cli", von="TL")
        self.assertTrue(any(k.startswith(f"Antwort zu F{fid}") for k in self.info("CC1")))


if __name__ == "__main__":
    unittest.main()
