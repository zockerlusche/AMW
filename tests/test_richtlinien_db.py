"""Richtlinien in der Datenbank (Paket 2867, TH195 Punkt 5 und 15): eine Tabelle für die Arbeitsregeln eines Projekts (KR), die
Grundregeln der Vorlage und die beiden festen Regelsätze des Headless-Auftrags (auftrag_p.md, A2708) – jede mit Fassung und Verlauf.
Der Import übernimmt den heutigen Wortlaut unverändert; Ändern schreibt eine neue Fassung, die alte bleibt im Verlauf.
Schema über schema.sql und migration_40.sql (db.migrieren sichert vorher, KR17) – das Modul selbst legt nichts an."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import io
import os
import sqlite3
from contextlib import redirect_stderr, redirect_stdout
from typing import Any
from unittest import mock

from amw import cli, db, regelwerk, richtlinien_db as rl
from tests.test_projekte import ZweiProjekte

SATZ_1 = "Baue nur, was im Ziel steht – nichts Sichtbares dazu, nichts vom Auftrag weglassen; was du ablöst, entfernst du (KR28)."   # B3092
SATZ_2 = "Klarstellungen und Nachträge im Ziel gehen vor dem Titel."


class Grund(ZweiProjekte):
    def regel(self, pid, nr, text, vorlage=None, ebene="arbeit"):
        with db.schreiben(self.con):
            db.einfuegen(self.con, "regel", ebene=ebene, projekt_id=pid, nr=nr, text=text, vorlage=vorlage, stand_utc=db.jetzt())

    def lies(self, kennung, pid=None, fassung=None) -> dict[str, Any]:
        r = rl.lesen(self.con, kennung, pid, fassung)
        self.assertIsNotNone(r, kennung)
        assert r is not None
        return r

    def setUp(self):
        super().setUp()
        self.regel(self.a, 1, "Versionen. Shop: jede Auslieferung bekommt eine Version.", "G1/7")
        self.regel(self.a, 9, "Das Wort des Menschen gilt wörtlich. Shop: seine Aussagen wörtlich erfassen.", "G9/7")
        self.regel(self.a, 12, "Eigene Regel. Nur im Shop – mit einem langen Rest, der in der Kurzform nicht steht.")
        self.regel(self.b, 1, "Versionen. Spiel: eigene Fassung.", "G1/7")


class Migration(Grund):
    """Das Schema geht den EINEN Weg der AMW (TH156 Regel 13, G17): amw/schema.sql für neue Datenbanken, amw/migration_40.sql für
    bestehende, über db.migrieren (sichert selbst vorher, A2846)."""
    TABELLEN = ("richtlinie", "richtlinie_fassung")

    def objekte(self):
        return sorted(tuple(r) for r in self.con.execute(
            "SELECT type, name, tbl_name, sql FROM sqlite_master WHERE tbl_name IN (?, ?)", self.TABELLEN))

    def sicherungen(self, ordner):
        return sorted(n for n in os.listdir(ordner) if n.startswith("sicherung") and n.endswith(".db"))

    def test_neue_datenbank_hat_die_tabellen(self):
        self.assertEqual({o[1] for o in self.objekte() if o[0] == "table"}, set(self.TABELLEN))
        self.assertGreaterEqual(db.SCHEMA_VERSION, 40)
        self.assertEqual(self.con.execute("PRAGMA user_version").fetchone()[0], db.SCHEMA_VERSION)

    def test_39_nach_40_sichert_vorher_und_legt_wie_schema_sql_an(self):
        pfad = os.environ["AMW_DB"]
        ordner = os.path.dirname(pfad)
        neu = self.objekte()
        self.assertEqual({o[0] for o in neu}, {"table", "index", "trigger"})
        with db.schreiben(self.con):
            for t in ("richtlinie_fassung", "richtlinie"):                 # Stand von Schema 39: ohne Richtlinien
                self.con.execute(f"DROP TABLE {t}")
        self.con.execute("PRAGMA user_version = 39")
        vorher = self.sicherungen(ordner)
        self.con.close()
        self.con = db.verbinde(pfad)                                       # erster Schreib-Zugriff migriert
        self.assertEqual(self.con.execute("PRAGMA user_version").fetchone()[0], db.SCHEMA_VERSION)
        self.assertEqual(self.objekte(), neu)                               # genau wie in schema.sql
        dazu = sorted(set(self.sicherungen(ordner)) - set(vorher))
        self.assertEqual(len(dazu), 1)                                      # KR17: erst gesichert – der Stand VOR der Migration
        k = sqlite3.connect(os.path.join(ordner, dazu[0]))
        try:
            self.assertFalse(set(self.TABELLEN) & {r[0] for r in k.execute("SELECT name FROM sqlite_master WHERE type = 'table'")})
        finally:
            k.close()
        self.assertGreater(rl.importieren(self.con, self.a), 0)             # Import und Zugriff gehen nach der Migration

    def test_verlauf_wird_nie_geaendert_oder_geloescht(self):
        rl.importieren(self.con)
        for sql in ("UPDATE richtlinie_fassung SET text = 'anders'", "DELETE FROM richtlinie_fassung"):
            with self.assertRaises(sqlite3.DatabaseError, msg=sql):
                with db.schreiben(self.con):
                    self.con.execute(sql)
        self.assertEqual(self.lies("G1")["fassung"], 1)

    def test_projekt_loeschen_nimmt_seine_kr_samt_verlauf_mit(self):
        from amw import projekt_loeschen
        rl.importieren(self.con, self.a)
        rl.importieren(self.con, self.b)
        rl.aendern(self.con, "KR1", "Spiel: zweite Fassung.", "TL", pid=self.b)
        r = projekt_loeschen.loeschen(self.con, self.b, "Entwickler", "Spiel", ziel=os.path.join(self.ordner.name, "vorher"),
                                      ueberall=False)                         # die Schutz-Trigger ruhen dafür – nur hier, nie online
        self.assertEqual(r["zeilen"].get("richtlinie"), 1)
        self.assertEqual(r["zeilen"].get("richtlinie_fassung"), 2)
        self.assertIsNone(rl.lesen(self.con, "KR1", self.b))
        self.assertEqual(self.lies("KR1", self.a)["fassung"], 1)               # das andere Projekt und die Regeln für alle bleiben
        self.assertEqual(self.lies("G1")["fassung"], 1)
        with self.assertRaises(sqlite3.DatabaseError):                         # danach schützen die Trigger wieder
            with db.schreiben(self.con):
                self.con.execute("DELETE FROM richtlinie_fassung")

    def test_modul_ohne_schema_arbeit(self):
        with open(rl.__file__, encoding="utf-8") as f:
            quelle = f.read()
        for wort in ("CREATE ", "ALTER ", "DROP ", "sqlite_master"):
            self.assertNotIn(wort, quelle)


class Import(Grund):
    def test_ohne_import_leer(self):
        self.assertEqual(rl.liste(self.con), [])
        self.assertIsNone(rl.lesen(self.con, "G1"))
        self.assertEqual(rl.kurzform(self.con, self.a), "")

    def test_grundregeln_unveraendert(self):
        rl.importieren(self.con)
        vorlage = regelwerk.vorlage("de")
        g = rl.liste(self.con, art=rl.GRUNDREGEL)
        self.assertEqual([r["kennung"] for r in g], [r["nr"] for r in vorlage["regeln"]])
        for r, v in zip(g, vorlage["regeln"]):
            self.assertEqual((r["titel"], r["text"], r["fassung"]), (v["titel"], v["text"], 1))
            self.assertIsNone(r["projekt_id"])

    def test_die_beiden_regelsaetze_aus_auftrag_p(self):
        rl.importieren(self.con)
        a = rl.liste(self.con, art=rl.AUFTRAG)
        self.assertEqual([r["text"] for r in a], [SATZ_1, SATZ_2])
        with open(rl.AUFTRAG_VORLAGE, encoding="utf-8") as f:
            vorlage = f.read()
        for r in a:
            self.assertNotIn(r["text"], vorlage)                                 # A2873: nur noch aus der Datenbank eingefügt

    def test_kr_je_projekt_im_wortlaut(self):
        rl.importieren(self.con, self.a)
        rl.importieren(self.con, self.b)
        shop = rl.liste(self.con, self.a, art=rl.KR)
        self.assertEqual([r["kennung"] for r in shop], ["KR1", "KR9", "KR12"])
        self.assertEqual(self.lies("KR9", self.a)["text"], "Das Wort des Menschen gilt wörtlich. Shop: seine Aussagen wörtlich erfassen.")
        self.assertEqual(self.lies("KR9", self.a)["quelle"], "G9/7")
        self.assertEqual(self.lies("KR1", self.b)["text"], "Versionen. Spiel: eigene Fassung.")
        self.assertIsNone(rl.lesen(self.con, "KR9", self.b))                    # Projekte bleiben getrennt

    def test_nur_arbeitsregeln_als_kr(self):
        self.regel(self.a, 1, "Projektregel. Gehört nicht zu den KR.", ebene="projekt")
        rl.importieren(self.con, self.a)
        self.assertNotIn("Projektregel. Gehört nicht zu den KR.", [r["text"] for r in rl.liste(self.con, self.a, art=rl.KR)])

    def test_zweiter_import_aendert_nichts(self):
        n = rl.importieren(self.con, self.a)
        self.assertEqual(n, len(regelwerk.vorlage("de")["regeln"]) + 2 + 3)
        rl.aendern(self.con, "KR9", "Neu gefasst.", "TL", pid=self.a)
        self.assertEqual(rl.importieren(self.con, self.a), 0)
        self.assertEqual(self.lies("KR9", self.a)["text"], "Neu gefasst.")   # eine geänderte Fassung bleibt


class DienstRunde(Grund):
    """Lead 12.12. (P1909): die AMW übernimmt den heutigen Wortlaut selbst – in der Aufsicht des Dienstes, einmal je Projekt,
    nur Fehlendes, mit einem Ereignis über die Zahl neu angelegter Richtlinien. Kein Befehl, den sich jemand merken muss."""

    def ereignisse(self):
        return [(r["projekt_id"], r["von"], r["text"]) for r in self.con.execute(
            "SELECT projekt_id, von, text FROM plan_ereignis WHERE art = ? ORDER BY id", (rl.EREIGNIS,))]

    def test_aufsicht_legt_alles_an_zweite_runde_nichts(self):
        from amw import dienst
        self.assertEqual(rl.liste(self.con), [])
        dienst.Dienst(self.con).aufsicht()
        g = len(regelwerk.vorlage("de")["regeln"])
        self.assertEqual(len(rl.liste(self.con, art=rl.GRUNDREGEL)), g)
        self.assertEqual([r["kennung"] for r in rl.liste(self.con, art=rl.AUFTRAG)], ["AP1", "AP2"])
        self.assertEqual([r["kennung"] for r in rl.liste(self.con, self.a, art=rl.KR) if r["projekt_id"] == self.a], ["KR1", "KR9", "KR12"])
        self.assertEqual([r["kennung"] for r in rl.liste(self.con, self.b, art=rl.KR) if r["projekt_id"] == self.b], ["KR1"])
        self.assertEqual(sorted(e[0] for e in self.ereignisse()), [self.a, self.b])
        self.assertEqual(sum(int(e[2].split()[0]) for e in self.ereignisse()), g + 2 + 3 + 1)   # jede neue genau einmal gezählt
        self.assertTrue(all(e[1] == "AMW" for e in self.ereignisse()))
        vorher = self.ereignisse()
        dienst.Dienst(self.con).aufsicht()                                     # zweite Runde (auch nach Neustart): 0 neu
        self.assertEqual(self.ereignisse(), vorher)
        self.assertEqual(len(rl.liste(self.con, art=rl.GRUNDREGEL)), g)

    def test_runde_gibt_neu_je_projekt_und_aendert_nichts_vorhandenes(self):
        self.assertEqual(rl.runde(self.con), {self.a: len(regelwerk.vorlage("de")["regeln"]) + 2 + 3, self.b: 1})
        rl.aendern(self.con, "KR9", "Neu gefasst.", "TL", pid=self.a)
        self.assertEqual(rl.runde(self.con), {})
        self.assertEqual(self.lies("KR9", self.a)["text"], "Neu gefasst.")
        self.regel(self.a, 13, "Neue Arbeitsregel. Kam nach dem ersten Import dazu.")
        self.assertEqual(rl.runde(self.con), {self.a: 1})                    # eine neue KR kommt beim nächsten Mal dazu


class Fassungen(Grund):
    def setUp(self):
        super().setUp()
        rl.importieren(self.con, self.a)

    def test_aendern_gibt_neue_fassung_und_verlauf(self):
        alt = self.lies("G9")["text"]
        self.assertEqual(rl.aendern(self.con, "G9", "Neuer Wortlaut.", "TL", grund="TH195"), 2)
        r = self.lies("G9")
        self.assertEqual((r["text"], r["fassung"]), ("Neuer Wortlaut.", 2))
        v = rl.verlauf(self.con, "G9")
        self.assertEqual([(x["fassung"], x["text"]) for x in v], [(1, alt), (2, "Neuer Wortlaut.")])
        self.assertEqual((v[1]["von"], v[1]["grund"]), ("TL", "TH195"))

    def test_fassung_lesen(self):
        alt = self.lies("KR1", self.a)["text"]
        rl.aendern(self.con, "KR1", "Zweite.", "TL", pid=self.a)
        rl.aendern(self.con, "KR1", "Dritte.", "TL", pid=self.a)
        self.assertEqual(self.lies("KR1", self.a, fassung=1)["text"], alt)
        self.assertEqual(self.lies("KR1", self.a, fassung=2)["text"], "Zweite.")
        self.assertEqual(self.lies("KR1", self.a)["fassung"], 3)
        self.assertIsNone(rl.lesen(self.con, "KR1", self.a, fassung=9))

    def test_gleicher_wortlaut_keine_neue_fassung(self):
        r = self.lies("AP1")
        with self.assertRaises(ValueError):
            rl.aendern(self.con, "AP1", r["text"], "TL")
        self.assertEqual(len(rl.verlauf(self.con, "AP1")), 1)

    def test_leer_oder_unbekannt_abgewiesen(self):
        with self.assertRaises(ValueError):
            rl.aendern(self.con, "G1", "   ", "TL")
        with self.assertRaises(LookupError):
            rl.aendern(self.con, "KR77", "Text.", "TL", pid=self.a)

    def test_titel_aendern(self):
        rl.aendern(self.con, "G1", "Neuer Text.", "TL", titel="Neuer Titel")
        self.assertEqual(self.lies("G1")["titel"], "Neuer Titel")
        self.assertEqual(self.lies("G1", fassung=1)["titel"], regelwerk.vorlage("de")["regeln"][0]["titel"])



class Befehl(Grund):
    """A3041 (B3092): „amw richtlinie aendern <Kennung> --text …“ – neue Fassung über richtlinien_db.aendern; damit setzt der Lead AP1 im
    Bestand, ohne die Seite des Menschen zu bedienen. KR… ändert der Lead des Projekts (oder der Mensch); Grundregeln und Auftragssätze
    (G…, AP… – ohne Projekt, für alle) nur der Mensch. A3076 (ein Kern für alle Projekte): auch der Lead des Projekts, in dem die AMW
    gebaut wird, hat dafür kein Sonderrecht mehr (vorher P2200)."""

    def setUp(self):
        super().setUp()
        rl.importieren(self.con, self.a)
        rl.importieren(self.con, self.b)

    def mensch(self, *args, projekt="Webshop"):
        with mock.patch.object(cli, "_aus_agenten_sitzung", return_value=False):        # der Mensch im eigenen Terminal
            return self.cli(*args, "--von", "Entwickler", projekt=projekt)

    def cli(self, *args, projekt="Webshop"):
        aus, fehler = io.StringIO(), io.StringIO()
        with redirect_stdout(aus), redirect_stderr(fehler):
            rc = cli.main([*args, "--projekt", projekt])
        return rc, aus.getvalue() + fehler.getvalue()

    def test_auftragssatz_ap1_neu(self):
        self.assertEqual(rl.AUFTRAG_SAETZE[0], SATZ_1)

    def test_mensch_aendert_mit_neuer_fassung(self):
        rc, aus = self.mensch("richtlinie", "aendern", "AP1", "--text", "Neuer Satz.", "--grund", "B3092")
        self.assertEqual(rc, 0, aus)
        self.assertIn("AP1", aus)
        r = self.lies("AP1")
        self.assertEqual((r["text"], r["fassung"]), ("Neuer Satz.", 2))
        v = rl.verlauf(self.con, "AP1")
        self.assertEqual((v[-1]["von"], v[-1]["grund"]), ("Entwickler", "B3092"))

    def test_lead_auch_im_projekt_der_amw_nur_kr(self):
        rc, aus = self.cli("richtlinie", "aendern", "AP1", "--text", "Vom Lead.", "--von", "TL")       # A3076: kein Sonderrecht
        self.assertNotEqual(rc, 0)
        self.assertIn("Mensch", aus)
        self.assertEqual(self.lies("AP1")["fassung"], 1)

    def test_kr_des_projekts(self):
        rc, aus = self.cli("richtlinie", "aendern", "KR9", "--text", "Neu im Shop.", "--von", "TL")
        self.assertEqual(rc, 0, aus)
        self.assertEqual(self.lies("KR9", self.a)["text"], "Neu im Shop.")

    def test_anderer_agent_abgewiesen(self):
        rc, aus = self.cli("richtlinie", "aendern", "AP1", "--text", "Von Shop1.", "--von", "Shop1")
        self.assertNotEqual(rc, 0)
        self.assertIn("Lead", aus)
        self.assertEqual(self.lies("AP1")["fassung"], 1)

    def test_lead_eines_anderen_projekts_nur_seine_kr(self):
        for kennung in ("AP1", "G14"):                                      # gelten für alle – nicht der Lead von „Spiel“
            rc, aus = self.cli("richtlinie", "aendern", kennung, "--text", "Vom Spiel.", "--von", "TL", projekt="Spiel")
            self.assertNotEqual(rc, 0, kennung)
            self.assertIn("Mensch", aus)
            self.assertEqual(self.lies(kennung)["fassung"], 1, kennung)
        rc, aus = self.cli("richtlinie", "aendern", "KR1", "--text", "Spiel: neu.", "--von", "TL", projekt="Spiel")
        self.assertEqual(rc, 0, aus)
        self.assertEqual(self.lies("KR1", self.b)["text"], "Spiel: neu.")
        self.assertEqual(self.lies("KR1", self.a)["fassung"], 1)           # das andere Projekt bleibt, wie es ist

    def test_mensch_darf_alles(self):
        with mock.patch.object(cli, "_aus_agenten_sitzung", return_value=False):        # der Mensch im eigenen Terminal
            rc, aus = self.cli("richtlinie", "aendern", "G14", "--text", "Vom Menschen.", "--von", "Entwickler", projekt="Spiel")
        self.assertEqual(rc, 0, aus)
        self.assertEqual(self.lies("G14")["text"], "Vom Menschen.")

    def test_unbekannt_und_unveraendert(self):
        rc, aus = self.mensch("richtlinie", "aendern", "AP9", "--text", "x.")
        self.assertNotEqual(rc, 0)
        self.assertIn("AP9", aus)
        rc, aus = self.mensch("richtlinie", "aendern", "AP2", "--text", SATZ_2)
        self.assertNotEqual(rc, 0)
        self.assertIn("unverändert", aus)

class Kurzform(Grund):
    def setUp(self):
        super().setUp()
        rl.importieren(self.con, self.a)

    def test_regelsaetze_im_wortlaut_kr_als_titel(self):
        k = rl.kurzform(self.con, self.a)
        self.assertIn(f"- {SATZ_1}", k)
        self.assertIn(f"- {SATZ_2}", k)
        self.assertIn("KR1 Versionen", k)
        self.assertIn("KR12 Eigene Regel", k)
        self.assertNotIn("langen Rest", k)
        self.assertNotIn("Spiel", k)

    def test_wortlaut_regeln_ganz(self):
        self.assertIn("KR9 im Wortlaut: Das Wort des Menschen gilt wörtlich. Shop: seine Aussagen wörtlich erfassen.",
                      rl.kurzform(self.con, self.a))

    def test_kurzform_zeigt_die_geltende_fassung(self):
        rl.aendern(self.con, "AP2", "Klarstellungen im Ziel gehen vor.", "TL")
        k = rl.kurzform(self.con, self.a)
        self.assertIn("- Klarstellungen im Ziel gehen vor.", k)
        self.assertNotIn(SATZ_2, k)


if __name__ == "__main__":
    import unittest
    unittest.main()
