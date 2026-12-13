"""A2143: Daten der künftigen Startseite „Leitstand“ – nur lesend, ohne Seite (die baut A2006).

daten(con, pid, jetzt=None) fasst zusammen, was andere Module rechnen: Zeitplan (zeitplan.berechnen), Prognose (planung.prognose),
Verlauf (verlauf_quellen), das laufende Stück eines Agenten (arbeitsliste). Eigene Abfragen gibt es nur, wo keine Funktion die Daten
hat, und je Art genau eine – nie eine je Paket.

- fortschritt: Pakete der aktiven Meilensteine (verworfene zählen nicht). p50/p85: wann der letzte von ihnen fertig ist (mit
  Token-Pause), ziel: das späteste Zieldatum. verzug_tage: der größte Abstand eines Meilensteins zu seinem eigenen Ziel (p50 − Ziel;
  positiv = später), None ohne Ziel oder ohne offene Pakete.
- zuletzt: älteste zuerst; auch Pakete und Versionen ohne Meilenstein.
- jetzt: der Mensch fehlt (seine Aufgaben bleiben frei). Headless vom Start bis zum Ende der Abnahme; gezählt ab dem letzten Start.
- als_naechstes: ohne Headless-Pakete, die schon abgegeben oder bereit zum Merge sind (ihre Aufgabe steht dann wieder auf „wartet“);
  nur Pakete aus aktiven Meilensteinen (A2006, Lead #34119); wartet_mensch: ein offener Grund beim Menschen (Entwickler, offene Frage an
  ihn), sonst wartet_grund: der erste andere offene Grund kurz (Monitor ohne „Monitor:“, Prüfung, Agent, Lauf; A2162). Ohne offenen
  Grund, wenn der Wächter den Start zuletzt abgewiesen hat: gesperrt = {"regel", "bis"} aus seinem Protokoll (A2217; bis nur
  bei einer Pause mit Ende) – nichts neu gerechnet.
- entscheidungen: neueste zuerst, nur das eigene Projekt (A2006, Lead #34119 – über alle Projekte zeigt die Gesamtsicht, A2014).
- haengt (A2149): Pakete, die seit mehr als 24 h nur mit einem Wartetext von Hand warten, ohne offenen Grund – „hängt ohne Grund“.
- zeitplan (A2006): je offenem Meilenstein mit Prognose – Ziel gegen voraussichtlich (start, p50, p85 mit Token-Pause), verzug_tage
  (p50 − Ziel), bereit (alle Pakete fertig, der Meilenstein wartet auf seine Abnahme); nach Nummer, ohne eigene Abfrage.

Text in Menschensprache; die Nummer (A12, L3, Version) steht nur im Feld nummer, ein Meilenstein hat keine.
"""
import datetime
import json
import re

from . import arbeitsliste, db, einmal, kern, paketliste, planung, stand, verlauf_quellen, waechter, zeitplan

UTC = datetime.timezone.utc
LETZTE = 10                      # so viele Einträge in zuletzt und entscheidungen
GRUPPEN = 8                      # so viele Startzeiten in als_naechstes
LAEUFE = 300                     # Durchläufe der Prognose, wie überall bei Anzeigen
HEADLESS = "Headless"
# Regel des Wächters → ein Wort, warum ein Paket nicht startete
WARUM = {1: "unvollständig", 2: "Dateikonflikt", 3: "Grafikkarte", 4: "belegt", 5: "geschützt", 6: "Abnahmebefehl", 7: "Live", 8: "Wochenlimit",
         9: "Pause", 10: "Einrichtung", 11: "Versionsprüfung", 12: "ausgeschaltet", 13: "Anbieter", 14: "Anbieterprüfung",
         15: "Konzeptänderung", 16: "nacheinander", 17: "Ausfall", 18: "Platte",      # 17: A2289 Anmeldung, Netz oder Limit; 18: A2280
         19: "Arbeitsordner", 20: "Pause", 21: "Haltepunkt"}                           # 19: A2851; 20: A2855 Pause von Hand; 21: A2891
WARUM_SONST = "gesperrt"


