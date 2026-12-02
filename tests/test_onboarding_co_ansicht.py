"""A2342 (TH177 F6 P5d, F8) im Test-Browser gegen die echte Rückseite – nur der SDK-Zug ist eine Attrappe: Chat → Weiter im
Assistenten → Anlegen (Kennung und Sprache gehen mit) → unter demselben Chat die Wahl 1/2/3 und die Claude Desktop-App →
3 = der Agent ist der Co: Verlauf bleibt, rechts Projekt nur lesen und die Themen, die er über die AMW anlegt.
Bilder PC/Handy, hell/dunkel über AMW_RUNDGANG_BILDER."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import json
import os
import unittest
from unittest import mock

from amw import assistent, db, onboarding_agent, themen
from tests.rundgang import Rundgang

DIALOG = ".dialog .npw"
OB = DIALOG + " .ob"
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
            return [f"Projekt „{name}“ angelegt"]
        m = mock.patch.object(assistent, "schnell", side_effect=schnell)
        m.start()
        self.addCleanup(m.stop)

    def feld(self, f, wert):
        self.tab.js(f"(() => {{ const x = document.getElementById('ob-f-{f}'); x.value = {wert!r}; x.dispatchEvent(new Event('change')); }})()")
        self.stabil(f"document.getElementById('ob-f-{f}').value === {wert!r}")

    def test_nach_dem_anlegen_derselbe_chat_als_co(self):
        self.groesse("pc")
        self.oeffnen("start")
        self.thema("dunkel")
        self.tab.js("try { sessionStorage.clear() } catch (e) {}; projektNeuDialog()")
        self.warten(f"document.querySelector('{DIALOG} .npw-wahl-k')")
        self.tab.js(f"document.querySelector('{DIALOG} .npw-wahl-k[data-weg=leer]').click()")
        self.warten(f"document.querySelector('{OB} .ob-verlauf') && sessionStorage.getItem('amw-onboarding-leer')")
        self.tab.js(f"(() => {{ const e = document.querySelector('{OB} .ob-eingabe textarea'); e.value = 'Ein ruhiges Weltraumspiel'; }})()")
        self.tab.js(f"document.querySelector('{OB} .ob-eingabe .knopf').click()")
        self.warten(f"document.querySelectorAll('{OB} .ob-agent:not(.ob-denkt)').length >= 2 && document.querySelector('{OB} .ob-denkt').hidden")
        for f, w in (("name", "Sternenfall"), ("kennung", "sternenfall"), ("projektordner", self.projektordner)):
            self.feld(f, w)
        self.tab.js(f"document.querySelector('{OB} .ob-feld[data-feld=sprache] .ob-wahl-f[data-wert=en]').click()")
        self.stabil(f"document.querySelector('{OB} .ob-feld[data-feld=sprache] .ob-wahl-f[data-wert=en]').classList.contains('gewaehlt')")
        vorher = self.tab.js(f"[...document.querySelectorAll('{OB} .ob-nachricht:not(.ob-denkt)')].map(x => x.textContent)")

        self.tab.js(f"document.querySelector('{OB} .ob-aktionen .knopf.haupt').click()")             # Weiter im Assistenten
        self.warten(f"!document.querySelector('{OB}') && document.querySelector('{DIALOG} .npw-leiste:not([hidden])')")
        for _ in range(4):                                                                             # A1 … A5
            self.tab.js(f"[...document.querySelectorAll('{DIALOG} > .aktionen .knopf.haupt')].find(b => !b.hidden).click()")
        self.warten(f"document.querySelector('{DIALOG} .npw-seite[data-schritt=A5]:not([hidden])')")
        summe = self.tab.js(f"document.querySelector('{DIALOG} .npw-summe').textContent")
        self.assertIn("sternenfall", summe)
        self.tab.js(f"[...document.querySelectorAll('{DIALOG} > .aktionen .knopf.haupt')].find(b => !b.hidden).click()")   # Anlegen

        self.warten(f"document.querySelector('{OB} .ob-co-wahl')", 30)
        r = self.con.execute("SELECT id, einstellungen FROM projekt WHERE name = 'Sternenfall'").fetchone()
        e = json.loads(r["einstellungen"])
        self.assertEqual((e.get("kennung"), e.get("sprache")), ("sternenfall", "en"))                 # gingen beim Anlegen mit
        knoepfe = self.tab.js(f"[...document.querySelectorAll('{OB} .ob-co-wahl button')].map(b => b.textContent)")
        self.assertEqual(knoepfe, list(onboarding_agent.CO_WAHL_ZEILEN["de"]) + ["Claude Desktop-App"])
        nachher = self.tab.js(f"[...document.querySelectorAll('{OB} .ob-nachricht:not(.ob-denkt)')].map(x => x.textContent)")
        self.assertEqual(nachher[:len(vorher)], vorher)                                                # derselbe Chat
        self.stabil(f"document.querySelector('{OB} .ob-co-wahl')")
        for g, t in (("pc", "dunkel"), ("handy", "hell")):
            self.groesse(g)
            self.thema(t)
            self.assertEqual(self.pruefen("a2342-wahl", g, t), [])

        self.groesse("pc")
        self.tab.js(f"document.querySelector('{OB} .ob-co-wahl button[data-wahl=\"3\"]').click()")
        self.warten(f"document.querySelector('{OB} .ob-themen-liste li') && !document.querySelector('{OB} .ob-co-wahl')"
                    f" && document.querySelector('{OB} .ob-denkt').hidden", 20)
        rolle, text = self.agent.anfragen[-1]
        self.assertEqual(rolle, "co")
        self.assertTrue(text.endswith("\n\n" + onboarding_agent.CO_WAHL_ZEILEN["en"][2]), text)           # Sprache des Projekts
        self.assertEqual(themen.finden(self.con, r["id"], "Raumschiff")["name"], "Raumschiff")          # über die AMW angelegt
        self.assertTrue(self.tab.js(f"document.querySelector('{OB} .ob-felder').classList.contains('ob-co')"))
        self.assertTrue(self.tab.js("document.getElementById('ob-f-name').readOnly"))                  # rechts nur lesen
        self.assertEqual(self.tab.js("document.getElementById('ob-f-kennung').value"), "sternenfall")   # Kennung rechts
        self.assertEqual(self.tab.js(f"document.querySelector('{OB} .ob-themen-liste li b').textContent"), "Raumschiff")
        self.assertEqual(self.tab.js(f"document.querySelector('{OB} .ob-stand').textContent"), "Frage 1 · noch etwa 3 offen")
        self.stabil(f"document.querySelector('{OB} .ob-themen-liste li')")
        for g, t in (("pc", "hell"), ("pc", "dunkel"), ("handy", "hell"), ("handy", "dunkel")):
            self.groesse(g)
            self.thema(t)
            self.tab.js(f"document.querySelector('{OB} .ob-themen').scrollIntoView({{block: 'center'}})" if g == "handy" else "0")
            self.assertEqual(self.pruefen("a2342-co", g, t), [])


if __name__ == "__main__":
    unittest.main()
