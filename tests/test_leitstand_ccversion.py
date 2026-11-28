"""A2227 (Lücke aus D2179): der Leitstand v4 bekommt die eingesetzte Claude-Code-Version und den Stand der Versionsprobe –
nur gelesen aus den Ereignissen von amw.versionsprobe, als Werte ohne Texte."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import json
import os
import tempfile
import unittest
from unittest import mock

from amw import db, leitstand_ccversion as lc, versionsprobe


class Daten(unittest.TestCase):
    def setUp(self):
        self.ordner = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.ordner.cleanup)
        u = mock.patch.dict(os.environ, {"AMW_DB": os.path.join(self.ordner.name, "amw.db"), "LOCALAPPDATA": os.path.join(self.ordner.name, "lad")})
        u.start()
        self.addCleanup(u.stop)
        self.con = db.anlegen(os.environ["AMW_DB"])
        self.addCleanup(self.con.close)
        with db.schreiben(self.con):
            self.pid = db.einfuegen(self.con, "projekt", name="P", angelegt_utc=db.jetzt())

    def ereignis(self, art, **text):
        with db.schreiben(self.con):
            db.einfuegen(self.con, "plan_ereignis", projekt_id=self.pid, zeit_utc=db.jetzt(), von="AMW", art=art, text=json.dumps(text))

    def test_installierte_version_aus_dem_grundbestand(self):
        d = lc.daten(self.con)                     # tests/abschotten setzt AMW_CLAUDE_VERSION auf den Grundbestand
        self.assertEqual(d, {"version": os.environ["AMW_CLAUDE_VERSION"], "geprueft": True, "gesperrt": False,
                             "herkunft": "grundbestand", "probe": None})

    def test_ohne_version(self):
        with mock.patch.object(versionsprobe, "installiert", return_value=None):
            d = lc.daten(self.con)
        self.assertEqual(d, {"version": None, "geprueft": None, "gesperrt": False, "herkunft": None, "probe": None})

    def test_ungeprueft_ohne_probe(self):
        d = lc.daten(self.con, version="9.9.1")
        self.assertEqual((d["version"], d["geprueft"], d["gesperrt"], d["herkunft"], d["probe"]), ("9.9.1", False, True, None, None))

    def test_probe_laeuft(self):
        self.ereignis(versionsprobe.PROBE_ART, version="9.9.2", schritt="angestossen", prozess=4711)
        p = lc.daten(self.con, version="9.9.2")["probe"]
        self.assertEqual(p["zustand"], "laeuft")
        self.assertIsNotNone(p["angestossen_utc"])
        self.assertEqual((p["ende_utc"], p["dokument"], p["lauf"], p["versuche"]), (None, None, None, 1))

    def test_probe_bestanden(self):
        self.ereignis(versionsprobe.PROBE_ART, version="9.9.3", schritt="angestossen")
        self.ereignis(versionsprobe.PROBE_ART, version="9.9.3", schritt="ende", ergebnis="bestanden", dokument=12, lauf=34)
        self.ereignis(versionsprobe.GEPRUEFT_ART, version="9.9.3", dokument=12, lauf=34, von="AMW")
        d = lc.daten(self.con, version="9.9.3")
        self.assertEqual((d["geprueft"], d["gesperrt"], d["herkunft"]), (True, False, "probe"))
        self.assertEqual((d["probe"]["zustand"], d["probe"]["dokument"], d["probe"]["lauf"]), ("bestanden", 12, 34))
        self.assertIsNotNone(d["probe"]["ende_utc"])

    def test_nicht_bestanden_dann_von_hand_frei(self):
        self.ereignis(versionsprobe.PROBE_ART, version="9.9.4", schritt="angestossen")
        self.ereignis(versionsprobe.PROBE_ART, version="9.9.4", schritt="ende", ergebnis="nicht bestanden", dokument=5)
        d = lc.daten(self.con, version="9.9.4")
        self.assertEqual((d["geprueft"], d["gesperrt"], d["herkunft"], d["probe"]["zustand"]), (False, True, None, "nicht bestanden"))
        self.ereignis(versionsprobe.GEPRUEFT_ART, version="9.9.4", von="TL", grund="geprüft von Hand", hand=True)
        d = lc.daten(self.con, version="9.9.4")
        self.assertEqual((d["geprueft"], d["gesperrt"], d["herkunft"], d["probe"]["zustand"]), (True, False, "hand", "nicht bestanden"))

    def test_nur_die_eigene_version_und_ohne_anbieter(self):
        self.ereignis(versionsprobe.PROBE_ART, version="9.9.5", schritt="ende", ergebnis="unklar")
        self.ereignis(versionsprobe.PROBE_ART, version="9.9.6", schritt="angestossen", anbieter="X")
        self.assertIsNone(lc.daten(self.con, version="9.9.6")["probe"])
        self.assertEqual(lc.daten(self.con, version="9.9.5")["probe"]["zustand"], "unklar")

    def test_neuestes_ereignis_gilt(self):
        self.ereignis(versionsprobe.PROBE_ART, version="9.9.7", schritt="angestossen")
        self.ereignis(versionsprobe.PROBE_ART, version="9.9.7", schritt="ende", ergebnis="unklar")
        self.ereignis(versionsprobe.PROBE_ART, version="9.9.7", schritt="angestossen")
        p = lc.daten(self.con, version="9.9.7")["probe"]
        self.assertEqual((p["zustand"], p["versuche"], p["ende_utc"]), ("laeuft", 2, None))

    def test_werte_ohne_texte(self):
        self.ereignis(versionsprobe.PROBE_ART, version="9.9.8", schritt="ende", ergebnis="unklar", gruende=["kein init-Ereignis"])
        d = lc.daten(self.con, version="9.9.8")
        self.assertNotIn("gruende", d["probe"])
        self.assertEqual(set(d), {"version", "geprueft", "gesperrt", "herkunft", "probe"})


if __name__ == "__main__":
    unittest.main()
