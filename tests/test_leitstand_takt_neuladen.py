"""A2707 (Nachtrag A2516; Marcel 08.12. 18:55 über TL #43653, B2990: „Chips bleiben stehen, bis neue kommen – nie eine nackte Uhrzeit“):
1. Takt-Zeile: die Chips des letzten Takts mit Tat kommen auch nach dem Neuladen (aus /api/leitstand: karte()["takt"]) und bleiben
   stehen, bis ein Takt mit Tat neue bringt; ein Takt mit n > 0 ersetzt die alten Chips erst, wenn sein erster Chip da ist. Nie nur
   die Uhrzeit.
2. Stufen-Chip je Paket vom Start bis „live ✓“ und danach noch bis zum nächsten Takt mit Tat – sichtbar unter „Als Nächstes“.
3. (Marcel 18:57, TL #43658) Keine Nacht-Volltest-Zeile oben: das Ende des Nacht-Volltests ist ein Herzschlag-Eintrag wie jeder
   andere – „Nacht-Volltest grün“ / „… rot · A… zurückgenommen“ / „… rot · an den Lead gemeldet“.
4. (Marcel 19:44, TL #43710) Team-Zeile: DE und EN gleich, der Stufen-Chip in beiden; nur EIN Status – sagt der Text dasselbe wie der
   Chip („programmiert“, „Testlauf läuft“), steht nur der Chip. Herzschlag ohne „Bündel“ („1.243.10 live“, Etikett „Live“); EN
   „reviewer“ statt „counter-reader“."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import datetime
import json
import os
import re
import time
import unittest

from amw import db, kern, leitstand_amw, nachtlauf, workbench
from tests.rundgang import Rundgang
from tests.test_leitstand_abnahme import FERTIG
from tests.test_leitstand_amw_karte import ereignis
from tests.test_leitstand_daten import Grund
from tests.test_leitstand_takt import SENDEN


def vor(s):
    return (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(seconds=s)).strftime("%Y-%m-%dT%H:%M:%SZ")


class Daten(Grund):
    def test_1_letzter_takt_mit_tat(self):
        self.assertIsNone(leitstand_amw.karte(self.con, self.pid)["takt"])            # ohne Tat kein Takt
        ereignis(self.con, self.pid, "limit_halt", zeit=vor(300))                       # älter als ein Takt: gehört nicht dazu
        ereignis(self.con, self.pid, "nachgeweckt", zeit=vor(20), nr="4711")
        neu = vor(5)
        ereignis(self.con, self.pid, "test_wackelt", zeit=neu, modul="test_x")
        t = leitstand_amw.karte(self.con, self.pid)["takt"]
        self.assertEqual(t["zeit"], neu)
        self.assertEqual(sorted(z["art"] for z in t["zeilen"]), ["nachgeweckt", "wackelt"])
        self.assertTrue(all({"zeit", "gruppe", "art", "w", "bezug"} <= set(z) for z in t["zeilen"]))   # Format der Strom-Zeile

    def test_2_live_paket_bis_zum_naechsten_takt_mit_tat(self):
        a = self.paket("Anmeldung", status="fertig", fertig_utc=vor(10), beleg="abc1234")
        ereignis(self.con, self.pid, "nachgeweckt", zeit=vor(12), nr="1")
        ereignis(self.con, self.pid, "auto_fertig", aufgabe=a, zeit=vor(10))
        p = leitstand_amw.karte(self.con, self.pid)["team"]["pakete"]
        self.assertEqual((p.get(f"A{a}") or {}).get("zustand", {}).get("zustand"), "live", p)
        ereignis(self.con, self.pid, "limit_halt", zeit=vor(-60))                       # ein späterer Takt mit Tat
        p = leitstand_amw.karte(self.con, self.pid)["team"]["pakete"]
        self.assertNotIn(f"A{a}", p)

    def test_3_nacht_ende_als_herzschlag(self):
        e = ereignis(self.con, self.pid, nachtlauf.ART, zeit=vor(3600), datum="2026-12-08", sha="abc", lauf=7001, rc=1,
                     rot=[{"modul": "test_x", "zeile": "test_y: AssertionError"}], wackler=[], fehler=None, gemeldet=False)
        self.assertTrue(e)
        self.assertTrue(nachtlauf.melden(self.con, self.pid, datetime.datetime(2026, 12, 8, 9, 0).astimezone()))
        with db.schreiben(self.con):
            nachtlauf.herz(self.con, self.pid, "zurueck", [12, 13])
            nachtlauf.herz(self.con, self.pid, "gruen")
        k = leitstand_amw.karte(self.con, self.pid)
        self.assertNotIn("nacht", k)                                                     # keine eigene Zeile mehr
        h = [(z["art"], z["w"]) for z in k["herzschlag"] if z["art"].startswith("nacht_")]
        self.assertEqual(h, [("nacht_gruen", {}), ("nacht_zurueck", {"x": "A12, A13"}), ("nacht_gemeldet", {})])


class Texte(unittest.TestCase):
    def test_4_karte_ohne_buendel_und_reviewer(self):
        ordner = os.path.join(os.path.dirname(workbench.__file__), "workbench", "texte")
        for sp, wort in (("de", "ündel"), ("en", "undl")):
            with open(os.path.join(ordner, sp + ".json"), encoding="utf-8") as f:
                d = json.load(f)
            karte = {k: v for k, v in d.items() if k.startswith(("amw_s_", "amw_rn_", "amw_g_", "amw_was_", "amw_mr_"))}
            self.assertEqual({k: v for k, v in karte.items() if wort in v}, {}, sp)
            self.assertNotIn("counter-reader", json.dumps(d, ensure_ascii=False))
        with open(os.path.join(ordner, "de.json"), encoding="utf-8") as f:
            de = json.load(f)
        self.assertEqual((de["amw_s_ausgeliefert"].replace("{v}", "1.243.10"), de["amw_g_buendel"]), ("1.243.10 live", "Live"))


class Seite(Rundgang):
    def daten(self):
        kern.agent_neu(self.con, self.pid, "CC1")
        ereignis(self.con, self.pid, "nachgeweckt", zeit=vor(20), nr="4711")
        ereignis(self.con, self.pid, "limit_halt", zeit=vor(8))

    def strom(self, art, daten):
        self.tab.js(SENDEN % (art, self.pid, json.dumps(daten)))

    def chips(self):
        return self.tab.js("[...document.querySelectorAll('.ls-amw .ls-takt-zeile .ls-chip')].map(c => c.textContent)")

    def test_1_nach_dem_neuladen_die_chips_des_letzten_takts(self):
        self.groesse("pc")
        self.oeffnen("start", FERTIG)
        self.assertEqual(sorted(self.chips()), ["Nachwecken", "Wochenlimit"])           # ohne ein Ereignis aus dem Strom

    def test_1_takt_mit_tat_ersetzt_erst_mit_dem_ersten_chip(self):
        self.groesse("pc")
        self.oeffnen("start", FERTIG)
        alt = sorted(self.chips())
        jetzt = vor(0)
        self.strom("aufsicht_start", {"zeit": jetzt, "nr": 3, "takt_s": 30})
        self.strom("aufsicht_ende", {"zeit": jetzt, "nr": 3, "taten": {str(self.pid): 2}})   # Taten gemeldet, Zeilen noch nicht da
        time.sleep(0.5)
        self.assertEqual(sorted(self.chips()), alt)
        z = {"zeit": vor(-1), "gruppe": "waechter", "art": "test_wackelt", "w": {"modul": "test_x"}, "bezug": "", "schritt": False}
        self.strom("herzschlag", {"zeile": z})
        time.sleep(1.5)
        self.assertEqual(len(self.chips()), 1)
        self.assertNotIn("Wochenlimit", self.chips())

    def test_1_nie_nur_die_uhrzeit(self):
        self.groesse("pc")
        self.oeffnen("start", FERTIG)
        txt = self.tab.js("zustand.lsTaktZeile = null; zustand.lsAmw.a.takt = null; zustand.lsAmw.a.test = {};"
                          " const b = lsTaktZeile(zustand.lsAmw.a); b.textContent")
        self.assertIsNone(re.search(r"\d\d:\d\d", txt), txt)
        txt = self.tab.js("zustand.lsTaktZeile = { zeit: new Date().toISOString(), zeilen: [], n: 0, gezeigt: 0 };"
                          " lsTaktZeile(zustand.lsAmw.a).textContent")
        self.assertIsNone(re.search(r"\d\d:\d\d", txt), txt)

    def test_2_stufen_chip_unter_als_naechstes(self):
        self.groesse("pc")
        self.oeffnen("start", FERTIG)
        n = self.tab.js("const l = { amw: { ...zustand.lsAmw.a, team: { ...(zustand.lsAmw.a.team || {}), pakete: {"
                        " A901: { titel: 'Hilfesätze kurz', zustand: { zustand: 'live' } }, A902: { titel: 'Takt', zustand: { zustand: 'durchsicht' } } } } } };"
                        " const k = lsPakete(l, []); [...k.querySelectorAll('.ls-pk')].map(p => p.dataset.nr + ':' + (p.querySelector('.ls-zustand')?.dataset.zustand || ''))")
        self.assertIn("A901:live", n)
        self.assertIn("A902:durchsicht", n)

    def test_4_team_zeile_ein_status_mit_chip_in_de_und_en(self):
        self.groesse("pc")
        self.oeffnen("start", FERTIG)
        js = ("(sp => { sprache = sp; const x = (ag, laeufe, st) => lsTeamZeilen({ agenten: [{ kennung: 'CC1', ...ag }], team: { laeufe,"
              " pakete: { A12: { status: 'laeuft', titel: 'Takt', zustand: { zustand: st } } } }, plaetze: [] })[0][1][0].querySelector('.st');"
              " const a = x({ zustand: 'aktiv', taetigkeit: 'L9 Tests' }, [{ id: 9, status: 'laeuft', aufgabe: 12, agent: 'CC1' }], 'testet');"
              " const b = x({ zustand: 'aktiv', gerade_aufgabe: 12, ereignis: 'arbeitet' }, [], 'programmiert');"
              " return [a, b].map(s => [s.textContent.trim(), s.querySelector('.ls-zustand')?.textContent || null]); })('%s')")
        for sp in ("de", "en"):
            z = self.tab.js(js % sp)
            self.assertTrue(all(c and t == c for t, c in z), (sp, z))                  # nur der Chip, nie Text und Chip
        self.tab.js("sprache = 'de'; true")

    def test_3_keine_nacht_zeile_sondern_herzschlag(self):
        self.groesse("pc")
        self.oeffnen("start", FERTIG)
        self.assertEqual(self.tab.js("document.querySelectorAll('.ls-nacht').length"), 0)
        self.assertEqual(self.tab.js("typeof lsNacht"), "undefined")
        s = self.tab.js("['nacht_gruen', 'nacht_zurueck', 'nacht_gemeldet'].map(art => lsAmwSatz({ art, w: { x: 'A12' } }) + ' | ' + lsRunde({ art }))")
        self.assertEqual(s, ["Nacht-Volltest grün | Nacht-Volltest", "Nacht-Volltest rot · A12 zurückgenommen | Nacht-Volltest",
                             "Nacht-Volltest rot · an den Lead gemeldet | Nacht-Volltest"])


if __name__ == "__main__":
    unittest.main()
