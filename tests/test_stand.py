"""A2154: der fertige Stand (amw/stand.py) – rechnet eine Ansicht höchstens einmal je Änderung, alle Leser bekommen denselben Eintrag.
Gültig, solange die Datenbank unverändert ist (data_version an einer eigenen Verbindung), nie nach Zeit; nur „irgendwas“ geändert:
höchstens alle RUHE_S neu; nach einer eigenen Handlung der Seite wartet der nächste Abruf auf eine neue Rechnung; „minute“ gilt bis zur
nächsten Minute; Schalter aus = jeder Abruf rechnet wie bisher. Dazu /api/start, /api/leitstand, /api/leitstand_system über HTTP:
gleiche Antwort wie die frische Rechnung, aus dem Stand höchstens drei Abfragen und keine Rechnung."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import json
import os
import tempfile
import threading
import time
import unittest
import urllib.request
from unittest import mock

from amw import db, einstellungen, kern, stand, workbench
from tests.rundgang import freier_port


class Grund(unittest.TestCase):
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
        kern.agent_neu(self.con, self.pid, "TL", rolle="lead")
        kern.agent_neu(self.con, self.pid, "CC1")
        stand.leeren()
        self.addCleanup(stand.leeren)


class Speicher(Grund):
    """Probe-Ansicht mit gezählten Rechnungen."""

    def setUp(self):
        super().setUp()
        b = mock.patch.dict(stand.BAUSTEINE, {}, clear=True)
        b.start()
        self.addCleanup(b.stop)
        self.rechnungen = {"fest": 0, "minute": 0, "abruf": 0}

        def zaehlen(klasse, f):
            def g(con, pid):
                self.rechnungen[klasse] += 1
                return f(con, pid)
            return g
        stand.baustein("probe", "agenten")(zaehlen("fest", lambda con, pid: [r[0] for r in con.execute(
            "SELECT kennung FROM agent WHERE projekt_id = ? AND entfernt_utc IS NULL ORDER BY id", (pid,))]))
        stand.baustein("probe", "mit_uhr", zeit="minute")(zaehlen("minute", lambda con, pid: {"n": 1}))
        stand.baustein("probe", "uhr", zeit="abruf")(zaehlen("abruf", lambda con, pid: db.jetzt()))

    def lesen(self):
        return stand.lesen(self.con, self.pid, "probe")

    def test_unveraendert_kein_neues_rechnen(self):
        a = self.lesen()
        b = self.lesen()
        self.assertEqual(a["_stand"]["quelle"], "gerechnet")
        self.assertEqual(b["_stand"]["quelle"], "stand")
        self.assertEqual(a["_stand"]["nr"], b["_stand"]["nr"])
        self.assertEqual((self.rechnungen["fest"], self.rechnungen["minute"]), (1, 1))
        self.assertEqual(self.rechnungen["abruf"], 2)                        # „abruf“ liest bei jedem Abruf

    def test_aenderung_rechnet_neu(self):
        self.assertEqual(self.lesen()["agenten"], ["TL", "CC1"])
        kern.agent_neu(self.con, self.pid, "CC2")
        d = self.lesen()
        self.assertEqual(d["agenten"], ["TL", "CC1", "CC2"])
        self.assertEqual(d["_stand"]["quelle"], "gerechnet")

    def test_ruhe_liefert_den_letzten_eintrag_sofort(self):
        with mock.patch.dict(os.environ, {"AMW_STAND_RUHE_S": "60"}):
            self.lesen()
            kern.agent_neu(self.con, self.pid, "CC2")                         # wie ein Puls oder ein Agent über die Kommandozeile
            d = self.lesen()
            self.assertEqual((d["agenten"], d["_stand"]["quelle"]), (["TL", "CC1"], "stand"))
            stand.handlung()                                                  # die Seite hat etwas getan: jetzt sofort neu
            d = self.lesen()
            self.assertEqual((d["agenten"], d["_stand"]["quelle"]), (["TL", "CC1", "CC2"], "gerechnet"))

    def test_minute_gilt_bis_zur_naechsten_minute(self):
        self.lesen()
        with mock.patch.object(stand, "_minute", return_value="209912312359"):
            self.lesen()                                                      # A2156: der letzte Eintrag sofort, gerechnet im Hintergrund
            stand.hintergrund_warten()
        self.assertEqual((self.rechnungen["fest"], self.rechnungen["minute"]), (1, 2))

    def test_schalter_aus_rechnet_jedes_mal(self):
        with mock.patch.object(einstellungen, "wert", side_effect=lambda k: False if k == "stand" else einstellungen.laden()[k]):
            a, b = self.lesen(), self.lesen()
        self.assertEqual((a["_stand"]["quelle"], b["_stand"]["quelle"]), ("frisch", "frisch"))
        self.assertEqual(self.rechnungen["fest"], 2)

    def test_drei_leser_eine_rechnung(self):
        warte = threading.Event()
        stand.baustein("probe", "langsam")(lambda con, pid: warte.wait(5) and 1)
        aus = []
        faeden = [threading.Thread(target=lambda: aus.append(self.lesen())) for _ in range(3)]
        for f in faeden:
            f.start()
        time.sleep(0.3)
        warte.set()
        for f in faeden:
            f.join(10)
        self.assertEqual(len(aus), 3)
        self.assertEqual(self.rechnungen["fest"], 1)
        self.assertEqual(len({d["_stand"]["nr"] for d in aus}), 1)

    def test_leser_veraendert_den_stand_nicht(self):
        self.lesen()["agenten"].append("fremd")                               # die Online-Fassung filtert ihre Kopie
        self.assertEqual(self.lesen()["agenten"], ["TL", "CC1"])

    def test_fehler_wird_nicht_dauerhaft(self):
        kaputt = {"ja": True}

        def f(con, pid):
            if kaputt["ja"]:
                raise RuntimeError("Probe")
            return 1
        stand.baustein("probe", "wackelt")(f)
        self.assertEqual(self.lesen()["fehlt"], ["wackelt"])
        kaputt["ja"] = False
        kern.agent_neu(self.con, self.pid, "CC2")                             # nach der nächsten Änderung wieder da
        self.assertEqual(self.lesen()["wackelt"], 1)


class Abrufe(Grund):
    """Die echten Ansichten über HTTP: gleiche Antwort wie frisch, aus dem Stand höchstens drei Abfragen und keine Rechnung."""
    # Werte nur aus der Datenbank – die übrigen hängen an Uhr, Arbeitsspeicher oder Platte und dürfen um eine Sekunde abweichen
    NUR_DB = {"/api/start": ("fragen", "fragen_anzahl", "an_dich", "eingang", "zaehler", "planung_wartet", "stand", "fuer_dich",
                             "themen_fuer_dich", "bogen_nr", "halt", "ende", "aufgaben_zur_abnahme", "pruefpunkte"),   # A2719: zur_abnahme seit A2679 weg
              "/api/leitstand": ("zuletzt",),                                   # A2374: entscheidungen, lead_aufgaben entfallen
              "/api/leitstand_system": ("abschluss", "konzept", "fehlt")}

    def setUp(self):
        super().setUp()
        port = freier_port()
        self.srv = workbench.starten(port)
        self.addCleanup(self.srv.server_close)
        self.addCleanup(self.srv.shutdown)
        self.basis = f"http://127.0.0.1:{port}"

    def holen(self, weg):
        with urllib.request.urlopen(self.basis + weg, timeout=60) as r:
            return json.loads(r.read())

    def test_gleich_wie_frisch(self):
        for weg, frisch in (("/api/start", workbench.daten_start), ("/api/leitstand", workbench.daten_leitstand),
                            ("/api/leitstand_system", workbench.daten_leitstand_system)):
            with self.subTest(weg=weg):
                d = self.holen(weg)
                f = json.loads(json.dumps(frisch(self.con, self.pid)))
                self.assertEqual(set(d) - {"_stand"}, set(f))
                self.assertEqual(set(d["_stand"]), {"nr", "gerechnet_utc", "quelle"})
                for k in self.NUR_DB[weg]:
                    self.assertEqual(d[k], f[k], k)

    def test_aus_dem_stand_hoechstens_drei_abfragen(self):
        self.holen("/api/start")
        zaehler = {"n": 0}
        echt = db.verbinde

        def verbinde(*a, **k):
            con = echt(*a, **k)
            con.set_trace_callback(lambda s: zaehler.__setitem__("n", zaehler["n"] + (not s.lstrip().upper().startswith(("PRAGMA", "BEGIN", "ROLLBACK")))))
            return con
        with mock.patch.object(db, "verbinde", verbinde), mock.patch.object(workbench, "_start_rechnen", side_effect=AssertionError("gerechnet")):
            d = self.holen("/api/start")
        self.assertEqual(d["_stand"]["quelle"], "stand")
        self.assertLessEqual(zaehler["n"], 3)

    def test_schreiben_der_seite_zeigt_sofort(self):
        with mock.patch.dict(os.environ, {"AMW_STAND_RUHE_S": "60"}):
            vorher = self.holen("/api/start")
            stand.handlung()                                                  # wie nach jeder Schreib-Anfrage (do_POST)
            kern.agent_neu(self.con, self.pid, "CC2")
            nachher = self.holen("/api/start")
        self.assertNotIn("CC2", [a["kennung"] for a in vorher["agenten"]])
        self.assertIn("CC2", [a["kennung"] for a in nachher["agenten"]])


if __name__ == "__main__":
    unittest.main()
