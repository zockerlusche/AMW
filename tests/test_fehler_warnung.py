"""A2853: Fehler-Warnung „Abbruch mit Fehler“ einmal je Sitzung und Fehlerart, nie an die betroffene Sitzung (Marcel 12.12., TL #46628)."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import os
import tempfile
import time
import unittest

from amw import db, kern, ueberwachung


class FehlerWarnung(unittest.TestCase):
    def setUp(self):
        self.ordner = tempfile.TemporaryDirectory()
        self.con = db.anlegen(os.path.join(self.ordner.name, "t.db"))
        with db.schreiben(self.con):
            self.pid = db.einfuegen(self.con, "projekt", name="P", angelegt_utc=db.jetzt())
        for k, r in (("TL", "lead"), ("CC1", None)):
            kern.agent_neu(self.con, self.pid, k, rolle=r)
        self.sitzung = {}
        for k in ("TL", "CC1"):
            aid = self.con.execute("SELECT id FROM agent WHERE kennung = ?", (k,)).fetchone()[0]
            with db.schreiben(self.con):
                self.sitzung[k] = db.einfuegen(self.con, "sitzung", agent_id=aid, gestartet_utc=db.jetzt())
        self.waechter = ueberwachung.Waechter(self.con)

    def tearDown(self):
        self.con.close()
        self.ordner.cleanup()

    def fehler(self, kennung, art, sek):
        """Ein Abbruch mit Fehler der Sitzung (wie der Hook StopFailure: ereignis, ereignis_text, ereignis_utc)."""
        t = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - 3600 + sek))
        with db.schreiben(self.con):
            self.con.execute("UPDATE sitzung SET ereignis = 'fehler', ereignis_text = ?, ereignis_utc = ? WHERE id = ?",
                             (art, t, self.sitzung[kennung]))

    def an(self, kennung):
        return [r[0] for r in self.con.execute(
            "SELECT n.kurz FROM nachricht n JOIN empfang e ON e.nachricht_id = n.id WHERE e.agent = ? AND n.kurz LIKE '%Abbruch mit Fehler%'"
            " ORDER BY n.id", (kennung,))]

    def test_zehn_rate_limit_ereignisse_eine_warnung(self):
        schluessel = set()
        for i in range(10):
            self.fehler("CC1", "rate_limit", i * 60)
            schluessel |= {w["schluessel"] for w in ueberwachung.warnungen(self.con, self.pid) if w["art"] == "fehler"}
            self.waechter.runde()
        self.assertEqual(schluessel, {f"fehler:{self.sitzung['CC1']}:rate_limit"})
        self.assertEqual(len(self.an("TL")), 1)
        self.assertEqual(self.an("CC1"), [])                     # nie an die betroffene Sitzung
        self.assertEqual(self.an(kern.ENTWICKLER), [])

    def test_andere_fehlerart_warnt_neu(self):
        self.fehler("CC1", "rate_limit", 0)
        self.waechter.runde()
        self.fehler("CC1", "server_error", 60)
        self.waechter.runde()
        self.fehler("CC1", "rate_limit", 120)
        self.waechter.runde()
        self.assertEqual(len(self.an("TL")), 2)

    def test_lead_im_fehler_an_den_menschen_nicht_an_sich(self):
        for i in range(5):
            self.fehler("TL", "rate_limit", i * 60)
            self.waechter.runde()
        self.assertEqual(self.an("TL"), [])
        self.assertEqual(len(self.an(kern.ENTWICKLER)), 1)
        w = [x for x in ueberwachung.warnungen(self.con, self.pid) if x["art"] == "fehler"]
        self.assertEqual([x["an"] for x in w], [kern.ENTWICKLER])

    def test_im_halt_an_den_menschen(self):
        with db.schreiben(self.con):
            db.einfuegen(self.con, "sperre", projekt_id=self.pid, art="halt", gilt_fuer="CC1", von="AMW",
                         text="Wochenlimit 96 % – Halt", seit_utc=db.jetzt())
        self.fehler("CC1", "rate_limit", 0)
        self.waechter.runde()
        self.assertEqual(self.an("TL"), [])
        self.assertEqual(self.an("CC1"), [])
        self.assertEqual(len(self.an(kern.ENTWICKLER)), 1)


if __name__ == "__main__":
    unittest.main()
