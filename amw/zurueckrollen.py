"""A2463 (B3010 Teil b, neu gefasst nach B3011 – Marcel 06.12. 08:15): Fehlerweg für die Projekte, die die AMW vorantreibt.

- Nach jedem Live eines Projekts (auslieferung.Kette, Projekt ≠ AMW) läuft sein gesundheit_befehl im Projektordner (rc 0 = gesund;
  leer: nur prüfen, dass main auf einem Stand mit Versions-Tag steht). Rot → je Paket des Stands eine Meldung an seinen Agenten mit
  Frist (zurueck_frist_min, Vorgabe 30): reparieren (neues Paket, gleicher schneller Weg) oder zurück und neu anpacken
  (`amw release entscheiden --aufgabe N --wahl reparieren|zurueck`). Ohne Entscheidung bis zur Frist nimmt die AMW das Paket per
  git revert als neue Version zurück (Dienst-Runde). sofort_zurueck = an: ohne Frist sofort.
- Nacht-Volltest (nacht_volltest = an) auf main rot: git bisect über die Versions-Tags seit der letzten grünen Nacht – nur die roten
  Testmodule –, dann wie oben (Meldung mit Frist bzw. sofort).
- Zurücknehmen = der Live-Weg des Projekts: eigener Arbeitsbaum <platz_wurzel>/zurueck, git revert der Commits des Pakets, neue Version
  (buendel_version: Versionsdatei/CHANGELOG), Fast-Forward von main, Tag. Das Paket geht als Nachtrag an seinen Agenten.
- Die AMW selbst: kein automatischer Rückweg (B3011) – ihre Kette bleibt, wie sie ist.
Gelöscht wird nichts: Tags, Commits und der Zweig des Pakets bleiben in Git.
"""
import datetime
import json
import os
import re
import subprocess

from . import db, kern

ART = "fehlerweg"                       # plan_ereignis je Fehler (live | nacht) mit Frist, Entscheidungen und Zurückgenommenem
FRIST_MIN = 30                          # Vorgabe zurueck_frist_min
PAKET = re.compile(r"^A(\d+)\b")        # Commit-Betreff „A12: …“ – Versions-, Bau- und Revert-Commits zählen nicht
WAHL = ("reparieren", "zurueck")
AUTOR = ["-c", "user.name=AMW", "-c", "user.email=amw@invalid"]
FL = getattr(subprocess, "CREATE_NO_WINDOW", 0)


SHELL = re.compile(r"[&|<>^%]|\.(?:cmd|bat)(?:\"|\s|$)", re.IGNORECASE)


def _ausfuehren(befehl, ordner, frist_s):
    """A2466 (L5891/L5893: cmd-Fenster bei zugem Bildschirm): ein Befehl des Projekts ohne Fenster. Ohne Shell-Zeichen und ohne
    .cmd/.bat läuft er direkt (kein cmd dazwischen), sonst über cmd mit verborgener Konsole. Rückgabe: CompletedProcess."""
    import shlex
    kw = {"cwd": ordner, "capture_output": True, "text": True, "encoding": "utf-8", "errors": "replace", "stdin": subprocess.DEVNULL,
          "timeout": frist_s}
    erstes = befehl.split()[0] if befehl.split() else ""          # L5910: godot.cmd im Projektordner – cmd sucht dort nicht immer
    if erstes and not erstes.startswith('"') and not os.path.isabs(erstes) and os.path.isfile(os.path.join(ordner, erstes)):
        befehl = f'"{os.path.join(ordner, erstes)}"' + befehl[len(erstes):]
    if os.name == "nt" and not SHELL.search(befehl):
        teile = [x[1:-1] if len(x) > 1 and x[0] == x[-1] == '"' else x for x in shlex.split(befehl, posix=False)]
        if teile:
            return subprocess.run(teile, creationflags=FL, **kw)
    return subprocess.run(befehl, shell=True, creationflags=FL, **kw)


