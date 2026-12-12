"""A2851 (Marcel 12.12. 06:20/06:25 über TL #46595, PRIO): Im Projektordner wird das Projekt erstellt, im Arbeitsordner liegt alles
Temporäre – sonst nirgends. Hat ein Projekt einen Projektordner, aber keinen Arbeitsordner (platz_wurzel), startet kein Agent und kein
Lauf (Wächter-Regel mit eigenem Text, nicht Regel 9). Stattdessen genau eine Frage an den Menschen in „Für dich“: „Arbeitsordner für
<Projekt> festlegen“ – A = Vorschlag, B = anderer (Eingabe). Vorschlag nach TH169 Fassung 2 (B2987, Marcel 12.12. 06:40):
„<Projektordner>-Arbeit“; gibt es schon einen Ordner „<Projektordner>-work“ (von Marcel angelegt), wird der übernommen. Die Antwort
setzt platz_wurzel über denselben Weg wie die Einstellungen (kern.projekt_einstellen); danach startet es wieder. Ein Projekt ohne
Projektordner bleibt, wie es ist."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import json
import os

from amw import arbeitspaket as ap, betrieb, db, kern, planung, steuerung, waechter
from tests.test_leitstand_daten import Grund


class Arbeitsordner(Grund):
    def setUp(self):
        super().setUp()
        self.wurzel = self.ordner.name
        self.projektordner = os.path.join(self.wurzel, "GlassWorld")
        os.makedirs(self.projektordner)
        self.gw = self.projekt("GlassWorld")
        self.einstellen(self.gw, ordner=self.projektordner)

    def einstellen(self, pid, **werte):
        with db.schreiben(self.con):
            e = json.loads(self.con.execute("SELECT einstellungen FROM projekt WHERE id = ?", (pid,)).fetchone()[0] or "{}")
            self.con.execute("UPDATE projekt SET einstellungen = ? WHERE id = ?", (json.dumps(e | werte), pid))

    def fragen(self, pid):
        return self.con.execute("SELECT id, kurz, optionen FROM frage WHERE projekt_id = ? AND von = 'AMW' AND an = 'entwickler'"
                                " AND status = 'offen' AND kurz LIKE 'Arbeitsordner für%'", (pid,)).fetchall()

    def lauf(self, pid):
        return betrieb.lauf_start(self.con, pid, "CC1", "Probe", schwer=False, speicher_frei=20)

    def test_ohne_arbeitsordner_kein_lauf_kein_agent_und_eine_frage(self):
        for _ in range(2):
            with self.assertRaises(kern.AmwFehler) as e:
                self.lauf(self.gw)
            self.assertIn("Arbeitsordner", str(e.exception))
            self.assertIn("Für dich", str(e.exception))
        with self.assertRaises(kern.AmwFehler) as e:
            steuerung.starten(self.con, self.gw, "CC1")
        self.assertIn("Arbeitsordner", str(e.exception))
        f, = self.fragen(self.gw)                                                 # genau eine Frage, auch nach drei Versuchen
        self.assertEqual(f["kurz"], "Arbeitsordner für GlassWorld festlegen")
        opt = {o["kenn"]: o["text"] for o in json.loads(f["optionen"])}
        self.assertEqual(sorted(opt), ["A", "B"])
        self.assertIn(self.projektordner + "-Arbeit", opt["A"])                  # TH169 F2: Vorschlag „-Arbeit“
        self.assertEqual(self.con.execute("SELECT count(*) FROM lauf WHERE projekt_id = ?", (self.gw,)).fetchone()[0], 0)

    def test_waechter_eigene_regel(self):
        aid = planung.schritt_setzen(self.con, self.gw, "TL", titel="Headless", groesse="S", art="mechanisch")
        ap.setzen(self.con, self.gw, "TL", aid, art="p")
        r = waechter.pruefen(self.con, self.gw, aid, limit=0)
        self.assertFalse(r["ok"])
        self.assertNotEqual(r["regel"], 9)
        self.assertEqual(r["regel"], waechter.ARBEITSORDNER)
        self.assertIn("Arbeitsordner", r["grund"])

    def test_antwort_a_setzt_den_vorschlag_dann_startet_es(self):
        with self.assertRaises(kern.AmwFehler):
            self.lauf(self.gw)
        f, = self.fragen(self.gw)
        kern.frage_antworten(self.con, self.gw, f["id"], "option", "A", "workbench", von=kern.ENTWICKLER)
        e = json.loads(self.con.execute("SELECT einstellungen FROM projekt WHERE id = ?", (self.gw,)).fetchone()[0])
        self.assertEqual(e["platz_wurzel"], self.projektordner + "-Arbeit")
        self.assertTrue(os.path.isdir(self.projektordner + "-Arbeit"))
        self.assertTrue(self.lauf(self.gw))                                      # jetzt geht es
        self.assertEqual(self.fragen(self.gw), [])

    def test_vorhandener_work_ordner_wird_uebernommen(self):
        os.makedirs(self.projektordner + "-work")                                # von Marcel selbst angelegt
        with self.assertRaises(kern.AmwFehler):
            self.lauf(self.gw)
        f, = self.fragen(self.gw)
        self.assertIn(self.projektordner + "-work", {o["kenn"]: o["text"] for o in json.loads(f["optionen"])}["A"])
        kern.frage_antworten(self.con, self.gw, f["id"], "option", "A", "workbench", von=kern.ENTWICKLER)
        e = json.loads(self.con.execute("SELECT einstellungen FROM projekt WHERE id = ?", (self.gw,)).fetchone()[0])
        self.assertEqual(e["platz_wurzel"], self.projektordner + "-work")

    def test_antwort_b_mit_eigenem_ordner(self):
        with self.assertRaises(kern.AmwFehler):
            self.lauf(self.gw)
        f, = self.fragen(self.gw)
        eigen = os.path.join(self.wurzel, "arbeit", "gw")
        kern.frage_antworten(self.con, self.gw, f["id"], "text", eigen, "workbench", von=kern.ENTWICKLER)
        e = json.loads(self.con.execute("SELECT einstellungen FROM projekt WHERE id = ?", (self.gw,)).fetchone()[0])
        self.assertEqual(e["platz_wurzel"], eigen)
        self.assertTrue(self.lauf(self.gw))

    def test_antwort_b_als_option_mit_anmerkung(self):
        with self.assertRaises(kern.AmwFehler):
            self.lauf(self.gw)
        f, = self.fragen(self.gw)
        eigen = os.path.join(self.wurzel, "arbeit2")
        kern.frage_antworten(self.con, self.gw, f["id"], "option", "B", "workbench", von=kern.ENTWICKLER, anmerkung=eigen)
        e = json.loads(self.con.execute("SELECT einstellungen FROM projekt WHERE id = ?", (self.gw,)).fetchone()[0])
        self.assertEqual(e["platz_wurzel"], eigen)

    def test_projekt_ohne_projektordner_wie_bisher(self):
        ohne = self.projekt("Notizen")
        self.assertTrue(self.lauf(ohne))
        self.assertEqual(self.fragen(ohne), [])


if __name__ == "__main__":
    import unittest
    unittest.main()
