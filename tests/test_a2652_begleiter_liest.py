"""A2652 (Marcel 07.12. 14:45 über TL #42463, gesehen in SweepIt3D): der Begleiter zeigte oben „Fragen › F5490 · CCswTL“ und bot
„F5490 erklären“ an, sagte dann aber, er sehe die Frage nicht – seine Werkzeuge zeigten nur Grob-/Feinplan; er riet und bat, den
Text einzufügen. Soll: (1) mit jeder Frage an den Begleiter geht der Inhalt der Stelle mit (Frage: Text, Optionen, Empfehlung,
Grund, Verlauf, Bezug; Paket, Thema, Meilenstein: Titel, Auftrag/Fassung, Stand), (2) Werkzeuge nur zum Lesen – Frage, Aufgabe,
Thema, Meilenstein – immer im Projekt der Seite, (3) ein Angebot wie „F… erklären“ nur, wenn der Begleiter die Daten hat; bei
beantworteten Fragen kein „Antwort vorschlagen“. Der echte Weg: zweites Projekt, Frage offen, frage() mit dem Stand der Seite →
Zug (zug_rechnen) mit einer Attrappe statt des Modells, die nur liest, was der Zug bekommt → Antwort des Begleiters im Verlauf."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import json
import time
import unittest
from unittest import mock

from amw import db, grobplan, kern, onboarding_agent as oa, planer, themen
from tests.rundgang import Rundgang
from tests.test_a2408_begleiter import sitzung
from tests.test_projektweg_seite import Grund

FRAGE = "Soll der Besen beim Kehren Staub aufwirbeln?"
OPTION_A, OPTION_B = "Ja, sichtbar als Wolke", "Nein, nur leise Partikel"
GRUND = "Die Wolke zeigt dem Spieler, wo er schon war."


def zweites_projekt(con):
    """Ein zweites Projekt mit Lead, offener Frage (mit Rückfrage im Verlauf), beantworteter Frage, Paket, Thema, Meilenstein."""
    with db.schreiben(con):
        q = db.einfuegen(con, "projekt", name="Kehren", angelegt_utc=db.jetzt())
    kern.agent_neu(con, q, "CCswTL", rolle="lead")
    th = themen.neu(con, q, "CCswTL", "Staub und Partikel")
    themen.pflegen(con, q, kern.ENTWICKLER, "Staub und Partikel", "Staub entsteht nur beim Kehren; Partikel verschwinden nach drei Sekunden.")
    with db.schreiben(con):
        b = db.einfuegen(con, "bogen", projekt_id=q, nr=4, titel="Kehren mit Wirkung", ziel="Kehren fühlt sich echt an",
                         status="aktiv", angelegt_von="CCswTL", angelegt_utc=db.jetzt())
    a = kern.aufgabe_neu(con, q, "CCswTL", "Staubwolke beim Kehren", agent="CCswTL", auftrag="Wolke aus Partikeln, wenn der Besen fegt.")
    con.execute("UPDATE aufgabe SET bogen_id = ? WHERE id = ?", (b, a))
    f = kern.frage_neu(con, q, "CCswTL", "entwickler", FRAGE, [("A", OPTION_A), ("B", OPTION_B)], empfehlung="A", grund=GRUND,
                       aufgabe_id=a, pruefen=False)
    kern.frage_nachtrag(con, q, "CCswTL", f, "Gemeint ist nur der Besen, nicht der Staubsauger.")
    alt = kern.frage_neu(con, q, "CCswTL", "entwickler", "Grün oder Blau?", [("A", "Grün"), ("B", "Blau")], empfehlung="B", grund="Passt zum Stil.",
                         pruefen=False)
    kern.frage_antworten(con, q, alt, "option", "B", "seite")
    return {"pid": q, "f": f, "alt": alt, "a": a, "m": 4, "th": th}


class Lesen(Grund):
    def setUp(self):
        super().setUp()
        self.q = zweites_projekt(self.con)

    def test_inhalt_einer_frage(self):
        q = self.q
        d = oa.stelle_lesen(self.con, q["pid"], f"Fragen › F{q['f']} · CCswTL")
        f = d[f"F{q['f']}"]
        self.assertEqual(f["art"], "frage")
        self.assertEqual(f["frage"], FRAGE)
        self.assertEqual(f["optionen"], [{"kenn": "A", "text": OPTION_A}, {"kenn": "B", "text": OPTION_B}])
        self.assertEqual(f["empfehlung"], "A")
        self.assertEqual(f["grund"], GRUND)
        self.assertTrue(f["offen"])
        self.assertIn("Gemeint ist nur der Besen", json.dumps(f["verlauf"], ensure_ascii=False))
        self.assertEqual(f["bezug"], [f"A{q['a']}", "M4"])
        self.assertIn("CCswTL", d)                                                            # der Agent der Zeile auch

    def test_beantwortet_und_fremdes_projekt(self):
        q = self.q
        d = oa.stelle_lesen(self.con, q["pid"], f"F{q['alt']}")
        self.assertFalse(d[f"F{q['alt']}"]["offen"])
        self.assertEqual(d[f"F{q['alt']}"]["antwort"], "B")
        self.assertEqual(oa.stelle_lesen(self.con, self.pid, f"Fragen › F{q['f']} · CCswTL"), {})   # nur im Projekt der Seite

    def test_paket_thema_meilenstein(self):
        q = self.q
        d = oa.stelle_lesen(self.con, q["pid"], f"A{q['a']} · TH{q['th']} · M4")
        a, th, m = d[f"A{q['a']}"], d[f"TH{q['th']}"], d["M4"]
        self.assertEqual((a["art"], a["titel"], a["status"]), ("aufgabe", "Staubwolke beim Kehren", "wartet"))
        self.assertIn("Wolke aus Partikeln", a["auftrag"])
        self.assertEqual(a["meilenstein"], "M4")
        self.assertEqual((th["art"], th["name"]), ("thema", "Staub und Partikel"))
        self.assertIn("Partikel verschwinden nach drei Sekunden", th["text"])
        self.assertEqual((m["art"], m["titel"], m["status"], m["ziel"]), ("meilenstein", "Kehren mit Wirkung", "aktiv", "Kehren fühlt sich echt an"))
        self.assertIn(f"A{q['a']}", json.dumps(m["pakete"]))

    def test_werkzeuge_nur_lesen(self):
        for w in ("frage_lesen", "aufgabe_lesen", "thema_lesen", "meilenstein_lesen"):
            self.assertIn(w, oa.WERKZEUGE_CO)
            self.assertTrue(oa.erlaubt(f"mcp__{oa.SERVER}__{w}", "co"))
        q = self.q
        w = oa.Werkzeuge(rolle="co", lesen=oa.stelle_lesen(self.con, q["pid"], f"F{q['f']} A{q['a']} TH{q['th']} M4"))
        self.assertEqual(w.frage_lesen(f"F{q['f']}")["frage"], FRAGE)
        self.assertEqual(w.frage_lesen(str(q["f"]))["frage"], FRAGE)                          # auch ohne „F“
        self.assertEqual(w.aufgabe_lesen(f"A{q['a']}")["titel"], "Staubwolke beim Kehren")
        self.assertEqual(w.thema_lesen(f"TH{q['th']}")["name"], "Staub und Partikel")
        self.assertEqual(w.meilenstein_lesen("M4")["titel"], "Kehren mit Wirkung")
        self.assertIn("fehler", w.frage_lesen("F999999"))
        self.assertIn("fehler", w.aufgabe_lesen(f"F{q['f']}"))                                # falsche Art: kein Raten

    def test_der_begleiter_nennt_text_und_empfehlung(self):
        """Der echte Weg: Stelle „Fragen › F… · CCswTL“ im zweiten Projekt, „F… erklären“ – der Begleiter antwortet aus dem, was er
        bekommt (Attrappe statt Modell: sie liest nur Anfrage und Werkzeug), ohne dass jemand den Text einfügt."""
        q = self.q
        sid = sitzung(self.con, q["pid"])
        gesehen = []

        def gespraech(w, text, *_):
            gesehen.append(text)
            f = w.frage_lesen(f"F{q['f']}")
            k = f.get("empfehlung")
            opt = next((o["text"] for o in f.get("optionen") or [] if o["kenn"] == k), "")
            return {"antwort": f"F{q['f']} fragt: {f.get('frage')} Empfohlen ist {k} – {opt}." if "frage" in f else "Ich sehe die Frage nicht.",
                    "kosten_usd": 0.01, "sdk_sitzung": "s1"}

        z = oa.frage(self.con, q["pid"], sid, f"F{q['f']} erklären",
                     laeufer=lambda py, z, t: oa.zug_rechnen({"zustand": z, "text": t}, gespraech),
                     stand=[f"Stelle in der Workbench: Fragen › F{q['f']} · CCswTL"], stelle=f"Fragen › F{q['f']} · CCswTL")
        antwort = z["verlauf"][-1]
        self.assertEqual(antwort["wer"], "agent")
        self.assertIn(FRAGE, antwort["text"])
        self.assertIn(OPTION_A, antwort["text"])
        for teil in (FRAGE, OPTION_A, OPTION_B, "Empfehlung", GRUND, "Gemeint ist nur der Besen"):     # (1) der Inhalt geht mit
            self.assertIn(teil, gesehen[0])
        self.assertTrue(gesehen[0].rstrip().endswith(f"F{q['f']} erklären"))

    def test_api_stelle_was_der_begleiter_lesen_kann(self):
        q = self.q
        r = oa.api(self.con, q["pid"], "/api/onboarding/stelle", {"stelle": f"F{q['f']} F{q['alt']} F999999 A{q['a']} M4 TH{q['th']}"})
        self.assertEqual(r[f"F{q['f']}"], {"art": "frage", "offen": True})
        self.assertEqual(r[f"F{q['alt']}"], {"art": "frage", "offen": False})
        self.assertNotIn("F999999", r)
        for k in (f"A{q['a']}", "M4", f"TH{q['th']}"):
            self.assertIn(k, r)
        self.assertEqual(oa.api(self.con, self.pid, "/api/onboarding/stelle", {"stelle": f"F{q['f']}"}), {})


class Seite(Rundgang):
    """(3) Vorschläge nur mit Daten: „F… erklären“ nur für eine Frage, die der Begleiter lesen kann; „Antwort vorschlagen“ nur offen."""
    def daten(self):
        kern.agent_neu(self.con, self.pid, "CC1")
        for ziel in (grobplan, planer):
            p = mock.patch.object(ziel, "STARTER", lambda *a, **k: 4711)
            p.start()
            self.addCleanup(p.stop)
        self.offen = kern.frage_neu(self.con, self.pid, "CC1", "entwickler", "Rund oder eckig?", [("A", "Rund"), ("B", "Eckig")],
                                    empfehlung="A", grund="Passt zum Stil.", pruefen=False)
        self.zu = kern.frage_neu(self.con, self.pid, "CC1", "entwickler", "Hell oder dunkel?", [("A", "Hell"), ("B", "Dunkel")],
                                 empfehlung="A", grund="Passt zum Stil.", pruefen=False)
        kern.frage_antworten(self.con, self.pid, self.zu, "option", "A", "seite")
        self.fremd = zweites_projekt(self.con)["f"]

    def vorschlaege(self, stelle):
        self.tab.js(f"bgZ.stelle = {{ sicht: zustand.sicht, text: {json.dumps(stelle)} }}; bgKennungen(); true")
        self.warten(f"bgZ.kennungen && bgZ.kennungen.text === {json.dumps(stelle)}", 10)
        time.sleep(0.2)
        return self.tab.js("bgVorschlaege().map(x => x.titel)")

    def test_angebote_nur_mit_daten(self):
        self.groesse("pc")
        self.oeffnen("fuerdich", "document.querySelector('#bg-icon')")
        self.tab.js("bgOeffnen(); true")
        self.warten("bgZ.daten && document.querySelector('#begleiter.auf .bg-vorschlag')", 10)
        v = self.vorschlaege(f"F{self.offen} · CC1")
        self.assertIn(f"F{self.offen} erklären", v)
        self.assertIn("Antwort vorschlagen", v)
        v = self.vorschlaege(f"F{self.zu} · CC1")
        self.assertIn(f"F{self.zu} erklären", v)
        self.assertNotIn("Antwort vorschlagen", v)                                           # schon beantwortet
        v = self.vorschlaege(f"F{self.fremd} · CCswTL")
        self.assertFalse([x for x in v if f"F{self.fremd}" in x], v)                           # nicht in diesem Projekt: kein Angebot
        self.assertNotIn("Antwort vorschlagen", v)


if __name__ == "__main__":
    unittest.main()
