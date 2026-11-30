"""Neues Projekt aus vorhandenem Bestand (A2110, TH160, Marcel 29.11.): ein Lese-Agent sichtet Projekt- und Arbeitsordner.

Ablauf (Modus a, ohne Rückfragen):
1. vorschau: die AMW liest die Ordner selbst (nur Namen und Größen, Texte für die Schätzung) und zeigt, was der Lese-Lauf
   bekommt und was er geschätzt kostet. Nichts wird geschrieben.
2. starten (nur nach dieser Vorschau, mit der gesehenen Schätzung): ein losgelöster Prozess meldet sich als leichter Lauf in der
   Lauf-Schlange an und startet einen frischen claude -p wie der Gegenleser – nur Lesen (Glob/Grep/Read, --restricted), in einem
   eigenen Ordner mit verzeichnis.md und Kopien der Texte. Er arbeitet nach der Vorlage amw/vorlagen/bestand-sichten.md und
   antwortet nur mit JSON (gefunden, themen[{name, quellen, text}], bestand[], fragen[]).
3. Die AMW prüft die Antwort (Schema; jede Datei muss im Verzeichnis stehen, sonst fällt der Punkt mit Grund heraus) und trägt
   Sichtungsbericht und Vorschlag ein. Die Seite zeigt beides.
4. bestaetigen (der Mensch oder der Co-Entwickler, mit Änderungen): erst dann legt die AMW die Themen an – je Thema einzeln mit
   seinen Quellen, als Vorlage des Leads (Gegenleser und Freigabe wie immer). Der Bestand wird ein Dokument und steht im
   Pflicht-Kontext der Agenten; umgewandelt wird nichts.

Die Ordner werden nur gelesen: nichts wird verschoben, geändert oder gelöscht.

Ereignisse (plan_ereignis, ohne Schemaänderung):
  bestand_sichtung    {"ordner", "arbeitsordner", "modell", "zeichen", "usd_geschaetzt", "von", "prozess"} – angestoßen
  bestand_gesichtet   {"sichtung", "bericht" | null, "verworfen", "usd", "lauf", "zeichen", "fehler"}       – fertig (auch Fehler)
  bestand_bestaetigt  {"sichtung", "themen": [{"id", "name", "fassung"}], "bestand", "dokument", "von"}   – bestätigt und angelegt
"""
import datetime
import json
import os
import statistics
import subprocess
import sys
import tempfile
import time

from . import db, kern

ANGESTOSSEN, FERTIG, BESTAETIGT = "bestand_sichtung", "bestand_gesichtet", "bestand_bestaetigt"
WURZEL = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VORLAGE = os.path.join(WURZEL, "amw", "vorlagen", "bestand-sichten.md")
TEXTE = (".md", ".markdown", ".txt")
AUSLASSEN = frozenset({".git", ".svn", ".hg", "node_modules", "__pycache__", ".venv", "venv", ".idea", ".vs", ".vscode", ".cache"})
DATEIEN_MAX = 5000               # mehr Einträge stehen nicht im Verzeichnis (gekürzt, steht dabei)
DATEI_ZEICHEN_MAX = 60_000       # je Text höchstens so viel als Kopie
ZEICHEN_MAX = 300_000            # alle Kopien zusammen
FRIST_S = 30 * 60
LAEUFT_H = 2
ARTEN_GEFUNDEN = ("konzepttext", "notiz", "asset", "unklar")
OHNE_FENSTER = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def _darf(con, pid, von):
    if not (kern.ist_lead(con, pid, von) or kern.ist_co(con, pid, von)):
        raise kern.AmwFehler("Einen Bestand sichten lassen dürfen der Lead, der Mensch und der Co-Entwickler des Projekts")


def _ordner(projektordner, arbeitsordner=None):
    """Absolute Ordner: Projektordner Pflicht, Arbeitsordner frei (darf im Projektordner liegen oder fehlen)."""
    p = (projektordner or "").strip().strip('"')
    if not p:
        raise kern.AmwFehler("Projektordner fehlt")
    p = os.path.realpath(os.path.abspath(p))
    if not os.path.isdir(p):
        raise kern.AmwFehler(f"Projektordner {projektordner} gibt es nicht")
    a = (arbeitsordner or "").strip().strip('"')
    if a:
        a = os.path.realpath(os.path.abspath(a if os.path.isabs(a) else os.path.join(p, a)))
        if not os.path.isdir(a):
            raise kern.AmwFehler(f"Arbeitsordner {arbeitsordner} gibt es nicht")
        if os.path.normcase(a) == os.path.normcase(p):
            a = None
    return p, a or None


