"""A2365 (L4956, L5391): Ein Paket-Titel mit einem langen Wort ohne Leerzeichen lief am Handy aus dem Dialog (h3 495 px in 321 px,
die Seite scrollte seitwärts). Überschriften in Dialogen und Karten brechen zentral im Stil um – hier ein 80-Zeichen-Wort im Titel
bei 390 px, hell und dunkel: nichts ist breiter als der Bildschirm. Mit AMW_RUNDGANG_BILDER entstehen die Bilder dazu."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import unittest

from amw import kern
from tests.rundgang import Rundgang

WORT = ("/".join(["COOKING", "HEALING", "MUSIC", "TEACHING", "INVENTING", "READING", "WRITING", "SINGING", "DANCING"]) * 2)[:80]
DLG = "[...document.querySelectorAll('.dialog-hg .karte')].at(-1)"


class Umbruch(Rundgang):
    def daten(self):
        self.assertEqual(len(WORT), 80)
        kern.agent_neu(self.con, self.pid, "CC1")
        self.a = kern.aufgabe_neu(self.con, self.pid, "TL", f"Startwerte {WORT} auf 0", agent="CC1")

    def test_langes_wort_im_dialogtitel(self):
        for t in ("hell", "dunkel"):
            with self.subTest(t=t):
                fehler = self.besuchen("planung", "a2365-dialog", bereit="document.querySelector('#inhalt h1')", tun=f"aufgabeDialog({self.a})",
                                       danach=f"{DLG} && {DLG}.textContent.includes('INVENTING')", g="handy", t=t)
                self.assertEqual(fehler, [])
                breite = self.tab.js(f"(() => {{ const d = {DLG}, h = d.querySelector('h3'); return [innerWidth,"
                                     " document.documentElement.scrollWidth, d.getBoundingClientRect().right, d.scrollWidth - d.clientWidth,"
                                     " h.scrollWidth - h.clientWidth, h.textContent.includes('INVENTING')]; })()")
                b, seite, rechts, dlg_mehr, h3_mehr, im_titel = breite
                self.assertTrue(im_titel, breite)                              # das lange Wort steht wirklich in der Überschrift
                self.assertLessEqual(seite, b + 1, breite)                    # die Seite scrollt nicht seitwärts
                self.assertLessEqual(rechts, b + 1, breite)                   # der Dialog endet im Bildschirm
                self.assertLessEqual(dlg_mehr, 1, breite)
                self.assertLessEqual(h3_mehr, 1, breite)
                self.esc()


if __name__ == "__main__":
    unittest.main()
