"""Schritt 3 Feinplanung und Schritt 4 Umsetzung nach TH200 F und G – die Daten der Seite (A2941), ohne Anzeige. Nur lesend; die
Rechnung (Stufen, Summe, Zustand, Fortschritt, ⚠) kommt aus fein_umsetzung_daten (A2938).

fein(con, pid, fein_alt=None) – {"meilensteine": [...]}: die geplanten Meilensteine nach Nummer (auch ohne Plan); die Seite zeigt
rollend den nächsten (F2: den ersten mit Plan, Planer oder Fehler, sonst den ersten) – oder den, den „Für dich“ bzw. die Suche
öffnet –, die übrigen eingeklappt darunter. Je Meilenstein:
- stand: "entwurf" (Arbeitsgänge liegen vor) · "laeuft" (der Feinplaner schreibt) · "fehler" (die jüngste Fassung passte nicht) ·
  "leer" (noch nichts geplant);
- {"bogen", "nr", "titel", "thema", "anzahl", "stufen", "summe", "frei", "warum", "fehler", "fassung"} – Kopf „TH › M Titel · n
  Arbeitsgänge“, Arbeitsgänge in Stufen mit allen Feldern aus F3 fürs Seitenfenster, Summe (Anzahl · Headless-Anteil · Agentenzeit
  · Kosten), Warum so (Begründung des Feinplaners);
- knoepfe: "starten" („Umsetzung starten“ – die vorhandenen Wege plan-starten bzw. ms-starten, A2031/A2353) und "ueberarbeiten"
  (fein-neu mit Hinweis an den Planer); beide nur, wenn Arbeitsgänge vorliegen und der Planer nicht schreibt, nach einem Fehler nur
  „Überarbeiten lassen“.
Ohne geplanten Meilenstein bleibt der Schritt leer (TH156 Regel 4).
fein_alt ist projektweg_seite.fein (Freigabe, Planer läuft, Fehler je Meilenstein) – dieselbe Quelle wie Kacheln und Für dich;
ohne fein_alt rechnet fein sie selbst.

umsetzung(con, pid) – nur laufende Meilensteine (G1), je Zeile TH › M · Titel · „x von y“ · ⚠ mit Grund (G2); keine Knöpfe (G6).
A3025 (TH200 B5/K3): Laufende Pflege steht nicht darin, sondern unter „pflege“ (gleiche Zeilen) – die Seite zeigt sie eingeklappt
neben dem Projektweg, ohne Abnahme-Knöpfe. arbeitsgaenge lädt auch ihre Arbeitsgänge (aktiv).
arbeitsgaenge(con, pid, bid) – erst beim Aufklappen (G9): die Stufen der Feinplanung, je Nr · Titel · Zustand (G3/G4), dazu für das
Seitenfenster die Felder aus F3 und der Agent (G5).
"""
import re

from . import fein_umsetzung_daten as fud, kette

WEG_STARTEN_PLAN = "/api/meilenstein/plan-starten"       # Meilenstein schon frei: das Ja zum Plan ist der Start (A2031)
WEG_STARTEN_MS = "/api/meilenstein/ms-starten"           # Meilenstein und Plan in einem Klick frei und gestartet (A2353)
WEG_UEBERARBEITEN = "/api/meilenstein/fein-neu"          # Hinweis an den Feinplaner, er legt eine neue Fassung vor
WEG_ARBEITSGAENGE = "/api/projektweg/arbeitsgaenge"      # G9: lädt die Arbeitsgänge eines laufenden Meilensteins
INTERAKTIV = re.compile(r"\n*Interaktiv, Grund: *(.+?)\s*$", re.S)   # so hängt feinplanung._anlegen den Grund an den Auftrag
ZIEL_KURZ = 600                                          # wie projektweg_seite.AUFTRAG_KURZ – „mehr“ holt den ganzen Auftrag


def _thema(con, art, nr):
    """{"th", "name", "weitere"} oder None ohne Thema – fehlt es, bleibt die Stelle leer (TH200 F8)."""
    x = kette.erstes_thema(con, art, nr)
    return {"th": x["th"], "name": x["name"], "weitere": x["weitere"]} if x["th"] is not None else None


def _skill(con, pid, aid):
    try:
        from . import skill_zuordnung
        s = skill_zuordnung.skill_fuer_aufgabe(con, pid, aid)
    except Exception:                                    # noqa: BLE001 – ohne Zuordnung bleibt die Stelle leer
        return None
    return s["name"] if s else None


