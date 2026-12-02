"""A2006: Leitstand als Startseite – Aufbau von oben nach unten, Nachladen ohne Springen, Karten öffnen ihr Ding, Projektdetails im
Seitenfenster, Steuerung über den Knopf, Leerzustand, PC und Handy, hell und dunkel; die alten Karten und der Team-Baum sind weg."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import unittest

from amw import arbeitspaket, db, kern, planung
from tests.rundgang import OnlineRundgang, Rundgang

FERTIG = "document.querySelector('.ls-zahlen:not(.platz)') && document.querySelector('.ls-pakete:not(.platz)')"   # A2374: Pakete statt Ablauf


def bestand(con, pid):
    kern.agent_neu(con, pid, "CC1")
    m = planung.bogen_neu(con, pid, "TL", "Speichern", ziel="Z", abnahme="Vorführung", zieldatum="2026-01-01")
    planung.bogen_status(con, pid, "TL", m, "aktiv")
    a = planung.schritt_setzen(con, pid, "TL", titel="Spielstand anlegen und laden", bogen_id=m, agent="CC1", groesse="S", art="mechanisch")
    b = planung.schritt_setzen(con, pid, "TL", titel="Spielstand löschen", bogen_id=m, groesse="S", art="mechanisch", nach=[a])
    c = planung.schritt_setzen(con, pid, "TL", titel="Speicherplätze zählen", bogen_id=m, groesse="S", art="mechanisch")
    with db.schreiben(con):
        con.execute("UPDATE aufgabe SET status = 'laeuft', begonnen_utc = ? WHERE id = ?", (db.jetzt(), a))
        con.execute("UPDATE aufgabe SET status = 'fertig', fertig_utc = ?, beleg = 'abc1234' WHERE id = ?", (db.jetzt(), c))
    arbeitspaket.setzen(con, pid, "TL", a, art="agent")
    return {"a": a, "b": b, "c": c, "m": m}


class Seite(Rundgang):
    def daten(self):
        self.nr = bestand(self.con, self.pid)

    def test_aufbau_von_oben_nach_unten(self):
        for g in ("pc", "handy"):
            self.groesse(g)
            self.oeffnen("start", FERTIG)
            reihe = self.tab.js("['.ls-kopf', '.ls-fuer-zeile', '.ls-zahlen', '.ls-amw', '.ls-pakete']"       # A2381: keine Steuerung mehr darunter
                                ".map(s => document.querySelector(s)).map(e => e && Math.round(e.getBoundingClientRect().top + scrollY))")
            self.assertNotIn(None, reihe, g)
            self.assertEqual(reihe, sorted(reihe), g)                                                 # A2371/A2374: Kopf, Für dich, Zahlen, AMW|Team, Pakete
            self.assertEqual(self.tab.js("document.querySelectorAll('.ls-ressourcen, .ls-ablauf, .ls-system, .ls-protokoll, .ls-zeitplan').length"), 0)   # A2374: alte Blöcke weg
            self.assertIn("1 von 3", self.tab.js("document.querySelector('.ls-zahlen').textContent"))
            self.assertEqual(self.tab.js("document.querySelectorAll('.ue-kachel, .tm-baum, .tm-liste, .ue-bogen').length"), 0)   # alte Karten weg

    def test_team_zeile_oeffnet_den_agenten(self):
        """A2374: statt der Jetzt-Karte (Ablauf) steht das laufende Paket im Team; die Zeile öffnet den Agenten mit seinem Paket."""
        self.oeffnen("start", FERTIG + " && document.querySelector('#team [data-k=CC1]')")
        self.tab.js("document.querySelector('#team [data-k=CC1]').click()")
        self.warten("document.querySelector('.agent-dialog')")

    def test_kopf_und_steuerung(self):
        """A2371: oben nur Pausieren, Bildschirm, Notbremse. A2381: die frühere Steuerung steht unter Betrieb › Rechner (Adresse #steuerung)."""
        self.oeffnen("start", FERTIG)
        self.assertEqual(self.tab.js("document.querySelectorAll('.ls-kopf .ls-knoepfe button').length"), 3)
        self.assertFalse(self.tab.js("!!document.querySelector('#steuerung, #steuerung-titel')"))
        self.tab.js("zurSteuerung()")
        self.warten("zustand.sicht === 'betrieb' && document.querySelector('#bt-steuerung')")

    def test_nachladen_springt_nicht(self):
        """Die Plätze für Zahlen, AMW, Team und Pakete stehen schon vor /api/leitstand; im 15-s-Takt kommt er nur bei neuem Stempel neu."""
        self.oeffnen("start", FERTIG)
        n = self.tab.js("performance.getEntriesByType('resource').filter(r => r.name.includes('/api/leitstand')).length")
        self.tab.js("void zeige('start', true)")
        self.warten(FERTIG)
        self.assertEqual(self.tab.js("performance.getEntriesByType('resource').filter(r => r.name.includes('/api/leitstand')).length"), n)

    def test_bilder(self):
        self.ueberall("start", "a2006-leitstand", bereit=FERTIG)


class Leer(Rundgang):
    def daten(self):
        pass

    def test_neues_projekt(self):
        """A2374 (F5430 A, #38189 leer bleibt leer): ohne Pakete kein Hinweis-Block mehr – die Pakete sagen „nichts“, der Weg zum Konzept
        steht im Projektweg."""
        bereit = "document.querySelector('.ls-pakete:not(.platz)')"
        self.oeffnen("start", bereit)
        self.assertIn("nichts", self.tab.js("document.querySelector('.ls-pakete').textContent"))
        self.assertFalse(self.tab.js("!!document.querySelector('.ls-leer')"))
        self.ueberall("start", "a2006-leer", bereit=bereit)


class Online(OnlineRundgang):
    def daten(self):
        self.nr = bestand(self.con, self.pid)

    def test_online_derselbe_leitstand(self):
        self.oeffnen("start", FERTIG)
        self.assertIn("1 von 3", self.tab.js("document.querySelector('.ls-zahlen').textContent"))


if __name__ == "__main__":
    unittest.main()
