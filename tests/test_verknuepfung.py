"""A2922 (TH200 B3/B4): Meilenstein↔Thema (mit Stufe) und Arbeitsgang↔Thema sind fest gespeichert – zwei Tabellen über den einen
Schema-Weg (schema.sql + migration_42.sql + SCHEMA_VERSION 42, db.migrieren sichert vorher, KR17), Lesen und Schreiben in
amw/verknuepfung.py. Ein Arbeitsgang gehört zu genau einem Meilenstein (aufgabe.bogen_id)."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import os
import sqlite3
import tempfile
import unittest
from typing import Any
from unittest import mock

from amw import db, verknuepfung as vk

TABELLEN = ("bogen_thema", "aufgabe_thema")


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
        self.pid = self.projekt("Shop")

    def projekt(self, name):
        with db.schreiben(self.con):
            return db.einfuegen(self.con, "projekt", name=name, angelegt_utc=db.jetzt())

    def thema(self, name, pid=None):
        with db.schreiben(self.con):
            return db.einfuegen(self.con, "thema", projekt_id=pid or self.pid, name=name, angelegt_von="TL", angelegt_utc=db.jetzt())

    def bogen(self, titel, nr=1, pid=None):
        with db.schreiben(self.con):
            return db.einfuegen(self.con, "bogen", projekt_id=pid or self.pid, nr=nr, titel=titel, angelegt_von="TL",
                                angelegt_utc=db.jetzt())

    def aufgabe(self, titel, bogen_id=None, pid=None):
        with db.schreiben(self.con):
            return db.einfuegen(self.con, "aufgabe", projekt_id=pid or self.pid, titel=titel, angelegt_von="TL",
                                angelegt_utc=db.jetzt(), bogen_id=bogen_id)


class MeilensteinThema(Grund):
    def test_anlegen_und_lesen_mit_stufe(self):
        kasse, versand = self.thema("Kasse"), self.thema("Versand")
        m1, m2 = self.bogen("Kasse Grundform", 1), self.bogen("Kasse mit Gutschein", 2)
        vk.meilenstein_verknuepfen(self.con, m1, kasse, "TL")                         # Stufe 1 ohne Angabe
        vk.meilenstein_verknuepfen(self.con, m2, kasse, "TL", stufe=2)                 # B1: ein Thema → mehrere Meilensteine
        vk.meilenstein_verknuepfen(self.con, m2, versand, "TL")                        # B2: ein Meilenstein → mehrere Themen
        self.assertEqual([(m["bogen_id"], m["stufe"]) for m in vk.meilensteine_thema(self.con, kasse)], [(m1, 1), (m2, 2)])
        self.assertEqual([(t["name"], t["stufe"]) for t in vk.themen_meilenstein(self.con, m2)], [("Versand", 1), ("Kasse", 2)])
        self.assertEqual(vk.themen_meilenstein(self.con, m1)[0]["thema_id"], kasse)
        z = self.con.execute("SELECT * FROM bogen_thema WHERE bogen_id = ? AND thema_id = ?", (m2, kasse)).fetchone()
        self.assertEqual((z["angelegt_von"], z["stufe"]), ("TL", 2))
        self.assertTrue(z["angelegt_utc"])

    def test_nochmal_verknuepfen_setzt_nur_die_stufe(self):
        t, m = self.thema("Kasse"), self.bogen("Kasse")
        nr = vk.meilenstein_verknuepfen(self.con, m, t, "TL")
        self.assertEqual(vk.meilenstein_verknuepfen(self.con, m, t, "TL", stufe=3), nr)
        self.assertEqual([x["stufe"] for x in vk.meilensteine_thema(self.con, t)], [3])
        self.assertEqual(self.con.execute("SELECT count(*) FROM bogen_thema").fetchone()[0], 1)

    def test_falsche_stufe_oder_fremdes_projekt_oder_unbekannt(self):
        t, m = self.thema("Kasse"), self.bogen("Kasse")
        falsch: list[Any] = [0, -1, "2", None, True]                                    # gewollt falsche Typen
        for stufe in falsch:
            with self.assertRaises(ValueError):
                vk.meilenstein_verknuepfen(self.con, m, t, "TL", stufe=stufe)
        anders = self.projekt("Lager")
        with self.assertRaises(ValueError):                                             # Projekte getrennt
            vk.meilenstein_verknuepfen(self.con, m, self.thema("Kasse", anders), "TL")
        with self.assertRaises(ValueError):
            vk.meilenstein_verknuepfen(self.con, m, 9999, "TL")
        with self.assertRaises(ValueError):
            vk.meilenstein_verknuepfen(self.con, 9999, t, "TL")
        with self.assertRaises(ValueError):
            vk.meilenstein_verknuepfen(self.con, m, t, " ")
        self.assertEqual(self.con.execute("SELECT count(*) FROM bogen_thema").fetchone()[0], 0)


class ArbeitsgangThema(Grund):
    def test_anlegen_und_lesen(self):
        kasse, versand = self.thema("Kasse"), self.thema("Versand")
        m = self.bogen("Kasse")
        a1, a2 = self.aufgabe("Knopf bezahlen", m), self.aufgabe("Versandkosten", m)
        vk.arbeitsgang_verknuepfen(self.con, a1, kasse, "TL")
        vk.arbeitsgang_verknuepfen(self.con, a2, kasse, "TL")
        vk.arbeitsgang_verknuepfen(self.con, a2, versand, "TL")
        self.assertEqual([t["name"] for t in vk.themen_arbeitsgang(self.con, a2)], ["Kasse", "Versand"])
        self.assertEqual([a["aufgabe_id"] for a in vk.arbeitsgaenge_thema(self.con, kasse)], [a1, a2])
        self.assertEqual(vk.arbeitsgaenge_thema(self.con, versand)[0]["bogen_id"], m)

    def test_nochmal_verknuepfen_bleibt_eine_zeile(self):
        t, a = self.thema("Kasse"), self.aufgabe("Knopf", self.bogen("Kasse"))
        self.assertEqual(vk.arbeitsgang_verknuepfen(self.con, a, t, "TL"), vk.arbeitsgang_verknuepfen(self.con, a, t, "CC1"))
        self.assertEqual(tuple(self.con.execute("SELECT count(*), max(angelegt_von) FROM aufgabe_thema").fetchone()), (1, "TL"))

    def test_fremdes_projekt_oder_unbekannt(self):
        anders = self.projekt("Lager")
        a = self.aufgabe("Knopf", self.bogen("Kasse"))
        with self.assertRaises(ValueError):
            vk.arbeitsgang_verknuepfen(self.con, a, self.thema("Kasse", anders), "TL")
        with self.assertRaises(ValueError):
            vk.arbeitsgang_verknuepfen(self.con, 9999, self.thema("Kasse"), "TL")
        self.assertEqual(self.con.execute("SELECT count(*) FROM aufgabe_thema").fetchone()[0], 0)


class EinMeilensteinJeArbeitsgang(Grund):
    """TH200 B4: ein Arbeitsgang gehört zu genau einem Meilenstein – keiner geht nicht, zwei gibt es nicht."""
    def test_genau_einer(self):
        m = self.bogen("Kasse")
        a = self.aufgabe("Knopf", m)
        self.assertEqual(vk.meilenstein(self.con, a), m)

    def test_ohne_meilenstein_keine_verknuepfung(self):
        t, a = self.thema("Kasse"), self.aufgabe("lose")
        self.assertIsNone(vk.meilenstein(self.con, a))
        with self.assertRaises(ValueError) as f:
            vk.arbeitsgang_verknuepfen(self.con, a, t, "TL")
        self.assertIn("genau einem Meilenstein", str(f.exception))
        self.assertEqual(vk.themen_arbeitsgang(self.con, a), [])

    def test_zweiter_meilenstein_geht_nicht(self):
        """Der Meilenstein steht an EINER Stelle (aufgabe.bogen_id): keine Tabelle Arbeitsgang↔Meilenstein, und aufgabe_thema trägt
        keinen eigenen Meilenstein – wechselt der Arbeitsgang den Meilenstein, folgt die Kette, statt dass zwei gelten."""
        spalten = lambda t: {r[1] for r in self.con.execute(f"PRAGMA table_info({t})")}   # noqa: E731
        self.assertNotIn("bogen_id", spalten("aufgabe_thema"))
        self.assertIn("bogen_id", spalten("aufgabe"))
        m1, m2, t = self.bogen("Kasse", 1), self.bogen("Versand", 2), self.thema("Kasse")
        a = self.aufgabe("Knopf", m1)
        vk.arbeitsgang_verknuepfen(self.con, a, t, "TL")
        with db.schreiben(self.con):
            self.con.execute("UPDATE aufgabe SET bogen_id = ? WHERE id = ?", (m2, a))
        self.assertEqual(vk.meilenstein(self.con, a), m2)
        self.assertEqual([x["bogen_id"] for x in vk.arbeitsgaenge_thema(self.con, t)], [m2])


class Migration(Grund):
    """Die Tabellen gehen den EINEN Schema-Weg (TH156 Regel 13): schema.sql für neue Datenbanken, migration_42.sql für bestehende,
    über db.migrieren (sichert vorher, KR17) – das Modul selbst legt nichts an."""
    def objekte(self, con=None):
        return sorted(tuple(r) for r in (con or self.con).execute(
            "SELECT type, name, tbl_name, sql FROM sqlite_master WHERE tbl_name IN (?, ?)", TABELLEN))

    def test_neue_datenbank_hat_die_tabellen(self):
        self.assertEqual(sorted(o[1] for o in self.objekte() if o[0] == "table"), sorted(TABELLEN))
        self.assertGreaterEqual(db.SCHEMA_VERSION, 42)                                 # A2925: danach Schema 43
        self.assertEqual(self.con.execute("PRAGMA user_version").fetchone()[0], db.SCHEMA_VERSION)

    def test_41_nach_42_auf_einer_kopie_sichert_vorher_und_legt_wie_schema_sql_an(self):
        ordner = os.path.dirname(self.pfad)
        sicherungen = lambda: sorted(n for n in os.listdir(ordner) if n.startswith("sicherung") and n.endswith(".db"))   # noqa: E731
        neu = self.objekte()
        m = self.bogen("Kasse")
        a = self.aufgabe("Knopf", m)
        with db.schreiben(self.con):                                                    # Stand von Schema 41
            for t in TABELLEN:
                self.con.execute(f"DROP TABLE {t}")
        self.con.execute("PRAGMA user_version = 41")
        self.con.close()
        kopie = os.path.join(ordner, "kopie.db")                                        # die Migration läuft auf einer Kopie
        q, z = sqlite3.connect(self.pfad), sqlite3.connect(kopie)
        q.backup(z)
        q.close()
        z.close()
        self.pfad = kopie
        vorher = sicherungen()
        self.con = db.verbinde(kopie)                                                   # erster Schreib-Zugriff migriert
        t = self.thema("Kasse")
        self.assertEqual(self.con.execute("PRAGMA user_version").fetchone()[0], db.SCHEMA_VERSION)
        self.assertEqual(self.objekte(), neu)                                           # genau wie in schema.sql
        dazu = sorted(set(sicherungen()) - set(vorher))
        self.assertEqual(len(dazu), 1)                                                  # KR17: erst gesichert – der Stand VOR der Migration
        k = sqlite3.connect(os.path.join(ordner, dazu[0]))
        try:
            self.assertFalse({r[0] for r in k.execute("SELECT name FROM sqlite_master WHERE type = 'table'")} & set(TABELLEN))
            self.assertEqual(k.execute("PRAGMA user_version").fetchone()[0], 41)
        finally:
            k.close()
        vk.meilenstein_verknuepfen(self.con, m, t, "TL", stufe=2)                       # Bestand bleibt, Zugriff geht
        vk.arbeitsgang_verknuepfen(self.con, a, t, "TL")
        self.assertEqual([x["stufe"] for x in vk.meilensteine_thema(self.con, t)], [2])
        self.assertEqual([x["aufgabe_id"] for x in vk.arbeitsgaenge_thema(self.con, t)], [a])

    def test_migration_nochmal_aendert_nichts(self):
        vorher = self.objekte()
        with open(os.path.join(db.HIER, "migration_42.sql"), encoding="utf-8") as f:
            sql = f.read()
        self.con.executescript(sql)                                                     # IF NOT EXISTS: läuft auch, wo es sie schon gibt
        self.assertEqual(self.objekte(), vorher)

    def test_modul_ohne_schema_arbeit(self):
        with open(vk.__file__, encoding="utf-8") as f:
            quelle = f.read()
        for wort in ("CREATE ", "ALTER ", "DROP ", "sqlite_master"):
            self.assertNotIn(wort, quelle)


if __name__ == "__main__":
    unittest.main()
