"""A2928 (TH200): Umzug der Text-Verweise in die Verknüpfungen – TH… im Ziel/Titel eines Meilensteins → bogen_thema, Themen-Verweise
eines Arbeitsgangs → aufgabe_thema; Unklares als Entscheidungskarte in die Fragen; vorher gesichert, nur auf Kommando, danach
Status neu berechnet."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import glob
import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from unittest import mock

from amw import db, kern, status_abgleich, themen, umzug_verweise as uz, verknuepfung as vk


class Grund(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        p = mock.patch.dict(os.environ, {"AMW_WORK": os.path.join(self.tmp.name, "work")})
        p.start()
        self.addCleanup(p.stop)
        self.pfad = os.path.join(self.tmp.name, "daten", "amw.db")
        self.con = db.anlegen(self.pfad)
        self.addCleanup(lambda: self.con.close())
        p = mock.patch.object(db, "db_pfad", lambda: self.pfad)
        p.start()
        self.addCleanup(p.stop)
        with db.schreiben(self.con):
            self.pid = db.einfuegen(self.con, "projekt", name="Shop", angelegt_utc=db.jetzt())
        kern.agent_neu(self.con, self.pid, "TL", rolle="lead")
        kern.agent_neu(self.con, self.pid, "CC1")

    def thema(self, name, pid=None):
        with db.schreiben(self.con):
            return db.einfuegen(self.con, "thema", projekt_id=pid or self.pid, name=name, angelegt_von="TL", angelegt_utc=db.jetzt())

    def bogen(self, titel, ziel="", status="geplant", nr=1):
        with db.schreiben(self.con):
            return db.einfuegen(self.con, "bogen", projekt_id=self.pid, nr=nr, titel=titel, ziel=ziel, status=status,
                                angelegt_von="TL", angelegt_utc=db.jetzt())

    def aufgabe(self, titel, bogen_id, *themen_, status="wartet"):
        with db.schreiben(self.con):
            a = db.einfuegen(self.con, "aufgabe", projekt_id=self.pid, titel=titel, angelegt_von="TL", angelegt_utc=db.jetzt(),
                             bogen_id=bogen_id, status="wartet", agent="CC1")
        if themen_:
            themen.verweise_setzen(self.con, self.pid, "TL", a, [f"TH{t}" for t in themen_])
        if status != "wartet":
            with db.schreiben(self.con):
                self.con.execute("UPDATE aufgabe SET status = ?, beleg = 'Test' WHERE id = ?", (status, a))
        return a

    def fragen(self):
        return self.con.execute("SELECT * FROM frage WHERE projekt_id = ? ORDER BY id", (self.pid,)).fetchall()

    def sicherungen(self):
        return glob.glob(os.path.join(os.path.dirname(self.pfad), "sicherung*.db"))


class Meilensteine(Grund):
    def test_th_im_ziel_und_titel_wird_verknuepft(self):
        a, b = self.thema("Kasse"), self.thema("Lager")
        m = self.bogen(f"TH{b} Lager", ziel=f"TH{a} Kasse und TH{b} Lager vorführbar")
        uz.umziehen(self.con, self.pid)
        self.assertEqual({x["thema_id"] for x in vk.themen_meilenstein(self.con, m)}, {a, b})
        self.assertEqual(self.con.execute("SELECT angelegt_von FROM bogen_thema WHERE bogen_id = ?", (m,)).fetchone()[0], "AMW")

    def test_stufe_zaehlt_je_thema_in_der_reihenfolge(self):
        t = self.thema("Kasse")
        m2 = self.bogen("Zwei", ziel=f"TH{t} Ausbau", nr=2)
        m1 = self.bogen("Eins", ziel=f"TH{t} Anfang", nr=1)
        uz.umziehen(self.con, self.pid)
        self.assertEqual([(x["bogen_id"], x["stufe"]) for x in vk.meilensteine_thema(self.con, t)], [(m1, 1), (m2, 2)])

    def test_vorhandene_verknuepfung_bleibt(self):
        t = self.thema("Kasse")
        m1 = self.bogen("Eins", ziel=f"TH{t}", nr=1)
        m2 = self.bogen("Zwei", ziel=f"TH{t}", nr=2)
        vk.meilenstein_verknuepfen(self.con, m2, t, "TL", stufe=3)
        r = uz.umziehen(self.con, self.pid)
        self.assertEqual(r["projekte"][self.pid]["meilensteine"], [(m1, t)])
        self.assertEqual({x["bogen_id"]: x["stufe"] for x in vk.meilensteine_thema(self.con, t)}, {m2: 3, m1: 4})
        self.assertEqual(self.con.execute("SELECT angelegt_von FROM bogen_thema WHERE bogen_id = ?", (m2,)).fetchone()[0], "TL")

    def test_unbekanntes_thema_wird_karte_statt_verknuepfung(self):
        t = self.thema("Kasse")
        m = self.bogen("Eins", ziel=f"TH{t} und TH999")
        r = uz.umziehen(self.con, self.pid)
        self.assertEqual([x["thema_id"] for x in vk.themen_meilenstein(self.con, m)], [t])
        f = self.fragen()
        self.assertEqual(len(f), 1)
        self.assertEqual((f[0]["an"], f[0]["status"]), ("tl", "offen"))
        self.assertIn("TH999", f[0]["kurz"])
        self.assertIn("M1", f[0]["kurz"])
        self.assertGreaterEqual(len(json.loads(f[0]["optionen"])), 2)
        self.assertEqual(r["projekte"][self.pid]["fragen"], [f[0]["id"]])

    def test_thema_eines_anderen_projekts_ist_unklar(self):
        with db.schreiben(self.con):
            anderes = db.einfuegen(self.con, "projekt", name="Anderes", angelegt_utc=db.jetzt())
        fremd = self.thema("Fremd", pid=anderes)
        m = self.bogen("Eins", ziel=f"TH{fremd}")
        uz.umziehen(self.con, self.pid)
        self.assertEqual(vk.themen_meilenstein(self.con, m), [])
        self.assertEqual(len(self.fragen()), 1)

    def test_abgeschlossener_meilenstein_bekommt_keine_karte(self):
        self.bogen("Alt", ziel="TH999", status="fertig")
        r = uz.umziehen(self.con, self.pid)
        self.assertEqual(self.fragen(), [])
        self.assertEqual(len(r["projekte"][self.pid]["ohne_karte"]), 1)


class Arbeitsgaenge(Grund):
    def test_verweis_wird_verknuepft(self):
        t = self.thema("Kasse")
        m = self.bogen("Eins")
        a = self.aufgabe("Kasse bauen", m, t)
        uz.umziehen(self.con, self.pid)
        self.assertEqual([x["thema_id"] for x in vk.themen_arbeitsgang(self.con, a)], [t])

    def test_geloester_verweis_zieht_nicht_um(self):
        t, u = self.thema("Kasse"), self.thema("Lager")
        m = self.bogen("Eins")
        a = self.aufgabe("Kasse bauen", m, t, u)
        themen.verweise_setzen(self.con, self.pid, "TL", a, [f"TH{u}"], entfernen=True)
        uz.umziehen(self.con, self.pid)
        self.assertEqual([x["thema_id"] for x in vk.themen_arbeitsgang(self.con, a)], [t])

    def test_ohne_meilenstein_karte_statt_verknuepfung(self):
        t = self.thema("Kasse")
        a = self.aufgabe("Kasse bauen", None, t)
        uz.umziehen(self.con, self.pid)
        self.assertEqual(vk.themen_arbeitsgang(self.con, a), [])
        f = self.fragen()
        self.assertEqual(len(f), 1)
        self.assertEqual(f[0]["aufgabe_id"], a)
        self.assertIn(f"A{a}", f[0]["kurz"])
        self.assertIn("Meilenstein", f[0]["kurz"])

    def test_abgeschlossener_ohne_meilenstein_keine_karte(self):
        t = self.thema("Kasse")
        self.aufgabe("Alt", None, t, status="fertig")
        r = uz.umziehen(self.con, self.pid)
        self.assertEqual(self.fragen(), [])
        self.assertEqual(len(r["projekte"][self.pid]["ohne_karte"]), 1)

    def test_ohne_verweis_passiert_nichts(self):
        m = self.bogen("Eins")
        self.aufgabe("Nichts", m)
        r = uz.umziehen(self.con, self.pid)
        self.assertEqual(r["projekte"][self.pid]["arbeitsgaenge"], [])
        self.assertEqual(self.con.execute("SELECT count(*) FROM aufgabe_thema").fetchone()[0], 0)


class OffeneOhneThema(Grund):
    """A3028 (TH200 M2): offene Arbeitsgänge ohne aufgabe_thema-Zeile."""

    def _themen_von(self, a):
        return {r[0] for r in self.con.execute("SELECT thema_id FROM aufgabe_thema WHERE aufgabe_id = ?", (a,))}

    def test_erbt_vom_meilenstein_sonst_gilt_fuer_alle_fertiges_bleibt(self):
        from amw import bezug_erben
        t = self.thema("Kasse")
        m1 = self.bogen("Mit Thema", ziel=f"TH{t}", nr=1)
        m2 = self.bogen("Ohne Thema", nr=2)
        a1 = self.aufgabe("Erbt", m1)
        a2 = self.aufgabe("Auffang", m2)
        a3 = self.aufgabe("Fertig", m1, status="fertig")
        r = uz.umziehen(self.con, self.pid)
        self.assertEqual(self._themen_von(a1), {t})
        auffang = bezug_erben.auffang(self.con, self.pid)
        self.assertEqual(self._themen_von(a2), {auffang})
        self.assertEqual(self._themen_von(a3), set())
        self.assertEqual({x[0] for x in r["projekte"][self.pid]["zugeordnet"]}, {a1, a2})

    def test_ohne_meilenstein_wird_karte(self):
        self.thema("Kasse")
        a = self.aufgabe("Lose", None)
        r = uz.umziehen(self.con, self.pid)
        self.assertEqual(self._themen_von(a), set())
        self.assertEqual(len(r["projekte"][self.pid]["fragen"]), 1)
        self.assertEqual(uz.umziehen(self.con, self.pid)["projekte"][self.pid]["fragen"], [])


class Ablauf(Grund):
    def test_zweiter_lauf_aendert_nichts_und_fragt_nicht_doppelt(self):
        t = self.thema("Kasse")
        m = self.bogen("Eins", ziel=f"TH{t} TH999")
        self.aufgabe("Kasse bauen", m, t)
        self.aufgabe("Lose", None, t)
        uz.umziehen(self.con, self.pid)
        vorher = [self.con.execute(f"SELECT count(*) FROM {x}").fetchone()[0] for x in ("bogen_thema", "aufgabe_thema", "frage")]
        r = uz.umziehen(self.con, self.pid)
        nachher = [self.con.execute(f"SELECT count(*) FROM {x}").fetchone()[0] for x in ("bogen_thema", "aufgabe_thema", "frage")]
        self.assertEqual(vorher, [1, 1, 2])
        self.assertEqual(nachher, vorher)
        self.assertEqual(r["projekte"][self.pid]["fragen"], [])

    def test_sichert_vorher(self):
        t = self.thema("Kasse")
        self.bogen("Eins", ziel=f"TH{t}")
        reihenfolge = []
        echt_sichern, echt_vk = db.sichern, vk.meilenstein_verknuepfen
        with mock.patch.object(db, "sichern", side_effect=lambda **k: reihenfolge.append("sichern") or echt_sichern(**k)), \
                mock.patch.object(vk, "meilenstein_verknuepfen",
                                  side_effect=lambda *a, **k: reihenfolge.append("verknuepfen") or echt_vk(*a, **k)):
            r = uz.umziehen(self.con, self.pid)
        self.assertEqual(reihenfolge, ["sichern", "verknuepfen"])
        self.assertTrue(os.path.exists(r["sicherung"]))
        self.assertEqual(len(self.sicherungen()), 1)
        k = db.verbinde(r["sicherung"], nur_lesen=True)
        try:
            self.assertEqual(k.execute("SELECT count(*) FROM bogen_thema").fetchone()[0], 0)   # Stand vor dem Umzug
        finally:
            k.close()

    def test_ohne_sicherung_kein_umzug(self):
        t = self.thema("Kasse")
        m = self.bogen("Eins", ziel=f"TH{t} TH999")
        with mock.patch.object(db, "sichern", side_effect=OSError("Platte voll")):
            with self.assertRaises(OSError):
                uz.umziehen(self.con, self.pid)
        self.assertEqual(vk.themen_meilenstein(self.con, m), [])
        self.assertEqual(self.fragen(), [])

    def test_danach_status_neu_berechnet(self):
        t = self.thema("Kasse")
        self.bogen("Eins", ziel=f"TH{t}")
        reihenfolge = []
        echt_runde, echt_vk = status_abgleich.runde, vk.meilenstein_verknuepfen
        with mock.patch.object(status_abgleich, "runde",
                               side_effect=lambda con, pid=None: reihenfolge.append(("status", pid)) or echt_runde(con, pid)), \
                mock.patch.object(vk, "meilenstein_verknuepfen",
                                  side_effect=lambda *a, **k: reihenfolge.append("verknuepfen") or echt_vk(*a, **k)):
            r = uz.umziehen(self.con, self.pid)
        self.assertEqual(reihenfolge, ["verknuepfen", ("status", self.pid)])
        self.assertIn("status", r["projekte"][self.pid])

    def test_ohne_projekt_alle_projekte(self):
        with db.schreiben(self.con):
            p2 = db.einfuegen(self.con, "projekt", name="Zwei", angelegt_utc=db.jetzt())
        assert self.pid is not None and p2 is not None
        r = uz.umziehen(self.con)
        self.assertEqual(sorted(r["projekte"]), sorted([self.pid, p2]))
        self.assertEqual(len(self.sicherungen()), 1)

    def test_unbekanntes_projekt(self):
        with self.assertRaises(kern.AmwFehler):
            uz.umziehen(self.con, 9999)
        self.assertEqual(self.sicherungen(), [])


class NurAufKommando(Grund):
    def test_kein_anderes_modul_ruft_den_umzug(self):
        ordner = os.path.dirname(uz.__file__)
        treffer = []
        for pfad in glob.glob(os.path.join(ordner, "**", "*.py"), recursive=True):
            if os.path.abspath(pfad) == os.path.abspath(uz.__file__):
                continue
            with open(pfad, encoding="utf-8", errors="replace") as f:
                if "umzug_verweise" in f.read():
                    treffer.append(pfad)
        self.assertEqual(treffer, [])

    def test_kommando(self):
        t = self.thema("Kasse")
        m = self.bogen("Eins", ziel=f"TH{t}")
        self.con.close()
        aus = io.StringIO()
        with redirect_stdout(aus):
            rc = uz.main(["--db", self.pfad, "--projekt", str(self.pid)])
        self.assertEqual(rc, 0)
        self.assertIn("Sicherung:", aus.getvalue())
        self.con = db.verbinde(self.pfad)
        self.assertEqual([x["thema_id"] for x in vk.themen_meilenstein(self.con, m)], [t])
        self.assertEqual(len(self.sicherungen()), 1)

    def test_kommando_unbekanntes_projekt_meldet_fehler(self):
        self.con.close()
        aus = io.StringIO()
        with redirect_stdout(aus):
            rc = uz.main(["--db", self.pfad, "--projekt", "9999"])
        self.assertEqual(rc, 1)
        self.assertIn("Fehler", aus.getvalue())
        self.con = db.verbinde(self.pfad)


if __name__ == "__main__":
    unittest.main()
