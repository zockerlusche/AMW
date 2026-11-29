"""Eignungstabelle je Modell und Pakettyp (A1930, TH159, Entscheidungen CCamwTL #29978): gemessen statt geschätzt.

Je erledigter Arbeit eine Zeile – nichts wird von Hand gepflegt (B2907):
- p-Pakete: Modell/Effort aus dem Paket, Zelle (Gruppe der Art × Größe) aus der Aufgabe, Pakettyp, Kosten und Dauer aus den
  Kosten-Ereignissen, „ohne Nacharbeit“ nach F5362 A: erste Entscheidung E7, oder bei Test-Paketen E4 und danach vom Lead
  ohne Änderung angenommen. Nacharbeit: ein zweiter Lauf (E5), Abgabe an einen interaktiven Agenten (E8), jedes andere Ende.
- Interaktive Aufgaben (fertig, mit Größe und Art): Modell/Stufe aus den Sitzungen, die die Aufgabe am meisten gekostet haben
  (aufwand), Kosten ebenso, Dauer = aktive Zeit (messung), ohne Nacharbeit = keine rote Prüfung.

tabelle() fasst je Zelle und Modell/Effort zusammen (Anzahl, Anteil ohne Nacharbeit, Median Kosten und Dauer, Pakettypen –
nur zur Anzeige). beste(): unter den Paaren mit n ≥ MIN_N das mit dem höchsten Anteil ohne Nacharbeit, bei Gleichstand die
niedrigeren Median-Kosten; es ersetzt den Startwert nur, wenn sein Anteil mindestens so hoch ist wie der gemessene des
Startwerts (falls der n ≥ MIN_N hat). Fable ist nie eine Empfehlung.
"""
import json
import statistics

from . import kern


def _rot_echt(*a):
    """A2219: „wirklich rot“ ohne ersetzte Prüfbitten (betrieb.rot_echt_sql) – lokal importiert, betrieb lädt viel."""
    from .betrieb import rot_echt_sql
    return rot_echt_sql(*a)

MIN_N = 5
ANNAHME = "lead_nach_e4"                 # mergeliste.annehmen: E7 nach E4, vom Lead ohne Änderung angenommen (A1894)
TESTTYPEN = ("test-schreiben", "test-ergaenzen")


def kurz(modell):
    """Modellname → Kurzname der Empfehlung (opus/sonnet/haiku/fable); fremde Anbieter (anbieter@modell) bleiben, wie sie sind."""
    m = (modell or "").strip().lower()
    if "@" in m:
        return m
    for f in ("opus", "sonnet", "haiku", "fable"):
        if f in m:
            return f
    return m or "?"


def _entscheidungen_alle(con):
    """A2006: die Texte aller Paket-Entscheidungen {Aufgabe: [Text]} – je Anfrage einmal statt je Paket (Muster A2145); None ohne
    Merker und in einer Schreib-Transaktion."""
    if getattr(con, "merker", None) is None or (con.in_transaction and not getattr(con, "schnappschuss", False)):
        return None
    from . import einmal

    def lesen():
        k = {}
        for r in con.execute("SELECT aufgabe_id, text FROM plan_ereignis WHERE art = 'paket_entscheidung' ORDER BY id"):
            k.setdefault(r[0], []).append(r[1])
        return k
    return einmal.einmal(con, ("paket_entscheidung",), lesen)


def _entscheidungen(con, aid):
    aus = []
    k = _entscheidungen_alle(con)
    texte = k.get(aid, ()) if k is not None else [r[0] for r in con.execute(
        "SELECT text FROM plan_ereignis WHERE aufgabe_id = ? AND art = 'paket_entscheidung' ORDER BY id", (aid,))]
    for t in texte:
        try:
            d = json.loads(t or "{}")
        except ValueError:
            continue
        if d.get("zeile"):
            aus.append((d["zeile"], d.get("code")))
    return aus


def ohne_nacharbeit_p(entscheidungen, pakettyp):
    """F5362 A. None = noch keine Entscheidung (zählt nicht)."""
    if not entscheidungen:
        return None
    zeilen = [z for z, _ in entscheidungen]
    if "E5" in zeilen or "E8" in zeilen:
        return False
    if zeilen[0] == "E7" and entscheidungen[0][1] != ANNAHME:
        return True
    if zeilen[0] == "E4" and pakettyp in TESTTYPEN and any(z == "E7" and c == ANNAHME for z, c in entscheidungen[1:]):
        return True
    return False


