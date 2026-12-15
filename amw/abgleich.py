"""Stufe 2: Abgleich mit dem Online-Speicher (Turso) – Schaufenster + Briefkasten (→ doc/online.md).

Schaufenster: Der PC berechnet die Ansichten der Workbench (dieselben wie lokal) und legt sie als fertiges JSON in
`ansicht` ab, nur wenn sich etwas geändert hat. Die Seite im Netz zeigt nur diese Ansichten – sie sieht keine
Tabellen, und der PC ist aus dem Netz nicht erreichbar.
Briefkasten: Was der Entwickler online tut (Antwort, Nachricht, Halt, Weiter), schreibt die Seite als Zeile in
`eingang`. Der PC holt neue Zeilen ab, führt sie über denselben Weg wie die lokale Seite aus (aktionen.py) und
trägt das Ergebnis zurück. Jede Zeile wirkt höchstens einmal (lokale Liste `netz_eingang`).

Dokumente (Stufe D2, → doc/plan-dokumente.md): Liste, Details und Texte gehen als Ansichten mit. Dateien nur, wenn ein
Dokument „auch online“ steht: der PC legt sie in Teilen in `datei_teil` und meldet sie in `datei` an, die Seite holt sie
beim nächsten Aufruf auf den Webspace (außerhalb des Deploy-Ordners) und löscht die Teile. Steht ein Dokument nicht mehr
online, nimmt der PC die Zeile aus `datei` – die Seite löscht ihre Kopie dann selbst. Der PC braucht dafür weder die Adresse
der Seite noch einen eigenen Schlüssel.

Mehrere Projekte, auch auf mehreren Rechnern (→ doc/plan-projektwahl.md): Jede Ansicht liegt unter „<Kennung>:<Weg>“
(Kennung = projekt.uid), Befehle vom Handy tragen die Kennung, das Verzeichnis `projekt` listet alle Projekte mit ihrem
Rechner. Ein Rechner schreibt und löscht nur Daten seiner eigenen Projekte; Dateien gehören über `datei_projekt` zu
Projekten und verschwinden erst, wenn keines sie mehr nennt.

Zugang: %LOCALAPPDATA%\\amw\\turso.json {"url", "token", "abgleich": true}. Ohne "abgleich": true bleibt alles aus.
Der Schlüssel wird nie ausgegeben oder protokolliert.
"""
import base64
import datetime
import hashlib
import json
import logging
import os
import re
import sqlite3
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import zlib

from . import aktionen, anfragezeit, db, einmal, kern, verlauf, workbench

log = logging.getLogger("amw.abgleich")

GESPRAECH_S = 600    # Gespräch eines Agenten online: nur auf Wunsch der Seite, so lange nach dem letzten Abruf
HOCH_S = 30          # Ansichten höchstens so oft hochladen (nur bei Änderung)
PULS_S = 300         # spätestens dann Start/Betrieb neu (zeigt online: „PC zuletzt gesehen“)
FEHLER_RUNDEN = 3    # A2001: so viele Runden in Folge derselbe Fehler einer Ansicht → einmal Meldung an den Lead
EINGANG_S = 15       # Briefkasten so oft leeren
TEIL = 256 * 1024    # Datei-Teil in Bytes (Base64 ~350 KB je Zeile)
TEILE_JE_ANFRAGE = 4             # ~1,4 MB je Anfrage an den Speicher
DATEIEN_JE_SCHRITT = 8 << 20     # so viel höchstens je Durchgang hochladen, der Rest beim nächsten
TEXT_MAX = 400_000   # Zeichen je Text-Version online (sehr lange Texte gekürzt, vollständig am PC)
HOCH_ALT_S = 86400   # Uploads vom Handy, die nie fertig wurden, nach einem Tag aus dem Speicher

SCHEMA = [
    "CREATE TABLE IF NOT EXISTS ansicht (weg TEXT PRIMARY KEY, inhalt TEXT NOT NULL, pruef TEXT NOT NULL,"
    " stand_utc TEXT NOT NULL)",
    "CREATE TABLE IF NOT EXISTS eingang (id INTEGER PRIMARY KEY, zeit_utc TEXT NOT NULL, weg TEXT NOT NULL,"
    " daten TEXT NOT NULL, ip TEXT, status TEXT NOT NULL DEFAULT 'neu', ergebnis TEXT, erledigt_utc TEXT)",
    "CREATE INDEX IF NOT EXISTS eingang_neu ON eingang (status, id)",
    "CREATE TABLE IF NOT EXISTS versuch (id INTEGER PRIMARY KEY, zeit_utc TEXT NOT NULL, ip TEXT, ok INTEGER NOT NULL)",
    "CREATE INDEX IF NOT EXISTS versuch_zeit ON versuch (zeit_utc)",
    "CREATE TABLE IF NOT EXISTS zustand (schluessel TEXT PRIMARY KEY, wert TEXT)",
    "CREATE TABLE IF NOT EXISTS datei (sha TEXT PRIMARY KEY, endung TEXT NOT NULL, groesse INTEGER NOT NULL,"
    " teile INTEGER NOT NULL, status TEXT NOT NULL, zeit_utc TEXT NOT NULL)",
    "CREATE TABLE IF NOT EXISTS datei_teil (sha TEXT NOT NULL, nr INTEGER NOT NULL, inhalt TEXT NOT NULL,"
    " PRIMARY KEY (sha, nr))",
    "CREATE TABLE IF NOT EXISTS hoch (id TEXT PRIMARY KEY, name TEXT NOT NULL, endung TEXT NOT NULL, groesse INTEGER NOT NULL,"
    " sha TEXT NOT NULL, teile INTEGER NOT NULL, zeit_utc TEXT NOT NULL)",
    "CREATE TABLE IF NOT EXISTS hoch_teil (id TEXT NOT NULL, nr INTEGER NOT NULL, inhalt TEXT NOT NULL, PRIMARY KEY (id, nr))",
    "CREATE TABLE IF NOT EXISTS projekt (uid TEXT PRIMARY KEY, name TEXT NOT NULL, farbe TEXT, rechner TEXT, gesehen_utc TEXT NOT NULL,"
    " fragen INTEGER NOT NULL DEFAULT 0, agenten INTEGER NOT NULL DEFAULT 0, halt INTEGER NOT NULL DEFAULT 0)",
    "CREATE TABLE IF NOT EXISTS datei_projekt (sha TEXT NOT NULL, projekt TEXT NOT NULL, PRIMARY KEY (sha, projekt))",
    "CREATE TABLE IF NOT EXISTS benutzer (name TEXT PRIMARY KEY, anzeige TEXT, email TEXT, rolle TEXT, gesperrt INTEGER NOT NULL DEFAULT 0,"
    " projekte TEXT NOT NULL DEFAULT '[]', passwort_hash TEXT, totp_geheim TEXT, totp_letzt INTEGER NOT NULL DEFAULT 0,"
    " code_hash TEXT, code_bis TEXT, sitzung_nr INTEGER NOT NULL DEFAULT 0, eingerichtet_utc TEXT, angemeldet_utc TEXT, stand_utc TEXT,"
    " sso_kennung TEXT)",
]
# Spalten, die es in älteren Online-Speichern noch nicht gibt (web/inc/lib.php rüstet dieselben nach)
NACHRUESTEN = [("eingang", "projekt", "ALTER TABLE eingang ADD COLUMN projekt TEXT"),
               # Benutzer (1.65): 1.63/1.64 legen die Tabelle schon an, noch ohne Freischalt-Code und Sitzungszähler
               ("benutzer", "totp_letzt", "ALTER TABLE benutzer ADD COLUMN totp_letzt INTEGER NOT NULL DEFAULT 0"),
               ("benutzer", "code_hash", "ALTER TABLE benutzer ADD COLUMN code_hash TEXT"),
               ("benutzer", "code_bis", "ALTER TABLE benutzer ADD COLUMN code_bis TEXT"),
               ("benutzer", "sitzung_nr", "ALTER TABLE benutzer ADD COLUMN sitzung_nr INTEGER NOT NULL DEFAULT 0"),
               ("benutzer", "eingerichtet_utc", "ALTER TABLE benutzer ADD COLUMN eingerichtet_utc TEXT"),
               ("benutzer", "angemeldet_utc", "ALTER TABLE benutzer ADD COLUMN angemeldet_utc TEXT"),
               # Firmen-Anmeldung (R2): an welches Firmenkonto (Aussteller|sub) der Benutzer beim ersten Mal gebunden wurde
               ("benutzer", "sso_kennung", "ALTER TABLE benutzer ADD COLUMN sso_kennung TEXT")]


def nachruesten(sp):
    """Fehlende Spalten älterer Online-Speicher ergänzen (je Spalte geprüft, darum beliebig oft aufrufbar)."""
    for tabelle, spalte, sql in NACHRUESTEN:
        # int(): Turso liefert Zahlen als Text – „0“ wäre sonst wahr (06.11.)
        if not int(sp.ausfuehren([(f"SELECT count(*) FROM pragma_table_info('{tabelle}') WHERE name = ?", [spalte])])[0][0][0]):
            sp.ausfuehren([(sql, [])])
