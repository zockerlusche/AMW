"""A2214 (Marcels Bild 09:10, TL #35088): Leitstand „Jetzt“ und Status-Leiste zeigen jeden aktiven Agenten mit Paket – auch still
(„still seit …“), sein Lauf steht als „Lauf im Hintergrund“ an seiner Karte; „n gleichzeitig“ und „Fenster n laufen“ stimmen mit den
Karten überein (9: „Fenster 0“ bei drei arbeitenden Codern). W2500: Eck-Information (Zustand, Wochenverbrauch mit Grenze), Halt beim
Wochenlimit und sein Aufheben unter „Zuletzt“; statt „gleichzeitig“ nennt die Überschrift Zahlen mit Namen, jede Karte sagt ab wann.
Rundgang PC/Handy × hell/dunkel. A2374: „Jetzt“, Status-Leiste und „Zuletzt“ sind entfallen – geprüft wird, dass dieselben Fakten im
Team (Lauf, still seit, Paket) und im Herzschlag (Halt beim Wochenlimit und sein Aufheben) stehen."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import datetime

from amw import db, kern, planung
from tests.rundgang import Rundgang


def vor(minuten):
    return (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(minutes=minuten)).strftime("%Y-%m-%dT%H:%M:%SZ")


class Jetzt(Rundgang):
    JETZT = "document.querySelectorAll('.ls-team:not(.platz) #team .ls-agent').length >= 3 && document.querySelector('.ls-amw:not(.platz)')"   # A2374: Team statt Jetzt-Karten

    def daten(self):
        b = planung.bogen_neu(self.con, self.pid, "TL", "Laden", ziel="Z", abnahme="Vorführung")
        planung.bogen_status(self.con, self.pid, "TL", b, "aktiv")
        for k in ("CC1", "CC2", "CC3"):
            kern.agent_neu(self.con, self.pid, k)
        self.a = {}
        for k, titel, status, puls in (("CC1", "Anmeldung", "laeuft", 1), ("CC2", "Schwere Läufe", "wartet", 2), ("CC3", "Hilfetexte", "laeuft", 25)):
            aid = planung.schritt_setzen(self.con, self.pid, "TL", titel=titel, groesse="S", art="mechanisch", agent=k, bogen_id=b)
            gid = kern.agent_zeile(self.con, self.pid, k)["id"]
            with db.schreiben(self.con):
                self.con.execute("UPDATE aufgabe SET status = ?, begonnen_utc = ? WHERE id = ?", (status, vor(30), aid))
                db.einfuegen(self.con, "sitzung", agent_id=gid, claude_sitzung=f"s-{k}", gestartet_utc=vor(90), letzter_puls_utc=vor(puls),
                             schluessel_datei="x.json", zustand="aktiv")
            self.a[k] = aid
        from amw import limithalt
        limithalt.runde(self.con, {"wert": 96.0, "letzter_reset_utc": "2026-11-21 07:00:00"})      # Halt beim Wochenlimit …
        limithalt.runde(self.con, {"wert": 3.0, "letzter_reset_utc": "2026-11-28 07:00:00"})       # … und aufgehoben
        with db.schreiben(self.con):
            self.l = db.einfuegen(self.con, "lauf", projekt_id=self.pid, agent="CC2", beschreibung="Module der Schlange", status="laeuft",
                                  angemeldet_utc=vor(12), start_utc=vor(12), erwartet_min=30, aufgabe_id=self.a["CC2"])

    def test_alle_drei_still_und_hintergrund(self):
        from unittest import mock
        self.groesse("pc")
        p = mock.patch("amw.platte.laufwerke", return_value=[])                  # nicht das echte Laufwerk dieses PCs („Platte knapp“)
        p.start()
        self.addCleanup(p.stop)
        self.oeffnen("start", self.JETZT)
        # A2374 (F5430 A): „Jetzt“, Status-Leiste und „Zuletzt“ sind weg – dieselben Fakten stehen im Team und im Herzschlag
        zeile = lambda k: " ".join(self.tab.js(f"document.querySelector('#team [data-k={k}]').innerText").split())   # noqa: E731
        self.assertEqual(self.tab.js("document.querySelector('#team [data-k=CC2] .st .ls-zustand')?.dataset.zustand"), "testet")   # A2707: ein Status – der Chip (A3027)
        self.assertNotIn("Testlauf läuft", zeile("CC2"))                                           # früher „Lauf im Hintergrund“, dann Text und Chip
        self.assertNotIn(f"L{self.l}", zeile("CC2"))                                                # A2433: ohne L-Nummer
        self.assertIn("still seit", zeile("CC3"))                       # seit A2316 aus echten Signalen (wie die Team-Seite), der Puls allein zählt nicht
        self.assertIn(f"A{self.a['CC2']}", zeile("CC2"))                                             # jede Zeile mit Paket
        herz = self.tab.js("document.querySelector('.ls-herz-liste').innerText")
        self.assertIn("Wochenlimit · Coder angehalten", herz)                                      # (6) Halt beim Wochenlimit … (A2389: Fakten)
        self.assertEqual(herz.count("Wochenlimit · Halt aufgehoben"), 1, herz)                     # … und aufgehoben – einmal, nicht je Agent
        self.assertFalse(self.tab.js("!!document.querySelector('.ls-kopf .ls-wort')"))                              # (5) A2371: läuft – kein Wort
        self.assertEqual(self.tab.js("document.querySelectorAll('.ls-ablauf, .ls-ressourcen').length"), 0)

    def test_rundgang(self):
        self.ueberall("start", "a2214-jetzt", bereit=self.JETZT)
