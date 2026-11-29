"""TH168 MESSEN (A2237): Limit- und Rate-Limit-Ereignisse der Sitzungen EINES Projekts, je Zeitraum zusammengefasst.

Gelesen werden nur die Claude-Code-Protokolle (~/.claude/projects/<Ordner>/<Sitzung>.jsonl) der Sitzungen aus der Tabelle
sitzung, deren Agent zu diesem Projekt gehört – der Ordner kommt aus dem Arbeitsordner der Sitzung (ohne Arbeitsordner aus
pfad_arbeit bzw. pfad_repo des Projekts). Kein Durchsuchen anderer Projektordner („Projekte getrennt“; Protokolle anderer
Projekte sind eine Frage an den Menschen). Gelesen wird nur, nie geschrieben.

Herausgezogen werden nur Werte: Zeit, Art (limit | rate_limit), Fenster (5h | 7t | None), Reset (UTC) und Sitzung.
Kein Text aus dem Protokoll wird gespeichert oder zurückgegeben. Das Modul liefert keine sichtbaren Texte.
"""
import datetime
import json
import os
import re

UTC = datetime.timezone.utc
SITZUNG = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
ARTEN = ("limit", "rate_limit")
EINHEITEN = ("stunde", "tag", "woche", "monat")

_LIMIT = re.compile(r"(?i)usage limit|limit reached|hit your (?:usage |weekly |session )?limit|limit will reset|out of (?:extra )?usage")
_RATE = re.compile(r"(?i)\b429\b|rate[_ -]?limit")
_FENSTER_5H = re.compile(r"(?i)5[- ]?hour|session limit")
_FENSTER_7T = re.compile(r"(?i)weekly|week|opus limit|sonnet limit")
_EPOCHE = re.compile(r"\|\s*(\d{10})\b")
_RESET = re.compile(r"(?i)resets?\s+(?:at\s+)?(?:(?P<mon>[A-Za-z]{3})[a-z]*\.?\s+(?P<tag>\d{1,2}),?\s+(?:at\s+)?)?"
                    r"(?P<h>\d{1,2})(?::(?P<m>\d{2}))?\s*(?P<ap>am|pm)?(?:\s*\((?P<tz>[A-Za-z_]+/[A-Za-z_/+-]+|UTC)\))?")
_MONATE = {m: i + 1 for i, m in enumerate(("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"))}
_FEHLER_FELD = {"rate_limit": "rate_limit", "rate_limit_error": "rate_limit"}


def claude_ordner():
    return os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(os.path.expanduser("~"), ".claude")


def ordnername(pfad):
    """Name des Claude-Projektordners zu einem Arbeitsordner: jedes Zeichen außer Buchstaben/Ziffern wird „-“."""
    return re.sub(r"[^A-Za-z0-9]", "-", pfad)


def _iso(dt):
    return dt.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ") if dt else None


def _zeit(roh):
    if not isinstance(roh, str) or not roh:
        return None
    try:
        dt = datetime.datetime.fromisoformat(roh.replace("Z", "+00:00"))
    except ValueError:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def _zone(name):
    if not name or name.upper() == "UTC":
        return UTC
    try:
        from zoneinfo import ZoneInfo
        return ZoneInfo(name)
    except Exception:
        return None


def _reset(text, zeit):
    """Reset-Zeitpunkt (UTC) aus der Fehlermeldung oder None. Ohne Zeitzone in der Meldung gilt die Ortszeit des PCs."""
    m = _EPOCHE.search(text)
    if m:
        return datetime.datetime.fromtimestamp(int(m.group(1)), UTC)
    m = _RESET.search(text)
    if not m or not zeit:
        return None
    h, mi = int(m.group("h")), int(m.group("m") or 0)
    if m.group("ap"):
        if h > 12:
            return None
        h = h % 12 + (12 if m.group("ap").lower() == "pm" else 0)
    if h > 23 or mi > 59:
        return None
    zone = _zone(m.group("tz")) if m.group("tz") else zeit.astimezone().tzinfo
    if zone is None:
        return None
    ort = zeit.astimezone(zone)
    if m.group("mon"):
        mon = _MONATE.get(m.group("mon")[:3].lower())
        if not mon:
            return None
        try:
            ziel = datetime.datetime(ort.year, mon, int(m.group("tag")), h, mi, tzinfo=zone)
        except ValueError:
            return None
        if ziel < ort - datetime.timedelta(days=1):             # Jahreswechsel: „resets Jan 2“ im Dezember
            ziel = ziel.replace(year=ort.year + 1)
        return ziel.astimezone(UTC)
    ziel = datetime.datetime(ort.year, ort.month, ort.day, h, mi, tzinfo=zone)
    if ziel <= ort:
        ziel += datetime.timedelta(days=1)
    return ziel.astimezone(UTC)


