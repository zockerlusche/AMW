"""A2938: Daten für Schritt 3 Feinplanung und Schritt 4 Umsetzung im Projektweg – nur lesend, ohne Anzeige.

feinplanung(con, pid):
- je Meilenstein (geplant, laufend, fertig – wie projektweg_seite.fein) mit Arbeitsgängen: diese in Stufen (planung.wellen: Stufe 1
  ohne offenen Vorgänger im Meilenstein, Stufe n hängt nur an Stufen < n), je Arbeitsgang Headless ja/nein (Paket-Art p),
  Agentenzeit (planpruefung.agentenzeit_h – dieselbe Rechnung wie der Headless-Anteil der Plan-Prüfung), Kosten (planansicht._kosten:
  gemessen, sonst Median der Zelle) und der Zustand aus zustand.zustand;
- Summe je Meilenstein und über alle: Anzahl, davon Headless, Headless-Anteil nach Agentenzeit (wie planpruefung.anteil), Agentenzeit
  in Stunden, Kosten in $ (None ohne jeden Wert, wie planansicht „summe“).

umsetzung(con, pid):
- nur laufende Meilensteine (bogen.status „aktiv“), nach Nummer; A3025: Laufende Pflege (umzug_altlasten.pflege) gesondert unter „pflege“;
- Fortschritt „x von y“: y Arbeitsgänge (ohne verworfene), x davon im Zustand live;
- Hinweis ⚠ mit Grund, sobald ein Arbeitsgang einen Zustand mit Grund hat (gesperrt, nachbessern) – Grund je Arbeitsgang „A12: …“;
- erstes Thema plus Anzahl weiterer (kette.erstes_thema).

Zustand je Arbeitsgang: zustand.zustand aus den echten Zuständen – Status der Aufgabe, offene Wartegründe (Sperre), jüngste Prüfung,
eigener Testlauf angemeldet oder laufend (ohne Gesamtlauf), auto_fertig, Rücknahme durch den Fehlerweg (zählt nicht mehr, wenn danach
eine neue Prüfung angefragt wurde – wie leitstand_amw._stufen). Eine Aufgabe mit Status fertig gilt als ausgeliefert (auto_fertig).
"""
from . import kette, zustand as zs

ZEICHEN_HINWEIS = "⚠"


def _arbeitsgaenge(con, pid, bid):
    return con.execute("SELECT * FROM aufgabe WHERE projekt_id = ? AND bogen_id = ? AND status != 'verworfen' ORDER BY rang, id",
                       (pid, bid)).fetchall()


def zustaende(con, pid, aufgaben):
    """{Aufgabe: {"zustand", "grund"}} für die Zeilen aufgaben (id, status) – aus zustand.zustand."""
    from . import leitstand_amw
    ids = [a["id"] for a in aufgaben]
    if not ids:
        return {}
    platz = ",".join("?" * len(ids))
    pruefung, auto, lauf, sperre = {}, set(), set(), {}
    # A3027: eine Abfrage für Prüfungen, auto_fertig, eigene Läufe und offene Wartegründe – auch der Leitstand ruft das je Abruf
    # (tests/test_a2006_leitstand: Obergrenze der Abfragen)
    for art, aid, a, b, _ in con.execute(
            f"SELECT 'p', aufgabe_id, ergebnis, angefragt_utc, id FROM pruefung WHERE projekt_id = ? AND aufgabe_id IN ({platz})"
            f" UNION ALL SELECT 'a', aufgabe_id, NULL, NULL, id FROM plan_ereignis WHERE projekt_id = ? AND art = 'auto_fertig'"
            f" AND aufgabe_id IN ({platz})"
            f" UNION ALL SELECT 'l', aufgabe_id, NULL, NULL, id FROM lauf WHERE projekt_id = ? AND aufgabe_id IN ({platz})"
            " AND status IN ('angemeldet', 'laeuft') AND beschreibung NOT LIKE 'Gesamtlauf%'"
            f" UNION ALL SELECT 'w', aufgabe_id, bezug, NULL, id FROM wartegrund WHERE projekt_id = ? AND aufgabe_id IN ({platz})"
            " AND erledigt_utc IS NULL ORDER BY 1, 5", (pid, *ids) * 4).fetchall():
        if art == "p":
            pruefung[aid] = (a, b or "")
        elif art == "a":
            auto.add(aid)
        elif art == "l":
            lauf.add(aid)
        else:
            sperre.setdefault(aid, []).append(a)
    rueck = leitstand_amw._ruecknahmen(con, pid)
    aus = {}
    for a in aufgaben:
        i = a["id"]
        p, angefragt = pruefung.get(i, (None, ""))
        r = rueck.get(i)
        aus[i] = zs.zustand(status=a["status"], sperre=("wartet auf " + ", ".join(sperre[i])) if i in sperre else None, pruefung=p,
                            lauf_laeuft=i in lauf, auto_fertig=i in auto or a["status"] == "fertig",
                            ruecknahme=r[1] if r and r[0] >= angefragt else None)
    return aus


