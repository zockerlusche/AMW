"""A2960 (Marcels Hinweise 13.12., nach KR28): Seite Ablauf nachbessern.
1. Was die AMW nicht selbst lösen konnte, steht als Konflikt da – welches Paket und warum (d.konflikte, A2956); ohne Entwurf ist nur das
   rot, nicht mehr, was die Seite selbst nachrechnet (der alte Weg, der nur rot zeigte).
2. Pakete aus nicht gestarteten Meilensteinen: „nicht gestartet“, keine Uhrzeit.
3. Aufgaben ohne Agentenarbeit: eigene, zugeklappte Gruppe ohne Zeiten.
4. Das Feld „Nach Agent“ ist lesbar (TH156), hell und dunkel.
5. Nach der letzten Zeile ein ＋ (am Ende, A2959). Das ＋ bietet überall „Benutzer-Test“ (statt Prüfpunkt, mit Anleitung je Punkt, A2958)
   und „Aufräumung“; per Befehl: amw ablauf haltepunkt setzen … --ende.
6. „vor M<n>“ nicht auf verworfene oder fertige Meilensteine (A2957) – auch auf der Seite.
7. „Weiter“ ist eine Entscheidung: gefüllt im Bernstein-Stil (B3037).
A3030: Zone „läuft“ mit dem Zustand der Umsetzung (fu_z_*), bei gesperrt und nachbessern mit Grund."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import json
import os
import unittest

from amw import ablauf_api, haltepunkte, kern
from tests.rundgang import Rundgang
from tests import test_ablauf_befehl as befehl

WURZEL = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


MENSCH = befehl.MENSCH


class Befehl(befehl.AblaufBefehl):
    def test_am_ende_per_befehl_und_in_der_ansicht_mit_anleitung(self):
        rc, aus = self.cli(MENSCH, "haltepunkt", "setzen", "pruefpunkt", "--ende")
        self.assertEqual(rc, 0, aus)
        self.assertIn("am Ende", aus)
        hid = max(self.halte())
        self.assertEqual(self.halte()[hid]["stelle"], ("ende", True))
        h, = [x for x in ablauf_api.ansicht(self.con, self.pid)["haltepunkte"] if x["id"] == hid]
        self.assertEqual(h["stelle"], ["ende", True])
        self.assertEqual([(p["aid"], p["was"]) for p in h["anleitung"]], [(self.a, "erstes"), (self.b, "danach")])   # bis zum Wegende
        rc, aus = self.cli(MENSCH, "haltepunkt", "setzen", "aufraeumung", "--ende")
        self.assertEqual(rc, 0, aus)
        a = [x for x in ablauf_api.ansicht(self.con, self.pid)["haltepunkte"] if x["art"] == "aufraeumung"]
        self.assertEqual([(x["stelle"], "anleitung" in x) for x in a], [(["ende", True], False)])   # Anleitung nur am Benutzer-Test

    def test_ende_nur_allein(self):
        for mehr in (("--nach", f"A{self.a}"), ("--zeile", f"A{self.a}")):
            rc, aus = self.cli(MENSCH, "haltepunkt", "setzen", "stopp", "--ende", *mehr)
            self.assertEqual(rc, 1, mehr)
            self.assertIn("--ende", aus)
        rc, aus = self.cli(MENSCH, "haltepunkt", "entfernen", "1", "--ende")
        self.assertEqual(rc, 1)

    def test_gelaufener_haltepunkt_steht_in_gelaufen(self):
        """A3024 (TH180 OP4): ein Haltepunkt nach „weiter“ ist verbraucht – er steht in gelaufen_haltepunkte (Art, Stelle, Zeit des
        Weiter), nicht mehr in haltepunkte; ein entfernter steht in keiner der beiden Listen."""
        hid, _ = self.setzen(MENSCH)
        d = ablauf_api.ansicht(self.con, self.pid)
        self.assertEqual(d["gelaufen_haltepunkte"], [])
        self.assertIn(hid, [h["id"] for h in d["haltepunkte"]])
        rc, aus = self.cli(MENSCH, "haltepunkt", "weiter", str(hid))
        self.assertEqual(rc, 0, aus)
        rc, aus = self.cli(MENSCH, "haltepunkt", "setzen", "pruefpunkt", "--zeile", f"A{self.b}")
        self.assertEqual(rc, 0, aus)
        weg = max(self.halte())
        rc, aus = self.cli(MENSCH, "haltepunkt", "entfernen", str(weg))
        self.assertEqual(rc, 0, aus)
        d = ablauf_api.ansicht(self.con, self.pid)
        self.assertNotIn(hid, [h["id"] for h in d["haltepunkte"]])
        g, = d["gelaufen_haltepunkte"]
        zeit = self.con.execute("SELECT zeit_utc FROM plan_ereignis WHERE art = ? ORDER BY id DESC", (haltepunkte.WEITER,)).fetchone()[0]
        self.assertEqual(g, {"id": hid, "art": "stopp", "stelle": ["paket", self.a], "zeit_utc": zeit})

    def test_hilfe_nennt_ende_und_die_arten(self):
        with open(os.path.join(WURZEL, "doc", "befehle.md"), encoding="utf-8") as f:
            teil = f.read().split("usage: amw ablauf")[1].split("\n## ")[0]
        self.assertIn("--ende", teil)
        for art in haltepunkte.ALLE:
            self.assertIn(art, teil)


# feste Ablauf-Daten (Aufbau wie ablauf_api.ansicht) – ein Projekt mit Bestand im Kleinen
ABLAUF = {
    "kopf": {"agenten": 2, "plaetze": 1},
    "gelaufen": [{"version": "1.0.0", "zeit_utc": "2026-12-12T06:00:00Z", "pakete": [{"aid": 10, "titel": "Gelaufen", "agent": "CC2"}]}],
    "laeuft": [{"aid": 11, "titel": "Läuft bei CC1", "agent": "CC1", "zustand": "programmiert", "grund": None}],
    "offen": [[{"aid": 12, "titel": "Offen bei CC2", "agent": "CC2", "meilenstein": 31, "start_utc": "2026-12-12T09:00:00Z",
                "ende_utc": "2026-12-12T10:00:00Z", "zustand": "geplant"},
               {"aid": 13, "titel": "Auch CC2 – ungelöst", "agent": "CC2", "meilenstein": 31, "start_utc": "2026-12-12T09:00:00Z",
                "ende_utc": "2026-12-12T10:00:00Z", "zustand": "geplant", "nach": [14]}],
              [{"aid": 14, "titel": "Kreis mit A13", "agent": "CC1", "meilenstein": 31, "start_utc": "2026-12-12T10:00:00Z",
                "ende_utc": "2026-12-12T11:00:00Z", "zustand": "geplant", "nach": [13]}],
              [{"aid": 15, "titel": "Aus M33", "agent": "CC1", "meilenstein": 33, "zustand": "nicht_gestartet"}],
              [{"aid": 16, "titel": "Aus dem verworfenen M13", "agent": "CC2", "meilenstein": 13, "meilenstein_zu": True,
                "zustand": "nicht_gestartet"}]],
    "ohne_agentenarbeit": [{"aid": 17, "titel": "Merkposten", "agent": None, "meilenstein": 18},
                           {"aid": 18, "titel": "Marcel testet am Handy", "agent": "Entwickler"}],
    "konflikte": [{"aid": 13, "code": "vor", "werte": {"a": 14}, "grund": "wartet auf A14 – steht nicht davor"},
                  {"aid": 14, "code": "vor", "werte": {"a": 13}, "grund": "wartet auf A13 – steht nicht davor"}],
    "haltepunkte": [{"id": 7, "art": "pruefpunkt", "stelle": ["ende", True], "zustand": "erreicht", "bis": None, "ergebnis": None,
                     "anleitung": [{"aid": 11, "fertig": True, "was": "Neue Spalte im Ablauf", "klickweg": None,
                                    "wo": [{"id": 3001, "titel": "Ablauf PC", "art": "bild", "text": "D3001 Ablauf PC"}]},
                                   {"aid": 12, "fertig": False, "was": "Offen bei CC2", "wo": [], "klickweg": None}]}],
    "ordnung": None,
}
OHNE_KONFLIKT = {**ABLAUF, "konflikte": [], "haltepunkte": []}
LADEN = ("(() => {{ const alt = holen; window.ALF_FEST = {daten}; window.ALF_GESCHICKT = [];"
         " holen = async (w, ...r) => String(w).startsWith('/api/ablauf') ? JSON.parse(JSON.stringify(window.ALF_FEST)) : alt(w, ...r);"
         " schicken = async (w, d) => {{ window.ALF_GESCHICKT.push([w, d]); return {{}}; }};"
         " zeige('ablauf'); }})(); true")
BEREIT = "document.querySelector('#inhalt .alf-raster') && document.querySelectorAll('#inhalt .alf-stapel').length >= 4"


def _kontrast(a, b):
    def hell(rgb):
        k = [c / 255 for c in rgb]
        k = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in k]
        return 0.2126 * k[0] + 0.7152 * k[1] + 0.0722 * k[2]
    x, y = sorted((hell(a), hell(b)), reverse=True)
    return (x + 0.05) / (y + 0.05)


class Seite(Rundgang):
    def daten(self):
        kern.agent_neu(self.con, self.pid, "CC1")
        kern.agent_neu(self.con, self.pid, "CC2")

    def ablauf_mit(self, daten, g="pc"):
        self.groesse(g)
        self.oeffnen("start", "typeof sichtAblauf === 'function'")
        self.tab.js(LADEN.format(daten=json.dumps(daten)))
        self.warten(BEREIT)

    def js(self, x):
        return self.tab.js(x)

    def test_konflikte_welcher_und_warum(self):
        for g in ("pc", "handy"):
            self.ablauf_mit(ABLAUF, g)
            liste = self.js("[...document.querySelectorAll('#inhalt .alf-konflikt')].map(k => [+k.dataset.aid, k.textContent])")
            self.assertEqual(liste, [[13, "A13✗ wartet auf A14 – steht nicht davor"], [14, "A14✗ wartet auf A13 – steht nicht davor"]], g)
            rot = self.js("[...document.querySelectorAll('#inhalt .alf-chip.rot')].map(c => +c.dataset.aid).sort()")
            self.assertEqual(rot, [13, 14], g)                       # A12 und A13 (beide CC2 in einer Zeile) rechnet die Seite nicht selbst rot
            self.assertIn("2", self.js("document.querySelector('#inhalt .alf-lage').textContent"), g)
            self.js("document.querySelector('#inhalt .alf-konflikt').click(); true")
            self.warten("document.querySelector('#ls-fenster') && document.querySelector('#ls-fenster').textContent.includes('A13')")

    def test_ohne_konflikt_nichts_rot(self):
        self.ablauf_mit(OHNE_KONFLIKT)
        self.assertFalse(self.js("!!document.querySelector('#inhalt .alf-konflikte')"))
        self.assertEqual(self.js("document.querySelectorAll('#inhalt .alf-chip.rot').length"), 0)
        self.assertEqual(self.js("document.querySelector('#inhalt .alf-lage').className"), "alf-lage ok")
        self.js("alfNeu(); true")                                                                          # auch nach Neuzeichnen
        self.assertFalse(self.js("!!document.querySelector('#inhalt .alf-konflikte')"))

    def test_nicht_gestartet_ohne_uhrzeit(self):
        self.ablauf_mit(ABLAUF)
        b = self.js("document.querySelector('#inhalt .alf-stapel[data-aid=\"15\"] .alf-b').textContent")
        self.assertEqual(b, "M33 · nicht gestartet")
        self.assertTrue(self.js("document.querySelector('#inhalt .alf-stapel[data-aid=\"15\"] .alf-chip').classList.contains('nicht-gestartet')"))
        self.js("document.querySelector('#inhalt .alf-stapel[data-aid=\"15\"] .alf-chip').click(); true")
        self.warten("document.querySelector('#ls-fenster')")
        self.assertIn("nicht gestartet", self.js("document.querySelector('#ls-fenster').textContent"))

    def test_gruppe_ohne_agentenarbeit_zugeklappt(self):
        for g in ("pc", "handy"):
            self.ablauf_mit(ABLAUF, g)
            self.assertEqual(self.js("document.querySelector('#inhalt .alf-zone.ohne .alf-zahl').textContent"), "2", g)
            self.assertFalse(self.js("document.querySelector('#inhalt .alf-ohne .alf-chip').offsetParent !== null"), g)   # zugeklappt
            self.js("document.querySelector('#inhalt .alf-zone.ohne button').click(); true")
            self.warten("document.querySelector('#inhalt .alf-ohne .alf-chip').offsetParent !== null")
            unter = self.js("[...document.querySelectorAll('#inhalt .alf-ohne .alf-chip')].map(c => [+c.dataset.aid, c.querySelector('.alf-b').textContent])")
            self.assertEqual(unter, [[17, "M18"], [18, ""]], g)                                       # keine Zeiten
            self.assertEqual(self.js("document.querySelectorAll('#inhalt .alf-ohne .alf-griff').length"), 0, g)
            self.js("document.querySelector('#inhalt .alf-zone.ohne button').click(); true")
            self.warten("document.querySelector('#inhalt .alf-ohne .alf-chip').offsetParent === null")

    def test_gruppe_am_ende_nicht_verdeckt(self):
        """P2090: am Handy steht der Knopf der Gruppe ganz unten rechts – ganz nach unten gescrollt verdeckt ihn der runde Knopf
        des Begleiters nicht (die Seite lässt darunter Platz). Mit vielen Zeilen, damit die Seite scrollt wie im Bestand."""
        lang = dict(ABLAUF, offen=ABLAUF["offen"] + [[{"aid": 100 + i, "titel": f"Paket {i}", "agent": "CC1", "meilenstein": 31,
                                                        "start_utc": "2026-12-12T12:00:00Z", "ende_utc": "2026-12-12T13:00:00Z",
                                                        "zustand": "geplant"}] for i in range(12)])
        self.ablauf_mit(lang, "handy")
        self.assertGreater(self.js("Math.max(...[document.scrollingElement, document.querySelector('main')]"
                                   ".map(s => s ? s.scrollHeight - s.clientHeight : 0))"), 300)            # die Seite scrollt
        self.assertTrue(self.js("(() => { const i = document.querySelector('#bg-icon');"               # fest positioniert:
                                " return !!i && getComputedStyle(i).display !== 'none' && i.getClientRects().length > 0; })()"))   # offsetParent ist null
        self.js("document.querySelector('#inhalt .alf-zone.ohne button').scrollIntoView({block: 'end'});"
                " for (const s of [document.scrollingElement, ...document.querySelectorAll('main, #inhalt')]) s.scrollTop = s.scrollHeight; true")
        self.stabil("document.querySelector('#inhalt .alf-zone.ohne button')")
        lage = self.js("(() => { const r = e => { const b = document.querySelector(e).getBoundingClientRect();"
                       " return [b.left, b.top, b.right, b.bottom]; }; return [r('#inhalt .alf-zone.ohne button'), r('#bg-icon')]; })()")
        k, i = lage                                    # nicht nur die Mitte: L9352 – Mitte frei, rechte Hälfte unter dem Icon
        self.assertFalse(k[0] < i[2] and i[0] < k[2] and k[1] < i[3] and i[1] < k[3], f"„aufklappen“ {k} unter dem Begleiter-Knopf {i}")

    def test_feld_nach_agent_lesbar(self):
        self.ablauf_mit(ABLAUF)
        for t in ("hell", "dunkel"):
            self.thema(t)
            farben = self.js("(() => { const s = getComputedStyle(document.querySelector('.alf-agent')), l = getComputedStyle(document.querySelector('.alf-filter > span'));"
                             " const z = x => x.match(/[\\d.]+/g).slice(0, 3).map(Number); return [z(s.color), z(s.backgroundColor), z(l.color),"
                             " z(getComputedStyle(document.body).backgroundColor)]; })()")
            self.assertGreaterEqual(_kontrast(farben[0], farben[1]), 4.5, (t, farben))            # Text im Feld
            self.assertGreaterEqual(_kontrast(farben[2], farben[3]), 4.5, (t, farben))            # „Nach Agent“ davor

    def test_plus_am_ende_bietet_benutzer_test_und_aufraeumung(self):
        self.ablauf_mit(OHNE_KONFLIKT)
        self.assertTrue(self.js("(() => { const r = document.querySelector('#inhalt .alf-raster'), e = r.querySelector('.alf-ende'),"
                                " z = [...r.querySelectorAll('.alf-zeile[data-row]')].pop(); return !!e && !!(z.compareDocumentPosition(e) & 4); })()"))
        self.js("document.querySelector('#inhalt .alf-ende').click(); true")
        self.warten("document.querySelector('.alf-menue')")
        arten = self.js("[...document.querySelectorAll('.alf-menue-p')].map(b => [b.dataset.art, b.textContent])")
        self.assertIn(["pruefpunkt", "Benutzer-Test"], arten)
        self.assertIn(["aufraeumung", "Aufräumung"], arten)
        self.js("document.querySelector('.alf-menue-p[data-art=\"aufraeumung\"]').click(); true")
        self.warten("window.ALF_GESCHICKT.length > 0")
        self.assertEqual(self.js("window.ALF_GESCHICKT[0]"), ["/api/ablauf/haltepunkt-setzen", {"nach": {"ende": True}, "art": "aufraeumung"}])

    def test_plus_ueberall_benutzer_test_statt_pruefpunkt(self):
        self.ablauf_mit(OHNE_KONFLIKT)
        for wo in ("#inhalt .alf-stapel[data-aid=\"12\"] > .alf-plus", "#inhalt .alf-luecke[data-nach]"):
            self.js(f"document.querySelector('{wo}').click(); true")
            self.warten("document.querySelector('.alf-menue')")
            arten = self.js("[...document.querySelectorAll('.alf-menue-p')].map(b => b.dataset.art)")
            self.assertTrue({"pruefpunkt", "aufraeumung"} <= set(arten), (wo, arten))
            self.assertNotIn("Prüfpunkt", self.js("document.querySelector('.alf-menue').textContent"), wo)
            self.js("document.querySelector('.alf-menue').remove(); true")

    def test_benutzer_test_am_ende_mit_anleitung_und_weiter(self):
        for g in ("pc", "handy"):
            self.ablauf_mit(ABLAUF, g)
            self.assertFalse(self.js("!!document.querySelector('#inhalt .alf-halt:not(.alf-ende) [data-hp=\"7\"]')"), g)   # nicht vorne
            hp = "#inhalt .alf-ende [data-hp=\"7\"]"
            self.assertIn("Benutzer-Test · 2 Punkte", self.js(f"document.querySelector('{hp} .alf-hp-name').textContent"), g)
            self.assertEqual(self.js(f"document.querySelector('{hp} .alf-hp-weiter').className"), "knopf haupt alf-hp-weiter", g)   # B3037
            self.js(f"document.querySelector('{hp} .alf-hp-anleitung').click(); true")
            self.warten("document.querySelectorAll('#ls-fenster .alf-anleitung li').length === 2")
            punkte = self.js("[...document.querySelectorAll('#ls-fenster .alf-anleitung li')].map(l => [+l.dataset.aid, l.textContent])")
            self.assertEqual(punkte, [[11, "A11 Neue Spalte im AblaufWo: D3001 Ablauf PC"], [12, "A12 Offen bei CC2"]], g)
            self.js(f"document.querySelector('{hp} .alf-hp-weiter').click(); true")
            self.warten("window.ALF_GESCHICKT.some(x => x[0] === '/api/ablauf/haltepunkt-weiter')")

    def test_gelaufene_haltepunkte_zugeklappt_nur_ansehen(self):
        """A3024 (TH180 OP4): gelaufene Haltepunkte stehen in der zugeklappten Zone „gelaufen“ als eigene Zeile mit Art-Symbol und Zeit,
        nach der Zeit zwischen den Versionen; ohne ✕, ohne „Weiter“. Auch ohne Version erscheint die Zone."""
        daten = dict(ABLAUF, gelaufen_haltepunkte=[{"id": 5, "art": "stopp", "stelle": ["paket", 9], "zeit_utc": "2026-12-12T05:00:00Z"},
                                                   {"id": 6, "art": "backup", "stelle": ["zeile", "A10"], "zeit_utc": "2026-12-12T07:00:00Z"}])
        for g in ("pc", "handy"):
            self.ablauf_mit(daten, g)
            self.assertEqual(self.js("document.querySelector('#inhalt .alf-zone.gelaufen .alf-zahl').textContent"), "3", g)
            zeile = "#inhalt .alf-gelaufen .alf-hp-gelaufen"
            self.assertFalse(self.js(f"document.querySelector('{zeile}').offsetParent !== null"), g)              # zugeklappt
            self.js("document.querySelector('#inhalt .alf-zone.gelaufen button').click(); true")
            self.warten(f"document.querySelector('{zeile}').offsetParent !== null")
            folge = self.js("[...document.querySelectorAll('#inhalt .alf-gelaufen > .alf-zeile')].map(z => z.dataset.hp || z.dataset.version)")
            self.assertEqual(folge, ["5", "1.0.0", "6"], g)                                                    # nach der Zeit
            z = self.js(f"[...document.querySelectorAll('{zeile}')].map(z => [z.querySelector('.alf-hp-sym').textContent,"
                        " z.querySelector('.alf-hp-name').textContent, z.querySelector('small').textContent])")
            self.assertEqual([x[:2] for x in z], [["⏹", "Stopp"], ["⤓", "Backup"]], g)
            self.assertTrue(all(x[2] for x in z), z)                                                           # die Zeit
            self.assertEqual(self.js(f"document.querySelectorAll('{zeile} button').length"), 0, g)            # nur ansehen
        self.ablauf_mit(dict(daten, gelaufen=[]))
        self.assertEqual(self.js("document.querySelector('#inhalt .alf-zone.gelaufen .alf-zahl').textContent"), "2")

    def test_vor_m_nicht_auf_verworfene(self):
        daten = json.loads(json.dumps(OHNE_KONFLIKT))
        daten["offen"] = [[{"aid": 21, "titel": "M31", "agent": "CC1", "meilenstein": 31, "zustand": "geplant", "start_utc": "2026-12-12T09:00:00Z"}],
                          [{"aid": 22, "titel": "M13 verworfen", "agent": "CC1", "meilenstein": 13, "meilenstein_zu": True, "zustand": "nicht_gestartet"}],
                          [{"aid": 23, "titel": "M33", "agent": "CC2", "meilenstein": 33, "zustand": "nicht_gestartet"}],
                          [{"aid": 24, "titel": "M30", "agent": "CC2", "meilenstein": 30, "zustand": "nicht_gestartet"}]]
        self.ablauf_mit(daten)
        vm = self.js("Object.fromEntries([...document.querySelectorAll('#inhalt .alf-stapel')].filter(s => +s.dataset.aid > 20)"   # A11 läuft
                     ".map(s => [s.dataset.aid, s.querySelector('.alf-vm')?.textContent || '']))")
        self.assertEqual(vm, {"21": "vor M30", "22": "", "23": "vor M30", "24": ""})             # nie „vor M13“

    def test_laeuft_zustand_wie_umsetzung_mit_grund(self):
        """A3030 (TH200 G4/L): der Chip in „läuft“ zeigt den Zustand mit den Texten der Umsetzung (fu_z_*), bei gesperrt und nachbessern
        mit Grund – auch im Seitenfenster. PC und Handy, hell und dunkel."""
        daten = dict(OHNE_KONFLIKT, laeuft=[
            {"aid": 11, "titel": "Läuft bei CC1", "agent": "CC1", "zustand": "programmiert", "grund": None},
            {"aid": 19, "titel": "Wartet auf eine Frage", "agent": "CC2", "zustand": "gesperrt", "grund": "wartet auf F12"},
            {"aid": 20, "titel": "Prüfung rot", "agent": "CC1", "zustand": "nachbessern", "grund": "rot"},
            {"aid": 21, "titel": "Grün", "agent": "CC2", "zustand": "live", "grund": None}])
        for g in ("pc", "handy"):
            for th in ("hell", "dunkel"):
                self.ablauf_mit(daten, g)
                self.thema(th)
                unter = self.js("[...document.querySelectorAll('#inhalt .alf-chip.laeuft')].map(c => [+c.dataset.aid, c.querySelector('.alf-b').textContent])")
                self.assertEqual(unter, [[11, "programmiert"], [19, "gesperrt: wartet auf F12"], [20, "nachbessern: rot"], [21, "live"]], (g, th))
        self.js("document.querySelector('#inhalt .alf-chip.laeuft[data-aid=\"19\"]').click(); true")
        self.warten("document.querySelector('#ls-fenster')")
        fenster = self.js("document.querySelector('#ls-fenster').textContent")
        self.assertIn("Zustand" + "gesperrt: wartet auf F12", fenster)
        self.assertNotIn("Stufe", fenster)

    def test_ueberall_ohne_fehler(self):
        """Rundgang über PC, Handy, iPad, hell und dunkel – mit Gruppe offen und Anleitung im Seitenfenster."""
        laden = LADEN.format(daten=json.dumps(ABLAUF))
        self.ueberall("start", "ablauf", bereit="typeof sichtAblauf === 'function'", tun=laden, danach=BEREIT)
        auf = laden.replace("zeige('ablauf'); })(); true",
                            "zeige('ablauf'); (async () => { for (let i = 0; i < 80 && !document.querySelector('#inhalt .alf-hp-anleitung'); i++)"
                            " await new Promise(w => setTimeout(w, 100)); document.querySelector('#inhalt .alf-zone.ohne button')?.click();"
                            " document.querySelector('#inhalt .alf-hp-anleitung')?.click(); })(); })(); true")
        self.ueberall("start", "ablauf-anleitung", bereit="typeof sichtAblauf === 'function'", tun=auf,
                      danach="document.querySelectorAll('#ls-fenster .alf-anleitung li').length === 2")


class Quelle(unittest.TestCase):
    def test_kein_zweiter_weg_fuer_rot(self):
        """KR28: ohne Entwurf rechnet die Seite nicht selbst rot – Leiste, Chips und Seitenfenster lesen alfRot (d.konflikte)."""
        with open(os.path.join(WURZEL, "amw", "workbench", "skript", "20-ablauf.js"), encoding="utf-8") as f:
            s = f.read()
        self.assertNotIn("alfGelaufenUmschalten", s)
        teil = s[:s.index("/* A2565-PRUEFUNG-ANFANG */")] + s[s.index("/* A2565-PRUEFUNG-ENDE */"):]
        aufrufe = [z.strip() for z in teil.split("\n") if "alfPruefen(" in z]
        self.assertTrue(all("alfRot" in z or "alfVerschoben" in z or "pr = alfPruefen" in z or "return pr ?? alfPruefen" in z
                            for z in aufrufe), aufrufe)                                    # der Entwurfs-Zweig in alfRot selbst

    def test_texte(self):
        de, en = (json.load(open(os.path.join(WURZEL, "amw", "workbench", "texte", f"{x}.json"), encoding="utf-8")) for x in ("de", "en"))
        self.assertEqual((de["alf_hp_pruefpunkt"], en["alf_hp_pruefpunkt"]), ("Benutzer-Test", "User test"))
        self.assertEqual((de["alf_hp_aufraeumung"], de["alf_nicht_gestartet"], de["alf_ohne"]), ("Aufräumung", "nicht gestartet", "ohne Agentenarbeit"))


if __name__ == "__main__":
    unittest.main()
