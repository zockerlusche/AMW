"""A2560: Haltepunkte als Ereignis – Stopp und Prüfpunkt hinter einer Zeile oder einem Paket (Chip), mit Regeln.

Ein Haltepunkt steht an einer Stelle im Projektweg: hinter einer Zeile ({"zeile": z} – „für alle“ der Zeile) oder hinter einem
Paket ({"paket": aid} – am Chip). Arten:
  stopp       – alle Pakete dahinter warten ganz (kein Start).
  pruefpunkt  – (A2096) die Pakete dahinter bauen weiter, nur ihr Live-Schritt wartet.

Aufheben geht nur durch „weiter“ vom Menschen. Ein erreichter Haltepunkt (alles davor fertig), zu dem der Mensch weiter gesagt
hat, ist verbraucht: gelaufen – er hält nie wieder etwas an.

Regeln beim Setzen:
  1. jede Art höchstens einmal je Stelle (solange sie aktiv ist),
  2. ein Haltepunkt für alle (hinter einer Zeile) entfernt dieselbe Art am Chip davor (hinter dem letzten Paket der Zeile),
  3. kein Stopp auf Stopp: kein Stopp an einer Stelle, an der schon ein aktiver Stopp wirkt (gleicher Punkt im Weg, etwa
     am letzten Chip einer Zeile, hinter der schon ein Stopp für alle steht).

Ereignisse, kein Schema (Tabelle plan_ereignis):
  haltepunkt         {"nach": {"zeile": z} | {"paket": aid}, "art": "stopp" | "pruefpunkt"}
  haltepunkt_weiter  {"haltepunkt": id}                    – der Mensch hebt auf (danach: gelaufen)
  haltepunkt_weg     {"haltepunkt": id, "warum": "..."}    – durch Regel 2 entfernt

Der Weg (plan) ist eine Liste von Zeilen in ihrer Reihenfolge: [{"zeile": z, "pakete": [aid, …]}, …]. „Dahinter“ heißt: später
im Weg. Die Regeln (setzen_pruefen, zustaende, wartegruende) sind rein und lesen nur, was man ihnen gibt; lesen/setzen/weiter
schreiben bzw. lesen die Ereignisse in der Datenbank.

A2561: Haltepunkte mit Wirkung – sie halten wie ein Stopp (die Pakete dahinter starten nicht) und tun etwas, sobald sie erreicht
sind (wirken, vom Dienst je Runde):
  backup    – `amw sichern` an der Stelle (Datenbank und Dokumente daneben). Grün: der Haltepunkt hebt sich selbst auf (die AMW sagt
              weiter). Rot: er bleibt rot stehen, bis der Mensch weiter sagt.
  volltest  – der Nacht-Volltest (Gesamtlauf auf main, alle Klick-Tests) läuft sofort. Grün: hebt sich selbst auf. Rot: der Fehlerweg
              (TH188, A2463: zurueckrollen.nacht_rot – Bisect, Meldung mit Frist bzw. sofort zurück), und der Haltepunkt bleibt rot,
              bis behoben (ein neuer Volltest, sobald main weiter ist, ist grün) oder zurückgerollt (alle Pakete des Fehlers
              zurückgenommen). Solange sein Fehlerweg offen ist, hebt ihn auch der Mensch nicht auf.
  pause     – Pause für alles über pause.py (A2138) mit Ende (bis: „HH:MM“, „2h“, „90min“ – gerechnet ab dem Erreichen – oder
              UTC-ISO). Sie endet mit bis (pause.runde) oder mit weiter vom Menschen (hebt die Pause auf); beides macht den
              Haltepunkt gelaufen (A2188).
  aufraeumung – (A2959) Erledigung „Aufräumung“: an ihrer Stelle wie ein Backup – sie ruft nur das vorhandene Aufräumen auf
              (work_aufraeumen.runde samt platte.sicherungen_rotieren, A2460, nach deren Regeln und Freigabe). Die Wirkung ist das
              Protokoll: was gelöscht wurde und wie groß es war (geloescht, bytes); Fremdes (Worktrees außerhalb, im Archiv alles, was
              keine Sicherung der AMW nach platte.SICHERUNG ist) steht nur in fremd – „außerhalb – bleibt“, nie gelöscht. Fertig: hebt
              sich selbst auf; scheiterte ein Teil: rot, bis der Mensch weiter sagt.

A2959: Stelle „am Ende“ ({"ende": True}) – nach der letzten Zeile (z. B. ein Backup). Erreicht, wenn alles im Weg davor fertig ist.
Ereignis dazu (append-only): haltepunkt_wirkung {"haltepunkt": id, "ergebnis": "laeuft" | "gruen" | "rot" | "an", …}; ein
selbst aufgehobener Haltepunkt bekommt haltepunkt_weiter von „AMW“ mit „durch“.
"""
import datetime
import json
import os
import re
import threading

ART, WEITER, WEG, WIRKUNG = "haltepunkt", "haltepunkt_weiter", "haltepunkt_weg", "haltepunkt_wirkung"
ARTEN = ("stopp", "pruefpunkt")
WIRKUNGEN = ("backup", "volltest", "pause", "aufraeumung")   # A2561, A2959
ALLE = ARTEN + WIRKUNGEN
SCHRITTE = ("start", "live")
NAME = {"stopp": "Stopp", "pruefpunkt": "Prüfpunkt", "backup": "Backup", "volltest": "Volltest", "pause": "Pause",
        "aufraeumung": "Aufräumung"}
