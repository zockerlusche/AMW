"""Ehrlicher Zustand eines Projekts für die AMW-Karte und Projekt-Statistik (Paket 2734, Marcel 09.12. 17:35, über TL #44193).

zustand(): genau einer von vier Zuständen – „arbeitet“ (etwas läuft: Ziel nächste Version), „wartet“ (nichts läuft, offene Fragen an den
Menschen – nur echte Einträge, A2725), „fertig“ (alle Pakete der offenen Meilensteine fertig, oder ein fertiger Meilenstein ohne Abnahme –
die Abnahme fehlt), „erreicht“ (jeder Meilenstein fertig UND abgenommen – veroeffentlichung.abgenommen, auch über das Abschluss-Ja –,
nichts aktiv, Pool leer; zurückgestellte gezählt). Steht nichts davon fest, gilt „arbeitet“ wie bisher.
push_runde(): beim Wechsel nach „erreicht“ EINMAL ein Push über den vorhandenen Weg (plan_ereignis ZIEL merkt den letzten Zustand).
statistik(): Zeit, Umfang, Kosten, Qualität, Mensch, Kurioses – nur aus vorhandenen Daten; fehlt ein Wert, fehlt die Zeile (nichts
geschätzt), leere Gruppen fallen weg. Die Karte rechnet sie über stand.teil (Takt „viertel“), nicht bei jedem Abruf.
"""
import datetime
import json
import statistics

from . import db

ARTEN = ("arbeitet", "wartet", "fertig", "erreicht")
ZIEL = "projekt_ziel"                     # plan_ereignis {"art"}: der zuletzt gemeldete Zustand (für den Push nur beim Wechsel)
OFFEN = "status NOT IN ('fertig', 'verworfen')"


def _zahl(con, sql, *par):
    return con.execute(sql, par).fetchone()[0] or 0


def zustand(con, pid):
    """{"art": arbeitet | wartet | fertig | erreicht, "fragen": n, "zurueckgestellt": n} – siehe Kopf."""
    from . import ueberwachung
    fragen = _zahl(con, "SELECT count(*) FROM frage WHERE projekt_id = ? AND an = 'entwickler' AND status = 'offen' AND geparkt_utc IS NULL", pid)
    zurueck = _zahl(con, f"SELECT count(*) FROM aufgabe WHERE projekt_id = ? AND {OFFEN} AND einstufung IN ('geparkt', 'keine_prio')", pid)
    aus = {"art": "arbeitet", "fragen": fragen, "zurueckgestellt": zurueck}
    laeuft = bool(ueberwachung.leerlauf_lage(con, pid)["laeuft"]) or bool(_zahl(
        con, "SELECT count(*) FROM lauf WHERE projekt_id = ? AND status IN ('angemeldet', 'laeuft')", pid))
    if laeuft:
        return aus
    aktiv = _zahl(con, f"SELECT count(*) FROM aufgabe WHERE projekt_id = ? AND {OFFEN} AND einstufung = 'aktiv'", pid)
    pool = _zahl(con, f"SELECT count(*) FROM aufgabe WHERE projekt_id = ? AND {OFFEN} AND einstufung = 'pool'", pid)
    from . import veroeffentlichung
    offen_ms = _zahl(con, "SELECT count(*) FROM bogen WHERE projekt_id = ? AND status IN ('geplant', 'aktiv')", pid)
    fertig_ms = [r[0] for r in con.execute("SELECT id FROM bogen WHERE projekt_id = ? AND status = 'fertig'", (pid,))]
    ohne_abnahme = [b for b in fertig_ms if not veroeffentlichung.abgenommen(con, pid, b)]   # Befund P1755: fertig heißt nicht abgenommen
    if not offen_ms and fertig_ms and not ohne_abnahme and not aktiv and not pool:
        return {**aus, "art": "erreicht"}
    if not offen_ms and ohne_abnahme and not aktiv:
        return {**aus, "art": "fertig"}
    in_offenen = con.execute("SELECT count(*), sum(a.status NOT IN ('fertig', 'verworfen')) FROM aufgabe a JOIN bogen b ON b.id = a.bogen_id"
                             " WHERE a.projekt_id = ? AND b.status IN ('geplant', 'aktiv') AND a.status != 'verworfen'", (pid,)).fetchone()
    if offen_ms and in_offenen[0] and not in_offenen[1] and not aktiv:
        return {**aus, "art": "fertig"}
    if fragen:
        return {**aus, "art": "wartet"}
    return aus


