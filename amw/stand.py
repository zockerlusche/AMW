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
Schalter „stand“ (Einstellungen) aus: jeder Abruf rechnet wie bisher, quelle „frisch“; „stand_aus“ nennt einzelne Ansichten.
"""
import contextlib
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
# A2732 (Bericht D3673): diese Ansichten rechnet nur der Hintergrund-Takt (vorrechnen_runde) – ein Abruf liefert immer den letzten
# fertigen Eintrag und rechnet nie selbst (nur, wenn es noch keinen gibt, und nach einer eigenen Handlung der Seite wie bisher).
# Mit Ruhe 0 (AMW_STAND_RUHE_S=0, nur Tests: schreiben und sofort lesen) rechnet der Abruf wie bisher.
VORRECHNEN = frozenset({"projekte", "start", "projektweg", "betrieb"})
GEFRAGT_S = 600                                # so lange nach dem letzten Abruf hält der Takt ein Paar (Projekt, Ansicht) frisch
VORRECHNEN_S = 1.0                             # so oft sieht der Takt nach (je Paar eine Fassungs-Abfrage, gerechnet wird nur bei Änderung)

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
            import logging
            logging.getLogger("amw.stand").exception("Baustein %s/%s in Projekt %s", b.ansicht, b.name, pid)   # A2528: der Grund
            aus[b.name] = None                                                                                  # steht im Protokoll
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
_teile: dict[tuple, tuple] = {}                # A2158: (pid, name) -> (fassung, handlung, takt, ergebnis) – teure Teile, teil()
_schloesser: dict[tuple, threading.Lock] = {}
# A2156: solange der Strom eine Ansicht frisch hält, lesen Leser mit seiner Ruhe (sonst rechnete der Abruf der Seite nach dem Takt das
# gerade Gerechnete noch einmal). (Projekt, Ansicht) -> Sekunden; setzt und räumt amw/strom.py.
ruhe_vorgabe: dict[tuple, float] = {}
_gefragt: dict[tuple, float] = {}              # A2732: (Projekt, Ansicht) -> Zeit des letzten Abrufs einer vorgerechneten Ansicht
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
        _teile.clear()
        _gefragt.clear()
        _schloesser.clear()
        ruhe_vorgabe.clear()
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
            _teile.clear()
            _wache = sqlite3.connect(f"file:{pfad}?mode=ro", uri=True, check_same_thread=False)
            _wache_pfad = pfad
        return _wache.execute("PRAGMA data_version").fetchone()[0]


_leihe = threading.local()                     # A2157: Verbindung und Fassung, die ein Faden dem Stand leiht (leihen())


@contextlib.contextmanager
def leihen(con, fassung: int):
    """A2157: in diesem Faden rechnet der Stand auf `con` (im Merker mit festem Stand, einmal.merken(schnappschuss=True)) statt
    auf einer eigenen Verbindung – so rechnet die Synchronisierung je Projekt alles nur einmal, auch über Ansichten hinweg.
    fassung: _fassung(), gelesen BEVOR der feste Stand von con begann (nie alte Daten unter neuer Fassung)."""
    alt = getattr(_leihe, "wert", None)
    _leihe.wert = (con, fassung)
    try:
        yield
    finally:
        _leihe.wert = alt


def fassung() -> int:
    """Die Fassung der Datenbank jetzt – für leihen()."""
    return _fassung()


# --- A2158: teure Teile einer Ansicht über den Minutentakt hinweg ------------------------------------------------------------
# Eine Ansicht der Zeitklasse „minute“ rechnet jede Minute neu, auch wenn die Datenbank gleich blieb. Ihre teuren Teile, die nur an
# der Datenbank hängen (oder an ihr und einer gröberen Uhr), merkt sich der Stand je (Projekt, Name): gültig, solange Fassung und
# Handlung dieselben sind wie bei der Rechnung, zu der der Eintrag gehört, und der Takt derselbe ist. Nur innerhalb einer Rechnung
# des Stands; sonst (Schalter „stand“ oder „stand_zeit“ aus, frisch gerechnet) rechnet teil() wie bisher.
TAKTE = ("fest", "viertel", "tag")
_rechnung = threading.local()                  # (fassung, handlung) der Stand-Rechnung, die dieser Faden gerade macht


def _takt(takt: str) -> str:
    if takt == "fest":                                            # nur die Datenbank
        return ""
    if takt == "viertel":                                         # dazu Uhr-Schwellen in Stunden (läuft seit, Ruhe nach „Nicht jetzt“)
        return str(int(time.time() // 900))
    if takt == "tag":                                             # dazu „heute“/„diese Woche“ – Tageswechsel in Ortszeit und UTC
        return time.strftime("%Y-%m-%d") + "|" + time.strftime("%Y-%m-%d", time.gmtime())
    raise ValueError(f"Takt {takt!r}: {', '.join(TAKTE)}")


def zeit_fein() -> bool:
    """Schalter „stand_zeit“ (A2158): aus = jede Minute alles neu (Minutentakt für alle Teile, wie A2154)."""
    from . import einstellungen
    try:
        return bool(einstellungen.wert("stand_zeit"))
    except (KeyError, ValueError):
        return True


def in_rechnung() -> bool:
    """A2857: rechnet dieser Faden gerade eine Ansicht des Stands (dann gelten gemerkte Teile – teil())?"""
    return getattr(_rechnung, "wert", None) is not None and zeit_fein()


def teil(con, pid, name: str, f: Callable, takt: str = "fest"):
    """Ein teurer Teil f(con, pid) einer Ansicht, gemerkt über den Minutentakt hinweg (Takt: TAKTE). Die Antwort ist eine eigene
    Kopie (der Aufrufer darf sie verändern). Außerhalb einer Rechnung des Stands oder mit „stand_zeit“ aus: f(con, pid) wie bisher."""
    r = getattr(_rechnung, "wert", None)
    t = _takt(takt)
    if r is None or not zeit_fein():
        return f(con, pid)
    schluessel = (pid, name)
    with _schloss:
        alt = _teile.get(schluessel)
    if alt is not None and alt[:3] == (r[0], r[1], t):
        return copy.deepcopy(alt[3])
    wert = f(con, pid)                                            # Takt von vor der Rechnung: wechselt er währenddessen, rechnet der nächste
    with _schloss:
        _teile[schluessel] = (r[0], r[1], t, copy.deepcopy(wert))
    return wert


def _minute() -> str:
    return time.strftime("%Y%m%d%H%M", time.gmtime())


def an(ansicht: Optional[str] = None) -> bool:
    """Schalter „stand“ (alle Ansichten); mit `ansicht` auch „stand_aus“ (A2155, D1834 §7: derselbe Schalter je Ansicht)."""
    from . import einstellungen
    try:
        if not einstellungen.wert("stand"):
            return False
        return ansicht is None or ansicht not in (einstellungen.wert("stand_aus") or [])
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
    geliehen = getattr(_leihe, "wert", None)
    if geliehen is not None:                                      # A2157: die Verbindung der Synchronisierung, ihr Merker gilt weiter
        with einmal.merken(geliehen[0], schnappschuss=True):
            return _rechnen(geliehen[0], pid, bausteine)
    con = db.verbinde(nur_lesen=True)
    try:
        with einmal.merken(con, schnappschuss=True):
            return _rechnen(con, pid, bausteine)
    finally:
        con.close()


def _eintrag(pid, ansicht, klasse, bausteine, warten=False, ruhe_s=None) -> tuple["Eintrag", str, bool]:
    """(Eintrag, Quelle, veraltet) für (Projekt, Ansicht, Zeitklasse). warten=True (der Wächter des Stroms): selbst rechnen, wenn er
    nicht mehr gilt. Ein Leser wartet nur, wenn es keinen Eintrag gibt oder nach einer eigenen Handlung; ist nur die Minute neu, bekommt
    er sofort den letzten Eintrag und gerechnet wird im Hintergrund (A2156, Hinweis aus P1165: vorher wartete einmal je Minute ein Abruf).
    Mit geliehener Verbindung (A2157, Synchronisierung) rechnet der Leser selbst, auf ihr. veraltet = der Eintrag ist älter als die
    Datenbank jetzt (Ruhezeit, oder ein anderer rechnet)."""
    schluessel = (pid, ansicht, klasse)
    geliehen = getattr(_leihe, "wert", None)
    fassung, minute = (geliehen[1] if geliehen else _fassung()), (_minute() if klasse == "minute" else "")
    with _schloss:
        e, h = _speicher.get(schluessel), _handlung
        schl = _schloesser.setdefault(schluessel, threading.Lock())
        wache = _wache is not None

    def frisch(x):                                                # neuer: seit Beginn der geliehenen Rechnung schon frisch gerechnet
        return x.fassung == fassung or (geliehen is not None and wache and x.fassung > fassung)
    if ansicht in VORRECHNEN and not warten and _ruhe_s() > 0:   # Ruhe 0 nur in Tests (abschotten): schreiben und sofort lesen
        with _schloss:
            _gefragt[(pid, ansicht)] = time.time()
        if e is not None and e.handlung == h:                     # A2732: nie im Abruf rechnen – den rechnet der Takt
            return e, "stand", not (frisch(e) and e.minute == minute)
    if e is not None and frisch(e) and e.minute == minute and e.handlung == h:
        return e, "stand", False
    if e is not None and e.handlung == h:
        if ruhe_s is None:                                        # A2155: Leser nehmen die Ruhe des Stroms; die Synchronisierung
            ruhe_s = _ruhe_s() if geliehen is not None else max(_ruhe_s(), ruhe_vorgabe.get((pid, ansicht), 0.0))   # (A2157) nicht
        if e.minute == minute and time.time() - e.gerechnet < ruhe_s:
            return e, "stand", True                               # nur „irgendwas“ geändert: der letzte Eintrag, sofort
        if not schl.acquire(blocking=False):
            return e, "stand", not frisch(e)                      # ein anderer Abruf rechnet gerade
        if e.minute != minute and frisch(e) and not warten and geliehen is None:
            threading.Thread(target=_im_hintergrund, args=(schluessel, pid, bausteine, fassung, minute, h, schl), daemon=True,
                             name="stand-minute").start()        # das Schloss gibt der Faden frei
            return e, "stand", False
    else:
        schl.acquire()                                            # kein Eintrag oder eigene Handlung: auf eine Rechnung warten
    try:
        with _schloss:
            neu = _speicher.get(schluessel)
        if neu is not e and neu is not None and neu.handlung == h and neu.minute == minute:
            return neu, "stand", not frisch(neu)                  # während des Wartens gerechnet
        return _ablegen(schluessel, pid, bausteine, fassung, minute, h), "gerechnet", False
    finally:
        schl.release()


def _ablegen(schluessel, pid, bausteine, fassung, minute, h) -> "Eintrag":
    global _nr
    alt = getattr(_rechnung, "wert", None)
    _rechnung.wert = (fassung, h)                                 # A2158: teil() merkt unter derselben Fassung wie der Eintrag
    try:
        daten, fehlt = _frisch_rechnen(pid, bausteine)
    finally:
        _rechnung.wert = alt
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
    if not an(ansicht):
        return None
    nr, merkmale = 0, []
    for klasse in ("fest", "minute"):
        bs = [b for b in teil.values() if b.zeit == klasse]
        if bs:
            e, _, _ = _eintrag(pid, ansicht, klasse, bs, warten=True, ruhe_s=ruhe_s)
            nr, merkmale = max(nr, e.nr), merkmale + [e.merkmal]
    return nr, "|".join(merkmale)


def vorrechnen_runde() -> int:
    """A2732: eine Runde des Hintergrund-Takts – jede vorgerechnete Ansicht, die in den letzten GEFRAGT_S abgerufen wurde, auf den
    neuesten Stand bringen (gerechnet wird nur, wenn sich die Datenbank geändert hat, höchstens alle RUHE_S, bei neuer Minute oder nach
    einer eigenen Handlung). Rückgabe: Zahl der Paare, die geprüft wurden."""
    jetzt = time.time()
    with _schloss:
        for k in [k for k, t in _gefragt.items() if jetzt - t > GEFRAGT_S]:
            del _gefragt[k]
        paare = list(_gefragt)
    for pid, ansicht in paare:
        try:
            auffrischen(pid, ansicht)
        except LookupError:                                       # Ansicht nicht (mehr) angemeldet
            with _schloss:
                _gefragt.pop((pid, ansicht), None)
        except Exception:                                         # noqa: BLE001 – ein Baustein darf den Takt nie anhalten
            import logging
            logging.getLogger("amw.stand").exception("Vorrechnen %s in Projekt %s", ansicht, pid)
    return len(paare)


_vorrechnen_faden: Optional[threading.Thread] = None


def vorrechnen_starten() -> None:
    """A2732: den Hintergrund-Takt starten (einmal je Dienst; der Dienst ruft es beim Start)."""
    global _vorrechnen_faden
    with _schloss:
        if _vorrechnen_faden is not None and _vorrechnen_faden.is_alive():
            return

        def lauf():
            while True:
                try:
                    if an():
                        vorrechnen_runde()
                except Exception:                                 # noqa: BLE001
                    pass
                time.sleep(VORRECHNEN_S)
        _vorrechnen_faden = threading.Thread(target=lauf, name="stand-vorrechnen", daemon=True)
        _vorrechnen_faden.start()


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


def lesen(con, pid, ansicht: str, zustand: Optional[dict] = None) -> dict[str, Any]:
    """Die Antwort der Ansicht: Ergebnisse aller Bausteine (Reihenfolge der Anmeldung), `fehlt` (nur wenn etwas fehlt), `_stand`.
    Die Antwort ist eine eigene Kopie – der Leser darf sie verändern (die Online-Fassung filtert).
    zustand (A2157, Synchronisierung): bekommt "veraltet" – True, wenn ein Eintrag älter ist als die Datenbank jetzt (Ruhezeit
    RUHE_S, oder ein anderer Faden rechnet gerade); dann holt der Leser später nach, statt die Änderung für erledigt zu halten."""
    global _nr
    teil = BAUSTEINE.get(ansicht)
    if teil is None:
        raise LookupError(ansicht)
    if not an(ansicht):
        aus, fehlt = _rechnen(con, pid, teil.values())
        with _schloss:
            _nr += 1
            nr = _nr
        info = {"nr": nr, "gerechnet_utc": db.jetzt(), "quelle": "frisch"}
        if zustand is not None:
            zustand["veraltet"] = False
    else:
        aus, fehlt, info, veraltet = {}, [], {"nr": 0, "gerechnet_utc": "", "quelle": "stand"}, False
        for klasse in ("fest", "minute"):
            bs = [b for b in teil.values() if b.zeit == klasse]
            if not bs:
                continue
            e, quelle, alt = _eintrag(pid, ansicht, klasse, bs)
            veraltet = veraltet or alt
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
        if zustand is not None:
            zustand["veraltet"] = veraltet
    geordnet = _zusammensetzen(teil, aus)
    if fehlt:                                                     # ein teil-Baustein kann schon eine eigene Liste mitbringen
        geordnet["fehlt"] = list(geordnet.get("fehlt") or []) + [b.name for b in teil.values() if b.name in fehlt]
    geordnet["_stand"] = info
    return geordnet
