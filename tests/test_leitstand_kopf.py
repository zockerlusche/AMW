"""A2371 (Leitstand neu 1/4, Mockup D2646 Fassung 6, Marcel B2954): oben nur die drei Knöpfe (Pausieren, Bildschirm, Notbremse) und
ein Zustandswort nur bei Störung; Warnungen als Werte statt Sätze, leer = unsichtbar; „Für dich“ als eine Zeile mit Zahl und
„Öffnen ›“ zur eigenen Seite; Zahlen-Zeile mit 5 Werten (Fortschritt, fertig etwa, Versionen heute, Woche, Kosten). Reihenfolge von
oben nach unten wie im Mockup. Rundgang PC/Handy."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
from unittest import mock

from amw import planung
from tests.rundgang import Rundgang

FERTIG = "document.querySelector('.ls-zahlen:not(.platz)') && document.querySelector('.ls-kopf')"
KNAPP = [{"laufwerk": "C:", "frei_gb": 39.0, "gesamt_gb": 464.7, "frei_prozent": 8.4, "stufe": "gelb", "projekte": [], "daten": True}]
ECK = {"wert": 42.0, "grenze": 95, "leer_utc": None, "reset_utc": "2030-01-07T07:00:00Z", "zustand": "laeuft", "dringend": False}


class Kopf(Rundgang):
    def daten(self):
        b = planung.bogen_neu(self.con, self.pid, "TL", "Laden", ziel="Z", abnahme="Vorführung")      # ohne Agenten: keine stille Warnung
        planung.bogen_status(self.con, self.pid, "TL", b, "aktiv")
        planung.schritt_setzen(self.con, self.pid, "TL", titel="Anmeldung", groesse="S", art="mechanisch", bogen_id=b)

    def setUp(self):
        super().setUp()
        for ziel, wert in (("amw.platte.laufwerke", []), ("amw.workbench._eck", ECK)):                 # nicht das echte Laufwerk/Konto
            p = mock.patch(ziel, return_value=wert)
            p.start()
            self.addCleanup(p.stop)

    def test_knoepfe_oben_ohne_zustandswort_im_normalbetrieb(self):
        for g in ("pc", "handy"):
            self.groesse(g)
            self.oeffnen("start", FERTIG)
            # A2433 Punkt 4 (B2991): Pausieren und Bildschirm wirken rechnerweit – sie stehen in der Kopfleiste; im Leitstand-Kopf die Notbremse
            knoepfe = self.tab.js("[...document.querySelectorAll('.ls-kopf .ls-knoepfe button')].map(b => b.textContent.trim())")
            self.assertEqual([k.lower() for k in knoepfe], ["notbremse"], g)
            kopf = self.tab.js("[...document.querySelectorAll('header #kopf-knoepfe button')].map(b => b.textContent.trim())")
            self.assertEqual(kopf[0].lower(), "pausieren", g)
            self.assertIn("bildschirm", kopf[1].lower(), g)
            self.assertFalse(self.tab.js("!!document.querySelector('.ls-kopf .ls-wort')"), g)            # läuft normal: kein Wort

    def test_zustandswort_bei_pause(self):
        from amw.leitstand import system as echt

        def pause(con, pid):
            s = echt(con, pid)
            s["status"] = dict(s["status"], zustand="pause", grund="hand")
            return s
        with mock.patch("amw.leitstand.system", side_effect=pause):
            self.groesse("pc")
            self.oeffnen("start", FERTIG + " && document.querySelector('.ls-kopf .ls-wort')")
            self.assertEqual(self.tab.js("document.querySelector('.ls-kopf .ls-wort').textContent.trim()"), "Pause")

    def test_a2430_knoepfe_bleiben_stehen(self):
        """A2430 (TL #40181, Marcel 12:24): wechselt der Zustand (kein Wort, Pause, Wochenlimit, Halt), bleiben die Knöpfe und die
        Höhe des Kopfs stehen – der Platz fürs Zustandswort ist fest reserviert (TH156 Regel 10)."""
        lage = ("(() => { const k = document.querySelector('.ls-kopf'); return [k.getBoundingClientRect().height,"
                " ...[...k.querySelectorAll('.ls-knoepfe button')].map(b => { const r = b.getBoundingClientRect(); return [r.left, r.top, r.width]; })]; })()")
        for g in ("pc", "handy"):
            self.groesse(g)
            self.oeffnen("start", FERTIG)
            self.stabil("document.querySelector('.ls-zahlen:not(.platz)')", ruhe=1)
            self.assertFalse(self.tab.js("!!document.querySelector('.ls-kopf .ls-wort')"), g)
            leer = self.tab.js(lage)
            for zustand, halt in (("pause", False), ("limit", False), ("wartung", False), (None, True)):
                self.tab.js(f"document.querySelector('.ls-wort-platz').replaceChildren(lsWort({{ halt: {'[1]' if halt else '[]'} }},"
                            f" {{ zustand: {zustand!r} }})); true".replace("None", "null"))
                self.assertTrue(self.tab.js("!!document.querySelector('.ls-kopf .ls-wort')"), (g, zustand))
                self.assertEqual(self.tab.js(lage), leer, (g, zustand, halt))

    def test_warnungen_als_werte_leer_unsichtbar(self):
        self.groesse("pc")
        self.oeffnen("start", FERTIG)
        self.assertFalse(self.tab.js("!!document.querySelector('.ls-warnungen')"))                    # keine Warnung: kein Kasten
        with mock.patch("amw.platte.laufwerke", return_value=KNAPP):
            self.oeffnen("start", FERTIG + " && document.querySelector('.ls-warnungen')")
            w = " ".join(self.tab.js("document.querySelector('.ls-warnungen').textContent").split())
            self.assertIn("C: 39 GB frei (8,4 %)", w)                                                  # Wert, kein Satz
            self.assertNotIn("wird knapp", w)

    def test_fuer_dich_eigene_seite_zeile_nur_mit_zahl(self):
        self.groesse("pc")
        self.oeffnen("start", FERTIG)
        n = int(self.tab.js("zustand.start.fragen_anzahl || 0"))                                      # A2677 (TH179 F5 Punkt 2): Zeile wieder da, bei 0 nicht
        self.assertEqual(self.tab.js("document.querySelectorAll('.ls-fuer-zeile').length"), 1 if n else 0, n)
        self.assertFalse(self.tab.js("!!document.querySelector('#inhalt #fuer-dich')"))                 # die Einzelheiten nicht im Leitstand
        self.tab.js("document.querySelector('nav a[data-sicht=fuerdich]').click()")                    # der Menüpunkt „Fragen“
        self.warten("document.querySelector('#fuer-dich')", 10)
        self.assertEqual(self.tab.js("zustand.sicht"), "fuerdich")

    def test_zahlen_zeile_mit_sechs_werten(self):                                               # A2678: dazu die Planer-Kosten
        for g in ("pc", "handy"):
            self.groesse(g)
            self.oeffnen("start", FERTIG)
            werte = self.tab.js("[...document.querySelectorAll('.ls-zahlen > div > b')].map(b => b.textContent.trim())")
            self.assertEqual(len(werte), 6, (g, werte))
            self.assertTrue(werte[0].endswith("%"), werte)                                             # Fortschritt
            self.assertIn("Version", werte[2], werte)                                                  # Versionen heute
            self.assertEqual(werte[3], "42 % Woche", werte)                                            # Wochenlimit
            self.assertIn("$", werte[4], werte)                                                        # Kosten heute
            self.assertEqual(werte[5], "–", werte)                                                     # A2678: heute kein Planer
            self.assertNotIn("Zahlen", self.tab.js("document.querySelector('.ls-zahlen').textContent"))  # keine Überschrift

    def test_reihenfolge_von_oben_nach_unten(self):
        with mock.patch("amw.platte.laufwerke", return_value=KNAPP):
            for g in ("pc", "handy"):
                self.groesse(g)
                self.oeffnen("start", FERTIG + " && document.querySelector('.ls-warnungen')")
                oben = self.tab.js("['.ls-kopf', '.ls-warnungen', '.ls-zahlen']"
                                   ".map(s => Math.round(document.querySelector(s).getBoundingClientRect().top + scrollY))")
                self.assertEqual(oben, sorted(oben), g)