VERZEICHNIS = {"projekte": [], "stand": 0.0}   # zuletzt gelesenes Verzeichnis (für die Projekt-Auswahl am PC)
SICHTEN = ("offen", "geparkt", "pool", "erledigt")

# Online-Seite (web/inc/lib.php liest dieselben Werte mit denselben Grenzen)
WEB_EINSTELLUNGEN = {"leerlauf_min": (30, 5, 240), "hoechstens_h": (12, 1, 72), "fehl_je_ip": (5, 3, 20),
                     "fehl_gesamt": (20, 5, 200)}


def web_einstellungen(speicher):
    """Aktuelle Werte der Online-Seite (Vorgaben, wo nichts gesetzt ist)."""
    roh = speicher.ausfuehren([("SELECT wert FROM zustand WHERE schluessel = 'web_einstellungen'", [])])[0]
    d = json.loads(roh[0][0]) if roh else {}
    return {k: (int(d[k]) if k in d and lo <= int(d[k]) <= hi else v) for k, (v, lo, hi) in WEB_EINSTELLUNGEN.items()}


def sso_einstellungen(speicher):
    """Firmen-Anmeldung (R2): was der PC einstellt (an, Aussteller, Client-ID) und was die Seite meldet (Art des
    Zugangs beim Anbieter – Geheimnis oder Zertifikat –, Rückkehr-Adresse). Das Geheimnis selbst steht nur beim Webhoster."""
    roh = speicher.ausfuehren([("SELECT schluessel, wert FROM zustand WHERE schluessel IN ('sso', 'sso_stand')", [])])[0]
    d = {k: json.loads(v or "{}") for k, v in roh}
    e, st = d.get("sso", {}), d.get("sso_stand", {})
    return {"an": bool(e.get("an")), "aussteller": e.get("aussteller", ""), "client_id": e.get("client_id", ""),
            "zugang": st.get("zugang", ""), "rueckweg": st.get("rueckweg", ""), "gemeldet_utc": st.get("zeit_utc")}


def sso_setzen(speicher, neu):
    d = {k: v for k, v in sso_einstellungen(speicher).items() if k in ("an", "aussteller", "client_id")}
    for k, v in neu.items():
        if k not in d:
            raise ValueError(f"unbekannte Einstellung: {k}")
        d[k] = bool(v) if k == "an" else str(v or "").strip()
    d["aussteller"] = d["aussteller"].rstrip("/")
    u = urllib.parse.urlsplit(d["aussteller"])
    if d["aussteller"] and (u.scheme != "https" or not u.hostname or u.query or u.fragment):
        raise ValueError("Aussteller: eine https-Adresse, z. B. https://login.microsoftonline.com/<Mandanten-ID>/v2.0")
    if any(x in d["aussteller"].lower() for x in ("/common/", "/organizations/", "/consumers/")):
        raise ValueError("Aussteller: statt common/organizations die Mandanten-ID (Tenant ID) eintragen")
    if len(d["client_id"]) > 200 or any(c.isspace() for c in d["client_id"]):
        raise ValueError("Client-ID: ohne Leerzeichen, höchstens 200 Zeichen")
    if d["an"] and not (d["aussteller"] and d["client_id"]):
        raise ValueError("Zum Einschalten braucht es Aussteller und Client-ID")
    speicher.ausfuehren([("INSERT INTO zustand (schluessel, wert) VALUES ('sso', ?) ON CONFLICT(schluessel)"
                          " DO UPDATE SET wert = excluded.wert", [json.dumps(d)])])
    return sso_einstellungen(speicher)


def web_einstellungen_setzen(speicher, neu):
    d = web_einstellungen(speicher)
    for k, v in neu.items():
        if k not in WEB_EINSTELLUNGEN:
            raise ValueError(f"unbekannte Einstellung: {k}")
        _, lo, hi = WEB_EINSTELLUNGEN[k]
        v = int(v)
        if not lo <= v <= hi:
            raise ValueError(f"{k}: zwischen {lo} und {hi}")
        d[k] = v
    speicher.ausfuehren([("INSERT INTO zustand (schluessel, wert) VALUES ('web_einstellungen', ?) ON CONFLICT(schluessel)"
                          " DO UPDATE SET wert = excluded.wert", [json.dumps(d)])])
    return d


# --- Speicher ------------------------------------------------------------------------------------

SPEICHER_ARTEN = ("turso", "libsql")   # Turso (Cloud) · eigener libSQL-Server (sqld) – dasselbe Protokoll


def speicher_adresse(art, url):
    """Prüft die Adresse des Online-Speichers und gibt sie einheitlich zurück – sonst ValueError mit einem Satz für Menschen.
    turso: libsql:// oder https:// auf ….turso.io. libsql (eigener Server): https://host[:port] – http:// nur, wenn das Ziel
    im Firmennetz oder auf diesem PC liegt (sonst ginge der Schlüssel unverschlüsselt durchs Internet)."""
    url = (url or "").strip().rstrip("/")
    if art == "turso":
        if not url.startswith(("libsql://", "https://")) or ".turso.io" not in url:
            raise ValueError("Adresse libsql://….turso.io nötig")
        return url
    if art != "libsql":
        raise ValueError(f"Art: {', '.join(SPEICHER_ARTEN)}")
    if url.startswith("libsql://"):
        url = "https://" + url[len("libsql://"):]
    u = urllib.parse.urlsplit(url)
    if u.scheme not in ("http", "https") or not u.hostname or u.username or u.password or u.query or u.fragment or u.path not in ("", "/"):
        raise ValueError("Adresse des eigenen Servers: https://name:port (ohne Pfad), z. B. https://amw-db.firma.lan")
    if u.scheme == "http":
        from . import betriebsart
        if betriebsart.netz(url) == "internet":
            raise ValueError("http:// nur im Firmennetz – für eine Adresse im Internet https:// verwenden")
    return url


class TursoSpeicher:
    """Online-Speicher über HTTP /v2/pipeline (nur Standardbibliothek): Turso oder ein eigener libSQL-Server (sqld) –
    dasselbe Protokoll, Schlüssel als Bearer-Token. Eine Anfrage = eine Folge von Anweisungen. ca: Zertifikat der Firma
    (PEM-Datei) für einen eigenen Server mit eigenem Zertifikat; sonst die Zertifikate von Windows."""

    def __init__(self, url, token, ca=None):
        url = url.strip()
        if url.startswith("libsql://"):
            url = "https://" + url[len("libsql://"):]
        self.url, self._token = url.rstrip("/") + "/v2/pipeline", token.strip()
        self._ca = ca or None

    @staticmethod
    def _wert(v):
        if v is None:
            return {"type": "null"}
        if isinstance(v, int):
            return {"type": "integer", "value": str(v)}
        return {"type": "text", "value": str(v)}

    def ausfuehren(self, anweisungen):
        from . import betriebsart                    # die Betriebsart entscheidet, ob diese Adresse erreicht werden darf
        betriebsart.pruefe(self.url, "Verbindung zum Online-Speicher")
        body = {"requests": [{"type": "execute", "stmt": {"sql": sql, "args": [self._wert(x) for x in args]}}
                             for sql, args in anweisungen] + [{"type": "close"}]}
        req = urllib.request.Request(self.url, data=json.dumps(body).encode("utf-8"), method="POST",
                                     headers={"Authorization": f"Bearer {self._token}",
                                              "Content-Type": "application/json"})
        weiter = {}
        if self._ca and self.url.startswith("https://"):
            import ssl
            weiter["context"] = ssl.create_default_context(cafile=self._ca)
        try:
            with urllib.request.urlopen(req, timeout=20, **weiter) as r:
                antwort = json.load(r)
        except urllib.error.HTTPError as e:
            raise OSError(f"Turso HTTP {e.code}") from None      # Text kann den Schlüssel spiegeln – nicht weiterreichen
        ergebnis = []
        for r in antwort["results"][:len(anweisungen)]:
            if r["type"] != "ok":
                raise OSError(f"Turso: {(r.get('error') or {}).get('message', 'Fehler')}")
            res = r["response"].get("result", {})
            ergebnis.append([[z.get("value") for z in zeile] for zeile in res.get("rows", [])])
        return ergebnis


class SqliteSpeicher:
    """Gleiche Schnittstelle auf einer lokalen Datei – für Tests und die Probe der PHP-Seite am PC."""

    def __init__(self, pfad):
        self.pfad = pfad

    def ausfuehren(self, anweisungen):
        con = sqlite3.connect(self.pfad, timeout=30, isolation_level=None)
        try:
            return [[list(z) for z in con.execute(sql, args).fetchall()] for sql, args in anweisungen]
        finally:
            con.close()


def zugang_pfad():
    return os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"), "amw", "turso.json")


def speicher_aus_zugang(nur_wenn_an=True):
    try:
        with open(zugang_pfad(), encoding="utf-8") as f:
            z = json.load(f)
    except (OSError, ValueError):
        return None
    if nur_wenn_an and not z.get("abgleich"):
        return None
    if z.get("sqlite"):                               # Probe am PC: statt Turso eine lokale Datei
        return SqliteSpeicher(z["sqlite"])
    return TursoSpeicher(z["url"], z["token"], z.get("ca"))


