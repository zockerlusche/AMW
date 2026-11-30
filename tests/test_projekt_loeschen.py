"""A2336 (TH177 F6, G12): Projekt löschen – nur der Mensch, Sicherung vorher, Bestätigung mit dem Projektnamen, AMW gesperrt.

Kern ist der Test gegen eine Kopie mit zwei Projekten: jede Tabelle bekommt je Projekt eine Zeile (generisch aus dem Schema,
also auch künftige Tabellen), dazu Verweise des bleibenden Projekts auf Zeilen des gelöschten. Danach: vom gelöschten nichts
mehr, vom anderen alles (nur die Querverweise leer), keine Waise (foreign_key_check), Trigger unverändert, Sicherung da.
"""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import argparse
import os
import re
import sqlite3
import tempfile
import unittest
from unittest import mock

from amw import aktionen, cli, db, kern, mcp_schluessel, projekt_loeschen
from tests.rundgang import Rundgang

HIER = os.path.dirname(os.path.abspath(__file__))
SKRIPT = os.path.join(HIER, "..", "amw", "workbench", "skript", "16-einstellungen-zahnrad.js")
TEXTE = os.path.join(HIER, "..", "amw", "workbench", "texte")
GETEILT = {"nachricht_art", "ki", "ki_modell", "benutzer", "schirm"}   # gehört dem Rechner, keinem Projekt


