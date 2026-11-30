"""A2348: ergänzende Tests für amw/nummern.py (A2338) – typ, zu_id, nr, aufloesen; der Code bleibt unverändert."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import argparse
import json
import os
import tempfile
import unittest
from unittest import mock

from amw import db, kern, nummern


class Typ(unittest.TestCase):
    def angabe(self, text, art, zahl):
        v = nummern.typ(text)
        if not isinstance(v, nummern.Angabe):                                          # so engt auch pyright ein
            self.fail(f"{text}: keine Angabe, sondern {v!r}")
        self.assertEqual((v.art, v.zahl), (art, zahl), text)
        self.assertEqual(repr(v), f"{art}{zahl}")

    def test_kuerzel_je_projekt_werden_angaben(self):
        for text, art, zahl in (("A3", "A", 3), ("a7", "A", 7), ("A2280", "A", 2280), (" A3 ", "A", 3),
                                ("TH1", "TH", 1), ("Th5", "TH", 5), ("tH9", "TH", 9),
                                ("F2", "F", 2), ("f12", "F", 12),
                                ("B1", "B", 1), ("b40", "B", 40),
                                ("D4", "D", 4), ("d0", "D", 0)):
            self.angabe(text, art, zahl)

    def test_pc_weite_nummern_bleiben_zahlen(self):
        for text, zahl in (("L12", 12), ("l3", 3), ("P5", 5), ("p77", 77), ("#16000", 16000), ("#1", 1)):
            v = nummern.typ(text)
            self.assertNotIsInstance(v, nummern.Angabe, text)
            self.assertEqual(v, zahl, text)

    def test_nackte_zahl_bleibt_intern(self):
        for text, zahl in (("57", 57), (" 57 ", 57), ("0", 0), ("2280", 2280)):
            v = nummern.typ(text)
            self.assertNotIsInstance(v, nummern.Angabe, text)
            self.assertEqual(v, zahl, text)
        self.assertEqual(nummern.typ(42), 42)                                          # auch keine Zeichenkette

    def test_unsinn(self):
        for text in ("", " ", "A", "TH", "#", "A-3", "A3x", "ABC3", "THX1", "##5", "A 3", "3A", "Unsinn", "1.5", "-4"):
            with self.assertRaises(argparse.ArgumentTypeError, msg=text):
                nummern.typ(text)


class Grund(unittest.TestCase):
    """Zwei Projekte, Zeilen gemischt angelegt: die ids wechseln zwischen den Projekten."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        u = mock.patch.dict(os.environ, {"AMW_DB": os.path.join(self.tmp.name, "amw.db")})
        u.start()
        self.addCleanup(u.stop)
        self.con = db.anlegen()
        self.addCleanup(self.con.close)
        with db.schreiben(self.con):
            self.alt = db.einfuegen(self.con, "projekt", name="Alt", angelegt_utc=db.jetzt())
            self.neu = db.einfuegen(self.con, "projekt", name="Neu", angelegt_utc=db.jetzt(),
                                    einstellungen=json.dumps({"nummern": "je_projekt"}))
        for pid in (self.alt, self.neu):
            kern.agent_neu(self.con, pid, "TL", rolle="lead")
        reihe = (self.neu, self.alt, self.alt, self.neu, self.alt, self.neu, self.neu)
        self.ids = {art: {self.alt: [], self.neu: []} for art in nummern.ARTEN}
        for i, pid in enumerate(reihe):
            self.ids["A"][pid].append(kern.aufgabe_neu(self.con, pid, "TL", f"Paket {i}"))
            with db.schreiben(self.con):
                jetzt = db.jetzt()
                self.ids["TH"][pid].append(db.einfuegen(self.con, "thema", projekt_id=pid, name=f"Thema {i}",
                                                        angelegt_von="TL", angelegt_utc=jetzt))
                self.ids["F"][pid].append(db.einfuegen(self.con, "frage", projekt_id=pid, an="tl", von="TL",
                                                       zeit_utc=jetzt, kurz=f"Frage {i}"))
                self.ids["B"][pid].append(db.einfuegen(self.con, "beschluss", projekt_id=pid, zeit_utc=jetzt,
                                                       stichwort=f"Stichwort {i}", regel="Regel", quelle="Test",
                                                       angelegt_von="TL", angelegt_utc=jetzt))
                self.ids["D"][pid].append(db.einfuegen(self.con, "dokument", projekt_id=pid, titel=f"Dokument {i}",
                                                       art="bericht", angelegt_von="TL", angelegt_utc=jetzt))


