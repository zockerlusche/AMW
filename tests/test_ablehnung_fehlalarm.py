"""A2973: Antwort auf die Nachfrage und Erklärungen des Leads nicht als Ablehnung werten (#47149, #48042, #48045).
1. Eine Antwort auf die Nachfrage der AMW zu einer Ablehnung ist nie eine Ablehnung (keine Schleife Nachfrage → Antwort → Ablehnung).
2. Nennt der Absender einen Weg, den der Berechtigte schon hat – eine offene Frage an den Menschen mit demselben Bezug oder eine offene
   F<nr> im Text –, ist es keine Ablehnung.
3. Sonst bleibt es eine Ablehnung mit Warnung."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import os
import tempfile
import unittest
from unittest import mock

from amw import ablehnung, db, kern, ueberwachung


class Fehlalarm(unittest.TestCase):
    def setUp(self):
        self.ordner = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.ordner.cleanup)
        u = mock.patch.dict(os.environ, {"LOCALAPPDATA": self.ordner.name})
        u.start()
        self.addCleanup(u.stop)
        self.con = db.anlegen(os.path.join(self.ordner.name, "amw.db"))
        self.addCleanup(self.con.close)
        with db.schreiben(self.con):
            self.pid = db.einfuegen(self.con, "projekt", name="P", angelegt_utc=db.jetzt())
        kern.agent_neu(self.con, self.pid, "TL", rolle="lead")
        kern.agent_neu(self.con, self.pid, "PR")
        kern.agent_neu(self.con, self.pid, "CC1")
        self.aid = kern.aufgabe_neu(self.con, self.pid, "TL", "Etwas", "CC1")

    def art(self, nid):
        return self.con.execute("SELECT art FROM nachricht WHERE id = ?", (nid,)).fetchone()[0]

    def warnungen(self):
        return [w for w in ueberwachung.warnungen(self.con, self.pid) if w["art"] == "abgelehnt"]

    def frage_an_mensch(self, status="offen", aufgabe_id=None):
        with db.schreiben(self.con):
            return db.einfuegen(self.con, "frage", projekt_id=self.pid, an="entwickler", von="TL", zeit_utc=db.jetzt(),
                                kurz="Neustart der vier?", aufgabe_id=aufgabe_id, status=status)

    def test_antwort_auf_die_nachfrage_ist_keine_ablehnung(self):
        auf, _ = kern.posten(self.con, self.pid, "PR", "TL", "auftrag", "Bitte die vier neu starten")
        nid, _ = kern.posten(self.con, self.pid, "TL", "PR", "info", "darf nur der Mensch", antwort_auf=auf)
        self.assertEqual(self.art(nid), "abgelehnt")
        nachfrage = self.con.execute("SELECT n.id FROM nachricht n JOIN empfang e ON e.nachricht_id = n.id"
                                     " WHERE n.von = 'AMW' AND e.agent = 'TL' AND n.art = 'frage'").fetchall()
        self.assertEqual(len(nachfrage), 1)
        nid2, _ = kern.posten(self.con, self.pid, "TL", "PR", "antwort", "Nichts schiefgelaufen – das darf nur der Mensch",
                              antwort_auf=nachfrage[0]["id"])
        self.assertEqual(self.art(nid2), "antwort")
        self.assertEqual(len(self.warnungen()), 1)                             # nur die erste, keine Schleife
        n = self.con.execute("SELECT count(*) FROM nachricht WHERE von = 'AMW' AND art = 'frage'").fetchone()[0]
        self.assertEqual(n, 1)                                                 # keine zweite Nachfrage
        g = self.con.execute("SELECT count(*) FROM plan_ereignis WHERE art = ?", (ablehnung.GRUND,)).fetchone()[0]
        self.assertEqual(g, 1)                                                 # der Grund steht weiter im Protokoll

    def test_erklaerung_mit_offener_frage_im_text_ist_keine_ablehnung(self):
        fid = self.frage_an_mensch()
        nid, _ = kern.posten(self.con, self.pid, "TL", "PR", "info", f"Neustart darf nur der Mensch – liegt bei ihm als F{fid}")
        self.assertEqual(self.art(nid), "info")
        self.assertEqual(self.warnungen(), [])

    def test_erklaerung_mit_offener_frage_am_bezug_ist_keine_ablehnung(self):
        fid = self.frage_an_mensch()
        nid, _ = kern.posten(self.con, self.pid, "TL", "PR", "info", "darf nur der Mensch", bezug=f"F{fid}")
        self.assertEqual(self.art(nid), "info")
        self.frage_an_mensch(aufgabe_id=self.aid)
        nid2, _ = kern.posten(self.con, self.pid, "CC1", "TL", "info", "darf ich nicht", bezug=f"A{self.aid}")
        self.assertEqual(self.art(nid2), "info")
        self.assertEqual(self.warnungen(), [])

    def test_beantwortete_frage_zaehlt_nicht(self):
        fid = self.frage_an_mensch(status="beantwortet")
        nid, _ = kern.posten(self.con, self.pid, "TL", "PR", "info", f"darf nur der Mensch, siehe F{fid}")
        self.assertEqual(self.art(nid), "abgelehnt")

    def test_echte_ablehnung_bleibt_warnung(self):
        auf, _ = kern.posten(self.con, self.pid, "TL", "CC1", "auftrag", "Bitte aufsetzen")
        nid, _ = kern.posten(self.con, self.pid, "CC1", "TL", "info", "Geht von mir nicht – darf ich nicht", antwort_auf=auf)
        self.assertEqual(self.art(nid), "abgelehnt")
        self.assertEqual([x["schluessel"] for x in self.warnungen()], [f"abgelehnt:{nid}"])
        kern.erledigt(self.con, self.pid, "TL", [nid])
        self.assertEqual(self.warnungen(), [])


if __name__ == "__main__":
    unittest.main()
