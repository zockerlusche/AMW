"""A3008 (TH200 B3/E4): Grobplan-Ja und das Anlegen von Arbeitsgängen schreiben in die Verknüpfungstabellen
(bogen_thema, aufgabe_thema) – nicht nur ins Protokoll (plan_ereignis)."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import json

from amw import bezug_erben, grobplan, kern, kette, planung, thema_abloesen, themen, verknuepfung
from tests.test_grobplan import Grund, plan
from tests import mit_thema


class Schreibwege(Grund):
    def setUp(self):
        super().setUp()
        self.frei()
        grobplan.abschliessen(self.con, self.pid, kern.ENTWICKLER)
        self.alt = mit_thema.bogen_neu(self.con, self.pid, "TL", "Bestand")
        grobplan.entwurf_eintragen(self.con, self.pid, 1, json.dumps(plan(self.t1, self.t2)), modell="opus", usd=1.0, lauf=None)

    def bogen_von(self, nr):
        return self.con.execute("SELECT id FROM bogen WHERE projekt_id = ? AND nr = ?", (self.pid, nr)).fetchone()[0]

    def test_grobplan_ja_verknuepft_meilensteine_mit_ihren_themen(self):
        grobplan.annehmen(self.con, self.pid, kern.ENTWICKLER)
        m_anmelden, m_sichern = self.bogen_von(2), self.bogen_von(3)
        self.assertEqual([(t["thema_id"], t["stufe"]) for t in verknuepfung.themen_meilenstein(self.con, m_anmelden)], [(self.t1, 2)])   # „Bestand“ hängt schon als Stufe 1 an TH1
        self.assertEqual([(t["thema_id"], t["stufe"]) for t in verknuepfung.themen_meilenstein(self.con, m_sichern)], [(self.t2, 1)])
        oben = kette.kette(self.con, "M", m_anmelden)["oben"]
        self.assertEqual(oben["th"], self.t1)
        self.assertIn(f"TH{self.t1}", oben["text"])

    def test_neuer_arbeitsgang_steht_in_aufgabe_thema(self):
        grobplan.annehmen(self.con, self.pid, kern.ENTWICKLER)
        m = self.bogen_von(2)
        aid = planung.schritt_setzen(self.con, self.pid, "TL", titel="Login-Maske", auftrag="bauen", bogen_id=m)
        themen.verweise_setzen(self.con, self.pid, "TL", aid, [f"TH{self.t1}"])
        self.assertEqual([t["thema_id"] for t in verknuepfung.themen_arbeitsgang(self.con, aid)], [self.t1])
        self.assertEqual(kette.kette(self.con, "A", aid)["oben"]["th"], self.t1)
        themen.verweise_setzen(self.con, self.pid, "TL", aid, [f"TH{self.t1}"], entfernen=True)
        self.assertEqual(verknuepfung.themen_arbeitsgang(self.con, aid), [])

    def test_arbeitsgang_ohne_meilenstein_bekommt_keine_zeile(self):
        aid = planung.schritt_setzen(self.con, self.pid, "TL", titel="Lose", auftrag="bauen")
        themen.verweise_setzen(self.con, self.pid, "TL", aid, [f"TH{self.t1}"])
        self.assertEqual(verknuepfung.themen_arbeitsgang(self.con, aid), [])
        self.assertEqual(themen.verweise(self.con, self.pid, aid), [self.t1])

    def test_geerbter_bezug_schreibt_in_aufgabe_thema(self):
        grobplan.annehmen(self.con, self.pid, kern.ENTWICKLER)
        aid = planung.schritt_setzen(self.con, self.pid, "TL", titel="Nacharbeit", auftrag="bauen", bogen_id=self.bogen_von(3))
        bezug_erben.zuordnen(self.con, self.pid, "AMW", aid, bezug_erben.meilenstein_themen(self.con, self.bogen_von(3)))
        self.assertEqual([t["thema_id"] for t in verknuepfung.themen_arbeitsgang(self.con, aid)], [self.t2])

    def test_thema_abloesen_erfasst_frisch_angelegten_meilenstein(self):
        grobplan.annehmen(self.con, self.pid, kern.ENTWICKLER)
        m = self.bogen_von(2)
        aus = thema_abloesen.setzen(self.con, self.pid, "TL", self.t1, "zurueckgezogen", "nicht mehr gebraucht")
        self.assertIn(m, aus["meilensteine_verworfen"])


if __name__ == "__main__":
    import unittest
    unittest.main()
