"""A2298: Beim Teilen eines roten Bündels bleiben abhängige Pakete zusammen (nach, Wartegrund A<n>, Testdatei nennt ein Modul des
anderen); ein Teil, der im Wächter rot ist, wird nicht weiter halbiert – der Lead bekommt die Wächter-Fehler.
Fall 28.11.: A2293 ordnet neue Module aus A2225/A2229/A2230/A2201 in test_sperrliste ein; in getrennten Hälften war jeder Teil rot."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import itertools
import os
import unittest
from unittest import mock

from amw import buendel, buendel_auslieferung as ba, buendel_teilen as bt, db
from tests.test_a2123_buendel_ohne_agent import Grund as AGrund
from tests.test_buendel_teilen import pakete
from tests.test_buendel_zusammensetzen import T1, T2, T3

T4, T5 = "2026-11-25T11:00:00Z", "2026-11-25T12:00:00Z"


class Bedingt:
    """Simulierter Gesamtlauf: rot, wenn ein Paket aus `ohne` ohne seinen Partner läuft oder ein schuldiges dabei ist."""
    def __init__(self, ohne=(), schuldig=(), waechter=""):
        self.ohne, self.schuldig, self.waechter, self.laeufe = list(ohne), set(schuldig), waechter, []

    def __call__(self, teil):
        ids = set(p["id"] for p in teil)
        self.laeufe.append(sorted(ids))
        rot = [a for a, b in self.ohne if a in ids and b not in ids] + sorted(ids & self.schuldig)
        if rot:
            return {"ok": False, "meldung": f"rot {rot}", "waechter": self.waechter}
        return {"ok": True, "meldung": "OK"}


class Gruppen(unittest.TestCase):
    def test_paare_verbinden_vor_nur_wenn_noetig(self):
        g = bt.gruppen(pakete(6), {4: [2]}, [(6, 1)])
        self.assertEqual([[p["id"] for p in x] for x in g], [[1, 6], [2], [3], [4], [5]])           # „nach“ allein trennt nicht
        g = bt.gruppen(pakete(6), {6: [3]}, [(6, 1)])                                           # 6 braucht 3, die Gruppe steht bei 1
        self.assertEqual([[p["id"] for p in x] for x in g], [[1, 3, 6], [2], [4], [5]])

    def test_lauf_in_reihenfolge_des_buendels(self):
        p = Bedingt(schuldig=[4])
        bt.teilen(pakete(6), p, zusammen=[(6, 1)])
        for ids in p.laeufe:
            self.assertEqual(ids, sorted(ids))

    def test_abhaengige_nie_getrennt(self):
        """Fall A2293: das Korrektur-Paket (5) muss mit dem Modul-Paket (1) laufen; schuldig ist 3. Jede Lage von Modul und Korrektur."""
        for modul, fix, schuld in itertools.permutations(range(1, 6), 3):
            with self.subTest(modul=modul, fix=fix, schuld=schuld):
                p = Bedingt(ohne=[(modul, fix)], schuldig=[schuld])
                r = bt.teilen(pakete(5), p, zusammen=[(fix, modul)])
                for ids in p.laeufe:
                    self.assertEqual(modul in ids, fix in ids, p.laeufe)                     # nie in verschiedenen Hälften
                self.assertEqual([b["aufgabe"] for b in r["befunde"]], [schuld])
                self.assertEqual({modul, fix} - {x["id"] for x in r["frei"]}, set())

    def test_nach_nachfolger_wartet_wie_a2122(self):
        """„nach“ bleibt wie A2122: nie ein Lauf ohne den Vorgänger; ist er schuldig, wartet der Nachfolger (nicht mitschuldig)."""
        p = Bedingt(schuldig=[1])
        r = bt.teilen(pakete(4), p, vor={4: [1]})
        self.assertTrue(all(1 in ids for ids in p.laeufe if 4 in ids), p.laeufe)
        self.assertEqual(([b["aufgabe"] for b in r["befunde"]], [x["id"] for x in r["wartet"]]), ([1], [4]))

    def test_befund_nennt_gruppe(self):
        r = bt.teilen(pakete(3), Bedingt(schuldig=[3]), zusammen=[(3, 1)])
        self.assertEqual({b["aufgabe"]: b["gruppe"] for b in r["befunde"]}, {1: [3], 3: [1]})
        einzeln = bt.teilen(pakete(3), Bedingt(schuldig=[3]))
        self.assertNotIn("gruppe", einzeln["befunde"][0])                                       # Befund wie A2122
        self.assertEqual([x["id"] for x in r["frei"]], [2])

    def test_gegenprobe_ohne_zusammen_trennt(self):
        """Ohne die Paare (alter Stand) wird das Modul-Paket beschuldigt, obwohl nur 3 schuld ist."""
        r = bt.teilen(pakete(5), Bedingt(ohne=[(1, 5)], schuldig=[3]))
        self.assertIn(1, [b["aufgabe"] for b in r["befunde"]])


class Waechter(unittest.TestCase):
    def test_waechter_rot_haelt_an(self):
        p = Bedingt(schuldig=[1], waechter="FAIL: test_neue_module (tests.test_sperrliste.Sperrliste.test_neue_module)")
        r = bt.teilen(pakete(8), p)
        self.assertEqual(r["status"], bt.WAECHTER)
        self.assertEqual(len(r["laeufe"]), 1)                                              # kein weiterer Teilungslauf
        self.assertIn("test_sperrliste", r["meldung"])
        self.assertEqual((r["frei"], r["freigabe"], r["befunde"]), ([], None, []))
        self.assertEqual(sorted(x["id"] for x in r["wartet"]), list(range(1, 9)))

    def test_ohne_waechter_weiter_halbiert(self):
        r = bt.teilen(pakete(8), Bedingt(schuldig=[1]))
        self.assertEqual((r["status"], [b["aufgabe"] for b in r["befunde"]]), (bt.GETEILT, [1]))
        self.assertGreater(len(r["laeufe"]), 1)


SKRIPT = """import os, sys
b = os.path.exists('lib/boese.py')
n = os.path.exists('amw/neu.py') and not os.path.exists('tests/test_liste.py')
if WAECHTER and b:
    print('FAIL: test_x (tests.test_sperrliste.X.test_x)')
    print('!! Wächter rot – Gesamtlauf nach 3 s abgebrochen, 9 Module nicht gelaufen')
