"""Bedienbarkeits-Rundgang Teil 2 (A1614, CCamw2): Planung, Aufgaben (jeder Reiter, Aufgaben-Dialog), Verlauf,
Versionshinweise, Wissen (jeder Reiter), Dokumente (Dokument-Dialog) – je PC und Handy, hell und dunkel, am PC und online
(Gerüst: tests/rundgang.py)."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import unittest

from amw import db, kern, wissen
from tests.rundgang import OnlineRundgang, Rundgang
from tests.test_rundgang import Daten as Grunddaten

WISSEN = ("beschluesse", "regeln", "wortlaut", "notizen")   # A2012: Themen beim Projektweg


class Daten(Grunddaten):
    """Dazu: eine fertige Aufgabe, ein Beschluss mit Wortlaut und Thema, eine Version – damit jede Seite Inhalt hat."""

    def daten(self):
        super().daten()
        self.aid = self.con.execute("SELECT max(id) FROM aufgabe WHERE projekt_id = ?", (self.pid,)).fetchone()[0]
        fertig = kern.aufgabe_neu(self.con, self.pid, "TL", "Knöpfe am Handy groß genug machen", "CC2")
        with db.schreiben(self.con):
            self.con.execute("UPDATE aufgabe SET status = 'fertig', beleg = 'abc1234', begonnen_utc = ?, fertig_utc = ? WHERE id = ?",
                             (db.jetzt(), db.jetzt(), fertig))
        wissen.beschluss_neu(self.con, self.pid, "TL", "Knöpfe", "Knöpfe am Handy sind mindestens 32 px hoch", "Marcel",
                             thema="Oberfläche", neues_thema=True, wortlaut_neu=("Knöpfe am Handy groß genug", "chat", db.jetzt()))
        try:
            wissen.release_version(self.con, self.pid, "Entwickler", "1.0.0", "Erste Version", text="Erste Version für alle.")
        except kern.AmwFehler:
            pass                                         # ohne offene Merge-Zeilen: Versionshinweise bleiben leer


def reiter(sicht, wert, fn):
    """JS: Reiter einer Sicht setzen und neu zeichnen."""
    return f"{sicht} = {wert!r}; {fn}()"


class Seiten(Daten, Rundgang):
    """Jede Seite meines Teils in beiden Größen und Themen."""

    def test_planung(self):
        self.ueberall("planung", bereit="document.querySelector('#rechner-heute')", reiter="zeitleiste")

    def test_ablauf_mit_filter(self):                                   # A2862: statt der Seite #arbeit (Reiter Listen, Offen, Pool, Erledigt)
        self.ueberall("ablauf", "ablauf", bereit="document.querySelector('#inhalt .alf-filter')")

    def test_aufgaben_dialog(self):
        self.ueberall("projektweg", "aufgabe-dialog", bereit="document.querySelector('.pjw-seite')", tun=f"aufgabeDialog({self.aid})",   # A2862: #arbeit ist weg
                      danach="document.querySelector('.dialog-hg .dialog-zu')")

    def test_verlauf(self):
        self.ueberall("verlauf", bereit="zustand.sicht === 'projektweg' && document.querySelector('#pjw-fenster .pjw-hinten-inhalt[data-was=verlauf]')")   # A2084: im Projektweg; A2942: als Seitenfenster

    def test_versionshinweise(self):
        self.ueberall("releases", "versionshinweise", bereit="document.querySelector('#inhalt .vh-version, #inhalt .leer, #inhalt .reiter, #inhalt .seitenkopf')")

    def test_wissen_jeder_reiter(self):
        for r in WISSEN:
            with self.subTest(reiter=r):
                self.ueberall("wissen", f"wissen-{r}", bereit="document.querySelector('#inhalt .reiter')",
                              tun=reiter("zustand.wissenReiter", r, "sichtWissen"),
                              danach=f"zustand.wissenReiter === {r!r} && document.querySelector('.ws-seg .an')?.dataset.f === {r!r}")

    def test_thema_dialog(self):
        tid = self.con.execute("SELECT max(id) FROM thema WHERE projekt_id = ?", (self.pid,)).fetchone()[0]
        self.assertTrue(tid)
        self.ueberall("wissen", "thema-dialog", bereit="document.querySelector('#inhalt .reiter')", tun=f"themaDialog({tid})",
                      danach="document.querySelector('.dialog-hg .dialog-zu')")

    def test_dokumente_und_dialog(self):
        self.ueberall("dokumente", bereit="document.querySelector('.dk-karte')")
        for art in ("bild", "mockup"):
            with self.subTest(art=art):
                self.ueberall("dokumente", f"dokument-dialog-{art}", bereit="document.querySelector('.dk-karte')",
                              tun=f"dokumentDialog({self.dok[art]})", danach="document.querySelector('.dialog-hg .dialog-zu')")


class Postfach(Daten, Rundgang):
    """A1629 Stufe 1: Nachrichten ohne Fragen (nur Hinweis), Art je Zeile, mehrere auf einmal erledigen; Team-Chat; Seite Fragen
    mit eigenem Kopf – je PC/Handy × hell/dunkel geprüft, dazu die Bedienung echt geklickt."""

    def daten(self):
        super().daten()
        kern.posten(self.con, self.pid, "CC2", "Entwickler", "info", "Zweite Meldung an dich")
        kern.posten(self.con, self.pid, "AMW", "Entwickler", "meldung", "Laufwerk C: wird knapp")
        kern.posten(self.con, self.pid, "TL", "CC1,CC2", "auftrag", "Bitte die Hilfe ergänzen", text="Mit Bildern.")

    def test_seiten(self):
        self.ueberall("nachrichten", "postfach", bereit="document.querySelector('.nr-eintrag')")
        self.ueberall("teamchat", bereit="document.querySelector('.tc-eintrag')")

    def test_bedienung(self):
        self.groesse("pc")
        self.tab.js("try { localStorage.clear() } catch (e) {}")
        self.oeffnen("nachrichten", "document.querySelector('.nr-eintrag')")
        txt = self.tab.js("document.querySelector('#inhalt').innerText")
        self.assertRegex(txt, r"(1 Frage|\d+ Fragen) an dich offen")                               # Hinweis statt Fragen im Postfach;
        #                                                                                              seit A2725 zählt auch die Mockup-Abnahme
        self.assertFalse(self.tab.js("[...document.querySelectorAll('.nr-reiter button')].some(b => /Fragen/.test(b.textContent))"))
        self.assertTrue(self.tab.js("!!document.querySelector('.nr-eintrag.system .nr-sym')"))   # ⚙ Meldung der Workbench
        offen = self.tab.js("document.querySelectorAll('.nr-wahl').length")
        self.assertGreaterEqual(offen, 2)
        self.tippen(".nr-sammel input[type=checkbox]")                                           # alle offenen markieren
        self.warten(f"(document.querySelector('.nr-sammel .knopf')?.textContent || '').includes('({offen})')")
        self.tippen(".nr-sammel .knopf")                                                         # Erledigt (n)
        self.warten("!document.querySelector('.nr-wahl')")
        self.oeffnen("teamchat", "document.querySelector('.tc-eintrag')")
        self.assertIn("Bitte die Hilfe ergänzen", self.tab.js("document.querySelector('.tc-liste').innerText"))
        self.oeffnen("fragen", "zustand.sicht === 'fuerdich' && document.querySelector('#fuer-dich')")   # A2113: alte Adresse → „Für dich“
        self.assertEqual(self.tab.js("document.querySelector('#inhalt h1').textContent"), "Fragen")   # A2371: eigene Seite; A2389: „Fragen“


class Kante(Daten, Rundgang):
    """Am Handy enden wischbare Untermenüs im Seitenkopf nicht stumm mitten im Wort: ein Verlauf an der Kante zeigt, dass
    es dort weitergeht (Klassen weiter-r / weiter-l), am PC gibt es keinen."""
    ZEILE = "document.querySelector('.seitenkopf .bereich-reihe')"     # A2862: die Reiter der Planung sind weg – die Reihe des Betriebs

    def test_verlauf_an_der_kante(self):
        self.groesse("handy")
        self.oeffnen("betrieb", "document.querySelector('.seitenkopf .bereich-reihe')")
        z = self.ZEILE
        self.tab.js(f"{z}.scrollLeft = 0; {z}.dispatchEvent(new Event('scroll'))")
        self.warten(f"{z}.classList.contains('weiter-r') && !{z}.classList.contains('weiter-l')")
        self.tab.js(f"{z}.scrollLeft = 30; {z}.dispatchEvent(new Event('scroll'))")
        self.warten(f"{z}.classList.contains('weiter-r') && {z}.classList.contains('weiter-l')")
        self.tab.js(f"{z}.scrollLeft = {z}.scrollWidth; {z}.dispatchEvent(new Event('scroll'))")
        self.warten(f"!{z}.classList.contains('weiter-r') && {z}.classList.contains('weiter-l')")
        self.assertIn("linear-gradient", self.tab.js(f"getComputedStyle({z}).maskImage || getComputedStyle({z}).webkitMaskImage"))
        self.groesse("pc")
        self.oeffnen("betrieb", "document.querySelector('.seitenkopf .bereich-reihe')")
        self.assertFalse(self.tab.js(f"!!document.querySelector('.seitenkopf .weiter-r, .seitenkopf .weiter-l')"))


class Online(Daten, OnlineRundgang):
    """Die Online-Seite (echtes PHP, angemeldet wie ein Mensch): dieselben Seiten und Dialoge meines Teils."""

    def test_seiten(self):
        self.ueberall("planung", "online-planung", bereit="document.querySelector('#rechner-heute')", reiter="zeitleiste")
        self.ueberall("arbeit", "online-arbeit-projektweg", bereit="zustand.sicht === 'projektweg' && document.querySelector('.pjw-seite')")   # A2862: #arbeit → Projektweg
        self.ueberall("verlauf", "online-verlauf", bereit="zustand.sicht === 'projektweg' && document.querySelector('#pjw-fenster .pjw-hinten-inhalt[data-was=verlauf]')")   # A2942
        self.ueberall("releases", "online-versionshinweise", bereit="document.querySelector('#inhalt .vh-version, #inhalt .leer, #inhalt .reiter, #inhalt .seitenkopf')")
        self.ueberall("wissen", "online-wissen", bereit="document.querySelector('#inhalt .reiter')")
        self.ueberall("dokumente", "online-dokumente", bereit="document.querySelector('.dk-karte')")

    def test_dialoge(self):
        self.ueberall("projektweg", "online-aufgabe-dialog", bereit="document.querySelector('.pjw-seite')", tun=f"aufgabeDialog({self.aid})",   # A2862
                      danach="document.querySelector('.dialog-hg .dialog-zu')")
        self.ueberall("dokumente", "online-dokument-dialog", bereit="document.querySelector('.dk-karte')",
                      tun=f"dokumentDialog({self.dok['bild']})", danach="document.querySelector('.dialog-hg .dialog-zu')")


if __name__ == "__main__":
    unittest.main()