def _kosten(con, aid):
    usd, dauer, da = 0.0, 0.0, False
    for (t,) in con.execute("SELECT text FROM plan_ereignis WHERE aufgabe_id = ? AND art = 'kosten'", (aid,)):
        try:
            d = json.loads(t or "{}")
        except ValueError:
            continue
        if d.get("usd") is not None:
            usd, da = usd + float(d["usd"]), True
        dauer += float(d.get("dauer_s") or 0)
    return (round(usd, 4) if da else None), (dauer or None)


def zeilen(con, pid):
    """Wie _zeilen – je Anfrage bzw. Runde nur einmal (A2081)."""
    from . import einmal
    return einmal.einmal(con, ("eignung", pid), lambda: _zeilen(con, pid), kopie=True)


def _zeilen(con, pid):
    """Alle Messzeilen des Projekts: [{"aufgabe", "quelle", "zelle", "paar", "pakettyp", "usd", "dauer_s", "ohne"}]."""
    from . import arbeitspaket, aufwand, empfehlung, messung
    aus = []
    for r in con.execute("SELECT a.id, a.art, a.groesse FROM aufgabe a JOIN paket k ON k.aufgabe_id = a.id WHERE a.projekt_id = ?"
                         " AND k.art = 'p' ORDER BY a.id", (pid,)).fetchall():
        f = arbeitspaket.lesen(con, r["id"])
        ohne = ohne_nacharbeit_p(_entscheidungen(con, r["id"]), f["pakettyp"])
        if ohne is None:
            continue
        usd, dauer = _kosten(con, r["id"])
        aus.append({"aufgabe": r["id"], "quelle": "p", "zelle": _zelle(r, empfehlung), "paar": f"{kurz(f['modell'])}/{f['effort']}",
                    "pakettyp": f["pakettyp"], "usd": usd, "dauer_s": dauer, "ohne": ohne})
    p_ids = {x["aufgabe"] for x in aus}
    agenten = [k for (k,) in con.execute("SELECT DISTINCT agent FROM aufgabe WHERE projekt_id = ? AND status = 'fertig' AND agent IS NOT NULL"
                                         " AND agent != ? AND begonnen_utc IS NOT NULL", (pid, kern.ENTWICKLER)).fetchall()]
    rote = {x for (x,) in con.execute("SELECT DISTINCT p.aufgabe_id FROM pruefung p JOIN aufgabe a ON a.id = p.aufgabe_id"
                                      " WHERE a.projekt_id = ? AND " + _rot_echt("p.ergebnis", "p.bemerkung"), (pid,))}   # A2145; A2219 ohne ersetzte
    for kennung in agenten:
        gemessen = aufwand.je_agent_alle(con, pid, kennung)
        for a in con.execute("SELECT id, art, groesse FROM aufgabe WHERE projekt_id = ? AND agent = ? AND status = 'fertig'"
                             " AND groesse IS NOT NULL AND art IS NOT NULL", (pid, kennung)).fetchall():
            e = gemessen.get(a["id"])
            if a["id"] in p_ids or not e or not e.get("modelle"):
                continue
            meist = max(e["modelle"].items(), key=lambda x: x[1])[0]          # „Modell/Stufe“ mit den meisten Kosten
            m, _, s = meist.partition("/")
            z = messung.zeiten(con, pid, a["id"]) or {}
            aus.append({"aufgabe": a["id"], "quelle": "interaktiv", "zelle": _zelle(a, empfehlung), "paar": f"{kurz(m)}/{s or '?'}",
                        "pakettyp": "interaktiv", "usd": round(e["usd"], 4) if e.get("usd") is not None else None,
                        "dauer_s": z.get("aktiv_s"), "ohne": a["id"] not in rote})
    return aus


def _zelle(r, empfehlung):
    if r["art"] in empfehlung.GRUPPE and r["groesse"] in empfehlung.GROESSEN:
        return (empfehlung.GRUPPE[r["art"]], r["groesse"])
    return None


def _median(xs):
    xs = [x for x in xs if x is not None]
    return round(statistics.median(xs), 2) if xs else None


