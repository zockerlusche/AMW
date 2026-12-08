"""A2229 (D2179, B2907): Worauf wartet die AMW – jeder aktuelle Wartegrund des Disponenten mit „seit“ und, falls bekannt, „bis“.

daten(con, pid, jetzt=None, lage=None) → {"aktiv": bool, "gruende": [Grund …]}. Nur lesend, nur Werte, keine sichtbaren Texte
(die baut die Seite des Leitstands v4). aktiv: das Projekt hat Arbeitsplätze (ohne Plätze startet der Disponent nichts, Regel 10).

Ein Grund: {"art", "seit", "bis", "bezug", "aid"} – seit/bis UTC-ISO („…Z“) oder None (nicht bekannt); bezug: worauf genau (A12,
eine Version, der Schalter-Wert …) oder None; aid: das wartende Paket – None, wenn der Grund für alle Starts gilt.

Arten (die AMW leitet jede selbst ab, nichts wird von Hand gepflegt):
- pause: „Pause für alles“ (pause.an). seit: pause_an, bis: das gesetzte Ende. Ein abgelaufenes Ende zählt nicht mehr.
- fehlserie: Wächter-Pause ohne „Pause für alles“ (zweimal hintereinander unklar/abgebrochen, Regel 9). seit/bis aus dem Wächter.
- wartung: Wartungsmodus (Regel 7, eine Auslieferung). seit aus dem Wächter, bis unbekannt.
- wochenlimit: ein Wochenlimit-Halt ist gesetzt, oder die letzte (nicht überholte) Messung liegt an der Grenze limit_halt (Regel 8).
  seit: der älteste offene Halt, sonst der älteste aktuelle Protokolleintrag Regel 8, sonst die Messung. bis: der Reset der Woche.
- headless_gesperrt: seit A2419 (B2985) nicht mehr gemeldet – der Projekt-Schalter sperrt nichts (Regel 12 entfällt); die Art
  bleibt nur für ältere Anzeigen in GLOBAL.
- version: neue Claude-Code-Version noch nicht geprüft (Regel 11); bezug: die Version. seit: die erste Probe, sonst Protokoll.
- platz: alle Plätze belegt, und es gibt startklare Pakete (Regel 4). seit: das jüngste Belegen eines der laufenden Pakete.
- wartet_paket (je Paket): ein Vorgänger („nach A…“) ist nicht fertig, ein Paket, mit dem es nie gleichzeitig laufen soll oder das
  dieselbe Ressource nennt, arbeitet (Regel 16), oder ein noch nicht ausgeliefertes Paket hat überschneidende Bereiche (Regel 2);
  bezug: das andere Paket. seit: seit beides gilt – das Paket startklar und der Vorgänger eingetragen bzw. das andere belegend.
- konzeptaenderung (je Paket): angehalten bis zum Ja zu einer Konzeptänderung (Regel 15); bezug: der Wartegrund. seit: sein Anlegen.
- lead_entscheid (je Paket, A2671): ein p-Paket liegt beim Lead (wartet_interaktiv, abgebrochen, blockiert); bezug: der Grund des
  Zustandswechsels (z. B. „E1 C/technik“). seit: der Zustandswechsel.

Reihenfolge: die Gründe für alle zuerst (wie oben), dann je Paket nach Nummer.
"""
import datetime
import json
import re

from . import db

GLOBAL = ("pause", "fehlserie", "wartung", "wochenlimit", "headless_gesperrt", "version", "platz")
JE_PAKET = ("wartet_paket", "konzeptaenderung", "lead_entscheid")
ARTEN = GLOBAL + JE_PAKET


