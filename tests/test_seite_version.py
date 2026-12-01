"""A2366 (Marcel 18:30, D2624): ein Tab von vor dem Release lief mit dem alten Skript weiter. Die Seite trägt jetzt ihre Version; meldet der
Dienst eine andere, lädt sie still neu, wenn nichts stört – höchstens einmal je Version. Ist ein Feld bearbeitet, kommt nur eine ruhige
Leiste oben (sie überlagert, die Seite wird nicht höher), kein Neuladen."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
from unittest import mock

from amw import __version__, kern
from tests.rundgang import Rundgang

# Lage des Inhalts im Fenster: die Leiste überlagert, nichts darunter rückt (die Höhe selbst ändert der Takt mit frischen Zahlen)
LAGE = "[Math.round(document.querySelector('#inhalt').getBoundingClientRect().top), Math.round(scrollY)]"
# Erst wenn der Leitstand sichtbar steht und kein stiller Neubau läuft (allein gestartet ist der erste Aufbau langsamer)
BEREIT = "!!document.querySelector('#inhalt > .seitenkopf') && !document.querySelector('main[aria-hidden]')"
# Ein halb ausgefülltes Feld im Seitenkopf: als bearbeiteter Teil bleibt er beim stillen Tausch stehen (A2217), die Reihenfolge
# der übrigen Teile bleibt gleich
FELD = """try { sessionStorage.removeItem('amw-neu-geladen'); } catch (e) {} window.__alt = true;
  { const i = el('input', { value: '' }); i.className = 'probe-feld'; document.querySelector('#inhalt > .seitenkopf').append(i);
    i.value = 'halb'; i.focus(); } true"""


class SeiteVersion(Rundgang):
    def daten(self):
        kern.agent_neu(self.con, self.pid, "CC1")

    def neue_version(self):
        p = mock.patch("amw.__version__", "999.0.0")          # /api/start liest die Version bei jeder Anfrage, die Seite trägt die alte
        p.start()
        self.addCleanup(p.stop)

    def test_seite_traegt_ihre_version(self):
        self.groesse("pc")
        self.oeffnen("start")
        self.assertEqual(self.tab.js("SEITE_VERSION"), __version__)
        self.assertIsNone(self.tab.js("document.getElementById('neue-version')"))   # gleiche Version: nichts

    def test_ruhig_laedt_still_neu_und_nur_einmal(self):
        self.groesse("pc")
        self.oeffnen("start")
        self.tab.js("try { sessionStorage.removeItem('amw-neu-geladen'); } catch (e) {} window.__alt = true; true")
        self.neue_version()
        self.tab.js("kopfAktualisieren(); true")
        self.warten("window.__alt !== true && document.readyState === 'complete' && typeof zeige === 'function'", 15)   # neu geladen
        self.warten("!!document.getElementById('neue-version')", 20)   # die Seite trägt (im Test) weiter die alte Version: einmal, dann Leiste
        self.tab.js("window.__alt2 = true; true")
        self.tab.js("kopfAktualisieren(); true")
        self.stabil("!!document.getElementById('neue-version')")
        self.assertTrue(self.tab.js("window.__alt2 === true"))                       # keine Schleife

    def test_bearbeitet_kein_neuladen_nur_leiste(self):
        for g in ("pc", "handy"):
            with self.subTest(g=g):
                self.groesse(g)
                self.oeffnen("start", BEREIT)
                self.tab.js(FELD)
                lage = self.tab.js(LAGE)
                with mock.patch("amw.__version__", "999.0.0"):        # nur in diesem Durchgang – sonst lädt das nächste Öffnen still neu
                    self.tab.js("kopfAktualisieren(); true")
                    self.warten("!!document.getElementById('neue-version')", 10)
                    self.assertTrue(self.tab.js("window.__alt === true"), g)                               # nicht neu geladen
                    self.assertEqual(self.tab.js("document.querySelector('.probe-feld').value"), "halb", g)  # die Eingabe bleibt
                    self.assertIn("999.0.0", self.tab.js("document.getElementById('neue-version').textContent"), g)
                    self.assertEqual(self.tab.js("getComputedStyle(document.getElementById('neue-version')).position"), "fixed", g)
                    self.assertEqual(self.tab.js(LAGE), lage, g)                                            # nichts verschoben


if __name__ == "__main__":
    import unittest
    unittest.main()
