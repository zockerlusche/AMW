"""A2350 (TH177 F6 P4b-3, Lead F5423 A): Nummern je Projekt in der Workbench. Eine Anzeige-Funktion (kennung, refZeigen, nrText) statt
der Stellen, die die id selbst schrieben; Verweise in Texten zeigen die Nummer im Projekt und öffnen die interne id. Neue Projekte zählen
ab jetzt je Projekt (kern.NEUE_PROJEKTE). Interne id und Nummer im Projekt sind hier immer verschieden (ein fremdes Projekt hat die
ersten ids), sonst prüfte der Test nichts. Projekte ohne nummern=je_projekt (AMW …) zeigen weiter die id."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import json
import os
import re
import unittest

from amw import db, kern, workbench
from tests.rundgang import Rundgang

SKRIPT = os.path.join(os.path.dirname(__file__), "..", "amw", "workbench", "skript")


def skript():
    return "".join(open(os.path.join(SKRIPT, f), encoding="utf-8").read() for f in sorted(os.listdir(SKRIPT)))


class Quelle(unittest.TestCase):
    def test_eine_anzeige_funktion(self):
        s = skript()
        self.assertGreaterEqual(s.count('kennung("'), 95)                       # die Stellen gehen über kennung()
        roh = re.findall(r"(?<![\w$])(?:TH|A|F|B|D)\$\{", s)                     # was noch selbst schreibt: Schlüssel, Vergleiche,
        self.assertLessEqual(len(roh), 23, roh)                                  # data-ref, an die API (intern) und A1…A6 im Assistenten
        # 23 seit A2863: frFreigabeOeffnen(`A${p.id}`) sucht den Eintrag in „Für dich“, dessen id intern ist (fuer_dich: f"A{a['id']}") –
        # ein Vergleich wie 05-start (`A${y.id}` === e.id); mit kennung() fände er ihn bei Nummern je Projekt nie
        self.assertIn("frFreigabeOeffnen(`A${p.id}`, () => aufgabeDialog(p.id))", s)
        self.assertIn("else e.append(...nrKnoten(nrText(String(k))));", s)              # jeder Text in el() – außer zum Bearbeiten (A2733: mit Links)
        self.assertIn("const ref = refIntern(roh), zeig = refZeigen(ref);", s)     # mitRefs: Nummer zeigen, id öffnen

    def test_neue_projekte_zaehlen_je_projekt(self):
        self.assertEqual(kern.NEUE_PROJEKTE["nummern"], "je_projekt")
        self.assertEqual(json.loads(kern.neue_projekt_einstellungen())["nummern"], "je_projekt")


class Seite(Rundgang):
    def daten(self):
        with db.schreiben(self.con):
            self.fremd = db.einfuegen(self.con, "projekt", name="Fremd", angelegt_utc=db.jetzt())
        kern.agent_neu(self.con, self.fremd, "TL", rolle="lead")
        kern.agent_neu(self.con, self.fremd, "CC9")
        self.f = [kern.aufgabe_neu(self.con, self.fremd, "TL", f"Fremd {i}", agent="CC9") for i in range(40)]   # die ersten ids
        with db.schreiben(self.con):
            for i in range(30):
                db.einfuegen(self.con, "thema", projekt_id=self.fremd, name=f"Fremdthema {i}", angelegt_von="TL", angelegt_utc=db.jetzt())
            self.con.execute("UPDATE projekt SET einstellungen = ? WHERE id = ?", (json.dumps({"nummern": "je_projekt"}), self.pid))
        kern.agent_neu(self.con, self.pid, "CC1")                                   # TL legt Grund schon an
        self.a1 = kern.aufgabe_neu(self.con, self.pid, "TL", "Grundgerüst bauen", agent="CC1")
        self.a2 = kern.aufgabe_neu(self.con, self.pid, "TL", f"Folgt auf A{self.a1}", agent="CC1")                     # id im Titel
        self.a3 = kern.aufgabe_neu(self.con, self.pid, "TL", "Feinschliff", agent="CC1", auftrag=f"Erst nach A{self.a2} anfangen.")
        with db.schreiben(self.con):
            self.th = db.einfuegen(self.con, "thema", projekt_id=self.pid, name="Kasse", angelegt_von="TL", angelegt_utc=db.jetzt())
        self.assertGreater(min(self.a1, self.th or 0), 25)
        self.uid = {p: self.con.execute("SELECT uid FROM projekt WHERE id = ?", (p,)).fetchone()[0] for p in (self.pid, self.fremd)}

    def oeffnen_in(self, pid, sicht, bereit):
        self.besuche = getattr(self, "besuche", 0) + 1
        self.tab.senden("Page.navigate", url=f"{self.basis}?projekt={self.uid[pid]}&r={self.besuche}#{sicht}")
        self.warten(f"document.readyState === 'complete' && typeof zeige === 'function' && zustand.start && ({bereit})")

    def treffer(self, pid, *begriffe):
        """A2862: die Arbeitsliste (#arbeit) ist weg – die Nummern der Aufgaben stehen in den Treffern der Suche (Text aller Treffer)."""
        self.oeffnen_in(pid, "start", "document.querySelector('#suche')")
        text = []
        for b in begriffe:
            self.tab.js(f"{{ const s = document.querySelector('#suche'); s.focus(); s.value = {json.dumps(b)}; s.dispatchEvent(new Event('input')); }}")
            self.warten(f"[...document.querySelectorAll('#kz-treffer .kz-tr')].some(x => x.innerText.includes({json.dumps(b)}))")
            text.append(self.tab.js("document.querySelector('#kz-treffer').innerText"))
        return " | ".join(text)

    def test_startdaten_mit_karte(self):
        self.assertEqual(workbench.daten_start(self.con, self.pid)["nummern"]["A"], {str(self.a1): 1, str(self.a2): 2, str(self.a3): 3})
        self.assertNotIn("nummern", workbench.daten_start(self.con, self.fremd))

    def test_listen_und_verweise_ab_1(self):
        text = self.treffer(self.pid, "Grundgerüst", "Folgt auf", "Feinschliff")
        for teil in ("A1", "A2", "A3", "Folgt auf A1"):
            self.assertIn(teil, text)
        intern = re.compile(rf"\bA(?:{self.a1}|{self.a2}|{self.a3})\b")
        self.assertIsNone(intern.search(text), intern.search(text))
        self.tab.js(f"aufgabeDialog({self.a3})")                                       # Dialog: Titel und Verweis im Auftrag
        self.warten("[...document.querySelectorAll('.dialog')].some(d => d.textContent.includes('Feinschliff'))")
        dlg = "[...document.querySelectorAll('.dialog')].at(-1)"
        self.assertIn("A3 · Feinschliff", self.tab.js(f"{dlg}.textContent"))
        verweis = f"{dlg}.querySelector('.au-auftrag a.verweis')"
        self.assertEqual(self.tab.js(f"{verweis}.textContent"), "A2")
        self.assertEqual(self.tab.js(f"{verweis}.dataset.ref"), f"A{self.a2}")       # gespeichert und geöffnet: die interne id
        self.tab.js(f"{verweis}.click()")                                              # Klick öffnet die richtige Zeile – A2733: als Karte
        self.warten(f"document.querySelector('#nr-fenster .nr-karte[data-ref=\"A{self.a2}\"]')")
        self.assertIn("A2 Folgt auf A1", self.tab.js("document.querySelector('#nr-fenster h3').textContent"))

    def test_suche_mit_nummer_im_projekt(self):
        self.oeffnen_in(self.pid, "start", "document.querySelector('#suche')")
        self.tab.js("{ const s = document.querySelector('#suche'); s.focus(); s.value = 'A2'; s.dispatchEvent(new Event('input')); }")
        self.warten("document.querySelector('#kz-treffer .kz-tr')")
        zeile = self.tab.js("document.querySelector('#kz-treffer .kz-tr').innerText")
        self.assertIn("A2", zeile)
        self.assertIn("Folgt auf A1", zeile)
        self.assertEqual(self.tab.js("document.querySelector('#kz-treffer .kz-tr').dataset.ref"), f"A{self.a2}")
        self.tab.js("document.querySelector('#kz-treffer .kz-tr').click()")
        self.warten("[...document.querySelectorAll('.dialog')].some(d => d.textContent.includes('A2 · Folgt auf A1'))")

    def test_thema_ab_1(self):
        self.oeffnen_in(self.pid, "themen", "document.querySelector('#inhalt').innerText.includes('Kasse')")
        text = self.tab.js("document.querySelector('#inhalt').innerText")
        self.assertIn("TH1", text)
        self.assertNotIn(f"TH{self.th}", text)

    def test_projekt_ohne_je_projekt_unveraendert(self):
        text = self.treffer(self.fremd, "Fremd 39")
        self.assertIn(f"A{self.f[39]}", text)                                          # die id wie bisher
        self.assertEqual(self.tab.js("[kennung('A', 2401), refZeigen('TH7'), nrText('siehe A12'), refEin('A3')]"),
                         ["A2401", "TH7", "siehe A12", "A3"])

    def test_bilder(self):
        if not os.environ.get("AMW_RUNDGANG_BILDER"):
            self.skipTest("Bilder nur mit AMW_RUNDGANG_BILDER")
        self.treffer(self.pid, "Feinschliff")
        for g in ("pc", "handy"):
            self.groesse(g)
            self.pruefen(f"a2350-suche-{g}", g, "hell")
        self.groesse("pc")
        self.tab.js(f"aufgabeDialog({self.a3})")
        self.warten("[...document.querySelectorAll('.dialog')].some(d => d.textContent.includes('Feinschliff'))")
        self.pruefen("a2350-dialog-pc", "pc", "hell")


if __name__ == "__main__":
    unittest.main()
