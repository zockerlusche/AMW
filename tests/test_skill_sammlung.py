"""A2866 (TH195 Punkt 6–8): Skill-Sammlung in der AMW-Datenbank – Tabellen, Migration mit Sicherung (KR17) und Zugriff.

Schema über schema.sql und migration_39.sql (db.migrieren sichert vorher, KR17).

Je Skill: Name, wofür (ein Satz), Art (regel | fach), Inhalt, Kategorien (Tätigkeit/Paketart, Rolle, Projektart), Ebene
(allgemein | projektart | projekt), Quelle, Lizenz, Lizenztext, Urheber, Stand (Fassung oder Commit) und zugeordnete Projekte.
Anlegen, Lesen, Ändern mit neuer Fassung, Auflisten. Ein übernommener Fach-Skill hat einen festen Stand und ändert sich nie
von selbst – nur durch ausdrückliches Ändern, und das gibt eine neue Fassung; alte Fassungen bleiben unverändert lesbar."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import os
import sqlite3
import tempfile
import unittest
from typing import Any
from unittest import mock

from amw import db, skill_sammlung as ss

FACH: dict[str, Any] = dict(name="pdf-lesen", wofuer="Liest Text und Tabellen aus PDF-Dateien.", art="fach", inhalt="# PDF lesen\n…",
            kategorien={"taetigkeit": ["umsetzung"], "rolle": ["arbeiter"], "projektart": ["web"]},
            ebene="allgemein", quelle="https://example.org/skills", lizenz="MIT", lizenztext="MIT License …",
            urheber="Beispiel GmbH", stand="3f2a9c1")


class Grund(unittest.TestCase):
    def setUp(self):
        self.ordner = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.ordner.cleanup)
        self.daten = os.path.join(self.ordner.name, "daten")
        self.pfad = os.path.join(self.daten, "amw.db")
        self.con = db.anlegen(self.pfad)
        self.addCleanup(self.con.close)
        p = mock.patch.object(db, "db_pfad", lambda: self.pfad)
        p.start()
        self.addCleanup(p.stop)
        with db.schreiben(self.con):
            self.pid = db.einfuegen(self.con, "projekt", name="P", angelegt_utc=db.jetzt())
            self.pid2 = db.einfuegen(self.con, "projekt", name="Q", angelegt_utc=db.jetzt())

    def lies(self, wer, fassung=None) -> dict[str, Any]:
        s = ss.lesen(self.con, wer, fassung)
        self.assertIsNotNone(s, wer)
        assert s is not None
        return s

    def sicherungen(self):
        return sorted(n for n in os.listdir(self.daten) if n.startswith("sicherung") and n.endswith(".db"))

    def tabellen(self):
        return {r[0] for r in self.con.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}


class Migration(Grund):
    """Das Schema geht den EINEN Weg der AMW (TH156 Regel 13, G17): amw/schema.sql für neue Datenbanken, amw/migration_39.sql für
    bestehende, über db.migrieren (sichert selbst vorher, A2846). Das Modul selbst legt nichts an."""

    def objekte(self, con):
        return sorted(tuple(r) for r in con.execute(
            "SELECT type, name, tbl_name, sql FROM sqlite_master WHERE tbl_name IN (?, ?, ?)", ss.TABELLEN))

    def test_neue_datenbank_hat_die_tabellen(self):
        self.assertTrue(set(ss.TABELLEN) <= self.tabellen())
        self.assertEqual(self.con.execute("PRAGMA user_version").fetchone()[0], db.SCHEMA_VERSION)
        self.assertGreaterEqual(db.SCHEMA_VERSION, 39)
        self.assertEqual(self.sicherungen(), [])                           # neu angelegt: nichts zu sichern

    def test_38_nach_39_sichert_vorher_und_legt_wie_schema_sql_an(self):
        neu = self.objekte(self.con)
        self.assertEqual({o[0] for o in neu}, {"table", "index", "trigger"})
        with db.schreiben(self.con):
            for t in ("skill_projekt", "skill_fassung", "skill"):          # Stand von Schema 38: ohne Skill-Sammlung
                self.con.execute(f"DROP TABLE {t}")
        self.con.execute("PRAGMA user_version = 38")
        self.con.close()
        self.con = db.verbinde(self.pfad)                                  # erster Schreib-Zugriff migriert
        self.assertEqual(self.con.execute("PRAGMA user_version").fetchone()[0], db.SCHEMA_VERSION)
        self.assertEqual(self.objekte(self.con), neu)                       # genau wie in schema.sql
        self.assertEqual(self.con.execute("SELECT count(*) FROM projekt").fetchone()[0], 2)   # Bestand bleibt
        self.assertEqual(len(self.sicherungen()), 1)                        # KR17: erst gesichert …
        k = sqlite3.connect(os.path.join(self.daten, self.sicherungen()[0]))
        try:                                                                # … und zwar der Stand VOR der Migration
            self.assertFalse(set(ss.TABELLEN) & {r[0] for r in k.execute("SELECT name FROM sqlite_master WHERE type = 'table'")})
            self.assertEqual(k.execute("SELECT count(*) FROM projekt").fetchone()[0], 2)
        finally:
            k.close()
        ss.anlegen(self.con, **FACH)                                        # Zugriff und Trigger gehen nach der Migration
        self.assertEqual(self.lies("pdf-lesen")["stand"], "3f2a9c1")
        self.assertEqual(len(self.sicherungen()), 1)

    def test_modul_ohne_schema_arbeit(self):
        self.assertFalse(hasattr(ss, "einrichten"))
        with open(ss.__file__, encoding="utf-8") as f:
            quelle = f.read()
        for wort in ("CREATE ", "ALTER ", "DROP ", "sichern("):
            self.assertNotIn(wort, quelle)


class Zugriff(Grund):
    def test_anlegen_und_lesen_alle_felder(self):
        sid = ss.anlegen(self.con, projekte=[self.pid], **FACH)
        s = self.lies("pdf-lesen")
        self.assertEqual(s["id"], sid)
        for feld, wert in FACH.items():
            self.assertEqual(s[feld], wert, feld)
        self.assertEqual(s["projekte"], [self.pid])
        self.assertEqual(s["fassung"], 1)
        self.assertEqual(self.lies(sid)["name"], "pdf-lesen")    # auch über die Nummer

    def test_kategorien_fehlende_als_leere_liste(self):
        ss.anlegen(self.con, name="kurz", wofuer="Hält Antworten kurz.", art="regel", inhalt="Kurz antworten.",
                   kategorien={"rolle": ["lead"]})
        s = self.lies("kurz")
        self.assertEqual(s["kategorien"], {"taetigkeit": [], "rolle": ["lead"], "projektart": []})
        self.assertEqual(s["ebene"], "allgemein")
        self.assertEqual(s["projekte"], [])
        self.assertIsNone(s["stand"])                                      # eigene Regel: kein fester Stand nötig

    def test_pruefungen(self):
        falsch = [dict(FACH, art="sonst"), dict(FACH, ebene="welt"), dict(FACH, name=" "),
                  dict(FACH, wofuer=""), dict(FACH, wofuer="Erster Satz. Zweiter Satz."), dict(FACH, inhalt=""),
                  dict(FACH, kategorien={"farbe": ["rot"]}), dict(FACH, stand=None), dict(FACH, quelle=""),
                  dict(FACH, ebene="projektart", kategorien={"projektart": []}), dict(FACH, ebene="projekt")]
        for werte in falsch:
            with self.assertRaises(ValueError, msg=str(werte)):
                ss.anlegen(self.con, **werte)
        with self.assertRaises(ValueError):
            ss.anlegen(self.con, projekte=[9999], **FACH)                  # unbekanntes Projekt
        self.assertEqual(ss.liste(self.con), [])

    def test_name_nur_einmal(self):
        ss.anlegen(self.con, **FACH)
        with self.assertRaises(ValueError):
            ss.anlegen(self.con, **FACH)

    def test_ebenen(self):
        ss.anlegen(self.con, **dict(FACH, name="art", ebene="projektart"))
        ss.anlegen(self.con, **dict(FACH, name="nur-p", ebene="projekt"), projekte=[self.pid])
        self.assertEqual(self.lies("art")["ebene"], "projektart")
        self.assertEqual(self.lies("nur-p")["projekte"], [self.pid])

    def test_aendern_gibt_neue_fassung_alte_bleibt(self):
        ss.anlegen(self.con, projekte=[self.pid], **FACH)
        nr = ss.aendern(self.con, "pdf-lesen", inhalt="# PDF lesen\nneu", stand="9b8e7d6")
        self.assertEqual(nr, 2)
        s = self.lies("pdf-lesen")
        self.assertEqual((s["fassung"], s["inhalt"], s["stand"]), (2, "# PDF lesen\nneu", "9b8e7d6"))
        self.assertEqual(s["wofuer"], FACH["wofuer"])                      # Ungenanntes geht in die neue Fassung mit
        alt = self.lies("pdf-lesen", fassung=1)
        self.assertEqual((alt["fassung"], alt["inhalt"], alt["stand"]), (1, FACH["inhalt"], "3f2a9c1"))
        self.assertEqual([f["fassung"] for f in ss.fassungen(self.con, "pdf-lesen")], [1, 2])

    def test_aendern_projekte_und_kategorien(self):
        ss.anlegen(self.con, projekte=[self.pid], **FACH)
        ss.aendern(self.con, "pdf-lesen", projekte=[self.pid, self.pid2], kategorien={"rolle": ["lead", "arbeiter"]})
        s = self.lies("pdf-lesen")
        self.assertEqual(s["projekte"], [self.pid, self.pid2])
        self.assertEqual(s["kategorien"]["rolle"], ["lead", "arbeiter"])
        self.assertEqual(s["kategorien"]["taetigkeit"], [])

    def test_aendern_ohne_aenderung_keine_fassung(self):
        ss.anlegen(self.con, **FACH)
        self.assertEqual(ss.aendern(self.con, "pdf-lesen", inhalt=FACH["inhalt"]), 1)
        self.assertEqual(len(ss.fassungen(self.con, "pdf-lesen")), 1)

    def test_aendern_prueft_und_kennt_nur_felder(self):
        ss.anlegen(self.con, **FACH)
        with self.assertRaises(ValueError):
            ss.aendern(self.con, "pdf-lesen", art="nix")
        with self.assertRaises(ValueError):
            ss.aendern(self.con, "pdf-lesen", stand="")                    # Fach-Skill ohne festen Stand gibt es nicht
        with self.assertRaises(TypeError):
            ss.aendern(self.con, "pdf-lesen", farbe="rot")  # pyright: ignore[reportCallIssue] – gewollt: unbekanntes Feld
        with self.assertRaises(LookupError):
            ss.aendern(self.con, "gibt-es-nicht", inhalt="x")
        self.assertEqual(self.lies("pdf-lesen")["fassung"], 1)

    def test_fach_skill_fester_stand(self):
        ss.anlegen(self.con, **FACH)
        for t in ("skill", "skill_fassung"):                                # keine Spalte, die von selbst nachzieht
            spalten = {r[1] for r in self.con.execute(f"PRAGMA table_info({t})")}
            self.assertFalse(spalten & {"auto_update", "aktualisieren", "folgen"}, t)
        with self.assertRaises(sqlite3.DatabaseError):                       # eine Fassung wird nie überschrieben …
            with db.schreiben(self.con):
                self.con.execute("UPDATE skill_fassung SET inhalt = 'anders'")
        with self.assertRaises(sqlite3.DatabaseError):                       # … und nie gelöscht
            with db.schreiben(self.con):
                self.con.execute("DELETE FROM skill_fassung")
        s = self.lies("pdf-lesen")
        self.assertEqual((s["fassung"], s["stand"], s["inhalt"]), (1, "3f2a9c1", FACH["inhalt"]))

    def test_liste_mit_filtern(self):
        ss.anlegen(self.con, projekte=[self.pid], **FACH)
        ss.anlegen(self.con, name="kurz", wofuer="Hält Antworten kurz.", art="regel", inhalt="Kurz.",
                   kategorien={"rolle": ["lead"], "taetigkeit": ["planung"]}, ebene="projekt", projekte=[self.pid2])
        self.assertEqual([s["name"] for s in ss.liste(self.con)], ["kurz", "pdf-lesen"])
        self.assertEqual([s["name"] for s in ss.liste(self.con, art="fach")], ["pdf-lesen"])
        self.assertEqual([s["name"] for s in ss.liste(self.con, ebene="projekt")], ["kurz"])
        self.assertEqual([s["name"] for s in ss.liste(self.con, projekt=self.pid2)], ["kurz"])
        self.assertEqual([s["name"] for s in ss.liste(self.con, rolle="arbeiter")], ["pdf-lesen"])
        self.assertEqual([s["name"] for s in ss.liste(self.con, taetigkeit="planung")], ["kurz"])
        self.assertEqual([s["name"] for s in ss.liste(self.con, projektart="web")], ["pdf-lesen"])
        self.assertEqual(ss.liste(self.con)[1]["stand"], "3f2a9c1")          # jeweils die aktuelle Fassung

    def test_projekt_loeschen_nimmt_zuordnung_mit(self):
        from amw import projekt_loeschen
        ss.anlegen(self.con, projekte=[self.pid, self.pid2], **FACH)
        r = projekt_loeschen.loeschen(self.con, self.pid2, "Entwickler", "Q", ziel=os.path.join(self.ordner.name, "vorher"),
                                      ueberall=False)                         # nur hier – nie online
        self.assertEqual(r["zeilen"].get("skill_projekt"), 1)
        self.assertEqual(self.lies("pdf-lesen")["projekte"], [self.pid])


if __name__ == "__main__":
    unittest.main()