ISO = re.compile(r"^\d{4}-\d\d-\d\dT\d\d:\d\d(?::\d\d)?Z$")

AKTIV, ERREICHT, GELAUFEN, ENTFERNT, ROT = "aktiv", "erreicht", "gelaufen", "entfernt", "rot"
_FAEDEN: dict = {}                                       # Haltepunkt-id → Faden des laufenden Volltests


class HaltepunktFehler(ValueError):
    pass


# --- Stellen im Weg --------------------------------------------------------------------------------------------------------

def stelle(nach):
    """{"zeile": z} oder {"paket": aid} (auch als ("zeile", z) / ("paket", aid)) → ("zeile", z) bzw. ("paket", aid).
    A2959: {"ende": True} (am Ende, nach der letzten Zeile) → ("ende", True)."""
    if isinstance(nach, dict) and len(nach) == 1:
        (k, v), = nach.items()
    elif isinstance(nach, (tuple, list)) and len(nach) == 2:
        k, v = nach
    else:
        raise HaltepunktFehler("nach: {\"zeile\": …} oder {\"paket\": …}")
    if k == "ende" and v not in (None, False):
        return ("ende", True)
    if k not in ("zeile", "paket") or v is None:
        raise HaltepunktFehler("nach: {\"zeile\": …} oder {\"paket\": …}")
    return (k, v)


def _als_dict(st):
    return {st[0]: st[1]}


def _folge(plan):
    """Alle Pakete in der Reihenfolge des Wegs und je Zeile der Index hinter ihrem letzten Paket."""
    folge, ende = [], {}
    for z in plan:
        folge.extend(z.get("pakete") or [])
        ende[z["zeile"]] = len(folge)
    return folge, ende


def zeile_im_weg(plan, z):
    """A2568: die Zeile im Weg zu einer Stelle für alle. z ist eine Zeile des Wegs – oder "A<aid>": die Zeile, in der das Paket gerade
    steht (die Zeilennummern zählt der Weg jede Runde neu; das Paket bleibt). None, wenn es sie nicht gibt."""
    if any(x["zeile"] == z for x in plan):
        return z
    if isinstance(z, str) and re.fullmatch(r"A\d+", z):
        aid = int(z[1:])
        return next((x["zeile"] for x in plan if aid in (x.get("pakete") or [])), None)
    return None


def _punkt(plan, st):
    """Index im Weg, ab dem „dahinter“ beginnt (alle Pakete mit Index >= Punkt stehen dahinter)."""
    folge, ende = _folge(plan)
    if st[0] == "ende":                                  # A2959: hinter allem im Weg
        return len(folge)
    if st[0] == "zeile":
        z = zeile_im_weg(plan, st[1])
        if z is None:
            raise HaltepunktFehler(f"Zeile {st[1]} gibt es nicht")
        return ende[z]
    if st[1] not in folge:
        raise HaltepunktFehler(f"A{st[1]} steht nicht im Weg")
    return folge.index(st[1]) + 1


def chip_davor(plan, zeile):
    """Das letzte Paket der Zeile (der Chip direkt vor dem Haltepunkt für alle) – None bei leerer Zeile."""
    z = zeile_im_weg(plan, zeile)                    # A2568: auch "A<aid>"
    zeile = zeile if z is None else z
    for z in plan:
        if z["zeile"] == zeile:
            p = z.get("pakete") or []
            return p[-1] if p else None
    raise HaltepunktFehler(f"Zeile {zeile} gibt es nicht")


# --- Ereignisse auswerten --------------------------------------------------------------------------------------------------

def _daten(e):
    d = e.get("daten")
    if d is None:
        try:
            d = json.loads(e.get("text") or "{}")
        except ValueError:
            d = {}
    return d if isinstance(d, dict) else {}


def haltepunkte(ereignisse):
    """Alle gesetzten Haltepunkte in Reihenfolge: [{"id", "art", "stelle", "nach", "von", "weiter": bool, "entfernt": bool}]."""
    aus, nach_id = [], {}
    for e in sorted(ereignisse, key=lambda x: x["id"]):
        d = _daten(e)
        if e["art"] == ART:
            try:
                st = stelle(d.get("nach"))
            except HaltepunktFehler:
                continue
            if d.get("art") not in ALLE:
                continue
            h = {"id": e["id"], "art": d["art"], "stelle": st, "nach": _als_dict(st), "von": e.get("von"),
                 "weiter": False, "entfernt": False, "bis": d.get("bis"), "wirkung": None, "durch": None}
            aus.append(h)
            nach_id[e["id"]] = h
        elif e["art"] in (WEITER, WEG):
            h = nach_id.get(d.get("haltepunkt"))
            if h is not None:
                h["weiter" if e["art"] == WEITER else "entfernt"] = True
                if e["art"] == WEITER:
                    h["durch"] = d.get("durch") or e.get("von")
        elif e["art"] == WIRKUNG:
            h = nach_id.get(d.get("haltepunkt"))
            if h is not None:
                h["wirkung"] = dict(d, id=e["id"])
    return aus