def daten(con, pid, jetzt=None):
    """{"fortschritt", "zuletzt", "jetzt", "als_naechstes", "haengt", "zeitplan", "amw"} eines Projekts – Aufbau: Kopf dieses Moduls. A2374 (F5431 B):
    lead_aufgaben und entscheidungen holt der Abruf nicht mehr – der Leitstand zeigt sie nicht (Entscheidungen stehen im Herzschlag der Karte)."""
    from . import leitstand_amw
    uhr = jetzt or datetime.datetime.now(UTC)
    with einmal.merken(con):                             # Zeitplan und Prognose rechnen dieselbe Reihenfolge nur einmal
        mensch = kern.entwickler_name(con, pid)
        boegen = _boegen(con, pid)
        if jetzt:
            prognose = planung.prognose(con, pid, laeufe=LAEUFE, heute=jetzt.date())["boegen"]
        else:                                            # A2158: Tage ab heute, Restzeit laufender Pakete – gilt eine Viertelstunde
            prognose = stand.teil(con, pid, "prognose", lambda c, p: planung.prognose(c, p, laeufe=LAEUFE)["boegen"], "viertel")
        plan = zeitplan.berechnen(con, pid, jetzt=uhr)["pakete"]
        headless = _headless(con, pid)
        roh = _roh(con, pid)                             # A2214: Pause, Halte, aktive Agenten in einer Abfrage
        alle = _zuletzt(con, pid, boegen, mensch, roh, letzte=-1)   # A2522: einmal ohne Grenze – zuletzt und heute daraus
        return {"fortschritt": _fortschritt(boegen, prognose),
                "zuletzt": alle[-LETZTE:],
                "heute": _heute(con, pid, alle, uhr),
                "jetzt": _jetzt(con, pid, plan, headless, mensch, uhr, roh),
                "als_naechstes": _als_naechstes(plan, headless, mensch, _bereit(con, pid, plan)),
                "haengt": _haengt(con, pid, mensch, uhr),
                "zeitplan": _zeitplan(boegen, prognose),
                "amw": leitstand_amw.karte(con, pid)}                    # A2372: die AMW-Karte (eigenes Modul, eigene feste Abfragen)


def _haengt(con, pid, mensch, uhr):
    """A2149: „hängt ohne Grund“ – wartet nur mit Freitext, länger als wartegrund.HAENGT_H."""
    from . import wartegrund
    return [{"titel": x["titel"], "nummer": f"A{x['id']}", "wer": _wer(x["agent"], mensch), "wartet_auf": x["wartet_auf"], "seit_utc": x["seit_utc"]}
            for x in wartegrund.haengt_ohne_grund(con, pid, jetzt=uhr.timestamp())]


def _wer(kennung, mensch):
    return mensch if kennung == kern.ENTWICKLER else kennung or None


# --- Fortschritt -------------------------------------------------------------------------------------------------------------

def _boegen(con, pid):
    """{id: Zeile} aller Meilensteine mit ihren Paketen (gesamt ohne verworfene, fertig)."""
    return {r["id"]: r for r in con.execute(
        "SELECT b.id, b.nr, b.titel, b.status, b.zieldatum, count(a.id) AS gesamt, coalesce(sum(a.status = 'fertig'), 0) AS fertig FROM bogen b"
        " LEFT JOIN aufgabe a ON a.bogen_id = b.id AND a.status != 'verworfen' WHERE b.projekt_id = ? GROUP BY b.id", (pid,))}


def _fortschritt(boegen, prognose):
    aktiv = [b for b in boegen.values() if b["status"] == "aktiv"]
    fertig, gesamt = sum(b["fertig"] for b in aktiv), sum(b["gesamt"] for b in aktiv)
    ende = {}                                            # Meilenstein → (p50, p85), mit Token-Pause
    for b in aktiv:
        p = prognose.get(b["id"])
        if p:
            ende[b["id"]] = (p.get("p50_mit") or p["p50"], p.get("p85_mit") or p["p85"])
    tage = lambda ziel, ist: (datetime.date.fromisoformat(ist) - datetime.date.fromisoformat(ziel)).days
    verzug = [tage(b["zieldatum"], ende[b["id"]][0]) for b in aktiv if b["zieldatum"] and b["id"] in ende]
    return {"fertig": fertig, "gesamt": gesamt, "prozent": 100 * fertig // gesamt if gesamt else 0,      # 100 erst, wenn alles fertig ist
            "p50": max((e[0] for e in ende.values()), default=None), "p85": max((e[1] for e in ende.values()), default=None),
            "ziel": max((b["zieldatum"] for b in aktiv if b["zieldatum"]), default=None), "verzug_tage": max(verzug, default=None)}


