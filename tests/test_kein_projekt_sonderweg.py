"""A3077 (Marcel 16.12. 04:54, TL #50820, höchste Priorität): ein Kern für alle Projekte, Teil 2 – die Auslieferung hat keinen AMW-Zweig.

Was bisher nur beim Live der AMW geschah, sind Projekt-Einstellungen, die jedes Projekt haben kann (Vorgabe „aus“; die AMW bekommt sie
per migration_49): live_wartung (Wartungsmodus, warten bis kein p-Paket läuft), release_sicherung (Datenbank und Dokumente sichern),
live_neustart (nach dem Ausliefern den Dienst neu starten, Version abwarten, Datenbank prüfen), live_web (Web-Abzug). Die Kette hat
EINEN Weg, der die Einstellungen liest – ein Projekt in einem anderen Ordner mit denselben Einstellungen liefert genau wie die AMW aus,
ohne sie wie jedes Projekt. Dazu (TL #51270, 1.264.0): alles, was die Kette nach dem Fast-Forward braucht, ist vorher geladen.

Wächter gegen den Rückfall: Code unter amw/ (py) und amw/workbench/skript (js) verzweigt nie nach einem Projektnamen (Vergleich eines
Namens mit „AMW“, „GlassWorld“, „SweepIt3D“, „LayerIT“, WHERE name = '…', projekt_id(…, "AMW")), ruft nie ist_amw/vorgaben_amw auf und
vergleicht nie einen Projektordner mit dem AMW-Ordner (einrichtung.WURZEL, db.CODE). Bekannte Ausnahme: „AMW“ als Absender oder
Agent (von == "AMW", bauer != 'AMW', k === "AMW") – das ist kein Projektname, der Test vergleicht nur, wo die andere Seite ein Name oder
ein Projekt ist."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import ast
import glob
import inspect
import json
import os
import re
import sys
import unittest
from typing import Any

from amw import auslieferung, buendel_auslieferung, db, kern, pruefung_c
from tests import amw_werte
from tests import test_auslieferung as ta
from tests.test_ein_kern import Grund as MigrationsGrund, WURZEL

PROJEKTE = ("AMW", "GlassWorld", "SweepIt3D", "LayerIT")
AUSRUF = ("ist_amw", "vorgaben_amw")
EINSTELLUNGEN = ("release_sicherung", "live_wartung", "live_neustart", "live_web")
_NAME_JS = "|".join(PROJEKTE)
JS_MUSTER = [re.compile(rf"\b\w*(?:name|projekt)\w*(?:\??\.\w+)*\s*[!=]==?\s*[\"'](?:{_NAME_JS})[\"']", re.I),
             re.compile(rf"[\"'](?:{_NAME_JS})[\"']\s*[!=]==?\s*\w*(?:name|projekt)", re.I),
             re.compile(r"\b(?:ist_amw|vorgaben_amw)\b")]
SQL = re.compile(rf"\bname\s*(?:=|==|!=|<>)\s*'(?:{_NAME_JS})'", re.I)


def _funde_py(quelle, datei="x.py"):
    """Die Verzweigungen nach Projekt in einem Stück Python – [„datei:Zeile: …“]."""
    baum = ast.parse(quelle)
    aus = []

    def text(n):
        return ast.get_source_segment(quelle, n) or ""
    for fn in [n for n in ast.walk(baum) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))] + [baum]:
        ordner = "projekt_ordner(" in (text(fn) if not isinstance(fn, ast.Module) else "")
        for n in ast.walk(fn):
            if isinstance(n, ast.Compare) and any(isinstance(o, (ast.Eq, ast.NotEq)) for o in n.ops):
                seiten = [n.left, *n.comparators]
                namen = [s for s in seiten if isinstance(s, ast.Constant) and s.value in PROJEKTE]
                andere = " ".join(text(s) for s in seiten if s not in namen)
                if namen and re.search(r"name|projekt", andere, re.I):
                    aus.append(f"{datei}:{n.lineno}: Projektname verglichen: {text(n)}")
                if ordner and re.search(r"\b(?:WURZEL|CODE)\b", text(n)):
                    aus.append(f"{datei}:{n.lineno}: Projektordner mit dem AMW-Ordner verglichen: {text(n)}")
            if isinstance(n, ast.Call):
                f = n.func.attr if isinstance(n.func, ast.Attribute) else n.func.id if isinstance(n.func, ast.Name) else ""
                if f in AUSRUF:
                    aus.append(f"{datei}:{n.lineno}: {f}() aufgerufen")
                if f == "projekt_id" and any(isinstance(a, ast.Constant) and a.value in PROJEKTE for a in n.args):
                    aus.append(f"{datei}:{n.lineno}: Projekt nach Namen geholt: {text(n)}")
            if isinstance(n, ast.FunctionDef) and n.name in AUSRUF:
                aus.append(f"{datei}:{n.lineno}: def {n.name} gibt es noch")
            if isinstance(n, ast.Constant) and isinstance(n.value, str) and SQL.search(n.value):
                aus.append(f"{datei}:{n.lineno}: SQL nach Projektnamen: {n.value[:80]}")
    return sorted(set(aus))


def _funde_js(quelle, datei="x.js"):
    return [f"{datei}:{i}: {z.strip()[:100]}" for i, z in enumerate(quelle.splitlines(), 1)
            if not z.lstrip().startswith(("//", "/*", "*")) and any(m.search(z) for m in JS_MUSTER)]


class Waechter(unittest.TestCase):
    def test_kein_code_verzweigt_nach_einem_projekt(self):
        funde = []
        for pfad in sorted(glob.glob(os.path.join(WURZEL, "amw", "*.py"))):
            with open(pfad, encoding="utf-8") as f:
                funde += _funde_py(f.read(), "amw/" + os.path.basename(pfad))
        for pfad in sorted(glob.glob(os.path.join(WURZEL, "amw", "workbench", "skript", "*.js"))):
            with open(pfad, encoding="utf-8") as f:
                funde += _funde_js(f.read(), "amw/workbench/skript/" + os.path.basename(pfad))
        self.assertEqual(funde, [])

    def test_der_waechter_findet_jede_art(self):
        """Gegenprobe: jede verbotene Form fällt auf, AMW als Absender nicht."""
        for schlecht in ('if p["name"] == "AMW":\n    pass', "if projekt_name != 'SweepIt3D':\n    pass",
                         "x = con.execute(\"SELECT id FROM projekt WHERE name = 'GlassWorld'\")",
                         "pid = db.projekt_id(con, 'LayerIT')", "if buendel.ist_amw(con, pid):\n    pass",
                         "def f(con, pid):\n    return kern.projekt_ordner(con, pid) == einrichtung.WURZEL",
                         "def vorgaben_amw():\n    pass"):
            self.assertTrue(_funde_py(schlecht), schlecht)
        for gut in ('if von == "AMW":\n    pass', "x = \"SELECT 1 FROM pruefung WHERE bauer != 'AMW'\"",
                    "kern._posten(con, pid, 'AMW', an, 'info', 'x', 'y')", "if p['name'] == 'Shop':\n    pass",
                    "def f(con, pid):\n    for o in (WURZEL, kern.projekt_ordner(con, pid)):\n        pass"):
            self.assertEqual(_funde_py(gut), [], gut)
        self.assertTrue(_funde_js('if (d.projekt.name === "AMW") zeige();'))
        self.assertTrue(_funde_js("const x = ist_amw(p);"))
        self.assertEqual(_funde_js('const wer = k => k === "AMW" ? t("absender_system") : rufname(k);'), [])

    def test_kette_ohne_amw_zweig(self):
        self.assertNotIn("amw", inspect.signature(auslieferung.Kette).parameters)
        for weg in ("nur_amw", "_ausliefern_projekt"):
            self.assertFalse(hasattr(auslieferung.Kette, weg), weg)
        self.assertFalse(hasattr(buendel_auslieferung, "ist_amw"))
        self.assertFalse(hasattr(pruefung_c, "ist_amw"))
        for k in EINSTELLUNGEN:
            self.assertEqual(kern.PROJEKT_WAHL[k][0], "aus", k)               # Vorgabe für jedes Projekt: aus


@unittest.skipUnless(ta.GIT, "git nicht installiert")
class _Kette(unittest.TestCase):
    """Dieselbe Kette mit echten Git-Repositories (Aufbau aus test_auslieferung, nicht dessen Tests); Dienst und „gh“ nachgebildet. Der
    Ordner ist nie der AMW-Ordner. versionsdatei: wo der Stand seine Nummer trägt (die einzige Datei des Versions-Commits)."""
    versionsdatei = "amw/__init__.py"
    g, extern, gruen, gesamtlauf = ta.Kette.g, ta.Kette.extern, ta.Kette.gruen, ta.Kette.gesamtlauf
    con: Any
    pid: int
    repo: str
    sha: str
    extern_aufrufe: list

    def setUp(self):
        ta.Kette.setUp(self)  # type: ignore[arg-type] – nur der Aufbau, nicht die Tests von test_auslieferung
        self.einstellen(version_datei=self.versionsdatei, **{k: "aus" for k in EINSTELLUNGEN})   # der Aufbau dort stellt die AMW ein

    def stand(self, version, titel):
        """Wie test_auslieferung.Kette.stand – die Nummer nur in versionsdatei."""
        for d in ("amw", "web"):
            os.makedirs(os.path.join(self.repo, d), exist_ok=True)
        nummer = f'__version__ = "{version}"\n' if self.versionsdatei.endswith("__init__.py") else f"{version}\n"
        dateien = {self.versionsdatei: nummer, "amw/db.py": f"SCHEMA_VERSION = {db.SCHEMA_VERSION}\n",
                   **({"web/VERSION": "1\n"} if version == "1.0.0" else {}),
                   "CHANGELOG.md": f"# Änderungen\n\n## {version} – 13.11.2026 · {titel}\n- **Neu:** {titel} für alle.\n\n## 0.1.0 – alt\n- alt\n"}
        for pfad, inhalt in dateien.items():
            with open(os.path.join(self.repo, pfad), "w", encoding="utf-8", newline="") as f:
                f.write(inhalt)
        self.g("add", *dateien)
        self.g("-c", "commit.gpgsign=false", "commit", "-q", "-m", f"{version}: {titel}")
        return self.g("rev-parse", "HEAD")

    def kette(self, version="1.1.0"):
        return auslieferung.Kette(self.con, self.pid, "TL", self.repo, extern=self.extern, start_version=lambda: version,
                                  ausgabe=lambda _: None)

    def einstellen(self, **werte):
        with db.schreiben(self.con):
            e = json.loads(self.con.execute("SELECT einstellungen FROM projekt WHERE id = ?", (self.pid,)).fetchone()[0] or "{}")
            self.con.execute("UPDATE projekt SET einstellungen = ? WHERE id = ?", (json.dumps({**e, **werte}), self.pid))

    def dienst(self):
        return [b for b in self.extern_aufrufe if "dienst" in b]


class GleichWieDieAmw(_Kette):
    versionsdatei = "VERSION"                                                   # eigene Versionsquelle, nicht die der AMW

    def test_projekt_mit_den_einstellungen_liefert_wie_die_amw(self):
        self.einstellen(**{k: "an" for k in EINSTELLUNGEN})
        self.gruen()
        self.gesamtlauf()
        from amw import waechter
        wartung = []
        alt_an, alt_aus = waechter.wartung_an, waechter.wartung_aus
        waechter.wartung_an = lambda *a, **k: (wartung.append("an"), alt_an(*a, **k))[1]
        waechter.wartung_aus = lambda *a, **k: (wartung.append("aus"), alt_aus(*a, **k))[1]
        self.addCleanup(setattr, waechter, "wartung_an", alt_an)
        self.addCleanup(setattr, waechter, "wartung_aus", alt_aus)
        k = self.kette()
        r = k.ausliefern(ta.NEU)
        self.assertEqual(r["version"], "1.1.0")
        self.assertEqual(self.g("rev-parse", "main"), self.sha)
        self.assertEqual([b[-4:] for b in self.dienst()], [["dienst", "neustart", "--von", "AMW"]])
        self.assertTrue(r["web_lauf"])
        self.assertTrue(r["release"])
        self.assertEqual(wartung, ["an", "aus"])
        self.assertTrue(any(s.startswith("Sicherung") for s in k.erledigt), k.erledigt)
        self.assertTrue(any(s.startswith("Dienst 1.1.0, Schema") for s in k.erledigt), k.erledigt)

    def test_nach_dem_fast_forward_wird_nichts_mehr_geladen(self):
        """TL #51270 (1.264.0): ein Modul, das die Kette erst nach dem Fast-Forward lädt, käme in der NEUEN Fassung – dort fehlte eine
        Funktion, die Kette brach nach Tag und Neustart ab. Nachgestellt: die Module der Kette sind vorher nicht geladen; beim
        Fast-Forward wird festgehalten, was geladen ist – danach darf kein amw-Modul dazukommen."""
        self.einstellen(**{k: "an" for k in EINSTELLUNGEN})
        self.gruen()
        self.gesamtlauf()
        import amw
        weg = [n for n in ("veroeffentlichung", "planautomatik", "wissen", "zurueckrollen", "dokumente") if f"amw.{n}" in sys.modules]
        alt = {n: sys.modules.pop(f"amw.{n}") for n in weg}
        for n in alt:
            delattr(amw, n)

        def zurueck():
            for n, m in alt.items():
                sys.modules[f"amw.{n}"] = m
                setattr(amw, n, m)
        self.addCleanup(zurueck)
        beim_ff = {}
        echt: Any = self.extern

        def extern(befehl, ordner):
            if befehl[:3] == ["git", "merge", "--ff-only"]:
                beim_ff["module"] = {n for n in sys.modules if n.startswith("amw.")}
            return echt(befehl, ordner)
        setattr(self, "extern", extern)
        self.kette().ausliefern(ta.NEU)
        self.assertTrue(beim_ff, "kein Fast-Forward")
        self.assertEqual(sorted({n for n in sys.modules if n.startswith("amw.")} - beim_ff["module"]), [])


class OhneDieEinstellungen(_Kette):
    def test_ohne_die_einstellungen_wie_ein_projekt(self):
        amw_werte.setzen(self.con, self.pid)                                    # die Werte aus migration_48, ohne die neuen Schalter
        self.gruen()
        self.gesamtlauf()
        k = self.kette()
        r = k.ausliefern(ta.NEU)
        self.assertEqual(self.g("rev-parse", "main"), self.sha)                 # Fast-Forward und Tag wie immer
        self.assertEqual(self.g("rev-parse", "v1.1.0^{commit}"), self.sha)
        self.assertEqual((self.dienst(), r["web_lauf"]), ([], None))            # kein Dienst, kein Web
        self.assertFalse(any(s.startswith(("Sicherung", "Wartungsmodus")) for s in k.erledigt), k.erledigt)
        self.assertTrue(r["release"])                                           # Versionszeile für jedes Projekt
        self.assertEqual(r["gesundheit"], "ok")                                 # Gesundheits-Check für jedes Projekt


class Migration49(MigrationsGrund):
    def test_die_amw_bekommt_die_einstellungen_die_anderen_nicht(self):
        amw = self.projekt("Eigen", ordner=WURZEL, plaetze=2)
        fremd = self.projekt("Fremd", ordner=self.fremd_ordner)
        self.con.execute("PRAGMA user_version = 48")
        self.con.commit()
        db.migrieren(self.con)
        e = self.einst(amw)
        self.assertEqual({k: e.get(k) for k in EINSTELLUNGEN}, {k: "an" for k in EINSTELLUNGEN})
        self.assertEqual(e["plaetze"], 2)
        self.assertEqual(self.einst(fremd), {"ordner": self.fremd_ordner})          # Vorgabe aus – nichts geschrieben
        for k in EINSTELLUNGEN:
            self.assertEqual(kern.projekt_wahl(self.con, fremd, k), "aus", k)
        self.assertEqual(self.con.execute("PRAGMA user_version").fetchone()[0], db.SCHEMA_VERSION)


if __name__ == "__main__":
    unittest.main()
