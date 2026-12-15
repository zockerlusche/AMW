"""Überwachung: Projekt-Server und Stillstand (→ doc/ausbau.md §2).

- Server: Ein Projekt meldet seine Dienste an (Name, Port, Startbefehl, Ordner, Zuständiger, Neustart ja/nein). Der
  Wächter prüft in jeder Aufsichtsrunde, ob der Port antwortet. Fällt einer aus, meldet er es dem Zuständigen und den
  Leads; mit Neustart startet er ihn selbst – erst wenn er zwei Runden in Folge aus war (ein Agent, der gerade selbst
  neu startet, kommt so nicht ins Gehege), höchstens NEUSTARTS_JE_STUNDE Mal je Stunde, danach nur noch Meldung.
  Anlass: ein Projekt-Server fiel stundenlang unbemerkt aus.
- Stillstand: Weckruf seit stillstand_min unbeantwortet; Lauf länger als erwartet (doppelte Angabe, sonst
  lauf_ohne_angabe_min).
- Leerlauf (A2671/A2672, Marcel 08.12. 05:27 „Notgroschen“): kein Coder und kein Headless hat ein laufendes Paket, es gibt offene
  Pakete in aktiven Meilensteinen, und keine Systemsperre greift (Wochenlimit-Halt, Pause, Wartung, grüne Pakete vor dem Live, Platte
  rot, Ausfall, Projekt aus). Gilt das seit LEERLAUF_MIN: Stufe 1 – die AMW löst selbst, was keinen offenen Grund hat
  (stillstand.loesen, ohne Tokens). Läuft LEERLAUF_MIN später immer noch nichts: Stufe 2 – auftrag an den Lead mit den Fakten
  (Pakete, Zustand, worauf sie warten, freie Agenten). Nach weiteren LEERLAUF_MENSCH_MIN: Stufe 3 – Frage unter „Für dich“ (die Frage
  meldet das Handy). Je Leerlauf jede Stufe einmal; läuft wieder etwas oder greift eine Sperre, endet er (plan_ereignis „leerlauf“).
- Teil-Leerlauf (A2951, Marcel 13.12. 09:24 „Die AMW verteilt, nicht der Lead“): läuft etwas, ist aber ein Headless-Platz oder Agent
  frei und liegen Pakete offen (keine Sperre), nach LEERLAUF_MIN nur Stufe 1 – je Lage einmal (plan_ereignis „leerlauf_teil“).
- Leerlauf mit Pool (A2727, Marcel 09.12. 06:42): nichts läuft, nichts aktiv Eingestuftes ist offen, aber der Pool hat Arbeit
  (arbeitsliste.pool, wartet/blockiert) und mindestens ein Agent ist frei – nach LEERLAUF_MIN genau eine Meldung an den Lead mit
  Pool-Liste und freien Agenten; je Pool-Stand einmal (plan_ereignis „leerlauf_pool“). Die AMW zieht nichts aus dem Pool.

Der Startbefehl kommt nur über die Kommandozeile am PC in die Datenbank – nie über die Brücke des TL oder die
Online-Seite (sonst könnte von außen ein Befehl auf diesem PC landen).
"""
import json
import os
import re
import socket
import subprocess
import time

from . import db, kern

NEUSTARTS_JE_STUNDE = 3
STILLSTAND_MIN = 30
LAUF_OHNE_ANGABE_MIN = 90
FREIGABE_MIN = 2           # Agent hängt an einer Berechtigungsabfrage
KONTEXT_GRENZE = 90        # % des Kontextfensters
LIMIT_GRENZE = 90          # % der 5-Stunden-Grenze
LEERLAUF_MIN = 15          # A2672: so lange nichts läuft (ohne Sperre) → Stufe 1, dieselbe Zeit danach → Stufe 2
LEERLAUF_MENSCH_MIN = 30   # nach Stufe 2 so lange → Stufe 3 (Für dich)
LEERLAUF = "leerlauf"      # plan_ereignis {"stufe": 0|1|2|3|"ende", "seit"[, "grund"]}
LEERLAUF_POOL = "leerlauf_pool"   # A2727: plan_ereignis {"stand": [A…], "seit", "gemeldet": bool} – je Pool-Stand eine Meldung
LEERLAUF_TEIL = "leerlauf_teil"   # A2951: plan_ereignis {"stand": [A…], "seit", "geloest"} – Stufe 1 bei teilweisem Betrieb, je Lage einmal


def _sek(utc):
    return db.utc_sek(utc)


def _einstellung(con, pid, schluessel, vorgabe):
    r = con.execute("SELECT einstellungen FROM projekt WHERE id = ?", (pid,)).fetchone()
    try:
        return float(json.loads(r["einstellungen"] or "{}").get(schluessel, vorgabe))
    except (TypeError, ValueError):
        return vorgabe


def _leads(con, pid):
    return [r["kennung"] for r in con.execute("SELECT kennung FROM agent WHERE projekt_id = ? AND rolle = 'lead'", (pid,))]


