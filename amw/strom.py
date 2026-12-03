"""Die Seite bekommt Änderungen geschickt, statt alle 15 s zu fragen (A2156, D1834 v3 §5, D2667 §8; Server-Sent Events).

GET /api/strom?projekt=… bleibt offen. Ein Wächter-Faden (einer für alle Verbindungen) bringt je Sekunde die Ansichten der Projekte,
für die jemand zuhört, über den fertigen Stand (amw/stand.py, auffrischen) auf den neuesten Stand – gerechnet wird dabei höchstens so
oft wie für Leser (alle RUHE_S, bei neuer Minute, nach eigener Handlung) und nur hier, nicht im Abruf der Seite. Hat sich der Inhalt
einer Ansicht geändert (Merkmal), geht an alle Zuhörer des Projekts eine Zeile `event: stand` {projekt, ansicht, nr}; die Seite holt
dann wie bisher. Sonst alle PULS_S ein `event: puls` – daran merkt die Seite, dass der Strom steht, und der Dienst, dass sie noch da ist
(abgerissene Verbindungen fallen beim nächsten Schreiben auf).

Herzschlag der AMW (Zusatz Marcel 21:34, Anzeige CCamw3): `event: aufsicht_start` {zeit, nr, takt_s} und `event: aufsicht_ende`
{zeit, nr, dauer_ms, takt_s, taten: {Projekt: Zahl neuer Herzschlag-Zeilen}} je Runde der Aufsicht (der Dienst ruft aufsicht_start/
aufsicht_ende); `event: herzschlag` {projekt, zeile} je neuer Zeile der AMW-Karte (Format leitstand_amw), höchstens 1 s später, am
Ende einer Runde sofort. Die Seite gibt sie als „amw-strom“ an die Anzeige weiter.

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
RUHE_S = 15.0                                                # der Wächter rechnet „start“ höchstens so oft (wie der alte Takt) …
RUHE_LEITSTAND_S = 60.0                                      # … die Leitstand-Ansichten nur so oft – oder gleich, wenn „start“ sich
                                                             # wirklich geändert hat (Messung nach L5240: sonst mehr Rechnungen als alt)
# Werte, die sich mit der Uhr oder dem Puls ändern, ohne dass etwas geschehen ist (Probe zu L5240) – sie zählen nicht als Änderung;
# die Seite holt sie mit dem Netz alle 60 s. Ansicht → Schlüssel → None (ganz) oder Felder der Einträge
FLUECHTIG = {"start": {"rechner": None, "agenten": {"letzter_puls_utc", "gerade_puls"}},
             "leitstand": {"als_naechstes": {"start_utc"}, "jetzt": {"seit_utc", "anteil", "ueber", "still_min"}},
             "leitstand_system": {"plaetze": {"frei_ab_utc"}}}
_ENDE = object()

_schloss = threading.Lock()
_hoerer: dict[int, list[queue.Queue]] = {}                   # Projekt -> Warteschlangen der offenen Verbindungen
_merkmal: dict[tuple, str] = {}                              # (Projekt, Ansicht) -> zuletzt gemeldeter Inhalt
_gesehen: dict[tuple, int] = {}                              # (Projekt, Ansicht) -> nr des Eintrags, dessen Merkmal schon gerechnet ist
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
            _herz_id.pop(pid, None)
            for k in [k for k in _gesehen if k[0] == pid]:
                del _gesehen[k]
            for k in [k for k in stand.ruhe_vorgabe if k[0] == pid]:
                del stand.ruhe_vorgabe[k]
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
    """Eine Runde des Wächters: je Projekt mit Zuhörern und je Ansicht auffrischen; hat sich der Inhalt einer oder mehrerer Ansichten
    geändert, geht EINE Meldung {projekt, ansichten, nr} an das Projekt (die Seite holt dann einmal – L5240: drei Meldungen je
    Änderung lösten drei volle Takte aus). Die erste Runde für ein Projekt merkt sich nur den Inhalt. Rückgabe: Zahl der Meldungen."""
    with _schloss:
        pids = list(_hoerer)
    gemeldet = 0
    for pid in pids:
        neu, nr = [], 0
        start_neu = False
        for ansicht in ANSICHTEN:                           # „start“ zuerst
            ruhe = (_zahl("AMW_STROM_RUHE_S", RUHE_S) if ansicht == "start"
                    else 0.0 if start_neu else _zahl("AMW_STROM_RUHE_LEITSTAND_S", RUHE_LEITSTAND_S))
            try:
                stand.ruhe_vorgabe[(pid, ansicht)] = max(ruhe, _zahl("AMW_STROM_RUHE_S", RUHE_S))
                x = stand.auffrischen(pid, ansicht, ruhe_s=ruhe)
            except Exception:
                continue                                     # ein Fehler im Baustein steht in `fehlt`; hier nur nicht stehen bleiben
            if x is None or _gesehen.get((pid, ansicht)) == x[0]:
                continue                                     # nichts neu gerechnet
            _gesehen[(pid, ansicht)] = x[0]
            m = merkmal(ansicht, stand.inhalt(pid, ansicht))
            with _schloss:
                alt = _merkmal.get((pid, ansicht))
                _merkmal[(pid, ansicht)] = m
            if alt is not None and alt != m:
                neu.append(ansicht)
                nr = max(nr, x[0])
                start_neu = start_neu or ansicht == "start"
        if neu:
            melden("stand", {"projekt": pid, "ansichten": neu, "nr": nr}, pid)
            gemeldet += 1
    return gemeldet + _herzschlag(pids)


# --- Herzschlag der AMW (A2156 Zusatz, Marcel 21:34): Aufsicht Start/Ende und jede neue Herzschlag-Zeile, ohne Abfrage der Seite ----
_herz_id: dict[int, int] = {}                                # Projekt -> höchste schon gemeldete id in plan_ereignis
_herz_schloss = threading.Lock()                             # Wächter und Ende der Aufsicht melden dieselbe Zeile nie zweimal
_aufsicht = {"nr": 0, "start": 0.0, "id": 0}


def _arten():
    from . import leitstand_amw
    return leitstand_amw.ARTEN


def _herzschlag(pids) -> int:
    """Neue Herzschlag-Zeilen (plan_ereignis der Arten der AMW-Karte) je Projekt mit Zuhörern – als `event: herzschlag`
    {projekt, zeile} im Format der Karte (leitstand_amw: zeit, gruppe, art, w, bezug). Die erste Runde für ein Projekt merkt sich nur
    die Stelle. Eine Abfrage je Projekt (nur Zeilen hinter der Stelle)."""
    if not pids:
        return 0
    from . import db
    with _herz_schloss:
        con = db.verbinde(nur_lesen=True)
        try:
            return sum(_herz_projekt(con, pid) for pid in pids)
        finally:
            con.close()


def _herz_projekt(con, pid) -> int:
    from . import leitstand_amw
    arten = leitstand_amw.ARTEN
    ab = _herz_id.get(pid)
    if ab is None:
        _herz_id[pid] = con.execute("SELECT coalesce(max(id), 0) FROM plan_ereignis").fetchone()[0]
        return 0
    zeilen = con.execute(f"SELECT id, zeit_utc, art, text, aufgabe_id FROM plan_ereignis WHERE id > ? AND projekt_id = ?"
                         f" AND art IN ({','.join('?' * len(arten))}) ORDER BY id LIMIT 50", (ab, pid, *arten)).fetchall()
    if not zeilen:
        return 0
    _herz_id[pid] = zeilen[-1]["id"]
    bezug, gemeldet = leitstand_amw._Bezug(con, pid), 0
    for r in zeilen:
        s = leitstand_amw.satz(r["art"], r["text"], r["aufgabe_id"])
        if not s:
            continue
        j = leitstand_amw._j(r["text"]) if (r["text"] or "").startswith("{") else {}
        aid = r["aufgabe_id"] or j.get("aufgabe")
        melden("herzschlag", {"projekt": pid, "zeile": {"zeit": r["zeit_utc"], "gruppe": s[0], "art": s[1], "w": s[2],
                                                         "bezug": bezug(aid, j.get("thema")), "schritt": False}}, pid)
        gemeldet += 1
    return gemeldet


def melden(art: str, daten: dict, pid: Optional[int] = None) -> None:
    """Ein Ereignis an alle Zuhörer (pid: nur die dieses Projekts)."""
    with _schloss:
        ziele = [q for p, liste in _hoerer.items() if pid is None or p == pid for q in liste]
    for q in ziele:
        _legen(q, (art, daten))


def aufsicht_start(con) -> None:
    """Der Dienst beginnt eine Runde der Aufsicht (alle aufsicht_s): `event: aufsicht_start` {zeit, nr, takt_s}."""
    _aufsicht["nr"] += 1
    _aufsicht["start"] = time.time()
    if not verbindungen():
        return
    from . import db
    _aufsicht["id"] = con.execute("SELECT coalesce(max(id), 0) FROM plan_ereignis").fetchone()[0]
    melden("aufsicht_start", {"zeit": db.jetzt(), "nr": _aufsicht["nr"], "takt_s": _takt_s()})


def aufsicht_ende(con) -> None:
    """Die Runde ist fertig: `event: aufsicht_ende` {zeit, nr, dauer_ms, takt_s, taten: {Projekt: Zahl neuer Herzschlag-Zeilen}};
    danach gleich die neuen Zeilen selbst (nicht erst in der nächsten Runde des Wächters)."""
    if not verbindungen() or not _aufsicht["start"]:
        return
    from . import db
    arten = _arten()
    taten = {str(r[0]): r[1] for r in con.execute(f"SELECT projekt_id, count(*) FROM plan_ereignis WHERE id > ?"
                                                  f" AND art IN ({','.join('?' * len(arten))}) GROUP BY projekt_id", (_aufsicht["id"], *arten))}
    melden("aufsicht_ende", {"zeit": db.jetzt(), "nr": _aufsicht["nr"], "dauer_ms": round((time.time() - _aufsicht["start"]) * 1000),
                             "takt_s": _takt_s(), "taten": taten})
    with _schloss:
        pids = list(_hoerer)
    _herzschlag(pids)


def _takt_s() -> float:
    from . import dienst
    return float(getattr(dienst, "AUFSICHT_S", 30) or 30)


def merkmal(ansicht: str, d: dict) -> str:
    """Merkmal des Inhalts ohne die flüchtigen Werte (FLUECHTIG)."""
    import hashlib
    aus = dict(d)
    for k, felder in FLUECHTIG.get(ansicht, {}).items():
        if k not in aus:
            continue
        if felder is None:
            del aus[k]
            continue
        v = aus[k]
        weg = (lambda e: {x: y for x, y in e.items() if x not in felder} if isinstance(e, dict) else e)
        aus[k] = [weg(e) for e in v] if isinstance(v, list) else weg(v)
    return hashlib.sha1(json.dumps(aus, sort_keys=True, default=str).encode("utf-8")).hexdigest()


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
            art, daten = x if x else ("puls", {})
            _schreiben(h, art, daten)
    except OSError:
        pass                                                 # die Seite ist weg (Tab zu, Rechner im Schlaf, Netz)
    finally:
        abmelden(pid, q)