def _git(repo, *args, ok=(0,)):
    r = subprocess.run(["git", "-C", repo, *AUTOR, *args], capture_output=True, text=True, encoding="utf-8", errors="replace",
                       stdin=subprocess.DEVNULL, timeout=600, creationflags=FL)
    if r.returncode not in ok:
        raise kern.AmwFehler(f"git {' '.join(args[:2])}: {(r.stderr or r.stdout).strip()[-300:]}")
    return r.stdout.strip()


def _einstellungen(con, pid):
    r = con.execute("SELECT einstellungen FROM projekt WHERE id = ?", (pid,)).fetchone()
    try:
        return json.loads((r[0] if r else None) or "{}")
    except ValueError:
        return {}


def frist_min(con, pid):
    try:
        return int(_einstellungen(con, pid).get("zurueck_frist_min") or FRIST_MIN)
    except (TypeError, ValueError):
        return FRIST_MIN


def version_von_stand(repo, sha):
    """Die Version eines Stands über seinen Tag (v1.2.3) – None ohne Tag."""
    try:
        t = _git(repo, "describe", "--tags", "--exact-match", "--match", "v[0-9]*", sha)
    except kern.AmwFehler:
        return None
    return t[1:] if t.startswith("v") else None


def pakete_im_bereich(repo, von_sha, bis_sha):
    """[(A-Nummer, [Commits alt → neu])] der Commits von_sha..bis_sha mit A-Nummer im Betreff, in der Reihenfolge ihres ersten Commits."""
    reihe = {}
    for z in _git(repo, "log", "--reverse", "--format=%H %s", f"{von_sha}..{bis_sha}").splitlines():
        sha, _, betreff = z.partition(" ")
        m = PAKET.match(betreff)
        if m:
            reihe.setdefault(int(m.group(1)), []).append(sha)
    return list(reihe.items())


def _aufgabe(con, pid, nr):
    from . import nummern
    try:
        aid = nummern.zu_id(con, pid, "A", nr)
    except (kern.AmwFehler, ValueError):
        return None
    return con.execute("SELECT * FROM aufgabe WHERE id = ? AND projekt_id = ?", (aid, pid)).fetchone()


# --- A2466 (B2 Technik im Assistenten): Vorschlag aus dem Projektordner, einmal proben, der Mensch bestätigt -------------------
# Felder des Onboardings, die beim Anlegen ins Projekt gehen – Live-Weg (TL #41210: die zwei Schalter plus live_befehl) und Fehlerweg
ONBOARDING = ("buendel_ausliefern", "veroeffentlichen", "live_befehl", "gesundheit_befehl", "sofort_zurueck",
              "ansehen")                                 # A3012 (TH200 H6): womit der Mensch den Live-Stand ansieht
PYTHON = "python"                                        # „python …“ im Vorschlag – beim Probelauf dieser Aufruf
PROBE_S = 120


def gesundheit_vorschlag(ordner):
    """{feld: {"wert", "grund"}}: gesundheit_befehl nur, wenn erkannt (Godot startet ohne Fenster und beendet sich, ein eigenes
    gesundheit.py/health_check.py, npm run build) – nichts erfunden; sofort_zurueck immer „aus“ (erst entscheidet der Agent)."""
    from . import buendel
    v = {}
    if ordner and os.path.isdir(ordner):
        da = lambda rel: os.path.isfile(os.path.join(ordner, *rel.split("/")))
        godot = sorted((p for p in buendel._suchen(ordner, "Godot*.exe") if p.startswith("tools/")),
                       key=lambda p: ("console" not in p.lower(), p))
        skript = next((d for d in ("gesundheit.py", "health_check.py", "healthcheck.py") if da(d)), None)
        if skript:
            v["gesundheit_befehl"] = {"wert": f"python {skript}", "grund": f"{skript} im Projekt"}
        elif da("project.godot") and (da("godot.cmd") or godot):
            starter = "godot.cmd" if da("godot.cmd") else f'"{godot[0]}"'
            v["gesundheit_befehl"] = {"wert": f"{starter} --headless --path . --quit", "grund": "Godot: das Spiel startet ohne Grafik und beendet sich"}
        elif '"build"' in buendel._lesen(ordner, "package.json"):
            v["gesundheit_befehl"] = {"wert": "npm run build", "grund": "package.json mit „build“: die Seite baut"}
    v["sofort_zurueck"] = {"wert": "aus", "grund": "erst entscheidet der Agent des Pakets mit Frist"}
    v.update(live_vorschlag(ordner))
    return v


