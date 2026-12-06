"""A2468 (Umbau B3010, aus A2467 abgetrennt): (3) Klick-Test der Nacht raus – der Nacht-Volltest auf main rechnet alles; (4) „Lead
liest“ nur noch bei echten Gründen (weg: oberflaeche, Prüfstufe hoch, pruefung); (12) Prüfung C nutzt den Kurztest; (14) Meilenstein-
Gesamttest nicht tagsüber; (15) Lead zieht einen gemerkten Lauf vor → der vorgezogene wird der wartende. Test zuerst je Punkt."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import unittest

from amw import betrieb
from tests.test_rechner_schlange import Grund


class VorziehenGemerkt(Grund):
    """(15) A2451 merkt je Agent und Spur alle schweren Läufe bis auf den ältesten. Zieht der Lead einen gemerkten vor, wartet ER –
    die anderen sind hinter ihm gemerkt (vorher blieb der vorgezogene gemerkt und rückte nicht vor)."""

    def setUp(self):
        super().setUp()
        self.start("Eins", "C", "belegt die CPU-Spur", schwer=True)               # cpu_laeufe = 1: alles Weitere wartet

    def test_vorgezogener_wird_der_wartende(self):
        a, b, c = (self.start("Eins", "A", f"Lauf {i}", schwer=True) for i in range(3))
        self.assertEqual(betrieb.gemerkte(self.con), {b: a, c: a})
        betrieb.lauf_vorziehen(self.con, self.p["Eins"], "Chef", c)
        self.assertEqual(betrieb.gemerkte(self.con), {a: c, b: c})
        self.assertEqual(self.reihenfolge(), [c])
        grund = betrieb.wartegrund(self.con, self.p["Eins"], betrieb.lauf_zeile(self.con, self.p["Eins"], a))
        self.assertIn(f"gemerkt hinter L{c}", grund)
        d = self.start("Eins", "A", "danach angemeldet", schwer=True)                # ein neuer merkt sich hinter dem vorgezogenen
        self.assertEqual(betrieb.gemerkte(self.con)[d], c)

    def test_zweimal_vorziehen_der_juengste_vorgezogene_wartet(self):
        a, b, c = (self.start("Eins", "A", f"Lauf {i}", schwer=True) for i in range(3))
        betrieb.lauf_vorziehen(self.con, self.p["Eins"], "Chef", b)
        betrieb.lauf_vorziehen(self.con, self.p["Eins"], "Chef", c)                   # zuletzt vorgezogen = höchster Rang
        self.assertEqual(betrieb.gemerkte(self.con), {a: c, b: c})


if __name__ == "__main__":
    unittest.main()
