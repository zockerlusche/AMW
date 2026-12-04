"""Voller Klick-Test in der Nacht (A2360 Punkt 2, Marcel 01.12. 13:40, B2949).

Beim Bündel rechnet der Gesamtlauf die Klick-Tests nur für die geänderten Bereiche (amw.testlauf, AMW_KLICK_BASIS). Damit nichts
unbemerkt bricht, rechnet die AMW einmal je Nacht den ganzen Gesamtlauf auf main – mit allen Klick-Tests:
- Projekte: Auslieferung durch die AMW (buendel_ausliefern = an) mit Ordner der Arbeitsplätze (platz_wurzel).
- Zeit: ab NACHT (Ortszeit, Projekt-Einstellung klick_nacht HH:MM, „aus“ schaltet ab) bis MORGEN, höchstens einmal je Nacht.
  Bricht er ab (Lauf abgebrochen oder Faden weg ohne rc, z. B. Dienst neu bei einer Auslieferung), startet er vor MORGEN einmal
  neu auf dem dann aktuellen main (A2391); das Ereignis hält den ersten Versuch unter „vorher“.
- Ort: eigener Arbeitsbaum <platz_wurzel>/nachtlauf auf main (wie der Bündel-Arbeitsbaum, nie der Live-Ordner), über die
  Lauf-Schlange wie jeder Gesamtlauf (buendel.gesamtlauf_rechnen ohne Klick-Basis), in einem eigenen Faden – die Dienst-Runde wartet nie.
- Ergebnis: Ereignis klick_nacht {datum, sha, lauf, rc, rot: [{modul, zeile}], wackler}. Rote Module gehen ab MORGEN als EINE
  Meldung an den Lead – Module mit ihrer Fehlerzeile, als Fix-Paket zu planen. Grün: nur das Ereignis.
"""
import datetime
import json
import os
import re
import threading

from . import db, kern

ART = "klick_nacht"
NACHT, MORGEN = "02:00", "07:00"
LIEGEN_H = 3                                             # ein Nachtlauf ohne Ergebnis, älter als das und ohne Faden: Dienst starb dabei
_FADEN: dict = {"faden": None}
FEHLER = re.compile(r"^(?:FAIL|ERROR): (\w+) \((?:[\w.]*?\.)?(test_\w+)\.")


def _wahl(con, pid, schluessel):
    r = con.execute("SELECT einstellungen FROM projekt WHERE id = ?", (pid,)).fetchone()
    try:
        return json.loads((r[0] if r else None) or "{}").get(schluessel)
    except ValueError:
        return None


def an(con, pid):
    """Rechnet das Projekt nachts den vollen Klick-Test? (Auslieferung durch die AMW, platz_wurzel, nicht „aus“)"""
    return (str(_wahl(con, pid, "buendel_ausliefern") or "") == "an" and bool(str(_wahl(con, pid, "platz_wurzel") or "").strip())
            and str(_wahl(con, pid, "klick_nacht") or "").strip() != "aus")


def _nacht(jetzt):
    """Die Nacht, zu der `jetzt` gehört (Datum des Abends davor ab Mitternacht) – damit ein Lauf über Mitternacht einer bleibt."""
    return (jetzt - datetime.timedelta(hours=12)).strftime("%Y-%m-%d")


def _ereignisse(con, pid):
    aus = []
    for i, t, z in con.execute("SELECT id, text, zeit_utc FROM plan_ereignis WHERE projekt_id = ? AND art = ? ORDER BY id", (pid, ART)):
        try:
            aus.append(dict(json.loads(t or "{}"), id=i, zeit_utc=z))
        except ValueError:
            continue
    return aus


def titel(sha):
    return f"Klick-Test der Nacht (voll) main@{(sha or '')[:8]}"


