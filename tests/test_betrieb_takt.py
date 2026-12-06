"""A2355 (TH156 Regel 10, Verfahren aus A2217): Betrieb bleibt beim stillen Neuzeichnen im Takt ruhig. Im Teil Verbrauch sind
„30 Tage“ bei „Wofür das Geld geht“ und der Reiter „Agenten“ gewählt – eine Takt-Runde: nichts wird neu gebaut, was gleich blieb
(dasselbe Element), die Wahl bleibt stehen, nichts springt, keine Ladeanzeige. Danach greifen die Knöpfe in die sichtbare Seite."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import time

from tests.rundgang import Rundgang
from tests.test_leitstand_scroll import LADER

ALT = "for (const e of document.querySelectorAll('#inhalt *')) e.__alt = true; true"
ANL = "document.querySelector('#inhalt .anl-tage button:nth-child({n})')"   # 1, 7, 30 Tage = 1., 2., 3. Knopf
VT = "document.querySelector('#inhalt .vt-teile button[data-teil=\"{x}\"]')"


class BetriebTakt(Rundgang):
    def takt(self):
        self.tab.js("zeige('betrieb', true); true")
        time.sleep(1)
        self.warten("!document.querySelector('main[aria-hidden]')", 15)

    def test_verbrauch_wahl_bleibt_und_knoepfe_greifen(self):
        self.groesse("pc")
        self.oeffnen("betrieb")
        self.tab.js("zumBetrieb('verbrauch'); true")
        self.stabil(f"{ANL.format(n=3)} && {VT.format(x='agenten')}", ruhe=1, sekunden=15)
        self.tab.js(f"{ANL.format(n=3)}.click(); true")
        self.warten(f"{ANL.format(n=3)}.classList.contains('an')")
        self.tab.js(f"{VT.format(x='agenten')}.click(); true")
        self.warten(f"{VT.format(x='agenten')}.classList.contains('an')")
        self.assertTrue(self.tab.js("STILL_TAUSCHEN.has('betrieb')"))
        self.assertTrue(self.tab.js(LADER))
        self.tab.js(ALT)
        self.takt()
        self.assertEqual(self.tab.js("document.querySelectorAll('main').length"), 1)
        for teil in (".anl-teil", ".vt", ".vt-inhalt", ".seitenkopf"):                 # was gleich blieb, ist dasselbe Element
            self.assertTrue(self.tab.js(f"document.querySelector('#inhalt {teil}').__alt === true"), teil)
        self.assertTrue(self.tab.js(f"{ANL.format(n=3)}.classList.contains('an')"))    # die Wahl bleibt (vorher: wieder 7 Tage)
        self.assertTrue(self.tab.js(f"{VT.format(x='agenten')}.classList.contains('an')"))
        self.assertEqual(self.tab.js("window.__lader"), 0)                              # keine Ladeanzeige im Takt
        self.tab.js(f"{VT.format(x='warten')}.click(); true")                           # die Knöpfe greifen in die sichtbare Seite
        self.warten(f"{VT.format(x='warten')}.classList.contains('an') && !{VT.format(x='agenten')}.classList.contains('an')")
        self.tab.js(f"{ANL.format(n=1)}.click(); true")
        self.warten(f"{ANL.format(n=1)} && {ANL.format(n=1)}.classList.contains('an')")
        self.assertEqual(self.tab.js("zustand.anlTage"), 1)
        self.assertEqual(self.tab.js("document.querySelectorAll('#inhalt .anl-teil').length"), 1)


if __name__ == "__main__":
    import unittest
    unittest.main()
