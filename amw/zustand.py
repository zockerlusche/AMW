"""A2904: eine Zustandsfunktion für Leitstand und Umsetzung – reine Funktion, keine Datenbank.

Eingang sind nur die echten Zustände eines Pakets aus Prüfung, Lauf und Auslieferung:
- status: Status der Aufgabe („laeuft“, „wartet“, „blockiert“ …) oder None,
- sperre: Grund, wenn das Paket gesperrt ist (z. B. ein offener Wartegrund), sonst None,
- pruefung: Ergebnis der jüngsten Prüfung („offen“, „gruen“, sonst z. B. „rot“ oder None),
- lauf_laeuft: ein Testlauf des Pakets ist angemeldet oder läuft,
- auto_fertig: die AMW hat das Paket nach dem Live fertig gesetzt (Auslieferung, plan_ereignis „auto_fertig“),
- ruecknahme: Grund, wenn der Fehlerweg (A2463) das Paket nach der Auslieferung zurückgenommen hat, sonst None.

Ausgang: {"zustand", "grund"} mit zustand aus ZUSTAENDE; grund nur bei gesperrt und nachbessern, sonst None.
"""

WARTET, GESPERRT, PROGRAMMIERT, TESTET, DURCHSICHT, NACHBESSERN, LIVE = (
    "wartet", "gesperrt", "programmiert", "testet", "durchsicht", "nachbessern", "live")
ZUSTAENDE = (WARTET, GESPERRT, PROGRAMMIERT, TESTET, DURCHSICHT, NACHBESSERN, LIVE)


def zustand(status=None, sperre=None, pruefung=None, lauf_laeuft=False, auto_fertig=False, ruecknahme=None):
    """{"zustand", "grund"}. Vorrang: Rücknahme der Auslieferung → nachbessern (Grund der Rücknahme) – ausgeliefert
    (auto_fertig) → live – Prüfung offen → durchsicht – Prüfung grün → live – andere Prüfung (z. B. rot) → nachbessern
    (Grund: das Ergebnis) – Lauf läuft → testet – Sperre → gesperrt (mit Grund) – Status läuft → programmiert – sonst wartet."""
    if ruecknahme is not None:
        return {"zustand": NACHBESSERN, "grund": str(ruecknahme)}
    if auto_fertig:
        return {"zustand": LIVE, "grund": None}
    if pruefung == "offen":
        return {"zustand": DURCHSICHT, "grund": None}
    if pruefung == "gruen":
        return {"zustand": LIVE, "grund": None}
    if pruefung is not None:
        return {"zustand": NACHBESSERN, "grund": str(pruefung)}
    if lauf_laeuft:
        return {"zustand": TESTET, "grund": None}
    if sperre is not None:
        return {"zustand": GESPERRT, "grund": str(sperre)}
    if status == "laeuft":
        return {"zustand": PROGRAMMIERT, "grund": None}
    return {"zustand": WARTET, "grund": None}
