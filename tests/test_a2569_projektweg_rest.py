"""A2569 (Rest aus A2513, P1441; TL #42036): (6) TL #41374 – die Feinplanung zeigte „Plan Mn freigeben und starten“, obwohl der
Meilenstein selbst (grob) noch nicht frei war → Fehler beim Klick. Soll: ein Knopf gibt Meilenstein und Plan frei und startet.
(7) TL #41367 – „Meilenstein verwerfen“ an der Zeile (nur der Mensch, mit Grund; die offenen Pakete gehen ohne Meilenstein weiter oder
mit). (9) TH179 F5 Projektweg 6 – die offene Feinplanung zeigt nur, was wartet, nicht alle laufenden Meilensteine (Bild D3244: M12–M26
„läuft“ in der Feinplanung).
Der Zustand von SweepIt3D als Attrappe (wie A2513): M1 läuft, M2 und M3 haben Pakete und warten auf das Ja zum Plan."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import unittest
from unittest import mock

from amw import db, feinplanung, grobplan, kern, planer, planung, projektweg_seite
from tests.rundgang import Rundgang
from tests.test_projektweg_seite import Grund, demo


def sweepit(con, pid):
    """SweepIt3D am 06.12. nachgestellt: M1 läuft, M2 und M3 mit Paketen, ihr Plan wartet auf dich. Rückgabe {"M1": bogen, …}."""
    demo(con, pid, "fein")
    ms = {f"M{r['nr']}": r["id"] for r in con.execute("SELECT id, nr FROM bogen WHERE projekt_id = ? AND status != 'verworfen'", (pid,))}
    feinplanung.plan_starten(con, pid, kern.ENTWICKLER, ms["M1"])
    for m, titel in (("M2", "Bewohner mit Bedürfnissen"), ("M3", "Gegenstände ins Aquarium stellen")):
        for i in (1, 2):
            planung.schritt_setzen(con, pid, "TL", titel=f"{titel} {i}", bogen_id=ms[m], groesse="S", art="oberflaeche", agent="CC1")
    return ms


def ohne_grob_ja(con, pid):
    """M9: geplant, mit Plan (zwei Pakete), aber der Meilenstein selbst ist nicht freigegeben – wie M27 in TL #41374."""
    with db.schreiben(con):
        b = db.einfuegen(con, "bogen", projekt_id=pid, nr=9, titel="Nachgereicht", status="geplant", angelegt_von="TL", angelegt_utc=db.jetzt())
    for i in (1, 2):
        planung.schritt_setzen(con, pid, "TL", titel=f"Nachgereicht {i}", bogen_id=b, groesse="S", art="oberflaeche", agent="CC1")
    return b


def offene(con, bid):
    return [r[0] for r in con.execute("SELECT id FROM aufgabe WHERE bogen_id = ? AND status NOT IN ('fertig', 'verworfen') ORDER BY id", (bid,))]


