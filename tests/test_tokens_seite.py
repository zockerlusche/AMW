"""A2240 (TH168, Kleinprobe A2239 D2230 v2, Variante A): Tokens gehen in Betrieb › Verbrauch auf – kein eigener Reiter. Kosten je Paket
und Agent mit Rohwerten (A2233), Wartezeit je Grund (A2236), Limit-Ereignisse der freigeschalteten Projekte (A2288), Eignung (A2238)
und die p-Quote als die eine Karte (A2004) unter Verbrauch. Was fehlt, heißt Lücke, nie 0. Bilder PC/Handy hell/dunkel über
AMW_RUNDGANG_BILDER."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import datetime
import json
import os
import tempfile
import unittest

from amw import abgleich, arbeitspaket, db, kern, messung, tokens_seite, workbench
from tests.rundgang import Rundgang

UTC = datetime.timezone.utc


def lauf_json(usd, turns, roh, modell="claude-opus-4-1"):
    e, s, l, a, d = roh
    return json.dumps({"total_cost_usd": usd, "num_turns": turns, "duration_ms": 60000, "session_id": "s",
                       "usage": {"input_tokens": e, "cache_creation_input_tokens": s, "cache_read_input_tokens": l, "output_tokens": a,
                                 "output_tokens_details": {"thinking_tokens": d}}, "modelUsage": {modell: {}}})


def befuellen(con, pid):
    """Ein Headless-Paket mit erfasstem Lauf (alle Rohwerte), ein Fenster-Paket nur mit Dollar, ein Limit im eigenen Projekt und eines
    in einem nicht freigeschalteten Projekt."""
    with db.schreiben(con):
        con.execute("UPDATE projekt SET name = 'AMW' WHERE id = ?", (pid,))
        anderes = db.einfuegen(con, "projekt", name="GlassWorld", angelegt_utc=db.jetzt())
    kern.agent_neu(con, pid, "CC1")
    kern.agent_neu(con, anderes, "GW1")
    hl = kern.aufgabe_neu(con, pid, "TL", "Prognose ohne wartende Pakete", "CC1")
    arbeitspaket.setzen(con, pid, "TL", hl, art="p")
    messung.erfassen(con, pid, "AMW", hl, json_text=lauf_json(2.04, 41, (62, 109606, 2405167, 33877, 14222)), notiz="p cli Lauf")
    fe = kern.aufgabe_neu(con, pid, "TL", "Einstellungen nach Konzept", "CC1")
    messung.erfassen(con, pid, "CC1", fe, usd=6.12)
    messung.limit_merken(con, pid, "hook", "rate_limit", agent="CC1", fehler="rate_limit", text="API Error: 429 rate_limit_error")
    messung.limit_merken(con, anderes, "hook", "limit", agent="GW1", fehler="x", text="geheim")
    return hl, fe, anderes


class Daten(unittest.TestCase):
    def setUp(self):
        self.ordner = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.ordner.cleanup)
        self.con = db.anlegen(os.path.join(self.ordner.name, "t.db"))
        self.addCleanup(self.con.close)
        with db.schreiben(self.con):
            self.pid = db.einfuegen(self.con, "projekt", name="P", angelegt_utc=db.jetzt())
        kern.agent_neu(self.con, self.pid, "TL", rolle="lead")
        self.hl, self.fe, self.anderes = befuellen(self.con, self.pid)

    def test_pakete_mit_rohwerten_und_luecken(self):
        d = tokens_seite.daten(self.con, self.pid)
        je = {z["aufgabe_id"]: z for z in d["pakete"]}
        h, f = je[self.hl], je[self.fe]
        self.assertTrue(h["headless"])
        self.assertEqual((h["usd"], h["runden"], h["modell"], h["cache_lesen"]), (2.04, 41, "opus", 2405167))
        self.assertEqual(h["cache_anteil"], round(2405167 / (62 + 109606 + 2405167), 2))
        self.assertFalse(f["headless"])
        self.assertEqual(f["usd"], 6.12)
        for k in ("runden", "cache_anteil", "eingabe", "cache_lesen", "ausgabe", "denken"):       # Lücke, nie 0
            self.assertIsNone(f[k], k)
        self.assertIn("eingabe_fehlt", f["luecken"])

    def test_karten_und_agenten(self):
        d = tokens_seite.daten(self.con, self.pid)
        self.assertEqual(d["kosten"], {"headless": {"n": 1, "median": 2.04}, "fenster": {"n": 1, "median": 6.12}})
        a = {(x["art"], x["agent"]): x for x in d["agenten"]}
        self.assertEqual(a[("headless", None)]["pakete"], 1)
        self.assertIsNone(a[("fenster", "CC1")]["cache_anteil"])
        self.assertEqual(a[("fenster", "CC1")]["summe"], 6.12)

    def test_limits_nur_freigeschaltete_projekte_ohne_sitzungstext(self):
        l = tokens_seite.daten(self.con, self.pid)["limits"]
        self.assertEqual((l["freigeschaltet"], l["nicht_freigeschaltet"]), (["AMW"], ["GlassWorld"]))
        self.assertEqual(len(l["zeilen"]), 1)
        z = l["zeilen"][0]
        self.assertEqual(set(z), {"zeit_utc", "projekt_id", "projekt", "agent", "art", "fenster", "quelle", "fehler"})
        self.assertEqual((z["projekt"], z["agent"], z["art"], z["fehler"]), ("AMW", "CC1", "rate_limit", "API Error: 429 rate_limit_error"))
        self.assertNotIn("geheim", json.dumps(l))

    def test_zeitraum_7_oder_30_tage(self):
        alt = (datetime.datetime.now(UTC) - datetime.timedelta(days=12)).strftime("%Y-%m-%dT%H:%M:%SZ")
        with db.schreiben(self.con):
            self.con.execute("UPDATE plan_ereignis SET zeit_utc = ? WHERE aufgabe_id = ? AND art = 'kosten'", (alt, self.fe))
        self.assertNotIn(self.fe, [z["aufgabe_id"] for z in tokens_seite.daten(self.con, self.pid, 7)["pakete"]])
        d30 = tokens_seite.daten(self.con, self.pid, 30)
        self.assertEqual(d30["tage"], 30)
        self.assertIn(self.fe, [z["aufgabe_id"] for z in d30["pakete"]])
        self.assertEqual(tokens_seite.daten(self.con, self.pid, 99)["tage"], 7)                  # nur 7 oder 30

    def test_ein_teil_scheitert_die_seite_bleibt(self):
        from unittest import mock
        with mock.patch.object(tokens_seite, "warten", side_effect=RuntimeError("kaputt")):
            d = tokens_seite.daten(self.con, self.pid)
        self.assertIsNone(d["warten"])
        self.assertTrue(d["pakete"])

    def test_online_ohne_namen_anderer_projekte(self):
        d = tokens_seite.daten(self.con, self.pid)
        fremd = dict(d["limits"]["zeilen"][0], projekt_id=self.anderes, projekt="GlassWorld")
        d["limits"]["zeilen"].append(fremd)
        o = abgleich._tokens_online(d, self.pid)
        self.assertEqual(o["limits"]["nicht_freigeschaltet"], 1)
        self.assertEqual(o["limits"]["freigeschaltet"], 1)
        self.assertEqual([z["projekt"] for z in o["limits"]["zeilen"]], ["AMW", None])
        self.assertNotIn("GlassWorld", json.dumps(o))
        self.assertIn("/api/verbrauch/tokens?tage=7", abgleich.ansichten(self.con, self.pid))

    def test_weg_der_workbench(self):
        self.assertEqual(workbench.daten_tokens(self.con, self.pid, {"tage": ["30"]})["tage"], 30)
        self.assertEqual(workbench.daten_tokens(self.con, self.pid, {"tage": ["x"]})["tage"], 7)


VT = "document.querySelector('#vt .vt-teile')"


class Seite(Rundgang):
    def daten(self):
        self.hl, self.fe, _ = befuellen(self.con, self.pid)
        for i, p in enumerate((True, False, False, False)):                                       # p-Quote 25 % (A2004)
            aid = kern.aufgabe_neu(self.con, self.pid, "TL", f"Paket {i}", "CC1")
            if p:
                arbeitspaket.setzen(self.con, self.pid, "TL", aid, art="p")
            with db.schreiben(self.con):
                self.con.execute("UPDATE aufgabe SET status = 'fertig', begonnen_utc = ?, fertig_utc = ?, beleg = 'x' WHERE id = ?",
                                 (db.jetzt(), db.jetzt(), aid))

    def zum_verbrauch(self, g="pc", t="dunkel", ort=None):
        return self.besuchen("betrieb", ort or "a2240-verbrauch", bereit="document.querySelector('#inhalt .bt-karte[data-k=letzte]')",
                             tun="zumBetrieb('verbrauch')", danach=VT, g=g, t=t)

    def test_verbrauch_mit_tokens_kein_eigener_reiter(self):
        self.assertEqual(self.zum_verbrauch(), [])
        reihe = self.tab.js("[...document.querySelectorAll('.bereich-reihe [data-s]')].map(x => x.dataset.s)")
        self.assertNotIn("betrieb:tokens", reihe)
        self.assertEqual(self.tab.js("document.querySelector('.bt-karte[data-k=p-quote] .wert').textContent.split(String.fromCharCode(160)).join(' ')"), "25 %")   # eine Karte, hier
        self.assertEqual(self.tab.js("document.querySelector('.bt-karte[data-k=vt-headless] .wert').textContent"),
                         "2,04 $")
        self.assertEqual(self.tab.js("document.querySelector('.bt-karte[data-k=vt-limits] .wert').textContent"), "1")
        zeilen = self.tab.js("[...document.querySelectorAll('#vt .vt-pakete tbody tr')].map(r => [...r.cells].map(c => c.textContent))")
        je = {z[0].split(" ")[0]: z for z in zeilen}
        self.assertEqual(je[f"A{self.hl}"][1:6], ["Headless", "Opus", "2,04 $", "41", "96 %"])
        self.assertEqual(je[f"A{self.fe}"][3:6], ["6,12 $", "Lücke", "Lücke"])                  # Fenster: Lücke statt 0
        hl = f"[...document.querySelectorAll('#vt .vt-paket')].find(d => d.querySelector('.ref').textContent === 'A{self.hl}')"
        self.tab.js(f"{hl}.querySelector('summary').click()")
        self.assertTrue(self.tab.js(f"{hl}.open"))
        self.assertIn("Cache lesen 2.405.167", self.tab.js(f"{hl}.querySelector('.vt-roh').textContent"))
        self.tab.js("document.querySelector('#vt .vt-teile [data-teil=limits]').click()")
        self.warten("document.querySelector('#vt .vt-limits')")
        self.assertIn("Rate-Limit", self.tab.js("document.querySelector('#vt .vt-limits tbody').textContent"))
        self.assertIn("Nicht freigeschaltet: GlassWorld", self.tab.js("document.querySelector('#vt .vt-luecken').textContent"))
        self.tab.js("zumBetrieb('auslieferungen')")
        self.warten("document.querySelector('#inhalt .bt-karte[data-k=letzte]')")
        self.assertFalse(self.tab.js("!!document.querySelector('#inhalt .bt-karte[data-k=p-quote]')"))   # nicht doppelt

    def test_teile_wechseln_und_30_tage(self):
        self.zum_verbrauch()
        for teil, sel in (("agenten", ".vt-agenten"), ("warten", ".leer, .vt-warten"), ("eignung", ".vt-eignung"), ("pakete", ".vt-pakete")):
            self.tab.js(f"document.querySelector('#vt .vt-teile [data-teil={teil}]').click()")
            self.warten(f"document.querySelector('#vt .vt-teile .an')?.dataset.teil === '{teil}' && (e => e.querySelector('{sel}') || !e.children.length)(document.querySelector('#vt .vt-inhalt'))")   # A2573: leer bleibt leer
        self.tab.js("document.querySelector('.vt-tage [data-tage=\"30\"]').click()")
        self.warten("document.querySelector('.vt-tage .an')?.dataset.tage === '30' && document.querySelector('#vt .vt-teile')")
        self.assertEqual(self.tab.js("zustand.vtTeil"), "pakete")

    def test_agentenwahl_lesbar_hell_und_dunkel(self):
        """P1131 (TH156 Kontrast): die Agenten-Auswahl im Teil Pakete hat Farben der Seite – keine helle Schrift auf weißem Grund."""
        for t in ("hell", "dunkel"):
            with self.subTest(t=t):
                self.zum_verbrauch(t=t)
                self.warten("document.querySelector('#vt select.vt-wahl')")
                kontrast = self.tab.js("""(() => {
                  const s = getComputedStyle(document.querySelector('#vt select.vt-wahl'));
                  const hell = c => { const [r, g, b] = c.match(/[0-9.]+/g).slice(0, 3).map(x => { x /= 255; return x <= 0.03928 ? x / 12.92 : ((x + 0.055) / 1.055) ** 2.4; });
                    return 0.2126 * r + 0.7152 * g + 0.0722 * b; };
                  const a = hell(s.color), b = hell(s.backgroundColor);
                  return (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05); })()""")
                self.assertGreaterEqual(kontrast, 4.5, t)
                self.assertEqual(self.tab.js("getComputedStyle(document.querySelector('#vt select.vt-wahl')).backgroundColor"),
                                 self.tab.js("(() => { const p = document.createElement('div'); p.style.background = 'var(--flaeche)'; document.body.append(p);"
                                             " const c = getComputedStyle(p).backgroundColor; p.remove(); return c; })()"), t)

    def test_bilder_pc_handy_hell_dunkel(self):
        fehler = []
        for g in ("pc", "handy"):
            for t in ("hell", "dunkel"):
                fehler += self.zum_verbrauch(g, t)
                self.tab.js("document.querySelector('#vt').scrollIntoView()")
                fehler += self.pruefen("a2240-tokens", g, t)
                self.assertFalse(self.tab.js("document.documentElement.scrollWidth > innerWidth + 1"), f"{g} {t}")
        self.assertEqual(fehler, [])


if __name__ == "__main__":
    unittest.main()
