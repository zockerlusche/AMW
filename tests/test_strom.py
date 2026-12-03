"""A2156 (D1834 v3 §5/§7): die Seite bekommt Änderungen geschickt (GET /api/strom, Server-Sent Events, amw/strom.py). Geprüft am
echten Dienst mit dem fertigen Stand: erst „hallo“, dann Pulse; nach einer Änderung eine Meldung für die Ansicht; ohne Änderung keine
Meldung und keine Rechnung; höchstens HOECHSTENS Verbindungen (darüber 204); Schalter seite_push aus oder Stand aus: 204; eine
abgerissene Verbindung räumt der Dienst beim nächsten Puls ab; trennen() beendet alle (die Seite verbindet von selbst neu)."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import http.client
import json
import os
import queue
import socket
import tempfile
import threading
import time
import unittest
from unittest import mock

from amw import db, einstellungen, kern, stand, strom, workbench
from tests.rundgang import freier_port


class Strom(unittest.TestCase):
    def setUp(self):
        self.ordner = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.ordner.cleanup)
        self.pfad = os.path.join(self.ordner.name, "amw.db")
        u = mock.patch.dict(os.environ, {"AMW_DB": self.pfad, "AMW_STAND_RUHE_S": "0", "AMW_STAND_WACHE": "an",
                                         "AMW_STROM_PULS_S": "0.4", "AMW_STROM_PRUEF_S": "0.1", "AMW_STROM": "an",
                                         "AMW_STROM_RUHE_S": "0", "AMW_STROM_RUHE_LEITSTAND_S": "0"})
        u.start()
        self.addCleanup(u.stop)
        self.con = db.anlegen(self.pfad)
        self.addCleanup(self.con.close)
        with db.schreiben(self.con):
            self.pid = db.einfuegen(self.con, "projekt", name="P", angelegt_utc=db.jetzt())
        kern.agent_neu(self.con, self.pid, "TL", rolle="lead")
        m = mock.patch.object(stand, "_minute", return_value="209901010000")    # keine neue Minute mitten im Test
        m.start()
        self.addCleanup(m.stop)
        stand.leeren()
        self.addCleanup(stand.leeren)
        self.port = freier_port()
        self.srv = workbench.starten(self.port)
        self.addCleanup(self.aufraeumen)

    def aufraeumen(self):
        strom.trennen()
        ende = time.time() + 5
        while strom.verbindungen() and time.time() < ende:
            time.sleep(0.05)
        self.srv.shutdown()
        self.srv.server_close()

    def oeffnen(self):
        """Verbindung zum Strom: (Status, Warteschlange der Ereignisse (art, daten), Verbindung); ein Faden liest mit."""
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)
        c.connect()
        self.sockel = c.sock                                                    # HTTP/1.0: getresponse gibt die Verbindung ab
        c.request("GET", "/api/strom?projekt=P")
        r = c.getresponse()
        aus: queue.Queue = queue.Queue()
        if r.status != 200:
            r.read()
            c.close()
            return r.status, aus, c

        def lesen():
            art = None
            try:
                for zeile in iter(r.fp.readline, b""):
                    z = zeile.decode("utf-8").rstrip("\n")
                    if z.startswith("event: "):
                        art = z[7:]
                    elif z.startswith("data: ") and art:
                        aus.put((art, json.loads(z[6:])))
                        art = None
            except (OSError, ValueError):
                pass
            aus.put(("ende", {}))
        threading.Thread(target=lesen, daemon=True).start()
        return r.status, aus, c

    def warten_auf(self, aus, art, grenze=5.0, ansicht=None):
        ende = time.time() + grenze
        while time.time() < ende:
            try:
                a, d = aus.get(timeout=max(0.01, ende - time.time()))
            except queue.Empty:
                break
            if a == art and (ansicht is None or ansicht in d.get("ansichten", [])):
                return d
        self.fail(f"kein Ereignis {art} {ansicht or ''} in {grenze} s")

    def test_hallo_dann_puls(self):
        status, aus, _ = self.oeffnen()
        self.assertEqual(status, 200)
        self.assertEqual(self.warten_auf(aus, "hallo")["projekt"], self.pid)
        self.warten_auf(aus, "puls", 2)
        self.assertEqual(strom.verbindungen(), 1)

    def test_aenderung_wird_gemeldet(self):
        _, aus, _ = self.oeffnen()
        self.warten_auf(aus, "hallo")
        time.sleep(0.5)                                                         # erste Runde: der Wächter merkt sich den Inhalt
        kern.agent_neu(self.con, self.pid, "CC1")
        d = self.warten_auf(aus, "stand", 5, ansicht="start")
        self.assertEqual(d["projekt"], self.pid)
        self.assertGreater(d["nr"], 0)

    def test_ohne_aenderung_keine_meldung_und_keine_rechnung(self):
        _, aus, _ = self.oeffnen()
        self.warten_auf(aus, "hallo")
        time.sleep(0.6)
        with mock.patch.object(workbench, "_start_rechnen", wraps=workbench._start_rechnen) as rechnen, \
                mock.patch.object(workbench, "daten_leitstand", wraps=workbench.daten_leitstand) as leitstand:
            time.sleep(1.5)                                                     # rund 15 Runden des Wächters, drei Pulse
            self.assertEqual((rechnen.call_count, leitstand.call_count), (0, 0))
        arten = []
        while not aus.empty():
            arten.append(aus.get()[0])
        self.assertNotIn("stand", arten)
        self.assertIn("puls", arten)

    def test_hoechstens_dann_204(self):
        with mock.patch.dict(os.environ, {"AMW_STROM_HOECHSTENS": "1"}):
            s1, aus, _ = self.oeffnen()
            self.warten_auf(aus, "hallo")
            s2, _, _ = self.oeffnen()
        self.assertEqual((s1, s2), (200, 204))

    def test_schalter_aus_204(self):
        for schluessel in ("seite_push", "stand"):
            with self.subTest(schalter=schluessel), mock.patch.object(
                    einstellungen, "wert", side_effect=lambda k, s=schluessel: False if k == s else einstellungen.laden()[k]):
                self.assertEqual(self.oeffnen()[0], 204)
        self.assertEqual(strom.verbindungen(), 0)

    def test_abriss_wird_abgeraeumt(self):
        _, aus, _ = self.oeffnen()
        self.warten_auf(aus, "hallo")
        self.assertEqual(strom.verbindungen(), 1)
        self.sockel.shutdown(socket.SHUT_RDWR)                                  # Tab zu, Netz weg
        self.sockel.close()
        ende = time.time() + 5
        while strom.verbindungen() and time.time() < ende:
            time.sleep(0.05)
        self.assertEqual(strom.verbindungen(), 0)

    def test_nur_puls_ist_keine_aenderung(self):
        gid = kern.agent_zeile(self.con, self.pid, "TL")["id"]
        with db.schreiben(self.con):
            sid = db.einfuegen(self.con, "sitzung", agent_id=gid, claude_sitzung="s1", gestartet_utc=db.jetzt(), letzter_puls_utc=db.jetzt())
        _, aus, _ = self.oeffnen()
        self.warten_auf(aus, "hallo")
        time.sleep(0.6)
        while not aus.empty():
            aus.get()
        for _ in range(3):                                                      # wie der Puls laufender Sitzungen (L5240)
            time.sleep(0.5)
            with db.schreiben(self.con):
                self.con.execute("UPDATE sitzung SET letzter_puls_utc = ? WHERE id = ?", (db.jetzt(), sid))
        time.sleep(1)
        arten = []
        while not aus.empty():
            arten.append(aus.get()[0])
        self.assertNotIn("stand", arten)

    def test_leitstand_nur_nach_echter_aenderung_von_start(self):
        gid = kern.agent_zeile(self.con, self.pid, "TL")["id"]
        with db.schreiben(self.con):
            sid = db.einfuegen(self.con, "sitzung", agent_id=gid, claude_sitzung="s1", gestartet_utc=db.jetzt(), letzter_puls_utc=db.jetzt())
        with mock.patch.dict(os.environ, {"AMW_STROM_RUHE_LEITSTAND_S": "600"}):
            _, aus, _ = self.oeffnen()
            self.warten_auf(aus, "hallo")
            time.sleep(0.6)
            with mock.patch.object(workbench, "daten_leitstand", wraps=workbench.daten_leitstand) as leitstand:
                with db.schreiben(self.con):
                    self.con.execute("UPDATE sitzung SET letzter_puls_utc = ? WHERE id = ?", (db.jetzt(), sid))
                time.sleep(1)
                self.assertEqual(leitstand.call_count, 0)                       # nur ein Puls: der Leitstand wartet seine 60 s
                while not aus.empty():                                          # was die ersten Runden schon gemeldet haben
                    aus.get()
                kern.agent_neu(self.con, self.pid, "CC1")                       # „start“ ändert sich wirklich
                d = self.warten_auf(aus, "stand", 5, ansicht="start")
                ende = time.time() + 5
                while leitstand.call_count < 1 and time.time() < ende:          # … dann gleich auch der Leitstand
                    time.sleep(0.05)
            self.assertGreaterEqual(leitstand.call_count, 1)
            self.assertIn("start", d["ansichten"])

    def test_merkmal_ohne_fluechtiges(self):
        a = {"jetzt": [{"nummer": "A1", "seit_utc": "x", "anteil": 0.1}], "als_naechstes": [{"nummer": "A2", "start_utc": "x"}]}
        b = {"jetzt": [{"nummer": "A1", "seit_utc": "y", "anteil": 0.2}], "als_naechstes": [{"nummer": "A2", "start_utc": "y"}]}
        self.assertEqual(strom.merkmal("leitstand", a), strom.merkmal("leitstand", b))
        b["jetzt"][0]["nummer"] = "A3"
        self.assertNotEqual(strom.merkmal("leitstand", a), strom.merkmal("leitstand", b))
        self.assertEqual(strom.merkmal("start", {"rechner": {"frei_gb": 1}, "agenten": [{"kennung": "TL", "letzter_puls_utc": "x"}]}),
                         strom.merkmal("start", {"rechner": {"frei_gb": 2}, "agenten": [{"kennung": "TL", "letzter_puls_utc": "y"}]}))

    def ereignis(self, aid, platz="p1"):
        with db.schreiben(self.con):
            return db.einfuegen(self.con, "plan_ereignis", projekt_id=self.pid, zeit_utc=db.jetzt(), von="AMW", art="headless_start",
                                aufgabe_id=aid, text=json.dumps({"platz": platz}))

    def test_herzschlag_zeile_kommt_sofort(self):
        aid = kern.aufgabe_neu(self.con, self.pid, "TL", "Paket")
        _, aus, _ = self.oeffnen()
        self.warten_auf(aus, "hallo")
        time.sleep(0.5)                                                         # erste Runde merkt sich die Stelle
        self.ereignis(aid)
        d = self.warten_auf(aus, "herzschlag", 5)
        self.assertEqual(d["projekt"], self.pid)
        self.assertEqual((d["zeile"]["gruppe"], d["zeile"]["art"], d["zeile"]["w"]), ("pruefen", "headless_start", {"a": f"A{aid}", "platz": "p1"}))
        self.assertEqual(set(d["zeile"]), {"zeit", "gruppe", "art", "w", "bezug", "schritt"})   # wie die Zeilen der AMW-Karte

    def test_aufsicht_start_und_ende_mit_taten(self):
        aid = kern.aufgabe_neu(self.con, self.pid, "TL", "Paket")
        _, aus, _ = self.oeffnen()
        self.warten_auf(aus, "hallo")
        time.sleep(0.5)
        strom.aufsicht_start(self.con)
        a = self.warten_auf(aus, "aufsicht_start", 3)
        self.ereignis(aid)                                                      # eine Tat in der Runde
        strom.aufsicht_ende(self.con)
        e = self.warten_auf(aus, "aufsicht_ende", 3)
        self.assertEqual(a["nr"], e["nr"])
        self.assertGreater(a["takt_s"], 0)
        self.assertEqual(e["taten"], {str(self.pid): 1})
        self.assertGreaterEqual(e["dauer_ms"], 0)
        self.warten_auf(aus, "herzschlag", 3)

    def test_aufsicht_ohne_zuhoerer_ohne_abfrage(self):
        con = mock.Mock()
        strom.aufsicht_start(con)
        strom.aufsicht_ende(con)
        con.execute.assert_not_called()

    def test_trennen_beendet_den_strom(self):
        _, aus, _ = self.oeffnen()
        self.warten_auf(aus, "hallo")
        strom.trennen()
        self.warten_auf(aus, "ende", 3)


class Minute(unittest.TestCase):
    """Hinweis aus P1165: ist nur die Minute neu, bekommt der Leser sofort den letzten Eintrag; gerechnet wird im Hintergrund."""

    def setUp(self):
        self.ordner = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.ordner.cleanup)
        pfad = os.path.join(self.ordner.name, "amw.db")
        u = mock.patch.dict(os.environ, {"AMW_DB": pfad, "AMW_STAND_RUHE_S": "0", "AMW_STAND_WACHE": "an"})
        u.start()
        self.addCleanup(u.stop)
        self.con = db.anlegen(pfad)
        self.addCleanup(self.con.close)
        with db.schreiben(self.con):
            self.pid = db.einfuegen(self.con, "projekt", name="P", angelegt_utc=db.jetzt())
        b = mock.patch.dict(stand.BAUSTEINE, {}, clear=True)
        b.start()
        self.addCleanup(b.stop)
        stand.leeren()
        self.addCleanup(stand.leeren)
        self.addCleanup(stand.hintergrund_warten)
        self.n = 0

        def langsam(con, pid):
            self.n += 1
            time.sleep(0.8 if self.n > 1 else 0)
            return self.n
        stand.baustein("probe", "uhr", zeit="minute")(langsam)

    def test_neue_minute_sofort_der_letzte_eintrag(self):
        with mock.patch.object(stand, "_minute", return_value="209901010000"):
            self.assertEqual(stand.lesen(self.con, self.pid, "probe")["uhr"], 1)
        with mock.patch.object(stand, "_minute", return_value="209901010001"):
            t0 = time.time()
            d = stand.lesen(self.con, self.pid, "probe")
            self.assertLess(time.time() - t0, 0.5)                              # wartet nicht auf die Rechnung (0,8 s)
            self.assertEqual((d["uhr"], d["_stand"]["quelle"]), (1, "stand"))
            stand.hintergrund_warten()
            self.assertEqual(stand.lesen(self.con, self.pid, "probe")["uhr"], 2)   # danach der neue Eintrag
        self.assertEqual(self.n, 2)

    def test_auffrischen_rechnet_selbst(self):
        with mock.patch.object(stand, "_minute", return_value="209901010000"):
            a = stand.auffrischen(self.pid, "probe")
        with mock.patch.object(stand, "_minute", return_value="209901010001"):
            b = stand.auffrischen(self.pid, "probe")                            # der Wächter wartet auf die Rechnung
        assert a is not None and b is not None                                   # Stand an
        (nr1, m1), (nr2, m2) = a, b
        self.assertEqual(self.n, 2)
        self.assertGreater(nr2, nr1)
        self.assertNotEqual(m1, m2)


if __name__ == "__main__":
    unittest.main()
