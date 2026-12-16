"""Merge-OK (amw freigabe merge): Rechte und Weg über die Brücke. Die Abnahme-Kette mit Merge-Dienst ist weg (A3074: abnahme_kette
gleich für alle aus – das Bündel der AMW liefert aus); ihre Tests sind mit ihr gegangen."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import os
import tempfile
import unittest
from unittest import mock

from amw import betrieb, bruecke, db, kern


class MergeOk(unittest.TestCase):
    def setUp(self):
        self.ordner = tempfile.TemporaryDirectory()
        self.addCleanup(self.ordner.cleanup)
        umgebung = mock.patch.dict(os.environ, {"AMW_DB": os.path.join(self.ordner.name, "amw.db")})
        umgebung.start()
        self.addCleanup(umgebung.stop)
        for k in ("AMW_PROJEKT", "AMW_AGENT"):
            os.environ.pop(k, None)
        self.con = db.anlegen()
        self.addCleanup(self.con.close)
        with db.schreiben(self.con):
            self.pid = db.einfuegen(self.con, "projekt", name="P", angelegt_utc=db.jetzt())
        for k, r in (("TL", "lead"), ("CC1", None), ("CC2", None)):
            kern.agent_neu(self.con, self.pid, k, rolle=r)
        self.a = kern.aufgabe_neu(self.con, self.pid, "TL", "Feature bauen", agent="CC1", auftrag="bauen")

    def test_rechte_und_einstellung(self):
        with self.assertRaises(kern.AmwFehler):
            betrieb.freigabe_merge(self.con, self.pid, "CC1", self.a)
        with self.assertRaises(kern.AmwFehler):
            betrieb.freigabe_merge(self.con, self.pid, "TL", 9999)
        with self.assertRaises(kern.AmwFehler):                             # gleich für alle Projekte (A3021)
            kern.projekt_einstellen(self.con, self.pid, "TL", abnahme_kette="an")

    def test_bruecke(self):
        with tempfile.TemporaryDirectory() as eingang:
            args = bruecke.argumente({"befehl": "freigabe", "aktion": "merge", "id": f"A{self.a}"}, eingang)
            self.assertEqual(args[:3], ["freigabe", "merge", f"A{self.a}"])


if __name__ == "__main__":
    unittest.main()
