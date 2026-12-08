"""A2584: Haltepunkt vor Live – halten oder weiter.

Ein grünes Paket geht nicht live, solange
  1. ein Haltepunkt im Ablauf (TH180, Ereignisse aus A2560: Prüfpunkt, Stopp, Haltepunkt mit Wirkung) seinen Live-Schritt hält –
     weiter geht es erst nach dem „weiter“ des Menschen am Haltepunkt (haltepunkte.weiter), oder
  2. die Projekteinstellung „Live erst nach Freigabe des Menschen“ (live_freigabe = mensch; Vorgabe aus) an ist und der Mensch
     dieses Paket noch nicht freigegeben hat (freigeben).

Die Funktion liefert nur die Entscheidung; was der Live-Schritt daraus macht, entscheidet der Aufrufer. Die Freigabe ist ein
Ereignis in plan_ereignis (wie die Haltepunkte, ohne Schema):
  live_freigabe  {"paket": aid}     – der Mensch gibt das Live des Pakets frei (einmal je Paket)
Eine Freigabe hebt keinen Haltepunkt auf – der braucht sein eigenes „weiter“.
"""
import json

from . import haltepunkte

EINSTELLUNG = "live_freigabe"
WAHL = ("aus", "mensch")                 # erster Wert = Vorgabe
FREIGABE = "live_freigabe"               # Art des Ereignisses
HALTEN, WEITER = "halten", "weiter"


class LiveHaltFehler(ValueError):
    pass


# --- rein ------------------------------------------------------------------------------------------------------------------

def entscheiden(plan, ereignisse, aid, fertig=(), einstellung=False, freigegeben=()):
    """Halten oder weiter für den Live-Schritt des Pakets aid. Rein: liest nur, was man ihr gibt.
    Rückgabe: {"entscheidung": halten | weiter, "halten": bool, "wegen": haltepunkt | einstellung | None, "haltepunkt": id | None,
    "grund": Text | None}. Ein Haltepunkt geht vor der Einstellung."""
    for g in haltepunkte.wartegruende(plan, ereignisse, fertig).get(aid, []):
        return _aus(True, "haltepunkt", g["text"], g["haltepunkt"])
    if einstellung and aid not in set(freigegeben):
        return _aus(True, "einstellung", f"Live erst nach Freigabe des Menschen – A{aid} ist noch nicht freigegeben")
    return _aus(False)


def _aus(halten, wegen=None, grund=None, haltepunkt=None):
    return {"entscheidung": HALTEN if halten else WEITER, "halten": halten, "wegen": wegen, "haltepunkt": haltepunkt, "grund": grund}


# --- Datenbank -------------------------------------------------------------------------------------------------------------

def einstellung_an(con, pid):
    """Ist „Live erst nach Freigabe des Menschen“ an? Unbekannte Werte gelten als Vorgabe (aus)."""
    r = con.execute("SELECT einstellungen FROM projekt WHERE id = ?", (pid,)).fetchone()
    try:
        v = json.loads((r[0] if r else None) or "{}").get(EINSTELLUNG)
    except (ValueError, AttributeError):
        v = None
    return v == "mensch"


def freigegeben(con, pid):
    """Alle Pakete, deren Live der Mensch freigegeben hat."""
    aus = set()
    for (t,) in con.execute("SELECT text FROM plan_ereignis WHERE projekt_id = ? AND art = ?", (pid, FREIGABE)):
        try:
            aid = json.loads(t or "{}").get("paket")
        except (ValueError, AttributeError):
            continue
        if aid is not None:
            aus.add(aid)
    return aus


def freigeben(con, pid, aid, von, rolle):
    """Der Mensch gibt das Live des Pakets aid frei. Nur der Mensch, einmal je Paket. Rückgabe: id des Ereignisses."""
    if rolle != "mensch":
        raise LiveHaltFehler("Live freigeben darf nur der Mensch")
    if aid in freigegeben(con, pid):
        raise LiveHaltFehler(f"A{aid} ist schon freigegeben")
    return con.execute("INSERT INTO plan_ereignis (projekt_id, zeit_utc, von, art, aufgabe_id, text) VALUES (?, ?, ?, ?, ?, ?)",
                       (pid, haltepunkte._jetzt(), von, FREIGABE, aid, json.dumps({"paket": aid}))).lastrowid


def entscheidung(con, pid, aid, plan=None, fertig=None):
    """Halten oder weiter für den Live-Schritt des grünen Pakets aid (siehe entscheiden). plan: der Weg der Haltepunkte
    (ohne: verteilen.haltepunkt_weg), fertig: fertige Pakete (ohne: Aufgaben mit Status fertig)."""
    ereignisse = haltepunkte.lesen(con, pid)
    if plan is None:
        if any(e["art"] == haltepunkte.ART for e in ereignisse):
            from . import verteilen
            plan = verteilen.haltepunkt_weg(con, pid, ereignisse)
        else:
            plan = []
    if fertig is None:
        fertig = {r[0] for r in con.execute("SELECT id FROM aufgabe WHERE projekt_id = ? AND status = 'fertig'", (pid,))}
    an = einstellung_an(con, pid)
    return entscheiden(plan, ereignisse, aid, fertig, einstellung=an, freigegeben=freigegeben(con, pid) if an else ())
