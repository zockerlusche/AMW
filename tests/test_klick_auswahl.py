"""A2360 (Marcel 01.12. 13:40, TL #37835, B2949): der Gesamtlauf beim Bündel rechnet die schnellen Tests ganz, von den Klick-Tests
(Browser) nur die, die die geänderten Bereiche berühren. Zuordnung Datei → Klick-Modul automatisch: ein amw-Modul über seinen Namen im
Testmodul (Import), eine Workbench-Datei über die Seiten, die sie zeichnet (function sichtX) und die das Testmodul besucht; gemeinsame
Bausteine und die Testlauf-Mechanik nehmen alle Klick-Module mit. Gesteuert über AMW_KLICK_BASIS – der Befehl bleibt derselbe, damit
der Lauf weiter als Gesamtlauf zählt."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import json
import os
import subprocess
from unittest import mock

from amw import laufdienst, testlauf
from tests import test_testlauf as tt

KLICK = "# Klick-Test (tests." + "rundgang)\nimport unittest\n\nclass K(unittest.TestCase):\n    def test_k(self):\n        pass\n"   # zusammengesetzt: dieses Modul ist kein Klick-Test


class Auswahl(tt.LaufGrund):
    def setUp(self):
        super().setUp()
        self.datei("test_betrieb_seite.py", KLICK + "# oeffnen('betrieb')\n")
        self.datei("test_fuer_dich_seite.py", KLICK.replace("import unittest", "import unittest\nfrom amw import fuer_dich") + "# oeffnen('start')\n")
        self.datei("test_projektweg_seite.py", KLICK + "# oeffnen(\"projektweg\")\n")
        self.datei("test_schnell.py", tt.GRUEN)
        self.datei("hilfe_seite.py", "x = 1\n")
        skript = os.path.join(self.ordner.name, "amw", "workbench", "skript")
        os.makedirs(skript)
        for name, text in (("00-anfang.js", "const API = '';\n"), ("05-start.js", "function sichtStart() {}\n"),
                           ("13-betrieb.js", "async function sichtBetrieb() {}\n"), ("18-projektweg-ansichten.js", "function pwKarte() {}\n"),
                           ("08-wissen.js", "function sichtThemen() {}\nfunction sichtProjektweg() {}\n")):
            with open(os.path.join(skript, name), "w", encoding="utf-8") as f:
                f.write(text)

    def wahl(self, *dateien):
        return testlauf.klick_auswahl(list(dateien), self.ordner.name)[0]

    def test_nur_ein_amw_modul_keine_fremden_klick_tests(self):
        self.assertEqual(self.wahl("amw/x.py"), set())
        self.assertEqual(self.wahl("amw/fuer_dich.py"), {"test_fuer_dich_seite"})
        self.assertEqual(self.wahl("doc/hilfe/planung.md"), set())

    def test_workbench_datei_nimmt_ihre_seite_mit(self):
        self.assertEqual(self.wahl("amw/workbench/skript/13-betrieb.js"), {"test_betrieb_seite"})
        self.assertEqual(self.wahl("amw/workbench/skript/08-wissen.js"), {"test_projektweg_seite"})
        self.assertEqual(self.wahl("amw/workbench/skript/18-projektweg-ansichten.js"), {"test_projektweg_seite"})   # Name der Datei

    def test_testlauf_mechanik_und_gemeinsame_bausteine_nehmen_alle(self):
        for d in ("tests/rundgang.py", "tests/test_aktualisieren.py", "amw/testlauf.py", "amw/workbench/skript/00-anfang.js",
                  "amw/workbench/stil/02-bausteine.css", "amw/workbench.py", "amw/workbench/seite.html",
                  "amw/workbench/texte/de.json", "amw/workbench/texte/en.json", "amw/workbench/bild/logo.svg"):   # Texte: Klick-Tests lesen textContent
            namen, grund = testlauf.klick_auswahl([d], self.ordner.name)
            self.assertIsNone(namen, d)
            self.assertIn(d, grund)

    def test_geaendertes_klick_modul_und_seine_hilfe(self):
        self.assertEqual(self.wahl("tests/test_betrieb_seite.py"), {"test_betrieb_seite"})
        self.assertEqual(self.wahl("tests/test_schnell.py"), set())                   # schnelle Tests laufen ohnehin ganz


TEXTE = "amw/workbench/texte/de.json"


class TexteSchluessel(Auswahl):
    """A2379 (Anlass L5150: ein Paket mit sieben neuen Schlüsseln rechnete alle 88 Klick-Module): bei texte/*.json zählen die
    geänderten Schlüssel – je Schlüssel die Skriptdateien, die ihn (oder seinen Präfix) nutzen, deren Seiten, deren Klick-Module.
    Ein neuer Schlüssel ohne Nutzer nimmt keine mit; nicht bestimmbar (kein alter Stand, kaputtes JSON, Schlüssel ohne Fundstelle,
    gemeinsamer Baustein, seite.html) → alle wie bisher. amw/dienst.py ist ein normales Modul."""

    ALT = {"marke": "AMW", "bt2_alt": "Alt", "st_titel": "Start", "kopf": "Kopf", "html": "Suche", "frei": "Frei"}

    def setUp(self):
        super().setUp()
        skript = os.path.join(self.ordner.name, "amw", "workbench", "skript")
        for name, text in (("13-betrieb.js", 'async function sichtBetrieb() { t("bt2_alt"); t("bt2_ts_neu"); t(`bt2_kommt_${x}`); }\n'),
                           ("05-start.js", "function sichtStart() { t('st_titel'); }\n"),
                           ("00-anfang.js", 'const API = ""; t("kopf");\n')):
            with open(os.path.join(skript, name), "w", encoding="utf-8") as f:
                f.write(text)
        with open(os.path.join(self.ordner.name, "amw", "workbench", "seite.html"), "w", encoding="utf-8") as f:
            f.write('<input data-t-ph="html">\n')

    def texte(self, neu, alt=None, roh=None):
        with open(os.path.join(self.ordner.name, *TEXTE.split("/")), "w", encoding="utf-8") as f:
            f.write(roh if roh is not None else json.dumps(neu))
        vorher = json.dumps(self.ALT if alt is None else alt)
        namen, grund = testlauf.klick_auswahl([TEXTE], self.ordner.name, vorher=lambda d: vorher if d == TEXTE else None)
        return namen, grund

    def test_neuer_schluessel_nur_die_seite_die_ihn_nutzt(self):
        os.makedirs(os.path.join(self.ordner.name, "amw", "workbench", "texte"))
        self.assertEqual(self.texte({**self.ALT, "bt2_ts_neu": "Tagessicherung"})[0], {"test_betrieb_seite"})
        self.assertEqual(self.texte({**self.ALT, "bt2_kommt_x": "kommt"})[0], {"test_betrieb_seite"})   # Präfix-Aufbau `bt2_kommt_${x}`
        self.assertEqual(self.texte({**self.ALT, "ungenutzt_neu": "x"})[0], set())                       # noch kein Nutzer
        self.assertEqual(self.texte({**self.ALT, "st_titel": "Leitstand"})[0], {"test_fuer_dich_seite"})  # geänderter Text
        self.assertEqual(self.texte({k: v for k, v in self.ALT.items() if k != "bt2_alt"})[0], {"test_betrieb_seite"})   # gelöscht
        self.assertEqual(self.texte(dict(self.ALT))[0], set())                                           # nur umsortiert / gleich

    def test_nicht_bestimmbar_alle(self):
        os.makedirs(os.path.join(self.ordner.name, "amw", "workbench", "texte"))
        for neu, roh, wo in (({**self.ALT, "kopf": "neu"}, None, "kopf"), ({**self.ALT, "html": "neu"}, None, "html"),
                             ({**self.ALT, "frei": "neu"}, None, "frei"), (None, "{kaputt", TEXTE)):
            namen, grund = self.texte(neu, roh=roh)
            self.assertIsNone(namen, wo)
            self.assertIn(wo, grund)
        with open(os.path.join(self.ordner.name, *TEXTE.split("/")), "w", encoding="utf-8") as f:
            f.write(json.dumps(self.ALT))
        namen, grund = testlauf.klick_auswahl([TEXTE], self.ordner.name)                                  # ohne alten Stand
        self.assertIsNone(namen)
        self.assertIn(TEXTE, grund)

    def test_dienst_ist_ein_normales_modul(self):
        self.datei("test_dienst_seite.py", KLICK.replace("import unittest", "import unittest\nfrom amw import dienst") + "# 'betrieb'\n")
        self.assertEqual(self.wahl("amw/dienst.py"), {"test_dienst_seite"})


class Lauf(tt.LaufGrund):
    def git(self, *a):
        subprocess.run(["git", "-C", self.ordner.name, "-c", "user.name=t", "-c", "user.email=t@t", *a], check=True, capture_output=True,
                       stdin=subprocess.DEVNULL)

    def test_basis_schnelle_ganz_klick_nur_betroffene(self):
        self.datei("test_schnell.py", tt.GRUEN)
        self.datei("test_betrieb_seite.py", KLICK.replace("pass", "open('lief-betrieb', 'w').close()") + "# 'betrieb'\n")
        self.datei("test_start_seite.py", KLICK.replace("pass", "open('lief-start', 'w').close()") + "# 'start'\n")
        os.makedirs(os.path.join(self.ordner.name, "amw", "workbench", "skript"))
        js = os.path.join(self.ordner.name, "amw", "workbench", "skript", "13-betrieb.js")
        with open(js, "w", encoding="utf-8") as f:
            f.write("function sichtBetrieb() {}\n")
        with open(os.path.join(self.ordner.name, ".gitignore"), "w", encoding="utf-8") as f:
            f.write("dauer.json\nlief-*\n__pycache__/\n")
        self.git("init", "-q")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "basis")
        basis = subprocess.run(["git", "-C", self.ordner.name, "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
        with open(js, "a", encoding="utf-8") as f:
            f.write("// geändert\n")
        self.git("commit", "-qam", "paket")
        with mock.patch.dict(os.environ, {"AMW_KLICK_BASIS": basis}):
            rc, aus = self.lauf(2)
        self.assertEqual(rc, 0, aus)
        self.assertIn("Klick-Tests nur für geänderte Bereiche: 1 von 2", aus)
        self.assertIn("test_start_seite", aus)                                          # genannt als nicht gelaufen
        self.assertIn("Ran 4 tests", aus)                                               # 3 schnelle + 1 Klick
        self.assertTrue(os.path.exists(os.path.join(self.ordner.name, "lief-betrieb")))
        self.assertFalse(os.path.exists(os.path.join(self.ordner.name, "lief-start")))
        rc, aus = self.lauf(2)                                                          # ohne Basis: alles wie bisher
        self.assertEqual(rc, 0, aus)
        self.assertIn("Ran 5 tests", aus)
        self.assertNotIn("Klick-Tests nur", aus)


class NachRot(Lauf):
    """Marcel 02.12. 06:56 (TH167): nach rotem Gesamtlauf und Nachbesserung rechnet der nächste Lauf die schnellen Tests ganz und
    von den Klick-Tests nur die roten Module und die der seit dem roten Stand geänderten Dateien (AMW_KLICK_ROT; Vergleich direkt
    mit dem roten Stand – das Bündel wird neu zusammengesetzt, der rote Stand ist kein Vorfahr)."""

    def test_rote_und_seit_dem_roten_stand_geaenderte(self):
        self.datei("test_schnell.py", tt.GRUEN)
        for name, sicht in (("betrieb", "betrieb"), ("start", "start"), ("projektweg", "projektweg")):
            self.datei(f"test_{name}_seite.py", KLICK.replace("pass", f"open('lief-{name}', 'w').close()") + f"# '{sicht}'\n")
        skript = os.path.join(self.ordner.name, "amw", "workbench", "skript")
        os.makedirs(skript)
        for name, text in (("13-betrieb.js", "function sichtBetrieb() {}\n"), ("08-wissen.js", "function sichtProjektweg() {}\n")):
            with open(os.path.join(skript, name), "w", encoding="utf-8") as f:
                f.write(text)
        with open(os.path.join(self.ordner.name, ".gitignore"), "w", encoding="utf-8") as f:
            f.write("dauer.json\nlief-*\n__pycache__/\n")
        self.git("init", "-q")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "main")
        kopf = lambda: subprocess.run(["git", "-C", self.ordner.name, "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
        main = kopf()
        with open(os.path.join(skript, "13-betrieb.js"), "a", encoding="utf-8") as f:
            f.write("// Paket\n")
        self.git("commit", "-qam", "Bündel (rot)")
        rot = kopf()
        self.git("checkout", "-q", main)                                                   # neu zusammengesetzt: gleiches Paket …
        with open(os.path.join(skript, "13-betrieb.js"), "a", encoding="utf-8") as f:
            f.write("// Paket\n")
        with open(os.path.join(skript, "08-wissen.js"), "a", encoding="utf-8") as f:   # … plus Nachbesserung
            f.write("// Nachbesserung\n")
        self.git("commit", "-qam", "Bündel (nachgebessert)")
        with mock.patch.dict(os.environ, {"AMW_KLICK_BASIS": rot, "AMW_KLICK_ROT": "test_start_seite"}):
            rc, aus = self.lauf(2)
        self.assertEqual(rc, 0, aus)
        lief = {n for n in ("betrieb", "start", "projektweg") if os.path.exists(os.path.join(self.ordner.name, f"lief-{n}"))}
        self.assertEqual(lief, {"start", "projektweg"}, aus)                               # rot + nachgebessert, nicht das Unveränderte
        self.assertIn("rot im letzten Lauf: test_start_seite", aus)
        self.assertIn("Ran 5 tests", aus)                                                  # 3 schnelle + 2 Klick


class TexteLauf(Lauf):
    """A2379: im Lauf liest die Auswahl die alten Texte aus dem Basis-Stand (git) – ein neuer Schlüssel der Betrieb-Seite rechnet nur
    deren Klick-Modul."""

    def test_neuer_schluessel_nur_betrieb(self):
        self.datei("test_schnell.py", tt.GRUEN)
        for name in ("betrieb", "start"):
            self.datei(f"test_{name}_seite.py", KLICK.replace("pass", f"open('lief-{name}', 'w').close()") + f"# '{name}'\n")
        wb = os.path.join(self.ordner.name, "amw", "workbench")
        os.makedirs(os.path.join(wb, "skript"))
        os.makedirs(os.path.join(wb, "texte"))
        for name, text in (("13-betrieb.js", 'function sichtBetrieb() { t("bt2_ts_neu"); }\n'),
                           ("05-start.js", 'function sichtStart() { t("st_titel"); }\n')):
            with open(os.path.join(wb, "skript", name), "w", encoding="utf-8") as f:
                f.write(text)
        texte = os.path.join(wb, "texte", "de.json")
        with open(texte, "w", encoding="utf-8") as f:
            json.dump({"st_titel": "Start"}, f)
        with open(os.path.join(self.ordner.name, ".gitignore"), "w", encoding="utf-8") as f:
            f.write("dauer.json\nlief-*\n__pycache__/\n")
        self.git("init", "-q")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "main")
        basis = subprocess.run(["git", "-C", self.ordner.name, "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
        with open(texte, "w", encoding="utf-8") as f:
            json.dump({"st_titel": "Start", "bt2_ts_neu": "Tagessicherung"}, f)
        self.git("commit", "-qam", "paket")
        with mock.patch.dict(os.environ, {"AMW_KLICK_BASIS": basis}):
            rc, aus = self.lauf(2)
        self.assertEqual(rc, 0, aus)
        self.assertIn("Klick-Tests nur für geänderte Bereiche: 1 von 2", aus)
        self.assertTrue(os.path.exists(os.path.join(self.ordner.name, "lief-betrieb")))
        self.assertFalse(os.path.exists(os.path.join(self.ordner.name, "lief-start")))


class BuendelNachRot(tt.LaufGrund):
    """Das Bündel findet den roten Vorgänger selbst: letzter Gesamtlauf eines Bündels, rot (nicht Frist), mit Stand und Ausgabe."""

    def setUp(self):
        super().setUp()
        from amw import db, kern
        self.db, self.kern = db, kern
        u = mock.patch.dict(os.environ, {"AMW_DB": os.path.join(self.ordner.name, "amw.db")})
        u.start()
        self.addCleanup(u.stop)
        os.environ.pop("AMW_LAUF_ENDE", None)       # der Kurztest selbst setzt sie (harte Grenze) – der Bündel-Lauf hier ist ohne Frist (L5896)
        self.con = db.anlegen(os.environ["AMW_DB"])
        self.addCleanup(self.con.close)
        with db.schreiben(self.con):
            self.pid = db.einfuegen(self.con, "projekt", name="P", angelegt_utc=db.jetzt(), einstellungen="{}")
        kern.agent_neu(self.con, self.pid, "TL", rolle="lead")
        self.befehl = ["python -X utf8 -m amw.testlauf"]

    def lauf_rot(self, rc, titel="Gesamtlauf Bündel 1.2.3 buendel-1.2.3@aaaaaaaa", ausgabe=None, befehl=None):
        from amw import betrieb
        pfad = os.path.join(self.ordner.name, f"aus-{rc}-{len(os.listdir(self.ordner.name))}.txt")
        with open(pfad, "w", encoding="utf-8") as f:
            f.write(ausgabe if ausgabe is not None else
                    "======\nFAIL: test_knopf (test_betrieb_seite.S.test_knopf)\n------\nAssertionError: x\n\n"
                    "=== Wiederholung – noch rot: test_betrieb_seite\nFAILED (failures=1)\n")
        lid = betrieb.lauf_start(self.con, self.pid, "TL", titel, warten=True, speicher_frei=32.0, braucht_gb=1, befehl=befehl or self.befehl,
                                 ordner=self.ordner.name, ergebnis_datei=pfad, waechter=2 ** 22 + 7)
        with self.db.schreiben(self.con):
            self.con.execute("UPDATE lauf SET status = 'fertig', rc = ?, ergebnis = ? WHERE id = ?",
                             (rc, f"rc {rc} · Stand {'a' * 40} sauber · Ausgabe: {pfad}", lid))
        return lid

    def test_letzter_roter_gesamtlauf_des_buendels(self):
        from amw import buendel
        self.assertIsNone(buendel.nach_rot(self.con, self.pid, self.befehl))
        lid = self.lauf_rot(1)
        self.assertEqual(buendel.nach_rot(self.con, self.pid, self.befehl), {"lauf": lid, "sha": "a" * 40, "rot": ["test_betrieb_seite"]})
        self.lauf_rot(1, titel="Klick-Test der Nacht (voll) main@aaaaaaaa")                # Nachtlauf zählt nicht
        self.assertEqual((buendel.nach_rot(self.con, self.pid, self.befehl) or {}).get("lauf"), lid)

    def test_gruen_frist_oder_ohne_rote_module_heisst_alle(self):
        from amw import buendel
        self.lauf_rot(1)
        self.lauf_rot(0)
        self.assertIsNone(buendel.nach_rot(self.con, self.pid, self.befehl))               # danach grün
        self.lauf_rot(124)
        self.assertIsNone(buendel.nach_rot(self.con, self.pid, self.befehl))               # Frist: Stand unklar
        self.lauf_rot(1, ausgabe="Traceback …\nImportError: kaputt\n")
        self.assertIsNone(buendel.nach_rot(self.con, self.pid, self.befehl))               # rot ohne erkennbares Modul

    def test_gesamtlauf_rechnet_nach_rot_mit_rotem_stand_als_basis(self):
        from amw import betrieb, buendel
        self.lauf_rot(1)
        sah = {}

        def run(befehl, ordner, env, aus):                                               # A2386: rechnet über die Stille-Prüfung
            sah.update({x: env.get(x) for x in ("AMW_KLICK_BASIS", "AMW_KLICK_ROT", "AMW_LAUF_ENDE")})
            return 0, None
        baum = os.path.join(self.ordner.name, "baum")
        os.makedirs(baum)
        lid = betrieb.lauf_start(self.con, self.pid, "TL", "x", warten=True, speicher_frei=32.0, braucht_gb=1, waechter=2 ** 22 + 7)
        with self.db.schreiben(self.con):
            self.con.execute("UPDATE lauf SET status = 'laeuft' WHERE id = ?", (lid,))
        with mock.patch.object(buendel, "einstellungen", return_value={"gesamtlauf_befehl": self.befehl[0]}), \
                mock.patch.object(betrieb, "pruefstand", return_value=("main", "c" * 40, True)), \
                mock.patch.object(betrieb, "lauf_uebernehmen", return_value=True), \
                mock.patch.object(betrieb, "lauf_start", return_value=lid), mock.patch.object(laufdienst, "befehl_mit_stille", run):
            buendel.gesamtlauf_rechnen(self.con, self.pid, baum, "c" * 40, "Gesamtlauf Bündel 1.2.4 x@cccccccc", None, lambda s: None)
        self.assertEqual(sah, {"AMW_KLICK_BASIS": "a" * 40, "AMW_KLICK_ROT": "test_betrieb_seite", "AMW_LAUF_ENDE": None})   # A2386: ohne Frist
        sah.clear()
        with self.db.schreiben(self.con):                                                   # derselbe Lauf noch einmal
            self.con.execute("UPDATE lauf SET status = 'laeuft' WHERE id = ?", (lid,))
        with mock.patch.object(buendel, "einstellungen", return_value={"gesamtlauf_befehl": self.befehl[0]}), \
                mock.patch.object(betrieb, "pruefstand", return_value=("main", "c" * 40, True)), \
                mock.patch.object(betrieb, "lauf_uebernehmen", return_value=True), \
                mock.patch.object(betrieb, "lauf_start", return_value=lid), mock.patch.object(laufdienst, "befehl_mit_stille", run):
            buendel.gesamtlauf_rechnen(self.con, self.pid, baum, "c" * 40, "Klick-Test der Nacht", None, lambda s: None, klick_basis=None)
        self.assertEqual(sah, {"AMW_KLICK_BASIS": None, "AMW_KLICK_ROT": None, "AMW_LAUF_ENDE": None})               # Nachtlauf: alle Klick-Tests