def _iso(x):
    """UTC-ISO „YYYY-MM-DDTHH:MM:SSZ“ aus datetime oder Text, sonst None."""
    if x is None or x == "":
        return None
    if isinstance(x, datetime.datetime):
        t = x if x.tzinfo else x.replace(tzinfo=datetime.timezone.utc)
        return t.astimezone(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    try:
        t = datetime.datetime.fromisoformat(str(x).strip().replace(" ", "T").replace("Z", "+00:00"))
    except ValueError:
        return None
    return _iso(t)


def _spaetestes(*werte):
    w = [v for v in (_iso(x) for x in werte) if v]
    return max(w) if w else None


def _fruehestes(werte):
    w = [v for v in (_iso(x) for x in werte) if v]
    return min(w) if w else None


def _grund(art, seit, bis=None, bezug=None, aid=None):
    return {"art": art, "seit": _iso(seit), "bis": _iso(bis), "bezug": bezug, "aid": aid}


def _startklar(con, pid):
    """Startklare p-Pakete: [{"id", "zustand_utc"}] nach Nummer."""
    return [dict(r) for r in con.execute(
        "SELECT a.id, k.zustand_utc FROM paket k JOIN aufgabe a ON a.id = k.aufgabe_id WHERE a.projekt_id = ? AND k.art = 'p'"
        " AND k.zustand = 'startklar' ORDER BY a.id", (pid,)).fetchall()]


def _ids(aids):
    return json.dumps([int(a) for a in aids])


def _protokoll_regel(con, pid, aids):
    """{Regel: [zeit_utc …]} aus dem jeweils letzten Wächter-Eintrag je Paket – nur Pakete, deren letzter Eintrag „nicht gestartet“ ist.
    A2235: eine Abfrage für alle Pakete (vorher eine je Paket)."""
    aus = {}
    if not aids:
        return aus
    for r in con.execute(
            "SELECT zeit_utc, text FROM (SELECT e.zeit_utc, e.text, row_number() OVER (PARTITION BY e.aufgabe_id ORDER BY e.id DESC) AS n"
            " FROM plan_ereignis e WHERE e.aufgabe_id IN (SELECT value FROM json_each(?)) AND e.art = 'waechter' AND e.projekt_id = ?)"
            " WHERE n = 1", (_ids(aids), pid)):
        m = re.search(r"nicht gestartet, Regel (\d+)", r["text"] or "")
        if m:
            aus.setdefault(int(m.group(1)), []).append(r["zeit_utc"])
    return aus


def _lage(con):
    try:
        from . import tokenprognose
        return tokenprognose.lage_gemerkt(con) or {}
    except Exception:                                   # noqa: BLE001 – ohne Messung kein Grund aus ihr
        return {}


def _pause(con, pid, jetzt):
    from . import pause
    p = pause._letzte(con, pid)
    if not p or (p.get("bis") and _iso(p["bis"]) <= jetzt):
        return None
    return _grund("pause", p.get("seit"), p.get("bis"))


def _waechter(con, pid, jetzt, hat_pause):
    from . import waechter
    z = waechter.zustand()
    aus = []
    fp = z.get("pause") or None
    if fp and not hat_pause:
        aus.append(_grund("fehlserie", fp.get("seit"), fp.get("bis")))
    wa = z.get("wartung") or None
    if wa:
        aus.append(_grund("wartung", wa.get("seit")))
    return aus


def _wochenlimit(con, pid, jetzt, lage, protokoll):
    from . import limithalt
    halte = limithalt.aktive(con, pid)
    wert = lage.get("wert")
    ueberholt = limithalt.ueberholt(lage, jetzt)
    grenze = limithalt.schwelle(con, pid)
    an_grenze = wert is not None and not ueberholt and grenze is not None and wert >= grenze
    if not halte and not an_grenze:
        return None
    seit = (_fruehestes(h["seit_utc"] for h in halte) or _fruehestes(protokoll.get(8, [])) or _iso(lage.get("gemessen_utc")))
    bis = lage.get("reset_utc")
    if bis is None and lage.get("letzter_reset_utc"):
        letzter = limithalt._zeit(lage["letzter_reset_utc"])
        if letzter is not None:
            bis = letzter + datetime.timedelta(days=7)
    if bis is not None and _iso(bis) <= jetzt:
        bis = None                                      # schon vorbei: wann es weitergeht, ist nicht bekannt
    return _grund("wochenlimit", seit, bis)


def _version(con, protokoll):
    from . import versionsprobe
    try:
        v = versionsprobe.sperre(con)
    except Exception:                                   # noqa: BLE001 – Version nicht ermittelbar: kein Grund
        return None
    if not v:
        return None
    probe = [e.get("zeit_utc") for e in versionsprobe.proben(con, v)]
    return _grund("version", _fruehestes(probe) or _fruehestes(protokoll.get(11, [])), bezug=v)


def _platz(con, pid, plaetze, startklar):
    from . import waechter
    if not startklar:
        return None
    lauf = waechter.laufende(con, pid)
    if len(lauf) < plaetze:
        return None
    ids = [x["id"] for x in lauf]
    zeiten = [r[0] for r in con.execute(f"SELECT zustand_utc FROM paket WHERE aufgabe_id IN ({','.join('?' * len(ids))})", ids)] if ids else []
    return _grund("platz", _spaetestes(*zeiten), bezug=",".join(f"A{i}" for i in ids) or None)


def _je_paket_alle(con, pid, startklar):
    """Gründe aller startklaren Pakete: Vorgänger, Nebenläufer, überschneidende Bereiche, Konzeptänderung – nach Paketnummer.
    A2235: gemeinsame Abfragen für alle Pakete (vorher mehrere je Paket – 39 → 603 Abfragen bei 20 → 400 Paketen). Die Regeln sind
    dieselben wie arbeitspaket.nebenlaeufer (A2153) und waechter._ueberschneiden (A2105)."""
    from . import arbeitspaket, delta_halt, waechter
    if not startklar:
        return []
    ids = _ids(p["id"] for p in startklar)
    vor, monitor, eigen = {}, {}, {}
    for r in con.execute(
            "SELECT d.nach, v.id, d.geaendert_utc FROM abhaengigkeit d JOIN aufgabe v ON v.id = d.vor LEFT JOIN paket pv ON pv.aufgabe_id = v.id"
            " WHERE d.nach IN (SELECT value FROM json_each(?)) AND d.extern IS NULL"
            " AND NOT (v.status IN ('fertig', 'verworfen') OR coalesce(pv.zustand, '') IN ('gemergt', 'fertig')) ORDER BY d.nach, v.id", (ids,)):
        vor.setdefault(r["nach"], []).append(r)
    for r in con.execute("SELECT aufgabe_id, bezug, angelegt_utc FROM wartegrund WHERE aufgabe_id IN (SELECT value FROM json_each(?))"
                         " AND erledigt_utc IS NULL AND art = 'monitor' ORDER BY id", (ids,)):
        monitor.setdefault(r["aufgabe_id"], []).append(r)
    for r in con.execute("SELECT a.id, a.dateibereich, k.nie_gleichzeitig, k.gleiche_ressource FROM aufgabe a LEFT JOIN paket k"
                         " ON k.aufgabe_id = a.id WHERE a.id IN (SELECT value FROM json_each(?))", (ids,)):
        eigen[r["id"]] = r
    arbeiten = con.execute("SELECT a.id, k.nie_gleichzeitig, k.gleiche_ressource FROM aufgabe a LEFT JOIN paket k ON k.aufgabe_id = a.id"
                           " WHERE a.projekt_id = ? AND (CASE WHEN k.art = 'p' THEN k.zustand IN (?, ?, ?) ELSE a.status = 'laeuft' END)"
                           " ORDER BY a.id", (pid, *arbeitspaket.ARBEITET_P)).fetchall()
    offen = waechter.offene_bereiche(con, pid)
    seit_von = dict(con.execute("SELECT k.aufgabe_id, k.zustand_utc FROM paket k JOIN aufgabe a ON a.id = k.aufgabe_id WHERE a.projekt_id = ?",
                                (pid,)).fetchall())
    aus = []
    for p in startklar:
        aid, ab = p["id"], p["zustand_utc"]
        e = eigen.get(aid)
        gruende = [_grund("wartet_paket", _spaetestes(ab, r["geaendert_utc"]), bezug=f"A{r['id']}", aid=aid) for r in vor.get(aid, [])]
        for r in monitor.get(aid, []):
            if delta_halt.ist("monitor", r["bezug"]):
                gruende.append(_grund("konzeptaenderung", _spaetestes(ab, r["angelegt_utc"]), bezug=r["bezug"], aid=aid))
                break
        andere = []
        n = _nebenlaeufer(aid, e, arbeiten)
        if n:
            andere.append(n)
        bereich = waechter.bereiche(e["dateibereich"] if e else None)
        for x in offen:
            if x["id"] != aid and x["id"] not in andere and waechter._ueberschneiden(bereich, x["bereiche"]):
                andere.append(x["id"])
        vorhanden = {g["bezug"] for g in gruende}
        for o in andere:
            if f"A{o}" not in vorhanden:
                gruende.append(_grund("wartet_paket", _spaetestes(ab, seit_von.get(o)), bezug=f"A{o}", aid=aid))
        aus += gruende
    return aus


def _liste(text):
    try:
        x = json.loads(text or "[]")
    except ValueError:
        return []
    return x if isinstance(x, list) else []


def _nebenlaeufer(aid, eigen, arbeiten):
    """Wie arbeitspaket.nebenlaeufer, auf schon gelesenen Zeilen: die Nummer des ersten arbeitenden Pakets, das nie gleichzeitig mit
    `aid` laufen soll (in einer der beiden Listen) oder dieselbe Ressource nennt – sonst None."""
    nie = _liste(eigen["nie_gleichzeitig"]) if eigen else []
    res = ((eigen["gleiche_ressource"] if eigen else None) or "").strip().casefold()
    for r in arbeiten:
        if r["id"] == aid:
            continue
        if r["id"] in nie or aid in _liste(r["nie_gleichzeitig"]):
            return r["id"]
        if res and (r["gleiche_ressource"] or "").strip().casefold() == res:
            return r["id"]
    return None


def daten(con, pid, jetzt=None, lage=None) -> dict:
    """Alle aktuellen Wartegründe des Disponenten im Projekt. jetzt: datetime/ISO (Tests), lage: Messung des Kontos (Tests)."""
    from . import platz
    jetzt = _iso(jetzt) or db.jetzt()
    lage = dict(_lage(con) if lage is None else lage)
    plaetze = len(platz.plaetze(con, pid))
    startklar = _startklar(con, pid)
    protokoll = _protokoll_regel(con, pid, [p["id"] for p in startklar])
    gruende = []
    p = _pause(con, pid, jetzt)
    if p:
        gruende.append(p)
    gruende += _waechter(con, pid, jetzt, hat_pause=p is not None)
    if w := _wochenlimit(con, pid, jetzt, lage, protokoll):
        gruende.append(w)
    # A2419 (B2985): kein Wartegrund „headless_gesperrt“ mehr – der Projekt-Schalter sperrt keine p-Starts.
    if v := _version(con, protokoll):
        gruende.append(v)
    if plaetze and (pl := _platz(con, pid, plaetze, startklar)):
        gruende.append(pl)
    gruende += _je_paket_alle(con, pid, startklar)
    from . import stillstand                            # A2671: Entscheidung beim Lead – sichtbar, mit seit
    gruende += [_grund("lead_entscheid", p["seit"], bezug=p["grund"], aid=p["id"]) for p in stillstand.beim_lead(con, pid)]
    return {"aktiv": plaetze > 0, "gruende": gruende}