def _zeitplan(boegen, prognose):
    """A2006: Meilensteine, die noch nicht fertig sind – Ziel gegen voraussichtlich, nach Nummer. A2235 (Vorgabe 1): jeder aktive
    Meilenstein steht drin, auch ohne Prognose (dann ohne Datum); ein geplanter, noch nicht freigegebener (status „geplant“) steht
    mit "wartet_freigabe" und ohne Datum da – er hat noch keinen Termin."""
    aus = []
    for b in sorted(boegen.values(), key=lambda b: (b["nr"] or 0, b["id"])):
        p = prognose.get(b["id"])
        if b["status"] in ("fertig", "verworfen"):
            continue
        frei = b["status"] == "aktiv"
        p50, p85 = (p.get("p50_mit") or p["p50"], p.get("p85_mit") or p["p85"]) if p and frei else (None, None)
        verzug = (datetime.date.fromisoformat(p50) - datetime.date.fromisoformat(b["zieldatum"])).days if b["zieldatum"] and p50 else None
        aus.append({"nr": b["nr"], "titel": b["titel"], "status": b["status"], "ziel": b["zieldatum"] if frei else None,
                    "start": p.get("start") if p and frei else None, "p50": p50, "p85": p85, "verzug_tage": verzug,
                    "bereit": b["gesamt"] > 0 and b["fertig"] == b["gesamt"], "wartet_freigabe": not frei,
                    "fertig": b["fertig"], "gesamt": b["gesamt"]})
    return aus


# --- Zuletzt -----------------------------------------------------------------------------------------------------------------

def _roh(con, pid):
    """A2214: Pause-Ereignisse, Halte und aktive Agenten in EINER Abfrage (Leitstand: höchstens 60 Abfragen je Anfrage, TL #35487) –
    {"pause": [Zeilen, neueste zuerst], "halte": [Zeilen, neueste zuerst, höchstens 200], "aktiv": {Kennung: Puls}}."""
    from . import pause
    aus = {"pause": [], "halte": [], "aktiv": {}}
    for r in con.execute(
            "SELECT * FROM (SELECT 'p' AS quelle, id, zeit_utc AS zeit, von, art, text, NULL AS bis FROM plan_ereignis"
            "  WHERE projekt_id = ? AND art IN (?, ?) ORDER BY id DESC)"
            " UNION ALL SELECT * FROM (SELECT 'h', id, seit_utc, von, art, text, aufgehoben_utc FROM sperre WHERE projekt_id = ? AND art = 'halt'"
            "  ORDER BY seit_utc DESC, id DESC LIMIT 200)"
            " UNION ALL SELECT 'a', s.id, s.letzter_puls_utc, g.kennung, NULL, NULL, NULL FROM agent g"
            "  JOIN sitzung s ON s.id = (SELECT max(id) FROM sitzung WHERE agent_id = g.id)"
            "  WHERE g.projekt_id = ? AND g.entfernt_utc IS NULL AND s.zustand = 'aktiv'", (pid, pause.AN, pause.AUS, pid, pid)):
        if r["quelle"] == "p":
            aus["pause"].append(r)
        elif r["quelle"] == "h":
            aus["halte"].append(r)
        elif r["von"] != kern.ENTWICKLER:
            aus["aktiv"][r["von"]] = r["zeit"]
    for k, sortiert in (("pause", lambda r: r["id"]), ("halte", lambda r: (r["zeit"] or "", r["id"]))):
        aus[k].sort(key=sortiert, reverse=True)          # UNION ALL hält die Reihenfolge der Teile nicht fest zu
    return aus


def _betrieb_ereignisse(con, pid, roh=None):
    """A2214 (W2500): Halt und Weiter (Wochenlimit, von Hand), Pause an/aus, Wartung an/aus – je Vorgang ein Eintrag (ein Halt gilt je
    Coder, ein Eintrag je Zeitpunkt). art: halt_limit · weiter_limit · halt · weiter · pause_an · pause_aus · wartung_an · wartung_aus."""
    from . import limithalt, pause, waechter
    roh = roh or _roh(con, pid)
    aus, pause_halte = [], set()                         # pause_halte: die Halte jeder Pause – sie hat ihren eigenen Eintrag
    for i, r in enumerate(roh["pause"]):
        d = json.loads(r["text"] or "{}")
        if r["art"] == pause.AN:
            pause_halte.add(d.get("halt"))
        if i < LETZTE:
            aus.append({"zeit": r["zeit"], "art": r["art"], "grund": d.get("grund") if r["art"] == pause.AN else None, "wer": r["von"]})
    gesehen = set()
    for r in roh["halte"]:                               # zeit = seit_utc, bis = aufgehoben_utc
        if r["id"] in pause_halte:
            continue                                     # die Pause hat ihren eigenen Eintrag
        limit = r["von"] == "AMW" and (r["text"] or "").startswith(limithalt.TEXT)
        grund = (r["text"] or "")[len(limithalt.TEXT):].strip() if limit else r["text"]   # „bei 95 % (Schwelle 95 %)“
        for zeit, art, grund in ((r["zeit"], "halt_limit" if limit else "halt", grund),
                                 (r["bis"], "weiter_limit" if limit else "weiter", None)):
            if zeit and (zeit, art) not in gesehen:
                gesehen.add((zeit, art))
                aus.append({"zeit": zeit, "art": art, "grund": grund, "wer": r["von"] if art in ("halt", "halt_limit") else None})
    for w in waechter.wartung_verlauf()[-LETZTE:]:       # PC-weit: gilt für alle Projekte auf diesem Rechner
        aus.append({"zeit": w.get("zeit"), "art": "wartung_an" if w.get("an") else "wartung_aus", "grund": w.get("grund"), "wer": None})
    return [e for e in aus if e["zeit"]]


