"""Der fertige Stand je Projekt und Ansicht (A2154, D1834 v3 Weg A): der Dienst rechnet eine Ansicht höchstens einmal je Änderung,
alle Leser bekommen denselben fertigen Eintrag.

Eine Ansicht besteht aus Bausteinen – reinen Lesefunktionen f(con, pid), angemeldet mit @baustein(ansicht, name, zeit=…). Das
Ergebnis eines Bausteins ist ein Schlüssel der Antwort (oder mehrere: schluessel=(…), dann liefert f ein dict mit genau diesen).
Die Antworten bleiben Schlüssel für Schlüssel wie bisher, dazu `_stand` (nr, gerechnet_utc, quelle). Format: Dokument D2667.

Zeitklassen:
- „fest“: hängt nur an der Datenbank – gilt, bis sich dort etwas ändert.
- „minute“: Datenbank und Uhr/Datei/Prozess – gilt höchstens bis zur nächsten Minute.
- „abruf“: bei jedem Abruf (billig, Speicher/Datei/Uhr, keine Rechnung).

Gültig ist ein Eintrag, solange die Datenbank unverändert ist: PRAGMA data_version an einer eigenen, dauerhaften Verbindung zählt
jede fremde Übergabe (Agenten, Wächter, die Schreib-Anfragen des Dienstes) – nie nach Zeit. Hat sich etwas geändert, wird neu
gerechnet, höchstens alle RUHE_S je Ansicht (die Puls-Schreiber ändern laufend); bis dahin kommt sofort der letzte Eintrag. Nach einer
eigenen Handlung der Seite (handlung(), jede Schreib-Anfrage) wartet der nächste Abruf auf genau eine neue Rechnung. Es rechnet je
Eintrag ein Faden; wer währenddessen kommt, bekommt den letzten Eintrag – oder wartet, wenn es keinen gibt.
Schalter „stand“ (Einstellungen) aus: jeder Abruf rechnet wie bisher, quelle „frisch“.
"""
import copy
import hashlib
import json
import os
import sqlite3
import threading
import time
from typing import Any, Callable, Optional

from . import db

ZEITKLASSEN = ("fest", "minute", "abruf")
QUELLEN = ("stand", "gerechnet", "frisch")
RUHE_S = 10                                    # höchstens so oft je Ansicht neu rechnen, solange sich nur „irgendwas“ ändert

# ansicht -> {name: Baustein}; Reihenfolge der Anmeldung = Reihenfolge der Schlüssel
BAUSTEINE: dict[str, dict[str, "Baustein"]] = {}


class Baustein:
    __slots__ = ("ansicht", "name", "f", "zeit", "teil")

    def __init__(self, ansicht: str, name: str, f: Callable, zeit: str, teil: bool):
        self.ansicht, self.name, self.f, self.zeit, self.teil = ansicht, name, f, zeit, teil


def baustein(ansicht: str, name: str, zeit: str = "fest", teil: bool = False, tabellen=None):
    """Meldet f(con, pid) als Baustein `name` der Ansicht `ansicht` an: sein Ergebnis ist der Schlüssel `name` der Antwort.
    teil=True: f liefert ein dict, dessen Schlüssel in die Antwort kommen (für bestehende Abrufe, die mehrere Schlüssel aus einer
    Rechnung liefern, z. B. /api/start). tabellen: zur Auskunft, welche Tabellen f liest – gültig ist ein Eintrag ohnehin nur,
    solange die Datenbank unverändert ist."""
    if zeit not in ZEITKLASSEN:
        raise ValueError(f"Zeitklasse {zeit!r}: {', '.join(ZEITKLASSEN)}")
    if name.startswith("_") or name == "fehlt":
        raise ValueError(f"Name {name!r} ist belegt")

    def anmelden(f):
        ansicht_ = BAUSTEINE.setdefault(ansicht, {})
        if name in ansicht_ and ansicht_[name].f is not f:
            raise ValueError(f"Baustein {ansicht}/{name} gibt es schon")
        ansicht_[name] = Baustein(ansicht, name, f, zeit, teil)
        return f
    return anmelden