def firmen_ca():
    """Pfad zum Zertifikat der Firmen-CA, wenn eines beim Online-Speicher eingetragen ist und die Datei da ist – sonst None.
    Dieselbe Firma stellt meist auch das Zertifikat der Online-Seite und des ntfy-Servers aus."""
    try:
        with open(zugang_pfad(), encoding="utf-8") as f:
            ca = json.load(f).get("ca")
    except (OSError, ValueError, AttributeError):
        return None
    return ca if ca and os.path.isfile(ca) else None


def tls_kontext(url):
    """Für https-Adressen mit eingetragener Firmen-CA: die Zertifikate des Systems und zusätzlich das der Firma (Dienste
    im Internet bleiben so erreichbar). Sonst None – dann gilt, was Python ohnehin prüft."""
    ca = firmen_ca() if str(url).lower().startswith("https://") else None
    if not ca:
        return None
    import ssl
    k = ssl.create_default_context()
    k.load_verify_locations(cafile=ca)
    return k


# --- Abgleich ------------------------------------------------------------------------------------

def hoch_holen(sp, hid):
    """Upload vom Handy aus dem Speicher holen (die Seite hat ihn in Teilen abgelegt) → (roh, name). Prüft Größe und
    Prüfsumme; die Teile löscht danach Abgleich.hoch_weg."""
    from . import dokumente
    hid = str(hid or "")
    if not re.fullmatch(r"[0-9a-f]{32}", hid):
        raise kern.AmwFehler("Upload-Nummer fehlt")
    kopf = sp.ausfuehren([("SELECT name, groesse, sha, teile FROM hoch WHERE id = ?", [hid])])[0]
    if not kopf:
        raise kern.AmwFehler("Upload nicht (mehr) im Speicher – bitte neu hochladen")
    name, groesse, sha, teile = kopf[0][0], int(kopf[0][1]), kopf[0][2], int(kopf[0][3])
    roh = b""
    for i in range(0, teile, 8):
        for (b64,) in sp.ausfuehren([("SELECT inhalt FROM hoch_teil WHERE id = ? AND nr >= ? AND nr < ? ORDER BY nr",
                                      [hid, i, i + 8])])[0]:
            roh += base64.b64decode(b64)
    return dokumente.hoch_pruefen(roh, groesse, sha), name


def _betrieb_ohne_namen(betrieb):
    """Online: laufende Läufe anderer Projekte (Grafikkarte/Bildschirm belegt) ohne Projektnamen – den sieht nur der PC (B2691)."""
    for f in betrieb.get("fremd", []):
        f["projekt"] = None
    for s in ((betrieb.get("seite") or {}).get("rechner") or {}).get("sicherungen") or []:
        s["name"] = None                                 # A2013: Dateinamen dieses PCs bleiben am PC; Zeit und Größe reichen
    return betrieb


def _fremde_ohne_namen(start, pid, con):
    """Online nennt die Team-Ansicht bei Läufen anderer Projekte weder Projekt noch Agent (die Projekte mischen sich nicht;
    online können Benutzer nur einzelne Projekte sehen). Am PC stehen die Namen."""
    eigen = con.execute("SELECT name FROM projekt WHERE id = ?", (pid,)).fetchone()[0]
    for a in start.get("agenten", []):
        for x in (a.get("warteplatz") or {}).get("auf", []):
            if x.get("projekt") != eigen:
                x["projekt"], x["agent"] = None, None
        if a.get("warteplatz"):
            a["warteplatz"]["grund"] = None
    return start


def _sicher(fehler, weg, f, *args, **kw):
    """A2001: eine Ansicht bauen – scheitert sie (z. B. ein Datensatz mit kaputter Zeit), wird sie übersprungen und der Fehler
    gemerkt (fehler: Liste [(weg, text)]); die übrigen Ansichten gehen trotzdem hoch. Ohne Liste: der Fehler fliegt wie bisher."""
    if fehler is None:
        return f(*args, **kw)
    try:
        return f(*args, **kw)
    except Exception as e:                                # noqa: BLE001 – jede Ansicht für sich; gemeldet wird gesammelt
        fehler.append((weg, f"{type(e).__name__}: {e}"))
        return None


def _leitstand_online(d, con, pid):
    """A2006: online nur die Entscheidungen des eigenen Projekts – fremde Projekte erscheinen dort nie mit Namen."""
    if "entscheidungen" not in d:                         # A2374 (F5431 B): der Abruf liefert sie nicht mehr – nichts dazuerfinden
        return d
    eigen = con.execute("SELECT name FROM projekt WHERE id = ?", (pid,)).fetchone()["name"]
    return {**d, "entscheidungen": [e for e in d.get("entscheidungen") or [] if e.get("projekt") == eigen]}


def _leitstand_system_online(d, pid):
    """A2235: online wie am PC – nur belegte Headless-Plätze anderer Projekte nennen weder Projekt noch Paket (B2691)."""
    for x in d.get("plaetze") or []:
        if x.get("projekt_id") != pid:
            x.update(projekt=None, aufgabe=None, nummer=None, titel=None)
    return d


def _tokens_online(d, pid):
    """A2240: online nennen Limit-Ereignisse anderer Projekte und die nicht freigeschalteten Projekte keinen Namen (B2691)."""
    l = d.get("limits")
    if isinstance(l, dict):
        for z in l.get("zeilen") or []:
            if z.get("projekt_id") != pid:
                z.update(projekt=None, agent=None, fehler=None)
        l["freigeschaltet"] = len(l.get("freigeschaltet") or [])
        l["nicht_freigeschaltet"] = len(l.get("nicht_freigeschaltet") or [])
    return d


# A2157 (D1834 §6, Umbau 6): Ansichten, die es als fertigen Stand gibt (amw/stand.py), liest die Synchronisierung von dort statt
# selbst zu rechnen – dieselbe Rechnung wie die Seite am PC. Weg → Ansicht im Stand; was (noch) nicht angemeldet ist, rechnet wie bisher.
STAND_WEGE = {"/api/start": "start", "/api/leitstand": "leitstand", "/api/leitstand_system": "leitstand_system",
              "/api/planung": "planung", "/api/projektweg": "projektweg",
              "/api/projekte": "projekte", "/api/betrieb": "betrieb"}   # A2732: derselbe Stand wie die Seite, keine zweite Rechnung
_online = {}             # (pid, weg) → (Schlüssel des Stands, gefilterte Fassung) – eigener Schlüssel, nie der PC-Stand selbst
_online_schloss = threading.Lock()
_runde = threading.local()   # .veraltet: in dieser Runde kam mindestens eine Ansicht aus einem Eintrag, der älter ist als die Datenbank


def stand_an():
    """Schalter „stand_abgleich“ (und „stand“): aus = jede Ansicht rechnet wie bisher (D1834 §7, Rückweg)."""
    from . import einstellungen, stand
    try:
        return bool(einstellungen.wert("stand_abgleich")) and stand.an()
    except (KeyError, ValueError):
        return True


def _gleiche_db(con):
    """Der Stand rechnet auf der Datenbank des Dienstes (db.db_pfad()) – nur dann darf eine Verbindung auf eine andere Datei
    (Werkzeuge, Tests) aus ihm lesen."""
    try:
        datei = next((r[2] for r in con.execute("PRAGMA database_list") if r[1] == "main"), "")
        return bool(datei) and os.path.normcase(os.path.abspath(datei)) == os.path.normcase(os.path.abspath(db.db_pfad()))
    except (sqlite3.Error, OSError):
        return False


def _aus_dem_stand(con, pid, weg, filtern):
    """Eine Ansicht aus dem Stand für online: eine eigene Kopie, gefiltert (fremde Namen entfernt), `_stand` weg. War der Eintrag
    älter als die Datenbank (Ruhezeit des Stands), merkt sich die Runde das – die Änderung gilt dann nicht als hochgeladen. Hängt die Ansicht
    nur an der Datenbank (keine „abruf“-Bausteine), bleibt die gefilterte Fassung unter ihrem eigenen Schlüssel liegen, bis der
    Stand eine neue Nummer hat – dann wird weder kopiert noch gefiltert. Fehlt ein Baustein, fliegt ein Fehler wie bei der
    frischen Rechnung (online bleibt der alte Stand, A2001) – nie eine halbe Ansicht."""
    from . import stand
    ansicht = STAND_WEGE[weg]
    teil = stand.BAUSTEINE[ansicht]
    zustand = {}
    d = stand.lesen(con, pid, ansicht, zustand)                   # wie die Seite: höchstens RUHE_S alt, geteilt mit ihr
    if zustand.get("veraltet"):
        _runde.veraltet = True                                    # … dann holt die nächste Runde nach (Abgleich.schritt)
    info = d.pop("_stand")
    kaputt = [n for n in d.get("fehlt") or [] if n in teil]
    if kaputt:
        raise RuntimeError(f"Stand {ansicht}: {', '.join(kaputt)} fehlt")
    nur_db = all(b.zeit != "abruf" for b in teil.values())
    with _online_schloss:
        alt = _online.get((pid, weg))
    if nur_db and alt is not None and alt[0] == info["nr"]:
        return alt[1]
    aus = filtern(d) if filtern else d
    if nur_db:
        with _online_schloss:
            _online[(pid, weg)] = (info["nr"], aus)
    return aus


