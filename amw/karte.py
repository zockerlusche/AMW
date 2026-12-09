"""A2733 (Marcel 09.12. 17:28, Mockup D3675): jede Nummer M/TH/A/F/D/B ist in der Workbench ein Link; ein Klick öffnet ihre Karte im
Seitenfenster. Hier nur lesen und zusammenstellen:

- nummern(con, pid): welche Nummern es in diesem Projekt gibt – je Art als Bereiche [[von, bis], …] der internen ids (M: bogen.nr). Die
  Seite verlinkt nur diese; Nummern anderer Projekte bleiben Text.
- karte(con, pid, ref): {"art", "ref", "titel", "pfad", "felder": [[Schlüssel, Wert]], "listen": [[Schlüssel, [Refs]]],
  "fortsetzen": {"art", "id"} | None, "frage": {...} | None, "dokument": id | None}. Schlüssel sind Wörter, die die Seite übersetzt
  (kt_<Schlüssel>); Werte und Refs sind Text (die Seite verlinkt Nummern darin wieder). Eine Nummer eines anderen Projekts: AmwFehler.
"""
import json
import re

from . import kern

REF = re.compile(r"(TH|[MAFBD])(\d+)")
TABELLE = {"A": "aufgabe", "TH": "thema", "F": "frage", "B": "beschluss", "D": "dokument"}


def _bereiche(ids):
    aus = []
    for i in sorted(ids):
        if aus and i == aus[-1][1] + 1:
            aus[-1][1] = i
        else:
            aus.append([i, i])
    return aus


def nummern(con, pid):
    """{"A": [[von, bis], …], "TH": …, "F": …, "B": …, "D": …, "M": [[nr, nr], …]} – kompakt, auch bei Tausenden Zeilen."""
    aus = {art: _bereiche(r[0] for r in con.execute(f"SELECT id FROM {tab} WHERE projekt_id = ?", (pid,))) for art, tab in TABELLE.items()}
    aus["M"] = _bereiche(r[0] for r in con.execute("SELECT nr FROM bogen WHERE projekt_id = ? AND status != 'verworfen'", (pid,)))
    return aus


def _zeile(con, pid, art, nr):
    if art == "M":
        return con.execute("SELECT * FROM bogen WHERE projekt_id = ? AND nr = ?", (pid, nr)).fetchone()
    return con.execute(f"SELECT * FROM {TABELLE[art]} WHERE projekt_id = ? AND id = ?", (pid, nr)).fetchone()


def karte(con, pid, ref):
    m = REF.fullmatch(str(ref or "").strip().upper())
    if not m:
        raise kern.AmwFehler(f"„{ref}“ ist keine Nummer (M, TH, A, F, D, B)")
    art, nr = m.group(1), int(m.group(2))
    z = _zeile(con, pid, art, nr)
    if not z:
        raise kern.AmwFehler(f"{art}{nr} gibt es in diesem Projekt nicht")
    return {"M": _meilenstein, "TH": _thema, "A": _paket, "F": _frage, "D": _dokument, "B": _beschluss}[art](con, pid, z)


def _leer(art, ref, titel, pfad=""):
    return {"art": art, "ref": ref, "titel": titel, "pfad": pfad, "felder": [], "listen": [], "fortsetzen": None, "frage": None, "dokument": None}


def _bezug(con, pid):
    from . import leitstand_amw
    return leitstand_amw._Bezug(con, pid)


def _themen_je_paket(con, pid):
    from . import einmal, themen
    return einmal.einmal(con, ("verweise", pid), lambda: themen._verweise_aus(con.execute(
        "SELECT aufgabe_id, text FROM plan_ereignis WHERE projekt_id = ? AND art = ? ORDER BY id", (pid, themen.VERWEIS))))