def _lauf(con, pid, e):
    """Der Lauf eines Versuchs: aus dem Ereignis, sonst über seinen Titel (der Dienst starb, bevor rechnen() ihn eintrug)."""
    if e.get("lauf"):
        r = con.execute("SELECT id, status FROM lauf WHERE id = ?", (e["lauf"],)).fetchone()
        return (r[0], r[1]) if r else (e["lauf"], None)
    if not e.get("sha"):
        return None, None
    r = con.execute("SELECT id, status FROM lauf WHERE projekt_id = ? AND beschreibung = ? ORDER BY id DESC LIMIT 1",
                    (pid, titel(e["sha"]))).fetchone()
    return (r[0], r[1]) if r else (None, None)


def abgebrochen(con, pid, e):
    """A2391: Versuch ohne rc, weil der Lauf abgebrochen wurde oder der Faden weg ist (Dienst neu) – nicht: er rechnet noch, oder
    er scheiterte an etwas anderem (Arbeitsbaum, git, „fertig, bevor er rechnete“)."""
    if e.get("rc") is not None or e.get("gemeldet"):
        return False
    f = _FADEN["faden"]
    if f and f.is_alive() and f is not threading.current_thread():   # P1230: im Faden selbst zählt der eigene nicht
        return False
    fehler = e.get("fehler")
    return not fehler or str(fehler).startswith("abgebrochen") or _lauf(con, pid, e)[1] == "abgebrochen"


def _versuch(con, pid, jetzt):
    """Was ist jetzt dran? None: nichts · 0: der erste Versuch der Nacht · ein Ereignis: dessen zweiter Versuch (A2391: nach einem
    Abbruch einmal neu, höchstens zwei je Nacht)."""
    if not an(con, pid):
        return None
    uhr, start = jetzt.strftime("%H:%M"), str(_wahl(con, pid, "klick_nacht") or NACHT)
    if not (start <= uhr < MORGEN):
        return None
    nacht = [e for e in _ereignisse(con, pid) if e.get("datum") == _nacht(jetzt)]
    if not nacht:
        return 0
    e = nacht[-1]
    return e if len(nacht) == 1 and not e.get("vorher") and abgebrochen(con, pid, e) else None


def faellig(con, pid, jetzt=None):
    """Ist jetzt der Nachtlauf dran? (an, Uhrzeit zwischen NACHT und MORGEN, in dieser Nacht noch keiner – oder einer, der
    abbrach und noch keinen zweiten Versuch hatte)"""
    return _versuch(con, pid, jetzt or datetime.datetime.now().astimezone()) is not None


def rote_module(text):
    """Aus der Ausgabe des Gesamtlaufs: [{modul, zeile}] je rotem Modul (erste Fehlerzeile seines ersten Berichts)."""
    aus, zeilen = {}, (text or "").splitlines()
    noch_rot = None
    for z in zeilen:                                     # nach einer Wiederholung zählt, was dort noch rot ist
        if z.startswith("=== Wiederholung – noch rot:"):
            noch_rot = {m.strip() for m in z.split(":", 1)[1].split(",") if m.strip()}
    for i, z in enumerate(zeilen):
        m = FEHLER.match(z)
        if not m or m.group(2) in aus or (noch_rot is not None and m.group(2) not in noch_rot):
            continue
        rest = [x.strip() for x in zeilen[i + 1:i + 40] if x.strip() and not x.startswith(("-" * 20, "=" * 20, "Traceback", "  File"))]
        fehler = next((x for x in rest if re.match(r"^\w*(Error|Exception|Fehler)\b", x)), rest[0] if rest else "")
        aus[m.group(2)] = {"modul": m.group(2), "zeile": f"{m.group(1)}: {fehler}"[:240]}
    return list(aus.values())


