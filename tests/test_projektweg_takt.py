"""A2519 (TH156 Regel 12, Verfahren aus A2355): der Projektweg bleibt beim stillen Neuzeichnen ruhig. Ein Schritt ist offen, an einer
Meilenstein-Zeile steht begonnener Text („ändern …“), das Seitenfenster ist offen, die Seite gescrollt – eine Takt-Runde mit einer
Änderung an anderer Stelle: nur der geänderte Teil ist neu, alles andere bleibt dasselbe Element, nichts springt, keine Ladeanzeige.
Danach funktionieren die Knöpfe (sie zeigen in die sichtbare Seite, nicht in die verworfene Kopie). Seitenfenster „hinten“ lädt im
Takt nicht neu; ein gesuchtes Paket bleibt markiert; am Handy bleibt alles offen."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import time
from unittest import mock

from amw import db, feinplanung, grobplan, kern, planhinweis, projektweg_seite
from tests.rundgang import Rundgang
from tests.test_leitstand_scroll import LADER
from tests.test_projektweg_seite import demo

ALT = "for (const e of document.querySelectorAll('#inhalt *')) e.__alt = true; true"
RUHIG = "!document.querySelector('main[aria-hidden]')"                       # kein stiller Neubau mehr unterwegs
FENSTER = "document.querySelector('#pjw-fenster')"
FELD = "document.querySelector('.pjw-ms-zeile[data-ms=M2] .pjw-ms-aendern-feld textarea')"
NEU_AUSSER = """(() => {{ const frei = [...document.querySelectorAll({frei!r})];
  return [...document.querySelectorAll('#inhalt *')].filter(e => e.__alt !== true && !frei.some(f => f.contains(e))).map(e => e.className || e.nodeName); }})()"""


class Grund(Rundgang):
    STAND = "grob2"

    def daten(self):
        kern.agent_neu(self.con, self.pid, "CC1")
        for ziel in (grobplan, feinplanung):                  # A2950: den Planer je Thema gibt es nicht mehr
            p = mock.patch.object(ziel, "STARTER", lambda *a, **k: 4711)
            p.start()
            self.addCleanup(p.stop)
        self.themen = demo(self.con, self.pid, self.STAND)

    def takt(self, tun):
        tun()
        self.tab.js("zeige('projektweg', true); true")
        time.sleep(1)
        self.warten("!document.querySelector('main[aria-hidden]')", 15)

    def hinweis(self, text):
        return lambda: planhinweis.hinweis(self.con, self.pid, kern.ENTWICKLER, "grob", text, "M1")

    def lage(self):
        return self.tab.js("[document.querySelector('#inhalt').scrollTop, Math.round(scrollY)]")

    def vorbereiten(self, groesse):
        self.groesse(groesse)
        self.oeffnen("projektweg", "document.querySelector('.pjw-ms-zeile[data-ms=M2] .pjw-ms-aendern')")
        self.stabil("document.querySelector('.pjw-baum')")
        self.tab.js("document.querySelector('.pjw-ms-zeile[data-ms=M2] .pjw-ms-aendern').click(); true")
        self.warten(f"!!{FELD}")
        self.stabil(RUHIG, ruhe=1)                                                      # der Klick zeichnet still neu – erst danach tippen
        self.tab.js(f"{{ const f = {FELD}; f.focus(); f.value = 'M2 kleiner schneiden'; f.blur(); }} true")   # begonnen, nicht gesendet
        self.tab.js("document.querySelector('.pjw-ms-zeile[data-ms=M1] .pjw-ms-titel').click(); true")
        self.warten(f"{FENSTER} && {FENSTER}.innerText.includes('Welt sichtbar')")
        self.stabil(RUHIG, ruhe=1)                                                      # sonst scrollt der Test die unsichtbare Kopie
        self.tab.js("document.querySelector('#inhalt').scrollTop = 120; window.scrollTo(0, 120); true")
        self.assertTrue(self.tab.js(LADER))

    def alt(self):
        """Erst markieren, wenn kein Neubau mehr läuft – sonst ist #inhalt gerade die unsichtbare Kopie."""
        self.stabil(RUHIG, ruhe=1)
        self.tab.js(ALT)


