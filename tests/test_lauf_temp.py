"""A2370 (Marcel 02.12. 06:03–06:06, B2955, W2550): Testläufe hinterließen ~60 GB Reste in %TEMP% auf C: (Edge-Entpackordner
msedge_chrome_Unpacker_*, tmp* der Tests). Wer TEMP anlegt, räumt es weg: jeder Lauf (amw lauf ausfuehren, vom Dienst gerechnet,
Gesamtlauf des Bündels, Prüfung C) bekommt einen eigenen TEMP-Ordner am festen Ort <Work>/<projekt>/temp/L<nr> – Edge und tempfile
der Tests schreiben dorthin – und nach dem Lauf löscht die AMW genau diesen Ordner; Reste von Abbrüchen gleich in der nächsten Runde
(auch nach dem Dienststart). Die Altlast in %TEMP% räumt die AMW einmal komplett (nur was eindeutig von Läufen stammt, mit Liste)."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import contextlib
import datetime
import io
import json
import os
import sys
import tempfile
import time
import unittest
from unittest import mock

from amw import betrieb, db, kern, laufdienst, platte
from tests.test_aktualisieren import EDGE, edge_befehl

TOT = 2 ** 22 + 7
# Der Befehl des Laufs: wie ein Testlauf – tempfile-Ordner mit einer DB-Kopie liegen lassen, Edge headless starten (entpackt
# Komponenten nach %TEMP%) und beenden; schreibt auf, welchen TEMP er sah.
KIND = """import json, os, subprocess, sys, tempfile, time
d = tempfile.mkdtemp(prefix="tmp")
with open(os.path.join(d, "kopie.db"), "wb") as f:
    f.write(b"0" * 4096)
