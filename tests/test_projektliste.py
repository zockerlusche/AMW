"""A2528 (Nachtrag A2355, Marcel 14:30 „Projektweg zeichnet nichts“): /api/projekte brauchte 4–8 s – je Projekt rechnete es „Für dich“
ganz neu (fuer_dich.sammeln: git-Aufrufe und über 12 000 Abfragen, L6055) – und kam vereinzelt mit 500 zurück, ohne dass das Protokoll
den Grund nannte. Bis die Projektliste da ist, bleibt jede Seite leer; bei einer 500 blieb sie leer.
Soll: die Projektliste kommt aus dem fertigen Stand (amw/stand.py, wie Leitstand und Projektweg) – einmal je Änderung gerechnet, alle
Leser bekommen denselben Eintrag, ohne „_stand“ (die Seite liest die Antwort wie bisher). Eine 500 bei einem Abruf steht mit Grund und
Ablauf im Protokoll."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import json
import os
import socket
import tempfile
import unittest
import urllib.error
import urllib.request
from unittest import mock

from amw import db, kern, stand, workbench


def freier_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Projektliste(unittest.TestCase):
    def setUp(self):
        self.ordner = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.ordner.cleanup)
        self.pfad = os.path.join(self.ordner.name, "amw.db")
        u = mock.patch.dict(os.environ, {"AMW_DB": self.pfad, "AMW_STAND_RUHE_S": "0", "AMW_STAND_WACHE": "an"})
        u.start()
        self.addCleanup(u.stop)
        self.con = db.anlegen(self.pfad)
        self.addCleanup(self.con.close)
        with db.schreiben(self.con):
            self.pid = db.einfuegen(self.con, "projekt", name="P", angelegt_utc=db.jetzt())
            db.einfuegen(self.con, "projekt", name="Q", angelegt_utc=db.jetzt())
        kern.agent_neu(self.con, self.pid, "TL", rolle="lead")
        from amw import abgleich                                                   # Paket 2718: nur die eigenen Projekte, kein Rest im
        v = mock.patch.dict(abgleich.VERZEICHNIS, {"projekte": [], "stand": 0.0})   # Verzeichnis des Online-Speichers aus anderen Tests
        v.start()
        self.addCleanup(v.stop)
        stand.leeren()
        self.addCleanup(stand.leeren)
        port = freier_port()
        self.srv = workbench.starten(port)
        self.addCleanup(self.srv.server_close)
        self.addCleanup(self.srv.shutdown)
        self.basis = f"http://127.0.0.1:{port}"

    def holen(self, weg):
        with urllib.request.urlopen(self.basis + weg, timeout=60) as r:
            return json.loads(r.read())

    def test_aus_dem_stand_ohne_neue_rechnung(self):
        erst = self.holen("/api/projekte")
        self.assertNotIn("_stand", erst)                                           # die Seite liest die Antwort wie bisher
        self.assertEqual([p["name"] for p in erst["projekte"]], ["P", "Q"])
        self.assertEqual(erst, json.loads(json.dumps(workbench.daten_projekte(self.con, self.pid))))   # gleich wie frisch
        with mock.patch.object(workbench, "daten_projekte", side_effect=AssertionError("gerechnet")), \
                mock.patch("amw.fuer_dich.sammeln", side_effect=AssertionError("Für dich gerechnet")):
            zweit = self.holen("/api/projekte")                                    # unverändert: aus dem Stand, keine Rechnung
        self.assertEqual(zweit, erst)

    def test_aenderung_kommt_an(self):
        self.holen("/api/projekte")
        stand.handlung()                                                           # wie nach jeder Schreib-Anfrage der Seite
        kern.frage_neu(self.con, self.pid, "TL", "entwickler", "Welche Farbe?", [("A", "rot"), ("B", "blau")], "A", "weil",
                       geprueft="keine Treffer")
        p = next(x for x in self.holen("/api/projekte")["projekte"] if x["name"] == "P")
        self.assertEqual(p["fragen"], 1)

    def test_fehler_steht_mit_grund_im_protokoll(self):
        with mock.patch.object(workbench, "daten_projekte", side_effect=RuntimeError("Projektliste kaputt")), \
                self.assertLogs("amw", level="ERROR") as log:   # amw.stand (der Grund) und amw.workbench (der Abruf)
            with self.assertRaises(urllib.error.HTTPError) as f:
                self.holen("/api/projekte")
        self.assertEqual(f.exception.code, 500)
        text = "\n".join(log.output)
        self.assertIn("/api/projekte", text)
        self.assertIn("Projektliste kaputt", text)
        self.assertIn("Traceback", text)                                           # mit Ablauf, nicht nur der Satz


class FremdesVerzeichnis(Projektliste):
    """Paket 2718 (L7219): ein anderer Test im selben Prozess ließ ein Projekt „P“ (andere uid) im Verzeichnis des Online-Speichers
    (abgleich.VERZEICHNIS, global) – dann stand P doppelt in der Liste. Der Test sieht nur seine eigenen Projekte."""
    def setUp(self):
        from amw import abgleich
        v = mock.patch.dict(abgleich.VERZEICHNIS, {"projekte": [{"uid": "fremd", "name": "P", "rechner": "anderer", "farbe": "blau",
                                                                  "fragen": 0, "agenten": 0, "halt": 0, "gesehen_utc": None}],
                                                    "stand": 1.0})
        v.start()
        self.addCleanup(v.stop)
        super().setUp()


if __name__ == "__main__":
    unittest.main()
