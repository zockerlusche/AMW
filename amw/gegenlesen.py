"""Zuarbeit frischer claude -p-Agenten je Thema (A1914, D1304 v12 §4/§6b, F5352, W2423).

Liefert ein Pfleger (Agent) eine neue Fassung eines Themas, stößt die AMW EINEN Gegenleser an: einen frischen claude -p, der
nur liest (Glob/Grep/Read im eigenen Ordner, kein Bash, kein Schreiben, --restricted wie die Arbeiter). Er läuft als
angemeldeter Lauf der Lauf-Schlange (leicht) in einem losgelösten Prozess, bekommt die Fassung, die geltenden Beschlüsse und
die zuletzt freigegebene Fassung als Dateien und antwortet mit Einwänden als Text. Die gehen als Auftrag an den Pfleger – er
liefert eine neue Fassung (die der Gegenleser wieder liest) oder erledigt sie begründet, je Einwand ein Satz (A2305, Ereignis
thema_einwaende_erledigt). Erst wenn der Gegenleser fertig ist und keine Einwände offen sind, steht das Thema auf „wartet auf dich“;
solange er liest, sieht der Mensch „wird gegengelesen · seit …“ (themen.status). Eine Fassung, die nach dem Gegenlesen als
Antwort darauf kommt (seit der letzten Handlung des Menschen), wird nicht noch einmal gegengelesen – je Runde ein Gegenleser.

Ereignisse (plan_ereignis, ohne Schemaänderung, Text JSON mit "thema" vorn wie alle Themen-Ereignisse):
  thema_gegenlesen    {"thema", "fassung", "rolle", "modell", "prozess"}            – angestoßen
  thema_gegengelesen  {"thema", "fassung", "rolle", "modell", "einwaende", "usd", "lauf", "fehler"} – fertig (auch mit Fehler)
  thema_einwaende_erledigt {"thema", "fassung", "text"}                              – Antwort des Pflegers (A2305)
  thema_gegenlesen_weggefallen {"thema", "fassung", "prozess", "neu"}               – Prozess weg ohne Ergebnis (A2307)

Wächter (A2307, TH163 F4, im Dienst je Runde): Ist der Prozess eines Gegenlesers ganz weggefallen (kein Ergebnis, Prozess tot),
stößt die AMW ihn einmal neu an; fällt auch der zweite weg, endet das Gegenlesen mit Fehler (Meldung wie beim Hänger, A2305).

Einstellung je Projekt: themen_gegenlesen = haiku (Vorgabe) | sonnet | aus (Lead oder Mensch, amw projekt einstellen).
Weitere Rollen (Gliederung, Machbarkeit) sind in ROLLEN vorbereitet, aber nicht gebaut.
"""
import datetime
import functools
import json
import os
import re
import time

from . import claude_start, db, kern, planer_fortschritt

ANGESTOSSEN, FERTIG = "thema_gegenlesen", "thema_gegengelesen"
ERLEDIGT = "thema_einwaende_erledigt"        # A2305: der Pfleger erledigt die Einwände begründet (je Einwand ein Satz)
NEUSTART = "thema_gegenlesen_neustart"       # A2305 (TH163 F4 d): nach 30 min ohne Ergebnis einmal neu gestartet
WEGGEFALLEN = "thema_gegenlesen_weggefallen" # A2307 (TH163 F4): Prozess weg ohne Ergebnis – einmal neu angestoßen, dann ein Fall
ANLAUF_S = 120                               # A2307: so lange nach dem Anstoßen prüft der Wächter den Prozess noch nicht
FRIST_S = 30 * 60                            # TH163 F4 (d): so lange liest ein Gegenleser, dann einmal neu, dann ein Fall
RUNDEN_BIS_MENSCH = 2                        # TH163 F4 (c): nach zwei Runden mit Einwänden entscheidet der Mensch
EINSTIEG = claude_start.einstieg("gegenlesen")      # A2304: Start nur über claude_start
LAEUFT_H = 2                 # so lange gilt ein Gegenleser ohne Ende als laufend; ein weggefallener Prozess fällt früher auf (A2307)
MODELLE = {"opus": "opus", "haiku": "haiku", "sonnet": "sonnet"}
EFFORT = {"opus": "high", "haiku": "low", "sonnet": "low"}     # A1930 (TH159, #29978): Gegenlesen Opus high als Vorgabe
# D1304 v12 §4: Rollen der Zuarbeit. Gebaut ist nur das Gegenlesen; die anderen sind vorbereitet (gebaut: False).
# A2307 (TH163 F6, gegen Overengineering): der Gegenleser nennt nur Blocker – ohne Zahlengrenze, damit keiner wegfällt.
ROLLEN = {
    "gegenlesen": {"gebaut": True, "titel": "Gegenlesen",
                   "auftrag": "Du liest eine neue Fassung eines Konzept-Themas gegen. Lies thema.md (die neue Fassung), "
                              "beschluesse.md (die geltenden Beschlüsse dazu) und, falls vorhanden, freigegeben.md (die zuletzt "
                              "freigegebene Fassung). Nenne nur Blocker – das sind genau diese Arten: (1) ein Widerspruch, in der "
                              "Fassung selbst oder zu einem Beschluss; (2) eine Abweichung von einem geltenden Beschluss; (3) ein "
                              "fehlender Endzustand oder fehlendes Aufräumen; (4) eine Entscheidung, die nur der Mensch trifft "
                              "(Löschen, Daten, Kosten, Außenwirkung), ohne dass sie ihm vorgelegt wird. Nenne jeden echten Blocker, "
                              "es gibt keine Höchstzahl. Keine Randfälle, keine Formulierungen, keine Stilfragen, keine "
                              "Verbesserungsvorschläge. Je Blocker eine Zeile mit „- “, kurz, mit der Stelle und der Art. Kein "
                              "Blocker: antworte genau „Keine Einwände.“ "
                              "Du änderst nichts, du schreibst keine Dateien, du führst nichts aus."},
    "gliederung": {"gebaut": False, "titel": "Gliederung", "auftrag": None},
    "machbarkeit": {"gebaut": False, "titel": "Machbarkeit", "auftrag": None},
}