def zustaende(plan, ereignisse, fertig=()):
    """Jeder Haltepunkt mit Zustand:
       entfernt  – durch Regel 2 weg,
       gelaufen  – der Mensch hat weiter gesagt (verbraucht, hält nichts mehr),
       rot       – (A2561) Backup oder Volltest war rot; er hält weiter,
       erreicht  – alles davor ist fertig, er hält, bis der Mensch weiter sagt (bzw. bis seine Wirkung grün ist),
       aktiv     – gesetzt, davor läuft noch etwas; er hält die Pakete dahinter schon an.
    Haltepunkte an Stellen, die nicht (mehr) im Weg stehen, fehlen."""
    fertig = set(fertig)
    folge, _ = _folge(plan)
    aus = []
    for h in haltepunkte(ereignisse):
        try:
            p = _punkt(plan, h["stelle"])
        except HaltepunktFehler:
            continue
        if h["entfernt"]:
            z = ENTFERNT
        elif h["weiter"]:
            z = GELAUFEN
        elif (h.get("wirkung") or {}).get("ergebnis") == "rot":
            z = ROT
        elif all(a in fertig for a in folge[:p]):
            z = ERREICHT
        else:
            z = AKTIV
        aus.append(dict(h, punkt=p, zustand=z))
    return aus


def _haltend(plan, ereignisse, fertig=()):
    return [h for h in zustaende(plan, ereignisse, fertig) if h["zustand"] in (AKTIV, ERREICHT, ROT)]


def wartegruende(plan, ereignisse, fertig=()):
    """Je Paket, das auf einen Haltepunkt wartet: aid → [{"haltepunkt", "art", "nach", "schritt", "text"}].
    schritt: "start" bei einem Stopp und einem Haltepunkt mit Wirkung (das Paket wartet ganz), "live" bei einem Prüfpunkt (nur der
    Live-Schritt wartet). Fertige Pakete warten auf nichts."""
    fertig = set(fertig)
    folge, _ = _folge(plan)
    aus = {}
    for h in _haltend(plan, ereignisse, fertig):
        for aid in folge[h["punkt"]:]:
            if aid in fertig:
                continue
            aus.setdefault(aid, []).append({"haltepunkt": h["id"], "art": h["art"], "nach": h["nach"],
                                            "schritt": "live" if h["art"] == "pruefpunkt" else "start", "text": text(h)})
    return aus


def wartegrund(plan, ereignisse, aid, schritt="start", fertig=()):
    """Der Wartegrund für einen Schritt eines Pakets (Text des vordersten haltenden Haltepunkts) oder None.
    schritt "start": nur ein Stopp hält an; schritt "live": Stopp und Prüfpunkt halten an."""
    if schritt not in SCHRITTE:
        raise HaltepunktFehler("schritt: " + " | ".join(SCHRITTE))
    for g in wartegruende(plan, ereignisse, fertig).get(aid, []):
        if schritt == "live" or g["schritt"] == "start":
            return g["text"]
    return None


def _wo(st):
    """„Zeile 2“, „der Zeile mit A20“ (A2568: für alle über das Paket), „A20“ (am Chip) oder „dem Ende“ (A2959)."""
    if st[0] == "ende":
        return "dem Ende"
    if st[0] == "zeile":
        return f"der Zeile mit {st[1]}" if isinstance(st[1], str) and st[1].startswith("A") else f"Zeile {st[1]}"
    return f"A{st[1]}"


def text(h):
    wo = _wo(h["stelle"])
    kopf = f"{NAME.get(h['art'], h['art'])} " + ("am Ende" if h["stelle"][0] == "ende" else f"hinter {wo}")
    w = h.get("wirkung") or {}
    if h["art"] == "backup":
        if w.get("ergebnis") == "rot":
            return f"{kopf} – Sicherung rot ({w.get('text') or '?'}), weiter nur vom Menschen"
        return f"{kopf} – amw sichern, hebt sich bei grün selbst auf"
    if h["art"] == "aufraeumung":
        if w.get("ergebnis") == "rot":
            return f"{kopf} – Aufräumung rot ({w.get('text') or '?'}), weiter nur vom Menschen"
        return f"{kopf} – Aufräumen nach KR14 (Fremdes nur gelistet), hebt sich danach selbst auf"
    if h["art"] == "volltest":
        if w.get("ergebnis") == "rot":
            return f"{kopf} – Volltest rot ({w.get('text') or '?'}), bis behoben oder zurückgerollt"
        if w.get("ergebnis") == "laeuft":
            return f"{kopf} – Volltest läuft"
        return f"{kopf} – Volltest sofort, hebt sich bei grün selbst auf"
    if h["art"] == "pause":
        bis = w.get("bis") or h.get("bis")
        return f"{kopf} – Pause bis {bis[11:16] + ' UTC' if bis and ISO.match(bis) else bis or '?'} oder weiter"
    return f"{kopf} – weiter nur vom Menschen"


def _jetzt_dt():
    return datetime.datetime.now(datetime.timezone.utc)


def bis_iso(bis, jetzt=None):
    """A2561: Ende einer Pause als UTC-ISO – UTC-ISO bleibt, „HH:MM“/„2h“/„90min“ über pause.bis_aus (ab jetzt)."""
    t = str(bis or "").strip()
    if not t:
        raise HaltepunktFehler("Pause braucht ein Ende (bis: HH:MM, 2h, 90min)")
    if ISO.match(t):
        return t if len(t) == 20 else t[:-1] + ":00Z"
    from . import kern, pause
    try:
        return pause.bis_aus(t, jetzt)
    except kern.AmwFehler as x:
        raise HaltepunktFehler(str(x)) from None