def _eigener_eintrag(alle_ansichten, uid):
    """A2732: der Eintrag des Projekts selbst aus /api/projekte dieser Runde (uid, name, farbe, fragen, agenten, halt, für dich) –
    None, wenn die Projektliste fehlt oder ihn nicht enthält; dann rechnet der Aufrufer wie bisher."""
    for x in (alle_ansichten.get("/api/projekte") or {}).get("projekte") or []:
        if x.get("uid") == uid and not x.get("fern"):
            return x
    return None


def online_leeren():
    """Gefilterte Fassungen vergessen (Tests, Wechsel der Datenbank) – stand.leeren() leert den PC-Stand."""
    with _online_schloss:
        _online.clear()


def ansichten(con, pid, speicher=None, fehler=None):
    """Dieselben Antworten wie die lokale Workbench, Schlüssel = Weg, wie ihn die Seite anfragt. fehler (A2001): Liste, in die
    gescheiterte Ansichten kommen – sie fehlen dann im Ergebnis (online bleibt der alte Stand), der Rest geht hoch."""
    from . import paketliste
    leer = {"agent": [""], "q": [""]}
    bauen = {"/api/start": lambda: _fremde_ohne_namen(workbench.daten_start(con, pid), pid, con),
             "/api/fragen": lambda: workbench.daten_fragen(con, pid),
             "/api/nachrichten": lambda: workbench.daten_nachrichten(con, pid),
             "/api/teamchat": lambda: workbench.daten_teamchat(con, pid),
             "/api/runde": lambda: workbench.daten_runde(con, pid),       # A1680: online nur lesen, nur System-Admins (api.php prüft)
             "/api/fragen?alle=1": lambda: workbench.daten_fragen(con, pid, True),
             "/api/fragen?erledigt=1": lambda: workbench.daten_fragen_erledigt(con, pid),   # A1657
             "/api/wissen": lambda: workbench.daten_wissen(con, pid, {"q": [""]}),
             "/api/betrieb": lambda: _betrieb_ohne_namen(workbench.daten_betrieb(con, pid)),
             "/api/verbrauch/tokens?tage=7": lambda: _tokens_online(workbench.daten_tokens(con, pid, {"tage": ["7"]}), pid),   # A2240
             "/api/verbrauch/tokens?tage=30": lambda: _tokens_online(workbench.daten_tokens(con, pid, {"tage": ["30"]}), pid),
             "/api/releases": lambda: workbench.daten_releases(con, pid),
             "/api/versionshinweise": lambda: workbench.daten_versionshinweise(con, pid),
             "/api/projekte": lambda: workbench.daten_projekte(con, pid, fuer_dich=False),   # A2014: „für dich“ aller Projekte nicht je Runde (online: Fragen)
             "/api/einstellungen": lambda: workbench.daten_einstellungen(con, pid, speicher),
             "/api/agenten": lambda: workbench.daten_agenten_alle(con, pid),
             "/api/planung": lambda: workbench.daten_planung(con, pid),
             "/api/projektweg": lambda: workbench.daten_projektweg(con, pid),   # A2033: online nur lesen
             "/api/leitstand": lambda: _leitstand_online(workbench.daten_leitstand(con, pid), con, pid),   # A2006
             "/api/leitstand_system": lambda: _leitstand_system_online(workbench.daten_leitstand_system(con, pid), pid),   # A2235
             "/api/zeitplan": lambda: workbench.daten_zeitplan(con, pid),     # A2011: Reihenfolge und Zeitplan im Projektweg, online nur lesen
             "/api/pakete": lambda: paketliste.daten(con, pid, am_pc=False),   # A1850: online nur lesen – ohne Platz-Abfrage, ohne Mitlesen
             "/api/verlauf": lambda: workbench.daten_verlauf(con, pid, {"tage": ["3"]}),
             "/api/seit": lambda: verlauf.seit_daten(con, pid),
             "/api/listen": lambda: workbench.daten_listen(con, pid),
             "/api/themen": lambda: workbench.daten_themen(con, pid)}
    from . import stand
    if stand_an() and _gleiche_db(con):               # A2157: aus dem Stand, gefiltert wie die frische Rechnung
        filter_ = {"/api/start": lambda d: _fremde_ohne_namen(d, pid, con),
                   "/api/leitstand": lambda d: _leitstand_online(d, con, pid),
                   "/api/leitstand_system": lambda d: _leitstand_system_online(d, pid),
                   "/api/betrieb": _betrieb_ohne_namen}
        for weg, ansicht in STAND_WEGE.items():
            if weg in bauen and ansicht in stand.BAUSTEINE:
                bauen[weg] = (lambda w: lambda: _aus_dem_stand(con, pid, w, filter_.get(w)))(weg)
    a = {}
    for weg, f in bauen.items():
        x = _sicher(fehler, weg, f)
        if x is not None:
            a[weg] = x
    eigen = con.execute("SELECT name FROM projekt WHERE id = ?", (pid,)).fetchone()["name"]
    if "/api/start" in a:
        a["/api/start"]["heimnetz"] = None               # Heimnetz (A1643): nur am PC von Belang
        re_ = a["/api/start"].get("rechner")
        if isinstance(re_, dict):                     # Vorrang der Projekte (A1623): fremde Projektnamen bleiben am PC
            re_["vorrang"] = [x for x in re_.get("vorrang") or [] if x["projekt"] == eigen]
            re_["schlange"] = [{**x, "grund": None, "seit_utc": None} for x in re_.get("schlange") or [] if x.get("eigen")]   # A3002: alle nur am PC
    if "/api/einstellungen" in a:
        pc = a["/api/einstellungen"].get("pc") or {}
        pc["vorrang"] = {k: v for k, v in (pc.get("vorrang") or {}).items() if k == eigen}
        pc["vorrang_projekte"] = [eigen]
        sk = a["/api/einstellungen"].get("skills")      # A2878 (F5627): Skills online nur mit dem eigenen Projekt – keine fremden
        if isinstance(sk, dict):                        # Namen oder ids, auch nicht in den Projekten eines Skills oder im Grund
            sk["projekte"] = [x for x in sk.get("projekte") or [] if x.get("id") == pid]
            for skill in sk.get("sammlung") or []:
                skill["projekte"] = [x for x in skill.get("projekte") or [] if x == pid]
                for f in skill.get("fassungen") or []:
                    if f.get("grund_projekt") not in (None, pid):
                        f["grund"], f["grund_projekt"] = None, None
    for t in a.get("/api/themen") or []:
        weg = f"/api/thema?id={t['id']}"
        x = _sicher(fehler, weg, workbench.daten_thema, con, pid, t["id"])
        if x is not None:
            a[weg] = x
    for s in SICHTEN:
        weg = f"/api/aufgaben?sicht={s}"
        x = _sicher(fehler, weg, workbench.daten_aufgaben, con, pid, {"sicht": [s], **leer})
        if x is not None:
            a[weg] = x
    for (aid,) in con.execute("SELECT id FROM aufgabe WHERE projekt_id = ? AND (status IN ('wartet', 'laeuft', 'blockiert')"
                              " OR fertig_utc >= strftime('%Y-%m-%dT%H:%M:%SZ', 'now', '-3 days'))", (pid,)).fetchall():
        weg = f"/api/aufgabe?id={aid}"                    # offene und kürzlich abgeschlossene
        x = _sicher(fehler, weg, workbench.daten_aufgabe, con, pid, aid)
        if x is not None:
            a[weg] = x
    for (bid,) in con.execute("SELECT id FROM bogen WHERE projekt_id = ? AND status = 'aktiv'", (pid,)).fetchall():
        weg = f"/api/projektweg/arbeitsgaenge?bogen={bid}"   # A2941 (TH200 G9): Schritt 4 lädt sie erst beim Aufklappen
        x = _sicher(fehler, weg, workbench.daten_arbeitsgaenge, con, pid, bid)
        if x is not None:
            a[weg] = x
    a.update(_sicher(fehler, "dokumente", dokument_ansichten, con, pid) or {})
    return a


_texte = {}          # sha → Text (Inhalt je Prüfsumme unveränderlich)


def _text(sha, endung):
    from . import dokumente
    if sha not in _texte:
        with open(dokumente.datei_pfad(sha, endung), "rb") as f:
            t = f.read().decode("utf-8", errors="replace")
        _texte[sha] = t if len(t) <= TEXT_MAX else t[:TEXT_MAX] + "\n\n… (gekürzt – vollständig am PC)"
    return _texte[sha]


