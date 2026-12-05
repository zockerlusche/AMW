"""A2235 (Leitstand v4, D2178, TH156 Regeln 1–9) im Endzustand nach TH179 (Mockup D2646 F6, A2374/F5430 A): Kopf oben (am Handy vor allem
anderen), dann Warnungen · Für dich · Zahlen · AMW | Team · Pakete; beide Abrufe gleichzeitig; fehlt /api/leitstand_system, steht der Rest
trotzdem da und eine Zeile nennt die Lücke; nichts springt beim Nachladen; Störungen, die früher eine Kachel waren, stehen als Wert in
den Warnungen. Die Blöcke Systemzustand, Live-Protokoll, „Worauf die AMW wartet“, Headless-Plätze und Zeitplan sind entfallen – je Test
steht dabei, was ihn ersetzt. Rundgang PC/Handy × hell/dunkel."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import time
from unittest import mock

from tests import test_a2214_jetzt_seite as jetzt_seite   # A2442: Modul, nicht die Klasse – sonst läuft Jetzt hier noch einmal

FERTIG = "document.querySelector('.ls-zahlen:not(.platz)') && document.querySelector('.ls-pakete:not(.platz)')"
ALT = ".ls-system, .ls-protokoll, .ls-warten, .ls-plaetze, .ls-zeitplan, .ls-ablauf, .ls-ressourcen, .ls-lead, .ls-ent"


class LeitstandV4(jetzt_seite.Jetzt):
    def setUp(self):
        super().setUp()
        p = mock.patch("amw.platte.laufwerke", return_value=[])                  # nicht das echte Laufwerk dieses PCs
        p.start()
        self.addCleanup(p.stop)

    def test_alle_drei_still_und_hintergrund(self):
        self.skipTest("geerbt – läuft in test_a2214_jetzt_seite")

    def test_bausteine_von_oben_nach_unten(self):
        for g in ("pc", "handy"):
            self.groesse(g)
            self.oeffnen("start", FERTIG)
            self.assertFalse(self.tab.js("!!document.querySelector('.ls-kopf .ls-wort')"), g)          # A2371: läuft – kein Zustandswort
            folge = "['.ls-kopf', '.ls-zahlen', '.ls-amw', '.ls-team', '.ls-pakete']"                    # A2389: „Für dich“ im Menü (Fragen)
            oben = self.tab.js(f"{folge}.map(s => document.querySelector(s)).map(e => e && Math.round(e.getBoundingClientRect().top + scrollY))")
            self.assertNotIn(None, oben, g)
            if g == "handy":
                self.assertEqual(oben, sorted(oben), g)                                            # Kopf zuerst, eine Spalte
            else:
                self.assertEqual(oben[2], oben[3], g)                                              # AMW und Team nebeneinander
                self.assertEqual(oben[:3] + oben[4:], sorted(oben[:3] + oben[4:]), g)
            self.assertEqual(self.tab.js(f"document.querySelectorAll('{ALT}').length"), 0, g)     # A2374: alte Blöcke weg
            self.assertFalse(self.tab.js("!!document.querySelector('.ls-luecke')"), g)                # nichts fehlt

    def test_fehlt_der_zweite_teil_steht_der_rest_da(self):
        with mock.patch("amw.leitstand.system", side_effect=RuntimeError("kaputt")):
            self.groesse("pc")
            self.oeffnen("start", "document.querySelector('.ls-luecke') && document.querySelector('.ls-team:not(.platz)')")
            self.assertIn("Ein Teil des Leitstands fehlt gerade", self.tab.js("document.querySelector('.ls-luecke').innerText"))
            self.assertGreaterEqual(self.tab.js("document.querySelectorAll('#team .ls-agent').length"), 3)   # der Rest ist da
            self.assertTrue(self.tab.js("!!document.querySelector('.ls-amw:not(.platz) .ls-herz-liste')"))
            self.assertTrue(self.tab.js("!!document.querySelector('.ls-pakete:not(.platz)')"))

    def test_zahlen_zeile_springt_nicht(self):
        from amw import leitstand
        echt = leitstand.system

        def langsam(con, pid):
            time.sleep(2.5)
            return echt(con, pid)

        lage = ("[document.querySelector('.ls-zahlen-platz').getBoundingClientRect().height,"
                " document.querySelector('.ls-amw-reihe').getBoundingClientRect().top]")
        with mock.patch("amw.leitstand.system", side_effect=langsam):
            for g in ("pc", "handy"):                                   # am Handy steht der Zusatz in Zeile 2 (L4663: 13 px Sprung)
                with self.subTest(g=g):
                    self.groesse(g)
                    self.oeffnen("start", "document.querySelector('.ls-zahlen.platz')")
                    vorher = self.tab.js(lage)
                    self.warten(FERTIG, 20)
                    self.assertEqual(vorher, self.tab.js(lage), g)     # A2371: der Platz der Zahlen-Zeile hält seine Höhe

    def test_kosten_heute_ohne_posten_ist_null(self):
        """Früher die Kachel „Gegenwert“, jetzt der fünfte Wert der Zahlen-Zeile (A2371)."""
        def s(n, usd):
            return {"n": n, "usd": usd}
        k = {"tag": "2026-11-29", "woche": "2026-W48", "projekt_id": self.pid, "projekt": {"heute": s(0, None), "woche": s(3, 12.5)},
             "gesamt": {"heute": s(2, None), "woche": s(3, 12.5)}}
        with mock.patch("amw.leitstand_kosten.kosten", return_value=k):
            self.groesse("pc")
            self.oeffnen("start", FERTIG)
            werte = self.tab.js("[...document.querySelectorAll('.ls-zahlen > div')].map(e => e.innerText.replace(/\\s+/g, ' '))")
        self.assertIn("0,00 $ heute", werte[4])                          # kein Posten heute: 0 $, kein „–“
        self.assertIn("12,50 $ diese Woche", werte[4])

    def test_stoerungen_als_werte_in_den_warnungen(self):
        """Ersetzt die Systemkacheln und „Worauf die AMW wartet“ (F5430 A): Online-Abgleich rot, CC-Version gesperrt, Konzeptänderung offen –
        je ein Wert in den Warnungen, solange gestört; ohne Störung keine Warnung."""
        from amw import leitstand
        echt = leitstand.system

        def gestoert(con, pid):
            x = echt(con, pid)
            x["sync"] = {"zustand": "fehler", "fehler_seit_utc": "2026-12-02T08:00:00Z", "alter_s": 900}
            x["version"] = {"version": "2.9.0", "gesperrt": True, "probe": None}
            x["konzept"] = {"laeuft": True, "themen": [{"nummer": "TH9"}]}
            return x
        self.groesse("pc")
        self.oeffnen("start", FERTIG)
        vorher = self.tab.js("document.querySelector('.ls-warnungen')?.innerText || ''")
        for teil in ("Online-Abgleich", "gesperrt", "Konzeptänderung"):
            self.assertNotIn(teil, vorher)                                                         # ohne Störung kein Wert
        with mock.patch("amw.leitstand.system", side_effect=gestoert):
            self.oeffnen("start", FERTIG + " && document.querySelector('.ls-warnungen')")
            w = " ".join(self.tab.js("document.querySelector('.ls-warnungen').innerText").split())
        for teil in ("Online-Abgleich Fehler seit", "Claude Code 2.9.0 gesperrt", "Konzeptänderung TH9"):
            self.assertIn(teil, w)

    def test_fenster_und_achtung_als_werte_nicht_als_karten(self):
        """Lead #38562, P1173 (B2954 Auflage 1, D2646 F6): „Zwei Fenster“, „Nicht verbunden“ und die Achtung-Warnungen standen je als Karte
        über dem Leitstand und drängten Zahlen, AMW, Team und Pakete aus dem ersten Bildschirm. Jetzt EINE Zeile mit Werten: gleiche Art
        zusammengefasst, ohne PID und Lauf-Titel (die stehen im Tooltip), jeder Name ein Link zum Agenten. Mit fünf Fenster-Fällen und einem
        überfälligen Lauf steht am PC die Zahlen-Zeile, am Handy die AMW-Karte im ersten Bildschirm."""
        u = [{"kennung": f"CC{i}", "pid": 7000 + i, "sitzung": f"alt{i}", "ordner": "C:/p", "doppelt": True} for i in (1, 2, 3)]
        u += [{"kennung": None, "pid": 9001, "sitzung": "lose", "ordner": "C:/p", "doppelt": False},
              {"kennung": "CC9", "pid": 9002, "sitzung": "lose2", "ordner": "C:/p", "doppelt": False}]
        lauf = [{"art": "lauf", "schluessel": "lauf:5104", "an": "CC1", "lauf": 5104, "min": 438, "erwartet": 10,
                 "text": "Lauf L5104 von CC1 läuft seit 438 min (erwartet 10): Ein langer Titel des Laufs, der nicht in die Zeile gehört"}]
        with mock.patch("amw.hook.unangemeldet", return_value=u), mock.patch("amw.ueberwachung.warnungen", return_value=lauf):
            for g in ("pc", "handy"):
                self.groesse(g)
                self.oeffnen("start", FERTIG + " && document.querySelector('.ls-warnungen')")
                self.assertEqual(self.tab.js("document.querySelectorAll('.zwei-fenster, .band-warn, .band-halt').length"), 0, g)   # kein Kartenstapel
                self.assertEqual(self.tab.js("document.querySelectorAll('.ls-warnungen .ls-w-zeile').length"), 1, g)               # eine Zeile
                w = " ".join(self.tab.js("document.querySelector('.ls-warnungen .ls-w-zeile').innerText").split())
                for x in ("Zwei Fenster 3 (CC1, CC2, CC3)", "Nicht verbunden 2 (?, CC9)", "L5104 438 min (erwartet 10)"):
                    self.assertIn(x, w, g)
                for x in ("PID", "7001", "langer Titel"):
                    self.assertNotIn(x, w, g)                                                              # steht hinter dem Link
                self.assertGreaterEqual(self.tab.js("document.querySelectorAll('.ls-warnungen a.verweis').length"), 4, g)   # CC1–CC3, L5104
                unten = ".ls-zahlen" if g == "pc" else ".ls-amw"
                self.assertLess(self.tab.js(f"document.querySelector('{unten}').getBoundingClientRect().top"), self.tab.js("innerHeight"), g)
            self.tab.js("document.querySelector('.ls-warnungen a.verweis').click()")
            self.warten("document.querySelector('.agent-dialog')", 10)

    def test_zeitplan_steht_im_projektweg(self):
        """Ersetzt test_zeitplan_bereit_und_offen_statt_ohne_prognose: der Zeitplan der Meilensteine steht nicht mehr im Leitstand
        (F5430 A: Zeitplan → Projektweg); „bereit zur Abnahme“ und „n Pakete offen“ prüfen die Projektweg-Tests."""
        self.groesse("pc")
        self.oeffnen("start", FERTIG)
        self.assertFalse(self.tab.js("!!document.querySelector('.ls-zeitplan, .ls-zp-zeile')"))

    def test_maschinenraum_am_handy_uhrzeit_in_der_zeile(self):
        """Ersetzt test_protokoll_am_handy…: das Protokoll steht im Maschinenraum; am Handy steht die Uhrzeit in derselben Zeile wie der Satz."""
        self.groesse("handy")
        self.oeffnen("start", FERTIG)
        self.tab.js("document.querySelector('.ls-maschinenraum').click()")
        self.warten("document.querySelector('#ls-fenster .ls-mr-log > div')")
        oben = self.tab.js("[...document.querySelectorAll('#ls-fenster .ls-mr-log > div')].slice(0, 5).map(z => [...z.children].map(e => Math.round(e.getBoundingClientRect().top)))")
        self.assertTrue(oben)
        for zeit, satz in oben:
            self.assertLessEqual(abs(zeit - satz), 3, oben)

    def test_herzschlag_am_handy_eine_zeile_je_satz(self):
        """Ersetzt test_titel_am_handy_hoechstens_zwei_zeilen: im Herzschlag ist jede Zeile genau eine Zeile hoch (feste Höhe, nichts rückt)."""
        self.groesse("handy")
        self.oeffnen("start", FERTIG)
        hoehen = self.tab.js("[...document.querySelectorAll('.ls-herz-liste li')].map(e => Math.round(e.getBoundingClientRect().height))")
        self.assertTrue(hoehen)
        self.assertEqual(set(hoehen), {30}, hoehen)

    def test_rundgang(self):
        self.ueberall("start", "a2235-leitstand-v4", bereit=FERTIG)