sys.exit(1 if b or n else 0)
"""


class Echt(AGrund):
    """Der echte Weg mit temporärem Repo (wie A2123): Zusammensetzen, Gesamtlauf über die Schlange, Teilen."""
    def befehl(self, waechter):
        pfad = os.path.join(self.ordner.name, f"gesamtlauf-{int(waechter)}.py")
        with open(pfad, "w", encoding="utf-8", newline="\n") as f:
            f.write(f"WAECHTER = {waechter}\n" + SKRIPT)
        from amw import kern
        kern.projekt_einstellen(self.con, self.pid, "TL", gesamtlauf_befehl=f'python -X utf8 "{pfad}"')

    def test_korrektur_bleibt_bei_ihrem_modul(self):
        self.befehl(False)
        self.an()
        m = self.p_paket("Neues Modul", T1, {"amw/neu.py": "X = 1\n"})
        b = self.p_paket("Böse", T2, {"lib/boese.py": "B = 1\n"})
        f = self.p_paket("Sperrliste kennt neu", T3, {"tests/test_liste.py": 'NEU = ("amw/neu.py",)\n'})
        self.assertEqual(ba.zusammen(self.con, self.pid, self.repo, [{"id": i, "kopf": self.git("rev-parse", f"paket-A{i}")}
                                                                      for i in (m, b, f)]), {"vor": {}, "paare": [(f, m)]})
        self.los()
        g = next(e for e in self.ereignisse() if e["schritt"] == "geteilt")
        self.assertEqual((sorted(g["frei"]), g["befunde"]), (sorted([m, f]), [b]), g)
        self.assertEqual(g["zusammen"], [[f, m]])

    def test_wartegrund_verbindet(self):
        a = self.p_paket("A", T1, {"lib/a.py": "A = 1\n"})
        b = self.p_paket("B", T2, {"lib/b.py": "B = 1\n"})
        with db.schreiben(self.con):
            db.einfuegen(self.con, "wartegrund", projekt_id=self.pid, aufgabe_id=b, art="aufgabe", bezug=f"A{a}", angelegt_utc=db.jetzt(),
                         angelegt_von="TL", erledigt_utc=db.jetzt())
        drin = [{"id": a, "kopf": "kaputt"}, {"id": b, "kopf": "kaputt"}]
        self.assertEqual(ba.zusammen(self.con, self.pid, self.repo, drin), {"vor": {b: [a]}, "paare": []})          # wie „nach“
        self.assertEqual(ba.zusammen(self.con, self.pid, self.repo, drin[::-1]), {"vor": {}, "paare": [(b, a)]})   # auf ein späteres

    def test_waechter_rot_befund_an_lead_kein_weiterer_lauf(self):
        self.befehl(True)
        self.an()
        self.p_paket("Böse", T1, {"lib/boese.py": "B = 1\n"})
        for i, t in enumerate((T2, T3, T4, T5)):
            self.p_paket(f"P{i}", t, {f"lib/p{i}.py": "X = 1\n"})
        laeufe = []
        orig = buendel.gesamtlauf_rechnen
        with mock.patch.object(buendel, "gesamtlauf_rechnen", lambda *x, **k: laeufe.append(1) or orig(*x, **k)):
            self.assertEqual(self.los(), "abgebrochen")
        self.assertEqual(len(laeufe), 2)                                                     # das Bündel und genau ein Teil
        g = next(e for e in self.ereignisse() if e["schritt"] == "geteilt")
        self.assertEqual((g["status"], g["frei"], g["befunde"]), (bt.WAECHTER, [], []))
        self.assertIn("Bündel: Teil im Wächter rot – nicht weiter geteilt", self.an_lead())
        text = self.con.execute("SELECT text FROM nachricht WHERE kurz LIKE 'Bündel: Teil im Wächter rot%'").fetchone()[0]
        self.assertIn("tests.test_sperrliste.X.test_x", text)
        self.assertEqual(self.git("rev-parse", "main"), self.main)


SKRIPT_C = """import os, sys
c = os.path.exists('tests/test_c.py')
if c:
    print('FAIL: test_x (tests.test_c.C.test_x)')
