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

    def test_tagsueber_kein_volltest_beide_im_sammelstand(self):
        self.assertEqual(self.runde(TAG), [])
        self.assertEqual((self.gestartet, self.angestossen()), ([], []))
        self.assertEqual(self.ereignisse(ba.WARTET)[-1]["bereit"], 2)

    def test_nachts_ein_volltest_und_live(self):
        self.assertEqual(len(self.runde(NACHT)), 1)
        self.assertEqual(self.runde(lokal(3, 15)), [])                                     # eine Nacht, ein Bündel
        (e,) = self.angestossen()
        self.assertEqual(e["art"], "nacht")
        ende, aufrufe = self.los_mit_spion()
        self.assertEqual(ende, "ausgeliefert")
        self.assertEqual([k.get("klick_basis", "Vorgabe") for k in aufrufe], [None])         # Volltest: alle Klick-Tests
        (_, _, sha), = self.ausgeliefert
        self.assertEqual(self.git("show", f"{sha}:lib/b.py"), "B = 1")

    def test_eigene_nachtzeit(self):
        kern.projekt_einstellen(self.con, self.pid, "TL", buendel_nacht="04:00")
        self.assertEqual(self.runde(NACHT), [])
        self.assertEqual(len(self.runde(lokal(4, 10))), 1)

    def test_fix_mit_ok_des_menschen_ohne_volltest(self):
        with self.assertRaisesRegex(kern.AmwFehler, "Lead nur für Pakete ohne"):   # A2468: der Lead darf ohne „Lead liest“ – ein Agent nie
            ba.fix_freigeben(self.con, self.pid, "CC1", self.a)
        with self.assertRaisesRegex(kern.AmwFehler, "nicht im Sammelstand"):
            ba.fix_freigeben(self.con, self.pid, kern.ENTWICKLER, 99999)
        ba.fix_freigeben(self.con, self.pid, kern.ENTWICKLER, self.a)
        self.assertEqual(len(self.runde(TAG)), 1)                                          # jederzeit, auch tagsüber
        (e,) = self.angestossen()
        self.assertEqual((e["art"], e["fix"]), ("fix", [self.a]))
        ende, aufrufe = self.los_mit_spion()
        self.assertEqual(ende, "ausgeliefert")
        self.assertEqual([k.get("klick_basis", "Vorgabe") for k in aufrufe], ["Vorgabe"])
        self.assertEqual([k.get("nur_module") for k in aufrufe], [["test_plus"]])          # #40428: Kurztest – nur die Module des Fixes
        (_, _, sha), = self.ausgeliefert
        self.assertEqual(self.git("show", f"{sha}:lib/a.py"), "A = 1")
        self.assertNotIn("lib/b.py", self.git("ls-tree", "-r", "--name-only", sha))          # nur der Fix, b wartet auf die Nacht
        self.assertEqual(self.runde(TAG), [])                                              # der Fix ist draußen – nichts mehr

    def test_von_hand_nur_der_mensch(self):
        for wer in ("TL", "CC1"):
            with self.assertRaisesRegex(kern.AmwFehler, "Bündel von Hand nur der Mensch"):
                ba.anstossen(self.con, self.pid, wer, "von Hand", starten=lambda pid: 4711)
        self.assertEqual(ba.anstossen(self.con, self.pid, kern.ENTWICKLER, "von Hand", starten=lambda pid: 4711)["starter"], 4711)
        self.assertEqual(self.angestossen()[-1]["art"], "hand")