# --- Server --------------------------------------------------------------------------------------

def server_anmelden(con, pid, von, name, port, startbefehl=None, ordner=None, neustart=False, zustaendig=None):
    name = (name or "").strip()
    if not name or len(name) > 40:
        raise kern.AmwFehler("Name: 1–40 Zeichen")
    try:
        port = int(port)
    except (TypeError, ValueError):
        raise kern.AmwFehler("Port: Zahl") from None
    if not 1 <= port <= 65535:
        raise kern.AmwFehler("Port: 1–65535")
    if neustart and not startbefehl:
        raise kern.AmwFehler("Neustart braucht einen Startbefehl (--start)")
    if ordner and not os.path.isdir(ordner):
        raise kern.AmwFehler(f"Ordner {ordner} gibt es nicht")
    zustaendig = zustaendig or von
    kern.empfaenger(con, pid, zustaendig, "")            # prüft die Kennung
    with db.schreiben(con):
        t = db.jetzt()
        alt = con.execute("SELECT id FROM server WHERE projekt_id = ? AND name = ?", (pid, name)).fetchone()
        if alt:
            con.execute("UPDATE server SET port = ?, startbefehl = ?, ordner = ?, neustart = ?, zustaendig = ?, aktiv = 1,"
                        " zustand = 'unbekannt', geaendert_utc = ? WHERE id = ?",
                        (port, startbefehl, ordner, int(neustart), zustaendig, t, alt["id"]))
            return "geändert"
        db.einfuegen(con, "server", projekt_id=pid, name=name, port=port, startbefehl=startbefehl, ordner=ordner,
                     neustart=int(neustart), zustaendig=zustaendig, angelegt_utc=t)
        return "angelegt"


def server_abmelden(con, pid, von, name):
    with db.schreiben(con):
        n = con.execute("UPDATE server SET aktiv = 0, geaendert_utc = ? WHERE projekt_id = ? AND name = ? AND aktiv = 1",
                        (db.jetzt(), pid, name)).rowcount
    if not n:
        raise kern.AmwFehler(f"Server „{name}“ ist nicht angemeldet")


def antwortet(port, host="127.0.0.1", warten_s=2.0):
    try:
        with socket.create_connection((host, port), timeout=warten_s):
            return True
    except OSError:
        return False


def starten(s):
    """Startet den Server losgelöst vom Wächter (läuft weiter, wenn der Wächter neu startet). Ausgabe ins Protokoll.
    Rückgabe: der Prozess (lokale KIs merken sich PID und Startzeit, um nur selbst Gestartetes wieder zu beenden)."""
    log = os.path.join(os.path.dirname(db.db_pfad()), f"server-{s['name']}.log")
    with open(log, "a", encoding="utf-8") as f:
        f.write(f"\n--- {db.jetzt()} Neustart durch den AMW-Dienst: {s['startbefehl']}\n")
        f.flush()
        flags = 0
        for name in ("DETACHED_PROCESS", "CREATE_NEW_PROCESS_GROUP", "CREATE_NO_WINDOW"):
            flags |= getattr(subprocess, name, 0)
        if flags & getattr(subprocess, "CREATE_NO_WINDOW", 0) and flags & getattr(subprocess, "DETACHED_PROCESS", 0):
            flags &= ~subprocess.CREATE_NO_WINDOW            # beide zusammen verbietet Windows
        return subprocess.Popen(s["startbefehl"], cwd=s["ordner"] or None, stdout=f, stderr=subprocess.STDOUT,
                                stdin=subprocess.DEVNULL, creationflags=flags, close_fds=True)


