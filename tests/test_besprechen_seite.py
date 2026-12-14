"""A2937 Anzeige (Kleinprobe D3960, Marcel 13.12. F5673 A): „Besprechen“ unten im Seitenfenster jedes Stücks – Thema in Schritt 1,
Meilenstein und Arbeitsgang im Projektweg – und „Neues Thema“ oben in Schritt 1 (ohne Stück, NEU). Du schreibst; bis die Antwort da
ist, steht „Projektassistent ordnet ein … ca. n min“, das Feld ist gesperrt, und die Seite fragt selbst nach. Ein Vorschlag trägt
„Ja, so“ (führt ihn als du aus) und „Anders …“ (ins Textfeld). Der Verlauf bleibt am Stück. Das alte Formular „Neues Thema“ (Titel und
Text) im Projektweg ist ersetzt (KR28)."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import os
import threading
import unittest
from unittest import mock

from amw import besprechen, db
from tests.rundgang import Rundgang
from tests.test_schritt_konzept import lage

WURZEL = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ZUSATZ = "Obergrenze: Je Projekt gilt ein fester Betrag im Monat."


class Seite(Rundgang):
    def daten(self):
        self.t = lage(self.con, self.pid)
        self.frei = threading.Event()                      # der Projektassistent antwortet erst, wenn der Test es will
        self.addCleanup(self.frei.set)
        self.vorschlag = None
        test = self

        def faden(dbpfad, pid, art, nr, laeufer=None):    # wie besprechen._faden, nur mit Attrappe statt SDK
            def lauf():
                test.frei.wait(30)
                c = db.verbinde(dbpfad)
                try:
                    besprechen.zug(c, pid, art, nr, lambda py, z, text: {"antwort": "Das passt hierher.", "kosten_usd": 0.1,
                                                                          "sdk_sitzung": "sdk-probe", "vorschlag": test.vorschlag})
                finally:
                    c.close()
            threading.Thread(target=lauf, daemon=True).start()
        p = mock.patch.object(besprechen, "_faden", faden)
        p.start()
        self.addCleanup(p.stop)

    def konzept(self):
        self.oeffnen("projektweg", "document.querySelector('.pjw-kachel')")
        self.tab.js("zustand.pwSicht = 0; zeige('projektweg', true)")
        self.warten("document.querySelector('.pjw-th-liste .pjw-zeile')")

    def thema_oeffnen(self, k):
        self.tab.js(f"document.querySelector('.pjw-zeile[data-th=\"{self.t[k]}\"]').click()")
        self.warten(f"document.querySelector('.pjw-sf .pjw-bespr[data-stueck=\"TH{self.t[k]}\"] .bsp-eingabe textarea')")
        self.warten("document.querySelector('.pjw-bespr .bsp-leer, .pjw-bespr .bsp-verlauf')")    # geladen, nicht nur „Lädt …“

    def schreiben(self, text):
        self.tab.js(f"(() => {{ const f = document.querySelector('.pjw-bespr textarea'); f.value = {text!r}; f.dispatchEvent(new Event('input')); }})()")
        self.tab.js("document.querySelector('.pjw-bespr [data-bsp=senden]').click()")

    def test_thema_besprechen_ja_so(self):
        tid = self.t["leer"]
        self.vorschlag = {"aktion": "thema_fassung", "text": "Text.\n\n" + ZUSATZ}
        self.konzept()
        self.thema_oeffnen("leer")
        self.assertTrue(self.tab.js("!!document.querySelector('.pjw-bespr .bsp-leer')"))            # leer: ein Satz, was hier geht
        self.assertEqual(self.tab.js("document.querySelector('.pjw-bespr > h4').textContent"), "Besprechen")
        self.schreiben("Es fehlt eine Obergrenze je Projekt.")
        self.warten("document.querySelector('.pjw-bespr .bsp-ordnet')")
        self.assertEqual(self.tab.js("document.querySelector('.pjw-bespr .bsp-ordnet').textContent"), "Projektassistent ordnet ein … ca. 2 min")
        self.assertTrue(self.tab.js("document.querySelector('.pjw-bespr textarea').disabled"))
        self.assertEqual(self.tab.js("document.querySelector('.pjw-bespr .bsp.mensch').innerText.includes('Es fehlt eine Obergrenze')"), True)
        self.frei.set()                                                                        # die Seite fragt selbst nach
        self.warten("document.querySelector('.pjw-bespr .bsp-vorschlag [data-bsp=ja]')", 20)
        self.assertFalse(self.tab.js("!!document.querySelector('.pjw-bespr .bsp-ordnet')"))
        self.assertFalse(self.tab.js("document.querySelector('.pjw-bespr textarea').disabled"))
        wer = self.tab.js("[...document.querySelectorAll('.pjw-bespr .bsp .bsp-wer')].map(w => w.firstChild.textContent)")
        self.assertEqual(wer, ["Du", "Projektassistent"])
        v = self.tab.js("document.querySelector('.pjw-bespr .bsp-vorschlag').innerText")
        self.assertIn("Neue Fassung des Themas", v)
        self.assertIn(ZUSATZ, self.tab.js("document.querySelector('.pjw-bespr .bsp-vneu').textContent"))   # was neu ist, steht vorn
        knoepfe = self.tab.js("[...document.querySelectorAll('.pjw-bespr .bsp-vorschlag button')].map(b => b.textContent)")
        self.assertEqual(knoepfe, ["Ja, so", "Anders …"])
        self.tab.js("document.querySelector('.pjw-bespr [data-bsp=ja]').click()")
        self.warten("document.querySelector('.pjw-bespr .bsp-vorschlag.erledigt')")
        self.assertIn("Neue Fassung", self.tab.js("document.querySelector('.pjw-bespr .bsp-vorschlag.erledigt').innerText"))
        self.assertIn(ZUSATZ, self.con.execute("SELECT text FROM thema_fassung WHERE thema_id = ? ORDER BY nr DESC", (tid,)).fetchone()[0])

    def test_nach_ja_so_kurz(self):
        """Nach „Ja, so“ (P2091): das Ergebnis steht einmal, die ganze Fassung ist zugeklappt – nicht der ganze Thementext im Verlauf."""
        self.vorschlag = {"aktion": "thema_fassung", "text": "Text.\n\n" + ZUSATZ}
        self.konzept()
        self.thema_oeffnen("leer")
        self.schreiben("Es fehlt eine Obergrenze je Projekt.")
        self.frei.set()
        self.warten("document.querySelector('.pjw-bespr [data-bsp=ja]')", 20)
        self.tab.js("document.querySelector('.pjw-bespr [data-bsp=ja]').click()")
        self.warten("document.querySelector('.pjw-bespr .bsp-vorschlag.erledigt')")
        text = self.tab.js("document.querySelector('.pjw-bespr').innerText")
        self.assertEqual(text.count("gespeichert"), 1, text)                                        # Ergebnis einmal, nicht doppelt
        self.assertFalse(self.tab.js("!!document.querySelector('.pjw-bespr .bsp-vorschlag.erledigt > .bsp-vtext')"))
        self.assertTrue(self.tab.js("!!document.querySelector('.pjw-bespr .bsp-vorschlag.erledigt details.bsp-ganz:not([open])')"))
        self.assertNotIn(ZUSATZ, text)                                                               # zugeklappt: nicht sichtbar

    def test_anders_ins_textfeld(self):
        self.vorschlag = {"aktion": "thema_fassung", "text": "Ganz neu."}
        self.konzept()
        self.thema_oeffnen("leer")
        self.schreiben("Bitte kürzer.")
        self.frei.set()
        self.warten("document.querySelector('.pjw-bespr [data-bsp=anders]')", 20)
        self.tab.js("document.querySelector('.pjw-bespr [data-bsp=anders]').click()")
        self.assertEqual(self.tab.js("document.activeElement === document.querySelector('.pjw-bespr textarea')"), True)
        self.assertEqual(self.tab.js("document.querySelector('.pjw-bespr textarea').placeholder"), "Wie anders?")
        self.schreiben("Noch kürzer.")                                                             # ein neuer Beitrag – der Vorschlag ist dann vorbei
        self.warten("document.querySelectorAll('.pjw-bespr .bsp.mensch').length === 2", 20)
        self.warten("document.querySelectorAll('.pjw-bespr .bsp.agent').length === 2", 20)                # die zweite Antwort ist da
        self.assertTrue(self.tab.js("!!document.querySelector('.pjw-bespr .bsp-anders')"))         # der alte Vorschlag: „Anders gewünscht“
        self.assertEqual(self.tab.js("document.querySelectorAll('.pjw-bespr [data-bsp=ja]').length"), 1)   # nur am neuesten Vorschlag

    def test_verlauf_bleibt_am_stueck(self):
        besprechen.beitrag(self.con, self.pid, "TH", self.t["leer"], "Gespeicherter Beitrag.")
        self.konzept()
        self.thema_oeffnen("plan")
        self.assertEqual(self.tab.js("document.querySelectorAll('.pjw-bespr .bsp').length"), 0)   # anderes Stück: eigener Verlauf
        self.tab.js("document.querySelector('.pjw-sf .pjw-zu').click()")
        self.thema_oeffnen("leer")
        self.warten("document.querySelector('.pjw-bespr .bsp.mensch')")
        self.assertIn("Gespeicherter Beitrag.", self.tab.js("document.querySelector('.pjw-bespr .bsp.mensch').innerText"))

    def test_neues_thema_mit_dem_projektassistenten(self):
        self.vorschlag = {"aktion": "thema_neu", "titel": "Gutscheine", "text": "Kunden lösen Gutscheine an der Kasse ein."}
        self.konzept()
        self.tab.js("document.querySelector('.pjw-k-neu').click()")
        self.warten("document.querySelector('.pjw-sf .pjw-bespr[data-stueck=NEU] textarea')")
        self.assertEqual(self.tab.js("document.querySelector('.pjw-sf h3').textContent"), "Neues Thema")
        self.assertFalse(self.tab.js("!!document.getElementById('pjw-th-neu')"))                 # KR28: das alte Formular ist weg
        self.schreiben("Wir brauchen Gutscheine.")
        self.frei.set()
        self.warten("document.querySelector('.pjw-bespr [data-bsp=ja]')", 20)
        self.assertIn("„Gutscheine“", self.tab.js("document.querySelector('.pjw-bespr .bsp-vorschlag').innerText"))
        self.tab.js("document.querySelector('.pjw-bespr [data-bsp=ja]').click()")
        self.warten("document.querySelector('.pjw-bespr .bsp-vorschlag.erledigt')")
        self.assertTrue(self.con.execute("SELECT 1 FROM thema WHERE projekt_id = ? AND name = 'Gutscheine'", (self.pid,)).fetchone())

    def test_meilenstein(self):
        bid = self.con.execute("SELECT id FROM bogen WHERE titel LIKE '%(aktiv)'").fetchone()[0]
        self.konzept()
        self.tab.js(f"pwOeffne({{ art: 'bogen', id: {bid} }})")
        self.warten(f"document.querySelector('#pjw-fenster .pjw-bespr[data-stueck=\"M{bid}\"] textarea')")

    def test_arbeitsgang_ohne_altes_feld(self):
        """TL #49414 (TH200 A16, KR28): im Seitenfenster des Arbeitsgangs nur Besprechen – „Ergänzen oder ändern“ ist weg."""
        bid = self.con.execute("SELECT id FROM bogen WHERE titel LIKE '%(geplant)'").fetchone()[0]
        with db.schreiben(self.con):
            aid = db.einfuegen(self.con, "aufgabe", projekt_id=self.pid, titel="Knopf", angelegt_von="TL", angelegt_utc=db.jetzt(),
                               bogen_id=bid, status="wartet", agent="CC1")
        self.konzept()
        self.tab.js(f"pwOeffne({{ art: 'paket', id: {aid} }})")
        self.warten(f"document.querySelector('#pjw-fenster .pjw-bespr[data-stueck=\"A{aid}\"] textarea')")
        self.assertFalse(self.tab.js("!!document.getElementById('pjw-erg')"))
        self.assertNotIn("Ergänzen oder ändern", self.tab.js("document.getElementById('pjw-fenster').innerText"))

    def test_bilder(self):
        self.vorschlag = {"aktion": "thema_fassung", "text": "Text.\n\n" + ZUSATZ}
        besprechen.beitrag(self.con, self.pid, "TH", self.t["dich"], "Es fehlt eine Obergrenze je Projekt.")
        besprechen.zug(self.con, self.pid, "TH", self.t["dich"], lambda py, z, text: {"antwort": "Das passt in dieses Thema.",
                       "kosten_usd": 0.1, "sdk_sitzung": "s", "vorschlag": self.vorschlag})
        for g in ("pc", "handy"):
            for th in ("hell", "dunkel"):
                self.groesse(g)
                self.konzept()
                self.thema(th)
                self.thema_oeffnen("dich")
                self.warten("document.querySelector('.pjw-bespr .bsp-vorschlag')")
                self.tab.js("document.querySelector('.pjw-bespr').scrollIntoView()")
                self.assertEqual(self.pruefen("a2937-besprechen", g, th), [], f"{g} {th}")


