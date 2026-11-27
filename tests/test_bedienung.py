"""Bedienbarkeits-Durchgang (A1292): Dokumente nach Art/Zeitraum/Reihenfolge, einheitliche Dialoge, ehrliche Zahlen.

- Schnittstelle: Wissen zählt alle Einträge (nicht nur die gezeigten), Betrieb nennt die Speicher-Grenze des Projekts.
- Seite (Edge ohne Fenster, nur wenn Edge da ist): Art-Chips mit Zahl filtern, Titel-Reihenfolge, Zeitraum; Enter im
  einzeiligen Feld schickt den Dialog ab; ein ✕ je Dialog; Sprungleiste der Einstellungen ohne doppelte Marke.
"""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import json
import os
import subprocess
import time
import unittest
import urllib.request

from amw import db, dokumente, kern, wissen, workbench
from tests.test_aktualisieren import EDGE, Grund, Wiederholt, _Tab, edge_beenden, freier_port, warte_auf


class Zahlen(Grund):
    def test_wissen_zaehlt_alle_und_betrieb_nennt_die_grenze(self):
        for i in range(63):
            wissen.beschluss_neu(self.con, self.pid, "TL", f"S{i}", f"Regel {i}", "Entwickler")
        d = workbench.daten_wissen(self.con, self.pid, {})
        self.assertEqual(len(d["beschluesse"]), 60)                      # gezeigt: die neuesten 60
        self.assertEqual(d["anzahl"]["beschluesse"], 63)                 # gezählt: alle
        self.assertEqual(workbench.daten_wissen(self.con, self.pid, {"q": ["S1"]})["anzahl"]["beschluesse"], 11)
        self.assertEqual(d["anzahl"]["themen"], 0)
        with db.schreiben(self.con):
            self.con.execute("UPDATE projekt SET einstellungen = ? WHERE id = ?", (json.dumps({"speicher_grenze_gb": 6}), self.pid))
        self.assertEqual(workbench.daten_betrieb(self.con, self.pid)["speicher"]["grenze"], 6.0)   # früher fest „8 GB“


