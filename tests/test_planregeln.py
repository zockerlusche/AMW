"""A2262 (TH161, TH164 Fassung 8): Planer je Thema, Grob- und Feinplaner bekommen die vier Regeln ausdrücklich in ihren Auftrag –
geprüft als TEXT über den echten Weg (planen → Dateien im eigenen Ordner → arbeiter.laufen, Attrappe), wie A2029. Dazu p_vorgabe:
Logik mit Abnahme-Befehl ist p, gleich welcher Größe und Art; Oberfläche nie. Und: Pakete mit gemeinsamen Dateien dürfen statt einer
Kette nie_gleichzeitig tragen."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import copy
import os
import sqlite3
import unittest
from unittest import mock

from amw import feinplanung, grobplan, kern, planer, themen
from tests import test_a2031_feinplanung, test_grobplan, test_planer

REGELN = (
    # 1. Logik mit Abnahme-Befehl ist p
    ("Logik mit Abnahme-Befehl ist p", "unabhängig von Größe und Art", "Auch fehlersuche und sicherheit sind kein Grund für agent"),
    # 2. agent nur mit Grund aus der Liste
    ("agent nur mit interaktiv_grund", "Oberfläche", "Bildschirm- oder Fenster-Lauf", "Konzepttext", "Vorführung", "gesperrter Bereich"),
    # 3. nach nur bei echtem Bedarf, sonst parallel; gemeinsame Dateien → nie_gleichzeitig
    ("nach nur, wenn ein Paket das Ergebnis eines anderen braucht", "sonst laufen die Pakete parallel", "nie_gleichzeitig, nicht nach"),
    # 4. mindestens 50 % der geplanten Agentenzeit als p
    ("mindestens 50 % der geplanten Agentenzeit", "nicht an der Zahl der Pakete"),
)


def eingefangen(test, aufruf):
    """Ruft den Planer auf; arbeiter.laufen ist eine Attrappe, die Auftrag und alle Dateien des Planer-Ordners festhält."""
    gesehen = []

    def laufen(p, auftrag, *_a, **_k):
        dateien = {}
        for wurzel, _ordner, namen in os.walk(p["klon"]):
            if ".git" in wurzel:
                continue
            for n in namen:
                with open(os.path.join(wurzel, n), encoding="utf-8") as f:
                    dateien[os.path.relpath(os.path.join(wurzel, n), p["klon"])] = f.read()
        gesehen.append((auftrag, dateien))
        return {"rc": 0, "abweichungen": [], "ergebnis": {"result": "{}", "total_cost_usd": 0.0}}
    with mock.patch("amw.arbeiter.laufen", laufen):
        aufruf()
    test.assertEqual(len(gesehen), 1)
    return gesehen[0]


def pruefe(test, auftrag):
    text = " ".join(auftrag.split())
    for nr, teile in enumerate(REGELN, 1):
        for t in teile:
            test.assertIn(t, text, f"Regel {nr}")


class PlanerJeThema(test_planer.Grund):
    def test_auftrag_enthaelt_die_vier_regeln(self):
        themen.freigeben(self.con, self.pid, kern.ENTWICKLER, self.tid)
        t = self.con.execute("SELECT * FROM thema WHERE id = ?", (self.tid,)).fetchone()
        fassung = self.con.execute("SELECT MAX(nr) FROM thema_fassung WHERE thema_id = ?", (self.tid,)).fetchone()[0]
        auftrag, dateien = eingefangen(self, lambda: planer.planen(self.con, self.pid, t, fassung, "sonnet"))
        pruefe(self, auftrag)
        self.assertIn("schema.md", dateien)


class Grobplaner(test_grobplan.Grund):
    def test_auftrag_enthaelt_die_vier_regeln(self):
        for tid in (self.t1, self.t2):
            themen.freigeben(self.con, self.pid, kern.ENTWICKLER, tid)
        frei = grobplan.themen_frei(self.con, self.pid)
        self.assertTrue(frei)
        auftrag, dateien = eingefangen(self, lambda: grobplan.planen(self.con, self.pid, frei, "opus"))
        pruefe(self, auftrag)
        self.assertIn("schema.md", dateien)


class Feinplaner(unittest.TestCase):
    setUp = test_a2031_feinplanung.Feinplaner.setUp          # nur der Aufbau, nicht dessen Tests
    con: sqlite3.Connection
    pid: int
    m1: int

    def test_auftrag_enthaelt_die_vier_regeln(self):
        zeilen = feinplanung._zeilen(self.con, self.pid, [self.m1])
        auftrag, dateien = eingefangen(self, lambda: feinplanung.planen(self.con, self.pid, zeilen, None, "opus"))
        pruefe(self, auftrag)
        self.assertIn("schema.md", dateien)


class PVorgabe(unittest.TestCase):
    def test_logik_mit_abnahme_ist_p(self):
        for groesse in ("S", "M", "L", "XL"):
            for art in ("mechanisch", "fehlersuche", "sicherheit", "text"):
                with self.subTest(groesse=groesse, art=art):
                    self.assertTrue(planer.p_vorgabe({"groesse": groesse, "art": art, "abnahme_befehl": "python -m unittest tests.test_x"}))
                    self.assertTrue(planer.p_vorgabe({"groesse": groesse, "art": art, "bereiche": "amw/x.py"}))

    def test_m_fehlersuche_ohne_oberflaeche_ist_p(self):
        self.assertTrue(planer.p_vorgabe({"groesse": "M", "art": "fehlersuche", "abnahme_befehl": "python -m unittest tests.test_x",
                                          "bereiche": "amw/x.py"}))

    def test_oberflaeche_nie_p(self):
        for groesse in ("S", "M", "L"):
            with self.subTest(groesse=groesse):
                self.assertFalse(planer.p_vorgabe({"groesse": groesse, "art": "oberflaeche",
                                                   "abnahme_befehl": "python -m unittest tests.test_x", "bereiche": "amw/x.py"}))

    def test_ohne_abnahme_bleibt_die_alte_vorgabe(self):
        self.assertTrue(planer.p_vorgabe({"groesse": "S", "art": "text"}))
        self.assertFalse(planer.p_vorgabe({"groesse": "M", "art": "fehlersuche"}))
        self.assertFalse(planer.p_vorgabe({"groesse": "L", "art": "mechanisch"}))

    def test_achtung_bei_m_fehlersuche_als_agent_ohne_grund(self):
        e = {"pakete": [{"schluessel": "P1", "titel": "Fehler finden", "groesse": "M", "art": "fehlersuche", "ausfuehrung": "agent",
                         "abnahme_befehl": "python -m unittest tests.test_x", "bereiche": "amw/x.py", "interaktiv_grund": None}]}
        self.assertEqual(len(planer.achtung(e)), 1)
        e2 = copy.deepcopy(e)
        e2["pakete"][0]["interaktiv_grund"] = "gesperrter Bereich"
        self.assertEqual(planer.achtung(e2), [])


class NieGleichzeitigStattKette(test_planer.Grund):
    def plan(self, nie):
        return {"nichts_zu_bauen": False, "meilensteine": [{"schluessel": "M1", "titel": "Rechnen", "endet_mit": "bericht"}],
                "pakete": [{"schluessel": k, "meilenstein": "M1", "titel": f"Teil {k}", "auftrag": "Rechnen.", "groesse": "S",
                            "art": "mechanisch", "ausfuehrung": "p", "fertig_quelle": "commit",
                            "abnahme_befehl": f"python -m unittest tests.test_{k.lower()}", "bereiche": f"amw/rechnen.py, tests/test_{k.lower()}.py",
                            "pakettyp": "test-schreiben", "nie_gleichzeitig": n} for k, n in (("P1", nie), ("P2", []))]}

    def test_gemeinsame_datei_ohne_kette_braucht_nie_gleichzeitig(self):
        with self.assertRaises(planer.PlanFehler) as f:
            planer.pruefen(self.plan([]), self.con, self.pid)
        self.assertTrue(any("nie_gleichzeitig setzen" in x for x in f.exception.fehler), f.exception.fehler)
        e = planer.pruefen(self.plan(["P2"]), self.con, self.pid)                           # nie_gleichzeitig genügt – keine Kette
        self.assertEqual([p["nach"] for p in e["pakete"]], [[], []])


if __name__ == "__main__":
    unittest.main()
