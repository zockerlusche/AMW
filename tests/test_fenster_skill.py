"""A2874: Fenster-Agenten – Richtlinien im Pflichtkontext aus der Datenbank, Skill mit der Auftragsnachricht.

(1) Der Pflichtkontext (kern.kontext, Start-Hook) holt die Richtlinien beim Start aus der Datenbank (richtlinien_db, A2867): fehlt
dort etwas, übernimmt er den heutigen Wortlaut; danach gilt die Fassung aus der Datenbank – auch eine dort geänderte. Die
Arbeitsordner (A2847) bleiben. (2) Die Auftragsnachricht an einen Fenster-Agenten enthält den Inhalt des Skills, den die Zuordnung
des Projekts (skill_zuordnung.skill_fuer, A2871) für die Tätigkeit (Paketart) liefert. (3) Nachladen eines weiteren Skills bleibt
eine Ausnahme: die AMW merkt sich den Hinweis (skill_nachladen)."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import json
import os
import tempfile
import unittest
from unittest import mock

from amw import db, kern, richtlinien_db, skill_nachladen, skill_sammlung as ss, skill_zuordnung as sz


class Grund(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        p = mock.patch.dict(os.environ, {"AMW_WORK": os.path.join(self.tmp.name, "work")})
        p.start()
        self.addCleanup(p.stop)
        self.pfad = os.path.join(self.tmp.name, "daten", "amw.db")
        self.con = db.anlegen(self.pfad)
        self.addCleanup(self.con.close)
        p = mock.patch.object(db, "db_pfad", lambda: self.pfad)
        p.start()
        self.addCleanup(p.stop)
        self.projekt_ordner = os.path.join(self.tmp.name, "shop")
        self.arbeit = os.path.join(self.tmp.name, "shop-work")
        with db.schreiben(self.con):
            self.pid = db.einfuegen(self.con, "projekt", name="Shop", angelegt_utc=db.jetzt(),
                                    einstellungen=json.dumps({"ordner": self.projekt_ordner, "platz_wurzel": self.arbeit}))
        kern.agent_neu(self.con, self.pid, "TL", rolle="lead")
        kern.agent_neu(self.con, self.pid, "CC1")

    def regel(self, nr, text, vorlage):
        with db.schreiben(self.con):
            db.einfuegen(self.con, "regel", ebene="arbeit", projekt_id=self.pid, nr=nr, text=text, vorlage=vorlage,
                         stand_utc=db.jetzt())


class Pflichtkontext(Grund):
    def setUp(self):
        super().setUp()
        self.regel(1, "Versionen. Lange Erklärung, die nur als Titel kommt.", "G1/5")
        self.regel(9, "Das Wort des Menschen gilt wörtlich. Alte Fassung.", "G9/5")

    def test_start_uebernimmt_fehlende_richtlinien(self):
        self.assertIsNone(richtlinien_db.lesen(self.con, "KR1", self.pid))
        kern.kontext(self.con, self.pid, "CC1")
        r = richtlinien_db.lesen(self.con, "KR9", self.pid)
        assert r is not None
        self.assertEqual(r["text"], "Das Wort des Menschen gilt wörtlich. Alte Fassung.")

    def test_wortlaut_aus_der_datenbank(self):
        kern.kontext(self.con, self.pid, "CC1")
        richtlinien_db.aendern(self.con, "KR9", "Das Wort des Menschen gilt wörtlich. Neue Fassung.", "TL", pid=self.pid)
        t = kern.kontext(self.con, self.pid, "CC1")
        self.assertIn("KR9 im Wortlaut: Das Wort des Menschen gilt wörtlich. Neue Fassung.", t)
        self.assertNotIn("Alte Fassung", t)

    def test_titel_aus_der_datenbank(self):
        kern.kontext(self.con, self.pid, "CC1")
        richtlinien_db.aendern(self.con, "KR1", "Versionsnummern pflegen. Rest.", "TL", pid=self.pid)
        t = kern.kontext(self.con, self.pid, "CC1")
        self.assertIn("Regeln (2, ganz: `amw regeln KR<n>`): KR1 Versionsnummern pflegen (G1) · KR9 ", t)
        self.assertNotIn("Lange Erklärung", t)

    def test_regel_tabelle_aendert_die_datenbank_nicht(self):
        kern.kontext(self.con, self.pid, "CC1")
        with db.schreiben(self.con):
            self.con.execute("UPDATE regel SET text = ? WHERE projekt_id = ? AND nr = 9",
                             ("Das Wort des Menschen gilt wörtlich. Nur in der Regel-Tabelle.", self.pid))
        t = kern.kontext(self.con, self.pid, "CC1")
        self.assertIn("KR9 im Wortlaut: Das Wort des Menschen gilt wörtlich. Alte Fassung.", t)

    def test_import_geht_nicht_regeln_bleiben(self):
        with mock.patch.object(richtlinien_db, "importieren", side_effect=RuntimeError("gesperrt")):
            t = kern.kontext(self.con, self.pid, "CC1")
        self.assertIn("Regeln (2, ganz: `amw regeln KR<n>`): KR1 Versionen (G1) · KR9 ", t)
        self.assertIn("KR9 im Wortlaut: Das Wort des Menschen gilt wörtlich. Alte Fassung.", t)

    def test_kurzregeln_wie_heute(self):                                   # Lead #47356: KR-Texte genau so wie heute
        from amw import skills
        alt = " · ".join(skills.kurzregeln(self.con, self.pid))              # bisherige Quelle: die Regel-Tabelle
        self.assertIn(f"Regeln (2, ganz: `amw regeln KR<n>`): {alt} · Vor Commit", kern.kontext(self.con, self.pid, "CC1"))
        self.assertIn(f"Regeln (2, ganz: `amw regeln KR<n>`): {alt} · Vor Commit", kern.kontext(self.con, self.pid, "CC1"))

    def test_nach_dem_import_nichts_geaendert(self):                       # Fassung 1 trägt den Stand der Regel, nicht den Import
        a = kern.agent_zeile(self.con, self.pid, "CC1")
        with db.schreiben(self.con):
            db.einfuegen(self.con, "sitzung", agent_id=a["id"], gestartet_utc=db.jetzt(), zustand="beendet")
        kern.kontext(self.con, self.pid, "CC1")
        self.assertNotIn("GEÄNDERT", kern.kontext(self.con, self.pid, "CC1"))

    def test_in_offener_transaktion(self):                                 # Start-Hook in einer offenen Transaktion: kein Abbruch
        with db.schreiben(self.con):
            t = kern.kontext(self.con, self.pid, "CC1")
        self.assertIn("KR9 im Wortlaut: Das Wort des Menschen gilt wörtlich. Alte Fassung.", t)

    def test_beschluss_in_der_regel_tabelle_gilt(self):                    # Regeln ändern sich durch Beschluss (wissen/regelwerk)
        kern.kontext(self.con, self.pid, "CC1")
        with db.schreiben(self.con):
            self.con.execute("UPDATE regel SET text = ?, stand_utc = ? WHERE projekt_id = ? AND nr = 9",
                             ("Das Wort des Menschen gilt wörtlich. Per Beschluss.", "2999-01-01T00:00:00Z", self.pid))
        t = kern.kontext(self.con, self.pid, "CC1")
        self.assertIn("KR9 im Wortlaut: Das Wort des Menschen gilt wörtlich. Per Beschluss.", t)   # der jüngere Stand gilt

    def test_arbeitsordner_bleiben(self):
        t = kern.kontext(self.con, self.pid, "CC1")
        self.assertIn(f"Projektordner: {self.projekt_ordner}", t)
        self.assertIn(f"Arbeitsordner: {self.arbeit}", t)


class Auftragsnachricht(Grund):
    def setUp(self):
        super().setUp()
        ss.anlegen(self.con, "tests-zuerst", wofuer="Hilft beim Bauen.", art="regel", inhalt="# Tests zuerst\nErst rot, dann grün.",
                   kategorien={"taetigkeit": ["oberflaeche"], "rolle": [], "projektart": []})
        self.aid = self.aufgabe("oberflaeche")

    def aufgabe(self, art):
        """A2967: der Skill folgt der Art der Aufgabe (aufgabe.art)."""
        aid = kern.aufgabe_neu(self.con, self.pid, "TL", "Knopf")
        with db.schreiben(self.con):
            self.con.execute("UPDATE aufgabe SET art = ? WHERE id = ?", (art, aid))
        return aid

    def text(self, nid):
        return self.con.execute("SELECT text FROM nachricht WHERE id = ?", (nid,)).fetchone()[0] or ""

    def test_auftrag_enthaelt_den_skill(self):
        sz.festlegen(self.con, self.pid, "taetigkeit", "oberflaeche", "tests-zuerst")
        nid, _ = kern.posten(self.con, self.pid, "TL", "CC1", "auftrag", "Bau den Knopf", "Bitte rechts oben.", aufgabe_id=self.aid)
        t = self.text(nid)
        self.assertIn("Bitte rechts oben.", t)
        self.assertIn("Skill tests-zuerst", t)
        self.assertIn("# Tests zuerst\nErst rot, dann grün.", t)

    def test_ohne_zuordnung_kein_skill(self):
        nid, _ = kern.posten(self.con, self.pid, "TL", "CC1", "auftrag", "Bau den Knopf", "Bitte rechts oben.", aufgabe_id=self.aid)
        self.assertEqual(self.text(nid), "Bitte rechts oben.")

    def test_info_ohne_skill(self):
        sz.festlegen(self.con, self.pid, "taetigkeit", "oberflaeche", "tests-zuerst")
        nid, _ = kern.posten(self.con, self.pid, "TL", "CC1", "info", "Zum Knopf", "Nur zur Info.", aufgabe_id=self.aid)
        self.assertNotIn("Tests zuerst", self.text(nid))

    def test_andere_art_oder_ohne_art_kein_skill(self):
        sz.festlegen(self.con, self.pid, "taetigkeit", "oberflaeche", "tests-zuerst")
        for art in ("konzept", None):
            nid, _ = kern.posten(self.con, self.pid, "TL", "CC1", "auftrag", "Bau den Knopf", "Bitte rechts oben.",
                                 aufgabe_id=self.aufgabe(art))
            self.assertEqual(self.text(nid), "Bitte rechts oben.")

    def test_auftrag_ohne_aufgabe_ohne_skill(self):
        sz.festlegen(self.con, self.pid, "taetigkeit", "oberflaeche", "tests-zuerst")
        nid, _ = kern.posten(self.con, self.pid, "TL", "CC1", "auftrag", "Schau mal", "Allgemein.")
        self.assertNotIn("Tests zuerst", self.text(nid))


class Nachladen(Grund):
    def test_hinweis_gemerkt(self):
        aid = kern.aufgabe_neu(self.con, self.pid, "TL", "Knopf")
        n = skill_nachladen.merken(self.con, self.pid, "CC1", "css-raster", "Der Knopf braucht das Raster.", aufgabe_id=aid)
        h = skill_nachladen.hinweise(self.con, self.pid)
        self.assertEqual(len(h), 1)
        self.assertEqual((h[0]["id"], h[0]["agent"], h[0]["skill"], h[0]["hinweis"], h[0]["aufgabe_id"]),
                         (n, "CC1", "css-raster", "Der Knopf braucht das Raster.", aid))
        self.assertEqual(skill_nachladen.hinweise(self.con, self.pid, aufgabe_id=aid + 1), [])

    def test_ohne_hinweis_abgewiesen(self):
        with self.assertRaises(ValueError):
            skill_nachladen.merken(self.con, self.pid, "CC1", "css-raster", "  ")
        with self.assertRaises(ValueError):
            skill_nachladen.merken(self.con, self.pid, "CC1", "", "Grund")

    def befehl(self, *args):
        import contextlib
        import io
        from amw import cli
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            rc = cli.main(["--projekt", "Shop", "skill", "nachgeladen", *args])
        return rc, out.getvalue(), err.getvalue()

    def test_befehl_legt_eintrag_an(self):
        aid = kern.aufgabe_neu(self.con, self.pid, "TL", "Knopf")
        rc, _, err = self.befehl("css-raster", "--grund", "Der Knopf braucht das Raster.", "--aufgabe", str(aid), "--von", "CC1")
        self.assertEqual(rc, 0, err)
        h = skill_nachladen.hinweise(self.con, self.pid)
        self.assertEqual(len(h), 1)
        self.assertEqual((h[0]["agent"], h[0]["skill"], h[0]["hinweis"], h[0]["aufgabe_id"]),
                         ("CC1", "css-raster", "Der Knopf braucht das Raster.", aid))

    def test_befehl_ohne_aufgabe(self):
        rc, _, err = self.befehl("css-raster", "--grund", "Raster gebraucht.", "--von", "CC1")
        self.assertEqual(rc, 0, err)
        self.assertIsNone(skill_nachladen.hinweise(self.con, self.pid)[0]["aufgabe_id"])

    def test_befehl_ohne_grund_abgewiesen(self):
        rc, _, err = self.befehl("css-raster", "--von", "CC1")
        self.assertEqual(rc, 1)
        self.assertIn("FEHLER", err)
        rc, _, _ = self.befehl("css-raster", "--grund", "  ", "--von", "CC1")
        self.assertEqual(rc, 1)
        self.assertEqual(skill_nachladen.hinweise(self.con, self.pid), [])


class Migration(Grund):
    """P1933: die Tabelle skill_nachladen geht den EINEN Schema-Weg der AMW (TH156 Regel 13, wie A2866/A2867): amw/schema.sql für neue
    Datenbanken, amw/migration_41.sql für bestehende, über db.migrieren (sichert vorher, KR17) – das Modul selbst legt nichts an."""
    def objekte(self):
        return sorted(tuple(r) for r in self.con.execute(
            "SELECT type, name, tbl_name, sql FROM sqlite_master WHERE tbl_name = 'skill_nachladen'"))

    def test_neue_datenbank_hat_die_tabelle(self):
        self.assertEqual([o[1] for o in self.objekte() if o[0] == "table"], ["skill_nachladen"])
        self.assertGreaterEqual(db.SCHEMA_VERSION, 41)
        self.assertEqual(self.con.execute("PRAGMA user_version").fetchone()[0], db.SCHEMA_VERSION)

    def test_40_nach_41_sichert_vorher_und_legt_wie_schema_sql_an(self):
        import sqlite3
        ordner = os.path.dirname(self.pfad)
        sicherungen = lambda: sorted(n for n in os.listdir(ordner) if n.startswith("sicherung") and n.endswith(".db"))   # noqa: E731
        neu = self.objekte()
        with db.schreiben(self.con):
            self.con.execute("DROP TABLE skill_nachladen")                    # Stand von Schema 40
        self.con.execute("PRAGMA user_version = 40")
        vorher = sicherungen()
        self.con.close()
        self.con = db.verbinde(self.pfad)                                       # erster Schreib-Zugriff migriert
        self.addCleanup(self.con.close)
        self.assertEqual(self.con.execute("PRAGMA user_version").fetchone()[0], db.SCHEMA_VERSION)
        self.assertEqual(self.objekte(), neu)                                   # genau wie in schema.sql
        dazu = sorted(set(sicherungen()) - set(vorher))
        self.assertEqual(len(dazu), 1)                                          # KR17: erst gesichert – der Stand VOR der Migration
        k = sqlite3.connect(os.path.join(ordner, dazu[0]))
        try:
            self.assertNotIn("skill_nachladen", {r[0] for r in k.execute("SELECT name FROM sqlite_master WHERE type = 'table'")})
        finally:
            k.close()
        skill_nachladen.merken(self.con, self.pid, "CC1", "css-raster", "Raster gebraucht.")   # Zugriff geht nach der Migration

    def test_modul_ohne_schema_arbeit(self):
        with open(skill_nachladen.__file__, encoding="utf-8") as f:
            quelle = f.read()
        for wort in ("CREATE ", "ALTER ", "DROP ", "sqlite_master"):
            self.assertNotIn(wort, quelle)


if __name__ == "__main__":
    unittest.main()
