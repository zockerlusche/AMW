"""A2931 (TH200 D „Änderungen“): ein Thema abgelöst oder zurückgezogen – Zustand über den einen Schema-Weg (schema.sql +
migration_44.sql + SCHEMA_VERSION 44, db.migrieren sichert vorher, KR17), Folgen je Stand des Meilensteins, Feinplaner angestoßen
(nie der Themen-Planer). Betroffen ist, was über bogen_thema/aufgabe_thema (A2922) am Thema hängt."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import json
import os
import re
import sqlite3
import tempfile
import unittest
from unittest import mock

from amw import db, feinplanung, kern, planer, thema_abloesen as ta, verknuepfung as vk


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
        kern.agent_neu(self.con, self.pid, "TL", rolle="lead")
        kern.agent_neu(self.con, self.pid, "CC1")
        self.angestossen = []                                                           # Feinplaner: nur mitschreiben
        p = mock.patch.object(feinplanung, "anstossen", lambda con, pid, boegen, **k: self.angestossen.append((boegen, k)) or {})
        p.start()
        self.addCleanup(p.stop)
        p = mock.patch.object(planer, "anstossen", side_effect=AssertionError("nie der Themen-Planer"))
        p.start()
        self.addCleanup(p.stop)

    def thema(self, name):
        with db.schreiben(self.con):
            return db.einfuegen(self.con, "thema", projekt_id=self.pid, name=name, angelegt_von="TL", angelegt_utc=db.jetzt())

    def bogen(self, titel, *themen, status="geplant", nr=1):
        with db.schreiben(self.con):
            b = db.einfuegen(self.con, "bogen", projekt_id=self.pid, nr=nr, titel=titel, status=status, angelegt_von="TL",
                             angelegt_utc=db.jetzt())
        for t in themen:
            vk.meilenstein_verknuepfen(self.con, b, t, "TL")
        return b

    def aufgabe(self, titel, bogen_id, *themen, status="wartet"):
        with db.schreiben(self.con):
            a = db.einfuegen(self.con, "aufgabe", projekt_id=self.pid, titel=titel, angelegt_von="TL", angelegt_utc=db.jetzt(),
                             bogen_id=bogen_id, status=status, agent="CC1")
        for t in themen:
            vk.arbeitsgang_verknuepfen(self.con, a, t, "TL")
        return a

    def status(self, tabelle, nr):
        return self.con.execute(f"SELECT status FROM {tabelle} WHERE id = ?", (nr,)).fetchone()[0]


class Setzen(Grund):
    def test_zustand_und_verlauf(self):
        alt, neu = self.thema("Kasse alt"), self.thema("Kasse neu")
        r = ta.setzen(self.con, self.pid, "TL", alt, "abgeloest", "durch die neue Kasse", durch=neu)
        self.assertEqual((r["thema"], r["art"]), (alt, "abgeloest"))
        t = self.con.execute("SELECT status, abgeloest_durch FROM thema WHERE id = ?", (alt,)).fetchone()
        self.assertEqual(tuple(t), ("abgeloest", neu))
        e = self.con.execute("SELECT von, text FROM plan_ereignis WHERE art = 'thema_abgeloest'").fetchone()
        self.assertEqual(e["von"], "TL")
        self.assertEqual(json.loads(e["text"]), {"thema": alt, "grund": "durch die neue Kasse", "durch": neu})
        z = self.thema("Gutschein")
        ta.setzen(self.con, self.pid, kern.ENTWICKLER, "Gutschein", "zurueckgezogen", "brauchen wir nicht")   # Name geht auch
        self.assertEqual(tuple(self.con.execute("SELECT status, abgeloest_durch FROM thema WHERE id = ?", (z,)).fetchone()),
                         ("zurueckgezogen", None))
        self.assertEqual(self.status("thema", neu), "aktiv")

    def test_nur_mensch_oder_lead_mit_grund_und_einmal(self):
        t, u = self.thema("Kasse"), self.thema("Lager")
        for von, art, grund, durch in (("CC1", "abgeloest", "x", None), ("TL", "abgeloest", " ", None), ("TL", "weg", "x", None),
                                       ("TL", "zurueckgezogen", "x", u), ("TL", "abgeloest", "x", t), ("TL", "abgeloest", "x", 9999)):
            with self.subTest(von=von, art=art, grund=grund, durch=durch), self.assertRaises(kern.AmwFehler):
                ta.setzen(self.con, self.pid, von, t, art, grund, durch=durch)
        self.assertEqual(self.status("thema", t), "aktiv")
        ta.setzen(self.con, self.pid, "TL", t, "zurueckgezogen", "weg")
        with self.assertRaises(kern.AmwFehler):                                         # keine zweite Kennzeichnung, keine Rücknahme
            ta.setzen(self.con, self.pid, "TL", t, "abgeloest", "doch")
        with self.assertRaises(kern.AmwFehler):                                         # ein ungültiges Thema löst nichts ab
            ta.setzen(self.con, self.pid, "TL", u, "abgeloest", "x", durch=t)


class NurAnDiesemThema(Grund):
    def test_nicht_fertiger_meilenstein_verworfen_laufende_bauen_zu_ende_eine_frage(self):
        t = self.thema("Kasse")
        m = self.bogen("Kasse", t, status="aktiv")
        warten, block, laeuft, fertig = (self.aufgabe(n, m, t, status=s) for n, s in
                                         (("a", "wartet"), ("b", "blockiert"), ("c", "laeuft"), ("d", "fertig")))
        ohne = self.aufgabe("ohne Thema", m)                                               # hängt nur am Meilenstein
        r = ta.setzen(self.con, self.pid, "TL", t, "zurueckgezogen", "Kasse fällt weg")
        self.assertEqual(self.status("bogen", m), "verworfen")
        self.assertEqual(r["meilensteine_verworfen"], [m])
        self.assertEqual({a: self.status("aufgabe", a) for a in (warten, block, laeuft, fertig, ohne)},
                         {warten: "verworfen", block: "verworfen", laeuft: "laeuft", fertig: "fertig", ohne: "verworfen"})
        beleg = self.con.execute("SELECT beleg FROM aufgabe WHERE id = ?", (warten,)).fetchone()[0]
        self.assertIn(f"TH{t} zurückgezogen (Ereignis ", beleg)
        self.assertEqual(r["laufen_zu_ende"], [laeuft])
        f = self.con.execute("SELECT an, kurz, empfehlung FROM frage WHERE projekt_id = ?", (self.pid,)).fetchall()
        self.assertEqual(len(f), 1)                                                     # EINE Frage an den Lead
        self.assertEqual((f[0]["an"], f[0]["empfehlung"]), ("tl", "A"))
        self.assertIn(f"A{laeuft}", f[0]["kurz"])
        self.assertEqual(self.angestossen, [])

    def test_fertiger_bleibt_unangetastet(self):
        t = self.thema("Kasse")
        m = self.bogen("Kasse", t, status="fertig")
        a = self.aufgabe("a", m, t, status="fertig")
        r = ta.setzen(self.con, self.pid, "TL", t, "abgeloest", "alt")
        self.assertEqual((self.status("bogen", m), self.status("aufgabe", a)), ("fertig", "fertig"))
        self.assertEqual((r["meilensteine_verworfen"], r["frage"], self.angestossen), ([], None, []))

    def test_zweites_thema_erst_wenn_auch_das_ungueltig_ist(self):
        t, u = self.thema("Kasse"), self.thema("Lager")
        m = self.bogen("Kasse und Lager", t, u)
        ta.setzen(self.con, self.pid, "TL", t, "zurueckgezogen", "weg")
        self.assertEqual(self.status("bogen", m), "geplant")
        ta.setzen(self.con, self.pid, "TL", u, "zurueckgezogen", "auch weg")
        self.assertEqual(self.status("bogen", m), "verworfen")


class FolgenJeStand(Grund):
    """Meilenstein mit einem weiteren aktiven Thema (TH200 „Folgen je Stand“): nie verworfen, Feinplaner je Meilenstein."""
    def setUp(self):
        super().setUp()
        self.t, self.bleibt = self.thema("Kasse"), self.thema("Lager")

    def test_nicht_fein_geplant_nichts(self):
        m = self.bogen("M", self.t, self.bleibt)
        r = ta.setzen(self.con, self.pid, "TL", self.t, "zurueckgezogen", "weg")
        self.assertEqual((r["nichts"], self.angestossen, self.status("bogen", m)), ([m], [], "geplant"))

    def test_fein_geplant_nicht_gestartet_neu_planen(self):
        m = self.bogen("M", self.t, self.bleibt)
        self.aufgabe("geplantes Paket", m, self.bleibt)
        r = ta.setzen(self.con, self.pid, "TL", self.t, "abgeloest", "anders")
        self.assertEqual(r["neu_geplant"], [m])
        self.assertEqual(len(self.angestossen), 1)
        boegen, k = self.angestossen[0]
        self.assertEqual(boegen, [m])
        self.assertIn(f"neu geplant wegen TH{self.t} abgelöst", k["hinweis"])
        self.assertFalse(k.get("nacharbeit"))

    def test_fein_geplant_aus_dem_entwurf(self):
        m = self.bogen("M", self.t, self.bleibt)
        with db.schreiben(self.con):
            feinplanung._ereignis(self.con, self.pid, "AMW", feinplanung.ENTWURF, boegen=[m], fassung=1)
        self.assertEqual(ta.setzen(self.con, self.pid, "TL", self.t, "abgeloest", "anders")["neu_geplant"], [m])

    def test_laeuft_oder_wartet_auf_abnahme_nachtrag(self):
        for i, offen in enumerate((True, False)):                                       # läuft · alle Pakete fertig (wartet auf Abnahme)
            with self.subTest(laeuft=offen):
                t = self.thema(f"Thema {i}")
                m = self.bogen(f"M{i}", t, self.bleibt, status="aktiv", nr=i + 1)
                anderes = self.aufgabe("anderes Thema", m, self.bleibt, status="wartet" if offen else "fertig")
                eigenes = self.aufgabe("dieses Thema", m, t, status="wartet")
                self.angestossen.clear()
                r = ta.setzen(self.con, self.pid, "TL", t, "zurueckgezogen", "weg")
                self.assertEqual(r["nacharbeit"], [m])
                self.assertEqual(self.angestossen, [([m], {"hinweis": mock.ANY, "nacharbeit": True})])
                self.assertEqual(self.status("bogen", m), "aktiv")
                self.assertEqual(self.status("aufgabe", eigenes), "verworfen")          # Arbeitsgang nur an diesem Thema
                self.assertEqual(self.status("aufgabe", anderes), "wartet" if offen else "fertig")   # nicht betroffene laufen weiter

    def test_zurueckgestellt_nichts(self):
        m = self.bogen("M", self.t, self.bleibt, status="zurueckgestellt")
        r = ta.setzen(self.con, self.pid, "TL", self.t, "zurueckgezogen", "weg")
        self.assertEqual((r["nichts"], self.angestossen, self.status("bogen", m)), ([m], [], "zurueckgestellt"))

    def test_arbeitsgang_mit_weiterem_aktiven_thema_bleibt(self):
        m = self.bogen("M", self.t, self.bleibt, status="aktiv")
        a = self.aufgabe("beides", m, self.t, self.bleibt)
        ta.setzen(self.con, self.pid, "TL", self.t, "zurueckgezogen", "weg")
        self.assertEqual(self.status("aufgabe", a), "wartet")


class Migration(Grund):
    def spalten(self, con):
        return [tuple(r) for r in con.execute("PRAGMA table_info(thema)")]

    def test_neue_datenbank(self):
        self.assertGreaterEqual(db.SCHEMA_VERSION, 44)                                 # A2967: danach Schema 45
        self.assertEqual(self.con.execute("PRAGMA user_version").fetchone()[0], db.SCHEMA_VERSION)
        self.assertEqual([s[1] for s in self.spalten(self.con)][-2:], ["status", "abgeloest_durch"])
        t = self.thema("Kasse")
        self.assertEqual(self.status("thema", t), "aktiv")
        with self.assertRaises(sqlite3.IntegrityError), db.schreiben(self.con):
            self.con.execute("UPDATE thema SET status = 'weg' WHERE id = ?", (t,))

    def test_43_nach_44_auf_einer_kopie_sichert_vorher(self):
        ordner = os.path.dirname(self.pfad)
        sicherungen = lambda: sorted(n for n in os.listdir(ordner) if n.startswith("sicherung") and n.endswith(".db"))   # noqa: E731
        neu, objekte = self.spalten(self.con), sorted(tuple(r) for r in self.con.execute(
            "SELECT type, name FROM sqlite_master WHERE tbl_name = 'thema'"))
        self.con.close()
        with open(os.path.join(db.HIER, "schema.sql"), encoding="utf-8") as f:            # Stand von Schema 43: ohne die zwei Spalten
            alt = f.read()
        zeilen = [z for z in alt.splitlines() if not z.startswith(("  status         TEXT NOT NULL DEFAULT 'aktiv'", "  abgeloest_durch "))]
        alt = re.sub(r"(strftime\('%Y-%m-%dT%H:%M:%SZ', 'now'\)\)),(\s*\);\s*CREATE UNIQUE INDEX thema_name)", r"\1\2",
                     "\n".join(zeilen))
        self.assertNotIn("abgeloest_durch", alt)
        kopie = os.path.join(ordner, "kopie.db")                                        # die Migration läuft auf einer Kopie
        k = sqlite3.connect(kopie)
        k.executescript(alt)
        k.execute("PRAGMA user_version = 43")
        k.execute("INSERT INTO projekt (id, name, angelegt_utc) VALUES (?, 'Shop', '2026-12-13T00:00:00Z')", (self.pid,))
        t = k.execute("INSERT INTO thema (projekt_id, name, angelegt_von, angelegt_utc) VALUES (?, 'Kasse', 'TL', 'x')", (self.pid,)).lastrowid
        m = k.execute("INSERT INTO bogen (projekt_id, nr, titel, angelegt_von, angelegt_utc) VALUES (?, 1, 'M', 'TL', 'x')", (self.pid,)).lastrowid
        k.execute("INSERT INTO bogen_thema (bogen_id, thema_id, angelegt_von, angelegt_utc) VALUES (?, ?, 'TL', 'x')", (m, t))
        k.commit()
        self.assertNotIn("status", [r[1] for r in k.execute("PRAGMA table_info(thema)")])
        k.close()
        self.pfad = kopie
        p = mock.patch.object(db, "db_pfad", lambda: kopie)
        p.start()
        self.addCleanup(p.stop)
        vorher = sicherungen()
        self.con = db.verbinde(kopie)                                                   # Öffnen zum Schreiben migriert
        self.assertEqual(self.con.execute("PRAGMA user_version").fetchone()[0], db.SCHEMA_VERSION)
        self.assertEqual(self.spalten(self.con), neu)                                   # Spalten wie in schema.sql
        self.assertEqual(sorted(tuple(r) for r in self.con.execute("SELECT type, name FROM sqlite_master WHERE tbl_name = 'thema'")),
                         objekte)                                                       # Trigger und Index bleiben
        self.assertEqual(self.con.execute("PRAGMA foreign_key_check").fetchall(), [])
        self.assertEqual(self.status("thema", t), "aktiv")                              # Bestand ist aktiv
        self.assertEqual(vk.meilensteine_thema(self.con, t)[0]["bogen_id"], m)
        dazu = sorted(set(sicherungen()) - set(vorher))
        self.assertEqual(len(dazu), 1)                                                  # KR17: erst gesichert – der Stand VOR der Migration
        k = sqlite3.connect(os.path.join(ordner, dazu[0]))
        try:
            self.assertEqual(k.execute("PRAGMA user_version").fetchone()[0], 43)
            self.assertNotIn("status", [r[1] for r in k.execute("PRAGMA table_info(thema)")])
        finally:
            k.close()
        ta.setzen(self.con, self.pid, kern.ENTWICKLER, t, "zurueckgezogen", "weg")      # Zugriff geht nach der Migration
        self.assertEqual(self.status("bogen", m), "verworfen")

    def test_modul_ohne_schema_arbeit(self):
        with open(ta.__file__, encoding="utf-8") as f:
            quelle = f.read()
        for wort in ("CREATE ", "ALTER ", "DROP ", "sqlite_master"):
            self.assertNotIn(wort, quelle)


if __name__ == "__main__":
    unittest.main()