def _lesen(pfad):
    with open(pfad, "rb") as f:
        roh = f.read(DATEI_ZEICHEN_MAX * 4 + 4)
    for kodierung in ("utf-8-sig", "cp1252"):
        try:
            return roh.decode(kodierung)
        except UnicodeDecodeError:
            continue
    return roh.decode("utf-8", errors="replace")


def verzeichnis(projektordner, arbeitsordner=None):
    """Was im Bestand liegt – nur gelesen. Rückgabe {"ordner", "arbeitsordner", "dateien": [{"pfad", "groesse", "text",
    "zeichen"?, "gekuerzt"?, "nicht_gelesen"?}], "gekuerzt", "zeichen"}. Pfade relativ mit Vorsilbe projekt/ bzw. arbeit/;
    liegt der Arbeitsordner im Projektordner, steht er nur unter arbeit/."""
    p, a = _ordner(projektordner, arbeitsordner)
    dateien, gekuerzt, zeichen = [], False, 0
    for vorsilbe, wurzel in (("arbeit", a), ("projekt", p)) if a else (("projekt", p),):
        for ort, unter, namen in os.walk(wurzel):
            unter[:] = sorted(d for d in unter if d not in AUSLASSEN and not d.startswith(".")
                              and not (vorsilbe == "projekt" and a and os.path.normcase(os.path.join(ort, d)) == os.path.normcase(a)))
            for n in sorted(namen):
                voll = os.path.join(ort, n)
                if len(dateien) >= DATEIEN_MAX:
                    gekuerzt = True
                    break
                try:
                    groesse = os.path.getsize(voll)
                except OSError:
                    continue
                rel = vorsilbe + "/" + os.path.relpath(voll, wurzel).replace(os.sep, "/")
                d = {"pfad": rel, "groesse": groesse, "text": os.path.splitext(n)[1].lower() in TEXTE, "voll": voll}
                if d["text"]:
                    if zeichen >= ZEICHEN_MAX:
                        d["nicht_gelesen"] = "Grenze aller Texte erreicht"
                    else:
                        t = _lesen(voll)
                        d["zeichen"] = min(len(t), DATEI_ZEICHEN_MAX, ZEICHEN_MAX - zeichen)
                        d["gekuerzt"] = d["zeichen"] < len(t)
                        zeichen += d["zeichen"]
                dateien.append(d)
            if gekuerzt:
                break
    dateien.sort(key=lambda d: d["pfad"])
    return {"ordner": p, "arbeitsordner": a, "dateien": dateien, "gekuerzt": gekuerzt, "zeichen": zeichen}


def modell(con, pid):
    from . import gegenlesen
    w = gegenlesen.einstellung(con, pid)
    return gegenlesen.MODELLE.get(w or "", "opus")


def _vorlage():
    with open(VORLAGE, encoding="utf-8") as f:
        return f.read()


def _ereignisse(con, pid, art):
    aus = []
    for r in con.execute("SELECT id, von, zeit_utc, text FROM plan_ereignis WHERE projekt_id = ? AND art = ? ORDER BY id", (pid, art)):
        try:
            aus.append({**json.loads(r["text"] or "{}"), "id": r["id"], "von_ereignis": r["von"], "zeit_utc": r["zeit_utc"]})
        except ValueError:
            continue
    return aus


