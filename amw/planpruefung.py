"""Plan-Prüfung vor Marcel (A2263, TH178 S1, TH164 Fassung 8–10): ein Fein- oder Grobplan-Entwurf, der unnötig verkettet ist,
Fenster-Pakete ohne Grund hat oder Kleinprobe/Vorführung als eigene Pakete plant, kommt nicht in „Für dich“.

pruefen(con, pid, entwurf) → Liste von Befunden {"regel", "paket", "text"}; ein Befund heißt: der Plan fällt durch.
anteil(con, pid, entwurf) → Anteil Headless nach geplanter Agentenzeit je Meilenstein – Information für die Summe, kein Befund:
unter 50 % mit Gründen entscheidet Marcel bei der Freigabe (Fassung 8/9).

Regeln:
  fenster_ohne_grund  ein agent-Paket ohne interaktiv_grund (Fassung 9: die Prüfung weist es zurück)
  kette               eine Kette aus "nach" mit mehr als KETTE_MAX Gliedern, in der zwei aufeinanderfolgende Glieder keine
                      gemeinsame Datei haben – ein Glied, das das Ergebnis des anderen braucht, teilt fast immer eine Datei
  kleinprobe          ein eigenes Kleinprobe- oder Vorführungs-Paket (Fassung 10: Haltepunkte im Bau-Paket, keine Pakete)
  bereich             (A2965) ein Bereich gegen den Projektordner: sein Ordner fehlt → Befund; eine neue Datei in einem vorhandenen
                      Ordner nur, wenn der Auftrag sie ausdrücklich als neu nennt – sonst Befund mit den ähnlichsten vorhandenen
                      Dateien im Ordner (gleicher Wortstamm). Ohne eingetragenen Projektordner entfällt die Regel.
Regel 3 aus TH164 (Prognose gegen die Summe der Paketdauern) entfällt (Lead #37172 → A): die Prognose rechnet in Kalendertagen,
die Paketdauern in Agentenstunden – ein Vergleich wäre geraten. Unnötiges Warten fängt die Regel kette ab; die längste Kette
steht als Information in der Summe (anteil_text).

Agentenzeit je Paket: Mitte der gemessenen Spanne P50–P85 seiner Zelle (Art-Gruppe × Größe, Modell/Effort des Pakets) ab
eignung.MIN_N Messungen, sonst die Dauer der Reihenfolge (gemessen, sonst Vorgabe je Größe).
"""
import os
import re

KETTE_MAX = 3
P_ZIEL = 0.5
KLEINPROBE = re.compile(r"^\W*(kleinprobe|vorf(?:ü|ue)hrung|vorf(?:ü|ue)hren)\b", re.IGNORECASE)   # das Paket IST eine – nicht „… mit Kleinprobe“
NEU = re.compile(r"\bneu(?:e[mnrs]?)?\b", re.IGNORECASE)    # „neues Modul“, „neue Datei“, „neu anlegen“
NEU_ABSTAND = 60                                         # Zeichen zwischen „neu…“ und der Nennung der Datei im Auftrag
STAMM_MIN = 4                                            # gleicher Wortstamm: gemeinsamer Anfang ab so vielen Buchstaben
AEHNLICH_MAX = 3
WILDCARD = re.compile(r"[*?\[]")


def _ordner(con, pid):
    """Projektordner aus den Einstellungen der AMW (kern.arbeitsorte); None: nicht eingetragen oder nicht vorhanden."""
    if con is None:
        return None
    from . import kern
    try:
        o = kern.arbeitsorte(con, pid)[0]
    except Exception:                                    # noqa: BLE001 – ohne Projektordner keine Bereichsprüfung
        return None
    return o if o and os.path.isdir(o) else None


def _woerter(name):
    """Wörter eines Dateinamens ohne Endung (klein, ohne führendes test_) – für den Wortstamm."""
    stamm = os.path.splitext(name)[0].lower()
    stamm = re.sub(r"^test_", "", stamm)
    return [w for w in re.split(r"[_\-.\s]+", stamm) if w]