def _letzter(con, pid):
    r = con.execute("SELECT text FROM plan_ereignis WHERE projekt_id = ? AND art = ? ORDER BY id DESC LIMIT 1", (pid, ZIEL)).fetchone()
    try:
        return json.loads(r[0]).get("art") if r else None
    except ValueError:
        return None


def push_runde(con):
    """Dienst-Runde: je Projekt beim Wechsel nach „erreicht“ EINMAL „Projekt X: Ziel erreicht“ (vorhandener Push-Weg). → Texte."""
    from . import push
    aus = []
    for p in con.execute("SELECT id, name, uid FROM projekt ORDER BY id").fetchall():
        art, vorher = zustand(con, p["id"])["art"], _letzter(con, p["id"])
        jetzt_erreicht = art == "erreicht"
        if jetzt_erreicht == (vorher == "erreicht"):
            continue
        with db.schreiben(con):
            db.einfuegen(con, "plan_ereignis", projekt_id=p["id"], zeit_utc=db.jetzt(), von="AMW", art=ZIEL, text=json.dumps({"art": art}))
        if not jetzt_erreicht:
            continue
        titel = f"Projekt {p['name']}: Ziel erreicht"
        try:
            cfg = push.laden()
            if cfg.get("an"):
                push.senden(cfg, titel, "Alle Meilensteine sind abgenommen, nichts ist mehr offen.", 3, push._link(cfg, "leitstand", p["uid"]))
        except Exception:                                # noqa: BLE001 – ein Push darf die Runde nie aufhalten
            pass
        aus.append(titel)
    return aus


# --- Statistik ----------------------------------------------------------------------------------------------------------------

def _t(utc):
    try:
        return db.utc_lesen(utc) if utc else None
    except (TypeError, ValueError):
        return None


def _gruppe(name, zeilen):
    zeilen = [(k, v) for k, v in zeilen if v not in (None, {}, [])]
    return {"gruppe": name, "zeilen": zeilen} if zeilen else None


def statistik(con, pid):
    """[{"gruppe", "zeilen": [(Schlüssel, Wert)]}] – siehe Kopf. Werte roh (Zahlen, Text, {Name: Wert}); die Seite formatiert."""
    p = con.execute("SELECT angelegt_utc FROM projekt WHERE id = ?", (pid,)).fetchone()
    begonnen = _t(p["angelegt_utc"]) if p else None
    erreicht = zustand(con, pid)["art"] == "erreicht"
    ende = _t(con.execute("SELECT max(fertig_utc) FROM bogen WHERE projekt_id = ? AND status = 'fertig'", (pid,)).fetchone()[0]) if erreicht else None
    bis = ende or datetime.datetime.now(datetime.timezone.utc)
    tage = {str(x[0])[:10] for x in con.execute("SELECT fertig_utc FROM aufgabe WHERE projekt_id = ? AND fertig_utc IS NOT NULL UNION"
                                                 " SELECT angemeldet_utc FROM lauf WHERE projekt_id = ? AND angemeldet_utc IS NOT NULL", (pid, pid))}
    zeit = _gruppe("zeit", [("begonnen", p["angelegt_utc"] if p else None), ("abgeschlossen", ende.isoformat() if ende else None),
                            ("dauer_tage", round((bis - begonnen).total_seconds() / 86400, 1) if begonnen else None),
                            ("aktive_tage", len(tage) or None)])
    umfang = _gruppe("umfang", [
        ("meilensteine", _zahl(con, "SELECT count(*) FROM bogen WHERE projekt_id = ? AND status != 'verworfen'", pid) or None),
        ("themen", _zahl(con, "SELECT count(*) FROM thema WHERE projekt_id = ?", pid) or None),
        ("pakete", _zahl(con, "SELECT count(*) FROM aufgabe WHERE projekt_id = ? AND status != 'verworfen'", pid) or None),
        ("versionen", _zahl(con, "SELECT count(*) FROM release WHERE projekt_id = ? AND art = 'version'", pid) or None)])
    return [g for g in (zeit, umfang, _kosten(con, pid), _qualitaet(con, pid), _mensch(con, pid), _kurioses(con, pid)) if g]