def _werkzeug(con, pid):
    from . import empfehlung, planpruefung
    try:
        zellen = empfehlung.zellen(con, pid)
    except Exception:                                    # noqa: BLE001 – ohne Messung keine Kosten aus der Zelle
        zellen = {}
    return zellen, planpruefung._messwerte(con, pid)


def _zeile(con, pid, a, z, zellen, messwerte):
    from . import arbeitspaket, planansicht, planpruefung
    ap = arbeitspaket.lesen(con, a["id"])
    h = planpruefung.agentenzeit_h({"art": a["art"], "groesse": a["groesse"], "modell": ap.get("modell"), "effort": ap.get("effort")},
                                   *messwerte)
    usd, gemessen = planansicht._kosten(con, pid, a, zellen)
    return {"id": a["id"], "titel": a["titel"], "status": a["status"], "headless": ap.get("art") == "p", "agentenzeit_h": h,
            "usd": usd, "usd_gemessen": gemessen, "zustand": z["zustand"], "grund": z["grund"]}


def summe(zeilen):
    """{"anzahl", "headless", "headless_anteil", "agentenzeit_h", "usd"} – Headless-Anteil nach Agentenzeit (None ohne Arbeitsgang),
    Kosten None ohne jeden Wert."""
    gesamt = sum(z["agentenzeit_h"] for z in zeilen)
    p_h = sum(z["agentenzeit_h"] for z in zeilen if z["headless"])
    usd = [z["usd"] for z in zeilen if z["usd"]]
    return {"anzahl": len(zeilen), "headless": sum(1 for z in zeilen if z["headless"]),
            "headless_anteil": round(p_h / gesamt, 3) if gesamt else None, "agentenzeit_h": round(gesamt, 2),
            "usd": round(sum(usd), 2) if usd else None}


def feinplanung(con, pid):
    """{"meilensteine": [{"bogen", "nr", "titel", "status", "thema", "stufen": [{"stufe", "arbeitsgaenge": [...]}], "summe"}],
    "summe"} – nur Meilensteine mit Arbeitsgängen."""
    from . import planung
    zellen, messwerte = _werkzeug(con, pid)
    aus, alle = [], []
    for b in con.execute("SELECT * FROM bogen WHERE projekt_id = ? AND status IN ('geplant', 'aktiv', 'fertig') ORDER BY nr, id",
                         (pid,)).fetchall():
        ags = _arbeitsgaenge(con, pid, b["id"])
        if not ags:
            continue
        stufe = planung.wellen(con, [a["id"] for a in ags])
        z = zustaende(con, pid, ags)
        zeilen = [{**_zeile(con, pid, a, z[a["id"]], zellen, messwerte), "stufe": stufe.get(a["id"], 1)} for a in ags]
        stufen = [{"stufe": n, "arbeitsgaenge": [x for x in zeilen if x["stufe"] == n]} for n in sorted({x["stufe"] for x in zeilen})]
        alle += zeilen
        aus.append({"bogen": b["id"], "nr": b["nr"], "titel": b["titel"], "status": b["status"],
                    "thema": kette.erstes_thema(con, "M", b["id"]), "stufen": stufen, "summe": summe(zeilen)})
    return {"meilensteine": aus, "summe": summe(alle)}


def hinweis(zeilen):
    """None oder {"zeichen": "⚠", "grund", "pakete"} – aus den Arbeitsgängen, deren Zustand einen Grund hat."""
    mit = [z for z in zeilen if z["grund"]]
    if not mit:
        return None
    return {"zeichen": ZEICHEN_HINWEIS, "grund": "; ".join(f"A{z['id']}: {z['grund']}" for z in mit), "pakete": [z["id"] for z in mit]}


def umsetzung(con, pid):
    """{"meilensteine": [{"bogen", "nr", "titel", "fortschritt": {"x", "y", "text"}, "hinweis", "thema"}], "pflege": [dieselben Zeilen]}
    – nur laufende; A3025 (TH200 B5/K3): die als Laufende Pflege markierten stehen nicht in „meilensteine“, sondern in „pflege“."""
    from . import umzug_altlasten
    aus, pflege = [], []
    for b in con.execute("SELECT * FROM bogen WHERE projekt_id = ? AND status = 'aktiv' ORDER BY nr, id", (pid,)).fetchall():
        ziel = pflege if umzug_altlasten.pflege(con, b["id"]) else aus
        ags = _arbeitsgaenge(con, pid, b["id"])
        z = zustaende(con, pid, ags)
        zeilen = [{"id": a["id"], **z[a["id"]]} for a in ags]
        x = sum(1 for r in zeilen if r["zustand"] == zs.LIVE)
        ziel.append({"bogen": b["id"], "nr": b["nr"], "titel": b["titel"],
                     "fortschritt": {"x": x, "y": len(zeilen), "text": f"{x} von {len(zeilen)}"},
                     "hinweis": hinweis(zeilen), "thema": kette.erstes_thema(con, "M", b["id"])})
    return {"meilensteine": aus, "pflege": pflege}