def live_vorschlag(ordner):
    """Live-Weg (TL #41210): die beiden Schalter mit ihrer Vorgabe – wie heute liefert der Lead aus, gepusht wird beim Meilenstein –
    und live_befehl nur, wenn ein Deploy erkennbar ist (deploy.py/deploy.cmd/deploy.ps1, npm „deploy“), sonst nichts."""
    from . import buendel
    v = {"buendel_ausliefern": {"wert": "aus", "grund": "wie heute: der Lead liefert aus"},
         "veroeffentlichen": {"wert": "meilenstein", "grund": "Push und Release bei der Abnahme des Meilensteins"}}
    if ordner and os.path.isdir(ordner):
        da = lambda rel: os.path.isfile(os.path.join(ordner, *rel.split("/")))
        skript = next((d for d in ("deploy.py", "deploy.cmd", "deploy.ps1", "tools/deploy.py") if da(d)), None)
        if skript:
            wert = (f"python {skript}" if skript.endswith(".py") else
                    f"powershell -NoProfile -File {skript}" if skript.endswith(".ps1") else skript)
            v["live_befehl"] = {"wert": wert, "grund": f"{skript} im Projekt"}
        elif '"deploy"' in buendel._lesen(ordner, "package.json"):
            v["live_befehl"] = {"wert": "npm run deploy", "grund": "package.json mit „deploy“"}
    return v


def gesundheit_proben(befehl, ordner, frist_s=PROBE_S):
    """Einmal laufen lassen (im Projektordner). Rückgabe (rc | None, „Probelauf: …“)."""
    import time
    b = PYTHON + befehl[len("python"):] if befehl.startswith("python ") else befehl
    t0 = time.monotonic()
    try:
        r = _ausfuehren(b, ordner, frist_s)
    except subprocess.TimeoutExpired:
        return None, f"Probelauf: nach {frist_s} s ohne Ende"
    except OSError as e:
        return None, f"Probelauf ging nicht: {e}"
    aus = " ".join((r.stdout + r.stderr).split())[-160:]
    return r.returncode, f"Probelauf: rc {r.returncode} in {time.monotonic() - t0:.0f} s" + (f" – {aus}" if aus and r.returncode else "")


# --- Gesundheit nach dem Live ----------------------------------------------------------------------------------------------------

def gesundheit(con, pid, repo):
    """(ok, Text): gesundheit_befehl im Projektordner (rc 0 = gesund, Frist 10 min); leer: main steht auf einem Stand mit Versions-Tag."""
    befehl = str(_einstellungen(con, pid).get("gesundheit_befehl") or "").strip()
    if not befehl:
        v = version_von_stand(repo, "HEAD")
        return (True, f"ohne Gesundheits-Check: main auf v{v}") if v else (False, "main steht auf keinem Stand mit Versions-Tag")
    try:
        r = _ausfuehren(befehl, repo, 600)
    except subprocess.TimeoutExpired:
        return False, f"Gesundheits-Check „{befehl}“ nach 10 min ohne Ende"
    except OSError as e:                                 # Programm fehlt: rot mit Grund
        return False, f"Gesundheits-Check „{befehl}“ startet nicht: {e}"
    aus = (r.stdout + r.stderr).strip()[-400:]
    return r.returncode == 0, f"Gesundheits-Check „{befehl}“ rc {r.returncode}" + (f": {aus}" if aus else "")


