"""A2564 (TH180 F4 Schnitt P1, Mockup D2813): Daten für das Menü „Ablauf“ – nur lesen.

Drei Zonen von oben nach unten, je Zone Zeilen, je Zeile Chips (ein Chip = ein Paket):
- gelaufen: die letzten Versionen des Projekts (release, art 'version'), eine Zeile je Version, älteste zuerst. Ein Paket, das der
  Fehlerweg zurückgenommen hat (plan_ereignis „fehlerweg“, A2463), trägt „zurueck“ mit dem Grund.
- läuft: was gerade gebaut, getestet, durchgesehen oder ausgeliefert wird – mit Stufe (TH188: programmiert → Kurztest → Durchsicht
  → live). Eine Zeile; die Reihenfolge ist fest.
- offen: die übrigen offenen Pakete aus zeitplan.berechnen, eine Zeile je geplanter Startminute (Pakete, die zusammen laufen), in der
  Reihenfolge ihres Starts.
Dazu der Kopf: Agenten, Headless-Plätze, freie Kerne, Läufe anderer Projekte.

Nur Rechnung aus Daten, die es schon gibt (zeitplan, reihenfolge, release, pruefung, lauf). A2568: Haltepunkte (haltepunkte_der_ansicht,
haltepunkt). A2565: Ordnen – Prüfung (pruefen), Speichern und Verwerfen der Ordnung (Ereignis ablauf_ordnung, reihenfolge.ordnung);
mit einer gespeicherten Ordnung zeigt „offen“ deren Zeilen. A2892: Haltepunkte und Verwerfen auch per Befehl (amw ablauf …, befehl_recht).
A2956 (Marcels Hinweis 13.12., KR28): Konflikte in „offen“ löst die AMW selbst (aufloesen) – Abhängigkeit, gemeinsamer Bereich,
derselbe Agent in einer Zeile, zu viele Headless, „nie gleichzeitig“, gleiche Ressource: sie ordnet um oder legt Pakete in eigene
Zeilen dahinter, auch in einer von Hand gespeicherten Ordnung. Was sich nicht lösen lässt (z. B. ein Kreis von Abhängigkeiten), steht in
„konflikte“ mit welcher und warum. Pakete aus nicht gestarteten Meilensteinen stehen mit Zustand „nicht_gestartet“ ohne Uhrzeit hinter
den Zeilen mit Zeit; Aufgaben ohne Agentenarbeit (Aufgabenart „Erledigung“) stehen nicht in „offen“, sondern in der eigenen Gruppe
„ohne_agentenarbeit“ ohne Zeiten.
"""
import json
import re

from . import reihenfolge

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
        "SELECT a.id, a.titel, a.agent, a.status, a.groesse, a.dateibereich, b.nr AS m_nr, b.status AS m_status, k.nie_gleichzeitig,"
        " k.gleiche_ressource"
        " FROM aufgabe a LEFT JOIN bogen b ON b.id = a.bogen_id LEFT JOIN paket k ON k.aufgabe_id = a.id"
        f" WHERE a.id IN ({','.join('?' * len(ids))})", ids)}


def _pruefmerkmale(a):
    """A2565: was die Prüfung je Chip braucht – Bereiche (wie der Wächter sie liest), „nie gleichzeitig“, gleiche Ressource."""
    from . import waechter
    if not a:
        return {"bereiche": [], "nie": [], "ressource": None}
    try:
        nie = [int(x) for x in json.loads(a["nie_gleichzeitig"] or "[]")]
    except (ValueError, TypeError):
        nie = []
    return {"bereiche": waechter.bereiche(a["dateibereich"]), "nie": nie, "ressource": (a["gleiche_ressource"] or "").strip() or None}


M_ZU = ("fertig", "verworfen")       # A2957: auf diese Meilensteine gibt es kein „vor M<n>“


