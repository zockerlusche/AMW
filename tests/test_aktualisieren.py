"""Seiten aktualisieren sich (Fehler 06.11.: Frage beantwortet → Liste blieb, nur der Zähler im Menü stimmte).

- Schnittstelle: /api/start bringt je Sicht einen Stempel; er ändert sich, wenn sich ihre Daten ändern – auch von außen –,
  und nicht durch Lebenszeichen der Agenten.
- Seite (Edge ohne Fenster über das DevTools-Protokoll, nur wenn Edge da ist): nach der Antwort ist die Frage sofort weg;
  eine neue Frage von außen erscheint ohne Klick; eine ungespeicherte Eingabe bleibt, stattdessen „Neuer Stand“.
"""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import io
import base64
import json
import os
import shutil
import socket
import struct
import subprocess
import tempfile
import time
import unittest
import urllib.request

from amw import db, kern, wissen, workbench

EDGE = next((p for p in (shutil.which("msedge"), r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
                         r"C:\Program Files\Microsoft\Edge\Application\msedge.exe") if p and os.path.exists(p)), None)


# Unter Last (andere Rechen-Läufe auf demselben PC) braucht die Seite ein Vielfaches – die Grenzen sind Obergrenzen, der
# Test geht weiter, sobald die Bedingung stimmt. AMW_TEST_ZEIT=1 stellt die knappen Grenzen her.
ZEIT = float(os.environ.get("AMW_TEST_ZEIT", "4"))


# A2593: während eines stillen Neubaus (A2217/A2355/A2519) steht die unsichtbare Kopie (main[aria-hidden]) mit im Dokument – eine
# Bedingung über document.querySelector… sähe beide Fassungen zugleich (L6406: zwei Schritte „offen“). Sie gilt erst ohne Kopie.
OHNE_KOPIE = "!document.querySelector('main[aria-hidden]')"


def warte_auf(test, bedingung, sekunden):
    grenze = sekunden * ZEIT
    ende = time.time() + grenze
    while time.time() < ende:
        try:
            if test.tab.js(f"{OHNE_KOPIE} && !!({bedingung})"):
                return
        except (AssertionError, TimeoutError):            # A2411: keine Antwort in der Socket-Frist (Browser unter Last) = noch nicht;
            pass                                          # die späte Antwort verwirft senden() an ihrer id
        time.sleep(0.15)
    test.fail(f"nach {grenze:.0f} s nicht erfüllt: {bedingung}\nSeite: {seitenzustand(test)}")


# A2016: Was die Seite zeigte, als eine Bedingung nicht kam – damit ein Ausreißer unter Last eine Ursache hat statt nur „32 s“.
ZUSTAND = ("(() => { try { const i = document.querySelector('#inhalt') || document.body;"
           " return JSON.stringify({adresse: location.href, geladen: document.readyState, zeige: typeof zeige,"
           " offen: typeof laden === 'object' ? laden.offen : null, text: i ? i.innerText.replace(/\\s+/g, ' ').slice(0, 300) : null,"
           " fehler: (window.__rundgang || []).slice(-5), api: performance.getEntriesByType('resource')"   # fertige Abrufe: Weg, ms,
           ".filter(e => e.name.includes('/api/')).slice(-8).map(e => [e.name.split('/api/')[1].slice(0, 40),"   # Status – ein
           " Math.round(e.duration), e.responseStatus])}); } catch (e) { return 'Zustand nicht lesbar: ' + e; } })()")   # hängender fehlt


def seitenzustand(test):
    try:
        z = test.tab.js(ZUSTAND)                     # liest dabei auch die Netz-Ereignisse bis jetzt
        s = getattr(test, "server_zeiten", None)
        server = "" if s is None else (f" · Server: langsam (Weg, s) {s['langsam']}, läuft gerade"
                                       f" {[(w, round(time.time() - t0, 1)) for (_, w), t0 in list(s['laeuft'].items())]}")
        return (f"{z} · Netzfehler des Browsers: {test.tab.netzfehler} · im Browser nicht abgeschlossen (Weg, s; auch: Antwort von"
                f" der Seite nicht gelesen): {test.tab.offen()}{server}")
    except Exception as e:                       # Verbindung zum Browser weg – auch das ist ein Befund
        return f"Browser nicht erreichbar: {type(e).__name__}: {e}"


