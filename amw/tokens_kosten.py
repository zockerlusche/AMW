"""Kosten je Paket und je Agent mit Rohwerten (A2233, TH168 MESSEN): nur Werte, keine Texte, nichts wird gesteuert.

Zwei Quellen, dieselben wie messung.kosten (D1531 §10):
- Kosten-Zähler der Sitzungen (`verbrauch`, Fenster-Agenten): jeder Zuwachs zwischen zwei Messpunkten gehört zu der Aufgabe,
  die der Agent gerade in Arbeit hatte – dieselbe Zuordnung wie aufwand._zuordnen, dieselbe Zählweise (aufwand._zuwachs,
  A1992: gesunkener Zähler zählt nur unter NEU_UNTER_USD neu, sonst neue Grundlinie). Der Zähler kennt nur Dollar: die
  Rohwerte fehlen dort und werden als Lücke geführt.
- Erfasste Läufe (plan_ereignis „kosten“, z. B. claude -p): total_cost_usd und die Rohwerte Eingabe, Cache-Schreiben,
  Cache-Lesen, Ausgabe und Denken, so wie messung.erfassen sie gespeichert hat. Was fehlt, bleibt None.

Jeder Posten ist ein Dict {"quelle", "zeit_utc", "projekt_id", "agent", "aufgabe_id", "usd", <ROHWERTE>, "luecken"}.
`summe` zählt fehlende Werte nie als 0: ein Feld ist None, wenn kein Posten es hat, und je Feld steht, wie vielen Posten
es fehlt. Lücken sind Kennungen (LUECKE_*), keine Sätze. Kein Schema, kein KI-Aufruf.
"""
import json

from . import aufwand, db

ROHWERTE = ("eingabe", "cache_schreiben", "cache_lesen", "ausgabe", "denken")
FELDER = ("usd",) + ROHWERTE

QUELLE_ZAEHLER = "zaehler"
QUELLE_ERFASST = "erfasst"

LUECKE_ROHWERTE_ZAEHLER = "zaehler_ohne_rohwerte"     # der Sitzungs-Zähler liefert nur Dollar
LUECKE_KOSTEN_UNBEKANNT = "kosten_unbekannt"           # Lauf ohne Ergebnis (messung.erfassen unbekannt=True)
LUECKE_OHNE_AGENT = "ohne_agent"                       # Aufgabe ohne eingetragenen Agenten
LUECKE_NAEHERUNG = "zuordnung_genaehert"               # mehrere Aufgaben zugleich offen (wie aufwand „naeherung“)
LUECKE_ERSTER_MESSPUNKT = "erster_messpunkt_zaehlt_nicht"   # Stand vor dem ersten Messpunkt einer Sitzung ist unbekannt
LUECKE_KEINE_MESSUNG = "keine_messung"                 # weder Zähler-Zuwachs noch erfasster Lauf


def _fehlt(feld):
    return f"{feld}_fehlt"


def _zahl(x):
    return x if isinstance(x, (int, float)) and not isinstance(x, bool) else None


# --- Posten ------------------------------------------------------------------------------------------------------------

def _zaehler_posten(con, pid, kennung):
    """Je Zuwachs des Sitzungs-Zählers ein Posten, der Aufgabe zugeordnet wie in aufwand._zuordnen (A1844, A1992)."""
    aufgaben = aufwand._aufgaben(con, pid, kennung)
    if not aufgaben:
        return []
    warten = {a["id"]: [] for a in aufgaben}
    for g in con.execute("SELECT aufgabe_id, angelegt_utc, erledigt_utc FROM wartegrund WHERE aufgabe_id IN (SELECT value FROM json_each(?))",
                         (json.dumps(list(warten)),)):
        warten[g["aufgabe_id"]].append((g["angelegt_utc"], g["erledigt_utc"] or "9"))
    aus, vorher = [], {}
    for z in aufwand._zeilen(con, pid, kennung, ""):
        alt = vorher.get(z["sitzung_id"])
        vorher[z["sitzung_id"]] = z["kosten_usd"]
        if alt is None:
            continue
        zuwachs = aufwand._zuwachs(z, alt)
        if zuwachs <= 0:
            continue
        t = z["zeit_utc"]
        offen = [a for a in aufgaben if a["begonnen_utc"] <= t and (not a["fertig_utc"] or a["fertig_utc"] >= t)]
        if not offen:
            continue
        aktiv = [a for a in offen if not any(v <= t < b for v, b in warten[a["id"]])] or offen
        a = max(aktiv, key=lambda x: (x["begonnen_utc"], x["id"]))
        luecken = [LUECKE_ROHWERTE_ZAEHLER] + ([LUECKE_NAEHERUNG] if len(aktiv) > 1 else [])
        aus.append({"quelle": QUELLE_ZAEHLER, "zeit_utc": t, "projekt_id": pid, "agent": kennung, "aufgabe_id": a["id"],
                    "sitzung_id": z["sitzung_id"], "usd": zuwachs, **{k: None for k in ROHWERTE}, "luecken": luecken})
    return aus


