"""A2389 (B2967, Marcel 03.12. 19:49–21:02, TL #39226/#39229/#39230/#39234/#39236): AMW-Karte, Team und Menü – je Punkt ein Test
auf den Endzustand:
1. Takt-Zeile statt der 31 Kästchen: Uhrzeit · Taten als eckige Chips, bei aufsicht_ende links → rechts aufgebaut (1 Chip/s, bei vielen
   auf 25 s verteilt, mind. 0,8 s), volle Zeile rutscht nach links (links weich ausgeblendet), feste Höhe, kein Umbruch, kein Zähler,
   Hover zeigt alle; ohne Tat „–“ und die letzte Tat mit Uhrzeit.
2. Herzschlag, Schritte, Maschinenraum: Fakten-Stichwörter, kein „ich“/„jetzt“, keine Sätze; Werte wie „5 bereit (ab 4)“, „Auslöser:
   Lead“, „Bündel 1.215.2 · A2376, …“, „Test L5348 rot · test_kernmotor“; dasselbe Ergebnis eines Laufs nur einmal.
3. Maschinenraum: 4 Bahnen untereinander (Lämpchen · Name · Stichwort · zuletzt), das Protokoll nimmt die übrige Höhe.
4. Team: „Agenten“ (alle, auch CCamwSDK, und der TL im Chat) und „Im Hintergrund · n von m“ – je Arbeiter „Auftrag A… · baut“ bzw.
   „Sitzung A… · fragt nach“ mit Bezug; ohne Arbeit nur „0 von 2“, gesperrt als Wert; kein Gesamtlauf und keine Sprachprüfung.
5. Keine Wortprosa (siehe 2, für alle neuen Texte).
6. Menü „Fragen“ mit der Zahl offener Fragen im Kreis (nur ab 1), Seitentitel „Fragen“; die Zeile „Für dich …“ im Leitstand ist weg.
8. Keine Takt-Zeilen in der Schritte-Liste; die Liste bleibt nach dem Neubau gleich.
9. Ohne Tat zeigt die Takt-Zeile den laufenden Test („L5352 · Test 62 % · 210/339“); der Maschinenraum zeigt die Testzeilen live.
10. Kette: ✓ grün, ✗ rot, der aktuelle Schritt blinkt; nur der aktuelle Versuch zählt („Test 75 % · Versuch 4“, alte im Tooltip);
    Teilen nur, wenn jetzt geteilt wird. Fälle: läuft · rot+Teilen läuft · abgebrochen · alles grün (Live hh:mm) · wartet (Start 2/4).
11. Blinkpunkt und Chips laufen auch bei prefers-reduced-motion.
12. (TL #39446) Kopf-Signal „läuft ungeplant“: Chat-Agenten zählen nicht; sonst mit Namen, Klick öffnet den Agenten."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import json
import os
import re
import tempfile
import time
import unittest
from unittest import mock

from amw import db, kern, leitstand_amw, workbench
from tests.rundgang import Rundgang
from tests.test_leitstand_abnahme import FERTIG
from tests.test_leitstand_amw_karte import ereignis
from tests.test_leitstand_daten import Grund

TEXTE = os.path.join(os.path.dirname(workbench.__file__), "workbench", "texte")


def texte(sprache):
    with open(os.path.join(TEXTE, f"{sprache}.json"), encoding="utf-8") as f:
        return json.load(f)


def schritt(con, pid, zeit, **j):
    return ereignis(con, pid, "buendel_auslieferung", zeit=zeit, **j)


def lauf(con, pid, nr, beschreibung, start, ende=None, rc=None, datei=None):
    with db.schreiben(con):
        con.execute("INSERT INTO lauf (id, projekt_id, agent, beschreibung, status, angemeldet_utc, start_utc, ende_utc, rc, ergebnis_datei)"
                    " VALUES (?, ?, 'AMW', ?, ?, ?, ?, ?, ?, ?)",
                    (nr, pid, beschreibung, "fertig" if ende else "laeuft", start, start, ende, rc, datei))


class Daten(Grund):
    def test_2_werte_statt_saetze(self):
        _, art, w = leitstand_amw.satz("buendel_auslieferung", json.dumps(
            {"schritt": "angestossen", "von": "AMW", "grund": "5 Pakete bereit (ab 4) · 3.6 h seit der letzten Auslieferung (ab 3 h)"}), None)
        self.assertEqual((art, w["bereit"], w["ab"], w["h"]), ("angestossen", 5, 4, 3.6))
        _, art, w = leitstand_amw.satz("buendel_auslieferung", json.dumps({"schritt": "angestossen", "von": "CCamwTL", "grund": "von Hand"}), None)
        self.assertEqual(w.get("wer"), "lead")                                          # „Auslöser: Lead“ statt „von Hand“
        _, art, w = leitstand_amw.satz("buendel_auslieferung", json.dumps(
            {"schritt": "zusammengesetzt", "version": "1.215.2", "aufgaben": [2376, 2386, 2388], "raus": [{"id": 2208, "grund": "Merge-OK fehlt"}]}), None)
        self.assertEqual((art, w["v"], w["liste"], w["raus"]), ("zusammengesetzt_raus", "1.215.2", "A2376, A2386, A2388", "A2208"))

    def test_2_gleiche_zeile_nur_einmal(self):
        """L5453: die AMW hebt den Halt beim Wochenlimit je Agent auf – im Herzschlag steht das einmal; andere Minute oder Werte bleiben."""
        z = lambda art, zeit, **w: {"zeit": zeit, "art": art, "w": w, "bezug": ""}   # noqa: E731
        zeilen = [z("limit_weiter", "2026-12-04T07:00:05Z"), z("limit_weiter", "2026-12-04T07:00:01Z"), z("limit_weiter", "2026-12-04T07:01:00Z"),
                  z("weckruf", "2026-12-04T07:00:00Z", agent="CC1", n=2), z("weckruf", "2026-12-04T07:00:00Z", agent="CC2", n=2)]
        self.assertEqual([(x["art"], x["zeit"]) for x in leitstand_amw._ohne_doppelte(zeilen)],
                         [("limit_weiter", "2026-12-04T07:00:05Z"), ("limit_weiter", "2026-12-04T07:01:00Z"),
                          ("weckruf", "2026-12-04T07:00:00Z"), ("weckruf", "2026-12-04T07:00:00Z")])

    def test_2_version_und_module_und_nur_einmal(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            aus = os.path.join(d, "L5348.txt")
            with open(aus, "w", encoding="utf-8") as f:
                f.write("[1/2] test_a ok\nFAIL: test_x (tests.test_kernmotor.Anzeige.test_x)\n" + "-" * 70 + "\nAssertionError: 1 != 2\n")
            t0 = "2026-12-03T15:50:18Z"
            schritt(self.con, self.pid, t0, schritt="angestossen", von="CCamwTL", grund="von Hand")
            schritt(self.con, self.pid, "2026-12-03T15:50:49Z", schritt="zusammengesetzt", version="1.215.2", aufgaben=[2376], raus=[])
            lauf(self.con, self.pid, 5348, "Gesamtlauf Bündel 1.215.2 @9903d0de", "2026-12-03T15:50:49Z", "2026-12-03T17:12:53Z", 1, aus)
            schritt(self.con, self.pid, "2026-12-03T17:12:53Z", schritt="gesamtlauf", lauf=5348, rc=1)
            schritt(self.con, self.pid, "2026-12-03T17:13:14Z", schritt="teil", version="1.215.2", aufgaben=[2376])
            k = leitstand_amw.karte(self.con, self.pid)
        rot = [z for z in k["schritte"] if z["art"] in ("gesamtlauf_rot", "lauf_rot")]
        self.assertEqual(len(rot), 1, rot)                                              # L5348 rot nur einmal (Schritt und Lauf)
        self.assertEqual(rot[0]["w"].get("module"), "test_kernmotor")
        geteilt = next(z for z in k["herzschlag"] if z["art"] in ("geteilt", "teil"))
        self.assertEqual(geteilt["w"].get("v"), "1.215.2")                              # „Bündel 1.215.2 rot · Teilung“

    def test_10_versuche_des_aktuellen_buendels(self):
        schritt(self.con, self.pid, "2026-12-03T18:06:41Z", schritt="angestossen", von="AMW", grund="5 Pakete bereit (ab 4)")
        schritt(self.con, self.pid, "2026-12-03T18:07:19Z", schritt="zusammengesetzt", version="1.215.2", aufgaben=[2376], raus=[])
        lauf(self.con, self.pid, 5340, "Gesamtlauf Bündel 1.215.1 @aaa", "2026-12-03T14:00:00Z", "2026-12-03T14:30:00Z", 0)   # anderes Bündel
        lauf(self.con, self.pid, 5348, "Gesamtlauf Bündel 1.215.2 @9903d0de", "2026-12-03T15:50:49Z", "2026-12-03T17:12:53Z", 1)
        lauf(self.con, self.pid, 5349, "Gesamtlauf Bündel 1.215.2 @8812bada", "2026-12-03T17:13:14Z", "2026-12-03T18:06:21Z", 1)
        lauf(self.con, self.pid, 5350, "Gesamtlauf Bündel 1.215.2 @5158acb4", "2026-12-03T18:07:19Z", "2026-12-03T19:02:03Z", 1)
        lauf(self.con, self.pid, 5352, "Gesamtlauf Bündel 1.215.2 @6a1da87d", "2026-12-03T19:06:38Z")
        v = leitstand_amw.karte(self.con, self.pid)["versuche"]
        self.assertEqual([(x["lauf"], x["rc"], x["laeuft"]) for x in v], [(5348, 1, False), (5349, 1, False), (5350, 1, False), (5352, None, True)])

    def test_4_team_ohne_gesamtlauf_und_sprachpruefung_mit_motor(self):
        with db.schreiben(self.con):
            for b in ("Gesamtlauf Bündel 1.214.4 @531cc063", "Sprachprüfung P1201 (pyright, A2004, automatisch)", "Prüfung C P1200"):
                db.einfuegen(self.con, "lauf", projekt_id=self.pid, agent="AMW", beschreibung=b, status="laeuft", angemeldet_utc=db.jetzt(),
                             start_utc=db.jetzt())
        a = self.paket("Im Hintergrund", p=True)
        with db.schreiben(self.con):
            self.con.execute("UPDATE aufgabe SET status = 'laeuft' WHERE id = ?", (a,))
            self.con.execute("UPDATE paket SET zustand = 'laeuft', motor = 'sdk' WHERE aufgabe_id = ?", (a,))
        t = leitstand_amw.team(self.con, self.pid, leitstand_amw._Bezug(self.con, self.pid))
        self.assertEqual([k["was"] for k in t["kurz"]], ["Prüfung C P1200"])          # AMW-Läufe stehen in der AMW-Karte
        self.assertEqual(t["pakete"][f"A{a}"]["motor"], "sdk")

    def test_9_testzeilen_des_laufenden_laufs(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            aus = os.path.join(d, "L5352.txt")
            with open(aus, "w", encoding="utf-8") as f:
                f.write("Start\n" + "".join(f"[{i}/339] test_m{i} ok 1.0s (p1)\n" for i in range(1, 211)))
            lauf(self.con, self.pid, 5352, "Gesamtlauf Bündel 1.215.2 @6a1da87d", db.jetzt(), datei=aus)
            t = leitstand_amw.testlauf(self.con, self.pid)
        self.assertEqual((t["lauf"], t["n"], t["gesamt"]), (5352, 210, 339))
        self.assertEqual(len(t["zeilen"]), 12)
        self.assertEqual(t["zeilen"][-1], "[210/339] test_m210 ok 1.0s (p1)")

    def test_6_zahl_am_projektweg_zaehlt_die_freigaben(self):
        """Lead #39350: was bisher unter „Für dich“ stand (Freigaben, Abnahmen, Meilenstein-Starts), zählt am Menüpunkt Projektweg."""
        leer = {"spezifikationen": [], "plaene": [], "eigene": [{"id": 9}]}
        fd = {"eintraege": [{"art": "abnahme", "id": "M3", "ziel": {"sicht": "projektweg", "schritt": "abschluss", "nr": 3}},
                            {"art": "aufgabe", "id": "A9", "ziel": {"sicht": "aufgabe", "nr": 9}},           # schon als eigene gezählt: einmal
                            {"art": "pruefpunkt", "id": "A10", "ziel": {"sicht": "aufgabe", "nr": 10}},
                            {"art": "plan", "id": "M4", "start": {"bogen": 4}, "ziel": {"sicht": "projektweg", "schritt": "fein", "nr": 4}},
                            {"art": "start", "id": "M5", "ziel": {"sicht": "projektweg", "schritt": "fein", "nr": 5}},
                            {"art": "grob", "id": "M6", "ziel": {"sicht": "projektweg", "schritt": "grob", "ms": 6}},
                            {"art": "aenderung", "id": "TH7", "ziel": {"sicht": "projektweg", "schritt": "fein", "nr": 7}},
                            {"art": "frage", "id": "F1", "ziel": {"sicht": "fragen", "nr": 1}},              # Fragen zählen am Menüpunkt Fragen
                            {"art": "vorschlag", "id": "CC1", "ziel": {"sicht": "agent", "nr": "CC1"}}]}
        self.assertEqual(workbench._projektweg_zahl(self.con, self.pid, leer, [], fd), 7)
        with mock.patch("amw.fuer_dich.sammeln", return_value=dict(fd, zahl=9, fehler=[], geparkt=[], ueberarbeitet=[])):
            self.assertEqual(workbench.daten_start(self.con, self.pid)["zaehler"]["projektweg"], 7)   # dieselbe Zahl aus den Startdaten

    def test_5_texte_ohne_prosa(self):
        for sprache, ich in (("de", r"\b(ich|jetzt)\b"), ("en", r"\b(I|now)\b")):
            T = texte(sprache)
            for k, v in T.items():
                if k.startswith(("amw_s_", "amw_k_", "amw_mr_", "amw_gr_", "amw_takt", "lt_")):
                    self.assertIsNone(re.search(ich, v, re.I if sprache == "de" else 0), (sprache, k, v))
                    self.assertFalse(v.rstrip().endswith("."), (sprache, k, v))
            for weg in ("amw_s_takt", "amw_runden", "amw_mr_sekunde_txt", "amw_mr_aufsicht_txt", "amw_mr_zehn_txt", "amw_mr_faeden_txt",
                        "lst_fd_geparkt", "lt_mit_fenster", "lt_ohne_fenster", "lt_platz"):
                self.assertNotIn(weg, T, (sprache, weg))
            for k in ("lt_agenten", "lt_hintergrund", "lt_auftrag", "lt_sitzung"):
                self.assertNotIn("SDK", T[k])
                self.assertNotIn("-p", T[k])
        self.assertEqual(texte("de")["uk_fuer_dich"], "Fragen")
        self.assertEqual(texte("en")["uk_fuer_dich"], "Questions")
        self.assertEqual((texte("de")["lst_fd_oeffnen"], texte("en")["lst_fd_oeffnen"]), ("Öffnen ›", "Open ›"))   # A2677 (TH179 F5 Punkt 2)


