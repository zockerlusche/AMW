"""Betrieb › Verbrauch: Kosten je Paket und Agent, Wartezeit, Limits und Eignung als Werte für die Seite (A2240, TH168, Kleinprobe
A2239 D2230 v2, Variante A: alles Messbare an einem Ort, kein eigener Reiter „Tokens“).

Nur Zusammenstellen, nichts neu berechnet und nichts gespeichert:
- Kosten: tokens_kosten.posten (A2233) im Zeitraum, je Paket summiert (tokens_kosten.auswerten). Headless = Paket der Art p.
  Runden und Modell der erfassten Läufe kommen aus denselben Kosten-Ereignissen; ein Fenster kennt nur seinen Kosten-Zähler
  – Rohwerte und Runden bleiben dort None (Lücke), nie 0.
- Wartezeit: tokens_wartezeit.projekt (A2236) im Zeitraum.
- Limits: messung.limits (A2288) für jedes Projekt aus der Einstellung limit_projekte; die übrigen Projekte stehen als Lücke
  (freischalten nur der Mensch). Je Ereignis nur Zeit, Projekt, Agent, Art und Fehlermeldung – nie Text der Sitzung.
- Eignung: tokens_eignung.werte (A2238).
Keine sichtbaren Texte (die Seite übersetzt die Kennungen).
"""
import datetime
import json
import statistics
from typing import Any

from . import db, einstellungen, eignung, messung, tokens_eignung, tokens_kosten, tokens_wartezeit

TAGE = (7, 30)
FEHLER_ZEICHEN = 160          # Fehlermeldung eines Limits: gekürzt, ohne Zeilenumbrüche


def _zeitraum(tage, jetzt=None):
    j = jetzt or datetime.datetime.now(datetime.timezone.utc)
    return j, (j - datetime.timedelta(days=tage)).strftime("%Y-%m-%dT%H:%M:%SZ")


def _median(werte):
    w = [x for x in werte if x is not None]
    return round(statistics.median(w), 4) if w else None


def _laeufe(con, pid, seit):
    """Runden und Modelle der erfassten Läufe je Paket im Zeitraum: {aufgabe_id: {"runden": n | None, "modelle": {kurz}}}."""
    aus = {}
    for r in con.execute("SELECT aufgabe_id, zeit_utc, text FROM plan_ereignis WHERE projekt_id = ? AND art = 'kosten'"
                         " AND aufgabe_id IS NOT NULL ORDER BY id", (pid,)):
        if db.utc_lesen(r["zeit_utc"]) < db.utc_lesen(seit):
            continue
        try:
            e = json.loads(r["text"] or "{}")
        except ValueError:
            continue
        if not isinstance(e, dict):
            continue
        d = aus.setdefault(r["aufgabe_id"], {"runden": None, "modelle": set()})
        if isinstance(e.get("turns"), int):
            d["runden"] = (d["runden"] or 0) + e["turns"]
        for m in str(e.get("modell") or "").split(","):
            if m.strip():
                d["modelle"].add(eignung.kurz(m))
    return aus


def _fenster_modell(con, pid, kennung, aid, merker):
    """Modell/Stufe mit den meisten Kosten eines Fenster-Pakets (aufwand, wie eignung._zeilen) oder None."""
    from . import aufwand
    if kennung not in merker:
        try:
            merker[kennung] = aufwand.je_agent_alle(con, pid, kennung)
        except Exception:                              # noqa: BLE001 – ein Modellname darf die Seite nie verhindern
            merker[kennung] = {}
    e = merker[kennung].get(aid) or {}
    if not e.get("modelle"):
        return None
    m, _, s = max(e["modelle"].items(), key=lambda x: x[1])[0].partition("/")
    return f"{eignung.kurz(m)}/{s}" if s else eignung.kurz(m)


def _cache_anteil(s):
    """Anteil Cache-Lesen an der Eingabe (Eingabe + Cache schreiben + Cache lesen) – None, wenn einer der drei fehlt."""
    teile = [s.get("eingabe"), s.get("cache_schreiben"), s.get("cache_lesen")]
    if any(x is None for x in teile) or not sum(teile):
        return None
    return round(s["cache_lesen"] / sum(teile), 2)


def pakete(con, pid, seit):
    """Je Paket mit Kosten im Zeitraum eine Zeile, jüngste zuerst."""
    liste = tokens_kosten.posten(con, pid, seit=seit)
    je = tokens_kosten.auswerten(liste, "paket")
    zuletzt = {}
    for x in liste:
        zuletzt[x["aufgabe_id"]] = x["zeit_utc"]
    p_pakete = {r[0] for r in con.execute("SELECT k.aufgabe_id FROM paket k JOIN aufgabe a ON a.id = k.aufgabe_id"
                                          " WHERE a.projekt_id = ? AND k.art = 'p'", (pid,))}
    laeufe, merker, aus = _laeufe(con, pid, seit), {}, []
    for aid, s in je.items():
        if aid is None:
            continue
        a = con.execute("SELECT titel, agent FROM aufgabe WHERE id = ?", (aid,)).fetchone()
        if not a:
            continue
        headless = aid in p_pakete
        l = laeufe.get(aid) or {}
        modell = ",".join(sorted(l.get("modelle") or ())) or (None if headless or not a["agent"]
                                                             else _fenster_modell(con, pid, a["agent"], aid, merker))
        aus.append({"aufgabe_id": aid, "titel": a["titel"], "agent": a["agent"], "headless": headless, "modell": modell,
                    "usd": s["usd"], "runden": l.get("runden"), "cache_anteil": _cache_anteil(s),
                    **{k: s[k] for k in tokens_kosten.ROHWERTE}, "luecken": sorted(s["luecken"]), "zuletzt_utc": zuletzt.get(aid)})
    aus.sort(key=lambda z: (db.utc_lesen(z["zuletzt_utc"]), z["aufgabe_id"]), reverse=True)
    return aus