def server_pruefen(con, pid, pruefen=antwortet, start=starten):
    """Eine Aufsichtsrunde für alle angemeldeten Server. Rückgabe: Liste kurzer Ereignistexte (fürs Protokoll)."""
    ereignisse = []
    for s in con.execute("SELECT * FROM server WHERE projekt_id = ? AND aktiv = 1 ORDER BY id", (pid,)).fetchall():
        lebt = pruefen(s["port"])
        neu, t = ("laeuft" if lebt else "aus"), db.jetzt()
        an = ",".join(dict.fromkeys([s["zustaendig"], *_leads(con, pid)]))
        with db.schreiben(con):
            con.execute("UPDATE server SET geprueft_utc = ? WHERE id = ?", (t, s["id"]))
            if neu != s["zustand"]:
                con.execute("UPDATE server SET zustand = ?, seit_utc = ? WHERE id = ?", (neu, t, s["id"]))
                if neu == "aus":
                    con.execute("UPDATE server SET ausfaelle = ausfaelle + 1 WHERE id = ?", (s["id"],))
                    kern._posten(con, pid, "AMW", an, "meldung", f"Server {s['name']} (Port {s['port']}) ist AUS",
                                 "Der Dienst startet ihn in der nächsten Runde neu." if s["neustart"] else
                                 "Kein automatischer Neustart angemeldet – bitte selbst starten.")
                    ereignisse.append(f"{s['name']} aus")
                elif s["zustand"] == "aus":
                    kern._posten(con, pid, "AMW", an, "info", f"Server {s['name']} (Port {s['port']}) läuft wieder")
                    ereignisse.append(f"{s['name']} wieder da")
        if lebt or not s["neustart"] or s["zustand"] != "aus":
            continue                                     # erst nach der zweiten Runde „aus“ neu starten
        jetzt = time.time()
        versuche = [x for x in json.loads(s["neustarts"] or "[]") if jetzt - x < 3600]
        if len(versuche) >= NEUSTARTS_JE_STUNDE:
            if len(versuche) == NEUSTARTS_JE_STUNDE:      # Grenze einmal melden
                versuche.append(jetzt)
                with db.schreiben(con):
                    con.execute("UPDATE server SET neustarts = ? WHERE id = ?", (json.dumps(versuche), s["id"]))
                    kern._posten(con, pid, "AMW", an, "meldung",
                                 f"Server {s['name']}: {NEUSTARTS_JE_STUNDE} Neustarts in einer Stunde – ich höre auf",
                                 f"Bitte selbst ansehen; Protokoll: daten/server-{s['name']}.log")
                ereignisse.append(f"{s['name']} Neustart-Grenze")
            continue
        try:
            start(s)
            text = None
        except OSError as e:
            text = f"{type(e).__name__}: {e}"
        versuche.append(jetzt)
        with db.schreiben(con):
            con.execute("UPDATE server SET neustarts = ?, letzter_neustart_utc = ? WHERE id = ?",
                        (json.dumps(versuche), db.jetzt(), s["id"]))
            kern._posten(con, pid, "AMW", an, "info" if not text else "meldung",
                         f"Server {s['name']}: Neustart {'versucht' if not text else 'FEHLGESCHLAGEN'} ({len(versuche)}. in dieser Stunde)",
                         text or f"Befehl: {s['startbefehl']} · Protokoll: daten/server-{s['name']}.log")
        ereignisse.append(f"{s['name']} Neustart" + (" fehlgeschlagen" if text else ""))
    return ereignisse


# --- Warnungen (Workbench, Wächter) --------------------------------------------------------------

def _lauf_zweck(beschreibung, aufgabe):
    """A2698 (TH156 Regel 1): kurzer Zweck eines Laufs für den Leitstand – ohne L-Nummern und ohne die eigene A-Nummer vorn
    (die nennt die Seite als „Testlauf A…“), höchstens 50 Zeichen."""
    s = re.sub(r"(?<![\w-])L\d+\b[:,]?", "", beschreibung or "")
    if aufgabe:
        s = re.sub(rf"^\s*A{aufgabe}\b[:,]?", "", s)
    s = " ".join(s.split()).strip(" :,–-")
    return s if len(s) <= 50 else s[:49].rstrip() + "…"


def _fehler_empfaenger(con, pid, kennung):
    """A2853 (Marcel 12.12., TL #46628): Wer die Warnung „Abbruch mit Fehler“ bekommt – der Lead des Projekts; ist die betroffene
    Sitzung der Lead selbst, gibt es keinen Lead oder gilt ein Halt (Wochenlimit-Halt oder Halt für den Lead): der Mensch. Sonst
    weckt die Warnung eine Sitzung, die gerade nicht kann (Rückkopplung)."""
    from . import limithalt
    lead = kern.lead(con, pid)
    if not lead or lead == kennung or kern.ist_lead(con, pid, kennung) or limithalt.aktive(con, pid) or kern.halt_gilt(con, pid, lead):
        return kern.ENTWICKLER
    return lead


