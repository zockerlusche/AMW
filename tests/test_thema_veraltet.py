"""A3048 (TH200 D „Veraltet durch einen Beschluss“): ein Beschluss nach der Fassung → genau eine offene Aufgabe an den Pfleger mit
festem Bezug auf das Thema; eine zweite Runde legt keine zweite an; „Passt so“ (themen.bestaetigen) oder eine neue Fassung → die
Runde erledigt die Aufgabe."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import inspect
import unittest
from unittest import mock

from amw import dienst, kern, thema_veraltet, themen
from tests.test_themen_bereich import Grund


class Veraltet(Grund):
    def aufgaben(self):
        return self.con.execute("SELECT * FROM aufgabe WHERE projekt_id = ? ORDER BY id", (self.pid,)).fetchall()

    def veraltet_mit_aufgabe(self):
        self.vorlage(0)
        bid = self.beschluss(1)
        v = themen.veraltet(self.con, themen.finden(self.con, self.pid, self.tid))
        assert v is not None
        self.assertEqual(v["b"], bid)
        aus = thema_veraltet.runde(self.con, self.pid)
        a = self.aufgaben()
        self.assertEqual(len(a), 1)
        self.assertEqual(aus, {"neu": [(self.tid, a[0]["id"])], "erledigt": []})
        return bid, a[0]

    def test_beschluss_nach_fassung_genau_eine_aufgabe(self):
        bid, a = self.veraltet_mit_aufgabe()
        self.assertEqual(a["agent"], "CC1")
        self.assertNotIn(a["status"], ("fertig", "verworfen"))
        self.assertIn("muss angepasst werden", a["titel"])
        self.assertIn(f"B{bid}", a["auftrag"])
        self.assertIn("SSO Pflicht", a["auftrag"])
        self.assertIn(f"amw thema bestaetigen TH{self.tid}", a["auftrag"])
        self.assertIn(f"amw thema pflegen TH{self.tid}", a["auftrag"])
        self.assertEqual(themen.verweise(self.con, self.pid, a["id"]), [self.tid])
        self.assertIn(a["id"], [x["id"] for x in themen.aufgaben_zu(self.con, self.pid, self.tid)])

    def test_zweite_runde_keine_zweite(self):
        self.veraltet_mit_aufgabe()
        self.assertEqual(thema_veraltet.runde(self.con, self.pid), {"neu": [], "erledigt": []})
        self.beschluss(2, "Noch ein Beschluss")
        thema_veraltet.runde(self.con, self.pid)
        self.assertEqual(len(self.aufgaben()), 1)

    def test_bestaetigen_erledigt_die_aufgabe(self):
        _bid, a = self.veraltet_mit_aufgabe()
        themen.bestaetigen(self.con, self.pid, "CC1", self.tid)
        self.um(2)
        self.assertEqual(thema_veraltet.runde(self.con, self.pid), {"neu": [], "erledigt": [(self.tid, a["id"])]})
        self.assertEqual(self.aufgaben()[0]["status"], "fertig")
        self.assertEqual(thema_veraltet.runde(self.con, self.pid), {"neu": [], "erledigt": []})

    def test_neue_fassung_erledigt_die_aufgabe(self):
        _bid, a = self.veraltet_mit_aufgabe()
        self.vorlage(2, "Anmeldung mit Firmen-Konto und SSO.")
        self.assertEqual(thema_veraltet.runde(self.con, self.pid), {"neu": [], "erledigt": [(self.tid, a["id"])]})
        self.assertEqual(self.aufgaben()[0]["status"], "fertig")

    def test_ohne_beschluss_keine_aufgabe(self):
        self.vorlage(0)
        self.assertEqual(thema_veraltet.runde(self.con, self.pid), {"neu": [], "erledigt": []})
        self.assertEqual(self.aufgaben(), [])

    def test_ohne_pfleger_an_den_lead(self):
        tid = themen.neu(self.con, self.pid, "TL", "Abrechnung")
        themen.pflegen(self.con, self.pid, "TL", tid, "Monatlich.")
        self.um(0)
        from amw import db
        with db.schreiben(self.con):
            db.einfuegen(self.con, "beschluss", projekt_id=self.pid, zeit_utc="2026-11-01T08:05:00Z", stichwort="Jährlich",
                         regel="x", quelle="W1", thema="Abrechnung", angelegt_von="TL", angelegt_utc="2026-11-01T08:05:00Z")
        thema_veraltet.runde(self.con, self.pid)
        self.assertEqual([a["agent"] for a in self.aufgaben()], [kern.lead(self.con, self.pid)])


class DienstRunde(Grund):
    """A3049: die Dienst-Runde ruft thema_veraltet.runde je Projekt im selben Takt und auf demselben Weg wie status_abgleich.runde
    (A3009); ein Fehler darin bricht die Runde nicht ab und steht als Warnung im Log."""
    aufgaben = Veraltet.aufgaben                                                       # nur die Hilfe, nicht Veraltets Tests

    def test_runde_legt_die_aufgabe_an_und_protokolliert(self):
        self.vorlage(0)
        self.beschluss(1)
        with self.assertLogs("amw", level="INFO") as l:
            dienst.Dienst(self.con).aufsicht()
        a, = self.aufgaben()
        self.assertIn("muss angepasst werden", a["titel"])
        self.assertIn(f"Thema veraltet: Projekt {self.pid} TH{self.tid} – Aufgabe A{a['id']} angelegt",
                      [r.getMessage() for r in l.records])
        dienst.Dienst(self.con).aufsicht()                                             # zweite Runde: keine zweite Aufgabe
        self.assertEqual(len(self.aufgaben()), 1)

    def test_fehler_bricht_die_runde_nicht_ab(self):
        with mock.patch.object(thema_veraltet, "runde", side_effect=RuntimeError("Probe")),                 self.assertLogs("amw", level="INFO") as l:
            dienst.Dienst(self.con).aufsicht()
        self.assertIn(("WARNING", "Thema veraltet: RuntimeError: Probe"), [(r.levelname, r.getMessage()) for r in l.records])

    def test_im_selben_takt_wie_status_abgleich(self):
        quelle = inspect.getsource(dienst.Dienst.aufsicht)
        self.assertIn("thema_veraltet.runde(self.con, ", quelle)
        self.assertLess(quelle.index("status_abgleich.runde("), quelle.index("thema_veraltet.runde("))


if __name__ == "__main__":
    unittest.main()
