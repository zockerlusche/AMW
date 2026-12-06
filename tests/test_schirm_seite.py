"""A2534 (Marcel 16:05): im Zahnrad › Dieser PC stehen beim Bildschirm nur noch Eingabe am PC und Fernsitzung – der Schalter „bei Eingabe in der
Workbench am PC“ ist weg (Klicks in der Workbench schließen den freien Bildschirm nie). Test-Browser; Bilder über AMW_RUNDGANG_BILDER."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner

from tests.rundgang import Rundgang

FERN = "[...document.querySelectorAll('#inhalt label')].find(l => l.textContent.includes(t('e_bs_fern')))"


class ZahnradBildschirm(Rundgang):
    def test_nur_eingabe_und_fernsitzung(self):
        self.groesse("pc")
        self.oeffnen("einstellungen-pc", FERN)
        self.assertFalse(self.tab.js("[...document.querySelectorAll('#inhalt label')].some(l => l.textContent.includes('Workbench am PC'))"))
        self.assertTrue(self.tab.js("[...document.querySelectorAll('#inhalt label')].some(l => l.textContent.includes(t('e_bs_eingabe')))"))
        for g, t in (("pc", "dunkel"), ("handy", "hell")):
            self.assertEqual(self.besuchen("einstellungen-pc", "a2534-zahnrad-bildschirm", bereit=FERN, g=g, t=t,
                                           tun=f"{FERN}.scrollIntoView({{ block: 'center' }})", danach="true"), [])
