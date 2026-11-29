"""A2296 (TH156 Regel 8, Fund aus A2127): Der Rundgang ließ Tabellen in einer Hülle mit overflow-x:auto absichtlich durch – am Handy
war „Wartende Pakete“ breiter als der Schirm und niemand merkte es. Jetzt: am Handy (≤ HANDY_MAX px) ist eine seitwärts scrollende
Tabelle ein Fund, am PC nicht; Stellen aus AUSNAHME_HANDY_SEITWAERTS bleiben durch."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import unittest

from tests import rundgang
from tests.rundgang import Rundgang

FUND = "Tabelle scrollt seitwärts am Handy"
# Stand der Erhebung L4434 – die Ausnahmeliste darf nur schrumpfen (Lead #36116, wie FACH_SPERREN in test_sperrliste)
EINGEFROREN = {".tab-huelle.bt-anlass"}                                    # A2306: Modelle und Dienst behoben
PROBE = """(() => {
  const h = document.createElement('div');
  h.className = 'probe-huelle'; h.style.overflowX = 'auto';
  h.innerHTML = '<table class="tab"><tr>' + Array.from({length: 6}, (_, i) => '<td style="white-space:nowrap;padding:4px 12px">Spalte ' + i + ' mit langem Text</td>').join('') + '</tr></table>';
  const s = document.createElement('div');
  s.className = 'probe-schmal'; s.style.overflowX = 'auto';
  s.innerHTML = '<table><tr><td>kurz</td></tr></table>';
  document.querySelector('#inhalt').prepend(h, s);
  return true;
})()"""


class Ausnahmen(unittest.TestCase):
    def test_nur_schrumpfend(self):
        """Keine neue Ausnahme: nur Stellen aus der Erhebung, je mit Grund; behobene Stellen werden gestrichen."""
        self.assertLessEqual(set(rundgang.AUSNAHME_HANDY_SEITWAERTS), EINGEFROREN, "neue Tabelle seitwärts am Handy: bauen wie TH156 R8, "
                             "nicht in AUSNAHME_HANDY_SEITWAERTS eintragen")
        for sel, grund in rundgang.AUSNAHME_HANDY_SEITWAERTS.items():
            with self.subTest(sel=sel):
                self.assertTrue(grund.strip())
                self.assertNotIn("body", sel)                                  # genau eine Tabelle, nie eine ganze Seite


class HandySeitwaerts(Rundgang):
    def breite(self, b, mobil):
        self.tab.senden("Emulation.setDeviceMetricsOverride", width=b, height=844 if mobil else 900, deviceScaleFactor=2 if mobil else 1,
                        mobile=mobil)
        self.warten(f"innerWidth === {b}")

    def seitwaerts(self, b, mobil, ausnahmen=None, vorher=""):
        """Breite setzen, warten, bis die Seite fertig neu gebaut ist, dann die Probe (wieder) einsetzen und prüfen."""
        self.breite(b, mobil)
        for _ in range(3):                                                         # baut die Seite danach noch neu, ist die Probe weg: noch einmal
            self.warten("document.querySelector('#inhalt') && !document.getElementById('ladeanzeige')")
            self.tab.js("document.querySelectorAll('.probe-huelle, .probe-schmal').forEach(e => e.remove())")
            self.assertTrue(self.tab.js(PROBE))
            if vorher:
                self.tab.js(vorher)
            erg = self.tab.js("(() => { const f = " + rundgang.pruefen_js(ausnahmen).strip().rstrip(";")
                              + "; return [!!document.querySelector('.probe-huelle'), f]; })()")
            if erg and erg[0]:
                return [f for f in erg[1] or [] if FUND in f[1] and "probe" in f[2]]   # nur die Probe – die Seite selbst prüft der Rundgang
        self.fail("Probe-Tabelle verschwindet immer wieder – die Seite baut ständig neu auf")

    def setUp(self):
        super().setUp()
        self.oeffnen("start", bereit="document.querySelector('#inhalt') && !document.getElementById('ladeanzeige')")

    def test_handy_fund_pc_nicht(self):
        handy = self.seitwaerts(390, True)
        self.assertEqual(len(handy), 1, handy)                                     # nur die breite Tabelle, nicht die schmale
        self.assertEqual(handy[0][0], "fehler")
        self.assertTrue(self.tab.js("document.querySelector('.probe-huelle').scrollWidth > document.querySelector('.probe-huelle').clientWidth"))
        self.assertIn("div.probe-huelle", handy[0][2])
        self.assertIn("TH156 Regel 8", handy[0][1])
        self.assertEqual(self.seitwaerts(1280, False), [])                              # am PC bleibt die Scroll-Hülle erlaubt
        self.assertEqual(self.seitwaerts(820, True), [])                                # iPad: über der Handy-Grenze

    def test_ausnahme_bleibt_durch(self):
        self.assertEqual(self.seitwaerts(390, True, [".probe-huelle"]), [])
        self.assertEqual(len(self.seitwaerts(390, True, [".anderes"])), 1)

    def test_tabelle_selbst_scrollt(self):
        """Wie .md table {display:block; overflow-x:auto}: die Tabelle ist ihre eigene Hülle."""
        umbau = ("{ const t = document.querySelector('.probe-huelle table'); t.style.display = 'block'; t.style.overflowX = 'auto';"
                    " document.querySelector('.probe-huelle').style.overflowX = 'visible'; document.querySelector('.probe-huelle').style.maxWidth = '100%'; }")
        handy = self.seitwaerts(390, True, vorher=umbau)
        self.assertEqual([f[2].split(" > ")[-1] for f in handy], ["table.tab"], handy)


if __name__ == "__main__":
    unittest.main()
