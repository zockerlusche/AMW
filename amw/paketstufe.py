"""A2514 (TH188 Abschnitt 8): Stufe je Paket als Daten – reine Funktion, keine Datenbank, keine eigenen Zustände.

Eingang sind nur die echten Zustände eines Pakets:
- pruefung: Ergebnis der jüngsten Prüfung („offen“, „gruen“, sonst z. B. „rot“ oder None),
- lauf_laeuft: ein Testlauf des Pakets ist angemeldet oder läuft,
- auto_fertig: die AMW hat das Paket nach dem Live fertig gesetzt (plan_ereignis „auto_fertig“),
- ruecknahme: Grund, wenn der Fehlerweg (A2463, plan_ereignis „fehlerweg“) das Paket zurückgenommen hat, sonst None.

Ausgang ist der Wert, den der Leitstand zeigt: {"stufe", "farbe", "grund"}. Seit A2467 („bereit → live“) gibt es kein
Warten auf ein Bündel mehr – grün heißt live.
"""

PROGRAMMIERT, TESTET, DURCHSICHT, LIVE, ZURUECKGEROLLT = "programmiert", "testet", "durchsicht", "live", "zurueckgerollt"
STUFEN = (PROGRAMMIERT, TESTET, DURCHSICHT, LIVE, ZURUECKGEROLLT)
FARBE = {PROGRAMMIERT: "grau", TESTET: "blau", DURCHSICHT: "gelb", LIVE: "gruen", ZURUECKGEROLLT: "rot"}


def stufe(pruefung=None, lauf_laeuft=False, auto_fertig=False, ruecknahme=None):
    """{"stufe", "farbe", "grund"} nach TH188 Abschnitt 8. Vorrang: zurückgerollt (mit Grund) vor live (auto_fertig oder
    Prüfung grün) – Durchsicht (Prüfung offen) vor live aus grüner Prüfung – testet (Lauf läuft) – sonst programmiert.
    A2904: abgeleitet aus zustand.zustand – nachbessern nach Rücknahme ist zurückgerollt, nach roter Prüfung programmiert."""
    from . import zustand as zs
    z = zs.zustand(status="laeuft", pruefung=pruefung, lauf_laeuft=lauf_laeuft, auto_fertig=auto_fertig, ruecknahme=ruecknahme)
    if z["zustand"] == zs.NACHBESSERN:
        s, grund = (ZURUECKGEROLLT, z["grund"]) if ruecknahme is not None else (PROGRAMMIERT, None)
    else:
        s, grund = z["zustand"], None
    return {"stufe": s, "farbe": FARBE[s], "grund": grund}
