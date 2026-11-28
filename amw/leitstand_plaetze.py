"""A2230: Daten des Leitstands v4 (Lücke aus D2179) – je Headless-Platz „belegt seit“ oder „frei ab“ mit Grund. Nur lesend, ohne Seite.

plaetze(con, pid, jetzt=None) → [{...}] je eingerichtetem Platz (platz.plaetze), nach Nummer; ohne Plätze eine leere Liste.

Belegt (der Platz hält ein Paket – disponent.belegte_plaetze, von laeuft bis merge_reihe; angenommene geben ihn frei):
  {"nr", "belegt": True, "seit_utc" (Start laut Belegungs-Vermerk), "aufgabe", "nummer" ("A12"), "titel", "zustand",
   "projekt_id", "projekt", "frei_ab_utc": None, "grund": None, "art": None}
Frei:
  {"nr", "belegt": False, "seit_utc": None, "aufgabe": None, …, "frei_ab_utc", "grund", "art"}
  grund (Wert, kein Text):
  - None: der Platz nimmt sofort ein Paket (frei_ab_utc = jetzt).
  - GESPERRT: die AMW startet nichts; art sagt, warum – AUSGESCHALTET (Projekt-Schalter), WARTUNG (Wartungsmodus), PAUSE
    (Pause des Projekts oder des Wächters), PC_GRENZE (plaetze_pc erreicht). frei_ab_utc: das Ende der Pause, sonst None (offen).
  - WOCHENLIMIT: Verbrauch des Kontos an der Grenze limit_halt (wie Wächter-Regel 8); frei_ab_utc = der nächste Wochen-Reset (oder None).
  - ZEITLIMIT: die 5-Stunden-Grenze des Kontos ist ausgeschöpft (zuletzt gemeldete Sitzung, ZEITLIMIT_AB); frei_ab_utc = ihr Reset.
  Gelten mehrere, zählt der erste in dieser Reihenfolge: ausgeschaltet, Wartung, Pause, Wochenlimit, Zeitlimit, PC-Grenze.

Die Gründe gelten für alle freien Plätze des Projekts gleich (sie hängen am Projekt und am Konto, nicht am einzelnen Platz).
amw/platz.py und amw/belegung.py werden nur gelesen.
"""
import datetime

from . import db, kern

UTC = datetime.timezone.utc
GESPERRT, WOCHENLIMIT, ZEITLIMIT = "gesperrt", "wochenlimit", "zeitlimit"
AUSGESCHALTET, WARTUNG, PAUSE, PC_GRENZE = "ausgeschaltet", "wartung", "pause", "pc_grenze"
ZEITLIMIT_AB = 100               # % der 5-Stunden-Grenze: ab hier kann ein Headless-Arbeiter nicht arbeiten


def _iso(t):
    return t.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ") if t else None


def _zeit(x):
    """datetime (UTC) aus datetime oder Text, sonst None."""
    if isinstance(x, datetime.datetime):
        return x if x.tzinfo else x.replace(tzinfo=UTC)
    if not x:
        return None
    try:
        return db.utc_lesen(str(x))
    except (TypeError, ValueError):
        try:
            t = datetime.datetime.fromisoformat(str(x).strip().replace(" ", "T").replace("Z", "+00:00"))
        except ValueError:
            return None
        return t if t.tzinfo else t.replace(tzinfo=UTC)