def schaetzung(con, pid, zeichen):
    """Geschätzte Kosten in $ aus gemessenen Läufen: Median der Kosten je Zeichen früherer Sichtungen, sonst der Gegenleser des
    Projekts (Kosten je Zeichen der gelesenen Fassung). Rückgabe {"usd", "grundlage"}; ohne Vorbild usd None."""
    je = [e["usd"] / e["zeichen"] for e in _ereignisse(con, pid, FERTIG)
          if isinstance(e.get("usd"), (int, float)) and e.get("zeichen")]
    grundlage = f"{len(je)} frühere Sichtung(en)" if je else None
    if not je:
        from . import gegenlesen
        for r in con.execute("SELECT text FROM plan_ereignis WHERE projekt_id = ? AND art = ?", (pid, gegenlesen.FERTIG)).fetchall():
            try:
                e = json.loads(r["text"] or "{}")
            except ValueError:
                continue
            if not isinstance(e.get("usd"), (int, float)) or not e.get("usd"):
                continue
            f = con.execute("SELECT length(text) FROM thema_fassung WHERE thema_id = ? AND nr = ?", (e.get("thema"), e.get("fassung"))).fetchone()
            if f and f[0]:
                je.append(e["usd"] / f[0])
        grundlage = f"{len(je)} Gegenlesen dieses Projekts" if je else None
    if not je or not zeichen:
        return {"usd": None, "grundlage": None}
    return {"usd": round(statistics.median(je) * zeichen, 2), "grundlage": grundlage}


def vorschau(con, pid, von, projektordner, arbeitsordner=None):
    """Was der Lese-Lauf bekommt und was er geschätzt kostet – nichts geschrieben."""
    _darf(con, pid, von)
    v = verzeichnis(projektordner, arbeitsordner)
    texte = [d for d in v["dateien"] if d["text"]]
    s = schaetzung(con, pid, v["zeichen"])
    return {"ordner": v["ordner"], "arbeitsordner": v["arbeitsordner"], "dateien": len(v["dateien"]), "texte": len(texte),
            "andere": len(v["dateien"]) - len(texte), "zeichen": v["zeichen"], "gekuerzt": v["gekuerzt"] or any(
                d.get("gekuerzt") or d.get("nicht_gelesen") for d in texte), "modell": modell(con, pid), "usd": s["usd"],
            "grundlage": s["grundlage"]}


def _alt(zeit_utc):
    return (datetime.datetime.now(datetime.timezone.utc) - db.utc_lesen(zeit_utc)).total_seconds() > LAEUFT_H * 3600


def laeuft(con, pid):
    """Die laufende Sichtung des Projekts (Ereignis „angestoßen“) oder None."""
    an = _ereignisse(con, pid, ANGESTOSSEN)
    if not an:
        return None
    fertig = {e.get("sichtung") for e in _ereignisse(con, pid, FERTIG)}
    return None if an[-1]["id"] in fertig or _alt(an[-1]["zeit_utc"]) else an[-1]


def _spawn(pid, eid):
    code = (f"import sys; sys.path.insert(0, {WURZEL!r}); from amw import bestand_lesen; bestand_lesen.main(sys.argv[1:])")
    befehl = [sys.executable, "-I", "-X", "utf8", "-c", code, "--projekt-id", str(pid), "--sichtung", str(eid)]
    flags = (0x00000008 | 0x00000200 | OHNE_FENSTER) if os.name == "nt" else 0        # DETACHED, NEW_GROUP wie der Gegenleser
    return subprocess.Popen(befehl, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True,
                            creationflags=flags, start_new_session=os.name != "nt").pid


STARTER = _spawn             # Tests setzen eine Attrappe; tests/abschotten schaltet das Starten ganz ab (AMW_BESTAND_AUS)