def eck(con, pid, dienst_rot=None, halte=None):
    """A2214 (W2500): Eck-Information des Leitstands – nichts neu gerechnet, nur zusammengetragen aus tokenprognose, limithalt, pause,
    waechter, Dienst-Gesundheit und platte. {"wert", "grenze", "leer_utc", "reset_utc", "zustand", "dringend"}.
    zustand (ein Wort, Vorrang von oben): dienst · platte · wochenlimit · halt · pause · wartung · laeuft. dringend: nur wenn der Mensch
    handeln muss (Dienst gestört, Platte knapp) – sonst keine Farbe (TH156)."""
    from . import limithalt, pause, platte, tokenprognose, waechter
    try:
        lage = tokenprognose.als_daten(tokenprognose.lage_gemerkt(con)) or {}
    except Exception:                                    # noqa: BLE001 – die Messung ist Zusatz
        lage = {}
    try:
        knapp = any(l["stufe"] for l in platte.laufwerke(con))
    except Exception:                                    # noqa: BLE001
        knapp = False
    if halte is None:                                    # /api/start gibt seine schon geladenen Halte mit (höchstens 60 Abfragen)
        halte = con.execute("SELECT von, text FROM sperre WHERE projekt_id = ? AND art = 'halt' AND aufgehoben_utc IS NULL"
                            " AND (bis_utc IS NULL OR bis_utc > ?)", (pid, db.jetzt())).fetchall()
    limit = any(h["von"] == "AMW" and (h["text"] or "").startswith(limithalt.TEXT) for h in halte)
    zustand = ("dienst" if dienst_rot else "platte" if knapp
               else "wochenlimit" if limit
               else "pause" if pause._letzte(con, pid)
               else "halt" if halte
               else "wartung" if waechter.zustand()["wartung"] else "laeuft")
    return {"wert": lage.get("wert"), "grenze": limithalt.schwelle(con, pid), "leer_utc": lage.get("leer_utc"),
            "reset_utc": lage.get("reset_utc"), "zustand": zustand, "dringend": zustand in ("dienst", "platte")}


def _zuletzt(con, pid, boegen, mensch, roh=None, letzte=LETZTE):
    """Die letzten Einträge (Pakete, Versionen, Meilensteine, Betrieb) – letzte=-1: alle (A2522: „heute“ zählt ohne Grenze)."""
    aus = []                                             # (Zeit, Rang bei gleicher Sekunde, Aufgabe, Eintrag)

    def dazu(zeit, rang, art, titel, nummer, wer, aufgabe=None):
        aus.append((zeit, rang, aufgabe, {"zeit_utc": zeit, "art": art, "titel": titel, "nummer": nummer, "wer": _wer(wer, mensch)}))
    for e in verlauf_quellen._umsetzung(con, pid):
        if e["art"] == "fertig":
            dazu(e["zeit"], e["rang"], "paket", e["titel"], f"A{e['aufgabe_id']}", e["von"], e["aufgabe_id"])
    rang = verlauf_quellen.RANG.index                    # der Verlauf kennt nur Pakete und Versionen mit Meilenstein – hier die übrigen
    for r in con.execute("SELECT a.id, a.titel, a.agent, a.fertig_utc, (SELECT e.von FROM plan_ereignis e WHERE e.aufgabe_id = a.id"
                         " AND e.art = 'aufgabe_abschluss' ORDER BY e.id DESC LIMIT 1) AS von FROM aufgabe a WHERE a.projekt_id = ? AND a.bogen_id IS NULL"
                         " AND a.status = 'fertig' AND a.fertig_utc IS NOT NULL ORDER BY a.fertig_utc DESC, a.id DESC LIMIT ?", (pid, letzte)):
        dazu(r["fertig_utc"], (rang("abschluss"), r["id"]), "paket", r["titel"], f"A{r['id']}", r["von"] or r["agent"] or "AMW", r["id"])
    for r in con.execute("SELECT id, zeit_utc, version FROM release WHERE projekt_id = ? AND art = 'version' ORDER BY zeit_utc DESC, id DESC LIMIT ?",
                         (pid, letzte)):
        dazu(r["zeit_utc"], (rang("auslieferung"), r["id"]), "version", f"Version {r['version']}", r["version"], "AMW")
    abgenommen = {}                                      # je Meilenstein das letzte Mal; ein wieder geöffneter zählt nicht
    for e in verlauf_quellen._abschluss(con, pid):
        b = boegen.get(e["bogen_id"])
        if e["id"].startswith("ms_fertig:") and b and b["status"] == "fertig":
            alt = abgenommen.get(b["id"])
            if not alt or (e["zeit"], e["rang"]) > (alt["zeit"], alt["rang"]):
                abgenommen[b["id"]] = e
    for bid, e in abgenommen.items():
        dazu(e["zeit"], e["rang"], "meilenstein", boegen[bid]["titel"], None, e["von"])
    for e in _betrieb_ereignisse(con, pid, roh):              # A2214 (W2500): Halt und Weiter, Pause, Wartung – wie Pakete und Versionen
        dazu(e["zeit"], (rang("auslieferung"), 0), e["art"], e["grund"] or "", None, e["wer"])
    aus = sorted(aus, key=lambda x: x[:2])
    aus = aus[-letzte:] if letzte > 0 else aus
    ids = [x[2] for x in aus if x[2]]
    p = {r[0] for r in con.execute(f"SELECT aufgabe_id FROM paket WHERE art = 'p' AND aufgabe_id IN ({','.join('?' * len(ids)) or 'NULL'})", ids)}
    return [{**e, "wer": HEADLESS} if aid in p else e for _, _, aid, e in aus]