def _texte(d):
    """Texte der Fehlerzeile – nur zum Erkennen, nie zurückgegeben."""
    erg = []
    msg = d.get("message")
    inhalt = msg.get("content") if isinstance(msg, dict) else None
    if isinstance(inhalt, str):
        erg.append(inhalt)
    elif isinstance(inhalt, list):
        erg += [b.get("text") for b in inhalt if isinstance(b, dict) and isinstance(b.get("text"), str)]
    for k in ("content", "error"):
        if isinstance(d.get(k), str):
            erg.append(d[k])
    return " ".join(erg)


def ereignis_aus(d, sitzung):
    """Ein Ereignis (dict mit Werten, ohne Text) aus einer Protokollzeile oder None. Gezählt werden nur Fehlerzeilen der
    Schnittstelle (isApiErrorMessage, Feld error, synthetische Antwort, Systemzeile mit Fehler) – nie, was im Gespräch steht."""
    if not isinstance(d, dict):
        return None
    roh_msg = d.get("message")
    msg = roh_msg if isinstance(roh_msg, dict) else {}
    feld = d.get("error")
    feld = feld if isinstance(feld, str) else None
    fehler = (d.get("isApiErrorMessage") is True or feld is not None or msg.get("model") == "<synthetic>"
              or (d.get("type") == "system" and d.get("level") == "error"))
    if not fehler:
        return None
    text = _texte(d)
    art = None
    if _LIMIT.search(text):
        art = "limit"
    elif (feld is not None and _FEHLER_FELD.get(feld)) or _RATE.search(text):
        art = "rate_limit"
    if not art:
        return None
    zeit = _zeit(d.get("timestamp"))
    if zeit is None:                                            # Zeit unlesbar: übersprungen, zählt als Lücke
        return None
    fenster = None
    if art == "limit":
        fenster = "7t" if _FENSTER_7T.search(text) else ("5h" if _FENSTER_5H.search(text) else None)
    return {"zeit_utc": _iso(zeit), "art": art, "fenster": fenster, "reset_utc": _iso(_reset(text, zeit)), "sitzung": sitzung}


def lesen(pfad, sitzung):
    """Ereignisse eines Protokolls (nur lesend). Zeilen, die nichts mit Fehlern zu tun haben, werden nicht geparst."""
    erg = []
    try:
        with open(pfad, encoding="utf-8", errors="replace") as f:
            for zeile in f:
                if "rror" not in zeile and "synthetic" not in zeile:
                    continue
                try:
                    d = json.loads(zeile)
                except ValueError:
                    continue
                e = ereignis_aus(d, sitzung)
                if e:
                    erg.append(e)
    except OSError:
        return []
    return erg


def protokolle(con, pid, basis=None):
    """[(Sitzungs-ID, Kennung, Pfad)] der vorhandenen Protokolle der Sitzungen dieses Projekts – nur der Ordner aus dem
    Arbeitsordner der Sitzung (sonst des Projekts), kein Suchen in anderen Projektordnern."""
    basis = os.path.join(basis or claude_ordner(), "projects")
    p = con.execute("SELECT pfad_arbeit, pfad_repo FROM projekt WHERE id = ?", (pid,)).fetchone()
    ersatz = [x for x in ((p["pfad_arbeit"], p["pfad_repo"]) if p else ()) if x]
    erg, gesehen = [], set()
    for r in con.execute("SELECT s.claude_sitzung, s.arbeitsordner, a.kennung FROM sitzung s JOIN agent a ON a.id = s.agent_id"
                         " WHERE a.projekt_id = ? AND s.claude_sitzung IS NOT NULL ORDER BY s.id", (pid,)):
        sid = r["claude_sitzung"]
        if sid in gesehen or not SITZUNG.match(sid):
            continue
        for ordner in ([r["arbeitsordner"]] if r["arbeitsordner"] else ersatz):
            pfad = os.path.join(basis, ordnername(ordner), sid + ".jsonl")
            if os.path.isfile(pfad):
                gesehen.add(sid)
                erg.append((sid, r["kennung"], pfad))
                break
    return erg


