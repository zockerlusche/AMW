"""A2862 (F5570=A, Marcel 12.12. 07:36/07:39 über TL #46749/#46750: „Ja, bitte bring da mal Ordnung rein.“): die alte Seite #arbeit
(Planung › Aufgaben) wird aufgelöst.
1. Die Arbeitsliste je Agent steht im Ablauf als Filter „nach Agent“: gewählt, zeigt der Ablauf nur die Pakete dieses Agenten (laufend,
   offen, gelaufen); Zeilen ohne eines seiner Pakete fallen weg. Ziehen geht nur ohne Filter (die Reihenfolge braucht den ganzen Plan).
2. Das Board „läuft/wartet/blockiert“ ist ersatzlos weg, 3. die Paketliste „Bereit zum Merge“ auch.
4. Die Seite #arbeit gibt es nicht mehr; alte Wege (#arbeit, zeige("arbeit")) führen auf den Projektweg."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import json
import os
import unittest

from tests.rundgang import Rundgang

SKRIPT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "amw", "workbench", "skript")

# feste Ablauf-Daten (Aufbau wie ablauf_api.ansicht): CC1 hat A11 (läuft) und A13 (offen), CC2 hat A12 (offen) und A14 (gelaufen)
ABLAUF = {
    "kopf": {"agenten": 2, "plaetze": 1},
    "gelaufen": [{"version": "1.0.0", "zeit_utc": "2026-12-12T06:00:00Z",
                  "pakete": [{"aid": 14, "titel": "Gelaufen von CC2", "agent": "CC2"}]}],
    "laeuft": [{"aid": 11, "titel": "Läuft bei CC1", "agent": "CC1", "stufe": "programmiert"}],
    "offen": [[{"aid": 12, "titel": "Offen bei CC2", "agent": "CC2", "start_utc": "2026-12-12T09:00:00Z", "ende_utc": "2026-12-12T10:00:00Z"}],
              [{"aid": 13, "titel": "Offen bei CC1", "agent": "CC1", "start_utc": "2026-12-12T10:00:00Z", "ende_utc": "2026-12-12T11:00:00Z"}]],
    "haltepunkte": [],
}


class Seite(Rundgang):
    def ablauf_mit(self, daten):
        """Der Ablauf bekommt feste Daten (holen für /api/ablauf ersetzt), dann die Seite öffnen."""
        self.oeffnen("start", "typeof sichtAblauf === 'function'")
        self.tab.js("(() => { const alt = holen; window.ALF_FEST = " + json.dumps(daten) + ";"
                    " holen = async (w, ...r) => String(w).startsWith('/api/ablauf') ? JSON.parse(JSON.stringify(window.ALF_FEST)) : alt(w, ...r);"
                    " zeige('ablauf'); })(); true")
        self.warten("document.querySelector('.alf-agent') && document.querySelectorAll('.alf-stapel').length >= 3")

    def sichtbar(self):
        return self.tab.js("[...document.querySelectorAll('.alf-stapel, .alf-gelaufen .alf-chip')].filter(s => s.offsetParent !== null).map(s => +s.dataset.aid).sort((a, b) => a - b)")

    def waehlen(self, wert):
        self.tab.js(f"(() => {{ const s = document.querySelector('.alf-agent'); s.value = {json.dumps(wert)}; s.dispatchEvent(new Event('change')); }})(); true")

    def test_filter_nach_agent(self):
        for g in ("pc", "handy"):
            self.groesse(g)
            self.ablauf_mit(ABLAUF)
            self.tab.js("document.querySelector('.alf-zone.gelaufen button')?.click(); true")       # gelaufen aufklappen
            optionen = self.tab.js("[...document.querySelectorAll('.alf-agent option')].map(o => o.value)")
            self.assertEqual(optionen[0], "", g)                                                         # zuerst „alle Agenten“
            self.assertEqual(sorted(optionen[1:]), ["CC1", "CC2"], g)
            self.assertEqual(self.sichtbar(), [11, 12, 13, 14], g)
            self.waehlen("CC1")
            self.assertEqual(self.sichtbar(), [11, 13], g)
            self.assertEqual(self.tab.js("[...document.querySelectorAll('.alf-raster .alf-zeile[data-row]')].filter(z => z.offsetParent !== null).length"), 1, g)
            self.assertFalse(self.tab.js("[...document.querySelectorAll('.alf-griff')].some(x => x.offsetParent !== null)"), g)   # kein Ziehen mit Filter
            self.waehlen("")
            self.assertEqual(self.sichtbar(), [11, 12, 13, 14], g)

    def test_filter_bleibt_beim_neu_zeichnen(self):
        self.groesse("pc")
        self.ablauf_mit(ABLAUF)
        self.waehlen("CC2")
        self.tab.js("alfNeu(); true")                                                                      # wie nach Ziehen/Knöpfen bzw. im Takt
        self.assertEqual(self.tab.js("document.querySelector('.alf-agent').value"), "CC2")
        self.assertEqual([a for a in self.sichtbar() if a != 14], [12])

    def test_arbeit_fuehrt_auf_den_projektweg(self):
        self.groesse("pc")
        self.oeffnen("start", "typeof zeige === 'function'")
        self.tab.js("zeige('arbeit'); true")
        self.warten("zustand.sicht === 'projektweg'")
        self.tab.js("location.hash = '#arbeit'; true")
        self.warten("zustand.sicht === 'projektweg'")
        self.assertEqual(self.tab.js("[typeof sichtArbeit, typeof arbeitPakete, typeof pkMerge, typeof arbeitslisten]"), ["undefined"] * 4)
        self.assertFalse(self.tab.js("!!document.querySelector('.board, .pk-merge, .pk-liste')"))


    def test_planung_ohne_reiter_die_vier_im_projektweg(self):
        """F5610=A: #planung bleibt für Zeitleiste und Freigaben, ohne Reiterleiste; Risiken, Plan-Check, Protokoll öffnen im Projektweg
        das Seitenfenster (dieselben Ansichten, pwHintenLaden). Seit dem Umbau von Schritt 5 (TH200 K4) steht das Leitbild unter
        Einstellungen › Projekt – die alte Adresse führt dorthin."""
        self.groesse("pc")
        self.oeffnen("start", "typeof zeige === 'function'")
        self.tab.js("zustand.planReiter = 'leitbild'; zeige('planung'); true")
        self.warten("zustand.sicht === 'einstellungen' && zustand.einstGruppe === 'projekt' && !!document.querySelector('#e-leitbild')")
        for r in ("risiken", "check", "protokoll"):
            self.tab.js(f"zustand.planReiter = '{r}'; zeige('planung'); true")
            self.warten("zustand.sicht === 'projektweg'")
            self.assertEqual(self.tab.js("zustand.pwFenster && zustand.pwFenster.was"), r)
        self.tab.js("zustand.planReiter = 'zeitleiste'; zeige('planung'); true")
        self.warten("zustand.sicht === 'planung' && !!document.querySelector('#inhalt .seitenkopf')")
        self.assertFalse(self.tab.js("!!document.querySelector('#inhalt .bereich-reiter')"))


class Quelle(unittest.TestCase):
    def test_seite_arbeit_ist_weg(self):
        self.assertFalse(os.path.exists(os.path.join(SKRIPT, "07-arbeit.js")))
        alles = "".join(open(os.path.join(SKRIPT, n), encoding="utf-8").read() for n in os.listdir(SKRIPT) if n.endswith(".js"))
        for weg in ("sichtArbeit", "arbeitPakete", "pkMerge", "arbeitslisten", 'zeige("arbeit")', "function planReiter("):
            self.assertNotIn(weg, alles, weg)
        self.assertIn("function laufAusgabeDialog(", alles)                              # das Fenster der Lauf-Ausgabe bleibt (Planung, Suche)

    def test_plan_check_und_risiken_bleiben_im_projektweg(self):
        """Annehmen / Wieder öffnen im Plan-Check und Speichern eines Risikos springen nicht mehr auf die Planung (planNeu)."""
        s = open(os.path.join(SKRIPT, "11-planung.js"), encoding="utf-8").read()
        for weg in ('"/api/plan/check", { schluessel: x.schluessel, wieder: true }); planNeu();', 'toast(t("ck_akz_fertig")); planNeu();'):
            self.assertIn(weg, s)
        self.assertIn('document.getElementById("pjw-fenster")?.remove(); pwStand = null;', s)          # das offene Fenster lädt frisch


if __name__ == "__main__":
    unittest.main()
