"""A2267: Stufenwechsel S1 bis S4 nach Fristablauf – reine Logik, wann und wohin ein Fall wechselt (TH178).

Regeln:
- Bei Fristablauf geht ein Fall genau eine Stufe höher; der bisherige Verlauf bleibt erhalten, der Wechsel kommt dazu.
- Misslingt S1, geht der Fall sofort an S2 (ohne die Frist abzuwarten).
- Sprünge gibt es nur, wo TH178 sie nennt, und jeder Wechsel trägt einen Grund:
  * S2 entfällt beim Online-Sync (S1 → S3),
  * „Freigabe im Fenster wartet“ geht nach 15 min an S4,
  * direkt an S4 gehen: Löschen, Daten, Kosten/Grenzen lockern, Rechte und Sicherheit, Außenwirkung (G12),
    Freigabe im Fenster, Neustart eines Agenten, Anbieter freigeben.
- Der Lead ist nicht das Ende der Leiter: das Ende ist S4; dort bleibt ein Fall auch nach Fristablauf.

Keine Datenbank, keine Uhr: Zeiten (Sekunden) und Fristen gibt der Aufrufer herein.
"""
from dataclasses import dataclass, field, replace
from typing import Optional

STUFEN = ("S1", "S2", "S3", "S4")
LETZTE = STUFEN[-1]

FREIGABE_WARTET = "freigabe_wartet"                       # „Freigabe im Fenster wartet“
FREIGABE_WARTET_S = 15 * 60                               # danach direkt an S4

DIREKT_S4 = {                                             # Anlass → Grund des Sprungs an S4
    "loeschen": "Löschen geht direkt an S4",
    "daten": "Daten gehen direkt an S4",
    "kosten_grenzen_lockern": "Kosten/Grenzen lockern geht direkt an S4",
    "rechte_sicherheit": "Rechte und Sicherheit gehen direkt an S4",
    "aussenwirkung": "Außenwirkung (G12) geht direkt an S4",
    "freigabe_im_fenster": "Freigabe im Fenster geht direkt an S4",
    "agent_neustart": "Neustart eines Agenten geht direkt an S4",
    "anbieter_freigeben": "Anbieter freigeben geht direkt an S4",
}


@dataclass(frozen=True)
class Wechsel:
    von: Optional[str]                                    # None: Einstieg
    nach: str
    grund: str
    zeit: float


@dataclass(frozen=True)
class Fall:
    stufe: str
    seit: float                                           # Zeit, seit der der Fall auf dieser Stufe liegt
    anlass: str = ""
    online_sync: bool = False
    verlauf: tuple = field(default_factory=tuple)          # Wechsel, ältester zuerst


def _stufe_pruefen(stufe):
    if stufe not in STUFEN:
        raise ValueError(f"unbekannte Stufe: {stufe!r}")


def naechste(stufe, online_sync=False):
    """Die Stufe nach `stufe` bei regulärem Weiterreichen; None am Ende der Leiter (S4)."""
    _stufe_pruefen(stufe)
    if stufe == LETZTE:
        return None
    if stufe == "S1" and online_sync:
        return "S3"
    return STUFEN[STUFEN.index(stufe) + 1]


def _wechseln(fall, nach, grund, jetzt):
    if not grund:
        raise ValueError("Wechsel ohne Grund")
    w = Wechsel(fall.stufe, nach, grund, jetzt)
    return replace(fall, stufe=nach, seit=jetzt, verlauf=fall.verlauf + (w,))


def eroeffnen(anlass="", jetzt=0.0, online_sync=False):
    """Neuer Fall: die Anlässe aus DIREKT_S4 beginnen auf S4, alle anderen auf S1."""
    if anlass in DIREKT_S4:
        stufe, grund = LETZTE, DIREKT_S4[anlass]
    else:
        stufe, grund = "S1", "neuer Fall beginnt auf S1"
    w = Wechsel(None, stufe, grund, jetzt)
    return Fall(stufe=stufe, seit=jetzt, anlass=anlass, online_sync=online_sync, verlauf=(w,))


def frist_abgelaufen(fall, jetzt, frist_s):
    return jetzt - fall.seit >= frist_s


def nach_frist(fall, jetzt, frist_s):
    """Prüft den Fall zur Zeit `jetzt` mit der Frist der aktuellen Stufe (Sekunden).

    „Freigabe im Fenster wartet“ geht nach 15 min an S4, sonst bei Fristablauf genau eine Stufe höher.
    Gibt den (ggf. unveränderten) Fall zurück; auf S4 bleibt er."""
    _stufe_pruefen(fall.stufe)
    if fall.stufe == LETZTE:
        return fall
    if fall.anlass == FREIGABE_WARTET and jetzt - fall.seit >= FREIGABE_WARTET_S:
        return _wechseln(fall, LETZTE, "Freigabe im Fenster wartet seit 15 min – an S4", jetzt)
    if not frist_abgelaufen(fall, jetzt, frist_s):
        return fall
    nach = naechste(fall.stufe, fall.online_sync)
    if fall.stufe == "S1" and fall.online_sync:
        grund = "Frist auf S1 abgelaufen – S2 entfällt beim Online-Sync"
    else:
        grund = f"Frist auf {fall.stufe} abgelaufen"
    return _wechseln(fall, nach, grund, jetzt)


def misslungen(fall, jetzt):
    """Misslingt S1, geht der Fall sofort an S2 (beim Online-Sync an S3, weil S2 dort entfällt).
    Auf anderen Stufen ändert ein Misslingen nichts – dort zählt die Frist."""
    _stufe_pruefen(fall.stufe)
    if fall.stufe != "S1":
        return fall
    nach = naechste("S1", fall.online_sync)
    grund = "S1 misslungen" + (" – S2 entfällt beim Online-Sync" if fall.online_sync else "")
    return _wechseln(fall, nach, grund, jetzt)
