"""A2911: Frist-Weg für hängende Abnahmen – ein hängender Punkt (auch „nicht prüfbar“) bekommt Grund, Verantwortlichen und Frist; nach
Ablauf der Frist entsteht eine Frage an den Menschen; die Karte zur Abnahme erscheint erst, wenn nichts mehr offen ist; kein
„Trotzdem selbst entscheiden“."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import os
import tempfile
import unittest
from unittest import mock

from amw import abnahme_frist, db, kern, planung

FRIST = "2026-12-14T10:00:00Z"
VORHER = "2026-12-14T09:59:59Z"
NACHHER = "2026-12-14T10:00:01Z"


class Frist(unittest.TestCase):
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
        self.m = planung.bogen_neu(self.con, self.pid, "TL", "Anmelden", ziel="Anmeldung", abnahme="Vorführung")

    def haengen(self, punkt="Ziel nicht prüfbar", frist=FRIST):
        return abnahme_frist.haengen(self.con, self.pid, "TL", self.m, punkt, "Beleg fehlt", "TL", frist)

    def fragen(self):
        return self.con.execute("SELECT * FROM frage WHERE projekt_id = ? ORDER BY id", (self.pid,)).fetchall()

    def test_grund_verantwortlicher_und_frist_sind_pflicht(self):
        for punkt, grund, wer, frist in (("P", "", "TL", FRIST), ("P", "G", " ", FRIST), ("P", "G", "TL", ""),
                                         ("P", "G", "TL", "morgen"), ("", "G", "TL", FRIST)):
            with self.assertRaises(kern.AmwFehler):
                abnahme_frist.haengen(self.con, self.pid, "TL", self.m, punkt, grund, wer, frist)
        self.assertEqual(abnahme_frist.offen(self.con, self.m), [])

    def test_hangender_punkt_traegt_grund_verantwortlichen_frist(self):
        self.haengen()
        [p] = abnahme_frist.offen(self.con, self.m)
        self.assertEqual((p["punkt"], p["grund"], p["verantwortlich"], p["frist_utc"]), ("Ziel nicht prüfbar", "Beleg fehlt", "TL", FRIST))

    def test_karte_erst_wenn_nichts_mehr_offen(self):
        self.assertTrue(abnahme_frist.karte_zeigen(self.con, self.m))
        self.haengen("T1")
        self.haengen("T2")
        self.assertFalse(abnahme_frist.karte_zeigen(self.con, self.m))
        abnahme_frist.erledigen(self.con, self.pid, "TL", self.m, "T1")
        self.assertFalse(abnahme_frist.karte_zeigen(self.con, self.m))
        abnahme_frist.erledigen(self.con, self.pid, "TL", self.m, "T2")
        self.assertTrue(abnahme_frist.karte_zeigen(self.con, self.m))

    def test_erledigen_nur_was_haengt(self):
        with self.assertRaises(kern.AmwFehler):
            abnahme_frist.erledigen(self.con, self.pid, "TL", self.m, "T9")

    def test_nach_ablauf_eine_frage_an_den_menschen(self):
        self.haengen()
        self.assertEqual(abnahme_frist.runde(self.con, self.pid, VORHER), [])
        self.assertEqual(self.fragen(), [])
        [fid] = abnahme_frist.runde(self.con, self.pid, NACHHER)
        [f] = self.fragen()
        self.assertEqual((f["id"], f["an"], f["status"]), (fid, "entwickler", "offen"))
        self.assertIn("Ziel nicht prüfbar", f["kurz"])
        for teil in ("Beleg fehlt", "Verantwortlich: TL", FRIST):
            self.assertIn(teil, f["worum"])
        self.assertEqual(abnahme_frist.runde(self.con, self.pid, NACHHER), [])       # einmal je Punkt und Frist
        self.assertEqual(len(self.fragen()), 1)
        self.assertFalse(abnahme_frist.karte_zeigen(self.con, self.m))              # die Frage macht den Punkt nicht erledigt

    def test_neue_frist_fragt_nach_ihrem_ablauf_wieder(self):
        self.haengen()
        abnahme_frist.runde(self.con, self.pid, NACHHER)
        self.haengen(frist="2026-12-15T10:00:00Z")
        self.assertEqual(abnahme_frist.runde(self.con, self.pid, NACHHER), [])
        self.assertEqual(len(abnahme_frist.runde(self.con, self.pid, "2026-12-15T10:00:01Z")), 1)

    def test_erledigter_punkt_fragt_nicht(self):
        self.haengen()
        abnahme_frist.erledigen(self.con, self.pid, "TL", self.m, "Ziel nicht prüfbar")
        self.assertEqual(abnahme_frist.runde(self.con, self.pid, NACHHER), [])

    def test_kein_trotzdem_selbst_entscheiden(self):
        self.haengen()
        namen = [n.lower() for n in dir(abnahme_frist) if not n.startswith("__")]
        self.assertFalse([n for n in namen if any(w in n for w in ("trotz", "selbst", "uebergehen", "erzwing"))])
        [fid] = abnahme_frist.runde(self.con, self.pid, NACHHER)
        self.assertEqual(self.con.execute("SELECT optionen FROM frage WHERE id = ?", (fid,)).fetchone()[0], "[]")
        self.assertFalse(abnahme_frist.karte_zeigen(self.con, self.m))


if __name__ == "__main__":
    unittest.main()