def starten(con, pid, von, projektordner, arbeitsordner=None, usd_gesehen=None):
    """Nach der Vorschau, mit der gesehenen Schätzung (usd_gesehen; „unbekannt“ wenn es keine gab): den Lese-Lauf anstoßen.
    Rückgabe {"sichtung", "text"}."""
    _darf(con, pid, von)
    if usd_gesehen is None:
        raise kern.AmwFehler("Erst die Vorschau mit den geschätzten Kosten ansehen, dann starten")
    if os.environ.get("AMW_BESTAND_AUS"):
        raise kern.AmwFehler("Das Sichten ist hier abgeschaltet (AMW_BESTAND_AUS)")
    v = vorschau(con, pid, von, projektordner, arbeitsordner)
    if laeuft(con, pid):
        raise kern.AmwFehler("Es läuft schon eine Sichtung dieses Projekts – erst ihr Ergebnis abwarten")
    m = v["modell"]
    daten = {"ordner": v["ordner"], "arbeitsordner": v["arbeitsordner"], "modell": m, "zeichen": v["zeichen"],
             "usd_geschaetzt": v["usd"], "usd_gesehen": usd_gesehen, "von": von}
    with db.schreiben(con):
        if laeuft(con, pid):
            raise kern.AmwFehler("Es läuft schon eine Sichtung dieses Projekts – erst ihr Ergebnis abwarten")
        eid = db.einfuegen(con, "plan_ereignis", projekt_id=pid, zeit_utc=db.jetzt(), von=von, art=ANGESTOSSEN,
                           text=json.dumps(daten, ensure_ascii=False))
    try:
        prozess = STARTER(pid, eid)
    except OSError as e:
        abschliessen(con, pid, eid, {"bericht": None, "usd": None, "fehler": f"Lese-Lauf ließ sich nicht starten: {e}"})
        raise kern.AmwFehler(f"Lese-Lauf ließ sich nicht starten: {e}") from None
    with db.schreiben(con):
        con.execute("UPDATE plan_ereignis SET text = ? WHERE id = ?", (json.dumps({**daten, "prozess": prozess}, ensure_ascii=False), eid))
    kosten = f"geschätzt {v['usd']:.2f} $" if isinstance(v["usd"], (int, float)) else "Kosten unbekannt"
    return {"sichtung": eid, "text": f"Sichtung angestoßen ({m}, {v['texte']} Texte, {v['andere']} andere Dateien, {kosten})"}


# --- Antwort prüfen -------------------------------------------------------------------------------------------------------
def _text(x, n=None):
    return " ".join(str(x).split())[:n] if isinstance(x, str) and x.strip() else None


def pruefen(daten, pfade, textpfade):
    """Die Antwort gegen das Schema und das Verzeichnis. Rückgabe (bericht, verworfen); bericht None, wenn das JSON gar nicht passt
    (dann steht in verworfen der Grund). Einzelne Punkte mit unbekannter Datei oder fehlenden Feldern fallen mit Grund heraus."""
    if not isinstance(daten, dict) or not all(isinstance(daten.get(k), list) for k in ("gefunden", "themen", "bestand", "fragen")):
        return None, ["Antwort passt nicht zum Schema: gefunden, themen, bestand und fragen müssen Listen sein"]
    verworfen = []
    pfade = set(pfade)
    ordner = {p.rsplit("/", i)[0] for p in pfade for i in range(1, p.count("/") + 1)}

    def bekannt(p, nur_text=False):
        p = (p or "").strip().strip("/") if isinstance(p, str) else ""
        return p if (p in textpfade if nur_text else (p in pfade or p in ordner)) else None

    gefunden = []
    for g in daten["gefunden"]:
        d = bekannt(g.get("datei")) if isinstance(g, dict) else None
        art = g.get("art") if isinstance(g, dict) else None
        if not d or art not in ARTEN_GEFUNDEN:
            verworfen.append(f"gefunden: {json.dumps(g, ensure_ascii=False)[:120]} – " + ("Datei steht nicht im Verzeichnis" if not d
                                                                                          else f"Art „{art}“ unbekannt"))
            continue
        gefunden.append({"art": art, "datei": d, "kurz": _text(g.get("kurz"), 300) or ""})
    themen, namen = [], set()
    for t in daten["themen"]:
        if not isinstance(t, dict):
            verworfen.append("themen: kein Objekt")
            continue
        name, text = _text(t.get("name"), 120), (t.get("text") or "").strip() if isinstance(t.get("text"), str) else ""
        quellen = []
        for q in t.get("quellen") or []:
            d = bekannt(q.get("datei"), nur_text=True) if isinstance(q, dict) else None
            if d:
                quellen.append({"datei": d, "abschnitt": _text(q.get("abschnitt"), 200)})
        grund = ("Name fehlt" if name is None else "Text fehlt" if not text else "keine Quelle aus dem Verzeichnis" if not quellen
                 else "Name doppelt" if name.lower() in namen else None)
        if grund or name is None:
            verworfen.append(f"Thema „{name or '?'}“ – {grund}")
            continue
        namen.add(name.lower())
        themen.append({"name": name, "quellen": quellen, "text": text})
    bestand = []
    for b in daten["bestand"]:
        d = bekannt(b.get("datei")) if isinstance(b, dict) else None
        if not d:
            verworfen.append(f"Bestand: {json.dumps(b, ensure_ascii=False)[:120]} – Datei steht nicht im Verzeichnis")
            continue
        bestand.append({"datei": d, "art": _text(b.get("art"), 40) or "sonstiges", "zweck": _text(b.get("zweck"), 300) or ""})
    fragen = [x for x in (_text(f, 400) for f in daten["fragen"]) if x]
    return {"gefunden": gefunden, "themen": themen, "bestand": bestand, "fragen": fragen}, verworfen


