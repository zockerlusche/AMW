"""A2571 (Marcel 19:27, Bild Leitstand 1.235.x): „Das Team 13“ = 6 Agenten + 2 Headless + 2 Prüfungen + Planer + 2 Kostenzeilen
(Planer 1,07/5 $, Gegenleser 1,38 $) – Marcel dachte, es laufen viele Headless. Jetzt: (1) die Zahl am Team zählt nur die Agenten;
(2) „Im Hintergrund“ hat eine eigene Zahl (Headless-Aufträge, Prüfungen, Planer – was gerade läuft), die belegten Plätze stehen
dahinter; (3) die Kostenzeilen (Planer heute, Gegenleser heute) zählen nirgends mit; (4) ein p-Paket in der Test-Schlange („Pakete“)
zeigt „Headless“ – nicht den Lead, unter dessen Kennung die AMW seine Prüfung C startet (L6275 „Prüfung C A2560“ von CCamwTL)."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import json

from amw import arbeitspaket, db, leitstand_amw, planung
from tests.rundgang import Rundgang

FERTIG = "document.querySelector('.ls-team:not(.platz) #team') && document.querySelector('.ls-pakete:not(.platz)')"
AG = [{"kennung": k, "arbeitsweise": "terminal", "zustand": "aktiv", "ereignis": "frei"} for k in ("CC1", "CC2", "CC3")]
X = {"agenten": AG, "halt": False, "wartend": [],
     "plaetze": [{"nr": 1, "belegt": True, "nummer": "A2560", "zustand": "laeuft"}, {"nr": 2, "belegt": True, "nummer": "A2557", "zustand": "laeuft"}],
     "team": {"laeufe": [], "ruhe_min": 15, "pakete": {"A2560": {"bezug": "M28 › A2560", "motor": "cli"}, "A2557": {"bezug": "M28 › A2557", "motor": "cli"}},
              "kurz": [{"id": 1, "was": "Prüfung C A2560", "start_utc": "2026-12-06T18:24:00Z", "bezug": ""},
                       {"id": 2, "was": "Planer TH180", "start_utc": "2026-12-06T18:20:00Z", "bezug": ""}],
              "planer": {"heute_usd": 1.07, "grenze": 5, "erreicht": False}, "gegenleser": 1.38}}


class Team(Rundgang):
    def test_zahlen(self):
        self.groesse("pc")
        self.oeffnen("start", FERTIG)
        n = self.tab.js(f"lsTeam({json.dumps(X)}).querySelector('.ls-lbl b').textContent")
        self.assertEqual(n, "3")                                                       # nur die Agenten (vorher 3 + 2 + 2 + 2 = 9)
        g = self.tab.js(f"lsTeamZeilen({json.dumps(X)}).map(([n, z]) => [n, z.length])")
        self.assertEqual(g[1][0], "Im Hintergrund · 4 · 2 von 2 Headless-Plätzen belegt")   # 2 Aufträge, Prüfung, Planer – ohne Kosten
        self.assertEqual(g[1][1], 6)                                                   # die Kostenzeilen stehen weiter da, zählen nur nicht

    def test_ohne_plaetze_und_ohne_arbeit(self):
        self.groesse("pc")
        self.oeffnen("start", FERTIG)
        x = {**X, "plaetze": [], "team": {**X["team"], "kurz": [], "planer": None, "gegenleser": None}}
        g = self.tab.js(f"lsTeamZeilen({json.dumps(x)}).map(([n, z]) => [n, z.length])")
        self.assertEqual([n for n, _ in g], ["Agenten"])                              # wie bisher: ohne Plätze und Arbeit keine Gruppe
        x = {**X, "plaetze": [], "team": {**X["team"], "kurz": [], "planer": None}}
        g = self.tab.js(f"lsTeamZeilen({json.dumps(x)}).map(([n, z]) => [n, z.length])")
        self.assertEqual(g[1], ["Im Hintergrund · 0", 1])                             # nur die Kostenzeile: zählt nicht

    def test_p_paket_in_der_test_schlange_headless(self):
        self.groesse("pc")
        self.oeffnen("start", FERTIG)
        a = {"team": {"laeufe": [{"id": 6275, "agent": "TL", "aufgabe": 2560, "status": "laeuft", "gesamt": False},
                                 {"id": 6280, "agent": "CC1", "aufgabe": 2561, "status": "angemeldet", "gesamt": False}],
                      "pakete": {"A2560": {"titel": "Headless-Paket", "p": True}, "A2561": {"titel": "Fenster-Paket", "p": False}}}}
        l = {"amw": a, "als_naechstes": [], "heute": {"fertig": []}}
        wer = self.tab.js(f"[...lsPakete({json.dumps(l)}, []).querySelectorAll('.ls-pk')].map(z => [z.dataset.nr, z.querySelector('.wer').textContent])")
        self.assertEqual(wer, [["A2560", "Headless"], ["A2561", "CC1"]])


class Daten(Rundgang):
    def test_team_pakete_kennen_p(self):
        con, pid = self.con, self.pid
        p = planung.schritt_setzen(con, pid, "TL", titel="Headless-Paket", groesse="S", art="mechanisch")
        arbeitspaket.setzen(con, pid, "TL", p, art="p", modell="sonnet")
        f = planung.schritt_setzen(con, pid, "TL", titel="Fenster-Paket", groesse="S", art="oberflaeche", agent="CC1")
        with db.schreiben(con):
            con.execute("UPDATE aufgabe SET status = 'wartet' WHERE id IN (?, ?)", (p, f))
        t = leitstand_amw.team(con, pid, lambda aid=None, thema=None: f"A{aid}")
        self.assertIs(t["pakete"][f"A{p}"]["p"], True)
        self.assertIs(t["pakete"][f"A{f}"]["p"], False)


if __name__ == "__main__":
    import unittest
    unittest.main()
