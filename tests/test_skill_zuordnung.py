"""A2871 (TH195 Zuständigkeit): Zuordnung je Projekt – Tätigkeit/Paketart bzw. Rolle → genau ein Skill.

Je Projekt wird festgelegt, welcher Skill für welchen Wert einer Kategorie gilt. „Paketart“ ist seit A2967 (TH195 Fassung 10
Punkt 7/16) die inhaltliche Art der Aufgabe (aufgabe.art, empfehlung.ARTEN), abgelegt in der Kategorie Tätigkeit – nicht mehr der
technische Pakettyp (paket.pakettyp). Festlegen darf man nur Skills, die zum Projekt passen – nach ihrer Ebene
(allgemein | projektart | projekt) und ihren Kategorien. skill_fuer(projekt, art) schlägt nur nach und entscheidet nichts
neu: genau ein Skill oder keiner; ohne Art keiner."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import json
import os
import tempfile
import unittest
from unittest import mock

from amw import db, skill_sammlung as ss, skill_zuordnung as sz


def _skill(con, name, taetigkeit=("oberflaeche",), rolle=(), projektart=(), ebene="allgemein", projekte=None):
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
        self.assertIsNone(sz.skill_fuer(self.con, self.pid, "oberflaeche"))     # ein passender Skill allein ist noch keine Zuordnung

    def test_festgelegt_genau_dieser(self):
        sid = _skill(self.con, "tests-zuerst", taetigkeit=["konzept"])
        sz.festlegen(self.con, self.pid, "taetigkeit", "konzept", "tests-zuerst")
        s = sz.skill_fuer(self.con, self.pid, "konzept")
        assert s is not None
        self.assertEqual((s["id"], s["name"]), (sid, "tests-zuerst"))
        self.assertIsNone(sz.skill_fuer(self.con, self.pid, "oberflaeche"))     # andere Paketart: keiner
        self.assertIsNone(sz.skill_fuer(self.con, self.pid2, "konzept"))   # anderes Projekt: keiner

    def test_zeit_der_zuordnung_wird_gemerkt(self):
        """A3094: festlegen speichert die Zeit; aufheben löscht sie; die Schnittstelle von nachschlagen bleibt."""
        _skill(self.con, "tests-zuerst", taetigkeit=("konzept",))
        self.assertIsNone(sz.seit(self.con, self.pid, "taetigkeit", "konzept"))
        sz.festlegen(self.con, self.pid, "taetigkeit", "konzept", "tests-zuerst")
        self.assertTrue(sz.seit(self.con, self.pid, "taetigkeit", "konzept"))
        self.assertEqual(_da(sz.nachschlagen(self.con, self.pid, "taetigkeit", "konzept"))["name"], "tests-zuerst")
        sz.festlegen(self.con, self.pid, "taetigkeit", "konzept", None)
        self.assertIsNone(sz.seit(self.con, self.pid, "taetigkeit", "konzept"))

    def test_je_projekt_eigene_zuordnung(self):
        _skill(self.con, "a")
        _skill(self.con, "b")
        sz.festlegen(self.con, self.pid, "taetigkeit", "oberflaeche", "a")
        sz.festlegen(self.con, self.pid2, "taetigkeit", "oberflaeche", "b")
        self.assertEqual(_da(sz.skill_fuer(self.con, self.pid, "oberflaeche"))["name"], "a")
        self.assertEqual(_da(sz.skill_fuer(self.con, self.pid2, "oberflaeche"))["name"], "b")

    def test_neu_festlegen_ersetzt_nie_zwei(self):
        _skill(self.con, "a")
        _skill(self.con, "b")
        sz.festlegen(self.con, self.pid, "taetigkeit", "oberflaeche", "a")
        sz.festlegen(self.con, self.pid, "taetigkeit", "oberflaeche", "b")
        self.assertEqual(_da(sz.skill_fuer(self.con, self.pid, "oberflaeche"))["name"], "b")
        self.assertEqual(sz.zuordnung(self.con, self.pid)["taetigkeit"], {"oberflaeche": _da(ss.lesen(self.con, "b"))["id"]})

    def test_aufheben(self):
        _skill(self.con, "a")
        sz.festlegen(self.con, self.pid, "taetigkeit", "oberflaeche", "a")
        sz.festlegen(self.con, self.pid, "taetigkeit", "oberflaeche", None)
        self.assertIsNone(sz.skill_fuer(self.con, self.pid, "oberflaeche"))
        self.assertEqual(sz.zuordnung(self.con, self.pid), {"taetigkeit": {}, "rolle": {}})

    def test_liefert_aktuelle_fassung(self):
        _skill(self.con, "a")
        sz.festlegen(self.con, self.pid, "taetigkeit", "oberflaeche", "a")
        ss.aendern(self.con, "a", inhalt="# neu")
        self.assertEqual(_da(sz.skill_fuer(self.con, self.pid, "oberflaeche"))["inhalt"], "# neu")

    def test_entscheidet_nichts_neu(self):
        """Nach dem Festlegen wird nicht nachgeprüft oder umgewählt – auch wenn der Skill die Paketart nicht mehr führt."""
        _skill(self.con, "a")
        _skill(self.con, "b")
        sz.festlegen(self.con, self.pid, "taetigkeit", "oberflaeche", "a")
        ss.aendern(self.con, "a", kategorien={"taetigkeit": ["text"]})
        self.assertEqual(_da(sz.skill_fuer(self.con, self.pid, "oberflaeche"))["name"], "a")

    def test_paketart_ist_die_art_der_aufgabe(self):
        from amw import empfehlung
        _skill(self.con, "alle", taetigkeit=empfehlung.ARTEN)
        for art in empfehlung.ARTEN:
            sz.festlegen(self.con, self.pid, "taetigkeit", art, "alle")
            self.assertEqual(_da(sz.skill_fuer(self.con, self.pid, art))["name"], "alle")
        self.assertNotIn("pruefung", empfehlung.ARTEN)                     # Prüfung ist keine Art einer Aufgabe

    def test_pakettyp_abgewiesen(self):
        """A2967: der technische Pakettyp ist keine Paketart mehr – weder beim Festlegen noch beim Nachschlagen."""
        from amw import arbeitspaket
        _skill(self.con, "alt", taetigkeit=arbeitspaket.PAKETTYPEN)
        for typ in arbeitspaket.PAKETTYPEN:
            with self.assertRaises(ValueError):
                sz.festlegen(self.con, self.pid, "taetigkeit", typ, "alt")
            with self.assertRaises(ValueError):
                sz.skill_fuer(self.con, self.pid, typ)
        with self.assertRaises(ValueError):
            sz.skill_fuer(self.con, self.pid, "pruefung")
        self.assertEqual(sz.zuordnung(self.con, self.pid), {"taetigkeit": {}, "rolle": {}})

    def test_ohne_art_kein_skill_kein_fehler(self):
        _skill(self.con, "a")
        sz.festlegen(self.con, self.pid, "taetigkeit", "oberflaeche", "a")
        for leer in (None, "", "  "):
            self.assertIsNone(sz.skill_fuer(self.con, self.pid, leer))

    def test_keine_zweite_liste(self):
        """Die gültigen Werte kommen aus der vorhandenen Liste der Aufgabenarten; die Pakettyp-Liste wird nicht mehr gelesen."""
        import inspect
        quelle = inspect.getsource(sz)
        self.assertNotIn("PAKETTYPEN", quelle)
        self.assertNotIn("arbeitspaket", quelle)
        self.assertIn("empfehlung", quelle)

    def test_rolle_nachschlagen(self):
        _skill(self.con, "lead-hilfe", taetigkeit=[], rolle=["lead"])
        sz.festlegen(self.con, self.pid, "rolle", "lead", "lead-hilfe")
        self.assertEqual(_da(sz.nachschlagen(self.con, self.pid, "rolle", "lead"))["name"], "lead-hilfe")
        self.assertIsNone(sz.nachschlagen(self.con, self.pid, "rolle", "arbeiter"))
        self.assertIsNone(sz.skill_fuer(self.con, self.pid, "oberflaeche"))

    def test_andere_einstellungen_bleiben(self):
        _skill(self.con, "a")
        sz.festlegen(self.con, self.pid, "taetigkeit", "oberflaeche", "a")
        e = self.einstellungen(self.pid)
        self.assertEqual((e["projektart"], e["takt_min"]), ("web", 5))


class Festlegen(Grund):
    def test_ebene_allgemein_passt_ueberall(self):
        _skill(self.con, "a")
        sz.festlegen(self.con, self.pid2, "taetigkeit", "oberflaeche", "a")
        self.assertEqual(_da(sz.skill_fuer(self.con, self.pid2, "oberflaeche"))["name"], "a")

    def test_ebene_projektart_nur_bei_passender_projektart(self):
        _skill(self.con, "web-skill", projektart=["web"], ebene="projektart")
        sz.festlegen(self.con, self.pid, "taetigkeit", "oberflaeche", "web-skill")    # P ist web
        with self.assertRaises(ValueError):
            sz.festlegen(self.con, self.pid2, "taetigkeit", "oberflaeche", "web-skill")   # Q hat keine Projektart
        self.assertIsNone(sz.skill_fuer(self.con, self.pid2, "oberflaeche"))

    def test_ebene_projekt_nur_fuer_zugeordnete_projekte(self):
        _skill(self.con, "nur-p", ebene="projekt", projekte=[self.pid])
        sz.festlegen(self.con, self.pid, "taetigkeit", "oberflaeche", "nur-p")
        with self.assertRaises(ValueError):
            sz.festlegen(self.con, self.pid2, "taetigkeit", "oberflaeche", "nur-p")

    def test_skill_muss_den_wert_fuehren(self):
        _skill(self.con, "a", taetigkeit=["oberflaeche"])
        with self.assertRaises(ValueError):
            sz.festlegen(self.con, self.pid, "taetigkeit", "konzept", "a")
        with self.assertRaises(ValueError):
            sz.festlegen(self.con, self.pid, "rolle", "lead", "a")

    def test_ungueltiges(self):
        _skill(self.con, "a")
        with self.assertRaises(ValueError):
            sz.festlegen(self.con, self.pid, "projektart", "web", "a")     # Projektart ist Ebene, keine Zuordnungs-Kategorie
        with self.assertRaises(LookupError):
            sz.festlegen(self.con, self.pid, "taetigkeit", "oberflaeche", "gibt-es-nicht")
        with self.assertRaises(LookupError):
            sz.festlegen(self.con, 999, "taetigkeit", "oberflaeche", "a")
        with self.assertRaises(LookupError):
            sz.skill_fuer(self.con, 999, "oberflaeche")
        self.assertEqual(sz.zuordnung(self.con, self.pid), {"taetigkeit": {}, "rolle": {}})

    def test_per_id(self):
        sid = _skill(self.con, "a")
        sz.festlegen(self.con, self.pid, "taetigkeit", "oberflaeche", sid)
        self.assertEqual(_da(sz.skill_fuer(self.con, self.pid, "oberflaeche"))["id"], sid)


class Umzug(Grund):
    """A2967: Schema 45 (amw/migration_45.sql über db.migrieren – sichert vorher, KR17) entfernt Pakettyp-Werte aus den Zuordnungen
    und aus der Tätigkeit der Skills (neue Fassung) und hält jede Entfernung als plan_ereignis fest. Kein Pakettyp entspricht
    eindeutig einer Art – umgezogen wird nichts."""
    def migrieren_von_44(self):
        ordner = os.path.dirname(self.pfad)
        vorher = {n for n in os.listdir(ordner) if n.startswith("sicherung")}
        self.con.execute("PRAGMA user_version = 44")
        self.con.close()
        self.con = db.verbinde(self.pfad)                                       # Öffnen zum Schreiben migriert
        self.addCleanup(self.con.close)
        self.assertEqual(self.con.execute("PRAGMA user_version").fetchone()[0], db.SCHEMA_VERSION)
        return sorted({n for n in os.listdir(ordner) if n.startswith("sicherung")} - vorher)

    def ereignisse(self, art):
        return [tuple(r) for r in self.con.execute("SELECT projekt_id, von, text FROM plan_ereignis WHERE art = ? ORDER BY id", (art,))]

    def test_pakettyp_werte_entfernt_arten_bleiben(self):
        a = _skill(self.con, "a", taetigkeit=["normal", "oberflaeche", "test-schreiben"], rolle=["lead"])
        _skill(self.con, "b", taetigkeit=["konzept"])
        e = self.einstellungen(self.pid)
        e["skill_zuordnung"] = {"taetigkeit": {"normal": a, "oberflaeche": a, "test-ergaenzen": 999}, "rolle": {"lead": a}}
        with db.schreiben(self.con):
            self.con.execute("UPDATE projekt SET einstellungen = ? WHERE id = ?", (json.dumps(e, ensure_ascii=False), self.pid))
        dazu = self.migrieren_von_44()
        self.assertEqual(len(dazu), 1)                                          # KR17: vorher gesichert
        self.assertEqual(sz.zuordnung(self.con, self.pid), {"taetigkeit": {"oberflaeche": a}, "rolle": {"lead": a}})
        self.assertEqual(_da(sz.skill_fuer(self.con, self.pid, "oberflaeche"))["name"], "a")
        e2 = self.einstellungen(self.pid)
        self.assertEqual((e2["projektart"], e2["takt_min"]), ("web", 5))       # andere Einstellungen bleiben
        self.assertEqual(sz.zuordnung(self.con, self.pid2), {"taetigkeit": {}, "rolle": {}})
        z = self.ereignisse("skill_zuordnung_entfernt")
        self.assertEqual([(p, v) for p, v, _ in z], [(self.pid, "AMW")] * 2)
        self.assertIn("„normal“ → Skill a", z[0][2])
        self.assertIn("„test-ergaenzen“ → Skill #999", z[1][2])
        sa = _da(ss.lesen(self.con, "a"))
        self.assertEqual((sa["fassung"], sa["kategorien"]["taetigkeit"], sa["kategorien"]["rolle"]), (2, ["oberflaeche"], ["lead"]))
        self.assertEqual(_da(ss.lesen(self.con, "a", fassung=1))["kategorien"]["taetigkeit"], ["normal", "oberflaeche", "test-schreiben"])
        self.assertEqual(_da(ss.lesen(self.con, "b"))["fassung"], 1)           # nur Arten: keine neue Fassung
        t = self.ereignisse("skill_taetigkeit_entfernt")                       # je entferntem Eintrag eines (Projekt, Skill, Wert)
        self.assertEqual([(p, x[x.index("Tätigkeit"):x.index(" entfernt")]) for p, _, x in t],
                         [(p, f"Tätigkeit „{w}“") for p in (self.pid, self.pid2) for w in ("normal", "test-schreiben")])
        self.assertTrue(all(x.startswith("Skill a:") and "neue Fassung 2" in x for _, _, x in t))   # die Sammlung gilt für alle Projekte

    def test_ohne_altlast_nichts(self):
        a = _skill(self.con, "a")
        sz.festlegen(self.con, self.pid, "taetigkeit", "oberflaeche", "a")
        vorher = self.einstellungen(self.pid)
        self.migrieren_von_44()
        self.assertEqual(self.einstellungen(self.pid), vorher)
        self.assertEqual(_da(ss.lesen(self.con, a))["fassung"], 1)
        self.assertEqual(self.ereignisse("skill_zuordnung_entfernt") + self.ereignisse("skill_taetigkeit_entfernt"), [])

    def test_liste_der_arten_wie_empfehlung(self):
        """Die Migration nennt die Arten wörtlich (SQL liest kein Python) – genau die Liste aus empfehlung.ARTEN."""
        import re
        from amw import empfehlung
        with open(os.path.join(db.HIER, "migration_45.sql"), encoding="utf-8") as f:
            sql = f.read()
        listen = {tuple(re.findall(r"'([a-z]+)'", m)) for m in re.findall(r"IN \(('[a-z]+'(?:, '[a-z]+')*)\)", sql)}
        self.assertEqual(listen, {tuple(empfehlung.ARTEN)})


if __name__ == "__main__":
    unittest.main()