# A3001: ein frisches Profil meldet sich sonst still mit dem Windows-Konto an (Konto-Broker); viele Starts in kurzer Zeit bringen
# das Windows-Fenster „zu viele Anfragen“ (0x80860010). Gemessen (L9373, je zwei frische Profile): ohne Schalter, mit --inprivate,
# --disable-sync oder --no-default-browser-check trägt das Profil danach das Windows-Konto (Preferences account_info); nur mit
# msImplicitSignin aus bleibt es ohne Konto. Darum nur dieser Schalter.
OHNE_ANMELDUNG = ["--disable-features=msImplicitSignin"]


def edge_befehl(profil, port=None, zusatz=()):
    """Der Befehl für Edge in Tests (A3001: die einzige Stelle): ohne Fenster, ohne Anmeldung, mit eigenem Profil."""
    return [EDGE or "msedge", "--headless=new", "--disable-gpu", "--no-first-run", *OHNE_ANMELDUNG, *zusatz,
            *([f"--remote-debugging-port={port}"] if port else []), f"--user-data-dir={profil}", "about:blank"]


def edge_starten(profil, port=None, zusatz=()):
    """Edge für einen Test starten – alle Tests nutzen diese Stelle (Quelltext-Test test_edge_start)."""
    return subprocess.Popen(edge_befehl(profil, port, zusatz), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def edge_beenden(prozess):
    """Den Test-Browser mit allen Kindprozessen beenden – sonst halten sie Dateien im Temp-Ordner des Tests fest."""
    if os.name == "nt":
        subprocess.run(["taskkill", "/PID", str(prozess.pid), "/T", "/F"], capture_output=True)
    else:
        prozess.terminate()
    try:
        prozess.wait(10)
    except subprocess.TimeoutExpired:
        prozess.kill()


class Wiederholt:
    """Reißt die Verbindung zum Test-Browser ab (unter Last stirbt er gelegentlich), wird der Test einmal neu aufgesetzt.
    Eine nicht erfüllte Bedingung ist kein Verbindungsfehler und bleibt ein Fehler."""

    def _callTestMethod(self, method):
        try:
            method()
        except OSError:                              # ConnectionResetError, Zeitüberschreitung am Socket …
            self.tearDown()
            self.setUp()
            method()


def freier_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Grund(unittest.TestCase):
    def setUp(self):
        self.ordner = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)   # ein noch offener Rest des Test-Browsers ist kein Testfehler
        self.alt_db = os.environ.get("AMW_DB")
        os.environ["AMW_DB"] = os.path.join(self.ordner.name, "amw.db")
        self.con = db.anlegen()
        with db.schreiben(self.con):
            self.pid = db.einfuegen(self.con, "projekt", name="P", angelegt_utc=db.jetzt())
        kern.agent_neu(self.con, self.pid, "TL", rolle="lead")
        self.fid = kern.frage_neu(self.con, self.pid, "TL", "entwickler", "Erste Frage?", [("A", "ja"), ("B", "nein")], "A",
                                  "weil", geprueft="keine Treffer")

    def tearDown(self):
        self.con.close()
        if self.alt_db is None:
            os.environ.pop("AMW_DB", None)
        else:
            os.environ["AMW_DB"] = self.alt_db
        self.ordner.cleanup()

    def frage(self, kurz):
        return kern.frage_neu(self.con, self.pid, "TL", "entwickler", kurz, [("A", "ja"), ("B", "nein")], "A", "weil",
                              geprueft="keine Treffer")