# --- Regeln beim Setzen ----------------------------------------------------------------------------------------------------

def setzen_pruefen(plan, ereignisse, nach, art, fertig=(), bis=None):
    """Prüft einen neuen Haltepunkt gegen die Regeln. Rückgabe: {"nach", "art", "entfernen": [ids]} – die ids sind
    Haltepunkte derselben Art am Chip davor (Regel 2). Ein Regelverstoß wirft HaltepunktFehler.
    A2561: eine Pause braucht bis (gilt ab dem Erreichen), die anderen Arten nehmen keins."""
    if art not in ALLE:
        raise HaltepunktFehler("art: " + " | ".join(ALLE))
    if art == "pause":
        bis_iso(bis)
    elif bis:
        raise HaltepunktFehler("bis nur bei einer Pause")
    st = stelle(nach)
    punkt = _punkt(plan, st)
    haltend = _haltend(plan, ereignisse, fertig)
    if any(h["stelle"] == st and h["art"] == art for h in haltend):
        raise HaltepunktFehler(f"{text({'stelle': st, 'art': art}).split(' – ')[0]} steht schon (jede Art einmal je Stelle)")
    entfernen = []
    if st[0] == "zeile":
        chip = chip_davor(plan, st[1])
        if chip is not None:
            entfernen = [h["id"] for h in haltend if h["stelle"] == ("paket", chip) and h["art"] == art]
    if art == "stopp" and any(h["art"] == "stopp" and h["punkt"] == punkt and h["id"] not in entfernen for h in haltend):
        raise HaltepunktFehler("kein Stopp auf Stopp: an dieser Stelle hält schon ein Stopp")
    aus = {"nach": _als_dict(st), "art": art, "entfernen": entfernen}
    if art == "pause":
        aus["bis"] = str(bis).strip()
    return aus


def weiter_pruefen(ereignisse, hid, rolle, offen=None):
    """Nur der Mensch hebt einen Haltepunkt auf, und nur einen, der noch hält. A2561: einen roten Volltest, dessen Fehlerweg noch
    offen ist (offen(fehlerweg-id) → True), hebt auch er nicht auf – der bleibt rot bis behoben oder zurückgerollt."""
    if rolle != "mensch":
        raise HaltepunktFehler("weiter sagt nur der Mensch")
    for h in haltepunkte(ereignisse):
        if h["id"] == hid:
            if h["entfernt"]:
                raise HaltepunktFehler(f"Haltepunkt {hid} ist entfernt")
            if h["weiter"]:
                raise HaltepunktFehler(f"Haltepunkt {hid} ist schon gelaufen")
            w = h.get("wirkung") or {}
            if h["art"] == "volltest" and w.get("ergebnis") == "rot" and w.get("fehlerweg") and (offen is None or offen(w["fehlerweg"])):
                raise HaltepunktFehler(f"Haltepunkt {hid}: Volltest rot – bleibt rot, bis behoben oder zurückgerollt (Fehlerweg)")
            return h
    raise HaltepunktFehler(f"Haltepunkt {hid} gibt es nicht")


# --- Datenbank (plan_ereignis) ---------------------------------------------------------------------------------------------

def _jetzt():
    from datetime import datetime, timezone
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def lesen(con, pid):
    return [{"id": r[0], "art": r[1], "von": r[2], "text": r[3]} for r in con.execute(
        "SELECT id, art, von, text FROM plan_ereignis WHERE projekt_id = ? AND art IN (?, ?, ?, ?) ORDER BY id",
        (pid, ART, WEITER, WEG, WIRKUNG))]


def _schreiben(con, pid, von, art, daten, aufgabe_id=None):
    cur = con.execute("INSERT INTO plan_ereignis (projekt_id, zeit_utc, von, art, aufgabe_id, text) VALUES (?, ?, ?, ?, ?, ?)",
                      (pid, _jetzt(), von, art, aufgabe_id, json.dumps(daten, ensure_ascii=False)))
    return cur.lastrowid


def setzen(con, pid, plan, nach, art, von, fertig=(), bis=None):
    """Setzt einen Haltepunkt nach den Regeln. Rückgabe: {"id", "entfernt": [ids]}. bis: Ende einer Pause (A2561)."""
    p = setzen_pruefen(plan, lesen(con, pid), nach, art, fertig, bis)
    for hid in p["entfernen"]:
        _schreiben(con, pid, von, WEG, {"haltepunkt": hid, "warum": "Haltepunkt für alle derselben Art"})
    aid = p["nach"].get("paket")
    daten = {"nach": p["nach"], "art": art}
    if "bis" in p:
        daten["bis"] = p["bis"]
    neu = _schreiben(con, pid, von, ART, daten, aufgabe_id=aid)
    return {"id": neu, "entfernt": p["entfernen"]}


def _einer(con, pid, hid):
    return next((h for h in haltepunkte(lesen(con, pid)) if h["id"] == hid), None)


