"""Seitenwechsel während des Ladens (A1907, Befund L2882): Was eine Seite vor einem Wechsel angefragt hat und erst danach
ankommt, zeichnet nicht mehr über die gewählte Seite. Die Startseite antwortet hier künstlich langsam (/api/start 1,5 s);
wer währenddessen wechselt – gleich beim ersten Laden oder später –, behält die gewählte Seite. Die Kopfzeile kommt trotzdem.
PC und Handy."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import time
import unittest

from amw import kern, themen
from tests.rundgang import Rundgang
from tests.test_aktualisieren import seitenzustand

LANGSAM_MS = 1500
# vor jeder Seite: /api/start antwortet langsam, wenn die Adresse „langsam“ enthält oder window.__langsam gesetzt ist; mit
# „nurerst“ nur der erste Abruf (das erste Laden), spätere sind schnell; window.__langsamWeg: ein beliebiger Weg
LANGSAM = ("(() => { const f = window.fetch; window.fetch = (u, ...r) => ((/\\/api\\/start/.test(String(u)) &&"
           " (window.__langsam || location.search.includes('langsam')"
           "  || (location.search.includes('nurerst') && !window.__erst && (window.__erst = true))))"
           " || (window.__langsamWeg && String(u).includes(window.__langsamWeg)))"
           f" ? new Promise(ok => setTimeout(ok, {LANGSAM_MS})).then(() => f(u, ...r)) : f(u, ...r); }})()")
# der Takt mitten im ersten Laden: 300 ms nach dem ersten (langsamen) /api/start zeichnet er still „start“ – sicher, bevor
# das erste Laden fertig ist, auch wenn der Rechner ausgelastet ist (vom Test aus gerufen kam er unter Last zu spät, L2942)
TAKT = ("(() => { const f = window.fetch; window.fetch = (u, ...r) => { if (location.search.includes('takt') && !window.__taktGeplant"
        " && String(u).includes('/api/start')) { window.__taktGeplant = true;"
        " setTimeout(() => { window.__takt = String(zustand.sicht); void zeige('start', true); }, 300); } return f(u, ...r); }; })()")
# A2359 (L5137, Spur): der Takt schon während /api/projekte – vor dem Lesen der Adresse. Das erste /api/projekte antwortet langsam,
# 300 ms danach schlägt der Takt (taktSchlag; ein Stand ohne ihn: was der alte Takt tat – still „start“ zeichnen)
TAKT_VOR_ADRESSE = ("(() => { const f = window.fetch; window.fetch = (u, ...r) => { if (location.search.includes('vorher')"
                    " && !window.__taktGeplant && String(u).includes('/api/projekte')) { window.__taktGeplant = true;"
                    " setTimeout(() => { window.__takt = String(zustand.sicht); typeof taktSchlag === 'function' ? void taktSchlag()"
                    " : void zeige('start', true); }, 300);"
                    f" return new Promise(ok => setTimeout(ok, {LANGSAM_MS})).then(() => f(u, ...r)); }} return f(u, ...r); }}; }})()")


class Seitenwechsel(Rundgang):
    def daten(self):
        kern.agent_neu(self.con, self.pid, "CC1")
        themen.neu(self.con, self.pid, "TL", "Anmeldung", pfleger="CC1")
        kern.posten(self.con, self.pid, "CC1", kern.ENTWICKLER, "info", "Hallo aus dem Test")

    def setUp(self):
        super().setUp()
        self.tab.senden("Page.addScriptToEvaluateOnNewDocument", source=LANGSAM)

    def ueberschrift(self):
        return self.tab.js("document.querySelector('#inhalt h1')?.textContent")

    def bleibt(self, h1, liste):
        # A2016: Erst wenn das langsame erste Laden da ist und die Liste danach 0,5 s am Stück steht (ein stilles Neuzeichnen
        # wegen des neuen Stands ist dann vorbei) – eine feste Pause fiel unter Last mitten in dieses Neuzeichnen (L3249/L3261)
        self.stabil(f"!!zustand.start && document.querySelector({liste!r})")
        self.assertEqual(self.ueberschrift(), h1)
        self.assertTrue(self.tab.js(f"!!document.querySelector({liste!r})"), seitenzustand(self))   # A2016: was stattdessen da war
        self.assertEqual(self.tab.js("location.hash"), "#" + self.tab.js("zustand.sicht"))

    def test_wechsel_beim_ersten_laden(self):
        for g in ("pc", "handy"):
            with self.subTest(g=g):
                self.groesse(g)
                self.tab.senden("Page.navigate", url=f"{self.basis}?langsam=1&g={g}#start")
                self.warten("document.readyState === 'complete' && typeof zeige === 'function'")
                self.tab.js("zeige('themen')")                                                 # Startseite lädt noch
                self.warten("document.querySelector('.th-liste .th-zeile')")
                self.bleibt("Themen", ".th-liste .th-zeile")
                self.assertEqual(self.tab.js("zustand.sicht"), "themen")
                self.warten("!!zustand.start && document.querySelector('#version').textContent.startsWith('v')")   # Kopfzeile kam trotzdem

    def test_takt_beim_ersten_laden_haelt_die_seite_nicht_auf(self):
        """Der Takt zeichnet still „start“, solange das erste Laden noch läuft (L2908: Dokumente kamen nie) – die Seite aus
        der Adresse kommt trotzdem."""
        self.tab.senden("Page.addScriptToEvaluateOnNewDocument", source=TAKT)
        for g in ("pc", "handy"):
            with self.subTest(g=g):
                self.groesse(g)
                self.tab.senden("Page.navigate", url=f"{self.basis}?nurerst=1&takt={g}#themen")
                self.warten("document.readyState === 'complete' && typeof zeige === 'function' && window.__takt !== undefined")
                self.assertNotEqual(self.tab.js("window.__takt"), "themen")   # der Takt kam, bevor das erste Laden die Themen zeigte
                self.warten("document.querySelector('.th-liste .th-zeile')", 10)
                self.bleibt("Themen", ".th-liste .th-zeile")

    def test_takt_vor_dem_lesen_der_adresse_ersetzt_sie_nicht(self):
        """A2359 (L5137: 15,9 s nach dem Laden ersetzte der Takt #einstellungen-freigaben durch #start, das erste Laden las danach
        #start): vor der ersten Sicht zeichnet der Takt nichts – die Seite aus der Adresse kommt."""
        self.tab.senden("Page.addScriptToEvaluateOnNewDocument", source=TAKT_VOR_ADRESSE)
        for g in ("pc", "handy"):
            with self.subTest(g=g):
                self.groesse(g)
                self.tab.senden("Page.navigate", url=f"{self.basis}?vorher={g}#themen")
                self.warten("document.readyState === 'complete' && typeof zeige === 'function' && window.__takt !== undefined")
                self.assertEqual(self.tab.js("window.__takt"), "start")                        # Takt kam vor der ersten Sicht
                self.assertEqual(self.tab.js("location.hash"), "#themen", seitenzustand(self))
                self.warten("document.querySelector('.th-liste .th-zeile')", 10)
                self.bleibt("Themen", ".th-liste .th-zeile")

    def test_wechsel_waehrend_die_startseite_laedt(self):
        for g in ("pc", "handy"):
            with self.subTest(g=g):
                self.groesse(g)
                self.oeffnen("start", "document.querySelector('#inhalt h1')?.textContent === 'Leitstand'")
                self.tab.js("window.__langsam = true; zeige('start'); zeige('nachrichten')")
                self.warten("document.querySelector('.nr-eintrag')")
                self.bleibt("Nachrichten", ".nr-eintrag")
                self.tab.js("window.__langsam = false")

    def test_stiller_wechsel_waehrend_die_startseite_laedt(self):
        """A2411 (L5456, test_a2118_entwurf_warten 5×): Der Leitstand lädt noch (/api/start langsam), da wechselt die Seite still
        zum Projektweg (zeige(…, true) wie aus Wissen/Themen). Der Leitstand zeichnete danach über den Projektweg, und dessen eigener
        Abruf galt als veraltet – Adresse #projektweg, Inhalt Leitstand. Der Projektweg bleibt."""
        for g in ("pc", "handy"):
            with self.subTest(g=g):
                self.groesse(g)
                self.oeffnen("themen", "document.querySelector('.th-liste .th-zeile')")   # nicht vom Leitstand aus: dort tauscht er
                self.tab.js("window.__langsam = true; zeige('start'); window.__langsamWeg = '/api/projektweg'; void zeige('projektweg', true)")
                self.warten("document.querySelector('#inhalt .pjw-seite')")
                self.bleibt("Projektweg", "#inhalt .pjw-seite")
                self.tab.js("window.__langsam = false; window.__langsamWeg = null")

    def test_oeffnen_wartet_auf_die_erste_sicht(self):
        """A2359 (L5376, test_a2118_entwurf_warten 4×): oeffnen() kam schon bei readyState „complete“ zurück, die erste Sicht
        rief das Laden aber erst nach /api/projekte und dem Kopf. Ein stilles zeige() des Tests in dieser Lücke zählt nicht als
        Wechsel – das erste Laden zeichnete danach „start“ darüber (Adresse #start, Leitstand statt Projektweg). Die Lücke liegt
        zwischen dem Lesen der Adresse (nach /api/projekte) und dem Kopf (/api/start): hier antwortet das erste /api/start
        langsam; die Seite, die der Test danach still zeigt, bleibt."""
        kennung = self.tab.senden("Page.addScriptToEvaluateOnNewDocument", source="window.__langsamWeg = '/api/start'")
        try:
            for g in ("pc", "handy"):
                with self.subTest(g=g):
                    self.groesse(g)
                    self.oeffnen("start")
                    self.tab.js("window.__langsamWeg = null; void zeige('themen', true)")
                    self.warten("document.querySelector('.th-liste .th-zeile')")
                    self.bleibt("Themen", ".th-liste .th-zeile")
        finally:
            self.tab.senden("Page.removeScriptToEvaluateOnNewDocument", identifier=(kennung or {}).get("identifier", ""))

    def test_reiter_wechsel_waehrend_der_vorige_laedt(self):
        """Arbeit: „Listen“ lädt langsam, sofort „Eingang“ (Pool) – das Listen-Ergebnis hängt sich nicht an (A1903-Verdacht)."""
        for g in ("pc", "handy"):
            with self.subTest(g=g):
                self.groesse(g)
                self.oeffnen("arbeit", "document.querySelector('#inhalt .reiter')")
                self.tab.js("window.__langsamWeg = '/api/listen'; zustand.arbeit.sicht = 'listen'; sichtArbeit();"
                            " zustand.arbeit.sicht = 'pool'; sichtArbeit()")
                self.warten("document.querySelector('#inhalt .liste, #inhalt .leer')")
                time.sleep(LANGSAM_MS / 1000 + 1)
                self.assertFalse(self.tab.js("!!document.querySelector('#inhalt .board.listen')"))
                self.assertEqual(self.tab.js("zustand.arbeit.sicht"), "pool")
                self.tab.js("window.__langsamWeg = null")

    def test_dialog_kommt_trotz_neuzeichnen(self):
        """Dialoge holen ohne Lade-Nummer: zeichnet die Seite still neu, während ein Dialog lädt, öffnet er trotzdem."""
        self.groesse("pc")
        self.oeffnen("themen", "document.querySelector('.th-liste .th-zeile')")
        tid = self.con.execute("SELECT id FROM thema ORDER BY id LIMIT 1").fetchone()[0]
        self.tab.js(f"window.__langsamWeg = '/api/thema?id='; themaDialog({tid}); zeige('themen', true)")
        self.warten("document.querySelector('.dialog-hg .dialog-zu')")
        self.tab.js("window.__langsamWeg = null")

    def test_stilles_neuzeichnen_bleibt(self):
        """Das stille Neuzeichnen derselben Seite (Takt, nach einer Aktion) ist kein Wechsel: es kommt an."""
        self.groesse("pc")
        self.oeffnen("themen", "document.querySelector('.th-liste .th-zeile')")
        themen.neu(self.con, self.pid, "TL", "Zweites Thema", pfleger="CC1")
        self.tab.js("zeige('themen', true)")
        self.warten("document.querySelector('.th-liste').innerText.includes('Zweites Thema')")


if __name__ == "__main__":
    unittest.main()
