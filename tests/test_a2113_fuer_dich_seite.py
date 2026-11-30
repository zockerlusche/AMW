"""A2113 (TH156 F10 Regel 6, B2938): „Für dich“ im Leitstand ist der EINE Ort für alles, was der Mensch tun muss – aus fuer_dich.sammeln
(A2142), dieselbe Zahl am Menüpunkt Leitstand. Eine Frage wird dort beantwortet (geklickt); Geparkt und Beantwortet zugeklappt darunter
(F5400); der Menüpunkt „Fragen“ ist weg, #fragen und F-Treffer der Suche führen hin. Dazu Rundgang in allen Größen und Themen."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import json
import time

from amw import db, fuer_dich, kern
from tests.rundgang import Rundgang


class FuerDich(Rundgang):
    def daten(self):
        kern.agent_neu(self.con, self.pid, "CC1")
        self.f1 = kern.frage_neu(self.con, self.pid, "TL", "entwickler", "Passkey oder Passwort?", [("A", "Passkey"), ("B", "Passwort")], "A",
                                 grund="sicherer", pruefen=False)
        self.f2 = kern.frage_neu(self.con, self.pid, "TL", "entwickler", "Dunkles Logo?", [("A", "ja"), ("B", "nein")], "A", grund="passt", pruefen=False)
        self.f3 = kern.frage_neu(self.con, self.pid, "TL", "entwickler", "Export als CSV?", [("A", "ja"), ("B", "nein")], "A", grund="reicht", pruefen=False)
        self.a = kern.aufgabe_neu(self.con, self.pid, "TL", "Domain verlängern", kern.ENTWICKLER)
        with db.schreiben(self.con):
            self.con.execute("UPDATE frage SET geparkt_utc = ? WHERE id = ?", (db.jetzt(), self.f2))
            self.con.execute("UPDATE frage SET status = 'beantwortet', antwort_art = 'option', antwort = 'A', antwort_utc = ? WHERE id = ?",
                             (db.jetzt(), self.f3))

    def test_eine_quelle_eine_zahl_und_beantworten_mit_klick(self):
        self.groesse("pc")
        self.oeffnen("start", "document.querySelector('#fuer-dich .fd-gruppe')")
        fd = fuer_dich.sammeln(self.con, self.pid)
        n, ids = fd["zahl"], [e["id"] for e in fd["eintraege"]]
        self.assertIn(f"F{self.f1}", ids)
        self.assertIn(f"A{self.a}", ids)
        self.assertNotIn(f"F{self.f2}", ids)                                                       # geparkt zählt nicht
        self.assertNotIn(f"F{self.f3}", ids)                                                       # beantwortet zählt nicht
        self.assertEqual(n, len(ids))
        self.assertEqual(self.tab.js("document.querySelector('nav a[data-sicht=start] [data-zahl=fuer_dich]').textContent"), str(n))
        self.assertFalse(self.tab.js("!!document.querySelector('nav a[data-sicht=fragen]')"))       # Menüpunkt „Fragen“ ist weg
        self.assertEqual(self.tab.js("[...document.querySelectorAll('#fuer-dich .fd-gruppe')].map(g => g.dataset.art)"), ["frage", "eigene"])
        self.assertEqual(self.tab.js("document.querySelectorAll('#fuer-dich .fd-zeile, #fuer-dich .ue-zeile').length"), n)   # eine Zeile je Ding
        self.tippen(f"#fuer-dich .fd-zeile[data-id=F{self.f1}]")
        self.warten("document.querySelector('#fuer-dich .fd-frage .option.empfohlen')")
        self.tab.js("document.querySelector('#fuer-dich .fd-frage .option.empfohlen').scrollIntoView({block: 'center'})")
        self.tippen("#fuer-dich .fd-frage .option.empfohlen")
        self.assertEqual(self.beantwortet(self.f1), ("beantwortet", "A"))      # A2235: auf die Datenbank warten, nicht aufs Fehlen der Karte

    def beantwortet(self, fid, sekunden=10):
        """Status und Antwort der Frage, sobald sie beantwortet ist (höchstens `sekunden`) – das Fehlen der Karte allein war leer-wahr,
        wenn der Takt sie gerade neu zeichnete (L4605/L4617/L4689)."""
        for _ in range(sekunden * 10):
            self.con.commit()
            r = self.con.execute("SELECT status, antwort FROM frage WHERE id = ?", (fid,)).fetchone()
            if r["status"] == "beantwortet":
                break
            time.sleep(0.1)
        return tuple(r)

    def mitte(self, selektor):
        return self.tab.js(f"(() => {{ const r = document.querySelector({json.dumps(selektor)}).getBoundingClientRect();"
                           " return [r.left + r.width / 2, r.top + r.height / 2]; }})()")

    def maus(self, typ, xy):
        self.tab.senden("Input.dispatchMouseEvent", type=typ, x=xy[0], y=xy[1], button="left" if typ != "mouseMoved" else "none",
                        clickCount=1 if typ != "mouseMoved" else 0)

    def test_takt_zeichnet_nach_zeigerarbeit_nicht_neu(self):
        """A2235 (TL #37104): der 15-s-Takt baut die Startseite neu – nicht, solange gerade mit Maus oder Finger gearbeitet wird
        (~3 s). Sonst ist der Knopf zwischen Zielen und Klick ein anderer und der Klick verloren."""
        knopf = "#fuer-dich .fd-frage .option.empfohlen"
        self.groesse("pc")
        self.oeffnen("start", "document.querySelector('#fuer-dich .fd-gruppe')")
        self.tippen(f"#fuer-dich .fd-zeile[data-id=F{self.f1}]")
        self.warten(f"document.querySelector('{knopf}')")
        self.tab.js(f"document.querySelector('{knopf}').scrollIntoView({{block: 'center'}})")
        time.sleep(0.3)
        self.tab.js(f"document.querySelector('{knopf}').dataset.alt = '1'")
        self.maus("mouseMoved", self.mitte(knopf))                               # zeigt auf den Knopf
        self.tab.js("void taktRunde()")
        time.sleep(2)
        self.assertTrue(self.tab.js(f"document.querySelector('{knopf}')?.dataset.alt === '1'"))     # nicht neu gezeichnet
        self.tab.js("bedient = 0; void taktRunde()")                             # ohne Zeigerarbeit zeichnet der Takt neu …
        self.warten(f"document.querySelector('{knopf}') && !document.querySelector('{knopf}').dataset.alt")
        self.tab.js(f"document.querySelector('{knopf}').scrollIntoView({{block: 'center'}})")      # … und die Frage bleibt offen
        time.sleep(0.3)
        xy = self.mitte(knopf)
        self.maus("mousePressed", xy)                                            # Takt zwischen Drücken und Klick
        self.tab.js("void taktRunde()")
        time.sleep(0.5)
        self.maus("mouseReleased", xy)
        self.assertEqual(self.beantwortet(self.f1), ("beantwortet", "A"))       # die Antwort kommt an

    def test_geparkt_und_beantwortet_zugeklappt(self):
        self.groesse("pc")
        self.oeffnen("start", "document.querySelector('#fuer-dich .fd-mehr:not([hidden])')")
        self.assertEqual(self.tab.js("document.querySelector('#fuer-dich .fd-mehr > summary').textContent"), "Geparkt (1) · Beantwortet (1)")
        self.assertFalse(self.tab.js("document.querySelector('#fuer-dich .fd-mehr').open"))
        self.tab.js("document.querySelector('#fuer-dich .fd-mehr > summary').scrollIntoView({block: 'center'})")
        self.tippen("#fuer-dich .fd-mehr > summary")
        self.warten("document.querySelector('#fuer-dich .fd-mehr').open")
        text = self.tab.js("document.querySelector('#fuer-dich .fd-mehr-inhalt').textContent")
        self.assertIn("Dunkles Logo?", text)
        self.assertIn("Export als CSV?", text)

    def test_alte_adresse_und_sprung_aus_der_suche(self):
        self.groesse("pc")
        self.oeffnen("fragen", "zustand.sicht === 'start' && document.querySelector('#fuer-dich')")
        self.tab.js(f"refOeffnen('F{self.f1}')")
        self.warten(f"document.querySelector('#fuer-dich .fd-zeile[data-id=F{self.f1}]')?.classList.contains('an') && document.querySelector('#fuer-dich .fd-frage')")
        self.tab.js(f"refOeffnen('F{self.f2}')")                                                    # geparkt: im zugeklappten Teil
        self.warten("document.querySelector('#fuer-dich .fd-mehr')?.open && document.querySelector('#fuer-dich .karte.blink')")

    def test_rundgang(self):
        self.ueberall("start", "fuer-dich", bereit="document.querySelector('#fuer-dich .fd-gruppe')")


class Leer(Rundgang):
    def daten(self):
        kern.agent_neu(self.con, self.pid, "CC1")
        with db.schreiben(self.con):                                                               # die Frage aus dem Grundgerüst ist beantwortet
            self.con.execute("UPDATE frage SET status = 'beantwortet', antwort_art = 'option', antwort = 'A', antwort_utc = ?", (db.jetzt(),))
            self.con.execute("UPDATE empfang SET status = 'erledigt'")

    def test_nichts_fuer_dich(self):
        self.groesse("pc")
        self.oeffnen("start", "document.querySelector('#fuer-dich')")
        self.assertEqual(self.tab.js("document.querySelector('#fuer-dich .ue-leer')?.textContent"), "Nichts für dich.")
        self.assertEqual(self.tab.js("document.querySelector('nav a[data-sicht=start] [data-zahl=fuer_dich]').textContent"), "")
