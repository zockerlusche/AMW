"""A2709 (B3041, Marcel 08.12. 19:21; Kleinprobe F5549 „Ja, so ausbauen“): Projektweg durchsichtig.
(1) Konzept zeigt ALLE Themen (auch Entwürfe), Grobplanung ALLE Meilensteine mit Stand (auch die nach dem Grobplan dazugekommenen und
    fertige ohne Pakete), Feinplanung alle Meilensteine mit Plan-Stand und an der Schrittzeile eine Zahl statt „–“ (TL #43689) – eine
    Listen-Funktion für alle drei, Klick ins Seitenfenster.
(2) Abschluss: Knöpfe nur, wenn der Mensch dran ist. Sonst eine Zeile Klartext „wartet auf … – für dich nichts zu tun“, kein gefüllter
    Knopf; Hinweis, Vorbehalte und Knöpfe hinter „Trotzdem selbst entscheiden ›“.
(3) Statustexte in Klartext („Nachweise fehlen noch“ statt „nicht prüfbar, Belege fehlen“).
Bilder PC/Handy hell/dunkel über AMW_RUNDGANG_BILDER."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import json
import os
import unittest
from unittest import mock

from amw import abschlusslage, db, projektweg_seite, themen
from tests.test_a2082_abschlusslage import Seite

KARTE = "document.querySelector('.pjw-ab-karte')"
SELBST = f"{KARTE}.querySelector('details.pjw-selbst')"


class Durchsichtig(Seite):
    LEAD = True

    def daten(self):
        p = mock.patch.object(abschlusslage, "pruefer_geht", return_value=True)          # wie live: der Prüfer kann laufen, also ist der Lead dran
        p.start()
        self.addCleanup(p.stop)
        super().daten()
        with db.schreiben(self.con):                                                       # ein alter Meilenstein aus dem Bestand: fertig, ohne Pakete
            self.alt = db.einfuegen(self.con, "bogen", projekt_id=self.pid, nr=9, titel="Alter Meilenstein", status="fertig",
                                    angelegt_von="TL", angelegt_utc="2026-01-01T08:00:00Z", fertig_utc="2026-01-02T08:00:00Z")
        self.entwurf = themen.neu(self.con, self.pid, "TL", "Vorgaben je Agent (Entwurf)", pfleger="TL")

    def schritt(self, s):
        self.oeffnen("projektweg", "document.querySelector('.pjw-schritt')")
        self.tab.js(f"zustand.pwSicht = PW_SCHRITTE.indexOf('{s}'); zustand.pwOffen = true; pwStand = null; zeige('projektweg', true)")
        self.warten(f"document.querySelector('.pjw-ast[data-schritt={s}].auf .pjw-ast-inhalt')")

    def zeile(self, s):
        # A2935: der Wert steht im Kopf des gewählten Schritts, an der Kachel nur die offene Zahl
        return self.tab.js(f"document.querySelector('.pjw-kachel[data-schritt={s}]').innerText + ' ' + "
                           f"(document.querySelector('.pjw-ast[data-schritt={s}] .pjw-ast-leiste')?.innerText || '')")

    # --- Server ------------------------------------------------------------------------------------

    def test_server_alle_meilensteine_und_plan_stand(self):
        d = projektweg_seite.daten(self.con, self.pid)
        alle = {m["nr"]: m for m in d["grob"]["alle"]}
        self.assertEqual(sorted(alle), [1, 2, 3, 9])                                       # auch der alte, fertige ohne Pakete
        self.assertEqual((alle[9]["status"], alle[9]["pakete"]), ("fertig", 0))
        self.assertEqual((alle[1]["pakete"], alle[1]["fertig"]), (5, 5))
        m1 = next(m for m in d["fein"]["meilensteine"] if m["nr"] == 1)
        self.assertTrue(m1["frei"])
        self.assertTrue(m1["frei_utc"])                                                    # Plan freigegeben am …

    # --- (1) Listen -------------------------------------------------------------------------------

    def test_konzept_alle_themen_auch_entwurf(self):
        self.schritt("konzept")
        self.assertTrue(self.tab.js(f"!!document.querySelector('.pjw-ast[data-schritt=konzept] .pjw-zeile[data-th=\"{self.entwurf}\"]')"))
        self.assertEqual(self.tab.js("document.querySelectorAll('.pjw-ast[data-schritt=konzept] .pjw-zeile').length"),
                         self.con.execute("SELECT count(*) FROM thema WHERE projekt_id = ?", (self.pid,)).fetchone()[0])

    def test_grob_zaehlt_alle_meilensteine_mit_stand(self):
        """A2936 (TH200 E9): nach dem Anlegen zeigt die Grobplanung nur das Delta – die Zahl im Kopf zählt weiter alle (auch den alten,
        fertigen); die ganze Liste steht in der Feinplanung (test_fein_zahl_statt_strich_und_alle_meilensteine)."""
        self.schritt("grob")
        self.assertIn("4 Meilensteine · 1 fertig", self.zeile("grob"))
        self.assertEqual(self.tab.js("document.querySelectorAll('.pjw-ast[data-schritt=grob] .pjw-ms-alle .pjw-zeile').length"), 0)
        self.assertFalse(self.tab.js("!!document.querySelector('.pjw-ast[data-schritt=grob] .sg-liste')"))   # ohne Delta kein leerer Rahmen

    def test_fein_zahl_statt_strich_und_alle_meilensteine(self):
        self.schritt("fein")
        self.assertIn("1 Plan freigegeben · 0 warten", self.zeile("fein"))
        rest = self.tab.js("[...document.querySelectorAll('.pjw-fein-alle .pjw-zeile')].map(e => e.innerText.replace(/\\s+/g, ' '))")
        self.assertTrue(any(r.startswith("M1 ") and "5 Pakete" in r for r in rest), rest)
        self.assertTrue(any(r.startswith("M9 ") for r in rest), rest)                       # nichts rutscht heraus
        self.tab.js("[...document.querySelectorAll('.pjw-fein-alle .pjw-zeile')].find(e => e.innerText.replace(/\\s+/g, ' ').startsWith('M9 ')).click()")   # Klick → Seitenfenster
        self.warten("document.querySelector('#pjw-fenster .pjw-fenster')")
        self.assertIn("Alter Meilenstein", self.tab.js("document.querySelector('#pjw-fenster').innerText"))

    # --- (2)+(3) Abschluss --------------------------------------------------------------------------

    def test_abschluss_ohne_knopf_wenn_nicht_dran(self):
        self.schritt("abschluss")
        karte = self.tab.js(f"{KARTE}.innerText")
        self.assertIn("wartet auf den Lead: er lässt die Prüfung laufen – für dich nichts zu tun", karte)
        self.assertIn("Prüfung noch offen", karte)                                         # Klartext statt „Prüfung fehlt“
        self.assertNotIn("wartet auf dich", karte + self.zeile("abschluss"))
        self.assertFalse(self.tab.js("!!document.querySelector('.pjw-kachel[data-schritt=abschluss] .pjw-dich')"))
        sichtbar = f"[...{KARTE}.querySelectorAll('button, textarea')].filter(b => b.checkVisibility())"
        self.assertEqual(self.tab.js(f"{sichtbar}.length"), 0)                             # kein Knopf, kein Feld zu sehen
        self.assertEqual(self.tab.js("[...document.querySelectorAll('.pjw-ast[data-schritt=abschluss] button.haupt')].filter(b => b.checkVisibility()).length"), 0)
        self.assertEqual(self.tab.js(f"{SELBST}.querySelector('summary').textContent"), "Trotzdem selbst entscheiden ›")
        self.tab.js(f"{SELBST}.querySelector('summary').click()")
        self.warten(f"{SELBST}.open")
        texte = self.tab.js(f"{sichtbar}.map(b => b.textContent)")
        self.assertIn(self.tab.js("t('pjw_a_starten')"), texte)
        self.assertIn(self.tab.js("t('pjw_nacharbeit')"), texte)

    def test_abschluss_bei_dir_wie_bisher(self):
        self.ergebnis()
        self.schritt("abschluss")
        self.assertIn("wartet auf dich", self.tab.js(f"{KARTE}.innerText"))
        self.assertFalse(self.tab.js(f"!!{SELBST}"))                                       # nichts versteckt
        self.assertTrue(self.tab.js("!!document.querySelector('.pjw-ansicht button.haupt')"))

    def test_lage_klartext(self):
        self.schritt("abschluss")
        self.assertEqual(self.tab.js("t('pjw_l_nicht_pruefbar')"), "Nachweise fehlen noch")
        self.assertEqual(self.tab.js("t('pjw_l_grenze')"), "Prüfung pausiert")
        self.assertNotIn("Tagesgrenze", self.tab.js("t('pjw_lw_grenze')"))

    def test_bilder(self):
        for s in ("grob", "fein", "abschluss"):
            for g, t in (("pc", "hell"), ("pc", "dunkel"), ("handy", "hell"), ("handy", "dunkel")):
                self.assertEqual(self.besuchen("projektweg", f"a2709-{s}", bereit="document.querySelector('.pjw-schritt')",
                                               tun=f"zustand.pwSicht = PW_SCHRITTE.indexOf('{s}'); zustand.pwOffen = true; pwStand = null; zeige('projektweg', true)",
                                               danach=f"(e => !!e && (e.scrollIntoView({{ block: 'start' }}), true))(document.querySelector('.pjw-ast[data-schritt={s}].auf .pjw-ast-inhalt'))",
                                               g=g, t=t), [], f"{s} {g} {t}")


class JedeLageHatKlartext(unittest.TestCase):
    """P1717 (TL #43935): jede Lage aus abschlusslage.TEXT hat ihren Kopf-Text (pjw_l_*) und – außer „abnehmbar“, da ist der Mensch
    immer dran – ihre Zeile „wartet auf … – für dich nichts zu tun“ (pjw_lw_*), deutsch und englisch. Eine neue Lage fehlt nie still."""
    def test_texte(self):
        ordner = os.path.join(os.path.dirname(__file__), "..", "amw", "workbench", "texte")
        for sprache in ("de", "en"):
            with open(os.path.join(ordner, f"{sprache}.json"), encoding="utf-8") as f:
                texte = json.load(f)
            for lage in abschlusslage.TEXT:
                self.assertIn(f"pjw_l_{lage}", texte, sprache)
                if lage != "abnehmbar":
                    self.assertIn(f"pjw_lw_{lage}", texte, sprache)
