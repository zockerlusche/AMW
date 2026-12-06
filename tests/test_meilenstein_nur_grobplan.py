"""A2517 (Marcel 12:17, TL #41394): neue Meilensteine nur über die Grobplanung. „bogen neu“ eines Agenten (auch des Leads) legt den
Meilenstein als Vorschlag an – er steht im Grobplan und wartet auf die Grob-Freigabe; nur der Mensch legt direkt an. Das Grobplan-Ja
und der Planer legen weiter direkt an (sie sind das Ja des Menschen). Für alle Projekte."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import os
import tempfile
import unittest
from unittest import mock

from amw import db, kern, planansicht, planung


class Grund(unittest.TestCase):
    def setUp(self):
        self.ordner = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.ordner.cleanup)
        u = mock.patch.dict(os.environ, {"AMW_DB": os.path.join(self.ordner.name, "amw.db")})
        u.start()
        self.addCleanup(u.stop)
        self.con = db.anlegen(os.environ["AMW_DB"])
        self.addCleanup(self.con.close)
        with db.schreiben(self.con):
            self.pid = db.einfuegen(self.con, "projekt", name="P", angelegt_utc=db.jetzt())
        kern.agent_neu(self.con, self.pid, "TL", rolle="lead")
        kern.agent_neu(self.con, self.pid, "CC1")

    def an(self, wer):
        return [r["kurz"] for r in self.con.execute(
            "SELECT n.kurz FROM nachricht n JOIN empfang e ON e.nachricht_id = n.id WHERE e.agent = ? ORDER BY n.id", (wer,))]


class Vorschlag(Grund):
    def test_lead_und_agent_schlagen_vor(self):
        for wer in ("TL", "CC1"):
            bid = planung.bogen_neu(self.con, self.pid, wer, f"Neu von {wer}", ziel="TH1")
            self.assertTrue(planung.ist_vorschlag(self.con, self.pid, bid), wer)
            self.assertEqual(planung.bogen_zeile(self.con, self.pid, bid)["status"], "geplant")
            self.assertTrue(next(m for m in planansicht.daten(self.con, self.pid)["meilensteine"] if m["id"] == bid)["vorschlag"])
        self.assertTrue(any("Vorschlag" in k for k in self.an("TL")))                    # der Lead erfährt den Vorschlag eines Agenten

    def test_mensch_legt_direkt_an(self):
        bid = planung.bogen_neu(self.con, self.pid, kern.ENTWICKLER, "Direkt")
        self.assertFalse(planung.ist_vorschlag(self.con, self.pid, bid))

    def test_freigabe_macht_aus_dem_vorschlag_einen_meilenstein(self):
        bid = planung.bogen_neu(self.con, self.pid, "TL", "Neu")
        planansicht.freigeben(self.con, self.pid, kern.ENTWICKLER, bid, "grob")
        self.assertFalse(planung.ist_vorschlag(self.con, self.pid, bid))

    def test_lead_gibt_seinen_vorschlag_nicht_selbst_frei(self):
        bid = planung.bogen_neu(self.con, self.pid, "TL", "Neu")
        with self.assertRaises(kern.AmwFehler):                                          # Vorgabe grobplan_freigabe = mensch
            planansicht.freigeben(self.con, self.pid, "TL", bid, "grob")
        self.assertTrue(planung.ist_vorschlag(self.con, self.pid, bid))

    def test_vorschlag_gibt_immer_der_mensch_frei(self):
        """TL #41621: auch mit grobplan_freigabe = co+lead – einen Vorschlag gibt nur der Mensch frei."""
        kern.agent_neu(self.con, self.pid, "Co")
        kern.projekt_einstellen(self.con, self.pid, kern.ENTWICKLER, co_entwickler="Co", grobplan_freigabe="co+lead")
        bid = planung.bogen_neu(self.con, self.pid, "TL", "Neu")
        for wer in ("TL", "Co"):
            with self.assertRaisesRegex(kern.AmwFehler, "nur der Mensch"):
                planansicht.freigeben(self.con, self.pid, wer, bid, "grob")
        direkt = planung.bogen_neu(self.con, self.pid, kern.ENTWICKLER, "Direkt")
        planansicht.freigeben(self.con, self.pid, "TL", direkt, "grob")                 # sonst gilt die Regel des Projekts weiter

    def test_direkt_fuer_grobplan_ja_und_planer(self):
        bid = planung.bogen_neu(self.con, self.pid, "TL", "Aus dem Grobplan", direkt=True)
        self.assertFalse(planung.ist_vorschlag(self.con, self.pid, bid))


if __name__ == "__main__":
    unittest.main()
