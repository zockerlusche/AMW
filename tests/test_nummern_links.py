"""A2733 (Marcel 09.12. 17:28, Mockup D3675): jede Nummer M/TH/A/F/D/B ist ein Link – über EINE Stelle (el() → nrKnoten), nur für
Nummern dieses Projekts (/api/nummern); in Knöpfen und Verweisen nie. Klick → Karte im Seitenfenster (/api/karte): Art, Nummer, Titel,
Pfad, Stand, Bezüge; Links in der Karte führen weiter, „‹ zurück zu …“ zurück; bei Zurückgestelltem „Fortsetzen“. Projektweg Schritt 4:
Meilenstein › Thema › Pakete, Pakete ohne Thema unter „ohne Thema“. Zwei Projekte. Bilder PC/Handy hell/dunkel über AMW_RUNDGANG_BILDER."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner

from amw import db, karte, kern, parken, planung, themen
from tests import mit_thema
from tests.rundgang import Rundgang

FENSTER = "document.querySelector('#nr-fenster .nr-karte')"


class NummernLinks(Rundgang):
    def daten(self):
        kern.agent_neu(self.con, self.pid, "CC1")
        self.th = themen.neu(self.con, self.pid, "TL", "Anmeldung", pfleger="CC1")
        self.m = mit_thema.bogen_neu(self.con, self.pid, "TL", "Anmelden", ziel="Z", abnahme="Vorführung")
        planung.bogen_status(self.con, self.pid, kern.ENTWICKLER, self.m, "aktiv")
        self.nr = self.con.execute("SELECT nr FROM bogen WHERE id = ?", (self.m,)).fetchone()[0]
        self.a = planung.schritt_setzen(self.con, self.pid, "TL", titel="Login bauen", bogen_id=self.m, agent="CC1")
        themen.verweise_setzen(self.con, self.pid, "TL", self.a, [self.th])
        self.b = planung.schritt_setzen(self.con, self.pid, "TL", titel="Ohne Thema", bogen_id=self.m, agent="CC1", nach=[self.a])
        self.g = planung.schritt_setzen(self.con, self.pid, "TL", titel="Später", bogen_id=self.m)
        parken.aufgabe_parken(self.con, self.pid, kern.ENTWICKLER, self.g, grund="nach dem Login")
        self.f = kern.frage_neu(self.con, self.pid, "CC1", "entwickler", f"Login mit Firmenkonto? Siehe A{self.a}", [("A", "ja"), ("B", "nein")],
                                "A", "weil", geprueft="keine Treffer", aufgabe_id=self.a)
        with db.schreiben(self.con):
            self.p2 = db.einfuegen(self.con, "projekt", name="Zweites", angelegt_utc=db.jetzt())
        kern.agent_neu(self.con, self.p2, "TL", rolle="lead")
        self.fremd = planung.schritt_setzen(self.con, self.p2, "TL", titel="Fremdes Paket")
        planung.schritt_setzen(self.con, self.pid, "TL", titel=f"Nennt A{self.a} und A{self.fremd}", bogen_id=self.m, agent="CC1")

    def links(self, wo="#inhalt"):
        return self.tab.js(f"[...document.querySelectorAll('{wo} a.nr')].map(a => a.dataset.ref)")

    # --- Server ------------------------------------------------------------------------------------

    def test_server_nummern_und_karten(self):
        n = karte.nummern(self.con, self.pid)
        self.assertTrue(any(lo <= self.a <= hi for lo, hi in n["A"]))
        self.assertFalse(any(lo <= self.fremd <= hi for lo, hi in n["A"]))              # anderes Projekt
        self.assertTrue(any(lo <= self.nr <= hi for lo, hi in n["M"]))
        k = karte.karte(self.con, self.pid, f"A{self.a}")
        self.assertEqual((k["art"], k["titel"]), ("paket", "Login bauen"))
        self.assertEqual(k["pfad"], f"M{self.nr} › TH{self.th} › A{self.a}")
        self.assertIn(["nachfolger", [f"A{self.b}"]], k["listen"])
        self.assertIn(["fragen", [f"F{self.f}"]], k["listen"])
        self.assertEqual(karte.karte(self.con, self.pid, f"A{self.g}")["fortsetzen"], {"art": "aufgabe", "id": self.g})
        m = karte.karte(self.con, self.pid, f"M{self.nr}")
        self.assertIn(["themen", [f"TH{self.th}"]], m["listen"])
        self.assertIn(["zurueck", [f"A{self.g}"]], m["listen"])
        self.assertIn(["meilensteine", [f"M{self.nr}"]], karte.karte(self.con, self.pid, f"TH{self.th}")["listen"])
        self.assertEqual(karte.karte(self.con, self.pid, f"F{self.f}")["frage"]["id"], self.f)
        with self.assertRaises(kern.AmwFehler):
            karte.karte(self.con, self.pid, f"A{self.fremd}")

    # --- Seite -------------------------------------------------------------------------------------

    def oeffnen_ums(self):
        self.oeffnen("projektweg", "document.querySelector('.pjw-schritt') && zustand.start?.nr_bereiche")
        self.tab.js(f"zustand.pwSicht = PW_SCHRITTE.indexOf('umsetzung'); zustand.pwOffen = true; zustand.pwUms = {self.m}; pwStand = null; zeige('projektweg', true)")
        self.warten("document.querySelector('.pjw-th-baum')")

    def test_zentrale_funktion_nur_eigene_nummern_nicht_in_knoepfen(self):
        self.oeffnen_ums()
        self.assertEqual(self.tab.js(f"nrKnoten('vgl. A{self.a} und A{self.fremd}').filter(n => n.nodeName === 'A').map(a => a.dataset.ref)"), [f"A{self.a}"])
        self.assertEqual(self.tab.js(f"el('button', {{}}, 'A{self.a}').querySelectorAll('a').length"), 0)       # Knopf: kein Link
        self.assertEqual(self.tab.js(f"el('button', {{}}, el('span', {{}}, 'A{self.a}')).querySelectorAll('a').length"), 0)
        self.assertEqual(self.tab.js(f"el('span', {{}}, 'A{self.a}').querySelectorAll('a.nr').length"), 1)
        self.assertNotIn(f"A{self.fremd}", self.links())
        self.assertEqual(self.tab.js("document.querySelectorAll('button a.nr, a a.nr, summary a.nr.x').length"), 0)

    def test_themen_baum_im_schritt_4(self):
        self.oeffnen_ums()
        gruppen = self.tab.js("[...document.querySelectorAll('.pjw-th-gruppe')].map(g => [g.dataset.thema, g.querySelector('summary').textContent])")
        self.assertEqual([g[0] for g in gruppen], [str(self.th), ""])                                         # „ohne Thema“ zuletzt
        self.assertIn("Anmeldung", gruppen[0][1])
        self.assertIn("ohne Thema", gruppen[1][1])

    def test_karte_weiter_und_zurueck(self):
        self.oeffnen_ums()
        self.tab.js(f"document.querySelector('.pjw-th-gruppe a.nr[data-ref=\"TH{self.th}\"]').click()")   # die Nummer im Themen-Baum
        self.warten(f"{FENSTER} && {FENSTER}.dataset.ref === 'TH{self.th}'")
        self.tab.js(f"{FENSTER}.querySelector('a.nr[data-ref=\"A{self.a}\"]').click()")
        self.warten(f"{FENSTER} && {FENSTER}.dataset.ref === 'A{self.a}'")
        text = self.tab.js(f"{FENSTER}.innerText")
        for teil in ("Login bauen", "Paket", f"TH{self.th}", f"A{self.b}"):
            self.assertIn(teil, text)
        self.tab.js(f"{FENSTER}.querySelector('a.nr[data-ref=\"A{self.b}\"]').click()")              # weiter
        self.warten(f"{FENSTER} && {FENSTER}.dataset.ref === 'A{self.b}'")
        self.assertIn(f"A{self.a}", self.tab.js(f"{FENSTER}.querySelector('.nr-zurueck').textContent"))
        self.tab.js(f"{FENSTER}.querySelector('.nr-zurueck').click()")                                 # zurück
        self.warten(f"{FENSTER} && {FENSTER}.dataset.ref === 'A{self.a}'")
        self.tab.js(f"{FENSTER}.querySelector('.pjw-zu').click()")
        self.warten("!document.querySelector('#nr-fenster')")

    def test_karte_fortsetzen(self):
        self.oeffnen_ums()
        self.tab.js(f"karteOeffnen('A{self.g}')")
        self.warten(f"{FENSTER} && {FENSTER}.querySelector('[data-eg=fortsetzen]')")
        self.tab.js(f"{FENSTER}.querySelector('[data-eg=fortsetzen]').click()")
        import time
        ende = time.time() + 8
        while time.time() < ende and self.con.execute("SELECT einstufung FROM aufgabe WHERE id = ?", (self.g,)).fetchone()[0] == "geparkt":
            time.sleep(0.2)
        self.assertEqual(self.con.execute("SELECT einstufung FROM aufgabe WHERE id = ?", (self.g,)).fetchone()[0], "aktiv")

    def test_links_auch_in_nachrichten(self):
        with db.schreiben(self.con):
            kern._posten(self.con, self.pid, "CC1", kern.ENTWICKLER, "info", f"A{self.a} fertig", f"Siehe A{self.a} und A{self.fremd}")
        self.oeffnen("nachrichten", "zustand.start?.nr_bereiche && document.querySelector('#inhalt')")
        self.warten(f"[...document.querySelectorAll('#inhalt a.nr')].some(a => a.dataset.ref === 'A{self.a}')", 15)
        self.assertNotIn(f"A{self.fremd}", self.links())                                                # anderes Projekt: Text

    def test_bilder(self):
        for g, t in (("pc", "hell"), ("pc", "dunkel"), ("handy", "hell"), ("handy", "dunkel")):
            self.assertEqual(self.besuchen("projektweg", "a2733-karte", bereit="document.querySelector('.pjw-schritt') && zustand.start?.nr_bereiche",
                                           tun=f"zustand.pwSicht = PW_SCHRITTE.indexOf('umsetzung'); zustand.pwOffen = true; zustand.pwUms = {self.m}; pwStand = null; zeige('projektweg', true); karteOeffnen('A{self.a}')",
                                           danach=f"!!{FENSTER}", g=g, t=t), [], f"{g} {t}")