def _chip(aid, a, **mehr):
    a = a or {}
    zu = {"meilenstein_zu": True} if a and a["m_nr"] is not None and a["m_status"] in M_ZU else {}
    return {"aid": aid, "titel": a["titel"] if a else f"A{aid}", "agent": (a["agent"] if a else None) or None,
            "meilenstein": a["m_nr"] if a and a["m_nr"] is not None else None, "groesse": a["groesse"] if a else None, **zu, **mehr}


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
    """{"jetzt", "kopf", "gelaufen": [Zeile], "laeuft": [Chip], "offen": [[Chip]], "ohne_agentenarbeit": [Chip],
    "konflikte": [{"aid", "code", "werte", "grund"}], "haltepunkte", "gelaufen_haltepunkte", "ordnung"} – siehe Modul-Text."""
    z = _zonen(con, pid, jetzt)
    plan, ordn, chip = z["plan"], z["ordnung"], z["chip"]
    return {"jetzt": plan["jetzt"], "kopf": _kopf(con, pid, plan), "gelaufen": gelaufen(con, pid),
            "laeuft": [chip(i, stufe=z["stufe"].get(i, "programmiert")) for i in z["laeuft"]], "offen": z["offen"],
            "ohne_agentenarbeit": [chip(i) for i in z["ohne"]],
            "konflikte": [{"aid": x, "code": g[0], "werte": g[1], "grund": grund_text(g)} for x, gs in z["rest"].items() for g in gs],
            "haltepunkte": haltepunkte_der_ansicht(con, pid), "gelaufen_haltepunkte": gelaufene_haltepunkte(con, pid),
            "ordnung": {"von": ordn["von"], "zeit_utc": ordn["zeit_utc"]} if ordn else None}


def weg_zeilen(con, pid):
    """A3007: die Zeilen, die Marcel im Ablauf sieht – (laufend: [aid], offen: [[aid]]), dieselbe Rechnung wie ansicht (Handordnung,
    aufloesen, ohne Aufgaben ohne Agentenarbeit). Grundlage des Wegs der Haltepunkte (verteilen.haltepunkt_weg)."""
    z = _zonen(con, pid)
    return list(z["laeuft"]), [[c["aid"] for c in zeile] for zeile in z["offen"]]


def _zonen(con, pid, jetzt=None):
    """Die Zonen „läuft“ und „offen“ samt Gruppe „ohne_agentenarbeit“ – gemeinsam für ansicht und weg_zeilen (A3007: eine Rechnung)."""
    from . import zeitplan
    plan = zeitplan.berechnen(con, pid, jetzt=jetzt)
    weg = _auf_dem_weg(con, pid)
    ohne = [x["aid"] for x in plan["pakete"] if x.get("gruppe") == zeitplan.OHNE_ARBEIT]   # A2956: eigene Gruppe, ohne Zeiten
    laufend = [x for x in plan["pakete"] if (x["zustand"] == "laeuft" or x["aid"] in weg) and x["aid"] not in ohne]
    ids_l = [x["aid"] for x in laufend] + [i for i in weg if i not in {x["aid"] for x in laufend} and i not in ohne]
    offen = [x for x in plan["pakete"] if x["aid"] not in ids_l and x["aid"] not in ohne]
    a = _aufgaben(con, ids_l + [x["aid"] for x in offen] + ohne)
    stufe = _stufen(con, ids_l)
    zeit = {x["aid"]: x for x in plan["pakete"]}

    def chip(aid, **mehr):
        z = zeit.get(aid) or {}
        if aid in ohne:                             # A2956: ohne Agentenarbeit – keine Zeiten
            z = {k: v for k, v in z.items() if k not in ("start_utc", "ende_utc", "dauer_min", "wartet_auf")}
        elif z.get("nicht_gestartet"):              # A2956: nicht gestarteter Meilenstein – Zustand „nicht gestartet“, keine Uhrzeit
            z = {k: v for k, v in z.items() if k not in ("start_utc", "ende_utc", "wartet_auf")}
            z["zustand"] = zeitplan.NICHT_GESTARTET
        return _chip(aid, a.get(aid), start_utc=z.get("start_utc"), ende_utc=z.get("ende_utc"), dauer_min=z.get("dauer_min"),
                     nach=z.get("nach") or [], wartet_auf=z.get("wartet_auf"), hinweis=z.get("hinweis"),
                     art=z.get("art") or "fenster", zustand=z.get("zustand"), **_pruefmerkmale(a.get(aid)), **mehr)

    def folge(x):                                   # A2956: erst mit Zeit, dann wartet auf …, dann nicht gestartet (ohne Uhrzeit)
        if x.get("nicht_gestartet"):
            return 2, "-"
        return (1, "?") if x.get("wartet_auf") else (0, (x["start_utc"] or "")[:16])

    zeilen, je = [], {}
    for x in sorted(offen, key=lambda x: (folge(x), x["platz"] if x.get("nicht_gestartet") else 0, x["start_utc"] or "", x["platz"])):
        schluessel = folge(x)
        if schluessel not in je:
            je[schluessel] = []
            zeilen.append(je[schluessel])
        je[schluessel].append(chip(x["aid"]))
    ordn = reihenfolge.ordnung(con, pid)
    if ordn:
        zeilen = _mit_ordnung(con, pid, ordn, zeilen, chip)
    zeilen, rest = aufloesen(zeilen, plan.get("plaetze", 0))
    return {"plan": plan, "laeuft": ids_l, "offen": zeilen, "ohne": ohne, "rest": rest, "ordnung": ordn, "chip": chip, "stufe": stufe}