def _tag_beginn(uhr):
    """Beginn des heutigen Tags in Ortszeit, als UTC-Zeit wie in der Datenbank („heute“ wie auf der Seite)."""
    ort = uhr.astimezone()
    return ort.replace(hour=0, minute=0, second=0, microsecond=0).astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _versions_tags(con, pid):
    """[(Version, UTC-Zeit)] der Tags v* im Projektordner – auch Versionen ohne Release-Eintrag (von Hand, A2522). Ohne Ordner/git: []."""
    import subprocess
    ordner = kern.projekt_ordner(con, pid)
    if not ordner:
        return []
    try:
        r = subprocess.run(["git", "-C", ordner, "for-each-ref", "refs/tags/v*", "--format=%(refname:lstrip=2) %(creatordate:unix)"],
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=20, stdin=subprocess.DEVNULL,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.TimeoutExpired):
        return []
    aus = []
    for z in r.stdout.splitlines() if r.returncode == 0 else []:
        name, _, zeit = z.rpartition(" ")
        if name[1:2].isdigit() and zeit.isdigit():
            aus.append((name[1:], datetime.datetime.fromtimestamp(int(zeit), UTC).strftime("%Y-%m-%dT%H:%M:%SZ")))
    return aus


def _heute(con, pid, alle, uhr):
    """A2522 (Marcel 12:46): „Versionen heute“ und „Heute fertig“ ohne die Grenze von zuletzt – dort verdrängten Pause, Halt und
    Wartung fertige Pakete (10 → 8). Versionen: Release-Einträge von heute und dazu Versions-Tags von heute (von Hand gebaute
    Versionen haben keinen Release-Eintrag). {"seit_utc", "versionen", "fertig": [Einträge wie zuletzt, älteste zuerst]}."""
    seit = _tag_beginn(uhr)
    fertig = [e for e in alle if e["art"] in ("paket", "version") and e["zeit_utc"] >= seit]
    da = {e["nummer"] for e in fertig if e["art"] == "version"}
    for v, zeit in sorted(stand.teil(con, pid, "versions_tags", _versions_tags, "viertel"), key=lambda x: x[1]):
        if zeit >= seit and v not in da:
            da.add(v)
            fertig.append({"zeit_utc": zeit, "art": "version", "titel": f"Version {v}", "nummer": v, "wer": "AMW"})
    fertig.sort(key=lambda e: e["zeit_utc"])
    return {"seit_utc": seit, "versionen": len(da), "fertig": fertig}


# --- Jetzt -------------------------------------------------------------------------------------------------------------------

def _headless(con, pid):
    """{Aufgabe: Zeile} der Headless-Pakete, die schon angefangen haben und noch nicht fertig sind (auch bereit zum Merge)."""
    angefangen = (*waechter.LAUFEND, "gemergt")
    return {r["id"]: r for r in con.execute(
        "SELECT a.id, a.titel, a.status, a.begonnen_utc, k.zustand, (SELECT max(e.zeit_utc) FROM plan_ereignis e WHERE e.aufgabe_id = a.id"
        " AND e.art = 'headless_start') AS start_utc FROM paket k JOIN aufgabe a ON a.id = k.aufgabe_id WHERE a.projekt_id = ? AND k.art = 'p'"
        f" AND a.status NOT IN ('fertig', 'verworfen') AND (a.status = 'laeuft' OR k.zustand IN ({','.join('?' * len(angefangen))})) ORDER BY a.id",
        (pid, *angefangen))}


