"""A2530 (Marcel 14:57, B3017): was nur der Mensch entscheidet, erscheint als Frage unter „Für dich“ mit Knöpfen und Empfehlung – nie nur
als Text im Terminal eines Agenten. Teil 1: erreicht der Planer seine Tagesgrenze, legt die AMW einmal am Tag eine Frage an:
A „Grenze heute auf 2× $“ / B „morgen weiter“. A setzt die Grenze für heute und die wartenden Planer laufen weiter (F5660: Grob-,
Fein- und Abschlussplaner; den Planer je Thema gibt es seit A2950 nicht mehr). Gemeinsamer Helfer:
menschfrage.stellen (Frage + Art + Daten) und menschfrage.beantwortet (Handlung je Art), angehängt an kern.frage_antworten."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import json
import os
import tempfile
import unittest
from unittest import mock

from amw import abschluss, db, feinplanung, kern, menschfrage, planer, planung


class Grund(unittest.TestCase):
    def setUp(self):
        self.ordner = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.ordner.cleanup)
        u = mock.patch.dict(os.environ, {"AMW_DB": os.path.join(self.ordner.name, "amw.db")})
        u.start()
        self.addCleanup(u.stop)
        self.con = db.anlegen(os.environ["AMW_DB"])
        self.addCleanup(self.con.close)
        with db.schreiben(self.con):
            self.pid = db.einfuegen(self.con, "projekt", name="P", angelegt_utc=db.jetzt())
        kern.agent_neu(self.con, self.pid, "TL", rolle="lead")
        self.bid = planung.bogen_neu(self.con, self.pid, kern.ENTWICKLER, "Bauen")
        self.gestartet = []
        p = mock.patch.object(feinplanung, "STARTER", lambda _pid, boegen, fassung: self.gestartet.append(list(boegen)) or 4711)
        p.start()
        self.addCleanup(p.stop)
        u = mock.patch.dict(os.environ, {"AMW_PLANER_AUS": ""})
        u.start()
        self.addCleanup(u.stop)

    def fragen(self):
        return self.con.execute("SELECT * FROM frage WHERE projekt_id = ? AND an = 'entwickler' ORDER BY id", (self.pid,)).fetchall()

    def kosten(self, usd):
        with db.schreiben(self.con):
            db.einfuegen(self.con, "plan_ereignis", projekt_id=self.pid, zeit_utc=db.jetzt(), von="AMW", art="feinplan_entwurf",
                         text=json.dumps({"boegen": [], "fassung": 1, "usd": usd}))


class Helfer(unittest.TestCase):
    def test_jede_art_hat_eine_handlung(self):
        self.assertIn(menschfrage.PLANER_GRENZE, menschfrage.HANDLUNGEN)


class Anstossen(Grund):
    def test_grenze_im_anstossen_stellt_die_frage(self):
        """Der echte Weg (F5660): der Feinplaner an der Grenze merkt sich den Lauf vor und legt die Frage an (nach der Transaktion)."""
        self.kosten(5.01)
        erg = feinplanung.anstossen(self.con, self.pid, [self.bid], hinweis="Nachtrag: TH3", nacharbeit=True)
        self.assertFalse(erg["gestartet"])
        self.assertIn("Tagesgrenze", erg["text"])
        self.assertEqual(len(self.fragen()), 1)
        self.assertEqual(self.gestartet, [])
        self.assertEqual(planer.wartende(self.con, self.pid), ["Feinplan M1"])


class PlanerGrenze(Grund):
    def grenze(self):
        self.kosten(5.01)
        return feinplanung.anstossen(self.con, self.pid, [self.bid], hinweis="Nachtrag: TH3", nacharbeit=True)["text"]

    def test_frage_einmal_am_tag_mit_knoepfen_und_empfehlung(self):
        self.assertIn("Tagesgrenze", self.grenze())
        feinplanung.anstossen(self.con, self.pid, [self.bid])                               # noch einmal: keine zweite Frage
        self.assertIsNone(menschfrage.planer_grenze_fragen(self.con, self.pid))
        (f,) = self.fragen()
        self.assertEqual(f["von"], "AMW")
        self.assertEqual([o["kenn"] for o in json.loads(f["optionen"])], ["A", "B"])
        self.assertIn("10", json.loads(f["optionen"])[0]["text"])                           # doppelt: 5 → 10 $
        self.assertTrue(f["empfehlung"] and f["grund"])
        self.assertIn("Feinplan M1", f["grund"])                                            # was wartet

    def test_a_setzt_die_grenze_fuer_heute_und_plant_weiter(self):
        self.grenze()
        (f,) = self.fragen()
        with mock.patch.object(abschluss, "nachholen", return_value=[]):
            kern.frage_antworten(self.con, self.pid, f["id"], "option", "A", "workbench")
        self.assertEqual(planer.tagesgrenze(self.con, self.pid), 10.0)
        self.assertEqual(self.gestartet, [[self.bid]])                                     # derselbe Meilenstein …
        an = feinplanung._ereignisse(self.con, self.pid, feinplanung.ANGESTOSSEN)[-1]
        self.assertEqual((an.get("hinweis"), an.get("nacharbeit")), ("Nachtrag: TH3", True))   # … mit denselben Werten
        self.assertEqual(planer.wartende(self.con, self.pid), [])
        verlauf = [r[0] for r in self.con.execute("SELECT text FROM frage_verlauf WHERE frage_id = ?", (f["id"],))]
        self.assertTrue(any("Grenze heute 10 $" in v for v in verlauf), verlauf)
        self.assertEqual(planer.tagesgrenze(self.con, self.pid, tag="2099-01-01"), planer.TAGESGRENZE_USD)   # nur heute

    def test_b_morgen_weiter_aendert_nichts(self):
        self.grenze()
        (f,) = self.fragen()
        kern.frage_antworten(self.con, self.pid, f["id"], "option", "B", "workbench")
        self.assertEqual(planer.tagesgrenze(self.con, self.pid), planer.TAGESGRENZE_USD)
        self.assertEqual(self.gestartet, [])

    def test_nur_der_mensch_loest_die_handlung_aus(self):
        self.grenze()
        (f,) = self.fragen()
        kern.frage_antworten(self.con, self.pid, f["id"], "option", "A", "cli", von="TL")
        self.assertEqual(planer.tagesgrenze(self.con, self.pid), planer.TAGESGRENZE_USD)
        self.assertEqual(self.gestartet, [])


if __name__ == "__main__":
    unittest.main()