def dokument_ansichten(con, pid):
    """Dokumente online: die ganze Liste mit Suchtext (gefiltert wird in web/api.php wie am PC), je Dokument die Details mit
    den Texten aller Text-Versionen und – nie ausgeliefert – welche Datei zu welcher Version gehört (nur Dokumente, die
    auch online stehen)."""
    from . import dokumente
    basis = workbench.daten_dokumente(con, pid, {"status": ["alle"]})
    such = {r[0]: r[1] for r in con.execute(
        "SELECT v.dokument_id, substr(group_concat(substr(coalesce(v.suchtext, ''), 1, 20000), ' '), 1, 30000)"
        " FROM dokument_version v JOIN dokument d ON d.id = v.dokument_id WHERE d.projekt_id = ? GROUP BY v.dokument_id", (pid,))}
    liste = [d for d in basis["dokumente"] if d["status"] != "geloescht"]
    # A1676: der Suchtext (85–90 % der Größe) liegt getrennt – api.php holt ihn nur, wenn wirklich gesucht wird; ein Klick auf
    # einen Filter lädt dann nur noch die schlanke Liste (vorher bis 2 MB je Klick, das iPad wartete lange)
    a = {"/api/dokumente": {**basis, "dokumente": liste},
         "/intern/dokumente_such": {str(d["id"]): f"{d['titel']} {such.get(d['id']) or ''}".lower() for d in liste}}
    dateien = {}
    versionen = {}
    for did, nr, sha, endung in con.execute(
            "SELECT v.dokument_id, v.nr, v.sha256, v.endung FROM dokument_version v JOIN dokument d ON d.id = v.dokument_id"
            " WHERE d.projekt_id = ? ORDER BY v.dokument_id, v.nr", (pid,)):
        versionen.setdefault(did, []).append((nr, sha, endung))
    gespraeche = {}
    for r in con.execute(
            "SELECT n.dokument_id, n.id, n.zeit_utc, n.von, n.art, n.kurz, n.text, (SELECT group_concat(agent, ', ') FROM empfang"
            " WHERE nachricht_id = n.id) AS an FROM nachricht n WHERE n.projekt_id = ? AND n.dokument_id IS NOT NULL ORDER BY n.id", (pid,)):
        gespraeche.setdefault(r[0], []).append(dict(zip(("id", "zeit_utc", "von", "art", "kurz", "text", "an"), tuple(r)[1:])))
    for did, online, status in con.execute("SELECT id, online, status FROM dokument WHERE projekt_id = ?", (pid,)).fetchall():
        try:
            d = workbench.daten_dokument(con, pid, {"id": [str(did)]}, gespraeche.get(did, []))
        except (kern.AmwFehler, OSError) as e:        # Datei fehlt in der Ablage: dieses Dokument online auslassen
            log.warning("D%s nicht online: %s", did, e)
            continue
        d.pop("text", None)
        d.pop("gezeigt", None)
        if status != "geloescht":
            texte = {}
            for nr, sha, endung in versionen.get(did, []):
                vorschau = dokumente.FORMATE.get(endung, ("", "", "download"))[2]
                if vorschau == "text":
                    try:
                        texte[str(nr)] = _text(sha, endung)
                    except OSError:
                        pass
                elif online:
                    dateien[f"{did}:{nr}"] = [sha, endung]
                    dateien[f"{did}:0"] = [sha, endung]
            d["texte"] = texte
        a[f"/api/dokument?id={did}"] = d
    a["/intern/dateien"] = dateien
    return a


INDEX_S = 900        # Suchindex höchstens alle 15 min (gepackt ~1 MB; nur bei Änderung)