def _kosten(con, pid):
    from . import tokens_kosten as tk
    posten = [x for x in tk.posten(con, pid) if x.get("usd") is not None]
    if not posten:
        return None
    ms = dict(con.execute("SELECT a.id, b.nr FROM aufgabe a JOIN bogen b ON b.id = a.bogen_id WHERE a.projekt_id = ?", (pid,)).fetchall())
    je_agent, je_ms, je_paket = {}, {}, {}
    for x in posten:
        if x.get("agent"):
            je_agent[x["agent"]] = je_agent.get(x["agent"], 0) + x["usd"]
        if x.get("aufgabe_id"):
            je_paket[x["aufgabe_id"]] = je_paket.get(x["aufgabe_id"], 0) + x["usd"]
            if x["aufgabe_id"] in ms:
                k = f"M{ms[x['aufgabe_id']]}"
                je_ms[k] = je_ms.get(k, 0) + x["usd"]
    teuer = max(je_paket.items(), key=lambda kv: kv[1]) if je_paket else None
    rund = lambda d: {k: round(v, 2) for k, v in sorted(d.items(), key=lambda kv: -kv[1])}   # noqa: E731
    return _gruppe("kosten", [("kosten_gesamt", round(sum(x["usd"] for x in posten), 2)), ("kosten_je_agent", rund(je_agent)),
                              ("kosten_je_meilenstein", rund(je_ms)),
                              ("teuerstes_paket", f"A{teuer[0]} · {teuer[1]:.2f} $" if teuer else None)])


def _qualitaet(con, pid):
    erste = con.execute("SELECT p.ergebnis FROM pruefung p WHERE p.projekt_id = ? AND p.aufgabe_id IS NOT NULL AND p.ergebnis IN ('gruen', 'rot')"
                        " AND p.id = (SELECT min(q.id) FROM pruefung q WHERE q.aufgabe_id = p.aufgabe_id AND q.ergebnis IN ('gruen', 'rot'))",
                        (pid,)).fetchall()
    gruen = round(100 * sum(1 for r in erste if r[0] == "gruen") / len(erste)) if erste else None
    zurueck = 0
    for (t,) in con.execute("SELECT text FROM plan_ereignis WHERE projekt_id = ? AND art = 'fehlerweg'", (pid,)):
        try:
            zurueck += len(json.loads(t or "{}").get("zurueck") or [])
        except ValueError:
            continue
    return _gruppe("qualitaet", [("erstes_mal_gruen_prozent", gruen),
                                 ("nachtraege", _zahl(con, "SELECT count(*) FROM aufgabe WHERE projekt_id = ? AND titel LIKE 'Nachtrag A%'", pid) or None),
                                 ("rueckrolls", zurueck or None)])


def _mensch(con, pid):
    fr = con.execute("SELECT zeit_utc, antwort_utc FROM frage WHERE projekt_id = ? AND an = 'entwickler'", (pid,)).fetchall()
    dauer = []
    for a, b in fr:
        ta, tb = _t(a), _t(b)
        if ta and tb:
            dauer.append((tb - ta).total_seconds() / 60)
    warten = 0.0
    for a, b in con.execute("SELECT w.angelegt_utc, w.erledigt_utc FROM wartegrund w LEFT JOIN frage f ON w.art = 'frage'"
                            " AND f.id = CAST(substr(w.bezug, 2) AS INTEGER) WHERE w.projekt_id = ? AND w.erledigt_utc IS NOT NULL"
                            " AND (w.art = 'entwickler' OR f.an = 'entwickler')", (pid,)):
        ta, tb = _t(a), _t(b)
        if ta and tb:
            warten += (tb - ta).total_seconds() / 3600
    return _gruppe("mensch", [("fragen", len(fr) or None), ("antwortzeit_min", round(statistics.median(dauer)) if dauer else None),
                              ("wartezeit_h", round(warten, 1) or None)])


def _kurioses(con, pid):
    lang = None
    for r in con.execute("SELECT id, begonnen_utc, fertig_utc FROM aufgabe WHERE projekt_id = ? AND status = 'fertig'"
                         " AND begonnen_utc IS NOT NULL AND fertig_utc IS NOT NULL", (pid,)):
        a, b = _t(r["begonnen_utc"]), _t(r["fertig_utc"])
        if a and b and (lang is None or b - a > lang[1]):
            lang = (r["id"], b - a)
    fleiss = con.execute("SELECT agent, count(*) n FROM aufgabe WHERE projekt_id = ? AND status = 'fertig' AND agent IS NOT NULL"
                         " GROUP BY agent ORDER BY n DESC, agent LIMIT 1", (pid,)).fetchone()
    return _gruppe("kurioses", [("laengstes_paket", f"A{lang[0]} · {lang[1].total_seconds() / 3600:.1f} h" if lang else None),
                                ("fleissigster_agent", f"{fleiss['agent']} · {fleiss['n']}" if fleiss else None)])
