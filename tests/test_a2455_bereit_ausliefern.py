"""A2455 (Marcel 23:56, TL #40810, SweepIt3D 0.2.0): Verklemmung – ein Bündel eines Projekts ≠ AMW endete bei „bereit“, mit
buendel_ausliefern = an darf der Lead nicht von Hand mergen (A2125), und die AMW lieferte nicht aus. Soll:
1. Projekt ≠ AMW mit an: nach grünem Gesamtlauf liefert die AMW selbst aus – Fast-Forward, Versionsdatei wie gebündelt, Tag; ohne
   Dienst, web-Zweig, GitHub-Release (die nur im Projekt AMW) – und ohne Push (Außenwirkung: bei der Abnahme des Meilensteins).
2. Ein hängendes „bereit“-Bündel: die nächste Runde liefert es aus, wenn main sich nicht bewegt hat; sonst aufgelöst und neu gebündelt.
3. Meldung an den Lead des Projekts: „x.y.z live (A…)“.
Der echte Weg: temporäres Repo, Gesamtlauf über die Lauf-Schlange, die echte Release-Kette (auslieferung.Kette, amw=False)."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
from amw import buendel, buendel_auslieferung as ba
from tests.test_a2123_buendel_ohne_agent import Grund as A2123
from tests.test_a2438_teststufen_nacht import TAG
from tests.test_buendel_zusammensetzen import T1, T2


class Grund(A2123):
    def los(self, **mehr):
        """Wie der Dienst den Ablauf startet – ohne Attrappe für ist_amw und Kette: ein Projekt, das nicht die AMW ist."""
        return ba.ausfuehren(self.con, self.pid, warte=lambda s: None, **mehr)

    def schritte(self):
        return [e.get("schritt") for e in self.ereignisse()]

    def laeufe(self):
        return self.con.execute("SELECT count(*) FROM lauf WHERE projekt_id = ?", (self.pid,)).fetchone()[0]

    def tags(self):
        return self.git("tag", "--list").split()

    def bereit_unter_aus(self):
        """Wie SweepIt3D 21:40: Ablauf mit Schalter aus → Ende bei „bereit“, main unverändert; danach schaltet der Mensch an."""
        a = self.p_paket("Brett", T1, {"lib/a.py": "A = 1\n"})
        self.assertEqual(self.los(), "bereit")
        self.assertEqual((self.git("rev-parse", "main"), self.tags()), (self.main, []))
        self.an()
        return a


class Ausliefern(Grund):
    def test_projekt_an_gruen_liefert_selbst_aus(self):
        self.an()
        a = self.p_paket("Brett", T1, {"lib/a.py": "A = 1\n"})
        b = self.p_paket("Menü", T2, {"lib/b.py": "B = 1\n"})
        self.assertEqual(self.los(), "ausgeliefert")
        sha = self.git("rev-parse", "buendel-1.2.4")
        self.assertEqual(self.git("rev-parse", "main"), sha)                                  # Fast-Forward
        self.assertEqual(self.tags(), ["v1.2.4"])                                              # Tag
        self.assertEqual(self.git("show", f"{sha}:amw/__init__.py"), '__version__ = "1.2.4"')  # Versionsdatei wie gebündelt
        self.assertNotIn("bereit", self.schritte())
        self.assertEqual(self.schritte()[-1], "ausgeliefert")
        self.assertIn(f"1.2.4 live (A{a}, A{b})", self.an_lead())                               # 3. Meldung an den Lead
        self.assertIsNone(buendel.offenes_buendel(self.con, self.pid))


class Haengend(Grund):
    def test_naechste_runde_liefert_das_bereit_buendel_aus(self):
        a = self.bereit_unter_aus()
        sha, n = self.git("rev-parse", "buendel-1.2.4"), self.laeufe()
        gestartet = []
        self.assertEqual(len(ba.runde(self.con, jetzt=TAG, starten=gestartet.append)), 1)   # am Tag, ohne Fix: nur wegen des Hängenden
        self.assertEqual(gestartet, [self.pid])
        self.assertEqual(self.los(), "ausgeliefert")
        self.assertEqual((self.git("rev-parse", "main"), self.tags()), (sha, ["v1.2.4"]))      # genau das grüne Bündel
        self.assertEqual(self.laeufe(), n)                                                     # kein zweiter Gesamtlauf
        self.assertIn(f"1.2.4 live (A{a})", self.an_lead())
        self.assertEqual(ba.runde(self.con, jetzt=TAG, starten=gestartet.append), [])        # danach hängt nichts mehr

    def test_main_bewegt_aufgeloest_und_neu_gebuendelt(self):
        a = self.bereit_unter_aus()
        alt = self.git("rev-parse", "buendel-1.2.4")
        self.git("checkout", "-q", "main")
        self.schreiben({"lib/hand.py": "H = 1\n"})
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "von Hand auf main")
        bewegt = self.git("rev-parse", "main")
        gestartet = []
        self.assertEqual(len(ba.runde(self.con, jetzt=TAG, starten=gestartet.append)), 1)
        self.assertEqual(self.los(), "ausgeliefert")
        neu = self.git("rev-parse", "main")
        self.assertNotEqual(neu, alt)
        self.assertEqual(self.git("merge-base", "--is-ancestor", bewegt, neu), "")             # auf dem bewegten main neu gebündelt
        self.assertEqual(self.git("show", f"{neu}:lib/a.py"), "A = 1")
        self.assertIn("aufgeloest", self.schritte())
        self.assertEqual(self.git("rev-parse", "buendel-1.2.4"), neu)                          # die Nummer ist frei: das neue Bündel trägt sie
        self.assertEqual(self.git("rev-parse", "verworfen/buendel-1.2.4"), alt)
        self.assertEqual(self.tags(), ["v1.2.4"])
        self.assertIn(f"1.2.4 live (A{a})", self.an_lead())

    def test_juengstes_ausgeliefert_aelteres_aufgeloest(self):
        """CCamwTL #40826: lief der Nachtlauf vor dem Einschalten noch einmal (SweepIt3D: 0.2.0, dann 0.3.0), geht das JÜNGSTE raus."""
        self.p_paket("Brett", T1, {"lib/a.py": "A = 1\n"})
        self.assertEqual(self.los(), "bereit")                                                 # buendel-1.2.4
        self.assertEqual(self.los(), "bereit")                                                 # dieselben Pakete noch einmal: 1.2.5
        alt, jung, n = self.git("rev-parse", "buendel-1.2.4"), self.git("rev-parse", "buendel-1.2.5"), self.laeufe()
        self.an()
        self.assertEqual(len(ba.runde(self.con, jetzt=TAG, starten=[].append)), 1)
        self.assertEqual(self.los(), "ausgeliefert")
        self.assertEqual((self.git("rev-parse", "main"), self.tags(), self.laeufe()), (jung, ["v1.2.5"], n))
        self.assertEqual(self.git("rev-parse", "verworfen/buendel-1.2.4"), alt)                # das ältere: umbenannt, nicht gelöscht
        self.assertEqual(ba.haengende_bereit(self.con, self.pid), [])
        self.assertEqual(ba.runde(self.con, jetzt=TAG, starten=[].append), [])

    def test_ohne_schalter_bleibt_es_beim_lead(self):
        self.p_paket("Brett", T1, {"lib/a.py": "A = 1\n"})
        self.assertEqual(self.los(), "bereit")
        self.assertEqual(ba.runde(self.con, jetzt=TAG, starten=[].append), [])                # aus: die AMW fasst es nicht an
        self.assertEqual(self.tags(), [])

    def test_von_hand_ausgeliefert_haengt_nicht(self):
        from tests.test_a2456_sofort_buendeln import volltest              # A2456: langer Volltest – das Paket wartet auf die Nacht
        volltest(self.con, self.pid, 50)
        self.bereit_unter_aus()
        self.git("checkout", "-q", "main")
        self.git("merge", "--ff-only", "-q", "buendel-1.2.4")
        self.git("tag", "v1.2.4", "buendel-1.2.4")
        self.assertIsNone(ba.haengendes_bereit(self.con, self.pid))
        self.assertEqual(ba.runde(self.con, jetzt=TAG, starten=[].append), [])
