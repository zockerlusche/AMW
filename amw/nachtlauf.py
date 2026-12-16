"""Voller Klick-Test in der Nacht (A2360 Punkt 2, Marcel 01.12. 13:40, B2949).

Beim Bündel rechnet der Gesamtlauf die Klick-Tests nur für die geänderten Bereiche (amw.testlauf, AMW_KLICK_BASIS). Damit nichts
unbemerkt bricht, rechnet die AMW einmal je Nacht den ganzen Gesamtlauf auf main – mit allen Klick-Tests:
- Projekte: Auslieferung durch die AMW (buendel_ausliefern = an) mit Ordner der Arbeitsplätze (platz_wurzel).
- Zeit: ab NACHT (Ortszeit, Projekt-Einstellung klick_nacht HH:MM, „aus“ schaltet ab) bis MORGEN, höchstens einmal je Nacht.
  Bricht er ab (Lauf abgebrochen oder Faden weg ohne rc), startet er vor MORGEN einmal neu auf dem dann aktuellen main (A2391);
  das Ereignis hält die früheren Versuche unter „vorher“. A3014: stirbt ein Versuch nur am Neustart des Dienstes (Auslieferung),
  zählt er nicht – die nächste Runde setzt ihn bis ENDE neu an (neustart()).
- Ort: eigener Arbeitsbaum <platz_wurzel>/nachtlauf auf main (wie der Bündel-Arbeitsbaum, nie der Live-Ordner), über die
  Lauf-Schlange wie jeder Gesamtlauf (buendel.gesamtlauf_rechnen ohne Klick-Basis), in einem eigenen Faden – die Dienst-Runde wartet nie.
- Ergebnis: Ereignis klick_nacht {datum, sha, lauf, rc, rot: [{modul, zeile}], wackler}. Rote Module gehen ab MORGEN als EINE
  Meldung an den Lead – Module mit ihrer Fehlerzeile, als Fix-Paket zu planen. Grün: nur das Ereignis.
- A2468 (B3010, D3038 Zeile 19): nur noch in Nächten ohne Nacht-Bündel – das rechnet seit A2438 schon alle Klick-Tests (doppelt).
  Ist das Bündel fällig und hat Pakete, wartet er; ist es angestoßen, rechnet er in dieser Nacht nicht.
- A2459 (B3000, Marcel 06.12.): ab ENDE (06:00) haben die Tagesläufe Vorrang. Der Nachtlauf startet dann nicht mehr; steht er noch
  in der Schlange, startet er nicht; rechnet er, endet er an der Frist (rc 124) und nennt den Stand – Ereignis „ende“ {gerechnet,
  gesamt}; die Meldung am Morgen sagt, wie weit er kam.
"""
import datetime
import json
import os
import re
import threading

from . import db, kern

