"""Block „Änderungen“ je geändertem Thema (A2933, TH200 D „Änderungen“) – die Logik, keine Anzeige.

Ein Thema gilt als geändert, wenn es aktiv ist, seine neueste Fassung freigegeben ist und es schon vor dieser Fassung freigegeben
war (konzeptaenderung.art = "geaendert") – und zu genau dieser Fassung noch keine Wahl (Übernehmen oder Nein) vorliegt. Je solchem
Thema liefert karten() EINE Karte mit den beiden Wahlen und je Meilenstein (über bogen_thema, A2922) „betroffen durch TH… Fassung …“
samt Stand nach TH200 D:
- noch nicht fein geplant → nichts (geplant wird später mit dem neuen Stand),
- fein geplant, nicht gestartet → der Feinplaner plant neu,
- läuft (auch: wartet auf Abnahme) → Feinplaner mit Nacharbeit (Nachtrag),
- zurückgestellt → nichts (geplant wird beim Wiederaufnehmen),
- fertig → bleibt, wie er ist.
Verworfene Meilensteine zählen nicht; ohne einen zählenden Meilenstein gibt es keine Karte (nichts zu übernehmen).

entscheiden(): Übernehmen zieht die Folgen je Stand (Planer = Feinplaner, nie der Themen-Planer) über denselben einen Anstoß wie die
Freigabe (feinplanung.folgen_anstossen, A3075: einmal je Thema und Fassung – kam er schon, stößt Übernehmen nicht noch einmal an),
Nein ändert nichts.
Beides darf der Mensch oder der Lead; die Wahl steht als Ereignis im Verlauf (plan_ereignis, kein Schema):
  thema_aenderung_wahl  {"thema", "fassung", "wahl": "uebernehmen"|"nein", "neu_geplant": [bogen], "nacharbeit": [bogen]}
"""
import json

from . import db, feinplanung, kern, konzeptaenderung, rechte, themen, verknuepfung

WAHL = "thema_aenderung_wahl"
WAHLEN = {"uebernehmen": "Übernehmen", "nein": "Nein"}
STAND_TEXT = {"nicht_fein": "noch nicht fein geplant – geplant wird später mit dem neuen Stand",
              "neu_planen": "fein geplant, nicht gestartet – der Feinplaner plant neu",
              "nacharbeit": "läuft – Feinplaner mit Nacharbeit (Nachtrag)",
              "zurueckgestellt": "zurückgestellt – geplant wird beim Wiederaufnehmen",
              "fertig": "fertig – bleibt, wie er ist"}


def _fein_geplant(con, pid, bid):
    return feinplanung._hat_pakete(con, bid) or any(bid in (e.get("boegen") or [])
                                                     for e in feinplanung._ereignisse(con, pid, feinplanung.ENTWURF))


def stand(con, pid, bid, status):
    """Stand des Meilensteins nach TH200 D (Schlüssel aus STAND_TEXT) – None für verworfene."""
    if status == "verworfen":
        return None
    if status == "fertig":
        return "fertig"
    if status == "zurueckgestellt":
        return "zurueckgestellt"
    if status == "aktiv":
        return "nacharbeit"
    return "neu_planen" if _fein_geplant(con, pid, bid) else "nicht_fein"


def _gewaehlt(con, pid, tid, fassung):
    for (text,) in con.execute("SELECT text FROM plan_ereignis WHERE projekt_id = ? AND art = ? ORDER BY id", (pid, WAHL)):
        try:
            d = json.loads(text)
        except (TypeError, ValueError):
            continue
        if d.get("thema") == tid and d.get("fassung") == fassung:
            return d
    return None


def karte(con, pid, thema):
    """Die Karte zu einem Thema – oder None (nicht geändert, schon entschieden, kein zählender Meilenstein). Rückgabe
    {"thema", "name", "fassung", "betroffen_durch", "wahlen": [{"wahl", "text"}], "meilensteine": [{"bogen", "nr", "titel",
    "status", "stufe", "stand", "stand_text", "betroffen_durch"}]}."""
    t = themen.finden(con, pid, thema)
    if t["status"] != "aktiv" or konzeptaenderung.art(con, pid, t["id"]) != "geaendert":
        return None
    s = themen.status(con, t)
    nr = s.get("freigegeben")
    if s.get("status") != "frei" or not nr or _gewaehlt(con, pid, t["id"], nr):
        return None
    durch = f"TH{t['id']} Fassung {nr}"
    ms = []
    for m in verknuepfung.meilensteine_thema(con, t["id"]):
        st = stand(con, pid, m["bogen_id"], m["status"])
        if st:
            ms.append({"bogen": m["bogen_id"], "nr": m["nr"], "titel": m["titel"], "status": m["status"], "stufe": m["stufe"],
                       "stand": st, "stand_text": STAND_TEXT[st], "betroffen_durch": f"betroffen durch {durch}"})
    if not ms:
        return None
    return {"thema": t["id"], "name": t["name"], "fassung": nr, "betroffen_durch": f"betroffen durch {durch}",
            "wahlen": [{"wahl": w, "text": x} for w, x in WAHLEN.items()], "meilensteine": ms}


def karten(con, pid):
    """Block „Änderungen“: je geändertem Thema eine Karte (nach Themen-Nummer)."""
    aus = []
    for (tid,) in con.execute("SELECT id FROM thema WHERE projekt_id = ? AND status = 'aktiv' ORDER BY id", (pid,)).fetchall():
        k = karte(con, pid, tid)
        if k:
            aus.append(k)
    return aus


def entscheiden(con, pid, von, thema, wahl, fassung=None):
    """Übernehmen oder Nein zur Karte eines Themas – der Mensch oder der Lead. fassung: die gesehene Fassung (passt sie nicht mehr,
    AmwFehler). Übernehmen stößt den Feinplaner je Stand an; Nein ändert nichts. Rückgabe: das geschriebene Ereignis (dict)."""
    if wahl not in WAHLEN:
        raise kern.AmwFehler("Wahl: uebernehmen | nein")
    if not rechte.mensch_oder_lead(con, pid, von):
        raise kern.AmwFehler("Eine Änderung übernehmen oder ablehnen: nur der Mensch oder der Lead")
    t = themen.finden(con, pid, thema)
    k = karte(con, pid, t["id"])
    if k is None:
        raise kern.AmwFehler(f"TH{t['id']} hat keine offene Änderung")
    if fassung is not None and int(fassung) != k["fassung"]:
        raise kern.AmwFehler(f"TH{t['id']} steht inzwischen bei Fassung {k['fassung']}, nicht {fassung}")
    neu = [m["bogen"] for m in k["meilensteine"] if m["stand"] == "neu_planen"] if wahl == "uebernehmen" else []
    nach = [m["bogen"] for m in k["meilensteine"] if m["stand"] == "nacharbeit"] if wahl == "uebernehmen" else []
    d = {"thema": t["id"], "fassung": k["fassung"], "wahl": wahl, "neu_geplant": neu, "nacharbeit": nach}
    with db.schreiben(con):
        db.einfuegen(con, "plan_ereignis", projekt_id=pid, zeit_utc=db.jetzt(), von=von, art=WAHL,
                     text=json.dumps(d, ensure_ascii=False))
    feinplanung.folgen_anstossen(con, pid, t["id"], k["fassung"], neu, nach, f"TH{t['id']} Fassung {k['fassung']} übernommen", von=von)
    return d