def weiter(con, pid, hid, von, rolle):
    """Der Mensch hebt den Haltepunkt auf – danach ist er gelaufen. A2561: eine Pause, die dieser Haltepunkt angeschaltet hat und die
    noch an ist, endet damit (pause.aus – das schreibt das weiter)."""
    h = weiter_pruefen(lesen(con, pid), hid, rolle, offen=lambda fid: _fehlerweg_offen(con, pid, fid))
    if h["art"] == "pause" and (h.get("wirkung") or {}).get("ergebnis") == "an":
        from . import pause
        p = pause.aktuell(con, pid)
        if p and p.get("haltepunkt") == hid:
            pause.aus(con, pid, von, durch=f"weiter am Haltepunkt {hid}")
            e = _einer(con, pid, hid)
            if e and e["weiter"]:
                return con.execute("SELECT max(id) FROM plan_ereignis WHERE projekt_id = ? AND art = ?", (pid, WEITER)).fetchone()[0]
    return _schreiben(con, pid, von, WEITER, {"haltepunkt": hid})


def entfernen(con, pid, hid, von):
    """A2568: ✕ am Haltepunkt – der Mensch nimmt einen Haltepunkt weg, der noch nichts getan hat. Läuft seine Wirkung schon (Backup,
    Volltest, Pause an) oder ist er rot, geht das nur über „weiter“ (dort gelten die Regeln von A2561)."""
    h = _einer(con, pid, hid)
    if not h:
        raise HaltepunktFehler(f"Haltepunkt {hid} gibt es nicht")
    if h["entfernt"] or h["weiter"]:
        raise HaltepunktFehler(f"Haltepunkt {hid} hält nichts mehr")
    if h.get("wirkung"):
        raise HaltepunktFehler(f"Haltepunkt {hid} wirkt schon – „weiter“ statt entfernen")
    return _schreiben(con, pid, von, WEG, {"haltepunkt": hid, "warum": "entfernt"})


def pause_vorbei(con, pid, hid, von, durch):
    """Von pause.aus: die Pause eines Haltepunkts ist vorbei (bis erreicht oder weiter) – der Haltepunkt ist gelaufen. Läuft in der
    Schreib-Transaktion von pause.aus (kein eigenes BEGIN). Rückgabe: id des weiter oder None (schon gelaufen/entfernt)."""
    h = _einer(con, pid, hid)
    if not h or h["weiter"] or h["entfernt"]:
        return None
    return _schreiben(con, pid, von, WEITER, {"haltepunkt": hid, "durch": durch})


# --- A2561: Wirkung (Backup, Volltest jetzt, Pause) ------------------------------------------------------------------------------

def _wirkung(con, pid, hid, ergebnis, **mehr):
    return _schreiben(con, pid, "AMW", WIRKUNG, dict({"haltepunkt": hid, "ergebnis": ergebnis}, **mehr))


def _selbst_weiter(con, pid, hid, durch):
    return _schreiben(con, pid, "AMW", WEITER, {"haltepunkt": hid, "durch": durch})


def _sichern(con, pid):
    """`amw sichern` (wie cmd_sichern ohne Ziel): vollständige Kopie der Datenbank, die Dokumente daneben. Rückgabe: Zielpfad."""
    from . import db, dokumente
    ziel = db.sichern()
    dokumente.sichern(os.path.splitext(ziel)[0] + "-dokumente")
    return ziel


def _repo(con, pid):
    from . import kern
    repo = kern.projekt_ordner(con, pid)
    if not repo:
        raise HaltepunktFehler("Das Projekt hat keinen Ordner (amw projekt ordner …)")
    return repo


def _main_stand(con, pid):
    from . import zurueckrollen
    return zurueckrollen._git(_repo(con, pid), "rev-parse", "main")


def _volltest_rechnen(con, pid):
    """Der Nacht-Volltest jetzt: Gesamtlauf auf main mit allen Klick-Tests (wie nachtlauf.rechnen, ohne Nacht-Frist und ohne den
    Platz der Nacht zu belegen) im eigenen Arbeitsbaum <platz_wurzel>/volltest. Rückgabe {"gruen", "sha", "rc", "lauf", "rot"};
    rechnete er nicht (Arbeitsbaum, Lauf vorher beendet): HaltepunktFehler."""
    from . import buendel, laufdienst, nachtlauf, zurueckrollen
    repo = _repo(con, pid)
    wurzel = str(zurueckrollen._einstellungen(con, pid).get("platz_wurzel") or "").strip() or os.path.dirname(os.path.abspath(repo))
    ziel, daten = os.path.join(wurzel, "volltest"), os.path.join(wurzel, "volltest-daten")
    os.makedirs(daten, exist_ok=True)
    buendel.baum_auf(repo, ziel, daten, "main")
    sha = buendel._git(ziel, daten, "rev-parse", "HEAD")[1].strip()
    rc, lid, grund = buendel.gesamtlauf_rechnen(con, pid, ziel, sha, f"Volltest jetzt (Haltepunkt) main@{sha[:8]}", None, klick_basis=None)
    if grund or rc is None:
        raise HaltepunktFehler(grund or "Volltest ohne Ergebnis")
    rot = []
    if rc != 0 and lid:
        l = con.execute("SELECT * FROM lauf WHERE id = ?", (lid,)).fetchone()
        try:
            with open(laufdienst.ergebnis_pfad(l), encoding="utf-8", errors="replace") as f:
                rot = [r["modul"] for r in nachtlauf.rote_module(f.read())]
        except OSError:
            pass
    return {"gruen": rc == 0, "sha": sha, "rc": rc, "lauf": lid, "rot": rot}


