"""A2460 (KR14/B3002): die Oberfläche ändert sich an zwei Stellen – Betrieb › Rechner › Sicherungen zeigt die letzte Aufräum-Runde
(„Aufgeräumt … · n · x GB“ bzw. „Aufräumen wartet auf Freigabe“), Einstellungen › Dieser PC hat „Sicherungen: alle behalten (Tage)“
statt der Anzahl. Rundgang in allen Größen und Themen (Bilder mit AMW_RUNDGANG_BILDER)."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import os
import tempfile
import unittest
from unittest import mock

from amw import db, stand, work_aufraeumen
from tests.rundgang import Rundgang

ZEILE = "bt-aufraeumen-stand"
SCROLLEN = ("(function s(){const e=%s; if(e){e.scrollIntoView({block:'center'}); e.dataset.a2460='1'} else setTimeout(s,50)})()")
FELD = "[...document.querySelectorAll('#inhalt *')].find(x => x.children.length === 0 && /^Sicherungen: alle behalten/.test(x.textContent.trim()))"


class Bilder(Rundgang):
    FREI = True

    def daten(self):
        super().daten()
        lokal = tempfile.mkdtemp(prefix="a2460-lokal-")                 # eigene Merkdatei – die Freigabe bleibt in diesem Test
        u = mock.patch.dict(os.environ, {"LOCALAPPDATA": lokal})
        u.start()
        self.addCleanup(u.stop)
        stand.leeren()                                                   # A3010 (L9342, L9491): kein gemerkter Betrieb-Stand der
        self.addCleanup(stand.leeren)                                    # Klasse davor (gleiche Projekt-Nr. in jedem Test)
        if self.FREI:
            work_aufraeumen.freigeben("Entwickler")
            m = work_aufraeumen._merk_lesen()
            m["letzte"] = {"zeit_utc": db.jetzt(), "anzahl": 42, "bytes": 3 * 2 ** 30}
            work_aufraeumen._merk_schreiben(m)
        else:                                                            # eigener, leerer Merk-Stand – unabhängig von der Reihenfolge
            work_aufraeumen._merk_schreiben({})
            self.assertEqual(work_aufraeumen.stand(), {"frei": False, "zeit_utc": None, "anzahl": 0, "bytes": 0})

    def test_betrieb_zeigt_die_letzte_runde(self):
        self.ueberall("betrieb", ort="a2460-betrieb-aufgeraeumt", tun="zumBetrieb('rechner'); " + SCROLLEN % f"document.getElementById('{ZEILE}')",
                      danach=f"document.querySelector('#{ZEILE}[data-a2460]')")
        self.assertRegex(self.tab.js(f"document.getElementById('{ZEILE}').textContent"), r"^Aufgeräumt .*: 42 · 3")

    def test_einstellung_tage(self):
        self.ueberall("einstellungen-pc", ort="a2460-einstellungen-sicherungen", bereit=FELD, tun=SCROLLEN % FELD,
                      danach="document.querySelector('[data-a2460]')")


class VorDerFreigabe(Bilder):
    FREI = False

    def test_betrieb_zeigt_die_letzte_runde(self):
        self.besuchen("betrieb", ort="a2460-betrieb-wartet", tun="zumBetrieb('rechner'); " + SCROLLEN % f"document.getElementById('{ZEILE}')",
                      danach=f"document.querySelector('#{ZEILE}[data-a2460]')")
        self.assertEqual(self.tab.js(f"document.getElementById('{ZEILE}').textContent"), "Aufräumen wartet auf Freigabe")

    def test_einstellung_tage(self):
        pass


if __name__ == "__main__":
    unittest.main()
