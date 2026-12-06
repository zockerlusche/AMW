"""A2406 (D2816, Marcel B2987): Bestand übernehmen in der Onboarding-Ansicht – im Test-Browser gegen die echte Rückseite, nur der
SDK-Zug ist eine Attrappe. Bestand liegt in „…-Work“, Projektordner leer → rechts der Kasten „Bestand übernehmen?“ mit sechs
Schritten; „Ja, übernehmen“ legt Kopie, Repository und Arbeitsordner an und zeigt das Ergebnis. Projektordner nicht leer → der
Chat fragt nach (1 = er ist schon das Projekt). A2407: auf der Seite „Neues Projekt“ steht der Kasten als Karte im Gespräch, und
das Anlegen im Gespräch gibt Arbeitsordner und Sitzung (Themen-Entwurf) mit. PC und Handy, hell und dunkel; Bilder über
AMW_RUNDGANG_BILDER."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import os
import subprocess
import unittest
from unittest import mock

from amw import onboarding_agent
from tests.test_bestand_uebernehmen import THEMEN
from tests.test_onboarding_ansicht import OB, _Basis

UEB = f"{OB} .ob-ueb:not(.ok):not([hidden])"
FERTIG = f"{OB} .ob-ueb.ok:not([hidden])"


class Seite(_Basis):
    def setUp(self):
        super().setUp()
        self.bestand = os.path.join(self.ordner.name, "Spiel-Work")
        os.makedirs(os.path.join(self.bestand, "MD"))
        for rel in ("MD/regeln.md", "MD/grafik.md", "idee.md"):
            with open(os.path.join(self.bestand, *rel.split("/")), "w", encoding="utf-8", newline="\n") as f:
                f.write("# " + rel + "\n")
        gitconfig = os.path.join(self.ordner.name, "gitconfig-global")
        with open(gitconfig, "w", encoding="utf-8", newline="\n") as f:
            f.write("[user]\n\tname = Marcel\n")                                       # E-Mail fehlt im Profil
        u = mock.patch.dict(os.environ, {"GIT_CONFIG_GLOBAL": gitconfig, "GIT_CONFIG_NOSYSTEM": "1"})
        u.start()
        self.addCleanup(u.stop)
        self.projekt, self.arbeit = os.path.join(self.ordner.name, "Spiel"), os.path.join(self.ordner.name, "Spiel-Arbeit")

    def bestand_waehlen(self, g="pc", t="dunkel"):
        n = len(self.agent.anfragen)
        self.seite("bestand", g, t)
        self.tab.js(f"(() => {{ const x = document.getElementById('ob-f-bestandsordner'); x.value = {self.bestand!r}; x.dispatchEvent(new Event('change')); }})()")
        self.warten_agent(n + 1)                                                        # der Agent beginnt selbst

    def test_ja_uebernehmen(self):
        for g, t in (("pc", "dunkel"), ("handy", "hell")):
            with self.subTest(g=g, t=t):
                for p in (self.projekt, self.arbeit):
                    if os.path.isdir(p):
                        os.rename(p, p + f"-{g}")                                    # nichts löschen – beiseite legen
                self.bestand_waehlen(g, t)
                self.warten(f"document.querySelector('{UEB}')")
                self.assertEqual(self.tab.js("document.getElementById('ob-f-projektordner').value"), self.projekt)   # B3
                self.assertEqual(self.tab.js("document.getElementById('ob-f-arbeitsordner').value"), self.arbeit)    # B2987
                hinweis = self.tab.js(f"document.querySelector('{OB} [data-feld=projektordner] .ob-hinweis-v').textContent")
                self.assertIn("Vorschlag aus dem Bestand", hinweis)
                self.assertEqual(self.tab.js(f"document.querySelectorAll('{UEB} ol > li').length"), 6)
                self.assertIn("3 Dateien", self.tab.js(f"document.querySelector('{UEB} ol > li').textContent"))
                self.assertFalse(self.tab.js(f"document.querySelector('{UEB} .ob-id-h').hidden"))               # E-Mail fehlt
                self.assertEqual(self.pruefen(f"a2406-uebernehmen-{g}", g, t), [])
                self.tab.js(f"(() => {{ const x = document.querySelector('{UEB} input[type=email]'); x.value = 'm@example.org'; }})()")
                self.tab.js(f"[...document.querySelectorAll('{UEB} .aktionen .knopf')].find(b => b.classList.contains('haupt')).click()")
                self.warten(f"document.querySelector('{FERTIG}')")
                self.assertEqual(self.tab.js(f"document.querySelectorAll('{FERTIG} li').length"), 6)
                self.assertIn("Commit", self.tab.js(f"[...document.querySelectorAll('{OB} .ob-amw')].pop().textContent"))
                self.assertTrue(self.tab.js(f"!document.querySelector('{UEB}')"))
                r = subprocess.run(["git", "-C", self.projekt, "config", "--local", "user.email"], capture_output=True, text=True,
                                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                self.assertEqual(r.stdout.strip(), "m@example.org")
                self.assertEqual(os.listdir(self.arbeit), [])
                self.assertEqual(self.pruefen(f"a2406-uebernommen-{g}", g, t), [])
                self.tab.js("try { sessionStorage.clear() } catch (e) {}")

    def test_nicht_leerer_projektordner_fragt_nach(self):
        os.makedirs(os.path.join(self.projekt, "MD"))
        self.bestand_waehlen()
        self.warten(f"document.querySelector('{OB} .ob-abweich')")
        self.assertTrue(self.tab.js(f"!document.querySelector('{UEB}')"))                       # nie befüllen
        self.assertIn("MD", self.tab.js(f"document.querySelector('{OB} .ob-abweich .ob-amw').textContent"))
        self.assertEqual(self.pruefen("a2406-anders", "pc", "dunkel"), [])
        self.tab.js(f"document.querySelector('{OB} .ob-abweich [data-wahl=\"1\"]').click()")
        self.warten(f"!document.querySelector('{OB} .ob-abweich')")
        self.assertEqual(os.listdir(self.projekt), ["MD"])

    def test_anlegen_im_gespraech_traegt_arbeitsordner_und_themen(self):
        self.bestand_waehlen()
        sid = self.tab.js("sessionStorage.getItem('amw-onboarding-bestand')")
        z = onboarding_agent.laden(sid)
        z["themen_vorschlag"], z["felder"]["name"] = THEMEN, "Spiel"
        onboarding_agent.speichern(z)
        self.schreiben("Passt so.")                                 # ein Zug: die Seite holt den Stand der Sitzung
        self.tab.js("window._gesendet = []; const alt = schicken; schicken = (w, d) => w === '/api/projekt/neu'"
                    " ? (window._gesendet.push(d), Promise.reject(new Error('nur im Test'))) : alt(w, d)")
        k = f"{OB} .ob-amw-karte"
        for titel in ("Kennung und Agenten so?", "Spiel anlegen?"):
            self.warten(f"document.querySelector('{k} .ob-k-titel') && document.querySelector('{k} .ob-k-titel').textContent === {titel!r}", 20)
            self.tab.js(f"document.querySelector('{k} .ob-k-wahl[data-wahl=\"1\"]').click()")
        self.warten("window._gesendet.length === 1")
        d = self.tab.js("window._gesendet[0]")
        self.assertEqual((d["arbeitsordner"], d["onboarding"], d["ordner"]), (self.arbeit, sid, self.projekt))

if __name__ == "__main__":
    unittest.main()
