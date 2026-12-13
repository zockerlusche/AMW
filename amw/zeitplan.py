"""A2045 (V7, D1531 §8): Zeitplan je Paket – geplante Start- und Endzeit.

Grundlage ist die berechnete Reihenfolge (reihenfolge.berechnen: Meilenstein, läuft/startklar, kritischer Pfad, Rang) mit der
Dauer je Paket (gemessen P50, sonst Schätzung oder Vorgabe nach Größe). Die AMW legt die Pakete in dieser Reihenfolge auf ihre
Ressourcen:
- Headless (p-Paket): die Arbeitsplätze des Projekts (platz.plaetze) – so viele gleichzeitig, wie es Plätze gibt;
- Fenster: der Agent, dem das Paket gehört – ein Paket nach dem anderen;
- ohne Agent und ohne Platz: nur die Vorgänger begrenzen; die Zeile sagt „ohne Agent“ bzw. „kein Platz“.
Ein Paket beginnt frühestens jetzt, nach dem Ende all seiner offenen Vorgänger und sobald seine Ressource frei ist. Was läuft,
beginnt bei seinem Start (begonnen_utc). Dauert es länger als geplant, endet es „jetzt“ und die Zeile nennt „+n min“ – die
Pakete dahinter rücken mit. Pakete mit gleicher geplanter Startminute laufen „gleichzeitig“. Solange die Pause des Projekts an ist
(A2138), beginnt nichts vor ihrem Ende; ohne Ende ist die Zeit unbekannt.

Nur Rechnung, nichts wird gespeichert (bei jedem Abruf neu, wie die Prognose).

A2558: „nie gleichzeitig“ (in der Liste des einen oder des anderen) und dieselbe „gleiche Ressource“ (ohne Groß/Klein, z. B.
Bildschirm, GPU) legt der Zeitplan nacheinander – dieselbe Regel wie Verteilen (arbeitspaket.nebenlaeufer) und Disponent: ein Paket
beginnt erst, wenn jedes solche schon geplante Paket geendet hat. Laufendes bleibt, wie es läuft. Die Kerne der Testläufe (A2458)
teilt die Lauf-Schlange beim Einlass; der Zeitplan rechnet in Paketen, nicht in Kernen.
Zeilen für den Ablauf: Pakete mit gleicher geplanter Startminute bilden eine Zeile („zeilen“, nach Start geordnet; Pakete, die auf
einen Menschen oder eine Pause ohne Ende warten, in einer letzten Zeile ohne Zeit). Jedes Paket trägt seine „stufe“: die Nummer
seiner Zeile ab 1 – Laufendes Stufe 0 (es steht in keiner Zeile).

A2956 (Marcels Hinweis 13.12., KR28): Pakete aus einem nicht gestarteten Meilenstein (Status geplant oder zurückgestellt) tragen
„nicht_gestartet“ – die Ablauf-Reihe (ablauf_api.ansicht) zeigt sie mit diesem Zustand und ohne Uhrzeit; die Rechnung hier bleibt.
Aufgaben ohne Agentenarbeit (Aufgabenart „Erledigung“, gelesen wie kern.merkmale – das neueste Ereignis) tragen gruppe
„ohne_agentenarbeit“ und belegen weder Agent noch Platz noch eine Sperre (nur ihre Vorgänger begrenzen sie); die Ablauf-Reihe zeigt sie
ohne Zeiten in einer eigenen Gruppe. Verteilen und Disponent bleiben, wie sie sind.
"""
import datetime

from . import db

UTC = datetime.timezone.utc
PAUSE = "Pause"                                         # wartet_auf während einer Pause ohne Ende (A2138)
NICHT_GESTARTET = "nicht_gestartet"                     # A2956: Zustand in der Ablauf-Reihe – Paket aus einem nicht gestarteten Meilenstein
OHNE_ARBEIT = "ohne_agentenarbeit"                      # A2956: gruppe einer Aufgabe ohne Agentenarbeit (Aufgabenart „Erledigung“)
BOGEN_NICHT_GESTARTET = ("geplant", "zurueckgestellt")


def _iso(t):
    return t.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ") if t else None


def _zeit(text):
    try:
        return db.utc_lesen(text) if text else None
    except (ValueError, TypeError):
        return None


def _ressource(a, art):
    if art == "p":
        return "headless"
    return f"agent:{a['agent']}" if a["agent"] else None


def _merkmale(f):
    """A2558: (nie gleichzeitig als Menge von Nummern, Ressource klein geschrieben oder None) aus den Paketfeldern."""
    nie = set()
    for x in f.get("nie_gleichzeitig") or []:
        try:
            nie.add(int(x))
        except (TypeError, ValueError):
            continue
    return nie, (f.get("gleiche_ressource") or "").strip().casefold() or None


