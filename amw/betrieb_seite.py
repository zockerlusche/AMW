"""A2013 (TH156 F10, Kleinprobe A2009 D1902 v2): Daten für die Reiter der Seite „Betrieb“ – Auslieferungen, Verbrauch, Rechner,
Gesundheit. Liest nur, kein Schema. workbench.daten_betrieb hängt das Ergebnis unter „seite“ an; jeder Teil für sich: geht einer
schief, fehlt nur er (None), die Seite bleibt.

Farbe nur in drei Fällen (D1902 v2): Platte knapp (platte.stufe), Woche reicht nicht bis zum Reset (woche.knapp), Dienst steht
(gesundheit, im Browser) – alles andere grau.
"""
import json
import time

from . import db, kern

DB_PRUEFUNG_S = 3600            # quick_check höchstens einmal je Stunde (die Datenbank ist groß; die Seite soll schnell bleiben)
_db_pruefung = {}               # Pfad → (Zeitpunkt, Ergebnis)


def _sicher(f, *a):
    try:
        return f(*a)
    except Exception:                                    # noqa: BLE001 – ein Teil darf die Seite nie verhindern
        return None


def auslieferungen(con, pid):
    """Letzte Version, nächste (wie viele Pakete bereit, ab wann gebündelt wird) und die wartenden Pakete."""
    from . import buendel, buendel_auslieferung, buendel_ausloeser, buendel_zusammensetzen
    letzte = con.execute("SELECT version, zeit_utc, aufgaben FROM release WHERE projekt_id = ? AND art = 'version'"
                         " ORDER BY zeit_utc DESC, id DESC LIMIT 1", (pid,)).fetchone()
    pakete = None
    if letzte and letzte["aufgaben"]:
        try:
            pakete = len(json.loads(letzte["aufgaben"]))
        except (ValueError, TypeError):
            pakete = len([x for x in str(letzte["aufgaben"]).replace(";", ",").split(",") if x.strip()])
    wartend = [{k: p.get(k) for k in ("id", "titel", "art", "agent", "abgenommen")} for p in buendel_zusammensetzen.kandidaten(con, pid)]
    e = buendel_ausloeser.einstellung(con, pid)
    spaetestens = None
    if letzte and letzte["zeit_utc"]:
        spaetestens = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(db.utc_sek(letzte["zeit_utc"]) + float(e["x_h"]) * 3600))
    naechste = None
    if letzte and letzte["version"]:
        try:
            naechste = buendel.naechste_version(letzte["version"], True)
        except Exception:                                # noqa: BLE001
            naechste = None
    return {"letzte": {"version": letzte["version"], "zeit_utc": letzte["zeit_utc"], "pakete": pakete} if letzte else None,
            "naechste": {"version": naechste, "bereit": len(wartend), "n": e["n"], "x_h": e["x_h"], "spaetestens_utc": spaetestens,
                         "automatisch": kern.projekt_wahl(con, pid, buendel_auslieferung.SCHALTER) == "an"},
            "wartend": wartend}


def woche(con):
    """Wochenverbrauch (Prozent) und ob er bis zum Reset reicht. knapp = leer vor dem Reset."""
    from . import tokenprognose
    s = tokenprognose.als_daten(tokenprognose.lage_gemerkt(con))         # Zeiten als Text (wie /api/planung)
    if not s or s.get("wert") is None:
        return None
    leer, reset = s.get("leer_utc"), s.get("reset_utc")
    return {"wert": s["wert"], "reset_utc": reset, "leer_utc": leer, "knapp": bool(leer and reset and leer < reset)}


def meilenstein(con, pid):
    """Aktiver Meilenstein: bisher gemessene Kosten seiner Pakete und die Prognose für alle (gemessen, sonst Median der Zelle)."""
    from . import empfehlung, planansicht
    b = con.execute("SELECT id, nr, titel FROM bogen WHERE projekt_id = ? AND status = 'aktiv' ORDER BY nr, id LIMIT 1", (pid,)).fetchone()
    if not b:
        return None
    try:
        zellen = empfehlung.zellen(con, pid)
    except Exception:                                    # noqa: BLE001
        zellen = {}
    bisher, prognose, offen = 0.0, 0.0, 0
    for a in planansicht._pakete(con, pid, b["id"]):
        usd, gemessen = planansicht._kosten(con, pid, a, zellen)
        if usd is None:
            offen += 1
            continue
        prognose += usd
        if gemessen:
            bisher += usd
    return {"nr": b["nr"], "titel": b["titel"], "bisher": round(bisher, 2), "prognose": round(prognose, 2), "ohne_schaetzung": offen}


def datenbank():
    """quick_check der Datenbank, höchstens einmal je Stunde: {"ok", "geprueft_utc"}."""
    pfad = db.db_pfad()
    alt = _db_pruefung.get(pfad)
    if alt and time.time() - alt[0] < DB_PRUEFUNG_S:
        return alt[1]
    import sqlite3
    try:
        c = sqlite3.connect(f"file:{pfad}?mode=ro", uri=True, timeout=5)
        try:
            ok = c.execute("PRAGMA quick_check").fetchone()[0] == "ok"
        finally:
            c.close()
    except sqlite3.Error:
        ok = None
    erg = {"ok": ok, "geprueft_utc": db.jetzt()}
    _db_pruefung[pfad] = (time.time(), erg)
    return erg


def ausser_haus(con):
    """Sicherung außer Haus: nur ein eingetragenes Ziel (Einstellung sicherung_ziel) mit belegter Kopie zählt – sonst „nicht
    eingerichtet“ (TL #34210: eine Kopie außer Haus entscheidet nur Marcel; die AMW richtet nichts ein)."""
    from . import einstellungen
    try:
        ziel = einstellungen.wert("sicherung_ziel")
    except Exception:                                    # noqa: BLE001 – die Einstellung gibt es (noch) nicht
        ziel = None
    if not ziel:
        return {"eingerichtet": False}
    r = con.execute("SELECT zeit_utc FROM plan_ereignis WHERE art = 'sicherung_ausser_haus' ORDER BY id DESC LIMIT 1").fetchone()
    return {"eingerichtet": True, "zeit_utc": r[0] if r else None}


def rechner(con):
    """Laufwerke (knappstes zuerst) und Sicherungen (neueste zuerst, höchstens 8) – nur Anzeige."""
    from . import platte
    lw = [{k: x[k] for k in ("laufwerk", "frei_gb", "gesamt_gb", "frei_prozent", "stufe")} for x in platte.laufwerke(con)]
    si = [{"name": s["name"], "zeit": s["zeit"].strftime("%Y-%m-%dT%H:%M:%S"), "bytes": s["bytes"]} for s in platte.sicherungen(hoechstens=8)]
    return {"laufwerke": lw, "sicherungen": si}


def daten(con, pid):
    return {"auslieferungen": _sicher(auslieferungen, con, pid), "woche": _sicher(woche, con), "meilenstein": _sicher(meilenstein, con, pid),
            "rechner": _sicher(rechner, con), "datenbank": _sicher(datenbank), "ausser_haus": _sicher(ausser_haus, con)}
