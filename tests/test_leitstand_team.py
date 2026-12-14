"""A2373 (Leitstand neu 3/4, Mockup D2646 Fassung 6 Variante B, Marcel B2954, B2907): das Team in EINEM Rahmen neben der AMW-Karte –
mit Fenster, ohne Fenster, belegte Plätze, Arbeiter der AMW; je Zeile ein Fakten-Status (A2433: programmiert · wartet auf Test · Testlauf läuft,
ohne Platz und L-Nummer · wartet auf die AMW · pausiert · still seit … · frei) mit Bezug. Auflage B2954: AMW und Team gleich hoch; wächst das Team,
wächst die AMW mit (mehr Herzschlag-Zeilen). Test zuerst: Status je Fall, Höhe AMW = Höhe Team bei 3 und bei 9 Agenten."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import json
import unittest

from amw import db, kern
from tests.rundgang import Rundgang

FERTIG = "document.querySelector('.ls-team:not(.platz) #team') && document.querySelector('.ls-amw:not(.platz) .ls-herz-liste')"
MIN = 60000
# Fälle: (Agent, Zusatz zum Team, erwarteter Status) – Zeiten relativ zu jetzt (Minuten)
FAELLE = [
    ({"zustand": "beendet"}, {}, "aus"),
    ({"zustand": "beendet", "arbeitsweise": "chat"}, {}, "im Chat"),                       # A2385 (W2563 Punkt 3): keine Sitzung erwartet
    ({"zustand": "aktiv"}, {"halt": True}, "pausiert"),
    ({"zustand": "aktiv", "aktiv_seit": -30, "in_arbeit": 12}, {}, "still seit 30 min"),
    ({"zustand": "aktiv", "aktiv_seit": -30}, {}, "frei"),                                 # A2385 (Punkt 2): still nur mit Paket in Arbeit
    ({"zustand": "aktiv", "taetigkeit": "L7 Gesamtlauf", "ereignis": "frei"}, {"laeufe": [{"id": 7, "status": "laeuft", "gesamt": True}]}, "frei"),
    ({"zustand": "aktiv", "taetigkeit": "L8 Seitentests"}, {"laeufe": [{"id": 8, "status": "angemeldet", "aufgabe": 12}],
                                                           "wartend": [{"id": 5}, {"id": 8, "platz": 2}, {"id": 9}]}, "wartet auf Test"),
    ({"zustand": "aktiv", "taetigkeit": "L9 Tests"}, {"laeufe": [{"id": 9, "status": "laeuft", "aufgabe": 12}]}, "Testlauf läuft"),
    ({"zustand": "aktiv", "gerade_aufgabe": 12}, {"pakete": {"A12": {"status": "wartet", "buendel": True}}}, "frei"),   # A2516: kein „wartet auf Bündel“ – die Stufe sagt der Chip
    ({"zustand": "aktiv", "gerade_aufgabe": 12, "ereignis": "arbeitet"}, {}, "programmiert"),
    ({"zustand": "aktiv", "gerade_aufgabe": 12, "ereignis": "frei"}, {"pakete": {"A12": {"status": "laeuft"}}}, "frei, A12 noch offen"),
    ({"zustand": "aktiv", "arbeitsweise": "chat"}, {}, "im Chat"),
    ({"zustand": "aktiv", "ereignis": "frei"}, {}, "frei"),
]


class Team(Rundgang):
    AGENTEN = 2                                       # dazu der Lead: 3

    def daten(self):
        for i in range(self.AGENTEN):
            kern.agent_neu(self.con, self.pid, f"CC{i + 1}")
        with db.schreiben(self.con):
            for i in range(6):
                db.einfuegen(self.con, "plan_ereignis", projekt_id=self.pid, zeit_utc=db.jetzt(), von="AMW", art="nachgeweckt", text=str(100 + i))

    def test_status_je_fall(self):
        self.groesse("pc")
        self.oeffnen("start", FERTIG)
        for agent, zusatz, soll in FAELLE:
            with self.subTest(soll=soll):
                a = dict({"kennung": "CC1"}, **agent)
                if "aktiv_seit" in a:
                    a["aktiv_seit"] = f"__ZEIT{a['aktiv_seit']}__"
                x = {"halt": zusatz.get("halt", False), "wartend": zusatz.get("wartend", []),
                     "team": {"laeufe": zusatz.get("laeufe", []), "pakete": zusatz.get("pakete", {}), "ruhe_min": 15}}
                js = json.dumps(a).replace('"__ZEIT-30__"', f"new Date(Date.now() - 30 * {MIN}).toISOString()")
                st = self.tab.js(f"lsTeamStatus({js}, {json.dumps(x)})")
                self.assertEqual(st["s"], soll)
                self.assertFalse(st.get("neben") and "Platz" in st["neben"], st)             # A2433: kein „Platz x von y“
                self.assertNotRegex(st["s"], r"\bL\d")                                         # A2433: keine L-Nummer

    def test_wartender_lauf_ohne_l_taetigkeit(self):
        """A3002 (TL #49503, Marcel 17:46): auch ohne „L<nr>“ in der Tätigkeit findet die Kachel den angemeldeten Lauf des Agenten –
        „wartet auf Test“ mit Paket-Chip statt „programmiert“; ohne L-Nummer und Platz (B2992)."""
        self.groesse("pc")
        self.oeffnen("start", FERTIG)
        x = {"halt": False, "wartend": [], "team": {"laeufe": [{"id": 9326, "agent": "CC1", "status": "angemeldet", "aufgabe": 12, "gesamt": False}],
                                                   "pakete": {"A12": {"bezug": "M3 › – › A12", "status": "laeuft"}}, "ruhe_min": 15}}
        ag = {"kennung": "CC1", "zustand": "aktiv", "ereignis": "arbeitet", "aktiv_arbeitet": True, "taetigkeit": "wartet auf den Lauf"}
        st = self.tab.js(f"lsTeamStatus({json.dumps(ag)}, {json.dumps(x)})")
        self.assertEqual((st["s"], st.get("paket")), ("wartet auf Test", "A12"))
        x["team"]["laeufe"][0]["agent"] = "CC2"                                         # fremder Lauf: nicht seiner
        self.assertEqual(self.tab.js(f"lsTeamStatus({json.dumps(ag)}, {json.dumps(x)})")["s"], "programmiert")

    def test_ein_rahmen_mit_gruppen_und_klick(self):
        self.groesse("pc")
        self.oeffnen("start", FERTIG)
        self.assertEqual(self.tab.js("document.querySelectorAll('.ls-team').length"), 1)
        self.assertEqual(self.tab.js("[...document.querySelectorAll('.ls-team .ls-grp')].map(g => g.textContent)"), ["Agenten"])   # A2389: ohne Plätze keine Gruppe „Im Hintergrund“
        self.assertEqual(self.tab.js("document.querySelector('.ls-team .ls-lbl b').textContent"), str(self.AGENTEN + 1))
        self.tab.js("document.querySelector('#team [data-k=CC1]').click()")
        self.warten("document.querySelector('.agent-dialog')")

    def test_amw_und_team_gleich_hoch(self):
        self.groesse("pc")
        self.oeffnen("start", FERTIG)
        h = self.tab.js("['.ls-amw', '.ls-team'].map(s => Math.round(document.querySelector(s).getBoundingClientRect().height))")
        self.assertEqual(h[0], h[1], h)


class GrossesTeam(Team):
    AGENTEN = 8                                       # dazu der Lead: 9

    def test_status_je_fall(self):
        self.skipTest("einmal in Team")

    def test_amw_waechst_mit(self):
        self.groesse("pc")
        self.oeffnen("start", FERTIG)
        self.assertGreater(self.tab.js("document.querySelectorAll('.ls-herz-liste li').length"), 8)   # mehr Herzschlag-Zeilen
        hoehe = self.tab.js("document.querySelector('.ls-amw').getBoundingClientRect().height")
        self.assertGreater(hoehe, 484)
        self.assertLessEqual(self.tab.js("document.querySelector('#team').scrollHeight"),
                             self.tab.js("document.querySelector('.ls-team').clientHeight"))      # das Team passt ganz hinein, nichts abgeschnitten


if __name__ == "__main__":
    unittest.main()