def _p85(xs):
    """85. Perzentil (lineare Interpolation wie planung._quantil) – None ohne Werte."""
    xs = sorted(x for x in xs if x is not None)
    if not xs:
        return None
    i = (len(xs) - 1) * .85
    u = int(i)
    return round(xs[u] + (xs[min(u + 1, len(xs) - 1)] - xs[u]) * (i - u), 2)


def spanne(con, pid, aid, tab=None):
    """A1955 (TH165): Werte eines Pakets als Spanne P50–P85 aus seiner Zelle der Eignungstabelle (Modell/Effort des Pakets):
    {"n", "kosten": (p50, p85), "dauer_s": (p50, p85)} – None unter MIN_N Messungen (dann gilt die Schätzung)."""
    from . import arbeitspaket, empfehlung
    a = con.execute("SELECT art, groesse FROM aufgabe WHERE id = ? AND projekt_id = ?", (aid, pid)).fetchone()
    f = arbeitspaket.lesen(con, aid) if a else None
    zelle = _zelle(a, empfehlung) if a else None
    if not f or not zelle or not f.get("modell"):
        return None
    w = (tabelle(con, pid) if tab is None else tab).get(zelle, {}).get(f"{kurz(f['modell'])}/{f['effort']}")
    if not w or w["n"] < MIN_N:
        return None
    return {"n": w["n"], "kosten": (w["kosten_median"], w["kosten_p85"]), "dauer_s": (w["dauer_median_s"], w["dauer_p85_s"])}


def spanne_text(sp, sprache="de"):
    """„Gemessen (n): Dauer 20–35 min · Kosten 1.20–2.10 $“ – fehlt ein Wert, steht „–“."""
    def zwei(p, fmt):
        return "–" if p[0] is None else fmt(p[0]) if p[1] is None or p[1] == p[0] else f"{fmt(p[0])}–{fmt(p[1])}"
    dauer = zwei(sp["dauer_s"], lambda s: f"{s / 60:.0f}") + " min"
    kosten = zwei(sp["kosten"], lambda u: f"{u:.2f}") + " $"
    if sprache == "en":
        return f"Measured ({sp['n']}, P50–P85): time {dauer} · cost {kosten}"
    return f"Gemessen ({sp['n']}, P50–P85): Dauer {dauer} · Kosten {kosten}"


def tabelle(con, pid, messzeilen=None):
    """{(gruppe, groesse): {"modell/effort": {"n", "ohne_anteil", "kosten_median", "kosten_p85", "dauer_median_s", "dauer_p85_s",
    "pakettypen"}}}."""
    gruppen = {}
    for z in (zeilen(con, pid) if messzeilen is None else messzeilen):
        if z["zelle"]:
            gruppen.setdefault(z["zelle"], {}).setdefault(z["paar"], []).append(z)
    aus = {}
    for zelle, paare in gruppen.items():
        for paar, zs in paare.items():
            typen = {}
            for z in zs:
                typen[z["pakettyp"]] = typen.get(z["pakettyp"], 0) + 1
            aus.setdefault(zelle, {})[paar] = {"n": len(zs), "ohne_anteil": round(sum(1 for z in zs if z["ohne"]) / len(zs), 2),
                                               "kosten_median": _median(z["usd"] for z in zs),
                                               "kosten_p85": _p85(z["usd"] for z in zs),
                                               "dauer_median_s": _median(z["dauer_s"] for z in zs),
                                               "dauer_p85_s": _p85(z["dauer_s"] for z in zs), "pakettypen": typen}
    return aus


def beste(zellwerte, startwert, min_n=MIN_N):
    """Paar für eine Zelle nach der Regel oben – oder None (es bleibt der Startwert)."""
    kandidaten = [(p, w) for p, w in (zellwerte or {}).items() if w["n"] >= min_n and not p.startswith("fable/")]
    if not kandidaten:
        return None
    p, w = sorted(kandidaten, key=lambda x: (-x[1]["ohne_anteil"], x[1]["kosten_median"] if x[1]["kosten_median"] is not None else 1e9))[0]
    s = (zellwerte or {}).get(startwert)
    if s and s["n"] >= min_n and w["ohne_anteil"] < s["ohne_anteil"]:
        return None
    return None if p == startwert else p