def _eintrag(art, wer, titel, nummer, seit, erwartet, uhr):
    """Ein laufendes Stück; ohne erwartete Dauer gibt es keinen Anteil und kein „über der Zeit“."""
    try:
        minuten = (uhr - db.utc_lesen(seit)).total_seconds() / 60
    except ValueError:
        seit, minuten = zeitplan._iso(uhr), 0.0          # Beginn unbekannt: wie der Zeitplan ab jetzt
    anteil = min(1.0, max(0.0, minuten / erwartet)) if erwartet else 0.0
    return {"art": art, "wer": wer, "titel": titel, "nummer": nummer, "seit_utc": seit, "erwartet_min": erwartet or None,
            "ueber": bool(erwartet and minuten > erwartet), "anteil": round(anteil, 3)}


STILL_MIN = 10        # A2214: so lange ohne Puls, dann „still seit … min“ an der Karte (sie bleibt stehen)


def _paket_des(con, pid, agent):
    """A2214: das Paket, an dem ein aktiver Agent arbeitet – wie seine Karte (gerade.ableiten), sonst das laufende der Arbeitsliste."""
    from . import gerade
    g = gerade.ableiten(con, pid, agent) or {}
    if g.get("aufgabe"):
        return int(g["aufgabe"]), g.get("seit_utc")
    stueck = arbeitsliste.laufend(con, pid, agent)
    return (stueck["id"], None) if stueck else (None, None)


