"""A2564 (TH180 F4 Schnitt P1, Mockup D2813): Daten für das Menü „Ablauf“ – nur lesen.

Drei Zonen von oben nach unten, je Zone Zeilen, je Zeile Chips (ein Chip = ein Paket):
- gelaufen: die letzten Versionen des Projekts (release, art 'version'), eine Zeile je Version, älteste zuerst. Ein Paket, das der
  Fehlerweg zurückgenommen hat (plan_ereignis „fehlerweg“, A2463), trägt „zurueck“ mit dem Grund.
- läuft: was gerade gebaut, getestet, durchgesehen oder ausgeliefert wird – mit Stufe (TH188: programmiert → Kurztest → Durchsicht
  → live). Eine Zeile; die Reihenfolge ist fest.
- offen: die übrigen offenen Pakete aus zeitplan.berechnen, eine Zeile je geplanter Startminute (Pakete, die zusammen laufen), in der
  Reihenfolge ihres Starts.
Dazu der Kopf: Agenten, Headless-Plätze, freie Kerne, Läufe anderer Projekte.

Nur Rechnung aus Daten, die es schon gibt (zeitplan, reihenfolge, release, pruefung, lauf). Ordnen und Speichern kommen mit
den späteren Schnitten dazu; A2568: Haltepunkte (haltepunkte_der_ansicht, haltepunkt).
"""
import json
import re

GELAUFEN = 12                                    # so viele Versionen zeigt die Zone „gelaufen“
NR = re.compile(r"\d+")


def _nummern(text):
    """release.aufgaben → [int]: JSON-Liste aus Zahlen oder „A12“, sonst Text mit Kommas."""
    if not text:
        return []
    try:
        roh = json.loads(text)
    except (ValueError, TypeError):
        roh = str(text).replace(";", ",").split(",")
    if not isinstance(roh, list):
        roh = [roh]
    aus = []
    for x in roh:
        m = NR.search(str(x))
        if m and int(m.group()) not in aus:
            aus.append(int(m.group()))
    return aus


def _aufgaben(con, ids):
    """{id: Zeile mit titel, agent, status, groesse, Meilenstein-Nummer}."""
    ids = sorted(set(ids))
    if not ids:
        return {}
    return {r["id"]: r for r in con.execute(
        "SELECT a.id, a.titel, a.agent, a.status, a.groesse, b.nr AS m_nr FROM aufgabe a LEFT JOIN bogen b ON b.id = a.bogen_id"
        f" WHERE a.id IN ({','.join('?' * len(ids))})", ids)}


def _chip(aid, a, **mehr):
    a = a or {}
    return {"aid": aid, "titel": a["titel"] if a else f"A{aid}", "agent": (a["agent"] if a else None) or None,
            "meilenstein": a["m_nr"] if a and a["m_nr"] is not None else None, "groesse": a["groesse"] if a else None, **mehr}


def _zurueck(con, pid):
    """{Version: {Aufgabe: Grund}} – Pakete, die der Fehlerweg aus einer Version zurückgenommen hat."""
    aus = {}
    for (text,) in con.execute("SELECT text FROM plan_ereignis WHERE projekt_id = ? AND art = 'fehlerweg' ORDER BY id", (pid,)):
        try:
            d = json.loads(text or "{}")
        except ValueError:
            continue
        for n in d.get("zurueck") or []:
            aus.setdefault(str(d.get("version") or ""), {})[int(n)] = str(d.get("grund") or "")
    return aus


def gelaufen(con, pid, n=GELAUFEN):
    """[{version, zeit_utc, pakete: [Chip (+ zurueck: Grund)]}] – von den letzten n Versionen die mit Paketen, älteste zuerst."""
    zeilen = con.execute("SELECT version, zeit_utc, aufgaben FROM release WHERE projekt_id = ? AND art = 'version'"
                         " ORDER BY zeit_utc DESC, id DESC LIMIT ?", (pid, n)).fetchall()
    je = [(r, _nummern(r["aufgaben"])) for r in reversed(zeilen)]
    a = _aufgaben(con, [x for _, ids in je for x in ids])
    rueck = _zurueck(con, pid)
    aus = []
    for r, ids in je:
        if not ids:                                     # Regel 8: keine leeren Zeilen – eine Version ohne Paket (von Hand) fehlt hier
            continue
        weg = rueck.get(str(r["version"] or ""), {})
        aus.append({"version": r["version"], "zeit_utc": r["zeit_utc"],
                    "pakete": [_chip(x, a.get(x), **({"zurueck": weg[x]} if x in weg else {})) for x in ids]})
    return aus


