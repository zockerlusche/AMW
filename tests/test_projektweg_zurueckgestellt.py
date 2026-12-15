"""A2731 (Marcel F5568, Kleinprobe F5569 „Ja, so ausbauen“; TL #44135, #44148): Projektweg – „Zurückgestellt“ als leise Gruppe in jedem
Schritt, die Zahl in der Kopfzeile („· n zurückgestellt“, bei 0 nichts); je Eintrag M › TH › A, Grund, wer, wann und „Fortsetzen“ (der
vorhandene Weg, vorhandener Knopf-Stil). Grobplanung: geparkte Meilensteine; Feinplanung/Umsetzung/Abschluss: geparkte Pakete nach dem
Stand ihres Meilensteins (ohne Meilenstein: Umsetzung). Themen kennen kein Parken. Seit A2941 (TH200 G1) keine Zeile „Ohne Meilenstein“
mehr in der Umsetzung; „o offen“ ohne Zurückgestellte. Plan-Check und Protokoll als Knöpfe unten. Zwei Projekte.
Bilder PC/Handy hell/dunkel über AMW_RUNDGANG_BILDER."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner

from amw import kern, parken, planung, projektweg_seite, wissen
from tests.rundgang import Rundgang

UMS = "document.querySelector('.pjw-ast[data-schritt=umsetzung]')"
GRUPPE = "document.querySelector('.pjw-zurueckgestellt[data-schritt={s}]')"


class Zurueckgestellt(Rundgang):
    def daten(self):
        kern.agent_neu(self.con, self.pid, "CC1")
        self.m_akt = planung.bogen_neu(self.con, self.pid, "TL", "Läuft", ziel="Z", abnahme="Vorführung")
        planung.bogen_status(self.con, self.pid, "TL", self.m_akt, "aktiv")
        self.m_plan = planung.bogen_neu(self.con, self.pid, "TL", "Geplant", ziel="Z", abnahme="Vorführung")
        self.m_park = planung.bogen_neu(self.con, self.pid, "TL", "Später", ziel="Z", abnahme="Vorführung")
        parken.bogen_parken(self.con, self.pid, kern.ENTWICKLER, self.m_park, grund="bis nach M1")
        self.offen = self.neu("Offen im Laufenden", self.m_akt, agent="CC1")
        self.park_akt = self.neu("Geparkt im Laufenden", self.m_akt, agent="CC1")
        self.park_plan = self.neu("Geparkt im Geplanten", self.m_plan)
        self.park_ohne = self.neu("Geparkt ohne Meilenstein", None)
        self.eingang = self.neu("Eingang ohne Meilenstein", None)
        for a in (self.park_akt, self.park_plan, self.park_ohne):
            parken.aufgabe_parken(self.con, self.pid, kern.ENTWICKLER, a, grund="wartet auf Rückmeldung")
        with self.con:
            self.p2 = self.con.execute("INSERT INTO projekt (name, angelegt_utc) VALUES ('Zweites', '2026-12-09T08:00:00Z')").lastrowid
        kern.agent_neu(self.con, self.p2, "TL", rolle="lead")
        m2 = planung.bogen_neu(self.con, self.p2, "TL", "Dort", ziel="Z", abnahme="Vorführung")
        planung.bogen_status(self.con, self.p2, "TL", m2, "aktiv")
        self.dort = planung.schritt_setzen(self.con, self.p2, "TL", titel="Dort geparkt", bogen_id=m2)
        wissen.einstufen(self.con, self.p2, "TL", self.dort, "geparkt")

    def neu(self, titel, bogen, agent=None):
        return planung.schritt_setzen(self.con, self.pid, "TL", titel=titel, bogen_id=bogen, agent=agent)

    def schritt(self, s):
        self.oeffnen("projektweg", "document.querySelector('.pjw-schritt')")
        self.tab.js(f"zustand.pwSicht = PW_SCHRITTE.indexOf('{s}'); zustand.pwOffen = true; pwStand = null; zeige('projektweg', true)")
        self.warten(f"document.querySelector('.pjw-ast[data-schritt={s}].auf .pjw-ast-inhalt')")

    def warten_db(self, sql, nr):
        import time
        ende = time.time() + 8
        while time.time() < ende and not self.con.execute(sql, (nr,)).fetchone()[0]:
            time.sleep(0.2)
        self.assertTrue(self.con.execute(sql, (nr,)).fetchone()[0], sql)

    def kopf(self, s):                                                     # A2935: der Wert steht im Kopf des gewählten Schritts
        self.tab.js(f"document.querySelector('.pjw-kachel[data-schritt={s}]').click(); true")
        self.warten(f"document.querySelector('.pjw-ast[data-schritt={s}] .pjw-ast-leiste')")
        return self.tab.js(f"document.querySelector('.pjw-ast[data-schritt={s}] .pjw-ast-leiste').textContent")

    # --- Server ------------------------------------------------------------------------------------

    def test_server_je_schritt(self):
        z = projektweg_seite.zurueckgestellt(self.con, self.pid)
        ids = {s: sorted(x["id"] for x in z[s]) for s in z}
        self.assertEqual(ids["konzept"], [])                                                     # Themen kennen kein Parken
        self.assertEqual(ids["grob"], [self.m_park])
        self.assertEqual(ids["fein"], [self.park_plan])
        self.assertEqual(ids["umsetzung"], sorted([self.park_akt, self.park_ohne]))
        self.assertEqual(ids["abschluss"], [])
        x = next(x for x in z["umsetzung"] if x["id"] == self.park_akt)
        self.assertEqual((x["art"], x["grund"], x["von"]), ("aufgabe", "wartet auf Rückmeldung", kern.ENTWICKLER))
        self.assertIn(f"A{self.park_akt}", x["bezug"])
        self.assertNotIn("–", x["bezug"])                                                       # A2941 (TH200 F8): Lücken bleiben leer
        self.assertEqual(projektweg_seite._ohne_luecken("M1 › TH5 +1 › A2"), "TH5 +1 › M1 › A2")             # TH › M › A wie überall
        self.assertEqual(projektweg_seite._ohne_luecken("– › – › A4"), "A4")
        self.assertEqual(next(y for y in z["umsetzung"] if y["id"] == self.park_ohne)["bezug"], f"A{self.park_ohne}")
        self.assertEqual(z["grob"][0]["grund"], "bis nach M1")
        self.assertNotIn(self.dort, [y["id"] for s in z for y in z[s]])                          # anderes Projekt
        self.assertEqual([y["id"] for y in projektweg_seite.zurueckgestellt(self.con, self.p2)["umsetzung"]], [self.dort])

    def test_server_offen_ohne_zurueckgestellte_und_eingang(self):
        d = projektweg_seite.daten(self.con, self.pid)
        m = next(m for m in d["umsetzung"]["meilensteine"] if m["bogen"] == self.m_akt)
        self.assertEqual(m["offen"], 1)                                                          # nur „Offen im Laufenden“
        self.assertNotIn("ohne_ms", d["umsetzung"])                                              # A2941 (TH200 G1): keine Zeile „Ohne Meilenstein“

    # --- Seite -------------------------------------------------------------------------------------

    def test_zahl_im_kopf_nur_wenn_etwas_da_ist(self):
        self.schritt("umsetzung")
        self.assertIn("· 2 zurückgestellt", self.kopf("umsetzung"))
        self.assertIn("· 1 zurückgestellt", self.kopf("grob"))
        self.assertIn("· 1 zurückgestellt", self.kopf("fein"))
        self.assertNotIn("zurückgestellt", self.kopf("konzept") + self.kopf("abschluss"))          # bei 0 nichts

    def test_gruppe_mit_eintraegen_und_ohne_meilenstein(self):
        self.schritt("umsetzung")
        g = GRUPPE.format(s="umsetzung")
        self.assertFalse(self.tab.js(f"{g}.open"))                                                # leise: zugeklappt
        self.assertEqual(self.tab.js(f"{g}.querySelector('summary').textContent"), "Zurückgestellt (2)")
        zeile = f"{g}.querySelector('[data-ding=\"A{self.park_akt}\"]')"
        text = self.tab.js(f"{zeile}.textContent")
        for teil in ("Geparkt im Laufenden", "wartet auf Rückmeldung", f"A{self.park_akt}"):
            self.assertIn(teil, text)
        self.assertEqual(self.tab.js(f"{zeile}.querySelector('button').className"), "klein-knopf")   # vorhandener Knopf, keine neue Farbe
        self.assertFalse(self.tab.js(f"!!{UMS}.querySelector('.pjw-ohne-ms')"))                   # A2941 (TH200 G1): nur laufende Meilensteine
        zeilen = self.tab.js(f"[...{UMS}.querySelectorAll('.fu-ums-kopf')].map(k => k.textContent)")
        self.assertTrue(zeilen and all(" von " in z for z in zeilen), zeilen)                     # Fortschritt „x von y“

    def test_fortsetzen_paket_und_meilenstein(self):
        self.schritt("umsetzung")
        g = GRUPPE.format(s="umsetzung")
        self.tab.js(f"{g}.open = true; {g}.querySelector('[data-ding=\"A{self.park_akt}\"] button').click()")
        self.warten_db("SELECT einstufung = 'aktiv' FROM aufgabe WHERE id = ?", self.park_akt)
        self.schritt("grob")
        g = GRUPPE.format(s="grob")
        self.tab.js(f"{g}.open = true; {g}.querySelector('button').click()")
        self.warten(f"!{GRUPPE.format(s='grob')}", 15)
        self.assertNotIn(self.m_park, parken.geparkte_boegen(self.con, self.pid))

    def test_plan_check_und_protokoll_ueber_die_adresse(self):
        """A2942 (TH200 K4): keine Chips unten – Plan-Check und Protokoll öffnen über ihre Adresse (planUmleiten) das Seitenfenster."""
        self.schritt("umsetzung")
        for was in ("check", "protokoll"):
            self.tab.js(f"zustand.planReiter = '{was}'; zeige('planung')")
            self.warten(f"document.querySelector('.pjw-hinten-inhalt[data-was={was}]') && !document.querySelector('.pjw-hinten-inhalt[data-was={was}]').textContent.includes(t('pjw_laedt'))")
            self.tab.js("zustand.pwFenster = null; document.getElementById('pjw-fenster')?.remove()")
        self.assertFalse(self.tab.js("!!document.querySelector('.pjw-hinten, .pjw-chip')"))

    # A2862: #arbeit ist aufgelöst (alte Wege → Projektweg, tests/test_arbeit_weg.py) – „Geparkt“ steht hier unter „Zurückgestellt“

    def test_bilder(self):
        for g, t in (("pc", "hell"), ("pc", "dunkel"), ("handy", "hell"), ("handy", "dunkel")):
            self.assertEqual(self.besuchen("projektweg", "a2731-umsetzung-zurueckgestellt", bereit="document.querySelector('.pjw-schritt')",
                                           tun="zustand.pwSicht = PW_SCHRITTE.indexOf('umsetzung'); zustand.pwOffen = true; pwStand = null; zeige('projektweg', true)",
                                           danach=f"(e => !!e && (e.open = true, e.scrollIntoView({{ block: 'center' }}), true))({GRUPPE.format(s='umsetzung')})",
                                           g=g, t=t), [], f"{g} {t}")