def suchindex(con, pid):
    """Für die Suche online (web/api.php): Aufgaben, Beschlüsse, Fragen, Wortlaut vollständig, Nachrichten die
    letzten 2000 (nur Kurztext), Dokumente (Titel und Anfang des Texts); Themen, Prüfungen und die letzten 2000 Läufe nur
    für die Suche nach der Nummer (A2115). Je Eintrag [art, ref, titel, suchtext, zusatz, zeit], bei Prüfungen dazu die
    Aufgabe; gepackt (zlib + Base64)."""
    teile = [
        ("meilenstein", "SELECT 'M' || nr, titel, 'M' || nr || ' ' || substr(coalesce(ziel, ''), 1, 300), status, angelegt_utc FROM bogen"   # A2089
                        " WHERE projekt_id = ? ORDER BY id DESC"),
        ("aufgabe", "SELECT 'A' || id, titel, substr(coalesce(bemerkung, ''), 1, 300), status, angelegt_utc FROM aufgabe"
                    " WHERE projekt_id = ? ORDER BY id DESC"),
        ("beschluss", "SELECT 'B' || id, stichwort, substr(regel, 1, 400), status, zeit_utc FROM beschluss WHERE projekt_id = ?"
                      " ORDER BY id DESC"),
        ("frage", "SELECT 'F' || id, kurz, substr(coalesce(antwort, ''), 1, 300),"
                  " CASE WHEN status = 'offen' AND geparkt_utc IS NOT NULL THEN 'geparkt' ELSE status END, zeit_utc FROM frage"
                  " WHERE projekt_id = ? ORDER BY id DESC"),
        ("wortlaut", "SELECT 'W' || id, substr(text, 1, 200), substr(text, 201, 400), kanal, zeit_utc FROM wortlaut"
                     " WHERE projekt_id = ? ORDER BY id DESC"),
        ("nachricht", "SELECT '#' || n.id, n.kurz, coalesce((SELECT 'M' || b.nr FROM bogen b WHERE n.bezug LIKE 'M%' AND b.id = CAST(substr(n.bezug, 2)"
                      " AS INTEGER) AND b.projekt_id = n.projekt_id), ''), n.von, n.zeit_utc FROM nachricht n WHERE n.projekt_id = ?"   # A2089: Bezug
                      " ORDER BY n.id DESC LIMIT 2000"),
        ("dokument", "SELECT 'D' || d.id, d.titel, substr(coalesce((SELECT v.suchtext FROM dokument_version v WHERE v.dokument_id = d.id"
                     " ORDER BY v.nr DESC LIMIT 1), ''), 1, 300), d.art, d.angelegt_utc FROM dokument d"
                     " WHERE d.projekt_id = ? AND d.status != 'geloescht' ORDER BY d.id DESC"),
        ("thema", "SELECT 'TH' || id, name, '', CASE stil WHEN 1 THEN 'stil' ELSE '' END, angelegt_utc FROM thema WHERE projekt_id = ?"
                  " ORDER BY id DESC"),
        ("lauf", "SELECT 'L' || id, substr(coalesce(beschreibung, ''), 1, 120), '', status, angemeldet_utc FROM lauf WHERE projekt_id = ?"
                 " ORDER BY id DESC LIMIT 2000"),
        ("pruefung", "SELECT 'P' || id, zweig, '', ergebnis, angefragt_utc, aufgabe_id FROM pruefung WHERE projekt_id = ? ORDER BY id DESC"),
    ]
    eintraege = [[art, *r] for art, sql in teile for r in con.execute(sql, (pid,))]
    roh = json.dumps(eintraege, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return {"gepackt": base64.b64encode(zlib.compress(roh, 9)).decode("ascii"), "anzahl": len(eintraege)}


def _ruhig(inhalt):
    """Eine Ansicht ohne das, was sich von selbst ständig ändert: Zeitstempel, freier Arbeitsspeicher, freier Platz, Größe
    der Dauer-Belegung, „jetzt“ im Tagesverlauf, die Hochrechnung des Wochenlimits. Diese Werte werden mitgeschickt,
    sobald sich sonst etwas ändert – allein lösen sie kein Hochladen aus. Was eine Aussage ändert (ein Laufwerk wird
    knapp, ein Programm kommt dazu, ein Lauf startet oder endet, ein neuer Messwert des Verbrauchs), bleibt drin."""
    if not isinstance(inhalt, dict):
        return inhalt
    d = {k: v for k, v in inhalt.items() if k not in ("zeit", "speicher")}
    if isinstance(d.get("pakete"), list) and "plaetze" in d:          # A2011: Zeitplan – Zeiten wandern mit der Uhr, die Reihenfolge zählt
        d = {**d, "jetzt": None, "pakete": [{k: v for k, v in x.items() if k not in ("start_utc", "ende_utc", "plus_min")}
                                            for x in d["pakete"] if isinstance(x, dict)]}
        if isinstance(d.get("zeilen"), list):                         # A2693: Zeilen seit A2558 – Startzeit wandert, Stufe und Pakete zählen
            d["zeilen"] = [{k: v for k, v in z.items() if k != "start_utc"} for z in d["zeilen"] if isinstance(z, dict)]
    if isinstance(d.get("als_naechstes"), list):                      # A2006/A2011: Leitstand – Startzeiten „als Nächstes“ ebenso
        d = {**d, "als_naechstes": [{**g, "start_utc": None} for g in d["als_naechstes"] if isinstance(g, dict)]}
    namen = lambda liste: [x.get("name") for x in liste or [] if isinstance(x, dict)]
    stufen = lambda liste: [(x.get("laufwerk"), x.get("stufe")) for x in liste or [] if isinstance(x, dict)]
    r = d.get("rechner")
    if isinstance(r, dict) and "laufwerke" in r:                      # Einstellungen: Laufwerke und Aufräumvorschläge
        d["rechner"] = {"laufwerke": stufen(r.get("laufwerke")),
                        "aufraeumen": [x.get("name") for x in (r.get("aufraeumen") or {}).get("sicherungen", [])],
                        "archiv": r.get("archiv"),
                        "zuwaechse": [(x.get("ordner"), x.get("plus")) for x in r.get("zuwaechse") or []],
                        "ablagerungen": [(x.get("ordner"), x.get("bytes")) for x in r.get("ablagerungen") or []]}
    elif isinstance(r, dict):                                         # Startseite: Auslastung des Rechners
        d["rechner"] = {**{k: v for k, v in r.items() if k not in ("frei_gb", "dauer_gb", "dauer", "platte")},
                        "dauer": namen(r.get("dauer")), "platte": stufen(r.get("platte"))}
    m = d.get("messung")
    if isinstance(m, dict) and m.get("offen"):                       # A1844: Zeiten einer offenen Aufgabe wachsen mit der Uhr
        d["messung"] = {k: v for k, v in m.items() if k not in ("liege_s", "aktiv_s", "abgabe_s", "warten_s", "warten")}
    u = d.get("uebersicht")
    if isinstance(u, dict) and isinstance(u.get("sync"), dict):       # A1657: Zeit der letzten Synchronisierung – sonst lädt
        d["uebersicht"] = {**u, "sync": u["sync"].get("zustand")}     # jede Synchronisierung die Startseite neu hoch
    t = d.get("token")
    if isinstance(t, dict):                                           # Wochenlimit: der Messwert zählt, nicht die Hochrechnung
        d["token"] = {k: t.get(k) for k in ("wert", "reset_utc", "unsicher")}
    y = d.get("sync")
    if isinstance(y, dict) and "alter_s" in y:                         # A2235 Leitstand v4: Alter der letzten Runde wächst mit der Uhr
        d["sync"] = y.get("zustand")
    e = d.get("eck")
    if isinstance(e, dict):                                           # A2214 Leitstand-Eck: die Hochrechnung „leer um“ zählt nicht
        d["eck"] = {k: v for k, v in e.items() if k != "leer_utc"}
    g = d.get("gesundheit")
    if isinstance(g, dict):                                           # Dienst-Gesundheit (A1655): nur die Farbe je Teil zählt
        d["gesundheit"] = [(x.get("teil"), x.get("zustand"), x.get("neustarts")) for x in g.get("teile") or [] if isinstance(x, dict)]
    s = d.get("seite")
    if isinstance(s, dict):                                           # A2013 Betrieb: freier Platz, Prüfzeit und Hochrechnung zählen nicht
        r2, db_, w = s.get("rechner") or {}, s.get("datenbank"), s.get("woche")
        d["seite"] = {**s, "rechner": {"laufwerke": stufen(r2.get("laufwerke")),
                                       "sicherungen": [x.get("zeit") for x in r2.get("sicherungen") or [] if isinstance(x, dict)]},
                      "datenbank": db_.get("ok") if isinstance(db_, dict) else db_,
                      "woche": {k: w.get(k) for k in ("wert", "reset_utc", "knapp")} if isinstance(w, dict) else w}
    h = d.get("rechner_heute")
    if isinstance(h, dict):                                           # Tagesverlauf: Läufe und ihre Zustände
        d["rechner_heute"] = {"laeufe": [[l.get(k) for k in ("id", "eigen", "status", "start_utc", "ende_utc", "erwartet_min", "gb")]
                                         for l in h.get("laeufe") or []],
                              "dauer": namen(h.get("dauer")), "von_utc": h.get("von_utc"),
                              "tage": [(x.get("tag"), x.get("laeufe")) for x in h.get("tage") or []]}
    return d


def _pruef(inhalt):
    # Zeitstempel und Messwerte ändern sich ständig – sie allein lösen kein Hochladen aus (siehe _ruhig)
    return hashlib.sha256(json.dumps(_ruhig(inhalt), ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()[:32]


class Abgleich:
    def __init__(self, con, speicher, pid=None):
        self.con, self.sp = con, speicher
        self.nur = pid                         # nur dieses Projekt (Tests); sonst alle Projekte dieser AMW
        self.bekannt = {}                      # Schlüssel „<uid>:<weg>“ → Prüfsumme, wie sie online liegt
        self.alt_weg = False                   # Ansichten aus der Zeit vor den Projekt-Kennungen sind gelöscht
        self.fehler = {}                       # A2001: (pid, weg, text) → (Runden in Folge, gemeldet)
        self.letzt_hoch = self.letzt_puls = self.letzt_index = self.letzt_oben = 0.0
        self.nachholen = False                 # A2157: die letzte Runde las einen veralteten Stand – die Änderung bleibt offen
        self.oben = {}                         # sha → Status der Dateien im Speicher (unterwegs | abgelegt)
        self.paare = set()                     # (sha, uid): welche Datei zu welchem Projekt gehört
        self.con.execute("CREATE TABLE IF NOT EXISTS netz_eingang (id INTEGER PRIMARY KEY, ergebnis TEXT,"
                         " zeit_utc TEXT NOT NULL)")
        # Merkmal = Zeit + Weg + Inhalt: eine neue Online-Datenbank zählt wieder ab 1 – die Nummer allein reicht nicht
        if "merkmal" not in [r[1] for r in self.con.execute("PRAGMA table_info(netz_eingang)")]:
            self.con.execute("ALTER TABLE netz_eingang ADD COLUMN merkmal TEXT")

    @property
    def pid(self):
        """Erstes Projekt: dorthin gehören Befehle ohne Kennung (Seite von vor 1.19.0)."""
        return self.nur or self.con.execute("SELECT min(id) FROM projekt").fetchone()[0]

    def projekte(self):
        """[(pid, uid)] der Projekte, die dieser Rechner online hält."""
        if self.nur:
            return [tuple(r) for r in self.con.execute("SELECT id, uid FROM projekt WHERE id = ?", (self.nur,))]
        return [tuple(r) for r in self.con.execute("SELECT id, uid FROM projekt ORDER BY id")]

    def schema(self):
        self.sp.ausfuehren([(s, []) for s in SCHEMA])
        nachruesten(self.sp)
        self.bekannt = {w: p for w, p in self.sp.ausfuehren([("SELECT weg, pruef FROM ansicht", [])])[0]}
        self.oben_laden()

    def oben_laden(self):
        alt = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(seconds=HOCH_ALT_S)).strftime("%Y-%m-%dT%H:%M:%SZ")
        oben, paare = self.sp.ausfuehren([
            ("SELECT sha, status FROM datei", []),
            ("SELECT sha, projekt FROM datei_projekt", []),
            # Uploads vom Handy, die nie fertig wurden (Funkloch, Seite zu): nach einem Tag weg
            ("DELETE FROM hoch_teil WHERE id IN (SELECT id FROM hoch WHERE zeit_utc < ?)", [alt]),
            ("DELETE FROM hoch WHERE zeit_utc < ?", [alt])])[:2]
        self.oben = {s: st for s, st in oben}
        self.paare = {(s, p) for s, p in paare}       # welche Datei zu welchem Projekt gehört (alle Rechner)
        self.letzt_oben = time.time()

    def dateien(self):
        """Dateien der Dokumente, die auch online stehen, zum Webspace reichen; nicht mehr gebrauchte abmelden.
        Je Projekt (datei_projekt): eine Datei verschwindet erst, wenn kein Projekt – auch keines eines anderen
        Rechners – sie mehr nennt. Gibt die Zahl der hochgeladenen und abgemeldeten Dateien zurück."""
        from . import dokumente
        soll, soll_paare = {}, set()
        for pid, uid in self.projekte():
            for sha, endung, groesse in self.con.execute(
                    "SELECT DISTINCT v.sha256, v.endung, v.groesse FROM dokument_version v JOIN dokument d ON d.id = v.dokument_id"
                    " WHERE d.projekt_id = ? AND d.online = 1 AND d.status != 'geloescht'", (pid,)):
                if dokumente.FORMATE.get(endung, ("", "", "download"))[2] != "text":   # Texte gehen als Ansicht mit
                    soll[sha] = (endung, groesse)
                    soll_paare.add((sha, uid))
        meine = {u for _, u in self.projekte()}
        neu_paare = soll_paare - self.paare
        alt_paare = {(s, u) for s, u in self.paare if u in meine and (s, u) not in soll_paare}
        if neu_paare or alt_paare:
            self.sp.ausfuehren([("INSERT INTO datei_projekt (sha, projekt) VALUES (?, ?) ON CONFLICT DO NOTHING", [s, u])
                                for s, u in neu_paare] + [("DELETE FROM datei_projekt WHERE sha = ? AND projekt = ?", [s, u])
                                                          for s, u in alt_paare])
            self.paare = (self.paare | neu_paare) - alt_paare
        genannt = {s for s, _ in self.paare}
        weg = [s for s in self.oben if s not in soll and s not in genannt]     # auch Altbestand ohne Projekt
        if weg:                                       # frisch nachsehen: ein anderer Rechner kann sie gerade angemeldet haben
            noch = {r[0] for r in self.sp.ausfuehren([(f"SELECT DISTINCT sha FROM datei_projekt WHERE sha IN"
                                                        f" ({', '.join('?' for _ in weg)})", weg)])[0]}
            self.paare |= {(s, u) for s, u in self.sp.ausfuehren([(f"SELECT sha, projekt FROM datei_projekt WHERE sha IN"
                                                                   f" ({', '.join('?' for _ in noch)})", list(noch))])[0]} if noch else set()
            weg = [s for s in weg if s not in noch]
        if weg:
            self.sp.ausfuehren([a for s in weg for a in (("DELETE FROM datei WHERE sha = ?", [s]),
                                                         ("DELETE FROM datei_teil WHERE sha = ?", [s]))])
            for s in weg:
                self.oben.pop(s)
        budget, n = DATEIEN_JE_SCHRITT, 0
        for sha, (endung, _) in sorted(soll.items(), key=lambda x: x[1][1]):       # kleine zuerst
            if sha in self.oben:
                continue
            if budget <= 0:
                break
            try:
                with open(dokumente.datei_pfad(sha, endung), "rb") as f:
                    roh = f.read()
            except OSError:
                log.warning("Datei %s… fehlt in der Ablage – nicht hochgeladen", sha[:12])
                continue
            if hashlib.sha256(roh).hexdigest() != sha:
                log.warning("Datei %s… passt nicht zur Prüfsumme – nicht hochgeladen", sha[:12])
                continue
            teile = [roh[i:i + TEIL] for i in range(0, len(roh), TEIL)] or [b""]
            self.sp.ausfuehren([("DELETE FROM datei_teil WHERE sha = ?", [sha])])
            for i in range(0, len(teile), TEILE_JE_ANFRAGE):
                self.sp.ausfuehren([("INSERT INTO datei_teil (sha, nr, inhalt) VALUES (?, ?, ?)",
                                     [sha, i + j, base64.b64encode(t).decode("ascii")])
                                    for j, t in enumerate(teile[i:i + TEILE_JE_ANFRAGE])])
            # erst wenn alle Teile da sind, erfährt die Seite von der Datei
            self.sp.ausfuehren([("INSERT INTO datei (sha, endung, groesse, teile, status, zeit_utc) VALUES (?, ?, ?, ?,"
                                 " 'unterwegs', ?) ON CONFLICT(sha) DO UPDATE SET status = 'unterwegs', teile = excluded.teile,"
                                 " zeit_utc = excluded.zeit_utc", [sha, endung, len(roh), len(teile), db.jetzt()])])
            self.oben[sha] = "unterwegs"
            budget -= len(roh)
            n += 1
        return n + len(weg)

    def hochladen(self, alle=False):
        """Ansichten aller eigenen Projekte unter „<uid>:<weg>“, dazu das Verzeichnis und „zuletzt gesehen“ je Projekt."""
        from . import einstellungen
        t = db.jetzt()
        neu, n = [], 0
        index = alle or time.time() - self.letzt_index >= INDEX_S
        rechner = einstellungen.wert("rechner")
        verzeichnis = []
        fehler_runde = {}                             # A2001: (pid, weg) → Fehlertext dieser Runde
        runde, zahl = [], {}
        from . import stand
        _runde.veraltet = False
        for pid, uid in self.projekte():
            fehler = []
            fassung = stand.fassung()                                     # A2157: vor dem festen Stand – der Stand rechnet auf dieser Verbindung
            with einmal.merken(self.con, schnappschuss=True), stand.leihen(self.con, fassung):   # A2081: alles je Projekt nur einmal
                alle_ansichten = ansichten(self.con, pid, self.sp, fehler)
                eigen = _eigener_eintrag(alle_ansichten, uid)             # A2732: aus dem Stand der Projektliste – nicht noch einmal rechnen
                zahl[uid] = eigen["fuer_dich"] if eigen and "fuer_dich" in eigen else workbench._fuer_dich_zahl(self.con, pid)   # A2181
            runde.append((pid, uid, alle_ansichten, fehler))
        for pid, uid, alle_ansichten, fehler in runde:
            for p in (alle_ansichten.get("/api/projekte") or {}).get("projekte", []):
                if p.get("uid") in zahl:                                   # A2181: online dieselbe Zahl „für dich“ wie am PC
                    p["fuer_dich"] = zahl[p["uid"]]
            if index:
                x = _sicher(fehler, "/api/suchindex", suchindex, self.con, pid)
                if x is not None:
                    alle_ansichten["/api/suchindex"] = x
            for weg, text in fehler:
                fehler_runde[(pid, weg)] = text
            for weg, inhalt in alle_ansichten.items():
                p = _pruef(inhalt)
                if alle or self.bekannt.get(f"{uid}:{weg}") != p:
                    neu.append((f"{uid}:{weg}", json.dumps(inhalt, ensure_ascii=False), p))
            e = (_eigener_eintrag(alle_ansichten, uid)                    # A2732: aus der Projektliste dieser Runde (Stand)
                 or next(x for x in workbench.daten_projekte(self.con, pid, fuer_dich=False)["projekte"] if x["uid"] == uid))   # A2014
            verzeichnis.append(("INSERT INTO projekt (uid, name, farbe, rechner, gesehen_utc, fragen, agenten, halt) VALUES"
                                " (?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT(uid) DO UPDATE SET name = excluded.name, farbe = excluded.farbe,"
                                " rechner = excluded.rechner, gesehen_utc = excluded.gesehen_utc, fragen = excluded.fragen,"
                                " agenten = excluded.agenten, halt = excluded.halt",
                                [uid, e["name"], e["farbe"], rechner, t, e["fragen"], e["agenten"], int(e["halt"])]))
            verzeichnis.append(("INSERT INTO zustand (schluessel, wert) VALUES (?, ?) ON CONFLICT(schluessel)"
                                " DO UPDATE SET wert = excluded.wert", [f"pc_gesehen_utc:{uid}", t]))
        if index:
            self.letzt_index = time.time()
        # A2363: ein Projekt, das während dieser Runde gelöscht wurde (samt Online-Eintrag), nicht wieder hochladen
        geloescht = {uid for _, uid, _, _ in runde} - {r[0] for r in self.con.execute("SELECT uid FROM projekt")}
        if geloescht:
            neu = [x for x in neu if x[0].split(":", 1)[0] not in geloescht]
            verzeichnis = [x for x in verzeichnis if str(x[1][0]).split(":", 1)[-1] not in geloescht]
        for i in range(0, len(neu), 40):             # nicht alles in eine Anfrage (viele Projekte, große Ansichten)
            stueck = neu[i:i + 40]
            self.sp.ausfuehren([("INSERT INTO ansicht (weg, inhalt, pruef, stand_utc) VALUES (?, ?, ?, ?) ON CONFLICT(weg) DO UPDATE"
                                 " SET inhalt = excluded.inhalt, pruef = excluded.pruef, stand_utc = excluded.stand_utc", [w, i_, p, t])
                                for w, i_, p in stueck])
            for w, _, p in stueck:
                self.bekannt[w] = p
            n += len(stueck)
        verzeichnis.append(("INSERT INTO zustand (schluessel, wert) VALUES ('pc_gesehen_utc', ?) ON CONFLICT(schluessel)"
                            " DO UPDATE SET wert = excluded.wert", [t]))          # für Seiten von vor 1.19.0
        from . import benutzer                        # Benutzer ohne Passwort und Geheimnis – die setzt jeder online selbst
        for b in benutzer.fuer_online(self.con):
            verzeichnis.append((benutzer.ONLINE_EINTRAGEN, [b["name"], b["anzeige"], b["email"], b["rolle"], b["gesperrt"], b["projekte"], t]))
        if not self.alt_weg:                          # Ansichten ohne Kennung (vor 1.19.0) – jetzt doppelt: weg
            verzeichnis.append(("DELETE FROM ansicht WHERE weg LIKE '/%'", []))
            self.alt_weg = True
            for w in [w for w in self.bekannt if w.startswith("/")]:
                self.bekannt.pop(w)
        self.sp.ausfuehren(verzeichnis)
        self.verzeichnis_lesen()
        self.fehler_zaehlen(fehler_runde)
        self.nachholen = bool(getattr(_runde, "veraltet", False))   # A2157: ein Stand-Eintrag war älter als die Datenbank
        return n

    def fehler_zaehlen(self, fehler_runde):
        """A2001: Gescheiterte Ansichten zählen. Ins Log nur beim ersten Mal; derselbe Fehler FEHLER_RUNDEN Runden in Folge →
        einmal eine Meldung an den Lead des Projekts (danach still, bis der Fehler weg ist und wiederkommt)."""
        alt = self.fehler
        self.fehler = {}
        for (pid, weg), text in fehler_runde.items():
            n, gemeldet = alt.get((pid, weg, text), (0, False))
            n += 1
            if n == 1:
                log.warning("Synchronisierung: %s übersprungen (Projekt %s): %s", weg, pid, text)
            if n >= FEHLER_RUNDEN and not gemeldet:
                gemeldet = True
                lead = kern.lead(self.con, pid)
                if lead:
                    with db.schreiben(self.con):
                        kern._posten(self.con, pid, "AMW", lead, "meldung",
                                     f"Synchronisierung: {weg} lässt sich seit {n} Runden nicht bauen – übersprungen"[:140],
                                     f"{text}\nDie übrigen Ansichten gehen weiter hoch; online bleibt für {weg} der alte Stand.")
            self.fehler[(pid, weg, text)] = (n, gemeldet)

    def verzeichnis_lesen(self):
        """Alle Projekte im Online-Speicher (auch anderer Rechner) für die Projekt-Auswahl am PC merken."""
        spalten = ("uid", "name", "farbe", "rechner", "gesehen_utc", "fragen", "agenten", "halt")
        zeilen = self.sp.ausfuehren([(f"SELECT {', '.join(spalten)} FROM projekt ORDER BY name", [])])[0]
        VERZEICHNIS["projekte"] = [dict(zip(spalten, z)) for z in zeilen]
        VERZEICHNIS["stand"] = time.time()

    def eingang(self):
        """Neue Zeilen aus dem Briefkasten ausführen – nur die der eigenen Projekte (Kennung), dazu Zeilen ohne Kennung
        (Seite von vor 1.19.0) im ersten Projekt. Gibt die Zahl der bearbeiteten Zeilen zurück."""
        eigene = dict((uid, pid) for pid, uid in self.projekte())
        if not eigene:
            return 0
        platz = ", ".join("?" for _ in eigene)
        zeilen = self.sp.ausfuehren([(f"SELECT id, weg, daten, zeit_utc, projekt FROM eingang WHERE status = 'neu'"
                                      f" AND (projekt IN ({platz}) OR projekt IS NULL OR projekt = '') ORDER BY id LIMIT 20",
                                      list(eigene))])[0]
        for eid, weg, roh, zeit, uid in zeilen:
            eid = int(eid)
            pid = eigene.get(uid) or self.pid
            merkmal = hashlib.sha256(f"{zeit}|{weg}|{roh}".encode("utf-8")).hexdigest()[:24]
            schon = self.con.execute("SELECT ergebnis, merkmal FROM netz_eingang WHERE id = ?", (eid,)).fetchone()
            # gleiche Nummer, anderer Eintrag (neue Online-Datenbank) – alte Zeilen ohne Merkmal gelten nicht als Beleg:
            # abgeholt werden nur Einträge im Status „neu“, erledigte kommen ohnehin nie wieder
            if schon and schon[1] != merkmal:
                self.con.execute("DELETE FROM netz_eingang WHERE id = ?", (eid,))
                schon = None
            if schon:                                  # schon ausgeführt, nur die Rückmeldung fehlte
                status, ergebnis = json.loads(schon[0])
            else:
                try:
                    daten = json.loads(roh)
                    if daten == []:                    # PHP schreibt ein leeres Objekt als []
                        daten = {}
                    if not isinstance(daten, dict):
                        raise aktionen.Ungueltig("Daten")
                    status, ergebnis = "erledigt", aktionen.ausfuehren(self.con, pid, weg, daten, kanal="netz",
                                                                        speicher=self.sp)
                except (aktionen.Ungueltig, kern.AmwFehler, LookupError, ValueError) as e:
                    status, ergebnis = "fehler", {"fehler": str(e) or type(e).__name__}
                self.con.execute("INSERT INTO netz_eingang (id, ergebnis, zeit_utc, merkmal) VALUES (?, ?, ?, ?)",
                                 (eid, json.dumps([status, ergebnis], ensure_ascii=False), db.jetzt(), merkmal))
                log.info("Briefkasten #%s %s → %s", eid, weg, status)
                if weg == "/api/dokument/neu":
                    self.hoch_weg(roh)
            self.sp.ausfuehren([("UPDATE eingang SET status = ?, ergebnis = ?, erledigt_utc = ? WHERE id = ?",
                                 [status, json.dumps(ergebnis, ensure_ascii=False), db.jetzt(), eid])])
        if any(w == "/api/dokument/neu" for _, w, _, _, _ in zeilen):
            self.oben_laden()                          # die Seite hat ihre Kopie schon abgelegt – nicht noch einmal hochladen
        return len(zeilen)

    def gespraeche(self):
        """Gesprächsansicht online nur auf Wunsch: Die Seite setzt beim Abruf zustand „gespraech:<Agent>“ (Zeit). Solange
        der Wunsch jünger als GESPRAECH_S ist, hält der PC die Ansicht aktuell (nur Text, Werkzeugnamen, Geheimnisse
        verdeckt); danach löscht er sie wieder. Rückgabe: Zahl der geänderten Ansichten."""
        from . import gespraech
        grenze = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(seconds=GESPRAECH_S)).strftime("%Y-%m-%dT%H:%M:%SZ")
        eigene = dict((uid, pid) for pid, uid in self.projekte())
        # Schlüssel „gespraech:<uid>:<Kennung>“; ältere ohne Kennung des Projekts räumt der Rechner des ersten Projekts weg
        zeilen = self.sp.ausfuehren([("SELECT schluessel, wert FROM zustand WHERE schluessel LIKE 'gespraech:%'", [])])[0]
        bekannt = {(uid, k) for uid, pid in eigene.items()
                   for (k,) in self.con.execute("SELECT kennung FROM agent WHERE projekt_id = ?", (pid,))}
        teile = {s: tuple(s.split(":", 2)[1:]) if s.count(":") == 2 else (None, s[10:]) for s, _ in zeilen}
        wunsch = {teile[s] for s, w in zeilen if str(w) >= grenze and teile[s] in bekannt}
        anw = [("DELETE FROM zustand WHERE schluessel = ?", [s]) for s, w in zeilen
               if teile[s] not in wunsch and (teile[s][0] in eigene or teile[s][0] is None)]
        for schl in [w for w in self.bekannt if ":/api/gespraech?kennung=" in w]:
            uid, weg = schl.split(":", 1)
            if uid in eigene and (uid, weg.split("=", 1)[1]) not in wunsch:
                anw.append(("DELETE FROM ansicht WHERE weg = ?", [schl]))
                self.bekannt.pop(schl)
        t, n = db.jetzt(), len(anw)
        for uid, k in sorted(wunsch):
            weg = f"{uid}:/api/gespraech?kennung={k}"
            try:
                d = gespraech.daten(self.con, eigene[uid], k, online=True)
            except (OSError, kern.AmwFehler, LookupError) as e:
                d = {"kennung": k, "eintraege": [], "fehler": str(e)}
            for x in ("ab", "vor", "sitzungen"):
                d.pop(x, None)
            p = _pruef(d)
            if self.bekannt.get(weg) != p:
                anw.append(("INSERT INTO ansicht (weg, inhalt, pruef, stand_utc) VALUES (?, ?, ?, ?) ON CONFLICT(weg) DO UPDATE"
                            " SET inhalt = excluded.inhalt, pruef = excluded.pruef, stand_utc = excluded.stand_utc",
                            [weg, json.dumps(d, ensure_ascii=False), p, t]))
                self.bekannt[weg] = p
                n += 1
        if anw:
            self.sp.ausfuehren(anw)
        return n

    def hoch_weg(self, daten):
        """Teile eines Uploads im Speicher löschen – nach dem Übernehmen und auch, wenn er nicht übernommen wurde."""
        try:
            hid = str(json.loads(daten).get("hoch") or "")
        except (ValueError, AttributeError):
            return
        if re.fullmatch(r"[0-9a-f]{32}", hid):
            self.sp.ausfuehren([("DELETE FROM hoch_teil WHERE id = ?", [hid]), ("DELETE FROM hoch WHERE id = ?", [hid])])

    def schritt(self, geaendert):
        """Ein Durchgang der Schleife; `geaendert`: die lokale Datenbank hat sich seit dem letzten Mal geändert. True = die
        Änderung ist oben (False auch, wenn eine Ansicht aus einem veralteten Stand kam – dann bleibt sie offen)."""
        jetzt = time.time()
        sofort = bool(self.eingang())               # der Mensch wartet online auf das Ergebnis: nicht auf den Takt warten
        if sofort:
            geaendert = True
        self.gespraeche()
        if jetzt - self.letzt_oben >= PULS_S:       # die Seite meldet eine verlorene Kopie ab – dann neu hochladen
            self.oben_laden()
        self.dateien()
        if (geaendert and (sofort or jetzt - self.letzt_hoch >= HOCH_S)) or jetzt - self.letzt_puls >= PULS_S:
            self.hochladen()
            self.letzt_hoch = self.letzt_puls = jetzt
            return not self.nachholen                # A2157: veralteter Stand → offen bleiben, nach HOCH_S noch einmal
        return False


def schleife(stop=None):
    """Eigener Faden im Dienst: eigene Verbindung, Netzfehler halten den Wecker nie auf."""
    sp = speicher_aus_zugang()
    if sp is None:
        return
    con = db.verbinde()
    ab = Abgleich(con, sp)
    stand, offen = None, False
    from . import herzschlag
    while not (stop and stop.is_set()):
        t0, fehler = time.time(), None
        try:
            if not ab.bekannt and ab.letzt_puls == 0:
                ab.schema()
            v = con.execute("PRAGMA data_version").fetchone()[0]
            offen = offen or v != stand
            stand = v
            with anfragezeit.taetig("Abgleich"):           # A2680: Messung der Seitenanfragen nennt es als gleichzeitig
                if ab.schritt(offen):
                    offen = False
        except Exception as e:                       # Netz weg, Turso gesperrt …: nur protokollieren
            log.warning("Synchronisierung: %s: %s", type(e).__name__, e)
            herzschlag.schlag("synchronisierung", time.time() - t0, e)
            time.sleep(60)
        else:
            herzschlag.schlag("synchronisierung", time.time() - t0)   # A1655
        time.sleep(EINGANG_S)


def starten():
    if speicher_aus_zugang() is None:
        return None
    f = threading.Thread(target=schleife, name="abgleich", daemon=True)
    f.start()
    return f
