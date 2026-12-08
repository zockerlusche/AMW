"""Nacht-Volltest als eine Zeile für den Leitstand (A2515, TH188).

- „grün“: der letzte Nacht-Volltest war grün.
- „rot: A… zurückgenommen“: rot, die Schuldsuche (zurueckrollen.nacht_rot → fehler(), Status „zurueck“) hat das Paket zurückgenommen.
- „rot: Suche läuft“: rot, die Suche ist noch offen (kein Ergebnis, Frist läuft, oder kein Paket gefunden).
Reine Funktion – kein Zugriff auf Datenbank oder git.
"""

GRUEN = "grün"
SUCHE_LAEUFT = "rot: Suche läuft"


def nachtzeile(rc, suche=None):
    """rc: Rückgabecode des letzten Nacht-Volltests (0 = grün). suche: Ergebnis der Schuldsuche wie fehler() oder None."""
    if rc == 0:
        return GRUEN
    suche = suche or {}
    pakete = list(suche.get("pakete") or [])
    if suche.get("status") == "zurueck" and pakete:
        return "rot: " + ", ".join(f"A{n}" for n in pakete) + " zurückgenommen"
    return SUCHE_LAEUFT
