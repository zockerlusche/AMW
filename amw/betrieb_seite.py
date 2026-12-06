"""A2013 (TH156 F10, Kleinprobe A2009 D1902 v2): Daten für die Reiter der Seite „Betrieb“ – Auslieferungen, Verbrauch, Rechner,
Gesundheit. Liest nur, kein Schema. workbench.daten_betrieb hängt das Ergebnis unter „seite“ an; jeder Teil für sich: geht einer
schief, fehlt nur er (None), die Seite bleibt.

Farbe nur in drei Fällen (D1902 v2): Platte knapp (platte.stufe), Woche reicht nicht bis zum Reset (woche.knapp), Dienst steht
(gesundheit, im Browser) – alles andere grau.
"""
import json
import os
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
    ab = buendel_auslieferung.ablaeufe(con, pid, grenze=5)
    jetzt = _jetzt_ablauf(con, pid, ab[0] if ab else None, letzte)
    wartend = [_wartend(con, pid, p, jetzt) for p in buendel_zusammensetzen.kandidaten(con, pid)]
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
    return {"letzte": {"version": letzte["version"], "zeit_utc": letzte["zeit_utc"], "pakete": pakete,
                       **_letzte_ablauf(con, ab, letzte["version"])} if letzte else None,
            "naechste": {"version": naechste, "bereit": len([p for p in wartend if p["stand"] == "bereit"]), "n": e["n"], "x_h": e["x_h"],
                         "spaetestens_utc": spaetestens, "automatisch": kern.projekt_wahl(con, pid, buendel_auslieferung.SCHALTER) == "an",
                         "kommt": [{"id": p["id"], "art": p["stand"]} for p in wartend if p["stand"] in ("konflikt", "rot")]},
            "ablauf": jetzt, "wartend": wartend}


GESAMTLAUF_MUSTER = "Gesamtlauf%"                # so heißen die Gesamtläufe (Bündel ohne Agent und von Hand eingereiht)


def _titel(con, pid, aid):
    r = con.execute("SELECT titel FROM aufgabe WHERE projekt_id = ? AND id = ?", (pid, aid)).fetchone()
    return r[0] if r else ""


def gesamtlauf_dauer_min(con):
    """Etwa so lange dauert ein Gesamtlauf: Median der letzten fünf grünen (Minuten) – None ohne Messung."""
    import statistics
    m = [r[0] for r in con.execute("SELECT (julianday(ende_utc) - julianday(start_utc)) * 1440 FROM lauf WHERE beschreibung LIKE ? AND rc = 0"
                                   " AND status = 'fertig' AND start_utc IS NOT NULL AND ende_utc IS NOT NULL ORDER BY id DESC LIMIT 5",
                                   (GESAMTLAUF_MUSTER,)) if r[0] is not None and r[0] > 0]
    return round(statistics.median(m)) if m else None


def _gesamtlauf_jetzt(con, a):
    """Der Gesamtlauf dieses Ablaufs, der gerade rechnet oder wartet: {minuten (seit dem Start, None = wartet noch), mal (der wievielte)}."""
    if not a.get("version") or not a.get("zusammengesetzt"):
        return None
    zeilen = con.execute("SELECT status, start_utc FROM lauf WHERE beschreibung LIKE ? AND angemeldet_utc >= ? ORDER BY id",
                         (f"Gesamtlauf Bündel {a['version']} %", a["zusammengesetzt"])).fetchall()
    offen = [z for z in zeilen if z["status"] in ("laeuft", "angemeldet", "wartet")]
    if not offen:
        return None
    z = offen[-1]
    seit = round((time.time() - db.utc_sek(z["start_utc"])) / 60) if z["status"] == "laeuft" and z["start_utc"] else None
    return {"minuten": seit, "mal": len(zeilen)}


def _jetzt_ablauf(con, pid, a, letzte):
    """Was die Auslieferung gerade tut (D1898 v3): läuft – oder angehalten, weil main auch ohne die neuen Pakete rot ist (bis zum nächsten
    Anstoß oder einer neueren Version). Sonst None. Stufen: zusammensetzen, gesamtlauf, ausliefern – je {zustand: fertig|jetzt|offen|rot}."""
    if not a:
        return None
    if a["ende"] is not None and not (a["ende"] == "abgebrochen" and a["basis_rot"]):
        return None
    if a["ende"] and letzte and letzte["zeit_utc"] and letzte["zeit_utc"] > a["ende_utc"]:
        return None                                      # danach kam eine Version (z. B. von Hand) – nichts hängt mehr
    raus = {b["aufgabe"] for b in a["befunde"]}
    drin = [x for x in a["drin"] if x not in raus]
    befunde = [{"aufgabe": b["aufgabe"], "titel": _titel(con, pid, b["aufgabe"]), "art": b["art"], "an": b["an"],
                "mit": [x for x in b["nach"] if x in a["drin"] or x in drin][-3:]} for b in a["befunde"]]
    zus = "fertig" if a.get("zusammengesetzt") else "jetzt"
    gl = _gesamtlauf_jetzt(con, a) if zus == "fertig" and not a["ende"] else None
    if a["basis_rot"]:
        ges = "rot"
    elif a.get("freigabe"):
        ges = "fertig"
    elif zus == "fertig":
        ges = "jetzt"
    else:
        ges = "offen"
    aus_st = "jetzt" if a.get("freigabe") and not a["ende"] else "offen"
    return {"zustand": "angehalten" if a["basis_rot"] else "laeuft", "version": a["version"], "beginn": a["beginn"],
            "drin": drin, "alle": len(set(a["drin"]) | raus), "befunde": befunde,
            "stufen": [{"name": "zusammensetzen", "zustand": zus}, {"name": "gesamtlauf", "zustand": ges, "lauf": gl,
                                                                     "noch_einmal": bool(a["geteilt"]) or bool(gl and gl["mal"] > 1),
                                                                     "etwa_min": gesamtlauf_dauer_min(con) if ges == "jetzt" else None},
                       {"name": "ausliefern", "zustand": aus_st}]}


