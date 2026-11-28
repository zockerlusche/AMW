"""A2291: Meilensteine und Pakete bewusst parken – mit Grund (Datum oder Bedingung, z. B. „bis nach M17“).

Was geparkt ist, steht in „Für dich“ nicht oben, sondern zugeklappt unter „Geparkt (n)“ mit seinem Grund (TH156 Regel 6: oben steht nur,
was der Mensch wirklich tun soll). Parken und wieder aufnehmen dürfen der Mensch, der Lead und der Co-Entwickler.

Ereignisse (plan_ereignis, ohne Schemaänderung): bogen_geparkt (bogen_id) und aufgabe_parkgrund (aufgabe_id), text {"an": bool, "grund"}.
Das jüngste Ereignis gilt. Ein Paket ist geparkt über seine Einstufung (wissen.einstufen); hier steht nur sein Grund.
"""
import json

from . import db, kern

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
    with db.schreiben(con):
        db.einfuegen(con, "plan_ereignis", projekt_id=pid, zeit_utc=db.jetzt(), von=von, art=BOGEN, bogen_id=bid,
                     text=json.dumps({"an": bool(an), "grund": grund}, ensure_ascii=False))
    return f"M{b['nr']} „{b['titel']}“: " + (f"geparkt – {grund}" if an else "wieder aufgenommen")


def aufgabe_grund(con, pid, von, aid, grund, an=True):
    """Grund zum Parken eines Pakets festhalten (von `aufgabe parken --grund`; wer parken darf, prüft wissen.einstufen vorher);
    an=False beim Wiederaufnehmen."""
    grund = " ".join((grund or "").split())[:MAX_GRUND]
    with db.schreiben(con):
        db.einfuegen(con, "plan_ereignis", projekt_id=pid, zeit_utc=db.jetzt(), von=von, art=AUFGABE, aufgabe_id=aid,
                     text=json.dumps({"an": bool(an), "grund": grund}, ensure_ascii=False))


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
    """{bogen_id: {"grund", "von", "zeit_utc"}} – nur, was gerade geparkt ist."""
    return _juengste(con, pid, BOGEN, "bogen_id")


def geparkte_aufgaben(con, pid):
    """{aufgabe_id: {"grund", "von", "zeit_utc"}} – alle Pakete mit Einstufung „geparkt“; Grund aus `aufgabe parken --grund`, sonst leer."""
    gruende = _juengste(con, pid, AUFGABE, "aufgabe_id")
    return {r["id"]: gruende.get(r["id"]) or {"grund": "", "von": r["geparkt_von"], "zeit_utc": r["geparkt_utc"]}
            for r in con.execute("SELECT id, geparkt_von, geparkt_utc FROM aufgabe WHERE projekt_id = ? AND einstufung = 'geparkt'"
                                 " AND status NOT IN ('fertig', 'verworfen')", (pid,))}
