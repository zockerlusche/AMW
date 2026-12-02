"""A2154: Format des fertigen Stands (Schnittstelle für A2372–A2374 und A2156). Eine Ansicht besteht aus angemeldeten Bausteinen;
die Antwort hat je Baustein einen Schlüssel, dazu `_stand` (nr, gerechnet_utc, quelle) und `fehlt`, wenn ein Baustein scheitert."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import json
import os
import tempfile
import unittest
from unittest import mock

from amw import db, kern, stand


class Format(unittest.TestCase):
    def setUp(self):
        self.ordner = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.ordner.cleanup)
        self.pfad = os.path.join(self.ordner.name, "amw.db")
        u = mock.patch.dict(os.environ, {"AMW_DB": self.pfad})
        u.start()
        self.addCleanup(u.stop)
        self.con = db.anlegen(self.pfad)
        self.addCleanup(self.con.close)
        with db.schreiben(self.con):
            self.pid = db.einfuegen(self.con, "projekt", name="P", angelegt_utc=db.jetzt())
        kern.agent_neu(self.con, self.pid, "CC1")
        b = mock.patch.dict(stand.BAUSTEINE, {}, clear=True)       # Probe-Ansichten nur in diesem Test
        b.start()
        self.addCleanup(b.stop)
        stand.leeren()
        self.addCleanup(stand.leeren)

    def test_antwort_je_baustein_ein_schluessel_und_stand(self):
        @stand.baustein("probe", "agenten", tabellen=("agent",))
        def agenten(con, pid):
            return [r[0] for r in con.execute("SELECT kennung FROM agent WHERE projekt_id = ?", (pid,))]

        @stand.baustein("probe", "uhr", zeit="abruf")
        def uhr(con, pid):
            return db.jetzt()

        d = stand.lesen(self.con, self.pid, "probe")
        self.assertEqual(list(d), ["agenten", "uhr", "_stand"])            # Reihenfolge der Anmeldung, `_stand` zuletzt
        self.assertEqual(d["agenten"], ["CC1"])
        self.assertEqual(set(d["_stand"]), {"nr", "gerechnet_utc", "quelle"})
        self.assertIn(d["_stand"]["quelle"], stand.QUELLEN)
        self.assertTrue(d["_stand"]["gerechnet_utc"].endswith("Z"))
        json.dumps(d)                                                       # die Antwort geht als JSON zur Seite

    def test_fehler_im_baustein_nur_sein_schluessel(self):
        @stand.baustein("probe", "gut")
        def gut(con, pid):
            return 1

        @stand.baustein("probe", "kaputt")
        def kaputt(con, pid):
            raise RuntimeError("Probe")

        d = stand.lesen(self.con, self.pid, "probe")
        self.assertEqual((d["gut"], d["kaputt"], d["fehlt"]), (1, None, ["kaputt"]))

    def test_anmelden_prueft(self):
        with self.assertRaises(ValueError):
            stand.baustein("probe", "x", zeit="stunde")                      # nur fest, minute, abruf
        for name in ("_stand", "fehlt"):
            with self.assertRaises(ValueError):
                stand.baustein("probe", name)
        stand.baustein("probe", "doppelt")(lambda con, pid: 1)
        with self.assertRaises(ValueError):
            stand.baustein("probe", "doppelt")(lambda con, pid: 2)          # zwei Bausteine, ein Schlüssel – nie still überschreiben

    def test_teil_baustein_gibt_seine_schluessel_dazu(self):
        stand.baustein("probe", "erst")(lambda con, pid: 1)
        stand.baustein("probe", "mehrere", teil=True)(lambda con, pid: {"b": 2, "c": 3})
        stand.baustein("probe", "kein_dict", teil=True)(lambda con, pid: [1])
        d = stand.lesen(self.con, self.pid, "probe")
        self.assertEqual([k for k in d if k != "_stand"], ["erst", "b", "c", "fehlt"])
        self.assertEqual(d["fehlt"], ["kein_dict"])                          # teil=True ohne dict: Fehler des Bausteins

    def test_unbekannte_ansicht(self):
        with self.assertRaises(LookupError):                                 # die Route antwortet dann 404
            stand.lesen(self.con, self.pid, "gibt_es_nicht")


if __name__ == "__main__":
    unittest.main()