def live_ausfuehren(con, pid, repo):
    """TL #41210: der live_befehl des Projekts (Deploy, Upload) nach dem Tag im Projektordner – leer: (True, None). rc ≠ 0 zählt wie
    ein roter Gesundheits-Check (Fehlerweg)."""
    befehl = str(_einstellungen(con, pid).get("live_befehl") or "").strip()
    if not befehl:
        return True, None
    try:
        r = _ausfuehren(befehl, repo, 1800)
    except subprocess.TimeoutExpired:
        return False, f"Live-Befehl „{befehl}“ nach 30 min ohne Ende"
    except OSError as e:                                 # Programm fehlt: rot mit Grund
        return False, f"Live-Befehl „{befehl}“ startet nicht: {e}"
    aus = (r.stdout + r.stderr).strip()[-400:]
    return r.returncode == 0, f"Live-Befehl „{befehl}“ rc {r.returncode}" + (f": {aus}" if aus and r.returncode else "")


def nach_live(con, pid, repo, version, vorher, live=(True, None)):
    """Von der Kette nach dem Live eines Projekts: gesund → {"status": "ok"}, sonst der Fehlerweg für die Pakete des Stands.
    live: Ergebnis von live_ausfuehren – rot zählt wie ein roter Gesundheits-Check."""
    ok, text = live if not live[0] else gesundheit(con, pid, repo)
    if ok:
        return {"status": "ok", "text": text}
    sha = _git(repo, "rev-parse", "HEAD")
    return fehler(con, pid, repo, version, sha, pakete_im_bereich(repo, vorher, sha), text, "live")


# --- Fehlerweg: Meldung mit Frist, Entscheidung, Zurücknehmen --------------------------------------------------------------------

def _ereignisse(con, pid, offen=True):
    aus = []
    for i, t in con.execute("SELECT id, text FROM plan_ereignis WHERE projekt_id = ? AND art = ? ORDER BY id", (pid, ART)):
        try:
            d = json.loads(t or "{}")
        except ValueError:
            continue
        if not offen or not d.get("erledigt"):
            aus.append(dict(d, id=i))
    return aus


def _speichern(con, d):
    with db.schreiben(con):
        con.execute("UPDATE plan_ereignis SET text = ? WHERE id = ?",
                    (json.dumps({k: v for k, v in d.items() if k != "id"}, ensure_ascii=False), d["id"]))


def _an(con, pid, nr):
    a = _aufgabe(con, pid, nr)
    an = a["agent"] if a and a["agent"] else None
    if not an or not con.execute("SELECT 1 FROM agent WHERE projekt_id = ? AND kennung = ? AND entfernt_utc IS NULL", (pid, an)).fetchone():
        an = kern.lead(con, pid) or kern.ENTWICKLER
    return an


