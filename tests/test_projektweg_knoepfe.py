"""A2861 (Marcel 12.12. 07:36/07:39, TL #46750; aus #44246): fehlende Knöpfe im Projektweg, nur wenn der Mensch dran ist.
(b) Ja/Verwerfen zu einer eigenen Änderung an einem Meilenstein (A1957) an seiner Zeile in der Grobplanung – während der Prüfung nur
    „wird geprüft“, ohne Knöpfe. Sie zählt in die Zahl am Menüpunkt Projektweg (dieselbe Quelle: workbench._projektweg_dinge).
(a) Der Start eines freigegebenen, noch nicht gestarteten Meilensteins steht als Knopf an seiner Zeile in der Feinplanung – auch
    zugeklappt, nicht nur aufgeklappt (der Knopf steht genau einmal da).
(c) Der alte Weg „Abschlussbericht mit Ja“ der früheren Planungsseite (pmAbschluss, K7) ist weg – die Abschluss-Karte im Projektweg
    (A2679) ersetzt ihn; ebenso die dort toten Blöcke „Jetzt starten“ und „Änderungen“ (pmAnsicht wird seit A2408 nie gezeichnet).
Bilder PC/Handy hell/dunkel über AMW_RUNDGANG_BILDER."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import glob
import json
import os
import time
from unittest import mock

from amw import folgen, kern, planansicht, projektweg_seite, workbench
from tests import test_projektweg_seite as pw
from tests.rundgang import Rundgang

SKRIPT = os.path.join(os.path.dirname(__file__), "..", "amw", "workbench", "skript")
ZEILE = "document.querySelector('.pjw-ms-alle .pjw-zeile[data-bogen=\"{b}\"]')"


class Grund(Rundgang):
    def daten(self):
        kern.agent_neu(self.con, self.pid, "CC1")
        self.t = pw.demo(self.con, self.pid, "fein")                       # Grobplan angenommen, Pakete in M1
        self.m1 = self.con.execute("SELECT id FROM bogen WHERE titel = 'Welt sichtbar'").fetchone()[0]
        self.m2 = self.con.execute("SELECT id FROM bogen WHERE titel = 'Ein Bewohner lebt'").fetchone()[0]

    def aenderung(self, pruefen_fertig=True):
        with mock.patch.dict(os.environ, {"AMW_FOLGEN_AUS": ""}), mock.patch.object(folgen, "STARTER", lambda pid, eid: 1):
            r = folgen.vorschlagen(self.con, self.pid, kern.ENTWICKLER, "meilenstein", self.m2, titel="Ein Bewohner lebt lange")
        if pruefen_fertig:
            folgen.abschliessen(self.con, self.pid, r["aenderung"], json.dumps({"beruehrt_ziel": False, "beruehrt_erfolg": False,
                                                                                "beruehrt_kosten": True, "folgen": ["M3 verschiebt sich"]}), usd=0.1)
        return r["aenderung"]

    def schritt(self, s):
        self.oeffnen("projektweg", "document.querySelector('.pjw-schritt')")
        self.tab.js(f"zustand.pwSicht = PW_SCHRITTE.indexOf('{s}'); zustand.pwOffen = true; pwStand = null; zeige('projektweg', true)")
        self.warten(f"document.querySelector('.pjw-ast[data-schritt={s}].auf .pjw-ast-inhalt')")

    def menue(self):
        return int(self.tab.js("document.querySelector('nav a[data-sicht=projektweg] .zahl')?.textContent || '0'"))


class Aenderung(Grund):
    def test_server_liefert_die_aenderung_am_meilenstein(self):
        eid = self.aenderung()
        g = projektweg_seite.daten(self.con, self.pid)["grob"]
        a = [x for x in g["aenderungen"] if x["aenderung"] == eid]
        self.assertEqual((len(a), a[0]["bogen"], a[0]["stand"]), (1, self.m2, "wartet"))

    def test_zaehlt_in_die_menuezahl(self):
        vorher = len(workbench._projektweg_dinge(self.con, self.pid, *self.dinge_args()))
        eid = self.aenderung()
        dinge = workbench._projektweg_dinge(self.con, self.pid, *self.dinge_args())
        self.assertEqual(len(dinge), vorher + 1)
        self.assertEqual(dinge.get(("ms_aenderung", eid, self.m2)), "grob")
        self.assertEqual(workbench._pw_meilensteine(self.con, self.pid, dinge)[1]["grob"][str(self.m2)], [f"ms_aenderung-{eid}-{self.m2}"])

    def dinge_args(self):
        from amw import fuer_dich, planung
        return (planung.freigaben_offen(self.con, self.pid), [], fuer_dich.sammeln(self.con, self.pid),
                projektweg_seite.ms_aenderungen(self.con, self.pid))

    def test_waehrend_der_pruefung_ohne_knoepfe(self):
        self.aenderung(pruefen_fertig=False)
        self.schritt("grob")
        z = ZEILE.format(b=self.m2)
        self.assertIn("wird geprüft", self.tab.js(f"{z}.textContent"))
        self.assertEqual(self.tab.js(f"{z}.querySelectorAll('button').length"), 0)

    def test_ja_an_der_zeile(self):
        self.aenderung()
        self.schritt("grob")
        z = ZEILE.format(b=self.m2)
        self.assertIn("Ein Bewohner lebt lange", self.tab.js(f"{z}.textContent"))
        ja = f"{z}.querySelector('button[data-h=ae-ja]')"
        self.assertTrue(self.tab.js(f"{ja}.classList.contains('haupt')"))                        # vorhandener Bernstein-Knopf
        self.assertTrue(self.tab.js(f"!!{z}.querySelector('button[data-h=ae-weg]')"))
        self.assertGreaterEqual(self.menue(), 1)
        self.tab.js(f"{ja}.click()")
        self.warten(f"!{z} || !{z}.querySelector('button[data-h=ae-ja]')", 15)   # A2936: erledigt fällt die Zeile ganz weg
        self.assertEqual(planansicht._aenderungen(self.con, self.pid), [])

    def test_verwerfen_an_der_zeile(self):
        self.aenderung()
        self.schritt("grob")
        z = ZEILE.format(b=self.m2)
        self.tab.js(f"{z}.querySelector('button[data-h=ae-weg]').click()")
        self.warten(f"!{z} || !{z}.querySelector('button[data-h=ae-weg]')", 15)   # A2936: erledigt fällt die Zeile ganz weg
        self.assertEqual(planansicht._aenderungen(self.con, self.pid), [])
        self.assertEqual(self.con.execute("SELECT titel FROM bogen WHERE id = ?", (self.m2,)).fetchone()[0], "Ein Bewohner lebt")

    def test_bilder(self):
        self.aenderung()
        for g, t in (("pc", "hell"), ("pc", "dunkel"), ("handy", "hell"), ("handy", "dunkel")):
            self.assertEqual(self.besuchen("projektweg", "a2861-aenderung", bereit="document.querySelector('.pjw-schritt')",
                                           tun="zustand.pwSicht = PW_SCHRITTE.indexOf('grob'); zustand.pwOffen = true; pwStand = null; zeige('projektweg', true)",
                                           danach=f"(e => !!e && (e.scrollIntoView({{ block: 'center' }}), true))({ZEILE.format(b=self.m2)})", g=g, t=t), [], f"{g} {t}")


class Start(Grund):
    def test_startknopf_an_der_zugeklappten_zeile_genau_einmal(self):
        from amw import planansicht as pa
        pa.freigeben(self.con, self.pid, kern.ENTWICKLER, self.m1, "plan")       # Plan frei, noch nicht gestartet
        self.schritt("fein")
        z = f"document.querySelector('.pjw-fein-ms[data-bogen=\"{self.m1}\"]')"
        self.tab.js(f"{z}.classList.contains('auf') && {z}.querySelector('.pjw-fein-kopf').click()")   # zuklappen
        self.warten(f"!document.querySelector('.pjw-fein-ms[data-bogen=\"{self.m1}\"]').classList.contains('auf')", 10)
        knopf = f"document.querySelectorAll('.pjw-fein-ms[data-bogen=\"{self.m1}\"] button.haupt')"
        self.assertEqual(self.tab.js(f"{knopf}.length"), 1)
        self.assertIn("M1", self.tab.js(f"{knopf}[0].textContent"))
        self.tab.js(f"document.querySelector('.pjw-fein-ms[data-bogen=\"{self.m1}\"] .pjw-fein-kopf').click()")   # aufklappen: weiter genau einer
        self.warten(f"document.querySelector('.pjw-fein-ms[data-bogen=\"{self.m1}\"]').classList.contains('auf')", 10)
        self.assertEqual(self.tab.js(f"{knopf}.length"), 1)

    def test_start_zaehlt_in_die_menuezahl(self):
        from amw import fuer_dich, planansicht as pa, planung
        args = lambda: (planung.freigaben_offen(self.con, self.pid), [], fuer_dich.sammeln(self.con, self.pid))   # noqa: E731
        pa.freigeben(self.con, self.pid, kern.ENTWICKLER, self.m1, "plan")       # Plan frei, noch nicht gestartet: der Mensch startet
        dinge = workbench._projektweg_dinge(self.con, self.pid, *args())
        self.assertEqual([s for k, s in dinge.items() if k[0] == "start"], ["fein"])
        self.schritt("fein")
        self.assertGreaterEqual(self.menue(), 1)

    def test_ja_ist_der_gefuellte_knopf(self):
        self.aenderung()
        self.schritt("grob")
        ja = f"{ZEILE.format(b=self.m2)}.querySelector('button[data-h=ae-ja]')"
        self.assertTrue(self.tab.js(f"{ja}.classList.contains('knopf') && {ja}.classList.contains('haupt')"))

    def test_bilder(self):
        from amw import planansicht as pa
        pa.freigeben(self.con, self.pid, kern.ENTWICKLER, self.m1, "plan")
        for g, t in (("pc", "hell"), ("handy", "dunkel")):
            self.assertEqual(self.besuchen("projektweg", "a2861-start", bereit="document.querySelector('.pjw-schritt')",
                                           tun="zustand.pwSicht = PW_SCHRITTE.indexOf('fein'); zustand.pwOffen = true; zustand.pwFeinZu = true; pwStand = null; zeige('projektweg', true)",
                                           danach="!!document.querySelector('.pjw-fein-ms button.haupt')", g=g, t=t), [], f"{g} {t}")
        time.sleep(0)


class AlterWegWeg(Grund):
    def test_pm_abschluss_und_tote_bloecke_sind_weg(self):
        s = "".join(open(f, encoding="utf-8").read() for f in glob.glob(os.path.join(SKRIPT, "*.js")))
        for weg in ("function pmAbschluss", "pm-abschluss", "/api/meilenstein/starten\"", "pm-start-knopf", "pm-aenderungen"):
            self.assertNotIn(weg, s, weg)
