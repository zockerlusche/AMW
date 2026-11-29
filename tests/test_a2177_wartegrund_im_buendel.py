"""A2177 (A2148-Lücke, 26.11. A2113/A2006): Ein offener Wartegrund „A<n>“ gilt für Kandidaten wie eine Abhängigkeit. Steht A<n> gebaut im
Bündel (im_buendel: Prüfbitte auf einem Bündel-/Stapelzweig, nicht rot), zählt er als erfüllt, und der Auftrag nennt dieselbe
Basis-Zeile wie bei einer Abhängigkeit. Rote Basis oder ein anderer Grund halten das Paket weiter zurück."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
from amw import buendel_nachfolger as bn
from amw import db, kern, wartegrund
from tests.test_a2148_buendel_nachfolger import Basis


class WartegrundImBuendel(Basis):
    def setUp(self):
        super().setUp()
        with db.schreiben(self.con):                     # wie A2113: kein „nach“, sondern ein Wartegrund auf den Vorgänger
            self.con.execute("DELETE FROM abhaengigkeit WHERE nach = ?", (self.nach,))
            wartegrund.anlegen(self.con, self.pid, "TL", self.nach, f"A{self.vor}")

    def test_vorgaenger_nicht_im_buendel_haelt_zurueck(self):
        self.assertNotIn(self.nach, self.kandidaten())
        self.assertEqual(bn.warte_vorgaenger(self.con, self.nach), [self.vor])
        self.assertEqual([g["bezug"] for g in bn.offene_gruende(self.con, self.nach)], [f"A{self.vor}"])

    def test_vorgaenger_gebaut_im_buendel_zaehlt_als_erfuellt(self):
        p = self.bitte(self.vor, "buendel-1.205.3", "fff0001")
        self.assertIn(self.nach, self.kandidaten())
        self.assertEqual(bn.offene_gruende(self.con, self.nach), [])
        self.assertEqual(bn.basis(self.con, self.nach), [{"vor": self.vor, "pruefung": p, "zweig": "buendel-1.205.3", "sha": "fff0001",
                                                          "aus": "wartegrund"}])
        self.assertEqual([g["bezug"] for g in wartegrund.offene(self.con, self.nach)], [f"A{self.vor}"])   # der Grund selbst bleibt

    def test_zuteilung_nennt_die_basis(self):
        self.stapel()
        aus = self.zuteilen()
        self.assertEqual(self.con.execute("SELECT agent FROM aufgabe WHERE id = ?", (self.nach,)).fetchone()[0], "CC1", aus)
        text = self.post("CC1", "auftrag")[-1][2]
        self.assertIn(f"Baut auf: A{self.vor} (P", text)
        self.assertIn("cc-st62@351eee6a", text)

    def test_nach_dem_start_haelt_eine_rote_basis_an(self):
        p = self.stapel()
        self.zuteilen()
        kern.aufgabe_status(self.con, self.pid, "CC1", self.nach, "laeuft")         # der Start schließt den Wartegrund
        self.assertEqual(wartegrund.offene(self.con, self.nach), [])
        self.rot(p)                                                                 # 30 min her: Nachfrist vorbei
        aus = bn.abgleichen(self.con, self.pid, self.jetzt)
        self.assertIn(f"A{self.nach} angehalten: Basis A{self.vor}", " ".join(aus))
        self.assertEqual((self.status(self.nach), self.halt()), ("wartet", [(f"A{self.vor}", "AMW")]))

    def test_rote_basis_haelt_weiter_zurueck(self):
        p = self.stapel()
        self.rot(p)
        self.assertNotIn(self.nach, self.kandidaten())
        self.assertEqual(bn.basis(self.con, self.nach), [])

    def test_ein_weiterer_grund_haelt_weiter_zurueck(self):
        self.stapel()
        with db.schreiben(self.con):
            wartegrund.anlegen(self.con, self.pid, "TL", self.nach, "Entwickler")
        self.assertNotIn(self.nach, self.kandidaten())
        gruende = bn.offene_gruende(self.con, self.nach)
        self.assertEqual(len(gruende), 1)
        self.assertNotEqual(gruende[0]["bezug"], f"A{self.vor}")

    def test_abhaengigkeit_und_wartegrund_auf_denselben_einmal_in_der_basis(self):
        from amw import planung
        planung.abhaengigkeit_setzen(self.con, self.pid, "TL", self.nach, [self.vor])
        self.stapel()
        self.assertEqual([b["vor"] for b in bn.basis(self.con, self.nach)], [self.vor])
