"""A2895 (#47213 Bündel 1.250.6 mit grünem L8322, #47223 1.250.7 mit grünem L8330): die Kette stoppte beide Male bei „Wartungsmodus:
p-Pakete laufen noch (A2883, A2892)“ – main unverändert, Zweig blieb liegen, der nächste Versuch rechnete einen neuen Gesamtlauf. Soll:
liegt ein grüner Gesamtlauf auf demselben Bündel-Stand vor (gleiche Pakete, main unverändert), nimmt der nächste Versuch ihn wieder und
liefert aus, sobald keine p-Pakete mehr laufen – kein neuer Gesamtlauf. Neues Paket oder neues main → doch ein neuer Lauf. Nichts
Ungeprüftes: ausgeliefert wird genau der Stand, auf dem der Gesamtlauf grün war. Der echte Weg: temporäres Repo, Lauf-Schlange,
ba.runde und ba.ausfuehren; nur die Kette ist eine Attrappe (der Dienst-Neustart gehört nicht in einen Test)."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import os
from unittest import mock

from amw import auslieferung, buendel, buendel_auslieferung as ba, kern, waechter
from tests.test_a2438_teststufen_nacht import TAG
from tests.test_b3010_sofort_live import Grund as B3010
from tests.test_buendel_zusammensetzen import T1, T2

STOPP = "Stopp bei „Wartungsmodus“: p-Pakete laufen noch: A2883, A2892 – später erneut ausliefern"


class Grund(B3010):
    def setUp(self):
        super().setUp()
        self.a = self.fenster("Brett", T1, {"lib/a.py": "A = 1\n"})        # ohne Kurztest: das Bündel rechnet einen Gesamtlauf

    def runde(self, p=False):
        kern.projekt_einstellen(self.con, self.pid, "TL", live_wartung="an")             # A3077: die Einstellung, nicht der Ordner
        with mock.patch.object(waechter, "p_laufend", return_value=p):
            return ba.runde(self.con, jetzt=TAG, starten=[].append)

    def anstoesse(self):
        return [e for e in self.ereignisse() if e.get("schritt") == "angestossen"]

    def schritte(self):
        return [e.get("schritt") for e in self.ereignisse()]

    def laeufe(self):
        return self.con.execute("SELECT count(*) FROM lauf WHERE projekt_id = ?", (self.pid,)).fetchone()[0]

    def tags(self):
        return self.git("tag", "--list").split()

    def p_halt(self, zweig, lid):
        """Wie die echte Kette 12.12.: Wartungsmodus an, dann Stopp, weil p-Pakete laufen (frist_s=0 für die AMW)."""
        waechter.wartung_an("Auslieferung der AMW", kette=os.getpid())
        raise auslieferung.PLaufend(STOPP)

    def zurueckgestellt(self):
        """Runde stößt an, Gesamtlauf grün, die Kette hält wegen p-Paketen an. Rückgabe (Bündel-SHA, Läufe danach)."""
        self.assertEqual(len(self.runde()), 1)
        self.assertEqual(self.los(kette=self.p_halt), "abgebrochen")
        self.assertEqual(self.git("rev-parse", "main"), self.main)                              # nichts ausgeliefert
        self.assertIsNone(waechter.zustand()["wartung"])
        self.assertIn("zurueckgestellt", self.schritte())
        self.assertIsNone(buendel.offenes_buendel(self.con, self.pid))
        return self.git("rev-parse", "buendel-1.2.4"), self.laeufe()


class GleicherStand(Grund):
    def test_naechster_versuch_ohne_neuen_gesamtlauf(self):
        sha, n = self.zurueckgestellt()
        self.assertTrue(any("ohne neuen Gesamtlauf" in k for k in self.an_lead()), self.an_lead())
        k = len(self.anstoesse())
        self.assertEqual(self.runde(p=True), [])                                              # p-Pakete laufen noch: warten, kein Anstoß
        self.assertEqual(len(self.anstoesse()), k)
        lw = waechter.live_wartet()
        assert lw is not None
        self.assertEqual(lw["pakete"], [self.a])                                               # keine neuen p-Starts
        self.assertEqual(len(self.runde()), 1)                                                 # p-Pakete fertig: neuer Versuch
        self.assertEqual(self.anstoesse()[-1]["art"], ba.BEREIT)
        self.assertEqual(self.los(), "ausgeliefert")
        self.assertEqual((self.git("rev-parse", "main"), self.tags(), self.laeufe()), (sha, ["v1.2.4"], n))   # genau der grüne Stand
        self.assertNotIn("aufgeloest", self.schritte())
        self.assertEqual(self.runde(), [])                                                     # danach hängt nichts mehr

    def test_zweimal_zurueckgestellt_bleibt_beim_selben_lauf(self):
        sha, n = self.zurueckgestellt()
        self.assertEqual(len(self.runde()), 1)
        self.assertEqual(self.los(kette=self.p_halt), "abgebrochen")                          # wieder ein p-Paket dazwischen
        self.assertEqual((self.git("rev-parse", "main"), self.laeufe()), (self.main, n))
        self.assertEqual(len(self.runde()), 1)
        self.assertEqual(self.los(), "ausgeliefert")
        self.assertEqual((self.git("rev-parse", "main"), self.laeufe()), (sha, n))


class AndererStand(Grund):
    def test_neues_paket_neuer_lauf(self):
        alt, n = self.zurueckgestellt()
        b = self.fenster("Menü", T2, {"lib/b.py": "B = 1\n"})
        self.assertEqual(len(self.runde()), 1)
        self.assertEqual(sorted(self.anstoesse()[-1]["pakete"]), sorted([self.a, b]))
        self.assertEqual(self.los(), "ausgeliefert")
        neu = self.git("rev-parse", "main")
        self.assertEqual(self.laeufe(), n + 1)                                                 # neuer Gesamtlauf
        self.assertEqual((self.git("show", f"{neu}:lib/a.py"), self.git("show", f"{neu}:lib/b.py")), ("A = 1", "B = 1"))
        self.assertIn("aufgeloest", self.schritte())
        self.assertEqual(self.git("rev-parse", "verworfen/buendel-1.2.4"), alt)                # nicht gelöscht, nur umbenannt

    def test_main_bewegt_neuer_lauf(self):
        alt, n = self.zurueckgestellt()
        self.git("checkout", "-q", "main")
        self.schreiben({"lib/hand.py": "H = 1\n"})
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "von Hand auf main")
        bewegt = self.git("rev-parse", "main")
        self.assertEqual(len(self.runde()), 1)                                                 # nicht „dieselben Pakete schon versucht“
        self.assertEqual(self.los(), "ausgeliefert")
        neu = self.git("rev-parse", "main")
        self.assertEqual(self.laeufe(), n + 1)
        self.assertEqual(self.git("merge-base", "--is-ancestor", bewegt, neu), "")
        self.assertNotEqual(neu, alt)
        self.assertEqual(self.git("rev-parse", "verworfen/buendel-1.2.4"), alt)


class KetteMeldetPLaufend(Grund):
    def test_stopp_wegen_p_paketen_ist_eigene_art(self):
        """Die Kette meldet diesen Stopp unterscheidbar (PLaufend, eine Art Stopp) – andere Stopps bleiben Abbrüche wie bisher."""
        self.assertTrue(issubclass(auslieferung.PLaufend, auslieferung.Stopp))
        kern.projekt_einstellen(self.con, self.pid, "TL", live_wartung="an")             # A3077: Wartung per Einstellung
        k = auslieferung.Kette(self.con, self.pid, "AMW", self.repo, ausgabe=lambda _: None)
        v = {"sha": self.main, "version": "1.2.4", "ausnahme": None, "lauf": 1, "kurztest": None, "merge_ok": "AMW",
             "zwischen": [], "titel": "", "text": ""}
        with mock.patch.object(k, "pruefen", return_value=v), mock.patch.object(ba, "marke", return_value=True), \
                mock.patch.object(waechter, "p_laufend", return_value=True), \
                mock.patch.object(waechter, "vor_auslieferung", return_value=(False, [2883])):
            with self.assertRaises(auslieferung.PLaufend) as f:
                k.ausliefern("buendel-1.2.4", gesamtlauf=1)
        self.assertIn("p-Pakete laufen noch: A2883", str(f.exception))
        self.assertEqual(self.git("rev-parse", "main"), self.main)
        waechter.wartung_aus()

    def test_anderer_stopp_bleibt_abbruch_mit_neuem_lauf(self):
        def dienst(zweig, lid):
            raise auslieferung.Stopp("Stopp bei „Dienst neu“: meldet nicht 1.2.4")
        self.assertEqual(len(self.runde()), 1)
        self.assertEqual(self.los(kette=dienst), "abgebrochen")
        self.assertNotIn("zurueckgestellt", self.schritte())
        self.assertEqual(ba.haengende_bereit(self.con, self.pid), [])