def _stufen(con, ids):
    """{Aufgabe: Stufe} für die Pakete auf dem Weg nach TH188: durchsicht (Prüfbitte offen), live (grün, noch nicht fertig),
    kurztest (Kurztest-Lauf angemeldet oder läuft), sonst programmiert. Nur die jüngste Prüfung je Paket zählt."""
    ids = sorted(set(ids))
    if not ids:
        return {}
    marke = ",".join("?" * len(ids))
    pr = {}
    for r in con.execute(f"SELECT aufgabe_id, ergebnis FROM pruefung WHERE aufgabe_id IN ({marke}) ORDER BY id", ids):
        pr[r["aufgabe_id"]] = r["ergebnis"]
    test = {r[0] for r in con.execute(f"SELECT DISTINCT aufgabe_id FROM lauf WHERE aufgabe_id IN ({marke})"
                                      " AND status IN ('angemeldet', 'laeuft') AND beschreibung LIKE 'Kurztest%'", ids)}
    return {i: "durchsicht" if pr.get(i) == "offen" else "live" if pr.get(i) == "gruen" else "kurztest" if i in test else "programmiert"
            for i in ids}


def _auf_dem_weg(con, pid):
    """Offene Pakete, die schon auf dem Weg sind, ohne „läuft“ zu sein: jüngste Prüfung offen oder grün (wartet auf Durchsicht
    bzw. auf das Live)."""
    aus = []
    for r in con.execute(
            "SELECT a.id FROM aufgabe a WHERE a.projekt_id = ? AND a.status IN ('wartet', 'blockiert')"
            " AND (SELECT p.ergebnis FROM pruefung p WHERE p.aufgabe_id = a.id ORDER BY p.id DESC LIMIT 1) IN ('offen', 'gruen')",
            (pid,)):
        aus.append(r["id"])
    return aus


def _kopf(con, pid, plan):
    """Kapazität als Werte: Agenten (Fenster) mit aktiver Sitzung, Headless-Plätze, freie Kerne, Läufe anderer Projekte."""
    agenten = con.execute("SELECT count(DISTINCT g.kennung) FROM agent g JOIN sitzung s ON s.agent_id = g.id"
                          " WHERE g.projekt_id = ? AND g.entfernt_utc IS NULL AND s.zustand = 'aktiv'", (pid,)).fetchone()[0]
    andere = con.execute("SELECT count(*) FROM lauf WHERE projekt_id != ? AND status = 'laeuft'", (pid,)).fetchone()[0]
    kerne = frei = None
    try:
        from . import betrieb
        laeufe = [r[0] for r in con.execute("SELECT id FROM lauf WHERE status = 'laeuft' AND schwer = 1")]
        r, kerne, _ = betrieb._kerne_rechnung(laeufe)
        frei = r.get("frei_kerne")
    except Exception:                                    # noqa: BLE001 – ohne Messung steht der Rest trotzdem da
        pass
    return {"agenten": agenten, "plaetze": plan.get("plaetze", 0), "kerne": kerne, "kerne_frei": frei, "andere_laeufe": andere}


