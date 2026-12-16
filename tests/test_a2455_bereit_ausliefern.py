"""A2455 (Marcel 23:56, TL #40810, SweepIt3D 0.2.0): Verklemmung – ein Bündel eines Projekts ≠ AMW endete bei „bereit“, mit
buendel_ausliefern = an darf der Lead nicht von Hand mergen (A2125), und die AMW lieferte nicht aus. Soll:
1. Projekt ≠ AMW mit an: nach grünem Gesamtlauf liefert die AMW selbst aus – Fast-Forward, Versionsdatei wie gebündelt, Tag; ohne
   Dienst, web-Zweig, GitHub-Release (die nur im Projekt AMW) – und ohne Push (Außenwirkung: bei der Abnahme des Meilensteins).
2. Ein hängendes „bereit“-Bündel: die nächste Runde liefert es aus, wenn main sich nicht bewegt hat; sonst aufgelöst und neu gebündelt.
3. Meldung an den Lead des Projekts: „x.y.z live (A…)“.
Der echte Weg: temporäres Repo, Gesamtlauf über die Lauf-Schlange, die echte Release-Kette (auslieferung.Kette, A3077: ein Weg)."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
from amw import buendel, buendel_auslieferung as ba
from tests.test_a2123_buendel_ohne_agent import Grund as A2123
from tests.test_buendel_zusammensetzen import T1, T2


class Grund(A2123):
    def los(self, **mehr):
        """Wie der Dienst den Ablauf startet – ohne Attrappe für die Kette: ein Projekt ohne die Einstellungen der AMW (A3077)."""
        return ba.ausfuehren(self.con, self.pid, warte=lambda s: None, **mehr)

    def schritte(self):
        return [e.get("schritt") for e in self.ereignisse()]

    def laeufe(self):
        return self.con.execute("SELECT count(*) FROM lauf WHERE projekt_id = ?", (self.pid,)).fetchone()[0]

    def tags(self):
        return self.git("tag", "--list").split()


class Ausliefern(Grund):
    def test_projekt_an_gruen_liefert_selbst_aus(self):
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
