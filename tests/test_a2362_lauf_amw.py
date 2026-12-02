"""A2362 (TH179 Fassung 3, nur Datenteil): Läufe, die die AMW selbst angelegt hat (Bündel-Gesamtlauf, Teilungslauf, Sprachprüfung …),
tragen das Merkmal „von der AMW angelegt“; die Zeile des Agenten zählt sie nicht als seine Tätigkeit; wartet er auf so einen Lauf
(er steht unter seinem Namen und läuft oder wartet in der Schlange), zeigt sie „wartet auf Lauf L…“. Anlass: unter CCamwTL stand
„A2217 …“, während die AMW den Gesamtlauf L4915 des Bündels gestartet hatte und der Lead nur auf das Ergebnis wartete."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import json
import os
import tempfile
import unittest

from amw import betrieb, db, gerade, kern, leitstand_daten
from tests.test_gerade import vor
from tests.test_rechner_schlange import Grund as Schlange


class Anzeige(unittest.TestCase):
    def setUp(self):                                                                     # wie test_gerade.Gerade
        self.ordner = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.ordner.cleanup)
        self.con = db.anlegen(os.path.join(self.ordner.name, "amw.db"))
        self.addCleanup(self.con.close)
        with db.schreiben(self.con):
            self.pid = db.einfuegen(self.con, "projekt", name="P", angelegt_utc=db.jetzt())
        kern.agent_neu(self.con, self.pid, "TL", rolle="lead")
        kern.agent_neu(self.con, self.pid, "CC1")
        gid = self.con.execute("SELECT id FROM agent WHERE kennung = 'CC1'").fetchone()[0]
        with db.schreiben(self.con):
            self.sid = db.einfuegen(self.con, "sitzung", agent_id=gid, claude_sitzung="s1", gestartet_utc=vor(90), letzter_puls_utc=vor(1))

    def aufgabe(self, titel):
        aid = kern.aufgabe_neu(self.con, self.pid, "TL", titel, agent="CC1")
        with db.schreiben(self.con):
            self.con.execute("UPDATE aufgabe SET status = 'laeuft', begonnen_utc = ? WHERE id = ?", (vor(20), aid))
        return aid

    def lauf(self, beschreibung):
        with db.schreiben(self.con):
            return db.einfuegen(self.con, "lauf", projekt_id=self.pid, agent="CC1", beschreibung=beschreibung, status="laeuft",
                                angemeldet_utc=vor(8), start_utc=vor(7))

    def angabe(self, text, minuten):
        with db.schreiben(self.con):
            self.con.execute("UPDATE sitzung SET taetigkeit = ?, taetigkeit_utc = ? WHERE id = ?", (text, vor(minuten), self.sid))

    def g(self):
        return gerade.ableiten(self.con, self.pid, "CC1")

    def lauf_der_amw(self, status="laeuft", aid=None, beschreibung="Gesamtlauf Bündel 1.211.1"):
        with db.schreiben(self.con):
            t = vor(10)
            lid = db.einfuegen(self.con, "lauf", projekt_id=self.pid, agent="CC1", beschreibung=beschreibung, status=status,
                               angemeldet_utc=t, start_utc=vor(9) if status == "laeuft" else None, aufgabe_id=aid)
            db.einfuegen(self.con, "plan_ereignis", projekt_id=self.pid, zeit_utc=t, von="AMW", art=betrieb.SELBST,
                         text=json.dumps({"lauf": lid}))           # wie betrieb.lauf_start(selbst=True)
        return lid

    def test_lauf_der_amw_ist_nicht_seine_taetigkeit(self):
        a = self.aufgabe("Eigene Arbeit")
        b = kern.aufgabe_neu(self.con, self.pid, "TL", "Bündel", agent="CC1")
        self.lauf_der_amw(aid=b)
        g = self.g()
        self.assertEqual((g["quelle"], g["aufgabe"], g["text"]), ("aufgabe", a, f"A{a} · Eigene Arbeit"))   # nicht „A{b} … – L… läuft“

    def test_wartet_auf_lauf_der_amw(self):
        for status in ("angemeldet", "laeuft"):
            with self.subTest(status=status):
                lid = self.lauf_der_amw(status=status)
                g = self.g()
                self.assertEqual((g["quelle"], g["aufgabe"]), ("lauf_amw", None))
                self.assertEqual(g["text"], f"wartet auf Lauf L{lid}: Gesamtlauf Bündel 1.211.1")
                self.assertIn("Lauf der AMW", gerade.zeile(g) or "")
                with db.schreiben(self.con):
                    self.con.execute("UPDATE lauf SET status = 'fertig' WHERE id = ?", (lid,))
        self.assertIsNone(self.g())                                                      # fertig: wartet nicht mehr

    def test_eigener_lauf_bleibt_seine_taetigkeit(self):
        self.lauf_der_amw()
        lid = self.lauf(beschreibung="Teil-Lauf")
        g = self.g()
        self.assertEqual((g["quelle"], g["text"]), ("lauf", f"L{lid} läuft: Teil-Lauf"))

    def test_angabe_mit_lauf_der_amw_faellt_weg(self):
        lid = self.lauf_der_amw()
        self.angabe(f"L{lid} Gesamtlauf Bündel", 1)                                      # so setzte sie der Laufstart bisher
        g = self.g()
        self.assertEqual(g["quelle"], "lauf_amw")
        self.assertIsNone(g["ergaenzung"])
        a = self.aufgabe("Eigene Arbeit")
        self.assertEqual((self.g()["quelle"], self.g()["aufgabe"], self.g()["ergaenzung"]), ("aufgabe", a, None))


class Merkmal(Schlange):
    def taetigkeit(self, agent):
        return self.con.execute("SELECT s.taetigkeit FROM sitzung s JOIN agent g ON g.id = s.agent_id WHERE g.projekt_id = ?"
                                " AND g.kennung = ?", (self.p["Eins"], agent)).fetchone()[0]

    def test_merkmal_und_keine_taetigkeit(self):
        s = self.start("Eins", "A", "Sprachprüfung P1 (pyright, A2004, automatisch)", schwer=False, selbst=True, ohne_klon=True)
        n = self.start("Eins", "B", "Teil-Lauf", schwer=False)
        self.assertEqual((betrieb.von_amw(self.con, s), betrieb.von_amw(self.con, n)), (True, False))
        self.assertIsNone(self.taetigkeit("A"))                                          # die AMW rechnet nicht im Namen des Agenten
        self.assertTrue(self.taetigkeit("B").startswith(f"L{n} "))                       # eigener Lauf wie bisher
        ja = {r[0]: r[1] for r in self.con.execute(f"SELECT l.id, {betrieb.VON_AMW_SQL} FROM lauf l")}
        self.assertEqual((ja[s], ja[n]), (1, 0))

    def test_leitstand_traegt_das_merkmal(self):
        s = self.start("Eins", "A", "Gesamtlauf Bündel", schwer=False, selbst=True, ohne_klon=True)
        n = self.start("Eins", "B", "Teil-Lauf", schwer=False)
        with db.schreiben(self.con):
            self.con.execute("UPDATE lauf SET status = 'laeuft', start_utc = angemeldet_utc")
        laeufe = {x["nummer"]: x for x in leitstand_daten.daten(self.con, self.p["Eins"])["jetzt"] if x["art"] == "lauf"}
        self.assertEqual((laeufe[f"L{s}"]["von_amw"], laeufe[f"L{n}"]["von_amw"]), (True, False))


if __name__ == "__main__":
    unittest.main()
