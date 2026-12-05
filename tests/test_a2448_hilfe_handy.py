"""A2448 (Fund aus P1284, TH156): am Handy scrollte der Hilfe-Dialog seitwärts (512 statt 365 px) – die Tabelle „Diese Werte trägst du
ein“ (table.hilfe-werte, 529 px) brach nicht um. Soll: unter 760 px stehen Feld und Bedeutung untereinander, der Dialog bleibt schmal.
Geprüft an jeder Hilfe mit dieser Tabelle, am Handy (390 px) und am PC (zwei Spalten wie bisher)."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import json

from amw import hilfen
from tests.rundgang import Rundgang

BREIT = """(() => {
  const d = document.querySelector('.npa.hilfe');
  if (!d) return null;
  const t = d.querySelector('table.hilfe-werte');
  const zu_breit = [];
  for (let e = t; e && e !== document.body; e = e.parentElement)
    if (e.scrollWidth > e.clientWidth + 1 && getComputedStyle(e).overflowX !== 'hidden') zu_breit.push(e.tagName + '.' + e.className + ' ' + e.scrollWidth + '>' + e.clientWidth);
  const zellen = t.querySelectorAll('tr:first-child td');
  return {zu_breit, seite: document.documentElement.scrollWidth - innerWidth,
          untereinander: zellen.length === 2 && zellen[1].getBoundingClientRect().top >= zellen[0].getBoundingClientRect().bottom - 1};
})()"""


class HilfeHandy(Rundgang):
    def setUp(self):
        super().setUp()
        self.oeffnen("start", bereit="document.querySelector('#inhalt') && !document.getElementById('ladeanzeige')")

    def breite(self, b, mobil):
        self.tab.senden("Emulation.setDeviceMetricsOverride", width=b, height=844 if mobil else 900, deviceScaleFactor=2 if mobil else 1,
                        mobile=mobil)
        self.warten(f"innerWidth === {b}")

    def messen(self, thema):
        self.tab.js("document.querySelectorAll('.dialog-hg').forEach(d => d.remove())")
        self.tab.js(f"hilfe({json.dumps(thema)})")
        self.warten(f"document.querySelector('.npa.hilfe[data-thema={json.dumps(thema)}] table.hilfe-werte')", sekunden=10)
        return self.tab.js(BREIT)

    def test_handy_ohne_seitwaerts_pc_zwei_spalten(self):
        themen = [t for t in hilfen.themen() if hilfen.lesen(t, "de")["werte"]]
        self.assertIn("schwere-laeufe", themen)                                    # der Fund aus P1284
        self.breite(390, True)
        for thema in themen:
            with self.subTest(thema=thema, geraet="handy"):
                m = self.messen(thema)
                self.assertEqual(m["zu_breit"], [], m)
                self.assertLessEqual(m["seite"], 0, m)
                self.assertTrue(m["untereinander"], m)                             # Feld über Bedeutung
        self.breite(1280, False)
        m = self.messen("schwere-laeufe")
        self.assertEqual(m["zu_breit"], [], m)
        self.assertFalse(m["untereinander"], m)                                    # am PC nebeneinander wie bisher
