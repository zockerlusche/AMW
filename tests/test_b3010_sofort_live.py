"""A2462 (B3010 Teil a, Marcel 08:02): Minuten von „fertig programmiert“ bis live.
Punkt 7: Von Hand gelieferte Pakete schließt die AMW selbst ab – A2455, A2459 (1.221.0), A2408 (1.222.0), A2431 (1.223.0) standen auf
„wartet auf Bündel“, weil ihr Inhalt als Kopie (andere SHAs) auf main kam; das Bündel nahm sie weiter als Kandidaten (Konflikt add/add,
#41089). Die AMW erkennt „Inhalt schon in main“ (Patch-Gleichheit je Commit, git cherry; zusammengefasst: jede Datei des Pakets steht
in main genau so) und schließt mit Beleg ab – Release-Commit und Version aus dem Tag. Der echte Weg: temporäres Repo, bz.kandidaten,
ba.runde."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
from amw import buendel_auslieferung as ba, buendel_zusammensetzen as bz
from tests.test_a2123_buendel_ohne_agent import Grund as A2123
from tests.test_a2438_teststufen_nacht import TAG
from tests.test_buendel_zusammensetzen import T1


class Grund(A2123):
    def hand(self, kopf, version, quetschen=False, nur=None):
        """Wie 1.221.0 „Fix von Hand“: die Commits des Pakets als Kopie auf main (andere SHAs), Versions-Commit, Tag."""
        self.git("checkout", "-q", "main")
        if quetschen:                                                   # zusammengefasst in einen Commit
            self.git("merge", "--squash", "-q", kopf)
            self.git("commit", "-q", "-m", "Paket zusammengefasst")
        else:
            self.git("cherry-pick", nur or f"{self.main}..{kopf}")
        self.schreiben({"amw/__init__.py": f'__version__ = "{version}"\n'})
        self.git("add", "-A")
        self.git("commit", "-q", "-m", f"{version}: von Hand")
        self.git("tag", f"v{version}")
        return self.git("rev-parse", "main")

    def paket(self):
        a = self.fenster("Brett", T1, {"lib/a.py": "A = 1\n"}, {"lib/b.py": "B = 1\n"})
        return a, self.git("rev-parse", f"fenster-A{a}")

    def runde(self):
        return ba.runde(self.con, jetzt=TAG, starten=[].append)

    def aufgabe(self, a):
        return self.con.execute("SELECT status, beleg, zusammenfassung FROM aufgabe WHERE id = ?", (a,)).fetchone()

    def kandidat(self, a):
        return a in [p["id"] for p in bz.kandidaten(self.con, self.pid)]


class VonHandGeliefert(Grund):
    def test_kopie_auf_main_wird_fertig_mit_beleg_und_version(self):
        a, kopf = self.paket()
        rel = self.hand(kopf, "1.2.4")
        self.assertTrue(self.kandidat(a))
        self.runde()                                                    # Schalter aus: abschließen gilt trotzdem (kein Ausliefern)
        z = self.aufgabe(a)
        self.assertEqual(z["status"], "fertig")
        self.assertTrue(rel.startswith(z["beleg"]) and len(z["beleg"]) >= 7, z["beleg"])
        self.assertIn("1.2.4", z["zusammenfassung"])
        self.assertFalse(self.kandidat(a))
        self.assertIn(a, [r[0] for r in self.con.execute("SELECT aufgabe_id FROM plan_ereignis WHERE art = 'auto_fertig'")])
        self.assertTrue([k for k in self.an_lead() if f"A{a}" in k and "1.2.4" in k], self.an_lead())
        self.runde()
        self.assertEqual(len([k for k in self.an_lead() if f"A{a}" in k]), 1)   # einmal, nicht je Runde

    def test_zusammengefasst_auf_main_wird_fertig(self):
        a, kopf = self.paket()
        self.hand(kopf, "1.2.4", quetschen=True)
        self.runde()
        self.assertEqual(self.aufgabe(a)["status"], "fertig")

    def test_nur_ein_teil_auf_main_bleibt_offen(self):
        a, kopf = self.paket()
        self.hand(kopf, "1.2.4", nur=self.git("rev-parse", f"{kopf}~1"))     # nur der erste der beiden Commits
        self.runde()
        self.assertNotEqual(self.aufgabe(a)["status"], "fertig")
        self.assertTrue(self.kandidat(a))

    def test_nicht_auf_main_bleibt_offen(self):
        a, _ = self.paket()
        self.runde()
        self.assertNotEqual(self.aufgabe(a)["status"], "fertig")
        self.assertTrue(self.kandidat(a))

    def test_in_main_erkennt_kopie_und_teil(self):
        _, kopf = self.paket()
        self.assertIsNone(bz.in_main(self.repo, kopf))
        rel = self.hand(kopf, "1.2.4")
        self.assertEqual(bz.in_main(self.repo, kopf), {"sha": rel, "version": "1.2.4"})
