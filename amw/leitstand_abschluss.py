"""A2231 (Lücke aus D2179): die Abschlussprüfungen der Meilensteine als Einträge für „Zuletzt“ im Leitstand v4 – nur lesend.

Quelle ist allein das Ereignis abschluss_ergebnis des Prüfers (amw/abschluss.py, wird nur gelesen); eine Abfrage für alle, nie eine je
Meilenstein. Jede Prüfung ist ein Eintrag (auch eine wiederholte zum selben Meilenstein), älteste zuerst, höchstens LETZTE.

Ein Eintrag hat dieselben Felder wie die übrigen in „Zuletzt“ (leitstand_daten) und dazu Werte statt Texte – die Seite setzt den Satz:
  zeit_utc   wann das Ergebnis eingetragen wurde
  art        "abschluss"
  titel      Titel des Meilensteins (wie er gespeichert ist)
  nummer     None – ein Meilenstein hat keine Paketnummer; seine Nummer im Projekt steht in nr
  wer        "Prüfer" (wie im Verlauf)
  nr         Nummer des Meilensteins im Projekt (bogen.nr)
  bogen_id   der Meilenstein
  ergebnis   "erfuellt" | "nicht_erfuellt" | "nicht_pruefbar" (nur Belege fehlen, wie abschluss.wort) | "fehler" (Prüfung ging nicht)
  test       "gruen" | "rot" | None (kein Gesamttest eingestellt)
  nacharbeit Anzahl der angelegten Nacharbeits-Pakete (0 ohne)
  gruende    bei "fehler" die Arten aus abschluss.deuten (Texte pjw_ax_<art>), sonst []
"""
import json

from . import abschluss, verlauf_quellen

LETZTE = 10                      # wie leitstand_daten.LETZTE
ART = "abschluss"
WER = "Prüfer"
_WORT = {"erfüllt": "erfuellt", "nicht erfüllt": "nicht_erfuellt", "nicht prüfbar": "nicht_pruefbar"}


def _lesen(text):
    try:
        d = json.loads(text or "{}")
    except ValueError:
        return None
    return d if isinstance(d, dict) else None


def ergebnis_wert(d):
    """Das Ergebnis eines abschluss_ergebnis als Wert (siehe Kopf)."""
    if d.get("fehler"):
        return "fehler"
    return _WORT.get(abschluss.wort(d), "nicht_erfuellt")


def test_wert(d):
    t = d.get("test") or {}
    if not t.get("befehl"):
        return None
    return "gruen" if t.get("rc") == 0 else "rot"


def _roh(con, pid, letzte):
    """[(Zeit, Rang, Eintrag)] der jüngsten Prüfungen, älteste zuerst; Rang wie im Verlauf (ab_ergebnis, Ereignis-Nummer)."""
    rang = verlauf_quellen.RANG.index("ab_ergebnis")
    aus = []
    for r in con.execute(
            "SELECT e.id, e.zeit_utc, e.text, e.bogen_id, b.nr, b.titel FROM plan_ereignis e JOIN bogen b ON b.id = e.bogen_id"
            " AND b.projekt_id = e.projekt_id WHERE e.projekt_id = ? AND e.art = ? ORDER BY e.zeit_utc DESC, e.id DESC LIMIT ?",
            (pid, abschluss.ERGEBNIS, letzte)):
        d = _lesen(r["text"])
        if d is None:
            continue
        fehler = ergebnis_wert(d) == "fehler"
        aus.append((r["zeit_utc"], (rang, r["id"]), {
            "zeit_utc": r["zeit_utc"], "art": ART, "titel": r["titel"], "nummer": None, "wer": WER, "nr": r["nr"], "bogen_id": r["bogen_id"],
            "ergebnis": ergebnis_wert(d), "test": test_wert(d), "nacharbeit": len(d.get("angelegt") or {}),
            "gruende": [g["art"] for g in abschluss.deuten(d["fehler"])] if fehler else []}))
    return sorted(aus, key=lambda x: x[:2])


def eintraege(con, pid, letzte=LETZTE):
    """Die jüngsten Abschlussprüfungen des Projekts als Einträge für „Zuletzt“, älteste zuerst."""
    return [e for _, _, e in _roh(con, pid, letzte)]


def fuer_zuletzt(con, pid, letzte=LETZTE):
    """Dieselben Einträge im inneren Format von leitstand_daten._zuletzt: (Zeit, Rang, Aufgabe=None, Eintrag) – zum Einsortieren."""
    return [(z, rang, None, e) for z, rang, e in _roh(con, pid, letzte)]