def warnungen(con, pid, jetzt=None):
    """Was gerade nicht stimmt: Server aus, Weckruf unbeantwortet, Lauf überfällig. Liste von
    {"art", "schluessel", "text", "an"} – schluessel bleibt gleich, solange der Zustand besteht."""
    jetzt = jetzt or time.time()
    aus = []
    for s in con.execute("SELECT name, port, seit_utc, zustaendig FROM server WHERE projekt_id = ? AND aktiv = 1"
                         " AND zustand = 'aus'", (pid,)):
        aus.append({"art": "server", "schluessel": f"server:{s['name']}:{s['seit_utc']}", "an": s["zustaendig"],
                    "text": f"Server {s['name']} (Port {s['port']}) ist aus seit {s['seit_utc']}"})
    grenze = _einstellung(con, pid, "stillstand_min", STILLSTAND_MIN) * 60
    for r in con.execute(
            "SELECT e.agent, min(e.geweckt_utc) AS seit, count(*) AS n, min(e.nachricht_id) AS erste FROM empfang e"
            " JOIN nachricht n ON n.id = e.nachricht_id JOIN agent a ON a.kennung = e.agent AND a.projekt_id = n.projekt_id"
            " WHERE n.projekt_id = ? AND e.status = 'offen' AND e.geweckt_utc IS NOT NULL AND a.soll = 'an'"
            " AND EXISTS (SELECT 1 FROM sitzung s WHERE s.agent_id = a.id AND s.zustand = 'aktiv')"
            # wer seit dem Weckruf etwas gemeldet hat, lebt – nur nicht abgehakt (alte Weckprobe o. Ä.)
            " AND NOT EXISTS (SELECT 1 FROM nachricht m WHERE m.projekt_id = n.projekt_id AND m.von = e.agent"
            "   AND m.zeit_utc >= e.geweckt_utc)"
            " GROUP BY e.agent", (pid,)):
        if jetzt - _sek(r["seit"]) >= grenze:
            aus.append({"art": "stillstand", "schluessel": f"still:{r['agent']}:{r['erste']}", "an": r["agent"],
                        "text": f"{r['agent']} reagiert nicht: {r['n']} Benachrichtigung(en) unbeantwortet seit "
                                f"{int((jetzt - _sek(r['seit'])) // 60)} min (ab #{r['erste']})"})
    for s in con.execute(
            "SELECT s.id, a.kennung, s.ereignis, s.ereignis_text, s.ereignis_utc, s.kontext_prozent, s.limit_5h, s.status_utc"
            " FROM sitzung s JOIN agent a ON a.id = s.agent_id WHERE a.projekt_id = ? AND s.zustand = 'aktiv'", (pid,)):
        if s["ereignis"] == "wartet_freigabe" and jetzt - _sek(s["ereignis_utc"]) >= FREIGABE_MIN * 60:
            aus.append({"art": "freigabe", "schluessel": f"freigabe:{s['id']}:{s['ereignis_utc']}", "an": s["kennung"],
                        "text": f"{s['kennung']} wartet seit {int((jetzt - _sek(s['ereignis_utc'])) // 60)} min auf eine Freigabe"
                                " im eigenen Fenster" + (f": {s['ereignis_text']}" if s["ereignis_text"] else "")})
        if s["ereignis"] == "fehler":                 # A2853: einmal je Sitzung und Fehlerart, nie an die betroffene Sitzung
            fehlerart = s["ereignis_text"] or "unbekannt"
            aus.append({"art": "fehler", "schluessel": f"fehler:{s['id']}:{fehlerart}", "an": _fehler_empfaenger(con, pid, s["kennung"]),
                        "text": f"{s['kennung']}: Abbruch mit Fehler ({fehlerart}) – arbeitet erst nach neuer Eingabe weiter"})
        frisch = s["status_utc"] and jetzt - _sek(s["status_utc"]) < 1800
        if frisch and (s["kontext_prozent"] or 0) >= KONTEXT_GRENZE:
            aus.append({"art": "kontext", "schluessel": f"kontext:{s['id']}", "an": s["kennung"],
                        "text": f"{s['kennung']}: Kontext zu {s['kontext_prozent']:.0f} % voll – Kompaktierung steht bevor"})
        if frisch and (s["limit_5h"] or 0) >= LIMIT_GRENZE:
            aus.append({"art": "limit", "schluessel": f"limit:{s['id']}:{int(s['limit_5h'] // 5)}", "an": s["kennung"],
                        "text": f"{s['kennung']}: 5-Stunden-Grenze zu {s['limit_5h']:.0f} % ausgeschöpft"})
    ohne = _einstellung(con, pid, "lauf_ohne_angabe_min", LAUF_OHNE_ANGABE_MIN)
    for l in con.execute("SELECT id, agent, beschreibung, start_utc, erwartet_min, aufgabe_id FROM lauf WHERE projekt_id = ?"
                         " AND status = 'laeuft' AND start_utc IS NOT NULL", (pid,)):
        soll = (l["erwartet_min"] * 2) if l["erwartet_min"] else ohne
        dauer = (jetzt - _sek(l["start_utc"])) / 60
        if dauer >= soll:
            aus.append({"art": "lauf", "schluessel": f"lauf:{l['id']}", "an": l["agent"],    # lauf/min/erwartet: Wert im Leitstand (A2374)
                        "lauf": l["id"], "min": int(dauer), "erwartet": l["erwartet_min"],
                        "aufgabe": l["aufgabe_id"], "zweck": _lauf_zweck(l["beschreibung"], l["aufgabe_id"]),   # A2698: ohne L-Nummer
                        "text": f"Lauf L{l['id']} von {l['agent']} läuft seit {int(dauer)} min"
                                + (f" (erwartet {l['erwartet_min']:g})" if l["erwartet_min"] else "") + f": {l['beschreibung'][:80]}"})
    from . import ablehnung                           # A2673: eine Ablehnung ist eine Warnung, bis ein Berechtigter den Fall gelöst hat
    for f in ablehnung.offene(con, pid):
        bei = {"absender": f["absender"], "mensch": "Mensch"}.get(f["weg"]) or f["weg"].split(":", 1)[-1]
        aus.append({"art": "abgelehnt", "schluessel": f"abgelehnt:{f['nachricht']}", "an": f["absender"],
                    "text": f"{f['von']} hat abgelehnt: „{f['kurz'][:80]}“ – liegt bei {bei}"})
    from . import veroeffentlichung                   # A2679: Veröffentlichung nach dem Abschluss-Ja ging nicht – bis eine gelingt
    if (v := veroeffentlichung.warnung(con, pid)):
        aus.append({"art": "veroeffentlichung", "schluessel": f"veroeffentlichung:{v['bogen']}:{v['grund'][:40]}", "an": None,
                    "text": f"Veröffentlichung ging nicht: {v['grund']}"})
    return aus


