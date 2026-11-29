"""A2310 (TH168 ZIEL): Die tägliche p-Quote („Anteil Headless n % (Ziel ≥ 50 %)“) geht an den Lead und an den Co-Entwickler –
je genau einmal am Tag. Ohne Co-Entwickler nur an den Lead, ohne Fehler; ist der Co-Entwickler der Lead, kommt sie nur einmal an."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import json
import unittest

from amw import db, kern, messung
from tests import test_a2004_p_vorgabe
from tests.test_planer import Grund

KURZ = "Anteil Headless 33 % (Ziel ≥ 50 %)"


class Empfaenger(Grund):
    paket = test_a2004_p_vorgabe.Messung.paket                       # nur der Helfer – die A2004-Tests laufen dort, nicht hier

    def setUp(self):
        super().setUp()
        kern.agent_neu(self.con, self.pid, "CO")
        self.paket(True)
        self.paket(False)
        self.paket(False)

    def einstellen(self, co=None):
        e = {"platz_wurzel": "D:\\plaetze", "plaetze": 1}
        if co:
            e["co_entwickler"] = co
        with db.schreiben(self.con):
            self.con.execute("UPDATE projekt SET einstellungen = ? WHERE id = ?", (json.dumps(e), self.pid))

    def meldungen(self, an):
        return [k for art, k in self.post(an) if art == "meldung" and k.startswith("Anteil Headless")]

    def anzahl_empfang(self, an):
        return self.con.execute("SELECT count(*) FROM empfang e JOIN nachricht n ON n.id = e.nachricht_id"
                                " WHERE e.agent = ? AND n.kurz LIKE 'Anteil Headless%'", (an,)).fetchone()[0]

    def test_lead_und_co_je_einmal(self):
        self.einstellen("CO")
        self.assertIn("Meldung an TL, CO", messung.p_quote_melden(self.con, self.pid))
        self.assertIsNone(messung.p_quote_melden(self.con, self.pid))              # heute schon gemeldet
        self.assertEqual(messung.p_quote_runde(self.con), [])
        self.assertEqual(self.meldungen("TL"), [KURZ])
        self.assertEqual(self.meldungen("CO"), [KURZ])
        self.assertEqual(self.con.execute("SELECT count(*) FROM nachricht WHERE kurz LIKE 'Anteil Headless%'").fetchone()[0], 1)

    def test_ohne_co_nur_lead(self):
        self.einstellen()
        self.assertTrue(messung.p_quote_melden(self.con, self.pid).endswith("Meldung an TL"))
        self.assertEqual(self.meldungen("TL"), [KURZ])
        self.assertEqual(self.meldungen("CO"), [])

    def test_co_ist_lead_nur_einmal(self):
        self.einstellen("TL")
        self.assertTrue(messung.p_quote_melden(self.con, self.pid).endswith("Meldung an TL"))
        self.assertEqual(self.anzahl_empfang("TL"), 1)
        self.assertEqual(self.meldungen("CO"), [])

    def test_co_unbekannt_kein_fehler(self):
        self.einstellen("GIBTSNICHT")
        self.assertTrue(messung.p_quote_melden(self.con, self.pid).endswith("Meldung an TL"))
        self.assertEqual(self.meldungen("TL"), [KURZ])


if __name__ == "__main__":
    unittest.main()