def _jetzt(con, pid, plan, headless, mensch, uhr, roh=None):
    je = {x["aid"]: x for x in plan}
    fenster = {}                                         # Agent → seine laufenden Pakete
    for x in plan:
        if x["zustand"] == "laeuft" and x["art"] == "fenster" and x["agent"] and x["agent"] != kern.ENTWICKLER:
            fenster.setdefault(x["agent"], []).append(x)
    aktiv = (roh or _roh(con, pid))["aktiv"]          # A2214: dieselbe Quelle wie die Agentenkarten (jüngste Sitzung, Puls)
    aus, karte = [], {}                                  # karte: Agent → sein Eintrag (für „still“ und „Lauf im Hintergrund“)
    for agent, stuecke in fenster.items():
        stueck = arbeitsliste.laufend(con, pid, agent) if len(stuecke) > 1 else None
        x = next((s for s in stuecke if stueck and s["aid"] == stueck["id"]), stuecke[0])
        karte[agent] = _eintrag("fenster", agent, x["titel"], f"A{x['aid']}", x["start_utc"], x["dauer_min"], uhr)
        aus.append(karte[agent])
    for agent in aktiv:                                  # A2214: jeder aktive Agent mit Paket, auch wenn es gerade wartet (Lauf, Prüfung)
        if agent in karte:
            continue
        aid, seit = _paket_des(con, pid, agent)
        if not aid:
            continue                                     # frei: steht auf seiner Karte unter „Agenten“, nicht hier
        a = con.execute("SELECT titel, begonnen_utc FROM aufgabe WHERE id = ? AND projekt_id = ?", (aid, pid)).fetchone()
        if not a:
            continue
        x = je.get(aid)
        karte[agent] = _eintrag("fenster", agent, a["titel"], f"A{aid}", (x and x["start_utc"]) or seit or a["begonnen_utc"],
                                x["dauer_min"] if x else None, uhr)
        aus.append(karte[agent])
    for agent, e in karte.items():
        puls = aktiv.get(agent)
        try:
            still = int((uhr - db.utc_lesen(puls)).total_seconds() // 60) if puls else None
        except ValueError:
            still = None
        if still is not None and still >= STILL_MIN:
            e["still_min"] = still                       # A2214: meldet sich nicht – bleibt trotzdem stehen
    for r in headless.values():
        if r["status"] == "laeuft" or r["zustand"] in waechter.ARBEITEND:
            x = je.get(r["id"])
            aus.append(_eintrag("headless", HEADLESS, r["titel"], f"A{r['id']}", r["start_utc"] or r["begonnen_utc"], x["dauer_min"] if x else None, uhr))
    from .betrieb import VON_AMW_SQL
    for r in con.execute("SELECT l.id, l.agent, l.beschreibung, l.start_utc, l.angemeldet_utc, l.erwartet_min, a.titel,"
                         f" {VON_AMW_SQL} AS von_amw FROM lauf l"
                         " LEFT JOIN aufgabe a ON a.id = l.aufgabe_id WHERE l.projekt_id = ? AND l.status = 'laeuft' ORDER BY l.id", (pid,)):
        titel = r["beschreibung"] or r["titel"] or "Lauf"
        if r["agent"] in karte:                          # A2214: Lauf im Hintergrund an der Karte seines Agenten (gewollt, A2053)
            karte[r["agent"]].setdefault("hintergrund", []).append({"nummer": f"L{r['id']}", "titel": titel, "von_amw": bool(r["von_amw"])})
            continue
        e = _eintrag("lauf", _wer(r["agent"], mensch), titel, f"L{r['id']}", r["start_utc"] or r["angemeldet_utc"], r["erwartet_min"], uhr)
        e["von_amw"] = bool(r["von_amw"])                # A2362: von der AMW angelegt – wo es steht, folgt dem Mockup v2 (TH179)
        aus.append(e)
    return aus


# --- Als Nächstes ------------------------------------------------------------------------------------------------------------

def _bereit(con, pid, plan):
    """A2006/A2162: {Aufgabe: (wartet auf den Menschen?, anderer Grund kurz oder None, gesperrt oder None, offene Frage an den Menschen
    oder None – A2420: die Zeile „wartet auf dich“ öffnet sie)} – nur Pakete aus aktiven
    Meilensteinen (fehlt eines, kommt es nicht gleich). Gründe der Art „aufgabe“ zählen nicht (die zeigt „nach A…“). gesperrt (A2217):
    der jüngste Wächter-Eintrag des Pakets ist eine Abweisung (in derselben Abfrage wie die aktiven Pakete). Zwei Abfragen, gleich viele
    bei jeder Menge."""
    ids = [x["aid"] for x in plan if x["zustand"] != "laeuft"]
    if not ids:
        return {}
    marken = ",".join("?" * len(ids))
    letzt = {}                                           # A2217: jüngster Wächter-Eintrag je Paket (Abweisung oder „darf starten“)
    for r in con.execute(f"SELECT a.id, (SELECT e.text FROM plan_ereignis e WHERE e.aufgabe_id = a.id AND e.art = 'waechter' AND e.projekt_id = ?"
                         f" ORDER BY e.id DESC LIMIT 1) AS waechter FROM aufgabe a JOIN bogen b ON b.id = a.bogen_id"
                         f" WHERE a.id IN ({marken}) AND b.status = 'aktiv'", (pid, *ids)):
        letzt[r["id"]] = r["waechter"]
    aktiv = set(letzt)
    mensch, grund, frage = set(), {}, {}
    for r in con.execute(
            f"SELECT w.aufgabe_id, w.art, w.bezug, (w.art = 'entwickler' OR (w.art = 'frage' AND EXISTS (SELECT 1 FROM frage f WHERE 'F' || f.id = w.bezug"
            f" AND f.an = 'entwickler' AND f.status = 'offen'))) AS beim_menschen, CASE WHEN w.art = 'frage' THEN CAST(substr(w.bezug, 2) AS INTEGER)"
            f" ELSE (SELECT max(f.id) FROM frage f WHERE f.aufgabe_id = w.aufgabe_id AND f.an = 'entwickler' AND f.status = 'offen') END AS frage_id"
            f" FROM wartegrund w WHERE w.aufgabe_id IN ({marken})"
            " AND w.erledigt_utc IS NULL AND w.art != 'aufgabe' ORDER BY w.id", ids):
        if r["beim_menschen"]:
            mensch.add(r["aufgabe_id"])
            if r["frage_id"]:
                frage.setdefault(r["aufgabe_id"], r["frage_id"])
        elif r["art"] != "frage":                        # eine Frage an einen Agenten nennt der Agent selbst
            grund.setdefault(r["aufgabe_id"], _grund_kurz(r["bezug"]))
    z = waechter.zustand()
    # A2671: Regel 7 (Live/Auslieferung) und 9/17/20 (Pause; 20 von Hand, A2855) – sind sie vorbei, ist ein alter Eintrag kein
    # Sperrgrund mehr. A2989: die Pause dieses Projekts oder die des PCs, nur gelesen, wenn ein Eintrag sie nennt (Abfragen, A2006).
    vorbei = {7} if not (z["wartung"] or waechter.live_wartet()) else set()
    pause = None
    gesperrt = {}
    for a, text in letzt.items():
        if m := paketliste._REGEL.match(text or ""):
            regel = int(m.group(1))
            if regel in (9, 17, 20) and pause is None:
                pause = waechter.pause_fuer(con, pid) or {}
            if regel in vorbei or (regel in (9, 17, 20) and not pause):
                continue
            gesperrt[a] = {"regel": regel, "bis": (pause or {}).get("bis") if regel in (9, 20) else None}
    lead = _vor_beim_lead(con, pid, aktiv)
    return {a: (a in mensch, None if a in mensch else grund.get(a), None if a in mensch or a in grund else gesperrt.get(a), frage.get(a),
                None if a in mensch else lead.get(a))
            for a in aktiv}


def _vor_beim_lead(con, pid, ids):
    """A2671: {Aufgabe: {"a": "A<n>", "seit"}} – ein offener Vorgänger (Abhängigkeit oder Wartegrund „A<n>“) liegt beim Lead. Eine Abfrage,
    wenn nichts beim Lead liegt; sonst eine weitere für die Wartegründe."""
    from . import stillstand
    lead = {p["id"]: p["seit"] for p in stillstand.beim_lead(con, pid)}
    if not lead or not ids:
        return {}
    vor = {a: list(planung.offene_vorgaenger(con, a)) for a in ids}
    for r in con.execute(f"SELECT aufgabe_id, bezug FROM wartegrund WHERE aufgabe_id IN ({','.join('?' * len(ids))}) AND erledigt_utc IS NULL"
                         " AND art = 'aufgabe'", list(ids)):
        m = re.fullmatch(r"A(\d+)", r["bezug"] or "")
        if m:
            vor[r["aufgabe_id"]].append(int(m.group(1)))
    aus = {}
    for a, liste in vor.items():
        if a in lead:                                    # das Paket selbst liegt beim Lead
            aus[a] = {"a": f"A{a}", "seit": lead[a], "selbst": True}
            continue
        v = next((v for v in liste if v in lead), None)
        if v is not None:
            aus[a] = {"a": f"A{v}", "seit": lead[v]}
    return aus


def _grund_kurz(bezug):
    t = " ".join((bezug or "").split())
    t = t[len("Monitor:"):].strip() if t.lower().startswith("monitor:") else t
    return t if len(t) <= 40 else t[:39] + "…"


def _als_naechstes(plan, headless, mensch, bereit):
    gruppen = {}                                         # Startminute → Pakete, in der Reihenfolge des Plans
    for x in plan:
        if x["zustand"] != "laeuft" and x["aid"] not in headless and x["aid"] in bereit:
            gruppen.setdefault(x["start_utc"][:16], []).append(x)
    return [{"start_utc": min(x["start_utc"] for x in gruppen[g]),
             "pakete": [{"titel": x["titel"], "nummer": f"A{x['aid']}", "wer": HEADLESS if x["art"] == "headless" else _wer(x["agent"], mensch),
                         "dauer_min": x["dauer_min"], "wartet_auf": x["wartet_auf"],
                         "wartet_mensch": bereit[x["aid"]][0], "wartet_grund": bereit[x["aid"]][1], "gesperrt": bereit[x["aid"]][2],
                         "wartet_frage": bereit[x["aid"]][3], "beim_lead": bereit[x["aid"]][4]}
                        for x in gruppen[g]]}
            for g in sorted(gruppen)[:GRUPPEN]]


# --- Entscheidungen ----------------------------------------------------------------------------------------------------------

def _entscheidungen(con, pid):
    """Nur das eigene Projekt (A2006): [{"zeit_utc", "projekt", "text", "nummer"}], neueste zuerst."""
    aus = []
    for r in con.execute("SELECT e.zeit_utc, e.art, e.text, a.id AS aufgabe, a.titel, p.name FROM plan_ereignis e JOIN projekt p ON p.id = e.projekt_id"
                         " LEFT JOIN aufgabe a ON a.id = e.aufgabe_id WHERE e.projekt_id = ? AND (e.art IN ('headless_start', 'verteilt')"
                         " OR (e.art = 'waechter' AND e.text LIKE '% nicht gestartet, Regel %')) ORDER BY e.zeit_utc DESC, e.id DESC LIMIT ?", (pid, LETZTE)):
        was = f"„{verlauf_quellen._titel_kurz(r['titel'])}“" if r["titel"] else "ein Paket"
        if r["art"] == "waechter":
            m = paketliste._REGEL.match(r["text"])
            satz = f"{was} nicht gestartet – {WARUM.get(int(m.group(1)), WARUM_SONST) if m else WARUM_SONST}"
        else:
            d = verlauf_quellen._json(r["text"])
            if r["art"] == "verteilt":
                satz = f"{was} an {d['agent']} verteilt" if d.get("agent") else f"{was} verteilt"
            else:
                satz = f"{was} {'von Hand ' if d.get('von') not in (None, 'AMW') else ''}als {HEADLESS} gestartet"
        aus.append({"zeit_utc": r["zeit_utc"], "projekt": r["name"], "text": f"{r['name']}: {satz}", "nummer": f"A{r['aufgabe']}" if r["aufgabe"] else None})
    return aus