def _stamm_gleich(a, b):
    """Länge des längsten gemeinsamen Anfangs zweier Wörter."""
    n = 0
    for x, y in zip(a, b):
        if x != y:
            break
        n += 1
    return n


def aehnliche(verzeichnis, name):
    """Die ähnlichsten vorhandenen Dateien im Ordner: gleicher Wortstamm (gemeinsamer Anfang ab STAMM_MIN Buchstaben), beste zuerst."""
    try:
        dateien = [d for d in os.listdir(verzeichnis) if os.path.isfile(os.path.join(verzeichnis, d))]
    except OSError:
        return []
    gesucht = _woerter(name)
    wertung = []
    for d in dateien:
        if d.lower() == name.lower():
            continue
        best = max((_stamm_gleich(a, b) for a in gesucht for b in _woerter(d)), default=0)
        if best >= STAMM_MIN:
            wertung.append((-best, d))
    return [d for _, d in sorted(wertung)[:AEHNLICH_MAX]]


def _als_neu_genannt(auftrag, eintrag):
    """Nennt der Auftrag die Datei ausdrücklich als neu? Pfad oder Dateiname im Auftrag, „neu…“ höchstens NEU_ABSTAND Zeichen davor
    oder danach."""
    text = (auftrag or "").replace("\\", "/")
    for nennung in {eintrag, eintrag.rsplit("/", 1)[-1]}:
        for m in re.finditer(r"(?<![\w/.])" + re.escape(nennung) + r"(?![\w])", text, re.IGNORECASE):
            umfeld = text[max(0, m.start() - NEU_ABSTAND):m.end() + NEU_ABSTAND]
            if NEU.search(umfeld):
                return True
    return False


def bereich_befunde(p, ordner):
    """Befunde der Regel bereich für ein Paket gegen den Projektordner (A2965)."""
    aus = []
    for roh in _bereiche(p):
        eintrag = re.sub(r"^(\./)+", "", roh.replace("\\", "/").strip()).rstrip("/")
        if not eintrag or os.path.isabs(eintrag) or eintrag.startswith("../"):
            continue
        teile = eintrag.split("/")
        muster = next((i for i, t in enumerate(teile) if WILDCARD.search(t)), None)
        if muster is not None:                           # Muster (amw/web/*, tests/test_*.py): nur der Ordner davor muss es geben
            vorn = "/".join(teile[:muster])
            if vorn and not os.path.isdir(os.path.join(ordner, vorn)):
                aus.append(_ordner_fehlt(p, eintrag, vorn))
            continue
        if os.path.exists(os.path.join(ordner, eintrag)):
            continue
        vorn, name = "/".join(teile[:-1]), teile[-1]
        if vorn and not os.path.isdir(os.path.join(ordner, vorn)):
            aus.append(_ordner_fehlt(p, eintrag, vorn))
            continue
        if _als_neu_genannt(p.get("auftrag"), eintrag):
            continue
        aehnlich = aehnliche(os.path.join(ordner, vorn) if vorn else ordner, name)
        vorschlag = (" – ähnliche vorhandene Dateien: " + ", ".join(f"{vorn}/{d}" if vorn else d for d in aehnlich)) if aehnlich else ""
        aus.append({"regel": "bereich", "paket": p["schluessel"],
                    "text": f"{p['schluessel']} „{p['titel']}“: Bereich {eintrag} gibt es nicht{vorschlag}. Trage die vorhandene Datei ein,"
                            " in der der Code liegt, oder nenne die Datei im Auftrag ausdrücklich als neues Modul"})
    return aus