def agenten(zeilen):
    """Je Agent (Headless zusammen): Pakete, Median und Summe der Kosten, Cache-Anteil (nur wo alle Rohwerte da sind)."""
    gruppen = {}
    for z in zeilen:
        gruppen.setdefault(("headless", None) if z["headless"] else ("fenster", z["agent"]), []).append(z)
    aus = []
    for (art, kennung), zs in gruppen.items():
        usd = [z["usd"] for z in zs if z["usd"] is not None]
        lesen = [z for z in zs if z["cache_anteil"] is not None]
        eingabe = sum(z["eingabe"] + z["cache_schreiben"] + z["cache_lesen"] for z in lesen)
        aus.append({"art": art, "agent": kennung, "pakete": len(zs), "median": _median(usd),
                    "summe": round(sum(usd), 2) if usd else None,
                    "cache_anteil": round(sum(z["cache_lesen"] for z in lesen) / eingabe, 2) if eingabe else None})
    aus.sort(key=lambda a: (a["art"] != "headless", a["agent"] or ""))
    return aus


def warten(con, pid, seit, jetzt):
    w = tokens_wartezeit.projekt(con, pid, von=seit, jetzt=jetzt)
    gruende = [{"grund": g, "s": s} for g, s in sorted(w["je_grund"].items(), key=lambda x: -x[1]) if s]
    return {"pakete": w["pakete"], "summe_s": w["warten_s"], "median_s": w["median_s"], "phasen": w["phasen"], "gruende": gruende}


def _fehler(e):
    roh = e.get("text") or e.get("fehler")
    return " ".join(str(roh).split())[:FEHLER_ZEICHEN] if roh else None


def limits(con, seit):
    """Limit-Ereignisse aller freigeschalteten Projekte (Einstellung limit_projekte), jüngste zuerst; dazu die Projekte ohne
    Freischaltung als Lücke."""
    frei = {str(n).lower() for n in einstellungen.wert("limit_projekte") or []}
    zeilen, gesperrt, offen = [], [], []
    for p in con.execute("SELECT id, name FROM projekt ORDER BY id").fetchall():
        if p["name"].lower() not in frei:
            gesperrt.append(p["name"])
            continue
        offen.append(p["name"])
        for e in messung.limits(con, p["id"], seit=seit):
            zeilen.append({"zeit_utc": e["zeit_utc"], "projekt_id": p["id"], "projekt": p["name"], "agent": e.get("agent") or e.get("von"),
                           "art": e.get("art"), "fenster": e.get("fenster"), "quelle": e.get("quelle"), "fehler": _fehler(e)})
    zeilen.sort(key=lambda z: db.utc_lesen(z["zeit_utc"]), reverse=True)
    return {"zeilen": zeilen, "freigeschaltet": offen, "nicht_freigeschaltet": gesperrt}


def daten(con, pid, tage=7, jetzt=None):
    """Alles für Betrieb › Verbrauch in einem Zeitraum von 7 oder 30 Tagen. Ein Teil, der scheitert, steht als None da."""
    tage = tage if tage in TAGE else TAGE[0]
    j, seit = _zeitraum(tage, jetzt)
    aus: dict[str, Any] = {"tage": tage}  # ohne Zeitpunkt: online wird nur hochgeladen, was sich geändert hat

    def teil(name, f):
        try:
            aus[name] = f()
        except Exception:                              # noqa: BLE001 – ein Teil darf die Seite nie verhindern
            aus[name] = None
    teil("pakete", lambda: pakete(con, pid, seit))
    aus["agenten"] = agenten(aus["pakete"]) if aus["pakete"] is not None else None
    if aus["pakete"] is not None:
        aus["kosten"] = {k: {"n": len(u), "median": _median(u)} for k, u in (
            ("headless", [z["usd"] for z in aus["pakete"] if z["headless"] and z["usd"] is not None]),
            ("fenster", [z["usd"] for z in aus["pakete"] if not z["headless"] and z["usd"] is not None]))}
    else:
        aus["kosten"] = None
    teil("warten", lambda: warten(con, pid, seit, j))
    teil("limits", lambda: limits(con, seit))
    teil("eignung", lambda: tokens_eignung.werte(con, pid))
    return aus
