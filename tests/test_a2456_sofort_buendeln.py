"""A2456 (Marcel 06.12. 00:19, TL #40834, TH188 „AMW entscheidet selbst, wann gebündelt wird“, Teil 1): ein Projekt mit kurzem
Volltest bündelt tagsüber sofort, sobald ein Paket bereit ist – ein langer Volltest (AMW ~50 min) weiter nur nachts (A2438).
Kurz = Median der letzten grünen Gesamtläufe ≤ buendel_sofort_min (Projekteinstellung, Vorgabe 10); ohne Messung: kurz.
Ein Fix mit OK des Menschen bleibt wie gehabt. Die AMW-Karte nennt, wann gebündelt wird."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import datetime

from amw import buendel_auslieferung as ba, db, kern, leitstand_amw
from tests.test_a2123_buendel_ohne_agent import Grund as A2123
from tests.test_a2438_teststufen_nacht import NACHT, TAG
from tests.test_buendel_zusammensetzen import T1

UTC = datetime.timezone.utc


def volltest(con, pid, minuten, rc=0, n=3):
    """n frühere Gesamtläufe des Projekts mit dieser Dauer (wie der Bündel-Ablauf sie beschreibt)."""
    ende = datetime.datetime.now(UTC) - datetime.timedelta(days=1)
    for _ in range(n):
        with db.schreiben(con):
            db.einfuegen(con, "lauf", projekt_id=pid, agent="AMW", beschreibung="Gesamtlauf Bündel 0.1.0 @abcdef12", status="fertig", rc=rc,
                         angemeldet_utc=(ende - datetime.timedelta(minutes=minuten)).strftime("%Y-%m-%dT%H:%M:%SZ"),
                         start_utc=(ende - datetime.timedelta(minutes=minuten)).strftime("%Y-%m-%dT%H:%M:%SZ"),
                         ende_utc=ende.strftime("%Y-%m-%dT%H:%M:%SZ"))


class Grund(A2123):
    def setUp(self):
        super().setUp()
        self.an()
        self.gestartet = []

    def runde(self, jetzt=TAG):
        return ba.runde(self.con, jetzt=jetzt, starten=self.gestartet.append)

    def angestossen(self):
        return [e for e in self.ereignisse() if e.get("schritt") == "angestossen"]


class Wann(Grund):
    def test_kurzer_volltest_tagsueber_sofort(self):
        volltest(self.con, self.pid, 1)
        a = self.p_paket("Brett", T1, {"lib/a.py": "A = 1\n"})
        self.assertEqual(len(self.runde()), 1)
        (e,) = self.angestossen()
        self.assertEqual((e["art"], e["pakete"]), ("sofort", [a]))
        self.assertEqual(self.gestartet, [self.pid])

    def test_ohne_messung_sofort(self):
        self.p_paket("Brett", T1, {"lib/a.py": "A = 1\n"})
        self.assertEqual(len(self.runde()), 1)
        self.assertEqual(self.angestossen()[-1]["art"], "sofort")

    def test_langer_volltest_nur_nachts(self):
        volltest(self.con, self.pid, 50)
        self.p_paket("Brett", T1, {"lib/a.py": "A = 1\n"})
        self.assertEqual(self.runde(TAG), [])
        self.assertEqual(self.angestossen(), [])
        self.assertEqual(len(self.runde(NACHT)), 1)
        self.assertEqual(self.angestossen()[-1]["art"], "nacht")

    def test_rote_laeufe_zaehlen_nicht_und_schwelle_einstellbar(self):
        volltest(self.con, self.pid, 50)
        volltest(self.con, self.pid, 1, rc=1, n=5)                                         # rot: zählt nicht für die Dauer
        self.p_paket("Brett", T1, {"lib/a.py": "A = 1\n"})
        self.assertEqual(self.runde(), [])
        kern.projekt_einstellen(self.con, self.pid, "TL", buendel_sofort_min="60")
        self.assertEqual(len(self.runde()), 1)

    def test_kein_neuer_anstoss_fuer_dieselben_pakete_nach_abbruch(self):
        """Endet ein Sofort-Ablauf ohne Auslieferung (Konflikt, Abbruch), stößt die Runde dieselben Pakete nicht immer wieder an."""
        self.p_paket("Brett", T1, {"lib/a.py": "A = 1\n"})
        self.assertEqual(len(self.runde()), 1)
        ba._ereignis(self.con, self.pid, ba.ART, schritt="abgebrochen", grund="Test")
        ba.sperre_frei(self.con, ba.ablauf_sperre(self.con, self.pid)["id"], "Test")
        self.assertEqual(self.runde(), [])
        self.assertEqual(len(self.angestossen()), 1)
        self.p_paket("Menü", T1, {"lib/b.py": "B = 1\n"})                                  # ein neues Paket: wieder sofort
        self.assertEqual(len(self.runde()), 1)


class Karte(Grund):
    def test_wartet_nennt_sofort_oder_nachts(self):
        volltest(self.con, self.pid, 50)
        self.p_paket("Brett", T1, {"lib/a.py": "A = 1\n"})
        self.runde()
        w = leitstand_amw._wartet(self.con, self.pid)
        self.assertEqual((w["wann"], w["nacht"], w["volltest_min"]), ("nacht", "02:00", 50))
        kern.projekt_einstellen(self.con, self.pid, "TL", buendel_nacht="04:00")
        self.runde()
        self.assertEqual(leitstand_amw._wartet(self.con, self.pid)["nacht"], "04:00")
        self.assertEqual(ba.wann(self.con, self.pid), {"wann": "nacht", "volltest_min": 50, "nacht": "04:00", "schwelle": 10})
        kern.projekt_einstellen(self.con, self.pid, "TL", buendel_sofort_min="60")
        self.assertEqual(ba.wann(self.con, self.pid)["wann"], "sofort")
