"""Tokens-Daten: Wartezeit je Grund (A2236, TH168 „Messen“).

Je p-Paket die Wartezeit = „startklar bis läuft“ + „abgegeben bis gemergt“, aufgeteilt nach Grund, und die Summe je Projekt
und Zeitraum. Nur aus vorhandenen Ereignissen (B2907), nichts von Hand, nichts gespeichert, keine sichtbaren Texte:
- Zustände aus plan_ereignis „paket_zustand“ („alt → neu[: grund]“, älteste zuerst). Jede Zeitspanne gehört dem Zustand,
  der an ihrem Anfang erreicht wurde, bis zum nächsten Wechsel (der letzte bis `jetzt`).
- Phase „vor_start“: jede Spanne im Zustand startklar (bis läuft – oder zurück nach Entwurf).
- Phase „nach_abgabe“: ab „→ abgegeben“ bis „→ gemergt“ jede Spanne dazwischen (abgegeben, abnahme, merge_reihe, unklar,
  wartet_interaktiv). Geht das Paket zurück nach läuft, startklar, Entwurf oder zurückgestellt, endet die Phase – die
  Nacharbeit ist keine Wartezeit; die nächste Abgabe beginnt sie neu.
- Grund: liegt in der Spanne ein Wartegrund (Tabelle `wartegrund`, Sorte nach wartegrund.sorte), zählt die Zeit für diese
  Sorte; überlappen sich mehrere, zählt sie einmal, für die erste in wartegrund.SORTEN. Zeit ohne Wartegrund: OHNE_GRUND.
  Daneben je Zustand (je_zustand). Beide Aufteilungen ergeben zusammen genau warten_s.
- Zeitraum [von, bis): nur der Teil der Spannen darin zählt (eine Spanne über die Grenze wird geteilt).
Alle Zeiten in ganzen Sekunden.
"""
import datetime

from . import db, wartegrund

VOR_START = "vor_start"
NACH_ABGABE = "nach_abgabe"
PHASEN = (VOR_START, NACH_ABGABE)
OHNE_GRUND = "ohne_grund"
GRUENDE = wartegrund.SORTEN + (OHNE_GRUND,)
ZUSTAND_VOR = "startklar"
ABGABE = "abgegeben"
ENDE_NACH = ("gemergt", "fertig")                                 # gemergt beendet die Wartezeit
ZURUECK = ("laeuft", "startklar", "entwurf", "zurueckgestellt", "abgebrochen", "blockiert")   # Phase „nach_abgabe“ endet


def _sek(x):
    """UTC-Text, datetime oder Sekunden → Sekunden seit 1970 (None bleibt None)."""
    if x is None:
        return None
    if isinstance(x, (int, float)):
        return int(x)
    if isinstance(x, datetime.datetime):
        if x.tzinfo is None:
            x = x.replace(tzinfo=datetime.timezone.utc)
        return int(x.timestamp())
    return db.utc_sek(x)


def _jetzt(jetzt) -> int:
    t = _sek(jetzt)
    return t if t is not None else int(datetime.datetime.now(datetime.timezone.utc).timestamp())


def _wechsel(text):
    """„alt → neu: grund“ → neu (None bei „–“)."""
    teil = (text or "").partition(": ")[0]
    neu = teil.partition(" → ")[2].strip()
    return None if neu in ("", "–") else neu


def spannen(wechsel, jetzt):
    """[(zeit_s, neu)] der Zustandswechsel (älteste zuerst) → [(phase, zustand, a, b)] der wartenden Spannen."""
    aus, phase_nach = [], False
    for i, (t, neu) in enumerate(wechsel):
        ende = wechsel[i + 1][0] if i + 1 < len(wechsel) else max(t, jetzt)
        if neu == ABGABE:
            phase_nach = True
        elif neu is None or neu in ENDE_NACH or neu in ZURUECK:
            phase_nach = False
        if phase_nach:
            phase = NACH_ABGABE
        elif neu == ZUSTAND_VOR:
            phase = VOR_START
        else:
            continue
        if ende > t:
            aus.append((phase, neu, t, ende))
    return aus


def _rang(sorte):
    return wartegrund.SORTEN.index(sorte) if sorte in wartegrund.SORTEN else len(wartegrund.SORTEN)


def _nach_grund(a, b, gruende):
    """Spanne [a, b) nach Wartegründen [(sorte, von, bis)] teilen: {grund: s}, Überlappungen einmal (Rang nach SORTEN)."""
    teile = [(max(a, v), min(b, z), s) for s, v, z in gruende if min(b, z) > max(a, v)]
    punkte = sorted({a, b, *(v for v, _, _ in teile), *(z for _, z, _ in teile)})
    aus = {}
    for x, y in zip(punkte, punkte[1:]):
        drin = [s for v, z, s in teile if v <= x and z >= y]
        g = min(drin, key=_rang) if drin else OHNE_GRUND
        aus[g] = aus.get(g, 0) + (y - x)
    return aus


def _leer():
    return {"warten_s": 0, "phasen": {p: 0 for p in PHASEN}, "je_grund": {}, "je_zustand": {}}