# --- der Lauf -------------------------------------------------------------------------------------------------------------
def _verzeichnis_text(v):
    z = [f"# Verzeichnis des Bestands ({len(v['dateien'])} Dateien" + (", gekürzt" if v["gekuerzt"] else "") + ")", ""]
    for d in v["dateien"]:
        zusatz = (" · Text, Kopie daneben" + (" (gekürzt)" if d.get("gekuerzt") else "") if d["text"] and "zeichen" in d
                  else f" · Text, nicht kopiert: {d['nicht_gelesen']}" if d.get("nicht_gelesen") else "")
        z.append(f"- {d['pfad']} · {d['groesse']} Bytes{zusatz}")
    return "\n".join(z) + "\n"


def _kopieren(v, ziel):
    """verzeichnis.md und die Texte (gekürzt wie in der Vorschau) in den Ordner des Lese-Agenten. Die Originale nur gelesen."""
    with open(os.path.join(ziel, "verzeichnis.md"), "w", encoding="utf-8", newline="\n") as f:
        f.write(_verzeichnis_text(v))
    for d in v["dateien"]:
        if d["text"] and "zeichen" in d:
            p = os.path.join(ziel, *d["pfad"].split("/"))
            os.makedirs(os.path.dirname(p), exist_ok=True)
            with open(p, "w", encoding="utf-8", newline="\n") as f:
                f.write(_lesen(d["voll"])[:d["zeichen"]])


def lesen(con, pid, v, modell_, prog=None, zusatz=None):
    """Der Lese-Agent selbst, in einem eigenen Ordner (wie ein Platz). Rückgabe {"bericht", "verworfen", "usd", "fehler", "lauf"}."""
    from . import arbeiter, gegenlesen, platz, versionsprobe
    with tempfile.TemporaryDirectory(prefix="amw-bestand-", ignore_cleanup_errors=True) as ordner:
        p = platz.pfade(os.path.join(ordner, "plaetze"), 1)
        os.makedirs(p["klon"])
        subprocess.run(["git", "init", "-q", "-b", "main", p["klon"]], check=True, capture_output=True, creationflags=OHNE_FENSTER)
        _kopieren(v, p["klon"])
        auftrag = _vorlage() + "\n\nDateien: verzeichnis.md und die Texte unter projekt/ und arbeit/."
        r = arbeiter.laufen(p, auftrag, None, modell=modell_, effort=gegenlesen.EFFORT.get(modell_, "low"), prog=prog, zusatz=zusatz,
                            nur_lesen=True, geprueft=versionsprobe.geprueft(con), frist_s=FRIST_S)
    erg = r.get("ergebnis") or {}
    usd = erg.get("total_cost_usd")
    if r.get("abweichungen"):
        return {"bericht": None, "usd": usd, "fehler": "; ".join(r["abweichungen"])[:500], "lauf": r}
    text = (erg.get("result") or "").strip()
    if r.get("rc") != 0 or erg.get("is_error") or not text:
        return {"bericht": None, "usd": usd, "fehler": r.get("fehler") or f"kein Ergebnis (rc {r.get('rc')})", "lauf": r}
    return auswerten(text, v, usd)


def auswerten(text, v, usd=None):
    """Die Antwort als TEXT (wie A2029): JSON herauslösen, prüfen. Rückgabe {"bericht", "verworfen", "usd", "fehler"}."""
    from . import planer
    try:
        daten = json.loads(planer.json_aus_text(text))
    except ValueError:
        return {"bericht": None, "verworfen": [], "usd": usd, "fehler": "Antwort ist kein JSON: " + text[:200]}
    pfade = [d["pfad"] for d in v["dateien"]]
    textpfade = {d["pfad"] for d in v["dateien"] if d["text"] and "zeichen" in d}
    bericht, verworfen = pruefen(daten, pfade, textpfade)
    if bericht is None:
        return {"bericht": None, "verworfen": [], "usd": usd, "fehler": verworfen[0]}
    return {"bericht": bericht, "verworfen": verworfen, "usd": usd, "fehler": None}