def einstellung(con, pid):
    return kern.projekt_wahl(con, pid, "themen_gegenlesen")


def _ereignisse(con, pid, tid, art=None):
    arten = (art,) if isinstance(art, str) else tuple(art or (ANGESTOSSEN, FERTIG))
    aus = []
    for r in con.execute(f"SELECT id, art, von, zeit_utc, text FROM plan_ereignis WHERE projekt_id = ? AND art IN ({','.join('?' * len(arten))})"
                         " AND text LIKE ? ORDER BY id", (pid, *arten, f'{{"thema": {tid},%')):
        try:
            aus.append({**dict(r), **json.loads(r["text"])})
        except ValueError:
            continue
    return aus


def _alt(zeit_utc, jetzt=None):
    t = db.utc_lesen(zeit_utc)
    return ((jetzt or datetime.datetime.now(datetime.timezone.utc)) - t).total_seconds() > LAEUFT_H * 3600


def laeuft(con, pid, tid, fassung):
    """Liest gerade ein Gegenleser diese Fassung? Das Ereignis „angestoßen“ (oder None)."""
    ev = _ereignisse(con, pid, tid)
    an = [e for e in ev if e["art"] == ANGESTOSSEN and e.get("fassung") == fassung]
    if not an or any(e["art"] == FERTIG and e.get("fassung") == fassung and e["id"] > an[-1]["id"] for e in ev):
        return None
    return None if _alt(an[-1]["zeit_utc"]) else an[-1]


def letztes(con, pid, tid):
    """Das jüngste fertige Gegenlesen des Themas (Ereignis) oder None."""
    ev = _ereignisse(con, pid, tid, FERTIG)
    return ev[-1] if ev else None


def keine_einwaende(text):
    """Genau „Keine Einwände.“ (Groß/klein und Schlusspunkt egal) – alles andere sind Einwände."""
    return (text or "").strip().rstrip(".").lower() == "keine einwände"


def anzahl(text):
    """Wie viele Einwände: Zeilen mit „- “ (mindestens einer, wenn es Einwände sind)."""
    return max(1, sum(1 for z in (text or "").splitlines() if z.lstrip().startswith(("- ", "* "))))


def _mit_einwaenden(e):
    return bool(e and not e.get("fehler") and e.get("einwaende") and not keine_einwaende(e["einwaende"]))


