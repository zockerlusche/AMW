"""A2395 (Marcel 04.12. 15:41/15:43, TL #39450/#39453): Einstellungen › Agenten zeigt je Agent drei Felder – Agenten-ID (fest),
Rufname (frei), Rolle (Auswahl inkl. Co-Dev) – je ein Wort und das Feld, keine Erklärsätze. Die Oberfläche zeigt überall den
Rufnamen (eine Anzeige-Funktion); die Agenten-ID bleibt Schlüssel."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import time
import unittest

from amw import kern
from tests.rundgang import Rundgang
from tests.test_leitstand_abnahme import FERTIG


class Seite(Rundgang):
    def daten(self):
        kern.agent_neu(self.con, self.pid, "CC1", fachgebiet="Coder")                  # TL legt der Rundgang selbst an

    def zeile(self):
        return self.con.execute("SELECT rolle, fachgebiet, rufname FROM agent WHERE kennung = 'CC1'").fetchone()

    def test_drei_felder_rufname_und_rolle_ueber_die_seite(self):
        self.groesse("pc")
        self.oeffnen("einstellungen", "document.querySelector('#agenten-einstellungen .ae-form')")
        self.tab.js("[...document.querySelectorAll('.ae-wahl > button')].find(b => b.textContent.includes('CC1')).click(); true")
        self.warten("document.querySelector('.ae-form').dataset.k === 'CC1'")
        wer = self.tab.js("document.querySelector('.ae-form .ae-block').innerText")
        for wort in ("Agenten-ID", "Rufname", "Rolle", "CC1"):
            self.assertIn(wort, wer)
        for alt in ("führt das Projekt", "frei wählbar", "Umbenennen geht"):              # keine Erklärsätze mehr
            self.assertNotIn(alt, wer)
        self.assertFalse(self.tab.js("!!document.querySelector('.ae-form input[list]')"))   # Rolle ist eine Auswahl, kein Freitext
        rollen = self.tab.js("[...document.querySelectorAll('.ae-form select[data-f=rolle] option')].map(o => o.value)")
        for r in ("lead", "Coder", "Co-Dev"):
            self.assertIn(r, rollen)
        self.tab.js("(() => { const f = document.querySelector('.ae-form'); f.querySelector('input[data-f=rufname]').value = 'Kim';"
                    " f.querySelector('select[data-f=rolle]').value = 'Co-Dev'; f.querySelector('.ae-knoepfe button').click(); })()")
        ende = time.time() + 30
        while time.time() < ende and tuple(self.zeile()) != (None, "Co-Dev", "Kim"):
            time.sleep(0.2)
        self.assertEqual(tuple(self.zeile()), (None, "Co-Dev", "Kim"))
        self.warten("document.querySelector('.ae-wahl > button.an .tm-name')?.textContent === 'Kim'")   # Liste: Rufname, ID leise dahinter
        self.assertEqual(self.tab.js("document.querySelector('.ae-wahl > button.an .tm-kennung').textContent"), "CC1")
        # Rolle zurück auf Lead über die Seite: rolle = lead, das Fachgebiet bleibt
        self.tab.js("(() => { const f = document.querySelector('.ae-form'); f.querySelector('select[data-f=rolle]').value = 'lead';"
                    " f.querySelector('.ae-knoepfe button').click(); })()")
        ende = time.time() + 30
        while time.time() < ende and self.zeile()[0] != "lead":
            time.sleep(0.2)
        self.assertEqual(tuple(self.zeile()), ("lead", "Co-Dev", "Kim"))

    def test_ueberall_der_rufname_die_id_bleibt_schluessel(self):
        kern.agent_einstellen(self.con, self.pid, "Entwickler", "CC1", rufname="Kim")
        kern.posten(self.con, self.pid, "TL", "CC1", "auftrag", "Bitte bauen")         # an die ID
        self.groesse("pc")
        self.oeffnen("start", FERTIG)
        self.warten("document.querySelector('#team [data-k=CC1] b')")
        self.assertEqual(self.tab.js("document.querySelector('#team [data-k=CC1] b').textContent"), "Kim")   # Leitstand › Team
        self.assertEqual(self.tab.js("[rufname('CC1'), wer('CC1'), rufname('TL'), wer('AMW') === t('absender_system')]"), ["Kim", "Kim", "TL", True])
        self.tab.js("agentDialog('CC1'); true")                                        # Fenster des Agenten: Rufname im Kopf
        self.warten("document.querySelector('.agent-kopf h3')")
        kopf = self.tab.js("document.querySelector('.agent-kopf h3').textContent")
        self.assertTrue(kopf.startswith("Kim"), kopf)
        self.assertIn("CC1", kopf)
        offen = self.con.execute("SELECT count(*) FROM empfang WHERE agent = 'CC1' AND status = 'offen'").fetchone()[0]
        self.assertEqual(offen, 1)                                                       # die Nachricht an die ID ist angekommen


if __name__ == "__main__":
    unittest.main()
