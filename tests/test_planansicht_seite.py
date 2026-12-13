"""A1950 (K6) in der Seite: Planung › Meilensteine/Pakete nach der Kleinprobe D1365 – mit Themen startet die Planung auf
„Meilensteine“; Tor-Zeile; Freigeben je Meilenstein und Plan; „Jetzt starten“ erst, wenn alles frei ist; am Handy zuerst die
Liste und nichts über den Rand (W2431). Bilder PC/Handy hell/dunkel über AMW_RUNDGANG_BILDER."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import unittest
from amw import arbeitspaket, kern, planansicht, planung, themen
from tests.rundgang import Rundgang


@unittest.skip("A2408 (B30, Marcel 05.12. 09:42): die Planansicht „Meilensteine/Pakete“ entfällt – doppelt zum Grobplan; dieselben Freigaben "
               "stehen an ihrer Stelle im Projektweg-Baum (tests/test_projektweg_seite, tests/test_a2408_baum_seite)")
class PlanAnsicht(Rundgang):
    def daten(self):                                                     # TL (Lead) legt schon das Gerüst an
        kern.agent_neu(self.con, self.pid, "CC1")
        th = themen.neu(self.con, self.pid, "TL", "Anmeldung", pfleger="CC1")
        self.m1 = planung.bogen_neu(self.con, self.pid, "TL", "Anmelden und Nachrichten", abnahme="Vorführung")
        self.m2 = planung.bogen_neu(self.con, self.pid, "TL", "Sicherung", abnahme="Bericht")
        a1 = planung.schritt_setzen(self.con, self.pid, "TL", titel="Anmeldung mit Firmen-Konto", bogen_id=self.m1, agent="CC1")
        a2 = planung.schritt_setzen(self.con, self.pid, "TL", titel="Tests für die Anmeldung", bogen_id=self.m1, nach=[a1])
        arbeitspaket.setzen(self.con, self.pid, "TL", a2, art="p", modell="sonnet")
        themen.verweise_setzen(self.con, self.pid, "TL", a1, [f"TH{th}"])

    STAND = "document.querySelector('#inhalt .pm-stand span')?.textContent"
    BEREIT = "document.querySelector('#inhalt .pm-ansicht .th-zeile')"

    def ueber_rand(self):
        return self.tab.js("document.documentElement.scrollWidth > innerWidth + 1 || [...document.querySelectorAll('header, nav, .kopf,"
                           " .pm-stand, .bereich-reihe, .bereich-reiter, .th-kopf')].some(e => e.scrollWidth > e.clientWidth + 1 && getComputedStyle(e).overflowX"
                           " !== 'auto')")

    def test_grob_freigeben_und_tor_zeile(self):
        self.groesse("pc")
        self.oeffnen("meilensteine", self.BEREIT)
        self.assertEqual(self.tab.js("document.querySelector('#inhalt .pm-ansicht').dataset.pm"), "grob")     # mit Themen: Meilensteine
        self.assertEqual(self.tab.js(self.STAND), "Grobplanung · 0 von 2 Meilensteinen freigegeben")
        self.tab.js("document.querySelector('.th-knoepfe button[data-h=freigeben]').click()")
        self.warten(f"{self.STAND} === 'Grobplanung · 1 von 2 Meilensteinen freigegeben'")
        self.warten("document.querySelector('.pm-frei-von')?.textContent.startsWith('Freigegeben von dir')")  # wer, als Fakt

    def test_handy_zuerst_die_liste_nichts_ueber_den_rand(self):
        self.groesse("handy")
        for th in ("hell", "dunkel"):
            self.oeffnen("meilensteine", self.BEREIT)
            self.thema(th)
            self.assertTrue(self.tab.js("getComputedStyle(document.querySelector('#inhalt .th-thema')).display === 'none'"))
            self.assertFalse(self.ueber_rand(), th)

    def test_pakete_plan_freigeben_und_starten(self):
        """A2031: im Reiter „Pakete“ ist das Ja zum Plan zugleich der Start – ein Klick, der Meilenstein läuft."""
        for bid in (self.m1, self.m2):
            planansicht.freigeben(self.con, self.pid, kern.ENTWICKLER, bid, "grob")
        self.groesse("pc")
        self.tab.senden("Page.navigate", url=f"{self.basis}?r=1#pakete")
        self.warten("typeof zustand === 'object' && typeof zeige === 'function'")
        self.tab.js("void zeige('pakete')")
        self.warten("document.querySelector('#inhalt .pm-ansicht')?.dataset.pm === 'plan' && document.querySelector('.pm-pakete')")
        self.assertEqual(self.tab.js("document.querySelectorAll('.pm-pakete tbody tr:not(.pm-summe)').length"), 2)
        self.assertFalse(self.tab.js("!!document.querySelector('.th-knoepfe button[data-h=freigeben]')"))   # kein zweiter Schritt
        self.assertEqual(self.tab.js("document.querySelector('.th-knoepfe button[data-h=plan-starten]').textContent"),
                         "Plan freigeben und starten")
        self.tab.js("document.querySelector('.th-knoepfe button[data-h=plan-starten]').click()")
        self.warten(f"({self.STAND} || '').startsWith('Umsetzung')")
        self.assertEqual(planung.bogen_zeile(self.con, self.pid, self.m1)["status"], "aktiv")

    def test_k8_thema_geaendert_am_meilenstein(self):
        """K8 (A1942): ändert sich ein Thema nach der Freigabe des Meilensteins, steht das am Meilenstein – mit „Nicht begonnene
        anhalten“ (hält nur nicht begonnene an). Den Knopf „Neu planen“ (Planer je Thema) gibt es seit A2950 nicht mehr."""
        planansicht.freigeben(self.con, self.pid, kern.ENTWICKLER, self.m1, "grob")
        th = self.con.execute("SELECT id FROM thema LIMIT 1").fetchone()[0]
        themen.pflegen(self.con, self.pid, "CC1", th, "Neue Fassung.")
        self.groesse("pc")
        self.oeffnen("meilensteine", self.BEREIT)
        self.tab.js(f"document.querySelector('#inhalt .th-zeile[data-ms=\"{self.m1}\"]').click()")
        self.warten("document.querySelector('#inhalt .pm-geaendert')")
        self.assertTrue(self.tab.js("document.querySelector('.pm-geaendert').textContent.startsWith('Thema geändert: TH')"))
        self.tab.js("window.confirm = () => true; document.querySelector('.pm-geaendert button[data-h=anhalten]').click()")
        self.warten("!document.querySelector('.pm-geaendert button[data-h=anhalten]')")
        st = lambda: [r[0] for r in self.con.execute("SELECT status FROM aufgabe WHERE bogen_id = ? ORDER BY id", (self.m1,))]
        self.assertEqual(st(), ["wartet", "wartet"])
        for g in ("pc", "handy"):
            for th_ in ("hell", "dunkel"):
                tun = f"document.querySelector('#inhalt .th-zeile[data-ms=\"{self.m1}\"]').click()"
                self.assertEqual(self.besuchen("meilensteine", "planung-k8", bereit="document.querySelector('#inhalt .pm-zeile')", tun=tun,
                                               danach="document.querySelector('.pm-geaendert')", g=g, t=th_), [], f"{g} {th_}")

    def test_bilder(self):
        planansicht.freigeben(self.con, self.pid, kern.ENTWICKLER, self.m1, "grob")
        wahl = lambda r: f"void zeige('{r}')"
        for g in ("pc", "handy"):
            for th in ("hell", "dunkel"):
                for r in ("meilensteine", "pakete"):
                    ort = f"planung-{r}"
                    tun = wahl(r) + ("; setTimeout(() => document.querySelector('#inhalt .th-zeile')?.click(), 300)" if g == "handy" and r == "pakete" else "")
                    self.assertEqual(self.besuchen("meilensteine", ort, bereit=self.BEREIT, tun=tun,
                                                   danach=f"document.querySelector('#inhalt .pm-ansicht')?.dataset.pm === '{'grob' if r == 'meilensteine' else 'plan'}'",
                                                   g=g, t=th), [], f"{ort} {g} {th}")