def _ordner_fehlt(p, eintrag, vorn):
    return {"regel": "bereich", "paket": p["schluessel"],
            "text": f"{p['schluessel']} „{p['titel']}“: Bereich {eintrag} – den Ordner {vorn} gibt es im Projekt nicht. Trage die"
                    " vorhandenen Dateien ein, in denen der Code liegt"}


def _bereiche(p):
    from . import waechter
    return waechter.bereiche((p.get("bereiche") or "").replace(";", ","))


def _gemeinsam(a, b):
    from . import waechter
    x, y = _bereiche(a), _bereiche(b)
    return bool(x and y and waechter._ueberschneiden(x, y))


def agentenzeit_h(p, tab=None, gemessen=None):
    """Geplante Agentenzeit eines Entwurf-Pakets in Stunden (Mitte der Spanne, sonst Dauer der Reihenfolge)."""
    from . import eignung, empfehlung, reihenfolge
    zelle = (empfehlung.GRUPPE.get(p.get("art")), p.get("groesse")) if p.get("art") and p.get("groesse") else None
    if zelle and tab and p.get("modell") and p.get("effort"):
        w = tab.get(zelle, {}).get(f"{eignung.kurz(p['modell'])}/{p['effort']}")
        if w and w["n"] >= eignung.MIN_N and w.get("dauer_median_s"):
            p85 = w.get("dauer_p85_s") or w["dauer_median_s"]
            return round((w["dauer_median_s"] + p85) / 2 / 3600, 2)
    return reihenfolge.dauer({"art": p.get("art"), "groesse": p.get("groesse"), "schaetzung_h": None}, gemessen or {})[0]


def _messwerte(con, pid):
    from . import eignung, reihenfolge
    if con is None:
        return None, {}
    try:
        tab = eignung.tabelle(con, pid)
    except Exception:                                    # noqa: BLE001 – ohne Messung gilt die Vorgabe je Größe
        tab = None
    return tab, reihenfolge._gemessen(con, pid)


def anteil(con, pid, entwurf, messwerte=None):
    """{meilenstein: {"p_h", "gesamt_h", "anteil", "gruende": [(schluessel, titel, grund)]}} nach geplanter Agentenzeit."""
    tab, gem = messwerte or _messwerte(con, pid)
    aus = {}
    for p in (entwurf or {}).get("pakete") or []:
        m = aus.setdefault(p.get("meilenstein") or "–", {"p_h": 0.0, "gesamt_h": 0.0, "gruende": []})
        h = agentenzeit_h(p, tab, gem)
        m["gesamt_h"] += h
        if p.get("ausfuehrung") == "p":
            m["p_h"] += h
        elif p.get("interaktiv_grund"):
            m["gruende"].append((p.get("schluessel"), p.get("titel"), p["interaktiv_grund"]))
    for m in aus.values():
        m["p_h"], m["gesamt_h"] = round(m["p_h"], 2), round(m["gesamt_h"], 2)
        m["anteil"] = round(m["p_h"] / m["gesamt_h"], 3) if m["gesamt_h"] else 1.0
    return aus


def anteil_text(con, pid, entwurf, messwerte=None):
    """Zeilen für die Summe, die Marcel bei der Freigabe sieht (Fassung 8 (4)): Anteil Headless und die Gründe der Fenster-Pakete."""
    zeilen = []
    for name, m in sorted(anteil(con, pid, entwurf, messwerte).items()):
        unter = " – unter 50 %, du entscheidest mit der Freigabe" if m["anteil"] < P_ZIEL else ""
        zeilen.append(f"{name}: Headless {m['anteil']:.0%} der geplanten Agentenzeit ({m['p_h']:g} von {m['gesamt_h']:g} h){unter}")
        zeilen += [f"  {s} „{t}“ im Fenster: {g}" for s, t, g in m["gruende"]]
    lang = max(ketten((entwurf or {}).get("pakete") or []), key=len, default=[])
    if len(lang) > 1:                                    # Information: die längste Kette aus "nach" – sie bestimmt das Warten
        zeilen.append(f"Längste Kette: {' → '.join(lang)} ({len(lang)} Pakete nacheinander)")
    return zeilen


