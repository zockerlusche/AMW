"""A2847 (Marcel 12.12. 06:20/06:25, TL #46595): Im Projektordner wird das Projekt erstellt; im Arbeitsordner darunter liegt alles
Temporäre, dort wird auch gelöscht – sonst nirgends. Jeder Agent bekommt beim Start beide Orte genannt (Fenster: Pflicht-Kontext,
Headless: auftrag_p.md), dazu die Regel „Arbeitskopien (git worktree) und Temporäres nur unter <Arbeitsordner>, nie daneben oder unter
einer Laufwerkswurzel.“ – der frühere Satz „Dein Temp-Pfad …“ ist dadurch ersetzt. Fehlt der Arbeitsordner: „Arbeitsordner fehlt –
kein Worktree anlegen, Lead fragen“. Pfade aus den Einstellungen der AMW (Projektordner: „ordner“, Arbeitsordner: platz_wurzel bzw.
pfad_arbeit)."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import json
import os
import tempfile
import unittest
from unittest import mock

from amw import db, kern, planung, rueckmeldung

REGEL = "Arbeitskopien (git worktree) und Temporäres nur unter {a}, nie daneben oder unter einer Laufwerkswurzel."
FEHLT = "Arbeitsordner fehlt – kein Worktree anlegen, Lead fragen"


class Grund(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        self.work = os.path.join(self.tmp.name, "work")
        p = mock.patch.dict(os.environ, {"AMW_WORK": self.work})
        p.start()
        self.addCleanup(p.stop)
        self.con = db.anlegen(os.path.join(self.tmp.name, "t.db"))
        self.addCleanup(self.con.close)
        self.projekt_ordner = os.path.join(self.tmp.name, "shop")
        self.arbeit = os.path.join(self.tmp.name, "shop-work")
        with db.schreiben(self.con):
            self.pid = db.einfuegen(self.con, "projekt", name="Mein Shop", angelegt_utc=db.jetzt(),
                                    einstellungen=json.dumps({"ordner": self.projekt_ordner, "platz_wurzel": self.arbeit}))
        kern.agent_neu(self.con, self.pid, "TL", rolle="lead")
        kern.agent_neu(self.con, self.pid, "CC1")

    def ohne_arbeitsordner(self):
        with db.schreiben(self.con):
            self.con.execute("UPDATE projekt SET einstellungen = ?, pfad_arbeit = NULL WHERE id = ?",
                             (json.dumps({"ordner": self.projekt_ordner}), self.pid))

    def auftrag_p(self):
        aid = planung.schritt_setzen(self.con, self.pid, "TL", titel="Knopf", dateibereich="app/knopf.py")
        return rueckmeldung.auftrag(self.con, self.pid, aid)


class Pflichtkontext(Grund):
    def test_beide_orte_und_die_regel(self):
        text = kern.kontext(self.con, self.pid, "CC1")
        self.assertIn(f"Projektordner: {self.projekt_ordner}", text)
        self.assertIn(f"Arbeitsordner: {self.arbeit}", text)
        self.assertIn(REGEL.format(a=self.arbeit), text)

    def test_der_alte_satz_ist_ersetzt(self):
        self.assertNotIn("Dein Temp-Pfad", kern.kontext(self.con, self.pid, "CC1"))

    def test_pfad_arbeit_wenn_keine_platz_wurzel(self):
        with db.schreiben(self.con):
            self.con.execute("UPDATE projekt SET einstellungen = ?, pfad_arbeit = ? WHERE id = ?",
                             (json.dumps({"ordner": self.projekt_ordner}), self.arbeit, self.pid))
        self.assertIn(f"Arbeitsordner: {self.arbeit}", kern.kontext(self.con, self.pid, "CC1"))

    def test_arbeitsordner_fehlt(self):
        self.ohne_arbeitsordner()
        text = kern.kontext(self.con, self.pid, "CC1")
        self.assertIn(FEHLT, text)
        self.assertNotIn("Arbeitskopien (git worktree)", text)


class TempImArbeitsordner(Grund):
    """P1830 (TL #46786): alles Temporäre liegt im Arbeitsordner des Projekts – der Temp-Ordner (Läufe, Agenten) unter
    <Arbeitsordner>/temp; ohne Arbeitsordner wie bisher unter dem Work-Verzeichnis. Eine Quelle: ordnerregeln.projekte/work."""
    def test_temp_unter_dem_eigenen_arbeitsordner(self):
        from amw import laufdienst
        self.assertEqual(laufdienst.temp_wurzel(self.con, self.pid), os.path.join(self.arbeit, "temp"))
        text = kern.kontext(self.con, self.pid, "CC1")
        self.assertIn(f"Dein Temp-Ordner darin: {os.path.join(self.arbeit, 'temp', 'agenten', 'cc1')}", text)

    def test_ohne_arbeitsordner_wie_bisher(self):
        from amw import laufdienst
        self.ohne_arbeitsordner()
        self.assertEqual(laufdienst.temp_wurzel(self.con, self.pid), os.path.join(self.work, "mein-shop", "temp"))

    def test_eine_quelle_mit_den_ordnerregeln(self):
        from amw import ordnerregeln
        p = next(x for x in ordnerregeln.projekte(self.con) if x["id"] == self.pid)
        self.assertEqual(kern.arbeitsorte(self.con, self.pid), (p["ordner"], ordnerregeln.work(p)))


class AuftragP(Grund):
    def test_gerenderte_vorlage_nennt_beide_pfade_und_die_regel(self):
        text = self.auftrag_p()
        self.assertIn(self.projekt_ordner, text)
        self.assertIn(self.arbeit, text)
        self.assertIn(REGEL.format(a=self.arbeit), text)
        self.assertNotIn("{{", text)                                                         # kein Platzhalter übrig

    def test_arbeitsordner_fehlt(self):
        self.ohne_arbeitsordner()
        text = self.auftrag_p()
        self.assertIn(FEHLT, text)
        self.assertNotIn("{{", text)


if __name__ == "__main__":
    unittest.main()
