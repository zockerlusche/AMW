"""A2113 (TH156 F10 Regel 6, B2938): „Für dich“ im Leitstand ist der EINE Ort für alles, was der Mensch tun muss – aus fuer_dich.sammeln
(A2142), dieselbe Zahl am Menüpunkt Leitstand. Eine Frage wird dort beantwortet (geklickt); Geparkt und Beantwortet zugeklappt darunter
(F5400); der Menüpunkt „Fragen“ ist weg, #fragen und F-Treffer der Suche führen hin. Dazu Rundgang in allen Größen und Themen."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner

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
        self.oeffnen("fuerdich", "document.querySelector('#fuer-dich .fd-gruppe')")
        fd = fuer_dich.sammeln(self.con, self.pid)
        n, ids = fd["zahl"], [e["id"] for e in fd["eintraege"]]
        self.assertIn(f"F{self.f1}", ids)
        self.assertIn(f"A{self.a}", ids)
        self.assertNotIn(f"F{self.f2}", ids)                                                       # geparkt zählt nicht
        self.assertNotIn(f"F{self.f3}", ids)                                                       # beantwortet zählt nicht
        self.assertEqual(n, len(ids))
        fragen = [i for i in ids if i.startswith("F")]                                             # A2389: die Seite „Fragen“ zeigt nur Fragen
        offen = self.con.execute("SELECT count(*) FROM frage WHERE projekt_id = ? AND an = 'entwickler' AND status = 'offen'"
                                 " AND geparkt_utc IS NULL", (self.pid,)).fetchone()[0]
        self.assertEqual(self.tab.js("document.querySelector('nav a[data-sicht=fuerdich] [data-zahl=fuer_dich]').textContent"), str(offen))   # A2389: offene Fragen (mit der Grund-Frage)
        self.assertEqual(self.tab.js("document.querySelector('nav a[data-sicht=fuerdich] [data-t=uk_fuer_dich]').textContent"), "Fragen")   # A2389: Menüpunkt heißt „Fragen“
        self.assertEqual(self.tab.js("document.querySelector('#inhalt h1').textContent"), "Fragen")   # A2389
        self.assertFalse(self.tab.js("!!document.querySelector('nav a[data-sicht=fragen]')"))       # kein zweiter Menüpunkt (alte Sicht „fragen“)
        self.assertEqual(self.tab.js("[...document.querySelectorAll('#fuer-dich .fd-gruppe')].map(g => g.dataset.art)"), ["frage"])   # A2389: ohne „eigene“
        self.assertEqual(self.tab.js("document.querySelectorAll('#fuer-dich .fd-zeile, #fuer-dich .ue-zeile').length"), len(fragen))   # eine Zeile je Frage
        self.assertFalse(self.tab.js(f"!!document.querySelector('#fuer-dich [data-id=A{self.a}]')"))   # A2389: das eigene Paket steht nicht hier
        self.tippen(f"#fuer-dich .fd-zeile[data-id=F{self.f1}]")
        self.warten("document.querySelector('#fuer-dich .fd-frage .option.empfohlen')")
        self.tab.js("document.querySelector('#fuer-dich .fd-frage .option.empfohlen').scrollIntoView({block: 'center'})")
        self.tippen("#fuer-dich .fd-frage .option.empfohlen")
        self.warten("!document.querySelector('#fuer-dich .fd-frage .karte.frage:not(.weg)')")      # beantwortet: die Karte geht weg (nicht die geparkte unten)
        self.con.commit()
        self.assertEqual(self.con.execute("SELECT status, antwort FROM frage WHERE id = ?", (self.f1,)).fetchone()[:], ("beantwortet", "A"))

    def test_geparkt_und_beantwortet_zugeklappt(self):
        self.groesse("pc")
        self.oeffnen("fuerdich", "document.querySelector('#fuer-dich .fd-mehr:not([hidden])')")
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
        self.oeffnen("fragen", "zustand.sicht === 'fuerdich' && document.querySelector('#fuer-dich')")
        self.tab.js(f"refOeffnen('F{self.f1}')")
        self.warten(f"document.querySelector('#fuer-dich .fd-zeile[data-id=F{self.f1}]')?.classList.contains('an') && document.querySelector('#fuer-dich .fd-frage')")
        self.tab.js(f"refOeffnen('F{self.f2}')")                                                    # geparkt: im zugeklappten Teil
        self.warten("document.querySelector('#fuer-dich .fd-mehr')?.open && document.querySelector('#fuer-dich .karte.blink')")

    def test_rundgang(self):
        self.ueberall("fuerdich", "fuer-dich", bereit="document.querySelector('#fuer-dich .fd-gruppe')")


class Leer(Rundgang):
    def daten(self):
        kern.agent_neu(self.con, self.pid, "CC1")
        with db.schreiben(self.con):                                                               # die Frage aus dem Grundgerüst ist beantwortet
            self.con.execute("UPDATE frage SET status = 'beantwortet', antwort_art = 'option', antwort = 'A', antwort_utc = ?", (db.jetzt(),))
            self.con.execute("UPDATE empfang SET status = 'erledigt'")

    def test_nichts_fuer_dich(self):
        self.groesse("pc")
        self.oeffnen("fuerdich", "document.querySelector('#fuer-dich')")
        self.assertFalse(self.tab.js("!!document.querySelector('#fuer-dich .ue-leer')"))              # P1173 (B2953): leer bleibt leer
        self.assertNotIn("Nichts", self.tab.js("document.querySelector('#fuer-dich').innerText"))
        self.assertEqual(self.tab.js("document.querySelector('nav a[data-sicht=fuerdich] [data-zahl=fuer_dich]').textContent"), "")