def _meilenstein(con, pid, b):
    from . import parken
    k = _leer("meilenstein", f"M{b['nr']}", b["titel"])
    pakete = con.execute("SELECT id, status, einstufung FROM aufgabe WHERE bogen_id = ? AND status != 'verworfen' ORDER BY id", (b["id"],)).fetchall()
    fertig = [p["id"] for p in pakete if p["status"] == "fertig"]
    k["felder"] = [["stand", b["status"]], ["fertig", f"{len(fertig)}/{len(pakete)}"]]
    g = parken.geparkte_boegen(con, pid).get(b["id"])
    if g:
        k["felder"].append(["grund", g.get("grund") or ""])
        k["fortsetzen"] = {"art": "bogen", "id": b["id"]}
    if b["ziel"]:
        k["felder"].append(["ziel", b["ziel"]])
    je = _themen_je_paket(con, pid)
    themen = sorted({t for p in pakete for t in je.get(p["id"]) or []})
    k["listen"] = [[n, refs] for n, refs in (
        ("themen", [f"TH{t}" for t in themen]),
        ("laeuft", [f"A{p['id']}" for p in pakete if p["status"] == "laeuft"]),
        ("offen", [f"A{p['id']}" for p in pakete if p["status"] in ("wartet", "blockiert") and p["einstufung"] != "geparkt"]),
        ("zurueck", [f"A{p['id']}" for p in pakete if p["status"] != "fertig" and p["einstufung"] == "geparkt"]),
        ("fertig_zuletzt", [f"A{i}" for i in fertig[-3:]])) if refs]
    return k


def _thema(con, pid, t):
    from . import themen
    zust = next((x.get("zustand") or {} for x in themen.liste(con, pid) if x["id"] == t["id"]), {})
    k = _leer("thema", f"TH{t['id']}", t["name"])
    k["felder"] = [["stand", zust.get("status") or "arbeit"]] + ([["fassung", str(zust["freigegeben"])]] if zust.get("freigegeben") else [])
    if t["pfleger"]:
        k["felder"].append(["wer", t["pfleger"]])
    je = _themen_je_paket(con, pid)
    ids = sorted(a for a, ths in je.items() if t["id"] in ths)
    zeilen = con.execute(f"SELECT a.id, a.status, b.nr FROM aufgabe a LEFT JOIN bogen b ON b.id = a.bogen_id WHERE a.projekt_id = ?"
                         f" AND a.id IN ({','.join('?' * len(ids)) or 'NULL'})", (pid, *ids)).fetchall() if ids else []
    ms = sorted({r["nr"] for r in zeilen if r["nr"] is not None})
    k["listen"] = [[n, refs] for n, refs in (
        ("meilensteine", [f"M{n}" for n in ms]),
        ("offen", [f"A{r['id']}" for r in zeilen if r["status"] not in ("fertig", "verworfen")]),
        ("fertig_zuletzt", [f"A{r['id']}" for r in zeilen if r["status"] == "fertig"][-3:]),
        ("beschluesse", [f"B{r[0]}" for r in con.execute("SELECT id FROM beschluss WHERE projekt_id = ? AND status = 'gilt'"
                                                           " AND lower(thema) = lower(?) ORDER BY id DESC LIMIT 5", (pid, t["name"]))])) if refs]
    return k


