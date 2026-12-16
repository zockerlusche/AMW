"""A3020 (B3091 2/3, Marcel 15.12. W2720: gleiche Funktionen für alle Projekte): Bündel-Kette und Fix-OK über den TL.
1. Fix-OK über den TL (amw freigabe fix A… --von <TL> --wortlaut W<nr>) gilt in jedem Projekt gleich: der Co-Entwickler des Projekts,
   belegt mit einem Wortlaut des Menschen aus genau diesem Projekt (< 24 h) – dieselben Prüfungen, dasselbe Protokoll wie im Projekt AMW.
2. Die Bündel-Runde stößt in jedem Projekt dieselben Schritte an. A3077: ob das Live wartet, solange p-Pakete laufen (live_wartet hält
   neue p-Starts an), sagt die Projekt-Einstellung live_wartung – nicht mehr, ob es die AMW ist; ohne sie geht ein Projekt trotzdem live
   und lässt den Schalter des Wächters in Ruhe.
Echter Weg mit temporärem Repo wie test_a2438_teststufen_nacht (Basis ohne deren Tests)."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import os
from unittest import mock

from amw import buendel_auslieferung as ba, db, einrichtung, kern, waechter, wissen
from tests import test_a2123_buendel_ohne_agent as a2123, test_a2438_teststufen_nacht as a2438


class Grund(a2123.Grund):
    """Zwei grüne p-Pakete im Sammelstand, langer Volltest (sonst bündelt es sofort) – wie a2438.Teststufen."""

    def setUp(self):
        super().setUp()
        from tests.test_a2456_sofort_buendeln import volltest
        volltest(self.con, self.pid, 50)
        self.a = self.p_paket("Plus", a2123.T1, {"lib/a.py": "A = 1\n", "tests/test_plus.py": a2438.TEST_PLUS})
        self.b = self.p_paket("Minus", a2123.T2, {"lib/b.py": "B = 1\n"})
        self.addCleanup(waechter.live_wartet_aus)

    def runde(self, wartung=None, p=False):
        if wartung is not None:                                                             # A3077: die Einstellung, nicht der Ordner
            kern.projekt_einstellen(self.con, self.pid, "TL", live_wartung="an" if wartung else "aus")
        with mock.patch.object(waechter, "p_laufend", return_value=p):
            return ba.runde(self.con, jetzt=a2438.TAG, starten=[].append)

    def angestossen(self):
        return [(e["art"], e["pakete"]) for e in self.ereignisse() if e.get("schritt") == "angestossen"]


class FixOkTl(Grund):
    """Ein Projekt, das nicht die AMW ist (temporärer Ordner)."""

    def setUp(self):
        super().setUp()
        ordner = kern.projekt_ordner(self.con, self.pid)
        assert ordner
        self.assertNotEqual(os.path.normcase(os.path.abspath(ordner)), os.path.normcase(os.path.abspath(einrichtung.WURZEL)))
        kern.agent_neu(self.con, self.pid, "CoTL")                                          # der TL = Co-Entwickler (B2995)
        kern.projekt_einstellen(self.con, self.pid, "TL", co_entwickler="CoTL")

    def w(self, pid=None):
        return wissen.wortlaut_neu(self.con, pid or self.pid, "TL", "ja, A als Fix live", "chat-tl")

    def fix_texte(self):
        return [r[0] for r in self.con.execute("SELECT text FROM plan_ereignis WHERE projekt_id = ? AND art = ?", (self.pid, ba.FIX))]

    def test_tl_mit_wortlaut_auch_ausserhalb_der_amw(self):
        w = self.w()
        ba.fix_freigeben_lead(self.con, self.pid, "CoTL", self.a, f"W{w}")
        (t,) = self.fix_texte()
        self.assertIn(f"(über CoTL, W{w})", t)
        self.assertEqual(len(self.runde()), 1)
        self.assertEqual(self.angestossen(), [(ba.LIVE, [self.a, self.b])])

    def test_derselbe_weg_wie_im_projekt_amw(self):
        w = self.w()
        for wurzel in (kern.projekt_ordner(self.con, self.pid), einrichtung.WURZEL):    # A3076: der Ordner der AMW spielt keine Rolle
            with self.subTest(wurzel=wurzel), mock.patch.object(einrichtung, "WURZEL", wurzel):
                ba.fix_freigeben_lead(self.con, self.pid, "CoTL", self.a, f"W{w}")
        a, b = self.fix_texte()
        self.assertEqual(a, b)

    def test_pruefungen_gelten_hier_wie_dort(self):
        w = self.w()
        for wer in ("TL", "CC1"):                                                           # der Lead und ein Agent nicht
            with self.subTest(wer=wer), self.assertRaisesRegex(kern.AmwFehler, "nur der TL"):
                ba.fix_freigeben_lead(self.con, self.pid, wer, self.a, f"W{w}")
        with db.schreiben(self.con):
            anderes = db.einfuegen(self.con, "projekt", name="SweepIt3D", angelegt_utc=db.jetzt())
        kern.agent_neu(self.con, anderes, "TL", rolle="lead")                               # er erfasst dort den Wortlaut
        fremd = self.w(pid=anderes)
        with self.assertRaises(kern.AmwFehler) as f:                                       # ein Wortlaut aus einem anderen Projekt
            ba.fix_freigeben_lead(self.con, self.pid, "CoTL", self.a, f"W{fremd}")
        self.assertIn(f"W{fremd}", str(f.exception))
        self.assertNotIn("AMW", str(f.exception))                                          # nennt dieses Projekt, nicht die AMW
        self.assertEqual(self.fix_texte(), [])


class RundeGleich(Grund):
    def test_ohne_p_pakete_projekt(self):
        self.assertEqual(len(self.runde(wartung=False)), 1)
        self.assertEqual(self.angestossen(), [(ba.LIVE, [self.a, self.b])])

    def test_ohne_p_pakete_mit_wartung_dieselben_schritte(self):
        self.assertEqual(len(self.runde(wartung=True)), 1)
        self.assertEqual(self.angestossen(), [(ba.LIVE, [self.a, self.b])])
        self.assertIsNone(waechter.live_wartet())

    def test_mit_p_paketen_geht_ein_projekt_live(self):
        """Ohne live_wartung geht ein Projekt live und hält keine p-Starts an."""
        self.assertEqual(len(self.runde(wartung=False, p=True)), 1)
        self.assertEqual(self.angestossen(), [(ba.LIVE, [self.a, self.b])])
        self.assertIsNone(waechter.live_wartet())

    def test_mit_p_paketen_wartet_nur_mit_wartung(self):
        """A3077: mit live_wartung wartet das Live, solange p-Pakete laufen – für jedes Projekt gleich."""
        self.assertEqual(self.runde(wartung=True, p=True), [])
        self.assertEqual(self.angestossen(), [])
        lw = waechter.live_wartet()
        assert lw is not None
        self.assertEqual(lw["pakete"], [self.a, self.b])
