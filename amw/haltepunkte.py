"""A2560: Haltepunkte als Ereignis – Stopp und Prüfpunkt hinter einer Zeile oder einem Paket (Chip), mit Regeln.

Ein Haltepunkt steht an einer Stelle im Projektweg: hinter einer Zeile ({"zeile": z} – „für alle“ der Zeile) oder hinter einem
Paket ({"paket": aid} – am Chip). Arten:
  stopp       – alle Pakete dahinter warten ganz (kein Start).
  pruefpunkt  – (A2096) die Pakete dahinter bauen weiter, nur ihr Live-Schritt wartet.

Aufheben geht nur durch „weiter“ vom Menschen. Ein erreichter Haltepunkt (alles davor fertig), zu dem der Mensch weiter gesagt
hat, ist verbraucht: gelaufen – er hält nie wieder etwas an.

Regeln beim Setzen:
  1. jede Art höchstens einmal je Stelle (solange sie aktiv ist),
  2. ein Haltepunkt für alle (hinter einer Zeile) entfernt dieselbe Art am Chip davor (hinter dem letzten Paket der Zeile),
  3. kein Stopp auf Stopp: kein Stopp an einer Stelle, an der schon ein aktiver Stopp wirkt (gleicher Punkt im Weg, etwa
     am letzten Chip einer Zeile, hinter der schon ein Stopp für alle steht).

Ereignisse, kein Schema (Tabelle plan_ereignis):
  haltepunkt         {"nach": {"zeile": z} | {"paket": aid}, "art": "stopp" | "pruefpunkt"}
  haltepunkt_weiter  {"haltepunkt": id}                    – der Mensch hebt auf (danach: gelaufen)
  haltepunkt_weg     {"haltepunkt": id, "warum": "..."}    – durch Regel 2 entfernt

Der Weg (plan) ist eine Liste von Zeilen in ihrer Reihenfolge: [{"zeile": z, "pakete": [aid, …]}, …]. „Dahinter“ heißt: später
im Weg. Die Regeln (setzen_pruefen, zustaende, wartegruende) sind rein und lesen nur, was man ihnen gibt; lesen/setzen/weiter
schreiben bzw. lesen die Ereignisse in der Datenbank.
"""
import json

ART, WEITER, WEG = "haltepunkt", "haltepunkt_weiter", "haltepunkt_weg"
ARTEN = ("stopp", "pruefpunkt")
SCHRITTE = ("start", "live")

AKTIV, ERREICHT, GELAUFEN, ENTFERNT = "aktiv", "erreicht", "gelaufen", "entfernt"


class HaltepunktFehler(ValueError):
    pass


# --- Stellen im Weg --------------------------------------------------------------------------------------------------------

def stelle(nach):
    """{"zeile": z} oder {"paket": aid} (auch als ("zeile", z) / ("paket", aid)) → ("zeile", z) bzw. ("paket", aid)."""
    if isinstance(nach, dict) and len(nach) == 1:
        (k, v), = nach.items()
    elif isinstance(nach, (tuple, list)) and len(nach) == 2:
        k, v = nach
    else:
        raise HaltepunktFehler("nach: {\"zeile\": …} oder {\"paket\": …}")
    if k not in ("zeile", "paket") or v is None:
        raise HaltepunktFehler("nach: {\"zeile\": …} oder {\"paket\": …}")
    return (k, v)


def _als_dict(st):
    return {st[0]: st[1]}


def _folge(plan):
    """Alle Pakete in der Reihenfolge des Wegs und je Zeile der Index hinter ihrem letzten Paket."""
    folge, ende = [], {}
    for z in plan:
        folge.extend(z.get("pakete") or [])
        ende[z["zeile"]] = len(folge)
    return folge, ende


def _punkt(plan, st):
    """Index im Weg, ab dem „dahinter“ beginnt (alle Pakete mit Index >= Punkt stehen dahinter)."""
    folge, ende = _folge(plan)
    if st[0] == "zeile":
        if st[1] not in ende:
            raise HaltepunktFehler(f"Zeile {st[1]} gibt es nicht")
        return ende[st[1]]
    if st[1] not in folge:
        raise HaltepunktFehler(f"A{st[1]} steht nicht im Weg")
    return folge.index(st[1]) + 1


