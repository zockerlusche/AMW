"""A2433 Punkt 1 (B2989/B2990, Mockup D2914; Marcel 05.12., TL #40288): die Takt-Zeile der AMW-Karte.
Je Aufsichtsrunde mit Tat EIN Chip mit kurzem Runden-Namen („Nachwecken“, „Verteilen“, „Bündel-Auslöser“) – kein Herzschlag-Satz, keine
#Nummer, kein Text und kein Zähler (bewusst anders als D2914). Die Chips bleiben stehen, bis ein Takt mit Tat neue bringt; der Tooltip
zeigt alle Namen, der eines Chips die Sätze seiner Runde. Läuft auch bei prefers-reduced-motion (sichtbar, ohne Bewegung).
Die Runden-Namen kommen aus einer Zuordnung Art → Kurzname (DE/EN), nicht aus dem Satztext."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import json
import re
import time
import unittest

from tests.rundgang import Rundgang
from tests.test_leitstand_abnahme import FERTIG
from tests.test_leitstand_takt import SENDEN, texte

Z = ".ls-amw .ls-takt-zeile"
# alle Arten, die der Herzschlag kennt (amw_s_<art>, ohne die Einzahl-/Varianten-Endungen)
VARIANTE = re.compile(r"(_m|0|1|_raus|_bis|_lead|_push|_E\d+)$")              # wie LS_RUNDE_VARIANTE in 17-leitstand.js


class Texte(unittest.TestCase):
    def test_jede_art_hat_einen_kurznamen_de_en(self):
        for sp in ("de", "en"):
            d = texte(sp)
            arten = {VARIANTE.sub("", k[len("amw_s_"):]) for k in d if k.startswith("amw_s_")}
            fehlt = sorted(a for a in arten if f"amw_rn_{a}" not in d)
            self.assertEqual(fehlt, [], sp)
            for k, v in d.items():
                if k.startswith("amw_rn_"):
                    self.assertNotIn("{", v, k)                                  # Kurzname ohne Werte, ohne #Nummer
                    self.assertLessEqual(len(v), 18, (k, v))
        self.assertEqual(texte("de")["amw_rn_nachgeweckt"], "Nachwecken")
        self.assertEqual(texte("de")["amw_rn_verteilt"], "Verteilen")
        self.assertEqual(texte("de")["amw_rn_angestossen"], "Bündel-Auslöser")

    def test_kein_zaehler_und_kein_text_mehr(self):
        for sp in ("de", "en"):
            d = texte(sp)
            self.assertFalse([k for k in d if k in ("amw_takt_nichts", "amw_takt_letzte", "amw_takt_taten", "amw_takt_tat1")], sp)


class Seite(Rundgang):
    def strom(self, art, daten):
        self.tab.js(SENDEN % (art, self.pid, json.dumps(daten)))

    def zeile(self, art, zeit, **w):
        return {"zeit": zeit, "gruppe": "waechter", "art": art, "w": w, "bezug": "", "schritt": False}

    def takt(self, nr, zeit, ende, zeilen):
        self.strom("aufsicht_start", {"zeit": zeit, "nr": nr, "takt_s": 30})
        for z in zeilen:
            self.strom("herzschlag", {"zeile": z})
        self.strom("aufsicht_ende", {"zeit": ende, "nr": nr, "taten": {str(self.pid): len(zeilen)}})

    def chips(self):
        return self.tab.js(f"[...document.querySelectorAll('{Z} .ls-chip')].map(c => c.textContent)")

    def test_je_runde_ein_chip_ohne_zaehler_bleibt_stehen_auch_bei_reduced_motion(self):
        self.groesse("pc")
        self.oeffnen("start", FERTIG)
        self.tab.senden("Emulation.setEmulatedMedia", features=[{"name": "prefers-reduced-motion", "value": "reduce"}])
        self.takt(7, "2026-12-05T11:28:00Z", "2026-12-05T11:28:03Z", [
            self.zeile("nachgeweckt", "2026-12-05T11:28:01Z", nr="40161"),
            self.zeile("verteilt", "2026-12-05T11:28:01Z", a="A2433", agent="CCamw3", grund="frei"),
            self.zeile("nachgeweckt", "2026-12-05T11:28:02Z", nr="40162"),
            self.zeile("angestossen", "2026-12-05T11:28:02Z", bereit=5, ab=4)])
        time.sleep(4.5)
        self.assertEqual(self.chips(), ["Nachwecken", "Verteilen", "Bündel-Auslöser"])        # je Runde ein Chip, Kurzname, kein Satz
        self.assertTrue(self.tab.js(f"[...document.querySelectorAll('{Z} .ls-chip')].every(c => c.offsetWidth > 0 && getComputedStyle(c).opacity === '1')"))
        self.assertEqual(self.tab.js(f"document.querySelector('{Z}').title"), "Nachwecken, Verteilen, Bündel-Auslöser")   # Tooltip: alle Namen
        tip = self.tab.js(f"document.querySelector('{Z} .ls-chip').title")
        self.assertIn("#40161", tip)                                                             # der Chip: alle Sätze seiner Runde
        self.assertIn("#40162", tip)
        text = self.tab.js(f"document.querySelector('{Z}').textContent")
        for x in ("Nachwecken", "Verteilen", "Bündel-Auslöser"):
            text = text.replace(x, "")
        self.assertEqual(re.sub(r"\d\d:\d\d:\d\d", "", text).strip(), "")                        # kein Zähler, kein Text (die Uhrzeit in Ortszeit)
        self.assertEqual(self.tab.js("lsRunde({art: 'entscheidung_E5'})"), "Entscheidung")       # nicht „Tat“
        self.assertFalse(self.tab.js(f"!!document.querySelector('{Z} .ls-takt-zahl, {Z} .ls-takt-leer')"))
        self.takt(8, "2026-12-05T11:28:30Z", "2026-12-05T11:28:31Z", [])                      # ohne Tat: die Chips bleiben stehen
        time.sleep(0.4)
        self.assertEqual(self.chips(), ["Nachwecken", "Verteilen", "Bündel-Auslöser"])
        self.takt(9, "2026-12-05T11:29:00Z", "2026-12-05T11:29:01Z", [self.zeile("waechter", "2026-12-05T11:29:00Z")])   # neue kommen
        time.sleep(1.5)
        self.assertEqual(self.chips(), [self.tab.js("t('amw_rn_waechter')")])
        self.tab.senden("Emulation.setEmulatedMedia", features=[])

    def test_handy_englisch_und_unbekannte_art(self):
        self.groesse("handy")
        self.oeffnen("start", FERTIG)
        self.takt(9, "2026-12-05T11:29:00Z", "2026-12-05T11:29:01Z", [self.zeile("weckruf", "2026-12-05T11:29:00Z", agent="CCamw3", n=2)])
        time.sleep(1.5)
        self.assertEqual(self.chips(), [self.tab.js("t('amw_rn_weckruf')")])
        self.assertTrue(self.tab.js(f"document.querySelector('{Z} .ls-chip').getBoundingClientRect().right <= innerWidth"))
        self.assertEqual(self.tab.js("lsRunde({ art: 'gibt_es_nicht' })"), self.tab.js("t('amw_rn_sonst')"))
        self.assertEqual(self.tab.js("(() => { const s = sprache; sprache = 'en'; const x = lsRunde({ art: 'nachgeweckt' }); sprache = s; return x; })()"),
                         texte("en")["amw_rn_nachgeweckt"])


if __name__ == "__main__":
    unittest.main()
