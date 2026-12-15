"""A3015 (Nachtrag A3011, P2134/L9575): der automatische Kurztest und die Sprachprüfung rechnen im TEMP-Ort der AMW
(<Arbeitsordner>/temp/L<nr>, laufdienst.temp_an – wie jeder Lauf der Schlange, A2370), nie in %TEMP% auf C: – dort wurde der Pfad für
git zu lang („Filename too long“). Der Checkout des Kurztests liegt direkt darin (…/L<nr>/stand, TEMP der Tests …/L<nr>/lauf-temp),
nicht tief unter pruefung/abnahme/<Stempel>. Nach dem Lauf ist der Ordner weg."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import os
import tempfile
from unittest import mock

from amw import betrieb, laufdienst, pruefung_c, testlauf, vorpruefung
from tests.test_pruefbitte_kurztest import Kurztest


class Arbeitsordner(Kurztest):
    def unter_temp_ort(self, arbeit, lid):
        self.assertEqual(os.path.normcase(os.path.dirname(arbeit)), os.path.normcase(laufdienst.temp_wurzel(self.con, self.a)))
        self.assertEqual(os.path.basename(arbeit), f"L{lid}")

    def test_kurztest_rechnet_im_temp_ort_der_amw_und_raeumt_weg(self):
        fix, prid = self.gestellt()
        gesehen = {}

        def rechnen(con, pid, sha, basis, arbeit, minuten, werkzeuge=None):
            gesehen.update(arbeit=arbeit, marke=os.path.isfile(os.path.join(arbeit, laufdienst.TEMP_MARKE)))
            return {"rc": 0, "ausgabe": "OK\n", "befund": None}
        with mock.patch.object(vorpruefung, "kurztest_rechnen", rechnen), mock.patch.object(vorpruefung.time, "sleep"):
            self.assertEqual(vorpruefung.kurztest_ausfuehren(self.con, self.a, prid), "gruen")
        self.assertTrue(gesehen["marke"])                                      # angelegt wie jeder Lauf-TEMP (mit Marke)
        self.unter_temp_ort(gesehen["arbeit"], betrieb.kurztest_gruen(self.con, self.a, fix))
        self.assertFalse(os.path.exists(gesehen["arbeit"]))                    # danach weg

    def test_sprachpruefung_rechnet_im_temp_ort_der_amw_und_raeumt_weg(self):
        test, fix = self.code_paket()
        rot, gruen = self.lauf(test, rc=1), self.lauf(fix)
        self.lauf(fix, befehl=testlauf.KURZ_BEFEHL + " --basis main")
        prid = self.bitte(fix, rot=f"L{rot}", gruen=f"L{gruen}")
        gesehen = {}

        def pruefen(con, pid, sha, arbeit, werkzeuge=None, basis=None):
            gesehen.update(arbeit=arbeit, marke=os.path.isfile(os.path.join(arbeit, laufdienst.TEMP_MARKE)))
            return {"stand": "ok", "neu": 0, "text": "keine neuen Fehler"}
        with mock.patch.object(vorpruefung, "pruefen", pruefen), mock.patch.object(vorpruefung.time, "sleep"):
            vorpruefung.ausfuehren(self.con, self.a, prid)
        self.assertTrue(gesehen["marke"])
        befund = vorpruefung.letzter_befund(self.con, self.a, prid)
        assert befund is not None
        self.unter_temp_ort(gesehen["arbeit"], befund["lauf"])
        self.assertFalse(os.path.exists(gesehen["arbeit"]))

    def test_checkout_des_kurztests_direkt_im_arbeitsordner(self):
        fix, prid = self.gestellt()
        basis = vorpruefung._kurz_angestossen(self.con, self.a, prid)[1]["basis"]
        gesehen = {}

        def laufen(q, befehl, frist, werkzeuge=None, extra=None):
            gesehen["klon"] = q["klon"]
            return {"rc": 0, "ausgabe": "OK", "befund": None}
        with tempfile.TemporaryDirectory() as arbeit, mock.patch.object(pruefung_c, "_laufen", laufen):
            vorpruefung.kurztest_rechnen(self.con, self.a, fix, basis, arbeit, 5)
            self.assertEqual(gesehen["klon"], os.path.join(arbeit, "stand"))   # kurz: kein pruefung/abnahme/<Stempel> dazwischen


if __name__ == "__main__":
    import unittest
    unittest.main()
