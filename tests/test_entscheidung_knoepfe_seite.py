"""A2683 (B3035, Marcel 08.12. 11:29 über TL, F5538): keine neue Farbe – alle Knöpfe, mit denen der Mensch entscheidet, abnimmt oder
freigibt, nutzen die vorhandene gefüllte Bernstein-Klasse (wie „Änderung TH… freigeben und starten“): die Antwort-Optionen einer
Frage unter „Für dich“ und Abnehmen/Freigeben/Starten im Projektweg – auf jeder Karte, nicht nur auf der ersten. Wächter im
Quelltext und in der Seite; Bilder (AMW_RUNDGANG_BILDER): Für dich und Projektweg › Abschluss, PC und Handy, hell und dunkel."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import glob
import os
import re
import unittest
from unittest import mock

from amw import db, feinplanung, grobplan, kern
from tests.rundgang import Rundgang
from tests.test_projektweg_seite import demo

SKRIPT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "amw", "workbench", "skript")
# Handlungen des Menschen im Projektweg: Freigeben (Thema) und Abnehmen – A3087: seit A2935–A2942 in den Schritt-Dateien; „Passt so“ und
# „Freigeben ohne Ja“ (mit Rückfrage) sind nach TH200 nicht hervorgehoben, Starten (Schritt 4) ist ein eigener Knopf „knopf haupt“
ENTSCHEIDUNG = re.compile(r"th2_h_freigeben|/api/meilenstein/freigeben")


class Waechter(unittest.TestCase):
    def test_projektweg_entscheidungen_immer_gefuellt(self):
        """Jeder pwKnopf mit einer Entscheidung bekommt haupt=true – nicht „nur auf der ersten Karte“ (haupt-Variable)."""
        zeilen = []
        for datei in sorted(glob.glob(os.path.join(SKRIPT, "*.js"))):
            with open(datei, encoding="utf-8") as f:
                zeilen += [(os.path.basename(datei), n, z) for n, z in enumerate(f, 1) if "pwKnopf(" in z and ENTSCHEIDUNG.search(z)]
        self.assertGreaterEqual(len(zeilen), 2, zeilen)                     # Thema freigeben, Abnehmen auf der Karte (im Seitenfenster: zwei Zeilen, true)
        ohne = [f"{d}:{n}" for d, n, z in zeilen if not re.search(r",\s*true\)", z)]
        self.assertEqual(ohne, [])

    def test_antwort_optionen_tragen_die_klasse(self):
        with open(glob.glob(os.path.join(SKRIPT, "06-fragen.js"))[0], encoding="utf-8") as f:
            s = f.read()
        self.assertRegex(s, r'class: "option haupt"')
        with open(glob.glob(os.path.join(SKRIPT, "..", "stil", "03-gespraech-je-agent.css"))[0], encoding="utf-8") as f:
            self.assertIn(".knopf.haupt, .option.haupt {", f.read())                 # dieselbe Regel, keine neue Farbe


class Seite(Rundgang):
    def daten(self):
        kern.agent_neu(self.con, self.pid, "CC1")
        for ziel in (grobplan, feinplanung):                  # A2950: den Planer je Thema gibt es nicht mehr
            p = mock.patch.object(ziel, "STARTER", lambda *a, **k: 4711)
            p.start()
            self.addCleanup(p.stop)
        demo(self.con, self.pid, "abschluss")
        self.fid = kern.frage_neu(self.con, self.pid, "CC1", "entwickler", "Soll die Liste nach Datum sortieren?",
                                  [("A", "ja, neueste oben"), ("B", "nein, nach Name")], "A", "neueste zuerst gesucht", geprueft="keine Treffer")
        with db.schreiben(self.con):
            self.con.execute("UPDATE frage SET an = 'entwickler' WHERE id = ?", (self.fid,))

    def fuer_dich(self, g, t):
        self.groesse(g)
        self.oeffnen("fuerdich", "document.querySelector('#fuer-dich .fd-zeile')")
        self.thema(t)
        self.tippen(f'#fuer-dich .fd-zeile[data-id="F{self.fid}"]')
        self.warten("document.querySelector('#fuer-dich .karte.frage .optionen')")
        self.tab.js("document.querySelector('#fuer-dich .karte.frage').scrollIntoView({ block: 'start' }); true")

    def abschluss(self, g, t):
        self.groesse(g)
        self.oeffnen("projektweg", "document.querySelector('.pjw-schritt')")
        self.thema(t)
        self.tab.js("zustand.pwSicht = 4; zustand.pwOffen = true; zeige('projektweg', true)")
        self.warten("document.querySelector('.pjw-ansicht .sa-karte')")   # A3087: Schritt 5 seit A2942

    def test_optionen_und_abnehmen_gefuellt(self):
        self.fuer_dich("pc", "hell")
        klassen = self.tab.js("[...document.querySelectorAll('#fuer-dich .karte.frage .optionen button.option')].map(b => b.className)")
        self.assertEqual(len(klassen), 2, klassen)
        self.assertTrue(all("haupt" in k.split() for k in klassen), klassen)
        self.assertEqual(self.tab.js("getComputedStyle(document.querySelector('#fuer-dich .optionen button.option')).backgroundColor"),
                         self.tab.js("getComputedStyle(document.querySelector('.knopf.haupt') || (() => { const b = el('button', { class: 'knopf haupt' });"
                                     " document.body.append(b); return b; })()).backgroundColor"))   # genau die vorhandene Farbe
        self.abschluss("pc", "hell")
        knoepfe = self.tab.js("[...document.querySelectorAll('.pjw-ansicht button')].filter(b => /abnehmen/i.test(b.textContent)).map(b => b.className)")
        self.assertTrue(knoepfe, "kein Abnehmen-Knopf")
        self.assertTrue(all({"knopf", "haupt"} <= set(k.split()) for k in knoepfe), knoepfe)

    def test_bilder(self):
        fehler = []
        for g in ("pc", "handy"):
            for t in ("hell", "dunkel"):
                self.fuer_dich(g, t)
                self.stabil("!document.getElementById('ladeanzeige')")
                fehler += self.pruefen("entscheidung-fuerdich", g, t)
                self.abschluss(g, t)
                self.tab.js("document.querySelector('.pjw-ansicht').scrollIntoView({ block: 'start' }); true")
                self.stabil("!document.getElementById('ladeanzeige') && document.querySelector('.pjw-ansicht .sa-karte')")
                fehler += self.pruefen("entscheidung-abschluss", g, t)
        self.assertEqual(fehler, [])


if __name__ == "__main__":
    unittest.main()
