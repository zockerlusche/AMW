"""A2313 (Fund aus P1009): am PC ragte die Spalte XL der Empfehlungs-Tabelle (Einstellungen › Modelle und Kosten) über die Karte – die
Auswahlfelder waren rechts abgeschnitten. Jetzt steht die Beschriftung über der Tabelle; jedes Auswahlfeld liegt bei 1440 und 1280 px
ganz in der Karte, am Handy bleibt die Zeilenliste (A2306). Bilder PC hell/dunkel über AMW_RUNDGANG_BILDER."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner

from tests.rundgang import Rundgang

BEREIT = "document.querySelectorAll('.eg-inhalt[data-g=modelle] .empf-tabelle select').length === 12 && !document.getElementById('ladeanzeige')"
# je Auswahlfeld: ragt es rechts über die Karte oder über den sichtbaren Teil seines Behälters (overflow)?
RAENDER = """(() => { const karte = document.querySelector('.eg-inhalt[data-g=modelle] .empf-tabelle').closest('.karte').getBoundingClientRect();
  const huelle = document.querySelector('.eg-inhalt[data-g=modelle] .empf-tabelle').parentElement.getBoundingClientRect();
  return [...document.querySelectorAll('.eg-inhalt[data-g=modelle] .empf-tabelle select')].map(s => { const r = s.getBoundingClientRect();
    return { k: s.getAttribute('aria-label'), raus: Math.round(Math.max(r.right - karte.right, r.right - huelle.right)) }; }).filter(x => x.raus > 0); })()"""


class ModellePc(Rundgang):
    def breite(self, px):
        self.groesse("pc")
        self.tab.senden("Emulation.setDeviceMetricsOverride", width=px, height=900, deviceScaleFactor=1, mobile=False)

    def test_jedes_auswahlfeld_in_der_karte(self):
        for px in (1440, 1280):
            with self.subTest(px=px):
                self.breite(px)
                self.oeffnen("einstellungen-modelle", BEREIT)
                self.assertEqual(self.tab.js(RAENDER), [], f"{px} px")
                self.assertFalse(self.tab.js("(() => { const h = document.querySelector('.eg-inhalt[data-g=modelle] .empf-tabelle').parentElement;"
                                             " return h.scrollWidth > h.clientWidth + 1; })()"), f"{px} px: Tabelle scrollt seitwärts")

    def test_handy_bleibt_zeilenliste(self):
        self.groesse("handy")
        self.oeffnen("einstellungen-modelle", BEREIT)
        zeilen = "document.querySelectorAll('.eg-inhalt[data-g=modelle] .empf-tabelle tr')"
        self.assertEqual(self.tab.js(f"[...{zeilen}].map(z => getComputedStyle(z).display)"), ["none", "block", "block", "block"])   # A2306: Kopf aus, je Art ein Block

    def test_bilder(self):
        for th in ("hell", "dunkel"):
            self.assertEqual(self.besuchen("einstellungen-modelle", "a2313-modelle", bereit=BEREIT, g="pc", t=th), [], th)


if __name__ == "__main__":
    import unittest
    unittest.main()
