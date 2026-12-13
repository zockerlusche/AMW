"""A2957 (Hinweis 13.12. Punkt 2): In der Ablauf-Ordnung (A2566) gibt es kein „vor M<n>“ auf einen verworfenen oder fertigen Meilenstein –
dauerhaft, aus dem Status des Meilensteins, ohne Handpflege. Python (ablauf_api.pruefen) und Seite (alfPruefen) gleich; der
Gleichstand steht in tests.test_ablauf_api."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import unittest

from amw import ablauf_api, db
from tests.test_zeitplan import Grund


class Hinweis(unittest.TestCase):
    CHIPS = {1: {"agent": "CC1", "meilenstein": 14}, 2: {"agent": "CC2", "meilenstein": 13, "meilenstein_zu": True},
             3: {"agent": "CC3", "meilenstein": 12}, 4: {"agent": "CC4", "meilenstein": 11, "meilenstein_zu": True}}

    def hin(self, zeilen):
        h = {}
        ablauf_api.pruefen(zeilen, self.CHIPS, 1, h)
        return h

    def test_kein_vor_m_auf_einen_geschlossenen_meilenstein(self):
        self.assertEqual(self.hin([[1], [2]]), {})                                      # A1 (M14) vor A2 (M13 verworfen)

    def test_offene_meilensteine_zaehlen_weiter(self):
        self.assertEqual(self.hin([[1], [2], [3]]), {1: [["vor_m", {"n": 12}]], 2: [["vor_m", {"n": 12}]]})
        self.assertEqual(self.hin([[1], [4], [3]]), {1: [["vor_m", {"n": 12}]]})        # die kleinste offene, nicht M11

    def test_ohne_merkmal_wie_bisher(self):
        chips = {1: {"meilenstein": 14}, 2: {"meilenstein": 13}}
        h = {}
        ablauf_api.pruefen([[1], [2]], chips, 1, h)
        self.assertEqual(h, {1: [["vor_m", {"n": 13}]]})


class Merkmal(Grund):
    def bogen(self, nr, status):
        with db.schreiben(self.con):
            return db.einfuegen(self.con, "bogen", projekt_id=self.pid, nr=nr, titel=f"M{nr}", status=status,
                                angelegt_von="TL", angelegt_utc=db.jetzt())

    def test_chip_traegt_den_status_des_meilensteins(self):
        erwartet = {"geplant": False, "aktiv": False, "zurueckgestellt": False, "fertig": True, "verworfen": True}
        ids = {}
        for nr, status in enumerate(erwartet, start=10):
            aid, bid = self.paket(f"in {status}", "CC1"), self.bogen(nr, status)
            with db.schreiben(self.con):
                self.con.execute("UPDATE aufgabe SET bogen_id = ? WHERE id = ?", (bid, aid))
            ids[status] = aid
        ohne = self.paket("ohne Meilenstein", "CC2")
        a = ablauf_api._aufgaben(self.con, [*ids.values(), ohne])
        for status, aid in ids.items():
            self.assertEqual(bool(ablauf_api._chip(aid, a[aid]).get("meilenstein_zu")), erwartet[status], status)
        self.assertNotIn("meilenstein_zu", ablauf_api._chip(ohne, a[ohne]))
        self.assertNotIn("meilenstein_zu", ablauf_api._chip(999999, None))


if __name__ == "__main__":
    unittest.main()