def _erfasst_posten(con, pid, aid=None):
    """Je erfasstem Lauf (plan_ereignis „kosten“) ein Posten mit total_cost_usd und Rohwerten; Fehlendes bleibt None."""
    sql = ("SELECT e.zeit_utc, e.aufgabe_id, e.text, a.agent FROM plan_ereignis e JOIN aufgabe a ON a.id = e.aufgabe_id"
           " WHERE e.projekt_id = ? AND e.art = 'kosten'")
    p = [pid]
    if aid is not None:
        sql += " AND e.aufgabe_id = ?"
        p.append(aid)
    aus = []
    for r in con.execute(sql + " ORDER BY e.id", p):
        try:
            e = json.loads(r["text"] or "{}")
        except ValueError:
            continue
        if not isinstance(e, dict):
            continue
        werte = {k: _zahl(e.get(k)) for k in FELDER}
        luecken = []
        if werte["usd"] is None:
            luecken.append(LUECKE_KOSTEN_UNBEKANNT if e.get("unbekannt") else _fehlt("usd"))
        luecken += [_fehlt(k) for k in ROHWERTE if werte[k] is None]
        if not r["agent"]:
            luecken.append(LUECKE_OHNE_AGENT)
        aus.append({"quelle": QUELLE_ERFASST, "zeit_utc": r["zeit_utc"], "projekt_id": pid, "agent": r["agent"] or None,
                    "aufgabe_id": r["aufgabe_id"], **werte, "modell": e.get("modell"), "luecken": luecken})
    return aus


def posten(con, pid=None, agent=None, aufgabe_id=None, seit=None, bis=None):
    """Alle Kosten-Posten (beide Quellen), nach Zeit sortiert. pid=None: alle Projekte. seit/bis: UTC-Text, bis ausschließlich."""
    pids = [pid] if pid is not None else [r[0] for r in con.execute("SELECT id FROM projekt ORDER BY id")]
    aus = []
    for p in pids:
        if aufgabe_id is not None:
            a = con.execute("SELECT agent FROM aufgabe WHERE id = ? AND projekt_id = ?", (aufgabe_id, p)).fetchone()
            if not a:
                continue
            kennungen = [a["agent"]] if a["agent"] else []
        else:
            kennungen = [r[0] for r in con.execute("SELECT DISTINCT agent FROM aufgabe WHERE projekt_id = ? AND agent IS NOT NULL"
                                                   " AND begonnen_utc IS NOT NULL ORDER BY agent", (p,))]
        if agent is not None:
            kennungen = [k for k in kennungen if k == agent]
        for k in kennungen:
            aus += _zaehler_posten(con, p, k)
        aus += _erfasst_posten(con, p, aufgabe_id)
    if agent is not None:
        aus = [x for x in aus if x["agent"] == agent]
    if aufgabe_id is not None:
        aus = [x for x in aus if x["aufgabe_id"] == aufgabe_id]
    if seit:
        aus = [x for x in aus if db.utc_lesen(x["zeit_utc"]) >= db.utc_lesen(seit)]
    if bis:
        aus = [x for x in aus if db.utc_lesen(x["zeit_utc"]) < db.utc_lesen(bis)]
    aus.sort(key=lambda x: (db.utc_lesen(x["zeit_utc"]), x["quelle"]))
    return aus


# --- Summe und Auswertung ----------------------------------------------------------------------------------------------

