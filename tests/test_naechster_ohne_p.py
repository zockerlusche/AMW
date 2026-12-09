"""A2318: „amw schritt naechster“ gibt keine p-Pakete (die laufen nur headless) und keine Pakete mit offenem Wartegrund an
Fenster-Agenten – weder als Vorschlag noch mit --nehmen. Ein normales Fenster-Paket schon."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import unittest

from amw import arbeitspaket, db, kern, planung, wartegrund
from tests.test_planung import Grund
from tests.test_wartegrund import altfall_entwickler


class NaechsterOhneP(Grund):
    def setUp(self):
        super().setUp()
        b = self.bogen(titel="eins")
        planung.bogen_status(self.con, self.pid, "TL", b, "aktiv")
        self.p = self.schritt("p-Paket", bogen_id=b, rang=1, pruefbefehl="python -m unittest tests.test_x", dateibereich="app/x.py")
        arbeitspaket.setzen(self.con, self.pid, "TL", self.p, art="p", modell="sonnet")
        self.w = self.schritt("wartet auf den Entwickler", bogen_id=b, rang=2)
        with db.schreiben(self.con):
            altfall_entwickler(self.con, self.pid, self.w)                       # A2725: ein alter Grund „Entwickler“
        self.f = self.schritt("Fenster-Paket", bogen_id=b, rang=3)

    def vorschlag(self, nehmen=False):
        n = planung.naechster(self.con, self.pid, "CC1", nehmen=nehmen)
        self.assertIsNotNone(n)
        assert n is not None
        return n

    def status(self, aid):
        return self.con.execute("SELECT status, agent FROM aufgabe WHERE id = ?", (aid,)).fetchone()

    def test_voraussetzungen(self):
        self.assertEqual(arbeitspaket.lesen(self.con, self.p)["art"], "p")
        self.assertEqual(len(wartegrund.offene(self.con, self.w)), 1)

    def test_vorschlag_ueberspringt_p_und_wartegrund(self):
        self.assertEqual(self.vorschlag()["id"], self.f)

    def test_nehmen_nimmt_nur_das_fenster_paket(self):
        n = self.vorschlag(nehmen=True)
        self.assertEqual((n["id"], n["status"]), (self.f, "laeuft"))
        self.assertIsNone(planung.naechster(self.con, self.pid, "CC1"))
        self.assertIsNone(planung.naechster(self.con, self.pid, "CC1", nehmen=True))
        for aid in (self.p, self.w):
            s = self.status(aid)
            self.assertEqual(s["status"], "wartet", aid)
            self.assertNotEqual(s["agent"], "CC1", aid)

    def test_auch_wenn_es_dem_agenten_schon_gehoert(self):
        self.con.execute("UPDATE aufgabe SET agent = 'CC1' WHERE id IN (?, ?)", (self.p, self.w))
        self.con.commit()
        self.assertEqual(self.vorschlag()["id"], self.f)

    def test_erledigter_wartegrund_gibt_das_paket_frei(self):
        wartegrund.von_hand(self.con, self.pid, "TL", self.w, kern.ENTWICKLER)
        self.con.commit()
        self.assertEqual(self.vorschlag()["id"], self.w)


if __name__ == "__main__":
    unittest.main()
