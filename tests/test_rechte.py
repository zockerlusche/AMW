"""A2300 (D2290 Gruppe 3): der Rechte-Kern in amw/rechte.py – je Rolle ein Ja- und ein Nein-Fall; kern.py liefert dieselben Objekte
und verhält sich wie vorher."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import json
import os
import tempfile
import unittest

from amw import db, kern, rechte


class Grund(unittest.TestCase):
    def setUp(self):
        self.ordner = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.con = db.anlegen(os.path.join(self.ordner.name, "t.db"))
        with db.schreiben(self.con):
            self.pid = db.einfuegen(self.con, "projekt", name="P", angelegt_utc=db.jetzt())
        kern.agent_neu(self.con, self.pid, "TL", rolle="lead")
        kern.agent_neu(self.con, self.pid, "CC1", rolle="bauer")
        kern.agent_neu(self.con, self.pid, "CO", rolle="bauer")
        kern.agent_neu(self.con, self.pid, "ALT", rolle="lead")
        with db.schreiben(self.con):
            self.con.execute("UPDATE agent SET entfernt_utc = ? WHERE projekt_id = ? AND kennung = 'ALT'", (db.jetzt(), self.pid))
            self.con.execute("UPDATE projekt SET einstellungen = ? WHERE id = ?", (json.dumps({"co_entwickler": "CO"}), self.pid))

    def tearDown(self):
        self.con.close()
        self.ordner.cleanup()


class Rollen(Grund):
    def test_mensch(self):
        self.assertTrue(rechte.ist_mensch(kern.ENTWICKLER))
        self.assertFalse(rechte.ist_mensch("TL"))
        self.assertFalse(rechte.ist_mensch("entwickler"))                          # Rechte nur mit genau diesem Namen
        self.assertTrue(rechte.ist_mensch_name("ENTWICKLER"))                       # als Name reserviert, groß/klein egal
        self.assertFalse(rechte.ist_mensch_name(None))

    def test_lead(self):
        self.assertTrue(rechte.ist_lead(self.con, self.pid, "TL"))
        self.assertTrue(rechte.ist_lead(self.con, self.pid, kern.ENTWICKLER))      # der Mensch gilt als Lead
        self.assertFalse(rechte.ist_lead(self.con, self.pid, "CC1"))
        self.assertFalse(rechte.ist_lead(self.con, self.pid, "ALT"))               # entfernt: nie Lead (A2000)
        self.assertFalse(rechte.ist_lead(self.con, self.pid, "CC9"))

    def test_mensch_oder_lead(self):
        for wer, ja in (("TL", True), (kern.ENTWICKLER, True), ("CC1", False), ("CO", False), ("AMW", False)):
            with self.subTest(wer=wer):
                self.assertEqual(rechte.mensch_oder_lead(self.con, self.pid, wer), ja)

    def test_co_entwickler(self):
        self.assertEqual(rechte.co_entwickler(self.con, self.pid), "CO")
        self.assertTrue(rechte.ist_co(self.con, self.pid, "CO"))
        self.assertFalse(rechte.ist_co(self.con, self.pid, "TL"))
        self.assertFalse(rechte.ist_co(self.con, self.pid, None))
        with db.schreiben(self.con):
            self.con.execute("UPDATE projekt SET einstellungen = '{kaputt' WHERE id = ?", (self.pid,))
        self.assertIsNone(rechte.co_entwickler(self.con, self.pid))                  # kaputte Einstellung: kein Co

    def test_absender_ohne_agent(self):
        self.assertTrue(rechte.amw_oder_mensch("AMW"))
        self.assertTrue(rechte.amw_oder_mensch(kern.ENTWICKLER))
        self.assertFalse(rechte.amw_oder_mensch("TL"))
        self.assertTrue(rechte.ohne_agent(None))                                      # früherer Entwickler-Kanal: heute immer None
        self.assertFalse(rechte.ohne_agent("CC1"))


class Einstellungen(Grund):
    def test_nur_mensch_wahl(self):
        k = rechte.NUR_MENSCH_WAHL[0]
        self.assertIsNone(rechte.nur_mensch_wahl(kern.ENTWICKLER, k, "an", "aus"))
        self.assertIn("stellt nur der Mensch", rechte.nur_mensch_wahl("TL", k, "an", "aus") or "")
        self.assertIsNone(rechte.nur_mensch_wahl("TL", k, "aus", "aus"))            # unverändert: kein Fehler
        self.assertIsNone(rechte.nur_mensch_wahl("TL", "takt_min", 5, 0))           # keine Nur-Mensch-Einstellung

    def test_lead_statt_mensch(self):
        k = rechte.LEAD_ODER_MENSCH_WAHL[0]
        self.assertTrue(rechte.lead_statt_mensch("TL", k, "auto", "mensch"))
        self.assertFalse(rechte.lead_statt_mensch(kern.ENTWICKLER, k, "auto", "mensch"))
        self.assertFalse(rechte.lead_statt_mensch("TL", k, "auto", "auto"))

    def test_kern_wie_vorher(self):
        """projekt_einstellen: die bisherigen Nur-Mensch-Einstellungen sind seit A3021 für alle Projekte gleich – auch der Mensch stellt
        sie nicht mehr je Projekt; ein Bauer darf gar nichts, der Lead die Lead-oder-Mensch-Werte."""
        for k in rechte.NUR_MENSCH_WAHL:
            self.assertIn(k, kern.GLEICH_FUER_ALLE)
            neu = next(w for w in kern.PROJEKT_WAHL[k] if w != kern.projekt_wahl(self.con, self.pid, k))
            for von in ("TL", kern.ENTWICKLER):
                with self.assertRaises(kern.AmwFehler) as f:
                    kern.projekt_einstellen(self.con, self.pid, von, **{k: neu})
                self.assertIn("gleich für alle Projekte", str(f.exception))
        with self.assertRaises(kern.AmwFehler):
            kern.projekt_einstellen(self.con, self.pid, "CC1", takt_min=5)
        kern.projekt_einstellen(self.con, self.pid, "TL", planer_tagesgrenze_usd="3")   # Lead oder Mensch: der Lead darf


class AusKern(unittest.TestCase):
    def test_dieselben_objekte(self):
        """kern.py entscheidet nicht selbst: ist_lead, ist_co, co_entwickler und die Listen sind die aus rechte.py."""
        for name in ("ist_lead", "ist_co", "co_entwickler", "NUR_MENSCH_WAHL", "LEAD_ODER_MENSCH_WAHL", "LEAD_GRUND", "ENTWICKLER"):
            with self.subTest(name=name):
                self.assertIs(getattr(kern, name), getattr(rechte, name))


if __name__ == "__main__":
    unittest.main()