def _gebaut_von(con, p):
    """„CCamw · Fenster“ bzw. „Headless · Opus“ (TL #33522): Agent und Art; beim Headless das Modell statt eines Namens."""
    if p.get("art") != "p":
        return {"wer": p.get("agent") or "–", "art": "fenster"}
    from . import arbeitspaket
    m = str(arbeitspaket.lesen(con, p["id"]).get("modell") or "").lower()
    name = next((n for n in ("Opus", "Sonnet", "Haiku", "Fable") if n.lower() in m), None)
    return {"wer": "Headless", "art": "headless", "modell": name}


def _wartend(con, pid, p, jetzt):
    """Ein wartendes Paket mit Stand: bereit | im_buendel (im laufenden Ablauf) | konflikt | rot (Befund auf genau diesem Stand, der
    Bauer ist geweckt). an = wer es löst."""
    from . import buendel_auslieferung
    stand, an = "bereit", None
    if p.get("befund"):
        stand = p["befund"]
        r = con.execute("SELECT text FROM plan_ereignis WHERE projekt_id = ? AND aufgabe_id = ? AND art = ? ORDER BY id DESC LIMIT 1",
                        (pid, p["id"], buendel_auslieferung.BEFUND)).fetchone()
        try:
            an = json.loads(r[0]).get("an") if r else None
        except (ValueError, AttributeError):
            an = None
    elif jetzt and jetzt["zustand"] == "laeuft" and p["id"] in jetzt["drin"]:
        stand = "im_buendel"
    return {**{k: p.get(k) for k in ("id", "titel", "art", "agent", "abgenommen")}, "gebaut_von": _gebaut_von(con, p), "stand": stand, "an": an}


def _letzte_ablauf(con, ab, version):
    """Zur letzten Version, wenn sie die AMW ausgeliefert hat: Gesamtlauf (Minuten, wie oft) und welche Pakete draußen blieben."""
    a = next((x for x in ab if x["ende"] == "ausgeliefert" and x["version"] == version), None)
    if not a:
        return {}
    lauf = con.execute("SELECT (julianday(ende_utc) - julianday(start_utc)) * 1440 FROM lauf WHERE id = ?", (a["lauf"],)).fetchone() if a["lauf"] else None
    return {"amw": True, "gesamtlauf_min": round(lauf[0]) if lauf and lauf[0] else None, "gesamtlaeufe": len(a["gesamtlaeufe"]),
            "draussen": [{"aufgabe": b["aufgabe"], "art": b["art"]} for b in a["befunde"]]}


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


def rechner(con, pid=None):
    """Laufwerke (knappstes zuerst), Sicherungen (neueste zuerst, höchstens 8) und die Größe des TEMP-Orts des Projekts – nur Anzeige."""
    from . import platte
    lw = [{k: x[k] for k in ("laufwerk", "frei_gb", "gesamt_gb", "frei_prozent", "stufe")} for x in platte.laufwerke(con)]
    si = [{"name": s["name"], "zeit": s["zeit"].strftime("%Y-%m-%dT%H:%M:%S"), "bytes": s["bytes"]} for s in platte.sicherungen(hoechstens=8)]
    from . import work_aufraeumen
    return {"laufwerke": lw, "sicherungen": si, "tagessicherung": platte.tages_stand(), "temp_reste": temp_kurz(con, pid) if pid else None,
            "aufraeumen": work_aufraeumen.stand()}                 # A2460: letzte Runde nach KR14 (wann, wie viel) bzw. wartet auf Freigabe


def temp_kurz(con, pid):
    """A2370: Größe des TEMP-Orts des Projekts (<Work>/<projekt>/temp – nur die Ordner der laufenden Läufe und Reste von Abbrüchen
    bis zur nächsten Runde des Laufdienstes). Nur der Wert: die AMW räumt selbst."""
    from . import laufdienst, platte
    ordner = laufdienst.temp_wurzel(con, pid)
    return {"bytes": platte._schnell(ordner) if os.path.isdir(ordner) else 0, "ordner": ordner}


def daten(con, pid):
    return {"auslieferungen": _sicher(auslieferungen, con, pid), "woche": _sicher(woche, con), "meilenstein": _sicher(meilenstein, con, pid),
            "rechner": _sicher(rechner, con, pid), "datenbank": _sicher(datenbank), "ausser_haus": _sicher(ausser_haus, con)}
