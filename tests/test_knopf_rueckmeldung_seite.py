"""A2680 (Marcel 08.12.: „Klicks werden manchmal nicht angenommen oder stark verzögert“): kein Klick bleibt stumm. schicken() setzt
am Knopf des Klicks „läuft …“ und sperrt ihn (ein Doppelklick schickt nicht doppelt), danach steht die Aufschrift wieder da und daneben
„✓ erledigt“ bzw. der Fehler im Klartext. Abrufe ohne Klick (schicken(…, still), Klick älter als 1 s) zeigen nichts.
Wächter: kein POST an /api/ an schicken() vorbei. Bilder (AMW_RUNDGANG_BILDER): echte Knöpfe einer Frage – „läuft …“, „✓ erledigt“,
Fehler – PC und Handy, hell und dunkel."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import glob
import os
import re
import unittest

from amw import db, kern
from tests.rundgang import Rundgang

SKRIPT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "amw", "workbench", "skript")

# Die Antworten des Dienstes halten, bis der Test sie freigibt – so ist der Zustand „läuft …“ sicher zu sehen
BREMSE = """(() => { if (window.__frei) return true; const echt = window.fetch; window.__frei = [];
  window.fetch = (u, o) => o && o.method === "POST" ? new Promise(r => window.__frei.push(() => r(echt(u, o)))) : echt(u, o);
  return true; })()"""
FREI = "window.__frei.splice(0).forEach(f => f()); true"
RUECKFRAGE = 't("rueckfrage")'
# Probe-Knopf außerhalb des Inhalts (ein stilles Neuzeichnen der Sicht nimmt ihn nicht mit)
PROBE = """((weg, daten) => { document.getElementById('probe')?.remove();
  document.body.append(el("div", { id: "probe", style: "position: fixed; top: 80px; left: 260px; z-index: 50" },
    el("button", { class: "knopf", type: "button", id: "probe-knopf", onclick: () => schicken(weg, daten).catch(() => {}) }, "Probe senden")));
  return true; })"""
# Wie eine Stelle mit eigenem catch und Toast (05-start, 11-planung …): der Fehler darf trotzdem nur einmal zu sehen sein (Lead #43172 (2))
PROBE_TOAST = PROBE.replace("schicken(weg, daten).catch(() => {})", "schicken(weg, daten).catch(e => toast(t('fehler', { x: e.message }), true))")


class Waechter(unittest.TestCase):
    def test_kein_post_an_schicken_vorbei(self):
        """Nur schicken() (bzw. sein Rumpf schickenRoh) schickt POST; Ausnahme: die Abmeldung, die die Seite neu lädt."""
        funde = []
        for p in sorted(glob.glob(os.path.join(SKRIPT, "*.js"))):
            with open(p, encoding="utf-8") as f:
                for n, z in enumerate(f, 1):
                    if re.search(r"method:\s*\"POST\"", z) and "const ab = () => fetch(ziel(weg, p)" not in z and "index.php?abmelden=1" not in z:
                        funde.append(f"{os.path.basename(p)}:{n}")
        self.assertEqual(funde, [])

    def test_schicken_setzt_die_rueckmeldung(self):
        with open(glob.glob(os.path.join(SKRIPT, "01-*.js"))[0], encoding="utf-8") as f:
            s = f.read()
        rumpf = s[s.index("async function schicken("):s.index("async function schickenRoh(")]
        for teil in ("knopfLaeuft(klickKnopf())", "knopfFertig(knopf, fehlerKurz(e))", "knopfFertig(knopf, null"):
            self.assertIn(teil, rumpf)
        self.assertIn("Date.now() - letzterKlick < 1000", s)                 # nur ein frischer Klick (Lead #43172 (1))


class KnopfRueckmeldung(Rundgang):
    def daten(self):
        kern.agent_neu(self.con, self.pid, "CC1")
        self.fragen = []
        for i in range(9):                                              # je Bild eine frische Frage (beantwortet ist sie weg)
            fid = kern.frage_neu(self.con, self.pid, "CC1", "entwickler", f"Soll die Liste nach Datum sortieren? ({i + 1})",
                                 [("A", "ja, neueste oben"), ("B", "nein, nach Name")], "A", "neueste zuerst gesucht", geprueft="keine Treffer")
            with db.schreiben(self.con):
                self.con.execute("UPDATE frage SET an = 'entwickler' WHERE id = ?", (fid,))
            self.fragen.append(fid)

    BEREIT = "document.querySelector('#fuer-dich .fd-gruppe[data-art=frage] .fd-zeile')"   # A2113: Frage klappt auf Klick auf

    def aufklappen(self, fid):
        zeile = f'#fuer-dich .fd-zeile[data-id="F{fid}"]'
        if not self.tab.js(f"!!document.querySelector({zeile!r})"):                # höchstens 6 Zeilen – den Rest aufklappen
            self.tab.js("document.querySelector('#fuer-dich .fd-gruppe[data-art=frage] .ue-mehr')?.click(); true")
            self.warten(f"document.querySelector({zeile!r})")
        self.tab.js(f"document.querySelector('#fuer-dich .fd-zeile[data-id=\"F{fid}\"]').scrollIntoView({{ block: 'center' }}); true")
        self.tippen(f'#fuer-dich .fd-zeile[data-id="F{fid}"]')
        self.warten(f"[...document.querySelectorAll('#fuer-dich .karte.frage .ref')].some(r => r.textContent === 'F{fid}')")

    def probe(self, weg, daten="{}"):
        self.tab.js(BREMSE)
        self.tab.js(f"{PROBE}({weg!r}, {daten})")

    def text(self, sel):
        return self.tab.js(f"document.querySelector({sel!r})?.textContent ?? null")

    def test_laeuft_dann_erledigt_und_kein_doppelklick(self):
        self.oeffnen("start")
        self.probe("/api/gelesen", "{ ids: [999999] }")
        self.tippen("#probe-knopf")
        self.warten("document.querySelector('#probe-knopf').disabled && window.__frei.length === 1")
        self.assertEqual(self.text("#probe-knopf"), "läuft …")
        self.assertEqual(self.tab.js("document.querySelector('#probe-knopf').getAttribute('aria-busy')"), "true")
        self.tippen("#probe-knopf")                                     # Doppelklick: gesperrt, keine zweite Anfrage
        self.assertEqual(self.tab.js("window.__frei.length"), 1)
        self.tab.js(FREI)
        self.warten("document.querySelector('#probe .knopf-marke.gruen-text')")
        self.assertEqual(self.text("#probe .knopf-marke"), "✓ erledigt")
        self.assertEqual(self.text("#probe-knopf"), "Probe senden")
        self.assertFalse(self.tab.js("document.querySelector('#probe-knopf').disabled"))

    def test_fehler_im_klartext(self):
        self.oeffnen("start")
        self.probe(f"/api/frage/{self.fragen[0]}/antwort", "{ art: 'option', wert: 'Z' }")
        self.tippen("#probe-knopf")
        self.warten("window.__frei.length === 1")
        self.tab.js(FREI)
        self.warten("document.querySelector('#probe .knopf-marke.rot-text')")
        self.assertTrue(self.text("#probe .knopf-marke").startswith("nicht erledigt: „Z“ ist keine der Optionen"), self.text("#probe .knopf-marke"))
        self.assertEqual(self.text("#probe-knopf"), "Probe senden")
        self.assertFalse(self.tab.js("document.querySelector('#probe-knopf').disabled"))   # nochmal versuchen geht

    def test_fehler_genau_einmal_auch_wenn_die_stelle_toastet(self):
        weg = f"/api/frage/{self.fragen[0]}/antwort"
        self.oeffnen("start")
        self.tab.js(BREMSE)
        self.tab.js(f"{PROBE_TOAST}({weg!r}, {{ art: 'option', wert: 'Z' }})")
        self.tippen("#probe-knopf")
        self.warten("window.__frei.length === 1")
        self.tab.js(FREI)
        self.warten("document.querySelector('#probe .knopf-marke.rot-text')")
        self.stabil("document.querySelector('#probe .knopf-marke.rot-text')", ruhe=0.6)
        self.assertEqual(self.tab.js("document.querySelectorAll('.toast').length"), 0)      # nur die Marke am Knopf
        # ohne frischen Klick (kein Knopf) bleibt der Toast der Stelle – nie stumm
        self.tab.js(f"letzterKlick = Date.now() - 5000; schicken({weg!r}, {{ art: 'option', wert: 'Z' }})"
                    ".catch(e => toast(t('fehler', { x: e.message }), true)); true")
        self.warten("window.__frei.length === 1")
        self.tab.js(FREI)
        self.warten("document.querySelectorAll('.toast').length === 1")

    def test_ohne_klick_keine_rueckmeldung(self):
        self.oeffnen("start")
        self.probe("/api/gelesen", "{ ids: [999999] }")
        self.tab.js("letzterKnopf = document.getElementById('probe-knopf'); letzterKlick = Date.now() - 1100;"
                    " schicken('/api/gelesen', { ids: [999999] }); true")          # älter als 1 s: Hintergrund (Lead #43172 (1))
        self.warten("window.__frei.length === 1")
        self.assertEqual(self.text("#probe-knopf"), "Probe senden")
        self.tab.js("letzterKlick = Date.now(); schicken('/api/gelesen', { ids: [999999] }, projekt, true); true")   # still
        self.warten("window.__frei.length === 2")
        self.assertEqual(self.text("#probe-knopf"), "Probe senden")
        self.assertFalse(self.tab.js("document.querySelector('#probe-knopf').disabled"))
        self.tab.js(FREI)

    def test_bilder(self):
        """Echte Knöpfe einer Frage: Antwort „läuft …“ (gehalten), Rückfrage „✓ erledigt“, Antwort auf eine inzwischen beantwortete
        Frage mit Fehler im Klartext."""
        fehler, frei = [], iter(self.fragen)
        for g in ("pc", "handy"):
            for t in ("hell", "dunkel"):
                self.groesse(g)
                self.oeffnen("fuerdich", self.BEREIT)
                self.thema(t)
                self.tab.js(BREMSE)
                f1, f2 = next(frei), next(frei)
                karte = lambda fid: f"[...document.querySelectorAll('#fuer-dich .karte.frage')].find(k => k.querySelector('.ref')?.textContent === 'F{fid}')"   # noqa: E731
                knopf = lambda fid, text: f"[...{karte(fid)}.querySelectorAll('button')].find(b => b.textContent.trim() === {text})"   # noqa: E731
                self.aufklappen(f1)
                self.tab.js(f"{karte(f1)}.querySelector('.optionen button.option').id = 'k-antwort';"
                            f" {karte(f1)}.scrollIntoView({{ block: 'center' }}); true")
                self.tab.js("document.getElementById('k-antwort').click(); true")   # der Klick setzt den Knopf wie ein Finger
                self.warten("window.__frei.length === 1 && document.getElementById('k-antwort').classList.contains('knopf-laeuft')")
                fehler += self.pruefen("knopf-laeuft", g, t)
                kern.frage_antworten(self.con, self.pid, f1, "option", "B", "cli")   # inzwischen anderswo beantwortet → echter Fehler
                self.tab.js(FREI)
                self.warten("document.getElementById('k-antwort').parentElement.querySelector('.knopf-marke.rot-text')")   # in der Reihe der Knöpfe
                fehler += self.pruefen("knopf-fehler", g, t)
                self.aufklappen(f2)
                self.tab.js(f"{karte(f2)}.querySelector('textarea').value = 'Gilt das auch für die Suche?';"
                            f" {knopf(f2, RUECKFRAGE)}.id = 'k-rueckfrage'; {karte(f2)}.scrollIntoView({{ block: 'center' }}); true")
                self.tab.js("document.getElementById('k-rueckfrage').click(); true")
                self.warten("window.__frei.length === 1")
                self.tab.js(FREI)
                self.warten("document.getElementById('k-rueckfrage').parentElement.querySelector('.knopf-marke.gruen-text')")
                fehler += self.pruefen("knopf-erledigt", g, t)
        self.assertEqual(fehler, [])


if __name__ == "__main__":
    unittest.main()