def _paket(con, pid, a):
    from . import parken, wartegrund
    k = _leer("paket", f"A{a['id']}", a["titel"], _bezug(con, pid)(a["id"]))
    geparkt = a["einstufung"] == "geparkt" and a["status"] not in ("fertig", "verworfen")
    k["felder"] = [["stand", "zurueck" if geparkt else a["status"]]]
    if a["agent"]:
        k["felder"].append(["wer", a["agent"]])
    if geparkt:
        g = parken.geparkte_aufgaben(con, pid).get(a["id"]) or {}
        k["felder"] += [["von", ", ".join(x for x in (g.get("von"), (g.get("zeit_utc") or "")[:10]) if x)], ["grund", g.get("grund") or ""]]
        k["fortsetzen"] = {"art": "aufgabe", "id": a["id"]}
    elif a["status"] == "laeuft" and a["begonnen_utc"]:
        k["felder"].append(["seit", a["begonnen_utc"]])
    gruende = [g["bezug"] for g in wartegrund.offene(con, a["id"])]
    if gruende and a["status"] in ("wartet", "blockiert"):
        k["felder"].append(["wartet_auf", ", ".join(gruende)])
    vor = [f"A{r[0]}" for r in con.execute("SELECT vor FROM abhaengigkeit WHERE nach = ? ORDER BY vor", (a["id"],))]
    nach = [f"A{r[0]}" for r in con.execute("SELECT nach FROM abhaengigkeit WHERE vor = ? ORDER BY nach", (a["id"],))]
    fragen = [f"F{r[0]}" for r in con.execute("SELECT id FROM frage WHERE aufgabe_id = ? ORDER BY id DESC LIMIT 5", (a["id"],))]
    doks = [f"D{r[0]}" for r in con.execute("SELECT id FROM dokument WHERE bezug_art = 'aufgabe' AND bezug_id = ? AND status = 'aktuell'"
                                            " ORDER BY id DESC LIMIT 6", (a["id"],))]
    k["listen"] = [[n, refs] for n, refs in (("vorgaenger", vor), ("nachfolger", nach), ("fragen", fragen), ("dokumente", doks)) if refs]
    return k


def _frage(con, pid, f):
    k = _leer("frage", f"F{f['id']}", f["kurz"])
    k["felder"] = [["stand", "geparkt" if f["geparkt_utc"] and f["status"] == "offen" else f["status"]], ["von", f["von"]]]
    try:
        optionen = json.loads(f["optionen"] or "[]")
    except ValueError:
        optionen = []
    if f["status"] == "beantwortet":
        k["felder"].append(["antwort", f["antwort"] or ""])
    if f["aufgabe_id"]:
        k["listen"].append(["paket", [f"A{f['aufgabe_id']}"]])
    if f["status"] == "offen":
        k["frage"] = {"id": f["id"], "an": f["an"], "optionen": optionen, "empfehlung": f["empfehlung"]}
    return k


def _dokument(con, pid, d):
    k = _leer("dokument", f"D{d['id']}", d["titel"])
    k["felder"] = [["art_dok", d["art"]], ["stand", d["status"]], ["von", d["angelegt_von"]]]
    kurz = {"bogen": None, "aufgabe": "A", "frage": "F", "beschluss": "B"}
    if d["bezug_art"] == "bogen" and d["bezug_id"]:
        b = con.execute("SELECT nr FROM bogen WHERE id = ?", (d["bezug_id"],)).fetchone()
        if b:
            k["listen"].append(["bezug", [f"M{b['nr']}"]])
    elif d["bezug_art"] in kurz and d["bezug_id"]:
        k["listen"].append(["bezug", [f"{kurz[d['bezug_art']]}{d['bezug_id']}"]])
    k["dokument"] = d["id"]
    return k


def _beschluss(con, pid, b):
    k = _leer("beschluss", f"B{b['id']}", b["stichwort"])
    k["felder"] = [["stand", b["status"]], ["zeit", b["zeit_utc"]], ["regel", b["regel"]], ["quelle", b["quelle"]]]
    t = con.execute("SELECT id FROM thema WHERE projekt_id = ? AND lower(name) = lower(?)", (pid, b["thema"])).fetchone() if b["thema"] else None
    if t:                                                 # beschluss.thema ist der Name des Themas
        k["listen"].append(["thema", [f"TH{t[0]}"]])
    ids = [x for x in re.split(r"[,\s]+", b["aufgabe_ids"] or "") if x.strip().lstrip("A").isdigit()]
    if ids:
        k["listen"].append(["pakete", [f"A{x.strip().lstrip('A')}" for x in ids]])
    return k