def ketten(pakete):
    """Alle längsten Wege über "nach" innerhalb des Entwurfs (Liste von Schlüsseln, Vorgänger zuerst)."""
    namen = {p["schluessel"]: p for p in pakete}
    vor = {s: [v for v in (p.get("nach") or []) if v in namen] for s, p in namen.items()}
    nachfolger = {s: [t for t, vs in vor.items() if s in vs] for s in namen}
    memo = {}

    def weg(s, besucht=()):
        if s in memo:
            return memo[s]
        if s in besucht:                                  # Kreise meldet planer.pruefen
            return [s]
        best = max((weg(t, besucht + (s,)) for t in nachfolger[s]), key=len, default=[])
        memo[s] = [s] + best
        return memo[s]
    return [weg(s) for s in namen if not vor[s]]


def pruefen(con, pid, entwurf, ordner=None):
    """Befunde des Entwurfs; leer = der Plan besteht. con/pid: der Projektordner für die Regel bereich (ordner setzt ihn direkt)."""
    pakete = (entwurf or {}).get("pakete") or []
    befunde = []
    ordner = ordner or _ordner(con, pid)
    for p in pakete:
        if ordner:
            befunde += bereich_befunde(p, ordner)
        if p.get("ausfuehrung") != "p" and not (p.get("interaktiv_grund") or "").strip():
            befunde.append({"regel": "fenster_ohne_grund", "paket": p["schluessel"],
                            "text": f"{p['schluessel']} „{p['titel']}“ läuft im Fenster ohne Grund – nenne den Grund (Oberfläche,"
                                    " Bildschirm- oder Fenster-Lauf, Konzepttext, Vorführung, gesperrter Bereich) oder plane es als p"})
        if KLEINPROBE.search(p.get("titel") or ""):
            befunde.append({"regel": "kleinprobe", "paket": p["schluessel"],
                            "text": f"{p['schluessel']} „{p['titel']}“ ist ein eigenes Kleinprobe- oder Vorführungs-Paket – das ist ein"
                                    " Haltepunkt im Bau-Paket, kein eigenes Paket (Regel 5)"})
    namen = {p["schluessel"]: p for p in pakete}
    gemeldet = set()
    for k in ketten(pakete):
        if len(k) <= KETTE_MAX:
            continue
        lose = [(a, b) for a, b in zip(k, k[1:]) if not _gemeinsam(namen[a], namen[b])]
        for a, b in lose:
            if (a, b) in gemeldet:
                continue
            gemeldet.add((a, b))
            befunde.append({"regel": "kette", "paket": b,
                            "text": f"Kette {' → '.join(k)} ({len(k)} Glieder): {b} wartet auf {a}, ohne eine gemeinsame Datei – braucht {b}"
                                    f" das Ergebnis von {a} nicht, laufen sie parallel (nach streichen)"})
    return befunde


def hinweis(befunde):
    """Text für den Rücklauf an den Planer (wie bogen feinplanen --hinweis)."""
    return "Plan-Prüfung: der Entwurf fällt durch – bitte so neu schneiden:\n" + "\n".join(f"- {b['text']}" for b in befunde)


def regeln(befunde):
    """Kurzform für das Ereignis (welche Regeln, an welchen Paketen)."""
    return [{"regel": b["regel"], "paket": b["paket"]} for b in befunde]


def durchgefallen(con, pid, bid):
    """Ist der jüngste Feinplan-Entwurf dieses Meilensteins durch die Plan-Prüfung gefallen? Dann steht er nicht in „Für dich“."""
    from . import feinplanung
    ev = [e for e in feinplanung._ereignisse(con, pid, feinplanung.ENTWURF) if bid in (e.get("boegen") or [])]
    return bool(ev and ev[-1].get("durchgefallen"))