def _letzter_gruener(con, pid, rot):
    """Der jüngste grüne Stand vor `rot`: grüner Nacht-Volltest (klick_nacht rc 0) oder grüner Volltest eines Haltepunkts – sonst der
    Versions-Tag vor `rot`. None, wenn es keinen gibt."""
    from . import nachtlauf, zurueckrollen
    kandidaten = [(e["id"], e["sha"]) for e in nachtlauf._ereignisse(con, pid) if e.get("rc") == 0 and e.get("sha")]
    for i, t in con.execute("SELECT id, text FROM plan_ereignis WHERE projekt_id = ? AND art = ?", (pid, WIRKUNG)):
        d = _daten({"text": t})
        if d.get("ergebnis") == "gruen" and d.get("sha"):
            kandidaten.append((i, d["sha"]))
    kandidaten = [k for k in kandidaten if k[1] != rot]
    if kandidaten:
        return max(kandidaten)[1]
    try:
        tag = zurueckrollen._git(_repo(con, pid), "describe", "--tags", "--abbrev=0", "--match", "v[0-9]*", f"{rot}^")
        return zurueckrollen._git(_repo(con, pid), "rev-list", "-n", "1", tag)
    except Exception:                                    # noqa: BLE001 – kein Tag davor: ohne Bisect
        return None


def _fehlerweg(con, pid, sha, rote):
    """Rot → Fehlerweg (A2463, TH188): Bisect über die Versions-Tags seit dem letzten grünen Stand, dann Meldung mit Frist bzw. sofort
    zurück. Rückgabe (Ergebnis von zurueckrollen, id des Fehlerweg-Ereignisses oder None)."""
    from . import zurueckrollen
    repo = _repo(con, pid)
    vorher = con.execute("SELECT max(id) FROM plan_ereignis WHERE projekt_id = ? AND art = ?", (pid, zurueckrollen.ART)).fetchone()[0]
    gruen = _letzter_gruener(con, pid, sha)
    if gruen:
        r = zurueckrollen.nacht_rot(con, pid, repo, gruen, sha, rote)
    else:
        r = zurueckrollen.fehler(con, pid, repo, zurueckrollen.version_von_stand(repo, sha) or sha[:8], sha, [],
                                 f"Volltest jetzt rot ({', '.join(rote) or '–'})", "nacht")
    fid = con.execute("SELECT max(id) FROM plan_ereignis WHERE projekt_id = ? AND art = ?", (pid, zurueckrollen.ART)).fetchone()[0]
    return r, (fid if fid != vorher and r.get("status") in ("frist", "zurueck") else None)


def _fehlerweg_daten(con, pid, fid):
    r = con.execute("SELECT text FROM plan_ereignis WHERE id = ? AND projekt_id = ?", (fid, pid)).fetchone()
    return _daten({"text": r[0]}) if r else None


def _fehlerweg_offen(con, pid, fid):
    """Hält der Fehlerweg den roten Volltest noch? Nein, wenn es ihn nicht (mehr) gibt oder das Zurücknehmen scheiterte."""
    d = _fehlerweg_daten(con, pid, fid)
    return bool(d) and not d.get("fehler")


def zurueckgerollt(con, pid, fid):
    """Sind alle Pakete des Fehlerwegs zurückgenommen? Rückgabe: Versionen (Liste, nicht leer) oder None."""
    d = _fehlerweg_daten(con, pid, fid)
    if not d or not d.get("commits"):
        return None
    if {int(n) for n in d["commits"]} <= {int(n) for n in d.get("zurueck") or []}:
        return d.get("versionen") or ["?"]
    return None


def volltest_ergebnis(con, pid, hid, e):
    """Ergebnis eines Volltests (dict von _volltest_rechnen) eintragen: grün → hebt sich selbst auf; rot → Fehlerweg (nur beim ersten
    Rot des Haltepunkts), Haltepunkt rot. Rückgabe: Zeile fürs Protokoll."""
    h = _einer(con, pid, hid)
    if not h or h["weiter"] or h["entfernt"]:
        return f"Haltepunkt {hid}: Volltest fertig, Haltepunkt schon aufgehoben"
    if e["gruen"]:
        _wirkung(con, pid, hid, "gruen", sha=e.get("sha"), lauf=e.get("lauf"), text=f"grün auf main@{(e.get('sha') or '')[:8]}")
        _selbst_weiter(con, pid, hid, "Volltest grün" if not (h.get("wirkung") or {}).get("fehlerweg") else "Volltest grün – behoben")
        return f"Haltepunkt {hid}: Volltest grün – aufgehoben"
    rote = list(e.get("rot") or [])
    text = f"main@{(e.get('sha') or '')[:8]} rc {e.get('rc')}" + (f": {', '.join(rote)}" if rote else "")
    fid = _alter_fehlerweg(con, pid, hid)
    status = None
    if fid is None:
        r, fid = _fehlerweg(con, pid, e.get("sha"), rote)
        status = r.get("status")
    _wirkung(con, pid, hid, "rot", sha=e.get("sha"), lauf=e.get("lauf"), rot=rote, text=text, fehlerweg=fid)
    if fid and zurueckgerollt(con, pid, fid):            # sofort_zurueck = an: gleich zurückgerollt
        _selbst_weiter(con, pid, hid, f"zurückgerollt ({', '.join(zurueckgerollt(con, pid, fid))})")
        return f"Haltepunkt {hid}: Volltest rot – zurückgerollt, aufgehoben"
    return f"Haltepunkt {hid}: Volltest rot ({text})" + (f" – Fehlerweg {status}" if status else "")