def rechnen(con, pid, jetzt=None, warte=None):
    """Den Nachtlauf rechnen (blockiert bis zum Ende). Rückgabe: das Ereignis."""
    from . import buendel, laufdienst, testlauf
    jetzt = jetzt or datetime.datetime.now().astimezone()
    repo = kern.projekt_ordner(con, pid)
    wurzel = str(_wahl(con, pid, "platz_wurzel")).strip()
    ziel, daten = os.path.join(wurzel, "nachtlauf"), os.path.join(wurzel, "nachtlauf-daten")
    e = {"datum": _nacht(jetzt), "sha": None, "lauf": None, "rc": None, "rot": [], "wackler": [], "fehler": None, "gemeldet": False}
    alt = _versuch(con, pid, jetzt)
    if alt:                                              # A2391: zweiter Versuch im selben Ereignis, der erste bleibt unter „vorher“
        eid = alt["id"]
        e["vorher"] = [{"sha": alt.get("sha"), "lauf": _lauf(con, pid, alt)[0], "rc": alt.get("rc"), "fehler": alt.get("fehler")}]
        with db.schreiben(con):
            con.execute("UPDATE plan_ereignis SET text = ? WHERE id = ?", (json.dumps(e, ensure_ascii=False), eid))
    else:
        with db.schreiben(con):                          # gleich vormerken: höchstens zwei Versuche je Nacht
            eid = db.einfuegen(con, "plan_ereignis", projekt_id=pid, zeit_utc=db.jetzt(), von="AMW", art=ART,
                               text=json.dumps(e, ensure_ascii=False))
    try:
        os.makedirs(daten, exist_ok=True)
        buendel.baum_auf(repo, ziel, daten, "main")
        _, sha = buendel._git(ziel, daten, "rev-parse", "HEAD")
        e["sha"] = sha.strip()
        with db.schreiben(con):                          # A2391: mit sha findet ein Neustart den Lauf über seinen Titel
            con.execute("UPDATE plan_ereignis SET text = ? WHERE id = ?", (json.dumps(e, ensure_ascii=False), eid))
        rc, lid, grund = buendel.gesamtlauf_rechnen(con, pid, ziel, e["sha"], titel(e["sha"]), None, warte, klick_basis=None)
        e.update(rc=rc, lauf=lid, fehler=grund)
        if lid and rc not in (None, 0):
            l = con.execute("SELECT * FROM lauf WHERE id = ?", (lid,)).fetchone()
            try:
                with open(laufdienst.ergebnis_pfad(l), encoding="utf-8", errors="replace") as f:
                    text = f.read()
                e["rot"], e["wackler"] = rote_module(text), testlauf.wackler(text)
            except OSError as x:
                e["fehler"] = f"Ausgabe nicht lesbar: {x}"
    except Exception as x:                               # noqa: BLE001 – im Ereignis, der Lead sieht es morgens
        e["fehler"] = f"{type(x).__name__}: {x}"[:300]
    with db.schreiben(con):
        con.execute("UPDATE plan_ereignis SET text = ? WHERE id = ?", (json.dumps(e, ensure_ascii=False), eid))
    return e


def melden(con, pid, jetzt=None):
    """Ab MORGEN: rote Module (oder ein Fehler) des letzten Nachtlaufs als EINE Meldung an den Lead. Rückgabe: Kurztext oder None."""
    jetzt = jetzt or datetime.datetime.now().astimezone()
    if jetzt.strftime("%H:%M") < MORGEN:
        return None
    for e in reversed(_ereignisse(con, pid)):
        if e.get("gemeldet") or e.get("rc") is None and not e.get("fehler"):
            return None                                  # schon gemeldet oder rechnet noch
        if not e.get("rot") and not e.get("fehler"):
            return None                                  # grün: kein Wort
        lead = kern.lead(con, pid)
        if not lead:
            return None
        if e.get("rot"):
            kurz = f"Klick-Test der Nacht: {len(e['rot'])} Modul{'e' if len(e['rot']) != 1 else ''} rot – bitte als Fix-Paket planen"
            text = (f"Voller Klick-Test auf main@{(e.get('sha') or '')[:8]} (L{e.get('lauf')}): diese Module sind rot – auch bei der"
                    " Wiederholung im selben Lauf:\n" + "\n".join(f"- {r['modul']}: {r['zeile']}" for r in e["rot"])
                    + (f"\n\nWackelten (erst rot, dann grün): {', '.join(e['wackler'])}" if e.get("wackler") else "")
                    + f"\n\nAusgabe beim Lauf L{e.get('lauf')}.")
        else:
            kurz = "Klick-Test der Nacht lief nicht"
            text = f"{e['fehler']}" + (f" (L{e['lauf']})" if e.get("lauf") else "") + "".join(
                f"\nErster Versuch: {v.get('fehler') or 'abgebrochen'}" + (f" (L{v['lauf']})" if v.get("lauf") else "")
                for v in e.get("vorher") or [])
        with db.schreiben(con):
            kern._posten(con, pid, "AMW", lead, "meldung", kurz[:140], text)
            con.execute("UPDATE plan_ereignis SET text = ? WHERE id = ?",
                        (json.dumps(dict(_ohne(e), gemeldet=True), ensure_ascii=False), e["id"]))
        return kurz
    return None


