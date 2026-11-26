"""A2166 (Kleinprobe A2009, D1902 v2): Einstellungen in Gruppen – jede Gruppe speichert über den bisherigen Weg (/api/einstellungen/projekt)
nur ihre eigenen Werte; was in anderen Gruppen steht, bleibt unverändert. PC und Handy, hell und dunkel."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import json
import unittest

from tests.rundgang import Rundgang


class Seite(Rundgang):
    def projekt(self):
        return json.loads(self.con.execute("SELECT einstellungen FROM projekt WHERE id = ?", (self.pid,)).fetchone()[0] or "{}")

    def speichern(self, gruppe, feld_js, wert):
        self.oeffnen("einstellungen-" + gruppe, f"document.querySelector('.eg-inhalt[data-g={gruppe}] .karte')")
        self.tab.js(f"{{ const s = {feld_js}; s.value = {json.dumps(wert)}; s.dispatchEvent(new Event('change')); }}")
        self.tab.js("[...document.querySelectorAll('.eg-inhalt .karte button')].find(b => b.textContent === 'Speichern').click()")
        self.warten("[...document.querySelectorAll('.toast')].some(t => t.textContent.startsWith('Gespeichert'))")

    def test_jede_gruppe_speichert_nur_ihre_werte(self):
        vorher = self.projekt()
        self.speichern("freigaben", "[...document.querySelectorAll('.eg-inhalt select')].find(x => x.querySelector('option[value=entwickler]'))", "lead")
        nach = self.projekt()
        self.assertEqual(nach.get("spec_frei"), "lead")
        self.assertNotIn("versionen", set(nach) - set(vorher))                   # Auslieferung nicht mitgeschickt
        self.assertNotIn("entwickler_name", set(nach) - set(vorher))             # Projekt nicht mitgeschickt
        self.speichern("auslieferung", "[...document.querySelectorAll('.eg-inhalt select')].find(x => x.querySelector('option[value=pflicht]'))", "pflicht")
        nach2 = self.projekt()
        self.assertEqual((nach2.get("versionen"), nach2.get("spec_frei")), ("pflicht", "lead"))   # Freigaben bleibt

    def test_bilder(self):
        for g in ("projekt", "freigaben", "modelle", "pc"):
            self.ueberall("einstellungen-" + g, "a2166-" + g, bereit=f"document.querySelector('.eg-inhalt[data-g={g}] .karte')")


if __name__ == "__main__":
    unittest.main()
