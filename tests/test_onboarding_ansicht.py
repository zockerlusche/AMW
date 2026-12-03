"""A2341 (TH177 F6 P5c): Onboarding-Ansicht im Assistenten „Neues Projekt“ – links Chat mit dem Onboarding-Agenten, rechts die
Felder mit „?“ und „Übernehmen“; Start „Leer starten“ / „Aus vorhandenem Bestand“ (mit Agent) und „ohne Agent ausfüllen“ (die
Schritte wie bisher). Geprüft im Test-Browser gegen die echte Rückseite (A2340, /api/onboarding/…) – nur der SDK-Zug selbst ist
eine Attrappe. Felder füllen sich sichtbar, nichts wird neu gezeichnet (A2217). Bilder PC/Handy über AMW_RUNDGANG_BILDER."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import os
import tempfile
import time
import unittest
from unittest import mock

from amw import onboarding_agent, workbench
from tests.rundgang import Rundgang

FRAGE = ("Frage 1 · noch etwa 4 offen\nHast du ein leeres Projekt, oder besteht schon ein Projekt?\n"
         "1 = leeres Projekt\n2 = es besteht schon ein Projekt\nEmpfehlung: 1")
DIALOG = ".dialog .npw"
OB = DIALOG + " .ob"


class Attrappe:
    """Statt des SDK-Zugs: merkt sich jede Anfrage und antwortet mit einem Vorschlag – wie der Agent über feld_vorschlagen."""
    def __init__(self):
        self.anfragen = []

    def __call__(self, _py, z, text):
        self.anfragen.append(text)
        if text == "Frag mich etwas.":
            return {"antwort": FRAGE, "kosten_usd": 0.01, "vorschlaege": z["vorschlaege"], "sdk_sitzung": "s1"}
        if text == "Wie steht es?":                                                      # A2347: Wahl-Knöpfe unter der Frage
            zeilen = onboarding_agent.wahl_zeilen("lage", "de")
            return {"antwort": "Wie steht es?\n" + "\n".join(zeilen), "kosten_usd": 0.01, "vorschlaege": z["vorschlaege"],
                    "angebot": {"art": "wahl", "feld": "lage", "hinweis": "Ein Klick genügt."}, "sdk_sitzung": "s1"}
        if text == onboarding_agent.wahl_zeilen("lage", "de")[1]:                       # Klick auf 2 → Knopf „Ordner wählen“
            return {"antwort": "Dann wähl den Ordner mit dem Bestand.", "kosten_usd": 0.01, "vorschlaege": z["vorschlaege"],
                    "angebot": {"art": "ordner", "feld": "bestandsordner", "hinweis": "Ich lese dort nur."}, "sdk_sitzung": "s1"}
        if text == "Name?":
            return {"antwort": "Als Namen schlage ich „Sternenfall“ vor.", "kosten_usd": 0.01, "sdk_sitzung": "s1",
                    "vorschlaege": {"name": {"wert": "Sternenfall", "grund": "Titel in idee.md"}},
                    "angebot": {"art": "bestaetigen", "feld": "name", "hinweis": "Passt der Name?"}}
        if "Projektordner" in text:
            return {"antwort": "Der **Ordner** mit dem Code. Vorschlag: `F:/Sternenfall` – passt das?", "kosten_usd": 0.02 * len(self.anfragen),
                    "vorschlaege": {**z["vorschlaege"], "projektordner": {"wert": "F:/Sternenfall", "grund": "neben den anderen Projekten"},
                                    "kennung": {"wert": "sternenfall", "grund": "kommt nicht an – darf nicht erscheinen"}}, "sdk_sitzung": "s1"}
        return {"antwort": "Als Namen schlage ich „Sternenfall“ vor – der Titel aus idee.md. Passt das?", "kosten_usd": 0.02 * len(self.anfragen),
                "vorschlaege": {"name": {"wert": "Sternenfall", "grund": "Titel in konzept/idee.md"},
                                "beschreibung": {"wert": "Ruhiges Weltraum-Aufbauspiel (Godot 4).", "grund": "aus idee.md"}},
                "sdk_sitzung": "s1"}


class _Basis(Rundgang):                        # Helfer ohne Tests (A2347: Bedienelement erbt sie, nicht die Tests von Ansicht)
    def setUp(self):
        self.agent = Attrappe()
        for p in (mock.patch.object(onboarding_agent, "_zug_im_prozess", self.agent),
                  mock.patch.object(onboarding_agent, "_sdk_python", lambda con, pid: "python")):
            p.start()
            self.addCleanup(p.stop)
        super().setUp()

    def dialog(self, g="pc", t="dunkel"):
        self.groesse(g)
        self.oeffnen("start")
        self.thema(t)
        self.tab.js("try { sessionStorage.clear() } catch (e) {}; projektNeuDialog()")
        self.warten(f"document.querySelector('{DIALOG} .npw-wahl-k')")

    def agent_starten(self, weg):
        self.tab.js(f"document.querySelector('{DIALOG} .npw-wahl-k[data-weg={weg}]').click()")
        self.warten(f"document.querySelector('{OB} .ob-verlauf') && sessionStorage.getItem('amw-onboarding-{weg}')")

    def senden(self, text):
        self.tab.js(f"(() => {{ const e = document.querySelector('{OB} .ob-eingabe textarea'); e.value = {text!r}; }})()")
        self.tab.js(f"document.querySelector('{OB} .ob-eingabe .knopf').click()")
        self.warten(f"document.querySelector('{OB} .ob-denkt').hidden && document.querySelectorAll('{OB} .ob-agent:not(.ob-denkt)').length >= 2")

    def wert(self, feld):
        return self.tab.js(f"document.getElementById('ob-f-{feld}').value")


class Ansicht(_Basis):
    def test_startbild_drei_wege(self):
        self.dialog()
        self.assertEqual(self.tab.js(f"[...document.querySelectorAll('{DIALOG} .npw-wahl-k')].map(b => b.dataset.weg)"), ["leer", "bestand"])
        self.assertFalse(self.tab.js(f"document.querySelector('{DIALOG} .npw-ohne-agent').hidden"))
        self.assertEqual(self.pruefen("a2341-start", "pc", "dunkel"), [])

    def test_leer_chat_vorschlag_uebernehmen_ohne_neuzeichnen(self):
        self.dialog()
        self.agent_starten("leer")
        sichtbar = [f["feld"] for s in onboarding_agent.MASKE for f in s["felder"] if not f.get("nur_wenn")]
        self.assertEqual(self.tab.js(f"[...document.querySelectorAll('{OB} .ob-feld:not([hidden])')].map(f => f.dataset.feld)"), sichtbar)  # A2347: aus der Beschreibung
        self.assertEqual(self.tab.js(f"document.querySelectorAll('{OB} .ob-feld:not([hidden]) .ob-frage').length"), len(sichtbar))     # „?“ hinter jedem Feld
        self.assertEqual(self.tab.js(f"document.querySelector('{OB} [data-feld=lage] .ob-wahl-f.gewaehlt').dataset.wert"), "neu")   # Lage aus dem Startbild
        self.assertEqual(self.tab.js(f"[...document.querySelectorAll('{DIALOG} > .aktionen')].filter(a => a.offsetParent).length"), 0)  # kein zweites Abbrechen
        lage = self.tab.js("(() => { const x = document.getElementById('ob-f-projektordner'), l = x.closest('.ob-feld').querySelector('label'),"
                           " z = x.closest('.ob-ordner-zeile'), k = z.querySelector('.ob-ordner-k');"
                           " return {feld_oben: x.getBoundingClientRect().top, label_unten: l.getBoundingClientRect().bottom,"
                           " zeile: z.offsetWidth, breite: x.offsetWidth, knopf: k.offsetWidth, spalte: x.closest('.ob-feld').offsetWidth}; })()")
        self.assertGreaterEqual(lage["feld_oben"], lage["label_unten"] - 1, lage)                                # Feld unter der Beschriftung
        self.assertGreaterEqual(lage["zeile"], 0.9 * lage["spalte"], lage)                                      # … in voller Breite,
        self.assertGreaterEqual(lage["breite"] + lage["knopf"], 0.9 * lage["zeile"], lage)                      # A2347: Feld + „Ordner wählen“ füllen sie
        self.tab.js(f"window.__erste = document.querySelector('{OB} .ob-nachricht'); window.__feld = document.getElementById('ob-f-name')")
        self.senden("Ein ruhiges Weltraumspiel.")
        self.assertEqual(self.agent.anfragen, ["Ein ruhiges Weltraumspiel."])
        self.assertFalse(self.tab.js(f"document.querySelector('{OB} [data-feld=name] .ob-vorschlag').hidden"))
        self.assertIn("Sternenfall", self.tab.js(f"document.querySelector('{OB} [data-feld=name] .ob-vorschlag').textContent"))
        self.assertEqual(self.wert("name"), "")                                                              # nur vorgeschlagen
        self.tab.js(f"document.querySelector('{OB} [data-feld=name] .ob-vorschlag button').click()")
        self.warten("document.getElementById('ob-f-name').value === 'Sternenfall'")
        self.assertTrue(self.tab.js(f"document.querySelector('{OB} [data-feld=name] .ob-vorschlag').hidden"))
        self.assertTrue(self.tab.js("document.getElementById('ob-f-name').classList.contains('ob-neu')"))   # füllt sich sichtbar
        self.assertTrue(self.tab.js(f"window.__erste === document.querySelector('{OB} .ob-nachricht') && window.__feld === document.getElementById('ob-f-name')"))
        self.assertEqual(self.tab.js(f"document.querySelectorAll('{OB} .ob-mensch').length"), 1)              # keine doppelte Nachricht
        self.assertIn("0.02", self.tab.js(f"document.querySelector('{OB} .ob-kosten').textContent"))
        self.assertEqual(self.pruefen("a2341-chat", "pc", "dunkel"), [])

    def test_fragezeichen_fragt_den_agenten(self):
        self.dialog()
        self.agent_starten("leer")
        self.tab.js(f"document.querySelector('{OB} [data-feld=projektordner] .ob-frage').click()")
        self.warten(f"document.querySelector('{OB} .ob-denkt').hidden && document.querySelectorAll('{OB} .ob-agent:not(.ob-denkt)').length >= 2")
        self.assertEqual(self.agent.anfragen, ["Was bedeutet das Feld Projektordner?"])
        self.assertTrue(self.tab.js(f"!!document.querySelector('{OB} .ob-agent b')"))                         # **fett** als Text gesetzt
        self.assertFalse(self.tab.js(f"document.querySelector('{OB} [data-feld=projektordner] .ob-vorschlag').hidden"))
        self.assertIsNone(self.tab.js(f"document.querySelector('{OB} [data-feld=lead]')"))                       # keine toten Felder

    def test_eigener_wert_gilt(self):
        self.dialog()
        self.agent_starten("leer")
        self.tab.js("(() => { const x = document.getElementById('ob-f-name'); x.value = 'Mein Name'; x.dispatchEvent(new Event('change')); })()")
        z: dict = {}
        for _ in range(40):
            sid = self.tab.js("sessionStorage.getItem('amw-onboarding-leer')")
            z = onboarding_agent.laden(sid)
            if z["felder"]["name"] == "Mein Name":
                break
            time.sleep(0.1)
        self.assertEqual(z["felder"]["name"], "Mein Name")

    def test_bestand_ordner_dann_ueberblick(self):
        ordner = tempfile.mkdtemp(dir=self.ordner.name)
        self.dialog()
        self.agent_starten("bestand")
        self.assertFalse(self.tab.js(f"document.querySelector('{OB} [data-feld=bestandsordner]').hidden"))    # A2347: ein Feld der Beschreibung
        self.tab.js(f"(() => {{ const x = document.getElementById('ob-f-bestandsordner'); x.value = {ordner!r}; x.dispatchEvent(new Event('change')); }})()")
        self.warten(f"document.querySelector('{OB} .ob-denkt').hidden && document.querySelectorAll('{OB} .ob-agent:not(.ob-denkt)').length >= 2")
        self.assertEqual(len(self.agent.anfragen), 1)
        self.assertIn(os.path.realpath(ordner), self.agent.anfragen[0])                                     # der Agent erfährt den Ordner
        self.assertEqual(self.pruefen("a2341-bestand", "pc", "dunkel"), [])

    def test_weiter_traegt_felder_in_die_schritte(self):
        self.dialog()
        self.agent_starten("leer")
        self.senden("Ein ruhiges Weltraumspiel.")
        for f in ("name", "beschreibung"):
            self.tab.js(f"document.querySelector('{OB} [data-feld={f}] .ob-vorschlag button').click()")
            self.warten(f"document.getElementById('ob-f-{f}').value !== ''")
        self.tab.js(f"[...document.querySelectorAll('{OB} .ob-aktionen .knopf')].find(b => b.classList.contains('haupt')).click()")
        self.warten(f"!document.querySelector('{OB}') && !document.querySelector('{DIALOG} [data-schritt=A1]').hidden")
        self.assertEqual(self.tab.js(f"document.querySelector('{DIALOG} [data-schritt=A1] input').value"), "Sternenfall")
        self.assertEqual(self.tab.js("document.getElementById('np-beschreibung').value"), "Ruhiges Weltraum-Aufbauspiel (Godot 4).")

    def test_ohne_agent_wie_bisher(self):
        self.dialog()
        self.tab.js(f"document.querySelector('{DIALOG} .npw-ohne-agent').click()")
        self.tab.js(f"document.querySelector('{DIALOG} .npw-wahl-k[data-weg=leer]').click()")
        self.warten(f"!document.querySelector('{DIALOG} [data-schritt=A1]').hidden")
        self.assertIsNone(self.tab.js(f"document.querySelector('{OB}')"))
        self.assertEqual(self.agent.anfragen, [])

    def test_stand_ueber_dem_chat_wahl_als_text(self):
        self.dialog()
        self.agent_starten("leer")
        self.senden("Frag mich etwas.")
        self.assertEqual(self.tab.js(f"document.querySelector('{OB} .ob-stand').textContent"), "Frage 1 · noch etwa 4 offen")
        letzte = f"[...document.querySelectorAll('{OB} .ob-agent:not(.ob-denkt)')].pop()"
        self.assertIn("1 = leeres Projekt", self.tab.js(f"{letzte}.textContent"))                                # ohne Angebot: Wahl bleibt Text
        self.assertNotIn("noch etwa", self.tab.js(f"{letzte}.textContent"))                                     # TL P1140: Stand nur im Kopf
        self.assertIsNone(self.tab.js(f"document.querySelector('{OB} .ob-wahl-k')"))
        self.assertEqual(self.pruefen("a2341-stand", "pc", "dunkel"), [])
        self.senden("1")
        self.warten(f"document.querySelectorAll('{OB} .ob-agent:not(.ob-denkt)').length >= 3")
        self.assertTrue(self.tab.js(f"document.querySelector('{OB} .ob-stand').hidden"))                          # ohne Stand keine Zeile

    def test_stand_nur_als_erste_zeile(self):
        self.dialog()
        lesen = "obStandLesen({!r})"
        r = self.tab.js(lesen.format("Frage 2 · noch etwa 3 offen\nWohin?"))
        self.assertEqual((r["stand"], r["text"]), ({"frage": 2, "offen": 3}, "Wohin?"))
        for text in ("Wohin?\nFrage 2 · noch etwa 3 offen", "Frage 2 – noch etwa 3 offen\nWohin?", "Das ist Frage 2 · noch etwa 3 offen"):
            self.assertIsNone(self.tab.js(lesen.format(text))["stand"], text)

    def test_handy_untereinander(self):
        self.dialog("handy")
        self.agent_starten("leer")
        self.senden("Ein ruhiges Weltraumspiel.")
        lage = self.tab.js(f"(() => {{ const c = document.querySelector('{OB} .ob-chat').getBoundingClientRect(),"
                           f" f = document.querySelector('{OB} .ob-felder').getBoundingClientRect(); return [c.bottom <= f.top + 1, c.width > 300]; }})()")
        self.assertGreater(self.tab.js(f"document.querySelector('{OB} .ob-eingabe textarea').offsetWidth"), 180)  # Eingabe nicht vom Knopf erdrückt
        self.assertEqual(lage, [True, True])
        self.assertEqual(self.pruefen("a2341-chat", "handy", "dunkel"), [])

    def test_bilder_hell(self):
        self.dialog("pc", "hell")
        self.agent_starten("leer")
        self.senden("Ein ruhiges Weltraumspiel.")
        self.assertEqual(self.pruefen("a2341-chat", "pc", "hell"), [])


class Bedienelement(_Basis):                 # A2347: das Bedienelement unter der Frage, Wörter aus der Feld-Beschreibung
    def test_wahl_knoepfe_unter_der_frage_klick_geht_an_den_agenten(self):
        self.dialog()
        self.agent_starten("leer")
        self.senden("Wie steht es?")
        zeilen = onboarding_agent.wahl_zeilen("lage", "de")
        knoepfe = f"[...document.querySelectorAll('{OB} .ob-angebot .ob-wahl-k')].map(b => b.textContent)"
        self.assertEqual(self.tab.js(knoepfe), zeilen)                                               # Wörter wie in der Beschreibung
        letzte = f"[...document.querySelectorAll('{OB} .ob-agent:not(.ob-denkt)')].pop().textContent"
        self.assertTrue(all(z in self.tab.js(letzte) for z in zeilen))                               # … und wie in der Frage
        self.assertEqual(self.tab.js(f"document.querySelector('{OB} .ob-angebot').dataset.gleich"), "ja")
        self.assertEqual(self.tab.js(f"document.querySelector('{OB} .ob-angebot-h').textContent"), "Ein Klick genügt.")
        self.assertEqual(self.pruefen("a2347-wahl", "pc", "dunkel"), [])
        self.tab.js(f"document.querySelectorAll('{OB} .ob-angebot .ob-wahl-k')[1].click()")
        self.warten(f"document.querySelector('{OB} .ob-angebot[data-art=ordner]')")
        self.assertEqual(self.agent.anfragen[-1], zeilen[1])                                         # als Antwort an den Agenten
        self.assertEqual(self.tab.js(f"[...document.querySelectorAll('{OB} .ob-mensch')].pop().textContent"), zeilen[1])
        self.assertEqual(self.tab.js(f"document.querySelectorAll('{OB} .ob-angebot').length"), 1)        # das alte Angebot ist weg
        self.assertEqual(self.tab.js(f"document.querySelector('{OB} [data-feld=lage] .ob-wahl-f.gewaehlt').dataset.wert"), "bestand")
        self.assertFalse(self.tab.js(f"document.querySelector('{OB} [data-feld=bestandsordner]').hidden"))
        self.assertTrue(self.tab.js(f"!!document.querySelector('{OB} .ob-angebot .ob-ordner-k')"))   # „Ordner wählen“ unter der Frage
        self.assertEqual(self.pruefen("a2347-ordner", "pc", "dunkel"), [])

    def test_freie_antwort_bleibt_moeglich(self):
        self.dialog()
        self.agent_starten("leer")
        self.senden("Wie steht es?")
        self.senden("Ich habe schon Skizzen.")
        self.assertEqual(self.agent.anfragen[-1], "Ich habe schon Skizzen.")
        self.assertIsNone(self.tab.js(f"document.querySelector('{OB} .ob-angebot')"))

    def test_bestaetigen_uebernimmt_den_vorschlag(self):
        self.dialog()
        self.agent_starten("leer")
        self.senden("Name?")
        self.assertIn("Sternenfall", self.tab.js(f"document.querySelector('{OB} .ob-angebot .ob-bestaetigen-k').textContent"))
        self.tab.js(f"document.querySelector('{OB} .ob-angebot .ob-bestaetigen-k').click()")
        self.warten("document.getElementById('ob-f-name').value === 'Sternenfall'")
        self.assertIn("Sternenfall", self.agent.anfragen[-1])

    def test_bilder_handy_und_hell(self):
        for g, th in (("handy", "dunkel"), ("pc", "hell"), ("handy", "hell")):
            with self.subTest(g=g, th=th):
                self.dialog(g, th)
                self.agent_starten("leer")
                self.senden("Wie steht es?")
                self.assertEqual(self.pruefen("a2347-wahl", g, th), [])


class Seite(unittest.TestCase):                # ohne Browser: Texte und Verdrahtung
    def test_texte_in_beiden_sprachen(self):
        de, en = workbench.texte("de"), workbench.texte("en")
        neu = [k for k in de if k.startswith("ob_") or k in ("npw_ohne_agent", "npw_mit_agent", "npw_wahl_leer_h_agent", "npw_wahl_bestand_h_agent")]
        self.assertGreaterEqual(len(neu), 20)                                   # A2347: Feldnamen aus der Feld-Beschreibung
        for k in neu:
            self.assertTrue(en.get(k), k)

    def test_nur_am_pc_und_echte_rueckseite(self):
        html = workbench.seite()
        self.assertIn("let mitAgent = !API;", html)                                                          # online: ohne Agent
        for x in ('schicken("/api/onboarding/neu"', 'schicken("/api/onboarding/zeigen"', 'api("uebernehmen"', 'api("feld"',
                  'fragen("antwort"', 'fragen("erklaeren"', 'schicken("/api/onboarding/" + aktion'):
            self.assertIn(x, html)


if __name__ == "__main__":
    unittest.main()
