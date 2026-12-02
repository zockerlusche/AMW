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


def pruefen(con, pid, wurzel):
    """Jeder Ordner auf der obersten Ebene von `wurzel`: (weg, bleibt) – Einträge {"pfad", "name", "paket", "art", "grund", "bytes"}."""
    schutz = _geschuetzt(con)
    try:
        eintraege = sorted((e for e in os.scandir(wurzel) if e.is_dir(follow_symlinks=False)), key=lambda e: e.name.lower())
    except OSError:
        eintraege = []
    weg, bleibt = [], []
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
        if x["paket"] is None or status is None:
            x["grund"] = "kein Paket zugeordnet"
        elif status not in SCHLUSS:
            x["grund"] = f"Paket A{x['paket']} noch offen ({status})"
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


def _liste_md(wurzel, weg, bleibt, frei):
    zeilen = [f"# Arbeitsordner in {wurzel} (A2376)", "",
              f"- frei auf dem Laufwerk vorher: {_gb(frei)} GB",
              f"- wird weggeräumt: {len(weg)} Ordner, {_gb(sum(x['bytes'] or 0 for x in weg))} GB",
              f"- bleibt liegen: {len(bleibt)} Ordner, {_gb(sum(x['bytes'] or 0 for x in bleibt))} GB",
              f"- Summe: {len(weg) + len(bleibt)} Ordner, {_gb(sum(x['bytes'] or 0 for x in weg + bleibt))} GB"]
    zeilen += ["", "## Wird weggeräumt", ""]
    zeilen += [f"- {x['name']} – A{x['paket']} – {x['art']} – {_gb(x['bytes'])} GB" for x in sorted(weg, key=lambda x: -(x["bytes"] or 0))]
    zeilen += ["", "## Bleibt liegen", ""]
    zeilen += [f"- {x['name']} – {x['grund']} – {_gb(x['bytes'])} GB" for x in sorted(bleibt, key=lambda x: -(x["bytes"] or 0))]
    return "\n".join(zeilen) + "\n"


def _projekt_runde(con, pid, wurzel, altlast, probe, log, jetzt):
    weg, bleibt = pruefen(con, pid, wurzel)
    frei_vorher = _frei(wurzel)
    p = {"wurzel": wurzel, "weg": weg, "bleibt": bleibt, "entfernt": [], "altlast": altlast, "liste": None,
         "frei_vorher": frei_vorher, "frei_nachher": None, "bytes": None}
    if altlast:                                            # Liste mit Größe je Ordner: auch was bleibt
        for x in weg + bleibt:
            if x["bytes"] is None:
                x["bytes"] = _messen(x["pfad"])[0]
        p["liste"] = _datei(f"work-altlast-{pid}-{jetzt.strftime('%Y-%m-%d-%H%M')}.md")
        try:
            os.makedirs(os.path.dirname(p["liste"]), exist_ok=True)
            with open(p["liste"], "w", encoding="utf-8", newline="\n") as f:
                f.write(_liste_md(wurzel, weg, bleibt, frei_vorher))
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
        fehler = entfernen(x)
        if fehler:
            x["grund"] = fehler
            bleibt.append(x)
        else:
            p["entfernt"].append(x)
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
    if not probe:
        _merk_schreiben(merk)
    return erg
