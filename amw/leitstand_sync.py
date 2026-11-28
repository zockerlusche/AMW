"""A2226 (Lücke aus D2179): Daten für den Leitstand v4 – Zeit der letzten erfolgreichen Online-Synchronisierung und ihr Zustand.

Nur lesend: Die Synchronisierung (amw/abgleich.py) meldet je Runde einen Herzschlag „synchronisierung“ (amw/herzschlag.py) –
ohne Fehler, wenn die Runde gelang, mit Fehler, wenn nicht. Dieses Modul liest nur die Gesundheit des Herzschlags und
schreibt nichts. Es liefert Werte, keine sichtbaren Texte (die baut die Seite).

daten(jetzt=None, gesund=None) → {"zustand", "letzte_utc", "alter_s", "grenze_s", "fehler_seit_utc"}
- zustand: "ok" (letzte Runde gelungen, jünger als die Grenze), "verspaetet" (letzter Erfolg älter als die Grenze, oder der
  Dienst schreibt seinen Herzschlag nicht mehr), "fehler" (die letzte Runde ging schief), "aus" (keine Synchronisierung in
  diesem Dienst, z. B. ohne Online-Speicher, oder noch keine Runde).
- letzte_utc: Zeit der letzten erfolgreichen Synchronisierung (UTC, „YYYY-MM-DDTHH:MM:SSZ“), None wenn keine bekannt.
  Der Herzschlag behält nur die letzte Runde – nach einem Fehler gilt der zuletzt in diesem Prozess gesehene Erfolg.
- alter_s: Sekunden seit letzte_utc (None ohne letzte_utc).
- grenze_s: ab wann die Synchronisierung als verspätet gilt (die Grenze des Herzschlags, 900 s).
- fehler_seit_utc: Zeit der fehlgeschlagenen letzten Runde, sonst None.
"""
import datetime
import threading
import time

from . import herzschlag

TEIL = "synchronisierung"
OK, VERSPAETET, FEHLER, AUS = "ok", "verspaetet", "fehler", "aus"

_sperre = threading.Lock()
_letzter_erfolg = {"zeit": None}      # zuletzt gesehener Erfolg (Sekunden seit 1970) – überbrückt eine Runde mit Fehler


def grenze_s():
    return herzschlag.TEILE.get(TEIL, ("", 900))[1]


def _utc(t):
    if t is None:
        return None
    return datetime.datetime.fromtimestamp(t, datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _merken(t):
    with _sperre:
        if t is not None and (_letzter_erfolg["zeit"] is None or t > _letzter_erfolg["zeit"]):
            _letzter_erfolg["zeit"] = t
        return _letzter_erfolg["zeit"]


def daten(jetzt=None, gesund=None):
    """Zustand und Zeit der letzten erfolgreichen Synchronisierung – Aufbau: Kopf dieses Moduls. gesund: herzschlag.gesundheit()
    (für Tests oder wenn der Aufrufer sie schon hat)."""
    jetzt = time.time() if jetzt is None else jetzt
    gesund = herzschlag.gesundheit(jetzt) if gesund is None else gesund
    grenze = grenze_s()
    e = next((t for t in (gesund or {}).get("teile") or [] if t.get("teil") == TEIL), None)
    aus = {"zustand": AUS, "letzte_utc": None, "alter_s": None, "grenze_s": grenze, "fehler_seit_utc": None}
    if not e or e.get("zustand") == "aus" or not e.get("runden") or e.get("alter_s") is None:
        letzte = _merken(None)
        if letzte is not None:                            # früher schon gesehen, jetzt nicht mehr lesbar: verspätet melden
            alter = max(0, int(jetzt - letzte))
            return {**aus, "zustand": VERSPAETET if alter > grenze else AUS, "letzte_utc": _utc(letzte), "alter_s": alter}
        return aus
    runde = jetzt - int(e["alter_s"])                     # Zeit der letzten Runde (auf die Sekunde)
    if e.get("fehler"):
        letzte = _merken(None)
        alter = None if letzte is None else max(0, int(jetzt - letzte))
        return {**aus, "zustand": FEHLER, "letzte_utc": _utc(letzte), "alter_s": alter, "fehler_seit_utc": _utc(runde)}
    letzte = _merken(runde)
    if letzte is None:                                    # nach _merken(runde) nie None – nur für die Typprüfung
        letzte = runde
    alter = max(0, int(jetzt - letzte))
    alt = alter > grenze or (gesund or {}).get("quelle") == "alt"
    return {**aus, "zustand": VERSPAETET if alt else OK, "letzte_utc": _utc(letzte), "alter_s": alter}


def _zuruecksetzen():
    """Nur für Tests."""
    with _sperre:
        _letzter_erfolg["zeit"] = None
