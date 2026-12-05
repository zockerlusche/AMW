"""A2450 (TL #40673; L5729, L5758/L5759): ein Kurztest (amw.testlauf --kurz, A2440) ist nicht die ganze Suite – er belegt in der
Warteschlange nicht den Platz „gesamt“. Zwei Kurztests rechnen nebeneinander, soweit Kerne frei sind (A2441/A2445 verteilen sie);
der Gesamtlauf (amw.testlauf ohne --kurz) bleibt einer zur Zeit. Wie freigabereif.ist_gesamtlauf (A2440)."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import unittest
from unittest import mock

from amw import betrieb, testlauf
from tests.test_rechner_schlange import Grund

KURZ = testlauf.KURZ_BEFEHL.split()


class Erkennen(unittest.TestCase):
    def test_kurztest_ist_kein_gesamtlauf(self):
        for befehl in (KURZ + ["--basis", "main"], KURZ + ["--dateien", "amw/stand.py;tests/test_stand.py"],
                       ["python", "-X", "utf8", "-m", "amw.testlauf", "--kurz"], "python -m amw.testlauf --basis main --kurz"):
            with self.subTest(befehl=befehl):
                self.assertFalse(betrieb.ist_gesamt(befehl))

    def test_gesamtlauf_bleibt_gesamtlauf(self):
        for befehl in (["python", "-X", "utf8", "-m", "amw.testlauf"], "python -m amw.testlauf", "python -m unittest discover -s tests"):
            with self.subTest(befehl=befehl):
                self.assertTrue(betrieb.ist_gesamt(befehl))
        self.assertFalse(betrieb.ist_gesamt("python -m amw.testlauf --arbeiter x.json bericht"))   # wie bisher


class Nebeneinander(Grund):
    def setUp(self):
        super().setUp()
        for name, wert in (("cpu_laeufe", 0), ("leichte_laeufe", 4), ("_kerne_belegt", None)):   # Kerne frei: es zählt nur der Platz
            p = mock.patch.object(betrieb, name, return_value=wert)
            p.start()
            self.addCleanup(p.stop)

    def test_zwei_kurztests_zugleich(self):
        a = self.start("Eins", "A", "Kurztest a@1 gegen main", schwer=True, befehl=KURZ + ["--basis", "main"])
        b = self.start("Zwei", "B", "Kurztest b@2 gegen main", schwer=True, befehl=KURZ + ["--basis", "main"])
        self.assertEqual((self.status(a), self.status(b)), ("laeuft", "laeuft"))

    def test_zwei_gesamtlaeufe_weiter_nacheinander(self):
        ganz = ["python", "-X", "utf8", "-m", "amw.testlauf"]
        self.start("Eins", "A", "Suite", schwer=True, befehl=ganz)
        b = self.start("Zwei", "B", "Suite", schwer=True, befehl=ganz)
        self.assertEqual(self.status(b), "angemeldet")


if __name__ == "__main__":
    unittest.main()