def abschliessen(con, pid, eid, aus, lauf=None, zeichen=None):
    """Ergebnis eintragen; Meldung an den, der gestartet hat (Agent), sonst an den Lead."""
    an = next((e for e in _ereignisse(con, pid, ANGESTOSSEN) if e["id"] == eid), {})
    wer = an.get("von") if an.get("von") and an.get("von") != kern.ENTWICKLER else kern.lead(con, pid)
    b = aus.get("bericht")
    with db.schreiben(con):
        db.einfuegen(con, "plan_ereignis", projekt_id=pid, zeit_utc=db.jetzt(), von="AMW", art=FERTIG,
                     text=json.dumps({"sichtung": eid, "bericht": b, "verworfen": aus.get("verworfen") or [], "usd": aus.get("usd"),
                                      "lauf": lauf, "zeichen": zeichen if zeichen is not None else an.get("zeichen"),
                                      "fehler": aus.get("fehler")}, ensure_ascii=False))
        if wer and wer != kern.ENTWICKLER:
            kosten = f"{aus['usd']:.2f} $" if isinstance(aus.get("usd"), (int, float)) else "Kosten unbekannt"
            kern._posten(con, pid, "AMW", wer, "meldung",
                         "Bestand gesichtet" if b else "Sichtung des Bestands ging nicht",
                         (f"Sichtung {eid}: {len(b['themen'])} Themen vorgeschlagen, {len(b['bestand'])} Bestand, {len(b['fragen'])} Fragen"
                          f" ({kosten}). Bestätigen oder ändern: Projektweg › Konzept › Ordner sichten lassen." if b else
                          f"Sichtung {eid}: {aus.get('fehler')} ({kosten})."))


def ausfuehren(con, pid, eid, prog=None, zusatz=None):
    """Als angemeldeter Lauf der Lauf-Schlange (leicht): warten, bis er dran ist, lesen, abschließen. Ein Fehler wird eingetragen."""
    from . import belegung, betrieb
    an = next((e for e in _ereignisse(con, pid, ANGESTOSSEN) if e["id"] == eid), None)
    agent = kern.lead(con, pid) or kern.ENTWICKLER
    lid = betrieb.lauf_start(con, pid, agent, f"Bestand sichten S{eid} (A2110, automatisch)", None, False, False, None, warten=True,
                             waechter=os.getpid(), befehl=None, ordner=None, selbst=True)
    belegung.lauf_merken(lid, os.getpid())
    aus, zeichen = None, None
    try:
        if not an:
            raise kern.AmwFehler(f"Sichtung {eid} gibt es nicht")
        while True:
            l = betrieb.lauf_zeile(con, pid, lid)
            if l["status"] == "laeuft":
                break
            if l["status"] in ("fertig", "abgebrochen"):
                raise RuntimeError(f"L{lid} ist {l['status']} – nicht gesichtet")
            time.sleep(5)
        betrieb.lauf_uebernehmen(con, lid, "agent")
        v = verzeichnis(an["ordner"], an.get("arbeitsordner"))
        zeichen = v["zeichen"]
        aus = lesen(con, pid, v, an.get("modell") or "opus", prog=prog, zusatz=zusatz)
    except Exception as e:                                    # noqa: BLE001 – niemand sieht die Ausgabe: als Fehler eintragen
        aus = {"bericht": None, "usd": None, "fehler": f"{type(e).__name__}: {e}"[:300]}
    finally:
        aus = aus or {"bericht": None, "usd": None, "fehler": "abgebrochen"}
        kosten = f"{aus['usd']:.2f} $" if isinstance(aus.get("usd"), (int, float)) else "Kosten unbekannt"
        try:
            betrieb.lauf_ende(con, pid, agent, lid, 1 if aus.get("fehler") else 0,
                              (f"Bestand sichten S{eid}: " + (f"Fehler – {aus['fehler']}" if aus.get("fehler") else "fertig")
                               + f" · {kosten}")[:500])
        finally:
            belegung.lauf_vergessen(lid)
    abschliessen(con, pid, eid, aus, lid, zeichen)
    return aus


