"""A2355 Kleinprobe (TH156 Regel 10, Verfahren aus A2217): Wissen bleibt beim stillen Neuzeichnen ruhig. Ein Eintrag ist rechts
offen, die Liste gescrollt, im Suchfeld steht begonnener Text – eine Takt-Runde mit einem geänderten anderen Beschluss: nur dessen
Zeile wird getauscht, alles andere bleibt dasselbe Element, nichts springt, keine Ladeanzeige. Danach funktionieren alte und neue
Zeilen (sie zeigen in die sichtbare Seite, nicht in die verworfene Kopie). Am Handy bleibt der offene Eintrag offen."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import time

from amw import db, kern, wissen
from tests.rundgang import Rundgang
from tests.test_leitstand_scroll import LADER

ZEILE = "[...document.querySelectorAll('#inhalt .ws-zeile')].find(z => z.textContent.includes({x!r}))"
ALT = "for (const e of document.querySelectorAll('#inhalt *')) e.__alt = true; true"


class WissenTakt(Rundgang):
    def daten(self):
        kern.agent_neu(self.con, self.pid, "CC1")
        self.b = [wissen.beschluss_neu(self.con, self.pid, "TL", f"Beschluss {i:02d}", f"Regel {i:02d}: so machen wir es.", "F9")
                  for i in range(1, 25)]

    def takt(self, nr, stichwort):
        with db.schreiben(self.con):
            self.con.execute("UPDATE beschluss SET stichwort = ? WHERE id = ?", (stichwort, nr))
        self.tab.js("zeige('wissen', true); true")
        time.sleep(1)
        self.warten("!document.querySelector('main[aria-hidden]')", 15)

    def test_pc_offener_eintrag_scroll_und_suchtext_bleiben(self):
        self.groesse("pc")
        self.oeffnen("wissen", "document.querySelectorAll('.ws-zeile').length === 24")
        self.stabil("document.querySelector('.ws-eintrag .nr-zurueck')")
        self.tab.js(f"{ZEILE.format(x='Beschluss 05')}.click(); true")
        self.warten("document.querySelector('.ws-eintrag').textContent.includes('Regel 05')")
        self.tab.js("document.querySelector('.ws-liste').scrollTop = 200; true")
        self.tab.js("{ const s = document.querySelector('.ws-filter input'); s.focus(); s.value = 'Bes'; s.blur(); } true")   # begonnen, nicht abgeschickt
        lage = self.tab.js("[document.querySelector('.ws-liste').scrollTop, document.querySelector('#inhalt').scrollTop, Math.round(scrollY)]")
        self.assertGreater(lage[0], 0)
        self.assertTrue(self.tab.js(LADER))
        self.tab.js(ALT)
        self.takt(self.b[19], "Beschluss 20 neu")                                       # ein anderer Eintrag ändert sich
        self.warten(f"!!{ZEILE.format(x='Beschluss 20 neu')}", 10)
        self.assertEqual(self.tab.js(f"""(() => {{ const z = {ZEILE.format(x='Beschluss 20 neu')};      // nur in dieser Zeile ist etwas neu
          return [...document.querySelectorAll('#inhalt *')].filter(e => e.__alt !== true && !z.contains(e)).length; }})()"""), 0)
        self.assertTrue(self.tab.js(f"{ZEILE.format(x='Beschluss 05')}.__alt === true"))           # … die anderen dieselben
        self.assertTrue(self.tab.js("document.querySelector('.ws-eintrag').__alt === true"))       # rechts dieselbe Seite
        self.assertIn("Regel 05", self.tab.js("document.querySelector('.ws-eintrag').textContent"))
        self.assertTrue(self.tab.js(f"{ZEILE.format(x='Beschluss 05')}.classList.contains('an')"))
        self.assertEqual(self.tab.js("[document.querySelector('.ws-liste').scrollTop, document.querySelector('#inhalt').scrollTop, Math.round(scrollY)]"),
                         lage)                                                          # nichts springt
        self.assertEqual(self.tab.js("document.querySelector('.ws-filter input').value"), "Bes")   # begonnener Text bleibt
        self.assertTrue(self.tab.js("document.querySelector('.ws-filter input').__alt === true"))
        self.assertEqual(self.tab.js("window.__lader"), 0)                               # keine Ladeanzeige im Takt
        self.assertEqual(self.tab.js("document.querySelectorAll('main').length"), 1)
        self.tab.js(f"{ZEILE.format(x='Beschluss 20 neu')}.click(); true")              # die neue Zeile zeigt in die sichtbare Seite
        self.warten("document.querySelector('.ws-eintrag').textContent.includes('Regel 20')")
        self.tab.js(f"{ZEILE.format(x='Beschluss 07')}.click(); true")                  # die alte ebenso
        self.warten("document.querySelector('.ws-eintrag').textContent.includes('Regel 07')")
        self.assertEqual(self.tab.js("document.querySelectorAll('.ws-zeile.an').length"), 1)

    def test_handy_offener_eintrag_bleibt_offen(self):
        self.groesse("handy")
        self.oeffnen("wissen", "document.querySelectorAll('.ws-zeile').length === 24")
        self.stabil("document.querySelector('.ws-raster')")
        self.tab.js(f"{ZEILE.format(x='Beschluss 03')}.click(); true")
        self.warten("document.querySelector('.ws-raster.detail') && document.querySelector('.ws-eintrag').textContent.includes('Regel 03')")
        self.assertTrue(self.tab.js(LADER))
        self.tab.js(ALT)
        self.takt(self.b[10], "Beschluss 11 neu")
        self.warten(f"!!{ZEILE.format(x='Beschluss 11 neu')}", 10)
        self.assertTrue(self.tab.js("!!document.querySelector('.ws-raster.detail')"))               # offen bleibt offen
        self.assertTrue(self.tab.js("document.querySelector('.ws-eintrag').__alt === true"))
        self.assertIn("Regel 03", self.tab.js("document.querySelector('.ws-eintrag').textContent"))
        self.assertEqual(self.tab.js("window.__lader"), 0)
        self.tippen(".ws-eintrag .nr-zurueck")                                          # Zurück geht weiter
        self.warten("!document.querySelector('.ws-raster.detail')")
        self.tab.js(ALT)
        self.takt(self.b[11], "Beschluss 12 neu")                                       # zu bleibt zu
        self.warten(f"!!{ZEILE.format(x='Beschluss 12 neu')}", 10)
        self.assertFalse(self.tab.js("!!document.querySelector('.ws-raster.detail')"))


class WissenTaktEingabe(Rundgang):
    """Kleinprobe L5132: über den echten Takt (frischZeichnen) – begonnener Text im Suchfeld und der Cursor darin halten Wissen nicht
    mehr an (vorher: Leiste „Neuer Stand“ statt stillem Tausch). Markierter Text hält weiter an; stilles Neuladen der Seite prüft streng."""
    daten = WissenTakt.daten
    b: list                                            # die Beschlüsse aus daten()

    def frisch(self, nr, stichwort):
        with db.schreiben(self.con):
            self.con.execute("UPDATE beschluss SET stichwort = ? WHERE id = ?", (stichwort, nr))
        self.tab.js("frischZeichnen(); true")
        time.sleep(1)
        self.warten("!document.querySelector('main[aria-hidden]')", 15)

    def vorbereiten(self):
        self.groesse("pc")
        self.oeffnen("wissen", "document.querySelectorAll('.ws-zeile').length === 24")
        self.stabil("document.querySelector('.ws-eintrag .nr-zurueck')")
        self.tab.js(f"{ZEILE.format(x='Beschluss 05')}.click(); true")
        self.warten("document.querySelector('.ws-eintrag').textContent.includes('Regel 05')")
        self.assertTrue(self.tab.js(LADER))

    def test_cursor_im_suchfeld_haelt_den_takt_nicht_an(self):
        self.vorbereiten()
        self.tab.js("{ const s = document.querySelector('.ws-filter input'); s.focus(); s.value = 'Bes'; s.setSelectionRange(2, 2); } true")
        self.assertFalse(self.tab.js("stoerfrei()"))                                    # stilles Neuladen der Seite: weiter streng
        self.assertTrue(self.tab.js("stoerfrei(false, true)"))
        self.tab.js(ALT)
        self.frisch(self.b[19], "Beschluss 20 neu")
        self.warten(f"!!{ZEILE.format(x='Beschluss 20 neu')}", 10)
        self.assertFalse(self.tab.js("!!document.getElementById('neuer-stand')"))       # keine Leiste
        self.assertEqual(self.tab.js(f"""(() => {{ const z = {ZEILE.format(x='Beschluss 20 neu')};
          return [...document.querySelectorAll('#inhalt *')].filter(e => e.__alt !== true && !z.contains(e)).length; }})()"""), 0)
        self.assertTrue(self.tab.js("document.activeElement === document.querySelector('.ws-filter input') && document.activeElement.__alt === true"))
        self.assertEqual(self.tab.js("[document.activeElement.value, document.activeElement.selectionStart]"), ["Bes", 2])
        self.assertIn("Regel 05", self.tab.js("document.querySelector('.ws-eintrag').textContent"))
        self.assertEqual(self.tab.js("window.__lader"), 0)

    def test_markierter_text_haelt_den_takt_an(self):
        self.vorbereiten()
        self.tab.js("{ const r = document.createRange(); r.selectNodeContents(document.querySelector('.ws-eintrag'));"
                    " getSelection().removeAllRanges(); getSelection().addRange(r); } true")
        self.tab.js(ALT)
        self.frisch(self.b[19], "Beschluss 20 neu")
        self.warten("!!document.getElementById('neuer-stand')")                         # Leiste statt Tausch
        self.assertFalse(self.tab.js(f"!!{ZEILE.format(x='Beschluss 20 neu')}"))

    def test_leitstand_haelt_bei_eingabe_weiter_an(self):
        self.vorbereiten()
        self.tab.js("{ const s = document.querySelector('.ws-filter input'); s.focus(); s.value = 'Bes'; } true")
        self.assertTrue(self.tab.js("stoerfrei(false, true)"))
        self.assertFalse(self.tab.js("(() => { const alt = zustand.sicht; zustand.sicht = 'start'; const r = stoerfrei(false, true);"
                                     " zustand.sicht = alt; return r; })()"))           # am Leitstand unverändert (Marcel 07:38)


class Auswahl(Rundgang):
    """Hinweis aus P1135: eine Auswahl ohne selected-Attribut steht auf ihrer ersten Option – das ist keine Änderung."""
    def daten(self):
        pass

    def test_auswahl_ohne_selected_ist_nicht_geaendert(self):
        self.groesse("pc")
        self.oeffnen("wissen")
        self.assertEqual(self.tab.js("""(() => { const s = el('select', {}, el('option', {}, 'a'), el('option', {}, 'b'));
          const v = el('select', {}, el('option', {}, 'a'), el('option', { selected: true }, 'b'));
          const r = [feldGeaendert(s), feldGeaendert(v)]; s.selectedIndex = 1; v.selectedIndex = 0;
          return [...r, feldGeaendert(s), feldGeaendert(v)]; })()"""), [False, False, True, True])


if __name__ == "__main__":
    import unittest
    unittest.main()