def plaetze(con, pid, jetzt=None, lage=None):
    """Je Platz belegt seit / frei ab mit Grund (Aufbau: Kopf dieses Moduls). lage: Wochenlimit-Lage (sonst tokenprognose.lage_gemerkt)."""
    from . import disponent, platz
    uhr = _zeit(jetzt) or datetime.datetime.now(UTC)
    alle = platz.plaetze(con, pid)
    if not alle:
        return []
    belegt = disponent.belegte_plaetze(con, pid)                 # {Platz: Aufgabe}
    zeilen = {}
    if belegt:
        ids = list(belegt.values())
        zeilen = {r["id"]: r for r in con.execute(
            f"SELECT a.id, a.titel, k.zustand, p.id AS projekt_id, p.name FROM aufgabe a JOIN paket k ON k.aufgabe_id = a.id"
            f" JOIN projekt p ON p.id = a.projekt_id WHERE a.id IN ({','.join('?' * len(ids))})", ids)}
    frei = None                                                   # (frei_ab, grund, art) – erst gerechnet, wenn ein Platz frei ist
    aus = []
    for p in alle:
        aid = belegt.get(p["nr"])
        if aid is not None:
            r = zeilen.get(aid)
            v = disponent.vermerk(con, pid, aid) or {}
            aus.append({"nr": p["nr"], "belegt": True, "seit_utc": v.get("start_utc"), "aufgabe": aid, "nummer": f"A{aid}",
                        "titel": r["titel"] if r else None, "zustand": r["zustand"] if r else None,
                        "projekt_id": r["projekt_id"] if r else pid, "projekt": r["name"] if r else None,
                        "frei_ab_utc": None, "grund": None, "art": None})
            continue
        if frei is None:
            frei = _frei(con, pid, uhr, lage)
        ab, grund, art = frei
        aus.append({"nr": p["nr"], "belegt": False, "seit_utc": None, "aufgabe": None, "nummer": None, "titel": None, "zustand": None,
                    "projekt_id": pid, "projekt": _name(con, pid), "frei_ab_utc": _iso(ab), "grund": grund, "art": art})
    return aus


def _name(con, pid):
    r = con.execute("SELECT name FROM projekt WHERE id = ?", (pid,)).fetchone()
    return r[0] if r else None


def _frei(con, pid, uhr, lage):
    """(frei_ab, grund, art) für einen freien Platz des Projekts."""
    from . import waechter
    if kern.projekt_schalter(con, pid) != "an":
        return None, GESPERRT, AUSGESCHALTET
    z = waechter.zustand()
    if z["wartung"]:
        return None, GESPERRT, WARTUNG
    p = _pause(con, pid, z, uhr)
    if p is not False:
        return p, GESPERRT, PAUSE
    w = _wochenlimit(con, pid, lage)
    if w is not False:
        return w, WOCHENLIMIT, None
    t = _zeitlimit(con, uhr)
    if t is not None:
        return t, ZEITLIMIT, None
    pc = waechter.pc_belegt(con)
    if pc["grenze"] and len(pc["arbeiten"]) >= pc["grenze"]:
        return None, GESPERRT, PC_GRENZE
    return uhr, None, None


def _pause(con, pid, z, uhr):
    """Ende der Pause (datetime oder None = ohne Ende) – False, wenn keine gilt. Pause des Projekts (pause) oder des Wächters (PC)."""
    from . import pause
    enden, an = [], False
    try:
        pp = pause._letzte(con, pid)
    except Exception:                                             # noqa: BLE001 – unlesbares Ereignis: keine Projekt-Pause
        pp = None
    if pp:
        bis = _zeit(pp.get("bis"))
        if bis is None or bis > uhr:
            an = True
            enden.append(bis)
    if z["pause"]:
        bis = _zeit(z["pause"].get("bis"))
        if bis is None or bis > uhr:
            an = True
            enden.append(bis)
    if not an:
        return False
    return None if None in enden else max(enden)


def _wochenlimit(con, pid, lage):
    """Nächster Reset (datetime oder None), wenn der Verbrauch an der Grenze limit_halt liegt – sonst False (wie Wächter-Regel 8)."""
    from . import waechter
    if lage is None:
        try:
            from . import tokenprognose
            lage = tokenprognose.lage_gemerkt(con) or {}
        except Exception:                                         # noqa: BLE001 – ohne Messung kein Grund
            lage = {}
    wert, grenze = lage.get("wert"), waechter.limit_grenze(con, pid)
    if wert is None or grenze is None or wert < grenze:
        return False
    return _zeit(lage.get("reset_utc"))


def _zeitlimit(con, uhr):
    """Reset der 5-Stunden-Grenze (datetime), wenn die zuletzt gemeldete Sitzung sie ausgeschöpft nennt und der Reset noch kommt."""
    r = con.execute("SELECT limit_5h, limit_5h_reset_utc FROM sitzung WHERE limit_5h IS NOT NULL AND status_utc IS NOT NULL"
                    " ORDER BY status_utc DESC LIMIT 1").fetchone()
    if not r or (r[0] or 0) < ZEITLIMIT_AB:
        return None
    reset = _zeit(r[1])
    return reset if reset and reset > uhr else None