def _mit_ordnung(con, pid, ordn, zeilen, chip):
    """A2565: Zone „offen“ nach der gespeicherten Ordnung – ihre Zeilen, wie Marcel sie gelegt hat (ohne fertige, laufende, verworfene);
    Pakete mit Prio „sofort“ davor – neue wie solche der Ordnung, die danach auf sofort gesetzt wurden (A2566, Befund P1592) –, alle
    anderen neuen dahinter, je in den Zeilen des Zeitplans (TH180 Teil 1 Nr. 3)."""
    from . import kern
    merk = kern.merkmale(con, pid)
    da = {c["aid"] for z in zeilen for c in z}
    hand = [[a for a in z if a in da and merk.get(a, kern.MERKMAL_VORGABE)["prio"] != "sofort"] for z in ordn["zeilen"]]
    hand = [z for z in hand if z]
    drin = {a for z in hand for a in z}
    vorne, hinten = [], []
    for z in zeilen:
        rest = [c for c in z if c["aid"] not in drin]
        sofort = [c for c in rest if merk.get(c["aid"], kern.MERKMAL_VORGABE)["prio"] == "sofort"]
        andere = [c for c in rest if c not in sofort]
        if sofort:
            vorne.append(sofort)
        if andere:
            hinten.append(andere)
    return vorne + [[chip(a) for a in z] for z in hand] + hinten


# --- A2565 (TH180 Teil 2 Nr. 5–7, Mockup D2813): Ordnen – Prüfung, Speichern, Verwerfen ------------------------------------------
# Dieselbe Prüfung rechnet die Seite live (alfPruefen in 20-ablauf.js, gleiche Codes – der Test vergleicht beide). Ein Grund ist
# [Code, Werte]; die Seite macht daraus Text in der Sprache des Nutzers, grund_text den deutschen für Meldungen des Dienstes.
# A2956: pruefen bewertet nur noch Entwürfe (Ziehen, Speichern, Schieben); die Zeilen der Ansicht löst aufloesen vorher auf.

GRUND_TEXT = {"agent": "{x} hat in dieser Zeile schon ein Paket", "headless": "mehr als {n} Headless in dieser Zeile",
              "bereich": "Bereich „{x}“ auch in A{a}", "nie": "nie gleichzeitig mit A{a}", "ressource": "gleiche Ressource „{x}“ wie A{a}",
              "vor": "wartet auf A{a} – steht nicht davor", "vor_m": "vor M{n}"}


def _bereich_norm(b):
    n = str(b).replace("\\", "/")
    while n.startswith("./"):
        n = n[2:]
    return n.lower()


def gemeinsam(a, b):
    """Der erste Bereich aus a, der sich mit einem aus b überschneidet (gleich oder Präfix, ohne Groß/Klein – wie der Wächter), sonst None."""
    for x in a:
        for y in b:
            x2, y2 = _bereich_norm(x), _bereich_norm(y)
            if x2 == y2 or x2.startswith(y2.rstrip("*")) or y2.startswith(x2.rstrip("*")):
                return x
    return None


