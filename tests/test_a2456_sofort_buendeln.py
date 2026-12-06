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
        w = self.wartet()
        self.assertEqual((w["wann"], w["nacht"], w["volltest_min"]), ("nacht", "02:00", 50))
        kern.projekt_einstellen(self.con, self.pid, "TL", buendel_nacht="04:00")
        self.runde()
        self.assertEqual(self.wartet()["nacht"], "04:00")
        self.assertEqual(ba.wann(self.con, self.pid), {"wann": "nacht", "volltest_min": 50, "nacht": "04:00", "schwelle": 10})
        kern.projekt_einstellen(self.con, self.pid, "TL", buendel_sofort_min="60")
        self.assertEqual(ba.wann(self.con, self.pid)["wann"], "sofort")

    def test_start_nennt_bereite_und_fehlende(self):
        """A2433 Punkt 5 (in A2456, KR11 #40848): welche bereit sind, welche fehlen (Prüfbitte offen), neu bereit als Herzschlag-Zeile."""
        volltest(self.con, self.pid, 50)
        a = self.p_paket("Brett", T1, {"lib/a.py": "A = 1\n"})
        c = kern.aufgabe_neu(self.con, self.pid, "TL", "Menü", "CC1", "Interaktiv, Grund: Test")
        with db.schreiben(self.con):
            db.einfuegen(self.con, "pruefung", projekt_id=self.pid, aufgabe_id=c, zweig="menue", sha="c" * 40, bauer="CC1", pruefer="TL",
                         ergebnis="offen", angefragt_utc=db.jetzt())
        self.runde()
        w = self.wartet()
        self.assertEqual((w["pakete"], w["fehlen"], w["bereit"], w["n"]), ([a], [c], 1, 2))
        h = [(z["art"], z["w"]) for z in leitstand_amw.karte(self.con, self.pid)["herzschlag"]]
        self.assertIn(("wartet_neu", {"a": f"A{a}", "k": 1, "n": 2}), h)
        self.assertNotIn("buendel_n", ba.wann(self.con, self.pid))
        with self.assertRaises(kern.AmwFehler):
            kern.projekt_einstellen(self.con, self.pid, "TL", buendel_nacht="25:00")       # „Bündel nachts um“ nur HH:MM


class Einstellungen(Grund):
    """Einstellungen › Auslieferung: „Sofort bündeln bis Testdauer“ und „Bündel nachts um“ statt „Bündel ab Paketen“/„spätestens nach“.
    Die Seitenprobe stand in test_a2166_einstellungen (mit A2459 gelöscht, CCamwTL #41065) – hier ohne Browser: Werte und Felder."""

    def test_werte_mit_vorgabe_und_gespeichert(self):
        from amw import workbench
        k = workbench._einst_konzept(self.con, self.pid, {})
        self.assertEqual((k["buendel_sofort_min"], k["buendel_nacht"]), (10, "02:00"))
        kern.projekt_einstellen(self.con, self.pid, "TL", buendel_sofort_min="5", buendel_nacht="03:30")
        k = workbench._einst_konzept(self.con, self.pid, {})
        self.assertEqual((k["buendel_sofort_min"], k["buendel_nacht"]), (5, "03:30"))

    def test_felder_der_gruppe_auslieferung(self):
        with open(os.path.join(WURZEL, "amw", "workbench", "skript", "16-einstellungen-zahnrad.js"), encoding="utf-8") as f:
            js = f.read()
        for k in ("e_buendel_sofort", "e_buendel_nacht", '"buendel_sofort_min"', '"buendel_nacht"'):
            self.assertIn(k, js)
        for k in ('t("e_buendel_n")', 't("e_buendel_x_h")', '"buendel_n"', '"buendel_x_h"'):
            self.assertNotIn(k, js)


class Hilfe(unittest.TestCase):
    """CCamwTL #40839: die Hilfe „Wann wird ausgeliefert?“ (A2446) nennt beide Wege – kurzer Volltest sofort, langer nachts – DE/EN, online."""
    FRAGE = {"de": "### Wann wird ausgeliefert?", "en": "### When does a release go live?"}

    def abschnitt(self, spr):
        pfad = ("doc", "hilfe", "schwere-laeufe.md") if spr == "de" else ("doc", "hilfe", "en", "schwere-laeufe.md")
        with open(os.path.join(WURZEL, *pfad), encoding="utf-8") as f:
            t = f.read()
        return t.split(self.FRAGE[spr], 1)[1].split("\n### ", 1)[0]

    def test_beide_wege_in_beiden_sprachen(self):
        for spr, nacht in (("de", "Einmal in der Nacht."), ("en", "Once a night.")):
            a = self.abschnitt(spr)
            for wort in ("buendel_sofort_min", "10", "buendel_nacht", "02:00"):
                self.assertIn(wort, a, (spr, wort))
            self.assertFalse(a.strip().startswith(nacht), spr)                         # nicht mehr „nur nachts“

    def test_online_gebaut(self):
        for spr in ("de", "en"):
            with open(os.path.join(WURZEL, "web", "hilfe", f"schwere-laeufe.{spr}.json"), encoding="utf-8") as f:
                self.assertIn("buendel_sofort_min", f.read(), spr)
