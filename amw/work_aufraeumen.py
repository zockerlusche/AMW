"""A2376 (Marcel 02.12. 06:16, TL #38331, Beschluss zu TH158 „ja 1, los“): Arbeitsordner fertiger Pakete wegräumen. Wer anlegt,
räumt weg: In <platz_wurzel> (heute F:\\amw-work) lagen Hunderte alte Arbeitsordner (a1194 … a2371, *-gegen-alt-*, bilder-*, …).

Ist ein Paket fertig (die AMW setzt fertig erst nach dem Release) oder verworfen, entfernt die AMW seine Ordner auf der obersten
Ebene von <platz_wurzel> selbst: einen Worktree mit „git worktree remove“ (ohne --force) und „git worktree prune“ – der Zweig
bleibt –, einen Ordner ohne git (bilder-*, *-probe …) als Ganzes. Zuordnung Ordner → Paket über den Namen (a<nr> als eigenes Glied:
a2370, a2370-gegen-alt-3, ccamw-a2370, bilder-a2370-1) oder den Zweig des Worktrees. Nur wenn sicher:
- keine ungesicherten Änderungen (git status leer, auch keine neuen Dateien),
- kein Commit, den nur dieser Ordner hat (losgelöster Stand, der in keinem Zweig steckt),
- kein laufender oder wartender Lauf in dem Ordner, nicht der Arbeitsordner (oder ein Zusatzordner) eines Agenten,
- nie der Live-Ordner, nie buendel/nachtlauf/_archiv, kein eigener Klon (.git-Ordner) und kein Ordner, in dem git-Ordner stecken.
Im Zweifel bleibt der Ordner und steht mit Grund im Ergebnis. Die erste Runde je Projekt ist die Altlast: vorher die Liste mit Größe
je Ordner und Summe als Dokument (bericht), danach „frei vorher/nachher“ an den Lead. Jede Runde misst die Größe des
Work-Verzeichnisses je Projekt (groesse); die Anzeige im Betrieb folgt als eigener Schritt.

A2460 (KR14/B3001/B3002/B3005, Marcel 06.12.): dazu alte Versuche offener Pakete (nur losgelöste Bäume) und Kopien der AMW und der
Agenten (basis-*, stapel*, pruef*, dev*, tl-probe, ccamw*-b*; die Basis auf dem aktuellen main bleibt). LEHRE aus A2461: in Gebrauch
(in_gebrauch) ist ein Ordner, wenn sein Zweig zu einem offenen Paket gehört, in ihm in den letzten 24 h ein Lauf angemeldet war oder ein
Agent bzw. eine aktive Sitzung ihn als Arbeitsordner führt – nie nach Datei- oder Index-Zeit raten; in Gebrauch heißt: nie entfernen.
Diese neuen Arten (samt Laufausgaben, Landkarten, Claude-Ablagen und Sicherungen in platte.py) räumt die AMW erst nach der Freigabe
(freigeben): bis dahin stehen sie nur als Vorschlag in der Liste an den Lead.

A2659: Worktrees des Projekts außerhalb von <platz_wurzel> (git worktree list) meldet jede Runde im Protokoll als „außerhalb – bleibt“
und in der Übersicht – nichts verschoben, nichts entfernt.
"""
import datetime
import json
import logging
import os
import re
import shutil
import subprocess

from . import db, kern

PAKET = re.compile(r"(?:^|[-_/])a(\d+)(?=$|[-_])", re.IGNORECASE)
NIE = {"buendel", "buendel-daten", "nachtlauf", "nachtlauf-daten", "_archiv", "_loeschen", "_alt"}
SCHLUSS = ("fertig", "verworfen")
KOPIE = re.compile(r"^(?:basis-|ccamw\d*-basis-|stapel\d|pruef\d|st\d+-fix|dev\d*$|amw-dev|tl-probe$|ccamw\d*-b\d)", re.IGNORECASE)
LAUF_FRISCH_S = 24 * 3600       # LEHRE A2461: war in einem Ordner seit so vielen Sekunden ein Lauf angemeldet, ist er in Gebrauch
GIT_S = 600                     # worktree remove eines großen Baums (node_modules, Bilder) dauert


def _datei(name):
    return os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"), "amw", name)


