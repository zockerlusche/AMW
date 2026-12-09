"""Freigegebenes Thema bleibt nie still liegen (Paket 2738, Marcel 09.12. 17:57; Befund SweepIt3D: 7 freigegebene Themen ohne Planer-Lauf).
(1) Freigegeben, kein Planer-Lauf, kein Entwurf, kein „nichts zu bauen“: nach 30 min startet die AMW den Planer selbst. (2) Kann er nicht
starten (Planer aus, Plan-Automatik aus, Fehler): EINE Frage an den Menschen – Jetzt planen / Nichts zu bauen; die Antwort führt es aus.
(3) Liegt ein Planentwurf vor: EINE Frage – Ja, anlegen / Neu planen; nach dem Ja keine Frage mehr. Zwei Projekte bleiben getrennt."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import copy
import os
from unittest import mock

from amw import db, kern, planer, planung, themen
from tests.test_planer import ERGEBNIS
from tests.test_planer import Grund as PlanerGrund

MIN = 60


class StilleThemen(PlanerGrund):
    def setUp(self):
        super().setUp()
        planung.bogen_neu(self.con, self.pid, kern.ENTWICKLER, "Bestand")      # bestehendes Projekt (nicht der Grobplan-Weg A2030)
        themen.freigeben(self.con, self.pid, kern.ENTWICKLER, self.tid)       # AMW_PLANER_AUS aus abschotten: der Planer lief nie
        self.gestartet = []
        for ziel, name, wert in ((planer, "STARTER", lambda pid, tid, fassung: self.gestartet.append((pid, tid)) or 4711),):
            p = mock.patch.object(ziel, name, wert)
            p.start()
            self.addCleanup(p.stop)
        u = mock.patch.dict(os.environ)
        u.start()
        self.addCleanup(u.stop)
        os.environ.pop("AMW_PLANER_AUS", None)
        self.frei = db.utc_sek(themen.status(self.con, themen.finden(self.con, self.pid, self.tid))["frei_utc"])

    def runde(self, minuten, pid=None):
        return planer.stille_themen(self.con, pid or self.pid, jetzt=self.frei + minuten * MIN)

    def fragen(self):
        return self.con.execute("SELECT * FROM frage WHERE projekt_id = ? AND an = 'entwickler' AND von = 'AMW' ORDER BY id",
                                (self.pid,)).fetchall()

    def test_nach_30_min_startet_der_planer_selbst(self):
        self.runde(29)
        self.assertEqual(self.gestartet, [])
        self.runde(31)
        self.assertEqual(self.gestartet, [(self.pid, self.tid)])
        self.runde(40)
        self.assertEqual(len(self.gestartet), 1)                              # nur einmal
        self.assertEqual(self.fragen(), [])

    def test_zwei_projekte_getrennt(self):
        with db.schreiben(self.con):
            anderes = db.einfuegen(self.con, "projekt", name="Anderes", angelegt_utc=db.jetzt())
        self.runde(31, anderes)
        self.assertEqual(self.gestartet, [])

    def test_planer_aus_frage_mit_knoepfen_einmal(self):
        kern.projekt_einstellen(self.con, self.pid, kern.ENTWICKLER, themen_planer="aus")
        self.runde(31)
        self.runde(45)
        (f,) = self.fragen()
        self.assertEqual(self.gestartet, [])
        self.assertIn(f"TH{self.tid}", f["kurz"])
        kern.frage_antworten(self.con, self.pid, f["id"], "option", "A", "workbench")   # Jetzt planen
        self.assertEqual(self.gestartet, [(self.pid, self.tid)])

    def test_nichts_zu_bauen_schliesst_die_luecke(self):
        kern.projekt_einstellen(self.con, self.pid, kern.ENTWICKLER, plan_automatik="aus")
        self.runde(31)
        (f,) = self.fragen()
        kern.frage_antworten(self.con, self.pid, f["id"], "option", "B", "workbench")   # Nichts zu bauen
        self.assertEqual(themen.luecken(self.con, self.pid)["thema_ohne_paket"], [])
        self.runde(60)
        self.assertEqual(len(self.fragen()), 1)

    def test_entwurf_frage_ja_legt_an_danach_keine_frage(self):
        planer.entwurf_eintragen(self.con, self.pid, self.tid, 1, copy.deepcopy(ERGEBNIS), modell="sonnet", usd=0.42, lauf=7)
        self.runde(31)
        (f,) = self.fragen()
        self.assertEqual(self.gestartet, [])                                  # ein Entwurf liegt vor: kein neuer Planer
        self.assertIn("0,42", f["grund"] or "")                               # Kosten
        kern.frage_antworten(self.con, self.pid, f["id"], "option", "A", "workbench")   # Ja, anlegen
        self.assertTrue(themen.aufgaben_zu(self.con, self.pid, self.tid))
        self.runde(90)
        self.assertEqual(len(self.fragen()), 1)

    def test_plan_zustand_fuer_den_projektweg(self):
        self.assertEqual(planer.plan_zustand(self.con, self.pid, self.tid)["art"], "offen")
        planer.entwurf_eintragen(self.con, self.pid, self.tid, 1, copy.deepcopy(ERGEBNIS), modell="sonnet", usd=0.42, lauf=7)
        self.assertEqual(planer.plan_zustand(self.con, self.pid, self.tid)["art"], "wartet")
        planer.uebernehmen(self.con, self.pid, kern.ENTWICKLER, self.tid)
        z = planer.plan_zustand(self.con, self.pid, self.tid)
        self.assertEqual(z["art"], "in")
        self.assertTrue(z["ms"])
