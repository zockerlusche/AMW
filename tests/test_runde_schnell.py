"""A2523 (CCamwTL #41481/#41504): die Dienst-Runde dauerte seit 1.231.0 55–254 s – kandidaten() und in_main() riefen jede Minute
Dutzende git-Prozesse auf (P3: 28 s + 35 s). Jetzt: Ergebnisse gemerkt je Stand von main und Tags (git_stand liest ihn ohne git);
eine zweite Runde ohne Änderung ruft git nicht mehr auf, eine Bewegung von main rechnet neu. Geparkte Pakete sind keine Kandidaten."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import subprocess
import time
from unittest import mock

from amw import buendel_auslieferung as ba, buendel_zusammensetzen as bz, db, kern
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
        n, _ = self.gezaehlt(lambda: self.assertEqual(bz.git_stand(self.repo)[0], main))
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
        self.assertEqual(bz.in_main(self.repo, kopf)["sha"], kopf)
        self.assertTrue(bz.auf_main(self.repo, kopf))

    def test_geparkt_kein_kandidat(self):
        a = self.fenster("Geparkt", T1, {"lib/g.py": "G = 1\n"})
        b = self.fenster("Offen", T1, {"lib/o.py": "O = 1\n"})
        with db.schreiben(self.con):
            self.con.execute("UPDATE aufgabe SET einstufung = 'geparkt' WHERE id = ?", (a,))
        self.assertEqual([p["id"] for p in bz.kandidaten(self.con, self.pid)], [b])
        kern.aufgabe_status(self.con, self.pid, "TL", b, "verworfen", beleg="A1", zusammenfassung="weg")
        self.assertEqual(bz.kandidaten(self.con, self.pid), [])