def fehler(con, pid, repo, version, sha, pakete, grund, quelle):
    """Der Fehlerweg für `pakete` [(A-Nummer, [Commits])]: sofort_zurueck = an → gleich zurück; sonst je Paket eine Meldung an
    seinen Agenten mit Frist. Rückgabe {"status": "frist"|"zurueck"|"ohne_paket", "pakete", "frist_utc", "version"}."""
    if not pakete:
        an = kern.lead(con, pid) or kern.ENTWICKLER
        with db.schreiben(con):
            kern._posten(con, pid, "AMW", an, "meldung", f"{version}: {'Gesundheits-Check' if quelle == 'live' else 'Nacht-Volltest'} rot"
                         " – kein Paket im Stand"[:200], f"{grund}. Im Stand steht kein Paket mit A-Nummer – nichts zurückgenommen.")
        return {"status": "ohne_paket", "pakete": [], "frist_utc": None, "version": version}
    sofort = kern.projekt_wahl(con, pid, "sofort_zurueck") == "an"
    frist = (datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(minutes=0 if sofort else frist_min(con, pid))
             ).strftime("%Y-%m-%dT%H:%M:%SZ")
    d = {"quelle": quelle, "version": version, "sha": sha, "grund": grund, "frist_utc": frist,
         "commits": {str(n): c for n, c in pakete}, "entschieden": {}, "zurueck": [], "erledigt": False}
    with db.schreiben(con):
        d["id"] = db.einfuegen(con, "plan_ereignis", projekt_id=pid, zeit_utc=db.jetzt(), von="AMW", art=ART,
                               text=json.dumps(d, ensure_ascii=False))
    if sofort:
        zuruecknehmen(con, pid, repo, d, [n for n, _ in pakete], "sofort_zurueck = an")
        return {"status": "zurueck", "pakete": [n for n, _ in pakete], "frist_utc": None, "version": version}
    was = "Nach dem Live" if quelle == "live" else "Im Nacht-Volltest"
    for n, _ in pakete:
        text = (f"{was} von {version} ist das Projekt rot: {grund}\nDein Paket A{n} steckt in diesem Stand. Entscheide bis {frist}"
                f" (UTC): reparieren – neues Paket, gleicher schneller Weg (`amw release entscheiden --aufgabe {n} --wahl reparieren`) –"
                f" oder zurück und neu anpacken (`--wahl zurueck`). Ohne Entscheidung nimmt die AMW A{n} zur Frist per git revert als"
                " neue Version zurück.")
        with db.schreiben(con):
            kern._posten(con, pid, "AMW", _an(con, pid, n), "auftrag", f"A{n}: {version} rot – reparieren oder zurück, Frist {frist[11:16]} UTC"[:200],
                         text, aufgabe_id=(_aufgabe(con, pid, n) or {"id": None})["id"])
    return {"status": "frist", "pakete": [n for n, _ in pakete], "frist_utc": frist, "version": version}


def entscheiden(con, pid, von, nr, wahl, repo=None):
    """Der Agent des Pakets (oder Lead/Mensch) entscheidet: reparieren (die Frist endet, er baut ein neues Paket) oder zurueck (gleich)."""
    if wahl not in WAHL:
        raise kern.AmwFehler(f"--wahl {' | '.join(WAHL)}")
    for d in reversed(_ereignisse(con, pid)):
        if str(nr) not in d["commits"] or nr in d["zurueck"] or str(nr) in d["entschieden"]:
            continue
        a = _aufgabe(con, pid, nr)
        if von not in ((a["agent"] if a else None), kern.ENTWICKLER) and not kern.ist_lead(con, pid, von):
            raise kern.AmwFehler(f"A{nr}: entscheidet sein Agent, der Lead oder der Mensch – nicht {von}")
        d["entschieden"][str(nr)] = {"wahl": wahl, "von": von, "zeit": db.jetzt()}
        _speichern(con, d)
        if wahl == "zurueck":
            zuruecknehmen(con, pid, repo or kern.projekt_ordner(con, pid), d, [nr], f"Entscheidung von {von}")
        _abschliessen(con, d)
        return d
    raise kern.AmwFehler(f"A{nr}: kein offener Fehler, der auf eine Entscheidung wartet")


def _abschliessen(con, d):
    offen = [n for n in d["commits"] if int(n) not in d["zurueck"] and n not in d["entschieden"]]
    if not offen:
        d["erledigt"] = True
        _speichern(con, d)


def runde(con, jetzt=None):
    """Dienst: Fristen ohne Entscheidung → die AMW nimmt die Pakete zurück. Rückgabe: Zeilen fürs Protokoll."""
    jetzt = (jetzt or datetime.datetime.now(datetime.timezone.utc)).strftime("%Y-%m-%dT%H:%M:%SZ")
    aus = []
    for (pid,) in con.execute("SELECT id FROM projekt").fetchall():
        for d in _ereignisse(con, pid):
            if d["frist_utc"] > jetzt:
                continue
            offen = [int(n) for n in d["commits"] if int(n) not in d["zurueck"] and n not in d["entschieden"]]
            if not offen:
                _abschliessen(con, d)
                continue
            try:
                v = zuruecknehmen(con, pid, kern.projekt_ordner(con, pid), d, offen, "Frist ohne Entscheidung")
                aus.append(f"Fehlerweg P{pid}: {', '.join(f'A{n}' for n in offen)} zurückgenommen ({v})")
            except Exception as x:                       # noqa: BLE001 – ein Projekt hält die anderen nie auf; Lead erfährt es
                aus.append(f"Fehlerweg P{pid}: {type(x).__name__}: {x}")
                d["erledigt"] = True
                d["fehler"] = f"{type(x).__name__}: {x}"[:300]
                _speichern(con, d)
                with db.schreiben(con):
                    kern._posten(con, pid, "AMW", kern.lead(con, pid) or kern.ENTWICKLER, "meldung",
                                 f"Zurücknehmen ging nicht: {', '.join(f'A{n}' for n in offen)}"[:200], d["fehler"])
    return aus


