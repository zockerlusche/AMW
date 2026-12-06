"""A2523 (CCamwTL #41481/#41504): die Dienst-Runde dauerte seit 1.231.0 55–254 s – kandidaten() und in_main() riefen jede Minute
Dutzende git-Prozesse auf (P3: 28 s + 35 s). Jetzt: Ergebnisse gemerkt je Stand von main und Tags (git_stand liest ihn ohne git);
eine zweite Runde ohne Änderung ruft git nicht mehr auf, eine Bewegung von main rechnet neu. Geparkte Pakete sind keine Kandidaten."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import os
import subprocess
import tempfile
import time
import unittest
from unittest import mock

from amw import betrieb, buendel_auslieferung as ba, buendel_zusammensetzen as bz, db, dienst, kern, pipe, planautomatik
from tests.test_buendel_zusammensetzen import T1, Grund


class Zaehler:
    """Zählt git-Prozesse (subprocess.run mit „git“ vorn) und führt sie aus."""
    def __init__(self):
        self.n, self.echt = 0, subprocess.run

    def __call__(self, args, *a, **k):
        if args and args[0] == "git":
            self.n += 1
        return self.echt(args, *a, **k)


class RundeSchnell(Grund):
    def setUp(self):
        super().setUp()
        bz._GEMERKT.clear()
        self.addCleanup(bz._GEMERKT.clear)

    def gezaehlt(self, f):
        z = Zaehler()
        with mock.patch.object(subprocess, "run", z):
            t = time.monotonic()
            f()
            return z.n, time.monotonic() - t

    def test_git_stand_ohne_git(self):
        main = self.git("rev-parse", "main")
        n, _ = self.gezaehlt(lambda: self.assertEqual((bz.git_stand(self.repo) or ('',))[0], main))
        self.assertEqual(n, 0)
        self.assertIsNone(bz.git_stand(self.ordner.name))                      # kein Repo: nichts merken

    def test_zwanzig_kandidaten_zweite_runde_ohne_git(self):
        aids = [self.fenster(f"Paket {i}", T1, {f"lib/p{i}.py": f"P = {i}\n"}) for i in range(20)]
        self.assertEqual(sorted(p["id"] for p in bz.kandidaten(self.con, self.pid)), aids)
        erste, _ = self.gezaehlt(lambda: ba.von_hand_abschliessen(self.con, self.pid))
        self.assertGreater(erste, 20)                                          # je Kandidat mindestens ein git-Aufruf
        zweite, dauer = self.gezaehlt(lambda: (ba.von_hand_abschliessen(self.con, self.pid), bz.kandidaten(self.con, self.pid)))
        self.assertEqual(zweite, 0)
        self.assertLess(dauer, 5)

    def test_main_bewegt_rechnet_neu(self):
        aid = self.fenster("Eins", T1, {"lib/eins.py": "E = 1\n"})
        kopf = bz.kandidaten(self.con, self.pid)[0]["kopf"]
        self.assertIsNone(bz.in_main(self.repo, kopf))
        self.git("merge", "-q", "--ff-only", f"fenster-A{aid}")                # von Hand nach main
        t = bz.in_main(self.repo, kopf)
        assert t is not None
        self.assertEqual(t["sha"], kopf)
        self.assertTrue(bz.auf_main(self.repo, kopf))

    def test_geparkt_kein_kandidat(self):
        a = self.fenster("Geparkt", T1, {"lib/g.py": "G = 1\n"})
        b = self.fenster("Offen", T1, {"lib/o.py": "O = 1\n"})
        with db.schreiben(self.con):
            self.con.execute("UPDATE aufgabe SET einstufung = 'geparkt' WHERE id = ?", (a,))
        self.assertEqual([p["id"] for p in bz.kandidaten(self.con, self.pid)], [b])
        kern.aufgabe_status(self.con, self.pid, "TL", b, "verworfen", beleg="A1", zusammenfassung="weg")
        self.assertEqual(bz.kandidaten(self.con, self.pid), [])


class EigenerFaden(unittest.TestCase):
    """Die Aufsicht wartet nicht auf die Bündel-Runde: läuft sie lange, ist die Aufsicht trotzdem in Sekunden durch; eine zweite
    Runde startet nicht, solange die erste läuft."""

    def setUp(self):
        self.ordner = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.ordner.cleanup)
        self.con = db.anlegen(os.path.join(self.ordner.name, "t.db"))
        self.addCleanup(self.con.close)
        for p in (mock.patch.dict(os.environ, {"LOCALAPPDATA": self.ordner.name}), mock.patch.object(pipe, "senden"),
                  mock.patch.object(pipe, "lebt", return_value=False)):
            p.start()
            self.addCleanup(p.stop)

    def test_aufsicht_wartet_nicht(self):
        import threading
        los = threading.Event()
        gerufen = []

        def langsam(con):
            gerufen.append(1)
            los.wait(20)
            return []
        with mock.patch.object(ba, "runde", langsam):
            d = dienst.Dienst(self.con)
            t = time.monotonic()
            d.aufsicht()
            self.assertLess(time.monotonic() - t, 5)
            f = d.buendel_faden
            assert f is not None
            self.assertTrue(f.is_alive())
            d._buendel_zuletzt -= dienst.BUENDEL_S + 1
            self.assertFalse(d.buendel_runde())                               # die vorige läuft noch: keine zweite
            los.set()
            f.join(20)
        self.assertEqual(len(gerufen), 1)


class TeilBleibtOffen(Grund):
    """A2524 (CCamwTL #41536): A2523 kam als Teil-Prüfbitte (--teil) live und wurde trotzdem ganz abgeschlossen – die Auslieferung
    (planautomatik.ausgeliefert) kannte --teil nicht. Jetzt: Teil bleibt offen, sein Stand ist kein Kandidat mehr; das andere Paket wird fertig."""

    def test_teil_bleibt_offen_ganz_wird_fertig(self):
        kern.projekt_einstellen(self.con, self.pid, kern.ENTWICKLER, plan_automatik="an")
        teil = self.fenster("Teil", T1, {"lib/t.py": "T = 1" + chr(10)})
        ganz = self.fenster("Ganz", T1, {"lib/g.py": "G = 1" + chr(10)})
        prid = self.con.execute("SELECT id FROM pruefung WHERE aufgabe_id = ?", (teil,)).fetchone()[0]
        with db.schreiben(self.con):
            db.einfuegen(self.con, "plan_ereignis", projekt_id=self.pid, zeit_utc=db.jetzt(), von="CC1", art=betrieb.PRUEFUNG_TEIL,
                         text=str(prid))
        for aid in (teil, ganz):
            self.merge_ereignis(aid, f"fenster-A{aid}")
        r = planautomatik.ausgeliefert(self.con, self.pid, "1.0.0", "f" * 40, lambda s: True)
        self.assertEqual({x["aufgabe"]: bool(x.get("fehler")) for x in r}, {teil: True, ganz: False})
        status = dict(self.con.execute("SELECT id, status FROM aufgabe WHERE id IN (?, ?)", (teil, ganz)).fetchall())
        self.assertEqual(status[ganz], "fertig")
        self.assertNotEqual(status[teil], "fertig")
        self.assertNotIn(teil, [p["id"] for p in bz.kandidaten(self.con, self.pid)])          # Teil geliefert: kein Kandidat mehr


class TeilHinterBuendelKopie(Grund):
    """A2531 (A2521, 06.12.): das Bündel legt eine Kopie der Prüfung auf seinem Zweig an (P1387 buendel-1.231.8 zu P1386) – die ist
    die jüngste grüne, aber ohne --teil. Die Auslieferung erkennt den Teil an der Prüfung des Paket-Zweigs."""

    def test_teil_bleibt_offen_auch_ueber_die_kopie(self):
        kern.projekt_einstellen(self.con, self.pid, kern.ENTWICKLER, plan_automatik="an")
        teil = self.fenster("Teil", T1, {"lib/t.py": "T = 1" + chr(10)})
        orig = self.con.execute("SELECT id, sha FROM pruefung WHERE aufgabe_id = ?", (teil,)).fetchone()
        with db.schreiben(self.con):
            db.einfuegen(self.con, "plan_ereignis", projekt_id=self.pid, zeit_utc=db.jetzt(), von="CC1", art=betrieb.PRUEFUNG_TEIL,
                         text=str(orig["id"]))
        kopie = self.pruefung(teil, "buendel-1.0.0", "e" * 40, T1)                     # die Kopie des Bündels, jünger
        self.merge_ereignis(teil, "buendel-1.0.0")
        r = planautomatik.ausgeliefert(self.con, self.pid, "1.0.0", "e" * 40, lambda s: True)
        self.assertEqual([(x["aufgabe"], bool(x.get("fehler"))) for x in r], [(teil, True)])
        self.assertIn(f"P{orig['id']}", r[0]["fehler"])
        self.assertNotEqual(self.con.execute("SELECT status FROM aufgabe WHERE id = ?", (teil,)).fetchone()[0], "fertig")
        self.assertTrue(bz.teil_geliefert(self.con, self.pid, teil, orig["sha"]))       # der Stand des Pakets gilt als geliefert
        self.assertTrue(kopie)
