"""A2232 (Leitstand v4, Lücke aus D2179): Läuft für das gewählte Projekt eine Konzeptänderung? Nur Werte, keine sichtbaren Texte.

daten(con, pid) liest, was die Delta-Module schon wissen – planer (Lauf, Entwürfe), planer_delta (Delta-Kontext, Stimmen), delta_halt
(Lage des Entwurfs, angehaltene Pakete) und delta_start (wessen Ja es braucht) – und ändert nichts: kein Abgleich, kein Ereignis.

Je Thema mit laufender Änderung drei Teile, jeder None bzw. leer, wenn es ihn nicht gibt:
- entwurf:    der Planer arbeitet gerade an einem Delta (das freigegebene Thema hat sich geändert und hat geplante Pakete);
              {"seit_utc", "fassung"}.
- freigabe:   ein Delta-Entwurf liegt vor und ist weder angenommen noch „nichts zu bauen“, „gilt weiter“ oder geklärt;
              {"entwurf" (Ereignis), "seit_utc", "fassung", "nichts_zu_bauen", "wer" (wessen Ja es braucht), "ja_von" (wer schon Ja
              gesagt hat), "wartet_auf" (wer noch fehlt), "aendern"/"verwerfen" (A…), "zu_ende" (A…, laufende bauen zu Ende)}.
- angehalten: [{"nummer", "titel", "seit_utc"}] – Pakete mit offenem Grund „das Ja zur Änderung TH…“, nach Nummer.

stufe: der Schritt, an dem die Änderung gerade steht – "entwurf" (ein Planer plant neu), sonst "freigabe", sonst "angehalten".
seit_utc: der früheste Beginn der drei Teile (seit wann die Änderung läuft). Themen nach Nummer; oben "laeuft" und "seit_utc"
(der früheste Beginn über alle Themen, None ohne Änderung).
"""
import json

from . import delta_halt, delta_start, kern, planer, planer_delta

STUFEN = ("entwurf", "freigabe", "angehalten")


def daten(con, pid):
    """{"laeuft", "seit_utc", "themen": [{"thema", "nummer", "name", "stufe", "seit_utc", "entwurf", "freigabe", "angehalten"}]}."""
    namen = {r["id"]: r["name"] for r in con.execute("SELECT id, name FROM thema WHERE projekt_id = ?", (pid,))}
    halt = _angehalten(con, pid)
    stimmen = _stimmen(con, pid)
    tids = set(delta_halt._themen(con, pid, None)) | set(halt) | _geplant(con, pid)
    themen_ = []
    for tid in sorted(t for t in tids if t in namen):
        e = _entwurf(con, pid, tid)
        f = _freigabe(con, pid, tid, stimmen)
        h = halt.get(tid, [])
        if not (e or f or h):
            continue
        stufe = "entwurf" if e else "freigabe" if f else "angehalten"
        seit = min([x["seit_utc"] for x in (e, f) if x] + [x["seit_utc"] for x in h if x["seit_utc"]], default=None)
        themen_.append({"thema": tid, "nummer": f"TH{tid}", "name": namen[tid], "stufe": stufe, "seit_utc": seit,
                        "entwurf": e, "freigabe": f, "angehalten": h})
    return {"laeuft": bool(themen_), "seit_utc": min((t["seit_utc"] for t in themen_ if t["seit_utc"]), default=None), "themen": themen_}


def laeuft(con, pid):
    """Kurz: läuft in diesem Projekt eine Konzeptänderung?"""
    return daten(con, pid)["laeuft"]


# --- Teile -------------------------------------------------------------------------------------------------------------------

def _geplant(con, pid):
    """Themen, für die je ein Planer angestoßen wurde (ob er noch läuft, sagt planer.laeuft)."""
    aus = set()
    for r in con.execute("SELECT text FROM plan_ereignis WHERE projekt_id = ? AND art = ?", (pid, planer.ANGESTOSSEN)):
        try:
            aus.add(int(json.loads(r["text"] or "{}")["thema"]))
        except (TypeError, ValueError, KeyError):
            continue
    return aus


def _entwurf(con, pid, tid):
    """Ein Planer plant gerade ein Delta zu diesem Thema – {"seit_utc", "fassung"} oder None."""
    an = planer.laeuft(con, pid, tid)
    if not an:
        return None
    try:
        if planer_delta.kontext(con, pid, tid) is None:  # ein gewöhnlicher Plan ist keine Konzeptänderung
            return None
    except kern.AmwFehler:
        return None
    return {"seit_utc": an["zeit_utc"], "fassung": an.get("fassung")}


def _freigabe(con, pid, tid, stimmen):
    """Der offene Delta-Entwurf, der auf das Ja wartet – oder None."""
    e, _genannt, warum = delta_halt.lage(con, pid, tid)
    d = (e or {}).get("entwurf") or {}
    if not e or not d.get("delta") or warum != "neu":
        return None
    wer = delta_start.wer(con, pid, d)
    ja = stimmen.get(e["id"], [])
    return {"entwurf": e["id"], "seit_utc": e["zeit_utc"], "fassung": e.get("fassung"), "nichts_zu_bauen": bool(d.get("nichts_zu_bauen")),
            "wer": wer, "ja_von": ja, "wartet_auf": [x for x in wer if x not in ja],
            "aendern": _nummern(d.get("aendern")), "verwerfen": _nummern(d.get("verwerfen")),
            "zu_ende": sorted((f"A{a}" for a, g in ((d.get("delta") or {}).get("pakete") or {}).items() if g == "zu_ende"), key=lambda x: int(x[1:]))}


def _nummern(liste):
    return [f"A{int(str(x['paket']).lstrip('Aa'))}" for x in liste or []]


def _stimmen(con, pid):
    """{Entwurf: [wer schon Ja gesagt hat]} – die Stimmen von Co und Lead zu Deltas (planer_delta.STIMME)."""
    aus = {}
    for r in con.execute("SELECT von, text FROM plan_ereignis WHERE projekt_id = ? AND art = ? ORDER BY id", (pid, planer_delta.STIMME)):
        try:
            eid = json.loads(r["text"] or "{}").get("entwurf")
        except ValueError:
            continue
        s = aus.setdefault(eid, [])
        if r["von"] not in s:
            s.append(r["von"])
    return aus


def _angehalten(con, pid):
    """{Thema: [{"nummer", "titel", "seit_utc"}]} – offene Gründe „das Ja zur Änderung TH…“ an nicht fertigen Paketen, eine Abfrage."""
    aus, gesehen = {}, set()
    for r in con.execute("SELECT w.aufgabe_id, w.bezug, w.angelegt_utc, a.titel FROM wartegrund w JOIN aufgabe a ON a.id = w.aufgabe_id"
                         " WHERE w.projekt_id = ? AND w.art = 'monitor' AND w.erledigt_utc IS NULL AND a.status NOT IN ('fertig', 'verworfen')"
                         " ORDER BY w.aufgabe_id, w.id", (pid,)):
        t = delta_halt._thema_aus(r["bezug"])
        if t is None or (t, r["aufgabe_id"]) in gesehen:
            continue
        gesehen.add((t, r["aufgabe_id"]))
        aus.setdefault(t, []).append({"nummer": f"A{r['aufgabe_id']}", "titel": r["titel"], "seit_utc": r["angelegt_utc"]})
    return aus