def _rechnen(con, pid, bausteine) -> tuple[dict, list]:
    """Bausteine rechnen: {name: Ergebnis}; ein Fehler macht nur sein Ergebnis zu None und steht in `fehlt` (wie leitstand.system)."""
    aus, fehlt = {}, []
    for b in bausteine:
        try:
            wert = b.f(con, pid)
            if b.teil and not isinstance(wert, dict):
                raise ValueError(f"{b.ansicht}/{b.name}: teil=True liefert ein dict")
            aus[b.name] = wert
        except Exception:
            aus[b.name] = None
            fehlt.append(b.name)
    return aus, fehlt


def _zusammensetzen(teil: dict, ergebnisse: dict) -> dict:
    """Antwort in der Reihenfolge der Anmeldung; teil-Bausteine geben ihre Schlüssel dazu, gescheiterte nichts."""
    aus = {}
    for b in teil.values():
        wert = ergebnisse.get(b.name)
        if b.teil:
            aus.update(wert or {})
        else:
            aus[b.name] = wert
    return aus


# --- Zustand des Dienstes ------------------------------------------------------------------------------------------------------
_schloss = threading.Lock()                    # schützt _nr, _handlung, _speicher, _schloesser, die Wach-Verbindung
_nr = 0
_handlung = 0
_speicher: dict[tuple, "Eintrag"] = {}
_schloesser: dict[tuple, threading.Lock] = {}
_wache: Optional[sqlite3.Connection] = None
_wache_pfad: Optional[str] = None


class Eintrag:
    __slots__ = ("nr", "fassung", "minute", "handlung", "gerechnet", "gerechnet_utc", "daten", "fehlt", "merkmal")

    def __init__(self, nr, fassung, minute, handlung, daten, fehlt):
        self.nr, self.fassung, self.minute, self.handlung = nr, fassung, minute, handlung
        self.gerechnet, self.gerechnet_utc, self.daten, self.fehlt = time.time(), db.jetzt(), daten, fehlt
        # A2156: Merkmal des Inhalts – der Strom der Seite (amw/strom.py) meldet nur, wenn sich der Inhalt wirklich geändert hat
        self.merkmal = hashlib.sha1(json.dumps([daten, fehlt], sort_keys=True, default=str).encode("utf-8")).hexdigest()


def handlung() -> None:
    """Die Seite hat etwas getan (Schreib-Anfrage): der nächste Abruf jeder Ansicht wartet auf eine neue Rechnung."""
    global _handlung
    with _schloss:
        _handlung += 1


def aktuelle_nr() -> int:
    return _nr


def leeren() -> None:
    """Alles vergessen (Tests, Wechsel der Datenbank)."""
    global _wache, _wache_pfad
    with _schloss:
        _speicher.clear()
        _schloesser.clear()
        if _wache is not None:
            _wache.close()
        _wache, _wache_pfad = None, None


_ohne_wache = 0


def _fassung() -> int:
    """Zähler der fremden Übergaben an die Datenbank (PRAGMA data_version an einer eigenen Verbindung), ohne Abfrage am Abruf.
    AMW_STAND_WACHE=aus (Tests): keine dauerhafte Verbindung – jede Fassung ist neu, jeder Abruf rechnet wie bisher (sonst hielte
    sie die Probe-Datenbank offen, und Windows könnte sie am Ende des Tests nicht löschen); test_stand schaltet die Wache an."""
    global _wache, _wache_pfad, _ohne_wache
    if os.environ.get("AMW_STAND_WACHE") == "aus":
        with _schloss:
            _ohne_wache -= 1
            return _ohne_wache
    pfad = db.db_pfad()
    with _schloss:
        if _wache is None or _wache_pfad != pfad:
            if _wache is not None:
                _wache.close()
            _speicher.clear()
            _wache = sqlite3.connect(f"file:{pfad}?mode=ro", uri=True, check_same_thread=False)
            _wache_pfad = pfad
        return _wache.execute("PRAGMA data_version").fetchone()[0]