class ProjektwegTakt(Grund):
    def test_pc_schritt_feld_fenster_und_scroll_bleiben(self):
        self.vorbereiten("pc")
        lage = self.lage()
        self.alt()
        self.takt(self.hinweis("M1 bitte mit Sound"))                                  # eine Änderung an anderer Stelle
        self.warten("[...document.querySelectorAll('#inhalt .pjw-hinweise')].some(h => h.textContent.includes('Sound'))", 10)
        neu = self.tab.js(NEU_AUSSER.format(frei="#inhalt .pjw-hinweise-platz, #inhalt .pjw-bg-platz"))
        self.assertEqual(neu, [], "nur der Platz der Hinweise ist neu")
        self.assertTrue(self.tab.js("document.querySelector('.pjw-ast.auf[data-schritt=grob]').__alt === true"))   # der offene Schritt bleibt
        self.assertTrue(self.tab.js(f"{FELD}.__alt === true && {FELD}.value === 'M2 kleiner schneiden'"))         # begonnener Text bleibt
        self.assertTrue(self.tab.js(f"{FENSTER}.__alt === true && {FENSTER}.innerText.includes('Welt sichtbar')"))  # Seitenfenster bleibt
        self.assertEqual(self.lage(), lage)                                             # nichts springt
        self.assertEqual(self.tab.js("window.__lader"), 0)                               # keine Ladeanzeige im Takt
        self.assertEqual(self.tab.js("document.querySelectorAll('main').length"), 1)
        self.tab.js("document.querySelector('#pjw-fenster .pjw-zu').click(); true")      # der Knopf im Fenster wirkt
        self.warten(f"!{FENSTER}")
        self.tab.js("document.querySelector('.pjw-ms-zeile[data-ms=M2] .pjw-ms-senden').click(); true")   # sendet den Text aus der sichtbaren Seite
        for _ in range(50):
            if any("M2 kleiner schneiden" in h["text"] for h in projektweg_seite.daten(self.con, self.pid)["grob"]["hinweise"]):
                break
            time.sleep(0.2)
        else:
            self.fail("Hinweis aus dem Feld kam nicht an")
        self.warten(f"!{FELD}", 10)                                                  # gesendet: das Feld ist weg (A2519)

    def test_aenderung_im_fenster_tauscht_nur_das_fenster(self):
        self.vorbereiten("pc")
        self.alt()
        m1 = self.con.execute("SELECT id FROM thema WHERE projekt_id = ? ORDER BY id LIMIT 1", (self.pid,)).fetchone()[0]

        def umbenennen():
            with db.schreiben(self.con):
                self.con.execute("UPDATE thema SET name = 'Aquarium neu benannt' WHERE id = ?", (m1,))
        self.takt(umbenennen)                                                           # das Fenster zeigt die Themen von M1
        self.warten(f"{FENSTER}.innerText.includes('Aquarium neu benannt')", 10)
        self.assertFalse(self.tab.js(f"{FENSTER}.__alt === true"))                      # neu gezeichnet …
        self.assertEqual(self.tab.js("document.querySelectorAll('#pjw-fenster').length"), 1)   # … und nur einmal da
        self.assertTrue(self.tab.js(f"{FELD}.__alt === true && {FELD}.value === 'M2 kleiner schneiden'"))
        self.assertEqual(self.tab.js("window.__lader"), 0)

    def test_hinten_laedt_im_takt_nicht_neu(self):
        self.groesse("pc")
        self.oeffnen("projektweg", "document.querySelector('.pjw-hinten .pjw-chip[data-was=verlauf]')")
        self.stabil("document.querySelector('.pjw-baum')")
        self.tab.js("document.querySelector('.pjw-hinten .pjw-chip[data-was=verlauf]').click(); true")
        self.warten(f"{FENSTER} && {FENSTER}.querySelector('.pjw-verlauf-liste')")
        self.assertTrue(self.tab.js(LADER))
        self.alt()
        self.takt(self.hinweis("Verlauf bitte weiter zeigen"))
        self.warten("[...document.querySelectorAll('#inhalt .pjw-hinweise')].some(h => h.textContent.includes('weiter zeigen'))", 10)
        self.assertTrue(self.tab.js(f"{FENSTER}.__alt === true && !!{FENSTER}.querySelector('.pjw-verlauf-liste')"))
        self.assertNotIn("lädt", self.tab.js(f"{FENSTER}.innerText"))
        self.assertEqual(self.tab.js("window.__lader"), 0)

    def test_handy_schritt_feld_und_fenster_bleiben(self):
        self.vorbereiten("handy")
        self.alt()
        self.takt(self.hinweis("M1 am Handy"))
        self.warten("[...document.querySelectorAll('#inhalt .pjw-hinweise')].some(h => h.textContent.includes('am Handy'))", 10)
        self.assertTrue(self.tab.js("document.querySelector('.pjw-ast.auf[data-schritt=grob]').__alt === true"))
        self.assertTrue(self.tab.js(f"{FELD}.__alt === true && {FELD}.value === 'M2 kleiner schneiden'"))
        self.assertTrue(self.tab.js(f"{FENSTER}.__alt === true"))
        self.assertEqual(self.tab.js("window.__lader"), 0)


class ProjektwegSuche(Grund):
    STAND = "fein"

    def test_gesuchtes_paket_bleibt_markiert(self):
        aid = self.con.execute("SELECT id FROM aufgabe WHERE projekt_id = ? AND titel = 'Speichern und Laden'", (self.pid,)).fetchone()[0]
        anderes = self.con.execute("SELECT id FROM aufgabe WHERE projekt_id = ? AND titel = 'Tests für Speichern'", (self.pid,)).fetchone()[0]
        self.groesse("pc")
        self.oeffnen("projektweg", "document.querySelector('.pjw-suche input')")
        self.stabil("document.querySelector('.pjw-baum')")
        self.tab.js(f"{{ const f = document.querySelector('.pjw-suche'); f.elements.a.value = 'A{aid}'; f.requestSubmit(); }} true")
        self.warten(f"!!document.querySelector('.pjw-paket.gesucht[data-paket=\"{aid}\"]')", 10)
        self.assertTrue(self.tab.js(LADER))
        self.alt()

        def umbenennen():
            with db.schreiben(self.con):
                self.con.execute("UPDATE aufgabe SET titel = 'Tests für Speichern und Laden' WHERE id = ?", (anderes,))
        self.takt(umbenennen)
        self.warten(f"document.querySelector('.pjw-paket[data-paket=\"{anderes}\"]').textContent.includes('und Laden')", 10)
        self.assertTrue(self.tab.js(f"(p => p.__alt === true && p.classList.contains('gesucht'))(document.querySelector('.pjw-paket[data-paket=\"{aid}\"]'))"))
        self.assertEqual(self.tab.js("window.__lader"), 0)


if __name__ == "__main__":
    import unittest
    unittest.main()
