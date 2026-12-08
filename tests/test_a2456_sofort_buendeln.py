"""A2456 (Marcel 06.12. 00:19, TL #40834, TH188 „AMW entscheidet selbst, wann gebündelt wird“, Teil 1): ein Projekt mit kurzem
Volltest bündelt tagsüber sofort, sobald ein Paket bereit ist – ein langer Volltest (AMW ~50 min) weiter nur nachts (A2438).
Kurz = Median der letzten grünen Gesamtläufe ≤ buendel_sofort_min (Projekteinstellung, Vorgabe 10); ohne Messung: kurz.
Ein Fix mit OK des Menschen bleibt wie gehabt. Die AMW-Karte nennt, wann gebündelt wird."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import datetime
import os
import unittest

from amw import buendel_auslieferung as ba, db, kern, leitstand_amw
from tests.test_a2123_buendel_ohne_agent import Grund as A2123
from tests.test_a2438_teststufen_nacht import NACHT, TAG
from tests.test_buendel_zusammensetzen import T1

UTC = datetime.timezone.utc
WURZEL = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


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

    def wartet(self):
        w = leitstand_amw._wartet(self.con, self.pid)
        assert w is not None
        return w

    def angestossen(self):
        return [e for e in self.ereignisse() if e.get("schritt") == "angestossen"]


class Wann(Grund):
    def test_kurzer_und_langer_volltest_gehen_sofort_live(self):
        """A2467 (B3010 Punkt 1): die Wann-Regel (kurz sofort, lang nachts) ist abgelöst – grün geht immer in der nächsten Runde live."""
        volltest(self.con, self.pid, 50)
        a = self.p_paket("Brett", T1, {"lib/a.py": "A = 1\n"})
        self.assertEqual(len(self.runde(TAG)), 1)
        (e,) = self.angestossen()
        self.assertEqual((e["art"], e["pakete"]), (ba.LIVE, [a]))
        self.assertEqual(self.gestartet, [self.pid])

    def test_kein_neuer_anstoss_fuer_dieselben_pakete_nach_abbruch(self):
        """Endet ein Sofort-Ablauf ohne Auslieferung (Konflikt, Abbruch), stößt die Runde dieselben Pakete nicht immer wieder an."""
        self.p_paket("Brett", T1, {"lib/a.py": "A = 1\n"})
        self.assertEqual(len(self.runde()), 1)
        ba._ereignis(self.con, self.pid, ba.ART, schritt="abgebrochen", grund="Test")
        sperre = ba.ablauf_sperre(self.con, self.pid)
        assert sperre is not None
        ba.sperre_frei(self.con, sperre["id"], "Test")
        self.assertEqual(self.runde(), [])
        self.assertEqual(len(self.angestossen()), 1)
        self.p_paket("Menü", T1, {"lib/b.py": "B = 1\n"})                                  # ein neues Paket: wieder sofort
        self.assertEqual(len(self.runde()), 1)


class Karte(Grund):
    def test_wartet_nennt_sofort_oder_nachts(self):
        volltest(self.con, self.pid, 50)
        self.p_paket("Brett", T1, {"lib/a.py": "A = 1\n"})
        self.runde()
        ba.wartet_merken(self.con, self.pid, [], ba.wann(self.con, self.pid))              # A2467: nichts bereit – die Karte sagt „live“
        self.assertEqual(self.wartet()["wann"], ba.LIVE)

    def test_start_nennt_bereite_und_fehlende(self):
        """A2433 Punkt 5 (in A2456, KR11 #40848): welche bereit sind, welche fehlen (Prüfbitte offen), neu bereit als Herzschlag-Zeile."""
        volltest(self.con, self.pid, 50)
        a = self.p_paket("Brett", T1, {"lib/a.py": "A = 1\n"})
        c = kern.aufgabe_neu(self.con, self.pid, "TL", "Menü", "CC1", "Interaktiv, Grund: Test")
        with db.schreiben(self.con):
            db.einfuegen(self.con, "pruefung", projekt_id=self.pid, aufgabe_id=c, zweig="menue", sha="c" * 40, bauer="CC1", pruefer="TL",
                         ergebnis="offen", angefragt_utc=db.jetzt())
        ba.wartet_merken(self.con, self.pid, [a], ba.wann(self.con, self.pid))             # A2467: die Lage, wie die Runde sie schreibt
        w = self.wartet()
        self.assertEqual((w["pakete"], w["fehlen"], w["bereit"], w["n"]), ([a], [c], 1, 2))
        h = [(z["art"], z["w"]) for z in leitstand_amw.karte(self.con, self.pid)["herzschlag"]]
        self.assertNotIn("wartet_neu", [x[0] for x in h])                                # A2516: kein „Bündel wartet“ im Herzschlag
        self.assertNotIn("buendel_n", ba.wann(self.con, self.pid))
        with self.assertRaises(kern.AmwFehler):
            kern.projekt_einstellen(self.con, self.pid, "TL", buendel_nacht="25:00")       # „Bündel nachts um“ nur HH:MM


class Einstellungen(Grund):
    """Einstellungen › Auslieferung. A2467 (CCamwTL #41322): grün geht sofort live – „Sofort bündeln bis“ ist raus, „Bündel nachts um“
    heißt „Volltest nachts um“ und stellt den Nacht-Volltest auf main ein (klick_nacht). Ohne Browser: Werte und Felder."""

    def test_werte_mit_vorgabe_und_gespeichert(self):
        from amw import workbench
        k = workbench._einst_konzept(self.con, self.pid, {})
        self.assertEqual(k["klick_nacht"], "")                                                 # leer = 02:00 (Platzhalter)
        self.assertFalse({"buendel_sofort_min", "buendel_nacht"} & set(k))
        kern.projekt_einstellen(self.con, self.pid, "TL", klick_nacht="03:30")
        self.assertEqual(workbench._einst_konzept(self.con, self.pid, {"klick_nacht": "03:30"})["klick_nacht"], "03:30")

    def test_felder_der_gruppe_auslieferung(self):
        with open(os.path.join(WURZEL, "amw", "workbench", "skript", "16-einstellungen-zahnrad.js"), encoding="utf-8") as f:
            js = f.read()
        for k in ("e_volltest_nacht", '"klick_nacht"'):
            self.assertIn(k, js)
        for k in ("e_buendel_sofort", "e_buendel_nacht", '"buendel_sofort_min"', '"buendel_nacht"', 't("e_buendel_n")', 't("e_buendel_x_h")'):
            self.assertNotIn(k, js)


class Hilfe(unittest.TestCase):
    """Die Hilfe „Wann wird ausgeliefert?“ – A2467 (B3010): grün geht in der nächsten Minute live, der Kurztest ist der Beleg; kein
    Sammelstand bis zur Nacht und keine Wann-Regel mehr – DE/EN, online."""
    FRAGE = {"de": "### Wann wird ausgeliefert?", "en": "### When does a release go live?"}

    def abschnitt(self, spr):
        pfad = ("doc", "hilfe", "schwere-laeufe.md") if spr == "de" else ("doc", "hilfe", "en", "schwere-laeufe.md")
        with open(os.path.join(WURZEL, *pfad), encoding="utf-8") as f:
            t = f.read()
        return t.split(self.FRAGE[spr], 1)[1].split("\n### ", 1)[0]

    def test_gruen_geht_in_der_naechsten_minute_live(self):
        for spr, worte in (("de", ("nächsten Minute", "Kurztest", "klick_nacht")), ("en", ("next minute", "quick test", "klick_nacht"))):
            a = self.abschnitt(spr)
            for wort in worte:
                self.assertIn(wort, a, (spr, wort))
            for alt in ("buendel_sofort_min", "buendel_nacht", "Sammelstand", "pending set"):
                self.assertNotIn(alt, a, (spr, alt))

    def test_online_gebaut(self):
        for spr in ("de", "en"):
            with open(os.path.join(WURZEL, "web", "hilfe", f"schwere-laeufe.{spr}.json"), encoding="utf-8") as f:
                t = f.read()
            self.assertNotIn("buendel_sofort_min", t, spr)
            self.assertIn("klick_nacht", t, spr)
