"""A2975 (13.12., #48122, #48401): Die Meldung „Leerlauf: X hat nichts zu tun“ nennt nur, was wirklich startbar ist – dieselbe
Auswahl wie beim Verteilen (verteilen.kandidaten: Vorgänger, Wartegrund, Haltepunkt). Ohne Startbares keine Meldung an den Lead (der
Agent wartet zu Recht); die Ruhephase gilt trotzdem als gemerkt (leerlauf_weckruf), damit die Meldung nicht später doch kommt."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
from tests import gleich_schalter
import glob
import inspect
import os
import re
import tempfile
import time
import unittest

from amw import db, kern, wartegrund


def utc(sek):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(sek))


class LeerWeckrufStartbar(unittest.TestCase):
    def setUp(self):
        self.ordner = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.ordner.cleanup)
        self.con = db.anlegen(os.path.join(self.ordner.name, "t.db"))
        self.addCleanup(self.con.close)
        with db.schreiben(self.con):
            self.pid = db.einfuegen(self.con, "projekt", name="P", angelegt_utc=db.jetzt())
        for k, r in (("TL", "lead"), ("CC1", None), ("CC2", None)):
            kern.agent_neu(self.con, self.pid, k, rolle=r)
        kern.projekt_einstellen(self.con, self.pid, "TL", co_entwickler="CC1")
        self.laeuft = kern.aufgabe_neu(self.con, self.pid, "TL", "Läuft noch bei CC1", agent="CC1")
        kern.aufgabe_status(self.con, self.pid, "CC1", self.laeuft, "start")
        self.jetzt = time.time()
        with db.schreiben(self.con):
            self.cc2 = self.con.execute("SELECT id FROM agent WHERE kennung = 'CC2'").fetchone()[0]
            db.einfuegen(self.con, "sitzung", agent_id=self.cc2, gestartet_utc=utc(self.jetzt - 7200), schluessel_datei="x.key",
                         ereignis="frei", ereignis_utc=utc(self.jetzt - 12 * 60))
            self.bogen = db.einfuegen(self.con, "bogen", projekt_id=self.pid, nr=7, titel="Stufe 1", status="aktiv", angelegt_von="TL",
                                      angelegt_utc=db.jetzt())

    def aufgabe(self, titel, nach=None):
        """Aufgabe ohne Bearbeiter im aktiven Meilenstein; nach: offener Vorgänger."""
        aid = kern.aufgabe_neu(self.con, self.pid, "TL", titel)
        with db.schreiben(self.con):
            self.con.execute("UPDATE aufgabe SET bogen_id = ? WHERE id = ?", (self.bogen, aid))
            if nach:
                self.con.execute("INSERT INTO abhaengigkeit (vor, nach, art) VALUES (?, ?, 'FS')", (nach, aid))
        return aid

    def weckrufe(self):
        return [(r["kurz"], r["text"]) for r in self.con.execute(
            "SELECT n.kurz, n.text FROM nachricht n JOIN empfang e ON e.nachricht_id = n.id WHERE n.von = 'AMW' AND e.agent = 'TL'"
            " AND n.kurz LIKE 'Leerlauf: % nichts zu tun'")]

    def gemerkt(self):
        return [r[0] for r in self.con.execute("SELECT text FROM plan_ereignis WHERE art = 'leerlauf_weckruf'")]

    def test_nur_offene_vorgaenger_keine_meldung(self):
        self.aufgabe("Wartet auf den Vorgänger", nach=self.laeuft)
        self.aufgabe("Auch dahinter", nach=self.laeuft)
        self.assertEqual(wartegrund.leerlauf(self.con, self.jetzt), [])
        self.assertEqual(self.weckrufe(), [])
        self.assertEqual(self.gemerkt(), [f"CC2:{utc(self.jetzt - 12 * 60)}"])                 # Ruhephase gemerkt
        self.assertEqual(wartegrund.leerlauf(self.con, self.jetzt + 3600), [])                # kommt nicht später doch
        self.assertEqual(self.weckrufe(), [])
        self.assertEqual(len(self.gemerkt()), 1)

    def test_eine_startbare_meldung_nennt_nur_sie(self):
        hinten = self.aufgabe("Wartet auf den Vorgänger", nach=self.laeuft)
        mensch = self.aufgabe("Wartet auf den Menschen")
        kern.frage_neu(self.con, self.pid, "TL", "entwickler", "Am Gerät bestätigt?", [("A", "ja"), ("B", "nein")], "A", "weil",
                       geprueft="keine Treffer", aufgabe_id=mensch)
        startbar = self.aufgabe("Liste schneller machen")
        gleich_schalter.passt_nicht(self.con, self.pid, "CC2", startbar)                # A3074: sonst teilt die AMW selbst zu (A2053)
        self.assertEqual(wartegrund.leerlauf(self.con, self.jetzt), ["Lead TL: Leerlauf: CC2 hat nichts zu tun"])
        (kurz, text), = self.weckrufe()
        self.assertIn(f"A{startbar} Liste schneller machen (M7)", text)
        for aid in (hinten, mensch, self.laeuft):
            self.assertNotRegex(text, rf"\bA{aid}\b")

    def test_aufrufer_per_grep(self):
        wurzel = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        aufrufe = []
        for pfad in sorted(glob.glob(os.path.join(wurzel, "amw", "**", "*.py"), recursive=True)):
            with open(pfad, encoding="utf-8") as f:
                for nr, zeile in enumerate(f, 1):
                    if re.search(r"\b_leer_weckruf\(", zeile) and not zeile.lstrip().startswith("def "):
                        aufrufe.append((os.path.relpath(pfad, wurzel).replace(os.sep, "/"), zeile.strip()))
        self.assertEqual(aufrufe, [("amw/wartegrund.py", "e = _leer_weckruf(con, pid, leer_an, leere)")])   # ein Weg (KR28)
        quelle = inspect.getsource(wartegrund._leer_weckruf)
        self.assertIn("verteilen.kandidaten(con, pid)", quelle)
        self.assertNotIn("freie_bogen_aufgaben", quelle)                                       # die alte Liste ist weg


if __name__ == "__main__":
    unittest.main()
