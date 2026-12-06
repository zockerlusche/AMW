"""A2513 Punkt 8 als erster Teil (Marcel 14:46/14:53, steckt fest; TL #41658/#41663): SweepIt3D hat Grobplan Fassung 1 angenommen,
4 Fragen des Planers sind offen – die Knöpfe A/B/C waren nach dem Ja gesperrt. Jetzt: an der Meilenstein-Zeile anklickbar (die Antwort
geht als Hinweis an den Planer), offene Fragen zählen in der Menüzahl Projektweg und stehen als „wartet auf dich“ am Grobplan, kein ✓
solange eine offen ist."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import unittest
from unittest import mock

from amw import db, grobplan, kern, planer, workbench
from tests.rundgang import Rundgang
from tests.test_projektweg_seite import Grund, demo


class Daten(Grund):
    def setUp(self):
        super().setUp()
        demo(self.con, self.pid, "grob1")                                               # Fassung 1 mit einer Frage des Planers
        grobplan.annehmen(self.con, self.pid, kern.ENTWICKLER, 1)                          # Ja, ohne die Frage zu beantworten

    def grob(self):
        return next(x for x in self.daten()["schritte"] if x["schritt"] == "grob")

    def test_offene_frage_kein_haken_wartet_auf_dich_und_zaehlt(self):
        self.assertEqual(grobplan.fragen_offen_nach_ja(self.con, self.pid), [(1, 0)])
        self.assertEqual((self.grob()["zeichen"], self.grob()["bei_dir"]), ("●", True))
        vorher = workbench.daten_start(self.con, self.pid)["zaehler"]["projektweg"]
        grobplan.frage_antwort(self.con, self.pid, kern.ENTWICKLER, 1, 0, "A")              # beantwortet (geht als Hinweis an den Planer)
        self.assertEqual(grobplan.fragen_offen_nach_ja(self.con, self.pid), [])
        self.assertEqual(self.grob()["zeichen"], "✓")
        self.assertEqual(workbench.daten_start(self.con, self.pid)["zaehler"]["projektweg"], vorher - 1)

    def test_menuezahl_zaehlt_jede_offene_frage_einmal(self):
        leer = {"spezifikationen": [], "plaene": [], "eigene": []}
        self.assertEqual(workbench._projektweg_zahl(self.con, self.pid, leer, [], None, [(1, 0), (1, 1), (1, 0)]), 2)

    def frage_id(self):
        r = self.con.execute("SELECT id FROM frage WHERE projekt_id = ? AND kurz LIKE 'Grobplan Fassung 1: %'", (self.pid,)).fetchone()
        self.assertIsNotNone(r, "die Frage des Planers steht auch unter „Fragen“")
        return r[0]

    def test_unter_fragen_beantwortet_gilt_im_projektweg(self):
        """TL #41683: SweepIt3D F5439–F5442 waren unter „Fragen“ beantwortet, der Projektweg zeigte sie als offen und ohne Antwort."""
        kern.frage_antworten(self.con, self.pid, self.frage_id(), "option", "A", "workbench")
        self.assertEqual(grobplan.fragen_offen_nach_ja(self.con, self.pid), [])
        self.assertEqual(self.grob()["zeichen"], "✓")
        f = next(x for x in self.daten()["grob"]["fassungen"] if x["fassung"] == 1)
        self.assertEqual(f["antworten"], {"0": "A"})
        self.assertTrue(f["antwort_zeit"]["0"])                                          # mit Datum

    def test_die_juengere_antwort_gilt(self):
        kern.frage_antworten(self.con, self.pid, self.frage_id(), "option", "A", "workbench")
        with db.schreiben(self.con):                                                     # „Fragen“ eine Minute früher
            self.con.execute("UPDATE frage SET antwort_utc = '2000-01-01T00:00:00Z' WHERE id = ?", (self.frage_id(),))
        grobplan.frage_antwort(self.con, self.pid, kern.ENTWICKLER, 1, 0, "B")              # später an der Zeile
        self.assertEqual(grobplan.durchsprache(self.con, self.pid)[1]["antworten"], {"0": "B"})

    def test_ohne_ja_keine_offene_frage_nach_ja(self):
        with mock.patch.object(grobplan, "angenommen", return_value=None):
            self.assertEqual(grobplan.fragen_offen_nach_ja(self.con, self.pid), [])