def _sperrt(aid, nie, res, bid, b_nie, b_res):
    """A2558: Dürfen die beiden Pakete nie zur selben Zeit arbeiten? (wie arbeitspaket.nebenlaeufer)"""
    return bid in nie or aid in b_nie or (res is not None and res == b_res)


def pause_lage(con, pid):
    """A2138: (an, Ende) der Pause dieses Projekts – Ende None: keine Pause oder eine ohne (lesbares) Ende. Ob ein Ende schon vorbei ist,
    sagt die Uhr des Aufrufers."""
    from . import pause
    p = pause._letzte(con, pid)
    return p is not None, _zeit(p.get("bis")) if p else None


def berechnen(con, pid, jetzt=None):
    """{"jetzt", "plaetze", "pakete": [{aid, titel, agent, art, ressource, zustand, platz, start_utc, ende_utc, dauer_min, plus_min,
    gleichzeitig, nach, hinweis, wartet_auf, gruppe, nicht_gestartet}]} – A2956: gruppe „ohne_agentenarbeit“ oder None, nicht_gestartet
    True für ein nicht laufendes Paket aus einem nicht gestarteten Meilenstein; wartet_auf: Name des Menschen (A2096, Prüfpunkt) oder „Pause“ (A2138, ohne Ende), die Zeit ist dann unbekannt – in der Reihenfolge von reihenfolge.berechnen."""
    from . import arbeitspaket, kern, planung, platz, reihenfolge
    jetzt = jetzt or datetime.datetime.now(UTC)
    reihe = reihenfolge.berechnen(con, pid)
    offen = {z["aid"] for z in reihe}
    n_plaetze = len(platz.plaetze(con, pid))
    headless = [jetzt] * n_plaetze                      # wann jeder Platz frei wird
    agenten = {}                                        # Agent → frei ab
    ende = {}                                           # aid → geplantes Ende
    vor = {z["aid"]: [v for v in planung.vorgaenger(con, z["aid"]) if v in offen] for z in reihe}
    zeilen = {r["id"]: r for r in con.execute(           # A2956: Meilenstein-Status und Aufgabenart (das neueste Ereignis, wie kern.merkmale)
        "SELECT a.id, a.agent, a.begonnen_utc, b.status AS b_status, (SELECT e.text FROM plan_ereignis e WHERE e.aufgabe_id = a.id"
        " AND e.art = ? ORDER BY e.id DESC LIMIT 1) AS aufgabe_art FROM aufgabe a LEFT JOIN bogen b ON b.id = a.bogen_id"
        f" WHERE a.id IN ({','.join('?' * len(offen)) or 'NULL'})", (kern.ART_AUFGABE, *offen))}
    from . import zwischenpruefung              # A2096: hinter einem Prüfpunkt ist die Zeit unbekannt – frühestens, und „wartet auf <Name>“
    hinter, mensch = zwischenpruefung.dahinter(con, pid), None
    pakete_pp = {p["paket"]: zwischenpruefung.zustand(con, p["paket"]) for p in zwischenpruefung.offene(con, pid)}
    if hinter or pakete_pp:
        mensch = kern.entwickler_name(con, pid)
    pause_an, pause_ende = pause_lage(con, pid)
    ab = max(jetzt, pause_ende) if pause_ende else jetzt   # A2138: davor beginnt nichts Neues
    erledigt, aus = set(), []
    gesperrt = []                                       # A2558: schon geplant – (aid, nie gleichzeitig, Ressource)
    rest = [x for x in reihe if x["zustand"] == "laeuft"] + [x for x in reihe if x["zustand"] != "laeuft"]   # Laufendes belegt zuerst
    while rest:                                         # Reihenfolge der Berechnung, Vorgänger zuerst (Kreise: wie geliefert)
        z = next((x for x in rest if all(v in erledigt for v in vor[x["aid"]])), rest[0])
        rest.remove(z)
        aid, a = z["aid"], zeilen[z["aid"]]
        felder = arbeitspaket.lesen(con, aid)
        art = felder.get("art") or "agent"
        res = _ressource(a, art)
        nie, gemeinsam = _merkmale(felder)
        dauer = datetime.timedelta(hours=z["dauer_h"])
        gruppe = OHNE_ARBEIT if a["aufgabe_art"] == kern.ERLEDIGUNG else None
        zustand = z["zustand"]
        frei = gruppe is not None                       # A2956: ohne Agentenarbeit – belegt weder Agent noch Platz noch Sperre
        hinweis, plus, platz_nr = None, 0, None
        if res == "headless" and headless:
            platz_nr = None if frei else min(range(len(headless)), key=lambda k: headless[k])   # der Platz, der zuerst frei wird
        elif res == "headless":
            hinweis = "kein Platz"
        elif not res:
            hinweis = "ohne Agent"
        if zustand == "laeuft":
            start = _zeit(a["begonnen_utc"]) or jetzt
            schluss = start + dauer
            if schluss < jetzt:                          # dauert länger als geplant: endet „jetzt“, +n min
                plus = int((jetzt - schluss).total_seconds() // 60)
                schluss = jetzt
        elif frei:                                       # A2956: nur die Vorgänger begrenzen
            start = max([ab] + [ende[v] for v in vor[aid] if v in ende])
            schluss = start + dauer
        else:
            start = max([ab] + [ende[v] for v in vor[aid] if v in ende]
                        + [ende[b] for b, b_nie, b_res in gesperrt if _sperrt(aid, nie, gemeinsam, b, b_nie, b_res)])   # A2558
            if platz_nr is not None:
                start = max(start, headless[platz_nr])
            elif res and res != "headless":
                start = max(start, agenten.get(res, jetzt))
            schluss = start + dauer
        if frei:
            pass
        elif platz_nr is not None:
            headless[platz_nr] = schluss
        elif res and res != "headless":
            agenten[res] = max(agenten.get(res, jetzt), schluss)
        ende[aid] = schluss
        erledigt.add(aid)
        if not frei:
            gesperrt.append((aid, nie, gemeinsam))
        wartet_auf = mensch if aid in hinter or pakete_pp.get(aid) == "wartet_mensch" else None
        if wartet_auf is None and pause_an and pause_ende is None and zustand != "laeuft":
            wartet_auf = PAUSE
        aus.append({"aid": aid, "titel": z["titel"], "agent": z["agent"], "art": "headless" if art == "p" else "fenster",
                    "ressource": res, "zustand": zustand, "platz": z["platz"], "start_utc": _iso(start), "ende_utc": _iso(schluss),
                    "dauer_min": int(round(z["dauer_h"] * 60)), "plus_min": plus, "nach": vor[aid], "hinweis": hinweis,
                    "wartet_auf": wartet_auf, "gruppe": gruppe,
                    "nicht_gestartet": zustand != "laeuft" and a["b_status"] in BOGEN_NICHT_GESTARTET})   # A2956
    je_start = {}
    for x in aus:
        if x["zustand"] != "laeuft":
            je_start.setdefault(x["start_utc"][:16], []).append(x["aid"])
    for x in aus:
        gruppe = je_start.get(x["start_utc"][:16], []) if x["zustand"] != "laeuft" else []
        x["gleichzeitig"] = [g for g in gruppe if g != x["aid"]]
    aus.sort(key=lambda x: x["platz"])
    return {"jetzt": _iso(jetzt), "plaetze": n_plaetze, "pakete": aus, "zeilen": _zeilen(aus)}


def _zeilen(aus):
    """A2558: [{"stufe", "start_utc", "pakete": [aid]}] – eine Zeile je geplanter Startminute der nicht laufenden Pakete, nach Start
    (in einer Zeile in der Reihenfolge der Pakete); wer auf einen Menschen oder die Pause wartet, steht in einer letzten Zeile ohne
    Zeit. Setzt je Paket "stufe" (Nummer der Zeile ab 1, Laufendes 0)."""
    je, ohne = {}, []
    for x in sorted(aus, key=lambda x: (x["start_utc"] or "", x["platz"])):
        if x["zustand"] == "laeuft":
            x["stufe"] = 0
        elif x.get("wartet_auf") or not x["start_utc"]:
            ohne.append(x)
        else:
            je.setdefault(x["start_utc"][:16], []).append(x)
    zeilen = [(min(p["start_utc"] for p in ps), ps) for _, ps in sorted(je.items())]
    if ohne:
        zeilen.append((None, ohne))
    for n, (_, ps) in enumerate(zeilen, 1):
        for p in ps:
            p["stufe"] = n
    return [{"stufe": n, "start_utc": s, "pakete": [p["aid"] for p in ps]} for n, (s, ps) in enumerate(zeilen, 1)]


def zeile(x, ortszeit=None):
    """Eine Zeile für die Befehlszeile: „A12 12:14–12:39 · 25 min · gleichzeitig mit A13 · nach A11“."""
    f = ortszeit or (lambda t: db.utc_lesen(t).astimezone().strftime("%H:%M"))
    teile = [f"A{x['aid']}", f"wartet auf {x['wartet_auf']}" if x.get("wartet_auf") else f"{f(x['start_utc'])}–{f(x['ende_utc'])}", f"{x['dauer_min']} min"]
    if x["plus_min"]:
        teile.append(f"+{x['plus_min']} min")
    if x["gleichzeitig"]:
        teile.append("gleichzeitig mit " + ", ".join(f"A{g}" for g in x["gleichzeitig"]))
    if x["nach"]:
        teile.append("nach " + ", ".join(f"A{v}" for v in x["nach"]))
    if x["hinweis"]:
        teile.append(x["hinweis"])
    return " · ".join(teile)
