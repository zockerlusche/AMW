"""A2315 (Marcel 29.11.: „nur ein Menü als Assistent über Befehle, die es schon gibt“): Neues Projekt als Assistent A1–A5 mit
zwei Wegen ins Konzept, im Projektweg die Übernahme eines vorhandenen Konzepts (/api/konzept/uebernehmen → konzept_uebernahme)
und die Prüfliste „Einrichten“ vor dem Abschließen des Konzepts."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import os
import tempfile
import unittest
from unittest import mock

from amw import aktionen, db, kern, workbench

KONZEPT = """# Konzept Laden

Vorwort.

## Kasse

Bezahlen mit Karte und bar.

## Lager

Bestand zählen.
"""


class Seite(unittest.TestCase):
    def setUp(self):
        self.html = workbench.seite()

    def test_assistent_mit_fuenf_schritten_und_zwei_wegen(self):
        for k in ("npw_s_grund", "npw_s_ordner", "npw_s_team", "npw_s_regeln", "npw_s_pruefen",
                  "npw_satz_grund", "npw_satz_ordner", "npw_satz_team", "npw_satz_regeln", "npw_satz_pruefen",
                  "npw_steht", "npw_weg_brainstorm", "npw_weg_uebernahme"):
            self.assertIn(k, self.html)
        self.assertIn('"data-schritt": "A" + (i + 1)', self.html)                       # Schritte A1–A5 in der Leiste und je Seite
        self.assertIn('const SCHRITTE = ["grund", "ordner", "team", "regeln", "pruefen"]', self.html)
        self.assertIn('schicken("/api/projekt/neu"', self.html)                          # derselbe Aufruf wie bisher
        self.assertIn("projektWechseln(r.uid)", self.html)
        self.assertIn("Projekt steht – Konzept beginnen", self.html)
        self.assertIn("Project is ready – start the concept", self.html)

    def test_projektweg_wege_uebernahme_und_einrichten(self):
        self.assertIn("konzeptUebernahmeDialog", self.html)
        self.assertIn('schicken("/api/konzept/uebernehmen"', self.html)
        self.assertIn("function pwEinrichten()", self.html)
        for k in ("git", "technik", "agenten", "regeln", "rang"):
            self.assertIn(f"pjw_e_{k}_h", self.html)
        self.assertIn("Vorhandenes Konzept übernehmen", self.html)
        self.assertIn("Import an existing concept", self.html)

    def test_jeder_neue_text_in_beiden_sprachen(self):
        de, en = workbench.texte("de"), workbench.texte("en")
        neu = [k for k in de if k.startswith(("npw_", "ku_", "pjw_e_")) or k in ("pjw_k_leer_wege", "pjw_k_brainstorm_h", "pjw_k_uebernahme_h")]
        self.assertGreaterEqual(len(neu), 40)
        for k in neu:
            self.assertTrue(en.get(k), k)


class Uebernahme(unittest.TestCase):
    def setUp(self):
        self.ordner = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.ordner.cleanup)
        self.pfad = os.path.join(self.ordner.name, "amw.db")
        u = mock.patch.dict(os.environ, {"AMW_DB": self.pfad, "LOCALAPPDATA": os.path.join(self.ordner.name, "lad")})
        u.start()
        self.addCleanup(u.stop)
        for k in ("AMW_AGENT", "AMW_PROJEKT"):
            os.environ.pop(k, None)
        self.con = db.anlegen(self.pfad)
        self.addCleanup(self.con.close)
        with db.schreiben(self.con):
            self.pid = db.einfuegen(self.con, "projekt", name="Laden", angelegt_utc=db.jetzt())
        kern.agent_neu(self.con, self.pid, "TL", rolle="lead")
        self.dir = os.path.join(self.ordner.name, "laden")
        os.makedirs(os.path.join(self.dir, "kopie"))
        kern.projekt_ordner_setzen(self.con, self.pid, self.dir)
        with open(os.path.join(self.dir, "kopie", "konzept.md"), "w", encoding="utf-8", newline="\n") as f:
            f.write(KONZEPT)

    def tun(self, kanal="seite", **d):
        return aktionen.ausfuehren(self.con, self.pid, "/api/konzept/uebernehmen", d, kanal)

    def themen(self):
        return [r[0] for r in self.con.execute("SELECT name FROM thema WHERE projekt_id = ? ORDER BY id", (self.pid,))]

    def test_vorschau_dann_anlegen(self):
        r = self.tun(pfad="kopie/konzept.md", ebene="")                               # relativ zum Projektordner, Ebene automatisch
        self.assertFalse(r["angelegt"])
        self.assertEqual(r["ebene"], 2)
        self.assertEqual([x["name"] for x in r["themen"]], ["Kasse", "Lager"])
        self.assertEqual([x["zeichen"] > 0 for x in r["themen"]], [True, True])
        self.assertEqual(self.themen(), [])                                            # Vorschau schreibt nichts
        r = self.tun(pfad=os.path.join(self.dir, "kopie", "konzept.md"), ebene="2", anlegen=True)
        self.assertTrue(r["angelegt"])
        self.assertEqual(self.themen(), ["Kasse", "Lager"])
        self.assertTrue(all(x["id"] for x in r["themen"]))
        self.assertEqual(self.con.execute("SELECT count(*) FROM thema_fassung f JOIN thema t ON t.id = f.thema_id WHERE t.projekt_id = ?",
                                          (self.pid,)).fetchone()[0], 2)
        with self.assertRaises(aktionen.Ungueltig):                                    # noch einmal: nichts Neues mehr
            self.tun(pfad="kopie/konzept.md", anlegen=True)

    def test_ausserhalb_des_projektordners_und_fehler_als_text(self):
        draussen = os.path.join(self.ordner.name, "fremd.md")
        with open(draussen, "w", encoding="utf-8") as f:
            f.write(KONZEPT)
        with self.assertRaises(aktionen.Ungueltig) as e:
            self.tun(pfad=draussen)
        self.assertIn("nicht im Projektordner", str(e.exception))
        with self.assertRaises(aktionen.Ungueltig) as e:
            self.tun(pfad="../fremd.md")
        self.assertIn("nicht im Projektordner", str(e.exception))
        with self.assertRaises(aktionen.Ungueltig) as e:
            self.tun(pfad="")
        self.assertIn("fehlt", str(e.exception))
        with self.assertRaises(aktionen.Ungueltig) as e:
            self.tun(pfad="kopie/konzept.md", ebene="5")
        self.assertIn("Ebene 5", str(e.exception))
        self.assertEqual(self.themen(), [])

    def test_nur_am_pc(self):
        for kanal in ("netz", "mcp"):
            with self.subTest(kanal=kanal), self.assertRaises(aktionen.Ungueltig):
                self.tun(kanal, pfad="kopie/konzept.md", anlegen=True)
        self.assertEqual(self.themen(), [])


if __name__ == "__main__":
    unittest.main()