def felder(con, pid, a, zeile):
    """Die Felder aus F3 für einen Arbeitsgang (Zeile aus fud._zeile) – Ziel, Thema, Dateien, Agent mit Grund, Modell, Denkstufe,
    Skill, Größe, Dauer, Abhängigkeiten, Prüfbefehl."""
    from . import arbeitspaket
    ap = arbeitspaket.lesen(con, a["id"])
    auftrag = a["auftrag"] or ""
    m = INTERAKTIV.search(auftrag)
    ziel = (auftrag[:m.start()] if m else auftrag).strip()
    nach = [{"id": r["id"], "titel": r["titel"]} for r in con.execute(
        "SELECT a.id, a.titel FROM abhaengigkeit x JOIN aufgabe a ON a.id = x.vor WHERE x.nach = ? ORDER BY a.id", (a["id"],))]
    return {**zeile, "ziel": ziel[:ZIEL_KURZ], "ziel_mehr": len(ziel) > ZIEL_KURZ, "thema": _thema(con, "A", a["id"]),
            "dateien": a["dateibereich"], "grund": zeile["grund"], "fenster_grund": m.group(1).strip() if m else None,
            "modell": ap.get("modell"), "effort": ap.get("effort"), "skill": _skill(con, pid, a["id"]), "groesse": a["groesse"],
            "nach": nach, "pruefbefehl": a["pruefbefehl"], "agent": a["agent"]}


def _stufen(con, pid, ags):
    """[{"stufe", "arbeitsgaenge": [Felder…]}] und die flachen Zeilen – Stufen wie planung.wellen (nacheinander; innerhalb gleichzeitig)."""
    from . import planung
    zellen, messwerte = fud._werkzeug(con, pid)
    stufe = planung.wellen(con, [a["id"] for a in ags])
    z = fud.zustaende(con, pid, ags)
    zeilen = [{**felder(con, pid, a, fud._zeile(con, pid, a, z[a["id"]], zellen, messwerte)), "stufe": stufe.get(a["id"], 1)} for a in ags]
    return [{"stufe": n, "arbeitsgaenge": [x for x in zeilen if x["stufe"] == n]} for n in sorted({x["stufe"] for x in zeilen})], zeilen


def _warum(con, pid, bid):
    """Die Begründung des Feinplaners („Warum so“) aus seiner jüngsten Fassung für diesen Meilenstein, sonst None."""
    from . import feinplanung
    for e in reversed(feinplanung._ereignisse(con, pid, feinplanung.ENTWURF)):
        if bid in (e.get("boegen") or []):
            return ((e.get("entwurf") or {}).get("grund") or None) if isinstance(e.get("entwurf"), dict) else None
    return None


def _meilenstein(con, pid, m):
    """Ein geplanter Meilenstein mit Arbeitsgängen in Stufen, Summe, Stand und Knöpfen."""
    stufen, zeilen = _stufen(con, pid, fud._arbeitsgaenge(con, pid, m["bogen"]))
    stand = "laeuft" if m.get("laeuft") else "fehler" if m.get("fehler") else "entwurf" if zeilen else "leer"
    knoepfe = None
    if stand in ("entwurf", "fehler"):
        weg = WEG_STARTEN_PLAN if m.get("ms_frei") else WEG_STARTEN_MS   # wie bisher (A2569): Meilenstein frei → plan-starten
        knoepfe = {"starten": {"weg": weg, "bogen": m["bogen"]} if stand == "entwurf" else None,
                   "ueberarbeiten": {"weg": WEG_UEBERARBEITEN, "bogen": m["bogen"]}}
    return {"bogen": m["bogen"], "nr": m["nr"], "titel": m["titel"], "thema": _thema(con, "M", m["bogen"]), "anzahl": len(zeilen),
            "stufen": stufen, "summe": fud.summe(zeilen), "frei": bool(m.get("frei")), "warum": _warum(con, pid, m["bogen"]),
            "fehler": m.get("gruende") if m.get("fehler") else None, "fassung": m.get("fassung"), "stand": stand, "knoepfe": knoepfe}


def fein(con, pid, fein_alt=None):
    if fein_alt is None:
        from . import projektweg, projektweg_seite
        fein_alt = projektweg_seite.fein(con, pid, projektweg.sicht(con, pid)["freigaben"])
    alle = fein_alt["meilensteine"] + fein_alt.get("ohne_plan", [])       # auch geplante, für die es noch keinen Plan gibt
    geplant = sorted((m for m in alle if m["status"] == "geplant"), key=lambda m: (m["nr"], m["bogen"]))
    return {"meilensteine": [_meilenstein(con, pid, m) for m in geplant]}


def umsetzung(con, pid):
    """Die laufenden Meilensteine ohne ihre Arbeitsgänge (die lädt arbeitsgaenge beim Aufklappen)."""
    u = fud.umsetzung(con, pid)
    for m in u["meilensteine"] + u["pflege"]:
        m["thema"] = m["thema"] if m["thema"]["th"] is not None else None
    return {**u, "weg": WEG_ARBEITSGAENGE}


def arbeitsgaenge(con, pid, bid):
    """{"bogen", "stufen"} – nur für einen laufenden Meilenstein dieses Projekts; sonst LookupError (404)."""
    b = con.execute("SELECT id FROM bogen WHERE id = ? AND projekt_id = ? AND status = 'aktiv'", (bid, pid)).fetchone()
    if not b:
        raise LookupError(bid)
    stufen, _ = _stufen(con, pid, fud._arbeitsgaenge(con, pid, bid))
    return {"bogen": bid, "stufen": stufen}