class Seite(Rundgang):
    def daten(self):
        kern.agent_neu(self.con, self.pid, "CC1")
        for ziel in (grobplan, planer):
            p = mock.patch.object(ziel, "STARTER", lambda *a, **k: 4711)
            p.start()
            self.addCleanup(p.stop)
        demo(self.con, self.pid, "grob1")
        grobplan.annehmen(self.con, self.pid, kern.ENTWICKLER, 1)

    def zeile(self):
        return self.tab.js("document.querySelector('.pjw-ast[data-schritt=grob] .pjw-schritt').textContent")

    def grob_auf(self):
        if not self.tab.js("document.querySelector('.pjw-ast[data-schritt=grob]').classList.contains('auf')"):
            self.tab.js("document.querySelector('.pjw-ast[data-schritt=grob] .pjw-schritt').click(); true")
        self.warten("document.querySelector('.pjw-ast[data-schritt=grob].auf .pjw-ms-frage')")

    def test_frage_nach_dem_ja_an_der_zeile_beantworten(self):
        knopf = "document.querySelector('.pjw-ms-frage .pjw-ms-option[data-option=A]')"
        for g in ("pc", "handy"):
            with self.subTest(g=g):
                self.groesse(g)
                self.oeffnen("projektweg", "document.querySelector('.pjw-baum')")
                self.assertIn("●", self.zeile())
                self.assertIn(self.tab.js("t('pjw_wartet_dich')"), self.zeile())          # am Grobplan, auch zugeklappt
                self.grob_auf()
                self.assertFalse(self.tab.js(f"{knopf}.disabled"), g)                         # anklickbar auch nach dem Ja
        self.tab.js(f"{knopf}.click(); true")
        self.warten("!document.querySelector('.pjw-ms-frage .pjw-ms-option')", 15)            # beantwortet: die Antwort steht da
        self.assertEqual(grobplan.fragen_offen_nach_ja(self.con, self.pid), [])
        self.oeffnen("projektweg", "document.querySelector('.pjw-baum')")
        self.assertIn("✓", self.zeile())
        self.assertNotIn(self.tab.js("t('pjw_wartet_dich')"), self.zeile())


    def test_beantwortet_abgesetzt_mit_datum_aendern_warnt(self):
        fid = self.con.execute("SELECT id FROM frage WHERE projekt_id = ? AND kurz LIKE 'Grobplan Fassung 1: %'", (self.pid,)).fetchone()[0]
        kern.frage_antworten(self.con, self.pid, fid, "option", "A", "workbench")
        self.groesse("pc")
        self.oeffnen("projektweg", "document.querySelector('.pjw-baum')")
        self.assertIn("✓", self.zeile())
        self.grob_auf_beantwortet()
        frage = "document.querySelector('.pjw-ms-frage.beantwortet')"
        self.assertIn(self.tab.js("t('pjw_ms_antwort', { o: 'A', x: '' })").strip(" ·"), self.tab.js(f"{frage}.textContent"))
        self.assertIn(self.tab.js("t('pjw_ms_beantwortet_am', { x: '' })").strip(), self.tab.js(f"{frage}.textContent"))
        self.assertFalse(self.tab.js(f"!!{frage}.querySelector('.pjw-ms-option')"))         # beantwortet: keine Knöpfe, nur „ändern“
        self.tab.js(f"{frage}.querySelector('.pjw-ms-frage-aendern').click(); true")
        self.warten("document.querySelector('.pjw-ms-frage.beantwortet .pjw-ms-frage-warn')")
        self.assertIn(self.tab.js("t('pjw_ms_frage_warn_ja')"), self.tab.js("document.querySelector('.pjw-ms-frage-warn').textContent"))
        self.assertTrue(self.tab.js("document.querySelector('.pjw-ms-frage.beantwortet .pjw-ms-option[data-option=A]').disabled"))   # die jetzige
        self.assertFalse(self.tab.js("document.querySelector('.pjw-ms-frage.beantwortet .pjw-ms-option[data-option=B]').disabled"))

    def grob_auf_beantwortet(self):
        if not self.tab.js("document.querySelector('.pjw-ast[data-schritt=grob]').classList.contains('auf')"):
            self.tab.js("document.querySelector('.pjw-ast[data-schritt=grob] .pjw-schritt').click(); true")
        self.warten("document.querySelector('.pjw-ast[data-schritt=grob].auf .pjw-ms-frage.beantwortet')")


if __name__ == "__main__":
    unittest.main()