def chip_davor(plan, zeile):
    """Das letzte Paket der Zeile (der Chip direkt vor dem Haltepunkt für alle) – None bei leerer Zeile."""
    for z in plan:
        if z["zeile"] == zeile:
            p = z.get("pakete") or []
            return p[-1] if p else None
    raise HaltepunktFehler(f"Zeile {zeile} gibt es nicht")


# --- Ereignisse auswerten --------------------------------------------------------------------------------------------------

def _daten(e):
    d = e.get("daten")
    if d is None:
        try:
            d = json.loads(e.get("text") or "{}")
        except ValueError:
            d = {}
    return d if isinstance(d, dict) else {}


def haltepunkte(ereignisse):
    """Alle gesetzten Haltepunkte in Reihenfolge: [{"id", "art", "stelle", "nach", "von", "weiter": bool, "entfernt": bool}]."""
    aus, nach_id = [], {}
    for e in sorted(ereignisse, key=lambda x: x["id"]):
        d = _daten(e)
        if e["art"] == ART:
            try:
                st = stelle(d.get("nach"))
            except HaltepunktFehler:
                continue
            if d.get("art") not in ARTEN:
                continue
            h = {"id": e["id"], "art": d["art"], "stelle": st, "nach": _als_dict(st), "von": e.get("von"),
                 "weiter": False, "entfernt": False}
            aus.append(h)
            nach_id[e["id"]] = h
        elif e["art"] in (WEITER, WEG):
            h = nach_id.get(d.get("haltepunkt"))
            if h is not None:
                h["weiter" if e["art"] == WEITER else "entfernt"] = True
    return aus


def zustaende(plan, ereignisse, fertig=()):
    """Jeder Haltepunkt mit Zustand:
       entfernt  – durch Regel 2 weg,
       gelaufen  – der Mensch hat weiter gesagt (verbraucht, hält nichts mehr),
       erreicht  – alles davor ist fertig, er hält, bis der Mensch weiter sagt,
       aktiv     – gesetzt, davor läuft noch etwas; er hält die Pakete dahinter schon an.
    Haltepunkte an Stellen, die nicht (mehr) im Weg stehen, fehlen."""
    fertig = set(fertig)
    folge, _ = _folge(plan)
    aus = []
    for h in haltepunkte(ereignisse):
        try:
            p = _punkt(plan, h["stelle"])
        except HaltepunktFehler:
            continue
        if h["entfernt"]:
            z = ENTFERNT
        elif h["weiter"]:
            z = GELAUFEN
        elif all(a in fertig for a in folge[:p]):
            z = ERREICHT
        else:
            z = AKTIV
        aus.append(dict(h, punkt=p, zustand=z))
    return aus


def _haltend(plan, ereignisse, fertig=()):
    return [h for h in zustaende(plan, ereignisse, fertig) if h["zustand"] in (AKTIV, ERREICHT)]


def wartegruende(plan, ereignisse, fertig=()):
    """Je Paket, das auf einen Haltepunkt wartet: aid → [{"haltepunkt", "art", "nach", "schritt", "text"}].
    schritt: "start" bei einem Stopp (das Paket wartet ganz), "live" bei einem Prüfpunkt (nur der Live-Schritt wartet).
    Fertige Pakete warten auf nichts."""
    fertig = set(fertig)
    folge, _ = _folge(plan)
    aus = {}
    for h in _haltend(plan, ereignisse, fertig):
        for aid in folge[h["punkt"]:]:
            if aid in fertig:
                continue
            aus.setdefault(aid, []).append({"haltepunkt": h["id"], "art": h["art"], "nach": h["nach"],
                                            "schritt": "start" if h["art"] == "stopp" else "live", "text": text(h)})
    return aus


def wartegrund(plan, ereignisse, aid, schritt="start", fertig=()):
    """Der Wartegrund für einen Schritt eines Pakets (Text des vordersten haltenden Haltepunkts) oder None.
    schritt "start": nur ein Stopp hält an; schritt "live": Stopp und Prüfpunkt halten an."""
    if schritt not in SCHRITTE:
        raise HaltepunktFehler("schritt: " + " | ".join(SCHRITTE))
    for g in wartegruende(plan, ereignisse, fertig).get(aid, []):
        if schritt == "live" or g["schritt"] == "start":
            return g["text"]
    return None