SENDEN = "window.dispatchEvent(new CustomEvent('amw-strom', { detail: { art: '%s', pid: %d, daten: %s } })); true"


class Seite(Rundgang):
    def daten(self):
        kern.agent_neu(self.con, self.pid, "CC1")

    def strom(self, art, daten):
        self.tab.js(SENDEN % (art, self.pid, json.dumps(daten)))

    def zeile(self, art="limit_halt", zeit="2026-12-04T07:00:00Z", **w):
        return {"zeit": zeit, "gruppe": "waechter", "art": art, "w": w, "bezug": "", "schritt": False}

    def test_1_11_takt_zeile_baut_sich_auf(self):
        self.groesse("pc")
        self.oeffnen("start", FERTIG)
        self.tab.senden("Emulation.setEmulatedMedia", features=[{"name": "prefers-reduced-motion", "value": "reduce"}])   # Punkt 11
        self.assertEqual(self.tab.js("document.querySelectorAll('.ls-runden').length"), 0)                       # die 31 Kästchen sind weg
        z = ".ls-amw .ls-takt-zeile"
        self.assertEqual(self.tab.js(f"getComputedStyle(document.querySelector('{z}')).whiteSpace"), "nowrap")
        hoch = self.tab.js(f"document.querySelector('{z}').getBoundingClientRect().height")
        self.assertEqual(self.tab.js("[lsTaktAbstand(3), lsTaktAbstand(28), lsTaktAbstand(40), lsTaktAbstand(0)].map(Math.round)"), [1000, 893, 800, 0])
        self.strom("aufsicht_start", {"zeit": "2026-12-04T07:00:00Z", "nr": 7, "takt_s": 30})
        for i, art in enumerate(("limit_halt", "limit_weiter", "nachgeweckt")):
            self.strom("herzschlag", {"zeile": self.zeile(art, nr="4711", zeit=f"2026-12-04T07:00:0{i}Z")})
        self.strom("aufsicht_ende", {"zeit": "2026-12-04T07:00:01Z", "nr": 7, "taten": {str(self.pid): 3}})
        time.sleep(0.4)
        frueh = self.tab.js(f"document.querySelectorAll('{z} .ls-chip').length")
        self.assertEqual(frueh, 1)                                                      # baut sich auf, auch bei reduced-motion
        time.sleep(2.4)
        chips = self.tab.js(f"[...document.querySelectorAll('{z} .ls-chip')].map(c => [c.textContent, c.title])")
        # A2433 Punkt 1: je Runde EIN Chip – zweimal Wochenlimit ist ein Chip, sein Tooltip trägt beide Sätze
        self.assertEqual([c[0] for c in chips], ["Wochenlimit", "Nachwecken"])
        self.assertEqual(len(chips[0][1].split("\n")), 2, chips)
        self.assertTrue(all(" · " not in c[0] and c[1] and c[0] != c[1] for c in chips), chips)   # Runden-Name, ganzer Satz im Tooltip
        self.assertEqual(self.tab.js(f"document.querySelector('{z}').title"), "Wochenlimit, Nachwecken")   # Hover zeigt alle Namen
        rest = self.tab.js(f"document.querySelector('{z}').textContent").replace("Wochenlimit", "").replace("Nachwecken", "")
        self.assertEqual(re.sub(r"\d\d:\d\d:\d\d", "", rest).strip(), "")              # kein Zähler, kein Text (die Uhrzeit in Ortszeit)
        self.assertEqual(self.tab.js(f"document.querySelector('{z}').getBoundingClientRect().height"), hoch)
        # ohne Tat: die Chips bleiben stehen, bis neue kommen (A2433)
        self.strom("aufsicht_start", {"zeit": "2026-12-04T07:00:30Z", "nr": 8, "takt_s": 30})
        self.strom("aufsicht_ende", {"zeit": "2026-12-04T07:00:31Z", "nr": 8, "taten": {}})
        time.sleep(0.3)
        self.assertEqual(self.tab.js(f"[...document.querySelectorAll('{z} .ls-chip')].map(c => c.textContent)"), ["Wochenlimit", "Nachwecken"])
        self.tab.senden("Emulation.setEmulatedMedia", features=[])

    def test_1_volle_zeile_rutscht_nach_links(self):
        self.groesse("handy")
        self.oeffnen("start", FERTIG)
        arten = ["nachgeweckt", "verteilt", "angestossen", "zusammengesetzt", "freigabe", "ausgeliefert", "geteilt", "headless_start",
                 "entscheidung", "sprache", "pruefung_fertig", "vorschlag", "lead_aufgabe", "startklar", "gegenlesen", "waechter",
                 "limit_halt", "wackelt", "lauf_start", "weckruf", "faden"]
        viele = [self.zeile(a, nr=str(4700 + i)) for i, a in enumerate(arten)]                # A2433: je Runde ein Chip – viele Runden
        self.tab.js(f"zustand.lsTaktZeile = {{ zeit: '2026-12-04T07:00:01Z', zeilen: {json.dumps(viele)}, n: 40, gezeigt: 40 }}; lsTaktZeichnen(); true")
        time.sleep(1)
        x = self.tab.js("new DOMMatrix(getComputedStyle(document.querySelector('.ls-amw .ls-takt-band')).transform).m41")
        self.assertLess(x, 0)                                                           # nach links geschoben
        self.assertNotEqual(self.tab.js("getComputedStyle(document.querySelector('.ls-amw .ls-takt-chips')).maskImage"), "none")   # weich aus

    def test_a2677_zeile_fuer_dich_unter_den_warnungen(self):
        """TH179 F5 LEITSTAND Punkt 2: eine Zeile mit der Zahl wie am Menüpunkt und „Öffnen ›“ – bei 0 nichts; führt zu „Für dich“."""
        kern.frage_neu(self.con, self.pid, "TL", "entwickler", "Grenze heute auf 10 $?", [("A", "ja"), ("B", "nein")], empfehlung="A",
                       grund="Planer", pruefen=False)
        self.groesse("pc")
        self.oeffnen("start", FERTIG)
        n = int(self.tab.js("zustand.start.fragen_anzahl || 0"))                        # die Testdaten bringen schon Fragen mit
        self.assertGreater(n, 0)
        z = self.tab.js("[...document.querySelectorAll('#inhalt .ls-fuer-zeile')].map(e => e.textContent)")
        self.assertEqual(z, [f"Fragen{n}Öffnen ›"])
        self.assertEqual(self.tab.js("document.querySelector('nav a[data-sicht=fuerdich] .zahl').textContent"), str(n))   # wie am Menüpunkt
        reihe = self.tab.js("[...document.querySelector('#inhalt .ls-fuer-zeile').parentElement.parentElement.children].map(e => e.className)")
        self.assertLess(reihe.index("ls-warn-platz"), reihe.index("ls-fuer-platz"))     # unter den Warnungen, vor den Zahlen
        self.assertLess(reihe.index("ls-fuer-platz"), reihe.index("ls-zahlen-platz"))
        self.assertIsNone(self.tab.js("lsFuerZeile({ fragen_anzahl: 0 })"))
        self.tab.js("document.querySelector('#inhalt .ls-fuer-zeile a').click(); true")
        time.sleep(0.5)
        self.assertEqual(self.tab.js("zustand.sicht"), "fuerdich")

    def test_9_ohne_tat_der_laufende_test(self):
        self.groesse("pc")
        self.oeffnen("start", FERTIG)
        self.tab.js("zustand.lsAmw.a.test = { lauf: 5352, start_utc: new Date().toISOString(), n: 210, gesamt: 339 };"
                    " zustand.lsTaktZeile = { zeit: new Date().toISOString(), zeilen: [], n: 0, gezeigt: 0 }; lsTaktZeichnen(); true")
        self.assertIn("L5352 · Test 62 % · 210/339", self.tab.js("document.querySelector('.ls-amw .ls-takt-zeile').textContent"))

    def test_8_keine_takt_zeilen_in_den_schritten(self):
        self.groesse("pc")
        self.oeffnen("start", FERTIG)
        self.tab.js("document.querySelectorAll('.ls-amw .ls-schalter button')[1].click(); true")                  # Schritte
        vorher = self.tab.js("[...document.querySelectorAll('.ls-amw .ls-herz-liste li')].map(li => li.textContent)")
        self.strom("aufsicht_start", {"zeit": "2026-12-04T07:00:00Z", "nr": 9, "takt_s": 30})
        self.strom("aufsicht_ende", {"zeit": "2026-12-04T07:00:01Z", "nr": 9, "taten": {}})
        nachher = self.tab.js("[...document.querySelectorAll('.ls-amw .ls-herz-liste li')].map(li => li.textContent)")
        self.assertEqual(nachher, vorher)
        self.tab.js("zeige('start', true); true")
        time.sleep(3)
        self.assertEqual(self.tab.js("[...document.querySelectorAll('#inhalt .ls-amw .ls-herz-liste li')].map(li => li.textContent)"), vorher)

    def test_2_5_ein_einwand_in_der_einzahl(self):
        """Bilder L5510 (echte Daten): „TH180 F2 gegengelesen · 1 Einwände“ – bei einem Einwand die Einzahl, wie beim Weckruf."""
        self.groesse("pc")
        self.oeffnen("start", FERTIG)
        satz = "lsAmwSatz({ art: 'gegengelesen', w: { th: 180, f: 2, n: %d } })"
        self.assertEqual(self.tab.js(satz % 1), "TH180 F2 gegengelesen · 1 Einwand")
        self.assertEqual(self.tab.js(satz % 6), "TH180 F2 gegengelesen · 6 Einwände")

    def test_2_5_saetze_als_fakten(self):
        self.groesse("pc")
        self.oeffnen("start", FERTIG)
        arten = self.tab.js("Object.keys(TEXTE.de).filter(k => k.startsWith('amw_s_')).map(k => k.slice(6))")
        w = {"grund": "", "bereit": 5, "ab": 4, "h": 3.6, "v": "1.215.2", "n": 3, "liste": "A1, A2", "raus": "A2208", "lauf": 5348, "module": "test_x",
             "k": 2, "a": "A7", "platz": 1, "code": "E2", "p": 1219, "agent": "CC1", "was": "tor_stand", "nr": 4711, "ms": 18, "th": 179, "f": 2,
             "modell": "sonnet", "wer": "A2173", "bis": "2026-12-04T09:00:00Z", "modul": "test_y"}
        saetze = self.tab.js(f"{json.dumps(arten)}.map(a => lsAmwSatz({{ art: a, w: {json.dumps(w)} }}))")
        for s in saetze:
            self.assertIsNone(re.search(r"\b(ich|jetzt)\b", s, re.I), s)
            self.assertFalse(s.endswith("."), s)
        ang = self.tab.js(f"lsAmwSatz({{ art: 'angestossen', w: {json.dumps({'bereit': 5, 'ab': 4, 'h': 3.6})} }})")
        self.assertEqual(ang, "Bündel angestoßen · 5 bereit (ab 4) · 3,6 h seit Auslieferung")
        self.assertEqual(self.tab.js("lsAmwSatz({ art: 'angestossen', w: { wer: 'lead' } })"), "Bündel angestoßen · Auslöser: Lead")

    def test_3_9_maschinenraum_senkrecht_mit_testzeilen(self):
        self.groesse("pc")
        self.oeffnen("start", FERTIG)
        zeilen = [f"[{i}/339] test_m{i} ok 1.0s (p1)" for i in range(199, 211)]
        self.tab.js("const a = { ...zustand.lsAmw.a, bahnen: { sekunde: new Date().toISOString() }, "
                    f"test: {{ lauf: 5352, start_utc: new Date().toISOString(), n: 210, gesamt: 339, zeilen: {json.dumps(zeilen)} }} }};"
                    " lsMaschinenraum(a); true")
        b = self.tab.js("[...document.querySelectorAll('#ls-fenster .ls-bahn')].map(x => { const r = x.getBoundingClientRect(); return [r.left, r.top, r.height]; })")
        self.assertEqual(len(b), 4)
        self.assertEqual(len({round(x[0]) for x in b}), 1)                              # untereinander
        self.assertTrue(all(b[i + 1][1] >= b[i][1] + b[i][2] - 1 for i in range(3)), b)
        self.assertTrue(all(x[2] < 40 for x in b), b)                                   # je Bahn eine Zeile
        self.assertIn("[210/339] test_m210 ok", self.tab.js("document.querySelector('#ls-fenster .ls-mr-test').textContent"))
        f, log = self.tab.js("[document.querySelector('#ls-fenster .pjw-fenster').getBoundingClientRect().height,"
                             " document.querySelector('#ls-fenster .ls-mr-log').getBoundingClientRect().height]")
        self.assertGreater(log, f * 0.4)                                                # das Protokoll nimmt die übrige Höhe

    def kette(self, a):
        return self.tab.js(f"[...lsAmwKette({json.dumps(a)}).querySelectorAll('.ls-glied')].map(g => [g.className.replace('ls-glied', '').trim(), g.textContent, g.title])")

    def test_10_kette_nur_der_aktuelle_versuch(self):
        self.groesse("pc")
        self.oeffnen("start", FERTIG)
        self.tab.senden("Emulation.setEmulatedMedia", features=[{"name": "prefers-reduced-motion", "value": "reduce"}])
        anf = [{"schritt": "angestossen", "zeit": "2026-12-03T18:06:41Z"}, {"schritt": "zusammengesetzt", "version": "1.215.2", "aufgaben": [1, 2, 3], "zeit": "2026-12-03T18:07:19Z"}]
        alt = [{"lauf": 5348, "rc": 1, "laeuft": False}, {"lauf": 5349, "rc": 1, "laeuft": False}, {"lauf": 5350, "rc": 1, "laeuft": False}]
        test = {"lauf": 5352, "start_utc": "2026-12-03T19:06:38Z", "n": 254, "gesamt": 339}
        # läuft: Test mit Prozent und Versuch, alte Versuche im Tooltip, kein Teilen
        g = self.kette({"offen": True, "kette": anf, "test": test, "versuche": alt + [{"lauf": 5352, "rc": None, "laeuft": True}]})
        t = next(x for x in g if x[1].startswith("Test"))
        self.assertEqual((t[0], t[1]), ("jetzt", "Test 75 % · Versuch 4"))
        self.assertIn("L5348 rot · L5349 rot · L5350 rot", t[2])
        self.assertFalse(any("Teilen" in x[1] for x in g))
        self.assertEqual([x[0] for x in g[:2]], ["fertig", "fertig"])
        # rot + Teilen läuft: Test ✗, Teilen blinkt mit dem laufenden Teil-Lauf
        k = anf + [{"schritt": "gesamtlauf", "lauf": 5350, "rc": 1, "zeit": "2026-12-03T19:02:03Z"}, {"schritt": "teil", "zeit": "2026-12-03T19:02:42Z"}]
        g = self.kette({"offen": True, "kette": k, "test": test, "versuche": alt + [{"lauf": 5352, "rc": None, "laeuft": True}]})
        t, teil = next(x for x in g if "Test" in x[1]), next(x for x in g if "Teilen" in x[1])
        self.assertEqual((t[0], t[1]), ("rot", "✗ Test"))
        self.assertEqual(teil[0], "jetzt")
        self.assertIn("75 %", teil[1])
        # abgebrochen: ✗ ✗
        k2 = k + [{"schritt": "geteilt", "status": "unklar", "frei": [], "zeit": "2026-12-03T20:03:45Z"}, {"schritt": "abgebrochen", "zeit": "2026-12-03T20:03:46Z"}]
        g = self.kette({"offen": False, "kette": k2, "test": {"lauf": None}, "versuche": alt})
        self.assertEqual([x[0] for x in g if "Test" in x[1] or "Teilen" in x[1]], ["rot", "rot"])
        self.assertTrue(all(x[1].startswith("✗") for x in g if x[0] == "rot"))
        # alles grün: Live hh:mm
        k3 = anf + [{"schritt": "gesamtlauf", "lauf": 5354, "rc": 0, "zeit": "2026-12-03T20:58:09Z"}, {"schritt": "freigabe", "zeit": "2026-12-03T20:58:09Z"},
                    {"schritt": "ausgeliefert", "version": "1.215.2", "zeit": "2026-12-03T20:58:39Z"}]
        g = self.kette({"offen": False, "kette": k3, "test": {"lauf": None}, "versuche": [{"lauf": 5354, "rc": 0, "laeuft": False}],
                        "wartet": {"zeit": "2026-12-03T20:00:00Z", "bereit": 1, "n": 4}})
        self.assertTrue(all(x[0] == "fertig" and x[1].startswith("✓") for x in g), g)
        self.assertRegex(g[-1][1], r"Live \d\d:\d\d")
        # A2456 (A2433 Punkt 5/6): wartet – „Sammelt · k Pakete · fehlen f · Bündel 02:00“, Tooltip ✓/fehlen/spätestens; blinkt nicht
        w = {"zeit": "2026-12-03T21:10:00Z", "bereit": 2, "n": 3, "pakete": [1, 2], "fehlen": [3], "wann": "live", "nacht": "02:00", "volltest_min": 50}
        g = self.kette({"offen": False, "kette": k3, "test": {"lauf": None}, "versuche": [], "wartet": w})
        self.assertEqual(g[0], ["sammelt", "Sammelt · 2 Pakete · fehlen 1 · live, sobald grün", "✓ A1 ✓ A2 · fehlen A3"])
        self.assertTrue(all(x[0] == "" for x in g[1:]), g)
        s = {"zeit": "2026-12-03T21:10:00Z", "bereit": 1, "n": 1, "pakete": [1], "fehlen": [], "wann": "live", "volltest_min": 1}
        g = self.kette({"offen": False, "kette": k3, "test": {"lauf": None}, "versuche": [], "wartet": s})
        self.assertEqual(g[0][:2], ["sammelt", "Sammelt · 1 Paket · live, sobald grün"])
        fix = [{"schritt": "angestossen", "art": "fix", "fix": [5], "zeit": "2026-12-03T21:20:00Z"}]
        g = self.kette({"offen": True, "kette": fix, "test": {"lauf": None}, "versuche": []})
        self.assertEqual(g[0][:2], ["fertig", "✓ Fix A5 · startet"])
        self.tab.js(f"document.querySelector('.ls-amw .ls-kette').replaceWith(lsAmwKette({json.dumps({'offen': False, 'kette': k3, 'versuche': [], 'test': {'lauf': None}, 'wartet': w})})); true")
        self.assertEqual(self.tab.js("getComputedStyle(document.querySelector('.ls-amw .ls-glied.sammelt'), '::before').animationName"), "none")
        # der Blinkpunkt läuft auch bei reduced-motion (1 s an, 1 s aus) – nur bei echter Arbeit
        self.tab.js(f"document.querySelector('.ls-amw .ls-kette').replaceWith(lsAmwKette({json.dumps({'offen': True, 'kette': anf, 'test': test, 'versuche': [{'lauf': 5352, 'rc': None, 'laeuft': True}]})})); true")
        an = self.tab.js("(s => [s.animationName, s.animationDuration])(getComputedStyle(document.querySelector('.ls-amw .ls-glied.jetzt'), '::before'))")
        self.assertNotEqual(an[0], "none")
        self.assertEqual(an[1], "2s")
        self.tab.senden("Emulation.setEmulatedMedia", features=[])

    def test_4_team_agenten_und_hintergrund(self):
        self.groesse("pc")
        self.oeffnen("start", FERTIG)
        ag = [{"kennung": "CCamwSDK", "arbeitsweise": "terminal", "zustand": "aktiv", "ereignis": "frei"},
              {"kennung": "TL", "arbeitsweise": "chat", "chat": 1, "soll": "an", "zustand": None}]
        x = {"agenten": ag, "halt": False, "wartend": [],
             "plaetze": [{"nr": 1, "belegt": True, "nummer": "A2376", "zustand": "laeuft"}, {"nr": 2, "belegt": True, "nummer": "A2343", "zustand": "unklar"}],
             "team": {"laeufe": [], "kurz": [], "ruhe_min": 15, "pakete": {"A2376": {"bezug": "M23 › TH163 › A2376", "motor": "cli"},
                                                                          "A2343": {"bezug": "M24 › TH177 › A2343", "motor": "sdk"}}}}
        g = self.tab.js(f"lsTeamZeilen({json.dumps(x)}).map(([n, z]) => [n, z.map(e => [...e.children].map(c => c.textContent.trim()))])")
        self.assertEqual([n for n, _ in g], ["Agenten", "Im Hintergrund · 2 · Headless 2/2"])
        self.assertEqual([z[1] for z in g[0][1]], ["CCamwSDK", "TL"])                  # nach Arbeitsweise, nicht nach dem Namen
        h = {z[1]: z for z in g[1][1]}
        self.assertEqual(h["Auftrag A2376"][2], "baut")
        self.assertIn("M23 › TH163 › A2376", h["Auftrag A2376"][3])
        self.assertEqual(h["Sitzung A2343"][2], "fragt nach")
        x["plaetze"] = [{"nr": 1, "belegt": False, "grund": "gesperrt", "art": "pause", "frei_ab_utc": "2026-12-04T20:00:00Z"},
                        {"nr": 2, "belegt": False, "grund": "gesperrt", "art": "pause", "frei_ab_utc": "2026-12-04T20:00:00Z"}]
        g = self.tab.js(f"lsTeamZeilen({json.dumps(x)}).map(([n, z]) => [n, z.length])")
        self.assertRegex(g[1][0], r"^Im Hintergrund · 0 · Headless 0/2 · gesperrt bis \d\d:\d\d$")
        self.assertEqual(g[1][1], 0)                                                    # ohne Arbeit keine Zeile
        txt = self.tab.js("document.querySelector('.ls-team').textContent")
        self.assertNotIn("Platz", txt)
        self.assertNotIn(" -p", txt)

    def test_1_chips_nur_aus_diesem_takt(self):
        """P1246 Fund 1: die Takt-Zeile zeigt nur Schritte des laufenden Takts – eine ältere Zeile (vor dem Start der Aufsicht) ist kein Chip."""
        self.groesse("pc")
        self.oeffnen("start", FERTIG)
        z = ".ls-amw .ls-takt-zeile"
        self.strom("aufsicht_start", {"zeit": "2026-12-04T07:00:00Z", "nr": 9, "takt_s": 30})
        self.strom("herzschlag", {"zeile": self.zeile("limit_halt", zeit="2026-12-04T06:35:00Z")})          # alt: nicht dieser Takt
        self.strom("herzschlag", {"zeile": self.zeile("nachgeweckt", nr="4711", zeit="2026-12-04T07:00:02Z")})
        self.strom("aufsicht_ende", {"zeit": "2026-12-04T07:00:03Z", "nr": 9, "taten": {str(self.pid): 1}})
        time.sleep(2.5)
        chips = self.tab.js(f"[...document.querySelectorAll('{z} .ls-chip')].map(c => c.title)")
        self.assertEqual(len(chips), 1, chips)
        self.assertNotIn("Wochenlimit", chips[0])

    def test_4_team_ohne_pfad_keine_leerzeile(self):
        """P1246 Fund 2: ohne Pfad steht „Gedächtnis“ direkt unter dem Zustand (feste Zeilenhöhe bleibt, Regel 10)."""
        self.groesse("pc")
        self.oeffnen("start", FERTIG)
        x = {"halt": False, "wartend": [], "team": {"laeufe": [], "pakete": {"A7": {"bezug": "M1 › – › A7", "status": "laeuft"}}, "ruhe_min": 15}}
        lage = self.tab.js(f"""(() => {{ const x = {json.dumps(x)};
            const ohne = lsTeamZeilen(lsTeamDaten({{ agenten: [{{ kennung: 'CC9', zustand: 'aktiv', soll: 'an', ereignis: 'frei', kontext_prozent: 40 }}] }}, null, null))[0][1][0];
            const box = document.querySelector('#team'); box.append(ohne);
            const r = s => ohne.querySelector(s).getBoundingClientRect();
            const aus = [r('.st').bottom, r('.neben').top, getComputedStyle(ohne.querySelector('.bz')).display, ohne.getBoundingClientRect().height];
            ohne.remove(); return aus; }})()""")
        self.assertLess(abs(lage[1] - lage[0]), 4, lage)                                # Gedächtnis gleich unter dem Zustand
        self.assertEqual(lage[2], "none")
        hoch = self.tab.js("[...document.querySelectorAll('#team .ls-agent')].map(a => Math.round(a.getBoundingClientRect().height))")
        self.assertEqual(len(set(hoch)), 1, hoch)                                        # alle Zeilen gleich hoch

    def test_6_menue_fragen_mit_zahl(self):
        self.groesse("pc")
        self.oeffnen("start", FERTIG)
        n = int(self.tab.js("zustand.start.fragen_anzahl || 0"))                        # A2677: die Zeile steht wieder da, bei 0 nicht
        self.assertEqual(self.tab.js("document.querySelectorAll('#inhalt .ls-fuer-zeile').length"), 1 if n else 0)
        m = "nav a[data-sicht=fuerdich]"
        self.assertEqual(self.tab.js(f"document.querySelector('{m} [data-t]').textContent.trim()"), "Fragen")   # vor dem Wort steht das Zeichen
        z = f"{m} .zahl"
        n0 = int(self.tab.js("zustand.start.fragen_anzahl || 0"))                       # die Testdaten bringen schon Fragen mit
        self.assertEqual(self.tab.js(f"document.querySelector('{z}').textContent"), str(n0) if n0 else "")
        self.assertEqual(self.tab.js(f"(e => {{ const alt = e.textContent; e.textContent = ''; const b = e.getBoundingClientRect().width; e.textContent = alt; return b; }})(document.querySelector('{z}'))"), 0)   # bei 0 kein Kreis
        with db.schreiben(self.con):
            db.einfuegen(self.con, "frage", projekt_id=self.pid, an="entwickler", von="CC1", zeit_utc=db.jetzt(), kurz="Welche Farbe?")
        self.oeffnen("start", FERTIG)
        self.warten(f"document.querySelector('{z}').textContent === '{n0 + 1}'")
        r = self.tab.js(f"(e => [e.getBoundingClientRect().width, e.getBoundingClientRect().height, getComputedStyle(e).borderRadius])(document.querySelector('{z}'))")
        self.assertAlmostEqual(r[0], r[1], delta=2)                                     # ein Kreis
        self.oeffnen("fuerdich", "document.querySelector('#inhalt h1, #inhalt .seitenkopf h2')")
        self.assertIn("Fragen", self.tab.js("document.querySelector('#inhalt h1, #inhalt .seitenkopf h2').textContent"))

    def test_12_ungeplant_ohne_chat_agenten_mit_namen(self):
        """TL #39446: Chat-Agent aktiv, Soll aus → kein Signal; ein Terminal-Agent → „CCglass läuft ungeplant“, Klick öffnet ihn."""
        self.groesse("pc")
        g = kern.agent_neu(self.con, self.pid, "TLchat", arbeitsweise="chat")
        with db.schreiben(self.con):
            self.con.execute("UPDATE agent SET soll = 'aus' WHERE id = ?", (g,))
            db.einfuegen(self.con, "sitzung", agent_id=g, gestartet_utc=db.jetzt(), letzter_puls_utc=db.jetzt(), zustand="aktiv")
        self.oeffnen("start", FERTIG)
        self.assertTrue(self.tab.js("zustand.start.agenten.some(a => a.kennung === 'TLchat' && a.zustand === 'aktiv' && a.soll !== 'an')"))
        self.assertNotIn("ungeplant", self.tab.js("document.querySelector('#signale').textContent"))
        self.assertNotIn("außerplanmäßig", self.tab.js("document.querySelector('#signale').textContent"))
        a = [{"kennung": "TLchat", "chat": 1, "arbeitsweise": "chat", "soll": "aus", "zustand": "aktiv"},
             {"kennung": "CCglass", "chat": 0, "arbeitsweise": "terminal", "soll": "aus", "zustand": "aktiv"},
             {"kennung": "CC2", "chat": 0, "arbeitsweise": "terminal", "soll": "an", "zustand": "aktiv"}]
        r = self.tab.js(f"""(() => {{ const offen = []; const alt = agentDialog; agentDialog = k => offen.push(k);
            const s = kopfUngeplant({json.dumps(a)}); s.forEach(x => x.click()); agentDialog = alt;
            return [s.map(x => [x.textContent, x.classList.contains('knopflich')]), offen]; }})()""")
        self.assertEqual(r, [[["CCglass läuft ungeplant", True]], ["CCglass"]])
        drei = [dict(a[1], kennung=k) for k in ("CCa", "CCb", "CCc")]
        self.assertEqual(self.tab.js(f"kopfUngeplant({json.dumps(drei)}).map(x => [x.textContent, x.title])"), [["3 laufen ungeplant", "CCa, CCb, CCc"]])

    def test_13_seit_du_weg_warst_aus_dem_letzten_besuch(self):
        """TL #39640 (Marcel 21:46: „vor 29 Tagen“ trotz täglicher Besuche): das Band liest denselben Schlüssel, den es schreibt
        (ablage, je Projekt) – ein alter Wert unter dem Schlüssel ohne Projekt zählt nicht; „Ausblenden“ gilt für diesen Besuch."""
        self.groesse("pc")
        self.oeffnen("start", FERTIG)
        vor40 = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - 40 * 60))
        vor29t = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - 29 * 86400))
        self.tab.js(f"sessionStorage.clear(); sessionStorage.setItem('amw-seit', '{vor29t}'); localStorage.setItem(ablage('amw-besuch'), '{vor40}'); true")
        self.oeffnen("start", f"({FERTIG}) && document.querySelector('.band-seit')")
        soll = self.tab.js(f"t('seit_titel', {{ x: seit('{vor40}') }})")
        self.assertEqual(self.tab.js("document.querySelector('.band-seit b').textContent"), soll)          # 40 min, nicht 29 Tage
        self.tab.js("[...document.querySelectorAll('.band-seit button')].at(-1).click(); true")
        self.assertEqual(self.tab.js("sessionStorage.getItem(ablage('amw-seit'))"), "")
        self.oeffnen("start", FERTIG)
        time.sleep(1)
        self.assertFalse(self.tab.js("!!document.querySelector('.band-seit')"))                         # ausgeblendet bleibt ausgeblendet

    def test_6_seite_fragen_nur_f_fragen(self):
        self.groesse("pc")
        self.oeffnen("fuerdich", "document.querySelector('#inhalt h1')")
        e = [{"art": "frage", "id": "F7", "titel": "Welche Farbe?", "seit_utc": "2026-12-04T07:00:00Z", "ziel": {"sicht": "fragen", "nr": 7}},
             {"art": "abnahme", "id": "M3", "titel": "Laden", "ziel": {"sicht": "projektweg", "schritt": "abschluss", "nr": 3}},
             {"art": "aufgabe", "id": "A9", "titel": "Knopf", "ziel": {"sicht": "aufgabe", "nr": 9}},
             {"art": "plan", "id": "M4", "titel": "Plan", "start": {"bogen": 4, "pakete": 2}, "was": "starten", "ziel": {"sicht": "projektweg", "schritt": "fein", "nr": 4}}]
        d = {"fuer_dich": {"eintraege": e, "zahl": 4, "fehler": [], "geparkt": [{"art": "aufgabe", "id": "A11", "titel": "geparkt"}]},
             "zur_abnahme": [{"id": 3, "nr": 3, "titel": "Laden"}], "aufgaben_zur_abnahme": [{"id": 9, "titel": "Knopf", "grund_art": "kleinprobe", "offen": []}]}
        ids = self.tab.js(f"[...uebersichtKarten({json.dumps(d)}).querySelectorAll('[data-id]')].map(z => z.dataset.id)")
        self.assertEqual(ids, ["F7"])                                                   # nur Fragen; die Freigaben stehen an ihrer Stelle
        knoepfe = self.tab.js(f"uebersichtKarten({json.dumps(d)}).querySelectorAll('button.ue-knopf').length")
        self.assertEqual(knoepfe, 0)                                                    # keine Freigabe-Knöpfe auf der Seite
        self.tab.js(f"zustand.start = {{ ...zustand.start, ...{json.dumps({k: d[k] for k in ('zur_abnahme', 'aufgaben_zur_abnahme')})} }}; true")
        self.assertEqual(self.tab.js("pwAbschluss({ abschluss: [], laufende: [] }).filter(x => x.matches?.('.ab-zeile')).length"), 0)   # A2679: kein zweiter Knopf – das Abschluss-Ja gilt


if __name__ == "__main__":
    unittest.main()
