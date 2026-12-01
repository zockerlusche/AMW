"""A2338 (TH177 F6 P4b-1, D2429): Nummern je Projekt – in Projekten mit nummern=je_projekt verstehen die Befehle A1, TH1, F1, B1, D1
als erste Zeile dieses Projekts; bestehende Projekte (AMW) unverändert: A2280 bleibt die interne Nummer 2280."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import argparse
import contextlib
import io
import json
import os
import tempfile
import unittest
from unittest import mock

from amw import cli, db, kern, nummern, themen


class Grund(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        u = mock.patch.dict(os.environ, {"AMW_DB": os.path.join(self.tmp.name, "amw.db")})
        u.start()
        self.addCleanup(u.stop)
        self.con = db.anlegen()
        self.addCleanup(self.con.close)
        with db.schreiben(self.con):
            self.amw = db.einfuegen(self.con, "projekt", name="AMW", angelegt_utc=db.jetzt())
            self.neu = db.einfuegen(self.con, "projekt", name="Sweep", angelegt_utc=db.jetzt(), einstellungen=json.dumps({"nummern": "je_projekt"}))
        for pid in (self.amw, self.neu):
            kern.agent_neu(self.con, pid, "TL", rolle="lead")
        self.a = {self.amw: [], self.neu: []}
        for i, pid in enumerate((self.amw, self.neu, self.amw, self.neu, self.neu)):    # gemischt: ids wechseln zwischen Projekten
            self.a[pid].append(kern.aufgabe_neu(self.con, pid, "TL", f"Paket {i}"))
        self.th = {pid: [] for pid in (self.amw, self.neu)}
        for i, pid in enumerate((self.neu, self.amw, self.neu)):
            with db.schreiben(self.con):
                self.th[pid].append(db.einfuegen(self.con, "thema", projekt_id=pid, name=f"Thema {i}", angelegt_von="TL", angelegt_utc=db.jetzt()))


class Einstellung(Grund):
    def test_nur_projekte_mit_je_projekt(self):
        self.assertEqual(json.loads(kern.neue_projekt_einstellungen())["nummern"], "je_projekt")   # A2350 (Lead F5423 A): mit der Anzeige
        self.assertTrue(nummern.je_projekt(self.con, self.neu))
        self.assertFalse(nummern.je_projekt(self.con, self.amw))

    def test_bestehendes_projekt_laesst_sich_nicht_umstellen(self):
        for pid, wert in ((self.amw, "je_projekt"), (self.neu, "intern")):
            with self.assertRaisesRegex(kern.AmwFehler, "beim Anlegen"):
                kern.projekt_einstellen(self.con, pid, kern.ENTWICKLER, nummern=wert)
        kern.projekt_einstellen(self.con, self.neu, kern.ENTWICKLER, nummern="je_projekt")         # gleicher Wert: nichts passiert


class Aufloesen(Grund):
    def test_a1_ist_die_erste_zeile_des_projekts(self):
        self.assertEqual([nummern.zu_id(self.con, self.neu, "A", n) for n in (1, 2, 3)], self.a[self.neu])
        self.assertEqual([nummern.nr(self.con, self.neu, "A", i) for i in self.a[self.neu]], [1, 2, 3])
        self.assertIsNone(nummern.nr(self.con, self.neu, "A", self.a[self.amw][0]))           # gehört nicht dazu
        for n in (0, 4):
            with self.assertRaisesRegex(kern.AmwFehler, f"A{n} gibt es in diesem Projekt nicht"):
                nummern.zu_id(self.con, self.neu, "A", n)

    def test_amw_unveraendert(self):
        self.assertEqual(nummern.zu_id(self.con, self.amw, "A", 2280), 2280)
        self.assertEqual(nummern.nr(self.con, self.amw, "A", 2280), 2280)

    def test_typ(self):
        for text, art, zahl in (("A3", "A", 3), ("a3", "A", 3), ("TH1", "TH", 1), ("th12", "TH", 12), ("F2", "F", 2),
                                ("B1", "B", 1), ("D4", "D", 4)):
            v = nummern.typ(text)
            assert isinstance(v, nummern.Angabe), text
            self.assertEqual((v.art, v.zahl), (art, zahl), text)
        for text, zahl in (("57", 57), ("L12", 12), ("#16000", 16000), ("P5", 5)):       # L, P, # bleiben PC-weit
            self.assertEqual(nummern.typ(text), zahl)
        with self.assertRaises(argparse.ArgumentTypeError):
            nummern.typ("A-3")

    def test_namespace_mit_listen(self):
        a = argparse.Namespace(id=nummern.typ("A2"), ids=[nummern.typ("A1"), 77], aufgabe=nummern.typ("A3"), lauf=12)
        nummern.aufloesen(self.con, lambda: self.neu, a)
        self.assertEqual((a.id, a.ids, a.aufgabe, a.lauf), (self.a[self.neu][1], [self.a[self.neu][0], 77], self.a[self.neu][2], 12))
        b = argparse.Namespace(id=nummern.typ("A2280"))
        nummern.aufloesen(self.con, lambda: self.amw, b)
        self.assertEqual(b.id, 2280)

    def test_projekt_erst_bei_bedarf(self):
        a = argparse.Namespace(id=57)
        nummern.aufloesen(self.con, lambda: self.fail("Projekt ohne Angabe gesucht"), a)
        self.assertEqual(a.id, 57)

    def test_themen_th1(self):
        self.assertEqual(themen.finden(self.con, self.neu, "TH1")["id"], self.th[self.neu][0])
        self.assertEqual(themen.finden(self.con, self.neu, "th2")["id"], self.th[self.neu][1])
        self.assertEqual(themen.finden(self.con, self.amw, f"TH{self.th[self.amw][0]}")["id"], self.th[self.amw][0])
        self.assertEqual(themen.finden(self.con, self.neu, str(self.th[self.neu][1]))["id"], self.th[self.neu][1])   # nackt = intern


class Befehl(Grund):
    def zeige(self, projekt, nr):
        aus = io.StringIO()
        with contextlib.redirect_stdout(aus), contextlib.redirect_stderr(aus):
            rc = cli.main(["aufgabe", "zeige", nr, "--projekt", projekt, "--von", "TL"])
        return rc, aus.getvalue()

    def test_aufgabe_zeige_a1_im_neuen_projekt(self):
        rc, aus = self.zeige("Sweep", "A1")
        self.assertEqual(rc, 0, aus)
        self.assertIn("Paket 1", aus)                                                        # erste Aufgabe von Sweep
        rc, aus = self.zeige("AMW", f"A{self.a[self.amw][1]}")
        self.assertEqual(rc, 0, aus)
        self.assertIn("Paket 2", aus)                                                        # AMW: interne Nummer
        rc, aus = self.zeige("Sweep", "A9")
        self.assertNotEqual(rc, 0)
        self.assertIn("A9 gibt es in diesem Projekt nicht", aus)

    def test_alle_id_typen_nutzen_die_aufloesung(self):
        import inspect
        quelle = inspect.getsource(cli)
        self.assertNotIn("type=nummer)", quelle)
        self.assertNotIn("type=nummer,", quelle)
        self.assertIn("nummern.aufloesen(con, lambda: _projekt(con, a), a)", quelle)


if __name__ == "__main__":
    unittest.main()
