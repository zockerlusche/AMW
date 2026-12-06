"""A2433 Punkt 2 und 3 (B2992, Mockup D2931; Marcel 05.12., TL #40288): Team und Pakete in Klartext.
2. Team: je Agent EINE Zeile mit der Tätigkeit in Klartext (Testlauf läuft · programmiert · wartet auf Test · frei · im Chat); darunter
   M › TH › A; darunter der Pakettitel einzeilig mit „…“. Kein „Platz x von y“, keine L-Nummer.
3. Pakete · Als nächstes: der Agent vor Nummer und Satz; rechts der Stand in Klartext („wartet auf Prüfung“, „nach A2408“,
   „nächster freier Agent“) – nie interne Schlüssel wie „stapel:buendel“, „pruefung:P1292“ oder „L5645“."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import json
import re
import unittest

from amw import db, kern, leitstand_amw, planung
from tests.rundgang import Rundgang
from tests.test_leitstand_team import FERTIG

INTERN = re.compile(r"\bL\d+\b|\bP\d+\b|stapel:|pruefung:|Monitor:|Platz \d")


class Team(Rundgang):
    def daten(self):
        kern.agent_neu(self.con, self.pid, "CC1")
        b = planung.bogen_neu(self.con, self.pid, "TL", "Laden", ziel="Z", abnahme="Vorführung")
        planung.bogen_status(self.con, self.pid, "TL", b, "aktiv")
        self.a = planung.schritt_setzen(self.con, self.pid, "TL", titel="Einstellungen › Agenten: Rufname je Agent und Rolle als Auswahl, mit Co-Dev und "
                                        "einem sehr langen Rest, der nicht mehr in eine Zeile passt", groesse="S", art="mechanisch", bogen_id=b, agent="CC1")
        with db.schreiben(self.con):
            self.con.execute("UPDATE aufgabe SET status = 'laeuft' WHERE id = ?", (self.a,))

    def status(self, agent, team=None, wartend=None):
        x = {"halt": False, "wartend": wartend or [], "team": dict({"laeufe": [], "pakete": {}, "ruhe_min": 15}, **(team or {}))}
        return self.tab.js(f"lsTeamStatus({json.dumps(dict({'kennung': 'CC1', 'zustand': 'aktiv'}, **agent))}, {json.dumps(x)})")

    def test_taetigkeit_in_klartext_ohne_platz_und_l_nummer(self):
        self.groesse("pc")
        self.oeffnen("start", FERTIG)
        faelle = [
            ({"taetigkeit": "L9 Tests"}, {"laeufe": [{"id": 9, "status": "laeuft", "aufgabe": 12}]}, None, "Testlauf läuft"),
            ({"taetigkeit": "L8 Tests"}, {"laeufe": [{"id": 8, "status": "angemeldet", "aufgabe": 12}]}, [{"id": 8, "platz": 4}], "wartet auf Test"),
            ({"gerade_aufgabe": 12, "ereignis": "arbeitet", "gerade": "L5741 ausgewertet, Fix für A12"}, {}, None, "programmiert"),
            ({"ereignis": "frei"}, {}, None, "frei"),
            ({"arbeitsweise": "chat"}, {}, None, "im Chat"),
            ({"gerade_aufgabe": 12}, {"pakete": {"A12": {"status": "wartet", "worauf": ["L5645", "pruefung:P1292"]}}}, None, "wartet auf Test, Prüfung"),
            ({"wartet_auf": ["stapel:buendel", "Entwickler", "CCamwTL"]}, {}, None, "wartet auf Bündel, dich, CCamwTL"),
        ]
        for agent, team, wartend, soll in faelle:
            with self.subTest(soll=soll):
                st = self.status(agent, team, wartend)
                self.assertEqual(st["s"], soll)
                self.assertNotRegex(" ".join(str(v) for k, v in st.items() if k in ("s", "neben")), INTERN)
        self.assertEqual(self.tab.js("lsWorauf(['F12', 'Monitor:Platte', 'A2408', 'A2408'])"), "Frage, Platte, A2408")

    def test_drei_zeilen_mit_pakettitel(self):
        self.groesse("pc")
        self.oeffnen("start", FERTIG)
        pk = leitstand_amw.team(self.con, self.pid, lambda *a, **k: "")["pakete"][f"A{self.a}"]   # die Daten tragen den Titel
        self.assertEqual(pk["titel"][:20], "Einstellungen › Agen")
        x = {"agenten": [{"kennung": "CC1", "zustand": "aktiv", "ereignis": "arbeitet", "gerade_aufgabe": self.a, "kontext_prozent": 40}],
             "plaetze": [], "halt": False, "wartend": [],
             "team": {"laeufe": [], "kurz": [], "ruhe_min": 15,
                      "pakete": {f"A{self.a}": {"bezug": f"M1 › TH1 › A{self.a}", "titel": "Einstellungen › Agenten: Rufname je Agent und Rolle als "
                                                "Auswahl, mit Co-Dev und einem sehr langen Rest, der nicht mehr in eine Zeile passt", "status": "laeuft"}}}}
        self.tab.js(f"(s => {{ s.style.width = '420px'; document.body.append(s); }})(lsTeam({json.dumps(x)}, 500)); true")   # so breit wie die Team-Spalte
        z = "document.querySelector('body > .ls-team [data-k=CC1]')"
        teile = self.tab.js(f"['.st', '.bz', '.neben'].map(s => {z}.querySelector(s).textContent)")
        self.assertEqual(teile[0], "programmiert")
        self.assertEqual(teile[1], f"M1 › TH1 › A{self.a}")
        self.assertTrue(teile[2].startswith("Einstellungen › Agenten"), teile)
        self.assertTrue(self.tab.js(f"(n => n.scrollWidth > n.clientWidth && getComputedStyle(n).textOverflow === 'ellipsis')({z}.querySelector('.neben'))"))
        self.assertIn("Gedächtnis 40 %", self.tab.js(f"{z}.querySelector('.neben').title"))
        self.assertNotRegex(self.tab.js(f"{z}.innerText"), INTERN)


class Pakete(Rundgang):
    def daten(self):
        kern.agent_neu(self.con, self.pid, "CC1")

    def zustand(self, p, a=None):
        return self.tab.js(f"lsPaketZustand({json.dumps(dict({'nummer': 'A12'}, **p))}, {json.dumps(a or {})})")

    def test_stand_in_klartext(self):
        self.groesse("pc")
        self.oeffnen("start", FERTIG)
        self.assertEqual(self.zustand({"wartet_grund": "A2408"}), "nach A2408")
        self.assertEqual(self.zustand({"wartet_grund": "P1292"}), "wartet auf Prüfung")
        self.assertEqual(self.zustand({"wartet_grund": "stapel:buendel"}), "wartet auf Bündel")
        self.assertEqual(self.zustand({"wartet_grund": "L5645"}), "wartet auf Test")
        self.assertEqual(self.zustand({}), "nächster freier Agent")
        self.assertEqual(self.zustand({"wer": "Headless"}), "nächster freier Agent")
        self.assertEqual(self.zustand({"wer": "CC1"}), "wartet auf CC1")
        self.assertEqual(self.zustand({}, {"team": {"laeufe": [{"id": 5, "aufgabe": 12, "status": "laeuft"}]}}), "Testlauf läuft")

    def test_test_schlange_zuerst_in_reihenfolge_der_lauf_schlange(self):
        """CCamwTL #40858: die Lauf-Schlange – der laufende ist „Test als 1.“, dann die angemeldeten nach ihrem Platz; danach die übrigen."""
        self.groesse("pc")
        self.oeffnen("start", FERTIG)
        l = {"als_naechstes": [{"pakete": [{"nummer": "A20", "titel": "Ohne Lauf", "wer": "CC1"},
                                           {"nummer": "A11", "titel": "Zweiter in der Schlange", "wer": "CC2"}]}],
             "zuletzt": [],
             "amw": {"team": {"laeufe": [{"id": 41, "agent": "CC2", "aufgabe": 11, "status": "angemeldet"},
                                         {"id": 40, "agent": "CC3", "aufgabe": 12, "status": "angemeldet"},
                                         {"id": 39, "agent": "CC1", "aufgabe": 10, "status": "laeuft"},
                                         {"id": 38, "agent": "AMW", "aufgabe": None, "status": "laeuft", "gesamt": True}],
                              "pakete": {"A10": {"titel": "Läuft gerade"}, "A12": {"titel": "Erster in der Schlange"}}}}}
        wartend = [{"id": 40, "platz": 2}, {"id": 41, "platz": 5}]
        self.tab.js(f"document.body.append(lsPakete({json.dumps(l)}, {json.dumps(wartend)})); true")
        zeilen = self.tab.js("[...document.querySelectorAll('body > .ls-pakete .ls-pk')].map(z => [z.dataset.nr, z.querySelector('.wer').textContent,"
                             " z.querySelector('.r').textContent])")
        self.assertEqual(zeilen, [["A10", "CC1", "Test als 1."], ["A12", "CC3", "Test als 2."], ["A11", "CC2", "Test als 3."],
                                  ["A20", "CC1", "wartet auf CC1"]])


if __name__ == "__main__":
    unittest.main()