@unittest.skipUnless(EDGE, "Edge nicht installiert")
class Seite(Wiederholt, Grund):
    def setUp(self):
        super().setUp()
        for name, art, titel in (("b.png", "bild", "Zebra"), ("a.png", "bild", "Affe"), ("r.md", "bericht", "Mitte")):
            pfad = os.path.join(self.ordner.name, name)
            with open(pfad, "wb") as f:
                f.write(b"\x89PNG\r\n\x1a\n" if name.endswith(".png") else b"# Bericht")
            dokumente.ablegen(self.con, self.pid, "TL", pfad, titel, art)
            time.sleep(1.05)                                             # verschiedene Zeiten: „neueste zuerst“ eindeutig
        with db.schreiben(self.con):                                     # Affe ist alt: fällt aus „letzte 7 Tage“
            self.con.execute("UPDATE dokument_version SET zeit_utc = '2020-01-01T00:00:00Z' WHERE dokument_id ="
                             " (SELECT id FROM dokument WHERE titel = 'Affe')")
        kern.agent_neu(self.con, self.pid, "CC1")
        self.port = freier_port()
        self.srv = workbench.starten(self.port)
        dt = freier_port()
        self.edge = subprocess.Popen([EDGE, "--headless=new", "--disable-gpu", "--no-first-run", f"--remote-debugging-port={dt}",
                                      f"--user-data-dir={os.path.join(self.ordner.name, 'edge')}", "about:blank"],
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.addCleanup(edge_beenden, self.edge)        # auch wenn setUp danach scheitert (Edge meldet sich nicht):
                                                         # sonst bleibt der Browser ohne Eltern liegen (13.11.: 8 Stück)
        ziel = None
        for _ in range(150):
            try:
                ziel = next(z for z in json.load(urllib.request.urlopen(f"http://127.0.0.1:{dt}/json", timeout=2))
                            if z["type"] == "page")
                break
            except Exception:
                time.sleep(0.2)
        self.assertIsNotNone(ziel, "Edge meldet sich nicht")
        self.tab = _Tab(ziel["webSocketDebuggerUrl"])

    def tearDown(self):
        try:
            self.tab.s.close()
        except Exception:
            pass
        edge_beenden(self.edge)
        self.srv.shutdown()
        self.srv.server_close()
        super().tearDown()

    def oeffnen(self, sicht, bedingung):
        self.tab.senden("Page.navigate", url=f"http://127.0.0.1:{self.port}/#{sicht}")
        self.warten(bedingung)

    def warten(self, bedingung, sekunden=8):
        warte_auf(self, bedingung, sekunden)

    def titel(self):
        return self.tab.js("[...document.querySelectorAll('.dk-karte b')].map(b => b.textContent)")

    def test_dokumente_nach_art_reihenfolge_und_zeitraum(self):
        self.oeffnen("dokumente", "document.querySelectorAll('.dk-karte').length === 3")
        self.assertEqual(self.tab.js("[...document.querySelectorAll('.dk-arten .vl-chip')].map(c => c.textContent)"),
                         ["Alle (3)", "Bild (2)", "Bericht (1)"])
        self.assertEqual(self.titel(), ["Mitte", "Zebra", "Affe"])                 # neueste zuerst (Affe ist alt)
        self.tab.js("[...document.querySelectorAll('.dk-arten .vl-chip')].find(c => c.textContent.startsWith('Bild')).click()")
        self.warten("document.querySelectorAll('.dk-karte').length === 2")
        self.tab.js("{ const s = [...document.querySelectorAll('.dk-filter select')].find(x => [...x.options].some(o => o.value === 'titel'));"
                    "s.value = 'titel'; s.dispatchEvent(new Event('change')) }")
        self.warten("document.querySelector('.dk-karte b')?.textContent === 'Affe'")
        self.assertEqual(self.titel(), ["Affe", "Zebra"])
        self.tab.js("{ const s = [...document.querySelectorAll('.dk-filter select')].find(x => [...x.options].some(o => o.value === '7'));"
                    "s.value = '7'; s.dispatchEvent(new Event('change')) }")
        self.warten("document.querySelectorAll('.dk-karte').length === 1")
        self.assertEqual(self.titel(), ["Zebra"])
        self.assertEqual(self.tab.js("document.querySelector('.kopf .kopf-aktion')?.textContent"), "Hochladen")   # oben, immer gleich
        self.oeffnen("planung", "document.querySelector('.kopf .kopf-aktion')?.textContent === 'Neuer Meilenstein'")   # nicht der Knopf der alten Sicht

    def test_dialog_enter_schickt_ab_und_hat_ein_kreuz(self):
        self.oeffnen("start", "typeof nachrichtDialog === 'function' && document.querySelector('#team [data-k]')")
        self.tab.js("nachrichtDialog('CC1')")
        self.warten("document.querySelector('.dialog-hg input')")
        self.assertEqual(self.tab.js("document.querySelectorAll('.dialog-hg .dialog-zu').length"), 1)
        self.tab.js("const i = document.querySelector('.dialog-hg input'); i.value = 'per Enter'; i.focus();"
                    "i.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true }))")
        self.warten("!document.querySelector('.dialog-hg')")
        self.assertEqual(self.con.execute("SELECT kurz FROM nachricht ORDER BY id DESC LIMIT 1").fetchone()[0], "per Enter")
        self.tab.js("agentDialog('CC1')")
        self.warten("document.querySelector('.agent-dialog')")
        self.assertEqual(self.tab.js("[...document.querySelectorAll('.dialog-hg button')].filter(b => /[×✕]/.test(b.textContent)).length"), 1)

    def test_neues_projekt_aus_der_projekt_auswahl(self):
        from unittest import mock
        from amw import assistent
        repo = os.path.join(self.ordner.name, "laden")
        os.makedirs(repo)
        self.oeffnen("start", "document.querySelector('#projekt-chip:not([hidden])')")
        self.tab.js("document.querySelector('#projekt-chip').click()")
        self.warten("[...document.querySelectorAll('.pw-liste button')].some(b => b.textContent.includes('Neues Projekt'))")
        self.tab.js("[...document.querySelectorAll('.pw-liste button')].find(b => b.textContent.includes('Neues Projekt')).click()")
        self.warten("document.querySelector('.dialog-hg .einst input')")
        felder = json.dumps(["Laden", repo, "TL", "CC1"])
        self.tab.js(f"{{ const w = {felder}; const i = document.querySelectorAll('.dialog-hg .einst input:not([type=checkbox])');"
                    " w.forEach((x, n) => { i[n].value = x; }); }")
        with mock.patch.object(assistent, "STARTSKRIPT", os.path.join(self.ordner.name, "agenten-start.bat")):
            self.tab.js("document.querySelector('.dialog-hg .knopf.haupt').click()")
            self.warten("document.querySelector('.np-schritte')")
        self.assertTrue(self.tab.js("[...document.querySelectorAll('.np-schritte li')].some(l => l.textContent.includes('Projekt „Laden“ angelegt'))"))
        pid = db.projekt_id(self.con, "Laden")
        self.assertEqual(sorted(r[0] for r in self.con.execute("SELECT kennung FROM agent WHERE projekt_id = ?", (pid,))), ["CC1", "TL"])
        self.tab.js("document.querySelector('.dialog-hg .knopf.haupt').click()")            # „Zum Projekt“
        self.warten("document.querySelector('.pw-name')?.textContent === 'Laden'")

    def test_handy_unten_fuenf_eintraege_und_mehr(self):
        self.tab.senden("Emulation.setDeviceMetricsOverride", width=390, height=844, deviceScaleFactor=1, mobile=True)
        self.oeffnen("arbeit", "document.querySelector('#mehr') && document.querySelector('.reiter')")
        sichtbar = "[...document.querySelectorAll('nav a')].filter(a => a.offsetParent !== null).map(a => a.dataset.sicht || a.id)"
        self.assertEqual(self.tab.js(sichtbar), ["start", "projektweg", "wissen", "mehr"])   # TH156 (A2018), A2113: Fragen in „Für dich“
        self.assertTrue(self.tab.js("document.querySelector('nav a[data-sicht=projektweg]').classList.contains('an')"))   # Aufgaben gehören zum Projektweg
        breite = self.tab.js("Math.min(...[...document.querySelectorAll('nav a')].filter(a => a.offsetParent !== null).map(a => a.getBoundingClientRect().width))")
        self.assertGreaterEqual(breite, 48)                                          # Daumen-Ziel
        r = self.tab.js("(() => { const x = document.querySelector('.reiter .rechts select, .reiter .rechts input').getBoundingClientRect();"
                        " return [x.left, x.right, innerWidth]; })()")
        self.assertTrue(r[0] >= 0 and r[1] <= r[2], r)                               # Filter der Aufgaben sichtbar, nicht weggescrollt
        self.tab.js("document.getElementById('mehr').click()")
        self.warten("document.querySelectorAll('.mehr-liste button').length === 2")              # A2018
        for x in ("Betrieb", "Einstellungen"):
            self.assertTrue(self.tab.js(f"[...document.querySelectorAll('.mehr-liste button')].some(b => b.textContent.includes({x!r}))"), x)
        self.tab.js("[...document.querySelectorAll('.mehr-liste button')].find(b => b.textContent.includes('Betrieb')).click()")
        self.warten("zustand.sicht === 'betrieb' && document.getElementById('mehr').classList.contains('an')")
        self.tab.js("document.querySelector('nav a[data-sicht=wissen]').click()")
        self.warten("zustand.sicht === 'wissen' && document.querySelector('nav a[data-sicht=wissen]').classList.contains('an')"
                    " && [...document.querySelectorAll('#inhalt .reiter button')].some(b => b.textContent === 'Dokumente')")   # Reiter laden nach
        self.tab.js("[...document.querySelectorAll('#inhalt .reiter button')].find(b => b.textContent === 'Dokumente').click()")   # früher eigener Menüpunkt
        self.warten("zustand.sicht === 'dokumente' && document.querySelector('nav a[data-sicht=wissen]').classList.contains('an')")

    def test_nachrichten_reiter_und_startkarte(self):
        """Nachrichten: Eingang · Gesendet als eine Leiste – Fragen haben seit 1.91.0 ihre eigene Seite mit eigenem Kopf;
        Startseite nur eine Karte mit Sprung; zurückziehen mit Rückfrage; Bezug als Chip."""
        aid = db.einfuegen(self.con, "aufgabe", projekt_id=self.pid, titel="Linien", agent="CC1", status="laeuft", einstufung="aktiv",
                           angelegt_utc=db.jetzt(), angelegt_von="TL")
        self.con.commit()
        n1 = kern.posten(self.con, self.pid, kern.ENTWICKLER, "CC1", "auftrag", "Bitte Linien aufräumen", aufgabe_id=aid)[0]
        kern.posten(self.con, self.pid, "CC1", kern.ENTWICKLER, "antwort", "Mache ich")           # A2108: eine Info zählt nie
        self.oeffnen("start", "document.querySelector('.nr-start')")
        self.assertIn("1 neue Nachricht an dich", self.tab.js("document.querySelector('#ue-fuer_dich .nr-start').innerText"))   # A1657: Karte „Für dich“
        self.tab.js("document.querySelector('.nr-start').click()")
        self.warten("zustand.sicht === 'nachrichten' && document.querySelector('.nr-reiter button.an')")
        self.assertEqual(self.tab.js("[...document.querySelectorAll('.nr-reiter button')].map(b => b.classList.contains('an'))"), [True, False, False])   # An dich, Gesendet, Lead-Runde (nur am PC); Mitlesen ist seit A2012 ein Reiter des Wissens
        self.assertEqual(self.tab.js("document.querySelectorAll('.nr-reiter button')[2].textContent"), "Lead-Runde")
        self.assertIn("Mache ich", self.tab.js("document.querySelector('.nr-liste').innerText"))
        n2 = self.con.execute("SELECT max(id) FROM nachricht WHERE von = 'CC1'").fetchone()[0]
        offen = lambda: self.con.execute("SELECT status FROM empfang WHERE nachricht_id = ? AND agent = ?", (n2, kern.ENTWICKLER)).fetchone()[0]
        self.assertEqual(offen(), "offen")                                             # automatisch gewählt = noch nicht gelesen
        self.tab.js("[...document.querySelectorAll('.nr-eintrag')].find(e => e.innerText.includes('Mache ich')).click()")   # A1837: antippen = gelesen
        self.warten("!document.querySelector('.nr-alle-gelesen')")
        self.con.commit()
        self.assertEqual(offen(), "erledigt")
        kern.posten(self.con, self.pid, "CC1", kern.ENTWICKLER, "info", "Neu während des Lesens")   # TL #28701: kommt gleich danach an
        self.tab.js("kopfAktualisieren().then(() => standPruefen())")                 # wie die regelmäßige Abfrage: neuer Stand → neu zeichnen
        self.warten("document.querySelector('.nr-liste').innerText.includes('Neu während des Lesens')")
        self.assertIn("Mache ich", self.tab.js("document.querySelector('.nr-eintrag.an').innerText"))   # Auswahl bleibt stehen
        self.tab.js("[...document.querySelectorAll('.nr-reiter button')].find(b => b.textContent.startsWith('Gesendet')).click()")
        self.warten(f"document.querySelector('.nr-liste') && document.querySelector('.nr-liste').innerText.includes('Bitte Linien aufräumen')")
        self.assertIn(f"A{aid} Linien", self.tab.js("document.querySelector('.nr-liste .nr-chip').innerText"))
        self.assertIn("Mache ich", self.tab.js("document.querySelector('.nr-gespraech').innerText"))      # Antwort hängt am Faden
        self.tab.js("window.confirm = () => true; [...document.querySelectorAll('.nr-gespraech button')].find(b => b.innerText.toUpperCase().includes('ZURÜCKZIEHEN')).click()")
        self.warten("document.querySelector('.nr-eintrag.weg')")
        self.assertEqual(self.con.execute("SELECT bemerkung FROM empfang WHERE nachricht_id = ?", (n1,)).fetchone()[0], kern.ZURUECKGEZOGEN)
        self.tab.js("zeige('fragen')")                                                   # A2113: führt zu „Für dich“ im Leitstand
        self.warten("zustand.sicht === 'start' && document.querySelector('#fuer-dich') && !document.querySelector('.nr-reiter')")

    def test_leitstand_und_aktionsmenue(self):
        self.oeffnen("start", "document.querySelector('#steuerung') && document.querySelector('#team [data-k=CC1]')")
        # A2006: statt Baum und Liste die Agenten-Leiste des Leitstands, eine Kachel je Agent
        self.assertEqual(self.tab.js("[...document.querySelectorAll('#team [data-k]')].map(k => k.dataset.k)"), ["TL", "CC1"])
        self.assertEqual(self.tab.js("document.querySelectorAll('#steuerung > div').length"), 5)       # Arbeit, Bildschirm, Sitzungen, Dienst, Rechner
        self.assertNotIn("im Eingang", self.tab.js("document.querySelector('#steuerung').innerText"))   # leerer Eingang: kein Hinweis
        rechner = self.tab.js("document.querySelector('#ls-rechner').innerText")
        self.assertIn("Frei", rechner)                                                                 # kein Lauf angemeldet
        self.assertIn("gemeinsamen Warteschlange", rechner)
        self.assertNotIn("Aus diesem Projekt", rechner)                                                # nichts Eigenes: der Satz entfällt
        # ein Programm außerhalb der Warteschlange belegt lange viel Arbeitsspeicher: Name, Größe, seit wann
        import datetime
        from unittest import mock
        from amw import belegung
        seit = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(minutes=40)
        with mock.patch.object(belegung, "prozesse", lambda: [{"pid": 5, "eltern": 1, "name": "llama-server", "gb": 16.4, "seit": seit}]), \
                mock.patch.object(belegung, "_gemerkt", [0.0, None, []]):
            self.tab.js("zeige('start', true)")
            self.warten("document.querySelector('#ls-rechner').innerText.includes('dauerhaft belegt')")
            rechner = self.tab.js("document.querySelector('#ls-rechner').innerText")
            self.assertIn("Frei · 16,4 GB dauerhaft belegt", rechner)
            self.assertRegex(rechner, r"Außerhalb der Warteschlange belegt: llama-server \(lokale KI\) 16,4 GB seit [\d., ]*\d\d:\d\d\. Beenden kannst nur du")
            self.assertRegex(rechner, r"\d+(,\d)? GB Arbeitsspeicher frei")                                # Zahlen mit Komma
        # ein Laufwerk wird knapp: Hauptzeile, Satz mit Zahlen, Feld rot; in den Einstellungen Laufwerke und Aufräumvorschläge
        import collections
        from amw import platte
        Platz = collections.namedtuple("Platz", "total used free")
        with mock.patch.object(platte.shutil, "disk_usage", lambda pfad: Platz(500 * 2 ** 30, 480 * 2 ** 30, 20 * 2 ** 30)):
            self.tab.js("zeige('start', true)")
            self.warten("document.querySelector('#ls-rechner').innerText.includes('fast voll')")
            rechner = self.tab.js("document.querySelector('#ls-rechner').innerText")
            self.assertRegex(rechner, r"Frei · Laufwerk \S+ fast voll")
            self.assertRegex(rechner, r"Laufwerk \S+ noch 20 GB frei \(4 %\)\.")
            self.oeffnen("einstellungen-pc", "document.querySelector('#e-laufwerke')")
            self.assertRegex(self.tab.js("document.querySelector('#e-laufwerke').innerText"), r"^\S+ 20 von 500 GB frei \(4 %\)$")
            self.assertIn('class="rot"', self.tab.js("document.querySelector('#e-laufwerke').outerHTML"))
            zeile = self.tab.js("[...document.querySelectorAll('.feld')].find(f => f.querySelector('label')?.textContent === 'Aufräumvorschläge').innerText")
            self.assertIn("Keine", zeile)
            self.assertIn("Die AMW löscht nichts", zeile)
        self.tab.js("zeige('start', true)")                                                            # zurück zur Startseite
        self.warten("document.querySelector('#ls-rechner') && document.querySelector('#steuerung button')")
        self.assertFalse(self.tab.js("document.querySelector('header').innerText.includes('null')"))   # leere Hinweise sind keine Texte
        self.assertFalse(self.tab.js("!!document.querySelector('#halt-knopf')"))                       # Anhalten steht im Leitstand
        self.assertTrue(self.tab.js("[...document.querySelectorAll('#steuerung button')].some(b => b.textContent === 'Alle anhalten')"))
        self.tab.js("document.querySelector('#team [data-k=CC1]').click()")                              # A2006: Menü im Agenten-Dialog
        self.warten("document.querySelector('.agent-dialog .mehr-knopf')")
        self.tab.js("document.querySelector('.agent-dialog .mehr-knopf').click()")
        self.warten("document.querySelector('.menue')")
        texte = self.tab.js("[...document.querySelectorAll('.menue button')].map(b => b.textContent)")
        self.assertEqual(texte[0], "Nachricht schreiben")
        self.assertTrue(any(x.startswith("Anhalten (nur diesen)") for x in texte), texte)
        self.tab.js("document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }))")
        self.warten("!document.querySelector('.menue')")

    def test_agenten_einstellungen_in_vier_bloecken(self):
        """Zahnrad › Agenten: eine Ansicht je Agent; die Arbeitsweise blendet Sitzung, Startbefehl und Überwachung ein oder aus; ein Speichern."""
        sichtbar = "[...document.querySelectorAll('.ae-block')].filter(b => !b.hidden).map(b => b.querySelector('h4').textContent)"
        weise = "(() => { const s = document.querySelector('.ae-block select'); s.value = '%s'; s.dispatchEvent(new Event('change')); })()"
        self.oeffnen("einstellungen", "document.querySelector('#agenten-einstellungen .ae-form')")
        self.assertEqual(self.tab.js("[...document.querySelectorAll('.ae-wahl > button .tm-name')].map(b => b.textContent)"), ["TL", "CC1"])
        self.tab.js("[...document.querySelectorAll('.ae-wahl > button')].find(b => b.textContent.includes('CC1')).click()")
        self.warten("document.querySelector('.ae-form').dataset.k === 'CC1'")
        self.assertEqual(self.tab.js(sichtbar), ["Wer", "Auftrag", "Sitzung", "Startbefehl zum Kopieren", "Überwachung"])   # Terminal: alles
        self.tab.js(weise % "chat")
        self.assertEqual(self.tab.js(sichtbar), ["Wer", "Auftrag"])                                  # Chat: weder Sitzung noch Überwachung
        self.tab.js(weise % "desktop")
        self.assertEqual(self.tab.js(sichtbar), ["Wer", "Auftrag", "Überwachung"])                   # Desktop-App: die AMW startet nicht
        self.assertFalse(self.tab.js("document.querySelector('#agenten-einstellungen').innerText.includes('null')"))
        self.tab.js("(() => { const f = document.querySelector('.ae-form'); f.querySelector('input[list]').value = 'Grafik';"
                    " f.querySelectorAll('textarea')[0].value = 'Karten-Look'; f.querySelectorAll('textarea')[1].value = 'Spiellogik';"
                    " f.querySelector('.ae-knoepfe button').click(); })()")
        lesen = lambda: tuple(self.con.execute("SELECT rolle, fachgebiet, arbeitsweise, zustaendig, fasst_nicht_an FROM agent WHERE kennung = 'CC1'").fetchone())
        ende = time.time() + 30
        while time.time() < ende and lesen()[1] != "Grafik":
            time.sleep(0.2)
        self.assertEqual(lesen(), (None, "Grafik", "desktop", "Karten-Look", "Spiellogik"))
        self.warten("document.querySelector('.ae-form') && document.querySelector('.ae-form').dataset.k === 'CC1'"      # die Wahl bleibt nach dem Speichern
                    " && document.querySelector('.ae-wahl > button.an .tm-fach')?.textContent === 'Grafik'")

    def test_grund_regelwerk_im_assistenten_und_in_wissen(self):
        """Neues Projekt: Schritt „Regelwerk“ mit dem Grund-Regelwerk als Vorgabe (Regeln abhaken, Takt-Regel für Chat-Leads);
        Wissen › Regeln zeigt die Grundregeln als eigene Gruppe mit Nummer der Vorlage, „angepasst“ und dem Warum."""
        from amw import regelwerk
        self.oeffnen("start", "typeof projektNeuDialog === 'function' && document.querySelector('#team')")
        self.tab.js("projektNeuDialog()")
        self.warten("document.querySelector('.np-regelwerk summary') && document.querySelectorAll('.np-rw-regel').length === 25")
        self.assertEqual(self.tab.js("[...document.querySelectorAll('#np-regeln option')].map(o => o.value)"), ["grund", "kopie:P", ""])
        self.assertEqual(self.tab.js("document.querySelector('.np-regelwerk summary').textContent"), "21 von 25 Regeln gewählt – ansehen und anpassen")
        self.assertEqual(self.tab.js("[...document.querySelectorAll('.np-rw-regel')].filter(x => !x.querySelector('input').checked).map(x => x.dataset.nr)"),
                         ["W1", "W2", "W3", "W4"])                                              # wahlweise: nicht vorgewählt
        self.tab.js("[...document.querySelectorAll('.dialog input[type=checkbox], dialog input[type=checkbox], .einst input[type=checkbox]')]"
                    ".find(x => !x.closest('.np-regelwerk')).click()")                           # „Lead als Chat“
        self.warten("document.querySelector('.np-regelwerk summary').textContent.startsWith('22 von 25')")   # die Takt-Regel kommt dazu
        self.assertTrue(self.tab.js("document.querySelector('.np-rw-regel[data-nr=W4] input').checked"))
        self.assertEqual(self.tab.js("document.querySelectorAll('.np-rw-regel .gr-warum').length"), 25)      # jede Regel mit Warum oder Erfahrung
        self.tab.js("(() => { const s = document.querySelector('#np-regeln'); s.value = ''; s.dispatchEvent(new Event('change')); })()")
        self.assertEqual(self.tab.js("document.querySelectorAll('.np-rw-regel').length"), 0)                 # „ohne“: keine Liste
        regelwerk.uebernehmen(self.con, self.pid, "Entwickler", auswahl=["G1", "G3"], texte={"G3": "Eigener Weg einer Änderung."})
        self.oeffnen("wissen", "document.querySelector('.ws-filter')")                 # A2012: Regeln sind ein Filter, Liste links, Eintrag rechts
        self.tab.js("document.querySelector('.ws-seg [data-f=regeln]').click()")
        gr = r"[...document.querySelectorAll('.ws-zeile')].filter(z => /^G\d+$/.test(z.querySelector('.ws-unter').textContent.split(' · ').pop()))"
        self.warten(f"{gr}.length === 2")                                                        # dazu der Abgleich als eigener Eintrag
        self.assertEqual(self.tab.js(f"{gr}.map(z => z.querySelector('.ws-unter').textContent.split(' · ').pop())"), ["G1", "G3"])
        karten = []
        for i in range(2):
            self.tab.js(f"{gr}[{i}].click()")
            self.warten(f"{gr}[{i}].classList.contains('an') && document.querySelector('.ws-eintrag .gr-marke')")
            karten.append(self.tab.js("document.querySelector('.ws-eintrag').innerText"))
        self.assertIn("Erfahrung:", karten[0])
        self.assertNotIn("ANGEPASST", karten[0].upper().replace("ERFAHRUNG", ""))
        self.assertIn("Warum:", karten[1])
        self.assertIn("ANGEPASST", karten[1].upper())

    def test_token_pause_als_eigenes_stueck_in_der_planung(self):
        """Übersicht: der Balken bekommt hinten das Stück Token-Pause (Zeichen, eigene Farbe, Schraffur); am Datum „+n T →“;
        Wochenlimit mit Rechenweg im Kopf der Übersicht und im Leitstand."""
        from tests.test_tokenprognose import plan_mit_verbrauch
        plan_mit_verbrauch(self.con, self.pid)
        self.oeffnen("planung", "document.querySelector('.ueb-token') && document.querySelector('#token-woche')")
        self.assertEqual(self.tab.js("document.querySelectorAll('.ueb-token').length"), 1)
        self.assertEqual(self.tab.js("document.querySelector('.ueb-token b').textContent"), "\u29d7")                  # nicht nur Farbe: Zeichen …
        self.assertIn("repeating-linear-gradient", self.tab.js("getComputedStyle(document.querySelector('.ueb-token')).backgroundImage"))   # … und Schraffur
        self.assertTrue(self.tab.js("(() => { const b = document.querySelector('.ueb-block').getBoundingClientRect(), k = document.querySelector('.ueb-token').getBoundingClientRect();"
                                    " return Math.abs(k.left - b.right) < 2 && k.width > 4; })()"))                    # hängt hinten am Balken
        stueck = self.tab.js("document.querySelector('.tk-stueck').textContent")
        self.assertRegex(stueck, "^ \u29d7 \\+\\d+ T \u2192 \u2248 \\d\\d\\.\\d\\d\\.$")
        woche = self.tab.js("document.querySelector('#token-woche').innerText")
        for teil in ("88 % verbraucht", "voraussichtlich aufgebraucht", "Reset", "Gilt für das ganze Konto"):
            self.assertIn(teil, woche)
        rechenweg = self.tab.js("document.querySelector('#token-woche').title")
        for teil in ("Verbrauch je Tag:", "Prozentpunkte (wahrscheinlich)", "Danach je Woche:", "Ein Reset zählt nicht als Verbrauch"):
            self.assertIn(teil, rechenweg)
        self.assertIn("Pause durch das Wochenlimit", self.tab.js("document.querySelector('.ueb-legende').innerText"))
        hell = self.tab.js("getComputedStyle(document.documentElement).getPropertyValue('--token').trim()")
        self.tab.js("thema(document.documentElement.dataset.thema === 'hell' ? 'dunkel' : 'hell')")
        self.assertNotEqual(hell, self.tab.js("getComputedStyle(document.documentElement).getPropertyValue('--token').trim()"))   # hell und dunkel eigene Farbe
        self.oeffnen("start", "document.querySelector('#ls-token')")
        self.assertIn("88 % verbraucht", self.tab.js("document.querySelector('#ls-token').innerText"))
        self.assertIn("Wochenlimit", self.tab.js("document.querySelector('#ls-token').textContent"))   # (in der Anzeige groß geschrieben)
        self.assertEqual(self.tab.js("document.querySelectorAll('#steuerung > div').length"), 6)       # … dazu Rechner und Wochenlimit
        # Ampel mit Pause: hält der Termin nur ohne Pause, steht „(mit Pause)“ am Datum
        from amw import db, planung
        bid = self.con.execute("SELECT id FROM bogen WHERE projekt_id = ? ORDER BY id DESC", (self.pid,)).fetchone()[0]
        p85 = planung.prognose(self.con, self.pid, laeufe=600)["boegen"][bid]["p85"]
        with db.schreiben(self.con):
            self.con.execute("UPDATE bogen SET zieldatum = ? WHERE id = ?", (p85, bid))
        self.oeffnen("planung", "document.querySelector('.ueb-token') && [...document.querySelectorAll('.sehrleise')].some(x => x.textContent.trim() === '(mit Pause)')")

    def test_rechner_heute_als_eigener_zeitstrahl(self):
        """Planung: unter der Übersicht der Tagesablauf des Rechners – eigene Läufe mit Nummer und Agent, fremde nur als
        „anderes Projekt“, Wartende gestrichelt hinter „jetzt“, Dauer-Belegung als durchgehender Balken; einklappbar."""
        import datetime
        from unittest import mock
        from amw import belegung, db
        jetzt = datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0)
        mitternacht = datetime.datetime.now().astimezone().replace(hour=0, minute=0, second=0, microsecond=0)
        faktor = min(1.0, (jetzt - mitternacht).total_seconds() / 3600 / 1.6)     # kurz nach Mitternacht: alles in den heutigen Minuten
        iso = lambda minuten: (jetzt + datetime.timedelta(minutes=minuten * (faktor if minuten < 0 else 1))).strftime("%Y-%m-%dT%H:%M:%SZ")
        with db.schreiben(self.con):
            fremd = db.einfuegen(self.con, "projekt", name="Fremd", angelegt_utc=db.jetzt())
            lauf = lambda pid, agent, text, status, start=None, ende=None, **mehr: db.einfuegen(
                self.con, "lauf", projekt_id=pid, agent=agent, beschreibung=text, status=status, angemeldet_utc=iso(-90), start_utc=start, ende_utc=ende, **mehr)
            l1 = lauf(self.pid, "CC1", "Gesamtlauf", "fertig", iso(-60), iso(-40), braucht_gb=8)
            lauf(fremd, "X1", "Geheimer Build", "laeuft", iso(-10), erwartet_min=30, braucht_gb=4)
            l3 = lauf(self.pid, "CC1", "Browser-Tests", "angemeldet", erwartet_min=15)
        seit = jetzt - datetime.timedelta(minutes=50)
        with mock.patch.object(belegung, "prozesse", lambda: [{"pid": 5, "eltern": 1, "name": "llama-server", "gb": 16.4, "seit": seit}]), \
                mock.patch.object(belegung, "_gemerkt", [0.0, None, []]):
            self.oeffnen("planung", "document.querySelector('#rechner-heute .rh-lauf')")
            self.assertFalse(self.tab.js("document.querySelector('#rechner-heute').open"))                   # eingeklappt, bis man es öffnet (A1639)
            self.tab.js("document.querySelector('#rechner-heute summary').click()")
            self.warten("document.querySelector('#rechner-heute').open")
            balken =self.tab.js("[...document.querySelectorAll('#rechner-heute .rh-lauf')].map(b => [b.className.replace('rh-lauf ', '').replace(' eng', ''), b.textContent])")
            self.assertEqual(balken[0], ["dauer", "llama-server · 16,4 GB"])
            self.assertEqual(balken[1], ["fertig eigen", f"L{l1} CC1 · 8 GB"])
            self.assertEqual(balken[2][0], "laeuft")
            self.assertTrue(balken[2][1].startswith("anderes Projekt"))
            self.assertEqual(balken[3][0], "wartet eigen")
            self.assertTrue(balken[3][1].startswith(f"L{l3} CC1"))
            self.assertNotIn("Geheim", self.tab.js("document.querySelector('#inhalt').innerHTML"))            # von fremden Läufen kein Inhalt
            lage = self.tab.js("(() => { const x = s => document.querySelector('#rechner-heute ' + s).getBoundingClientRect();"
                               " const j = x('.ueb-heute'), w = x('.rh-lauf.wartet'), f = x('.rh-lauf.fertig'), d = x('.rh-lauf.dauer'), fl = x('.rh-flaeche');"
                               " return [f.right < j.left, w.left >= j.left - 1, Math.abs(d.right - fl.right) < 3]; })()")
            self.assertEqual(lage, [True, True, True])                                                       # fertig vor „jetzt“, wartend dahinter, Dauer bis zum Rand
            self.assertEqual(self.tab.js("getComputedStyle(document.querySelector('#rechner-heute .rh-lauf.wartet')).borderTopStyle"), "dashed")
            kopf = self.tab.js("document.querySelector('#rechner-heute summary').textContent")
            self.assertIn("1 wartet", kopf)
            self.assertIn("Stunden belegt", kopf)
            self.assertFalse(self.tab.js("document.documentElement.scrollWidth > innerWidth"))
            self.tab.js("document.querySelector('#rechner-heute summary').click()")                          # einklappen – bleibt beim Neuzeichnen zu
            self.warten("!document.querySelector('#rechner-heute').open")
            self.tab.js("sichtPlanung()")
            self.warten("document.querySelector('#rechner-heute') && !document.querySelector('#rechner-heute').open")

    def test_planung_wo_stehen_wir(self):
        """A1639: oben „Stand jetzt“ (aktiver Meilenstein mit Fortschritt, wer an was arbeitet), Jetzt-Linie beschriftet mit
        Uhrzeit, Fertige in der Übersicht erst auf Wunsch und in der Zeitleiste eingeklappt, Aufgaben ohne Meilenstein unten."""
        from amw import planung
        aktiv = planung.bogen_neu(self.con, self.pid, "TL", "Karten-Look", ziel="z", abnahme="a", zieldatum="2099-01-01")
        fertig = planung.bogen_neu(self.con, self.pid, "TL", "Alter Stand", ziel="z", abnahme="a")
        with db.schreiben(self.con):
            self.con.execute("UPDATE bogen SET status = 'aktiv' WHERE id = ?", (aktiv,))
            self.con.execute("UPDATE bogen SET status = 'fertig', fertig_utc = ? WHERE id = ?", (db.jetzt(), fertig))
        a = kern.aufgabe_neu(self.con, self.pid, "TL", "Knöpfe groß", agent="CC1")
        planung.schritt_setzen(self.con, self.pid, "TL", aid=a, bogen_id=aktiv)
        alt = kern.aufgabe_neu(self.con, self.pid, "TL", "Alt erledigt", agent="CC1")
        planung.schritt_setzen(self.con, self.pid, "TL", aid=alt, bogen_id=fertig)
        with db.schreiben(self.con):
            self.con.execute("UPDATE aufgabe SET status = 'fertig', beleg = 'abc1234', fertig_utc = ?, begonnen_utc = ? WHERE id = ?",
                             (db.jetzt(), db.jetzt(), alt))
        kern.aufgabe_status(self.con, self.pid, "CC1", a, "start")
        ohne = kern.aufgabe_neu(self.con, self.pid, "TL", "Vergessen ohne Meilenstein")
        self.oeffnen("planung", "document.querySelector('#stand-jetzt') && document.querySelector('#ohne-bogen')")
        stand = self.tab.js("document.querySelector('#stand-jetzt').innerText")
        for teil in ("Wo stehen wir gerade?", "Karten-Look:", "0 von 1 Aufgaben erledigt", "Gerade in Arbeit", "CC1 an „Knöpfe groß“",
                     "1 Aufgabe ohne Meilenstein"):
            self.assertIn(teil, stand)
        self.assertNotIn("Nächstes Ziel", stand)                                    # derselbe Meilenstein wie darüber: nicht doppelt (TL P167)
        self.assertEqual(self.tab.js("document.querySelector('.ueb-achse .jetzt').textContent"), "Jetzt")      # Uhrzeit nur beim Drüberfahren
        self.assertIn("Die senkrechte Linie ist jetzt.", self.tab.js("document.querySelector('.ueb-erkl').textContent"))
        self.assertIn(f"A{a} Knöpfe groß", self.tab.js("document.querySelector('.ueb-jetzt').title"))
        self.assertTrue(self.tab.js("(() => { const j = document.querySelector('.ueb-flaeche > .ueb-heute').getBoundingClientRect();"
                                    " return [...document.querySelectorAll('.ueb-label')].every(l => { const r = l.getBoundingClientRect();"
                                    " return r.right <= j.left || r.left >= j.right; }); })()"))           # Jetzt-Linie nie durch den Namen (TL #24368)
        bloecke = lambda: self.tab.js("[...document.querySelectorAll('.ueb-block')].map(b => b.title.split(' · ')[0])")
        self.assertEqual(len(bloecke()), 1)                                                                  # Fertige erst auf Wunsch
        self.tab.js("[...document.querySelectorAll('.ueb-kopf button')].find(b => b.textContent.startsWith('Erledigte einblenden')).click()")
        self.warten("document.querySelectorAll('.ueb-block').length === 2")
        self.assertFalse(self.tab.js("document.querySelector('.tl-fertige').open"))                       # Zeitleiste: eingeklappt
        self.assertTrue(self.tab.js(f"!!document.querySelector('.tl-fertige #bogen-{fertig}')"))
        self.tab.js(f"zuSchritt(null, {fertig})")
        self.warten("document.querySelector('.tl-fertige').open")
        self.tab.js("document.querySelector('#ohne-bogen summary').click()")
        self.warten(f"document.querySelector('#ohne-bogen').open && document.querySelector('#schritt-{ohne}')")
        self.assertIn("Vergessen ohne Meilenstein", self.tab.js("document.querySelector('#ohne-bogen').innerText"))
        self.assertFalse(self.tab.js("document.documentElement.scrollWidth > innerWidth"))

    def test_dazwischenschieben_in_der_aufgabe(self):
        """Aufgabe eines Agenten, der gerade an einer anderen arbeitet: Knopf „Dazwischenschieben“ mit Erklärung."""
        from amw import kern
        lauf = kern.aufgabe_neu(self.con, self.pid, "TL", "Laufendes Stück", agent="CC1")
        neu = kern.aufgabe_neu(self.con, self.pid, "TL", "Eilig", agent="CC1")
        kern.aufgabe_status(self.con, self.pid, "CC1", lauf, "start")
        self.oeffnen("start", "typeof aufgabeDialog === 'function'")
        self.tab.js(f"aufgabeDialog({neu})")
        self.warten("[...document.querySelectorAll('button')].some(b => b.textContent === 'Dazwischenschieben')")
        self.assertIn(f"CC1 arbeitet gerade an A{lauf}", self.tab.js("document.querySelector('.dialog-hg .dialog').innerText"))
        self.tab.js("document.querySelectorAll('.dialog-hg').forEach(x => x.remove())")
        self.tab.js(f"aufgabeDialog({lauf})")                                                      # das laufende Stück selbst: kein Knopf
        self.warten("document.querySelector('.dialog-hg .dialog')")
        self.assertFalse(self.tab.js("[...document.querySelectorAll('.dialog-hg button')].some(b => b.textContent === 'Dazwischenschieben')"))

    def test_benutzer_anlegen_in_den_einstellungen(self):
        """Einstellungen › Benutzer der Online-Seite: anlegen – ohne Rolle wartet er auf Freigabe."""
        self.oeffnen("einstellungen-benutzer", "document.querySelector('#e-benutzer #bn-neu-name')")
        self.tab.js("document.querySelector('#bn-neu-name').value = 'probe'; document.querySelector('#bn-anlegen').click()")
        self.warten("document.querySelector('#e-benutzer [data-name=probe]')")
        self.assertIn("wartet auf Freigabe", self.tab.js("document.querySelector('#e-benutzer [data-name=probe] select').selectedOptions[0].textContent"))
        from amw import benutzer
        self.assertIsNone(benutzer.finden(self.con, "probe")["rolle"])

    def test_versionshinweise_mit_entwurf(self):
        """Seite Versionshinweise: oben der Entwurf der nächsten Version (Satz des Agenten, Vorschlag gekennzeichnet)."""
        from amw import kern
        a = kern.aufgabe_neu(self.con, self.pid, "TL", "Export", agent="CC1")
        kern.aufgabe_status(self.con, self.pid, "CC1", a, "start")
        kern.aufgabe_status(self.con, self.pid, "CC1", a, "fertig", beleg="abc1234", zusammenfassung="csv.py",
                            hinweis="Listen lassen sich als CSV-Datei speichern.", gruppe="neu")
        self.oeffnen("releases", "document.querySelector('.vh-version')")
        text = self.tab.js("document.querySelector('#inhalt').innerText")
        self.assertIn("Nächste Version – Entwurf", text)
        self.assertIn("Listen lassen sich als CSV-Datei speichern.", text)
        self.assertNotIn(f"A{a}", self.tab.js("document.querySelector('.vh-version').innerText"))     # „Für alle“: ohne Nummern
        self.tab.js("[...document.querySelectorAll('.reiter button')].find(b => b.textContent === 'Mit Aufgaben').click()")
        self.warten(f"document.querySelector('.vh-version').innerText.includes('A{a}')")

    def test_logo_oben_mit_untertitel_und_favicon(self):
        self.oeffnen("start", "document.querySelector('#marke-text i')")
        self.assertEqual(self.tab.js("[...document.querySelectorAll('#marke-text i')].map(i => i.textContent).join('')"), "AMW")
        self.assertGreater(self.tab.js("document.querySelector('.marke svg.logo').getBoundingClientRect().width"), 40)
        self.assertTrue(self.tab.js("document.querySelector('link[rel=icon]').href.startsWith('data:image/svg+xml')"))
        self.tab.js("sprache_setzen('en')")
        self.warten("document.getElementById('marke-text').textContent === 'AgentManagementWorkbench'")

    def test_gruppen_der_einstellungen(self):
        """A2166 (Kleinprobe A2009): links sieben Gruppen, rechts ihre Blöcke – dieselben Blöcke wie vorher mit Wirkungsort; jede Gruppe hat
        eine Adresse (#einstellungen-pc …), #einstellungen zeigt „Projekt“."""
        self.oeffnen("einstellungen", "document.querySelector('.eg-liste') && document.querySelector('.eg-inhalt .karte')")
        self.assertEqual(self.tab.js("[...document.querySelectorAll('.eg-zeile')].map(a => a.textContent)"),
                         ["Projekt", "Freigaben", "Auslieferung", "Benachrichtigung", "Modelle und Kosten", "Dieser PC", "Benutzer und Rechte"])
        bloecke = lambda: self.tab.js("[...document.querySelectorAll('.einst > .karte > h3')].map(h => [[...h.childNodes].filter(n => n.nodeType === 3)"
                                      ".map(n => n.textContent).join('').trim(), h.querySelector('.wirkt')?.textContent || null])")
        erwartet = {"projekt": [["Projekt", "Gilt für dieses Projekt"], ["Agenten", None]],
                    "freigaben": [["Freigaben", "Gilt für dieses Projekt"]], "auslieferung": [["Auslieferung", "Gilt für dieses Projekt"]],
                    "benachrichtigung": [["Benachrichtigungen aufs Handy", "Gilt für diesen PC"]],
                    "modelle": [["Modelle und Kosten", "Gilt für dieses Projekt"]],
                    "pc": [["Betriebsart", "Gilt für diesen PC"], ["Dieser PC", "Gilt für diesen PC"], ["Speicher und Synchronisierung", "Gilt für PC und Online-Seite"]],
                    "benutzer": [["Benutzer der Online-Seite", "Gilt für die Online-Seite"], ["Online-Seite", "Gilt für die Online-Seite"]]}
        self.assertEqual(bloecke(), erwartet["projekt"])
        for g, b in erwartet.items():
            with self.subTest(gruppe=g):
                self.oeffnen("einstellungen-" + g, f"document.querySelector('.eg-zeile.an[data-g={g}]')"
                             f" && document.querySelectorAll('.eg-inhalt[data-g={g}] .einst > .karte > h3').length === {len(b)}")   # fertig gezeichnet
                stand = None
                for _ in range(20):                                       # die Seite zeichnet beim Start zweimal: Gruppe und Blöcke in einem Schritt lesen
                    stand = self.tab.js("(() => { const z = document.querySelector('.eg-zeile.an'); return z ? z.dataset.g : null; })()"), bloecke()
                    if stand[0] == g and stand[1]:
                        break
                    time.sleep(0.3)
                self.assertEqual(stand, (g, b))
                self.assertFalse(self.tab.js("/null|undefined/.test(document.querySelector('.einst')?.innerText || '')"))
        # Dieser PC: Betriebsart mit drei Karten, genau eine gewählt; darunter die Liste der Verbindungen (mindestens die Workbench selbst)
        self.oeffnen("einstellungen-pc", "document.querySelector('.ba-karte')")
        self.assertEqual(self.tab.js("[...document.querySelectorAll('.ba-karte')].map(k => k.dataset.art)"), ["pc", "server", "cloud"])
        self.assertEqual(self.tab.js("document.querySelectorAll('.ba-karte.an').length"), 1)
        self.warten("document.querySelector('.ba-liste td')")
        self.assertTrue(self.tab.js("[...document.querySelectorAll('.ba-liste td')].some(z => z.textContent.startsWith('127.0.0.1:'))"))
        self.assertEqual(self.tab.js("[...document.querySelectorAll('.pruef[data-pruef]')].map(x => x.dataset.pruef)"), ["speicher"])   # Prüf-Knöpfe (nicht gedrückt)
        self.assertTrue(self.tab.js("[...document.querySelectorAll('.einst .feld')].some(f => f.textContent.includes('Port') && f.textContent.includes('Neustart des Dienstes'))"))
        self.oeffnen("einstellungen-benutzer", "document.querySelector('.eg-inhalt[data-g=benutzer] .pruef[data-pruef]')")
        self.assertEqual(self.tab.js("[...document.querySelectorAll('.pruef[data-pruef]')].map(x => x.dataset.pruef)"), ["seite"])
        # Handy: erst die Liste, nach der Wahl der Inhalt mit Zurück
        self.tab.senden("Emulation.setDeviceMetricsOverride", width=390, height=844, deviceScaleFactor=1, mobile=True)   # Handy
        self.oeffnen("einstellungen", "document.querySelector('.eg-liste')")
        self.tab.js("zustand.einstOffen = false; void zeige('einstellungen', true)")
        self.warten("getComputedStyle(document.querySelector('.eg-inhalt')).display === 'none'")
        self.tab.js("document.querySelector('.eg-zeile[data-g=freigaben]').click()")
        self.warten("getComputedStyle(document.querySelector('.eg-liste')).display === 'none' && document.querySelector('.eg-inhalt[data-g=freigaben]')")
        self.tab.js("document.querySelector('.eg-zurueck').click()")
        self.warten("getComputedStyle(document.querySelector('.eg-liste')).display !== 'none'")

if __name__ == "__main__":
    unittest.main()