class Quelle(unittest.TestCase):
    def test_paket_fenster_hat_besprechen(self):
        with open(os.path.join(WURZEL, "amw", "workbench", "skript", "08-wissen.js"), encoding="utf-8") as f:
            js = f.read()
        paket = js.split('w.art === "paket"')[1].split("else if (w.art")[0]
        self.assertIn('bspFeld("A", p.id)', paket)

    def test_altes_hinweisfeld_weg(self):
        """TL #49414: das Feld „Ergänzen oder ändern“ im Seitenfenster samt seinen Texten ist entfernt (KR28).
        pjw_als_hinweis, pjw_ergaenzen_ph und pjw_ok_hinweis bleiben: „Bearbeiten“ im Grobplan-Fenster (A2936) nutzt sie."""
        with open(os.path.join(WURZEL, "amw", "workbench", "skript", "08-wissen.js"), encoding="utf-8") as f:
            js = f.read()
        self.assertNotIn("pjw-erg", js)
        for sp in ("de", "en"):
            with open(os.path.join(WURZEL, "amw", "workbench", "texte", f"{sp}.json"), encoding="utf-8") as f:
                texte = f.read()
            for k in ("pjw_ergaenzen", "pjw_mit_hinweis"):
                self.assertNotIn(f'"{k}"', texte, (sp, k))

    def test_altes_formular_weg(self):
        with open(os.path.join(WURZEL, "amw", "workbench", "skript", "24-schritt-konzept.js"), encoding="utf-8") as f:
            js = f.read()
        self.assertNotIn("function pwThemaNeu", js)
        self.assertNotIn("pwThemaNeu", js)


if __name__ == "__main__":
    unittest.main()