def _alter_fehlerweg(con, pid, hid):
    """Der Fehlerweg eines früheren Rot desselben Haltepunkts (ein neues Rot nach einem Reparaturversuch startet keinen zweiten)."""
    for i, t in con.execute("SELECT id, text FROM plan_ereignis WHERE projekt_id = ? AND art = ? ORDER BY id DESC", (pid, WIRKUNG)):
        d = _daten({"text": t})
        if d.get("haltepunkt") == hid and d.get("fehlerweg"):
            return d["fehlerweg"]
    return None


def _volltest_starten(con, pid, h, pfad=None):
    """Volltest anstoßen: Wirkung „laeuft“, dann rechnen – mit pfad in einem eigenen Faden (die Dienst-Runde wartet nie), sonst gleich."""
    hid = h["id"]
    _wirkung(con, pid, hid, "laeuft", fehlerweg=(h.get("wirkung") or {}).get("fehlerweg"))

    def rechnen(c):
        try:
            e = _volltest_rechnen(c, pid)
        except Exception as x:                           # noqa: BLE001 – rechnete nicht: rot ohne Fehlerweg, der Mensch sieht warum
            _wirkung(c, pid, hid, "rot", text=f"lief nicht: {type(x).__name__}: {x}"[:300], fehlerweg=_alter_fehlerweg(c, pid, hid),
                     sha=_stand_oder_none(c, pid))
            return f"Haltepunkt {hid}: Volltest lief nicht ({x})"
        return volltest_ergebnis(c, pid, hid, e)

    if not pfad:
        return rechnen(con)

    def faden():
        import logging
        from . import db
        c = db.verbinde(pfad)
        try:
            logging.getLogger("amw.dienst").info("%s", rechnen(c))
        except Exception as x:                           # noqa: BLE001
            logging.getLogger("amw.dienst").warning("Haltepunkt %s, Volltest: %s: %s", hid, type(x).__name__, x)
        finally:
            c.close()
    _FAEDEN[hid] = threading.Thread(target=faden, name=f"haltepunkt-volltest-{hid}", daemon=True)
    _FAEDEN[hid].start()
    return f"Haltepunkt {hid}: Volltest gestartet"


def _stand_oder_none(con, pid):
    try:
        return _main_stand(con, pid)
    except Exception:                                    # noqa: BLE001
        return None


def _rechnet(hid):
    f = _FAEDEN.get(hid)
    return bool(f and f.is_alive())


def _backup(con, pid, h):
    try:
        ziel = _sichern(con, pid)
    except Exception as x:                               # noqa: BLE001 – rot mit Grund, der Haltepunkt bleibt stehen
        _wirkung(con, pid, h["id"], "rot", text=f"{type(x).__name__}: {x}"[:300])
        return f"Haltepunkt {h['id']}: Backup rot ({x})"
    _wirkung(con, pid, h["id"], "gruen", ziel=ziel, text=f"gesichert: {ziel}")
    _selbst_weiter(con, pid, h["id"], "Backup grün")
    return f"Haltepunkt {h['id']}: Backup grün ({ziel}) – aufgehoben"


def _archiv_fremd():
    """Im Archiv (Einstellung archiv_ordner) alles, was keine Sicherung der AMW ist (platte.SICHERUNG samt „…-dokumente“): fremd."""
    from . import einstellungen, platte
    ziel = einstellungen.wert("archiv_ordner")
    try:
        namen = sorted(os.listdir(ziel)) if ziel and os.path.isdir(ziel) else []
    except OSError:
        return []
    eigen = {n for n in namen if platte.SICHERUNG.match(n)}
    eigen |= {os.path.splitext(n)[0] + "-dokumente" for n in eigen}
    return [os.path.join(ziel, n) for n in namen if n not in eigen]


def aufraeumung_protokoll(erg):
    """Das Protokoll einer Aufräumung aus dem Ergebnis von work_aufraeumen.runde: {"geloescht": [{"was", "bytes"}], "bytes",
    "fremd": [{"was", "grund"}], "fehler": [..], "warnung"}. Fremd (nur gelistet): Worktrees außerhalb der Arbeitswurzel."""
    from . import work_aufraeumen
    weg = [x for p in (erg.get("projekte") or {}).values() for x in p.get("entfernt") or []]
    weg += [x for t in ("daten", "claude") for x in (erg.get(t) or {}).get("entfernt") or []]
    geloescht = [{"was": x.get("pfad") or x.get("was"), "bytes": x.get("bytes")} for x in weg]
    s = erg.get("sicherungen") or {}
    groesse = {x["name"]: x.get("bytes") for x in (s.get("loeschen") or []) + (s.get("archiv_alt") or [])}
    geloescht += [{"was": g, "bytes": groesse.get(os.path.basename(g))} for g in s.get("geloescht") or []]
    fremd = [{"was": x["pfad"], "grund": x.get("grund") or work_aufraeumen.AUSSEN}
             for p in (erg.get("projekte") or {}).values() for x in p.get("ausserhalb") or []]
    fehler = [f"{t}: {erg[t]['fehler']}" for t in ("daten", "sicherungen", "claude") if (erg.get(t) or {}).get("fehler")]
    return {"geloescht": geloescht, "bytes": sum(x["bytes"] or 0 for x in geloescht), "fremd": fremd, "fehler": fehler,
            "warnung": s.get("warnung")}


