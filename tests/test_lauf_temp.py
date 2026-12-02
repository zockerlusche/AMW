"""A2370: Testläufe hinterließen ~60 GB Reste in %TEMP% auf C: (Edge-Entpackordner msedge_chrome_Unpacker_*, tmp* der Tests, gl-*,
scoped_dir*). Jetzt bekommt jeder Lauf (amw lauf ausfuehren, vom Dienst gerechnet) einen eigenen TEMP-Ordner <platz_wurzel>/tmp/L<nr>
auf F: – Edge und tempfile der Tests schreiben dorthin – und der Laufdienst räumt genau diesen Ordner nach dem Lauf weg. Alte Reste
löscht die AMW nie selbst: Betrieb › Rechner zeigt sie, entfernen nur der Mensch per Knopf (Muster oben, älter als 2 Tage)."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import contextlib
import datetime
import io
import json
import os
import shutil
import sys
import tempfile
import time
import unittest
from unittest import mock

from amw import betrieb, db, kern, laufdienst, platte

TOT = 2 ** 22 + 7
EDGE = next((p for p in (shutil.which("msedge"), r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
                         r"C:\Program Files\Microsoft\Edge\Application\msedge.exe") if p and os.path.exists(p)), None)
# Der Befehl des Laufs: wie ein Testlauf – tempfile-Ordner mit einer DB-Kopie liegen lassen, Edge headless starten (entpackt
# Komponenten nach %TEMP%) und beenden; schreibt auf, welchen TEMP er sah.
KIND = """import json, os, subprocess, sys, tempfile, time
d = tempfile.mkdtemp(prefix="tmp")
with open(os.path.join(d, "kopie.db"), "wb") as f:
    f.write(b"0" * 4096)
edge = sys.argv[2]
if edge:
    p = subprocess.Popen([edge, "--headless=new", "--disable-gpu", "--no-first-run", "--user-data-dir=" + os.path.join(d, "edge"),
                          "about:blank"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(4)
    if os.name == "nt":
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)], capture_output=True)
    else:
        p.kill()
    p.wait(timeout=30)
with open(sys.argv[1], "w", encoding="utf-8") as f:
    json.dump({"temp": os.environ.get("TEMP"), "tmp": os.environ.get("TMP"), "gettempdir": tempfile.gettempdir()}, f)