if sys.argv[2]:                                   # A3001: der Befehl kommt von tests/test_aktualisieren.edge_befehl (edge.json)
    with open("edge.json", encoding="utf-8") as f:
        befehl = [a.replace("<PROFIL>", os.path.join(d, "edge")) for a in json.load(f)]
    p = subprocess.Popen(befehl, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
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
        self.work = os.path.join(self.ordner.name, "work")
        u = mock.patch.dict(os.environ, {"AMW_DB": os.path.join(self.ordner.name, "amw.db"), "TEMP": self.benutzer_temp,
                                         "TMP": self.benutzer_temp, "TMPDIR": self.benutzer_temp, "AMW_WORK": self.work})
        u.start()
        self.addCleanup(u.stop)
        self.con = db.anlegen(os.environ["AMW_DB"])
        self.addCleanup(self.con.close)
        with db.schreiben(self.con):
            self.pid = db.einfuegen(self.con, "projekt", name="Mein Spiel", angelegt_utc=db.jetzt(),
                                    einstellungen=json.dumps({"platz_wurzel": self.plaetze}))
        kern.agent_neu(self.con, self.pid, "TL", rolle="lead")
        kern.agent_neu(self.con, self.pid, "CC1")
        with db.schreiben(self.con):                     # der Dienst rechnet nur im Arbeitsordner des Agenten (D982)
            self.con.execute("UPDATE agent SET ordner = ? WHERE kennung = 'CC1'", (self.ordner.name,))
        with open(os.path.join(self.ordner.name, "kind.py"), "w", encoding="utf-8") as f:
            f.write(KIND)
        with open(os.path.join(self.ordner.name, "edge.json"), "w", encoding="utf-8") as f:
            json.dump(edge_befehl("<PROFIL>"), f)
        mock.patch.object(laufdienst, "PRUEF_S", 0.2).start()
        self.addCleanup(mock.patch.stopall)

    def wurzel(self):                                   # A2847: alles Temporäre im Arbeitsordner des Projekts (platz_wurzel)
        return os.path.join(self.plaetze, "temp")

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

    def test_fester_ort_im_work_verzeichnis_neben_der_amw(self):
        with db.schreiben(self.con):                    # ohne Arbeitsordner: wie bisher unter dem Work-Verzeichnis
            self.con.execute("UPDATE projekt SET einstellungen = '{}', pfad_arbeit = NULL WHERE id = ?", (self.pid,))
        with mock.patch.dict(os.environ, {"AMW_WORK": "", "AMW_DB": os.path.join("F:\\", "amw", "daten", "amw.db")}):
            self.assertEqual(laufdienst.work_ordner(), os.path.join("F:\\", "amw-work"))
            self.assertEqual(laufdienst.temp_wurzel(self.con, self.pid), os.path.join("F:\\", "amw-work", "mein-spiel", "temp"))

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

        def rechnen(befehl, ordner, env, aus):                      # A2386: das Bündel rechnet über laufdienst.befehl_mit_stille
            sah["temp"] = env["TEMP"]
            sah["da"] = os.path.isdir(env["TEMP"])
            return 0, None
        baum = os.path.join(self.ordner.name, "baum")
        os.makedirs(baum)
        with mock.patch.object(buendel, "einstellungen", return_value={"gesamtlauf_befehl": "python -m amw.testlauf"}), \
                mock.patch.object(betrieb, "pruefstand", return_value=("main", "c" * 40, True)), \
                mock.patch.object(betrieb, "lauf_uebernehmen", return_value=True), \
                mock.patch.object(laufdienst, "befehl_mit_stille", rechnen):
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
        return [sys.executable, "kind.py", info, EDGE or ""]   # der Pfad im Befehl: als Browser-Lauf erkannt (A2151)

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
            rc = cli.main(["lauf", "ausfuehren", "--leicht", "--beschreibung", "Probe", "--projekt", "Mein Spiel", "--von", "CC1", "--",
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


class Abbruch(Grund):
    def test_abgebrochener_lauf_raeumt_seinen_ordner(self):
        import threading
        info = os.path.join(self.ordner.name, "info.json")
        with open(os.path.join(self.ordner.name, "lang.py"), "w", encoding="utf-8") as f:
            f.write("import os, sys, tempfile, time\nos.makedirs(os.path.join(tempfile.gettempdir(), 'tmpxyz12345'))\n"
                    "open(sys.argv[1], 'w').write(tempfile.gettempdir())\ntime.sleep(60)\n")
        lid = betrieb.lauf_start(self.con, self.pid, "CC1", "lang", warten=True, speicher_frei=32.0, braucht_gb=1,
                                 befehl=[sys.executable, "lang.py", info], ordner=self.ordner.name,
                                 ergebnis_datei=os.path.join(self.ordner.name, "aus.txt"), waechter=TOT)

        def abbrechen():
            for _ in range(200):
                if os.path.exists(info):
                    break
                time.sleep(0.1)
            c = db.verbinde(os.environ["AMW_DB"])
            with db.schreiben(c):
                c.execute("UPDATE lauf SET status = 'abgebrochen' WHERE id = ?", (lid,))
            c.close()
        t = threading.Thread(target=abbrechen)
        t.start()
        laufdienst.Laufdienst(self.con, starten=lambda ziel, *args: ziel(*args)).runde()
        t.join()
        with open(info, encoding="utf-8") as f:
            self.assertEqual(os.path.normcase(f.read()), os.path.normcase(os.path.join(self.wurzel(), f"L{lid}")))
        self.assertFalse(os.path.exists(os.path.join(self.wurzel(), f"L{lid}")))
        self.assertEqual(os.listdir(self.benutzer_temp), [])


class AlteReste(unittest.TestCase):
    """Altlast in %TEMP%: einmal komplett weg, was eindeutig von Läufen stammt; Fremdes bleibt; was ein laufender Lauf benutzt,
    bleibt; vorher Liste als Dokument, danach „vorher/nachher“ an den Lead."""

    def setUp(self):
        self.ordner = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.ordner.cleanup)
        self.basis = os.path.join(self.ordner.name, "temp")
        os.makedirs(self.basis)
        u = mock.patch.dict(os.environ, {"LOCALAPPDATA": os.path.join(self.ordner.name, "lad"), "AMW_DB": os.path.join(self.ordner.name, "amw.db")})
        u.start()
        self.addCleanup(u.stop)
        self.jetzt = time.time()

    def anlegen(self, name, stunden, groesse=1000, ordner=True):
        p = os.path.join(self.basis, name)
        if ordner:
            os.makedirs(p)
            datei = os.path.join(p, "inhalt.bin")
        else:
            datei = p
        with open(datei, "wb") as f:
            f.write(b"0" * groesse)
        t = self.jetzt - stunden * 3600
        os.utime(datei, (t, t))
        if ordner:
            os.utime(p, (t, t))
        return p

    def test_komplett_mit_liste_ohne_fremdes_und_ohne_laufendes(self):
        self.anlegen("msedge_chrome_Unpacker_BeginUnzipping1234_5678", 50, 3000)
        self.anlegen("msedge_url_fetcher_10012_2044653909", 30, 4000)
        self.anlegen("scoped_dir10308_1748041113", 30, 500)
        self.anlegen("HeadlessEdge123", 30, 100)
        self.anlegen("tmpab12cd_x", 7, 2000)                                      # älter als das Mindestalter, eindeutig
        self.anlegen("tmpjung2345", 2, 700)                                        # P1172: jünger als das Mindestalter – bleibt
        self.anlegen("amw-test-lokal-k3j4h5g6", 30)
        self.anlegen("tmpneu12345", -0.01)                                         # gerade eben: nach dem Start des laufenden Laufs
        self.anlegen("tmp_installer_setup", 30)                                    # fremd: anderer Name
        self.anlegen("scoped_dir_fremd", 30)                                      # fremd: nicht eindeutig
        self.anlegen("tmp12345678.txt", 30, ordner=False)                          # fremd: Datei
        self.anlegen("Programm", 30)                                               # gar nicht nach Lauf
        con = db.anlegen(os.environ["AMW_DB"])
        self.addCleanup(con.close)
        with db.schreiben(con):
            pid = db.einfuegen(con, "projekt", name="P", angelegt_utc=db.jetzt(), einstellungen="{}")
        kern.agent_neu(con, pid, "TL", rolle="lead")
        kern.agent_neu(con, pid, "CC1")
        lid = betrieb.lauf_start(con, pid, "CC1", "läuft", warten=True, speicher_frei=32.0, braucht_gb=1, waechter=TOT)
        start = datetime.datetime.fromtimestamp(self.jetzt - 60, datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        with db.schreiben(con):
            con.execute("UPDATE lauf SET status = 'laeuft', start_utc = ? WHERE id = ?", (start, lid))
        self.assertTrue(platte.altlast_offen())
        erg = platte.altlast_raeumen(con, self.basis, jetzt=self.jetzt)
        self.assertEqual(sorted(os.listdir(self.basis)), ["Programm", "scoped_dir_fremd", "tmp12345678.txt", "tmp_installer_setup",
                                                          "tmpjung2345", "tmpneu12345"])
        self.assertEqual((erg["anzahl"], erg["entfernt"], erg["bytes"]), (6, 6, 3000 + 4000 + 500 + 100 + 2000 + 1000))
        self.assertEqual(erg["jung"], 2)
        self.assertGreater(erg["vorher"], erg["nachher"])
        with open(erg["liste"], encoding="utf-8") as f:
            liste = f.read()
        von_laeufen, rest = liste.split("## Fremd (bleibt liegen)")
        fremd, jung = rest.split("## Zu jung (bleibt liegen)")
        self.assertIn("msedge_chrome_Unpacker_BeginUnzipping1234_5678", von_laeufen)
        for n in ("tmp_installer_setup", "scoped_dir_fremd", "tmp12345678.txt"):
            self.assertIn(n, fremd)
        for n in ("tmpneu12345", "tmpjung2345"):
            self.assertIn(n, jung)
            self.assertNotIn(n, von_laeufen + fremd)
        self.assertNotIn("Programm", liste)
        self.assertEqual(len(erg["dokumente"]), 1)
        self.assertEqual(con.execute("SELECT art FROM dokument WHERE id = ?", (erg["dokumente"][0],)).fetchone()[0], "bericht")
        kurz = con.execute("SELECT n.kurz FROM nachricht n JOIN empfang x ON x.nachricht_id = n.id WHERE x.agent = 'TL'").fetchall()
        self.assertEqual(len(kurz), 1)
        self.assertRegex(kurz[0][0], r"^TEMP-Altlast weggeräumt: vorher \d+,\d GB, nachher \d+,\d GB$")
        self.assertFalse(platte.altlast_offen())
        self.assertEqual(platte.altlast_raeumen(con, self.basis, jetzt=self.jetzt), {})          # einmalig
        self.assertEqual(len(con.execute("SELECT id FROM dokument").fetchall()), 1)

    def test_ohne_datenbank_nur_liste_und_loeschen(self):
        self.anlegen("tmpzz99yy88", 30)
        erg = platte.altlast_raeumen(None, self.basis, jetzt=self.jetzt)
        self.assertEqual((erg["entfernt"], erg["dokumente"]), (1, []))
        self.assertEqual(os.listdir(self.basis), [])

    def tief(self, name, minuten):
        """P1172: ein alter Ordner (mtime oben von gestern), tief darin eine Datei, die vor <minuten> geändert wurde – ein fremder
        Prozess schreibt gerade hinein; das mtime oben ändert sich dabei nicht."""
        p = self.anlegen(name, 30)
        unten = os.path.join(p, "a", "b")
        os.makedirs(unten)
        datei = os.path.join(unten, "offen.bin")
        with open(datei, "wb") as f:
            f.write(b"1" * 50)
        t = self.jetzt - minuten * 60
        os.utime(datei, (t, t))
        alt = self.jetzt - 30 * 3600
        for d in (unten, os.path.dirname(unten), p):
            os.utime(d, (alt, alt))
        return p

    def test_ohne_laufenden_lauf_bleibt_was_tief_drin_jung_ist(self):
        """P1172 (KR14): kein Lauf läuft – ein Ordner mit Inhalt von vor 10 min bleibt (jüngstes mtime im ganzen Baum), auch wenn
        sein Name eindeutig nach Lauf aussieht und er oben alt ist."""
        self.tief("tmpabcdefgh", 10)
        erg = platte.altlast_raeumen(None, self.basis, jetzt=self.jetzt)
        self.assertEqual((erg["anzahl"], erg["entfernt"], erg["jung"]), (0, 0, 1))
        self.assertEqual(os.listdir(self.basis), ["tmpabcdefgh"])

    def test_ohne_laufenden_lauf_geht_was_ganz_alt_ist(self):
        self.tief("tmpabcdefgh", 24 * 60)
        erg = platte.altlast_raeumen(None, self.basis, jetzt=self.jetzt)
        self.assertEqual((erg["anzahl"], erg["entfernt"], erg["jung"]), (1, 1, 0))
        self.assertEqual(os.listdir(self.basis), [])


class Rechner(Grund):
    def test_betrieb_zeigt_nur_die_groesse_des_temp_orts(self):
        from amw import betrieb_seite
        self.assertEqual(betrieb_seite.temp_kurz(self.con, self.pid)["bytes"], 0)
        _, ordner = self.an(5)
        with open(os.path.join(ordner, "x.bin"), "wb") as f:
            f.write(b"0" * 5000)
        k = betrieb_seite.temp_kurz(self.con, self.pid)
        self.assertGreaterEqual(k["bytes"], 5000)
        self.assertEqual(k["ordner"], self.wurzel())
        self.assertEqual(set(betrieb_seite.rechner(self.con, self.pid)), {"laufwerke", "sicherungen", "tagessicherung", "temp_reste",
                                                                          "aufraeumen"})   # A2460: letzte Aufräum-Runde


if __name__ == "__main__":
    unittest.main()