def _merk_lesen():
    try:
        with open(_datei("work_aufraeumen.json"), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def _merk_schreiben(d):
    pfad = _datei("work_aufraeumen.json")
    try:
        os.makedirs(os.path.dirname(pfad), exist_ok=True)
        tmp = f"{pfad}.{os.getpid()}.tmp"
        with open(tmp, "w", encoding="utf-8", newline="\n") as f:
            json.dump(d, f, ensure_ascii=False)
        os.replace(tmp, pfad)
    except OSError:
        pass


PROTOKOLL_ZEILEN = 20000         # so viele Zeilen behält aufraeumen-protokoll.jsonl (ältere fallen vorne weg)


def _protokollieren(art, eintraege):
    """Jede Entfernung eine Zeile in %LOCALAPPDATA%/amw/aufraeumen-protokoll.jsonl: {"zeit_utc", "art", "was", "bytes"[, "wohin"]}."""
    if not eintraege:
        return
    pfad, zeit = _datei("aufraeumen-protokoll.jsonl"), db.jetzt()
    try:
        os.makedirs(os.path.dirname(pfad), exist_ok=True)
        with open(pfad, "a", encoding="utf-8", newline="\n") as f:
            for x in eintraege:
                z = {"zeit_utc": zeit, "art": art, "was": x.get("pfad") or x.get("was"), "bytes": x.get("bytes")}
                if x.get("wohin"):
                    z["wohin"] = x["wohin"]
                if x.get("grund"):                         # A2659: gemeldet, nicht entfernt („außerhalb – bleibt“)
                    z["grund"] = x["grund"]
                f.write(json.dumps(z, ensure_ascii=False) + "\n")
        if os.path.getsize(pfad) > PROTOKOLL_ZEILEN * 300:
            zeilen = open(pfad, encoding="utf-8").read().splitlines()[-PROTOKOLL_ZEILEN // 2:]
            with open(pfad, "w", encoding="utf-8", newline="\n") as f:
                f.write("\n".join(zeilen) + "\n")
    except OSError:
        pass


def stand():
    """Für Betrieb › Sicherungen: {"frei": freigegeben?, "zeit_utc", "anzahl", "bytes"} der letzten Runde (vor der ersten: None/0)."""
    m = _merk_lesen()
    letzte = m.get("letzte") or {}
    return {"frei": bool(m.get("kr14_frei_utc")), "zeit_utc": letzte.get("zeit_utc"), "anzahl": letzte.get("anzahl", 0),
            "bytes": letzte.get("bytes", 0)}


def protokoll(n=None):
    """Die Zeilen aus aufraeumen-protokoll.jsonl (älteste zuerst; n: nur die letzten n)."""
    try:
        with open(_datei("aufraeumen-protokoll.jsonl"), encoding="utf-8") as f:
            zeilen = [json.loads(z) for z in f if z.strip()]
    except (OSError, ValueError):
        return []
    return zeilen[-n:] if n else zeilen


def paket_aufraeumen(con, pid, aid, log=None):
    """TL #41108 (B3010): fester Schritt nach „live ok“ (A2462) und nach dem Zurückrollen (A2463). Entfernt die Arbeitskopien des Pakets
    A<aid> in den Arbeitsplatz-Ordnern des Projekts – außer in Gebrauch (laufender/angemeldeter Lauf, Arbeitsordner eines Agenten oder
    einer aktiven Sitzung), mit ungesicherten Änderungen oder einem Commit, den nur dieser Ordner hat – und die Claude-Ablagen seiner
    beendeten Sitzungen (nach der Freigabe). Jede Entfernung im Protokoll. Rückgabe {"entfernt": [...], "bleibt": [...]}."""
    log = log or logging.getLogger("amw.dienst")
    erg = {"entfernt": [], "bleibt": []}
    schutz = _geschuetzt(con)
    for w_pid, wurzel in wurzeln(con):
        if w_pid != pid:
            continue
        try:
            eintraege = [e for e in os.scandir(wurzel) if e.is_dir(follow_symlinks=False)]
        except OSError:
            continue
        for e in eintraege:
            if e.name.lower() in NIE:
                continue
            l = lage(e.path)
            if paket(e.name, l.get("zweig")) != aid:
                continue
            p = _norm(e.path)
            x = {"pfad": e.path, "name": e.name, "paket": aid, "art": l["art"], "haupt": l.get("haupt"), "grund": None, "bytes": None}
            if any(_in(p, s) or _in(s, p) for s in schutz if s and "Live-Ordner" in schutz[s]):
                x["grund"] = "Live-Ordner eines Projekts"
            else:
                x["grund"] = in_gebrauch(con, e.path, l.get("zweig"), fuer_paket=aid)
            if x["grund"]:
                pass
            elif l["art"] == "klon":
                x["grund"] = "eigener Klon (.git-Ordner) – nicht angefasst"
            elif l["art"] == "worktree" and not l["haupt"]:
                x["grund"] = "git antwortet nicht"
            elif l["art"] == "worktree" and not l["sauber"]:
                x["grund"] = "ungesicherte Änderungen (git status nicht leer)"
            elif l["art"] == "worktree" and not l["gesichert"]:
                x["grund"] = "Commit nur in diesem Ordner (in keinem Zweig)"
            elif l["art"] == "ordner" and _messen(e.path)[1]:
                x["grund"] = "enthält git-Ordner oder Worktrees"
            if not x["grund"]:
                x["bytes"] = _messen(e.path)[0]
                x["grund"] = entfernen(x)
            (erg["bleibt"] if x["grund"] else erg["entfernt"]).append(x)
    from . import platte
    sitzungen = {r[0] for r in con.execute("SELECT claude_sitzung FROM sitzung WHERE aufgabe_id = ? AND claude_sitzung IS NOT NULL", (aid,))}
    if sitzungen:
        c = platte.claude_aufraeumen(con, nur=sitzungen)
        erg["entfernt"] += c["entfernt"]
        erg["bleibt"] += [x for x in c["bleibt"] if os.path.basename(x["pfad"]) in sitzungen]
    _protokollieren(f"paket A{aid}", erg["entfernt"])
    log.info("Aufräumen A%s: %d entfernt, %d bleiben", aid, len(erg["entfernt"]), len(erg["bleibt"]))
    return erg


def freigeben(von):
    """A2460: die Regeln von KR14 (alte Versuche, Kopien, Laufausgaben, Landkarten, Claude-Ablagen, Sicherungen) auf diesem PC scharf
    schalten – nach dem Ja des Leads zur ersten Liste. Rückgabe: Zeitpunkt (UTC)."""
    m = _merk_lesen()
    m["kr14_frei_utc"], m["kr14_frei_von"] = db.jetzt(), von
    _merk_schreiben(m)
    return m["kr14_frei_utc"]


def freigegeben():
    return bool(_merk_lesen().get("kr14_frei_utc"))


def altlast_offen(pid):
    """Ist die erste Runde (Altlast mit Liste und Meldung) für Projekt `pid` auf diesem PC noch nicht gelaufen?"""
    return not (_merk_lesen().get("projekte") or {}).get(str(pid), {}).get("altlast_utc")


def groesse(pid):
    """Größe des Work-Verzeichnisses von Projekt `pid` in Bytes aus der letzten Runde – None, wenn noch nicht gemessen."""
    return (_merk_lesen().get("projekte") or {}).get(str(pid), {}).get("bytes")


def _norm(pfad):
    return os.path.normcase(os.path.normpath(os.path.abspath(pfad))) if pfad else ""


def _in(innen, aussen):
    """Liegt `innen` in `aussen` (oder ist es)?"""
    return innen == aussen or innen.startswith(aussen.rstrip(os.sep) + os.sep)


def wurzeln(con):
    """[(pid, platz_wurzel)] – Projekte, deren Einstellungen einen Ordner der Arbeitsplätze nennen."""
    aus = []
    for pid, e in con.execute("SELECT id, einstellungen FROM projekt ORDER BY id").fetchall():
        try:
            w = (json.loads(e or "{}").get("platz_wurzel") or "").strip()
        except ValueError:
            continue
        if w and os.path.isdir(w):
            aus.append((pid, w))
    return aus


def _git(pfad, *args, timeout=60):
    try:
        return subprocess.run(["git", "-C", pfad, *args], capture_output=True, text=True, timeout=timeout, stdin=subprocess.DEVNULL,
                              encoding="utf-8", errors="replace", creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.SubprocessError):
        return None


def _aus(pfad, *args):
    """Ausgabe eines git-Befehls (ohne Rand) – None, wenn git scheitert."""
    r = _git(pfad, *args)
    return r.stdout.strip() if r is not None and r.returncode == 0 else None


def _messen(pfad):
    """(Bytes, steckt ein git-Eintrag darin) – über os.scandir, Größe aus dem Verzeichnis-Eintrag."""
    summe, offen, mit_git = 0, [pfad], False
    while offen:
        try:
            with os.scandir(offen.pop()) as it:
                for e in it:
                    try:
                        if e.name == ".git":
                            mit_git = True
                        if e.is_dir(follow_symlinks=False):
                            offen.append(e.path)
                        elif not e.is_symlink():
                            summe += e.stat(follow_symlinks=False).st_size
                    except OSError:
                        continue
        except OSError:
            continue
    return summe, mit_git


def lage(pfad):
    """Was der Ordner ist: {"art": worktree|klon|ordner, "zweig", "haupt", "sauber", "gesichert"} – für einen Worktree aus git."""
    g = os.path.join(pfad, ".git")
    if os.path.isdir(g):
        return {"art": "klon"}
    if not os.path.isfile(g):
        return {"art": "ordner"}
    gemeinsam = _aus(pfad, "rev-parse", "--path-format=absolute", "--git-common-dir")
    status = _aus(pfad, "status", "--porcelain", "--untracked-files=all")
    zweig = _aus(pfad, "symbolic-ref", "--quiet", "--short", "HEAD") or ""
    l = {"art": "worktree", "zweig": zweig, "haupt": None, "sauber": False, "gesichert": False}
    if gemeinsam is None or status is None:
        return l
    l["haupt"] = os.path.dirname(gemeinsam.rstrip("/\\"))
    l["sauber"] = not status
    if zweig:
        l["gesichert"] = True                              # der Zweig bleibt nach worktree remove – seine Commits auch
    else:
        # nicht „git branch --contains“: losgelöst listet es „(no branch)“ und wäre nie leer (L5242)
        l["gesichert"] = bool(_aus(pfad, "for-each-ref", "--contains", "HEAD", "--format=%(refname)",
                                   "refs/heads", "refs/remotes"))
    return l


def paket(name, zweig=None):
    """A-Nummer aus dem Ordnernamen, sonst aus dem Zweig – None ohne Zuordnung."""
    for t in (name, zweig or ""):
        m = PAKET.search(t)
        if m:
            return int(m.group(1))
    return None


def _geschuetzt(con):
    """{normierter Pfad: Grund} – Ordner, die nie weggeräumt werden (Läufe, Agenten, Live-Ordner)."""
    s = {}
    for (o,) in con.execute("SELECT ordner FROM lauf WHERE status IN ('angemeldet', 'laeuft') AND ordner IS NOT NULL"):
        s[_norm(o)] = "laufender oder wartender Lauf"
    for o, z in con.execute("SELECT ordner, zusatzordner FROM agent"):
        for p in [o] + (json.loads(z) if z and z.strip().startswith("[") else []):
            if p:
                s[_norm(p)] = "Arbeitsordner eines Agenten"
    for (r,) in con.execute("SELECT pfad_repo FROM projekt WHERE pfad_repo IS NOT NULL AND pfad_repo != ''"):
        s[_norm(r)] = "Live-Ordner eines Projekts"
    return s


def _seit_utc(sekunden, jetzt=None):
    j = jetzt or datetime.datetime.now(datetime.timezone.utc)
    return (j - datetime.timedelta(seconds=sekunden)).strftime("%Y-%m-%dT%H:%M:%SZ")


def in_gebrauch(con, pfad, zweig=None, jetzt=None, fuer_paket=None):
    """LEHRE A2461: Grund, warum der Ordner in Gebrauch ist – None, wenn nicht. In Gebrauch: sein Zweig gehört zu einem offenen Paket
    (nicht fertig/verworfen), in ihm (oder darunter) ist ein Lauf angemeldet oder war es in den letzten 24 h, oder er ist (oder enthält)
    den Arbeitsordner eines Agenten bzw. einer aktiven Sitzung. Datei- und Index-Zeiten zählen nie.
    fuer_paket (paket_aufraeumen nach „live ok“ bzw. dem Zurückrollen): der Zweig dieses Pakets und seine beendeten Läufe zählen nicht
    mehr – ein angemeldeter oder laufender Lauf, Agent und Sitzung schon."""
    p = _norm(pfad)
    nr = paket("", zweig) if zweig else None
    if nr is not None and nr != fuer_paket:
        r = con.execute("SELECT status FROM aufgabe WHERE id = ?", (nr,)).fetchone()
        if r and r[0] not in SCHLUSS:
            return f"Zweig {zweig} gehört zu offenem Paket A{nr} ({r[0]})"
    seit = "9999" if fuer_paket is not None else _seit_utc(LAUF_FRISCH_S, jetzt)
    for lid, o in con.execute("SELECT id, ordner FROM lauf WHERE ordner IS NOT NULL AND (status IN ('angemeldet', 'laeuft')"
                              " OR angemeldet_utc >= ?)", (seit,)):
        if _in(_norm(o), p):
            return f"Lauf L{lid} in diesem Ordner (läuft oder in den letzten 24 h)"
    for o, z in con.execute("SELECT ordner, zusatzordner FROM agent"):
        for a in [o] + (json.loads(z) if z and z.strip().startswith("[") else []):
            if a and _in(_norm(a), p):
                return "Arbeitsordner eines Agenten"
    for (a,) in con.execute("SELECT arbeitsordner FROM sitzung WHERE zustand IN ('aktiv', 'ruht') AND arbeitsordner IS NOT NULL"):
        if a and _in(_norm(a), p):
            return "Arbeitsordner einer aktiven Sitzung"
    return None


BASIS_BEHALTEN = 2              # TL #41097: die 2 neuesten basis-* bleiben immer (Sprachprüfung gegen Start-Commits offener Prüfbitten)


def _neueste_basis(eintraege):
    """Namen der BASIS_BEHALTEN neuesten basis-Kopien – neu heißt: die meisten Commits bis zu ihrem Stand (auf dem geradlinigen main
    ist der spätere Stand der längere), nie Datei- oder Index-Zeit."""
    zaehl = []
    for e in eintraege:
        if e.name.lower().startswith(("basis-", "ccamw-basis-")) and os.path.isfile(os.path.join(e.path, ".git")):
            n = _aus(e.path, "rev-list", "--count", "HEAD")
            if n and n.isdigit():
                zaehl.append((int(n), e.name))
    return {name for _, name in sorted(zaehl, reverse=True)[:BASIS_BEHALTEN]}


def pruefen(con, pid, wurzel):
    """Jeder Ordner auf der obersten Ebene von `wurzel`: (weg, bleibt) – Einträge {"pfad", "name", "paket", "art", "grund", "bytes"}."""
    schutz = _geschuetzt(con)
    try:
        eintraege = sorted((e for e in os.scandir(wurzel) if e.is_dir(follow_symlinks=False)), key=lambda e: e.name.lower())
    except OSError:
        eintraege = []
    weg, bleibt = [], []
    basis_bleibt = _neueste_basis(eintraege)
    for e in eintraege:
        x = {"pfad": e.path, "name": e.name, "paket": None, "art": None, "grund": None, "bytes": None}
        p = _norm(e.path)
        if e.name.lower() in NIE:
            x["grund"] = "Ordner der AMW (Bündel, Nachtlauf, Archiv)"
        elif any(_in(p, s) or _in(s, p) for s in schutz if s and "Live-Ordner" in schutz[s]):
            x["grund"] = "Live-Ordner eines Projekts"
        if x["grund"]:
            bleibt.append(x)
            continue
        l = lage(e.path)
        x["art"] = l["art"]
        x["paket"] = paket(e.name, l.get("zweig"))
        status = None
        if x["paket"] is not None:
            r = con.execute("SELECT status FROM aufgabe WHERE id = ? AND projekt_id = ?", (x["paket"], pid)).fetchone()
            status = r[0] if r else None
        treffer = next((schutz[s] for s in schutz if s and _in(s, p)), None)
        kopie = bool(KOPIE.match(e.name))
        if not treffer:
            treffer = in_gebrauch(con, e.path, l.get("zweig"))
        if kopie and l["art"] in ("worktree", "ordner"):
            x["neu"] = "Kopie"
            if e.name in basis_bleibt:
                x["grund"] = f"eine der {BASIS_BEHALTEN} neuesten Basis-Kopien"
        elif x["paket"] is None or status is None:
            x["grund"] = "kein Paket zugeordnet"
        elif status not in SCHLUSS:
            if l["art"] == "worktree" and not l.get("zweig") and not treffer:
                x["neu"] = f"alter Versuch von A{x['paket']} ({status}, losgelöst)"
            else:
                x["grund"] = treffer or f"Paket A{x['paket']} noch offen ({status})"
        if x["grund"]:
            pass
        elif treffer:
            x["grund"] = treffer
        elif l["art"] == "klon":
            x["grund"] = "eigener Klon (.git-Ordner) – nicht angefasst"
        elif l["art"] == "worktree" and not l["haupt"]:
            x["grund"] = "git antwortet nicht"
        elif l["art"] == "worktree" and not l["sauber"]:
            x["grund"] = "ungesicherte Änderungen (git status nicht leer)"
        elif l["art"] == "worktree" and not l["gesichert"]:
            x["grund"] = "Commit nur in diesem Ordner (in keinem Zweig)"
        elif l["art"] == "ordner":
            x["bytes"], mit_git = _messen(e.path)
            if mit_git:
                x["grund"] = "enthält git-Ordner oder Worktrees"
        if l["art"] == "worktree":
            x["haupt"] = l["haupt"]
        (bleibt if x["grund"] else weg).append(x)
    return weg, bleibt


def entfernen(x):
    """Einen Ordner aus `pruefen` wegräumen. Worktree: git worktree remove (ohne --force – git verweigert, was nicht sauber ist) und
    prune; Ordner ohne git: als Ganzes. Rückgabe: Fehlertext oder None."""
    if x.get("art") == "worktree":
        r = _git(x["haupt"], "worktree", "remove", x["pfad"], timeout=GIT_S)
        if r is None:
            return "git fehlt"
        if r.returncode != 0:
            return "git worktree remove: " + ((r.stderr or r.stdout or "").strip().splitlines() or ["?"])[-1]
        _git(x["haupt"], "worktree", "prune", timeout=GIT_S)
    else:
        shutil.rmtree(x["pfad"], ignore_errors=True)
    return "nicht ganz entfernt" if os.path.lexists(x["pfad"]) else None


def _frei(pfad):
    try:
        return shutil.disk_usage(pfad).free
    except OSError:
        return None


def _gb(b):
    return "?" if b is None else f"{b / 2 ** 30:.1f}".replace(".", ",")


def _liste_md(wurzel, weg, bleibt, frei, vorschlag=()):
    zeilen = [f"# Arbeitsordner in {wurzel} (A2376)", "",
              f"- frei auf dem Laufwerk vorher: {_gb(frei)} GB",
              f"- wird weggeräumt: {len(weg)} Ordner, {_gb(sum(x['bytes'] or 0 for x in weg))} GB",
              f"- bleibt liegen: {len(bleibt)} Ordner, {_gb(sum(x['bytes'] or 0 for x in bleibt))} GB",
              f"- Summe: {len(weg) + len(bleibt)} Ordner, {_gb(sum(x['bytes'] or 0 for x in weg + bleibt))} GB"]
    zeilen += ["", "## Wird weggeräumt", ""]
    zeilen += [f"- {x['name']} – A{x['paket']} – {x['art']} – {_gb(x['bytes'])} GB" for x in sorted(weg, key=lambda x: -(x["bytes"] or 0))]
    if vorschlag:                                          # A2460: neue Arten vor der Freigabe
        zeilen += ["", "## Nach der Freigabe (KR14, A2460) – heute nur Liste", ""]
        zeilen += [f"- {x['name']} – {x['neu']} – {x['art']} – {_gb(x['bytes'])} GB" for x in sorted(vorschlag, key=lambda x: -(x["bytes"] or 0))]
    zeilen += ["", "## Bleibt liegen", ""]
    zeilen += [f"- {x['name']} – {x['grund']} – {_gb(x['bytes'])} GB" for x in sorted(bleibt, key=lambda x: -(x["bytes"] or 0))]
    return "\n".join(zeilen) + "\n"


AUSSEN = "außerhalb – bleibt"


def ausserhalb(con, pid, wurzel):
    """A2659: Worktrees des Projekt-Repos, die nicht unter `wurzel` liegen (z. B. neben dem Projektordner, weil „paket holen“ früher
    keinen Ort nannte) – [{"pfad", "zweig", "grund"}]. Nur melden: nichts verschieben, nichts entfernen (sie gehören dem Projekt)."""
    r = con.execute("SELECT pfad_repo FROM projekt WHERE id = ?", (pid,)).fetchone()
    repo = kern.projekt_ordner(con, pid) or (r[0] if r else None)
    if not repo or not os.path.isdir(repo):
        return []
    liste = _aus(repo, "worktree", "list", "--porcelain")
    if liste is None:
        return []
    w, haupt, aus, x = _norm(wurzel), None, [], None
    for zeile in liste.splitlines() + [""]:
        if zeile.startswith("worktree "):
            x = {"pfad": os.path.normpath(zeile[len("worktree "):]), "zweig": None, "grund": AUSSEN}
        elif zeile.startswith("branch ") and x:
            x["zweig"] = zeile[len("branch "):].removeprefix("refs/heads/")
        elif not zeile and x:
            if haupt is None:                              # der erste Eintrag ist der Projektordner selbst
                haupt = x["pfad"]
            elif not _in(_norm(x["pfad"]), w) and os.path.isdir(x["pfad"]):
                aus.append(x)
            x = None
    return aus


def _projekt_runde(con, pid, wurzel, altlast, probe, log, jetzt):
    aussen = ausserhalb(con, pid, wurzel)
    if aussen:
        log.info("Arbeitsordner von Projekt %s außerhalb von %s: %d (bleiben)", pid, wurzel, len(aussen))
        if not probe:
            _protokollieren("ausserhalb", [{"was": x["pfad"], "grund": AUSSEN} for x in aussen])
    weg, bleibt = pruefen(con, pid, wurzel)
    vorschlag = []
    if not freigegeben():                                  # A2460: neue Arten erst nach der Freigabe – bis dahin nur Liste
        vorschlag = [x for x in weg if x.get("neu")]
        weg = [x for x in weg if not x.get("neu")]
    frei_vorher = _frei(wurzel)
    p = {"wurzel": wurzel, "weg": weg, "bleibt": bleibt, "vorschlag": vorschlag, "entfernt": [], "altlast": altlast, "liste": None,
         "frei_vorher": frei_vorher, "frei_nachher": None, "bytes": None, "ausserhalb": aussen}
    if altlast:                                            # Liste mit Größe je Ordner: auch was bleibt
        for x in weg + bleibt + vorschlag:
            if x["bytes"] is None:
                x["bytes"] = _messen(x["pfad"])[0]
        p["liste"] = _datei(f"work-altlast-{pid}-{jetzt.strftime('%Y-%m-%d-%H%M')}.md")
        try:
            os.makedirs(os.path.dirname(p["liste"]), exist_ok=True)
            with open(p["liste"], "w", encoding="utf-8", newline="\n") as f:
                f.write(_liste_md(wurzel, weg, bleibt, frei_vorher, vorschlag))
        except OSError as x:
            log.warning("Arbeitsordner: Liste %s nicht schreibbar (%s) – nichts weggeräumt", p["liste"], x)
            p["weg"], p["liste"] = [], None
            return p
        if not probe:
            from . import dokumente
            try:
                dokumente.ablegen(con, pid, "AMW", p["liste"], titel=f"Arbeitsordner in {wurzel} – Altlast (A2376)", art="bericht")
            except Exception as x:                         # noqa: BLE001 – ohne Dokument wird nichts weggeräumt
                log.warning("Arbeitsordner: Dokument in Projekt %s: %s – nichts weggeräumt", pid, x)
                p["weg"] = []
                return p
    if probe:
        return p
    for x in weg:
        if x["bytes"] is None:
            x["bytes"] = _messen(x["pfad"])[0]
        fehler = entfernen(x)
        if fehler:
            x["grund"] = fehler
            bleibt.append(x)
        else:
            p["entfernt"].append(x)
    _protokollieren("ordner", p["entfernt"])
    p["frei_nachher"] = _frei(wurzel)
    p["bytes"] = _messen(wurzel)[0]
    log.info("Arbeitsordner %s: %d weggeräumt, %d bleiben", wurzel, len(p["entfernt"]), len(bleibt))
    if altlast:
        lead = kern.lead(con, pid)
        kurz = f"Arbeitsordner weggeräumt: frei vorher {_gb(frei_vorher)} GB, nachher {_gb(p['frei_nachher'])} GB"
        text = (f"{kurz} ({wurzel}). Weggeräumt: {len(p['entfernt'])} Ordner fertiger oder verworfener Pakete. Liegen gelassen: "
                f"{len(bleibt)} Ordner mit Grund (Liste im Dokument).")
        if lead:
            try:
                with db.schreiben(con):
                    kern._posten(con, pid, "AMW", lead, "meldung", kurz, text)
            except Exception as x:                         # noqa: BLE001
                log.warning("Arbeitsordner: Meldung an %s: %s", lead, x)
    return p


def _gb_summe(liste):
    return _gb(sum(x.get("bytes") or 0 for x in liste))


def uebersicht_md(erg):
    """A2460: was die Regeln von KR14/B3002 wegräumen würden (bzw. weggeräumt haben) – als Markdown für die Liste an den Lead und für
    `amw rechner aufraeumen`. Abschnitte: Arbeitsordner je Projekt, Laufausgaben/Landkarten, Sicherungen, Claude-Ablagen."""
    z = ["# Aufräumen nach KR14 (A2460) – " + ("Liste vor der Freigabe" if not freigegeben() else "Stand"), ""]
    for pid, p in (erg.get("projekte") or {}).items():
        ordner = (p.get("weg") or []) + (p.get("vorschlag") or [])
        for x in ordner:
            if x.get("bytes") is None:
                x["bytes"] = _messen(x["pfad"])[0]
        z += [f"## Arbeitsordner in {p['wurzel']} (Projekt {pid}): {len(ordner)}, {_gb_summe(ordner)} GB", ""]
        z += [f"- {x['name']} – {x.get('neu') or ('A' + str(x['paket']) + ' fertig/verworfen')} – {_gb(x['bytes'])} GB"
              for x in sorted(ordner, key=lambda x: x["name"])]
        z += ["", f"Bleiben: {len(p.get('bleibt') or [])} Ordner mit Grund (z. B. in Gebrauch: Zweig eines offenen Pakets, Lauf"
                  " in den letzten 24 h, Arbeitsordner).", ""]
        if p.get("ausserhalb"):                            # A2659: nur gemeldet
            z += [f"Außerhalb von {p['wurzel']}: {len(p['ausserhalb'])} Arbeitsbäume des Projekts – bleiben (nichts verschoben)", ""]
            z += [f"- {x['pfad']}" + (f" ({x['zweig']})" if x.get("zweig") else "") for x in p["ausserhalb"]] + [""]
    d = erg.get("daten") or {}
    d_liste = (d.get("vorschlag") or []) + (d.get("entfernt") or [])
    z += [f"## Laufausgaben und Landkarten: {len(d_liste)}, {_gb_summe(d_liste)} GB", ""]
    s = erg.get("sicherungen") or {}
    for art, text in (("archiv", "ins Archiv (je Kalenderwoche die neueste)"), ("loeschen", "löschen (älter 7 Tage, nicht die der Woche)"),
                      ("archiv_alt", "im Archiv löschen (älter 2 Monate)")):
        liste = s.get(art) or []
        z += [f"## Sicherungen {text}: {len(liste)}, {_gb_summe(liste)} GB", ""] + [f"- {x['name']}" for x in liste] + [""]
    if s.get("warnung"):
        z += [f"**Warnung:** {s['warnung']}", ""]
    c = erg.get("claude") or {}
    c_liste = (c.get("vorschlag") or []) + (c.get("entfernt") or [])
    z += [f"## Claude-Ablagen beendeter Sitzungen: {len(c_liste)}, {_gb_summe(c_liste)} GB", ""]
    z += [f"- {x['pfad']} – {_gb(x['bytes'])} GB" for x in c_liste]
    z += ["", f"Bleiben: {len(c.get('bleibt') or [])} Sitzungsordner (aktiv, ruhend oder der AMW unbekannt).", ""]
    if not freigegeben():
        z += ["Freigabe (Lead oder Mensch): `amw rechner aufraeumen --freigeben` – erst danach löscht die AMW.", ""]
    return "\n".join(z)


def _erste_liste(con, erg, merk, log):
    """Vor der Freigabe einmal je PC: die Liste als Dokument (bericht) und eine Meldung an den Lead des ersten Projekts."""
    if freigegeben() or merk.get("kr14_liste_utc"):
        return
    anzahl = sum(len(p.get("vorschlag") or []) for p in (erg.get("projekte") or {}).values())
    anzahl += sum(len((erg.get(t) or {}).get(k) or []) for t, k in (("daten", "vorschlag"), ("claude", "vorschlag"),
                                                                   ("sicherungen", "archiv"), ("sicherungen", "loeschen")))
    if not anzahl:                                         # nichts vorzuschlagen – keine Liste
        return
    r = con.execute("SELECT id FROM projekt ORDER BY id LIMIT 1").fetchone()
    if not r:
        return
    pfad = _datei(f"aufraeumen-kr14-{datetime.datetime.now():%Y-%m-%d-%H%M}.md")
    try:
        os.makedirs(os.path.dirname(pfad), exist_ok=True)
        with open(pfad, "w", encoding="utf-8", newline="\n") as f:
            f.write(uebersicht_md(erg))
        from . import dokumente
        dokumente.ablegen(con, r[0], "AMW", pfad, titel="Aufräumen nach KR14 – Liste vor der Freigabe (A2460)", art="bericht")
        lead = kern.lead(con, r[0])
        if lead:
            with db.schreiben(con):
                kern._posten(con, r[0], "AMW", lead, "meldung", "Aufräumen nach KR14: Liste liegt – bitte prüfen, dann Freigabe",
                             f"Die Liste steht im Dokument (Aufräumen nach KR14). Gelöscht wird erst nach der Freigabe: "
                             f"amw rechner aufraeumen --freigeben. Ansehen jederzeit: amw rechner aufraeumen")
        merk["kr14_liste_utc"] = db.jetzt()
    except Exception as x:                                 # noqa: BLE001 – ohne Liste keine Freigabe, nichts verloren
        log.warning("Aufräumen: Liste an den Lead: %s: %s", type(x).__name__, x)


def runde(con, jetzt=None, log=None, probe=False):
    """Eine Runde über alle Projekte mit platz_wurzel. probe: nur prüfen (nichts wegräumen, nichts merken). Rückgabe:
    {"zeit_utc", "projekte": {str(pid): {"wurzel", "weg", "bleibt", "entfernt", "altlast", "liste", "frei_vorher", "frei_nachher", "bytes"}}}."""
    log = log or logging.getLogger("amw.dienst")
    jetzt = jetzt or datetime.datetime.now()
    zeit = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    erg = {"zeit_utc": zeit, "projekte": {}}
    merk = _merk_lesen()
    merk.setdefault("projekte", {})
    for pid, wurzel in wurzeln(con):
        altlast = altlast_offen(pid)
        p = _projekt_runde(con, pid, wurzel, altlast, probe, log, jetzt)
        erg["projekte"][str(pid)] = p
        if probe:
            continue
        m = merk["projekte"].setdefault(str(pid), {})
        m.update({"wurzel": wurzel, "zeit_utc": zeit, "bytes": p["bytes"], "entfernt": len(p["entfernt"]), "bleibt": len(p["bleibt"])})
        if altlast and p["liste"]:
            m["altlast_utc"], m["liste"] = zeit, p["liste"]
    from . import platte                                   # A2460: Laufausgaben, Landkarten, Sicherungen, Claude-Ablagen
    nur_liste = True if probe else None                    # None: scharf erst nach freigeben()
    for teil, f in (("daten", lambda: platte.daten_aufraeumen(probe=nur_liste)),
                    ("sicherungen", lambda: platte.sicherungen_rotieren(con, probe=nur_liste)),
                    ("claude", lambda: platte.claude_aufraeumen(con, probe=nur_liste))):
        try:
            erg[teil] = f()
            if not probe:
                _protokollieren(teil, (erg[teil].get("entfernt") or [])
                                + [{"was": a, "wohin": n} for a, n in erg[teil].get("archiviert") or []]
                                + [{"was": g} for g in erg[teil].get("geloescht") or []])
        except Exception as x:                             # noqa: BLE001 – ein Teil scheitert, die anderen laufen
            log.warning("Aufräumen %s: %s: %s", teil, type(x).__name__, x)
            erg[teil] = {"fehler": f"{type(x).__name__}: {x}"}
    if not probe:
        weg = [x for p in erg["projekte"].values() for x in p["entfernt"]]
        weg += [x for t in ("daten", "claude") for x in (erg.get(t) or {}).get("entfernt") or []]
        s = erg.get("sicherungen") or {}
        merk["letzte"] = {"zeit_utc": zeit, "anzahl": len(weg) + len(s.get("geloescht") or []),
                          "bytes": sum(x.get("bytes") or 0 for x in weg)
                          + sum(x["bytes"] for x in (s.get("loeschen") or []) + (s.get("archiv_alt") or [])
                                if any(g.endswith(x["name"]) for g in s.get("geloescht") or []))}
        _erste_liste(con, erg, merk, log)
        merk.setdefault("kr14_frei_utc", _merk_lesen().get("kr14_frei_utc"))
        if not merk["kr14_frei_utc"]:
            merk.pop("kr14_frei_utc")
        _merk_schreiben(merk)
    return erg