# --- Leerlauf (A2671/A2672) ------------------------------------------------------------------------------


def leerlauf_sperre(con, pid):
    """Greift eine Systemsperre? → kurzer Grund, sonst None. Dann ist Stillstand gewollt – kein Leerlauf."""
    from . import limithalt, pause, waechter
    if limithalt.aktive(con, pid):
        return "Wochenlimit-Halt"
    if pause._letzte(con, pid):
        return "Pause"
    z = waechter.zustand()
    if z["pause"]:
        return "Ausfall" if z["pause"].get("ausfall") else "Pause nach Fehlserie"
    if z["wartung"]:
        return "Wartung"
    if waechter.live_wartet():
        return "grüne Pakete warten auf das Live"
    if waechter.platte_rot(con, pid):
        return "Platte rot"
    if kern.projekt_schalter(con, pid) == "aus":
        return "Projekt aus"
    return None


def leerlauf_lage(con, pid):
    """{"laeuft": [A…], "offen": [{"id", "titel", "status", "agent", "zustand"}], "beim_menschen": [A…]} – laufende und offene Pakete
    in aktiven Meilensteinen. A2702: was nur noch auf den Menschen wartet (offener Wartegrund an den Entwickler) oder einem Chat-Agenten
    gehört bzw. auf ihn wartet, zählt nicht als offen, sondern unter beim_menschen – das stößt kein Agent an. A2722: wer auf seinen eigenen
    laufenden Lauf wartet, steht unter laeuft; Nachfolger, die nur an laufenden Paketen hängen, unter folgt. A3018: Nachfolger, die nur
    an Paketen unter beim_menschen hängen (auch über eine Kette), stehen selbst unter beim_menschen."""
    from . import arbeitspaket, wartegrund
    laeuft = [r[0] for r in con.execute(
        "SELECT a.id FROM aufgabe a LEFT JOIN paket k ON k.aufgabe_id = a.id WHERE a.projekt_id = ? AND (a.status = 'laeuft'"
        f" OR (k.art = 'p' AND k.zustand IN ({','.join('?' * len(arbeitspaket.ARBEITET_P))})))", (pid, *arbeitspaket.ARBEITET_P))]
    # A2722: wartet ein Paket auf seinen eigenen Lauf (offener Grund L…, Lauf angemeldet oder laufend), läuft es – eine Abfrage für alle
    laeuft += [r[0] for r in con.execute(
        "SELECT DISTINCT w.aufgabe_id FROM wartegrund w JOIN lauf l ON l.id = CAST(substr(w.bezug, 2) AS INTEGER) WHERE w.projekt_id = ?"
        " AND w.art = 'lauf' AND w.erledigt_utc IS NULL AND l.status IN ('angemeldet', 'laeuft')", (pid,)) if r[0] not in laeuft]
    offen = [dict(r) for r in con.execute(
        "SELECT a.id, a.titel, a.status, a.agent, k.zustand FROM aufgabe a JOIN bogen b ON b.id = a.bogen_id"
        " LEFT JOIN paket k ON k.aufgabe_id = a.id WHERE a.projekt_id = ? AND b.status = 'aktiv' AND a.einstufung = 'aktiv'"
        " AND a.status IN ('wartet', 'blockiert') ORDER BY a.id", (pid,))]
    chat = wartegrund.chat_agenten(con, pid)
    mensch = [a["id"] for a in offen if a["agent"] in chat or wartegrund.beim_menschen(con, pid, a["id"], chat)]
    # A3018: wessen offene Gründe nur Pakete sind, die (transitiv) beim Menschen stehen, steht selbst dort – wiederholt bis stabil;
    # jede Runde fügt nur hinzu, also endet es auch bei Zyklen
    neu = True
    while neu:
        neu = [a["id"] for a in offen if a["id"] not in mensch and a["id"] not in laeuft and (g := wartegrund.offene(con, a["id"]))
               and all(x["art"] == "aufgabe" and str(x["bezug"])[1:].isdigit() and int(str(x["bezug"])[1:]) in mensch for x in g)]
        mensch += neu
    offen = [a for a in offen if a["id"] not in mensch and a["id"] not in laeuft]
    # A2722: ein Nachfolger, dessen offene Gründe nur Pakete sind, die gerade laufen, ist kein Leerlauf
    folgt = [a["id"] for a in offen if (g := wartegrund.offene(con, a["id"])) and all(
        x["art"] == "aufgabe" and str(x["bezug"])[1:].isdigit() and int(str(x["bezug"])[1:]) in laeuft for x in g)]
    return {"laeuft": laeuft, "offen": [a for a in offen if a["id"] not in folgt], "beim_menschen": mensch, "folgt": folgt}