def offen(con, pid, tid, fassung):
    """A2305 (TH164 F7): offene Einwände zu genau dieser Fassung – das jüngste fertige Gegenlesen mit Einwänden. Geschlossen sind
    sie durch „erledigt“ des Pflegers, eine neuere Fassung (TH163 F4 b) oder die Freigabe dieser Fassung (F4 e). Rückgabe das
    Ereignis oder None. Solange bleibt das Thema in Arbeit (themen._status)."""
    from . import themen
    ev = [e for e in _ereignisse(con, pid, tid, (FERTIG, ERLEDIGT)) if e.get("fassung") == fassung]
    fertig = [e for e in ev if e["art"] == FERTIG]
    if not fertig or not _mit_einwaenden(fertig[-1]):
        return None
    if any(e["art"] == ERLEDIGT and e["id"] > fertig[-1]["id"] for e in ev):
        return None
    neueste = con.execute("SELECT max(nr) FROM thema_fassung WHERE thema_id = ?", (tid,)).fetchone()[0]
    if neueste is not None and fassung != neueste:
        return None
    if any(e["art"] == themen.EREIGNIS["freigegeben"] and e.get("fassung") == fassung and e["id"] > fertig[-1]["id"]
           for e in themen._ereignisse(con, pid, tid)):
        return None
    return fertig[-1]


def runden(con, pid, tid):
    """TH163 F4 (c): wie viele Gegenlesen mit Einwänden seit der letzten Handlung des Menschen (freigeben, zurück, bearbeiten)."""
    from . import themen
    mensch = [e for e in themen._ereignisse(con, pid, tid) if e["art"] in (themen.EREIGNIS["freigegeben"], themen.EREIGNIS["zurueck"],
                                                                          themen.EREIGNIS["bearbeitet"])]
    seit = mensch[-1]["id"] if mensch else 0
    return sum(1 for e in _ereignisse(con, pid, tid, FERTIG) if e["id"] > seit and _mit_einwaenden(e))


def antwort(con, pid, tid, fassung):
    """A2305: die Antwort des Pflegers auf die Einwände zu dieser Fassung (Ereignis „erledigt“ nach dem Gegenlesen) oder None."""
    ev = [e for e in _ereignisse(con, pid, tid, (FERTIG, ERLEDIGT)) if e.get("fassung") == fassung]
    fertig = [e["id"] for e in ev if e["art"] == FERTIG]
    erledigt = [e for e in ev if e["art"] == ERLEDIGT and (not fertig or e["id"] > fertig[-1])]
    return erledigt[-1] if erledigt else None


def _schon_in_dieser_runde(con, pid, tid):
    """Gab es seit der letzten Handlung des Menschen schon ein Gegenlesen? Dann ist die neue Fassung die Antwort darauf – außer
    das letzte Gegenlesen brachte Einwände, die noch offen sind (A2305): dann liest der Gegenleser die neue Fassung wieder."""
    from . import themen
    mensch = [e for e in themen._ereignisse(con, pid, tid) if e["art"] in (themen.EREIGNIS["freigegeben"], themen.EREIGNIS["zurueck"],
                                                                          themen.EREIGNIS["bearbeitet"])]
    seit = mensch[-1]["id"] if mensch else 0
    an = [e for e in _ereignisse(con, pid, tid, ANGESTOSSEN) if e["id"] > seit]
    if not an:
        return False
    fertig = [e for e in _ereignisse(con, pid, tid, FERTIG) if e["id"] > an[-1]["id"]]
    if not fertig or not _mit_einwaenden(fertig[-1]):
        return True
    # die neue Fassung steht schon (pflegen schreibt sie vor dem Anstoßen) – offen() hieße hier „durch neue Fassung geschlossen“
    beantwortet = any(e.get("fassung") == fertig[-1].get("fassung") and e["id"] > fertig[-1]["id"]
                      for e in _ereignisse(con, pid, tid, ERLEDIGT))
    return beantwortet


def _spawn(pid, tid, fassung):
    return claude_start.losgeloest("gegenlesen", "--projekt-id", pid, "--thema", tid, "--fassung", fassung)     # A2304


STARTER = _spawn             # Tests setzen eine Attrappe; tests/abschotten schaltet das Anstoßen ganz ab (AMW_GEGENLESEN_AUS)


