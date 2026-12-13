"""A2408 Teil 4 (B27 b, B28 h; Mockup D2844: „im Feinplan dasselbe Muster“): die Feinplanung zeigt je offenem Meilenstein eine Zeile
(kein Chip-Menü darüber), aufklappbar mit den Paketen; an der Zeile „Plan freigeben und starten“ (Einzelfreigabe) und „ändern …“
(Hinweis an den Feinplaner, neue Fassung). Der wartende Meilenstein ist offen."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import unittest
from unittest import mock

from amw import feinplanung, grobplan, kern
from tests.rundgang import Rundgang
from tests.test_projektweg_seite import demo

FEIN = ".pjw-ast[data-schritt=fein]"


class Seite(Rundgang):
    def daten(self):
        kern.agent_neu(self.con, self.pid, "CC1")
        for ziel in (grobplan, feinplanung):                  # A2950: den Planer je Thema gibt es nicht mehr
            p = mock.patch.object(ziel, "STARTER", lambda *a, **k: 4711)
            p.start()
            self.addCleanup(p.stop)
        demo(self.con, self.pid, "fein")

    def test_zeilen_statt_chips_der_wartende_offen(self):
        self.groesse("pc")
        self.oeffnen("projektweg", f"document.querySelector('{FEIN}.auf .pjw-fein-ms')")
        self.assertEqual(self.tab.js(f"document.querySelectorAll('{FEIN} .pjw-chips').length"), 0)       # kein Menü über den Meilensteinen
        n = self.tab.js(f"document.querySelectorAll('{FEIN} .pjw-fein-ms').length")
        offen = self.con.execute("SELECT count(*) FROM bogen WHERE projekt_id = ? AND status IN ('geplant', 'aktiv')", (self.pid,)).fetchone()[0]
        self.assertGreater(offen, 1)                                                                     # auch Meilensteine ohne Feinplan
        self.assertEqual(n, offen)
        auf = self.tab.js(f"[...document.querySelectorAll('{FEIN} .pjw-fein-ms.auf')].map(z => z.querySelector('.pjw-fein-kopf').textContent)")
        self.assertEqual(len(auf), 1)
        self.assertIn("M1", auf[0])                                                                      # M1 hat einen Plan, der wartet
        knoepfe = self.tab.js(f"[...document.querySelectorAll('{FEIN} .pjw-fein-ms.auf button')].map(b => b.textContent)")
        self.assertTrue(any("freigeben und starten" in k for k in knoepfe), knoepfe)                   # Einzelfreigabe an der Zeile
        self.assertTrue(any(k.startswith(self.tab.js("t('pjw_ms_aendern')")) for k in knoepfe), knoepfe)
        zweite = self.tab.js(f"[...document.querySelectorAll('{FEIN} .pjw-fein-ms')].find(z => !z.classList.contains('auf')).dataset.bogen")
        self.tab.js(f"document.querySelector('{FEIN} .pjw-fein-ms[data-bogen=\"{zweite}\"] .pjw-fein-kopf').click(); true")
        self.warten(f"document.querySelector('{FEIN} .pjw-fein-ms[data-bogen=\"{zweite}\"]').classList.contains('auf')")
        self.assertEqual(self.tab.js("String(zustand.pwMs)"), str(zweite))

    def test_aendern_oeffnet_das_hinweisfeld_an_der_zeile(self):
        self.groesse("pc")
        self.oeffnen("projektweg", f"document.querySelector('{FEIN}.auf .pjw-fein-ms.auf')")
        self.tab.js(f"[...document.querySelectorAll('{FEIN} .pjw-fein-ms.auf button')].find(b => b.textContent.startsWith(t('pjw_ms_aendern'))).click(); true")
        self.warten(f"document.querySelector('{FEIN} .pjw-fein-ms.auf textarea')")

    def test_handy_nichts_ueber_den_rand(self):
        self.groesse("handy")
        self.oeffnen("projektweg", f"document.querySelector('{FEIN}.auf .pjw-fein-ms')")
        self.assertTrue(self.tab.js("document.documentElement.scrollWidth <= innerWidth"))


if __name__ == "__main__":
    unittest.main()