# --- Stand für die Seite, Bestätigen ---------------------------------------------------------------------------------------
def stand(con, pid):
    """Die jüngste Sichtung: {"sichtung", "zustand": laeuft | fertig | fehler | bestaetigt | alt, "ordner", "arbeitsordner",
    "modell", "usd_geschaetzt", "usd", "bericht", "verworfen", "fehler", "themen" (angelegt), "dokument", "seit_utc"} oder None."""
    an = _ereignisse(con, pid, ANGESTOSSEN)
    if not an:
        return None
    a = an[-1]
    f = next((e for e in reversed(_ereignisse(con, pid, FERTIG)) if e.get("sichtung") == a["id"]), None)
    b = next((e for e in reversed(_ereignisse(con, pid, BESTAETIGT)) if e.get("sichtung") == a["id"]), None)
    zustand = ("bestaetigt" if b else ("fehler" if f.get("fehler") else "fertig") if f else "alt" if _alt(a["zeit_utc"]) else "laeuft")
    return {"sichtung": a["id"], "zustand": zustand, "ordner": a.get("ordner"), "arbeitsordner": a.get("arbeitsordner"),
            "modell": a.get("modell"), "usd_geschaetzt": a.get("usd_geschaetzt"), "seit_utc": a["zeit_utc"],
            "usd": f.get("usd") if f else None, "bericht": f.get("bericht") if f else None,
            "verworfen": f.get("verworfen") if f else [], "fehler": f.get("fehler") if f else None,
            "themen": b.get("themen") if b else [], "dokument": b.get("dokument") if b else None}


def _quellen_zeile(t):
    return "Quellen: " + "; ".join(q["datei"] + (f" § {q['abschnitt']}" if q.get("abschnitt") else "") for q in t["quellen"])


def _bestand_text(st, bestand, themen):
    b = st["bericht"]
    z = [f"# Bestand des Projekts (Sichtung {st['sichtung']}, A2110)", "",
         f"Projektordner: {st['ordner']}" + (f" · Arbeitsordner: {st['arbeitsordner']}" if st.get("arbeitsordner") else ""),
         "Nur lesen – nichts davon wurde umgewandelt, verschoben oder geändert.", "", "## Bestand"]
    z += [f"- {x['datei']} ({x['art']}): {x['zweck']}" for x in bestand] or ["- (nichts)"]
    z += ["", "## Gefunden"] + ([f"- {g['datei']} ({g['art']}): {g['kurz']}" for g in b["gefunden"]] or ["- (nichts)"])
    z += ["", "## Themen daraus"] + ([f"- TH{t['id']} {t['name']}" for t in themen] or ["- (keine)"])
    if b["fragen"]:
        z += ["", "## Offene Fragen"] + [f"- {x}" for x in b["fragen"]]
    return "\n".join(z) + "\n"


