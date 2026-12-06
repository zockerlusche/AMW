"""A2385 (Marcel 03.12. 06:57, W2563 über TL #39015): Abnahme-Funde zum Leitstand nach A2381 – je Punkt ein Test auf den Endzustand:
1. Keine Warnung „Heimnetz offen“ – das ist eine Einstellung.
2. „still seit …“ (Warnung und Status) nur mit einem Paket in Arbeit; ohne Arbeit „frei“. Ein geparktes Paket zählt nicht als Arbeit,
   steht nicht als Bezug und ist nie „baut“ – auch wenn es noch „läuft“.
3. Ein Agent, der im Chat arbeitet (Co-Entwickler TL), steht als „im Chat“ (grau) – keine Sitzung erwartet.
4. Kette in Worten: „Bündeln · 4 Pakete“, „Test 3 %“ (Module im Tooltip); der Prozentwert läuft live mit (/api/testlauf).
5. Team „Im Hintergrund“ (A2389): je belegtem Platz eine Zeile mit Bezug, dazu die Arbeiter der AMW (Prüfung C, …); Gesamtlauf und
   Sprachprüfung stehen in der AMW-Karte.
6. Nach dem ersten Laden nie wieder eine Ladeanzeige – auch nicht beim Takt nach einem Abriss des Stroms, kurz nach einer Eingabe.
7. Bezug immer dreistellig „M22 › – › A2158“ (ersetzt F5436).
8. „Laufwerk C: 20 GB frei (4 %)“ – kein doppelter Doppelpunkt.
9. (Runden-Leiste – A2389 ersetzt sie durch die Takt-Zeile, Tests in test_leitstand_takt.)
Nach P1209 ROT (CCamwTL #39106, echte Daten D2735–D2740):
b. Kette: das Test-Glied nimmt den letzten Gesamtlauf des Bündels; ein abgebrochener und neu eingereihter (rc 124) ist nicht rot.
   Nach der Auslieferung (Version im Release-Verzeichnis) ist das Bündel zu – auch wenn der Dienst noch die alte Version fährt.
c. Herzschlag nach der angezeigten Zeit: eine ältere Zeile aus dem Strom rutscht nicht nach oben.
d. Bezug auch ohne Paket dreistellig: „– › – › L5303“, ohne alles „– › – › –“.
e. Ein Paket, das auf etwas wartet (Lauf, Paket, Prüfung), ist Arbeit: „wartet auf L5316“, nicht „frei“.
9b. (Runden-Leiste im stillen Neubau – entfällt mit A2389.)
Nach P1214 ROT (CCamwTL #39159, echte Daten D2741/D2743/D2744):
2b. „gebaut, wartet auf Bündel“ nur mit einem eigenen Paket (nicht geparkt) – der Lead ohne Paket ist „frei“.
2c. Ein Status, der ein Paket nennt („A2376 · Arbeitsordner …“), steht immer mit dem Bezug M › TH › A."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import json
import time
import unittest

from amw import db, kern, leitstand_amw, workbench
from tests.rundgang import Rundgang
from tests.test_leitstand_amw_karte import ereignis
from tests.test_leitstand_daten import Grund

FERTIG = ("document.querySelector('.ls-zahlen:not(.platz)') && document.querySelector('.ls-amw:not(.platz) .ls-herz-liste')"
          " && document.querySelector('.ls-team:not(.platz) #team') && document.querySelector('.ls-pakete:not(.platz)')")


class Daten(Grund):
    def schritt(self, **j):
        with db.schreiben(self.con):
            db.einfuegen(self.con, "plan_ereignis", projekt_id=self.pid, zeit_utc=db.jetzt(), von="AMW", art="buendel_auslieferung",
                         text=json.dumps(j))

    def test_b_kette_zu_nach_der_auslieferung(self):
        self.schritt(schritt="angestossen", von="AMW", grund="test")
        self.schritt(schritt="zusammengesetzt", version="9.0.0", sha="abc", aufgaben=[1, 2])
        self.schritt(schritt="gesamtlauf", lauf=5299, rc=124, sha="abc", neu_eingereiht=True)
        self.schritt(schritt="gesamtlauf", lauf=5303, rc=0, sha="abc")
        self.schritt(schritt="freigabe", sha="abc", lauf=5303, aufgaben=[1, 2])
        self.assertTrue(leitstand_amw.karte(self.con, self.pid)["offen"])               # freigegeben, noch nicht ausgeliefert
        with db.schreiben(self.con):
            db.einfuegen(self.con, "release", projekt_id=self.pid, art="version", version="9.0.0", zeit_utc=db.jetzt(), titel="t",
                         eingetragen_von="AMW")
        self.assertFalse(leitstand_amw.karte(self.con, self.pid)["offen"])              # ausgeliefert: nächstes Ziel

    def test_e_wartendes_paket_mit_grund(self):
        a = self.paket("Wartet")
        with db.schreiben(self.con):
            self.con.execute("UPDATE aufgabe SET status = 'wartet' WHERE id = ?", (a,))
            for art, bz in (("lauf", "L5316"), ("aufgabe", "stapel:buendel")):
                db.einfuegen(self.con, "wartegrund", projekt_id=self.pid, aufgabe_id=a, art=art, bezug=bz, angelegt_utc=db.jetzt(), angelegt_von="CC1")
        p = leitstand_amw.team(self.con, self.pid, leitstand_amw._Bezug(self.con, self.pid))["pakete"][f"A{a}"]
        self.assertEqual(p["worauf"], ["L5316"])                                        # das Bündel steht schon als „buendel“

    def test_7_bezug_immer_dreistellig(self):
        m = self.meilenstein("Laden")
        nr = self.con.execute("SELECT nr FROM bogen WHERE id = ?", (m,)).fetchone()[0]
        a, b, c = self.paket("Mit Thema", bogen=m), self.paket("Ohne Thema", bogen=m), self.paket("Ohne alles")
        ereignis(self.con, self.pid, "aufgabe_thema", aufgabe=a, thema=5, an=True)
        bz = leitstand_amw._Bezug(self.con, self.pid)
        self.assertEqual(bz(a), f"M{nr} › TH5 › A{a}")
        self.assertEqual(bz(b), f"M{nr} › – › A{b}")
        self.assertEqual(bz(c), f"– › – › A{c}")
        self.assertEqual(bz(thema=5), f"M{nr} › TH5 › –")
        self.assertEqual(bz(), "")                                                      # ohne Bezug bleibt es leer

    def test_5_amw_laeufe_im_team(self):
        with db.schreiben(self.con):
            for b in ("Gesamtlauf Bündel 1.214.4 @531cc063", "Prüfung C P1200", "Sprachprüfung P1201 (pyright, A2004, automatisch)", "Testlauf von Hand"):
                db.einfuegen(self.con, "lauf", projekt_id=self.pid, agent="CCamwTL", beschreibung=b, status="laeuft", angemeldet_utc=db.jetzt(),
                             start_utc=db.jetzt())
        kurz = [k["was"] for k in leitstand_amw.team(self.con, self.pid, leitstand_amw._Bezug(self.con, self.pid))["kurz"]]
        self.assertNotIn("Gesamtlauf Bündel 1.214.4 @531cc063", kurz)                  # A2389: in der AMW-Karte (Kette, Takt-Zeile)
        self.assertIn("Prüfung C P1200", kurz)
        self.assertNotIn("Sprachprüfung P1201", kurz)
        self.assertNotIn("Testlauf von Hand", kurz)                                     # Läufe der Agenten stehen bei ihnen

    def test_4_testlauf_live(self):
        self.assertIsNone(leitstand_amw.testlauf(self.con, self.pid)["lauf"])         # ohne Gesamtlauf: nichts
        with db.schreiben(self.con):
            lid = db.einfuegen(self.con, "lauf", projekt_id=self.pid, agent="CCamwTL", beschreibung="Gesamtlauf Bündel 1.300.0", status="laeuft",
                               angemeldet_utc=db.jetzt(), start_utc=db.jetzt())
        self.assertEqual(leitstand_amw.testlauf(self.con, self.pid)["lauf"], lid)      # der kleine Abruf, den die Seite alle 10 s fragt
        with open(workbench.__file__, encoding="utf-8") as f:
            self.assertIn('"/api/testlauf"', f.read())

    def test_2c_paket_der_taetigkeit_hat_bezug(self):
        kern.agent_neu(self.con, self.pid, "CC7")
        a, f = self.paket("Blockiert"), self.paket("Schon fertig")
        with db.schreiben(self.con):
            self.con.execute("UPDATE aufgabe SET status = 'blockiert' WHERE id = ?", (a,))
            self.con.execute("UPDATE aufgabe SET status = 'fertig', beleg = 'abc1234' WHERE id = ?", (f,))
            aid = self.con.execute("SELECT id FROM agent WHERE projekt_id = ? AND kennung = 'CC7'", (self.pid,)).fetchone()[0]
            db.einfuegen(self.con, "sitzung", agent_id=aid, gestartet_utc=db.jetzt(), zustand="aktiv", taetigkeit=f"A{a} · Arbeitsordner wegräumen")
        p = leitstand_amw.team(self.con, self.pid, leitstand_amw._Bezug(self.con, self.pid))["pakete"]
        self.assertEqual(p[f"A{a}"]["bezug"], f"– › – › A{a}")                         # auch ein Paket außerhalb von läuft/wartet, das die Tätigkeit nennt
        with db.schreiben(self.con):
            self.con.execute("UPDATE sitzung SET taetigkeit = ? WHERE agent_id = ?", (f"A{f} · schon fertig", aid))
        p = leitstand_amw.team(self.con, self.pid, leitstand_amw._Bezug(self.con, self.pid))["pakete"]
        self.assertNotIn(f"A{f}", p)                                                    # A2533 (Marcel): ein fertiges nie – die Notiz zählt nicht

    def test_2_geparkt_ist_keine_arbeit(self):
        kern.agent_neu(self.con, self.pid, "CC8")
        a = kern.aufgabe_neu(self.con, self.pid, "TL", "geparkt", agent="CC8")
        with db.schreiben(self.con):
            self.con.execute("UPDATE aufgabe SET status = 'laeuft', einstufung = 'geparkt' WHERE id = ?", (a,))
        ag = next(x for x in workbench.daten_start(self.con, self.pid)["agenten"] if x["kennung"] == "CC8")
        self.assertIsNone(ag["in_arbeit"])                                              # geparkt + „läuft“ ist keine Arbeit
        b = kern.aufgabe_neu(self.con, self.pid, "TL", "echt", agent="CC8")
        with db.schreiben(self.con):
            self.con.execute("UPDATE aufgabe SET status = 'laeuft' WHERE id = ?", (b,))
        ag = next(x for x in workbench.daten_start(self.con, self.pid)["agenten"] if x["kennung"] == "CC8")
        self.assertEqual(ag["in_arbeit"], b)


class Seite(Rundgang):
    def daten(self):
        kern.agent_neu(self.con, self.pid, "CC1")

    # A2442: Punkt 1 „kein Heimnetz in den Warnungen“ prüft test_leitstand_seite.Seite.test_2_heimnetz_offen_als_wert (gleiche Einstellung,
    # liest den Platz der Warnungen, den es immer gibt – hier lief es auf .ls-warnungen, das ohne Warnung fehlt)

    def test_2_still_nur_mit_arbeit(self):
        self.groesse("pc")
        self.oeffnen("start", FERTIG)
        x = {"halt": False, "wartend": [], "team": {"laeufe": [], "pakete": {"A7": {"bezug": "M1 › – › A7", "status": "laeuft"}}, "ruhe_min": 15}}
        alt = "2026-12-03T00:00:00Z"
        ohne = {"kennung": "CC1", "zustand": "aktiv", "aktiv_arbeitet": False, "aktiv_seit": alt, "in_arbeit": None}
        st = self.tab.js(f"lsTeamStatus({json.dumps(ohne)}, {json.dumps(x)})")
        self.assertEqual(st["s"], "frei")                                               # ohne Arbeit: frei, nicht „still seit“
        mit = dict(ohne, in_arbeit=7, gerade_aufgabe=7)
        self.assertTrue(self.tab.js(f"lsTeamStatus({json.dumps(mit)}, {json.dumps(x)})")["s"].startswith("still seit"))
        geparkt = dict(ohne, ereignis="arbeitet", aktiv_arbeitet=True, gerade_aufgabe=7, gerade_geparkt=True)
        st = self.tab.js(f"lsTeamStatus({json.dumps(geparkt)}, {json.dumps(x)})")
        self.assertNotIn("A7", st["s"])                                                 # nie „baut A7“
        self.assertFalse(st.get("paket"))
        warn = self.tab.js("(lsWarnungen({ agenten: [{ kennung: 'CC1', zustand: 'aktiv', still_lang: true, in_arbeit: null }] }, null)?.textContent) || ''")
        self.assertNotIn("CC1", warn)                                                   # keine Warnung ohne Arbeit

    def test_3_chat_agent_im_chat(self):
        self.groesse("pc")
        self.oeffnen("start", FERTIG)
        x = {"halt": False, "wartend": [], "team": {"laeufe": [], "pakete": {}, "ruhe_min": 15}}
        tl = {"kennung": "TL", "arbeitsweise": "chat", "chat": 1, "soll": "an", "zustand": None, "co": True}
        st = self.tab.js(f"lsTeamStatus({json.dumps(tl)}, {json.dumps(x)})")
        self.assertEqual(st["s"], self.tab.js("t('lt_s_chat')"))
        self.assertEqual(st["f"], "")                                                   # grau, keine Farbe

    def test_4_kette_in_worten_und_prozent(self):
        self.groesse("pc")
        self.oeffnen("start", FERTIG)
        a = {"offen": True, "kette": [{"schritt": "angestossen"}, {"schritt": "zusammengesetzt", "version": "1.300.0", "aufgaben": [1, 2, 3, 4]}],
             "test": {"lauf": 5299, "start_utc": "2026-12-03T06:00:00Z", "n": 12, "gesamt": 429}}
        glieder = self.tab.js(f"[...lsAmwKette({json.dumps(a)}).querySelectorAll('.ls-glied')].map(g => [g.textContent, g.title])")
        self.assertTrue(any(g.endswith("Bündeln · 4 Pakete") for g, _ in glieder), glieder)   # mit Häkchen davor
        test = next(g for g in glieder if g[0].startswith("Test"))
        self.assertEqual(test[0], "Test 3 %")
        self.assertIn("12/429", test[1])                                                # Module im Tooltip
        self.tab.js(f"zustand.lsAmw.a = {json.dumps(a)}; document.querySelector('.ls-amw .ls-kette').replaceWith(lsAmwKette(zustand.lsAmw.a)); true")
        self.tab.js("lsTestZeigen({ lauf: 5299, start_utc: '2026-12-03T06:00:00Z', n: 215, gesamt: 429 }); true")   # live, ohne Neubau
        self.assertEqual(self.tab.js("[...document.querySelectorAll('.ls-amw .ls-glied')].find(g => g.dataset.glied === 'test').textContent"), "Test 50 %")

    def test_5_hintergrund_und_amw_arbeiter(self):
        self.groesse("pc")
        self.oeffnen("start", FERTIG)
        x = {"agenten": [], "halt": False, "wartend": [],
             "plaetze": [{"nr": 1, "belegt": False}, {"nr": 2, "belegt": True, "nummer": "A2342", "zustand": "laeuft"}],
             "team": {"laeufe": [], "pakete": {"A2342": {"bezug": "M24 › TH177 › A2342", "motor": "cli"}}, "ruhe_min": 15,
                      "kurz": [{"id": 5299, "was": "Prüfung C P1200", "start_utc": "2026-12-03T06:40:00Z", "bezug": ""}]}}
        g = self.tab.js(f"lsTeamZeilen({json.dumps(x)})[1]")
        self.assertEqual(g[0], "Im Hintergrund · 2 · 1 von 2 Headless-Plätzen belegt")   # A2389: kein „Platz 1 frei“; A2571: Auftrag + Prüfung
        zeilen = self.tab.js(f"lsTeamZeilen({json.dumps(x)})[1][1].map(z => [...z.children].map(c => c.textContent.trim()))")
        namen = [z[1] for z in zeilen]
        self.assertEqual(namen, ["Auftrag A2342", "Prüfung"])
        self.assertEqual(zeilen[0][2], "baut")
        self.assertIn("M24 › TH177 › A2342", zeilen[0][3])

    def test_6_keine_ladeanzeige_nach_dem_ersten_laden(self):
        self.groesse("pc")
        self.oeffnen("start", FERTIG)
        self.tab.js("window.__alt = lesenMitWiederholung; lesenMitWiederholung = async (u) => { await new Promise(r => setTimeout(r, 1500)); return window.__alt(u); };"
                    " window.__gesehen = []; new MutationObserver(() => { if (document.getElementById('ladeanzeige')) window.__gesehen.push('ladeanzeige');"
                    " if (document.querySelector('main:not([aria-hidden]) .platz')) window.__gesehen.push('platz'); })"
                    ".observe(document.body, { childList: true, subtree: true }); true")
        self.tab.js("stromZu(); STROM.zuletzt = 0; laden.eingabe = Date.now(); taktSchlag(); true")   # Abriss des Stroms, kurz nach einer Eingabe
        time.sleep(4)
        self.tab.js("laden.eingabe = Date.now(); zeige('start'); true")                  # auch ein Klick auf „Leitstand“ im Leitstand
        time.sleep(4)
        self.assertEqual(self.tab.js("window.__gesehen"), [])

    def test_8_laufwerk_ohne_doppelten_doppelpunkt(self):
        self.groesse("pc")
        self.oeffnen("start", FERTIG)
        self.assertEqual(self.tab.js("t('re_platte', { x: 'C:', n: '20', p: '4' })"), "Laufwerk C: 20 GB frei (4 %)")

    def test_b_test_glied_nimmt_den_letzten_gesamtlauf(self):
        self.groesse("pc")
        self.oeffnen("start", FERTIG)
        k = [{"schritt": "angestossen"}, {"schritt": "zusammengesetzt", "version": "1.214.4", "aufgaben": [1, 2, 3, 4]},
             {"schritt": "gesamtlauf", "lauf": 5299, "rc": 124, "neu_eingereiht": True, "zeit": "2026-12-03T07:44:56Z"}]
        glied = "(a => { const g = [...lsAmwKette(a).querySelectorAll('.ls-glied')].find(x => x.dataset.glied === 'test'); return [g.className, g.textContent, g.title]; })"
        laeuft = self.tab.js(f"{glied}({json.dumps({'offen': True, 'kette': k, 'test': {'lauf': 5303, 'start_utc': '2026-12-03T08:47:54Z', 'n': 10, 'gesamt': 400}})})")
        self.assertNotIn("rot", laeuft[0])                                              # rc 124, neu eingereiht: kein Rot
        self.assertEqual(laeuft[1], "Test 3 %")                                         # der neue Lauf zählt
        k += [{"schritt": "gesamtlauf", "lauf": 5303, "rc": 0, "zeit": "2026-12-03T10:14:32Z"}, {"schritt": "freigabe"}]
        fertig = self.tab.js(f"{glied}({json.dumps({'offen': True, 'kette': k, 'test': {'lauf': None}})})")
        self.assertIn("fertig", fertig[0])
        self.assertIn("L5303", fertig[2])

    def test_c_herzschlag_nach_der_angezeigten_zeit(self):
        self.groesse("pc")
        self.oeffnen("start", FERTIG)
        neu = {"zeit": "2026-12-03T10:14:00Z", "gruppe": "buendel", "art": "gesamtlauf_gruen", "w": {"lauf": 5303}, "bezug": "", "schritt": False}
        alt = dict(neu, zeit="2026-12-03T09:00:00Z", w={"lauf": 5299})
        senden = "window.dispatchEvent(new CustomEvent('amw-strom', { detail: { art: 'herzschlag', pid: 1, daten: %s } })); true"
        self.tab.js(senden % json.dumps({"zeile": neu}))
        self.tab.js(senden % json.dumps({"zeile": alt}))                                 # kommt später, ist aber älter
        self.assertEqual(self.tab.js("zustand.lsAmw.a.herzschlag.slice(0, 2).map(z => z.zeit)"), [neu["zeit"], alt["zeit"]])

    def test_d_bezug_ohne_paket_dreistellig(self):
        self.groesse("pc")
        self.oeffnen("start", FERTIG)
        a = {"herzschlag": [{"zeit": "2026-12-03T10:14:00Z", "gruppe": "buendel", "art": "gesamtlauf_gruen", "w": {"lauf": 5303}, "bezug": ""},
                            {"zeit": "2026-12-03T05:42:00Z", "gruppe": "buendel", "art": "gesamtlauf_gruen", "w": {}, "bezug": ""},
                            {"zeit": "2026-12-03T05:40:00Z", "gruppe": "buendel", "art": "gesamtlauf_gruen", "w": {}, "bezug": "M22 › – › A2158"}]}
        self.assertEqual(self.tab.js(f"lsAmwListe({json.dumps(a)}, 'herz', 3).map(li => li.querySelector('.bezug').textContent)"),
                         ["– › – › L5303", "– › – › –", "M22 › – › A2158"])

    def test_e_wartendes_paket_ist_arbeit(self):
        self.groesse("pc")
        self.oeffnen("start", FERTIG)
        x = {"halt": False, "wartend": [], "team": {"laeufe": [], "ruhe_min": 15,
                                                   "pakete": {"A2155": {"bezug": "M22 › – › A2155", "status": "wartet", "worauf": ["L5316"]}}}}
        ag = {"kennung": "CC1", "zustand": "aktiv", "ereignis": "frei", "gerade_aufgabe": 2155}
        st = self.tab.js(f"lsTeamStatus({json.dumps(ag)}, {json.dumps(x)})")
        self.assertEqual(st["s"], "wartet auf Test")                                    # A2433 (B2992): Klartext statt L-Nummer
        self.assertEqual(st["paket"], "A2155")
        x["team"]["pakete"]["A2155"]["worauf"] = ["pruefung:P1209"]
        self.assertEqual(self.tab.js(f"lsTeamStatus({json.dumps(ag)}, {json.dumps(x)})")["s"],
                         self.tab.js("t('lst_wartet_auf', { x: lsWorauf(['pruefung:P1209']) })"))


    def test_2b_lead_ohne_paket_nicht_gebaut(self):
        self.groesse("pc")
        self.oeffnen("start", FERTIG)
        x = {"halt": False, "wartend": [], "team": {"laeufe": [], "ruhe_min": 15,
                                                   "pakete": {"A2158": {"bezug": "M22 › – › A2158", "status": "wartet", "buendel": True}}}}
        tl = {"kennung": "CCamwTL", "zustand": "aktiv", "ereignis": "frei", "aktiv_arbeitet": True, "gerade_aufgabe": 2158, "gerade_geparkt": True,
              "gerade_gebaut": "buendel", "gerade": "A2158 · Umbau 7", "gerade_veraltet": True, "taetigkeit": "L5308 Sprachprüfung P1204"}
        st = self.tab.js(f"lsTeamStatus({json.dumps(tl)}, {json.dumps(x)})")
        self.assertEqual(st["s"], "frei")                                               # D2741: „gebaut, wartet auf Bündel“ ohne Paket
        self.assertFalse(st.get("paket"))
        cc2 = dict(tl, kennung="CCamw2", gerade_geparkt=False)                          # mit eigenem Paket bleibt es
        self.assertEqual(self.tab.js(f"lsTeamStatus({json.dumps(cc2)}, {json.dumps(x)})")["s"], "gebaut, wartet auf Bündel")

    def test_2c_status_mit_paket_hat_bezug(self):
        self.groesse("pc")
        self.oeffnen("start", FERTIG)
        x = {"halt": False, "wartend": [], "team": {"laeufe": [], "ruhe_min": 15,
                                                   "pakete": {"A2376": {"bezug": "M23 › TH163 › A2376", "status": "laeuft"}}}}   # A2533: offen – ein fertiges zählt nicht
        ag = {"kennung": "CCamw", "zustand": "aktiv", "ereignis": "arbeitet", "aktiv_arbeitet": True, "gerade_aufgabe": 2387, "gerade_geparkt": True,
              "gerade": "A2387 · Nachtrag", "gerade_veraltet": True, "taetigkeit": "A2376 · Arbeitsordner fertiger Pakete wegräumen"}
        st = self.tab.js(f"lsTeamStatus({json.dumps(ag)}, {json.dumps(x)})")
        self.assertEqual(st["s"], self.tab.js("t('lt_s_programmiert')"))                # A2433 (B2992): Tätigkeit in Klartext …
        self.assertTrue(st["tip"].startswith("A2376 · Arbeitsordner"))                  # … was er selbst sagt, im Tooltip
        self.assertEqual(st["paket"], "A2376")                                          # D2741: freier Text ohne Bezugszeile
        bz = self.tab.js(f"lsTeamZeilen({json.dumps(dict(x, agenten=[ag], plaetze=[]))})"
                         ".flatMap(g => g[1]).map(z => z.querySelector('.bz')?.textContent)")
        self.assertIn("M23 › TH163 › A2376", bz)


if __name__ == "__main__":
    unittest.main()