def anstossen(con, pid, tid, fassung, rolle="gegenlesen", von="AMW"):
    """Nach einer neuen Fassung eines Agenten (themen.pflegen, eigene Transaktion): einen Gegenleser anstoßen – außer die
    Einstellung ist aus, es ist schon einer für diese Fassung da oder es gab in dieser Runde schon einen. Rückgabe: Text oder None."""
    if os.environ.get("AMW_GEGENLESEN_AUS") or einstellung(con, pid) == "aus" or not ROLLEN[rolle]["gebaut"]:
        return None
    # A2419 (B2985): der Projekt-Schalter sperrt das Gegenlesen nicht mehr (vorher A1926)
    modell = MODELLE[einstellung(con, pid)]
    wer = planer_fortschritt.ausloeser(von)                   # A2078: wer die Fassung vorgelegt hat
    with db.schreiben(con):                                   # in einer Schreib-Transaktion: nie doppelt angestoßen
        if _schon_in_dieser_runde(con, pid, tid):
            return None
        eid = db.einfuegen(con, "plan_ereignis", projekt_id=pid, zeit_utc=db.jetzt(), von="AMW", art=ANGESTOSSEN,
                           text=json.dumps({"thema": tid, "fassung": fassung, "rolle": rolle, "modell": modell, **wer}, ensure_ascii=False))
    try:
        prozess = STARTER(pid, tid, fassung)
    except OSError as e:                                      # ließ sich nicht starten → fertig mit Fehler, das Thema wartet nicht
        abschliessen(con, pid, tid, fassung, {"einwaende": None, "usd": None, "lauf": None, "modell": modell,
                                              "fehler": f"Gegenleser ließ sich nicht starten: {e}"})
        return f"TH{tid}: Gegenleser ließ sich nicht starten ({e})"
    with db.schreiben(con):
        con.execute("UPDATE plan_ereignis SET text = ? WHERE id = ?",
                    (json.dumps({"thema": tid, "fassung": fassung, "rolle": rolle, "modell": modell, "prozess": prozess, **wer},
                                ensure_ascii=False), eid))
    return f"TH{tid} Fassung {fassung}: Gegenleser ({modell}) angestoßen"


def _lebt(prozess):
    from . import steuerung
    try:
        return steuerung.lebt(prozess)
    except Exception:                                         # noqa: BLE001 – ohne Abfrage bleibt es bei LAEUFT_H
        return True


LEBT = _lebt                 # Tests setzen eine Attrappe


def waechter(con, jetzt=None):
    """A2307 (TH163 F4), im Dienst je Runde: ein Gegenleser, dessen Prozess ganz weggefallen ist (angestoßen, kein Ergebnis,
    Prozess tot, älter als ANLAUF_S, jünger als LAEUFT_H, neueste Fassung), wird einmal neu angestoßen (Ereignis WEGGEFALLEN mit
    neu, ein neues „angestoßen“); fällt er wieder weg, endet das Gegenlesen mit Fehler – Meldung an den Pfleger wie beim Hänger
    (A2305), bis die Problem-Leiter (TH178) läuft. Ist das Gegenlesen inzwischen aus, endet es gleich mit Fehler. Rückgabe: Texte."""
    jetzt = jetzt or datetime.datetime.now(datetime.timezone.utc)
    seit = (jetzt - datetime.timedelta(hours=LAEUFT_H)).strftime("%Y-%m-%dT%H:%M:%SZ")
    juengste = {}
    for r in con.execute("SELECT id, projekt_id, zeit_utc, text FROM plan_ereignis WHERE art = ? AND zeit_utc >= ? ORDER BY id",
                         (ANGESTOSSEN, seit)).fetchall():
        try:
            d = json.loads(r["text"])
        except ValueError:
            continue
        if isinstance(d, dict) and d.get("thema") is not None:
            juengste[(r["projekt_id"], d["thema"], d.get("fassung"))] = (r, d)
    aus = []
    for (pid, tid, fassung), (r, d) in juengste.items():
        l = laeuft(con, pid, tid, fassung)
        if not l or l["id"] != r["id"] or (jetzt - db.utc_lesen(r["zeit_utc"])).total_seconds() < ANLAUF_S:
            continue
        neueste = con.execute("SELECT max(nr) FROM thema_fassung WHERE thema_id = ?", (tid,)).fetchone()[0]
        if neueste is not None and fassung != neueste:
            continue                                          # überholt: zählt wie bisher nach LAEUFT_H nicht mehr
        if d.get("prozess") and LEBT(d["prozess"]):
            continue
        fertig = [e["id"] for e in _ereignisse(con, pid, tid, FERTIG) if e.get("fassung") == fassung]
        schon = [e for e in _ereignisse(con, pid, tid, WEGGEFALLEN) if e.get("fassung") == fassung and e["id"] > (fertig[-1] if fertig else 0)]
        an = not (os.environ.get("AMW_GEGENLESEN_AUS") or einstellung(con, pid) == "aus")      # A2419: Schalter zählt nicht
        neu = an and not schon
        with db.schreiben(con):
            db.einfuegen(con, "plan_ereignis", projekt_id=pid, zeit_utc=db.jetzt(), von="AMW", art=WEGGEFALLEN,
                         text=json.dumps({"thema": tid, "fassung": fassung, "prozess": d.get("prozess"), "neu": neu}, ensure_ascii=False))
            if neu:
                text = {k: v for k, v in d.items() if k != "prozess"}
                eid = db.einfuegen(con, "plan_ereignis", projekt_id=pid, zeit_utc=db.jetzt(), von="AMW", art=ANGESTOSSEN,
                                   text=json.dumps({**text, "neustart": True}, ensure_ascii=False))
        if neu:
            try:
                prozess = STARTER(pid, tid, fassung)
            except OSError as e:
                abschliessen(con, pid, tid, fassung, {"einwaende": None, "usd": None, "modell": d.get("modell"), "haengt": True,
                                                      "fehler": f"Gegenleser-Prozess weggefallen, Neustart ging nicht: {e}"[:500]})
                aus.append(f"TH{tid} Fassung {fassung}: Gegenleser weggefallen, Neustart ging nicht ({e})")
                continue
            with db.schreiben(con):
                con.execute("UPDATE plan_ereignis SET text = ? WHERE id = ?",
                            (json.dumps({**text, "neustart": True, "prozess": prozess}, ensure_ascii=False), eid))
            aus.append(f"TH{tid} Fassung {fassung}: Gegenleser-Prozess {d.get('prozess')} weggefallen – einmal neu angestoßen")
        else:
            grund = ("Gegenleser-Prozess zweimal weggefallen (einmal neu angestoßen), ohne Ergebnis" if schon else
                     "Gegenleser-Prozess weggefallen, ohne Ergebnis – das Gegenlesen ist inzwischen aus")
            abschliessen(con, pid, tid, fassung, {"einwaende": None, "usd": None, "modell": d.get("modell"), "fehler": grund,
                                                  "haengt": bool(schon)})
            aus.append(f"TH{tid} Fassung {fassung}: {grund}")
    return aus