class Daten(Grund):
    def setUp(self):
        super().setUp()
        self.ms = sweepit(self.con, self.pid)

    def fein(self, bid):
        return next(m for m in self.daten()["fein"]["meilensteine"] if m["bogen"] == bid)

    def status(self, bid):
        return self.con.execute("SELECT status FROM bogen WHERE id = ?", (bid,)).fetchone()[0]

    def test_6_feinplan_kennt_ob_der_meilenstein_frei_ist(self):
        m9 = ohne_grob_ja(self.con, self.pid)
        self.assertIs(self.fein(m9)["ms_frei"], False)                                 # die Seite zeigt dann den Knopf „M9 und Plan …“

    def test_7_verwerfen_ohne_meilenstein_weiter(self):
        pakete = offene(self.con, self.ms["M2"])
        self.assertEqual(len(pakete), 2)
        r = projektweg_seite.meilenstein_verwerfen(self.con, self.pid, kern.ENTWICKLER, self.ms["M2"], "  überholt durch TH188  ", "ohne")
        self.assertEqual((r["meilenstein"], r["pakete"], r["wie"]), ("M2", [f"A{a}" for a in pakete], "ohne"))
        self.assertEqual(self.status(self.ms["M2"]), "verworfen")
        for a in pakete:                                                                # offen, ohne Meilenstein
            z = self.con.execute("SELECT status, bogen_id FROM aufgabe WHERE id = ?", (a,)).fetchone()
            self.assertEqual((z["bogen_id"], z["status"] in ("fertig", "verworfen")), (None, False))
        g = self.con.execute("SELECT von, text FROM plan_ereignis WHERE bogen_id = ? AND art = 'bogen_verworfen'", (self.ms["M2"],)).fetchone()
        self.assertEqual((g["von"], g["text"]), (kern.ENTWICKLER, "überholt durch TH188"))
        self.assertNotIn(self.ms["M2"], [m["bogen"] for m in self.daten()["fein"]["meilensteine"]])

    def test_7_verwerfen_mit_den_paketen(self):
        pakete = offene(self.con, self.ms["M3"])
        projektweg_seite.meilenstein_verwerfen(self.con, self.pid, kern.ENTWICKLER, self.ms["M3"], "nicht mehr gebraucht", "mit")
        self.assertEqual(self.status(self.ms["M3"]), "verworfen")
        st = [self.con.execute("SELECT status FROM aufgabe WHERE id = ?", (a,)).fetchone()[0] for a in pakete]
        self.assertEqual(st, ["verworfen", "verworfen"])

    def test_7_nur_der_mensch_mit_grund_nur_offene_meilensteine(self):
        for von, grund, wie in (("TL", "Grund", "ohne"), (kern.ENTWICKLER, " ", "ohne"), (kern.ENTWICKLER, "Grund", "weg")):
            with self.subTest(von=von, grund=grund, wie=wie), self.assertRaises(kern.AmwFehler):
                projektweg_seite.meilenstein_verwerfen(self.con, self.pid, von, self.ms["M2"], grund, wie)
        self.assertEqual(self.status(self.ms["M2"]), "geplant")
        projektweg_seite.meilenstein_verwerfen(self.con, self.pid, kern.ENTWICKLER, self.ms["M2"], "weg", "ohne")
        with self.assertRaises(kern.AmwFehler):                                         # schon verworfen
            projektweg_seite.meilenstein_verwerfen(self.con, self.pid, kern.ENTWICKLER, self.ms["M2"], "noch mal", "ohne")

    def test_7_mit_verwerfen_nicht_bei_laufendem_paket(self):
        a = offene(self.con, self.ms["M1"])[0]
        with db.schreiben(self.con):
            self.con.execute("UPDATE aufgabe SET status = 'laeuft' WHERE id = ?", (a,))
        with self.assertRaises(kern.AmwFehler) as f:
            projektweg_seite.meilenstein_verwerfen(self.con, self.pid, kern.ENTWICKLER, self.ms["M1"], "Grund", "mit")
        self.assertIn(f"A{a}", str(f.exception))
        self.assertEqual(self.status(self.ms["M1"]), "aktiv")                            # nichts halb getan
        self.assertEqual(len(offene(self.con, self.ms["M1"])), 5)


BAUM = ".pjw-baum"
FEIN = "[...document.querySelectorAll('.pjw-ast[data-schritt=fein] .pjw-fein-ms')].map(z => z.dataset.bogen * 1)"


