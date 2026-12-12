"""Richtlinien in der Datenbank (Paket 2867, TH195 Punkt 5 und 15): eine Tabelle für die Arbeitsregeln eines Projekts (KR), die
Grundregeln der Vorlage und die beiden festen Regelsätze des Headless-Auftrags (auftrag_p.md, A2708) – jede mit Fassung und Verlauf.
Der Import übernimmt den heutigen Wortlaut unverändert; Ändern schreibt eine neue Fassung, die alte bleibt im Verlauf."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner

from amw import db, regelwerk, richtlinien_db as rl
from tests.test_projekte import ZweiProjekte

SATZ_1 = "Baue nur, was im Ziel steht – nichts Sichtbares dazu, nichts weglassen, was nicht ausdrücklich weg soll."
SATZ_2 = "Klarstellungen und Nachträge im Ziel gehen vor dem Titel."


class Grund(ZweiProjekte):
    def regel(self, pid, nr, text, vorlage=None, ebene="arbeit"):
        with db.schreiben(self.con):
            db.einfuegen(self.con, "regel", ebene=ebene, projekt_id=pid, nr=nr, text=text, vorlage=vorlage, stand_utc=db.jetzt())

    def setUp(self):
        super().setUp()
        self.regel(self.a, 1, "Versionen. Shop: jede Auslieferung bekommt eine Version.", "G1/7")
        self.regel(self.a, 9, "Das Wort des Menschen gilt wörtlich. Shop: seine Aussagen wörtlich erfassen.", "G9/7")
        self.regel(self.a, 12, "Eigene Regel. Nur im Shop – mit einem langen Rest, der in der Kurzform nicht steht.")
        self.regel(self.b, 1, "Versionen. Spiel: eigene Fassung.", "G1/7")


class Import(Grund):
    def test_ohne_import_leer_und_ohne_tabelle_kein_fehler(self):
        self.assertEqual(rl.liste(self.con), [])
        self.assertIsNone(rl.lesen(self.con, "G1"))
        self.assertEqual(rl.kurzform(self.con, self.a), "")

    def test_grundregeln_unveraendert(self):
        rl.importieren(self.con)
        vorlage = regelwerk.vorlage("de")
        g = rl.liste(self.con, art=rl.GRUNDREGEL)
        self.assertEqual([r["kennung"] for r in g], [r["nr"] for r in vorlage["regeln"]])
        for r, v in zip(g, vorlage["regeln"]):
            self.assertEqual((r["titel"], r["text"], r["fassung"]), (v["titel"], v["text"], 1))
            self.assertIsNone(r["projekt_id"])

    def test_die_beiden_regelsaetze_aus_auftrag_p(self):
        rl.importieren(self.con)
        a = rl.liste(self.con, art=rl.AUFTRAG)
        self.assertEqual([r["text"] for r in a], [SATZ_1, SATZ_2])
        with open(rl.AUFTRAG_VORLAGE, encoding="utf-8") as f:
            vorlage = f.read()
        for r in a:
            self.assertIn(f"- {r['text']}\n", vorlage)                           # Wortlaut genau wie in der Vorlage

    def test_kr_je_projekt_im_wortlaut(self):
        rl.importieren(self.con, self.a)
        rl.importieren(self.con, self.b)
        shop = rl.liste(self.con, self.a, art=rl.KR)
        self.assertEqual([r["kennung"] for r in shop], ["KR1", "KR9", "KR12"])
        self.assertEqual(rl.lesen(self.con, "KR9", self.a)["text"], "Das Wort des Menschen gilt wörtlich. Shop: seine Aussagen wörtlich erfassen.")
        self.assertEqual(rl.lesen(self.con, "KR9", self.a)["quelle"], "G9/7")
        self.assertEqual(rl.lesen(self.con, "KR1", self.b)["text"], "Versionen. Spiel: eigene Fassung.")
        self.assertIsNone(rl.lesen(self.con, "KR9", self.b))                    # Projekte bleiben getrennt

    def test_nur_arbeitsregeln_als_kr(self):
        self.regel(self.a, 1, "Projektregel. Gehört nicht zu den KR.", ebene="projekt")
        rl.importieren(self.con, self.a)
        self.assertNotIn("Projektregel. Gehört nicht zu den KR.", [r["text"] for r in rl.liste(self.con, self.a, art=rl.KR)])

    def test_zweiter_import_aendert_nichts(self):
        n = rl.importieren(self.con, self.a)
        self.assertEqual(n, len(regelwerk.vorlage("de")["regeln"]) + 2 + 3)
        rl.aendern(self.con, "KR9", "Neu gefasst.", "TL", pid=self.a)
        self.assertEqual(rl.importieren(self.con, self.a), 0)
        self.assertEqual(rl.lesen(self.con, "KR9", self.a)["text"], "Neu gefasst.")   # eine geänderte Fassung bleibt


class Fassungen(Grund):
    def setUp(self):
        super().setUp()
        rl.importieren(self.con, self.a)

    def test_aendern_gibt_neue_fassung_und_verlauf(self):
        alt = rl.lesen(self.con, "G9")["text"]
        self.assertEqual(rl.aendern(self.con, "G9", "Neuer Wortlaut.", "TL", grund="TH195"), 2)
        r = rl.lesen(self.con, "G9")
        self.assertEqual((r["text"], r["fassung"]), ("Neuer Wortlaut.", 2))
        v = rl.verlauf(self.con, "G9")
        self.assertEqual([(x["fassung"], x["text"]) for x in v], [(1, alt), (2, "Neuer Wortlaut.")])
        self.assertEqual((v[1]["von"], v[1]["grund"]), ("TL", "TH195"))

    def test_fassung_lesen(self):
        alt = rl.lesen(self.con, "KR1", self.a)["text"]
        rl.aendern(self.con, "KR1", "Zweite.", "TL", pid=self.a)
        rl.aendern(self.con, "KR1", "Dritte.", "TL", pid=self.a)
        self.assertEqual(rl.lesen(self.con, "KR1", self.a, fassung=1)["text"], alt)
        self.assertEqual(rl.lesen(self.con, "KR1", self.a, fassung=2)["text"], "Zweite.")
        self.assertEqual(rl.lesen(self.con, "KR1", self.a)["fassung"], 3)
        self.assertIsNone(rl.lesen(self.con, "KR1", self.a, fassung=9))

    def test_gleicher_wortlaut_keine_neue_fassung(self):
        r = rl.lesen(self.con, "AP1")
        with self.assertRaises(ValueError):
            rl.aendern(self.con, "AP1", r["text"], "TL")
        self.assertEqual(len(rl.verlauf(self.con, "AP1")), 1)

    def test_leer_oder_unbekannt_abgewiesen(self):
        with self.assertRaises(ValueError):
            rl.aendern(self.con, "G1", "   ", "TL")
        with self.assertRaises(LookupError):
            rl.aendern(self.con, "KR77", "Text.", "TL", pid=self.a)

    def test_titel_aendern(self):
        rl.aendern(self.con, "G1", "Neuer Text.", "TL", titel="Neuer Titel")
        self.assertEqual(rl.lesen(self.con, "G1")["titel"], "Neuer Titel")
        self.assertEqual(rl.lesen(self.con, "G1", fassung=1)["titel"], regelwerk.vorlage("de")["regeln"][0]["titel"])


class Kurzform(Grund):
    def setUp(self):
        super().setUp()
        rl.importieren(self.con, self.a)

    def test_regelsaetze_im_wortlaut_kr_als_titel(self):
        k = rl.kurzform(self.con, self.a)
        self.assertIn(f"- {SATZ_1}", k)
        self.assertIn(f"- {SATZ_2}", k)
        self.assertIn("KR1 Versionen", k)
        self.assertIn("KR12 Eigene Regel", k)
        self.assertNotIn("langen Rest", k)
        self.assertNotIn("Spiel", k)

    def test_wortlaut_regeln_ganz(self):
        self.assertIn("KR9 im Wortlaut: Das Wort des Menschen gilt wörtlich. Shop: seine Aussagen wörtlich erfassen.",
                      rl.kurzform(self.con, self.a))

    def test_kurzform_zeigt_die_geltende_fassung(self):
        rl.aendern(self.con, "AP2", "Klarstellungen im Ziel gehen vor.", "TL")
        k = rl.kurzform(self.con, self.a)
        self.assertIn("- Klarstellungen im Ziel gehen vor.", k)
        self.assertNotIn(SATZ_2, k)


if __name__ == "__main__":
    import unittest
    unittest.main()
