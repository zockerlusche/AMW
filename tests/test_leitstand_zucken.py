"""A2366 (Nachtrag A2217, Marcel 18:30, Fotos D2623–D2626): der Leitstand zuckt im Takt nicht. Mit langsamen Abrufen (2,5 s je
/api/…, wie echte Daten 1–4 s) drei stille Takt-Runden: alle 100 ms an der sichtbaren Seite messen – nie ein Platzhalter („Lädt …“,
„…“: Klasse platz/ls-platz), die Seitenhöhe bleibt gleich, die Scroll-Stelle auch. Der stille Neubau ist erst fertig, wenn seine
Abrufe fertig sind (TH156 Regel 10). A2371: „Für dich“ ist eine eigene Seite – dort kommt die Fragen-Liste zuletzt;
beide Seiten werden gemessen."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
from unittest import mock

from amw import db, kern
from tests import test_a2214_jetzt_seite as jetzt_seite   # A2442: Modul, nicht die Klasse – sonst läuft Jetzt hier noch einmal
from tests.test_leitstand_scroll import FERTIG

# Reihenfolge wie mit echten Daten (L4999): die Fragen-Liste kommt zuletzt – sie wird ohne await geholt (fdMehr)
LANGSAM = """{ const f = window.__fetchEcht ||= window.fetch;
  window.fetch = function (u, ...r) { const s = String(u), w = s.includes('/api/fragen') ? 4000 : s.includes('/api/') ? 1000 : 0;
    return w ? new Promise(ok => setTimeout(ok, w)).then(() => f.call(this, u, ...r)) : f.call(this, u, ...r); }; } true"""
MESSEN = """(() => { const sicht = () => document.querySelector('main:not([aria-hidden])');
  window.__proben = []; clearInterval(window.__messUhr);
  window.__messUhr = setInterval(() => { const m = sicht();
    window.__proben.push({ platz: [...m.querySelectorAll('.platz, .ls-platz')].map(e => e.className + ': ' + e.textContent.trim().slice(0, 30)),
      laedt: m.innerText.includes('Lädt'), hoehe: m.scrollHeight, lage: [m.scrollTop, Math.round(scrollY)] }); }, 100);
  return true; })()"""
RUNDEN = """(async () => { window.__runden = 0;
  for (let i = 0; i < 3; i++) { zustand.leitstand = null; zustand.leitstandSystem = null;   // jede Runde holt wie bei neuem Stempel
    await zeige(zustand.sicht, true); window.__runden = i + 1; }
  })(); true"""
# A2371: je Seite, woran sie fertig ist und wohin gescrollt wird (unten, damit ein Höhensprung die Lage verschiebt)
SEITEN = (("start", FERTIG, "document.querySelector('.ls-pakete')"),                       # A2374: Pakete statt Ablauf
          ("fuerdich", "document.querySelector('#fuer-dich .fd-mehr:not([hidden])')", "document.querySelector('#fuer-dich .fd-mehr')"))


class Zucken(jetzt_seite.Jetzt):
    def setUp(self):
        super().setUp()
        p = mock.patch("amw.platte.laufwerke", return_value=[])                  # nicht das echte Laufwerk dieses PCs
        p.start()
        self.addCleanup(p.stop)

    def daten(self):
        super().daten()
        # eine beantwortete Frage: „Geparkt · Beantwortet“ steht unten in „Für dich“ – fdMehr holt sie ohne await (L4999: 5261 → 5233 px)
        fid = kern.frage_neu(self.con, self.pid, "TL", "entwickler", "Schon beantwortet?", [("A", "ja"), ("B", "nein")], "A", "weil",
                             geprueft="keine Treffer")
        kern.frage_antworten(self.con, self.pid, fid, "option", "A", "seite")

    def test_alle_drei_still_und_hintergrund(self):
        self.skipTest("geerbt – läuft in test_a2214_jetzt_seite")

    def test_langsame_abrufe_kein_platzhalter_keine_hoehe(self):
        for (sicht, bereit, ziel), g in ((s, g) for s in SEITEN for g in ("pc", "handy")):
            with self.subTest(sicht=sicht, g=g):
                g = f"{sicht} {g}"
                self.groesse(g.split()[1])
                self.oeffnen(sicht, bereit)
                self.stabil(bereit)
                self.tab.js(ziel + ".scrollIntoView({ block: 'start' }); true")
                self.assertFalse(self.tab.js("!!document.querySelector('#inhalt .platz, #inhalt .ls-platz')"), g)   # nach dem ersten Laden gefüllt
                self.tab.js(LANGSAM)
                self.tab.js("window.__stoerfreiEcht ||= stoerfrei; stoerfrei = () => false; true")   # nur unsere Runden, nicht der 15-s-Takt
                try:
                    self.assertTrue(self.tab.js(MESSEN))
                    for i in range(3):
                        with db.schreiben(self.con):
                            self.con.execute("UPDATE aufgabe SET titel = ? WHERE id = ?", (f"Anmeldung {g} {i}", self.a["CC1"]))
                    self.tab.js(RUNDEN)
                    self.warten("window.__runden === 3", 90)
                    self.tab.js("clearInterval(window.__messUhr); true")
                    proben = self.tab.js("window.__proben")
                    self.assertGreater(len(proben), 50, g)                                  # wirklich über alle Runden gemessen
                    mit_platz = [p for p in proben if p["platz"] or p["laedt"]]
                    self.assertEqual(mit_platz[:3], [], g)                                  # nie ein Platzhalter sichtbar
                    self.assertEqual(sorted({p["hoehe"] for p in proben}), [proben[0]["hoehe"]], g)     # Höhe gleich
                    self.assertEqual({tuple(p["lage"]) for p in proben}, {tuple(proben[0]["lage"])}, g)   # Scroll-Stelle gleich
                    self.assertFalse(self.tab.js("!!document.querySelector('main[aria-hidden]')"), g)
                finally:
                    self.tab.js("clearInterval(window.__messUhr); stoerfrei = window.__stoerfreiEcht; window.fetch = window.__fetchEcht; true")

    def test_erstes_laden_takt_nicht_leer(self):
        """L5015 (echter Bestand: 15 s leer): der erste Aufbau wartet noch auf /api/start, da zeichnet der 15-s-Takt die Seite
        still (zustand.sicht ist von Anfang an gesetzt). Der stille Tausch darf nicht auf der noch leeren Seite laufen – sie bliebe
        leer, bis auch die langsame Fragen-Liste da ist. Hier: /api/start 3 s, der Takt kommt, während der erste Aufbau wartet.
        A2371: die Fragen-Liste holt nur noch die eigene Seite „Für dich“."""
        self.groesse("pc")
        self.oeffnen("fuerdich", "document.querySelector('#fuer-dich')")
        frueh = """window.__t0 = performance.now(); window.__rahmenDa = null; window.__fragenDa = null; window.__starts = 0;
  { const f = window.fetch;
    window.fetch = function (u, ...r) { const s = String(u), w = s.includes('/api/fragen') ? 4000 : s.includes('/api/start') ? 3000 : s.includes('/api/') ? 1000 : 0;
      if (s.includes('/api/start') && ++window.__starts === 2) setTimeout(() => zeige('fuerdich', true), 300);   // der Takt mitten im ersten Aufbau
      const x = w ? new Promise(ok => setTimeout(ok, w)).then(() => f.call(this, u, ...r)) : f.call(this, u, ...r);
      return s.includes('/api/fragen') ? x.then(y => { window.__fragenDa ??= performance.now() - window.__t0; return y; }) : x; }; }
  new MutationObserver(() => { const m = document.querySelector('main:not([aria-hidden])');
    if (window.__rahmenDa === null && m && m.querySelector(':scope > .seitenkopf h1')) window.__rahmenDa = performance.now() - window.__t0; })
    .observe(document, { childList: true, subtree: true });"""
        kennung = self.tab.senden("Page.addScriptToEvaluateOnNewDocument", source=frueh)
        try:
            self.besuche = getattr(self, "besuche", 0) + 1
            self.tab.senden("Page.navigate", url=f"{self.basis}?r=t{self.besuche}#fuerdich")
            self.warten("window.__fragenDa != null && window.__rahmenDa != null && window.__starts >= 2", 40)
            rahmen, fragen = self.tab.js("[window.__rahmenDa, window.__fragenDa]")
            self.assertLess(rahmen, fragen, (rahmen, fragen))                # die Seite steht, bevor die Fragen-Liste da ist
        finally:
            self.tab.senden("Page.removeScriptToEvaluateOnNewDocument", identifier=(kennung or {}).get("identifier", ""))


if __name__ == "__main__":
    import unittest
    unittest.main()
