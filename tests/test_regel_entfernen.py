"""A2656 (Marcel F5483 A): amw regel --ebene arbeit|projekt --nr N --beschluss B --entfernen. Gleiche Bedingungen wie beim Ändern:
nur der Lead, der Beschluss muss es im Projekt geben, nur Regeln des eigenen Projekts. Die Zeile wird gelöscht, der Beschluss bleibt als
Beleg (dazu ein Ereignis regel_entfernt mit dem alten Text). Fehlt die Regel, kommt eine klare Meldung."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import io
from contextlib import redirect_stderr, redirect_stdout

from amw import cli, db, kern, wissen
from tests.test_leitstand_daten import Grund


class RegelEntfernen(Grund):
    def setUp(self):
        super().setUp()
        self.b = wissen.beschluss_neu(self.con, self.pid, "TL", "PR26 raus", "PR26 gilt nicht mehr", "Marcel F5483")
        wissen.regel_setzen(self.con, self.pid, "TL", "projekt", 26, "Alte Projektregel 26", self.b)

    def cli(self, *args, von="TL", projekt=None):
        aus, fehler = io.StringIO(), io.StringIO()
        with redirect_stdout(aus), redirect_stderr(fehler):
            rc = cli.main([*args, "--von", von, "--projekt", projekt or db.projekt_name(self.con, self.pid)])
        return rc, aus.getvalue() + fehler.getvalue()

    def regel(self, pid=None, nr=26):
        return self.con.execute("SELECT text FROM regel WHERE projekt_id = ? AND ebene = 'projekt' AND nr = ?", (pid or self.pid, nr)).fetchone()

    def test_lead_entfernt_pr26(self):
        self.assertIn("PR26", self.cli("regeln")[1])
        rc, aus = self.cli("regel", "--ebene", "projekt", "--nr", "26", "--beschluss", str(self.b), "--entfernen")
        self.assertEqual(rc, 0, aus)
        self.assertIn("entfernt", aus)
        self.assertIsNone(self.regel())
        self.assertNotIn("PR26", self.cli("regeln")[1])                                       # amw regeln zeigt sie nicht mehr
        self.assertTrue(self.con.execute("SELECT 1 FROM beschluss WHERE id = ?", (self.b,)).fetchone())   # der Beschluss bleibt
        (t,) = self.con.execute("SELECT text FROM plan_ereignis WHERE projekt_id = ? AND art = 'regel_entfernt'", (self.pid,)).fetchone()
        self.assertIn(f"PR26 entfernt (B{self.b}): Alte Projektregel 26", t)

    def test_agent_ohne_lead_recht_abgelehnt(self):
        with self.assertRaisesRegex(kern.AmwFehler, "nur Entwickler und Lead"):
            wissen.regel_entfernen(self.con, self.pid, "CC1", "projekt", 26, self.b)
        self.assertIsNotNone(self.regel())

    def test_anderes_projekt_abgelehnt(self):
        anderes = self.projekt("Anderes")                                                      # eigener Lead TL, eigene Regeln
        with self.assertRaisesRegex(kern.AmwFehler, f"B{self.b} gibt es nicht"):              # der Beschluss gehört dem anderen Projekt
            wissen.regel_entfernen(self.con, anderes, "TL", "projekt", 26, self.b)
        b2 = wissen.beschluss_neu(self.con, anderes, "TL", "Aufräumen", "PR26 raus", "Test")
        with self.assertRaisesRegex(kern.AmwFehler, "PR26 gibt es in diesem Projekt nicht"):   # die Regel gehört dem ersten Projekt
            wissen.regel_entfernen(self.con, anderes, "TL", "projekt", 26, b2)
        self.assertIsNotNone(self.regel())

    def test_ohne_beschluss_abgelehnt(self):
        with self.assertRaisesRegex(kern.AmwFehler, "B99999 gibt es nicht"):
            wissen.regel_entfernen(self.con, self.pid, "TL", "projekt", 26, 99999)
        with self.assertRaises(SystemExit):                                                    # --beschluss ist Pflicht
            self.cli("regel", "--ebene", "projekt", "--nr", "26", "--entfernen")
        self.assertIsNotNone(self.regel())

    def test_fehlende_regel_klare_meldung(self):
        with self.assertRaisesRegex(kern.AmwFehler, "KR99 gibt es in diesem Projekt nicht – nichts entfernt"):
            wissen.regel_entfernen(self.con, self.pid, "TL", "arbeit", 99, self.b)

    def test_entfernen_nimmt_keinen_text(self):
        rc, aus = self.cli("regel", "--ebene", "projekt", "--nr", "26", "--beschluss", str(self.b), "--entfernen", "--text", "x")
        self.assertNotEqual(rc, 0)
        self.assertIn("nimmt kein", aus)
        self.assertIsNotNone(self.regel())


if __name__ == "__main__":
    import unittest
    unittest.main()