def _leerlauf_letzt(con, pid):
    r = con.execute("SELECT text FROM plan_ereignis WHERE projekt_id = ? AND art = ? ORDER BY id DESC LIMIT 1", (pid, LEERLAUF)).fetchone()
    try:
        return json.loads(r[0] or "{}") if r else None
    except ValueError:
        return None


def _leerlauf_merken(con, pid, **d):
    with db.schreiben(con):
        db.einfuegen(con, "plan_ereignis", projekt_id=pid, zeit_utc=db.jetzt(), von="AMW", art=LEERLAUF, text=json.dumps(d, ensure_ascii=False))


def _leerlauf_fakten(con, pid, offen):
    from . import stillstand, verteilen
    zeilen = []
    for a in offen[:20]:
        warum = stillstand.warum(con, pid, a["id"])
        zeilen.append(f"- A{a['id']} „{(a['titel'] or '')[:60]}“ – {a['zustand'] or a['status']}" + (f", {a['agent']}" if a["agent"] else "")
                      + (f": {'; '.join(warum)}" if warum else ": kein Grund bekannt"))
    try:
        frei = [k for k, _ in verteilen.freie_agenten(con, pid)]
    except Exception:                                   # noqa: BLE001 – ohne Sitzungsdaten keine Liste
        frei = []
    return zeilen, frei


def leerlauf(con, pid, jetzt=None):
    """Eine Runde Leerlauf für ein Projekt (siehe Kopf). Rückgabe: Sätze für das Protokoll."""
    from . import menschfrage, stillstand
    jetzt = jetzt or time.time()
    letzt = _leerlauf_letzt(con, pid) or {}
    offen_phase = bool(letzt) and letzt.get("stufe") != "ende"
    lage = leerlauf_lage(con, pid)
    sperre = leerlauf_sperre(con, pid)
    if lage["laeuft"] or not lage["offen"] or sperre:
        if offen_phase:
            _leerlauf_merken(con, pid, stufe="ende", seit=letzt.get("seit"),
                             grund="läuft wieder" if lage["laeuft"] else (sperre or "nichts offen"))
        return leerlauf_teil(con, pid, lage, sperre, jetzt) + leerlauf_pool(con, pid, lage, sperre, jetzt)
    if not offen_phase:
        _leerlauf_merken(con, pid, stufe=0, seit=db.jetzt())
        return []
    seit, stufe = letzt.get("seit"), letzt.get("stufe")
    still_min = (jetzt - _sek(seit)) / 60
    aus = []
    if stufe == 0 and still_min >= LEERLAUF_MIN:
        geloest = stillstand.loesen(con, pid)
        _leerlauf_merken(con, pid, stufe=1, seit=seit, geloest=geloest)
        aus.append(f"Leerlauf seit {int(still_min)} min – Stufe 1: " + ("; ".join(geloest) if geloest else "nichts ohne Grund"))
    elif stufe == 1 and still_min >= 2 * LEERLAUF_MIN:
        lead = kern.lead(con, pid) or kern.ENTWICKLER
        zeilen, frei = _leerlauf_fakten(con, pid, lage["offen"])
        text = (f"Seit {int(still_min)} min läuft in diesem Projekt nichts, obwohl {len(lage['offen'])} Pakete offen sind und keine Sperre"
                " greift. Was ohne Grund lag, hat die AMW schon wieder startklar gesetzt. Bitte prüfen und anstoßen:\n" + "\n".join(zeilen)
                + f"\nFreie Agenten: {', '.join(frei) or 'keiner'}\n"
                f"Ohne Bewegung fragt die AMW in {LEERLAUF_MENSCH_MIN} min den Menschen unter „Für dich“.")
        with db.schreiben(con):
            kern._posten(con, pid, "AMW", lead, "auftrag", f"Leerlauf seit {int(still_min)} min: nichts läuft, {len(lage['offen'])} Pakete offen",
                         text)
        _leerlauf_merken(con, pid, stufe=2, seit=seit, an=lead)
        aus.append(f"Leerlauf seit {int(still_min)} min – Stufe 2: auftrag an {lead}")
    elif stufe == 2 and still_min >= 2 * LEERLAUF_MIN + LEERLAUF_MENSCH_MIN:
        zeilen, frei = _leerlauf_fakten(con, pid, lage["offen"])
        fid = menschfrage.stellen(
            con, pid, LEERLAUF, f"Seit {int(still_min)} min läuft nichts – {len(lage['offen'])} Pakete offen, der Lead hat nicht angestoßen",
            [("A", "Alles beim Lead neu starten – die AMW setzt die Pakete startklar und verteilt sie"),
             ("B", "So lassen – ich sehe selbst nach")],
            "A", ("Keine Sperre greift (kein Wochenlimit, keine Pause, keine Wartung). " + " ".join(zeilen[:5]))[:600]
            + (f" Freie Agenten: {', '.join(frei)}." if frei else ""), daten={"seit": seit})
        _leerlauf_merken(con, pid, stufe=3, seit=seit, frage=fid)
        aus.append(f"Leerlauf seit {int(still_min)} min – Stufe 3: Frage F{fid}")
    return aus