# --- der Lauf -------------------------------------------------------------------------------------------------------------

# A2107 (D1856 Befund 2, Marcel 09.12. 17:02): der Gegenleser sieht keine Dateien. Die AMW gibt ihm je Pfad aus dem Thementext die Lage
# mit (git ls-files des Projektordners, nur lesend) – keine ganze Dateiliste (Tokens).
NICHT_SICHTBAR = "Du siehst keine Dateien. Fehlen zählt nur, wenn es in dieser Liste als ‚fehlt‘ steht (dateien.md)."
ENDUNGEN = ("py", "js", "ts", "tsx", "jsx", "gd", "cs", "cpp", "c", "h", "hpp", "rs", "go", "java", "kt", "php", "rb", "sh", "bat", "ps1",
            "md", "txt", "json", "yml", "yaml", "toml", "ini", "cfg", "sql", "html", "htm", "css", "scss", "svg", "png", "jpg", "jpeg",
            "tscn", "tres", "godot", "csv", "xml", "lock")
_PFAD = re.compile(r"(?<![\w/.:@-])((?:[\w.-]+/)+[\w.-]*|[\w-]+(?:\.[\w-]+)*\.(?:" + "|".join(ENDUNGEN) + r"))(?![\w/-])")


def pfade(text):
    """Dateipfade aus einem Thementext, in der Reihenfolge des Auftretens, jeder einmal: mit „/“ (auch Ordner „doc/hilfe/“) oder mit
    einer bekannten Endung („seite.html“). Keine Versionsnummern, Abkürzungen oder Adressen."""
    aus = []
    for m in _PFAD.finditer(text or ""):
        p = m.group(1).rstrip(".,;:")                     # Satzzeichen am Ende gehören nicht zum Pfad
        if p and "//" not in p and re.search(r"[A-Za-z]", p) and p not in aus:
            aus.append(p)
    return aus


def _versioniert(con, pid):
    """git ls-files des Projektordners (nur lesend, über abnahme.versioniert – hier startet kein Prozess) als Menge – oder None
    (kein Ordner, kein Git, Fehler)."""
    from . import abnahme
    ordner = kern.projekt_ordner(con, pid)
    if not ordner or not os.path.isdir(ordner):
        return None
    try:
        return abnahme.versioniert(ordner)
    except Exception:                                    # noqa: BLE001 – ohne Liste: „unbekannt“, das zählt nie als Fehlen
        return None


def pfad_lage(con, pid, text):
    """[(Pfad, existiert | fehlt | unbekannt)] je Pfad aus dem Text. Ein Name ohne „/“ existiert, wenn eine versionierte Datei so heißt;
    ein Ordner, wenn eine versionierte Datei darin liegt. Ohne lesbaren Projektordner: unbekannt (zählt nie als Fehlen)."""
    liste = pfade(text)
    if not liste:
        return []
    da = _versioniert(con, pid)
    aus = []
    for p in liste:
        if da is None:
            aus.append((p, "unbekannt"))
        elif p.endswith("/"):
            aus.append((p, "existiert" if any(x.startswith(p) for x in da) else "fehlt"))
        elif "/" in p:
            aus.append((p, "existiert" if p in da else "fehlt"))
        else:
            aus.append((p, "existiert" if any(x == p or x.endswith("/" + p) for x in da) else "fehlt"))
    return aus