class Stempel(Grund):
    def stand(self):
        return workbench.daten_start(self.con, self.pid)["stand"]

    def test_jede_sicht_hat_einen_stempel_und_die_seite_kennt_sie(self):
        html = io.StringIO(workbench.seite()).read()
        for s in workbench.STAND_SICHTEN:
            self.assertIn(f" {s}: sicht", html)                 # Sicht gibt es in zeige()
        self.assertEqual(set(self.stand()), set(workbench.STAND_SICHTEN))

    def test_antwort_und_aenderung_von_aussen_aendern_den_stempel(self):
        vorher = self.stand()
        time.sleep(1.05)                                     # Stempel auf die Sekunde: eine Sekunde weiter
        kern.frage_antworten(self.con, self.pid, self.fid, "option", "A", "workbench")
        nachher = self.stand()
        self.assertNotEqual(vorher["fragen"], nachher["fragen"])
        self.assertEqual(vorher["wissen"], nachher["wissen"])
        self.frage("Von außen?")                             # ein Agent stellt eine Frage
        self.assertNotEqual(nachher["fragen"], self.stand()["fragen"])
        b = wissen.beschluss_neu(self.con, self.pid, "TL", "Neu", "Regel", "Entwickler")
        self.assertTrue(b)
        self.assertNotEqual(nachher["wissen"], self.stand()["wissen"])

    def test_lebenszeichen_aendert_keine_sicht(self):
        vorher = self.stand()
        time.sleep(1.05)
        aid = self.con.execute("SELECT id FROM agent WHERE kennung = 'TL'").fetchone()[0]
        with db.schreiben(self.con):                         # Sitzung + Puls, wie der Hook sie schreibt
            sid = db.einfuegen(self.con, "sitzung", agent_id=aid, gestartet_utc=db.jetzt(), zustand="aktiv")
            self.con.execute("UPDATE sitzung SET letzter_puls_utc = ? WHERE id = ?", (db.jetzt(), sid))
        self.assertEqual(vorher, self.stand())


class _Tab:
    """Minimaler DevTools-Client (nur stdlib)."""
    def __init__(self, url):
        host, rest = url[len("ws://"):].split("/", 1)
        h, p = host.split(":")
        self.s = socket.create_connection((h, int(p)), timeout=20)
        key = base64.b64encode(os.urandom(16)).decode()
        self.s.sendall((f"GET /{rest} HTTP/1.1\r\nHost: {host}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                        f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n").encode())
        puffer = b""
        while b"\r\n\r\n" not in puffer:
            puffer += self.s.recv(4096)
        self.rest, self.n = puffer.split(b"\r\n\r\n", 1)[1], 0
        self.anfragen, self.netzfehler = {}, []      # A2016: mit Network.enable – gescheiterte Abrufe samt Fehlercode des Browsers
        self.unterwegs = {}                          # A2016: abgeschickt, noch nicht abgeschlossen

    def _rahmen(self):
        """Inhalt des nächsten ganzen Rahmens. A2411: erst entnehmen, wenn er vollständig im Puffer liegt – eine Zeitüberschreitung
        mitten im Rahmen (Browser unter Last) ließ sonst den schon gelesenen Kopf verloren gehen."""
        while True:
            r = self.rest
            if len(r) >= 2:
                laenge = r[1] & 0x7F
                kopf = 4 if laenge == 126 else 10 if laenge == 127 else 2
                if len(r) >= kopf:
                    if kopf == 4:
                        laenge = struct.unpack(">H", r[2:4])[0]
                    elif kopf == 10:
                        laenge = struct.unpack(">Q", r[2:10])[0]
                    if len(r) >= kopf + laenge:
                        self.rest = r[kopf + laenge:]
                        return r[kopf:kopf + laenge]
            neu = self.s.recv(1 << 20)                    # TimeoutError: der Puffer bleibt, wie er war
            if not neu:
                raise ConnectionError("DevTools-Verbindung geschlossen")
            self.rest += neu

    def senden(self, methode, **params):
        self.n += 1
        daten = json.dumps({"id": self.n, "method": methode, "params": params}).encode()
        kopf, laenge = bytearray([0x81]), len(daten)
        if laenge < 126:
            kopf.append(0x80 | laenge)
        elif laenge < 65536:
            kopf.append(0x80 | 126)
            kopf += struct.pack(">H", laenge)
        else:
            kopf.append(0x80 | 127)
            kopf += struct.pack(">Q", laenge)
        maske = os.urandom(4)
        self.s.sendall(bytes(kopf) + maske + bytes(b ^ maske[i % 4] for i, b in enumerate(daten)))
        while True:
            m = json.loads(self._rahmen())
            self._ereignis(m)
            if m.get("id") == self.n:
                return m.get("result", m)

    def _ereignis(self, m):
        art, p = m.get("method"), m.get("params") or {}
        if art == "Network.requestWillBeSent" and "/api/" in p.get("request", {}).get("url", ""):
            self.anfragen[p["requestId"]] = p["request"]["url"].split("/api/", 1)[1][:40]
            self.unterwegs[p["requestId"]] = (self.anfragen[p["requestId"]], p.get("wallTime") or time.time())
        elif art == "Network.loadingFailed" and p.get("requestId") in self.anfragen:
            self.netzfehler = (self.netzfehler + [(self.anfragen[p["requestId"]], p.get("errorText"), p.get("canceled"))])[-8:]
        if art in ("Network.loadingFinished", "Network.loadingFailed"):
            self.unterwegs.pop(p.get("requestId"), None)

    def offen(self):
        """A2016: API-Abrufe, die der Browser abgeschickt, aber noch nicht abgeschlossen hat – mit Alter in Sekunden."""
        return [(weg, round(time.time() - seit, 1)) for weg, seit in self.unterwegs.values()]

    def js(self, ausdruck):
        r = self.senden("Runtime.evaluate", expression=ausdruck, returnByValue=True, awaitPromise=True)
        if "exceptionDetails" in r:
            raise AssertionError(r["exceptionDetails"])
        return r["result"].get("value")


