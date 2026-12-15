"""A2941 (TH200 F und G): Schritt 3 Feinplanung und Schritt 4 Umsetzung im Projektweg – die Daten der Seite (schritt_fein_umsetzung)
und die Anzeige (26-schritt-fein-umsetzung.js).

3: rollend nur der nächste Meilenstein mit Arbeitsgängen in Stufen, Summe, „Umsetzung starten“ und „Überarbeiten lassen“; weitere
geplante eingeklappt; ohne geplanten Meilenstein der leise Satz „Nichts zu planen.“ (A3040, TH200 F); Seitenfenster mit den Feldern aus F3.
4: nur laufende Meilensteine mit „x von y“ und ⚠ mit Grund, Arbeitsgänge erst beim Aufklappen (eigener Weg, auch online), keine Knöpfe,
Zurückgestellte unten mit „Fortsetzen“ (der Weg aller Schritte)."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import json
import os
import re
import time
import unittest
from unittest import mock

from amw import abgleich, db, feinplanung, grobplan, kern, schritt_fein_umsetzung as sfu, workbench, zustand as zs
from tests import test_projektweg_seite as seite_test
from tests.rundgang import Rundgang
from tests.test_fein_umsetzung_daten import Grund

WURZEL = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKRIPT = os.path.join(WURZEL, "amw", "workbench", "skript")


def lesen(*teile):
    with open(os.path.join(WURZEL, *teile), encoding="utf-8") as f:
        return f.read()


class Feinplanung(Grund):
    def test_leer_nichts_zu_planen(self):
        m = self.bogen("Läuft schon", 1, status="aktiv")
        self.ag("a", m)
        self.assertEqual(sfu.fein(self.con, self.pid), {"meilensteine": []})          # die Seite bleibt leer (TH156 Regel 4)

    def test_rollend_nur_der_naechste_mit_stufen_summe_knoepfen(self):
        m1, m2 = self.bogen("Kasse", 1), self.bogen("Hilfe", 2)
        a1 = self.ag("Grund", m1, groesse="S", p=True)
        a2 = self.ag("Knopf", m1, groesse="M", nach=(a1,))
        self.ag("Text", m2, groesse="S")
        self.ag("Später", m2, groesse="S")
        n, w = sfu.fein(self.con, self.pid)["meilensteine"]                            # nach Nummer: der erste ist der nächste
        self.assertEqual((n["bogen"], n["nr"], n["anzahl"], n["stand"]), (m1, 1, 2, "entwurf"))
        self.assertEqual([(s["stufe"], [a["id"] for a in s["arbeitsgaenge"]]) for s in n["stufen"]], [(1, [a1]), (2, [a2])])
        self.assertEqual((n["summe"]["anzahl"], n["summe"]["headless"], n["summe"]["agentenzeit_h"]), (2, 1, 4.0))
        self.assertEqual((w["bogen"], w["anzahl"]), (m2, 2))                                     # eingeklappt darunter
        self.assertEqual(n["knoepfe"]["starten"], {"weg": sfu.WEG_STARTEN_MS, "bogen": m1})      # Meilenstein noch nicht frei
        self.assertEqual(n["knoepfe"]["ueberarbeiten"], {"weg": "/api/meilenstein/fein-neu", "bogen": m1})
        self.assertEqual(w["knoepfe"]["starten"]["bogen"], m2)                                   # „Für dich“ öffnet auch ihn mit Knopf

    def test_felder_aus_f3(self):
        m = self.bogen("Kasse", 1)
        a1 = self.ag("Grund", m, groesse="S", p=True)
        a2 = self.ag("Knopf", m, groesse="M", nach=(a1,))
        with db.schreiben(self.con):
            self.con.execute("UPDATE aufgabe SET auftrag = ?, dateibereich = ?, pruefbefehl = ? WHERE id = ?",
                             ("Knopf zum Bezahlen bauen.\n\nInteraktiv, Grund: Oberfläche", "amw/kasse.py", "python -m unittest tests.test_kasse", a2))
        (n,) = sfu.fein(self.con, self.pid)["meilensteine"]
        a = n["stufen"][1]["arbeitsgaenge"][0]
        self.assertEqual((a["ziel"], a["fenster_grund"], a["headless"]), ("Knopf zum Bezahlen bauen.", "Oberfläche", False))
        self.assertEqual((a["dateien"], a["pruefbefehl"], a["groesse"]), ("amw/kasse.py", "python -m unittest tests.test_kasse", "M"))
        self.assertEqual(a["nach"], [{"id": a1, "titel": "Grund"}])
        self.assertEqual(a["agentenzeit_h"], 3.0)
        self.assertIsNone(a["thema"])                                    # ohne Thema bleibt die Stelle leer – nichts geraten
        self.assertIsNone(n["thema"])

    def test_planer_schreibt_keine_knoepfe(self):
        m = self.bogen("Kasse", 1)
        alt = {"meilensteine": [{"bogen": m, "nr": 1, "titel": "Kasse", "status": "geplant", "pakete": [], "laeuft": True, "fehler": None,
                                 "gruende": [], "frei": False, "ms_frei": False, "fassung": None}]}
        (d,) = sfu.fein(self.con, self.pid, alt)["meilensteine"]
        self.assertEqual((d["stand"], d["knoepfe"]), ("laeuft", None))

    def test_fehler_nur_ueberarbeiten(self):
        m = self.bogen("Kasse", 1)
        alt = {"meilensteine": [{"bogen": m, "nr": 1, "titel": "Kasse", "status": "geplant", "pakete": [], "laeuft": False,
                                 "fehler": ["x"], "gruende": [{"art": "sonst", "x": {}}], "frei": False, "ms_frei": True, "fassung": 2}]}
        (d,) = sfu.fein(self.con, self.pid, alt)["meilensteine"]
        self.assertEqual(d["stand"], "fehler")
        self.assertIsNone(d["knoepfe"]["starten"])
        self.assertEqual(d["knoepfe"]["ueberarbeiten"]["bogen"], m)
        self.assertEqual(d["fehler"], [{"art": "sonst", "x": {}}])

    def test_meilenstein_frei_dann_plan_starten(self):
        m = self.bogen("Kasse", 1)
        self.ag("a", m)
        alt = {"meilensteine": [{"bogen": m, "nr": 1, "titel": "Kasse", "status": "geplant", "pakete": [{}], "laeuft": False, "fehler": None,
                                 "gruende": [], "frei": False, "ms_frei": True, "fassung": 1}]}
        self.assertEqual(sfu.fein(self.con, self.pid, alt)["meilensteine"][0]["knoepfe"]["starten"]["weg"], sfu.WEG_STARTEN_PLAN)
        alt["meilensteine"][0]["frei"] = True                                                     # wie vor A2941: frei ist frei – auch mit Plan-Ja
        self.assertEqual(sfu.fein(self.con, self.pid, alt)["meilensteine"][0]["knoepfe"]["starten"]["weg"], sfu.WEG_STARTEN_PLAN)


class Umsetzung(Grund):
    def test_nur_laufende_fortschritt_hinweis_ohne_arbeitsgaenge(self):
        m, g = self.bogen("Kasse", 1, status="aktiv"), self.bogen("Später", 2)
        a1 = self.ag("fertig", m, status="fertig")
        a2 = self.ag("hängt", m)
        self.sperre(a2, "F12")
        self.ag("offen", g)
        u = sfu.umsetzung(self.con, self.pid)
        self.assertEqual(u["weg"], "/api/projektweg/arbeitsgaenge")
        (z,) = u["meilensteine"]
        self.assertEqual((z["bogen"], z["fortschritt"]["text"]), (m, "1 von 2"))
        self.assertEqual(z["hinweis"]["zeichen"], "⚠")
        self.assertIn(f"A{a2}: wartet auf F12", z["hinweis"]["grund"])
        self.assertNotIn("stufen", z)                                      # die Arbeitsgänge kommen erst beim Aufklappen
        self.assertIsNone(z["thema"])
        ags = sfu.arbeitsgaenge(self.con, self.pid, m)
        zustaende = {a["id"]: (a["zustand"], a["grund"]) for s in ags["stufen"] for a in s["arbeitsgaenge"]}
        self.assertEqual(zustaende[a1], (zs.LIVE, None))
        self.assertEqual(zustaende[a2][0], zs.GESPERRT)

    def test_arbeitsgaenge_nur_fuer_laufende_dieses_projekts(self):
        g = self.bogen("Später", 2)
        for falsch in (g, 99999):
            with self.assertRaises(LookupError):
                sfu.arbeitsgaenge(self.con, self.pid, falsch)
        with self.assertRaises(LookupError):
            workbench.daten_arbeitsgaenge(self.con, self.pid, "abc")

    def test_online_je_laufendem_meilenstein_eine_ansicht(self):
        """G9 online: der Rechner legt je laufendem Meilenstein die Arbeitsgänge als eigene Ansicht ab, web/api.php reicht sie durch."""
        m, g = self.bogen("Kasse", 1, status="aktiv"), self.bogen("Später", 2)
        a = self.ag("a", m)
        self.ag("b", g)
        an = abgleich.ansichten(self.con, self.pid)
        self.assertEqual([x["id"] for s in an[f"/api/projektweg/arbeitsgaenge?bogen={m}"]["stufen"] for x in s["arbeitsgaenge"]], [a])
        self.assertNotIn(f"/api/projektweg/arbeitsgaenge?bogen={g}", an)
        self.assertIn("'/api/projektweg/arbeitsgaenge' => '/api/projektweg/arbeitsgaenge?bogen='", lesen("web", "api.php"))


class Quelltext(unittest.TestCase):
    def test_knoepfe_tragen_ihren_meilenstein(self):
        """Der stille Tausch (lsAbgleich) behält gleich aussehende Knöpfe samt altem Klick – „Umsetzung starten“ von M1 und M2 sähen
        gleich aus; erst data-bogen unterscheidet sie (sonst startet nach dem Wechsel der vorige Meilenstein)."""
        js = lesen("amw", "workbench", "skript", "26-schritt-fein-umsetzung.js")
        for klasse, bogen in (("fu-starten", "k.starten.bogen"), ("fu-ueberarbeiten", "n.bogen"), ("fu-knoepfe", "n.bogen")):
            self.assertRegex(js, re.escape(klasse) + r'"[^}]*"data-bogen": ' + re.escape(bogen), klasse)

    def test_alte_anzeige_entfernt(self):
        """KR28: die alten Zeilen der Feinplanung (Akkordeon je Meilenstein) und der Umsetzung (Themen-Baum, Kärtchen) sind weg."""
        alles = "".join(lesen("amw", "workbench", "skript", f) for f in os.listdir(SKRIPT))
        stil = "".join(lesen("amw", "workbench", "stil", f) for f in os.listdir(os.path.join(WURZEL, "amw", "workbench", "stil")))
        for alt in ("pwFeinZeile", "pwThemenBaum", "pwUmsGewaehlt", "function pwStufen", "pjw-fein-ms", "pjw-ums-kopf", "pjw-th-gruppe",
                    "pjw-paket", "pwFeinZu", "zustand.pwUms"):
            self.assertNotIn(alt, alles, alt)
        for alt in (".pjw-fein-kopf", ".pjw-ums-kopf", ".pjw-paket", ".pjw-stufe"):
            self.assertNotIn(alt, stil, alt)
        self.assertEqual(alles.count("function pwFein("), 1)
        self.assertEqual(alles.count("function pwUmsetzung("), 1)

    def test_umsetzung_ohne_knoepfe(self):
        js = lesen("amw", "workbench", "skript", "26-schritt-fein-umsetzung.js")
        rumpf = js[js.index("function pwUmsetzung("):js.index("async function fuLaden(")]
        self.assertNotIn('class: "knopf', rumpf)                           # G6: nur die Zeile zum Aufklappen
        self.assertNotIn("pwHaupt", rumpf)

    def test_texte_de_und_en(self):
        js = lesen("amw", "workbench", "skript", "26-schritt-fein-umsetzung.js")
        de, en = (json.loads(lesen("amw", "workbench", "texte", f"{s}.json")) for s in ("de", "en"))
        schluessel = set(re.findall(r'(?:t|pwN)\("((?:fu|pjw|th2)_[a-z0-9_]+)"', js))
        schluessel |= {f"fu_z_{z}" for z in zs.ZUSTAENDE}
        for k in sorted(x for x in schluessel if not x.endswith("_")):              # t("fu_z_" + z) ist nur der Anfang
            self.assertIn(k, de, k)
            self.assertIn(k, en, k)


class Seite(Rundgang):
    def daten(self):
        for ziel in (grobplan, feinplanung):
            p = mock.patch.object(ziel, "STARTER", lambda *a, **k: 4711)
            p.start()
            self.addCleanup(p.stop)
        kern.agent_neu(self.con, self.pid, "CC1")
        seite_test.demo(self.con, self.pid, "fein")
        self.m1 = self.con.execute("SELECT id FROM bogen WHERE projekt_id = ? AND titel = 'Welt sichtbar'", (self.pid,)).fetchone()[0]

    def schritt(self, nr, bereit):
        self.oeffnen("projektweg", "document.querySelector('.pjw-kacheln')")
        self.tab.js(f"zustand.pwAuf = [{nr}]; zustand.pwFenster = null; pwStand = null; zeige('projektweg', true); true")
        self.warten(bereit, 15)

    def test_feinplanung_kopf_stufen_und_seitenfenster(self):
        self.groesse("pc")
        self.schritt(2, "document.querySelector('.fu-liste .fu-ag')")
        kopf = self.tab.js("document.querySelector('.pjw-ast-leiste').innerText")
        self.assertIn("M1", kopf)
        self.assertIn("5 Arbeitsgänge", kopf)
        knoepfe = self.tab.js("[...document.querySelectorAll('.pjw-ast-leiste button')].map(b => b.textContent)")
        self.assertEqual(knoepfe, ["Überarbeiten lassen", "Umsetzung starten"])
        stufen = self.tab.js("[...document.querySelectorAll('.fu-stufe')].map(s => s.querySelectorAll('.fu-ag').length)")
        self.assertEqual(stufen, [1, 3, 1])                                # p1 · p2 p3 p4 · p5
        self.assertIn("Headless", self.tab.js("document.querySelector('.fu-summe').innerText"))
        self.tab.js("document.querySelector('.fu-liste .fu-ag').click(); true")
        self.warten("document.querySelector('#pjw-fenster .pjw-sf-feld')")
        felder = self.tab.js("[...document.querySelectorAll('#pjw-fenster .pjw-sf-feld > h4, #pjw-fenster .pjw-sf-feld > summary')].map(x => x.textContent.trim())")
        for f in ("Agent", "Größe", "Dauer"):
            self.assertIn(f, felder)
        self.assertNotIn("unbekannt", self.tab.js("document.getElementById('pjw-fenster').innerText"))
        self.tab.js("[...document.querySelectorAll('.pjw-ast-leiste button')].find(b => b.textContent === 'Umsetzung starten').click(); true")
        ende = time.time() + 20
        while time.time() < ende and self.con.execute("SELECT status FROM bogen WHERE id = ?", (self.m1,)).fetchone()[0] != "aktiv":
            time.sleep(0.2)
        self.assertEqual(self.con.execute("SELECT status FROM bogen WHERE id = ?", (self.m1,)).fetchone()[0], "aktiv")

    def test_umsetzung_laedt_beim_aufklappen(self):
        feinplanung.plan_starten(self.con, self.pid, kern.ENTWICKLER, self.m1)
        from amw import verknuepfung
        th_id = self.con.execute("SELECT min(id) FROM thema WHERE projekt_id = ?", (self.pid,)).fetchone()[0]
        verknuepfung.meilenstein_verknuepfen(self.con, self.m1, th_id, "TL")          # G: mit Thema steht es vor dem Meilenstein
        self.groesse("pc")
        self.schritt(3, "document.querySelector('.fu-ums-kopf')")
        self.assertIn("0 von 5", self.tab.js("document.querySelector('.fu-ums-kopf').innerText"))
        th = sfu.umsetzung(self.con, self.pid)["meilensteine"][0]["thema"]
        self.assertEqual(th["th"], th_id)
        weitere = f" +{th['weitere']}" if th["weitere"] else ""
        self.assertEqual(self.tab.js("document.querySelector('.fu-ums-kopf .fu-bezug').innerText"), f"TH{th['th']}{weitere} › M1")   # G: TH › M Titel
        self.assertFalse(self.tab.js("!!document.querySelector('.fu-ag')"))          # zugeklappt: nichts geladen
        self.assertEqual(self.tab.js("document.querySelectorAll('.pjw-ast .knopf').length"), 0)   # G6: keine Knöpfe
        self.tab.js("document.querySelector('.fu-ums-kopf').click(); true")
        self.warten("document.querySelectorAll('.fu-ums-inhalt .fu-ag').length === 5", 15)
        self.assertTrue(self.tab.js("[...document.querySelectorAll('.fu-ag .fu-zustand')].every(z => z.dataset.zustand)"))
        self.tab.js("document.querySelector('.fu-ums-inhalt .fu-ag').click(); true")
        self.warten("document.querySelector('#pjw-fenster .fu-verlauf')")

    def test_laufende_pflege_neben_dem_projektweg(self):
        """A3025 (TH200 B5/K3): ein laufender Meilenstein mit der Markierung Laufende Pflege steht nicht in Schritt 4, sondern im
        eingeklappten Bereich „Laufende Pflege (1)“ unter dem gewählten Schritt – auf jeder Kachel, ohne Knöpfe."""
        from amw import abschlusslage, db, umzug_altlasten
        feinplanung.plan_starten(self.con, self.pid, kern.ENTWICKLER, self.m1)
        with db.schreiben(self.con):
            abschlusslage._ereignis(self.con, self.pid, "AMW", abschlusslage.LAUFEND, self.m1, an=True)
            abschlusslage._ereignis(self.con, self.pid, "AMW", umzug_altlasten.PFLEGE, self.m1, an=True)
        for g in ("pc", "handy"):
            self.groesse(g)
            for nr in (3, 0):
                self.schritt(nr, "document.querySelector('.pjw-baum > .pjw-pflege')")
                self.assertFalse(self.tab.js(f"!!document.querySelector('.fu-ums-kopf')"), (g, nr))     # nicht in Schritt 4
                self.assertFalse(self.tab.js("document.querySelector('.pjw-pflege').open"), (g, nr))     # eingeklappt
                self.assertEqual(self.tab.js("document.querySelector('.pjw-pflege > summary').textContent"), "Laufende Pflege (1)")
            self.tab.js("document.querySelector('.pjw-pflege > summary').click(); true")
            self.warten("document.querySelector('.pjw-pflege').open")
            zeile = self.tab.js(f"document.querySelector('.pjw-pflege [data-bogen=\"{self.m1}\"]').innerText")
            self.assertIn("M1", zeile)
            self.assertIn("0 von 5", zeile)
            self.assertEqual(self.tab.js("document.querySelectorAll('.pjw-pflege button, .pjw-pflege .knopf').length"), 0, g)
            self.assertTrue(self.tab.js("document.documentElement.scrollWidth <= innerWidth"), g)

    def test_ohne_geplanten_meilenstein_der_leise_satz(self):
        """A3040 (TH200 F): ohne geplanten Meilenstein zeigt Schritt 3 den leisen Satz „Nichts zu planen.“ – sonst nichts."""
        with db.schreiben(self.con):
            self.con.execute("UPDATE bogen SET status = 'aktiv' WHERE projekt_id = ? AND status = 'geplant'", (self.pid,))
        self.assertEqual(sfu.fein(self.con, self.pid), {"meilensteine": []})
        for g in ("pc", "handy"):
            self.groesse(g)
            self.schritt(2, "document.querySelector('.pjw-ast .fu-nichts')")
            self.assertEqual(self.tab.js("document.querySelector('.pjw-ast .fu-nichts').textContent"), "Nichts zu planen.")
            self.assertTrue(self.tab.js("document.querySelector('.pjw-ast .fu-nichts').classList.contains('leer')"))   # leise wie „Noch läuft kein Meilenstein.“
            self.assertFalse(self.tab.js("!!document.querySelector('.fu-liste, .fu-knoepfe')"), g)

    def test_handy_nichts_ueber_den_rand(self):                       # aus dem abgelösten A2408-Test
        self.groesse("handy")
        self.schritt(2, "document.querySelector('.fu-liste .fu-ag')")
        self.assertTrue(self.tab.js("document.documentElement.scrollWidth <= innerWidth"))

    def test_rundgang(self):
        for g in ("pc", "handy"):
            for th in ("hell", "dunkel"):
                fehler = self.besuchen("projektweg", "projektweg-fein-f", bereit="document.querySelector('.pjw-kacheln')",
                                       tun="zustand.pwAuf = [2]; pwStand = null; zeige('projektweg', true)",
                                       danach="document.querySelector('.fu-liste')", g=g, t=th)
                self.assertEqual(fehler, [], f"{g} {th}")


if __name__ == "__main__":
    unittest.main()
