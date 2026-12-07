"""A2654 (Bild D3367 aus A2652, Seite Fragen, echte Daten): der Begleiter zeigte außerhalb des Projektwegs „Feinplan: noch kein
Meilenstein mit Paketen“, obwohl Meilensteine mit Paketen laufen – im Projektweg nahm bgStand() die Schrittzeilen (pwBgStand, A2574),
auf allen anderen Seiten fiel er auf den Server-Stand (projektweg_stand, aus den Tor-Texten) zurück, der anders rechnet. Soll: auf
jeder Seite derselbe Stand wie die Schrittzeilen – auch ohne vorher geöffneten Projektweg."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import time
import unittest
from unittest import mock

from amw import grobplan, kern, onboarding_agent, planer
from tests.rundgang import Rundgang
from tests.test_projektweg_seite import Grund, demo

STAND_BG = "[...document.querySelectorAll('#begleiter .bg-stand > *')].map(x => x.textContent.trim()).filter(Boolean)"


class Daten(Grund):
    def test_begleiter_liefert_pw_dich(self):
        demo(self.con, self.pid, "fein")
        b = onboarding_agent.begleiter(self.con, self.pid)
        self.assertEqual(b["pw_dich"], onboarding_agent._pw_dich(self.con, self.pid))   # dieselbe Zählung wie die Menüzahl


class Seite(Rundgang):
    STAND = "fein"

    def daten(self):
        kern.agent_neu(self.con, self.pid, "CC1")
        for ziel in (grobplan, planer):
            p = mock.patch.object(ziel, "STARTER", lambda *a, **k: 4711)
            p.start()
            self.addCleanup(p.stop)
        demo(self.con, self.pid, self.STAND)

    def stand_auf(self, sicht):
        self.oeffnen(sicht, "document.querySelector('#bg-icon')")
        self.tab.js("bgOeffnen(); true")
        self.warten("bgZ.daten && document.querySelector('#begleiter.auf .bg-stand > *')", 10)
        vorher, ende = None, time.time() + 10                                          # bis der Stand zweimal gleich gelesen wird
        while time.time() < ende:
            time.sleep(0.8)
            jetzt = self.tab.js(STAND_BG)
            if jetzt == vorher:
                break
            vorher = jetzt
        return vorher

    def test_fragen_ohne_projektweg_wie_die_schrittzeilen(self):
        for g in ("pc", "handy"):
            with self.subTest(g):
                self.groesse(g)
                auf_fragen = self.stand_auf("fuerdich")                                   # Projektweg vorher nicht geöffnet
                self.assertFalse(self.tab.js("!!zustand.pwDaten"))
                self.oeffnen("projektweg", "document.querySelector('.pjw-baum') && zustand.pwDaten")
                schritte = self.tab.js("pwBgStand()")
                self.assertTrue(schritte)
                self.assertEqual(auf_fragen, schritte)
                self.assertFalse([x for x in auf_fragen or [] if "noch kein Meilenstein mit Paketen" in x], auf_fragen)


if __name__ == "__main__":
    unittest.main()