def _dateien(con, pid, t, fassung, ordner, lage=None):
    """Was der Gegenleser liest – als Dateien in seinem eigenen Ordner (er liest nichts sonst). A2107: dateien.md mit der Lage je Pfad."""
    from . import themen
    f = con.execute("SELECT text FROM thema_fassung WHERE thema_id = ? AND nr = ?", (t["id"], fassung)).fetchone()
    if not f:
        raise kern.AmwFehler(f"TH{t['id']} hat keine Fassung {fassung}")
    b = con.execute("SELECT id, stichwort, regel FROM beschluss WHERE projekt_id = ? AND thema = ? COLLATE NOCASE AND status = 'gilt'"
                    " ORDER BY id", (pid, t["name"])).fetchall()
    s = themen.status(con, t)
    frei = con.execute("SELECT text FROM thema_fassung WHERE thema_id = ? AND nr = ?", (t["id"], s["freigegeben"])).fetchone() \
        if s["freigegeben"] and s["freigegeben"] != fassung else None
    teile = {"thema.md": f"# {t['name']} – Fassung {fassung}\n\n{f['text']}\n",
             "beschluesse.md": f"# Geltende Beschlüsse zu „{t['name']}“\n\n"
                               + ("\n".join(f"- B{x['id']} {x['stichwort']}: {x['regel']}" for x in b) or "(keine)") + "\n"}
    if frei:
        teile["freigegeben.md"] = f"# {t['name']} – zuletzt freigegeben (Fassung {s['freigegeben']})\n\n{frei['text']}\n"
    if lage:
        teile["dateien.md"] = ("# Dateien aus dem Thema – im Projektordner (git ls-files)\n\n"
                               + "\n".join(f"- `{p}`: {z}" for p, z in lage) + "\n")
    for name, text in teile.items():
        with open(os.path.join(ordner, name), "w", encoding="utf-8", newline="\n") as d:
            d.write(text)
    return sorted(teile)


def lesen(con, pid, t, fassung, modell, prog=None, zusatz=None):
    """Der Gegenleser selbst, in einem leeren eigenen Ordner (wie ein Platz). Rückgabe {"einwaende", "usd", "fehler", "lauf"}."""
    f = con.execute("SELECT text FROM thema_fassung WHERE thema_id = ? AND nr = ?", (t["id"], fassung)).fetchone()
    lage = pfad_lage(con, pid, f["text"] if f else "")                                     # A2107: je Pfad existiert/fehlt
    r = claude_start.zuarbeit(con, "gegenlesen",
                              lambda klon: ROLLEN["gegenlesen"]["auftrag"] + " " + NICHT_SICHTBAR
                              + "\n\nDateien: " + ", ".join(_dateien(con, pid, t, fassung, klon, lage)),
                              modell, EFFORT.get(modell, "low"), prog=prog, zusatz=zusatz, frist_s=FRIST_S)    # A2304
    erg = r.get("ergebnis") or {}
    usd = erg.get("total_cost_usd")
    if r.get("abweichungen"):
        return {"einwaende": None, "usd": usd, "fehler": "; ".join(r["abweichungen"])[:500], "lauf": r,
                "frist": any(str(a).startswith("Frist ") for a in r["abweichungen"])}       # TH163 F4 (d)
    text = (erg.get("result") or "").strip()
    if r.get("rc") != 0 or erg.get("is_error") or not text:
        return {"einwaende": None, "usd": usd, "fehler": r.get("fehler") or f"kein Ergebnis (rc {r.get('rc')})", "lauf": r}
    return {"einwaende": text[:6000], "usd": usd, "fehler": None, "lauf": r}


def heute_usd(con, pid, tag=None):
    """A2532 (TL #41802): Kosten der Gegenleser des Projekts heute (Ortszeit) – für „Gegenleser · x $ heute“ im Leitstand. Ohne Grenze."""
    from . import planer
    tag = tag or planer._tag()
    summe = 0.0
    for r in con.execute("SELECT zeit_utc, text FROM plan_ereignis WHERE projekt_id = ? AND art = ?", (pid, FERTIG)):
        if planer._tag(r["zeit_utc"]) != tag:
            continue
        try:
            usd = json.loads(r["text"] or "{}").get("usd")
        except ValueError:
            continue
        if isinstance(usd, (int, float)):
            summe += usd
    return round(summe, 2)


