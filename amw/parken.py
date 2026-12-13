"""A2291: Meilensteine und Pakete bewusst parken – mit Grund (Datum oder Bedingung, z. B. „bis nach M17“).

Was geparkt ist, steht in „Für dich“ nicht oben, sondern zugeklappt unter „Geparkt (n)“ mit seinem Grund (TH156 Regel 6: oben steht nur,
was der Mensch wirklich tun soll). Parken und wieder aufnehmen dürfen der Mensch, der Lead und der Co-Entwickler.

Ereignisse (plan_ereignis, ohne Schemaänderung): bogen_geparkt (bogen_id) und aufgabe_parkgrund (aufgabe_id), text {"an": bool, "grund"}.
Das jüngste Ereignis gilt. Ein Paket ist geparkt über seine Einstufung (wissen.einstufen); hier steht nur sein Grund.
A2927: Ein Meilenstein ist geparkt, wenn sein gespeicherter Status „zurueckgestellt“ ist – das Ereignis ist die Entscheidung dazu.
"""
import json

from . import db, kern, rechte

BOGEN = "bogen_geparkt"
AUFGABE = "aufgabe_parkgrund"
MAX_GRUND = 300


def _darf(con, pid, von):
    if not (von == kern.ENTWICKLER or kern.ist_lead(con, pid, von) or kern.ist_co(con, pid, von)):
        raise kern.AmwFehler("Parken und wieder aufnehmen dürfen der Mensch, der Lead und der Co-Entwickler")


def bogen_parken(con, pid, von, bid, grund=None, an=True):
    """Meilenstein parken (an=True, Grund Pflicht) oder wieder aufnehmen. Rückgabe: Satz für die Ausgabe."""
    _darf(con, pid, von)
    from . import meilensteine
    b = con.execute("SELECT id, nr, titel, status FROM bogen WHERE id = ? AND projekt_id = ?", (bid, pid)).fetchone()
    if not b:
        raise kern.AmwFehler(f"{meilensteine.nennen(con, bid)} gibt es in diesem Projekt nicht")
    grund = " ".join((grund or "").split())[:MAX_GRUND]
    if an and not grund:
        raise kern.AmwFehler("Grund fehlt: bis wann oder unter welcher Bedingung bleibt er liegen? (--grund „bis nach M17“)")
    jetzt = geparkte_boegen(con, pid).get(bid)
    if not an and not jetzt:
        raise kern.AmwFehler(f"M{b['nr']} ist nicht geparkt")
    from . import planung
    with db.schreiben(con):                         # A2927: das Ereignis ist die Entscheidung, den Status schreibt der Sollwert
        db.einfuegen(con, "plan_ereignis", projekt_id=pid, zeit_utc=db.jetzt(), von=von, art=BOGEN, bogen_id=bid,
                     text=json.dumps({"an": bool(an), "grund": grund}, ensure_ascii=False))
        planung.bogen_soll_setzen(con, pid, bid)
    return f"M{b['nr']} „{b['titel']}“: " + (f"geparkt – {grund}" if an else "wieder aufgenommen")


def aufgabe_grund(con, pid, von, aid, grund, an=True):
    """Grund zum Parken eines Pakets festhalten (von `aufgabe parken --grund`; wer parken darf, prüft wissen.einstufen vorher);
    an=False beim Wiederaufnehmen."""
    grund = " ".join((grund or "").split())[:MAX_GRUND]
    with db.schreiben(con):
        db.einfuegen(con, "plan_ereignis", projekt_id=pid, zeit_utc=db.jetzt(), von=von, art=AUFGABE, aufgabe_id=aid,
                     text=json.dumps({"an": bool(an), "grund": grund}, ensure_ascii=False))


def lauf_des_pakets(con, pid, aid):
    """Laufender oder angemeldeter Lauf eines Pakets: {"id", "agent"} oder None – Parken lässt ihn unberührt (KR14)."""
    r = con.execute("SELECT id, agent FROM lauf WHERE projekt_id = ? AND aufgabe_id = ? AND status IN ('angemeldet', 'laeuft')"
                    " ORDER BY status = 'laeuft' DESC, id LIMIT 1", (pid, aid)).fetchone()
    return {"id": r["id"], "agent": r["agent"]} if r else None


