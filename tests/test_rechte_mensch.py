"""A2186 (D2099, G12): Rechte bei Kosten-Einstellungen – die Planer-Tagesgrenze ist ein Kostenrahmen: senken darf der Lead, lockern
(höher, 0 = keine Grenze, leer über der Vorgabe) nur der Mensch (--von Entwickler oder Workbench am PC)."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import json

from amw import kern
from tests.test_planung_stand import Grund

GRENZE = "planer_tagesgrenze_usd"


class Tagesgrenze(Grund):
    def wert(self):
        r = self.con.execute("SELECT einstellungen FROM projekt WHERE id = ?", (self.pid,)).fetchone()[0]
        return json.loads(r or "{}").get(GRENZE)

    def setzen(self, von, v):
        return kern.projekt_einstellen(self.con, self.pid, von, **{GRENZE: v})

    def test_lead_senkt(self):
        self.setzen("TL", "2")                                   # Vorgabe 5 → 2
        self.assertEqual(self.wert(), 2)
        self.setzen("TL", "1,5")
        self.assertEqual(self.wert(), 1.5)

    def test_lead_lockert_nicht(self):
        self.setzen("TL", "2")
        for v in ("3", "10", "0", ""):                           # höher, keine Grenze, leer = Vorgabe 5 > 2
            with self.subTest(v=v), self.assertRaisesRegex(kern.AmwFehler, f"{GRENZE}: lockern .* stellt nur der Mensch"):
                self.setzen("TL", v)
        self.assertEqual(self.wert(), 2)                         # nichts geändert

    def test_lead_ueber_der_vorgabe_nicht(self):
        with self.assertRaisesRegex(kern.AmwFehler, "stellt nur der Mensch"):
            self.setzen("TL", "6")
        self.assertIsNone(self.wert())

    def test_mensch_lockert(self):
        self.setzen("TL", "2")
        self.setzen(kern.ENTWICKLER, "20")
        self.assertEqual(self.wert(), 20)
        self.setzen(kern.ENTWICKLER, "0")
        self.assertEqual(self.wert(), 0)
        self.setzen("TL", "8")                                   # von „keine Grenze“ auf 8 ist senken
        self.assertEqual(self.wert(), 8)
        self.setzen("TL", "")                                    # leer = Vorgabe 5 < 8 – auch senken
        self.assertIsNone(self.wert())

    def test_gleicher_wert_geht(self):
        self.setzen("TL", "5")                                   # = Vorgabe: nicht gelockert
        self.assertEqual(self.wert(), 5)

    def test_befehl_nennt_den_grund(self):
        rc, aus = self.cli("projekt", "einstellen", f"{GRENZE}=9", "--von", "TL", "--projekt", "Eins")
        self.assertNotEqual(rc, 0)
        self.assertIn("senken darf der Lead", aus)
        self.assertIsNone(self.wert())                           # nichts geändert (der Mensch: Workbench bzw. eigenes Terminal)

    def test_ein_anderer_agent_gar_nicht(self):
        with self.assertRaisesRegex(kern.AmwFehler, "nur Lead und Entwickler"):
            self.setzen("CC1", "1")
