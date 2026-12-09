"""Ort der Einstellungen dieses PCs und Vorgabe des Datenbank-Pfads (Paket 2729, D2290 Gruppe 3; vorher in einstellungen.py):
wo die Datei liegt (%LOCALAPPDATA%\\amw\\einstellungen.json), wie sie gelesen und ersetzt wird, und wohin die Datenbank
ohne Einstellung zeigt. Gesperrt (abnahme.GESPERRT) – die Felder und ihre Prüfungen in einstellungen.py sind frei.
Kein Import von db – db fragt über einstellungen nach dem Pfad.
"""
import json
import os

WURZEL = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB_STANDARD = os.path.join(WURZEL, "daten", "amw.db")


def pfad():
    return os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"), "amw", "einstellungen.json")


def _datei():
    try:
        with open(pfad(), encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


LESEN_VERSUCHE, LESEN_PAUSE_S = 20, 0.05


def _datei_zum_schreiben():
    """Wie _datei(), aber nie „leer“ aus Versehen (A1703): Gibt es keine Datei, ist das {}. Ist sie gerade gesperrt (ein
    anderer Prozess schreibt oder liest unter Windows), wird kurz erneut gelesen. Bleibt sie unlesbar oder kaputt, wirft das
    – sonst schriebe speichern() nur die neuen Werte und alle anderen wären weg."""
    import time
    fehler = None
    for _ in range(LESEN_VERSUCHE):
        try:
            with open(pfad(), encoding="utf-8") as f:
                roh = f.read()
        except FileNotFoundError:
            return {}
        except OSError as e:                         # gesperrt (Freigabeverletzung) – gleich noch einmal
            fehler = e
            time.sleep(LESEN_PAUSE_S)
            continue
        try:
            d = json.loads(roh) if roh.strip() else None
        except ValueError as e:                      # halb geschrieben? kurz warten, dann gilt es als kaputt
            fehler = e
            time.sleep(LESEN_PAUSE_S)
            continue
        if isinstance(d, dict):
            return d
        fehler = ValueError("kein Objekt")
        time.sleep(LESEN_PAUSE_S)
    raise ValueError(f"Einstellungsdatei {pfad()} nicht lesbar ({fehler}) – nichts gespeichert, damit keine Einstellung verloren geht")


def schreiben(d):
    """Die ganze Datei mit den Werten d ersetzen – über eine Zwischendatei je Prozess; liest gerade jemand (Windows), kurz erneut."""
    os.makedirs(os.path.dirname(pfad()), exist_ok=True)
    tmp = f"{pfad()}.{os.getpid()}.neu"             # je Prozess eine eigene Zwischendatei – zwei Schreiber stören sich nicht
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=2)
    import time
    for versuch in range(LESEN_VERSUCHE):          # liest gerade jemand (Windows), geht das Ersetzen kurz nicht – erneut
        try:
            os.replace(tmp, pfad())
            break
        except PermissionError:
            if versuch == LESEN_VERSUCHE - 1:
                raise
            time.sleep(LESEN_PAUSE_S)
