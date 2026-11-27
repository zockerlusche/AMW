"""A2166 (Kleinprobe A2009, D1902 v2): Einstellungen in Gruppen – jede Gruppe speichert über den bisherigen Weg (/api/einstellungen/projekt)
nur ihre eigenen Werte; was in anderen Gruppen steht, bleibt unverändert. PC und Handy, hell und dunkel."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import json
import unittest

from amw import kern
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
        self.speichern("freigaben", "[...document.querySelectorAll('.eg-inhalt select')].find(x => x.querySelector('option[value=\"co+lead\"]'))", "co+lead")
        nach = self.projekt()
        self.assertEqual(nach.get("thema_freigabe"), "co+lead")
        self.assertNotIn("versionen", set(nach) - set(vorher))                   # Auslieferung nicht mitgeschickt
        self.assertNotIn("entwickler_name", set(nach) - set(vorher))             # Projekt nicht mitgeschickt
        self.speichern("auslieferung", "[...document.querySelectorAll('.eg-inhalt select')].find(x => x.querySelector('option[value=pflicht]'))", "pflicht")
        nach2 = self.projekt()
        self.assertEqual((nach2.get("versionen"), nach2.get("thema_freigabe")), ("pflicht", "co+lead"))   # Freigaben bleibt

    TEXT = "document.querySelector('.eg-inhalt').innerText"

    def test_a2184_veraltetes_raus(self):
        """A2184 (D2099, W2498): spec_*, Prüfstufen und Release-Takt stehen nicht mehr auf der Seite – gespeicherte Werte bleiben."""
        kern.projekt_einstellen(self.con, self.pid, kern.ENTWICKLER, spec_frei="lead", release_takt="taeglich", pruefstufen="an")
        for g in ("freigaben", "auslieferung"):
            self.oeffnen("einstellungen-" + g, f"document.querySelector('.eg-inhalt[data-g={g}] .karte')")
            for weg in ("e_spec_vorlegen", "e_spec_frei", "e_pruefstufen", "e_release_takt"):
                self.assertNotIn(self.tab.js(f"t('{weg}')"), self.tab.js(self.TEXT), weg)
            self.assertFalse(self.tab.js("!!document.querySelector('.eg-inhalt input[type=time], .eg-inhalt option[value=taeglich]')"))
        self.speichern("auslieferung", "[...document.querySelectorAll('.eg-inhalt select')].find(x => x.querySelector('option[value=pflicht]'))", "pflicht")
        e = self.projekt()
        self.assertEqual((e["spec_frei"], e["release_takt"], e["pruefstufen"]), ("lead", "taeglich", "an"))   # nichts gelöscht

    def test_a2184_alt_gesperrt_mit_buendel(self):
        """abnahme_kette und merge_dienst sind „alt“; solange buendel_ausliefern an ist, gesperrt und werden nicht mitgeschickt."""
        kern.projekt_einstellen(self.con, self.pid, kern.ENTWICKLER, buendel_ausliefern="an", abnahme_kette="an")
        self.oeffnen("einstellungen-freigaben", "document.querySelector('.eg-inhalt[data-g=freigaben] .karte')")
        kette = "[...document.querySelectorAll('.eg-inhalt .feld')].find(f => f.querySelector('label').textContent.startsWith(t('e_abnahme_kette')))"
        self.assertTrue(self.tab.js(f"{kette}.querySelector('select').disabled"))
        self.assertTrue(self.tab.js(f"!!{kette}.querySelector('.e-alt')"))
        self.assertIn(self.tab.js("t('e_alt_gesperrt')"), self.tab.js(f"{kette}.innerText"))
        self.speichern("freigaben", "[...document.querySelectorAll('.eg-inhalt select')].find(x => x.querySelector('option[value=\"co+lead\"]'))", "co+lead")
        self.assertEqual(self.projekt()["abnahme_kette"], "an")

    def test_a2184_neue_felder_in_ihren_gruppen_und_gespeichert(self):
        felder = {"freigaben": ("e_thema_freigabe", "e_grobplan_freigabe", "e_feinplan_freigabe", "e_abschluss_freigabe"),
                  "auslieferung": ("e_buendel_ausliefern", "e_buendel_n", "e_buendel_x_h", "e_veroeffentlichen", "e_abnahme_frist", "e_sprachpruefung"),
                  "modelle": ("e_planer_grenze",), "projekt": ("e_verteilen", "e_ausfall", "e_ruhe", "e_eskalation", "e_fragen_takt", "e_fragen_frist"),
                  "pc": ("e_limit_halt_pc", "e_plaetze_pc", "e_projekt_rang")}
        for g, keys in felder.items():
            self.oeffnen("einstellungen-" + g, f"document.querySelector('.eg-inhalt[data-g={g}] .karte')")
            labels = self.tab.js("[...document.querySelectorAll('.eg-inhalt .feld label')].map(l => l.textContent)")
            for k in keys:
                self.assertIn(self.tab.js(f"t('{k}')"), labels, (g, k))
            hilfe = self.tab.js("[...document.querySelectorAll('.eg-inhalt .feld')].filter(f => !f.querySelector('.sehrleise')).map(f => f.querySelector('label').textContent)")
            for k in keys:
                self.assertNotIn(self.tab.js(f"t('{k}')"), hilfe, (g, k, "ohne Hilfetext"))
        feld = "[...document.querySelectorAll('.eg-inhalt .feld')].find(f => f.querySelector('label').textContent === t('{k}')).querySelector('input')"
        self.oeffnen("einstellungen-auslieferung", "document.querySelector('.eg-inhalt[data-g=auslieferung] .karte')")
        self.speichern("auslieferung", feld.replace("{k}", "e_buendel_n"), "3")
        self.assertEqual(self.projekt()["buendel_n"], 3)

    def test_bilder(self):
        for g in ("projekt", "freigaben", "auslieferung", "modelle", "pc"):
            self.ueberall("einstellungen-" + g, "a2166-" + g, bereit=f"document.querySelector('.eg-inhalt[data-g={g}] .karte')")


if __name__ == "__main__":
    unittest.main()