def pruefen(zeilen, chips, plaetze, hinweise=None):
    """{aid: [[Code, Werte]]} für die Zeilen der Zone „offen“ (nur Rote). Je Zeile: ein Fenster-Agent höchstens einmal, Headless höchstens
    so oft wie Plätze (mindestens einer), kein gemeinsamer Bereich, nicht „nie gleichzeitig“, nicht dieselbe Ressource; ein Vorgänger
    aus der Zone muss in einer früheren Zeile stehen (einer, der schon läuft, steht davor).
    A2566 (TH180 OP2): hinweise (ein dict) bekommt die grünen Hinweise – [["vor_m", {"n"}]] für ein Paket, das vor einem Paket eines
    Meilensteins mit kleinerer Nummer steht (n: die kleinste); nur solange es nicht „vor“-rot ist (keine Abhängigkeit verletzt).
    A2957: Pakete eines verworfenen oder fertigen Meilensteins (meilenstein_zu) zählen dafür nicht – kein „vor M<n>“ auf ihn."""
    bef = {}

    def dazu(aid, code, **werte):
        bef.setdefault(aid, []).append([code, werte])
    wo = {a: i for i, z in enumerate(zeilen) for a in z}
    grenze = max(int(plaetze or 0), 1)
    for i, z in enumerate(zeilen):
        je = {}
        for a in z:
            c = chips[a]
            wer = "headless" if c.get("art") == "headless" else c.get("agent")
            if wer:
                je.setdefault(wer, []).append(a)
        for wer, ids in je.items():
            if wer == "headless" and len(ids) > grenze:
                for a in ids:
                    dazu(a, "headless", n=grenze)
            elif wer != "headless" and len(ids) > 1:
                for a in ids:
                    dazu(a, "agent", x=wer)
        for n, a in enumerate(z):
            for b in z[n + 1:]:
                ca, cb = chips[a], chips[b]
                g = gemeinsam(ca.get("bereiche") or [], cb.get("bereiche") or [])
                if g:
                    dazu(a, "bereich", x=g, a=b)
                    dazu(b, "bereich", x=g, a=a)
                if b in (ca.get("nie") or []) or a in (cb.get("nie") or []):
                    dazu(a, "nie", a=b)
                    dazu(b, "nie", a=a)
                r = (ca.get("ressource") or "").strip()
                if r and r.casefold() == (cb.get("ressource") or "").strip().casefold():
                    dazu(a, "ressource", x=r, a=b)
                    dazu(b, "ressource", x=r, a=a)
        for a in z:
            for v in chips[a].get("nach") or []:
                if wo.get(v, -1) >= i:
                    dazu(a, "vor", a=v)
    if hinweise is not None:
        for i, z in enumerate(zeilen):
            for a in z:
                m = chips[a].get("meilenstein")
                if m is None or any(g[0] == "vor" for g in bef.get(a, [])):
                    continue
                kleiner = [chips[b]["meilenstein"] for y in zeilen[i + 1:] for b in y
                           if chips[b].get("meilenstein") is not None and chips[b]["meilenstein"] < m
                           and not chips[b].get("meilenstein_zu")]
                if kleiner:
                    hinweise[a] = [["vor_m", {"n": min(kleiner)}]]
    return bef


def _passt(c, zeile, grenze):
    """A2956: Darf Chip c in diese Zeile, ohne dass pruefen dort rot wird (Agent, Headless, Bereich, nie gleichzeitig, Ressource)?"""
    wer = lambda x: "headless" if x.get("art") == "headless" else x.get("agent")
    w = wer(c)
    if w == "headless" and sum(1 for b in zeile if wer(b) == "headless") >= grenze:
        return False
    if w and w != "headless" and any(wer(b) == w for b in zeile):
        return False
    r = (c.get("ressource") or "").strip().casefold()
    for b in zeile:
        if gemeinsam(c.get("bereiche") or [], b.get("bereiche") or []):
            return False
        if b["aid"] in (c.get("nie") or []) or c["aid"] in (b.get("nie") or []):
            return False
        if r and r == (b.get("ressource") or "").strip().casefold():
            return False
    return True