@unittest.skipUnless(EDGE, "Edge nicht installiert")
class Seite(Wiederholt, Grund):
    def setUp(self):
        super().setUp()
        self.port = freier_port()
        self.srv = workbench.starten(self.port)
        dt = freier_port()
        self.edge = edge_starten(os.path.join(self.ordner.name, 'edge'), dt)
        self.addCleanup(edge_beenden, self.edge)        # auch wenn setUp danach scheitert (Edge meldet sich nicht):
                                                         # sonst bleibt der Browser ohne Eltern liegen (13.11.: 8 Stück)
        ziel = None
        for _ in range(150):
            try:
                ziel = next(z for z in json.load(urllib.request.urlopen(f"http://127.0.0.1:{dt}/json", timeout=2))
                            if z["type"] == "page")
                break
            except Exception:
                time.sleep(0.2)
        self.assertIsNotNone(ziel, "Edge meldet sich nicht")
        self.tab = _Tab(ziel["webSocketDebuggerUrl"])
        self.tab.senden("Page.navigate", url=f"http://127.0.0.1:{self.port}/#fragen")    # A2113: führt zu „Für dich“ im Leitstand
        self.warten("document.querySelector('#fuer-dich .fd-zeile[data-art=frage]')")
        self.tab.js("document.querySelector('#fuer-dich .fd-zeile[data-art=frage]').click()")    # aufklappen – dort wird beantwortet
        self.warten("document.querySelectorAll('.karte.frage').length === 1")

    def tearDown(self):
        try:
            self.tab.s.close()
        except Exception:
            pass
        edge_beenden(self.edge)
        self.srv.shutdown()
        self.srv.server_close()
        super().tearDown()

    def warten(self, bedingung, sekunden=8):
        warte_auf(self, bedingung, sekunden)

    def takt(self):
        """Ein Takt des 15-s-Intervalls, sofort (Kopf laden, dann Stempel prüfen)."""
        self.tab.js("kopfAktualisieren().then(() => standPruefen())")

    def test_antwort_nimmt_die_frage_sofort_aus_der_liste(self):
        self.tab.js("document.querySelector('.karte.frage .option.empfohlen').click()")
        self.warten("document.querySelectorAll('.karte.frage').length === 0", 3)
        self.tab.js("zeige('fuerdich', true)")                                      # nächster Takt: die Zeile ist weg
        self.warten("!document.querySelector('#fuer-dich .fd-zeile[data-art=frage]')", 4)
        self.assertEqual(self.con.execute("SELECT status FROM frage WHERE id = ?", (self.fid,)).fetchone()[0], "beantwortet")

    def test_neue_frage_von_aussen_erscheint_ohne_klick(self):
        time.sleep(1.05)
        self.frage("Zweite Frage von außen?")
        self.tab.js("zeige('fuerdich', true)")                                      # A2113: der Leitstand lädt im Takt (16-einstellungen)
        self.warten("document.querySelectorAll('#fuer-dich .fd-zeile[data-art=frage]').length === 2")
        self.assertEqual(self.tab.js("document.querySelectorAll('.karte.frage').length"), 1)    # die aufgeklappte bleibt offen
        self.assertIsNone(self.tab.js("document.getElementById('neuer-stand')"))

    def test_ungespeicherte_eingabe_bleibt(self):
        takt = "stoerfrei() ? zeige('fuerdich', true) : kopfAktualisieren()"          # genau der Takt des Leitstands (16-einstellungen)
        self.tab.js("document.querySelector('.karte.frage textarea').value = 'halb geschrieben'")
        time.sleep(1.05)
        self.frage("Dritte Frage?")
        self.tab.js(takt)
        self.warten("document.querySelector('nav [data-zahl=fuer_dich]').textContent === '2'")   # A2113: die Zahl am Leitstand zählt sie schon
        self.assertEqual(self.tab.js("document.querySelector('.karte.frage textarea').value"), "halb geschrieben")
        self.assertEqual(self.tab.js("document.querySelectorAll('#fuer-dich .fd-zeile[data-art=frage]').length"), 1)   # nicht neu gezeichnet
        self.tab.js("document.querySelector('.karte.frage textarea').value = ''")
        self.tab.js(takt)
        self.warten("document.querySelectorAll('#fuer-dich .fd-zeile[data-art=frage]').length === 2")


