"""Halt beim Wochenlimit in Einstellungen › Projekt (A1888): Feld mit einem Satz Erklärung, Vorgabe 95 sichtbar, Speichern
übernimmt den Wert; Rundgang PC/Handy (Bilder über AMW_RUNDGANG_BILDER)."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
from amw import limithalt
from tests.rundgang import Rundgang


class LimitHaltSeite(Rundgang):
    FINDE = ("[...document.querySelectorAll('#inhalt *')].find(e => e.children.length === 0"
             " && /^(Halt beim Wochenlimit \\(%\\)|Stop at weekly limit \\(%\\))$/.test(e.textContent.trim()))")

    def test_feld_und_rundgang(self):
        for g in ("pc", "handy"):
            for th in ("hell", "dunkel"):
                fehler = self.besuchen("einstellungen-modelle", "limit-halt", bereit=self.FINDE,
                                       tun=f"{self.FINDE}.scrollIntoView({{ block: 'center' }})", danach="true", g=g, t=th)
                self.assertEqual(fehler, [], f"{g} {th}")
        feld = f"(n => n.matches('input') ? n : n.querySelector('input'))({self.FINDE}.nextElementSibling)"   # Feld neben der Beschriftung
        self.assertEqual(self.tab.js(f"{feld}.value"), "95")
        self.assertIn("hält die AMW alle Coder an", self.tab.js("document.querySelector('#inhalt').innerText"))
        self.assertIn("Leer = es gilt der Wert für den ganzen PC (Vorgabe 95); hier zählt nur ein strengerer.",   # A1925
                      self.tab.js("document.querySelector('#inhalt').innerText"))
        self.assertEqual(limithalt.schwelle(self.con, self.pid), 95)
