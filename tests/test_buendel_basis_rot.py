"""A2888: Bündel bei rotem main (basis_rot) – nicht jede Runde neu versuchen. Am 12.12. brach das Bündel dreimal hintereinander mit
„basis_rot: main ist schon ohne Pakete rot“ ab (L8191, L8202, L8207): jedes neu grüne Paket stieß wieder an, jeder Versuch kostete drei
Gesamtläufe, obwohl main unverändert rot war. Jetzt merkt sich die AMW den main-Stand und stößt erst wieder an, wenn main sich ändert
oder ein Fix für main grün wird (Titel „main rot“ / „Fix main“). Der Lead erfährt das Warten einmal je main-Stand."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import time
import unittest

from amw import buendel_auslieferung as ba, db, kern
from tests.test_a2456_sofort_buendeln import Grund as A2456
from tests.test_buendel_zusammensetzen import T1


class Grund(A2456):
    def setUp(self):
        super().setUp()
        self.laeufe = []

    def runde(self, jetzt=None, minuten=0):
        """Die Uhr ist die echte (der Abbruch steht mit db.jetzt()) – minuten stellt sie vor (Rückfallgrenze, P1877)."""
        return ba.runde(self.con, jetzt=jetzt or time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() + minuten * 60)),
                        starten=self.gestartet.append)

    def rechnen(self, stand):
        """Jeder Gesamtlauf rot – auch main allein."""
        self.laeufe.append(stand["sha"])
        return 1, 900 + len(self.laeufe), None

    def rot_abbrechen(self):
        """Runde stößt an, der Ablauf läuft rot bis basis_rot."""
        self.assertEqual(len(self.runde()), 1)
        self.assertEqual(self.los(rechnen=self.rechnen), "abgebrochen")
        (g,) = [e for e in self.ereignisse() if e.get("schritt") == "geteilt"][-1:]
        self.assertEqual(g["status"], "basis_rot")
        return g

    def wartet_hinweise(self):
        return [k for k in self.an_lead() if "main rot" in k and "wartet" in k]

    def wartet_text(self):
        return [r[0] for r in self.con.execute("SELECT n.text FROM nachricht n JOIN empfang e ON e.nachricht_id = n.id WHERE e.agent = 'TL'"
                                               " AND n.kurz LIKE 'Bündel wartet: main rot%' ORDER BY n.id")]


class GleichesMain(Grund):
    def test_zweite_runde_auf_gleichem_rotem_main_startet_keinen_gesamtlauf(self):
        self.p_paket("Brett", T1, {"lib/a.py": "A = 1\n"})
        g = self.rot_abbrechen()
        self.assertEqual(g["main"], self.git("rev-parse", "main"))                       # der main-Stand steht beim Abbruch
        n = len(self.laeufe)
        self.p_paket("Menü", db.jetzt(), {"lib/b.py": "B = 1\n"})                          # neu grün nach dem Abbruch, kein Fix
        self.assertEqual(self.runde(), [])
        self.assertEqual(self.runde(), [])
        self.assertEqual(len(self.angestossen()), 1)
        self.assertEqual(len(self.laeufe), n)
        self.assertEqual(len(self.wartet_hinweise()), 1)                                  # einmal je main-Stand

    def test_main_geaendert_stoesst_wieder_an(self):
        self.p_paket("Brett", T1, {"lib/a.py": "A = 1\n"})
        self.rot_abbrechen()
        self.assertEqual(self.runde(), [])
        self.schreiben({"lib/z.py": "Z = 1\n"})
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "main repariert")
        self.assertEqual(len(self.runde()), 1)
        self.assertEqual(len(self.angestossen()), 2)

    def test_fix_fuer_main_gruen_stoesst_wieder_an(self):
        self.p_paket("Brett", T1, {"lib/a.py": "A = 1\n"})
        self.rot_abbrechen()
        self.assertEqual(self.runde(), [])
        self.p_paket("Nachtrag A1: main rot – test_x an den Stand anpassen", db.jetzt(), {"lib/c.py": "C = 1\n"})   # grün nach dem Abbruch
        self.assertEqual(len(self.runde()), 1)
        self.assertEqual(len(self.angestossen()), 2)

    def test_neues_main_rot_meldet_noch_einmal(self):
        self.p_paket("Brett", T1, {"lib/a.py": "A = 1\n"})
        self.rot_abbrechen()
        self.runde()
        self.schreiben({"lib/z.py": "Z = 1\n"})
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "main anders, weiter rot")
        self.rot_abbrechen()
        self.runde()
        self.runde()
        self.assertEqual(len(self.wartet_hinweise()), 2)


class Rueckfall(Grund):
    """P1877: heißt ein Fix anders, hinge das Bündel sonst für immer – spätestens nach buendel_basis_rot_min (Vorgabe 120) ein Versuch."""

    def test_nach_zwei_stunden_wieder_ein_versuch(self):
        self.p_paket("Brett", T1, {"lib/a.py": "A = 1\n"})
        self.rot_abbrechen()
        self.assertEqual(self.runde(minuten=119), [])
        (text,) = self.wartet_text()
        self.assertIn("nach 120 min", text)                                              # die Meldung nennt die Grenze und die Uhrzeit
        self.assertRegex(text, r"Spätestens um \d\d:\d\d")
        self.assertEqual(len(self.runde(minuten=121)), 1)
        self.assertEqual(len(self.angestossen()), 2)

    def test_einstellung_kuerzer(self):
        kern.projekt_einstellen(self.con, self.pid, "TL", buendel_basis_rot_min=30)
        self.p_paket("Brett", T1, {"lib/a.py": "A = 1\n"})
        self.rot_abbrechen()
        self.assertEqual(self.runde(minuten=29), [])
        self.assertIn("nach 30 min", self.wartet_text()[0])
        self.assertEqual(len(self.runde(minuten=31)), 1)
        with self.assertRaises(kern.AmwFehler):
            kern.projekt_einstellen(self.con, self.pid, "TL", buendel_basis_rot_min=5)    # unter 10 min nicht: sonst jede Runde


if __name__ == "__main__":
    unittest.main()
