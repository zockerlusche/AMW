"""A2408 Teil 2 (B27 b–d, B28 g/h; Mockup D2844 abgenommen): den Grobplan je Meilenstein durchsprechen, bevor er freigegeben wird.
- „passt“ je Meilenstein (Einzelfreigabe, gespeichert je Fassung), „ändern …“ = Hinweis an den Planer mit Bezug Mx → neue Fassung;
- Fragen des Planers an der Meilenstein-Zeile, beantwortet mit einer Option (geht als Hinweis an den Planer); der Planer nennt den
  Meilenstein der Frage selbst (Schema), sonst ordnet die Seite sie zu;
- „Grobplan freigeben“ erst, wenn alle Meilensteine passen und alle Fragen beantwortet sind – daneben steht, was danach passiert."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import json
import time
import unittest
from unittest import mock

from amw import aktionen, feinplanung, grobplan, kern, planer, planhinweis, projektweg_seite
from tests.rundgang import Rundgang
from tests.test_projektweg_seite import Grund, demo, grobplan_entwurf


class Daten(Grund):
    def fassung(self):
        return projektweg_seite.daten(self.con, self.pid)["grob"]["fassungen"][-1]

    def test_passt_je_meilenstein(self):
        demo(self.con, self.pid, "grob1")
        aktionen.ausfuehren(self.con, self.pid, "/api/projektweg/ms-passt", {"fassung": 1, "ms": "M1"})
        grobplan.ms_passt(self.con, self.pid, kern.ENTWICKLER, 1, "M3")
        self.assertEqual(self.fassung()["passt"], ["M1", "M3"])
        grobplan.ms_passt(self.con, self.pid, kern.ENTWICKLER, 1, "M3", an=False)          # zurücknehmen
        self.assertEqual(self.fassung()["passt"], ["M1"])
        for falsch in ((1, "M9"), (7, "M1")):
            with self.assertRaises(kern.AmwFehler):
                grobplan.ms_passt(self.con, self.pid, kern.ENTWICKLER, *falsch)
        with self.assertRaises(kern.AmwFehler):
            grobplan.ms_passt(self.con, self.pid, "CC1", 1, "M2")                             # nur der Mensch gibt frei

    def test_frage_antwort_geht_als_hinweis_an_den_planer(self):
        demo(self.con, self.pid, "grob1")
        aktionen.ausfuehren(self.con, self.pid, "/api/projektweg/frage-antwort", {"fassung": 1, "frage": 0, "option": "B"})
        self.assertEqual(self.fassung()["antworten"], {"0": "B"})
        texte = [h["text"] for h in planhinweis.offene(self.con, self.pid, "grob")]
        self.assertTrue(any("Wie viele Bewohner" in t and "B" in t and "20" in t for t in texte), texte)
        with self.assertRaises(kern.AmwFehler):
            grobplan.frage_antwort(self.con, self.pid, kern.ENTWICKLER, 1, 0, "Z")

    def test_durchgesprochen_erst_wenn_alles_passt_und_beantwortet(self):
        demo(self.con, self.pid, "grob1")
        self.assertFalse(self.fassung()["durchgesprochen"])
        for k in ("M1", "M2", "M3"):
            grobplan.ms_passt(self.con, self.pid, kern.ENTWICKLER, 1, k)
        self.assertFalse(self.fassung()["durchgesprochen"])                                   # die Frage ist noch offen
        grobplan.frage_antwort(self.con, self.pid, kern.ENTWICKLER, 1, 0, "A")
        self.assertTrue(self.fassung()["durchgesprochen"])

    def test_planer_nennt_den_meilenstein_der_frage(self):
        self.assertIn('"meilenstein"', grobplan.SCHEMA_TEXT)
        t = demo(self.con, self.pid, "konzept")
        d = grobplan_entwurf(t)
        d["fragen"][0]["meilenstein"] = "M2"
        frei = grobplan.themen_frei(self.con, self.pid)
        self.assertEqual(grobplan.pruefen(json.dumps(d), frei)["fragen"][0]["meilenstein"], "M2")
        d["fragen"][0]["meilenstein"] = "M9"
        with self.assertRaises(planer.PlanFehler):                                               # unbekannter Meilenstein ist ein Fund
            grobplan.pruefen(json.dumps(d), frei)
        del d["fragen"][0]["meilenstein"]
        self.assertIsNone(grobplan.pruefen(json.dumps(d), frei)["fragen"][0]["meilenstein"])   # ohne Angabe: die Seite ordnet zu


class Seite(Rundgang):
    def daten(self):
        kern.agent_neu(self.con, self.pid, "CC1")
        for ziel in (grobplan, feinplanung):                  # A2950: den Planer je Thema gibt es nicht mehr
            p = mock.patch.object(ziel, "STARTER", lambda *a, **k: 4711)
            p.start()
            self.addCleanup(p.stop)
        demo(self.con, self.pid, "grob1")

    def test_durchsprechen_an_den_zeilen_und_gesamt_ja(self):
        self.groesse("pc")
        self.oeffnen("projektweg", "document.querySelector('.pjw-ast.auf[data-schritt=grob] .pjw-ms-zeile')")
        zeilen = self.tab.js("[...document.querySelectorAll('.pjw-ast[data-schritt=grob] .pjw-ms-zeile')].map(z => z.dataset.ms)")
        self.assertEqual(zeilen, ["M1", "M2", "M3"])
        frage = self.tab.js("[...document.querySelectorAll('.pjw-ms-zeile .pjw-ms-frage')].map(f => f.closest('.pjw-ms-zeile').dataset.ms)")
        self.assertEqual(frage, ["M2"])                                                      # Frage über TH-Bewohner → M2
        gesamt = "document.querySelector('.pjw-grob-ja')"
        self.assertTrue(self.tab.js(f"{gesamt}.disabled"))
        self.assertIn("Feinplanung", self.tab.js("document.querySelector('.pjw-grob-danach').textContent"))
        for k in ("M1", "M2", "M3"):
            self.tab.js(f"document.querySelector('.pjw-ms-zeile[data-ms={k}] .pjw-ms-passt').click(); true")
            self.warten(f"document.querySelector('.pjw-ms-zeile[data-ms={k}]')?.classList.contains('passt')")
        self.assertTrue(self.tab.js(f"{gesamt}.disabled"))                                   # die Frage ist noch offen
        self.tab.js("document.querySelector('.pjw-ms-frage .bw-wahl button, .pjw-ms-frage button[data-option]').click(); true")
        self.warten(f"{gesamt} && !{gesamt}.disabled")
        self.assertEqual(self.con.execute("SELECT count(*) FROM plan_ereignis WHERE art = 'grobplan_ms_passt'").fetchone()[0], 3)

    def test_gesperrt_ohne_flaeche_auch_am_handy(self):
        """P1305 (D3022): gesperrt sah „Grobplan freigeben“ am Handy (volle Breite, blasse Bernstein-Fläche) fast aktiv aus."""
        self.groesse("handy")
        self.oeffnen("projektweg", "document.querySelector('.pjw-ast.auf[data-schritt=grob] .pjw-grob-ja')")
        stil = "(k => [k.disabled, getComputedStyle(k).backgroundColor])(document.querySelector('.pjw-grob-ja'))"
        gesperrt, flaeche = self.tab.js(stil)
        self.assertTrue(gesperrt)
        self.assertIn(flaeche, ("rgba(0, 0, 0, 0)", "transparent"))
        for k in ("M1", "M2", "M3"):
            self.tab.js(f"document.querySelector('.pjw-ms-zeile[data-ms={k}] .pjw-ms-passt').click(); true")
            self.warten(f"document.querySelector('.pjw-ms-zeile[data-ms={k}]')?.classList.contains('passt')")
        self.tab.js("document.querySelector('.pjw-ms-frage .bw-wahl button, .pjw-ms-frage button[data-option]').click(); true")
        self.warten("document.querySelector('.pjw-grob-ja') && !document.querySelector('.pjw-grob-ja').disabled")
        self.assertNotIn(self.tab.js(stil)[1], ("rgba(0, 0, 0, 0)", "transparent"))                # frei: die Fläche kommt zurück

    def test_aendern_geht_mit_bezug_an_den_planer(self):
        self.groesse("pc")
        self.oeffnen("projektweg", "document.querySelector('.pjw-ast.auf[data-schritt=grob] .pjw-ms-zeile')")
        self.tab.js("document.querySelector('.pjw-ms-zeile[data-ms=M3] .pjw-ms-aendern').click(); true")
        self.warten("document.querySelector('.pjw-ms-zeile[data-ms=M3] textarea, .pjw-ms-zeile[data-ms=M3] input')")
        self.tab.js("(f => { f.value = 'M3 früher, gleichzeitig mit M2'; return true; })(document.querySelector('.pjw-ms-zeile[data-ms=M3] textarea, .pjw-ms-zeile[data-ms=M3] input'))")
        self.tab.js("document.querySelector('.pjw-ms-zeile[data-ms=M3] .pjw-ms-senden').click(); true")
        ende = time.time() + 20
        while time.time() < ende and not any(h.get("bezug") == "M3" for h in planhinweis.offene(self.con, self.pid, "grob")):
            time.sleep(0.2)
        h = [x for x in planhinweis.offene(self.con, self.pid, "grob") if x.get("bezug") == "M3"]
        self.assertTrue(h and "gleichzeitig mit M2" in h[0]["text"], h)


if __name__ == "__main__":
    unittest.main()