def _platz_oder_agent_frei(con, pid):
    """A2951: ein Headless-Platz ohne Paket oder ein freier Agent (verteilen.freie_agenten)."""
    from . import disponent, platz, verteilen
    try:
        belegt = disponent.belegte_plaetze(con, pid)
        if any(p["nr"] not in belegt for p in platz.plaetze(con, pid)):
            return True
    except Exception:                                   # noqa: BLE001 – ohne Platz-Einstellung zählen nur die Agenten
        pass
    try:
        return bool(verteilen.freie_agenten(con, pid))
    except Exception:                                   # noqa: BLE001 – ohne Sitzungsdaten kein freier Agent
        return False


def leerlauf_teil(con, pid, lage, sperre, jetzt):
    """A2951 (Marcel 13.12. 09:24): etwas läuft, aber ein Headless-Platz oder Agent ist frei und Pakete liegen offen, keine Sperre –
    nach LEERLAUF_MIN Stufe 1 (stillstand.loesen), je Lage (offene Pakete) einmal. Stufe 2/3 nur im vollen Leerlauf (leerlauf).
    plan_ereignis LEERLAUF_TEIL {"stand": [A…] | None, "seit", "geloest"}. Rückgabe: Sätze für das Protokoll."""
    from . import stillstand
    stand = sorted(a["id"] for a in lage["offen"]) if lage["laeuft"] and lage["offen"] and not sperre else []
    letzt = _teil_letzt(con, pid)
    if not stand or not _platz_oder_agent_frei(con, pid):
        if letzt and letzt.get("stand") is not None:
            _teil_merken(con, pid, stand=None, seit=None, geloest=None)                  # Lage vorbei
        return []
    if not letzt or letzt.get("stand") != stand:
        _teil_merken(con, pid, stand=stand, seit=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(jetzt)), geloest=None)
        return []
    if letzt.get("geloest") is not None or (jetzt - _sek(letzt["seit"])) / 60 < LEERLAUF_MIN:
        return []
    geloest = stillstand.loesen(con, pid)
    _teil_merken(con, pid, stand=stand, seit=letzt["seit"], geloest=geloest)
    return [f"Teil-Leerlauf seit {int((jetzt - _sek(letzt['seit'])) / 60)} min (Platz oder Agent frei) – Stufe 1: "
            + ("; ".join(geloest) if geloest else "nichts ohne Grund")]


def _teil_letzt(con, pid):
    r = con.execute("SELECT text FROM plan_ereignis WHERE projekt_id = ? AND art = ? ORDER BY id DESC LIMIT 1", (pid, LEERLAUF_TEIL)).fetchone()
    try:
        return json.loads(r[0] or "{}") if r else None
    except ValueError:
        return None


def _teil_merken(con, pid, **d):
    with db.schreiben(con):
        db.einfuegen(con, "plan_ereignis", projekt_id=pid, zeit_utc=db.jetzt(), von="AMW", art=LEERLAUF_TEIL, text=json.dumps(d, ensure_ascii=False))


def _pool_letzt(con, pid, nur_gemeldet=False):
    for r in con.execute("SELECT text FROM plan_ereignis WHERE projekt_id = ? AND art = ? ORDER BY id DESC", (pid, LEERLAUF_POOL)):
        try:
            d = json.loads(r[0] or "{}")
        except ValueError:
            continue
        if not nur_gemeldet or d.get("gemeldet"):
            return d
    return None