sys.exit(1 if c else 0)
"""


class EchtZuordnen(AGrund):
    """A2377 auf dem echten Weg: alle drei Pakete hängen über Testdateien an B (eine Gruppe), das rote Modul gehört zu C."""
    def test_schuldiger_aus_der_zuordnung_rest_ausgeliefert(self):
        pfad = os.path.join(self.ordner.name, "gesamtlauf-c.py")
        with open(pfad, "w", encoding="utf-8", newline="\n") as f:
            f.write(SKRIPT_C)
        from amw import kern
        kern.projekt_einstellen(self.con, self.pid, "TL", gesamtlauf_befehl=f'python -X utf8 "{pfad}"')
        self.schreiben({"tests/test_alt.py": "X = 1\n"})                                  # main hat Testmodule
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "tests")
        self.main = self.git("rev-parse", "main")
        self.an()
        b = self.p_paket("B", T1, {"amw/b.py": "B = 1\n"})
        a = self.p_paket("A", T2, {"tests/test_a.py": "from amw import b\n"})
        c = self.p_paket("C", T3, {"tests/test_c.py": "from amw import b\n"})
        laeufe = []
        orig = buendel.gesamtlauf_rechnen
        with mock.patch.object(buendel, "gesamtlauf_rechnen", lambda *x, **k: laeufe.append(1) or orig(*x, **k)):
            self.assertEqual(self.los(), "ausgeliefert")
        self.assertEqual(len(laeufe), 2)                                                     # das Bündel und B+A – nie B+A+C noch einmal
        g = next(e for e in self.ereignisse() if e["schritt"] == "geteilt")
        self.assertEqual(sorted(map(sorted, g["zusammen"])), sorted([sorted([a, b]), sorted([c, b])]))
        self.assertEqual((sorted(g["frei"]), g["befunde"], [x["pakete"] for x in g["laeufe"]]), (sorted([a, b]), [c], [[b, a]]))
        befund, = self.ereignisse(ba.BEFUND)
        self.assertEqual((befund["aufgabe"], befund["art"]), (c, "rot"))
        self.assertIn("test_c", befund["meldung"])


class Betroffene(unittest.TestCase):
    """A2377: welche Testmodule eine Änderung berühren kann (testlauf.betroffene)."""
    def setUp(self):
        import tempfile
        self.ordner = tempfile.TemporaryDirectory()
        self.addCleanup(self.ordner.cleanup)
        os.makedirs(os.path.join(self.ordner.name, "tests"))
        for name, text in (("test_kern", "from amw import kern\n"), ("test_platte", "from amw import platte\n"),
                           ("test_quelle", "import glob\nglob.glob('amw/*.py')\n"), ("test_seite", "from tests import rundgang\n"),
                           ("test_hilfe", "x = 'schwere-laeufe.md'\n")):
            with open(os.path.join(self.ordner.name, "tests", name + ".py"), "w", encoding="utf-8", newline="\n") as f:
                f.write(text)

    def test_zuordnung(self):
        from amw import testlauf
        w = self.ordner.name
        self.assertEqual(testlauf.betroffene(["amw/kern.py"], w), {"test_kern", "test_quelle"})
        self.assertEqual(testlauf.betroffene(["tests/test_neu.py"], w), {"test_neu", "test_quelle"})       # neu, auf main noch nicht da
        self.assertEqual(testlauf.betroffene(["doc/hilfe/schwere-laeufe.md"], w), {"test_hilfe", "test_quelle"})
        self.assertEqual(testlauf.betroffene(["amw/workbench/seite.html"], w), {"test_seite", "test_quelle"})   # gemeinsamer Baustein


if __name__ == "__main__":
    unittest.main()
