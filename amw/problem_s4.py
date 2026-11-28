"""A2269 – Regeln für S4: Fälle bei Marcel (reine Logik, ohne Datenbank und ohne Zustand).

- Nachfassen: bleibt ein Fall bei Marcel 24 h ohne Antwort, geht genau ein zweiter Push hinaus.
- 72-h-Entscheidung: nach 72 h ohne Antwort dürfen Co-Entwickler und Lead gemeinsam nach der
  Empfehlung entscheiden (je ein Ja, B2913) – aber nur bei rücknehmbaren Fällen ohne G12.
  G12-Fälle (Löschen, Kosten, Schema, Außenwirkung) entscheidet nie jemand anders als Marcel.
- Lead still: antwortet der Lead 2 h nicht auf einen Weckruf, werden seine offenen Fälle zu einer
  einzigen Frage an Marcel gebündelt („Lead reagiert nicht – Agent neu starten?“).

Zeiten sind datetime-Werte; „jetzt“ wird immer hereingereicht, damit die Regeln prüfbar bleiben.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta

NACHFASSEN_NACH = timedelta(hours=24)
ENTSCHEIDEN_NACH = timedelta(hours=72)
LEAD_STILL_NACH = timedelta(hours=2)

LEAD_STILL_FRAGE = "Lead reagiert nicht – Agent neu starten?"
REGEL_VON = "B2913"


class S4Fehler(ValueError):
    """Eine Regel aus S4 lässt die gewünschte Handlung nicht zu."""


@dataclass(frozen=True)
class Fall:
    """Ein Fall, der bei Marcel liegt."""
    id: str
    seit: datetime                      # erster Push an Marcel
    empfehlung: str = ""
    ruecknehmbar: bool = False
    g12: bool = False
    beantwortet: bool = False
    zweiter_push: datetime | None = None
    lead: str = ""                      # wer den Fall als Lead führt


def _offen(fall: Fall) -> bool:
    return not fall.beantwortet


def nachfassen_faellig(fall: Fall, jetzt: datetime) -> bool:
    """Zweiter Push fällig: offen, 24 h seit dem ersten Push, noch nicht nachgefasst."""
    return _offen(fall) and fall.zweiter_push is None and jetzt - fall.seit >= NACHFASSEN_NACH


def co_lead_darf_entscheiden(fall: Fall, jetzt: datetime) -> bool:
    """72-h-Regel: nur offen, nach 72 h, rücknehmbar und ohne G12."""
    return (_offen(fall) and not fall.g12 and fall.ruecknehmbar
            and jetzt - fall.seit >= ENTSCHEIDEN_NACH)


def grund_ohne_entscheidung(fall: Fall, jetzt: datetime) -> str | None:
    """Warum Co und Lead (noch) nicht entscheiden dürfen – None, wenn sie dürfen."""
    if fall.beantwortet:
        return "Marcel hat den Fall schon beantwortet"
    if fall.g12:
        return "G12-Fall – entscheidet nur Marcel"
    if not fall.ruecknehmbar:
        return "nicht rücknehmbar – entscheidet nur Marcel"
    if jetzt - fall.seit < ENTSCHEIDEN_NACH:
        return "noch keine 72 h ohne Antwort"
    return None


def co_lead_entscheiden(fall: Fall, jetzt: datetime, co_ja: bool, lead_ja: bool) -> dict:
    """Co-Entwickler und Lead entscheiden gemeinsam nach der Empfehlung (B2913: je ein Ja)."""
    grund = grund_ohne_entscheidung(fall, jetzt)
    if grund:
        raise S4Fehler(f"{fall.id}: {grund}")
    if not fall.empfehlung:
        raise S4Fehler(f"{fall.id}: keine Empfehlung – nach ihr wird entschieden")
    if not (co_ja and lead_ja):
        raise S4Fehler(f"{fall.id}: Ein Ja geben der Co-Entwickler und der Lead ({REGEL_VON})")
    return {"fall": fall.id, "entscheidung": fall.empfehlung, "durch": ["co", "lead"],
            "regel_von": REGEL_VON, "ruecknehmbar": True}


def lead_still(weckruf: datetime | None, antwort: datetime | None, jetzt: datetime) -> bool:
    """Lead still: Weckruf ist 2 h her und seither keine Antwort."""
    if weckruf is None:
        return False
    if antwort is not None and antwort >= weckruf:
        return False
    return jetzt - weckruf >= LEAD_STILL_NACH


def lead_still_buendeln(faelle: list[Fall], lead: str = "") -> dict | None:
    """Die offenen Fälle des stillen Leads als eine Frage an Marcel; None, wenn keine offen sind."""
    offen = [f.id for f in faelle if _offen(f) and (not lead or f.lead == lead)]
    if not offen:
        return None
    return {"an": "mensch", "frage": LEAD_STILL_FRAGE, "lead": lead, "faelle": offen}


@dataclass
class Schritte:
    nachfassen: list[str] = field(default_factory=list)
    entscheidbar: list[str] = field(default_factory=list)
    nur_marcel: list[str] = field(default_factory=list)
    frage: dict | None = None


def regeln(faelle: list[Fall], jetzt: datetime, weckruf: datetime | None = None,
           lead_antwort: datetime | None = None, lead: str = "") -> Schritte:
    """Alle S4-Regeln auf einmal: was heute zu tun ist."""
    s = Schritte()
    for f in faelle:
        if not _offen(f):
            continue
        if nachfassen_faellig(f, jetzt):
            s.nachfassen.append(f.id)
        if co_lead_darf_entscheiden(f, jetzt):
            s.entscheidbar.append(f.id)
        elif jetzt - f.seit >= ENTSCHEIDEN_NACH:
            s.nur_marcel.append(f.id)
    if lead_still(weckruf, lead_antwort, jetzt):
        s.frage = lead_still_buendeln(faelle, lead)
    return s
