"""A2408 Teil 1 (Marcel 05.12. 08:44/08:47, Mockup D2844 abgenommen; A2383/A2384 aufgegangen): der Projektweg ist EIN Baum über alle
fünf Schritte – keine Leiste und keine Reiter darüber oder in den Schritten, der wartende Schritt ist offen, mehrere können offen sein.
Alles an Ort und Stelle: das Thema zeigt seinen Text im Seitenfenster (kein Sprung ins Menü Themen), Verlauf, Leitbild, Risiken,
Versionshinweise, Zeitplan, Reihenfolge und Gesamtplan stehen ganz hinten und öffnen im Seitenfenster. „Freigeben“ steht an der
Themen-Zeile, nur wenn das Thema freigebbar ist (nicht bei „wird geprüft“, nicht bei „zum Löschen markiert“)."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import unittest
from unittest import mock

from amw import feinplanung, grobplan, kern, projektweg_seite, schritt_konzept, themen
from tests.rundgang import Rundgang
from tests.test_projektweg_seite import Grund as DatenGrund, demo


class Thementext(DatenGrund):
    def test_seitenfenster_zeigt_die_freigegebene_fassung(self):
        """P1292 (Hinweis 2): wartet eine neuere Fassung, steht im Seitenfenster die freigegebene – nicht einfach die jüngste."""
        t = demo(self.con, self.pid, "konzept")
        themen.pflegen(self.con, self.pid, "CC1", t[0], "Eine neue Fassung, die noch auf das Ja wartet.")
        x = next(y for y in schritt_konzept.themen_liste(self.con, self.pid) if y["id"] == t[0])
        self.assertEqual(x["fassung"], 1, x)
        self.assertNotIn("noch auf das Ja wartet", x["text"] or "")
        y = next(y for y in schritt_konzept.themen_liste(self.con, self.pid) if y["id"] == t[1])    # ohne neue Fassung: die freigegebene = jüngste
        self.assertEqual(y["fassung"], 1)

FENSTER = "document.getElementById('pjw-fenster')"
SCHRITTE = ["konzept", "grob", "fein", "umsetzung", "abschluss"]


class Basis(Rundgang):
    STAND = "grob2"

    def daten(self):
        kern.agent_neu(self.con, self.pid, "CC1")
        for ziel in (grobplan, feinplanung):                  # A2950: den Planer je Thema gibt es nicht mehr
            p = mock.patch.object(ziel, "STARTER", lambda *a, **k: 4711)
            p.start()
            self.addCleanup(p.stop)
        self.th = demo(self.con, self.pid, self.STAND)

    def auf(self):
        return self.tab.js("[...document.querySelectorAll('main:not([aria-hidden]) .pjw-baum > .pjw-ast.auf')].map(a => a.dataset.schritt)")   # A2593: nur die sichtbare Seite


class Baum(Basis):
    def test_ein_baum_ohne_leiste_und_reiter(self):
        """A2935 (TH200 F8): oben fünf Kacheln, darunter nur der gewählte Schritt."""
        self.groesse("pc")
        self.oeffnen("projektweg", "document.querySelector('.pjw-baum')")
        self.assertEqual(self.tab.js("[...document.querySelectorAll('.pjw-kacheln > .pjw-kachel')].map(a => a.dataset.schritt)"), SCHRITTE)
        self.assertEqual(self.tab.js("[...document.querySelectorAll('.pjw-baum > .pjw-ast')].map(a => a.dataset.schritt)"), ["grob"])
        self.assertEqual(self.tab.js("document.querySelectorAll('#inhalt .bereich-reihe, #inhalt .pjw-schritte, .pjw-baum [role=tablist]').length"), 0)
        hinten = self.tab.js("[...document.querySelectorAll('.pjw-hinten button')].map(b => b.dataset.was)")
        for w in ("verlauf", "leitbild", "risiken", "releases", "zeitplan", "reihenfolge", "gesamtplan"):
            self.assertIn(w, hinten)
        self.assertTrue(self.tab.js("(b => b.compareDocumentPosition(document.querySelector('.pjw-hinten')) & Node.DOCUMENT_POSITION_FOLLOWING)"
                                    "(document.querySelector('.pjw-baum > .pjw-ast'))"))   # ganz hinten

    def test_wartender_schritt_offen_nur_einer_auf(self):
        self.groesse("pc")
        self.oeffnen("projektweg", "document.querySelector('.pjw-baum')")
        self.assertEqual(self.auf(), ["grob"])                                           # Grobplan Fassung 2 wartet auf dich
        self.tab.js("document.querySelector('.pjw-kachel[data-schritt=konzept]').click(); true")
        self.warten("document.querySelectorAll('.pjw-ast[data-schritt=konzept] .pjw-th-liste .pjw-zeile').length === 4")
        self.assertEqual(self.auf(), ["konzept"])                                       # A2935: nur der gewählte Schritt
        self.tab.js("document.querySelector('.pjw-kachel[data-schritt=grob]').click(); true")
        self.warten("document.querySelector('.pjw-ast[data-schritt=grob]').classList.contains('auf')")
        self.assertEqual(self.auf(), ["grob"])

    def test_hinten_oeffnet_im_seitenfenster(self):
        self.groesse("pc")
        self.oeffnen("projektweg", "document.querySelector('.pjw-baum')")
        self.tab.js("document.querySelector('.pjw-hinten button[data-was=verlauf]').click(); true")
        self.warten(f"{FENSTER} && {FENSTER}.querySelectorAll('.pjw-eintrag').length > 0")
        self.assertEqual(self.tab.js("zustand.sicht"), "projektweg")                     # kein Sprung
        self.esc()
        self.warten(f"!{FENSTER}")
        self.tab.js("document.querySelector('.pjw-hinten button[data-was=zeitplan]').click(); true")
        self.warten(f"{FENSTER} && {FENSTER}.querySelector('[data-was=zeitplan]')")
        self.assertEqual(self.tab.js("zustand.sicht"), "projektweg")

    def test_thema_im_seitenfenster_mit_text_ohne_sprung(self):
        self.groesse("pc")
        self.oeffnen("projektweg", "document.querySelector('.pjw-baum')")
        self.tab.js("document.querySelector('.pjw-kachel[data-schritt=konzept]').click(); true")
        self.warten("document.querySelector('.pjw-ast[data-schritt=konzept] .pjw-zeile')")
        self.tab.js("document.querySelector('.pjw-ast[data-schritt=konzept] .pjw-zeile').click(); true")
        self.warten(f"{FENSTER} && {FENSTER}.innerText.includes('Aquarium')")
        self.assertIn("Die Welt liegt wie ein Aquarium vor dir", self.tab.js(f"{FENSTER}.innerText"))   # der Thementext selbst
        self.assertEqual(self.tab.js(f"{FENSTER}.querySelectorAll('a[href=\"#themen\"]').length"), 0)   # kein „Thema öffnen →“

    def test_alte_adresse_oeffnet_das_seitenfenster(self):
        self.groesse("pc")
        self.oeffnen("projektweg", "document.querySelector('.pjw-baum')")
        self.tab.js("zeige('reihenfolge'); true")
        self.warten(f"{FENSTER} && {FENSTER}.querySelector('[data-was=reihenfolge]')")
        self.assertEqual(self.tab.js("zustand.sicht"), "projektweg")


class Konzept(Basis):                                                                  # eigene Klasse: Konzept wartet, nicht Grob
    STAND = "konzept"

    def daten(self):
        super().daten()
        tid = themen.neu(self.con, self.pid, "TL", "Neues Thema", pfleger="CC1")             # vorgelegt, noch nicht freigegeben
        themen.pflegen(self.con, self.pid, "CC1", tid, "Ein Thema, das auf dein Ja wartet.")
        self.neu = tid

    def test_freigeben_an_der_zeile_nur_wenn_freigebbar(self):
        self.groesse("pc")
        self.oeffnen("projektweg", "document.querySelector('.pjw-baum')")
        self.tab.js("document.querySelector('.pjw-kachel[data-schritt=konzept]').click(); true")
        self.warten("document.querySelectorAll('.pjw-ast[data-schritt=konzept] .pjw-zeile').length === 5")
        soll = {x["id"]: bool((x["freigeben"] or x["freigeben_ohne_ja"]) and x["k"] == "dich" and x["status"] != "pruefen" and not x["markiert"])
                for x in projektweg_seite.daten(self.con, self.pid)["konzept"]["themen"]}
        ist = self.tab.js("Object.fromEntries([...document.querySelectorAll('.pjw-ast[data-schritt=konzept] .pjw-zeile')]"
                          ".map(z => [z.dataset.th, !!z.querySelector('.pjw-frei-knopf')]))")
        self.assertEqual({int(k): v for k, v in ist.items()}, soll)
        self.assertTrue(any(soll.values()) and not all(soll.values()), soll)                  # beide Fälle kommen vor


if __name__ == "__main__":
    unittest.main()
