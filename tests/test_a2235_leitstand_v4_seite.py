"""A2235 (Leitstand v4, D2178, TH156 Regeln 1–9): Statuszeile oben (am Handy vor allem anderen), Systemzustand, Live-Protokoll,
„Worauf die AMW wartet“, Headless-Plätze; beide Abrufe gleichzeitig; fehlt /api/leitstand_system, steht der Rest trotzdem da und
eine Zeile nennt die Lücke; die Statuszeile springt beim Nachladen nicht; Titel am Handy höchstens zwei Zeilen. Rundgang PC/Handy
× hell/dunkel."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import time
from unittest import mock

from tests.test_a2214_jetzt_seite import Jetzt

FERTIG = "document.querySelector('.ls-status:not(.platz)') && document.querySelector('.ls-protokoll')"


class LeitstandV4(Jetzt):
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
            st = self.tab.js("document.querySelector('.ls-status').innerText")
            self.assertIn("Die AMW arbeitet", st, g)
            folge = ".ls-status, .ls-fort, .ue-raster, .ls-agenten, .ls-ressourcen, .ls-system, .ls-ablauf, .ls-protokoll"
            oben = self.tab.js(f"[...document.querySelectorAll('{folge}')].map(e => Math.round(e.getBoundingClientRect().top + scrollY))")
            self.assertEqual(len(oben), 8, g)
            self.assertEqual(oben, sorted(oben), g)                                                # Statuszeile zuerst – auch am Handy
            sys_text = " ".join(self.tab.js("document.querySelector('.ls-system').innerText").split())
            for w in ("Laufwerk", "genug Platz", "Warteschlange des Rechners", "Online-Abgleich", "Gegenwert heute · diese Woche", "Konzeptänderung läuft"):
                self.assertIn(w, sys_text, g)
            proto = self.tab.js("document.querySelector('.ls-protokoll').innerText")
            self.assertIn(f"L{self.l}", proto, g)
            self.assertIn("Lauf gestartet", proto, g)
            self.assertIn("Keine Headless-Plätze eingerichtet", self.tab.js("document.querySelector('.ls-warten').innerText"), g)
            self.assertFalse(self.tab.js("!!document.querySelector('.ls-luecke')"), g)                # nichts fehlt
            self.assertFalse(self.tab.js("!!document.querySelector('.ls-ent')"), g)                   # Protokoll statt „Entscheidungen“

    def test_fehlt_der_zweite_teil_steht_der_rest_da(self):
        with mock.patch("amw.leitstand.system", side_effect=RuntimeError("kaputt")):
            self.groesse("pc")
            self.oeffnen("start", "document.querySelector('.ls-luecke') && document.querySelector('.ls-ablauf .ls-karte')")
            self.assertIn("Ein Teil des Leitstands fehlt gerade", self.tab.js("document.querySelector('.ls-luecke').innerText"))
            self.assertEqual(self.tab.js("document.querySelectorAll('.ls-ablauf .ls-raster .ls-karte').length"), 3)   # der Rest ist da
            self.assertFalse(self.tab.js("!!document.querySelector('.ls-protokoll')"))
            kacheln = self.tab.js("[...document.querySelectorAll('.ls-system .ls-kz b')].map(b => b.textContent)")
            self.assertTrue(kacheln and all(k.strip() and k != "–" for k in kacheln), kacheln)       # keine leeren Kacheln

    def test_statuszeile_springt_nicht(self):
        from amw import leitstand
        echt = leitstand.system

        def langsam(con, pid):
            time.sleep(2.5)
            return echt(con, pid)

        lage = ("[document.querySelector('.ls-status-platz').getBoundingClientRect().height,"
                " document.querySelector('.ls-fort-platz').getBoundingClientRect().top,"
                " !!document.querySelector('.ls-status > .leise')]")
        with mock.patch("amw.leitstand.system", side_effect=langsam):
            for g in ("pc", "handy"):                                   # am Handy steht der Zusatz in Zeile 2 (L4663: 13 px Sprung)
                with self.subTest(g=g):
                    self.groesse(g)
                    self.oeffnen("start", "document.querySelector('.ls-status.platz')")
                    vorher = self.tab.js(lage)
                    self.warten(FERTIG, 20)
                    nachher = self.tab.js(lage)
                    self.assertTrue(nachher[2], g)                     # mit Zusatz („seit …“) – der höhere Fall
                    self.assertEqual(vorher[:2], nachher[:2], g)

    def test_kosten_heute_ohne_posten_ist_null(self):
        def s(n, usd):
            return {"n": n, "usd": usd}
        k = {"tag": "2026-11-29", "woche": "2026-W48", "projekt_id": self.pid, "projekt": {"heute": s(0, None), "woche": s(3, 12.5)},
             "gesamt": {"heute": s(2, None), "woche": s(3, 12.5)}}
        with mock.patch("amw.leitstand_kosten.kosten", return_value=k):
            self.groesse("pc")
            self.oeffnen("start", FERTIG)
            kz = self.tab.js("[...document.querySelectorAll('.ls-system .ls-kz')].map(e => e.innerText.replace(/\\s+/g, ' '))")
        kosten = [x for x in kz if "Gegenwert" in x]
        self.assertEqual(len(kosten), 1, kz)
        self.assertIn("0,00 $ · 12,50 $", kosten[0])                      # kein Posten heute: 0 $, kein „–“

    def test_wartegruende_je_paket_eine_zeile(self):
        """P1001 (1): wartet ein Paket auf mehrere, steht es EINMAL da – Klick klappt die einzelnen Gründe auf."""
        g = [{"aid": 2173, "art": "wartet_paket", "bezug": f"A{n}", "seit": f"2026-11-2{n % 9}T10:00:00Z", "bis": None}
             for n in (2172, 2225, 2230, 2231)]
        g.append({"aid": None, "art": "wartung", "bezug": None, "seit": "2026-11-28T10:00:00Z", "bis": None})
        with mock.patch("amw.leitstand_warten.daten", return_value={"aktiv": True, "gruende": g}):
            for gr in ("pc", "handy"):
                self.groesse(gr)
                self.oeffnen("start", FERTIG + " && document.querySelector('.ls-warten .ls-liste')")
                zeilen = self.tab.js("[...document.querySelector('.ls-warten .ls-liste').children].map(e => e.innerText.replace(/\\s+/g, ' '))")
                self.assertEqual(len(zeilen), 2, (gr, zeilen))
                self.assertIn("A2173", zeilen[0])
                self.assertIn("wartet auf 4 Pakete: A2172, A2225, A2230 …", zeilen[0])
                self.assertIn("Wartung", zeilen[1])
                self.assertFalse(self.tab.js("document.querySelector('.ls-w-gruppe').open"), gr)
                self.tab.js("document.querySelector('.ls-w-gruppe > summary').click()")
                self.assertEqual(self.tab.js("document.querySelectorAll('.ls-w-gruppe[open] .ls-w-teile > .ls-pz-zeile').length"), 4, gr)

    def test_zeitplan_bereit_und_offen_statt_ohne_prognose(self):
        """P1001 (2): alle Pakete fertig → „bereit zur Abnahme“; ohne Prognose, aber mit offenen Paketen → „1 Paket offen“."""
        def m(nr, fertig, gesamt):
            return {"nr": nr, "titel": f"Meilenstein {nr}", "ziel": None, "start": None, "p50": None, "p85": None, "verzug_tage": None,
                    "bereit": gesamt > 0 and fertig == gesamt, "wartet_freigabe": False, "fertig": fertig, "gesamt": gesamt}
        with mock.patch("amw.leitstand_daten._zeitplan", return_value=[m(15, 4, 4), m(14, 55, 56), m(13, 1, 4), m(9, 0, 0)]):
            self.groesse("pc")
            self.oeffnen("start", FERTIG + " && document.querySelector('.ls-zeitplan')")
            z = self.tab.js("[...document.querySelectorAll('.ls-zp-zeile')].map(e => e.innerText.replace(/\\s+/g, ' '))")
        self.assertEqual(len(z), 4, z)
        self.assertIn("bereit zur Abnahme", z[0])
        self.assertIn("1 Paket offen", z[1])
        self.assertIn("3 Pakete offen", z[2])
        self.assertIn("noch ohne Prognose", z[3])

    def test_protokoll_am_handy_uhrzeit_in_der_zeile_der_nummer(self):
        """P1001 (3): am Handy steht die Uhrzeit in derselben Zeile wie die Nummer – wie am PC."""
        self.groesse("handy")
        self.oeffnen("start", FERTIG)
        oben = self.tab.js("[...document.querySelectorAll('.ls-protokoll .ls-pz-zeile')].map(z => [z.querySelector('.mono'), z.querySelector('.ref'),"
                           " z.querySelector('.ls-p-text')].map(e => Math.round(e.getBoundingClientRect().top)))")
        self.assertTrue(oben)
        for uhr, ref, text in oben:
            self.assertLessEqual(abs(uhr - ref), 3, oben)
            self.assertLessEqual(abs(uhr - text), 3, oben)

    def test_titel_am_handy_hoechstens_zwei_zeilen(self):
        self.groesse("handy")
        self.oeffnen("start", FERTIG)
        zeilen = self.tab.js("[...document.querySelectorAll('.ls-p-text, .ls-zp-titel, .ls-karte .ls-titel')].map(e => {"
                             " const s = getComputedStyle(e), z = parseFloat(s.lineHeight) || 1.4 * parseFloat(s.fontSize);"
                             " return Math.round(e.getBoundingClientRect().height / z); })")
        self.assertTrue(zeilen)
        self.assertLessEqual(max(zeilen), 2, zeilen)

    def test_rundgang(self):
        self.ueberall("start", "a2235-leitstand-v4", bereit=FERTIG)
