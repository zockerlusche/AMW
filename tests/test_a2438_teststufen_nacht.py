"""A2438 (Teststufen 2/4, B2993 Punkte 3, 5, 7; Fix-Fenster B2994): tagsüber sammeln sich grüne Pakete (Merge-OK) – kein Volltest;
EINMAL nachts (Projekteinstellung buendel_nacht, Vorgabe 02:00) ein Bündel mit Volltest (alle Klick-Tests), grün → live. Ein Fix geht
jederzeit live, aber nur mit dem OK des Menschen (amw freigabe fix A…) – nur dieses Paket, Kurztest und die betroffenen Klick-Tests.
Bündel von Hand nur noch der Mensch. Echter Weg mit temporärem Repo (wie test_a2123_buendel_ohne_agent)."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import datetime
from unittest import mock

from amw import buendel, buendel_auslieferung as ba, kern
from tests.test_a2123_buendel_ohne_agent import T1, T2, Grund


def lokal(stunde, minute=0):
    """Heute um stunde:minute Ortszeit – als UTC-Text wie db.jetzt()."""
    t = datetime.datetime.now().astimezone().replace(hour=stunde, minute=minute, second=0, microsecond=0)
    return t.astimezone(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


NACHT, TAG = lokal(2, 30), lokal(14)
TEST_PLUS = "import unittest\n\nfrom lib import a\n\n\nclass T(unittest.TestCase):\n    def test_a(self):\n        self.assertEqual(a.A, 1)\n"


class Teststufen(Grund):
    def setUp(self):
        super().setUp()
        self.an()
        from tests.test_a2456_sofort_buendeln import volltest              # A2456: ein langer Volltest – sonst bündelt es sofort
        volltest(self.con, self.pid, 50)
        self.a = self.p_paket("Plus", T1, {"lib/a.py": "A = 1\n", "tests/test_plus.py": TEST_PLUS})
        self.b = self.p_paket("Minus", T2, {"lib/b.py": "B = 1\n"})
        self.gestartet = []

    def runde(self, jetzt):
        return ba.runde(self.con, jetzt=jetzt, starten=self.gestartet.append)

    def angestossen(self):
        return [e for e in self.ereignisse() if e.get("schritt") == "angestossen"]

    def los_mit_spion(self):
        aufrufe, orig = [], buendel.gesamtlauf_rechnen

        def rechnen(*x, **k):
            aufrufe.append(k)
            return orig(*x, **k)
        with mock.patch.object(buendel, "gesamtlauf_rechnen", rechnen):
            return self.los(), aufrufe

    def test_tagsueber_beide_gehen_live(self):
        """A2467 (B3010 Punkt 1): kein Sammelstand bis zur Nacht mehr – grün geht in der nächsten Runde live, beide gemeinsam."""
        self.assertEqual(len(self.runde(TAG)), 1)
        (e,) = self.angestossen()
        self.assertEqual((e["art"], e["pakete"]), (ba.LIVE, [self.a, self.b]))
        ende, aufrufe = self.los_mit_spion()
        self.assertEqual(ende, "ausgeliefert")
        self.assertEqual(len(aufrufe), 1)                                                  # ohne Kurztest: nur die Tests der Änderung
        self.assertTrue(aufrufe[0].get("nur_module"))
        (_, _, sha), = self.ausgeliefert
        self.assertEqual(self.git("show", f"{sha}:lib/b.py"), "B = 1")
        self.assertEqual(self.runde(TAG), [])

    def test_fix_mit_ok_des_menschen_ohne_volltest(self):
        with self.assertRaisesRegex(kern.AmwFehler, "Lead nur für Pakete ohne"):   # A2468: der Lead darf ohne „Lead liest“ – ein Agent nie
            ba.fix_freigeben(self.con, self.pid, "CC1", self.a)
        with self.assertRaisesRegex(kern.AmwFehler, "nicht im Sammelstand"):
            ba.fix_freigeben(self.con, self.pid, kern.ENTWICKLER, 99999)
        ba.fix_freigeben(self.con, self.pid, kern.ENTWICKLER, self.a)
        self.assertEqual(len(self.runde(TAG)), 1)                                          # A2467: das Fix-OK schadet nicht – grün
        (e,) = self.angestossen()                                                          # geht ohnehin sofort live, mit allen grünen
        self.assertEqual((e["art"], e["pakete"]), (ba.LIVE, [self.a, self.b]))
        ende, _ = self.los_mit_spion()
        self.assertEqual(ende, "ausgeliefert")
        self.assertEqual(self.runde(TAG), [])

    def test_von_hand_nur_der_mensch(self):
        for wer in ("TL", "CC1"):
            with self.assertRaisesRegex(kern.AmwFehler, "Bündel von Hand nur der Mensch"):
                ba.anstossen(self.con, self.pid, wer, "von Hand", starten=lambda pid: 4711)
        self.assertEqual(ba.anstossen(self.con, self.pid, kern.ENTWICKLER, "von Hand", starten=lambda pid: 4711)["starter"], 4711)
        self.assertEqual(self.angestossen()[-1]["art"], "hand")
