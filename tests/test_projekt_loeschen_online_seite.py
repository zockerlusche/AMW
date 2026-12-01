"""A2363: Projektwahl im Test-Browser – ein Rest eines gelöschten Projekts steht ohne ↗, mit „entfernen“; der Dialog fragt den
Namen und entfernt nur ihn (ein fremdes Projekt bleibt). Eigene Datei: die Logik-Tests nebenan laufen ohne Browser (leicht)."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import os
import sqlite3
import unittest
from unittest import mock

from amw import abgleich, einstellungen, projekt_loeschen
from tests.rundgang import Rundgang
from tests.test_projekt_loeschen_online import RECHNER, _mit_rechner


class Seite(Rundgang):
    """Projektwahl im Test-Browser: ein Rest steht ohne ↗, mit „entfernen“; der Dialog fragt den Namen und entfernt ihn."""

    def daten(self):
        super().daten()
        self.online = os.path.join(self.ordner.name, "online.db")
        sp = abgleich.SqliteSpeicher(self.online)
        abgleich.Abgleich(self.con, sp).schema()
        o = sqlite3.connect(self.online)
        o.execute("INSERT INTO projekt (uid, name, farbe, rechner, gesehen_utc) VALUES ('rest1', 'Sweep It 3D', 'blau', ?, '2026-11-30T10:00:00Z')",
                  (RECHNER,))
        o.execute("INSERT INTO projekt (uid, name, farbe, rechner, gesehen_utc) VALUES ('fremd1', 'Laptop-Projekt', 'gruen', 'LAPTOP',"
                  " '2026-11-30T10:00:00Z')")
        o.commit()
        o.close()
        alt = abgleich.VERZEICHNIS["projekte"]
        self.addCleanup(abgleich.VERZEICHNIS.__setitem__, "projekte", alt)
        abgleich.Abgleich(self.con, sp).verzeichnis_lesen()
        for p in (mock.patch.object(einstellungen, "wert", _mit_rechner), mock.patch.object(projekt_loeschen, "_speicher", lambda: sp)):
            p.start()
            self.addCleanup(p.stop)

    def liste(self, g):
        self.groesse(g)
        self.oeffnen("start")
        self.thema("dunkel")
        self.tab.js("projektListe(document.querySelector('#projektwahl .pw') || document.querySelector('#projekt-chip'))")
        self.warten("document.querySelector('.pw-liste [data-uid=rest1]')")

    def test_pc_rest_ohne_pfeil_entfernen(self):
        self.liste("pc")
        self.assertNotIn("↗", self.tab.js("document.querySelector('.pw-liste [data-uid=rest1] b').textContent"))
        self.assertIn("↗", self.tab.js("document.querySelector('.pw-liste [data-uid=fremd1] b').textContent"))
        k = "document.querySelector('.pw-liste [data-uid=rest1] .pw-rest-k')"                # TL P1138: als Knopf erkennbar
        self.assertEqual(self.tab.js(f"{k}.textContent"), "Entfernen")
        self.assertNotEqual(self.tab.js(f"getComputedStyle({k}).borderTopStyle"), "none")
        self.assertIsNone(self.tab.js("document.querySelector('.pw-liste [data-uid=fremd1] .pw-rest-k')"))
        self.assertEqual(self.pruefen("a2363-wahl", "pc", "dunkel"), [])
        self.tab.js("document.querySelector('.pw-liste [data-uid=rest1]').click()")
        self.warten("document.querySelector('.pw-rest input')")
        knopf = "document.querySelector('.pw-rest .klein-knopf.rot')"
        self.assertTrue(self.tab.js(f"{knopf}.disabled"))
        self.tab.js("(() => { const x = document.querySelector('.pw-rest input'); x.value = 'Sweep It 3D'; x.dispatchEvent(new Event('input')); })()")
        self.assertFalse(self.tab.js(f"{knopf}.disabled"))
        self.assertEqual(self.pruefen("a2363-rest-dialog", "pc", "dunkel"), [])
        self.tab.js(f"{knopf}.click()")
        self.warten("document.querySelectorAll('.pw-rest .pl-meldung p').length >= 2")
        o = sqlite3.connect(self.online)
        try:
            self.assertEqual(o.execute("SELECT count(*) FROM projekt WHERE uid = 'rest1'").fetchone()[0], 0)
            self.assertEqual(o.execute("SELECT count(*) FROM projekt WHERE uid = 'fremd1'").fetchone()[0], 1)
        finally:
            o.close()

    def test_handy_rest(self):
        self.liste("handy")
        self.assertEqual(self.pruefen("a2363-wahl", "handy", "dunkel"), [])

    def test_loeschen_wahl_1_nur_hier(self):
        """Punkt 5: in der bestehenden Abfrage „1 = nur auf diesem Rechner“ / „2 = überall“ – zwei Rechner (LAPTOP im Verzeichnis)
        → 1 vorgewählt; gelöscht mit 1 bleibt der Online-Eintrag."""
        from amw import db
        with db.schreiben(self.con):
            db.einfuegen(self.con, "projekt", name="Q", angelegt_utc=db.jetzt())
        sp = projekt_loeschen._speicher()
        ab = abgleich.Abgleich(self.con, sp, self.pid)
        ab.hochladen(alle=True)
        uid = self.con.execute("SELECT uid FROM projekt WHERE id = ?", (self.pid,)).fetchone()[0]
        karte = "#e-projekt-loeschen"
        self.groesse("pc")
        self.oeffnen("einstellungen-projekt", f"document.querySelector('{karte} .klein-knopf.rot')")
        self.tab.js(f"document.querySelector('{karte} .klein-knopf.rot').click()")
        self.warten(f"document.querySelector('{karte} .pl-wahl')")
        self.assertEqual(self.tab.js(f"[...document.querySelectorAll('{karte} .pl-wahl label')].map(l => l.textContent)"),
                         ["1 = nur auf diesem Rechner", "2 = überall"])
        self.assertEqual(self.tab.js(f"document.querySelector('{karte} .pl-wahl input:checked').value"), "hier")
        abstand = self.tab.js(f"[...document.querySelectorAll('{karte} .pl-wahl label')].map(l => {{ const r = l.querySelector('input')"
                              ".getBoundingClientRect(); const t = document.createRange(); t.selectNodeContents(l.lastChild);"
                              " return Math.round(t.getBoundingClientRect().left - r.right); })")
        self.assertTrue(all(0 <= a <= 16 for a in abstand), abstand)                         # Kreis direkt vor dem Text
        self.assertIn("Auch online", self.tab.js(f"document.querySelector('{karte} .pl-online').textContent"))
        self.tab.js(f"document.querySelector('{karte}').scrollIntoView({{block: 'start'}})")
        self.assertEqual(self.pruefen("a2363-loeschen-wahl", "pc", "dunkel"), [])
        self.tab.js(f"(() => {{ const x = document.querySelector('{karte} .pl-inhalt input[type=text]'); x.value = 'P';"
                    " x.dispatchEvent(new Event('input')); })()")
        self.tab.js(f"[...document.querySelectorAll('{karte} .pl-inhalt .klein-knopf.rot')].pop().click()")
        self.warten(f"document.querySelectorAll('{karte} .pl-meldung p').length >= 2")
        self.assertIsNone(self.con.execute("SELECT 1 FROM projekt WHERE uid = ?", (uid,)).fetchone())
        o = sqlite3.connect(self.online)
        try:
            self.assertEqual(o.execute("SELECT count(*) FROM projekt WHERE uid = ?", (uid,)).fetchone()[0], 1)
        finally:
            o.close()
        self.assertIn("Nur auf diesem Rechner", self.tab.js(f"document.querySelector('{karte} .pl-meldung').textContent"))

    def test_loeschen_rechnerzahl_unbekannt_nichts_vorgewaehlt(self):
        """TL P1138: ist die Zahl der Rechner unbekannt, ist nichts vorgewählt – Löschen erst nach einer Wahl."""
        sp = projekt_loeschen._speicher()
        abgleich.Abgleich(self.con, sp, self.pid).hochladen(alle=True)
        p = mock.patch.object(projekt_loeschen, "rechner_anzahl", lambda sp=None: None)
        p.start()
        self.addCleanup(p.stop)
        karte = "#e-projekt-loeschen"
        self.groesse("pc")
        self.oeffnen("einstellungen-projekt", f"document.querySelector('{karte} .klein-knopf.rot')")
        self.tab.js(f"document.querySelector('{karte} .klein-knopf.rot').click()")
        self.warten(f"document.querySelector('{karte} .pl-wahl')")
        self.assertIsNone(self.tab.js(f"document.querySelector('{karte} .pl-wahl input:checked')"))
        self.tab.js(f"(() => {{ const x = document.querySelector('{karte} .pl-inhalt input[type=text]'); x.value = 'P';"
                    " x.dispatchEvent(new Event('input')); })()")
        los = f"[...document.querySelectorAll('{karte} .pl-inhalt .klein-knopf.rot')].pop()"
        self.assertTrue(self.tab.js(f"{los}.disabled"))
        self.tab.js(f"(() => {{ const r = document.querySelector('{karte} .pl-wahl input[value=hier]'); r.checked = true;"
                    " r.dispatchEvent(new Event('change', {bubbles: true})); })()")
        self.assertFalse(self.tab.js(f"{los}.disabled"))


if __name__ == "__main__":
    unittest.main()