def abschliessen(con, pid, tid, fassung, aus, lauf=None):
    """Ergebnis eintragen und dem Pfleger (sonst dem Lead) schicken – auch einen Fehler, dann wartet das Thema nicht."""
    t = con.execute("SELECT * FROM thema WHERE id = ? AND projekt_id = ?", (tid, pid)).fetchone()
    an = (t["pfleger"] if t and t["pfleger"] and t["pfleger"] != kern.ENTWICKLER else None) or kern.lead(con, pid)
    kosten = f"{aus['usd']:.2f} $" if isinstance(aus.get("usd"), (int, float)) else "Kosten unbekannt"
    with db.schreiben(con):
        db.einfuegen(con, "plan_ereignis", projekt_id=pid, zeit_utc=db.jetzt(), von="AMW", art=FERTIG,
                     text=json.dumps({"thema": tid, "fassung": fassung, "rolle": "gegenlesen", "modell": aus.get("modell"),
                                      "einwaende": aus.get("einwaende"), "usd": aus.get("usd"), "lauf": lauf, "fehler": aus.get("fehler")},
                                     ensure_ascii=False))
        if an and an != kern.ENTWICKLER and t:
            name = t["name"][:60]
            if aus.get("fehler"):
                kern._posten(con, pid, "AMW", an, "meldung", f"Thema „{name}“: Gegenlesen von Fassung {fassung} ging nicht",
                             f"TH{tid}: {aus['fehler']}\nDie Fassung wartet trotzdem auf {kern.entwickler_name(con, pid)}."
                             + ("\nEin Fall für die Problem-Leiter (TH178) – bis sie läuft, kommt diese Meldung zu dir: bitte"
                                " nachsehen, warum der Gegenleser hängt." if aus.get("haengt") else ""))
            else:
                keine = keine_einwaende(aus["einwaende"])
                mensch = not keine and runden(con, pid, tid) >= RUNDEN_BIS_MENSCH      # TH163 F4 (c)
                kern._posten(con, pid, "AMW", an, "meldung" if keine else "auftrag",
                             f"Thema „{name}“: Gegenleser zu Fassung {fassung} – " + ("keine Einwände" if keine else "Einwände"),
                             f"TH{tid} Fassung {fassung}, gegengelesen ({aus.get('modell')}, {kosten}" + (f", L{lauf}" if lauf else "")
                             + f"):\n\n{aus['einwaende']}\n\n"
                             + (f"Die Fassung wartet jetzt auf {kern.entwickler_name(con, pid)}." if keine else
                                f"Das ist die {RUNDEN_BIS_MENSCH}. Runde mit Einwänden: das Thema geht mit den offenen Einwänden und"
                                f" deinen Antworten an {kern.entwickler_name(con, pid)}, er entscheidet. Antworten kannst du weiter:"
                                f" amw thema einwaende-erledigt TH{tid} --text-datei …." if mensch else
                                f"Das Thema bleibt in Arbeit, bis du antwortest (A2305): neue Fassung – amw thema pflegen TH{tid}"
                                f" --text-datei … – oder je Einwand ein Satz, warum er erledigt ist – amw thema einwaende-erledigt"
                                f" TH{tid} --text-datei …. Erst dann wartet sie auf {kern.entwickler_name(con, pid)}."))


def _neu_lesen(con, pid, t, fassung, modell, erst, fortschritt, name, prog=None, zusatz=None):
    """TH163 F4 (d): der erste Gegenleser lieferte in FRIST_S nichts – Ereignis NEUSTART, ein zweiter Versuch; liefert auch er
    nichts, ist es ein Fall (haengt: Meldung an den Pfleger, solange die Problem-Leiter TH178 nicht läuft). Kosten zählen zusammen."""
    with db.schreiben(con):
        db.einfuegen(con, "plan_ereignis", projekt_id=pid, zeit_utc=db.jetzt(), von="AMW", art=NEUSTART,
                     text=json.dumps({"thema": t["id"], "fassung": fassung, "grund": erst.get("fehler")}, ensure_ascii=False))
    fortschritt(was=f"{name}: nach {FRIST_S // 60} min ohne Ergebnis – neu gestartet", sofort=True)
    aus = lesen(con, pid, t, fassung, modell, prog=prog, zusatz=zusatz)
    usd = [x for x in (erst.get("usd"), aus.get("usd")) if isinstance(x, (int, float))]
    aus["usd"] = round(sum(usd), 4) if usd else None
    if aus.get("frist"):
        aus["haengt"] = True
        aus["fehler"] = f"zweimal {FRIST_S // 60} min ohne Ergebnis (einmal neu gestartet) – {aus.get('fehler')}"[:500]
    return aus


