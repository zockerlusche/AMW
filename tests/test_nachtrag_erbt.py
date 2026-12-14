"""Nachtrag erbt (Paket 2697): „amw aufgabe nachtrag N“ übernimmt das Thema und den Meilenstein der Aufgabe N, den Bearbeiter nur,
solange N noch nicht fertig ist; --agent/--bogen überschreiben. A2930: hat N kein Thema, bekommt der Nachtrag das Auffang-Thema
„gilt für alle“ (statt des früheren Ohne-Thema-Grunds) – sonst meldete die AMW für jeden Nachtrag eine Thema-Lücke."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import unittest

from amw import kern, planung, themen
from tests.test_themen_luecken import Grund


class NachtragErbt(Grund):
    def setUp(self):
        super().setUp()
        kern.agent_neu(self.con, self.pid, "CC2")
        self.m1 = planung.bogen_neu(self.con, self.pid, kern.ENTWICKLER, "Erster", nr=1)
        self.m2 = planung.bogen_neu(self.con, self.pid, kern.ENTWICKLER, "Zweiter", nr=2)

    def ursprung(self, fertig=True, thema=True):
        aid = kern.aufgabe_neu(self.con, self.pid, "TL", "SSO bauen", "CC1")
        planung.schritt_setzen(self.con, self.pid, "TL", aid=aid, bogen_id=self.m1)
        if thema:
            themen.verweise_setzen(self.con, self.pid, "TL", aid, [f"TH{self.tid}"])
        if fertig:
            kern.aufgabe_status(self.con, self.pid, "CC1", aid, "fertig", beleg="abc1234", zusammenfassung="gebaut")
        return aid

    def zeile(self, aid):
        return self.con.execute("SELECT * FROM aufgabe WHERE id = ?", (aid,)).fetchone()

    def test_nachtrag_hat_thema_und_meilenstein_keine_luecke(self):
        alt = self.ursprung()
        neu = kern.aufgabe_nachtrag(self.con, self.pid, "TL", alt, "Rand", "Rand fehlt noch")
        self.assertEqual(themen.verweise(self.con, self.pid, neu), [self.tid])
        self.assertEqual(self.zeile(neu)["bogen_id"], self.m1)
        self.assertNotIn(neu, self.l()[1])                                    # keine Lücke „Paket ohne Thema“
        self.assertIsNone(self.zeile(neu)["agent"])                           # Ursprung fertig: Bearbeiter wählt der Plan

    def test_bearbeiter_nur_solange_der_ursprung_offen_ist(self):
        alt = self.ursprung(fertig=False)
        neu = kern.aufgabe_nachtrag(self.con, self.pid, "TL", alt, "Rand", "Rand fehlt noch")
        self.assertEqual(self.zeile(neu)["agent"], "CC1")

    def test_ohne_thema_im_ursprung_keine_luecke(self):
        alt = kern.aufgabe_neu(self.con, self.pid, "TL", "Aufräumen", "CC1")       # ein altes Paket ohne Thema
        neu = kern.aufgabe_nachtrag(self.con, self.pid, "TL", alt, "Rest", "noch ein Ordner")
        self.assertNotIn(neu, self.l()[1])
        self.assertEqual(themen.finden(self.con, self.pid, themen.verweise(self.con, self.pid, neu)[0])["name"], "gilt für alle")

    def test_agent_und_bogen_ueberschreiben(self):
        alt = self.ursprung(fertig=False)
        rc, aus = self.cli("aufgabe", "nachtrag", str(alt), "--titel", "Rand", "--auftrag", "Rand fehlt", "--agent", "CC2",
                           "--bogen", "M2", "--von", "TL")
        self.assertEqual(rc, 0, aus)
        neu = self.con.execute("SELECT max(id) FROM aufgabe").fetchone()[0]
        self.assertEqual((self.zeile(neu)["agent"], self.zeile(neu)["bogen_id"]), ("CC2", self.m2))
        self.assertEqual(themen.verweise(self.con, self.pid, neu), [self.tid])


if __name__ == "__main__":
    unittest.main()
