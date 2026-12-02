"""„Für dich“ mit dem Fragen-Topf (A1990, K10, Kleinprobe D1413, F5370): alle offenen Fragen an dich als eine Gruppe „Fragen n“,
je Frage eine Zeile (F-Nummer, Kurztext, „blockiert“ oder „seit N h“) – ohne „hängt: A…“; ein Klick klappt die Frage auf (A2113).
Blockiert ist eine Frage auch, wenn ein Agent an ihr hängt und sonst nichts Startklares hat. Rundgang PC/Handy × hell/dunkel
(Bilder über AMW_RUNDGANG_BILDER)."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import time

from amw import db, kern, wartegrund
from tests.rundgang import Rundgang


class FuerDichFragen(Rundgang):
    def daten(self):
        kern.agent_neu(self.con, self.pid, "CC1")
        f = lambda kurz: kern.frage_neu(self.con, self.pid, "CC1", "entwickler", kurz, [("A", "ja"), ("B", "nein")], "A", "weil",   # noqa: E731
                                        geprueft="keine Treffer")
        self.f1 = f("Welche Farbe bekommt das Warnsymbol?")
        self.f2 = f("Darf der Export auch Notizen enthalten?")
        a = kern.aufgabe_neu(self.con, self.pid, "TL", "Warnsymbol in der Liste", agent="CC1")
        with db.schreiben(self.con):
            vor5 = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - 5 * 3600 - 60))
            self.con.execute("UPDATE frage SET an = 'entwickler', zeit_utc = ? WHERE id = ?", (vor5, self.f2))
            self.con.execute("UPDATE frage SET an = 'entwickler' WHERE id = ?", (self.f1,))
            wartegrund.anlegen(self.con, self.pid, "CC1", a, f"F{self.f1}")             # CC1 hat sonst nichts → blockiert
            self.con.execute("UPDATE aufgabe SET status = 'wartet' WHERE id = ?", (a,))

    GRUPPE = "document.querySelector('#fuer-dich .fd-gruppe[data-art=frage]')"                 # A2113: Gruppe „Fragen“ in „Für dich“

    def test_gruppe_und_zeilen(self):
        from amw import fuer_dich
        self.oeffnen("fuerdich", self.GRUPPE)
        text = self.tab.js(f"{self.GRUPPE}.innerText").lower()                                     # Etikett in Großbuchstaben (CSS)
        offen = len([e for e in fuer_dich.sammeln(self.con, self.pid)["eintraege"] if e["art"] == "frage"])   # die Grundlage bringt eigene mit
        self.assertTrue(self.tab.js(f"{self.GRUPPE}.querySelector('h4').innerText").endswith(str(offen)))
        zeilen = self.tab.js(f"[...{self.GRUPPE}.querySelectorAll('.fd-zeile')].map(z => z.dataset.id)")
        self.assertEqual(zeilen[0], f"F{self.f1}")                                                 # blockierte zuerst
        self.assertIn(f"F{self.f2}", zeilen)
        self.assertIn("blockiert", text)
        self.assertIn("seit 5 h", text)
        self.assertIn("neu", text)                                                                 # unter 1 min (nicht „seit 0 h“)
        self.assertNotIn("seit 0", text)
        self.assertEqual(self.tab.js("t('uk_seit_t', {n: 2})"), "seit 2 T")
        self.assertNotIn("hängt", text)
        self.tab.js(f"{self.GRUPPE}.querySelector('.fd-zeile').click()")
        self.warten("document.querySelector('#fuer-dich .fd-frage .karte.frage')")                 # A2113: Details auf Klick, gleich hier

    def test_zahl_zaehlt_alle_offenen(self):
        """A1993: höchstens 6 Zeilen – die Zahl an „Fragen n“ zählt alle offenen, „n weitere Fragen“ klappt den Rest in der Gruppe auf."""
        from amw import fuer_dich
        for i in range(23):
            fid = kern.frage_neu(self.con, self.pid, "CC1", "entwickler", f"Frage {i}?", [("A", "ja")], "A", "weil", geprueft="x")
            with db.schreiben(self.con):
                self.con.execute("UPDATE frage SET an = 'entwickler' WHERE id = ?", (fid,))
        offen = len([e for e in fuer_dich.sammeln(self.con, self.pid)["eintraege"] if e["art"] == "frage"])
        self.assertGreaterEqual(offen, 25)
        self.oeffnen("fuerdich", self.GRUPPE)
        self.assertTrue(self.tab.js(f"{self.GRUPPE}.querySelector('h4').innerText").endswith(str(offen)))
        self.assertEqual(self.tab.js(f"{self.GRUPPE}.querySelectorAll('.fd-zeile').length"), 6)
        self.assertIn(str(offen - 6), self.tab.js(f"{self.GRUPPE}.querySelector('.ue-mehr').innerText"))
        self.tab.js(f"{self.GRUPPE}.querySelector('.ue-mehr').scrollIntoView({{block: 'center'}})")   # tippen trifft nur, was im Bild ist
        self.tippen("#fuer-dich .fd-gruppe[data-art=frage] .ue-mehr")
        self.warten(f"{self.GRUPPE}.querySelectorAll('.fd-zeile').length === {offen}")
        self.tab.js("zeige('fuerdich', true)")                                                       # Takt zeichnet neu: bleibt aufgeklappt
        self.warten(f"{self.GRUPPE}.querySelectorAll('.fd-zeile').length === {offen} && !{self.GRUPPE}.querySelector('.ue-mehr')")

    def test_rundgang(self):
        for g in ("pc", "handy"):
            for th in ("hell", "dunkel"):
                self.assertEqual(self.besuchen("fuerdich", "fuer-dich-fragen", bereit=self.GRUPPE, g=g, t=th), [], f"{g} {th}")