def ausfuehren(con, pid, tid, fassung, prog=None, zusatz=None):
    """Als angemeldeter Lauf der Lauf-Schlange (leicht): warten, bis er dran ist, lesen, abschließen. Ein Fehler wird eingetragen."""
    from . import belegung, betrieb
    an = [e for e in _ereignisse(con, pid, tid, ANGESTOSSEN) if e.get("fassung") == fassung]
    modell = (an[-1].get("modell") if an else None) or MODELLE[einstellung(con, pid) if einstellung(con, pid) != "aus" else "haiku"]
    t = con.execute("SELECT * FROM thema WHERE id = ? AND projekt_id = ?", (tid, pid)).fetchone()
    agent = kern.lead(con, pid) or kern.ENTWICKLER
    lid = betrieb.lauf_start(con, pid, agent, f"Gegenlesen TH{tid} Fassung {fassung} ({modell}, A1914, automatisch)", None, False, False,
                             None, warten=True, waechter=os.getpid(), befehl=None, ordner=None, selbst=True,
                             ohne_klon=True)   # A1948: kein Weckruf; A2297: ohne Klon des Leads
    belegung.lauf_merken(lid, os.getpid())
    name = f"TH{tid}" + (f" {t['name']}" if t else "")
    fortschritt = functools.partial(planer_fortschritt.melden_still, con, pid, lid, art="gegenlesen", thema=tid, agent=agent,
                                    modell=modell, fassung=fassung, **planer_fortschritt.vom(an[-1] if an else {}))            # A2025: Stand in der AMW, gedrosselt
    fortschritt(was=f"{name}: wartet auf einen Platz in der Lauf-Schlange",
                dauer_s=planer_fortschritt.schaetzung(con, pid, "gegenlesen"), sofort=True)
    aus = None
    try:
        while True:
            l = betrieb.lauf_zeile(con, pid, lid)
            if l["status"] == "laeuft":
                break
            if l["status"] in ("fertig", "abgebrochen"):
                raise RuntimeError(f"L{lid} ist {l['status']} – nicht gegengelesen")
            time.sleep(5)
        betrieb.lauf_uebernehmen(con, lid, "agent")
        if not t:
            raise kern.AmwFehler(f"TH{tid} gibt es nicht")
        fortschritt(was=f"{name}: Fassung {fassung} wird gegengelesen", sofort=True)
        aus = lesen(con, pid, t, fassung, modell, prog=prog, zusatz=zusatz)
        if aus.get("frist"):                                  # TH163 F4 (d): nach 30 min ohne Ergebnis einmal neu
            aus = _neu_lesen(con, pid, t, fassung, modell, aus, fortschritt, name, prog, zusatz)
    except Exception as e:                                    # noqa: BLE001 – niemand sieht die Ausgabe: als Fehler eintragen
        aus = {"einwaende": None, "usd": None, "fehler": f"{type(e).__name__}: {e}"[:300]}
    finally:
        aus = aus or {"einwaende": None, "usd": None, "fehler": "abgebrochen"}
        aus["modell"] = modell
        kosten = f"{aus['usd']:.2f} $" if isinstance(aus.get("usd"), (int, float)) else "Kosten unbekannt"
        try:
            betrieb.lauf_ende(con, pid, agent, lid, 1 if aus.get("fehler") else 0,
                              (f"Gegenlesen TH{tid} Fassung {fassung}: " + (f"Fehler – {aus['fehler']}" if aus.get("fehler") else "fertig")
                               + f" · {kosten}")[:500])
        finally:
            belegung.lauf_vergessen(lid)
    abschliessen(con, pid, tid, fassung, aus, lid)
    if aus.get("fehler"):
        fortschritt(was=f"{name}: nicht gegengelesen", usd=aus.get("usd"), zustand="fehler", fehler=aus["fehler"])
    else:
        fortschritt(was=f"{name}: gegengelesen", usd=aus.get("usd"), zustand="fertig")
    return aus


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(prog="amw-gegenlesen")
    ap.add_argument("--projekt-id", type=int, required=True)
    ap.add_argument("--thema", type=int, required=True)
    ap.add_argument("--fassung", type=int, required=True)
    x = ap.parse_args(argv)
    con = db.verbinde()
    try:
        ausfuehren(con, x.projekt_id, x.thema, x.fassung)
    finally:
        con.close()