def _danach(c, vorher):
    """A2956: ein Chip mit Zeit beginnt nicht vor dem Ende der Chips, mit denen er nicht in einer Zeile stehen darf (Ende rückt mit)."""
    from . import zeitplan
    start, ende = zeitplan._zeit(c.get("start_utc")), zeitplan._zeit(c.get("ende_utc"))
    enden = [t for t in (zeitplan._zeit(b.get("ende_utc")) for b in vorher) if t]
    if not start or not enden or max(enden) <= start:
        return
    c["start_utc"] = zeitplan._iso(max(enden))
    if ende:
        c["ende_utc"] = zeitplan._iso(ende + (max(enden) - start))


def aufloesen(zeilen, plaetze):
    """A2956 (Marcels Hinweis 13.12.): die Zeilen der Zone „offen“ ([[Chip]]) ohne Konflikte – (neue Zeilen, Rest {aid: [[Code, Werte]]}).
    Die Folge bleibt, wie sie war; ein Paket, dessen Vorgänger aus der Zone noch nicht steht, rückt hinter ihn (umordnen). Jedes Paket kommt
    in die erste Zeile ab dem Anfang seiner alten Zeile und hinter seinen Vorgängern, in der es keinen Konflikt gibt – sonst in eine neue
    Zeile dahinter (nacheinander). Eine alte Zeile beginnt hinter allem, was schon steht. Der Rest ist, was pruefen danach noch meldet
    (z. B. ein Kreis von Abhängigkeiten)."""
    grenze = max(int(plaetze or 0), 1)
    da = {c["aid"] for z in zeilen for c in z}
    warte = [(i, c) for i, z in enumerate(zeilen) for c in z]
    neu, wo, anfang = [], {}, {}
    while warte:
        k = next((k for k, (_, c) in enumerate(warte) if all(v in wo or v not in da for v in c.get("nach") or [])), 0)
        i, c = warte.pop(k)                          # k = 0 ohne Kandidat: ein Kreis – bleibt als Rest
        anfang.setdefault(i, len(neu))
        r = max([anfang[i]] + [wo[v] + 1 for v in c.get("nach") or [] if v in wo])
        while r < len(neu) and not _passt(c, neu[r], grenze):
            r += 1
        if r == len(neu):
            neu.append([])
        _danach(c, [b for z in neu[:r] for b in z if not _passt(c, [b], grenze)])
        neu[r].append(c)
        wo[c["aid"]] = r
    return neu, pruefen([[c["aid"] for c in z] for z in neu], {c["aid"]: c for z in neu for c in z}, plaetze)


def grund_text(grund):
    """[Code, Werte] → deutscher Satz (Meldungen des Dienstes)."""
    code, werte = grund
    return GRUND_TEXT[code].format(**werte)


def ordnung_speichern(con, pid, zeilen, von):
    """Die Ordnung der Zone „offen“ speichern (Ereignis ablauf_ordnung). Nur offene Pakete zählen (andere Nummern fallen weg, jede einmal);
    rot → AmwFehler mit allen Gründen, nichts gespeichert. Rückgabe {"zeilen"}."""
    from . import db, kern
    d = ansicht(con, pid)
    chips = {c["aid"]: c for z in d["offen"] for c in z}
    rein, gesehen = [], set()
    for z in zeilen or []:
        neu = []
        for x in z if isinstance(z, list) else []:
            try:
                aid = int(x)
            except (TypeError, ValueError):
                continue
            if aid in chips and aid not in gesehen:
                neu.append(aid)
                gesehen.add(aid)
        if neu:
            rein.append(neu)
    if not rein:
        raise kern.AmwFehler("Die Ordnung enthält kein offenes Paket")
    bef = pruefen(rein, chips, d["kopf"]["plaetze"])
    if bef:
        raise kern.AmwFehler("Speichern geht nicht – " + "; ".join(f"A{a}: {grund_text(g)}" for a in bef for g in bef[a]))
    merk = kern.merkmale(con, pid)
    with db.schreiben(con):
        db.einfuegen(con, "plan_ereignis", projekt_id=pid, zeit_utc=db.jetzt(), von=von, art=reihenfolge.ORDNUNG,
                     text=json.dumps({"zeilen": rein}))
        for aid in gesehen:                          # A2566: gezogen und gespeichert – ab jetzt gilt die Stelle, „sofort“ endet
            if merk.get(aid, kern.MERKMAL_VORGABE)["prio"] == "sofort":
                kern.merkmal_setzen(con, pid, von, aid, prio=kern.PRIO_HAND)
    return {"zeilen": rein}


