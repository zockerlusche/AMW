"""Fälle schließen, verwerfen und Halte aufheben – mit Rechteprüfung (A2268).

Reine Logik ohne DB. Ein Fall ist ein dict mit:
  art         'halt' | 'grenze' | sonst
  gegenstand  'laeuft' | 'fertig' | anderes
  g12         bool – G12-Fall
  grund_weg   bool – der Grund für den Halt ist weg
  von_mensch  bool – der Halt wurde vom Menschen gesetzt

Jede Funktion (außer erledigt) gibt (darf, text) zurück. Bei einer Absage ist text nie leer und nennt,
wer es darf (B2793). Den Namen des Menschen gibt der Aufrufer herein; er ist nicht fest eingebaut.
Rollen: 'lead' und 'mensch'.
"""

LEAD = "lead"
MENSCH = "mensch"


def _rolle(rolle):
    return (rolle or "").strip().lower()


def erledigt(fall):
    """Ein Fall ist erledigt, wenn sein Gegenstand wieder läuft oder fertig ist."""
    return fall.get("gegenstand") in ("laeuft", "fertig")


def schliessen(fall, mensch="der Mensch"):
    """Schließen geht nur, wenn der Fall erledigt ist."""
    if erledigt(fall):
        return True, "Fall geschlossen: der Gegenstand läuft wieder oder ist fertig."
    if fall.get("g12"):
        wer = f"verwerfen darf ihn nur {mensch}, mit Grund"
    else:
        wer = f"verwerfen darf ihn der Lead oder {mensch}, mit Grund"
    return False, ("Schließen geht erst, wenn der Gegenstand wieder läuft oder fertig ist; " + wer + ".")


def verwerfen(fall, rolle, grund, mensch="der Mensch"):
    """Verwerfen nur mit Grund. G12-Fälle nur der Mensch, sonst Lead oder Mensch."""
    r = _rolle(rolle)
    g12 = bool(fall.get("g12"))
    wer = f"nur {mensch}" if g12 else f"der Lead oder {mensch}"
    if not (grund or "").strip():
        return False, f"Verwerfen nur mit Grund – verwerfen darf {wer}, mit Grund."
    if r == MENSCH:
        return True, f"Fall verworfen von {mensch}: {grund.strip()}"
    if g12:
        return False, f"G12-Fälle verwirft nur {mensch}."
    if r == LEAD:
        return True, f"Fall verworfen vom Lead: {grund.strip()}"
    return False, f"Verwerfen darf {wer}, mit Grund."


def weiter(fall, rolle, mensch="der Mensch"):
    """Einen Halt aufheben bzw. eine Grenze lockern ('weiter')."""
    r = _rolle(rolle)
    if r == MENSCH:
        return True, f"Weiter – freigegeben von {mensch}."
    if fall.get("art") == "grenze":
        return False, f"Eine Grenze lockert nur {mensch}."
    if fall.get("g12"):
        return False, f"G12-Fälle gibt nur {mensch} frei."
    if fall.get("von_mensch"):
        return False, f"Diesen Halt hat {mensch} gesetzt – aufheben darf ihn nur {mensch}."
    if r != LEAD:
        return False, f"Aufheben darf {mensch}, oder der Lead, sobald der Grund weg ist."
    if not fall.get("grund_weg"):
        return False, (f"Der Grund für den Halt besteht noch – der Lead darf erst aufheben, wenn er weg ist; "
                       f"{mensch} darf jederzeit.")
    return True, "Weiter – der Lead hebt den Halt auf, der Grund ist weg."