class Kanal(unittest.TestCase):
    """A2411 (L5456, test_leitstand_zucken, test_a2018_menue, test_seitenwechsel, test_leitstand_scroll): Unter Last antwortete
    der Browser auf ein einzelnes Runtime.evaluate nicht in der Socket-Frist – der Test brach mit TimeoutError ab, obwohl die
    Wartezeit von warte_auf noch lief. Eine Zeitüberschreitung heißt dort „noch nicht“; ein halb gelesener Rahmen geht dabei
    nicht verloren, die späte Antwort wird an ihrer id erkannt und verworfen."""

    @staticmethod
    def rahmen(i, wert):
        d = json.dumps({"id": i, "result": {"result": {"value": wert}}}).encode()
        return bytes([0x81, len(d)]) + d

    def kanal(self):
        a, b = socket.socketpair()
        self.addCleanup(a.close)
        self.addCleanup(b.close)
        a.settimeout(0.3)
        tab = _Tab.__new__(_Tab)                          # ohne Browser: nur der Lese-Teil
        tab.s, tab.rest, tab.n, tab.anfragen, tab.netzfehler, tab.unterwegs = a, b"", 0, {}, [], {}
        return tab, b

    def test_halber_rahmen_bei_zeitueberschreitung_geht_nicht_verloren(self):
        tab, gegen = self.kanal()
        with self.assertRaises(TimeoutError):
            tab.js("1")                                   # Anfrage 1: keine Antwort in der Frist
        zwei = self.rahmen(2, "zwei")
        gegen.sendall(self.rahmen(1, "eins, zu spät") + zwei[:2])   # die späte Antwort auf 1, von 2 nur der Kopf
        with self.assertRaises(TimeoutError):
            tab.js("2")
        gegen.sendall(zwei[2:] + self.rahmen(3, "drei"))
        self.assertEqual(tab.js("3"), "drei")

    def test_zeitueberschreitung_in_warte_auf_heisst_noch_nicht(self):
        class Tab:
            n = 0

            def js(self, _):
                self.n += 1
                if self.n == 1:
                    raise TimeoutError("timed out")       # wie socket.recv unter Last
                return True
        self.tab = Tab()
        warte_auf(self, "true", 2)
        self.assertEqual(self.tab.n, 2)


if __name__ == "__main__":
    unittest.main()
