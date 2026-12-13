"""A2925 (TH200): ein Meilenstein kann „zurueckgestellt“ sein. bogen.status hat einen CHECK; der neue Wert kommt über den einen
Schema-Weg: schema.sql für neue Datenbanken, migration_43.sql (Tabelle neu anlegen, alle Zeilen kopieren) für bestehende,
SCHEMA_VERSION 43 in amw/db.py. db.migrieren sichert vorher (KR17); geprüft auf einer Kopie, die vorhandenen Zeilen bleiben."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import os
import re
import sqlite3
import tempfile
import unittest
from unittest import mock

from amw import db

ALT = "CHECK (status IN ('geplant', 'aktiv', 'fertig', 'verworfen'))"


def spalten(con, tabelle="bogen"):
    return [tuple(r) for r in con.execute(f"PRAGMA table_info({tabelle})")]


def zeilen(con):
    return [tuple(r) for r in con.execute("SELECT * FROM bogen ORDER BY id")]


class Grund(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        p = mock.patch.dict(os.environ, {"AMW_WORK": os.path.join(self.tmp.name, "work")})
        p.start()
        self.addCleanup(p.stop)
        self.pfad = os.path.join(self.tmp.name, "daten", "amw.db")
        self.con = db.anlegen(self.pfad)
        self.addCleanup(lambda: self.con.close())
        p = mock.patch.object(db, "db_pfad", lambda: self.pfad)
        p.start()
        self.addCleanup(p.stop)
        with db.schreiben(self.con):
            self.pid = db.einfuegen(self.con, "projekt", name="Shop", angelegt_utc=db.jetzt())

    def bogen(self, titel, nr=1, **werte):
        with db.schreiben(self.con):
            return db.einfuegen(self.con, "bogen", projekt_id=self.pid, nr=nr, titel=titel, angelegt_von="TL",
                                angelegt_utc=db.jetzt(), **werte)


class NeueDatenbank(Grund):
    def test_schema_43_mit_zurueckgestellt(self):
        self.assertGreaterEqual(db.SCHEMA_VERSION, 43)                                 # A2931: danach Schema 44
        self.assertEqual(self.con.execute("PRAGMA user_version").fetchone()[0], db.SCHEMA_VERSION)
        b = self.bogen("Kasse", status="zurueckgestellt")
        self.assertEqual(self.con.execute("SELECT status FROM bogen WHERE id = ?", (b,)).fetchone()[0], "zurueckgestellt")

    def test_andere_werte_weiter_abgewiesen(self):
        for falsch in ("zurückgestellt", "pausiert", ""):
            with self.subTest(status=falsch), self.assertRaises(sqlite3.IntegrityError):
                self.bogen("Kasse", status=falsch)

    def test_schema_sql_und_migration_gleicher_wortlaut(self):
        """Die Spalten der Tabelle stehen in schema.sql und migration_43.sql gleich (nur der Name bogen_neu unterscheidet sich)."""
        with open(os.path.join(db.HIER, "schema.sql"), encoding="utf-8") as f:
            schema = re.search(r"CREATE TABLE bogen \((.*?)\n\);", f.read(), re.S)
        with open(os.path.join(db.HIER, "migration_43.sql"), encoding="utf-8") as f:
            mig = re.search(r"CREATE TABLE bogen_neu \((.*?)\n\);", f.read(), re.S)
        assert schema and mig
        self.assertEqual(mig.group(1), schema.group(1))
        self.assertIn("'zurueckgestellt'", schema.group(1))


class Migration(Grund):
    """42 → 43 auf einer Kopie: erst gesichert, dann die Tabelle neu angelegt; Zeilen, Verweise und Spalten bleiben."""

    def auf_42(self):
        """Den Stand von Schema 42 herstellen: bogen mit dem alten CHECK (gleicher Weg wie die Migration, nur rückwärts)."""
        sql = self.con.execute("SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'bogen'").fetchone()[0]
        alt = re.sub(r"CHECK \(status IN \([^)]*\)\)", ALT, sql).replace("CREATE TABLE bogen", "CREATE TABLE bogen_alt", 1)
        self.assertNotEqual(alt, sql)
        self.con.execute("PRAGMA foreign_keys = OFF")
        with db.schreiben(self.con):
            self.con.execute(alt)
            self.con.execute("INSERT INTO bogen_alt SELECT * FROM bogen")
            self.con.execute("DROP TABLE bogen")
            self.con.execute("ALTER TABLE bogen_alt RENAME TO bogen")
        self.con.execute("PRAGMA foreign_keys = ON")
        self.con.execute("PRAGMA user_version = 42")

    def test_42_nach_43_auf_einer_kopie_sichert_vorher_und_behaelt_die_zeilen(self):
        ordner = os.path.dirname(self.pfad)
        sicherungen = lambda: sorted(n for n in os.listdir(ordner) if n.startswith("sicherung") and n.endswith(".db"))   # noqa: E731
        neu = spalten(self.con)
        m1 = self.bogen("Kasse", 1, status="aktiv", ziel="Bezahlen", abnahme="Kauf geht", zieldatum="2027-01-31",
                        federfuehrend="TL", baseline_datum="2027-01-15", baseline_grund="Plan", herkunft="Import")
        m2 = self.bogen("Alt", 2, status="fertig", fertig_utc="2026-12-01T10:00:00Z")
        m3 = self.bogen("Weg", 3, status="verworfen")
        self.bogen("Später", 4)
        with db.schreiben(self.con):
            a = db.einfuegen(self.con, "aufgabe", projekt_id=self.pid, titel="Knopf", angelegt_von="TL", angelegt_utc=db.jetzt(),
                             bogen_id=m1)
        self.auf_42()
        with self.assertRaises(sqlite3.IntegrityError):                                # Schema 42 kennt den Wert noch nicht
            with db.schreiben(self.con):
                self.con.execute("UPDATE bogen SET status = 'zurueckgestellt' WHERE id = ?", (m1,))
        bestand = zeilen(self.con)
        self.con.close()
        kopie = os.path.join(ordner, "kopie.db")                                        # die Migration läuft auf einer Kopie
        q, z = sqlite3.connect(self.pfad), sqlite3.connect(kopie)
        q.backup(z)
        q.close()
        z.close()
        self.pfad = kopie
        vorher = sicherungen()
        self.con = db.verbinde(kopie)                                                   # Öffnen zum Schreiben migriert
        self.assertEqual(self.con.execute("PRAGMA user_version").fetchone()[0], db.SCHEMA_VERSION)
        self.assertEqual(zeilen(self.con), bestand)                                     # jede Zeile, jeder Wert, gleiche id
        self.assertEqual(spalten(self.con), neu)                                        # Spalten wie in schema.sql
        self.assertEqual(self.con.execute("PRAGMA foreign_key_check").fetchall(), [])
        self.assertEqual(self.con.execute("SELECT bogen_id FROM aufgabe WHERE id = ?", (a,)).fetchone()[0], m1)
        self.assertEqual(self.con.execute("SELECT count(*) FROM sqlite_master WHERE name LIKE 'bogen_neu%'").fetchone()[0], 0)
        with db.schreiben(self.con):
            self.con.execute("UPDATE bogen SET status = 'zurueckgestellt' WHERE id = ?", (m1,))
        self.assertEqual({r[0]: r[1] for r in self.con.execute("SELECT id, status FROM bogen WHERE id IN (?, ?, ?)", (m1, m2, m3))},
                         {m1: "zurueckgestellt", m2: "fertig", m3: "verworfen"})
        dazu = sorted(set(sicherungen()) - set(vorher))
        self.assertEqual(len(dazu), 1)                                                  # KR17: erst gesichert – der Stand VOR der Migration
        k = sqlite3.connect(os.path.join(ordner, dazu[0]))
        try:
            self.assertEqual(k.execute("PRAGMA user_version").fetchone()[0], 42)
            self.assertIn(ALT, k.execute("SELECT sql FROM sqlite_master WHERE name = 'bogen'").fetchone()[0])
            self.assertEqual(zeilen(k), bestand)
        finally:
            k.close()

    def test_doppelte_uid_bleibt_abgewiesen(self):
        """Die Einschränkungen der Tabelle (uid eindeutig, projekt_id Pflicht) gelten nach der Migration weiter."""
        b = self.bogen("Kasse")
        self.auf_42()
        self.con.close()
        self.con = db.verbinde(self.pfad)
        uid = self.con.execute("SELECT uid FROM bogen WHERE id = ?", (b,)).fetchone()[0]
        with self.assertRaises(sqlite3.IntegrityError):
            self.bogen("Zweiter", 2, uid=uid)
        with self.assertRaises(sqlite3.IntegrityError), db.schreiben(self.con):
            self.con.execute("INSERT INTO bogen (nr, titel, angelegt_von, angelegt_utc) VALUES (1, 'x', 'TL', 'jetzt')")


if __name__ == "__main__":
    unittest.main()
