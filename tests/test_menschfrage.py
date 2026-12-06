"""A2530 (Marcel 14:57, B3017): was nur der Mensch entscheidet, erscheint als Frage unter „Für dich“ mit Knöpfen und Empfehlung – nie nur
als Text im Terminal eines Agenten. Teil 1: erreicht der Planer seine Tagesgrenze, legt die AMW einmal am Tag eine Frage an:
A „Grenze heute auf 2× $“ / B „morgen weiter“. A setzt die Grenze für heute und die wartenden Planer laufen weiter. Gemeinsamer Helfer:
menschfrage.stellen (Frage + Art + Daten) und menschfrage.beantwortet (Handlung je Art), angehängt an kern.frage_antworten."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import json
import os
import tempfile
import unittest
from unittest import mock

from amw import db, kern, menschfrage, planer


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

    def fragen(self):
        return self.con.execute("SELECT * FROM frage WHERE projekt_id = ? AND an = 'entwickler' ORDER BY id", (self.pid,)).fetchall()

    def kosten(self, usd):
        with db.schreiben(self.con):
            db.einfuegen(self.con, "plan_ereignis", projekt_id=self.pid, zeit_utc=db.jetzt(), von="AMW", art=planer.ENTWURF,
                         text=json.dumps({"thema": 1, "fassung": 1, "usd": usd}))


class Helfer(unittest.TestCase):
    def test_jede_art_hat_eine_handlung(self):
        self.assertIn(menschfrage.PLANER_GRENZE, menschfrage.HANDLUNGEN)


class Anstossen(Grund):
    def test_grenze_im_anstossen_stellt_die_frage(self):
        """Der echte Weg: anstossen an der Grenze legt die Frage an (nach der Schreib-Transaktion)."""
        self.kosten(5.01)
        with mock.patch.object(planer, "einstellung", return_value="sonnet"), mock.patch.object(planer, "neues_projekt", return_value=False),                 mock.patch.dict(os.environ, {"AMW_PLANER_AUS": ""}):
            self.assertIn("Tagesgrenze", planer.anstossen(self.con, self.pid, 7, 1) or "")
        self.assertEqual(len(self.fragen()), 1)


class PlanerGrenze(Grund):
    def grenze(self):
        self.kosten(5.01)
        with db.schreiben(self.con):
            text = planer._grenze_erreicht(self.con, self.pid, 7, 1, "TL")
        menschfrage.planer_grenze_fragen(self.con, self.pid)                              # wie anstossen nach der Transaktion
        return text or ""

    def test_frage_einmal_am_tag_mit_knoepfen_und_empfehlung(self):
        self.assertIn("Tagesgrenze", self.grenze())
        with db.schreiben(self.con):
            planer._grenze_erreicht(self.con, self.pid, 8, 1, "TL")                         # zweites Thema: keine zweite Frage
        self.assertIsNone(menschfrage.planer_grenze_fragen(self.con, self.pid))
        (f,) = self.fragen()
        self.assertEqual(f["von"], "AMW")
        self.assertEqual([o["kenn"] for o in json.loads(f["optionen"])], ["A", "B"])
        self.assertIn("10", json.loads(f["optionen"])[0]["text"])                           # doppelt: 5 → 10 $
        self.assertTrue(f["empfehlung"] and f["grund"])

    def test_a_setzt_die_grenze_fuer_heute_und_plant_weiter(self):
        self.grenze()
        (f,) = self.fragen()
        with mock.patch.object(planer, "anstossen", return_value="TH7: angestoßen") as an:
            kern.frage_antworten(self.con, self.pid, f["id"], "option", "A", "workbench")
        self.assertEqual(planer.tagesgrenze(self.con, self.pid), 10.0)
        an.assert_called_once_with(self.con, self.pid, 7, 1)
        verlauf = [r[0] for r in self.con.execute("SELECT text FROM frage_verlauf WHERE frage_id = ?", (f["id"],))]
        self.assertTrue(any("Grenze heute 10 $" in v for v in verlauf), verlauf)
        self.assertEqual(planer.tagesgrenze(self.con, self.pid, tag="2099-01-01"), planer.TAGESGRENZE_USD)   # nur heute

    def test_b_morgen_weiter_aendert_nichts(self):
        self.grenze()
        (f,) = self.fragen()
        with mock.patch.object(planer, "anstossen") as an:
            kern.frage_antworten(self.con, self.pid, f["id"], "option", "B", "workbench")
        self.assertEqual(planer.tagesgrenze(self.con, self.pid), planer.TAGESGRENZE_USD)
        an.assert_not_called()

    def test_nur_der_mensch_loest_die_handlung_aus(self):
        self.grenze()
        (f,) = self.fragen()
        with mock.patch.object(planer, "anstossen") as an:
            kern.frage_antworten(self.con, self.pid, f["id"], "option", "A", "cli", von="TL")
        self.assertEqual(planer.tagesgrenze(self.con, self.pid), planer.TAGESGRENZE_USD)
        an.assert_not_called()


if __name__ == "__main__":
    unittest.main()