class Seite(Rundgang):
    def daten(self):
        kern.agent_neu(self.con, self.pid, "CC1")
        for ziel in (grobplan, planer):
            p = mock.patch.object(ziel, "STARTER", lambda *a, **k: 4711)
            p.start()
            self.addCleanup(p.stop)
        self.ms = sweepit(self.con, self.pid)

    def fein_auf(self, bid=None):
        self.oeffnen("projektweg", f"document.querySelector('{BAUM}') && zustand.start")
        if not self.tab.js("document.querySelector('.pjw-ast[data-schritt=fein]').classList.contains('auf')"):
            self.tab.js("document.querySelector('.pjw-ast[data-schritt=fein] .pjw-schritt').click(); true")
        self.warten("document.querySelector('.pjw-ast[data-schritt=fein].auf .pjw-fein-liste')")
        if bid and not self.tab.js(f"!!document.querySelector('.pjw-fein-ms.auf[data-bogen=\"{bid}\"]')"):
            self.tab.js(f"document.querySelector('.pjw-fein-ms[data-bogen=\"{bid}\"] .pjw-fein-kopf').click(); true")
            self.warten(f"document.querySelector('.pjw-fein-ms.auf[data-bogen=\"{bid}\"]')")

    def test_9_feinplanung_nur_was_wartet(self):
        for g in ("pc", "handy"):
            with self.subTest(g=g):
                self.groesse(g)
                self.fein_auf()
                self.assertEqual(sorted(self.tab.js(FEIN)), sorted([self.ms["M2"], self.ms["M3"]]), g)   # M1 läuft – steht unter Umsetzung
                self.assertFalse(self.tab.js("document.documentElement.scrollWidth > document.documentElement.clientWidth"), g)

    def test_6_ein_knopf_gibt_meilenstein_und_plan_frei(self):
        m9 = ohne_grob_ja(self.con, self.pid)
        self.groesse("pc")
        self.fein_auf(m9)
        zeile = f"document.querySelector('.pjw-fein-ms.auf[data-bogen=\"{m9}\"]')"
        text = self.tab.js(f"t('pjw_ms_plan_starten', {{ n: 9 }})")
        self.assertIn(text, self.tab.js(f"{zeile}.textContent"))
        self.assertNotIn(self.tab.js("t('pjw_plan_starten', { n: 9 })"), self.tab.js(f"{zeile}.textContent"))
        self.tab.js(f"[...{zeile}.querySelectorAll('.pjw-handlungen .knopf.haupt')].find(k => k.textContent === {text!r}).click(); true")
        self.warten(f"!document.querySelector('.pjw-fein-ms[data-bogen=\"{m9}\"]')", 15)   # läuft – steht jetzt unter Umsetzung
        self.assertEqual(self.con.execute("SELECT status FROM bogen WHERE id = ?", (m9,)).fetchone()[0], "aktiv")

    def test_7_verwerfen_an_der_zeile(self):
        for g in ("pc", "handy"):
            with self.subTest(g=g):
                self.groesse(g)
                self.fein_auf(self.ms["M2"])
                zeile = f"document.querySelector('.pjw-fein-ms.auf[data-bogen=\"{self.ms['M2']}\"]')"
                self.tab.js(f"{zeile}.querySelector('.pjw-ms-verwerfen-auf').click(); true")
                self.warten("document.querySelector('.pjw-ms-verwerfen.offen textarea')")
                for a in offene(self.con, self.ms["M2"]):                                  # die offenen Pakete stehen da
                    self.assertIn(f"A{a}", self.tab.js("document.querySelector('.pjw-vw-pakete').textContent"))
                self.assertTrue(self.tab.js("document.querySelector('.pjw-vw-wahl input[value=ohne]').checked"))
                self.assertFalse(self.tab.js("document.documentElement.scrollWidth > document.documentElement.clientWidth"), g)
        pakete = offene(self.con, self.ms["M2"])
        self.tab.js("document.querySelector('.pjw-ms-verwerfen.offen textarea').value = 'überholt'; true")
        self.tab.js("document.querySelector('.pjw-ms-verwerfen.offen .knopf:not(.still)').click(); true")
        self.assertIn("M2", self.rueckfrage(True))
        self.warten(f"!document.querySelector('.pjw-fein-ms[data-bogen=\"{self.ms['M2']}\"]')", 15)
        self.assertEqual(self.con.execute("SELECT status FROM bogen WHERE id = ?", (self.ms["M2"],)).fetchone()[0], "verworfen")
        self.assertEqual([self.con.execute("SELECT bogen_id FROM aufgabe WHERE id = ?", (a,)).fetchone()[0] for a in pakete], [None, None])


if __name__ == "__main__":
    unittest.main()