def aufgabe_parken(con, pid, von, aid, an=True, grund=None):
    """A2436: der Knopf im Paket-Fenster – nur der Mensch (Lead und Co weiter per `amw aufgabe parken/aktiv`). Dieselbe Wirkung
    wie der Befehl; beim Parken bekommt der Agent einen Auftrag (weckt), ein Lauf des Pakets läuft weiter.
    Rückgabe: {"geparkt": bool, "lauf": {"id", "agent"} | None}."""
    from . import wissen
    if not rechte.ist_mensch(von):
        raise kern.AmwFehler("Im Paket-Fenster parkt nur der Mensch – Lead und Co mit amw aufgabe parken|aktiv")
    a = con.execute("SELECT id, titel, status, agent, einstufung FROM aufgabe WHERE id = ? AND projekt_id = ?", (aid, pid)).fetchone()
    if not a:
        raise kern.AmwFehler(f"Aufgabe A{aid} gibt es nicht")
    if a["status"] in ("fertig", "verworfen"):
        raise kern.AmwFehler(f"A{aid} ist {a['status']}")
    grund = " ".join((grund or "").split())[:MAX_GRUND]
    wissen.einstufen(con, pid, von, aid, "geparkt" if an else "aktiv")
    aufgabe_grund(con, pid, von, aid, grund, an=an)
    lauf = lauf_des_pakets(con, pid, aid)
    if an and a["agent"] and not rechte.ist_mensch(a["agent"]):
        with db.schreiben(con):
            kern._posten(con, pid, von, a["agent"], "auftrag", f"A{aid} geparkt" + (f" – {grund}" if grund else ""),
                         f"„{a['titel']}“ ist geparkt: nicht weiter daran arbeiten, bis es wieder aufgenommen ist."
                         + (f" Lauf L{lauf['id']} läuft weiter." if lauf else ""), aufgabe_id=aid)
    return {"geparkt": bool(an), "lauf": lauf}


def _juengste(con, pid, art, spalte):
    aus = {}
    for r in con.execute(f"SELECT {spalte} AS ding, zeit_utc, von, text FROM plan_ereignis WHERE projekt_id = ? AND art = ? ORDER BY id",
                         (pid, art)):
        try:
            t = json.loads(r["text"] or "{}")
        except ValueError:
            continue
        if t.get("an"):
            aus[r["ding"]] = {"grund": t.get("grund") or "", "von": r["von"], "zeit_utc": r["zeit_utc"]}
        else:
            aus.pop(r["ding"], None)
    return aus


def geparkte_boegen(con, pid):
    """{bogen_id: {"grund", "von", "zeit_utc"}} – A2927 (KR28): was gerade zurückgestellt ist, nach dem gespeicherten Status
    (bogen.status = 'zurueckgestellt', geschrieben vom Sollwert). Grund, wer und wann aus der jüngsten Entscheidung dazu
    (Parken mit Grund oder bogen_status „… → zurueckgestellt“ ohne Grund)."""
    aus = {}
    for (bid,) in con.execute("SELECT id FROM bogen WHERE projekt_id = ? AND status = 'zurueckgestellt' ORDER BY nr, id", (pid,)):
        e = con.execute("SELECT art, von, zeit_utc, text FROM plan_ereignis WHERE bogen_id = ? AND (art = ? OR (art = 'bogen_status'"
                        " AND text LIKE '%→ zurueckgestellt')) ORDER BY zeit_utc DESC, id DESC LIMIT 1", (bid, BOGEN)).fetchone()
        grund = ""
        if e and e["art"] == BOGEN:
            try:
                grund = json.loads(e["text"] or "{}").get("grund") or ""
            except ValueError:
                pass
        aus[bid] = {"grund": grund, "von": e["von"] if e else None, "zeit_utc": e["zeit_utc"] if e else None}
    return aus


def geparkte_aufgaben(con, pid):
    """{aufgabe_id: {"grund", "von", "zeit_utc"}} – alle Pakete mit Einstufung „geparkt“; Grund aus `aufgabe parken --grund`, sonst leer."""
    gruende = _juengste(con, pid, AUFGABE, "aufgabe_id")
    return {r["id"]: gruende.get(r["id"]) or {"grund": "", "von": r["geparkt_von"], "zeit_utc": r["geparkt_utc"]}
            for r in con.execute("SELECT id, geparkt_von, geparkt_utc FROM aufgabe WHERE projekt_id = ? AND einstufung = 'geparkt'"
                                 " AND status NOT IN ('fertig', 'verworfen')", (pid,))}