def leerlauf_pool(con, pid, lage, sperre, jetzt):
    """A2727: nichts läuft, nichts aktiv Eingestuftes offen, keine Sperre – aber Arbeit im Pool und ein Agent frei: nach LEERLAUF_MIN
    eine Meldung an den Lead (Pool-Liste, freie Agenten), je Pool-Stand einmal. Rückgabe: Sätze für das Protokoll."""
    from . import arbeitsliste, verteilen
    pool = [a for a in arbeitsliste.pool(con, pid) if a["status"] in ("wartet", "blockiert")] if not (lage["laeuft"] or lage["offen"] or sperre) else []
    try:
        frei = [k for k, _ in verteilen.freie_agenten(con, pid)] if pool else []
    except Exception:                                   # noqa: BLE001 – ohne Sitzungsdaten kein freier Agent
        frei = []
    letzt = _pool_letzt(con, pid)
    if not pool or not frei:
        if letzt and letzt.get("stand") is not None:
            _pool_merken(con, pid, stand=None, seit=None, gemeldet=False)            # Lage vorbei
        return []
    stand = sorted(a["id"] for a in pool)
    if not letzt or letzt.get("stand") != stand:
        gemeldet = (_pool_letzt(con, pid, nur_gemeldet=True) or {}).get("stand") == stand   # derselbe Stand wie gemeldet: nicht noch einmal
        _pool_merken(con, pid, stand=stand, seit=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(jetzt)), gemeldet=gemeldet)
        return []
    if letzt.get("gemeldet") or (jetzt - _sek(letzt["seit"])) / 60 < LEERLAUF_MIN:
        return []
    lead = kern.lead(con, pid) or kern.ENTWICKLER
    minuten = int((jetzt - _sek(letzt["seit"])) / 60)
    zeilen = [f"- A{a['id']} „{(a['titel'] or '')[:60]}“ – {a['status']}" + (f", {a['agent']}" if a["agent"] else "") for a in pool[:20]]
    text = (f"Seit {minuten} min läuft in diesem Projekt nichts und nichts Aktives ist offen – aber im Pool liegt Arbeit, und Agenten "
            "sind frei. Die AMW zieht nichts selbst aus dem Pool. Bitte einstufen oder zuteilen:\n" + "\n".join(zeilen)
            + (f"\n… und {len(pool) - 20} weitere" if len(pool) > 20 else "") + f"\nFreie Agenten: {', '.join(frei)}")
    with db.schreiben(con):
        kern._posten(con, pid, "AMW", lead, "meldung", f"Leerlauf: {len(pool)} im Pool, {len(frei)} Agent(en) frei – nichts läuft", text)
    _pool_merken(con, pid, stand=stand, seit=letzt["seit"], gemeldet=True)
    return [f"Leerlauf mit Pool seit {minuten} min: Meldung an {lead} ({len(pool)} im Pool, frei: {', '.join(frei)})"]


def _pool_merken(con, pid, **d):
    with db.schreiben(con):
        db.einfuegen(con, "plan_ereignis", projekt_id=pid, zeit_utc=db.jetzt(), von="AMW", art=LEERLAUF_POOL, text=json.dumps(d, ensure_ascii=False))


def leerlauf_beantwortet(con, pid, option, daten):
    """menschfrage: A → alle p-Pakete beim Lead startklar (auch mit echter Entscheidung – der Mensch hat entschieden)."""
    from . import arbeitspaket, stillstand
    if option != "A":
        return "Leerlauf: so gelassen"
    erg = []
    for p in stillstand.beim_lead(con, pid):
        arbeitspaket.zustand_setzen(con, pid, kern.ENTWICKLER, p["id"], "startklar", grund="Für dich: Leerlauf – neu starten")
        erg.append(f"A{p['id']}")
    return "Leerlauf: neu gestartet " + (", ".join(erg) if erg else "– nichts lag beim Lead")


class Waechter:
    """Im Wächter: Server prüfen und neue Warnungen einmal den Leads melden (gemerkt bis zum Neustart des Wächters)."""

    def __init__(self, con):
        self.con, self.gemeldet = con, set()

    def runde(self):
        ereignisse = []
        for p in self.con.execute("SELECT id FROM projekt").fetchall():
            ereignisse += server_pruefen(self.con, p["id"])
            try:                                          # A2672: Leerlauf als weitere Art – eigene Stufen, Gedächtnis in der DB
                ereignisse += leerlauf(self.con, p["id"])
            except Exception as e:                        # noqa: BLE001 – die anderen Warnungen laufen weiter
                ereignisse.append(f"Leerlauf P{p['id']}: {type(e).__name__}: {e}")
            for w in warnungen(self.con, p["id"]):
                if w["art"] in ("server", "frage", "abgelehnt", "veroeffentlichung") or w["schluessel"] in self.gemeldet:
                    continue                              # Server meldet server_pruefen selbst; eine Frage steht in „Für dich“ (A2532);
                    # eine Ablehnung weckt den Absender selbst und geht an den Berechtigten (A2673)
                self.gemeldet.add(w["schluessel"])
                an = (w["an"] if w["art"] == "fehler"    # A2853: Lead oder Mensch, nie die betroffene Sitzung
                      else ",".join(dict.fromkeys(_leads(self.con, p["id"]))))
                if an:
                    with db.schreiben(self.con):
                        # „läuft länger als erwartet“ ist ein Zustand, kein Auftrag: Info (weckt nicht, steht in der Workbench) – A1641
                        kern._posten(self.con, p["id"], "AMW", an, "info" if w["art"] == "lauf" else "meldung", "Achtung: " + w["text"])
                ereignisse.append(w["text"])
        return ereignisse