def summe(liste):
    """{"n", "usd", <ROHWERTE>, "fehlt": {feld: anzahl}, "luecken": {kennung: anzahl}, "quellen": {quelle: usd}}.
    Ein Feld ist die Summe der Posten, die es haben, und None, wenn keiner es hat – nie eine 0 für Unbekanntes."""
    aus = {"n": len(liste), **{k: None for k in FELDER}, "fehlt": {}, "luecken": {}, "quellen": {}}
    for x in liste:
        for k in FELDER:
            v = x.get(k)
            if v is None:
                aus["fehlt"][k] = aus["fehlt"].get(k, 0) + 1
            else:
                aus[k] = (aus[k] or 0) + v
        for l in x.get("luecken") or ():
            aus["luecken"][l] = aus["luecken"].get(l, 0) + 1
        if x.get("usd") is not None:
            aus["quellen"][x["quelle"]] = round(aus["quellen"].get(x["quelle"], 0.0) + x["usd"], 4)
    if aus["usd"] is not None:
        aus["usd"] = round(aus["usd"], 4)
    aus["total_cost_usd"] = aus["usd"]
    return aus


def _lokal(utc, zone):
    t = db.utc_lesen(utc)
    return t.astimezone(zone) if zone is not None else t.astimezone()


def tag(utc, zone=None):
    """Kalendertag „JJJJ-MM-TT“ (Ortszeit des PCs oder `zone`)."""
    return _lokal(utc, zone).date().isoformat()


def woche(utc, zone=None):
    """ISO-Woche „JJJJ-Www“ (Ortszeit des PCs oder `zone`)."""
    j, w, _ = _lokal(utc, zone).isocalendar()
    return f"{j}-W{w:02d}"


SCHLUESSEL = {
    "tag": lambda x, zone: tag(x["zeit_utc"], zone),
    "woche": lambda x, zone: woche(x["zeit_utc"], zone),
    "projekt": lambda x, zone: x["projekt_id"],
    "agent": lambda x, zone: (x["projekt_id"], x["agent"]),
    "paket": lambda x, zone: x["aufgabe_id"],
}


def auswerten(liste, nach, zone=None):
    """{schluessel: summe} – nach „tag“, „woche“, „projekt“, „agent“ ((projekt_id, kennung)) oder „paket“ (aufgabe_id).
    `nach` darf auch ein Tupel davon sein, dann ist der Schlüssel ein Tupel (z. B. ("woche", "projekt"))."""
    teile = (nach,) if isinstance(nach, str) else tuple(nach)
    for t in teile:
        if t not in SCHLUESSEL:
            raise ValueError(f"unbekannte Auswertung: {t!r}")
    gruppen = {}
    for x in liste:
        k = tuple(SCHLUESSEL[t](x, zone) for t in teile)
        gruppen.setdefault(k[0] if len(k) == 1 else k, []).append(x)
    return {k: summe(v) for k, v in gruppen.items()}


# --- Bequeme Zugänge ---------------------------------------------------------------------------------------------------

def _grundluecken(liste, agent=True):
    """Lücken, die nicht an einem Posten hängen: keine Messung überhaupt, kein Agent, der erste Messpunkt je Sitzung."""
    aus = [] if liste else [LUECKE_KEINE_MESSUNG]
    if not agent:
        aus.append(LUECKE_OHNE_AGENT)
    if any(x["quelle"] == QUELLE_ZAEHLER for x in liste):
        aus.append(LUECKE_ERSTER_MESSPUNKT)
    return aus


def je_paket(con, pid, aid):
    """Kosten eines Pakets: summe() seiner Posten, dazu aufgabe_id, agent und "grundluecken". Ohne Posten: n = 0, alle Felder
    None (keine 0). None, wenn es die Aufgabe im Projekt nicht gibt."""
    a = con.execute("SELECT agent FROM aufgabe WHERE id = ? AND projekt_id = ?", (aid, pid)).fetchone()
    if not a:
        return None
    liste = posten(con, pid, aufgabe_id=aid)
    return {"projekt_id": pid, "aufgabe_id": aid, "agent": a["agent"] or None, **summe(liste),
            "grundluecken": _grundluecken(liste, bool(a["agent"]))}


def je_agent(con, pid, kennung, seit=None, bis=None):
    """Kosten eines Agenten im Projekt: gesamt (summe), "grundluecken" und je Paket {"pakete": {aufgabe_id: summe}}."""
    liste = posten(con, pid, agent=kennung, seit=seit, bis=bis)
    return {"projekt_id": pid, "agent": kennung, **summe(liste), "grundluecken": _grundluecken(liste),
            "pakete": auswerten(liste, "paket")}
