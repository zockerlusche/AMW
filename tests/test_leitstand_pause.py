"""A2190 (TH164 „Rückmeldung je Agent, bis alle stehen“, Marcel W2499): ist eine Pause aktiv, zeigt der Leitstand je Agent,
Headless-Paket und Lauf, wo er steht – „steht“ oder „beendet noch: L…/A…“ –, bis alle stehen; dann „Pause: alle stehen“.
Oben im Pause-Kopf und auf der Agenten-Kachel, Daten nur aus pause.zustand (/api/pause). Ohne Pause ändert sich nichts."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import os
import tempfile
import unittest
from unittest import mock

from amw import db, kern, pause
from tests.rundgang import Rundgang


def lauf(con, pid, agent, beschreibung, status="laeuft"):
    with db.schreiben(con):
        return db.einfuegen(con, "lauf", projekt_id=pid, agent=agent, beschreibung=beschreibung, status=status,
                            angemeldet_utc=db.jetzt(), start_utc=db.jetzt() if status == "laeuft" else None)


class Daten(unittest.TestCase):
    def setUp(self):
        self.ordner = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.ordner.cleanup)
        u = mock.patch.dict(os.environ, {"AMW_DB": os.path.join(self.ordner.name, "amw.db"), "LOCALAPPDATA": os.path.join(self.ordner.name, "lad")})
        u.start()
        self.addCleanup(u.stop)
        self.con = db.anlegen(os.environ["AMW_DB"])
        self.addCleanup(self.con.close)
        with db.schreiben(self.con):
            self.pid = db.einfuegen(self.con, "projekt", name="P", angelegt_utc=db.jetzt())
        kern.agent_neu(self.con, self.pid, "TL", rolle="lead")
        kern.agent_neu(self.con, self.pid, "CC1")

    def test_beendet_noch_bis_alle_stehen(self):
        l = lauf(self.con, self.pid, "CC1", "Gesamtlauf")
        pause.an(self.con, self.pid, kern.ENTWICKLER, grund="Mittag")
        z = pause.zustand(self.con, self.pid)
        cc1 = next(a for a in z["agenten"] if a["kennung"] == "CC1")
        self.assertEqual(cc1["zustand"], "läuft zu Ende")
        self.assertEqual(cc1["noch"], [{"ref": f"L{l}", "titel": "Gesamtlauf"}])
        self.assertFalse(z["alle_stehen"])
        with db.schreiben(self.con):
            self.con.execute("UPDATE lauf SET status = 'fertig' WHERE id = ?", (l,))
        z = pause.zustand(self.con, self.pid)
        self.assertEqual(next(a for a in z["agenten"] if a["kennung"] == "CC1")["noch"], [])
        self.assertTrue(z["alle_stehen"])

    def test_ohne_pause_nichts(self):
        self.assertEqual(pause.zustand(self.con, self.pid), {"an": False})


class Seite(Rundgang):
    KOPF = "document.querySelector('.ls-pause')"

    def daten(self):
        kern.agent_neu(self.con, self.pid, "CC1")
        kern.agent_neu(self.con, self.pid, "CC2")
        self.lauf = lauf(self.con, self.pid, "CC1", "Gesamtlauf vor dem Bündel")
        pause.an(self.con, self.pid, kern.ENTWICKLER, grund="Vorführung")

    def kachel(self, k):
        return self.tab.js(f"document.querySelector('.ls-agent[data-k=\"{k}\"] .ls-pz')?.textContent || ''")

    def test_beendet_noch_dann_alle_stehen(self):
        self.oeffnen("start", self.KOPF + " && document.querySelector('.ls-agent .ls-pz')")
        zeile = self.tab.js("document.querySelector('.ls-pause-zeile[data-k=\"CC1\"]')?.innerText || ''")
        self.assertIn(f"beendet noch: L{self.lauf}", zeile)
        self.assertIn("Gesamtlauf vor dem Bündel", zeile)
        self.assertIn("Pause – noch nicht alle stehen", self.tab.js("document.querySelector('.ls-pause h2').textContent"))
        self.assertEqual(self.kachel("CC1"), f"beendet noch: L{self.lauf}")
        self.assertEqual(self.kachel("CC2"), "steht")
        self.assertFalse(self.tab.js("!!document.querySelector('.ls-pause-zeile[data-k=\"CC2\"]')"))   # wer steht, steht nicht im Kopf
        with db.schreiben(self.con):
            self.con.execute("UPDATE lauf SET status = 'fertig' WHERE id = ?", (self.lauf,))
        self.oeffnen("start", "document.querySelector('.ls-pause[data-alle]')")
        self.assertIn("Pause: alle stehen", self.tab.js("document.querySelector('.ls-pause').innerText"))
        self.assertEqual(self.kachel("CC1"), "steht")

    def test_ohne_pause_kein_kopf(self):
        pause.aus(self.con, self.pid, kern.ENTWICKLER)
        self.oeffnen("start", "document.querySelector('.ls-agent') && !document.getElementById('ladeanzeige')")
        self.assertFalse(self.tab.js("!!document.querySelector('.ls-pause') || !!document.querySelector('.ls-pz')"))

    def test_bilder(self):
        self.ueberall("start", "a2190-pause", bereit=self.KOPF + " && document.querySelector('.ls-agent .ls-pz') && !document.getElementById('ladeanzeige')")


if __name__ == "__main__":
    unittest.main()