class ZuIdUndNr(Grund):
    def test_daten_sind_gemischt(self):
        for art in nummern.ARTEN:
            neu, alt = self.ids[art][self.neu], self.ids[art][self.alt]
            self.assertEqual(len(neu), 4, art)
            self.assertTrue(min(alt) < max(neu) and min(neu) < max(alt), art)          # ids greifen ineinander

    def test_zu_id_und_nr_sind_umkehrungen(self):
        self.assertTrue(nummern.je_projekt(self.con, self.neu))
        for art in nummern.ARTEN:
            ids = self.ids[art][self.neu]
            self.assertEqual([nummern.zu_id(self.con, self.neu, art, n) for n in range(1, len(ids) + 1)], ids, art)
            self.assertEqual([nummern.nr(self.con, self.neu, art, i) for i in ids], list(range(1, len(ids) + 1)), art)
            for n in range(1, len(ids) + 1):
                self.assertEqual(nummern.nr(self.con, self.neu, art, nummern.zu_id(self.con, self.neu, art, n)), n, art)
            for i in ids:
                self.assertEqual(nummern.zu_id(self.con, self.neu, art, nummern.nr(self.con, self.neu, art, i)), i, art)

    def test_zu_id_ausserhalb(self):
        for art in nummern.ARTEN:
            for n in (0, -1, 5, 99):
                with self.assertRaisesRegex(kern.AmwFehler, f"{art}{n} gibt es in diesem Projekt nicht"):
                    nummern.zu_id(self.con, self.neu, art, n)

    def test_zu_id_nimmt_auch_text(self):
        self.assertEqual(nummern.zu_id(self.con, self.neu, "A", "2"), self.ids["A"][self.neu][1])
        self.assertEqual(nummern.nr(self.con, self.neu, "A", str(self.ids["A"][self.neu][2])), 3)

    def test_nr_fuer_zeile_eines_anderen_projekts(self):
        for art in nummern.ARTEN:
            for i in self.ids[art][self.alt]:
                self.assertIsNone(nummern.nr(self.con, self.neu, art, i), art)
            self.assertIsNone(nummern.nr(self.con, self.neu, art, 99999), art)          # gibt es gar nicht

    def test_projekt_ohne_je_projekt_gibt_die_id_zurueck(self):
        self.assertFalse(nummern.je_projekt(self.con, self.alt))
        for art in nummern.ARTEN:
            for i in self.ids[art][self.alt] + self.ids[art][self.neu] + [99999]:
                self.assertEqual(nummern.zu_id(self.con, self.alt, art, i), i, art)   # auch fremde oder fehlende
                self.assertEqual(nummern.nr(self.con, self.alt, art, i), i, art)
        self.assertEqual(nummern.zu_id(self.con, self.alt, "A", "17"), 17)

    def test_ohne_projekt_gibt_die_id_zurueck(self):
        for pid in (None, 0):
            self.assertFalse(nummern.je_projekt(self.con, pid))
            self.assertEqual(nummern.zu_id(self.con, pid, "A", 3), 3)
            self.assertEqual(nummern.nr(self.con, pid, "TH", 3), 3)


class Aufloesen(Grund):
    def test_listen_argumente(self):
        a, th, f = self.ids["A"][self.neu], self.ids["TH"][self.neu], self.ids["F"][self.neu]
        ns = argparse.Namespace(ids=[nummern.typ("A1"), nummern.typ("A3"), 77, nummern.typ("TH2")],
                                fragen=[nummern.typ("F4")], zahlen=[1, 2, 3], namen=["A1", "x"], leer=[],
                                id=nummern.typ("D2"), lauf=12, text="A1", nichts=None)
        nummern.aufloesen(self.con, lambda: self.neu, ns)
        self.assertEqual(ns.ids, [a[0], a[2], 77, th[1]])
        self.assertEqual(ns.fragen, [f[3]])
        self.assertEqual(ns.id, self.ids["D"][self.neu][1])
        self.assertEqual((ns.zahlen, ns.namen, ns.leer, ns.lauf, ns.text, ns.nichts),
                         ([1, 2, 3], ["A1", "x"], [], 12, "A1", None))                   # ohne Angabe: unverändert

    def test_listen_ohne_je_projekt(self):
        ns = argparse.Namespace(ids=[nummern.typ("A2280"), nummern.typ("B7"), 5])
        nummern.aufloesen(self.con, lambda: self.alt, ns)
        self.assertEqual(ns.ids, [2280, 7, 5])

    def test_projekt_wird_einmal_gesucht(self):
        aufrufe = []

        def pid():
            aufrufe.append(1)
            return self.neu
        ns = argparse.Namespace(ids=[nummern.typ("A1"), nummern.typ("A2")], id=nummern.typ("B1"), mehr=[nummern.typ("D1")])
        nummern.aufloesen(self.con, pid, ns)
        self.assertEqual(len(aufrufe), 1)
        self.assertEqual(ns.ids, self.ids["A"][self.neu][:2])

    def test_liste_ohne_angabe_sucht_kein_projekt(self):
        ns = argparse.Namespace(ids=[1, 2], namen=["A1"])
        nummern.aufloesen(self.con, lambda: self.fail("Projekt ohne Angabe gesucht"), ns)
        self.assertEqual((ns.ids, ns.namen), ([1, 2], ["A1"]))

    def test_unbekannte_nummer_in_liste(self):
        ns = argparse.Namespace(ids=[nummern.typ("A1"), nummern.typ("A9")])
        with self.assertRaisesRegex(kern.AmwFehler, "A9 gibt es in diesem Projekt nicht"):
            nummern.aufloesen(self.con, lambda: self.neu, ns)


if __name__ == "__main__":
    unittest.main()
