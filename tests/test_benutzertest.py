"""A2958: Benutzer-Test – Anleitung je Punkt für den Prüfpunkt aus den Paketen davor (abgeleitet beim Lesen)."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import io
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest import mock

from amw import benutzertest as bt
from amw import cli, db, kern
from amw import haltepunkte as hp


class Grund(unittest.TestCase):
    def setUp(self):
        self.ordner = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.ordner.cleanup)
        pfad = os.path.join(self.ordner.name, "t.db")
        db.anlegen(pfad).close()
        self.con = db.verbinde(pfad)
        self.addCleanup(self.con.close)
        with db.schreiben(self.con):
            self.pid = db.einfuegen(self.con, "projekt", name="P", angelegt_utc=db.jetzt())
        self.a = {}
        for n in ("a", "b", "c", "d", "e"):
            self.a[n] = self.paket(f"Titel {n}")
        a = self.a
        self.plan = [{"zeile": 1, "pakete": [a["a"], a["b"]]}, {"zeile": 2, "pakete": [a["c"], a["d"]]},
                     {"zeile": 3, "pakete": [a["e"]]}]

    def paket(self, titel, hinweis=None):
        with db.schreiben(self.con):
            return db.einfuegen(self.con, "aufgabe", projekt_id=self.pid, titel=titel, hinweis=hinweis, angelegt_von="lead",
                                angelegt_utc=db.jetzt())

    def fertig(self, aid, zeit):
        with db.schreiben(self.con):
            self.con.execute("UPDATE aufgabe SET status = 'fertig', beleg = 'Test', fertig_utc = ? WHERE id = ?", (zeit, aid))

    def zeit(self, eid, zeit):
        with db.schreiben(self.con):
            self.con.execute("UPDATE plan_ereignis SET zeit_utc = ? WHERE id = ?", (zeit, eid))

    def setzen(self, nach, zeit, art="pruefpunkt"):
        with db.schreiben(self.con):
            hid = hp.setzen(self.con, self.pid, self.plan, nach, art, "mensch")["id"]
        self.zeit(hid, zeit)
        return hid

    def weiter(self, hid, zeit):
        with db.schreiben(self.con):
            eid = hp.weiter(self.con, self.pid, hid, "mensch", "mensch")
        self.zeit(eid, zeit)

    def anleitung(self, hid):
        return bt.anleitung(self.con, self.pid, hid, plan=self.plan)


class Pakete(Grund):
    def test_erreichter_pruefpunkt_zeigt_seit_dem_vorigen_weiter_fertige(self):
        a = self.a
        h1 = self.setzen({"paket": a["b"]}, "2026-12-01T08:00:00Z")
        h2 = self.setzen({"paket": a["d"]}, "2026-12-01T08:00:01Z")
        self.fertig(a["a"], "2026-12-02T10:00:00Z")
        self.fertig(a["b"], "2026-12-02T11:00:00Z")
        self.weiter(h1, "2026-12-03T09:00:00Z")                      # voriger Benutzer-Test
        self.fertig(a["d"], "2026-12-04T10:00:00Z")
        self.fertig(a["c"], "2026-12-05T10:00:00Z")
        punkte = self.anleitung(h2)
        self.assertEqual([p["aid"] for p in punkte], [a["d"], a["c"]])   # nach fertig_utc, nicht nach dem Weg
        self.assertTrue(all(p["fertig"] for p in punkte))
        self.assertEqual(hp.zustaende(self.plan, hp.lesen(self.con, self.pid), {a["a"], a["b"], a["c"], a["d"]})[1]["zustand"],
                         hp.ERREICHT)

    def test_ohne_vorigen_grenze_ist_das_setzen(self):
        a = self.a
        self.fertig(a["a"], "2026-12-01T07:00:00Z")                  # vor dem Setzen fertig: nicht dabei
        h = self.setzen({"paket": a["c"]}, "2026-12-01T08:00:00Z")
        self.fertig(a["b"], "2026-12-02T10:00:00Z")
        self.assertEqual([p["aid"] for p in self.anleitung(h)], [a["b"], a["c"]])   # fertige, dann offene bis zum Punkt

    def test_offene_aus_dem_weg_bis_zum_punkt(self):
        a = self.a
        h = self.setzen({"zeile": 2}, "2026-12-01T08:00:00Z")
        self.fertig(a["c"], "2026-12-02T10:00:00Z")
        punkte = self.anleitung(h)
        self.assertEqual([p["aid"] for p in punkte], [a["c"], a["a"], a["b"], a["d"]])
        self.assertNotIn(a["e"], [p["aid"] for p in punkte])          # hinter dem Prüfpunkt
        self.assertEqual([p["fertig"] for p in punkte], [True, False, False, False])

    def test_am_ende_der_reihe_bis_wegende(self):
        a = self.a
        h1 = self.setzen({"paket": a["a"]}, "2026-12-01T08:00:00Z")
        h = self.setzen({"ende": True}, "2026-12-01T08:00:01Z")
        self.fertig(a["a"], "2026-12-02T10:00:00Z")
        self.weiter(h1, "2026-12-02T11:00:00Z")
        self.fertig(a["e"], "2026-12-03T10:00:00Z")
        self.assertEqual([p["aid"] for p in self.anleitung(h)], [a["e"], a["b"], a["c"], a["d"]])

    def test_andere_haltepunkte_sind_keine_grenze(self):
        a = self.a
        h = self.setzen({"paket": a["c"]}, "2026-12-01T08:00:00Z")
        s = self.setzen({"paket": a["a"]}, "2026-12-01T08:00:01Z", art="stopp")
        self.fertig(a["a"], "2026-12-02T10:00:00Z")
        self.weiter(s, "2026-12-02T11:00:00Z")                        # weiter zu einem Stopp: kein Benutzer-Test
        self.fertig(a["b"], "2026-12-02T12:00:00Z")
        self.assertEqual([p["aid"] for p in self.anleitung(h)][:2], [a["a"], a["b"]])

    def test_gelaufener_pruefpunkt_bleibt_wie_er_war(self):
        a = self.a
        h1 = self.setzen({"paket": a["b"]}, "2026-12-01T08:00:00Z")
        h2 = self.setzen({"paket": a["d"]}, "2026-12-01T08:00:01Z")
        for n, t in (("a", "02"), ("b", "03")):
            self.fertig(a[n], f"2026-12-{t}T10:00:00Z")
        self.weiter(h1, "2026-12-04T09:00:00Z")
        for n, t in (("c", "05"), ("d", "06")):
            self.fertig(a[n], f"2026-12-{t}T10:00:00Z")
        self.weiter(h2, "2026-12-07T09:00:00Z")
        self.fertig(a["e"], "2026-12-08T10:00:00Z")                   # nach dem weiter zu h1: nicht mehr in dessen Anleitung
        self.assertEqual([p["aid"] for p in self.anleitung(h1)], [a["a"], a["b"]])
        self.assertEqual([p["aid"] for p in self.anleitung(h2)], [a["c"], a["d"]])

    def test_nur_pruefpunkte(self):
        s = self.setzen({"paket": self.a["a"]}, "2026-12-01T08:00:00Z", art="stopp")
        with self.assertRaises(bt.BenutzertestFehler):
            self.anleitung(s)


class Punkt(Grund):
    def dokument(self, aid, titel, art, status="aktuell", bezug_art="aufgabe"):
        with db.schreiben(self.con):
            return db.einfuegen(self.con, "dokument", projekt_id=self.pid, titel=titel, art=art, bezug_art=bezug_art,
                                bezug_id=aid, status=status, angelegt_von="lead", angelegt_utc=db.jetzt())

    def test_was_hinweis_sonst_titel(self):
        mit = self.paket("Interner Titel", hinweis="Die Liste lässt sich jetzt sortieren.")
        self.plan[0]["pakete"].append(mit)
        h = self.setzen({"zeile": 1}, "2026-12-01T08:00:00Z")
        punkte = {p["aid"]: p for p in self.anleitung(h)}
        self.assertEqual(punkte[mit]["was"], "Die Liste lässt sich jetzt sortieren.")
        self.assertEqual(punkte[self.a["a"]]["was"], "Titel a")

    def test_wo_bild_und_mockup_als_d_nummer(self):
        a = self.a["a"]
        m = self.dokument(a, "Mockup Liste", "mockup")
        b = self.dokument(a, "Bildschirm", "bild")
        self.dokument(a, "Bericht", "bericht")                         # keine Bild-/Mockup-Art
        self.dokument(a, "Alt", "bild", status="archiviert")
        self.dokument(a, "Am Bogen", "bild", bezug_art="bogen")
        h = self.setzen({"zeile": 1}, "2026-12-01T08:00:00Z")
        punkte = {p["aid"]: p for p in self.anleitung(h)}
        self.assertEqual([d["text"] for d in punkte[a]["wo"]], [f"D{m} Mockup Liste", f"D{b} Bildschirm"])
        self.assertEqual(punkte[self.a["b"]]["wo"], [])                # ohne Dokumente entfällt Wo
        z = bt.zeilen(self.anleitung(h))
        self.assertIn(f"A{a}: Titel a", z)
        self.assertIn(f"  Wo: D{m} Mockup Liste; D{b} Bildschirm", z)
        self.assertEqual(sum(1 for x in z if x.startswith("  Wo:")), 1)

    def test_gesetzter_klickweg_im_punkt_leerer_entfaellt(self):
        """A3026 (TH200 H5): der Klickweg steht im Feld aufgabe.klickweg – gesetzt erscheint er im Punkt, leer entfällt er."""
        a, b = self.a["a"], self.a["b"]
        bt.klickweg_setzen(self.con, self.pid, kern.ENTWICKLER, a, "  Ablauf › Zeile 1 ›  Haltepunkt ")
        h = self.setzen({"zeile": 1}, "2026-12-01T08:00:00Z")
        punkte = {p["aid"]: p for p in self.anleitung(h)}
        self.assertEqual(punkte[a]["klickweg"], "Ablauf › Zeile 1 › Haltepunkt")
        self.assertIsNone(punkte[b]["klickweg"])
        z = bt.zeilen(self.anleitung(h))
        self.assertIn("  Klickweg: Ablauf › Zeile 1 › Haltepunkt", z)
        self.assertEqual(sum(1 for x in z if x.startswith("  Klickweg:")), 1)
        self.assertEqual(bt.KLICKWEG_FELD, "klickweg")

    def test_klickweg_setzen_wer_laenge_leeren(self):
        a = self.a["a"]
        kern.agent_neu(self.con, self.pid, "CC1")
        kern.agent_neu(self.con, self.pid, "CC2")
        with db.schreiben(self.con):
            self.con.execute("UPDATE aufgabe SET agent = 'CC1' WHERE id = ?", (a,))
        with self.assertRaisesRegex(kern.AmwFehler, "Bearbeiter"):
            bt.klickweg_setzen(self.con, self.pid, "CC2", a, "Menü › Liste")              # ein anderer Agent nicht
        with self.assertRaisesRegex(kern.AmwFehler, str(bt.KLICKWEG_LAENGE)):
            bt.klickweg_setzen(self.con, self.pid, "CC1", a, "x" * (bt.KLICKWEG_LAENGE + 1))
        with self.assertRaisesRegex(kern.AmwFehler, "A99999"):
            bt.klickweg_setzen(self.con, self.pid, "CC1", 99999, "Menü")
        bt.klickweg_setzen(self.con, self.pid, "CC1", a, "Menü › Liste")                    # der Bearbeiter beim Abliefern
        self.assertEqual(self.feld(a), "Menü › Liste")
        bt.klickweg_setzen(self.con, self.pid, "CC1", a, "")                                # leer: entfällt wieder
        self.assertIsNone(self.feld(a))

    def test_cli_klickweg(self):
        a = self.a["a"]
        kern.agent_neu(self.con, self.pid, "CC1")
        with db.schreiben(self.con):
            self.con.execute("UPDATE aufgabe SET agent = 'CC1' WHERE id = ?", (a,))
        aus, fehler = io.StringIO(), io.StringIO()
        with mock.patch.dict(os.environ, {"AMW_DB": os.path.join(self.ordner.name, "t.db")}), redirect_stdout(aus), redirect_stderr(fehler):
            rc = cli.main(["aufgabe", "klickweg", f"A{a}", "--text", "Projektweg › Schritt 5", "--von", "CC1", "--projekt", "P"])
        self.assertEqual(rc, 0, aus.getvalue() + fehler.getvalue())
        self.assertEqual(self.feld(a), "Projektweg › Schritt 5")
        self.assertIn(f"A{a}", aus.getvalue())

    def feld(self, aid):
        return self.con.execute("SELECT klickweg FROM aufgabe WHERE id = ?", (aid,)).fetchone()[0]

if __name__ == "__main__":
    unittest.main()