def ordnung_verwerfen(con, pid, von, grund=None, befehl=False):
    """„Verwerfen“: die gespeicherte Ordnung endet, die AMW ordnet wieder selbst. {"verworfen": False}, wenn es keine gab.
    A2892: befehl=True (amw ablauf verwerfen) prüft das Recht (befehl_recht); ein Grund steht im Ereignis."""
    from . import db
    if befehl:
        grund = befehl_recht(con, pid, von, grund)
    if not reihenfolge.ordnung(con, pid):
        return {"verworfen": False}
    with db.schreiben(con):
        db.einfuegen(con, "plan_ereignis", projekt_id=pid, zeit_utc=db.jetzt(), von=von, art=reihenfolge.ORDNUNG_ENDE,
                     text=json.dumps({"grund": grund}, ensure_ascii=False) if grund else "")
    return {"verworfen": True}


# --- A2892 (TH180 OP5): Haltepunkte und Verwerfen per Befehl (amw ablauf …) -------------------------------------------------------
# Die Seite ist der Mensch am PC. Per Befehl: der Mensch, der Co-Entwickler (rechte.steuert, A2380) und der Lead nur mit Grund; jeder
# andere Agent wird mit Grund abgewiesen.

BEFEHL_GRUND = "ablauf_befehl"                   # plan_ereignis: {"aktion", "haltepunkt", "grund"} – warum per Befehl (Haltepunkte)


def befehl_recht(con, pid, von, grund=None):
    """Darf `von` Haltepunkte setzen/entfernen/weiter und die Ordnung verwerfen? Rückgabe: der Grund (bereinigt, höchstens 300 Zeichen,
    leer = keiner); sonst kern.AmwFehler mit dem Grund der Abweisung."""
    from . import kern, rechte
    grund = " ".join(str(grund or "").split())[:300]
    if rechte.steuert(con, pid, von):
        return grund
    if rechte.ist_lead(con, pid, von):
        if not grund:
            raise kern.AmwFehler("Der Lead nur mit Grund: --grund … (Haltepunkte und die Ordnung des Ablaufs steuert sonst der Mensch)")
        return grund
    raise kern.AmwFehler(f"{von} darf das nicht: Haltepunkte und Verwerfen im Ablauf nur der Mensch, der Co-Entwickler oder der Lead"
                         " mit --grund")


# --- A2568 (TH180 Teil 3, Mockup D2813): Haltepunkte in der Ansicht – ＋ am Chip, ✕ zum Entfernen, Weiter am erreichten ----------------

def haltepunkte_der_ansicht(con, pid):
    """Die Haltepunkte, die noch etwas halten (aktiv, erreicht, rot): [{"id", "art", "stelle": [paket|zeile|ende, wert], "zustand", "bis",
    "ergebnis"}] – Gelaufene und Entfernte fehlen. Leer ohne Haltepunkte (dann rechnet nichts). A2960: ein Benutzer-Test (Art pruefpunkt)
    trägt dazu „anleitung“ – die Punkte, die benutzertest.anleitung beim Lesen ableitet (A2958)."""
    from . import benutzertest, haltepunkte, verteilen
    ereignisse = haltepunkte.lesen(con, pid)
    if not any(e["art"] == haltepunkte.ART for e in ereignisse):
        return []
    fertig = {r[0] for r in con.execute("SELECT id FROM aufgabe WHERE projekt_id = ? AND status = 'fertig'", (pid,))}
    plan = verteilen.haltepunkt_weg(con, pid, ereignisse)
    aus = []
    for h in haltepunkte.zustaende(plan, ereignisse, fertig):
        if h["zustand"] not in (haltepunkte.AKTIV, haltepunkte.ERREICHT, haltepunkte.ROT):
            continue
        w = h.get("wirkung") or {}
        aus.append({"id": h["id"], "art": h["art"], "stelle": list(h["stelle"]), "zustand": h["zustand"],
                    "bis": w.get("bis") or h.get("bis"), "ergebnis": w.get("ergebnis"),
                    **({"anleitung": benutzertest.anleitung(con, pid, h["id"], plan)} if h["art"] == "pruefpunkt" else {})})
    return aus