"""


class Grund(unittest.TestCase):
    def setUp(self):
        self.ordner = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.ordner.cleanup)
        self.plaetze = os.path.join(self.ordner.name, "plaetze")
        self.benutzer_temp = os.path.join(self.ordner.name, "benutzer-temp")      # steht für %LOCALAPPDATA%\Temp
        os.makedirs(self.benutzer_temp)
        u = mock.patch.dict(os.environ, {"AMW_DB": os.path.join(self.ordner.name, "amw.db"), "TEMP": self.benutzer_temp,
                                         "TMP": self.benutzer_temp, "TMPDIR": self.benutzer_temp})
        u.start()
        self.addCleanup(u.stop)
        self.con = db.anlegen(os.environ["AMW_DB"])
        self.addCleanup(self.con.close)
        with db.schreiben(self.con):
            self.pid = db.einfuegen(self.con, "projekt", name="P", angelegt_utc=db.jetzt(),
                                    einstellungen=json.dumps({"platz_wurzel": self.plaetze}))
        kern.agent_neu(self.con, self.pid, "TL", rolle="lead")
        kern.agent_neu(self.con, self.pid, "CC1")
        with db.schreiben(self.con):                     # der Dienst rechnet nur im Arbeitsordner des Agenten (D982)
            self.con.execute("UPDATE agent SET ordner = ? WHERE kennung = 'CC1'", (self.ordner.name,))
        with open(os.path.join(self.ordner.name, "kind.py"), "w", encoding="utf-8") as f:
            f.write(KIND)
        mock.patch.object(laufdienst, "PRUEF_S", 0.2).start()
        self.addCleanup(mock.patch.stopall)

    def wurzel(self):
        return os.path.join(self.plaetze, "tmp")

    def an(self, lid, env=None):
        env, ordner = laufdienst.temp_an(self.con, self.pid, lid, env)
        assert ordner is not None
        return env, ordner


class Laufordner(Grund):
    def test_eigener_temp_je_lauf_auf_dem_platz_laufwerk(self):
        env, ordner = self.an(7, {"PATH": "x"})
        self.assertEqual(ordner, os.path.join(self.wurzel(), "L7"))
        self.assertTrue(os.path.isdir(ordner))
        self.assertEqual((env["TEMP"], env["TMP"], env["TMPDIR"], env["PATH"]), (ordner, ordner, ordner, "x"))

    def test_ohne_platz_wurzel_neben_der_datenbank(self):
        with db.schreiben(self.con):
            self.con.execute("UPDATE projekt SET einstellungen = '{}' WHERE id = ?", (self.pid,))
        _, ordner = self.an(8)
        self.assertEqual(ordner, os.path.join(self.ordner.name, "tmp", "L8"))

    def test_weg_raeumt_nur_den_selbst_angelegten_ordner(self):
        _, ordner = self.an(9)
        os.makedirs(os.path.join(ordner, "tmpabc", "edge"))
        self.assertTrue(laufdienst.temp_weg(ordner))
        self.assertFalse(os.path.exists(ordner))
        fremd = os.path.join(self.wurzel(), "L10")                                    # gleicher Name, aber nicht von der AMW
        os.makedirs(fremd)
        self.assertFalse(laufdienst.temp_weg(fremd))
        self.assertTrue(os.path.isdir(fremd))
        _, ordner = self.an(11)
        anders = os.path.join(self.wurzel(), "anders")
        os.rename(ordner, anders)                                                     # Marke da, Name passt nicht
        self.assertFalse(laufdienst.temp_weg(anders))
        self.assertFalse(laufdienst.temp_weg(self.benutzer_temp))

    def test_liegengebliebene_ordner_beendeter_laeufe(self):
        fertig = betrieb.lauf_start(self.con, self.pid, "CC1", "fertig", warten=True, speicher_frei=32.0, braucht_gb=1, waechter=TOT)
        laeuft = betrieb.lauf_start(self.con, self.pid, "CC1", "läuft", warten=True, speicher_frei=32.0, braucht_gb=1, waechter=TOT)
        with db.schreiben(self.con):
            self.con.execute("UPDATE lauf SET status = 'fertig' WHERE id = ?", (fertig,))
            self.con.execute("UPDATE lauf SET status = 'laeuft' WHERE id = ?", (laeuft,))
        a, b = self.an(fertig)[1], self.an(laeuft)[1]
        self.assertEqual(laufdienst.temp_aufraeumen(self.con), 1)
        self.assertEqual((os.path.exists(a), os.path.exists(b)), (False, True))

    def test_pruefung_c_temp_im_pruefordner(self):
        pruef = os.path.join(self.ordner.name, "pruefung", "abnahme", "x")
        env, ordner = laufdienst.temp_bei(pruef, {})
        self.assertEqual((ordner, env["TEMP"]), (os.path.join(pruef, "lauf-temp"),) * 2)
        self.assertTrue(laufdienst.temp_weg(ordner))

    def test_pruefung_c_laeuft_mit_eigenem_temp_und_raeumt_ihn_weg(self):
        from amw import pruefung_c
        klon = os.path.join(self.ordner.name, "pruefung", "abnahme", "x", "stand")
        os.makedirs(klon)
        sah = {}

        def ausfuehren(befehl, ordner, umgebung, frist):
            sah["temp"] = umgebung["TEMP"]
            sah["da"] = os.path.isdir(umgebung["TEMP"])
            return {"rc": 0, "zeitlimit": False, "ausgabe": "OK"}
        with mock.patch("amw.arbeiter.umgebung", return_value={"PATH": "x"}), mock.patch.object(pruefung_c.abnahme, "ausfuehren", ausfuehren):
            r = pruefung_c._laufen({"klon": klon}, "python -m unittest", 60)
        self.assertIsNone(r["befund"])
        self.assertEqual((sah["temp"], sah["da"]), (os.path.join(os.path.dirname(klon), "lauf-temp"), True))
        self.assertFalse(os.path.exists(sah["temp"]))

    def test_buendel_gesamtlauf_mit_eigenem_temp(self):
        from amw import buendel
        sah = {}

        def run(befehl, **k):
            sah["temp"] = k["env"]["TEMP"]
            sah["da"] = os.path.isdir(k["env"]["TEMP"])
            return mock.Mock(returncode=0)
        baum = os.path.join(self.ordner.name, "baum")
        os.makedirs(baum)
        with mock.patch.object(buendel, "einstellungen", return_value={"gesamtlauf_befehl": "python -m amw.testlauf"}), \
                mock.patch.object(betrieb, "pruefstand", return_value=("main", "c" * 40, True)), \
                mock.patch.object(betrieb, "lauf_uebernehmen", return_value=True), \
                mock.patch.object(buendel.subprocess, "run", run):
            lid = betrieb.lauf_start(self.con, self.pid, "TL", "x", warten=True, speicher_frei=32.0, braucht_gb=1, waechter=TOT)
            with db.schreiben(self.con):
                self.con.execute("UPDATE lauf SET status = 'laeuft' WHERE id = ?", (lid,))
            with mock.patch.object(betrieb, "lauf_start", return_value=lid):
                rc, _, grund = buendel.gesamtlauf_rechnen(self.con, self.pid, baum, "c" * 40, "Bündel", None, lambda s: None)
        self.assertEqual((rc, grund), (0, None))
        self.assertEqual((sah["temp"], sah["da"]), (os.path.join(self.wurzel(), f"L{lid}"), True))
        self.assertFalse(os.path.exists(sah["temp"]))


class EchterLauf(Grund):
    """Punkt 3: ein Lauf mit Browser hinterlässt nichts unter dem TEMP des Benutzers, sein Laufordner ist danach weg."""

    def befehl(self, info):
        return [sys.executable, "kind.py", info, EDGE or ""]

    def pruefen(self, info, lid):
        with open(info, encoding="utf-8") as f:
            sah = json.load(f)
        ordner = os.path.join(self.wurzel(), f"L{lid}")
        self.assertEqual({os.path.normcase(sah[k]) for k in ("temp", "tmp", "gettempdir")}, {os.path.normcase(ordner)})
        self.assertEqual(os.listdir(self.benutzer_temp), [])                        # nichts unter %TEMP% des Benutzers
        self.assertFalse(os.path.exists(ordner))                                      # Laufordner weggeräumt
        self.assertEqual(os.listdir(self.wurzel()), [])

    def test_im_terminal(self):
        from amw import cli
        info = os.path.join(self.ordner.name, "info-terminal.json")
        alt = os.getcwd()
        os.chdir(self.ordner.name)
        self.addCleanup(os.chdir, alt)
        with mock.patch.dict(os.environ, {"AMW_AGENT": "", "AMW_PROJEKT": ""}), contextlib.redirect_stdout(io.StringIO()):
            rc = cli.main(["lauf", "ausfuehren", "--leicht", "--beschreibung", "Probe", "--projekt", "P", "--von", "CC1", "--",
                           *self.befehl(info)])
        self.assertEqual(rc, 0)
        lid = self.con.execute("SELECT MAX(id) FROM lauf").fetchone()[0]
        self.pruefen(info, lid)

    def test_vom_dienst(self):
        info = os.path.join(self.ordner.name, "info-dienst.json")
        lid = betrieb.lauf_start(self.con, self.pid, "CC1", "Probe Dienst", warten=True, speicher_frei=32.0, braucht_gb=1,
                                 befehl=self.befehl(info), ordner=self.ordner.name,
                                 ergebnis_datei=os.path.join(self.ordner.name, "aus.txt"), waechter=TOT)
        laufdienst.Laufdienst(self.con, starten=lambda ziel, *args: ziel(*args)).runde()
        self.assertEqual(self.con.execute("SELECT rc FROM lauf WHERE id = ?", (lid,)).fetchone()["rc"], 0)
        self.pruefen(info, lid)


class AlteReste(unittest.TestCase):
    """Punkt 4: Reste zeigen; entfernen nur Einträge mit den Mustern, älter als 2 Tage – auf Knopfdruck des Menschen."""

    def setUp(self):
        self.ordner = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.ordner.cleanup)
        self.basis = self.ordner.name
        self.jetzt = time.time()

    def anlegen(self, name, tage, groesse=1000, ordner=True):
        p = os.path.join(self.basis, name)
        if ordner:
            os.makedirs(p)
            datei = os.path.join(p, "inhalt.bin")
        else:
            datei = p
        with open(datei, "wb") as f:
            f.write(b"0" * groesse)
        t = self.jetzt - tage * 86400
        os.utime(datei, (t, t))
        if ordner:
            os.utime(p, (t, t))
        return p

    def test_zaehlen_nach_muster_und_alter(self):
        self.anlegen("msedge_chrome_Unpacker_BeginUnzipping1234_1", 5, 3000)
        self.anlegen("tmpab12cd", 3, 2000)
        self.anlegen("gl-9f8e", 10)
        self.anlegen("scoped_dir123_456", 4)
        self.anlegen("tmpneu", 0.5)                                                   # zu jung
        self.anlegen("claude", 30)                                                    # kein Muster
        self.anlegen("Programm-Setup", 30)
        r = platte.temp_reste(self.basis, jetzt=self.jetzt)
        self.assertEqual(sorted(x["name"] for x in r["eintraege"]),
                         ["gl-9f8e", "msedge_chrome_Unpacker_BeginUnzipping1234_1", "scoped_dir123_456", "tmpab12cd"])
        self.assertEqual(r["bytes"], 3000 + 2000 + 1000 + 1000)
        self.assertEqual(r["anzahl"], 4)
        self.assertEqual(r["basis"], self.basis)

    def test_entfernen_nur_was_die_vorschau_zeigt(self):
        self.anlegen("tmpalt", 3)
        self.anlegen("tmpdatei.tmp", 3, ordner=False)
        self.anlegen("tmpjung", 0.5)
        self.anlegen("Wichtig", 30)
        r = platte.temp_entfernen(self.basis, ["tmpalt", "tmpdatei.tmp", "tmpjung", "Wichtig", "..", "../x"], jetzt=self.jetzt)
        self.assertEqual(r["entfernt"], 2)
        self.assertEqual(sorted(os.listdir(self.basis)), ["Wichtig", "tmpjung"])

    def test_messen_schreibt_die_zahl_fuer_die_seite(self):
        self.anlegen("tmpalt", 3, 5000)
        with mock.patch.dict(os.environ, {"LOCALAPPDATA": os.path.join(self.ordner.name, "lad")}):
            platte.temp_messen(self.basis, jetzt=self.jetzt)
            self.assertEqual(platte.temp_stand()["bytes"], 5000)
            platte.temp_entfernen(self.basis, ["tmpalt"], jetzt=self.jetzt)
            self.assertEqual(platte.temp_stand()["bytes"], 0)                       # nach dem Entfernen gleich neu gezählt


class Knopf(unittest.TestCase):
    def test_nur_der_mensch_am_pc(self):
        from amw import aktionen, benutzer
        self.assertEqual(benutzer.klasse("/api/temp_reste/entfernen"), "system")                 # wie /api/archivieren
        with mock.patch.object(platte, "temp_entfernen") as weg:
            with self.assertRaises(aktionen.Ungueltig):
                aktionen._ausfuehren(None, 1, "/api/temp_reste/entfernen", {}, kanal="netz")
            self.assertEqual(aktionen._ausfuehren(None, 1, "/api/temp_reste/entfernen", {}, kanal="seite"), {"unterwegs": True})
            for _ in range(50):
                if weg.called:
                    break
                time.sleep(0.05)
            weg.assert_called_once_with()

    def test_betrieb_rechner_zeigt_summe_und_vorschau(self):
        from amw import betrieb_seite
        self.assertIsNone(betrieb_seite.temp_kurz({}))
        t = {"bytes": 3 * 2 ** 30, "anzahl": 12, "zeit_utc": "2026-12-02T05:00:00Z", "basis": "C:\\\\T",
             "eintraege": [{"name": f"tmp{i}", "bytes": 100 - i, "tage": 3} for i in range(12)]}
        k = betrieb_seite.temp_kurz(t)
        assert k is not None
        self.assertEqual((k["bytes"], k["anzahl"], k["alt_tage"], len(k["beispiele"])), (3 * 2 ** 30, 12, 2, 8))
        self.assertEqual(k["beispiele"][0], {"name": "tmp0", "bytes": 100})


if __name__ == "__main__":
    unittest.main()
