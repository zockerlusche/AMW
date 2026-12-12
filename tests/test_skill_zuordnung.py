"""A2871 (TH195 Zuständigkeit): Zuordnung je Projekt – Tätigkeit/Paketart bzw. Rolle → genau ein Skill.

Je Projekt wird festgelegt, welcher Skill für welchen Wert einer Kategorie gilt. „Paketart“ heißt wie in A2876: der Wert aus
paket.pakettyp, abgelegt in der Kategorie Tätigkeit. Festlegen darf man nur Skills, die zum Projekt passen – nach ihrer Ebene
(allgemein | projektart | projekt) und ihren Kategorien. skill_fuer(projekt, paketart) schlägt nur nach und entscheidet nichts
neu: genau ein Skill oder keiner."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import json
import os
import tempfile
import unittest
from unittest import mock

from amw import db, skill_sammlung as ss, skill_zuordnung as sz


def _skill(con, name, taetigkeit=("normal",), rolle=(), projektart=(), ebene="allgemein", projekte=None):
    return ss.anlegen(con, name, wofuer=f"Hilft bei {name}.", art="regel", inhalt=f"# {name}",
                      kategorien={"taetigkeit": list(taetigkeit), "rolle": list(rolle), "projektart": list(projektart)},
                      ebene=ebene, projekte=projekte)


def _da(s):
    """Ein Ergebnis, das da sein muss – None lässt den Test scheitern."""
    assert s is not None
    return s


class Grund(unittest.TestCase):
    def setUp(self):
        self.ordner = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.ordner.cleanup)
        self.pfad = os.path.join(self.ordner.name, "daten", "amw.db")
        self.con = db.anlegen(self.pfad)
        self.addCleanup(self.con.close)
        p = mock.patch.object(db, "db_pfad", lambda: self.pfad)
        p.start()
        self.addCleanup(p.stop)
        with db.schreiben(self.con):
            self.pid = db.einfuegen(self.con, "projekt", name="P", angelegt_utc=db.jetzt(),
                                    einstellungen=json.dumps({"projektart": "web", "takt_min": 5}))
            self.pid2 = db.einfuegen(self.con, "projekt", name="Q", angelegt_utc=db.jetzt())

    def einstellungen(self, pid):
        return json.loads(self.con.execute("SELECT einstellungen FROM projekt WHERE id = ?", (pid,)).fetchone()[0])


class Nachschlagen(Grund):
    def test_ohne_zuordnung_keiner(self):
        _skill(self.con, "tests-zuerst")
        self.assertIsNone(sz.skill_fuer(self.con, self.pid, "normal"))     # ein passender Skill allein ist noch keine Zuordnung

    def test_festgelegt_genau_dieser(self):
        sid = _skill(self.con, "tests-zuerst", taetigkeit=["test-schreiben"])
        sz.festlegen(self.con, self.pid, "taetigkeit", "test-schreiben", "tests-zuerst")
        s = sz.skill_fuer(self.con, self.pid, "test-schreiben")
        assert s is not None
        self.assertEqual((s["id"], s["name"]), (sid, "tests-zuerst"))
        self.assertIsNone(sz.skill_fuer(self.con, self.pid, "normal"))     # andere Paketart: keiner
        self.assertIsNone(sz.skill_fuer(self.con, self.pid2, "test-schreiben"))   # anderes Projekt: keiner

    def test_je_projekt_eigene_zuordnung(self):
        _skill(self.con, "a")
        _skill(self.con, "b")
        sz.festlegen(self.con, self.pid, "taetigkeit", "normal", "a")
        sz.festlegen(self.con, self.pid2, "taetigkeit", "normal", "b")
        self.assertEqual(_da(sz.skill_fuer(self.con, self.pid, "normal"))["name"], "a")
        self.assertEqual(_da(sz.skill_fuer(self.con, self.pid2, "normal"))["name"], "b")

    def test_neu_festlegen_ersetzt_nie_zwei(self):
        _skill(self.con, "a")
        _skill(self.con, "b")
        sz.festlegen(self.con, self.pid, "taetigkeit", "normal", "a")
        sz.festlegen(self.con, self.pid, "taetigkeit", "normal", "b")
        self.assertEqual(_da(sz.skill_fuer(self.con, self.pid, "normal"))["name"], "b")
        self.assertEqual(sz.zuordnung(self.con, self.pid)["taetigkeit"], {"normal": _da(ss.lesen(self.con, "b"))["id"]})

    def test_aufheben(self):
        _skill(self.con, "a")
        sz.festlegen(self.con, self.pid, "taetigkeit", "normal", "a")
        sz.festlegen(self.con, self.pid, "taetigkeit", "normal", None)
        self.assertIsNone(sz.skill_fuer(self.con, self.pid, "normal"))
        self.assertEqual(sz.zuordnung(self.con, self.pid), {"taetigkeit": {}, "rolle": {}})

    def test_liefert_aktuelle_fassung(self):
        _skill(self.con, "a")
        sz.festlegen(self.con, self.pid, "taetigkeit", "normal", "a")
        ss.aendern(self.con, "a", inhalt="# neu")
        self.assertEqual(_da(sz.skill_fuer(self.con, self.pid, "normal"))["inhalt"], "# neu")

    def test_entscheidet_nichts_neu(self):
        """Nach dem Festlegen wird nicht nachgeprüft oder umgewählt – auch wenn der Skill die Paketart nicht mehr führt."""
        _skill(self.con, "a")
        _skill(self.con, "b")
        sz.festlegen(self.con, self.pid, "taetigkeit", "normal", "a")
        ss.aendern(self.con, "a", kategorien={"taetigkeit": ["test-ergaenzen"]})
        self.assertEqual(_da(sz.skill_fuer(self.con, self.pid, "normal"))["name"], "a")

    def test_paketart_wie_pakettyp(self):
        from amw import arbeitspaket
        _skill(self.con, "alle", taetigkeit=arbeitspaket.PAKETTYPEN)
        for typ in arbeitspaket.PAKETTYPEN:
            sz.festlegen(self.con, self.pid, "taetigkeit", typ, "alle")
            self.assertEqual(_da(sz.skill_fuer(self.con, self.pid, typ))["name"], "alle")
        with self.assertRaises(ValueError):
            sz.skill_fuer(self.con, self.pid, "umsetzung")                 # keine zweite Bedeutung von „Paketart“

    def test_rolle_nachschlagen(self):
        _skill(self.con, "lead-hilfe", taetigkeit=[], rolle=["lead"])
        sz.festlegen(self.con, self.pid, "rolle", "lead", "lead-hilfe")
        self.assertEqual(_da(sz.nachschlagen(self.con, self.pid, "rolle", "lead"))["name"], "lead-hilfe")
        self.assertIsNone(sz.nachschlagen(self.con, self.pid, "rolle", "arbeiter"))
        self.assertIsNone(sz.skill_fuer(self.con, self.pid, "normal"))

    def test_andere_einstellungen_bleiben(self):
        _skill(self.con, "a")
        sz.festlegen(self.con, self.pid, "taetigkeit", "normal", "a")
        e = self.einstellungen(self.pid)
        self.assertEqual((e["projektart"], e["takt_min"]), ("web", 5))


class Festlegen(Grund):
    def test_ebene_allgemein_passt_ueberall(self):
        _skill(self.con, "a")
        sz.festlegen(self.con, self.pid2, "taetigkeit", "normal", "a")
        self.assertEqual(_da(sz.skill_fuer(self.con, self.pid2, "normal"))["name"], "a")

    def test_ebene_projektart_nur_bei_passender_projektart(self):
        _skill(self.con, "web-skill", projektart=["web"], ebene="projektart")
        sz.festlegen(self.con, self.pid, "taetigkeit", "normal", "web-skill")    # P ist web
        with self.assertRaises(ValueError):
            sz.festlegen(self.con, self.pid2, "taetigkeit", "normal", "web-skill")   # Q hat keine Projektart
        self.assertIsNone(sz.skill_fuer(self.con, self.pid2, "normal"))

    def test_ebene_projekt_nur_fuer_zugeordnete_projekte(self):
        _skill(self.con, "nur-p", ebene="projekt", projekte=[self.pid])
        sz.festlegen(self.con, self.pid, "taetigkeit", "normal", "nur-p")
        with self.assertRaises(ValueError):
            sz.festlegen(self.con, self.pid2, "taetigkeit", "normal", "nur-p")

    def test_skill_muss_den_wert_fuehren(self):
        _skill(self.con, "a", taetigkeit=["normal"])
        with self.assertRaises(ValueError):
            sz.festlegen(self.con, self.pid, "taetigkeit", "test-schreiben", "a")
        with self.assertRaises(ValueError):
            sz.festlegen(self.con, self.pid, "rolle", "lead", "a")

    def test_ungueltiges(self):
        _skill(self.con, "a")
        with self.assertRaises(ValueError):
            sz.festlegen(self.con, self.pid, "projektart", "web", "a")     # Projektart ist Ebene, keine Zuordnungs-Kategorie
        with self.assertRaises(LookupError):
            sz.festlegen(self.con, self.pid, "taetigkeit", "normal", "gibt-es-nicht")
        with self.assertRaises(LookupError):
            sz.festlegen(self.con, 999, "taetigkeit", "normal", "a")
        with self.assertRaises(LookupError):
            sz.skill_fuer(self.con, 999, "normal")
        self.assertEqual(sz.zuordnung(self.con, self.pid), {"taetigkeit": {}, "rolle": {}})

    def test_per_id(self):
        sid = _skill(self.con, "a")
        sz.festlegen(self.con, self.pid, "taetigkeit", "normal", sid)
        self.assertEqual(_da(sz.skill_fuer(self.con, self.pid, "normal"))["id"], sid)


if __name__ == "__main__":
    unittest.main()