def bestaetigen(con, pid, von, sichtung, themen=None, bestand=None):
    """Der Mensch oder der Co-Entwickler bestätigt den Vorschlag – themen/bestand: geänderte Listen (None = wie vorgeschlagen;
    Quellen nur aus dem Vorschlag bzw. dem Verzeichnis). Dann legt die AMW je Thema einzeln an (Vorlage des Leads, Gegenleser
    und Freigabe wie immer) und den Bestand als Dokument. Rückgabe {"themen": [{"id", "name", "fassung"}], "dokument"}."""
    from . import dokumente, themen as th
    if von != kern.ENTWICKLER and not kern.ist_co(con, pid, von):
        raise kern.AmwFehler("Den Vorschlag bestätigen der Mensch oder sein Co-Entwickler")
    st = stand(con, pid)
    if not st or st["sichtung"] != int(sichtung):
        raise kern.AmwFehler(f"Sichtung {sichtung} ist nicht die jüngste dieses Projekts")
    if st["zustand"] != "fertig" or not st["bericht"]:
        raise kern.AmwFehler({"bestaetigt": "Diese Sichtung ist schon bestätigt", "laeuft": "Die Sichtung läuft noch"}.get(
            st["zustand"], "Diese Sichtung hat keinen Vorschlag"))
    vorschlag = st["bericht"]
    erlaubt = {q["datei"] for t in vorschlag["themen"] for q in t["quellen"]} | {g["datei"] for g in vorschlag["gefunden"]}
    liste = vorschlag["themen"] if themen is None else themen
    neu = []
    for t in liste:
        name = _text(t.get("name"), 120) if isinstance(t, dict) else None
        text = (t.get("text") or "").strip() if isinstance(t, dict) and isinstance(t.get("text"), str) else ""
        quellen = [{"datei": q["datei"], "abschnitt": _text(q.get("abschnitt"), 200)} for q in (t.get("quellen") or [])
                   if isinstance(q, dict) and q.get("datei") in erlaubt] if isinstance(t, dict) else []
        if not name or not text or not quellen:
            raise kern.AmwFehler(f"Thema „{name or '?'}“: Name, Text und mindestens eine Quelle aus der Sichtung")
        if any(n["name"].lower() == name.lower() for n in neu):
            raise kern.AmwFehler(f"Thema „{name}“ steht zweimal in der Liste")
        if con.execute("SELECT 1 FROM thema WHERE projekt_id = ? AND name = ? COLLATE NOCASE", (pid, name)).fetchone():
            raise kern.AmwFehler(f"Thema „{name}“ gibt es schon – anders nennen oder weglassen")
        neu.append({"name": name, "text": text, "quellen": quellen})
    erlaubt_b = erlaubt | {x["datei"] for x in vorschlag["bestand"]}
    bestand = vorschlag["bestand"] if bestand is None else [
        {"datei": x["datei"], "art": _text(x.get("art"), 40) or "sonstiges", "zweck": _text(x.get("zweck"), 300) or ""}
        for x in bestand if isinstance(x, dict) and x.get("datei") in erlaubt_b]
    lead = kern.lead(con, pid)
    angelegt = []
    for t in neu:                                            # stückweise: je Thema eigenes Anlegen und eigene Fassung
        text = f"{t['text']}\n\n{_quellen_zeile(t)}"
        if lead and lead != kern.ENTWICKLER:                  # Vorlage des Leads: Gegenleser und Freigabe wie immer
            tid = th.neu(con, pid, lead, t["name"], pfleger=lead)
            nr = th.pflegen(con, pid, lead, tid, text)
        else:                                                # ohne Lead: wie ein Thema des Menschen (wartet auf die KI)
            tid = th.neu(con, pid, von, t["name"])
            with db.schreiben(con):
                nr = 1
                db.einfuegen(con, "thema_fassung", thema_id=tid, nr=nr, text=text, von=von, zeit_utc=db.jetzt())
        angelegt.append({"id": tid, "name": t["name"], "fassung": nr})
    did = dokumente.ablegen_inhalt(con, pid, von, _bestand_text(st, bestand, angelegt).encode("utf-8"), f"bestand-{pid}.md",
                                   titel="Bestand des Projekts (Sichtung)", art="bericht", notiz=f"A2110 Sichtung {st['sichtung']}")
    with db.schreiben(con):
        for t in angelegt:
            con.execute("INSERT OR IGNORE INTO thema_dokument (thema_id, dokument_id, von, zeit_utc) VALUES (?, ?, ?, ?)",
                        (t["id"], did, von, db.jetzt()))
        db.einfuegen(con, "plan_ereignis", projekt_id=pid, zeit_utc=db.jetzt(), von=von, art=BESTAETIGT,
                     text=json.dumps({"sichtung": st["sichtung"], "themen": angelegt, "bestand": bestand, "dokument": did, "von": von},
                                     ensure_ascii=False))
    return {"themen": angelegt, "dokument": did}


def kontext_zeilen(con, pid):
    """Pflicht-Kontext der Agenten: der bestätigte Bestand (nicht umgewandelt, nur lesen)."""
    b = _ereignisse(con, pid, BESTAETIGT)
    if not b or not b[-1].get("bestand"):
        return []
    return [f"Projekt-Bestand: {len(b[-1]['bestand'])} Einträge aus dem Projektordner (nicht umgewandelt, nur lesen) – amw dokument"
            f" zeigen {b[-1]['dokument']}"]


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(prog="amw-bestand-lesen")
    ap.add_argument("--projekt-id", type=int, required=True)
    ap.add_argument("--sichtung", type=int, required=True)
    x = ap.parse_args(argv)
    con = db.verbinde()
    try:
        ausfuehren(con, x.projekt_id, x.sichtung)
    finally:
        con.close()
