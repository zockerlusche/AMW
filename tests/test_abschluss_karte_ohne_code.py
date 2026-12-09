"""A2721 (TH179 Fassung 6 Punkt 8, TH156 Regel 1; Folge aus A2709): Die Abschluss-Karte im Projektweg zeigt je Thema nur das Wort –
„TH… erfüllt“ – bzw. beim nicht prüfbaren den Grund in Klartext; keine Dateien, Zeilen, Commits. Beleg-Satz, Commits und Dateien je
Paket stehen im Abschlussbericht (der Link „Abschlussbericht“ bleibt). Der Text zu „Fertig, wenn“ bleibt auf Klick. Bilder PC/Handy
hell/dunkel über AMW_RUNDGANG_BILDER."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import re

from amw import tore
from tests import test_a2088_abschluss

KARTE = "document.querySelector('.pjw-ab-karte')"
CODE = re.compile(r"[\w/]+\.(py|js|gd|json|css)\b|\b[0-9a-f]{7,40}\b")        # Dateinamen und Commit-Kennungen


class KarteOhneCode(test_a2088_abschluss.Seite):
    def test_vorbehalt_ueber_dem_knopf_mit_rueckfrage(self):
        self.skipTest("geerbt – läuft in test_a2088_abschluss")

    def test_rundgang(self):
        self.skipTest("geerbt – läuft in test_a2088_abschluss (gleiche Daten)")

    def test_karte_nur_das_wort(self):
        text = self.auf()
        t1 = self.con.execute("SELECT min(id) FROM thema WHERE projekt_id = ?", (self.pid,)).fetchone()[0]
        self.assertIn(f"TH{t1} erfüllt", text)
        self.assertNotIn(f"TH{t1} erfüllt –", text)                                  # kein Beleg-Satz dahinter
        self.assertIn("„Fertig, wenn“ erfüllt", text)
        self.assertIsNone(CODE.search(text), text)                                    # keine Datei, kein Commit an der Karte
        offen = self.tab.js(f"[...{KARTE}.querySelectorAll('details')].forEach(d => d.open = true); {KARTE}.innerText")
        self.assertIsNone(CODE.search(offen), offen)                                  # auch aufgeklappt nicht
        self.assertIn("Vorführung beim Menschen", offen)                              # „Fertig, wenn“ auf Klick bleibt
        self.assertTrue(self.tab.js(f"!![...{KARTE}.querySelectorAll('a')].find(a => a.textContent === t('pjw_bericht'))"))

    def test_belege_im_abschlussbericht(self):
        text = tore.bericht_text(self.con, self.pid, self.m)
        for teil in ("app/login.py, Funktion login", "app/sicherung.py", "tests/test_sicherung.py", "Login", "Nachtsicherung", "bbbbbbbb"):
            self.assertIn(teil, text)

    def test_bilder(self):
        for g, t in (("pc", "hell"), ("pc", "dunkel"), ("handy", "hell"), ("handy", "dunkel")):
            self.assertEqual(self.besuchen("projektweg", "a2721-abschluss-karte", bereit="document.querySelector('.pjw-schritt')",
                                           tun="zustand.pwSicht = 4; zustand.pwOffen = true; zeige('projektweg', true)",
                                           danach=f"(e => !!e && (e.scrollIntoView({{ block: 'start' }}), true))({KARTE})", g=g, t=t), [], f"{g} {t}")