def _addieren(ziel, phase, zustand, je_grund):
    d = sum(je_grund.values())
    ziel["warten_s"] += d
    ziel["phasen"][phase] += d
    ziel["je_zustand"][zustand] = ziel["je_zustand"].get(zustand, 0) + d
    for g, s in je_grund.items():
        ziel["je_grund"][g] = ziel["je_grund"].get(g, 0) + s


def _rechnen(wechsel, gruende, jetzt, von=None, bis=None):
    erg = _leer()
    for phase, zustand, a, b in spannen(wechsel, jetzt):
        a, b = max(a, von) if von is not None else a, min(b, bis) if bis is not None else b
        if b > a:
            _addieren(erg, phase, zustand, _nach_grund(a, b, gruende))
    erg["offen"] = bool(wechsel) and wechsel[-1][1] not in ENDE_NACH and wechsel[-1][1] is not None
    return erg


def _ereignisse(con, pid, aid=None):
    """{aufgabe: [(zeit_s, neu)]} aus plan_ereignis „paket_zustand“."""
    sql, p = "SELECT aufgabe_id, zeit_utc, text FROM plan_ereignis WHERE projekt_id = ? AND art = 'paket_zustand'", [pid]
    if aid is not None:
        sql += " AND aufgabe_id = ?"
        p.append(aid)
    aus = {}
    for r in con.execute(sql + " AND aufgabe_id IS NOT NULL ORDER BY id", p):
        try:
            t = _sek(r["zeit_utc"])
        except (ValueError, TypeError):
            continue
        aus.setdefault(r["aufgabe_id"], []).append((t, _wechsel(r["text"])))
    return aus


def _wartegruende(con, pid, jetzt, aid=None):
    """{aufgabe: [(sorte, von_s, bis_s)]}; offene Gründe bis jetzt."""
    sql, p = "SELECT aufgabe_id, art, bezug, angelegt_utc, erledigt_utc FROM wartegrund WHERE projekt_id = ?", [pid]
    if aid is not None:
        sql += " AND aufgabe_id = ?"
        p.append(aid)
    aus = {}
    for r in con.execute(sql + " ORDER BY id", p):
        try:
            v = _sek(r["angelegt_utc"])
            z = _sek(r["erledigt_utc"]) if r["erledigt_utc"] else jetzt
        except (ValueError, TypeError):
            continue
        if v is not None and z is not None and z > v:
            aus.setdefault(r["aufgabe_id"], []).append((wartegrund.sorte(r["art"], r["bezug"]), v, z))
    return aus


def je_paket(con, pid, aid, jetzt=None, von=None, bis=None):
    """Wartezeit eines Pakets: {"aufgabe", "warten_s", "phasen": {vor_start, nach_abgabe}, "je_grund", "je_zustand", "offen"};
    None, wenn es zu der Aufgabe keine Zustandsereignisse gibt (kein p-Paket – keine Näherung)."""
    j = _jetzt(jetzt)
    w = _ereignisse(con, pid, aid).get(aid)
    if not w:
        return None
    erg = _rechnen(w, _wartegruende(con, pid, j, aid).get(aid, []), j, _sek(von), _sek(bis))
    return {"aufgabe": aid, **erg}


def projekt(con, pid, von=None, bis=None, jetzt=None):
    """Summe eines Projekts im Zeitraum [von, bis) (je offen = ohne Grenze): {"projekt", "von", "bis", "pakete",
    "warten_s", "phasen", "je_grund", "je_zustand", "je_paket": {aufgabe: warten_s}, "median_s"}. Pakete = die mit
    Wartezeit im Zeitraum."""
    j = _jetzt(jetzt)
    v, b = _sek(von), _sek(bis)
    if b is None:
        b = j
    gruende = _wartegruende(con, pid, j)
    summe, je = _leer(), {}
    for aid, w in sorted(_ereignisse(con, pid).items()):
        e = _rechnen(w, gruende.get(aid, []), j, v, b)
        if not e["warten_s"]:
            continue
        je[aid] = e["warten_s"]
        summe["warten_s"] += e["warten_s"]
        for p in PHASEN:
            summe["phasen"][p] += e["phasen"][p]
        for feld in ("je_grund", "je_zustand"):
            for k, s in e[feld].items():
                summe[feld][k] = summe[feld].get(k, 0) + s
    werte = sorted(je.values())
    n = len(werte)
    median = None if not n else (werte[n // 2] if n % 2 else (werte[n // 2 - 1] + werte[n // 2]) / 2)
    return {"projekt": pid, "von": v, "bis": b, "pakete": n, **summe, "je_paket": je, "median_s": median}


def alle_projekte(con, von=None, bis=None, jetzt=None):
    """{projekt_id: projekt(...)} für jedes Projekt der Datenbank."""
    return {r[0]: projekt(con, r[0], von, bis, jetzt) for r in con.execute("SELECT id FROM projekt ORDER BY id")}


def zeitraeume(con, pid, tage=7, anzahl=2, jetzt=None):
    """Die letzten `anzahl` Zeiträume zu je `tage` Tagen (neuester zuerst), je projekt(...)."""
    j = _jetzt(jetzt)
    schritt = int(tage * 86400)
    return [projekt(con, pid, j - schritt * (i + 1), j - schritt * i, j) for i in range(anzahl)]