def ereignisse(con, pid, ab=None, bis=None, basis=None):
    """Alle Limit- und Rate-Limit-Ereignisse der Sitzungen dieses Projekts, zeitlich sortiert, doppelte (gleiche Sitzung,
    Zeit, Art) einmal. ab/bis: ISO-Zeit oder datetime (ab einschließlich, bis ausschließlich). Ereignisse mit unlesbarer
    Zeit werden übersprungen (Lücke)."""
    ab, bis = (_zeit(x) if isinstance(x, str) else x for x in (ab, bis))
    erg, gesehen = [], set()
    for sid, kennung, pfad in protokolle(con, pid, basis):
        for e in lesen(pfad, sid):
            schl = (e["sitzung"], e["zeit_utc"], e["art"])
            z = _zeit(e["zeit_utc"])
            if z is None:
                continue
            if schl in gesehen or (ab and z < ab) or (bis and z >= bis):
                continue
            gesehen.add(schl)
            e["kennung"] = kennung
            erg.append(e)
    erg.sort(key=lambda e: (e["zeit_utc"], e["sitzung"], e["art"]))
    return erg


def _beginn(z, einheit):
    if einheit == "stunde":
        return z.replace(minute=0, second=0, microsecond=0)
    t = z.replace(hour=0, minute=0, second=0, microsecond=0)
    if einheit == "woche":
        return t - datetime.timedelta(days=t.weekday())
    if einheit == "monat":
        return t.replace(day=1)
    return t


def zusammenfassen(liste, einheit="tag"):
    """Je Zeitraum (UTC; stunde | tag | woche ab Montag | monat): Anzahl je Art und Fenster, betroffene Sitzungen,
    erstes und letztes Ereignis. Sortiert nach Beginn; nur Zeiträume mit Ereignissen. Ereignisse mit unlesbarer Zeit
    werden übersprungen (Lücke)."""
    if einheit not in EINHEITEN:
        raise ValueError(einheit)
    gruppen = {}
    for e in liste:
        z = _zeit(e.get("zeit_utc"))
        if z is None:
            continue
        g = gruppen.setdefault(_beginn(z, einheit), {"limit": 0, "rate_limit": 0, "fenster": {}, "sitzungen": set(),
                                                     "erstes_utc": e["zeit_utc"], "letztes_utc": e["zeit_utc"]})
        g[e["art"]] += 1
        if e.get("fenster"):
            g["fenster"][e["fenster"]] = g["fenster"].get(e["fenster"], 0) + 1
        g["sitzungen"].add(e["sitzung"])
        g["erstes_utc"] = min(g["erstes_utc"], e["zeit_utc"])
        g["letztes_utc"] = max(g["letztes_utc"], e["zeit_utc"])
    return [{"beginn_utc": _iso(b), "einheit": einheit, "limit": g["limit"], "rate_limit": g["rate_limit"],
             "gesamt": g["limit"] + g["rate_limit"], "fenster": dict(sorted(g["fenster"].items())),
             "sitzungen": len(g["sitzungen"]), "erstes_utc": g["erstes_utc"], "letztes_utc": g["letztes_utc"]}
            for b, g in sorted(gruppen.items())]


def daten(con, pid, einheit="tag", ab=None, bis=None, basis=None):
    """Werte für eine Ansicht: Ereignisse und ihre Zusammenfassung je Zeitraum."""
    liste = ereignisse(con, pid, ab=ab, bis=bis, basis=basis)
    return {"ereignisse": liste, "zeitraeume": zusammenfassen(liste, einheit)}