def ansicht(con, pid, jetzt=None):
    """{"jetzt", "kopf", "gelaufen": [Zeile], "laeuft": [Chip], "offen": [[Chip]]} – siehe Modul-Text."""
    from . import zeitplan
    plan = zeitplan.berechnen(con, pid, jetzt=jetzt)
    weg = _auf_dem_weg(con, pid)
    laufend = [x for x in plan["pakete"] if x["zustand"] == "laeuft" or x["aid"] in weg]
    ids_l = [x["aid"] for x in laufend] + [i for i in weg if i not in {x["aid"] for x in laufend}]
    offen = [x for x in plan["pakete"] if x["aid"] not in ids_l]
    a = _aufgaben(con, ids_l + [x["aid"] for x in offen])
    stufe = _stufen(con, ids_l)
    zeit = {x["aid"]: x for x in plan["pakete"]}

    def chip(aid, **mehr):
        z = zeit.get(aid) or {}
        return _chip(aid, a.get(aid), start_utc=z.get("start_utc"), ende_utc=z.get("ende_utc"), dauer_min=z.get("dauer_min"),
                     nach=z.get("nach") or [], wartet_auf=z.get("wartet_auf"), hinweis=z.get("hinweis"),
                     art=z.get("art") or "fenster", **mehr)

    zeilen, je = [], {}
    for x in sorted(offen, key=lambda x: (x["start_utc"] or "", x["platz"])):
        schluessel = "?" if x.get("wartet_auf") else (x["start_utc"] or "")[:16]
        if schluessel not in je:
            je[schluessel] = []
            zeilen.append(je[schluessel])
        je[schluessel].append(chip(x["aid"]))
    return {"jetzt": plan["jetzt"], "kopf": _kopf(con, pid, plan), "gelaufen": gelaufen(con, pid),
            "laeuft": [chip(i, stufe=stufe.get(i, "programmiert")) for i in ids_l], "offen": zeilen,
            "haltepunkte": haltepunkte_der_ansicht(con, pid)}


# --- A2568 (TH180 Teil 3, Mockup D2813): Haltepunkte in der Ansicht – ＋ am Chip, ✕ zum Entfernen, Weiter am erreichten ----------------

def haltepunkte_der_ansicht(con, pid):
    """Die Haltepunkte, die noch etwas halten (aktiv, erreicht, rot): [{"id", "art", "stelle": [paket|zeile, wert], "zustand", "bis",
    "ergebnis"}] – Gelaufene und Entfernte fehlen. Leer ohne Haltepunkte (dann rechnet nichts)."""
    from . import haltepunkte, verteilen
    ereignisse = haltepunkte.lesen(con, pid)
    if not any(e["art"] == haltepunkte.ART for e in ereignisse):
        return []
    fertig = {r[0] for r in con.execute("SELECT id FROM aufgabe WHERE projekt_id = ? AND status = 'fertig'", (pid,))}
    aus = []
    for h in haltepunkte.zustaende(verteilen.haltepunkt_weg(con, pid, ereignisse), ereignisse, fertig):
        if h["zustand"] not in (haltepunkte.AKTIV, haltepunkte.ERREICHT, haltepunkte.ROT):
            continue
        w = h.get("wirkung") or {}
        aus.append({"id": h["id"], "art": h["art"], "stelle": list(h["stelle"]), "zustand": h["zustand"],
                    "bis": w.get("bis") or h.get("bis"), "ergebnis": w.get("ergebnis")})
    return aus


def haltepunkt(con, pid, aktion, daten):
    """Aktionen der Seite (der Mensch am PC): setzen {nach, art, bis?} | entfernen {id} | weiter {id}. Die Regeln aus haltepunkte.py
    gelten (HaltepunktFehler)."""
    from . import db, haltepunkte, kern, verteilen
    if aktion == "setzen":
        fertig = {r[0] for r in con.execute("SELECT id FROM aufgabe WHERE projekt_id = ? AND status = 'fertig'", (pid,))}
        with db.schreiben(con):
            return haltepunkte.setzen(con, pid, verteilen.haltepunkt_weg(con, pid), daten.get("nach"), daten.get("art"), kern.ENTWICKLER,
                                      fertig, daten.get("bis") or None)
    try:
        hid = int(daten.get("id"))
    except (TypeError, ValueError):
        raise haltepunkte.HaltepunktFehler("id fehlt") from None
    if aktion == "entfernen":
        with db.schreiben(con):
            return {"id": haltepunkte.entfernen(con, pid, hid, kern.ENTWICKLER)}
    if aktion == "weiter":                           # ohne eigene Transaktion: eine Pause endet über pause.aus (schreibt selbst)
        return {"id": haltepunkte.weiter(con, pid, hid, kern.ENTWICKLER, "mensch")}
    raise LookupError(aktion)
