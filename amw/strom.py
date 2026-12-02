"""Die Seite bekommt Änderungen geschickt, statt alle 15 s zu fragen (A2156, D1834 v3 §5, D2667 §8; Server-Sent Events).

GET /api/strom?projekt=… bleibt offen. Ein Wächter-Faden (einer für alle Verbindungen) bringt je Sekunde die Ansichten der Projekte,
für die jemand zuhört, über den fertigen Stand (amw/stand.py, auffrischen) auf den neuesten Stand – gerechnet wird dabei höchstens so
oft wie für Leser (alle RUHE_S, bei neuer Minute, nach eigener Handlung) und nur hier, nicht im Abruf der Seite. Hat sich der Inhalt
einer Ansicht geändert (Merkmal), geht an alle Zuhörer des Projekts eine Zeile `event: stand` {projekt, ansicht, nr}; die Seite holt
dann wie bisher. Sonst alle PULS_S ein `event: puls` – daran merkt die Seite, dass der Strom steht, und der Dienst, dass sie noch da ist
(abgerissene Verbindungen fallen beim nächsten Schreiben auf).

Grenzen und Rückweg (D1834 §7): höchstens HOECHSTENS Verbindungen; wer darüber kommt, bekommt 204 und fragt wie bisher. Schalter
„seite_push“ (amw pc einstellen seite_push=aus) oder Stand aus: 204, die Seite fragt alle 15 s wie bisher. Die Online-Seite fragt
weiter ab (D1834 §5). Liest nur, schreibt nichts.
"""
import json
import os
import queue
import threading
import time
from typing import Optional

from . import stand

ANSICHTEN = ("start", "leitstand", "leitstand_system")      # was die Seite im Takt holt (/api/start, Leitstand)
PRUEF_S = 1.0                                                # so oft sieht der Wächter nach (je Ansicht: eine Fassungs-Abfrage)
PULS_S = 10.0                                                # die Seite gilt nach 20 s Stille als getrennt (zwei verpasste Pulse)
HOECHSTENS = 60
_ENDE = object()

_schloss = threading.Lock()
_hoerer: dict[int, list[queue.Queue]] = {}                   # Projekt -> Warteschlangen der offenen Verbindungen
_merkmal: dict[tuple, str] = {}                              # (Projekt, Ansicht) -> zuletzt gemeldeter Inhalt
_waechter: Optional[threading.Thread] = None


def _zahl(name, vorgabe):
    try:
        return float(os.environ.get(name) or vorgabe)
    except ValueError:
        return vorgabe


def an() -> bool:
    """Schalter „seite_push“ und der Stand müssen an sein – ohne fertigen Stand ließe der Strom bei jeder Änderung alle rechnen."""
    from . import einstellungen
    if os.environ.get("AMW_STROM") == "aus":                 # Tests (abschotten): Seiten fragen wie bisher
        return False
    try:
        schalter = bool(einstellungen.wert("seite_push"))
    except (KeyError, ValueError):
        schalter = True
    return schalter and stand.an()


def verbindungen() -> int:
    with _schloss:
        return sum(len(v) for v in _hoerer.values())


def anmelden(pid: int) -> Optional[queue.Queue]:
    """Neue Verbindung für das Projekt; None, wenn schon HOECHSTENS offen sind."""
    global _waechter
    with _schloss:
        if sum(len(v) for v in _hoerer.values()) >= int(_zahl("AMW_STROM_HOECHSTENS", HOECHSTENS)):
            return None
        q: queue.Queue = queue.Queue(maxsize=50)
        _hoerer.setdefault(pid, []).append(q)
        if _waechter is None or not _waechter.is_alive():
            _waechter = threading.Thread(target=_wachen, name="strom-waechter", daemon=True)
            _waechter.start()
    return q


def abmelden(pid: int, q: queue.Queue) -> None:
    with _schloss:
        liste = _hoerer.get(pid, [])
        if q in liste:
            liste.remove(q)
        if not liste:
            _hoerer.pop(pid, None)
            for k in [k for k in _merkmal if k[0] == pid]:
                del _merkmal[k]


def trennen() -> None:
    """Alle Verbindungen beenden (Tests: Abriss; die Seiten verbinden von selbst neu)."""
    with _schloss:
        for liste in _hoerer.values():
            for q in liste:
                _legen(q, _ENDE)


def _legen(q: queue.Queue, x) -> None:
    try:
        q.put_nowait(x)
    except queue.Full:
        pass                                                 # die Seite holt ohnehin alles neu – eine verlorene Meldung schadet nicht


def runde() -> int:
    """Eine Runde des Wächters: je Projekt mit Zuhörern und je Ansicht auffrischen; geänderter Inhalt → Meldung. Rückgabe: Zahl der
    Meldungen. Die erste Runde für ein Projekt merkt sich nur den Inhalt (die Seite holt beim Verbinden ohnehin einmal)."""
    with _schloss:
        pids = list(_hoerer)
    gemeldet = 0
    for pid in pids:
        for ansicht in ANSICHTEN:
            try:
                x = stand.auffrischen(pid, ansicht)
            except Exception:
                continue                                     # ein Fehler im Baustein steht in `fehlt`; hier nur nicht stehen bleiben
            if x is None:
                continue
            nr, merkmal = x
            with _schloss:
                alt = _merkmal.get((pid, ansicht))
                if pid not in _hoerer:
                    continue
                _merkmal[(pid, ansicht)] = merkmal
                ziele = list(_hoerer[pid]) if alt is not None and alt != merkmal else []
            for q in ziele:
                _legen(q, {"projekt": pid, "ansicht": ansicht, "nr": nr})
            gemeldet += bool(ziele)
    return gemeldet


def _wachen() -> None:
    global _waechter
    while True:
        with _schloss:
            if not _hoerer:
                _waechter = None
                return
        try:
            runde()
        except Exception:
            pass
        time.sleep(_zahl("AMW_STROM_PRUEF_S", PRUEF_S))


def _schreiben(h, art: str, daten: dict) -> None:
    h.wfile.write(f"event: {art}\ndata: {json.dumps(daten)}\n\n".encode("utf-8"))
    h.wfile.flush()


def senden(h, pid: int) -> None:
    """Antwort auf GET /api/strom (h: der Handler der Workbench, Prüfung von Rechner und Host schon geschehen)."""
    q = anmelden(pid) if an() else None
    if q is None:
        h._code = 204
        h.send_response(204)                                 # EventSource verbindet danach nicht neu – die Seite fragt wie bisher
        h.send_header("Cache-Control", "no-store")
        h.end_headers()
        return
    h._code = 200
    try:
        h.send_response(200)
        h.send_header("Content-Type", "text/event-stream; charset=utf-8")
        h.send_header("Cache-Control", "no-store")
        h.send_header("X-Content-Type-Options", "nosniff")
        h.end_headers()
        h.wfile.write(b"retry: 3000\n\n")                    # nach einem Abriss (Neustart des Dienstes) in 3 s neu verbinden
        puls = _zahl("AMW_STROM_PULS_S", PULS_S)
        _schreiben(h, "hallo", {"projekt": pid, "puls_s": puls})
        while True:
            try:
                x = q.get(timeout=puls)
            except queue.Empty:
                x = None
            if x is _ENDE:
                break
            _schreiben(h, "stand" if x else "puls", x or {})
    except OSError:
        pass                                                 # die Seite ist weg (Tab zu, Rechner im Schlaf, Netz)
    finally:
        abmelden(pid, q)