def _minute() -> str:
    return time.strftime("%Y%m%d%H%M", time.gmtime())


def an() -> bool:
    from . import einstellungen
    try:
        return bool(einstellungen.wert("stand"))
    except (KeyError, ValueError):
        return True


def _ruhe_s() -> float:
    try:
        return float(os.environ.get("AMW_STAND_RUHE_S", RUHE_S))
    except ValueError:
        return RUHE_S


def _frisch_rechnen(pid, bausteine) -> tuple[dict, list]:
    """Auf einer eigenen Verbindung mit festem Stand rechnen. Die Fassung ist vorher gelesen: kommt dazwischen etwas dazu, hat der
    Eintrag neuere Daten als seine Fassung sagt – der nächste Abruf rechnet dann noch einmal (nie umgekehrt: nie alte Daten unter
    neuer Fassung, wie auf der Verbindung der Anfrage, deren Stand schon vorher begann)."""
    from . import einmal
    con = db.verbinde(nur_lesen=True)
    try:
        with einmal.merken(con, schnappschuss=True):
            return _rechnen(con, pid, bausteine)
    finally:
        con.close()


def _eintrag(pid, ansicht, klasse, bausteine, warten=False, ruhe_s=None) -> tuple["Eintrag", str]:
    """Der Eintrag (Projekt, Ansicht, Zeitklasse). warten=True (der Wächter des Stroms): selbst rechnen, wenn er nicht mehr gilt.
    Ein Leser wartet nur, wenn es keinen Eintrag gibt oder nach einer eigenen Handlung; ist nur die Minute neu, bekommt er sofort den
    letzten Eintrag und gerechnet wird im Hintergrund (A2156, Hinweis aus P1165: vorher wartete einmal je Minute ein Abruf)."""
    schluessel = (pid, ansicht, klasse)
    fassung, minute = _fassung(), (_minute() if klasse == "minute" else "")
    with _schloss:
        e, h = _speicher.get(schluessel), _handlung
        schl = _schloesser.setdefault(schluessel, threading.Lock())
    if e is not None and e.fassung == fassung and e.minute == minute and e.handlung == h:
        return e, "stand"
    if e is not None and e.handlung == h:
        if e.minute == minute and time.time() - e.gerechnet < (_ruhe_s() if ruhe_s is None else ruhe_s):
            return e, "stand"                                     # nur „irgendwas“ geändert: der letzte Eintrag, sofort
        if not schl.acquire(blocking=False):
            return e, "stand"                                     # ein anderer Abruf rechnet gerade
        if e.minute != minute and e.fassung == fassung and not warten:
            threading.Thread(target=_im_hintergrund, args=(schluessel, pid, bausteine, fassung, minute, h, schl), daemon=True,
                             name="stand-minute").start()        # das Schloss gibt der Faden frei
            return e, "stand"
    else:
        schl.acquire()                                            # kein Eintrag oder eigene Handlung: auf eine Rechnung warten
    try:
        with _schloss:
            neu = _speicher.get(schluessel)
        if neu is not e and neu is not None and neu.handlung == h and neu.minute == minute:
            return neu, "stand"                                   # während des Wartens gerechnet
        return _ablegen(schluessel, pid, bausteine, fassung, minute, h), "gerechnet"
    finally:
        schl.release()


def _ablegen(schluessel, pid, bausteine, fassung, minute, h) -> "Eintrag":
    global _nr
    daten, fehlt = _frisch_rechnen(pid, bausteine)
    with _schloss:
        _nr += 1
        e = Eintrag(_nr, fassung, minute, h, daten, fehlt)        # Fassung von vor der Rechnung: kam etwas dazu, rechnet der nächste
        _speicher[schluessel] = e
    return e


def _im_hintergrund(schluessel, pid, bausteine, fassung, minute, h, schl) -> None:
    try:
        _ablegen(schluessel, pid, bausteine, fassung, minute, h)
    except Exception:
        pass                                                      # der nächste Abruf versucht es wieder
    finally:
        schl.release()


