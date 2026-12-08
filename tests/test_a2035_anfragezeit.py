"""A2035: langsame Anfragen der Workbench – ab 1 s genau eine Zeile in dienst.log (Logger amw.workbench) mit Weg, Dauer und
den längsten Teilschritten (DB-Sperre, externe Aufrufe, Abgleich); schnelle Anfragen schreiben nichts."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import http.client
import logging
import os
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

from amw import anfragezeit, db, kern, workbench


def freier_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Messen(unittest.TestCase):
    def test_teilschritte_und_grenze(self):
        anfragezeit.einhaengen()
        anfragezeit.start("GET /api/probe")
        subprocess.check_output([sys.executable, "-c", "pass"])           # check_output ruft run: nur einmal gezählt
        with anfragezeit.messen("Abgleich"):
            time.sleep(0.05)
        anfragezeit.teil("DB-Sperre", 0.4)
        with self.assertLogs("amw.workbench", logging.WARNING) as l:
            zeile = anfragezeit.ende(200, grenze=0) or ""
        self.assertEqual(len(l.records), 1)
        self.assertIn("Langsame Anfrage GET /api/probe:", zeile)
        self.assertIn("DB-Sperre 0.4 s", zeile)
        self.assertRegex(zeile, r"Aufruf python(w)? \d+\.\d s(?! \()")         # einmal, nicht „(2×)“
        self.assertIn("Abgleich", zeile)

    def test_ohne_messung_kostet_nichts(self):
        anfragezeit.einhaengen()
        anfragezeit.teil("DB-Sperre", 5)                                    # keine Anfrage im Faden: nichts gemerkt
        self.assertIsNone(anfragezeit.ende())
        self.assertEqual(subprocess.run([sys.executable, "-c", "print(1)"], capture_output=True, text=True).stdout.strip(), "1")


def eintraege(db_datei):
    """A2680: alle Einträge der Messung neben der Datenbank (daten/messung/anfragen-JJJJ-MM-TT.jsonl)."""
    import glob
    import json
    aus = []
    for p in sorted(glob.glob(os.path.join(os.path.dirname(db_datei), "messung", "anfragen-*.jsonl"))):
        with open(p, encoding="utf-8") as f:
            aus += [json.loads(z) for z in f if z.strip()]
    return aus


class Messung(unittest.TestCase):
    """A2680 (Marcel 08.12.: Klicks verzögert): jede Anfrage – Weg, Dauer in ms, Code – mit dem, was der Dienst gleichzeitig tat
    (Takt-Schritt, Schreibvorgang eines anderen Fadens, Lauf-Start), als Zeile in daten/messung; Dateien älter als 7 Tage gehen weg."""

    def setUp(self):
        self.ordner = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.ordner.cleanup)
        self.db = os.path.join(self.ordner.name, "amw.db")
        u = mock.patch.dict(os.environ, {"AMW_DB": self.db})
        u.start()
        self.addCleanup(u.stop)

    def nebenher(self, name, sekunden):
        import threading
        def tun():
            with anfragezeit.taetig(name):
                time.sleep(sekunden)
        f = threading.Thread(target=tun)
        f.start()
        return f

    def test_eintrag_mit_dauer_und_takt_schritt(self):
        anfragezeit.start("GET /api/probe")
        f = self.nebenher("Takt: aufsicht", 0.15)
        time.sleep(0.05)
        anfragezeit.ende(200)                                            # schnell: keine Zeile im Log, aber ein Eintrag
        f.join()
        e = eintraege(self.db)
        self.assertEqual(len(e), 1, e)
        self.assertEqual((e[0]["weg"], e[0]["code"]), ("GET /api/probe", 200))
        self.assertGreaterEqual(e[0]["ms"], 40)
        self.assertRegex(e[0]["zeit"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d")
        self.assertIn("Takt: aufsicht", [g["was"] for g in e[0]["gleichzeitig"]])

    def test_vorher_beendetes_zaehlt_nicht_und_schreibvorgang_eines_anderen_fadens(self):
        self.nebenher("Takt: zustellen", 0).join()                       # vor der Anfrage fertig: nicht gleichzeitig
        con = db.anlegen()
        self.addCleanup(con.close)
        anfragezeit.start("POST /api/probe")
        import threading
        def schreiben():
            c = db.verbinde()
            with db.schreiben(c):
                time.sleep(0.1)
            c.close()
        f = threading.Thread(target=schreiben)
        f.start()
        f.join()
        with db.schreiben(con):                                          # der eigene Schreibvorgang ist kein „gleichzeitig“
            pass
        anfragezeit.ende(200)
        was = [g["was"] for g in eintraege(self.db)[0]["gleichzeitig"]]
        self.assertEqual(was, ["Schreibvorgang"])

    def test_alte_dateien_gehen_weg(self):
        ordner = os.path.join(self.ordner.name, "messung")
        os.makedirs(ordner)
        alt, frisch, fremd = (os.path.join(ordner, n) for n in ("anfragen-2026-11-01.jsonl", "anfragen-2099-01-01.jsonl", "notiz.txt"))
        for p in (alt, frisch, fremd):
            with open(p, "w", encoding="utf-8") as f:
                f.write("")
        t8 = time.time() - 8 * 86400
        os.utime(alt, (t8, t8))
        t30 = time.time() - 30 * 86400
        os.utime(fremd, (t30, t30))
        anfragezeit.start("GET /api/probe")
        anfragezeit.ende(200)
        self.assertFalse(os.path.exists(alt))
        self.assertTrue(os.path.exists(frisch))
        self.assertTrue(os.path.exists(fremd))                           # nur eigene Dateien der Messung


class Workbench(unittest.TestCase):
    def setUp(self):
        self.ordner = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.ordner.cleanup)
        u = mock.patch.dict(os.environ, {"AMW_DB": os.path.join(self.ordner.name, "amw.db")})
        u.start()
        self.addCleanup(u.stop)
        con = db.anlegen()
        with db.schreiben(con):
            self.pid = db.einfuegen(con, "projekt", name="P", angelegt_utc=db.jetzt())
        kern.agent_neu(con, self.pid, "TL", rolle="lead")
        con.close()
        self.port = freier_port()
        self.srv = workbench.starten(self.port)
        self.addCleanup(self.srv.server_close)
        self.addCleanup(self.srv.shutdown)

    def anfrage(self, weg):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        c.request("GET", weg)
        r = c.getresponse()
        r.read()
        c.close()
        return r.status

    def test_langsame_anfrage_eine_zeile_schnelle_keine(self):
        echt = workbench.daten_kosten

        def langsam(con, pid):
            time.sleep(1.2)
            return echt(con, pid)
        with mock.patch.object(workbench, "daten_kosten", langsam), self.assertLogs("amw.workbench", logging.WARNING) as l:
            self.assertEqual(self.anfrage("/api/kosten?projekt=P"), 200)
            time.sleep(0.2)                                                  # die Zeile schreibt der Faden nach der Antwort
            self.assertEqual(self.anfrage("/api/pause?projekt=P"), 200)        # Gegenprobe: schnell → keine Zeile
            time.sleep(0.2)
            logging.getLogger("amw.workbench").warning("Ende")                # assertLogs braucht mindestens eine Zeile
        zeilen = [r.getMessage() for r in l.records if r.getMessage() != "Ende"]
        self.assertEqual(len(zeilen), 1, zeilen)
        self.assertRegex(zeilen[0], r"^Langsame Anfrage GET /api/kosten: 1\.\d s \(200\)")

    def test_abruf_erzeugt_eintrag(self):
        # A2680: jeder Abruf der Seite steht in der Messung (Weg ohne Abfrage-Teil, Dauer, Code)
        self.assertEqual(self.anfrage("/api/pause?projekt=P"), 200)
        time.sleep(0.3)                                                  # der Eintrag entsteht nach der Antwort
        e = [x for x in eintraege(os.environ["AMW_DB"]) if x["weg"] == "GET /api/pause"]
        self.assertEqual(len(e), 1, e)
        self.assertEqual(e[0]["code"], 200)
        self.assertIsInstance(e[0]["ms"], int)


if __name__ == "__main__":
    unittest.main()