def _reihenfolge(con):
    tabellen = [r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
    fks = {t: [(r[3], r[2], r[4]) for r in con.execute(f'PRAGMA foreign_key_list("{t}")')] for t in tabellen}
    aus, gesehen = [], set()

    def besuchen(t):
        if t in gesehen:
            return
        gesehen.add(t)
        for _, eltern, _ in fks[t]:
            if eltern != t:
                besuchen(eltern)
        aus.append(t)
    for t in tabellen:
        besuchen(t)
    return aus, fks


def fuellen(con, projekte):
    """Je Projekt eine Zeile in jeder Tabelle (Pflichtfelder aus dem Schema, CHECK-IN-Listen beachtet); Fremdschlüssel zeigen
    auf die Zeile desselben Projekts. Rückgabe: {(tabelle, projekt|None): rowid}."""
    reihe, fks = _reihenfolge(con)
    ids: dict[tuple[str, str | None], int] = {("nachricht_art", None): con.execute("SELECT rowid FROM nachricht_art WHERE art = 'info'").fetchone()[0]}
    for p, pid in projekte.items():
        ids[("projekt", p)] = pid
    zaehler = [0]

    def wert(t, spalte, typ, sql, p):
        m = re.search(r"\b" + re.escape(spalte) + r"\b[^,]*?CHECK\s*\(\s*" + re.escape(spalte) + r"\s+IN\s*\(([^)]*)\)", sql, re.S)
        if m:
            w = re.findall(r"'([^']*)'|(-?\d+)", m.group(1))[0]
            return w[0] if w[0] or not w[1] else int(w[1])
        zaehler[0] += 1
        if "INT" in typ.upper():
            return zaehler[0]
        if "REAL" in typ.upper():
            return 1.0
        return f"{spalte}-{p}-{zaehler[0]}"
    for p in projekte:
        for t in reihe:
            if t in ("projekt", "nachricht_art"):
                continue
            sql = con.execute("SELECT sql FROM sqlite_master WHERE name = ?", (t,)).fetchone()[0]
            fk = {s: (e, z) for s, e, z in fks[t]}
            v = {}
            for _, spalte, typ, pflicht, vorgabe, pk in con.execute(f'PRAGMA table_info("{t}")').fetchall():
                if pk and spalte == "id":
                    continue
                if spalte in fk:
                    eltern, ziel = fk[spalte]
                    schluessel = (eltern, p) if (eltern, p) in ids else (eltern, None)
                    if eltern == t or schluessel not in ids:
                        continue
                    v[spalte] = con.execute(f'SELECT "{ziel or "id"}" FROM "{eltern}" WHERE rowid = ?', (ids[schluessel],)).fetchone()[0]
                elif (pflicht and vorgabe is None) or spalte in ("agent", "von", "an"):
                    v[spalte] = wert(t, spalte, typ, sql, p)
            geteilt = not any((e, p) in ids for s, e, _ in fks[t] if s in v)
            if geteilt and (t, None) in ids:
                continue
            spalten = ",".join(f'"{k}"' for k in v)
            ids[(t, None if geteilt else p)] = con.execute(f'INSERT INTO "{t}" ({spalten}) VALUES ({",".join("?" * len(v))})',
                                                           list(v.values())).lastrowid
    return ids


def anzahl(con):
    return {t: con.execute(f'SELECT count(*) FROM "{t}"').fetchone()[0]
            for (t,) in con.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'")}


class Basis(unittest.TestCase):
    def setUp(self):
        self.ordner = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.ordner.cleanup)
        self.pfad = os.path.join(self.ordner.name, "amw.db")
        self.con = db.anlegen(self.pfad)
        self.addCleanup(self.con.close)
        with db.schreiben(self.con):
            self.amw = db.einfuegen(self.con, "projekt", name="AMW", angelegt_utc=db.jetzt())
            self.a = db.einfuegen(self.con, "projekt", name="Weg", angelegt_utc=db.jetzt())
            self.b = db.einfuegen(self.con, "projekt", name="Bleibt", angelegt_utc=db.jetzt())


class ZweiProjekte(Basis):
    def setUp(self):
        super().setUp()
        self.ids = fuellen(self.con, {"A": self.a, "B": self.b})
        c, i = self.con, self.ids
        c.execute("UPDATE lauf SET status = 'fertig'")                                             # offene Läufe sperren (eigener Test)
        # Querverweise des bleibenden Projekts B auf Zeilen von A (erlaubt leer → bleiben, Verweis leer)
        c.execute("UPDATE sitzung SET aufgabe_id = ? WHERE rowid = ?", (i[("aufgabe", "A")], i[("sitzung", "B")]))
        c.execute("UPDATE nachricht SET aufgabe_id = ? WHERE rowid = ?", (i[("aufgabe", "A")], i[("nachricht", "B")]))
        c.execute("UPDATE runde SET antwort_auf = ? WHERE rowid = ?", (i[("runde", "A")], i[("runde", "B")]))
        # B schreibt in der Lead-Runde nur an A → fällt mit A weg
        self.an_a = c.execute("INSERT INTO runde (von_projekt_id, von, an_projekt_id, art, kurz, zeit_utc) VALUES (?, 'TL', ?, 'info', 'an A', ?)",
                              (self.b, self.a, db.jetzt())).lastrowid
        self.trigger = sorted(tuple(r) for r in c.execute("SELECT name, sql FROM sqlite_master WHERE type = 'trigger'"))
        self.vorher = anzahl(c)
        mcp_schluessel.erzeugen("Weg")
        mcp_schluessel.erzeugen("Bleibt")

    def test_loescht_alles_von_a_und_laesst_b_ganz(self):
        r = projekt_loeschen.loeschen(self.con, self.a, kern.ENTWICKLER, "Weg")
        c, i = self.con, self.ids
        self.assertEqual([], c.execute("PRAGMA foreign_key_check").fetchall())                       # keine Waise
        tabellen = {t for t, _ in i}
        self.assertGreaterEqual(len(tabellen), 45)                                                    # wirklich jede Tabelle befüllt
        for (t, p), rid in i.items():
            da = c.execute(f'SELECT 1 FROM "{t}" WHERE rowid = ?', (rid,)).fetchone() is not None
            self.assertEqual(da, p != "A", f"{t} ({p or 'Rechner'})")                                # A weg, B und Rechner da
        nachher = anzahl(c)
        a_zeilen = {t: 0 for t in nachher}
        for (t, p) in i:
            if p == "A":
                a_zeilen[t] += 1
        a_zeilen["runde"] += 1                                                                       # B → nur an A
        for t, n in nachher.items():
            self.assertEqual(n, self.vorher[t] - a_zeilen[t], t)                                     # sonst nichts weg
        for spalte in ("projekt_id",):
            for (t,) in c.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall():
                if spalte in {x[1] for x in c.execute(f'PRAGMA table_info("{t}")')}:
                    self.assertEqual(0, c.execute(f'SELECT count(*) FROM "{t}" WHERE projekt_id = ?', (self.a,)).fetchone()[0], t)
        self.assertIsNone(c.execute("SELECT aufgabe_id FROM sitzung WHERE rowid = ?", (i[("sitzung", "B")],)).fetchone()[0])
        self.assertIsNone(c.execute("SELECT aufgabe_id FROM nachricht WHERE rowid = ?", (i[("nachricht", "B")],)).fetchone()[0])
        self.assertIsNone(c.execute("SELECT antwort_auf FROM runde WHERE rowid = ?", (i[("runde", "B")],)).fetchone()[0])
        self.assertIsNone(c.execute("SELECT 1 FROM runde WHERE id = ?", (self.an_a,)).fetchone())
        self.assertEqual(self.trigger, sorted(tuple(x) for x in c.execute("SELECT name, sql FROM sqlite_master WHERE type = 'trigger'")))
        with self.assertRaises(sqlite3.IntegrityError):                                              # Schutz wirkt wieder
            c.execute("DELETE FROM nachricht WHERE rowid = ?", (i[("nachricht", "B")],))
        # Sicherung vorher: vollständig, mit A
        self.assertTrue(os.path.isfile(r["sicherung"]))
        k = sqlite3.connect(r["sicherung"])
        try:
            self.assertEqual(1, k.execute("SELECT count(*) FROM projekt WHERE name = 'Weg'").fetchone()[0])
            self.assertEqual(self.vorher["aufgabe"], k.execute("SELECT count(*) FROM aufgabe").fetchone()[0])
        finally:
            k.close()
        # Meldung: Sicherungspfad, Zahlen; MCP-Schlüssel von A weg, von B da
        self.assertIn(r["sicherung"], projekt_loeschen.meldung(r))
        self.assertEqual(r["zeilen"]["projekt"], 1)
        self.assertIn("sitzung.aufgabe_id", r["geleert"])
        self.assertTrue(r["mcp_schluessel_entfernt"])
        self.assertFalse(os.path.exists(mcp_schluessel.pfad("Weg")))
        self.assertTrue(os.path.exists(mcp_schluessel.pfad("Bleibt")))

    def test_vorschau_aendert_nichts(self):
        v = projekt_loeschen.vorschau(self.con, self.a)
        self.assertEqual(self.vorher, anzahl(self.con))
        self.assertIsNone(v["sperre"])
        self.assertEqual(v["zeilen"]["projekt"], 1)
        self.assertTrue(any(o["was"] == "mcp_schluessel" for o in v["ordner"]))

    def test_falscher_name_oder_agent_aendert_nichts(self):
        for von, name, text in ((kern.ENTWICKLER, "weg", "genau eintippen"), (kern.ENTWICKLER, "", "genau eintippen"),
                                ("CC1", "Weg", "nur der Mensch")):
            with self.assertRaises(kern.AmwFehler) as x:
                projekt_loeschen.loeschen(self.con, self.a, von, name)
            self.assertIn(text, str(x.exception))
        self.assertEqual(self.vorher, anzahl(self.con))
        self.assertEqual([f for f in os.listdir(self.ordner.name) if f.startswith("sicherung")], [])   # keine Sicherung ohne Löschen


class Sperren(Basis):
    def test_amw_nie(self):
        with self.assertRaises(kern.AmwFehler) as x:
            projekt_loeschen.loeschen(self.con, self.amw, kern.ENTWICKLER, "AMW")
        self.assertIn("lässt sich nicht löschen", str(x.exception))
        self.assertTrue(projekt_loeschen.vorschau(self.con, self.amw)["sperre"])

    def test_nicht_waehrend_ein_lauf_laeuft(self):
        self.con.execute("INSERT INTO lauf (projekt_id, agent, beschreibung, status, angemeldet_utc) VALUES (?, 'CC1', 'x', 'laeuft', ?)",
                         (self.a, db.jetzt()))
        with self.assertRaises(kern.AmwFehler) as x:
            projekt_loeschen.loeschen(self.con, self.a, kern.ENTWICKLER, "Weg")
        self.assertIn("Lauf", str(x.exception))
        self.con.execute("UPDATE lauf SET status = 'fertig'")
        self.assertEqual(projekt_loeschen.loeschen(self.con, self.a, kern.ENTWICKLER, "Weg")["projekt"], "Weg")


class Wege(Basis):
    def test_workbench_nur_am_pc(self):
        with self.assertRaises(aktionen.Ungueltig):
            aktionen.ausfuehren(self.con, self.a, "/api/projekt/loeschen", {"bestaetigung": "Weg"}, "netz")
        with self.assertRaises(aktionen.Ungueltig):
            aktionen.ausfuehren(self.con, self.a, "/api/projekt/loeschen", {"bestaetigung": "Falsch"}, "seite")
        v = aktionen.ausfuehren(self.con, self.a, "/api/projekt/loeschen-vorschau", {}, "seite")
        self.assertEqual(v["projekt"], "Weg")
        r = aktionen.ausfuehren(self.con, self.a, "/api/projekt/loeschen", {"bestaetigung": "Weg"}, "seite")
        self.assertIn("Sicherung vorher", r["text"])
        self.assertIsNone(self.con.execute("SELECT 1 FROM projekt WHERE id = ?", (self.a,)).fetchone())

    def _cli(self, von):
        return argparse.Namespace(aktion="loeschen", name="Weg", von=von, projekt=None, wert=None)

    def test_cli_nur_der_mensch_im_eigenen_terminal(self):
        with self.assertRaises(kern.AmwFehler):
            cli.cmd_projekt(self._cli("CC1"), self.con)
        with mock.patch.dict(os.environ, {"CLAUDECODE": "1"}), self.assertRaises(kern.AmwFehler) as x:
            cli.cmd_projekt(self._cli(kern.ENTWICKLER), self.con)
        self.assertIn("eigenen Terminal", str(x.exception))
        with mock.patch.object(cli, "_aus_agenten_sitzung", return_value=False), \
                mock.patch("builtins.input", return_value="Wegg"), mock.patch("builtins.print"), self.assertRaises(kern.AmwFehler):
            cli.cmd_projekt(self._cli(kern.ENTWICKLER), self.con)
        with mock.patch.object(cli, "_aus_agenten_sitzung", return_value=False), \
                mock.patch("builtins.input", return_value="Weg"), mock.patch("builtins.print") as aus:
            cli.cmd_projekt(self._cli(kern.ENTWICKLER), self.con)
        self.assertIsNone(self.con.execute("SELECT 1 FROM projekt WHERE id = ?", (self.a,)).fetchone())
        self.assertTrue(any("Sicherung vorher" in str(a.args[0]) for a in aus.call_args_list if a.args))

    def test_oberflaeche_und_texte(self):
        with open(SKRIPT, encoding="utf-8") as f:
            js = f.read()
        self.assertIn('"/api/projekt/loeschen-vorschau"', js)
        self.assertIn('"/api/projekt/loeschen"', js)
        self.assertIn("loeschenKarte = API ? null", js)                                              # nur am PC
        import json
        for sprache in ("de", "en"):
            with open(os.path.join(TEXTE, sprache + ".json"), encoding="utf-8") as f:
                texte = json.load(f)
            for k in re.findall(r't\("(plo_[a-z_]+)"', js):
                self.assertIn(k, texte, f"{sprache}: {k}")


KARTE = "#e-projekt-loeschen"
VORSCHAU = KARTE + " .pl-inhalt input"


class Seite(Rundgang):
    """Die Karte in Einstellungen › Projekt im Test-Browser: Vorschau, Name eintippen, löschen – am PC; am Handy ohne Fehler
    (Bilder PC und Handy 390 px über AMW_RUNDGANG_BILDER)."""

    def daten(self):
        super().daten()
        with db.schreiben(self.con):
            db.einfuegen(self.con, "projekt", name="Q", angelegt_utc=db.jetzt())

    def vorschau(self, g, t="dunkel"):
        self.groesse(g)
        self.oeffnen("einstellungen-projekt", f"document.querySelector('{KARTE} .klein-knopf.rot')")
        self.thema(t)
        self.tab.js(f"document.querySelector('{KARTE} .klein-knopf.rot').click()")
        self.warten(f"document.querySelector('{VORSCHAU}')")
        name = self.tab.js(f"document.querySelector('{VORSCHAU}').placeholder")
        self.tab.js(f"document.querySelector('{KARTE}').scrollIntoView({{block: 'start'}})")
        return name

    def test_pc_vorschau_name_loeschen(self):
        name = self.vorschau("pc")
        los = f"document.querySelector('{KARTE} .pl-inhalt .klein-knopf.rot')"
        self.assertTrue(self.tab.js(los + ".disabled"))                                       # erst mit dem genauen Namen
        self.assertTrue(self.tab.js(f"!!document.querySelector('{KARTE} details summary')"))       # Einträge je Tabelle aufklappbar
        self.assertNotIn("<pre", self.tab.js(f"document.querySelector('{KARTE}').innerHTML"))
        self.tab.js(f"(() => {{ const f = document.querySelector('{VORSCHAU}'); f.value = {name!r}; f.dispatchEvent(new Event('input')); }})()")
        self.assertFalse(self.tab.js(los + ".disabled"))
        self.assertEqual(self.pruefen("a2336-loeschen-vorschau", "pc", "dunkel"), [])
        self.tab.js(los + ".click()")
        self.warten(f"document.querySelector('{KARTE} .pl-meldung')", 15)
        self.assertIn("Sicherung", self.tab.js(f"document.querySelector('{KARTE} .pl-meldung').textContent"))
        self.assertGreater(self.tab.js(f"document.querySelectorAll('{KARTE} .pl-meldung p').length"), 1)   # Zeilen als Text, kein Block
        self.assertEqual(self.pruefen("a2336-loeschen-fertig", "pc", "dunkel"), [])
        self.assertEqual(self.con.execute("SELECT count(*) FROM projekt WHERE name = ?", (name,)).fetchone()[0], 0)

    def test_handy_vorschau(self):
        self.vorschau("handy")
        self.assertEqual(self.pruefen("a2336-loeschen-vorschau", "handy", "dunkel"), [])


if __name__ == "__main__":
    unittest.main()
