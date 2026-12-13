"""TH169 / G17 (Paket 2828): der Live-Schutz der Datenbank (A1862) per Test festgeschrieben – ohne den gesperrten Code zu ändern.
Alles auf Datenbanken im Temp-Pfad, nie auf amw.db.
- Ein Entwicklungsbaum oder Arbeitsplatz (Code nicht aus dem Ordner des Dienstes, ohne AMW_DB) migriert die Live-Datenbank nicht und
  beschreibt sie nicht – weder über schreiben() noch über rohe Schreibbefehle noch über PRAGMA user_version; lesen darf er.
- Eine Migration der AMW läuft im Release-Weg erst nach der Sicherung (db.sichern vor dem Neustart des Dienstes).
- Die Sicherung der Datenbank löscht und überschreibt nie; die Sicherung nach GitHub löscht nie und erzwingt main, web und Tags nie."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import inspect
import os
import sqlite3
import tempfile
import unittest
from unittest import mock

from amw import auslieferung, db, kern, sicherung


class Grund(unittest.TestCase):
    def setUp(self):
        self.ordner = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.ordner.cleanup)
        self.pfad = os.path.join(self.ordner.name, "live", "amw.db")
        db.anlegen(self.pfad).close()
        ohne = {k: v for k, v in os.environ.items() if k != "AMW_DB"}         # wie ein Entwicklungsbaum ohne eigene AMW_DB
        u = mock.patch.dict(os.environ, ohne, clear=True)
        u.start()
        self.addCleanup(u.stop)

    def dienst_woanders(self, name="F:\\amw"):
        ort = os.path.join(self.ordner.name, name)
        # A2947: ein Name mit Laufwerk ergäbe hier F:\amw – aus F:\amw gestartet wäre der Dienst dann doch „hier“
        self.assertTrue(ort.startswith(self.ordner.name), ort)
        with open(db.vermerk_pfad(self.pfad), "w", encoding="utf-8") as f:
            f.write(ort)

    def roh(self, sql):
        c = sqlite3.connect(self.pfad)
        try:
            return c.execute(sql).fetchall()
        finally:
            c.close()


class Entwicklungsbaum(Grund):
    """Code aus einem Arbeitsbaum (F:\\amw-work\\…) bzw. einem -p-Platz gegen die Datenbank des Dienstes."""

    def test_migriert_nicht(self):
        self.dienst_woanders()
        neu = db.SCHEMA_VERSION + 1
        mig = os.path.join(self.ordner.name, "code", "amw")
        os.makedirs(mig)
        with open(os.path.join(mig, f"migration_{neu}.sql"), "w", encoding="utf-8") as f:
            f.write("CREATE TABLE probe (x INTEGER);\n")
        with mock.patch.multiple(db, SCHEMA_VERSION=neu, HIER=mig), self.assertRaises(db.LiveSchutz):
            db.verbinde(self.pfad)
        self.assertEqual(self.roh("PRAGMA user_version")[0][0], neu - 1)
        self.assertEqual(self.roh("SELECT name FROM sqlite_master WHERE name = 'probe'"), [])

    def test_beschreibt_nicht_auf_keinem_weg(self):
        self.dienst_woanders()
        con = db.verbinde(self.pfad)
        self.addCleanup(con.close)
        with self.assertRaises(db.LiveSchutz):
            with db.schreiben(con):
                pass
        for sql in ("INSERT INTO projekt (name, angelegt_utc) VALUES ('X', '2026-01-01T00:00:00Z')", "DELETE FROM projekt",
                    "UPDATE projekt SET name = 'Y'", "CREATE TABLE probe (x INTEGER)", "DROP TABLE projekt",
                    "PRAGMA user_version = 1"):
            with self.subTest(sql=sql), self.assertRaises(sqlite3.DatabaseError):
                con.execute(sql)
        self.assertEqual(self.roh("SELECT count(*) FROM projekt")[0][0], 0)
        self.assertEqual(self.roh("PRAGMA user_version")[0][0], db.SCHEMA_VERSION)
        self.assertEqual(con.execute("SELECT count(*) FROM projekt").fetchone()[0], 0)        # lesen geht

    def test_eigene_amw_db_hebt_den_schutz_auf(self):
        self.dienst_woanders()
        with mock.patch.dict(os.environ, {"AMW_DB": self.pfad}):
            con = db.verbinde(self.pfad)
            self.addCleanup(con.close)
            with db.schreiben(con):
                db.einfuegen(con, "projekt", name="Eigene", angelegt_utc=db.jetzt())
        self.assertEqual(self.roh("SELECT count(*) FROM projekt")[0][0], 1)


class SicherungVorMigration(unittest.TestCase):
    def test_release_sichert_vor_dem_neustart(self):
        quelle = inspect.getsource(auslieferung)
        sichern, neustart = quelle.find("ziel = db.sichern(None)"), quelle.find('"dienst", "neustart"')
        self.assertGreater(sichern, 0)
        self.assertGreater(neustart, sichern)                                 # der neue Dienst migriert erst nach der Sicherung


class MigrationSichertSelbst(Grund):
    """A2846 (KR17, Befund A2828/B2): db.migrieren sichert selbst, bevor es migriert – auch beim Dienststart von Hand oder nach einem
    Absturz mit neuem Code, nicht nur im Release-Weg. Ohne anstehende Migration keine Sicherung."""

    def sicherungen(self):
        ordner = os.path.dirname(self.pfad)
        return sorted(n for n in os.listdir(ordner) if n.startswith("sicherung") and n.endswith(".db"))

    def neue_stufe(self):
        neu = db.SCHEMA_VERSION + 1
        mig = os.path.join(self.ordner.name, "code", "amw")
        os.makedirs(mig, exist_ok=True)
        with open(os.path.join(mig, f"migration_{neu}.sql"), "w", encoding="utf-8") as f:
            f.write("CREATE TABLE probe (x INTEGER);\n")
        return mock.patch.multiple(db, SCHEMA_VERSION=neu, HIER=mig)

    def test_aeltere_version_genau_eine_sicherung(self):
        with mock.patch.dict(os.environ, {"AMW_DB": self.pfad}), self.neue_stufe():
            db.verbinde(self.pfad).close()                                     # Start mit älterer user_version
            self.assertEqual(self.roh("PRAGMA user_version")[0][0], db.SCHEMA_VERSION)
            db.verbinde(self.pfad).close()                                     # zweiter Start: schon migriert
        s = self.sicherungen()
        self.assertEqual(len(s), 1, s)
        c = sqlite3.connect(os.path.join(os.path.dirname(self.pfad), s[0]))
        try:                                                                    # die Sicherung ist der Stand VOR der Migration
            self.assertEqual(c.execute("PRAGMA user_version").fetchone()[0], db.SCHEMA_VERSION)
            self.assertEqual(c.execute("SELECT name FROM sqlite_master WHERE name = 'probe'").fetchall(), [])
        finally:
            c.close()

    def test_gleicher_stand_keine_sicherung(self):
        with mock.patch.dict(os.environ, {"AMW_DB": self.pfad}):
            db.verbinde(self.pfad).close()
        self.assertEqual(self.sicherungen(), [])


class DbSicherung(Grund):
    def test_ueberschreibt_nie(self):
        ziel = os.path.join(self.ordner.name, "s.db")
        with open(ziel, "w", encoding="utf-8") as f:
            f.write("alt")
        with self.assertRaises(FileExistsError):
            db.sichern(ziel, pfad=self.pfad)
        with open(ziel, encoding="utf-8") as f:
            self.assertEqual(f.read(), "alt")

    def test_automatisch_mit_zaehler_die_alte_bleibt(self):
        ordner = os.path.join(self.ordner.name, "sicherungen")
        a = db.sichern(ordner, pfad=self.pfad)
        b = db.sichern(ordner, pfad=self.pfad)
        self.assertNotEqual(a, b)
        self.assertTrue(os.path.exists(a) and os.path.exists(b))


class GitSicherung(unittest.TestCase):
    def pushen(self, zweige, origin):
        befehle = []
        con = mock.MagicMock()
        with mock.patch.object(sicherung, "ziel", return_value="https://example.invalid/r.git"), \
                mock.patch.object(kern, "projekt_ordner", return_value="X:\\repo"), \
                mock.patch.object(sicherung, "stand", return_value=("abc", 3)), \
                mock.patch.object(sicherung, "_zweige", return_value=zweige), \
                mock.patch.object(sicherung, "ist_origin", return_value=origin), \
                mock.patch.object(sicherung, "letzte", return_value=None), \
                mock.patch.object(sicherung, "_git", side_effect=lambda ordner, *a, **k: befehle.append(a) or (0, "")), \
                mock.patch.object(db, "schreiben", mock.MagicMock()), mock.patch.object(db, "einfuegen"), \
                mock.patch.object(kern, "lead", return_value="TL"):
            sicherung.pushen(con, 1)
        return befehle

    def test_loescht_nie_und_erzwingt_main_web_tags_nie(self):
        for origin in (True, False):
            for b in self.pushen(["main", "web", "paket-A1"], origin):
                with self.subTest(origin=origin, befehl=b):
                    self.assertNotIn("--delete", b)
                    self.assertNotIn("--prune", b)
                    self.assertNotIn("--force", b)
                    self.assertFalse(any(x.startswith(":") for x in b))        # kein leerer Quell-Refspec (= Löschen)
                    for x in b:
                        if x.startswith("+"):
                            self.assertIn("^refs/heads/main", b)              # erzwungen nur Paket-Zweige, main/web ausgenommen
                            self.assertIn("^refs/heads/web", b)
                        self.assertFalse(x.startswith("+refs/tags"))


if __name__ == "__main__":
    unittest.main()
