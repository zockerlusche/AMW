"""A2433 Punkt 4 (B2991, aus dem verworfenen A2435): Global vs. Projekt nur durch den Ort. Pausieren (wirkt rechnerweit: Pause für alles)
und Bildschirm freigeben stehen in der Kopfleiste neben der Projektauswahl, auf ALLEN Seiten; die Notbremse (je Projekt) bleibt im
Leitstand-Kopf. Rechte unverändert; online steuert man nicht (keine Knöpfe)."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import unittest

from amw import kern
from tests.rundgang import OnlineRundgang, Rundgang
from tests.test_leitstand_team import FERTIG

KOPF = "header #kopf-knoepfe"


class Kopf(Rundgang):
    def daten(self):
        kern.agent_neu(self.con, self.pid, "CC1")

    def knoepfe(self):
        return self.tab.js(f"[...document.querySelectorAll('{KOPF} button')].map(b => b.dataset.kopf)")

    def test_auf_leitstand_und_wissen_neben_der_projektauswahl(self):
        for g in ("pc", "handy"):
            with self.subTest(g=g):
                self.groesse(g)
                self.oeffnen("start", FERTIG)
                self.assertEqual(self.knoepfe(), ["pause", "schirm"])
                self.assertTrue(self.tab.js(f"document.querySelector('#projekt-chip').nextElementSibling === document.querySelector('{KOPF}')"))
                self.assertEqual(self.tab.js("[...document.querySelectorAll('.ls-kopf .ls-knoepfe button')].map(b => b.dataset.eg)"), ["halt"])
                self.assertTrue(self.tab.js(f"[...document.querySelectorAll('{KOPF} button')].every(b => b.getBoundingClientRect().right <= innerWidth"
                                            " && b.offsetWidth > 0)"))
                self.assertTrue(self.tab.js("document.documentElement.scrollWidth <= innerWidth"))
                self.oeffnen("wissen", "document.querySelector('#inhalt') && zustand.sicht === 'wissen'")
                self.warten(f"document.querySelectorAll('{KOPF} button').length === 2")
                self.assertEqual(self.knoepfe(), ["pause", "schirm"])
                self.assertFalse(self.tab.js("!!document.querySelector('[data-eg=halt]')"))                 # die Notbremse nur im Leitstand

    def test_pausieren_oeffnet_die_pause_fuer_alles(self):
        self.groesse("pc")
        self.oeffnen("wissen", "document.querySelector('#inhalt') && zustand.sicht === 'wissen'")
        self.warten(f"document.querySelector('{KOPF} [data-kopf=pause]')")
        self.tab.js(f"document.querySelector('{KOPF} [data-kopf=pause]').click(); 1")
        self.warten("document.querySelector('.dialog [data-eg=pause-an]')")                   # derselbe Dialog wie bisher (Rechte unverändert)


class Online(OnlineRundgang):
    def daten(self):
        kern.agent_neu(self.con, self.pid, "CC1")

    def test_online_keine_knoepfe(self):
        self.oeffnen("start", "zustand.sicht === 'start' && document.querySelector('#inhalt .ls-kopf') && !document.getElementById('ladeanzeige')")
        self.assertEqual(self.tab.js(f"document.querySelectorAll('{KOPF} button').length"), 0)


if __name__ == "__main__":
    unittest.main()
