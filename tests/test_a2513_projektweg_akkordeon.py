"""A2513 (Nachtrag zu A2408, Marcel B3014; TL #41360): Befund am echten SweepIt3D in 1.231.0 – das Menü Projektweg zeigte „2“, aber keine
Schrittzeile zeigte wo; die Feinplanung hatte ✓, obwohl M2/M3 auf dich warteten; alle Schritte und Meilensteine ließen sich zugleich
aufklappen (endloses Scrollen); in der AMW fand Marcel A2433 (M26) nicht.
Soll: (1) nur ein Schritt offen, darin nur ein Meilenstein (Akkordeon); (2) öffnet auf dem, was auf dich wartet; (3) die Schrittzeile
zeigt „wartet auf dich (n)“, die Summe ist die Zahl am Menü; (4) ✓ nur, wenn der Schritt wirklich fertig ist; (5) Umsetzung zeigt ALLE
aktiven Meilensteine (zugeklappt mit offen/fertig), dazu Suche nach A-Nummer (springt zum Meilenstein und klappt ihn auf).
Der Zustand von SweepIt3D als Attrappe: M1 läuft, M2 und M3 haben Pakete und warten auf das Ja zum Plan."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import unittest
from unittest import mock

from amw import db, feinplanung, grobplan, kern, planer, planung, tore, workbench
from tests.rundgang import Rundgang
from tests.test_projektweg_seite import Grund, demo

SCHRITTE = ["konzept", "grob", "fein", "umsetzung", "abschluss"]


def sweepit(con, pid):
    """SweepIt3D am 06.12. 11:53 nachgestellt: M1 läuft, M2 und M3 mit Paketen, ihr Plan wartet auf dich. Rückgabe {"M1": bogen, …}."""
    demo(con, pid, "fein")
    ms = {f"M{r['nr']}": r["id"] for r in con.execute("SELECT id, nr FROM bogen WHERE projekt_id = ? AND status != 'verworfen'", (pid,))}
    feinplanung.plan_starten(con, pid, kern.ENTWICKLER, ms["M1"])
    for m, titel in (("M2", "Bewohner mit Bedürfnissen"), ("M3", "Gegenstände ins Aquarium stellen")):
        for i in (1, 2):
            planung.schritt_setzen(con, pid, "TL", titel=f"{titel} {i}", bogen_id=ms[m], groesse="S", art="oberflaeche", agent="CC1")
    return ms


class Daten(Grund):
    def setUp(self):
        super().setUp()
        self.ms = sweepit(self.con, self.pid)

    def schritt(self, d, s):
        return next(x for x in d["schritte"] if x["schritt"] == s)

    def test_4_feinplanung_kein_haken_solange_plaene_warten(self):
        d = self.daten()
        self.assertTrue(next(t for t in tore.stand(self.con, self.pid)["tore"] if t["tor"] == "feinplanung")["zu"])   # das Tor bleibt (Umsetzung läuft)
        f = self.schritt(d, "fein")
        self.assertEqual((f["zustand"], f["zeichen"]), ("dran", "●"), f)          # vorher ✓, obwohl M2/M3 warten
        self.assertTrue(f["bei_dir"])
        self.assertEqual(self.schritt(d, "umsetzung")["zeichen"], "●")

    def test_4_feinplanung_haken_wenn_kein_meilenstein_mehr_geplant(self):
        with db.schreiben(self.con):
            self.con.execute("UPDATE bogen SET status = 'aktiv' WHERE id IN (?, ?)", (self.ms["M2"], self.ms["M3"]))
        self.assertEqual(self.schritt(self.daten(), "fein")["zeichen"], "✓")

    def test_3_wartet_auf_dich_je_schritt_summe_gleich_menue(self):
        s = workbench.daten_start(self.con, self.pid)
        je = s["pw_dich"]
        self.assertGreater(s["zaehler"]["projektweg"], 0)
        self.assertEqual(sum(je.values()), s["zaehler"]["projektweg"], je)
        self.assertGreaterEqual(je.get("fein", 0), 2, je)                          # M2 und M3: ihr Plan wartet auf dich
        self.assertTrue(set(je) <= set(SCHRITTE), je)

    def test_3_jedes_ding_in_seinem_schritt_und_einmal(self):
        wartet = {"spezifikationen": [{"bogen_id": 9, "teil": "entwurf"}], "plaene": [{"id": 7}], "eigene": [{"id": 7}, {"id": 8, "einstufung": "geparkt"}]}
        fd = {"eintraege": [{"art": "grob", "id": "M1"}, {"art": "plan", "id": "M2", "ziel": {"sicht": "projektweg"}},
                            {"art": "plan", "id": "A5", "ziel": {"sicht": "aufgabe"}}, {"art": "abnahme", "id": "M4"},
                            {"art": "aufgabe", "id": "A7"}, {"art": "pruefpunkt", "id": "PP1"}, {"art": "frage", "id": "F3"}]}
        dinge = workbench._projektweg_dinge(self.con, self.pid, wartet, [], fd)
        self.assertEqual(workbench._je_schritt(dinge), {"fein": 2, "umsetzung": 2, "grob": 1, "abschluss": 1})
        self.assertEqual(workbench._projektweg_zahl(self.con, self.pid, wartet, [], fd), 6)    # A7 als Plan, eigene Aufgabe und Eintrag: einmal

    def test_5_umsetzung_alle_aktiven_meilensteine_auch_ohne_pakete(self):
        with db.schreiben(self.con):
            hand = db.einfuegen(self.con, "bogen", projekt_id=self.pid, nr=9, titel="Von Hand angelegt", status="aktiv", angelegt_von="TL",
                                angelegt_utc=db.jetzt())
        u = self.daten()["umsetzung"]["meilensteine"]
        self.assertEqual([m["bogen"] for m in u], [self.ms["M1"], hand])
        m1 = u[0]
        self.assertEqual((m1["offen"], m1["fertig"], len(m1["pakete"])), (5, 0, 5))
        self.assertEqual((u[1]["pakete"], u[1]["offen"], u[1]["fertig"]), ([], 0, 0))


class Punkt8(Grund):
    """Punkt 8 (Marcel 14:46): SweepIt3D hat Grobplan Fassung 1 angenommen, 4 Fragen des Planers sind offen – sie warten auf dich
    (Menü und Schritt), kein ✓ solange offen, antworten geht an der Zeile auch nach dem Ja."""
    def setUp(self):
        super().setUp()
        demo(self.con, self.pid, "grob1")                                               # Fassung 1 mit einer Frage des Planers
        grobplan.annehmen(self.con, self.pid, kern.ENTWICKLER, 1)                          # Ja, ohne die Frage zu beantworten

    def grob(self):
        return next(x for x in self.daten()["schritte"] if x["schritt"] == "grob")

    def test_8_offene_frage_kein_haken_und_wartet_auf_dich(self):
        self.assertEqual((self.grob()["zeichen"], self.grob()["bei_dir"]), ("●", True))
        s = workbench.daten_start(self.con, self.pid)
        self.assertEqual(s["pw_dich"].get("grob"), 1, s["pw_dich"])
        self.assertEqual(sum(s["pw_dich"].values()), s["zaehler"]["projektweg"])
        grobplan.frage_antwort(self.con, self.pid, kern.ENTWICKLER, 1, 0, "A")              # beantwortet: ✓, nichts mehr in der Zahl
        self.assertEqual(self.grob()["zeichen"], "✓")
        self.assertNotIn("grob", workbench.daten_start(self.con, self.pid)["pw_dich"])


BAUM = ".pjw-baum"
AUF = "[...document.querySelectorAll('.pjw-baum > .pjw-ast.auf')].map(a => a.dataset.schritt)"


class Seite(Rundgang):
    def daten(self):
        kern.agent_neu(self.con, self.pid, "CC1")
        for ziel in (grobplan, planer):
            p = mock.patch.object(ziel, "STARTER", lambda *a, **k: 4711)
            p.start()
            self.addCleanup(p.stop)
        self.ms = sweepit(self.con, self.pid)

    def schrittzeile(self, s):
        return self.tab.js(f"document.querySelector('.pjw-ast[data-schritt={s}] .pjw-schritt').textContent")

    def test_2_3_oeffnet_auf_wartet_auf_dich_marker_summe_gleich_menue(self):
        for g in ("pc", "handy"):
            with self.subTest(g=g):
                self.groesse(g)
                self.oeffnen("projektweg", f"document.querySelector('{BAUM}') && zustand.start")
                self.assertEqual(self.tab.js(AUF), ["fein"], g)                                  # dort wartet etwas auf dich
                self.assertIn("●", self.schrittzeile("fein"))                                   # (4) kein ✓
                dich = self.tab.js("Object.fromEntries([...document.querySelectorAll('.pjw-ast')].map(a => [a.dataset.schritt,"
                                   " (a.querySelector('.pjw-dich')?.textContent.match(/\\((\\d+)\\)/) || [0, 0])[1] * 1]))")
                menue = self.tab.js("zustand.start.zaehler.projektweg")
                self.assertGreater(menue, 0)
                self.assertEqual(sum(dich.values()), menue, dich)
                self.assertIn(self.tab.js("t('pjw_wartet_dich_n', { n: 2 })").replace("2", ""), self.schrittzeile("fein").replace(str(dich["fein"]), ""))
                auf = self.tab.js("[...document.querySelectorAll('.pjw-ast[data-schritt=fein] .pjw-fein-ms.auf')].map(z => z.dataset.bogen * 1)")
                self.assertEqual(len(auf), 1)
                self.assertIn(auf[0], (self.ms["M2"], self.ms["M3"]))                           # der Meilenstein, der wartet
                self.assertFalse(self.tab.js("document.documentElement.scrollWidth > document.documentElement.clientWidth"), g)

    def test_2_ohne_zahl_oeffnet_der_schritt_bei_dir(self):
        """Bild mit echter Kopie (AMW, 14:39): Abschluss „bereit zur Abnahme · wartet auf dich“, aber nichts in der Menüzahl – dann öffnet
        der Schritt, der bei dir ist, nicht der erste, der dran ist."""
        self.groesse("pc")
        self.oeffnen("projektweg", f"document.querySelector('{BAUM}') && zustand.start")
        d = "{ dran: 'konzept', schritte: ['konzept', 'grob', 'fein', 'umsetzung', 'abschluss'].map(s => ({ schritt: s, bei_dir: s === 'abschluss' })) }"
        self.assertEqual(self.tab.js(f"(() => {{ zustand.start.pw_dich = {{}}; return pwStartNr({d}); }})()"), 4)
        self.assertEqual(self.tab.js(f"(() => {{ zustand.start.pw_dich = {{ grob: 1 }}; return pwStartNr({d}); }})()"), 1)   # gezählt geht vor
        self.assertEqual(self.tab.js(f"(() => {{ zustand.start.pw_dich = {{}}; const x = {d}; x.schritte[4].bei_dir = false; return pwStartNr(x); }})()"), 0)

    def test_1_nur_ein_schritt_offen(self):
        self.groesse("pc")
        self.oeffnen("projektweg", f"document.querySelector('{BAUM}')")
        self.tab.js("document.querySelector('.pjw-ast[data-schritt=konzept] .pjw-schritt').click(); true")
        self.warten("document.querySelector('.pjw-ast[data-schritt=konzept]').classList.contains('auf')")
        self.assertEqual(self.tab.js(AUF), ["konzept"])                                       # der andere ging zu
        self.tab.js("document.querySelector('.pjw-ast[data-schritt=konzept] .pjw-schritt').click(); true")
        self.warten("!document.querySelector('.pjw-baum > .pjw-ast.auf')")
        self.assertEqual(self.tab.js(AUF), [])

    def test_1_5_umsetzung_ein_meilenstein_offen_mit_offen_fertig(self):
        with db.schreiben(self.con):
            db.einfuegen(self.con, "bogen", projekt_id=self.pid, nr=9, titel="Von Hand angelegt", status="aktiv", angelegt_von="TL", angelegt_utc=db.jetzt())
        self.groesse("pc")
        self.oeffnen("projektweg", f"document.querySelector('{BAUM}')")
        self.tab.js("document.querySelector('.pjw-ast[data-schritt=umsetzung] .pjw-schritt').click(); true")
        self.warten("document.querySelectorAll('.pjw-ast[data-schritt=umsetzung] .pjw-ums').length === 2")
        zeilen = self.tab.js("[...document.querySelectorAll('.pjw-ums-kopf')].map(k => k.textContent)")
        self.assertIn("Von Hand angelegt", zeilen[0])                                         # auch ohne Pakete
        self.assertIn(self.tab.js("t('pjw_u_offen_fertig', { o: 5, f: 0 })"), zeilen[1])
        self.assertEqual(self.tab.js("document.querySelectorAll('.pjw-ums.auf').length"), 0)   # zwei laufen, keiner wartet: alle zu
        for i in (0, 1):
            self.tab.js(f"document.querySelectorAll('.pjw-ums-kopf')[{i}].click(); true")
            self.warten(f"document.querySelectorAll('.pjw-ums')[{i}].classList.contains('auf')")
            self.assertEqual(self.tab.js("document.querySelectorAll('.pjw-ums.auf').length"), 1)

    def test_5_suche_nach_a_nummer_springt_und_klappt_auf(self):
        a = self.con.execute("SELECT id FROM aufgabe WHERE bogen_id = ? ORDER BY id DESC LIMIT 1", (self.ms["M1"],)).fetchone()[0]
        with db.schreiben(self.con):
            db.einfuegen(self.con, "bogen", projekt_id=self.pid, nr=9, titel="Von Hand angelegt", status="aktiv", angelegt_von="TL", angelegt_utc=db.jetzt())
        for g in ("pc", "handy"):
            with self.subTest(g=g):
                self.groesse(g)
                self.oeffnen("projektweg", f"document.querySelector('{BAUM} .pjw-suche input')")
                self.tab.js(f"(f => {{ f.elements.a.value = 'A{a}'; f.requestSubmit(); }})(document.querySelector('.pjw-suche')); true")
                self.warten(f"document.querySelector('.pjw-paket.gesucht[data-paket=\"{a}\"]')")
                self.assertEqual(self.tab.js(AUF), ["umsetzung"], g)
                self.assertEqual(self.tab.js("[...document.querySelectorAll('.pjw-ums.auf')].map(z => z.dataset.bogen * 1)"), [self.ms["M1"]], g)
                self.tab.js("(f => { f.elements.a.value = '999999'; f.requestSubmit(); })(document.querySelector('.pjw-suche')); true")
                self.warten("document.querySelector('.toast')?.textContent.includes('A999999')")


class Punkt8Seite(Rundgang):
    def daten(self):
        kern.agent_neu(self.con, self.pid, "CC1")
        for ziel in (grobplan, planer):
            p = mock.patch.object(ziel, "STARTER", lambda *a, **k: 4711)
            p.start()
            self.addCleanup(p.stop)
        demo(self.con, self.pid, "grob1")
        grobplan.annehmen(self.con, self.pid, kern.ENTWICKLER, 1)

    def test_8_frage_nach_dem_ja_an_der_zeile_beantworten(self):
        for g in ("pc", "handy"):
            with self.subTest(g=g):
                self.groesse(g)
                self.oeffnen("projektweg", f"document.querySelector('{BAUM} .pjw-ms-frage') && zustand.start")
                self.assertEqual(self.tab.js(AUF), ["grob"], g)                               # die offene Frage wartet auf dich
                self.assertIn(self.tab.js("t('pjw_wartet_dich_n', { n: 1 })"), self.schrittzeile("grob"))
                self.assertIn("●", self.schrittzeile("grob"))
                knopf = "document.querySelector('.pjw-ms-frage .pjw-ms-option[data-option=A]')"
                self.assertFalse(self.tab.js(f"{knopf}.disabled"), g)                         # anklickbar auch nach dem Ja
        self.tab.js(f"{knopf}.click(); true")
        self.warten("!document.querySelector('.pjw-ms-frage .pjw-ms-option')", 15)            # beantwortet: die Antwort steht da
        self.oeffnen("projektweg", f"document.querySelector('{BAUM}') && zustand.start")
        self.assertIn("✓", self.schrittzeile("grob"))
        self.assertNotIn("wartet auf dich", self.schrittzeile("grob"))

    def schrittzeile(self, s):
        return self.tab.js(f"document.querySelector('.pjw-ast[data-schritt={s}] .pjw-schritt').textContent")


if __name__ == "__main__":
    unittest.main()