def _ohne(e):
    return {k: v for k, v in e.items() if k not in ("id", "zeit_utc")}


def liegen_geblieben(con, pid, jetzt=None):
    """Starb der Dienst während eines Nachtlaufs, bliebe dessen Ereignis ohne rc und ohne Fehler – melden() schwiege für immer.
    Ein solches Ereignis, älter als LIEGEN_H Stunden und ohne laufenden Faden in diesem Prozess, bekommt den Fehler
    „abgebrochen (Dienst neu)“; dann meldet melden() „lief nicht“. Rückgabe: Zahl der gesetzten Ereignisse."""
    f = _FADEN["faden"]
    if f and f.is_alive():
        return 0
    jetzt = jetzt or datetime.datetime.now().astimezone()
    n = 0
    for e in _ereignisse(con, pid):
        if e.get("rc") is not None or e.get("fehler") or e.get("gemeldet"):
            continue
        try:
            alt = (jetzt - db.utc_lesen(e.get("zeit_utc"))).total_seconds() > LIEGEN_H * 3600
        except ValueError:
            alt = True
        if alt:
            with db.schreiben(con):
                con.execute("UPDATE plan_ereignis SET text = ? WHERE id = ?",
                            (json.dumps(dict(_ohne(e), fehler="abgebrochen (Dienst neu)"), ensure_ascii=False), e["id"]))
            n += 1
    return n


def runde(con, pfad=None, jetzt=None):
    """Vom Dienst je Aufsicht: fällige Nachtläufe in einem eigenen Faden starten, morgens melden. Rückgabe: Zeilen fürs Protokoll."""
    aus = []
    for (pid,) in con.execute("SELECT id FROM projekt").fetchall():
        try:
            liegen_geblieben(con, pid, jetzt)
            z = melden(con, pid, jetzt)
            if z:
                aus.append(z)
            if faellig(con, pid, jetzt) and pfad and im_hintergrund(pfad, pid, jetzt):
                aus.append(f"Klick-Test der Nacht gestartet (Projekt {pid})")
        except Exception as x:                           # noqa: BLE001 – ein Projekt hält die anderen nie auf
            aus.append(f"Klick-Test der Nacht, Projekt {pid}: {type(x).__name__}: {x}")
    return aus


def im_hintergrund(pfad, pid, jetzt=None):
    """rechnen() in einem eigenen Faden mit eigener Verbindung; höchstens einer zur Zeit. Rückgabe: True, wenn gestartet."""
    f = _FADEN["faden"]
    if f and f.is_alive():
        return False

    def lauf():
        import logging
        c = db.verbinde(pfad)
        try:
            e = rechnen(c, pid, jetzt)
            logging.getLogger("amw.dienst").info("Klick-Test der Nacht: rc %s, rot %s", e.get("rc"), len(e.get("rot") or []))
        except Exception as x:                           # noqa: BLE001 – der Faden meldet, er bricht nichts ab
            logging.getLogger("amw.dienst").warning("Klick-Test der Nacht: %s: %s", type(x).__name__, x)
        finally:
            c.close()
    _FADEN["faden"] = threading.Thread(target=lauf, name="nachtlauf", daemon=True)
    _FADEN["faden"].start()
    return True
