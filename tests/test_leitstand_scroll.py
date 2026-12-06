"""A2217 (Marcels Bild 12:29, TL #35204, CCamwTL #37288): (1) Der Leitstand springt beim stillen Nachladen nicht – die Scroll-Stelle
bleibt, nur geänderte Karten werden ausgetauscht (gleiche bleiben dasselbe Element). (2) „Als Nächstes“ nennt bei einem Paket,
dessen Start der Wächter abgewiesen hat, den Grund: „wartet: Headless gesperrt (Regel 8)“, bei einer Pause mit Ende „bis …“."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import time
import unittest
from unittest import mock

from amw import db, kern
from tests import test_leitstand_daten as daten_test
from tests import test_a2214_jetzt_seite as jetzt_seite   # A2442: Modul, nicht die Klasse – sonst läuft Jetzt hier noch einmal

FERTIG = "document.querySelector('.ls-zahlen:not(.platz)') && document.querySelector('.ls-pakete:not(.platz)')"   # A2374: Endzustand
KARTE = "document.querySelector('#team [data-k={k}]')"   # A2374: Team-Zeile statt Jetzt-Karte; A2381: je Agent (der Paket-Titel steht nicht mehr darin)
GEAENDERT = "[...document.querySelectorAll('#team [data-k=CC1]')].find(k => k.innerText.includes('Gedächtnis {n} %'))"


def gedaechtnis(con, k, n):
    """A2381 (Mockup v5): die Team-Zeile zeigt Fakten – geändert wird hier das Gedächtnis des Agenten statt des Paket-Titels."""
    with db.schreiben(con):
        con.execute("UPDATE sitzung SET kontext_prozent = ? WHERE agent_id = (SELECT id FROM agent WHERE kennung = ?)", (n, k))
MERKEN = """(() => { for (const e of document.querySelectorAll('#inhalt *')) e.__alt = true;
  window.__lagen = []; const merk = () => window.__lagen.push([document.querySelector('#inhalt').scrollTop, Math.round(scrollY)]);
  addEventListener('scroll', merk, true); window.__merk = merk; return true; })()"""


class Nachladen(jetzt_seite.Jetzt):
    def setUp(self):
        super().setUp()
        p = mock.patch("amw.platte.laufwerke", return_value=[])                  # nicht das echte Laufwerk dieses PCs
        p.start()
        self.addCleanup(p.stop)

    def test_alle_drei_still_und_hintergrund(self):
        self.skipTest("geerbt – läuft in test_a2214_jetzt_seite")

    def lage(self):
        return self.tab.js("[document.querySelector('#inhalt').scrollTop, Math.round(scrollY)]")

    def test_gescrollt_eine_karte_geaendert(self):
        for g, n in (("pc", 41), ("handy", 42)):
            with self.subTest(g=g):
                self.groesse(g)
                self.oeffnen("start", FERTIG)
                self.stabil(FERTIG)
                self.tab.js("document.querySelector('.ls-pakete').scrollIntoView({ block: 'start' }); true")
                vorher = self.lage()
                self.assertGreater(max(vorher), 0, g)                                   # wirklich gescrollt
                self.assertTrue(self.tab.js(MERKEN))
                gedaechtnis(self.con, "CC1", n)
                self.tab.js("zeige('start', true); true")
                self.warten(f"!!{GEAENDERT.format(n=n)} && !document.querySelector('main[aria-hidden]')", 15)
                self.assertEqual(self.lage(), vorher, g)                                # Scroll-Stelle unverändert …
                self.assertEqual(self.tab.js("window.__lagen.filter(l => l[0] !== %d || l[1] !== %d).length" % tuple(vorher)), 0, g)   # … auch zwischendurch
                self.assertFalse(self.tab.js(f"{KARTE.format(k='CC1')}.__alt === true"), g)    # die geänderte Karte ist neu
                gleich = [self.tab.js(f"{KARTE.format(k=k)}.__alt === true") for k in ("CC2", "CC3")]
                self.assertTrue(any(gleich), (g, gleich))           # die anderen bleiben dieselben Elemente (eine kann über die Minutengrenze „seit …“ ändern)
                self.assertTrue(self.tab.js("document.querySelector('.ls-zahlen-platz').__alt === true"), g)   # der Platz der Zahlen-Zeile bleibt

    def test_offenes_seitenfenster_bleibt(self):
        self.groesse("pc")
        self.oeffnen("start", FERTIG)
        self.stabil(FERTIG)
        self.tab.js("lsFenster('Probe', []); true")
        self.tab.js("zeige('start', true); true")
        time.sleep(1)
        self.warten("!document.querySelector('main[aria-hidden]')", 10)
        self.assertTrue(self.tab.js("!!document.getElementById('ls-fenster')"))
        self.assertEqual(self.tab.js("document.querySelectorAll('#inhalt').length"), 1)


FRAGE = "document.querySelector('#fuer-dich .fd-frage')"
LADER = """(() => { window.__lader = 0; new MutationObserver(() => { if (document.getElementById('ladeanzeige')) window.__lader++; })
  .observe(document.body, { childList: true }); return true; })()"""


class FuerDichTakt(Nachladen):
    """TH156 Regel 10 (W2530, CCamwTL #37740): eine Takt-Runde mit aufgeklappter Frage in „Für dich“ – sie bleibt offen, ohne Ladeanzeige
    und ohne Springen; was der Mensch gerade schreibt, bleibt stehen, auch wenn sich die Frage geändert hat; danach kommt die Änderung."""
    def test_gescrollt_eine_karte_geaendert(self):
        self.skipTest("geerbt – läuft in Nachladen")

    def test_offenes_seitenfenster_bleibt(self):
        self.skipTest("geerbt – läuft in Nachladen")

    def daten(self):
        super().daten()
        self.fid = kern.frage_neu(self.con, self.pid, "CC1", "entwickler", "Welche Farbe bekommt das Warnsymbol?", [("A", "rot"), ("B", "gelb")],
                                  "A", "weil", geprueft="keine Treffer")
        with db.schreiben(self.con):
            self.con.execute("UPDATE frage SET an = 'entwickler' WHERE id = ?", (self.fid,))

    def takt(self, kurz):
        with db.schreiben(self.con):
            self.con.execute("UPDATE frage SET kurz = ? WHERE id = ?", (kurz, self.fid))
        self.tab.js("zeige(zustand.sicht, true); true")
        time.sleep(1)
        self.warten("!document.querySelector('main[aria-hidden]')", 15)

    def test_aufgeklappte_frage_bleibt(self):
        for g in ("pc", "handy"):
            with self.subTest(g=g):
                self.groesse(g)
                zeile = f"document.querySelector('#fuer-dich .fd-zeile[data-id=F{self.fid}]')"
                self.oeffnen("fuerdich", zeile)
                self.stabil(zeile)
                self.tab.js(f"document.querySelector('#fuer-dich .fd-zeile[data-id=F{self.fid}]').click(); true")
                self.warten(f"{FRAGE} && {FRAGE}.querySelector('textarea')")
                self.tab.js(f"{{ {FRAGE}.scrollIntoView({{ block: 'center' }}); const n = {FRAGE}.querySelector('textarea'); n.focus(); n.value = 'mein Text'; }}"
                            " true")
                vorher = self.lage()
                self.assertTrue(self.tab.js(MERKEN))
                self.assertTrue(self.tab.js(LADER))
                self.takt(f"Welche Farbe bekommt das Warnsymbol jetzt {g}?")         # die Frage ändert sich, während du schreibst
                self.assertTrue(self.tab.js(f"{FRAGE}.__alt === true"), g)           # dieselbe Karte, offen …
                self.assertEqual(self.tab.js(f"{FRAGE}.querySelector('textarea').value"), "mein Text", g)   # … mit deinem Text
                self.assertEqual(self.lage(), vorher, g)                            # kein Springen
                self.assertEqual(self.tab.js("window.__lader"), 0, g)               # keine Ladeanzeige im Takt
                self.tab.js(f"{{ const n = {FRAGE}.querySelector('textarea'); n.value = ''; n.blur(); }} true")   # fertig geschrieben (leer)
                self.assertNotIn(f"jetzt {g}", self.tab.js(f"{FRAGE}.querySelector('h3').textContent"), g)   # bis hierhin die alte Frage
                ende = f"Welche Farbe bekommt das Warnsymbol am Ende {g}?"          # je Größe eigener Text: die Runde Handy belegt die Änderung selbst
                self.takt(ende)
                # jetzt kommt die Änderung – weiter aufgeklappt; textContent, nicht innerText: die Überschrift steht in Großbuchstaben (CSS)
                self.warten(f"{FRAGE} && {FRAGE}.querySelector('h3').textContent === {ende!r}", 10)
                self.assertTrue(self.tab.js(f"document.querySelector('#fuer-dich .fd-zeile[data-id=F{self.fid}]').classList.contains('an')"), g)
                self.assertEqual(self.tab.js("window.__lader"), 0, g)


class Ueberlappen(Nachladen):
    """L4885 (echte Daten, Abrufe ~3 s): zwei stille Neubauten hintereinander – der abgebrochene zeichnet nicht weiter, der zweite
    kommt an; und endet ein Zeichnen nie, hängt kein unsichtbarer Schatten: die sichtbare Seite bleibt #inhalt."""
    def test_gescrollt_eine_karte_geaendert(self):
        self.skipTest("geerbt – läuft in Nachladen")

    def test_rundgang(self):
        self.skipTest("geerbt – läuft in Nachladen (gleiche Daten)")      # A2442

    def test_offenes_seitenfenster_bleibt(self):
        self.skipTest("geerbt – läuft in Nachladen")

    def test_zwei_neubauten_hintereinander(self):
        for g in ("pc", "handy"):
            with self.subTest(g=g):
                self.groesse(g)
                self.oeffnen("start", FERTIG)
                self.stabil(FERTIG)
                n = 43 if g == "pc" else 44
                gedaechtnis(self.con, "CC1", n)
                # feste Reihenfolge wie bei echten Daten (L4885): die Antwort des abgebrochenen Neubaus kommt, während der zweite noch wartet
                self.tab.js("""{ const f = window.__fetchEcht ||= window.fetch; let n = 0;
                  window.fetch = function (u, ...r) { const w = String(u).includes('/api/start') ? [300, 1500][n++] : 0;
                    if (n >= 2) window.fetch = f;
                    return w ? new Promise(ok => setTimeout(ok, w)).then(() => f.call(this, u, ...r)) : f.call(this, u, ...r); }; } true""")
                # der 15-s-Takt baut sonst selbst neu und rettet die Seite (L4909: Gegenprobe blieb grün) – hier zählt der zweite Neubau
                self.tab.js("window.__stoerfreiEcht ||= stoerfrei; stoerfrei = () => false; true")
                try:
                    self.tab.js("window.__fertig2 = false; zeige('start', true); zeige('start', true).then(() => { window.__fertig2 = true; }); true")   # der zweite bricht den ersten ab
                    self.warten("window.__fertig2 === true", 15)                    # … und kommt selbst an
                    self.assertTrue(self.tab.js(f"!!{GEAENDERT.format(n=n)} && !document.querySelector('main[aria-hidden]')"), g)
                    self.assertEqual(self.tab.js("document.querySelectorAll('#inhalt').length"), 1, g)
                    self.assertEqual(self.tab.js("document.querySelectorAll('main').length"), 1, g)
                finally:
                    self.tab.js("stoerfrei = window.__stoerfreiEcht; true")

    def test_zeichnen_endet_nie(self):
        self.groesse("pc")
        self.oeffnen("start", FERTIG)
        self.stabil(FERTIG)
        self.tab.js("document.querySelector('#inhalt').__alt = true; LS_GRENZE_MS = 800; lsStillTauschen(veraltet); true")
        self.assertTrue(self.tab.js("!!document.querySelector('main[aria-hidden]')"))       # der Schatten steht …
        time.sleep(1.5)
        self.assertFalse(self.tab.js("!!document.querySelector('main[aria-hidden]')"))      # … und ist nach der Grenze weg
        self.assertTrue(self.tab.js("document.querySelector('#inhalt').__alt === true"))     # die sichtbare Seite ist wieder #inhalt
        self.assertEqual(self.tab.js("document.querySelectorAll('main').length"), 1)
        self.tab.js("LS_GRENZE_MS = 30000; true")


class Gesperrt(daten_test.Grund):
    """„Als Nächstes“: der jüngste Wächter-Eintrag des Pakets ist eine Abweisung → gesperrt mit Regel (und bis bei einer Pause)."""

    def setUp(self):
        super().setUp()
        self.m = self.meilenstein("Bauen")
        self.h = self.paket("Headless jetzt", p=True, bogen=self.m)

    def paket_daten(self):
        return {p["nummer"]: p for g in self.d()["als_naechstes"] for p in g["pakete"]}[f"A{self.h}"]

    def test_regel_8(self):
        self.assertIsNone(self.paket_daten()["gesperrt"])
        self.ereignis("waechter", daten_test.um(-5), f"A{self.h} nicht gestartet, Regel 8: Wochenlimit 96 %", aufgabe=self.h)
        self.assertEqual(self.paket_daten()["gesperrt"], {"regel": 8, "bis": None})

    def test_pause_mit_ende(self):
        self.ereignis("waechter", daten_test.um(-5), f"A{self.h} nicht gestartet, Regel 9: Pause", aufgabe=self.h)
        with mock.patch("amw.waechter.zustand", return_value={"wartung": None, "pause": {"grund": "x", "bis": "2030-01-01T18:00:00Z"}}):
            self.assertEqual(self.paket_daten()["gesperrt"], {"regel": 9, "bis": "2030-01-01T18:00:00Z"})

    def test_danach_darf_starten_nicht_mehr_gesperrt(self):
        self.ereignis("waechter", daten_test.um(-9), f"A{self.h} nicht gestartet, Regel 8: Wochenlimit", aufgabe=self.h)
        self.ereignis("waechter", daten_test.um(-2), f"A{self.h} darf starten – Wochenwechsel", aufgabe=self.h)
        self.assertIsNone(self.paket_daten()["gesperrt"])

    def test_offener_grund_geht_vor(self):
        self.ereignis("waechter", daten_test.um(-5), f"A{self.h} nicht gestartet, Regel 8: Wochenlimit", aufgabe=self.h)
        with db.schreiben(self.con):
            db.einfuegen(self.con, "wartegrund", projekt_id=self.pid, aufgabe_id=self.h, art="lauf", bezug="L7", angelegt_utc=db.jetzt(),
                         angelegt_von="TL")
        p = self.paket_daten()
        self.assertEqual((p["wartet_grund"], p["gesperrt"]), ("L7", None))


class GesperrtSeite(jetzt_seite.Jetzt):
    def setUp(self):
        super().setUp()
        p = mock.patch("amw.platte.laufwerke", return_value=[])
        p.start()
        self.addCleanup(p.stop)

    def test_alle_drei_still_und_hintergrund(self):
        self.skipTest("geerbt – läuft in test_a2214_jetzt_seite")

    def daten(self):
        super().daten()
        from amw import arbeitspaket, planung
        b = self.con.execute("SELECT id FROM bogen WHERE projekt_id = ? ORDER BY id LIMIT 1", (self.pid,)).fetchone()[0]
        self.h = planung.schritt_setzen(self.con, self.pid, "TL", titel="Headless gesperrt", groesse="S", art="mechanisch", bogen_id=b)
        arbeitspaket.setzen(self.con, self.pid, "TL", self.h, art="p")
        with db.schreiben(self.con):
            db.einfuegen(self.con, "plan_ereignis", projekt_id=self.pid, zeit_utc=db.jetzt(), von="AMW", art="waechter", aufgabe_id=self.h,
                         text=f"A{self.h} nicht gestartet, Regel 8: Wochenlimit 96 %")

    def test_als_naechstes_nennt_den_grund(self):
        for g in ("pc", "handy"):
            with self.subTest(g=g):
                self.groesse(g)
                self.oeffnen("start", FERTIG)
                zeile = f"document.querySelector('.ls-pakete .ls-pk[data-nr=A{self.h}]')"          # A2374: Pakete statt Ablauf
                self.warten(f"{zeile} && {zeile}.innerText.includes('gesperrt (Regel 8)')", 10)
                self.assertEqual(self.tab.js(f"{zeile}.querySelector('.wer').textContent"), "Headless", g)   # A2433: der Agent steht vorn


if __name__ == "__main__":
    unittest.main()
