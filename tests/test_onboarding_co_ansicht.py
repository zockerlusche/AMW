"""A2342 → A2407 im Test-Browser gegen die echte Rückseite – nur der SDK-Zug ist eine Attrappe: auf der Seite „Neues Projekt“
Chat → Grunddaten → Team (Karte der AMW) → Anlegen (Karte der AMW; Kennung und Sprache gehen mit) → „… angelegt“ mit der
Konzept-Wahl im selben Fragemuster (B20: Überschrift, Folge je Wahl, Empfehlung) → „Mit dem Agenten“ = der Agent ist der Co:
Verlauf bleibt, Felder nur lesen, die Themen, die er über die AMW anlegt, stehen rechts. Bilder PC/Handy, hell/dunkel."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import json
import os
import unittest
from unittest import mock

from amw import assistent, db, onboarding_agent, themen
from tests.rundgang import Rundgang

OB = "#inhalt .ob-seite"
CO_ANTWORT = "Frage 1 · noch etwa 3 offen\nDas Raumschiff steht als Thema. Was gehört zur Stadt auf dem Mond?"


class Attrappe:
    def __init__(self):
        self.anfragen = []

    def __call__(self, _py, z, text):
        self.anfragen.append((z.get("rolle"), text))
        if z.get("rolle") == "co":
            return {"antwort": CO_ANTWORT, "kosten_usd": 0.02, "sdk_sitzung": "s1", "vorschlaege": {},
                    "auftraege": [{"art": "anlegen", "name": "Raumschiff", "text": "Module: Antrieb, Brücke, Garten.\nJedes braucht Energie."}]}
        return {"antwort": "Ein ruhiges Weltraumspiel – als Namen schlage ich „Sternenfall“ vor.", "kosten_usd": 0.01,
                "sdk_sitzung": "s1", "vorschlaege": {"name": {"wert": "Sternenfall", "grund": "aus deiner Beschreibung"}}}


class CoAnsicht(Rundgang):
    angelegt: tuple = ()

    def setUp(self):
        self.agent = Attrappe()
        for p in (mock.patch.object(onboarding_agent, "_zug_im_prozess", self.agent),
                  mock.patch.object(onboarding_agent, "_sdk_python", lambda con, pid: "python")):
            p.start()
            self.addCleanup(p.stop)
        super().setUp()
        self.projektordner = os.path.join(self.ordner.name, "sternenfall")
        os.makedirs(self.projektordner)

        def schnell(name, lead, agenten, ordner, *a, **k):                    # nur das Projekt – Ordner/Skripte prüft test_bedienung
            c = db.verbinde()                                                   # läuft im Faden der Workbench
            try:
                with db.schreiben(c):
                    db.einfuegen(c, "projekt", name=name, pfad_repo=ordner, angelegt_utc=db.jetzt())
            finally:
                c.close()
            self.angelegt = (name, lead, agenten)
            return [f"Projekt „{name}“ angelegt"]
        m = mock.patch.object(assistent, "schnell", side_effect=schnell)
        m.start()
        self.addCleanup(m.stop)

    def feld(self, f, wert):
        self.tab.js(f"(() => {{ const x = document.getElementById('ob-f-{f}'); x.value = {wert!r}; x.dispatchEvent(new Event('change')); }})()")
        self.stabil(f"document.getElementById('ob-f-{f}').value === {wert!r}")

    def karte(self, titel):
        k = f"{OB} .ob-amw-karte"
        self.warten(f"document.querySelector('{k} .ob-k-titel') && document.querySelector('{k} .ob-k-titel').textContent === {titel!r}", 20)
        return k

    def test_nach_dem_anlegen_derselbe_chat_als_co(self):
        self.groesse("pc")
        self.oeffnen("start")
        self.thema("dunkel")
        self.tab.js("try { sessionStorage.clear() } catch (e) {}; projektNeuDialog()")
        self.warten("document.querySelector('.dialog .npw .npw-wahl-k')")
        self.tab.js("document.querySelector('.dialog .npw .npw-wahl-k[data-weg=leer]').click()")
        self.warten(f"document.querySelector('{OB} .ob-verlauf') && sessionStorage.getItem('amw-onboarding-leer')")
        self.tab.js(f"(() => {{ const e = document.querySelector('{OB} .ob-eingabe textarea'); e.value = 'Ein ruhiges Weltraumspiel'; }})()")
        self.tab.js(f"document.querySelector('{OB} .ob-eingabe .knopf').click()")
        self.warten(f"document.querySelectorAll('{OB} .ob-agent:not(.ob-denkt)').length >= 2 && document.querySelector('{OB} .ob-denkt').hidden")
        self.tab.js(f"document.querySelector('{OB} .ob-stift').click()")
        for f, w in (("name", "Sternenfall"), ("kennung", "sternenfall"), ("projektordner", self.projektordner)):
            self.feld(f, w)
        self.tab.js(f"document.querySelector('{OB} .ob-feld[data-feld=sprache] .ob-wahl-f[data-wert=en]').click()")
        self.stabil(f"document.querySelector('{OB} .ob-feld[data-feld=sprache] .ob-wahl-f[data-wert=en]').classList.contains('gewaehlt')")
        vorher = self.tab.js(f"[...document.querySelectorAll('{OB} .ob-nachricht:not(.ob-denkt)')].map(x => x.textContent)")

        k = self.karte("Kennung und Agenten so?")
        self.assertIn("CCstTL", self.tab.js(f"document.querySelector('{k} .ob-k-zitat').textContent"))
        self.tab.js(f"document.querySelector('{k} .ob-k-wahl[data-wahl=\"1\"]').click()")
        k = self.karte("Sternenfall anlegen?")
        self.tab.js(f"document.querySelector('{OB} .ob-stift').click()")                   # Felder zu: die Karte steht im Bild
        self.warten(f"document.querySelector('{OB} .ob-felder').hidden")
        self.assertEqual(self.pruefen("a2407-anlegen", "pc", "dunkel"), [])
        self.tab.js(f"document.querySelector('{k} .ob-k-wahl[data-wahl=\"1\"]').click()")

        self.warten(f"document.querySelector('{OB} .ob-angelegt h3')", 30)
        self.assertEqual(self.tab.js(f"document.querySelector('{OB} .ob-angelegt h3').textContent"), "Sternenfall angelegt")
        r = self.con.execute("SELECT id, einstellungen FROM projekt WHERE name = 'Sternenfall'").fetchone()
        e = json.loads(r["einstellungen"])
        self.assertEqual((e.get("kennung"), e.get("sprache")), ("sternenfall", "en"))                 # gingen beim Anlegen mit
        self.assertEqual(self.angelegt[1:], ("CCstTL", ["CCst1", "CCst2"]))                            # B18b
        k = f"{OB} .ob-konzept .ob-karte"
        self.assertEqual(self.tab.js(f"document.querySelectorAll('{k} .ob-k-wahl').length"), 4)
        self.assertEqual(self.tab.js(f"[...document.querySelectorAll('{k} .ob-k-wahl.empfohlen')].map(x => x.dataset.wahl)"), ["1"])
        self.assertEqual(self.tab.js(f"document.querySelectorAll('{k} .ob-k-folge').length"), 4)       # B20: Folge je Wahl
        nachher = self.tab.js(f"[...document.querySelectorAll('{OB} .ob-nachricht:not(.ob-denkt)')].map(x => x.textContent)")
        self.assertEqual(nachher[:len(vorher)], vorher)                                                # derselbe Chat
        self.stabil(f"document.querySelector('{k}')")
        for g, t in (("pc", "dunkel"), ("handy", "hell")):
            self.groesse(g)
            self.thema(t)
            self.assertEqual(self.pruefen("a2407-konzept", g, t), [])

        self.groesse("pc")
        self.tab.js(f"document.querySelector('{k} .ob-k-wahl[data-wahl=\"1\"]').click()")             # mit dem Agenten
        self.warten(f"document.querySelector('{OB} .ob-thema') && document.querySelector('{OB} .ob-denkt').hidden"
                    f" && !document.querySelector('{OB} .ob-zum-projekt').hidden", 20)
        rolle, text = self.agent.anfragen[-1]
        self.assertEqual(rolle, "co")
        self.assertTrue(text.endswith("\n\n" + onboarding_agent.CO_WAHL_ZEILEN["de"][2]), text)           # P1370: Sprache der Oberfläche
        mensch = self.tab.js(f"[...document.querySelectorAll('{OB} .ob-mensch')].map(x => x.textContent)")
        self.assertIn(onboarding_agent.CO_WAHL_ZEILEN["de"][2], mensch)                                  # im Gespräch wie der Knopf
        self.assertEqual(themen.finden(self.con, r["id"], "Raumschiff")["name"], "Raumschiff")          # über die AMW angelegt
        self.assertTrue(self.tab.js(f"document.querySelector('{OB} .ob-felder').classList.contains('ob-co')"))
        self.assertTrue(self.tab.js("document.getElementById('ob-f-name').readOnly"))                  # Felder nur lesen
        self.assertEqual(self.tab.js(f"document.querySelector('{OB} .ob-thema .ob-th-name').textContent"), "Raumschiff")
        self.assertEqual(self.tab.js(f"document.querySelector('{OB} .ob-stufen .jetzt').dataset.stufe"), "konzept")
        self.assertEqual(self.tab.js(f"document.querySelector('{OB} .ob-stand').textContent"), "Frage 1 · noch etwa 3 offen")
        self.stabil(f"document.querySelector('{OB} .ob-thema')")
        for g, t in (("pc", "hell"), ("pc", "dunkel"), ("handy", "hell"), ("handy", "dunkel")):
            self.groesse(g)
            self.thema(t)
            self.assertEqual(self.pruefen("a2407-co", g, t), [])


if __name__ == "__main__":
    unittest.main()