def _aufraeumung(con, pid, h):
    """A2959: das vorhandene Aufräumen (work_aufraeumen.runde – darin platte.sicherungen_rotieren) unverändert an der Stelle; die
    Wirkung ist das Protokoll. Fremdes im Archiv kommt dazu – nur gelistet. Fertig: aufgehoben; ein Teil gescheitert: rot."""
    from . import work_aufraeumen
    try:
        erg = work_aufraeumen.runde(con)
        p = aufraeumung_protokoll(erg)
        p["fremd"] += [{"was": f, "grund": work_aufraeumen.AUSSEN} for f in _archiv_fremd()]
    except Exception as x:                               # noqa: BLE001 – rot mit Grund, der Haltepunkt bleibt stehen
        _wirkung(con, pid, h["id"], "rot", text=f"{type(x).__name__}: {x}"[:300])
        return f"Haltepunkt {h['id']}: Aufräumung rot ({x})"
    kurz = f"{len(p['geloescht'])} gelöscht, {p['bytes'] / 2 ** 30:.2f} GB; {len(p['fremd'])} fremd (bleibt)"
    if p["fehler"]:
        _wirkung(con, pid, h["id"], "rot", text=("; ".join(p["fehler"]) + f" – {kurz}")[:300], **p)
        return f"Haltepunkt {h['id']}: Aufräumung rot ({'; '.join(p['fehler'])})"
    _wirkung(con, pid, h["id"], "gruen", text=kurz, **p)
    _selbst_weiter(con, pid, h["id"], "Aufräumung fertig")
    return f"Haltepunkt {h['id']}: Aufräumung fertig ({kurz}) – aufgehoben"


def _pause(con, pid, h, jetzt=None):
    """Pause für alles über pause.py mit dem Ende des Haltepunkts (ab jetzt). Ist schon eine Pause an, wartet er auf die nächste Runde."""
    from . import kern, pause
    if pause.aktuell(con, pid):
        return None
    bis = bis_iso(h.get("bis"), jetzt)
    if bis <= (jetzt or _jetzt_dt()).strftime("%Y-%m-%dT%H:%M:%SZ"):
        _selbst_weiter(con, pid, h["id"], f"Ende {bis[11:16]} UTC schon vorbei")
        return f"Haltepunkt {h['id']}: Pause – Ende schon vorbei, aufgehoben"
    von = h.get("von") if h.get("von") and kern.ist_lead(con, pid, h["von"]) else (kern.lead(con, pid) or kern.ENTWICKLER)
    wo = _wo(h["stelle"])
    pause.an(con, pid, von, bis=bis, grund=f"Haltepunkt: Pause hinter {wo}", haltepunkt=h["id"])
    _wirkung(con, pid, h["id"], "an", bis=bis)
    return f"Haltepunkt {h['id']}: Pause an bis {bis[11:16]} UTC"


def wirken(con, pid, plan, fertig=(), pfad=None, jetzt=None):
    """Vom Dienst je Runde und Projekt: erreichte Haltepunkte mit Wirkung tun ihre Arbeit.
      backup   – erreicht, noch nicht gesichert → sichern (grün: aufgehoben, rot: bleibt rot),
      volltest – erreicht → Volltest (pfad: im Faden); rot → zurückgerollt? aufgehoben; main weiter? neuer Volltest (grün: behoben),
      pause    – erreicht → pause.an mit bis; ist die Pause schon vorbei, ohne dass pause.aus es vermerkte → gelaufen,
      aufraeumung – (A2959) erreicht, noch nicht gelaufen → Aufräumen mit Protokoll (fertig: aufgehoben, rot: bleibt rot).
    Rückgabe: Zeilen fürs Protokoll."""
    from . import pause
    aus = []
    for h in zustaende(plan, lesen(con, pid), fertig):
        if h["art"] not in WIRKUNGEN or h["zustand"] not in (ERREICHT, ROT):
            continue
        w = h.get("wirkung") or {}
        z = None
        if h["art"] == "backup" and not w:
            z = _backup(con, pid, h)
        elif h["art"] == "aufraeumung" and not w:
            z = _aufraeumung(con, pid, h)
        elif h["art"] == "volltest":
            if h["zustand"] == ERREICHT and (not w or w.get("ergebnis") == "laeuft" and not _rechnet(h["id"])):
                z = _volltest_starten(con, pid, h, pfad)
            elif h["zustand"] == ROT and not _rechnet(h["id"]):
                versionen = zurueckgerollt(con, pid, w["fehlerweg"]) if w.get("fehlerweg") else None
                if versionen:
                    _selbst_weiter(con, pid, h["id"], f"zurückgerollt ({', '.join(versionen)})")
                    z = f"Haltepunkt {h['id']}: Volltest rot – zurückgerollt, aufgehoben"
                else:
                    stand = _stand_oder_none(con, pid)
                    if stand and stand != w.get("sha"):  # main ist weiter (Reparatur?) – neuer Volltest
                        z = _volltest_starten(con, pid, h, pfad)
        elif h["art"] == "pause":
            if not w:
                z = _pause(con, pid, h, jetzt)
            elif w.get("ergebnis") == "an":
                p = pause.aktuell(con, pid)
                if not p or p.get("haltepunkt") != h["id"]:
                    _selbst_weiter(con, pid, h["id"], "Pause vorbei")
                    z = f"Haltepunkt {h['id']}: Pause vorbei – aufgehoben"
        if z:
            aus.append(z)
    return aus
