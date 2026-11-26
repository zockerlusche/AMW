"""A2084 (nach Kleinprobe A2007, Lead #34299/#34302): Planung aufgeräumt – sechs Reiter direkt unter dem Titel, Termin/Risiko/Qualität
nur bei Abweichung als ruhige Zeile mit Weg, Meilensteine mit fertigen eingeklappt, keine Balken-Übersicht und kein „Stand jetzt“.
Grob- und Feinplan der früheren Reiter „Meilensteine“/„Pakete“ stehen mit allen Handlungen im Projektweg (#meilensteine, #pakete),
der Verlauf (#verlauf) im Projektweg; die alten Wege führen dorthin."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import unittest

from amw import db, planung
from tests.rundgang import Rundgang

REITER = "[...document.querySelectorAll('#inhalt .bereich-reiter button')].map(b => b.textContent.replace(/ \\(\\d+\\)$/, ''))"


class Seite(Rundgang):
    def daten(self):
        from amw import kern
        kern.agent_neu(self.con, self.pid, "CC1")
        self.aktiv = planung.bogen_neu(self.con, self.pid, "TL", "Speichern", ziel="Z", abnahme="Vorführung")
        planung.bogen_status(self.con, self.pid, "TL", self.aktiv, "aktiv")
        self.fertig = planung.bogen_neu(self.con, self.pid, "TL", "Alter Stand", ziel="Z", abnahme="Vorführung")
        with db.schreiben(self.con):
            self.con.execute("UPDATE bogen SET status = 'fertig', fertig_utc = ? WHERE id = ?", (db.jetzt(), self.fertig))
        planung.schritt_setzen(self.con, self.pid, "TL", titel="Spielstand anlegen", bogen_id=self.aktiv, agent="CC1")

    def test_sechs_reiter_direkt_unter_dem_titel(self):
        self.oeffnen("planung", "document.querySelector('#inhalt .bereich-reiter') && document.querySelector('.zeitleiste')")
        self.assertEqual(self.tab.js(REITER), ["Meilensteine", "Aufgaben", "Leitbild", "Risiken", "Plan-Check", "Protokoll"])
        self.assertTrue(self.tab.js("(() => { const k = document.querySelector('#inhalt .seitenkopf'), r = document.querySelector('#inhalt .bereich-reiter');"
                                    " return k.nextElementSibling === r || k.lastElementChild === r; })()"))           # direkt unter dem Titel
        self.assertFalse(self.tab.js("!!document.querySelector('#inhalt .signal, #stand-jetzt, .ueb-flaeche')"))   # keine Ampeln, nicht doppelt
        self.assertFalse(self.tab.js("!!document.querySelector('.pl-abweichung')"))                                 # alles grün: nichts
        self.assertFalse(self.tab.js("document.querySelector('.tl-fertige').open"))                                 # fertige eingeklappt
        self.tab.js("[...document.querySelectorAll('.pl-wege a')].find(a => a.textContent.startsWith('Gesamtplan')).click()")
        self.warten("zustand.sicht === 'projektweg' && document.querySelector('.pjw-seg [data-reiter=gesamtplan].an')")

    def test_abweichung_als_ruhige_zeile_mit_weg(self):
        planung.risiko_setzen(self.con, self.pid, "TL", titel="Speicher voll", wahrscheinlichkeit=4, auswirkung=4)
        self.oeffnen("planung", "document.querySelector('.pl-abweichung')")
        zeile = self.tab.js("document.querySelector('.pl-abweichung[data-k=risiko]').innerText")
        self.assertIn("Risiko rot", zeile)
        self.assertIn("1 offene Risiken, höchster Wert 16", zeile)
        self.tab.js("document.querySelector('.pl-abweichung[data-k=risiko] a').click()")
        self.warten("[...document.querySelectorAll('#inhalt .bereich-reiter button.an')].some(b => b.textContent.startsWith('Risiken'))")

    def test_grob_und_feinplan_im_projektweg(self):
        for adresse, schritt, reiter, art in (("meilensteine", 1, "meilensteine", "grob"), ("pakete", 2, "pmpakete", "plan")):
            with self.subTest(adresse=adresse):
                self.oeffnen(adresse, f"zustand.sicht === 'projektweg' && document.querySelector('#inhalt .pm-ansicht')?.dataset.pm === '{art}'")
                self.assertEqual(self.tab.js("zustand.pwSicht"), schritt)
                self.assertEqual(self.tab.js("document.querySelector('.pjw-seg .an').dataset.reiter"), reiter)
        self.oeffnen("planung", "typeof zeige === 'function'")                   # der alte Weg über die Planung führt ebenso hin
        self.tab.js("zustand.planReiter = 'meilensteine'; void zeige('planung', true)")
        self.warten("zustand.sicht === 'projektweg' && document.querySelector('#inhalt .pm-ansicht')?.dataset.pm === 'grob'")

    def test_verlauf_im_projektweg(self):
        self.oeffnen("verlauf", "zustand.sicht === 'projektweg' && document.querySelector('#inhalt .pjw-verlauf')")
        self.assertTrue(self.tab.js("zustand.pwVerlaufAlle"))

    def test_bilder(self):
        self.ueberall("planung", "a2084-planung", bereit="document.querySelector('.zeitleiste')")
        self.ueberall("meilensteine", "a2084-meilensteine", bereit="document.querySelector('#inhalt .pm-ansicht')")


if __name__ == "__main__":
    unittest.main()
