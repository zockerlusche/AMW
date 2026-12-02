"""Der fertige Stand je Projekt und Ansicht (A2154, D1834 v3 Weg A): der Dienst rechnet eine Ansicht höchstens einmal je Änderung,
alle Leser bekommen denselben fertigen Eintrag.

Eine Ansicht besteht aus Bausteinen – reinen Lesefunktionen f(con, pid) -> JSON, angemeldet mit @baustein(ansicht, name, tabellen, zeit).
Das Ergebnis eines Bausteins ist ein Schlüssel der Antwort; die Antworten bleiben Schlüssel für Schlüssel wie bisher, dazu `_stand`.
Zeitklassen: „fest“ (nur Tabellen), „minute“ (Tabellen und Uhr/Datei/Prozess), „abruf“ (bei jedem Abruf, billig, ohne Rechnung).
Format und Regeln für Bausteine: Dokument „A2154 Format des fertigen Stands“.

Fassung 1 (Schnittstelle): lesen() rechnet noch bei jedem Abruf (quelle „frisch“) – das Format gilt schon, Bausteine lassen sich anmelden.
"""
from typing import Any, Callable

from . import db

ZEITKLASSEN = ("fest", "minute", "abruf")
QUELLEN = ("stand", "gerechnet", "frisch")

# ansicht -> {name: Baustein}; Reihenfolge der Anmeldung = Reihenfolge der Schlüssel
BAUSTEINE: dict[str, dict[str, "Baustein"]] = {}


class Baustein:
    __slots__ = ("ansicht", "name", "f", "tabellen", "zeit")

    def __init__(self, ansicht: str, name: str, f: Callable, tabellen: tuple, zeit: str):
        self.ansicht, self.name, self.f, self.tabellen, self.zeit = ansicht, name, f, tabellen, zeit


def baustein(ansicht: str, name: str, tabellen=(), zeit: str = "fest"):
    """Meldet f(con, pid) als Baustein `name` der Ansicht `ansicht` an. tabellen: alle Tabellen, die f liest (auch über Aufrufe)."""
    if zeit not in ZEITKLASSEN:
        raise ValueError(f"Zeitklasse {zeit!r}: {', '.join(ZEITKLASSEN)}")
    if name.startswith("_") or name == "fehlt":
        raise ValueError(f"Name {name!r} ist belegt")

    def anmelden(f):
        teil = BAUSTEINE.setdefault(ansicht, {})
        if name in teil and teil[name].f is not f:
            raise ValueError(f"Baustein {ansicht}/{name} gibt es schon")
        teil[name] = Baustein(ansicht, name, f, tuple(tabellen), zeit)
        return f
    return anmelden


def _rechnen(con, pid, bausteine) -> tuple[dict, list]:
    """Alle Bausteine rechnen; ein Fehler macht nur seinen Schlüssel zu None und steht in `fehlt`."""
    aus, fehlt = {}, []
    for b in bausteine:
        try:
            aus[b.name] = b.f(con, pid)
        except Exception:                                    # ein Baustein bricht die Ansicht nicht ab (wie leitstand.system)
            aus[b.name] = None
            fehlt.append(b.name)
    return aus, fehlt


_nr = 0


def _naechste_nr() -> int:
    global _nr
    _nr += 1
    return _nr


def lesen(con, pid, ansicht: str) -> dict[str, Any]:
    """Die Antwort der Ansicht: Ergebnisse aller Bausteine, `fehlt` (nur wenn etwas fehlt) und `_stand`."""
    teil = BAUSTEINE.get(ansicht)
    if teil is None:
        raise LookupError(ansicht)
    aus, fehlt = _rechnen(con, pid, teil.values())
    if fehlt:
        aus["fehlt"] = fehlt
    aus["_stand"] = {"nr": _naechste_nr(), "gerechnet_utc": db.jetzt(), "quelle": "frisch"}
    return aus