def _neue_version(con, pid, baum, nrs, titel):
    """Versionsdatei und CHANGELOG im Arbeitsbaum (buendel_version), Nacharbeit des Projekts, Versions-Commit. Rückgabe: Version."""
    from . import buendel, buendel_version
    ids = [a["id"] for a in (_aufgabe(con, pid, n) for n in nrs) if a]
    v = buendel_version.schreiben(con, pid, [{"id": i} for i in ids], baum, titel=titel)
    e = buendel.einstellungen(con, pid)
    if e.get("schritt_befehl"):
        u = {k: x for k, x in os.environ.items() if k not in ("AMW_AGENT", "AMW_PROJEKT") and not k.startswith("CLAUDE")}
        u["AMW_DB"] = os.path.join(os.path.dirname(baum), "zurueck-schritt.db")   # nie die Live-Datenbank
        if not os.path.exists(u["AMW_DB"]):
            db.anlegen(u["AMW_DB"]).close()
        r = subprocess.run(e["schritt_befehl"], shell=True, cwd=baum, env=u, capture_output=True, text=True, encoding="utf-8",
                           errors="replace", stdin=subprocess.DEVNULL, timeout=600, creationflags=FL)
        if r.returncode != 0:
            raise kern.AmwFehler(f"Nacharbeit „{e['schritt_befehl']}“ rc {r.returncode}: {(r.stdout + r.stderr).strip()[-300:]}")
    _git(baum, "add", "-u")
    if v["dateien"]:
        _git(baum, "add", "--", *v["dateien"])
    _git(baum, "commit", "-q", "-m", f"{v['version']}: {titel}")
    return v["version"]


def zuruecknehmen(con, pid, repo, d, nrs, warum):
    """Die Pakete `nrs` des Fehlers `d` per git revert als neue Version zurücknehmen (Live-Weg des Projekts). Rückgabe: Version."""
    from . import buendel
    wurzel = str(_einstellungen(con, pid).get("platz_wurzel") or "").strip() or os.path.dirname(os.path.abspath(repo))
    baum, daten = os.path.join(wurzel, "zurueck"), os.path.join(wurzel, "zurueck-daten")
    os.makedirs(daten, exist_ok=True)
    buendel.baum_auf(repo, baum, daten, "main")
    for n in nrs:
        for c in reversed(d["commits"][str(n)]):
            _git(baum, "revert", "--no-edit", c)
    liste = ", ".join(f"A{n}" for n in nrs)
    version = _neue_version(con, pid, baum, nrs, f"Zurückgenommen: {liste}")
    neu = _git(baum, "rev-parse", "HEAD")
    _git(repo, "merge", "--ff-only", "-q", neu)
    _git(repo, "tag", f"v{version}", neu)
    d["zurueck"] = sorted(set(d["zurueck"]) | set(nrs))
    d.setdefault("versionen", []).append(version)
    _speichern(con, d)
    _abschliessen(con, d)
    lead = kern.lead(con, pid) or kern.ENTWICKLER
    with db.schreiben(con):
        kern._posten(con, pid, "AMW", lead, "meldung", f"{liste} zurückgenommen ({version}) – {d['version']} war rot"[:200],
                     f"{d['grund']}. {liste} per git revert zurückgenommen ({warum}), Version {version}; der Rest bleibt live.")
        if d.get("quelle") == "nacht":                  # A2707 Punkt 3: Herzschlag-Eintrag „Nacht-Volltest rot · A… zurückgenommen“
            from . import nachtlauf
            nachtlauf.herz(con, pid, "zurueck", nrs)
    for n in nrs:
        a = _aufgabe(con, pid, n)
        if a:
            try:
                kern.aufgabe_nachtrag(con, pid, kern.lead(con, pid) or kern.ENTWICKLER, a["id"], f"zurückgenommen in {version} – neu anpacken",
                                      auftrag=f"{d['version']} war rot ({d['grund']}). A{n} ist per git revert zurückgenommen ({warum}),"
                                              f" Version {version}. Dein Stand steht weiter in deinem Zweig: reparieren und neu liefern.",
                                      agent=a["agent"] or None)
            except kern.AmwFehler:
                pass
    return version


