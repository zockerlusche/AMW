"""A2462 Punkt 7 (B3010): von Hand gelieferte Pakete schließt die AMW selbst ab (Inhalt schon in main, Kopie mit anderen SHAs,
zusammengefasst, Paket-Tests gelöscht); A2467: Paket-Tests gehen beim Live-Gang (PaketTestsBeimLive). Geteilt aus
test_b3010_sofort_live (A3019, TL #50231: ein Modul blieb im Kurztest an der 5-min-Grenze); Vorlage dort (Grund)."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import unittest

from amw import buendel_zusammensetzen as bz, kern
from tests.test_b3010_sofort_live import Grund, SofortLiveGrund
from tests.test_buendel_zusammensetzen import T1


class PaketTestsBeimLive(SofortLiveGrund):
    """Aus SofortLive (A3019: zum Ausgleich der Dauer hier)."""

    def test_paket_tests_beim_live_geloescht(self):
        a = kern.aufgabe_neu(self.con, self.pid, "TL", "Brett", "CC1")
        kopf = self.commit(f"fenster-A{a}", {"lib/a.py": "A = 1\n", f"tests/test_a{a:04d}_brett.py": "# Paket-Test\n"})   # wie A0001_…
        self.pruefung(a, f"fenster-A{a}", kopf, T1)
        self.kurztest(kopf)
        self.runde()
        self.assertEqual(self.los(), "ausgeliefert")
        self.assertEqual(self.git("ls-tree", "--name-only", "main", "tests/"), "")             # Paket-Test weg, in Git bleibt er
        self.assertIn("Paket-Tests", self.git("log", "--format=%s", "main"))
        self.assertEqual(self.git("show", "main:lib/a.py"), "A = 1")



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


class InMainNachtrag(Grund):
    """A2465: main hat Dateien gelöscht, die das Paket änderte (Paket-Tests beim Live-Gang gelöscht, A2408) – trotzdem „drin“;
    eine Teil-Lieferung schließt die Aufgabe nicht ab: nur der letzte grüne Stand zählt. Pakete mit zwei Commits: zusammengefasst auf
    main hat der eine Commit einen anderen Patch – so greift der Vergleich Datei für Datei (L5876: mit einem Commit fand git cherry ihn)."""

    def ohne(self, *pfade):
        self.git("checkout", "-q", "main")
        self.git("rm", "-q", "--", *pfade)
        self.git("commit", "-q", "-m", "Paket-Tests gelöscht")

    def test_paket_test_auf_main_geloescht_zaehlt_als_drin(self):
        a = self.fenster("Brett", T1, {"lib/a.py": "A = 1\n"}, {"tests/test_a9999_brett.py": "# Paket-Test\n"})
        kopf = self.git("rev-parse", f"fenster-A{a}")
        self.git("checkout", "-q", "main")
        self.git("merge", "--squash", "-q", kopf)
        self.git("commit", "-q", "-m", "von Hand")
        self.ohne("tests/test_a9999_brett.py")
        self.schreiben({"amw/__init__.py": '__version__ = "1.2.4"\n'})
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "1.2.4: von Hand")
        self.git("tag", "v1.2.4")
        self.assertEqual(bz.in_main(self.repo, kopf)["version"], "1.2.4")
        self.runde()
        self.assertEqual(self.aufgabe(a)["status"], "fertig")

    def test_geaenderte_datei_auf_main_geloescht_zaehlt_als_drin(self):
        a = self.fenster("Brett", T1, {"lib/a.py": "A = 1\n"}, {"lib/y.py": "Y = 2\n"})      # lib/y.py gab es schon
        kopf = self.git("rev-parse", f"fenster-A{a}")
        self.hand(kopf, "1.2.4", quetschen=True, ohne=("lib/y.py",))                         # zusammengefasst: Datei für Datei
        self.assertEqual(bz.in_main(self.repo, kopf)["version"], "1.2.4")

    def test_neue_datei_fehlt_in_main_nicht_drin(self):
        a = self.fenster("Brett", T1, {"lib/a.py": "A = 1\n"}, {"lib/neu.py": "N = 1\n"})
        kopf = self.git("rev-parse", f"fenster-A{a}")
        self.hand(kopf, "1.2.4", quetschen=True, ohne=("lib/neu.py",))                       # Code, den das Paket neu brachte
        self.assertIsNone(bz.in_main(self.repo, kopf))

    def test_spaetere_version_aendert_weiter_erster_passender_tag(self):
        """CCamwTL #41209: A2408 (1.222.0), A2460 (1.225.0) blieben offen – spätere Versionen änderten dieselben Dateien weiter; die
        gebaute Seite baut jede Auslieferung neu."""
        a = self.fenster("Brett", T1, {"lib/a.py": "A = 1\n"}, {"web/inc/seite.html": "<p>Paket</p>\n"})
        kopf = self.git("rev-parse", f"fenster-A{a}")
        rel = self.hand(kopf, "1.2.4", quetschen=True, dazu={"web/inc/seite.html": "<p>gebaut 1.2.4</p>\n"})
        self.schreiben({"lib/a.py": "A = 2\n"})                                                # 1.2.5 ändert dieselbe Datei weiter
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "weiter")
        self.schreiben({"amw/__init__.py": '__version__ = "1.2.5"\n'})
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "1.2.5: später")
        self.git("tag", "v1.2.5")
        self.assertEqual(bz.in_main(self.repo, kopf), {"sha": rel, "version": "1.2.4"})
        self.runde()
        self.assertEqual(self.aufgabe(a)["status"], "fertig")

    def test_teil_lieferung_schliesst_nicht_ab(self):
        a, kopf = self.paket()
        self.hand(kopf, "1.2.4")                                                               # Teil 1 von Hand live
        self.pruefung(a, f"fenster-A{a}-2", "e" * 40, T1, ergebnis="offen")                    # Teil 2: Prüfbitte offen
        self.runde()
        self.assertNotEqual(self.aufgabe(a)["status"], "fertig")
        self.pruefung(a, f"fenster-A{a}-2", self.commit(f"fenster-A{a}-2", {"lib/c.py": "C = 1\n"}), T1)   # Teil 2 grün, nicht in main
        self.runde()
        self.assertNotEqual(self.aufgabe(a)["status"], "fertig")


if __name__ == "__main__":
    unittest.main()
