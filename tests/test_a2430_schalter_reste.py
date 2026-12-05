"""A2430 (B2985, Nachtrag zu A2419): der Projekt-Schalter sperrt nichts mehr – also zeigt auch nichts mehr „aus“ oder „gesperrt“
seinetwegen. Über den echten Weg: der Mensch schaltet das Projekt aus (schalter.umschalten, wie amw projekt schalter … aus), dann
liest der Leitstand seine Bausteine (leitstand.system) und der Assistent seinen Schritt 6 (projekt_assistent_regeln.regeln_stand)."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import json
import os
import tempfile
import unittest
from unittest import mock

from amw import db, kern, leitstand, schalter
from amw import projekt_assistent_regeln as par


class SchalterAus(unittest.TestCase):
    def setUp(self):
        self.ordner = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.ordner.cleanup)
        lokal = os.path.join(self.ordner.name, "lokal")
        os.makedirs(os.path.join(lokal, "amw"))
        u = mock.patch.dict(os.environ, {"AMW_DB": os.path.join(self.ordner.name, "amw.db"), "LOCALAPPDATA": lokal})
        u.start()
        self.addCleanup(u.stop)
        self.con = db.anlegen(os.environ["AMW_DB"])
        self.addCleanup(self.con.close)
        self.an = self.projekt("Laden")
        self.aus = self.projekt("SweepIt")
        schalter.umschalten(self.con, self.aus, kern.ENTWICKLER, "aus")         # der Mensch schaltet aus

    def projekt(self, name):
        einst = {"platz_wurzel": os.path.join(self.ordner.name, "plaetze-" + name), "plaetze": 2}
        with db.schreiben(self.con):
            pid = db.einfuegen(self.con, "projekt", name=name, angelegt_utc=db.jetzt(), einstellungen=json.dumps(einst))
        kern.agent_neu(self.con, pid, "TL", rolle="lead")
        kern.agent_neu(self.con, pid, "CC1")
        return pid

    def test_schalter_ist_aus(self):
        self.assertEqual((kern.projekt_schalter(self.con, self.aus), kern.projekt_schalter(self.con, self.an)), ("aus", "an"))

    def test_statuszeile_nicht_aus(self):
        s = leitstand.system(self.con, self.aus)["status"]
        self.assertEqual((s["zustand"], s["grund"], s["schluessel"], s["schalter"]), ("ruhig", None, "leitstand.status.ruhig", "aus"))

    def test_plaetze_frei_wie_bei_an(self):
        def frei(pid):
            return [(x["nr"], x["belegt"], x["grund"], x["art"], x["frei_ab_utc"] is not None) for x in leitstand.system(self.con, pid)["plaetze"]]
        self.assertEqual(frei(self.aus), frei(self.an))
        self.assertEqual(frei(self.aus), [(1, False, None, None, True), (2, False, None, None, True)])

    def test_assistent_nennt_keinen_schalter_schritt(self):
        r = par.regeln_stand(self.con, self.aus)
        self.assertEqual([b for b in r["befehle"] if "schalter" in b], [])
        self.assertNotIn("schalter", r)


if __name__ == "__main__":
    unittest.main()
