"""A2371 (Leitstand neu 1/4, Mockup D2646 Fassung 6, Marcel B2954): oben nur die drei Knöpfe (Pausieren, Bildschirm, Notbremse) und
ein Zustandswort nur bei Störung; Warnungen als Werte statt Sätze, leer = unsichtbar; „Für dich“ als eine Zeile mit Zahl und
„Öffnen ›“ zur eigenen Seite; Zahlen-Zeile mit 5 Werten (Fortschritt, fertig etwa, Versionen heute, Woche, Kosten). Reihenfolge von
oben nach unten wie im Mockup. Rundgang PC/Handy."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
from unittest import mock

from tests.test_a2214_jetzt_seite import Jetzt

FERTIG = "document.querySelector('.ls-zahlen:not(.platz)') && document.querySelector('.ls-kopf')"
KNAPP = [{"laufwerk": "C:", "frei_gb": 39.0, "gesamt_gb": 464.7, "frei_prozent": 8.4, "stufe": "gelb", "projekte": [], "daten": True}]


class Kopf(Jetzt):
    def setUp(self):
        super().setUp()
        self.platte = mock.patch("amw.platte.laufwerke", return_value=[])             # nicht das echte Laufwerk dieses PCs
        self.platte.start()
        self.addCleanup(self.platte.stop)

    def test_alle_drei_still_und_hintergrund(self):
        self.skipTest("geerbt – läuft in test_a2214_jetzt_seite")

    def test_knoepfe_oben_ohne_zustandswort_im_normalbetrieb(self):
        for g in ("pc", "handy"):
            self.groesse(g)
            self.oeffnen("start", FERTIG)
            knoepfe = self.tab.js("[...document.querySelectorAll('.ls-kopf .ls-knoepfe button')].map(b => b.textContent.trim())")
            self.assertEqual(len(knoepfe), 3, g)
            self.assertEqual(knoepfe[0].lower(), "pausieren", g)
            self.assertIn("bildschirm", knoepfe[1].lower(), g)
            self.assertEqual(knoepfe[2].lower(), "notbremse", g)
            self.assertFalse(self.tab.js("!!document.querySelector('.ls-kopf .ls-wort')"), g)            # läuft normal: kein Wort

    def test_zustandswort_bei_pause(self):
        from amw import leitstand
        echt = leitstand.system

        def pause(con, pid):
            s = echt(con, pid)
            s["status"] = dict(s["status"], zustand="pause", grund="hand")
            return s
        with mock.patch("amw.leitstand.system", side_effect=pause):
            self.groesse("pc")
            self.oeffnen("start", FERTIG + " && document.querySelector('.ls-kopf .ls-wort')")
            self.assertEqual(self.tab.js("document.querySelector('.ls-kopf .ls-wort').textContent.trim()"), "Pause")

    def test_warnungen_als_werte_leer_unsichtbar(self):
        self.groesse("pc")
        self.oeffnen("start", FERTIG)
        self.assertFalse(self.tab.js("!!document.querySelector('.ls-warnungen')"))                    # keine Warnung: kein Kasten
        self.platte.stop()
        with mock.patch("amw.platte.laufwerke", return_value=KNAPP):
            self.oeffnen("start", FERTIG + " && document.querySelector('.ls-warnungen')")
            w = " ".join(self.tab.js("document.querySelector('.ls-warnungen').innerText").split())
            self.assertIn("C: 39 GB frei (8,4 %)", w)                                                  # Wert, kein Satz
            self.assertNotIn("wird knapp", w)
        self.platte.start()

    def test_fuer_dich_eine_zeile_und_eigene_seite(self):
        self.groesse("pc")
        self.oeffnen("start", FERTIG)
        zeile = " ".join(self.tab.js("document.querySelector('.ls-fuer-zeile').innerText").split())
        self.assertRegex(zeile, r"Für dich\s*\d+")
        self.assertIn("Öffnen ›", zeile)
        self.assertFalse(self.tab.js("!!document.querySelector('#inhalt #fuer-dich')"))                 # die Einzelheiten nicht im Leitstand
        self.tab.js("document.querySelector('.ls-fuer-zeile a').click()")
        self.warten("document.querySelector('#fuer-dich')", 10)                                        # eigene Seite mit allem, was zu tun ist
        self.assertEqual(self.tab.js("zustand.sicht"), "fuerdich")

    def test_zahlen_zeile_mit_fuenf_werten(self):
        for g in ("pc", "handy"):
            self.groesse(g)
            self.oeffnen("start", FERTIG)
            werte = self.tab.js("[...document.querySelectorAll('.ls-zahlen > div > b')].map(b => b.textContent.trim())")
            self.assertEqual(len(werte), 5, (g, werte))
            self.assertTrue(werte[0].endswith("%"), werte)                                             # Fortschritt
            self.assertIn("Version", werte[2], werte)                                                  # Versionen heute
            self.assertIn("% Woche", werte[3], werte)                                                  # Wochenlimit
            self.assertIn("$", werte[4], werte)                                                        # Kosten heute
            self.assertNotIn("Zahlen", self.tab.js("document.querySelector('.ls-zahlen').innerText"))  # keine Überschrift

    def test_reihenfolge_von_oben_nach_unten(self):
        with mock.patch("amw.platte.laufwerke", return_value=KNAPP):
            for g in ("pc", "handy"):
                self.groesse(g)
                self.oeffnen("start", FERTIG + " && document.querySelector('.ls-warnungen')")
                oben = self.tab.js("['.ls-kopf', '.ls-warnungen', '.ls-fuer-zeile', '.ls-zahlen']"
                                   ".map(s => Math.round(document.querySelector(s).getBoundingClientRect().top + scrollY))")
                self.assertEqual(oben, sorted(oben), g)