def text(h):
    wo = f"Zeile {h['stelle'][1]}" if h["stelle"][0] == "zeile" else f"A{h['stelle'][1]}"
    return f"{'Stopp' if h['art'] == 'stopp' else 'Prüfpunkt'} hinter {wo} – weiter nur vom Menschen"


# --- Regeln beim Setzen ----------------------------------------------------------------------------------------------------

def setzen_pruefen(plan, ereignisse, nach, art, fertig=()):
    """Prüft einen neuen Haltepunkt gegen die Regeln. Rückgabe: {"nach", "art", "entfernen": [ids]} – die ids sind
    Haltepunkte derselben Art am Chip davor (Regel 2). Ein Regelverstoß wirft HaltepunktFehler."""
    if art not in ARTEN:
        raise HaltepunktFehler("art: " + " | ".join(ARTEN))
    st = stelle(nach)
    punkt = _punkt(plan, st)
    haltend = _haltend(plan, ereignisse, fertig)
    if any(h["stelle"] == st and h["art"] == art for h in haltend):
        raise HaltepunktFehler(f"{text({'stelle': st, 'art': art}).split(' – ')[0]} steht schon (jede Art einmal je Stelle)")
    entfernen = []
    if st[0] == "zeile":
        chip = chip_davor(plan, st[1])
        if chip is not None:
            entfernen = [h["id"] for h in haltend if h["stelle"] == ("paket", chip) and h["art"] == art]
    if art == "stopp" and any(h["art"] == "stopp" and h["punkt"] == punkt and h["id"] not in entfernen for h in haltend):
        raise HaltepunktFehler("kein Stopp auf Stopp: an dieser Stelle hält schon ein Stopp")
    return {"nach": _als_dict(st), "art": art, "entfernen": entfernen}


def weiter_pruefen(ereignisse, hid, rolle):
    """Nur der Mensch hebt einen Haltepunkt auf, und nur einen, der noch hält."""
    if rolle != "mensch":
        raise HaltepunktFehler("weiter sagt nur der Mensch")
    for h in haltepunkte(ereignisse):
        if h["id"] == hid:
            if h["entfernt"]:
                raise HaltepunktFehler(f"Haltepunkt {hid} ist entfernt")
            if h["weiter"]:
                raise HaltepunktFehler(f"Haltepunkt {hid} ist schon gelaufen")
            return h
    raise HaltepunktFehler(f"Haltepunkt {hid} gibt es nicht")


# --- Datenbank (plan_ereignis) ---------------------------------------------------------------------------------------------

def _jetzt():
    from datetime import datetime, timezone
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def lesen(con, pid):
    return [{"id": r[0], "art": r[1], "von": r[2], "text": r[3]} for r in con.execute(
        "SELECT id, art, von, text FROM plan_ereignis WHERE projekt_id = ? AND art IN (?, ?, ?) ORDER BY id", (pid, ART, WEITER, WEG))]


def _schreiben(con, pid, von, art, daten, aufgabe_id=None):
    cur = con.execute("INSERT INTO plan_ereignis (projekt_id, zeit_utc, von, art, aufgabe_id, text) VALUES (?, ?, ?, ?, ?, ?)",
                      (pid, _jetzt(), von, art, aufgabe_id, json.dumps(daten, ensure_ascii=False)))
    return cur.lastrowid


def setzen(con, pid, plan, nach, art, von, fertig=()):
    """Setzt einen Haltepunkt nach den Regeln. Rückgabe: {"id", "entfernt": [ids]}."""
    p = setzen_pruefen(plan, lesen(con, pid), nach, art, fertig)
    for hid in p["entfernen"]:
        _schreiben(con, pid, von, WEG, {"haltepunkt": hid, "warum": "Haltepunkt für alle derselben Art"})
    aid = p["nach"].get("paket")
    neu = _schreiben(con, pid, von, ART, {"nach": p["nach"], "art": art}, aufgabe_id=aid)
    return {"id": neu, "entfernt": p["entfernen"]}


def weiter(con, pid, hid, von, rolle):
    """Der Mensch hebt den Haltepunkt auf – danach ist er gelaufen."""
    weiter_pruefen(lesen(con, pid), hid, rolle)
    return _schreiben(con, pid, von, WEITER, {"haltepunkt": hid})
