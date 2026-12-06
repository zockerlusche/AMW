"""A2341 → A2407 (B2980 Paket 2, Mockup D2814, B2987): Onboarding als eigene Seite „Neues Projekt“ (#neu) – links der Agent,
rechts nur, was entsteht; Grunddaten als eine Zeile, die Felder hinter ✎. EIN Fragemuster: jede Frage – vom Agenten oder von der
AMW (Ordner, Team, Anlegen) – ist dieselbe Karte mit Wahlen, Folge und Empfehlung; Klick oder getippte Nummer (B21a).
Geprüft im Test-Browser gegen die echte Rückseite (/api/onboarding/…) – nur der SDK-Zug selbst ist eine Attrappe. Nichts wird
neu gezeichnet (A2217, TH156 Regel 10). Bilder PC/Handy über AMW_RUNDGANG_BILDER."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import os
import tempfile
import time
import unittest
from unittest import mock

from amw import onboarding_agent, workbench
from tests.rundgang import Rundgang

DIALOG = ".dialog .npw"
OB = "#inhalt .ob-seite"
KARTE = {"art": "frage", "titel": "Joker-Modus als eigenes Thema?", "stand": {"frage": 1, "offen": 2}, "empfehlung": 1,
         "zitat": "2 Texte: Brainstorming, Zusatz zum Schalten",
         "wahlen": [{"wort": "Eigenes Thema TH7", "folge": "wird mitgeplant und gepflegt"},
                    {"wort": "Nur aufgelistet", "folge": "bleibt im Ordner, keiner plant es"}]}
FRAGE_TEXT = ("26 Dateien gesichtet → 7 Themen.\nFrage 1 · noch etwa 2 offen\nJoker als Thema?\n1 = Eigenes Thema TH7\n"
              "2 = Nur aufgelistet\nEmpfehlung: 1")


class Attrappe:
    """Statt des SDK-Zugs: merkt sich jede Anfrage und antwortet je nach Text – wie der Agent über seine Werkzeuge."""
    def __init__(self):
        self.anfragen = []

    def __call__(self, _py, z, text):
        self.anfragen.append(text)
        e = {"kosten_usd": 0.01 * len(self.anfragen), "vorschlaege": z["vorschlaege"], "sdk_sitzung": "s1"}
        if text in ("Sichte.", "2 = Nur aufgelistet", "Ich will erst mehr wissen."):
            return {**e, "antwort": FRAGE_TEXT if text == "Sichte." else "Gut.", "angebot": dict(KARTE)}
        if text == "Wie steht es?":                                                      # A2347: Wahl-Feld der Beschreibung
            zeilen = onboarding_agent.wahl_zeilen("lage", "de")
            return {**e, "antwort": "Wie steht es?\n" + "\n".join(zeilen), "angebot": {"art": "wahl", "feld": "lage", "hinweis": "Neu oder Bestand?"}}
        if text == onboarding_agent.wahl_zeilen("lage", "de")[1]:
            return {**e, "antwort": "Dann wähl den Ordner.", "angebot": {"art": "ordner", "feld": "bestandsordner", "hinweis": "Ordner mit dem Bestand"}}
        if text == "Name?":
            return {**e, "antwort": "Als Namen schlage ich „Sternenfall“ vor.", "vorschlaege": {"name": {"wert": "Sternenfall", "grund": "Titel in idee.md"}},
                    "angebot": {"art": "bestaetigen", "feld": "name", "hinweis": "Passt der Name?"}}
        if "Projektordner" in text:
            return {**e, "antwort": "Der **Ordner** mit dem Code. Vorschlag: `F:/Sternenfall`.",
                    "vorschlaege": {**z["vorschlaege"], "projektordner": {"wert": "F:/Sternenfall", "grund": "neben den anderen Projekten"}}}
        return {**e, "antwort": "Als Namen schlage ich „Sternenfall“ vor – der Titel aus idee.md. Passt das?",
                "vorschlaege": {"name": {"wert": "Sternenfall", "grund": "Titel in konzept/idee.md"},
                                "beschreibung": {"wert": "Ruhiges Weltraum-Aufbauspiel (Godot 4).", "grund": "aus idee.md"}}}


class _Basis(Rundgang):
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

    def seite(self, weg="leer", g="pc", t="dunkel"):
        self.dialog(g, t)
        self.tab.js(f"document.querySelector('{DIALOG} .npw-wahl-k[data-weg={weg}]').click()")
        self.warten(f"document.querySelector('{OB} .ob-verlauf') && sessionStorage.getItem('amw-onboarding-{weg}')"
                    f" && document.querySelector('{OB} .ob-stufen span')")

    def warten_agent(self, n):
        for _ in range(300):                                    # erster Zug nach kaltem Start unter Last: bis 30 s
            if len(self.agent.anfragen) >= n and self.tab.js(f"document.querySelector('{OB} .ob-denkt').hidden"):
                return
            time.sleep(0.1)
        self.fail(f"Agent nicht {n}× gefragt: {self.agent.anfragen}")

    def schreiben(self, text):
        n = len(self.agent.anfragen)
        self.tab.js(f"(() => {{ const e = document.querySelector('{OB} .ob-eingabe textarea'); e.value = {text!r}; }})()")
        self.tab.js(f"document.querySelector('{OB} .ob-eingabe .knopf').click()")
        self.warten_agent(n + 1)

    def felder_auf(self):
        if self.tab.js(f"document.querySelector('{OB} .ob-felder').hidden"):
            self.tab.js(f"document.querySelector('{OB} .ob-stift').click()")
        self.warten(f"!document.querySelector('{OB} .ob-felder').hidden")

    def feld(self, f, wert):
        self.tab.js(f"(() => {{ const x = document.getElementById('ob-f-{f}'); x.value = {wert!r}; x.dispatchEvent(new Event('change')); }})()")
        self.stabil(f"document.getElementById('ob-f-{f}').value === {wert!r}")

    def wert(self, feld):
        return self.tab.js(f"document.getElementById('ob-f-{feld}').value")


class Seite(_Basis):
    def test_startbild_zwei_wege(self):
        self.dialog()
        self.assertEqual(self.tab.js(f"[...document.querySelectorAll('{DIALOG} .npw-wahl-k')].map(b => b.dataset.weg)"), ["leer", "bestand"])
        self.assertFalse(self.tab.js(f"document.querySelector('{DIALOG} .npw-ohne-agent').hidden"))

    def test_mit_agent_eigene_seite_rechts_was_entsteht(self):
        self.seite()
        self.assertEqual(self.tab.js("location.hash"), "#neu")
        self.assertIsNone(self.tab.js("document.querySelector('.dialog-hg')"))                                 # kein Dialog mehr (B22)
        self.assertTrue(self.tab.js(f"!!document.querySelector('{OB} .ob-raster > .ob-chat + .ob-entsteht')"))
        self.assertTrue(self.tab.js(f"document.querySelector('{OB} .ob-felder').hidden"))                      # Felder hinter ✎
        self.assertEqual(self.tab.js(f"document.querySelector('{OB} .ob-stufen .jetzt').dataset.stufe"), "grunddaten")
        self.felder_auf()
        sichtbar = [f["feld"] for s in onboarding_agent.MASKE for f in s["felder"] if not f.get("nur_wenn")]
        self.assertEqual(self.tab.js(f"[...document.querySelectorAll('{OB} .ob-feld:not([hidden])')].map(f => f.dataset.feld)"), sichtbar)
        self.assertEqual(self.tab.js(f"document.querySelectorAll('{OB} .ob-feld:not([hidden]) .ob-frage').length"), len(sichtbar))
        self.assertEqual(self.tab.js(f"document.querySelector('{OB} [data-feld=lage] .ob-wahl-f.gewaehlt').dataset.wert"), "neu")
        self.assertIsNone(self.tab.js(f"document.querySelector('{OB} [data-feld=lead]')"))                     # keine toten Felder
        self.assertEqual(self.pruefen("a2407-seite-felder", "pc", "dunkel"), [])

    def test_vorschlag_uebernehmen_ohne_neuzeichnen(self):
        self.seite()
        self.tab.js(f"window.__erste = document.querySelector('{OB} .ob-nachricht'); window.__feld = document.getElementById('ob-f-name')")
        self.schreiben("Ein ruhiges Weltraumspiel.")
        self.assertEqual(self.agent.anfragen, ["Ein ruhiges Weltraumspiel."])
        self.felder_auf()
        self.assertIn("Sternenfall", self.tab.js(f"document.querySelector('{OB} [data-feld=name] .ob-vorschlag').textContent"))
        self.assertEqual(self.wert("name"), "")                                                                # nur vorgeschlagen
        self.tab.js(f"document.querySelector('{OB} [data-feld=name] .ob-vorschlag button').click()")
        self.warten(f"document.getElementById('ob-f-name').value === 'Sternenfall' && document.querySelector('{OB} .ob-g-name').textContent === 'Sternenfall'")
        self.assertTrue(self.tab.js(f"window.__erste === document.querySelector('{OB} .ob-nachricht') && window.__feld === document.getElementById('ob-f-name')"))
        self.assertEqual(self.tab.js(f"document.querySelector('{OB} .ob-g-kennung').textContent"), "sternenfall")   # B4: Vorschlag
        self.assertTrue(self.tab.js(f"document.querySelector('{OB} .ob-g-kennung').classList.contains('vor')"))
        self.assertEqual(self.tab.js(f"document.querySelectorAll('{OB} .ob-mensch').length"), 1)
        self.assertIn("0.01", self.tab.js(f"document.querySelector('{OB} .ob-kosten').textContent"))

    def test_fragezeichen_fragt_den_agenten(self):
        self.seite()
        self.felder_auf()
        self.tab.js(f"document.querySelector('{OB} [data-feld=projektordner] .ob-frage').click()")
        self.warten_agent(1)
        self.assertEqual(self.agent.anfragen, ["Was bedeutet das Feld Projektordner?"])
        self.warten(f"!!document.querySelector('{OB} .ob-agent b')")                                           # **fett** als Text gesetzt

    def test_eigener_wert_gilt(self):
        self.seite()
        self.tab.js("(() => { const x = document.getElementById('ob-f-name'); x.value = 'Mein Name'; x.dispatchEvent(new Event('change')); })()")
        z: dict = {}
        for _ in range(40):
            z = onboarding_agent.laden(self.tab.js("sessionStorage.getItem('amw-onboarding-leer')"))
            if z["felder"]["name"] == "Mein Name":
                break
            time.sleep(0.1)
        self.assertEqual(z["felder"]["name"], "Mein Name")

    def test_bestand_ordnerkarte_dann_beginnt_der_agent(self):
        ordner = tempfile.mkdtemp(dir=self.ordner.name)
        self.seite("bestand")
        karte = f"{OB} .ob-amw-karte[data-art=amw]"
        self.warten(f"document.querySelector('{karte} .ob-k-titel')")                                          # B1: klarer erster Schritt
        self.assertEqual(self.tab.js(f"document.querySelectorAll('{karte} .ob-k-wahl').length"), 1)
        self.assertEqual(self.tab.js(f"document.querySelector('{OB} .ob-stufen .jetzt').dataset.stufe"), "ordner")
        self.assertEqual(self.pruefen("a2407-ordner", "pc", "dunkel"), [])
        self.feld("bestandsordner", ordner)
        self.warten_agent(1)
        self.assertIn(os.path.realpath(ordner), self.agent.anfragen[0])                                       # der Agent beginnt selbst
        self.warten(f"document.querySelector('{OB} .ob-stufen .jetzt').dataset.stufe === 'sichtung'")

    def test_stand_nur_als_erste_zeile(self):
        self.dialog()
        lesen = "obStandLesen({!r})"
        r = self.tab.js(lesen.format("Frage 2 · noch etwa 3 offen\nWohin?"))
        self.assertEqual((r["stand"], r["text"]), ({"frage": 2, "offen": 3}, "Wohin?"))
        for text in ("Wohin?\nFrage 2 · noch etwa 3 offen", "Frage 2 – noch etwa 3 offen\nWohin?", "Das ist Frage 2 · noch etwa 3 offen"):
            self.assertIsNone(self.tab.js(lesen.format(text))["stand"], text)

    def test_handy_erst_die_leiste_dann_der_chat(self):
        self.seite("leer", "handy")
        self.schreiben("Sichte.")
        lage = self.tab.js(f"(() => {{ const c = document.querySelector('{OB} .ob-chat').getBoundingClientRect(),"
                           f" l = document.querySelector('{OB} .ob-leiste').getBoundingClientRect(); return [l.bottom <= c.top + 1, c.width > 300, l.height >= 40]; }})()")
        self.assertEqual(lage, [True, True, True])
        self.assertGreater(self.tab.js(f"document.querySelector('{OB} .ob-eingabe textarea').offsetWidth"), 180)
        self.assertEqual(self.pruefen("a2407-karte", "handy", "dunkel"), [])
        self.tab.js(f"document.querySelector('{OB} .ob-leiste').click()")
        self.warten(f"document.querySelector('{OB} .ob-entsteht').classList.contains('auf')")
        self.assertEqual(self.pruefen("a2407-entsteht", "handy", "hell"), [])


class Fragemuster(_Basis):
    def test_karte_mit_folge_und_empfehlung_klick_geht_an_den_agenten(self):
        self.seite()
        self.schreiben("Sichte.")
        k = f"{OB} .ob-karte[data-art=agent]"
        self.warten(f"document.querySelector('{k}')")
        self.assertEqual(self.tab.js(f"document.querySelector('{k} .ob-k-titel').textContent"), KARTE["titel"])
        self.assertEqual(self.tab.js(f"document.querySelector('{k} .ob-k-stand').textContent"), "Frage 1 · noch etwa 2 offen")
        self.assertEqual(self.tab.js(f"[...document.querySelectorAll('{k} .ob-k-wort')].map(x => x.textContent)"), [w["wort"] for w in KARTE["wahlen"]])
        self.assertEqual(self.tab.js(f"[...document.querySelectorAll('{k} .ob-k-folge')].map(x => x.textContent)"), [w["folge"] for w in KARTE["wahlen"]])
        self.assertEqual(self.tab.js(f"[...document.querySelectorAll('{k} .ob-k-wahl.empfohlen')].map(x => x.dataset.wahl)"), ["1"])
        letzte = self.tab.js(f"[...document.querySelectorAll('{OB} .ob-agent:not(.ob-denkt)')].pop().textContent")
        self.assertEqual(letzte, "26 Dateien gesichtet → 7 Themen.\nJoker als Thema?")                     # Zeilen nur in der Karte
        self.assertTrue(self.tab.js(f"document.querySelector('{OB} .ob-stand').hidden"))                      # Stand nur in der Karte
        self.assertEqual(self.tab.js(f"getComputedStyle(document.querySelector('{k} .ob-k-wort')).textTransform"), "none")   # B11
        for g, th in (("pc", "dunkel"), ("pc", "hell")):
            self.groesse(g)
            self.thema(th)
            self.assertEqual(self.pruefen("a2407-karte", g, th), [])
        self.tab.js(f"document.querySelector('{k} .ob-k-wahl[data-wahl=\"2\"]').click()")
        self.warten_agent(2)
        self.assertEqual(self.agent.anfragen[-1], "2 = Nur aufgelistet")
        self.warten(f"document.querySelector('{OB} .ob-karte.beantwortet .ob-k-antwort').textContent === '2 Nur aufgelistet'")
        self.assertEqual(self.tab.js(f"document.querySelectorAll('{OB} .ob-mensch').length"), 1)              # nur die erste Eingabe
        self.assertEqual(self.tab.js(f"document.querySelectorAll('{OB} .ob-karte:not(.beantwortet)').length"), 1)   # die neue Frage

    def test_getippte_nummer_gilt_wie_der_klick(self):
        self.seite()
        self.schreiben("Sichte.")
        self.schreiben("2")
        self.assertEqual(self.agent.anfragen[-1], "2 = Nur aufgelistet")                                     # B21a
        self.warten(f"document.querySelector('{OB} .ob-karte.beantwortet .ob-k-antwort').textContent === '2 Nur aufgelistet'")

    def test_freie_antwort_bleibt_moeglich(self):
        self.seite()
        self.schreiben("Sichte.")
        self.schreiben("Ich will erst mehr wissen.")
        self.assertEqual(self.agent.anfragen[-1], "Ich will erst mehr wissen.")
        self.warten(f"document.querySelector('{OB} .ob-karte.beantwortet .ob-k-antwort').textContent === 'Ich will erst mehr wissen.'")

    def test_wahl_feld_und_ordner_im_selben_muster(self):
        self.seite()
        self.schreiben("Wie steht es?")
        k = f"{OB} .ob-karte[data-art=agent]:not(.beantwortet)"
        lage = onboarding_agent.feld_beschreibung("lage")
        assert lage
        woerter = [w["wort"]["de"] for w in lage["werte"]]
        self.assertEqual(self.tab.js(f"[...document.querySelectorAll('{k} .ob-k-wort')].map(x => x.textContent)"), woerter)
        self.tab.js(f"document.querySelector('{k} .ob-k-wahl[data-wahl=\"2\"]').click()")
        self.warten_agent(2)
        self.assertEqual(self.agent.anfragen[-1], onboarding_agent.wahl_zeilen("lage", "de")[1])
        self.warten(f"document.querySelectorAll('{k} .ob-k-wahl').length === 1")
        self.assertEqual(self.tab.js(f"document.querySelectorAll('{k} .ob-k-wahl').length"), 1)              # „Ordner wählen“
        self.felder_auf()
        self.assertEqual(self.tab.js(f"document.querySelector('{OB} [data-feld=lage] .ob-wahl-f.gewaehlt').dataset.wert"), "bestand")

    def test_bestaetigen_uebernimmt_den_vorschlag(self):
        self.seite()
        self.schreiben("Name?")
        k = f"{OB} .ob-karte[data-art=agent]:not(.beantwortet)"
        self.assertEqual(self.tab.js(f"document.querySelector('{k} .ob-k-zitat').textContent"), "Sternenfall")
        self.tab.js(f"document.querySelector('{k} .ob-k-wahl[data-wahl=\"1\"]').click()")
        self.warten("document.getElementById('ob-f-name').value === 'Sternenfall'")
        self.assertIn("Sternenfall", self.agent.anfragen[-1])


class TeamUndAnlegen(_Basis):
    def test_team_karte_nach_den_grunddaten(self):
        self.seite()
        self.felder_auf()
        self.feld("name", "SweepIt3D")
        self.feld("projektordner", self.ordner.name)
        k = f"{OB} .ob-amw-karte"
        self.warten(f"document.querySelector('{OB} .ob-stufen .jetzt').dataset.stufe === 'team' && document.querySelector('{k}')")
        self.assertIn("CCswTL", self.tab.js(f"document.querySelector('{k} .ob-k-zitat').textContent"))     # B18b
        self.assertIn("sweepit3d", self.tab.js(f"document.querySelector('{k} .ob-k-zitat').textContent"))  # B4
        self.assertEqual(self.pruefen("a2407-team", "pc", "dunkel"), [])
        self.tab.js(f"document.querySelector('{k} .ob-k-wahl[data-wahl=\"2\"]').click()")                     # Namen ändern
        self.warten(f"document.querySelector('{k} .ob-team-form input')")
        self.tab.js(f"(() => {{ const i = document.querySelectorAll('{k} .ob-team-form input'); i[0].value = 'Chef'; i[1].value = 'Eins, Zwei'; }})()")
        self.tab.js(f"document.querySelector('{k} .ob-team-form .knopf').click()")
        self.warten(f"document.querySelector('{OB} .ob-stufen .jetzt').dataset.stufe === 'anlegen'")
        self.assertEqual(self.tab.js(f"document.querySelector('{OB} [data-block=team]').innerText.split('\\n')"), ["TEAM", "Chef · Lead", "Eins", "Zwei"])
        self.warten(f"document.querySelector('{k} .ob-k-titel').textContent === 'SweepIt3D anlegen?'")
        self.assertEqual(self.agent.anfragen, [])                                                             # ohne Agent, ohne Kosten

    def test_nummer_gilt_auch_fuer_karten_der_amw(self):
        self.seite()
        self.felder_auf()
        self.feld("name", "SweepIt3D")
        self.feld("projektordner", self.ordner.name)
        self.warten(f"document.querySelector('{OB} .ob-amw-karte .ob-k-zitat')")
        self.tab.js(f"(() => {{ const e = document.querySelector('{OB} .ob-eingabe textarea'); e.value = '1'; }})()")
        self.tab.js(f"document.querySelector('{OB} .ob-eingabe .knopf').click()")
        self.warten(f"document.querySelector('{OB} .ob-stufen .jetzt').dataset.stufe === 'anlegen'")
        self.assertEqual(self.agent.anfragen, [])


class Verdrahtung(unittest.TestCase):                # ohne Browser: Texte und Verdrahtung
    def test_texte_in_beiden_sprachen(self):
        de, en = workbench.texte("de"), workbench.texte("en")
        neu = [k for k in de if k.startswith("ob_") or k in ("npw_ohne_agent", "npw_mit_agent", "npw_wahl_leer_h_agent", "npw_wahl_bestand_h_agent")]
        self.assertGreaterEqual(len(neu), 50)
        for k in neu:
            self.assertTrue(en.get(k), k)

    def test_nur_am_pc_und_echte_rueckseite(self):
        html = workbench.seite()
        self.assertIn("let mitAgent = !API;", html)                                                          # online: ohne Agent
        for x in ('schicken("/api/onboarding/neu"', 'schicken("/api/onboarding/zeigen"', 'api("uebernehmen"', 'api("feld"', 'api("team"',
                  'fragen("antwort"', 'fragen("erklaeren"', 'schicken("/api/onboarding/" + aktion', "neu: sichtNeuesProjekt",
                  'schicken("/api/projekt/neu", { ...z.anlegen'):
            self.assertIn(x, html)


if __name__ == "__main__":
    unittest.main()
