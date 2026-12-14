"""A3002 (Marcel 14.12. 17:29: „Wo sehe ich denn überhaupt die Warteschlange, wer dahinter steckt?“): Betrieb › Rechner zeigt
dem Menschen am PC jeden laufenden und jeden wartenden Lauf des Rechners – Projekt, L-Nummer, Agent, Kurztext, seit wann und den
Wartegrund in Worten. Online nur die eigenen (Projekte getrennt), ohne Grund. Die Kopfzeile „Läufe mit Fenster in der
Warteschlange: n“ führt dorthin. Die alte Liste „eigene_wartend“ ist durch die Schlange ersetzt (KR28)."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import json
import os
import tempfile
import unittest
from unittest import mock

from amw import abgleich, betrieb, db, kern, workbench
from amw import schirm as schirm_mod
from tests.rundgang import Rundgang

ZU = "Bildschirm zu: Eingabe am PC"


class Grund(unittest.TestCase):
    def setUp(self):
        self.ordner = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.ordner.cleanup)
        self.con = db.anlegen(os.path.join(self.ordner.name, "t.db"))
        self.addCleanup(lambda: self.con.close())
        self.p = {}
        for name in ("Eins", "Zwei"):
            with db.schreiben(self.con):
                self.p[name] = db.einfuegen(self.con, "projekt", name=name, angelegt_utc=db.jetzt())
            kern.agent_neu(self.con, self.p[name], "Chef", rolle="lead")
            for k in ("A", "B"):
                kern.agent_neu(self.con, self.p[name], k)
        for ziel, name, wert in ((betrieb, "cpu_laeufe", 1), (betrieb, "speicher_frei_gb", (32.0, 32.0)), (schirm_mod, "sperrgrund", ZU)):
            q = mock.patch.object(ziel, name, return_value=wert)
            q.start()
            self.addCleanup(q.stop)

    def start(self, projekt, agent, text, **k):
        return betrieb.lauf_start(self.con, self.p[projekt], agent, text, warten=True, speicher_frei=32.0, **k)


class Daten(Grund):
    def test_jeder_lauf_mit_projekt_agent_text_seit_und_grund(self):
        eins = self.start("Eins", "A", "Seitentests Leitstand")
        zwei = self.start("Zwei", "A", "Suite SweepIt3D", schirm=True)
        drei = self.start("Eins", "B", "Bilder Rechner")
        s = betrieb.auslastung(self.con, self.p["Eins"])["schlange"]
        self.assertEqual([(x["id"], x["projekt"], x["agent"], x["text"], x["status"]) for x in s],
                         [(eins, "Eins", "A", "Seitentests Leitstand", "laeuft"), (zwei, "Zwei", "A", "Suite SweepIt3D", "wartet"),
                          (drei, "Eins", "B", "Bilder Rechner", "wartet")])
        self.assertEqual([x["eigen"] for x in s], [True, False, True])
        self.assertEqual([x["platz"] for x in s], [None, 1, 2])
        self.assertTrue(all(x["seit_utc"] for x in s))
        self.assertIsNone(s[0]["grund"])                                                # wer läuft, wartet nicht
        self.assertIn(ZU, s[1]["grund"])                                                # Lauf mit Fenster: Bildschirm zu
        self.assertNotRegex(s[1]["grund"], r"^Platz \d")                                # der Platz steht eigens, nicht im Satz
        self.assertIn(f"L{eins}", s[2]["grund"])                                         # wartet auf den laufenden
        self.assertTrue(s[1]["schirm"])

    def test_gleich_fuer_jedes_projekt_und_alte_liste_weg(self):
        self.start("Eins", "A", "läuft")
        self.start("Zwei", "B", "wartet")
        a, b = (betrieb.auslastung(self.con, self.p[n]) for n in ("Eins", "Zwei"))
        self.assertEqual([x["id"] for x in a["schlange"]], [x["id"] for x in b["schlange"]])
        self.assertEqual([x["eigen"] for x in b["schlange"]], [False, True])
        self.assertNotIn("eigene_wartend", a)                                            # KR28: ersetzt durch die Schlange

    def test_kein_skript_liest_die_alte_liste(self):
        """Der Leitstand (Test-Schlange der Pakete, Team) ordnet nach der Schlange – kein Skript liest mehr „eigene_wartend“."""
        ordner = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "amw", "workbench", "skript")
        for name in sorted(os.listdir(ordner)):
            with open(os.path.join(ordner, name), encoding="utf-8") as f:
                self.assertNotIn("eigene_wartend", f.read(), name)

    def test_am_pc_mit_namen_online_nur_eigene_ohne_grund(self):
        self.start("Zwei", "A", "Suite SweepIt3D geheim")
        eigen = self.start("Eins", "B", "Bilder Rechner")
        pc = workbench.daten_start(self.con, self.p["Eins"])["rechner"]["schlange"]
        self.assertIn("Suite SweepIt3D geheim", json.dumps(pc, ensure_ascii=False))
        online = abgleich.ansichten(self.con, self.p["Eins"])["/api/start"]["rechner"]["schlange"]
        self.assertEqual([x["id"] for x in online], [eigen])
        text = json.dumps(online, ensure_ascii=False)
        self.assertNotIn("Zwei", text)
        self.assertNotIn("SweepIt3D", text)
        self.assertTrue(all(x.get("grund") is None for x in online))


class Seite(Rundgang):
    def daten(self):
        for ziel, name, wert in ((betrieb, "cpu_laeufe", 1), (betrieb, "speicher_frei_gb", (32.0, 32.0)), (schirm_mod, "sperrgrund", ZU)):
            q = mock.patch.object(ziel, name, return_value=wert)
            q.start()
            self.addCleanup(q.stop)
        kern.agent_neu(self.con, self.pid, "CC1")
        with db.schreiben(self.con):
            self.fremd = db.einfuegen(self.con, "projekt", name="SweepIt3D", angelegt_utc=db.jetzt())
        kern.agent_neu(self.con, self.fremd, "CCsw1")
        self.l1 = betrieb.lauf_start(self.con, self.pid, "CC1", "A12: Seitentests Leitstand", warten=True, speicher_frei=32.0)
        self.l2 = betrieb.lauf_start(self.con, self.fremd, "CCsw1", "A3000: Suite mit Fenster", warten=True, speicher_frei=32.0, schirm=True)
        self.l3 = betrieb.lauf_start(self.con, self.pid, "CC1", "A12: Bilder", warten=True, speicher_frei=32.0, schirm=True)   # die Kopfzeile zählt die eigenen Läufe mit Fenster

    def rechner(self):
        self.oeffnen("betrieb", "document.querySelector('#inhalt .bt-karte')")
        self.tab.js("zumBetrieb('rechner')")
        self.warten("document.querySelector('#re-schlange .re-l')")

    def test_jeder_lauf_mit_namen_und_grund(self):
        self.groesse("pc")
        self.rechner()
        zeilen = self.tab.js("[...document.querySelectorAll('#re-schlange .re-l')].map(z => z.innerText)")
        self.assertEqual(len(zeilen), 3)
        self.assertIn(f"L{self.l1}", zeilen[0])
        self.assertIn("CC1", zeilen[0])
        self.assertIn("A12: Seitentests Leitstand", zeilen[0])
        self.assertIn("SweepIt3D", zeilen[1])
        self.assertIn("CCsw1", zeilen[1])
        self.assertIn("A3000: Suite mit Fenster", zeilen[1])
        self.assertIn(ZU, zeilen[1])
        self.assertIn("Platz 1", zeilen[1])
        self.assertIn("Platz 2", zeilen[2])
        knopf = self.tab.js("[...document.querySelectorAll('#re-schlange .re-l')].map(z => !!z.querySelector('button'))")
        self.assertEqual(knopf, [False, False, True])                                   # Vorziehen nur bei eigenen wartenden

    def test_kopfzeile_fuehrt_zur_schlange(self):
        self.groesse("pc")
        self.oeffnen("start", "document.querySelector('.band-schirm .schirm-schlange')")
        self.tab.js("document.querySelector('.band-schirm .schirm-schlange').click()")
        self.warten("zustand.sicht === 'betrieb' && document.querySelector('#re-schlange .re-l')")

    def test_bilder(self):
        fehler = []
        for g in ("pc", "handy"):
            for th in ("hell", "dunkel"):
                with self.subTest(g=g, t=th):
                    fehler += self.besuchen("betrieb", "a3002-schlange", bereit="document.querySelector('#inhalt .bt-karte')",
                                            tun="zumBetrieb('rechner')", danach="document.querySelector('#re-schlange .re-l')", g=g, t=th)
                    self.tab.js("document.getElementById('re-schlange').scrollIntoView({ block: 'start' })")
                    fehler += self.pruefen("a3002-schlange", g, th)
                    self.assertFalse(self.tab.js("document.documentElement.scrollWidth > innerWidth + 1"))
        self.assertEqual(fehler, [])


if __name__ == "__main__":
    unittest.main()