def hintergrund_warten(grenze_s: float = 10) -> None:
    """Tests: bis keine Rechnung im Hintergrund mehr läuft."""
    ende = time.time() + grenze_s
    while time.time() < ende and any(f.name == "stand-minute" for f in threading.enumerate()):
        time.sleep(0.01)


def auffrischen(pid, ansicht: str, ruhe_s=None) -> Optional[tuple[int, str]]:
    """A2156 (Wächter des Stroms): die Einträge der Ansicht auf den neuesten Stand bringen – gerechnet wird höchstens alle RUHE_S,
    bei neuer Minute oder nach einer eigenen Handlung, wie für Leser; nur rechnet hier der Wächter, nicht der Abruf der Seite. Rückgabe
    (höchste nr, Merkmal des Inhalts ohne „abruf“); None, wenn der Stand aus ist."""
    teil = BAUSTEINE.get(ansicht)
    if teil is None:
        raise LookupError(ansicht)
    if not an():
        return None
    nr, merkmale = 0, []
    for klasse in ("fest", "minute"):
        bs = [b for b in teil.values() if b.zeit == klasse]
        if bs:
            e, _ = _eintrag(pid, ansicht, klasse, bs, warten=True, ruhe_s=ruhe_s)
            nr, merkmale = max(nr, e.nr), merkmale + [e.merkmal]
    return nr, "|".join(merkmale)


def inhalt(pid, ansicht: str) -> dict[str, Any]:
    """A2156: der gespeicherte Inhalt der Ansicht (fest + minute, wie in der Antwort zusammengesetzt, ohne „abruf“) – ohne Rechnung, ohne
    Kopie (nur lesen). Leer, wenn noch nichts gerechnet ist."""
    teil = BAUSTEINE.get(ansicht) or {}
    with _schloss:
        daten = {}
        for klasse in ("fest", "minute"):
            e = _speicher.get((pid, ansicht, klasse))
            if e is not None:
                daten.update(e.daten)
    return _zusammensetzen({k: b for k, b in teil.items() if b.name in daten}, daten)


def lesen(con, pid, ansicht: str) -> dict[str, Any]:
    """Die Antwort der Ansicht: Ergebnisse aller Bausteine (Reihenfolge der Anmeldung), `fehlt` (nur wenn etwas fehlt), `_stand`.
    Die Antwort ist eine eigene Kopie – der Leser darf sie verändern (die Online-Fassung filtert)."""
    global _nr
    teil = BAUSTEINE.get(ansicht)
    if teil is None:
        raise LookupError(ansicht)
    if not an():
        aus, fehlt = _rechnen(con, pid, teil.values())
        with _schloss:
            _nr += 1
            nr = _nr
        info = {"nr": nr, "gerechnet_utc": db.jetzt(), "quelle": "frisch"}
    else:
        aus, fehlt, info = {}, [], {"nr": 0, "gerechnet_utc": "", "quelle": "stand"}
        for klasse in ("fest", "minute"):
            bs = [b for b in teil.values() if b.zeit == klasse]
            if not bs:
                continue
            e, quelle = _eintrag(pid, ansicht, klasse, bs)
            aus.update(copy.deepcopy(e.daten))
            fehlt += e.fehlt
            if e.nr > info["nr"]:
                info["nr"], info["gerechnet_utc"] = e.nr, e.gerechnet_utc
            if quelle == "gerechnet":
                info["quelle"] = "gerechnet"
        a, f = _rechnen(con, pid, [b for b in teil.values() if b.zeit == "abruf"])
        aus.update(a)
        fehlt += f
        if not info["gerechnet_utc"]:                             # nur „abruf“-Bausteine
            info["gerechnet_utc"] = db.jetzt()
    geordnet = _zusammensetzen(teil, aus)
    if fehlt:                                                     # ein teil-Baustein kann schon eine eigene Liste mitbringen
        geordnet["fehlt"] = list(geordnet.get("fehlt") or []) + [b.name for b in teil.values() if b.name in fehlt]
    geordnet["_stand"] = info
    return geordnet