ART = "klick_nacht"
HERZ = "nacht_ende"          # A2707 Punkt 3: Herzschlag-Eintrag der AMW-Karte {"zustand": gruen|gemeldet|zurueck, "pakete": [...]}
NACHT, MORGEN = "02:00", "07:00"
ENDE = "06:00"                                           # A2459: ab hier haben die Tagesläufe Vorrang
RC_FRIST = 124
STAND = re.compile(r"^\[(\d+)/(\d+)\] ", re.M)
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
    return (kern.projekt_wahl(con, pid, "buendel_ausliefern") == "an" and bool(str(_wahl(con, pid, "platz_wurzel") or "").strip())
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


def neustart(con, pid, v):
    """A3014: starb dieser Versuch (Ereignis oder Eintrag unter „vorher“) nur am Neustart des Dienstes – Lauf als „Warte-Prozess weg“
    oder „Rechner-Neustart“ abgebrochen (laufabbruch, laufdienst bei Läufen der AMW), als liegen geblieben markiert, oder der Faden starb,
    bevor er einen Lauf anmeldete? Dann zählt er nicht zu den zwei Versuchen je Nacht."""
    from . import laufabbruch
    if v.get("rc") is not None:
        return False
    fehler = str(v.get("fehler") or "")
    if fehler.startswith("abgebrochen (Dienst neu)"):
        return True
    lid = v.get("lauf") or _lauf(con, pid, v)[0]
    if not lid:
        return not fehler
    r = con.execute("SELECT status, ergebnis FROM lauf WHERE id = ?", (lid,)).fetchone()
    return bool(r) and r["status"] == "abgebrochen" and (r["ergebnis"] or "").startswith(
        (f"abgebrochen: {laufabbruch.WARTE_WEG}", f"abgebrochen: {laufabbruch.NEUSTART}"))


def nacht_buendel(con, pid, jetzt):
    """A2468 (B3010, D3038 Zeile 19): rechnet in dieser Nacht schon das Nacht-Bündel den Volltest (alle Klick-Tests)? True, wenn es
    seit Beginn dieser Nacht angestoßen wurde – oder jetzt fällig ist und Pakete hat (dann wartet der Nachtlauf, sonst liefen beide)."""
    from . import buendel_auslieferung as ba, buendel_zusammensetzen
    beginn = datetime.datetime.strptime(_nacht(jetzt), "%Y-%m-%d").replace(hour=12).astimezone()
    ab = beginn.astimezone(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    if con.execute("SELECT 1 FROM plan_ereignis WHERE projekt_id = ? AND art = ? AND zeit_utc >= ? AND text LIKE ? AND text LIKE ? LIMIT 1",
                   (pid, ba.ART, ab, '%"schritt": "angestossen"%', '%"art": "nacht"%')).fetchone():
        return True
    utc = jetzt.astimezone(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return bool(ba.nacht_faellig(con, pid, utc) and buendel_zusammensetzen.kandidaten(con, pid))


def _versuch(con, pid, jetzt):
    """Was ist jetzt dran? None: nichts · 0: der erste Versuch der Nacht · ein Ereignis: dessen nächster Versuch (A2391: nach einem
    Abbruch einmal neu, höchstens zwei echte je Nacht – A3014: Versuche, die nur am Neustart des Dienstes starben, zählen nicht)."""
    if not an(con, pid):
        return None
    uhr, start = jetzt.strftime("%H:%M"), str(_wahl(con, pid, "klick_nacht") or NACHT)
    if not (start <= uhr < ENDE):                        # A2459: ab ENDE startet keiner mehr (auch kein zweiter Versuch)
        return None
    nacht = [e for e in _ereignisse(con, pid) if e.get("datum") == _nacht(jetzt)]
    if not nacht:
        return None if nacht_buendel(con, pid, jetzt) else 0      # A2468: nicht doppelt zum Nacht-Bündel
    e = nacht[-1]
    if len(nacht) != 1 or not abgebrochen(con, pid, e):
        return None
    echte = [v for v in (e.get("vorher") or []) + [e] if not neustart(con, pid, v)]   # A3014: Neustarts des Dienstes zählen nicht
    return e if len(echte) < 2 else None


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
        e["vorher"] = (alt.get("vorher") or []) + [{"sha": alt.get("sha"), "lauf": _lauf(con, pid, alt)[0], "rc": alt.get("rc"),
                                                    "fehler": alt.get("fehler")}]   # A3014: auch dritte und weitere Versuche
        with db.schreiben(con):
            con.execute("UPDATE plan_ereignis SET text = ? WHERE id = ?", (json.dumps(e, ensure_ascii=False), eid))
    else:
        with db.schreiben(con):                          # gleich vormerken: höchstens zwei echte Versuche je Nacht
            eid = db.einfuegen(con, "plan_ereignis", projekt_id=pid, zeit_utc=db.jetzt(), von="AMW", art=ART,
                               text=json.dumps(e, ensure_ascii=False))
    try:
        os.makedirs(daten, exist_ok=True)
        buendel.baum_auf(repo, ziel, daten, "main")
        _, sha = buendel._git(ziel, daten, "rev-parse", "HEAD")
        e["sha"] = sha.strip()
        with db.schreiben(con):                          # A2391: mit sha findet ein Neustart den Lauf über seinen Titel
            con.execute("UPDATE plan_ereignis SET text = ? WHERE id = ?", (json.dumps(e, ensure_ascii=False), eid))
        rc, lid, grund = buendel.gesamtlauf_rechnen(con, pid, ziel, e["sha"], titel(e["sha"]), None, warte, klick_basis=None,
                                                    ende_ts=ende_ts(jetzt))
        e.update(rc=rc, lauf=lid, fehler=grund)
        if lid and rc not in (None, 0):
            l = con.execute("SELECT * FROM lauf WHERE id = ?", (lid,)).fetchone()
            try:
                with open(laufdienst.ergebnis_pfad(l), encoding="utf-8", errors="replace") as f:
                    text = f.read()
                e["rot"], e["wackler"] = rote_module(text), testlauf.wackler(text)
                if rc == RC_FRIST:                       # A2459: um ENDE beendet – wie weit kam er?
                    e["ende"] = stand(text)
            except OSError as x:
                e["fehler"] = f"Ausgabe nicht lesbar: {x}"
    except Exception as x:                               # noqa: BLE001 – im Ereignis, der Lead sieht es morgens
        e["fehler"] = f"{type(x).__name__}: {x}"[:300]
    with db.schreiben(con):
        con.execute("UPDATE plan_ereignis SET text = ? WHERE id = ?", (json.dumps(e, ensure_ascii=False), eid))
        if e.get("rc") == 0:
            herz(con, pid, "gruen")
    return e


def herz(con, pid, zustand, pakete=()):
    """A2707 Punkt 3 (Marcel 18:57): das Ende des Nacht-Volltests als Herzschlag-Eintrag wie jeder andere (in der laufenden
    Schreib-Sitzung des Aufrufers) – grün, rot · an den Lead gemeldet, rot · A… zurückgenommen."""
    db.einfuegen(con, "plan_ereignis", projekt_id=pid, zeit_utc=db.jetzt(), von="AMW", art=HERZ,
                 text=json.dumps({"zustand": zustand, "pakete": [int(x) for x in pakete]}))


def melden(con, pid, jetzt=None):
    """Ab MORGEN: rote Module (oder ein Fehler) des letzten Nachtlaufs als EINE Meldung an den Lead. Rückgabe: Kurztext oder None."""
    jetzt = jetzt or datetime.datetime.now().astimezone()
    if jetzt.strftime("%H:%M") < MORGEN:
        return None
    for e in reversed(_ereignisse(con, pid)):
        if e.get("gemeldet") or e.get("rc") is None and not e.get("fehler"):
            return None                                  # schon gemeldet oder rechnet noch
        if not e.get("rot") and not e.get("fehler") and not e.get("ende"):
            return None                                  # grün: kein Wort
        lead = kern.lead(con, pid)
        if not lead:
            return None
        g = e.get("ende") or {}
        bis = (f"Um {ENDE} beendet – Tagesläufe haben Vorrang: {g.get('gerechnet', 0)} von {g.get('gesamt', 0)} Modulen gerechnet,"
               f" {max(0, g.get('gesamt', 0) - g.get('gerechnet', 0))} nicht gelaufen (L{e.get('lauf')})." if g else "")
        if g and not e.get("rot"):                       # A2459
            kurz = f"Klick-Test der Nacht um {ENDE} beendet: {g.get('gerechnet', 0)} von {g.get('gesamt', 0)} Modulen gerechnet"
            text = bis + " Rot war bis dahin nichts."
        elif e.get("rot"):
            kurz = f"Klick-Test der Nacht: {len(e['rot'])} Modul{'e' if len(e['rot']) != 1 else ''} rot – bitte als Fix-Paket planen"
            text = (f"Voller Klick-Test auf main@{(e.get('sha') or '')[:8]} (L{e.get('lauf')}): diese Module sind rot – auch bei der"
                    " Wiederholung im selben Lauf:\n" + "\n".join(f"- {r['modul']}: {r['zeile']}" for r in e["rot"])
                    + (f"\n\nWackelten (erst rot, dann grün): {', '.join(e['wackler'])}" if e.get("wackler") else "")
                    + f"\n\nAusgabe beim Lauf L{e.get('lauf')}." + (f"\n{bis}" if bis else ""))
        else:
            kurz = "Klick-Test der Nacht lief nicht"
            text = f"{e['fehler']}" + (f" (L{e['lauf']})" if e.get("lauf") else "") + "".join(
                f"\nFrüherer Versuch: {v.get('fehler') or 'abgebrochen'}" + (f" (L{v['lauf']})" if v.get("lauf") else "")
                for v in e.get("vorher") or [])
        with db.schreiben(con):
            kern._posten(con, pid, "AMW", lead, "meldung", kurz[:140], text)
            if e.get("rot"):
                herz(con, pid, "gemeldet")
            con.execute("UPDATE plan_ereignis SET text = ? WHERE id = ?",
                        (json.dumps(dict(_ohne(e), gemeldet=True), ensure_ascii=False), e["id"]))
        return kurz
    return None


def ende_ts(jetzt):
    """A2459: ENDE (06:00 Ortszeit) der Nacht, zu der `jetzt` gehört, als time.time()-Sekunden (die Nacht beginnt am Abend davor)."""
    h, m = (int(x) for x in ENDE.split(":"))
    tag = jetzt + datetime.timedelta(days=1) if jetzt.hour >= 12 else jetzt
    return tag.replace(hour=h, minute=m, second=0, microsecond=0).timestamp()


def stand(text):
    """A2459: {gerechnet, gesamt} aus der Ausgabe eines an der Frist beendeten Laufs (Zeilen „[k/n] modul …“)."""
    z = [(int(a), int(b)) for a, b in STAND.findall(text or "")]
    return {"gerechnet": len(z), "gesamt": max((b for _, b in z), default=0)}


# --- A2459 (B3000 Punkt 3, B3001 / KR14 neu, Marcel 06.12. 06:16): erledigte Paket-Tests werden gelöscht --------------------------
# Ein Paket-Test tests/test_aNNNN_*.py ist Temporäres zum Bauen und Testen: sobald sein Paket fertig (live) ist und LOESCHEN_NAECHTE
# Nachtläufe auf einem Stand mit dieser Datei grün für ihn waren, entfernt die AMW ihn im Nacht-Bündel (buendel_auslieferung,
# git rm, eigener Commit, Protokoll mit Namen und Größe). In Git bleibt er (Geschichte). Was ein anderer Test oder ein Modul der AMW
# beim Namen nennt (Import, Wächter-Liste), bleibt. Kein Archiv-Ordner.
LOESCHEN_NAECHTE = 3
PAKET_TEST = re.compile(r"^test_a(\d{3,4})_\w+\.py$")


def _hat(wurzel):
    import subprocess

    def hat(sha, pfad):
        r = subprocess.run(["git", "-C", wurzel, "cat-file", "-e", f"{sha}:{pfad}"], capture_output=True, stdin=subprocess.DEVNULL,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), timeout=60)
        return r.returncode == 0
    return hat


def _genannt(wurzel, namen):
    """Die Namen aus `namen`, die eine andere Datei unter amw/ oder tests/ nennt."""
    texte = []
    for ordner in ("amw", "tests"):
        for wo, dirs, dateien in os.walk(os.path.join(wurzel, ordner)):
            dirs[:] = [d for d in dirs if not d.startswith((".", "__"))]
            for f in dateien:
                if f.endswith((".py", ".json", ".txt")):
                    try:
                        with open(os.path.join(wo, f), encoding="utf-8", errors="replace") as d:
                            texte.append((f[:-3] if f.endswith(".py") else f, d.read()))
                    except OSError:
                        continue
    return {n for n in namen if any(n in t for f, t in texte if f != n)}


def paket_tests_reif(con, pid, wurzel, hat=None):
    """A2459 (B3001): die Paket-Tests (Modulnamen, sortiert), die jetzt gelöscht werden."""
    from . import nummern
    ordner = os.path.join(wurzel, "tests")
    kandidaten = {}
    for f in sorted(os.listdir(ordner)) if os.path.isdir(ordner) else []:
        m = PAKET_TEST.match(f)
        if m:
            try:
                kandidaten[f[:-3]] = nummern.zu_id(con, pid, "A", int(m.group(1)))
            except (kern.AmwFehler, ValueError):
                continue
    fertig = {r[0] for r in con.execute("SELECT id FROM aufgabe WHERE projekt_id = ? AND status = 'fertig'", (pid,))}
    kandidaten = {n: a for n, a in kandidaten.items() if a in fertig}
    naechte = [e for e in _ereignisse(con, pid) if e.get("sha") and e.get("rc") in (0, 1)]   # 124 (um 06:00 beendet) zählt nicht
    hat = hat or _hat(wurzel)
    gruen = {}
    for n in kandidaten:
        for e in naechte:
            if gruen.get(n, 0) >= LOESCHEN_NAECHTE:
                break
            if n not in {r.get("modul") for r in e.get("rot") or []} and hat(e["sha"], f"tests/{n}.py"):
                gruen[n] = gruen.get(n, 0) + 1
    reif = {n for n in kandidaten if gruen.get(n, 0) >= LOESCHEN_NAECHTE}
    return sorted(reif - _genannt(wurzel, reif))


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