def gelaufene_haltepunkte(con, pid, n=GELAUFEN):
    """A3024 (TH180 OP4): die verbrauchten Haltepunkte (haltepunkte.GELAUFEN – „weiter“ gesagt, von Hand oder selbst) für die Zone
    „gelaufen“: [{"id", "art", "stelle", "zeit_utc"}], die letzten n, älteste zuerst; zeit_utc ist die Zeit des Weiter. Ohne Plan:
    ihre Stelle muss nicht mehr im Weg stehen."""
    from . import haltepunkte
    zeit = {}
    for r in con.execute("SELECT zeit_utc, text FROM plan_ereignis WHERE projekt_id = ? AND art = ? ORDER BY id",
                         (pid, haltepunkte.WEITER)):
        try:
            d = json.loads(r[1] or "{}")
        except ValueError:
            continue
        if isinstance(d, dict):
            zeit.setdefault(d.get("haltepunkt"), r[0])
    aus = [{"id": h["id"], "art": h["art"], "stelle": list(h["stelle"]), "zeit_utc": zeit.get(h["id"])}
           for h in haltepunkte.haltepunkte(haltepunkte.lesen(con, pid)) if h["weiter"] and not h["entfernt"]]
    return sorted(aus, key=lambda h: (h["zeit_utc"] or "", h["id"]))[-n:] if n else []


def haltepunkt(con, pid, aktion, daten, von=None, grund=None):
    """Aktionen der Seite (der Mensch am PC): setzen {nach (paket | zeile | ende), art, bis?} | entfernen {id} | weiter {id}. Die Regeln aus haltepunkte.py
    gelten (HaltepunktFehler). A2892: mit von (amw ablauf haltepunkt …) erst das Recht (befehl_recht) – dann handelt von wie der Mensch
    (auch „weiter“); ein Grund steht als Ereignis BEFEHL_GRUND daneben."""
    from . import db, haltepunkte, kern, verteilen
    if von is None:
        von = kern.ENTWICKLER
    else:
        grund = befehl_recht(con, pid, von, grund)

    def vermerk(hid):
        if grund:
            db.einfuegen(con, "plan_ereignis", projekt_id=pid, zeit_utc=db.jetzt(), von=von, art=BEFEHL_GRUND,
                         text=json.dumps({"aktion": aktion, "haltepunkt": hid, "grund": grund}, ensure_ascii=False))
    if aktion == "setzen":
        fertig = {r[0] for r in con.execute("SELECT id FROM aufgabe WHERE projekt_id = ? AND status = 'fertig'", (pid,))}
        with db.schreiben(con):
            r = haltepunkte.setzen(con, pid, verteilen.haltepunkt_weg(con, pid), daten.get("nach"), daten.get("art"), von,
                                   fertig, daten.get("bis") or None)
            vermerk(r["id"])
            return r
    try:
        hid = int(daten.get("id"))
    except (TypeError, ValueError):
        raise haltepunkte.HaltepunktFehler("id fehlt") from None
    if aktion == "entfernen":
        with db.schreiben(con):
            r = {"id": haltepunkte.entfernen(con, pid, hid, von)}
            vermerk(hid)
            return r
    if aktion != "weiter":
        raise LookupError(aktion)
    r = {"id": haltepunkte.weiter(con, pid, hid, von, "mensch")}   # ohne eigene Transaktion: eine Pause endet über pause.aus
    if grund:
        with db.schreiben(con):
            vermerk(hid)
    return r