# --- Nacht-Volltest rot: git bisect über die Versions-Tags ----------------------------------------------------------------------

def versionen_im_bereich(repo, gruen, rot):
    """[(Version, sha)] der Versions-Tags auf main zwischen gruen (ausgeschlossen) und rot (eingeschlossen), alt → neu."""
    auf = {}
    for z in _git(repo, "tag", "--list", "v[0-9]*", "--format=%(objectname) %(*objectname) %(refname:short)").splitlines():
        teile = z.split()
        sha = teile[1] if len(teile) == 3 else teile[0]
        auf.setdefault(sha, teile[-1][1:])
    reihe = _git(repo, "rev-list", "--reverse", "--first-parent", f"{gruen}..{rot}").splitlines()
    return [(auf[s], s) for s in reihe if s in auf]


def _pruefer_lauf(con, pid, repo, rote):
    """Der echte Prüfer: Stand im eigenen Arbeitsbaum, nur die roten Testmodule über die Lauf-Schlange. True = grün."""
    from . import buendel
    wurzel = str(_einstellungen(con, pid).get("platz_wurzel") or "").strip() or os.path.dirname(os.path.abspath(repo))
    baum, daten = os.path.join(wurzel, "bisect"), os.path.join(wurzel, "bisect-daten")
    os.makedirs(daten, exist_ok=True)

    def pruefer(sha):
        buendel.baum_auf(repo, baum, daten, sha)
        rc, _, grund = buendel.gesamtlauf_rechnen(con, pid, baum, sha, f"Fehlerweg: Nacht-Volltest teilen @{sha[:8]}", None,
                                                  nur_module=list(rote))
        if grund:
            raise kern.AmwFehler(grund)
        return rc == 0
    return pruefer


def nacht_rot(con, pid, repo, gruen, rot, rote_module, pruefer=None):
    """Nacht-Volltest auf main@`rot` rot, zuletzt grün auf `gruen`: die erste rote Version per Bisect über die Tags (nur rote Module),
    dann der Fehlerweg für ihre Pakete. Rückgabe wie fehler() plus „schuldige_version“."""
    versionen = versionen_im_bereich(repo, gruen, rot)
    pruefer = pruefer or _pruefer_lauf(con, pid, repo, rote_module)
    lo, hi = 0, len(versionen) - 1                       # versionen[hi] ist rot (der Nacht-Stand); gesucht: die erste rote
    if not versionen:
        return dict(fehler(con, pid, repo, version_von_stand(repo, rot) or rot[:8], rot, [], f"Nacht-Volltest rot ({', '.join(rote_module)})",
                           "nacht"), schuldige_version=None)
    while lo < hi:
        mitte = (lo + hi) // 2
        if pruefer(versionen[mitte][1]):
            lo = mitte + 1
        else:
            hi = mitte
    version, sha = versionen[lo]
    davor = versionen[lo - 1][1] if lo else gruen
    grund = f"Nacht-Volltest auf main@{rot[:8]} rot ({', '.join(rote_module) or '–'}); per Bisect zuerst rot: {version}"
    r = fehler(con, pid, repo, version, sha, pakete_im_bereich(repo, davor, sha), grund, "nacht")
    return dict(r, schuldige_version=version)
