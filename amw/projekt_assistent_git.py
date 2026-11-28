"""Projekt-Assistent, Schritt 3: Git (A2203, TH177 P3) – Logik ohne Oberfläche.

- Repo: neu anlegen (``git init`` mit Startzweig) oder ein vorhandenes erkennen und einbinden. Ein Ordner, der nur
  Unterordner eines fremden Repos ist, wird nicht eingebunden – das Projekt braucht die Wurzel.
- Release-Modus wie die Projekt-Einstellung ``release_modus`` (A1923): ``datei`` (Nummer in einer Versionsdatei im Repo)
  oder ``tag`` (Nummer aus dem höchsten Tag vX.Y.Z).
- CHANGELOG-Format wie ``changelog_format``: ``amw`` oder ``keepachangelog``; fehlt die Datei, legt der Schritt sie an.
- Sicherungsziel (``sicherung_ziel``, A1929): Form wie in amw.sicherung (nie mit Zugangsdaten) und PRIVAT. Ein Ordner oder
  ``file://`` ist privat; bei GitHub fragt ``gh`` die Sichtbarkeit ab. Öffentlich wird abgewiesen; ist die Sichtbarkeit nicht
  feststellbar, muss der Mensch sie bestätigen (``sicherung_privat_bestaetigt``).

Alle Git-Aufrufe liegen hier (``git()``), nie mit Anmeldeabfrage. Die Sichtbarkeitsprüfung ist austauschbar (Tests ohne Netz).
"""

from __future__ import annotations

import os
import re
import subprocess

from . import projekt_assistent as pa

SCHRITT = 3
REPO_MODI = ("neu", "vorhanden")
RELEASE_MODI = ("datei", "tag")
CHANGELOG_FORMATE = ("amw", "keepachangelog")
VORGABEN = {"repo": "neu", "zweig": "main", "release_modus": "datei", "version_datei": "VERSION",
            "changelog_format": "amw", "changelog_datei": "CHANGELOG.md", "sicherung_ziel": "",
            "sicherung_privat_bestaetigt": False}
FRIST_S = 60
ZWEIG = re.compile(r"[A-Za-z0-9][A-Za-z0-9._/-]{0,99}")
TAG = re.compile(r"v(\d+)\.(\d+)\.(\d+)")
GITHUB = re.compile(r"(?:https://(?:www\.)?github\.com/|ssh://git@github\.com/|git@github\.com:)"
                    r"([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+?)(?:\.git)?/?")

PRIVAT = "privat"
OEFFENTLICH = "öffentlich"
UNBEKANNT = "unbekannt"


class GitSchrittFehler(pa.AssistentFehler):
    """Schritt 3 kann so nicht ausgeführt werden (Ordner, Repo, Eingabe)."""


# --- Git-Aufrufe ---------------------------------------------------------------
def umgebung():
    """Nie eine Anmeldeabfrage (wie amw.sicherung, P408)."""
    u = dict(os.environ, GIT_TERMINAL_PROMPT="0", GCM_INTERACTIVE="never")
    u.setdefault("GIT_SSH_COMMAND", "ssh -o BatchMode=yes")
    return u


def _lauf(befehl, frist=FRIST_S):
    try:
        r = subprocess.run(befehl, capture_output=True, text=True, encoding="utf-8", errors="replace",
                           stdin=subprocess.DEVNULL, timeout=frist, env=umgebung(),
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except FileNotFoundError:
        return 127, f"{befehl[0]} nicht gefunden"
    except subprocess.TimeoutExpired:
        return 124, f"Frist {frist} s überschritten"
    return r.returncode, (r.stdout or "").strip() or (r.stderr or "").strip()


def git(ordner, *args, frist=FRIST_S):
    """(rc, Ausgabe) eines git-Aufrufs im Ordner."""
    return _lauf(["git", "-C", ordner, *args], frist=frist)


def git_vorhanden():
    return _lauf(["git", "--version"], frist=15)[0] == 0


# --- Repo erkennen / anlegen / einbinden --------------------------------------------
def _gleich(a, b):
    return os.path.normcase(os.path.realpath(a)) == os.path.normcase(os.path.realpath(b))


def erkennen(ordner):
    """Was liegt im Ordner? {"art": fehlt|kein_repo|repo|unterordner, "ordner", "wurzel", "zweig", "commits", "remotes",
    "tags", "sauber"}."""
    ordner = os.path.abspath(ordner)
    info = {"art": "fehlt", "ordner": ordner, "wurzel": None, "zweig": None, "commits": 0, "remotes": {}, "tags": [],
            "sauber": None}
    if not os.path.isdir(ordner):
        oben = os.path.dirname(ordner)                           # liegt der fehlende Ordner in einem Repo?
        while oben and not os.path.isdir(oben) and os.path.dirname(oben) != oben:
            oben = os.path.dirname(oben)
        if oben and os.path.isdir(oben):
            rc, wurzel = git(oben, "rev-parse", "--show-toplevel")
            info["wurzel"] = os.path.abspath(wurzel) if rc == 0 and wurzel else None
        return info
    rc, wurzel = git(ordner, "rev-parse", "--show-toplevel")
    if rc != 0 or not wurzel:
        info["art"] = "kein_repo"
        return info
    info["wurzel"] = os.path.abspath(wurzel)
    info["art"] = "repo" if _gleich(wurzel, ordner) else "unterordner"
    rc, zweig = git(ordner, "symbolic-ref", "--short", "HEAD")
    info["zweig"] = zweig if rc == 0 else None
    rc, n = git(ordner, "rev-list", "--count", "HEAD")
    info["commits"] = int(n) if rc == 0 and n.isdigit() else 0
    rc, aus = git(ordner, "remote", "-v")
    if rc == 0:
        for z in aus.splitlines():
            teile = z.split()
            if len(teile) >= 2:
                info["remotes"].setdefault(teile[0], teile[1])
    rc, aus = git(ordner, "tag", "--list")
    info["tags"] = sorted(t for t in aus.splitlines() if t.strip()) if rc == 0 else []
    rc, aus = git(ordner, "status", "--porcelain")
    info["sauber"] = (aus == "") if rc == 0 else None
    return info


def zweig_pruefen(zweig):
    zweig = str(zweig or "").strip()
    if not ZWEIG.fullmatch(zweig) or ".." in zweig or zweig.endswith((".lock", "/", ".")) or "//" in zweig:
        raise GitSchrittFehler(f"Zweigname ungültig: {zweig!r}")
    return zweig


def neu_anlegen(ordner, zweig="main"):
    """Neues Repo im Ordner (wird angelegt, falls er fehlt). Ein vorhandenes Repo wird nicht angefasst."""
    zweig = zweig_pruefen(zweig)
    ordner = os.path.abspath(ordner)
    vorher = erkennen(ordner)
    if vorher["art"] == "repo":
        raise GitSchrittFehler(f"{ordner} ist schon ein Git-Repo – „vorhanden“ wählen")
    if vorher["art"] == "unterordner" or (vorher["art"] == "fehlt" and vorher["wurzel"]):
        raise GitSchrittFehler(f"{ordner} liegt in einem anderen Repo ({vorher['wurzel']}) – kein Repo im Repo")
    os.makedirs(ordner, exist_ok=True)
    rc, aus = git(ordner, "init")
    if rc != 0:
        raise GitSchrittFehler(f"git init fehlgeschlagen: {aus[-300:]}")
    rc, aus = git(ordner, "symbolic-ref", "HEAD", f"refs/heads/{zweig}")   # Startzweig auch bei älterem git
    if rc != 0:
        raise GitSchrittFehler(f"Startzweig {zweig} nicht setzbar: {aus[-300:]}")
    return erkennen(ordner)


def einbinden(ordner):
    """Vorhandenes Repo erkennen und übernehmen (nur die Wurzel, nichts wird verändert)."""
    info = erkennen(ordner)
    if info["art"] == "fehlt":
        raise GitSchrittFehler(f"Ordner fehlt: {info['ordner']}")
    if info["art"] == "kein_repo":
        raise GitSchrittFehler(f"{info['ordner']} ist kein Git-Repo – „neu“ wählen")
    if info["art"] == "unterordner":
        raise GitSchrittFehler(f"{info['ordner']} ist nur ein Unterordner von {info['wurzel']} – die Wurzel wählen")
    return info


# --- Release-Modus und CHANGELOG ---------------------------------------------------
def _relativ_im_repo(pfad, was):
    p = str(pfad or "").strip().replace("\\", "/")
    if not p or os.path.isabs(p) or re.match(r"[A-Za-z]:", p) or p.startswith("/"):
        raise GitSchrittFehler(f"{was}: Pfad relativ zum Repo angeben")
    if any(t in ("..", "") for t in p.split("/")) or p.startswith(".git/") or p == ".git":
        raise GitSchrittFehler(f"{was}: Pfad muss im Repo liegen")
    return p


def hoechster_tag(tags):
    nummern = [tuple(int(x) for x in m.groups()) for m in (TAG.fullmatch(t.strip()) for t in tags) if m]
    return "%d.%d.%d" % max(nummern) if nummern else None


def release_pruefen(modus, version_datei=None, info=None):
    """Release-Modus prüfen. Rückgabe {"release_modus", "version_datei", "version"} (version: was heute gelten würde)."""
    if modus not in RELEASE_MODI:
        raise GitSchrittFehler(f"release_modus: eins von {', '.join(RELEASE_MODI)}")
    if modus == "tag":
        return {"release_modus": "tag", "version_datei": None, "version": hoechster_tag((info or {}).get("tags") or [])}
    vd = _relativ_im_repo(version_datei, "version_datei")
    version = None
    wurzel = (info or {}).get("wurzel")
    if wurzel and os.path.isfile(os.path.join(wurzel, vd)):
        with open(os.path.join(wurzel, vd), encoding="utf-8", errors="replace") as f:
            m = re.search(r"\d+\.\d+\.\d+", f.read())
        version = m.group(0) if m else None
    return {"release_modus": "datei", "version_datei": vd, "version": version}


def changelog_vorlage(fmt, projekt=""):
    """Leerer CHANGELOG im gewählten Format."""
    if fmt == "keepachangelog":
        return ("# Changelog\n\nAlle nennenswerten Änderungen an diesem Projekt stehen hier.\n\n"
                "Das Format folgt [Keep a Changelog](https://keepachangelog.com/de/1.1.0/), "
                "die Nummern folgen [Semantic Versioning](https://semver.org/lang/de/).\n\n## [Unreleased]\n")
    if fmt == "amw":
        titel = f"# CHANGELOG – {projekt}" if projekt else "# CHANGELOG"
        return f"{titel}\n\nNeueste Version oben. Je Version ein Abschnitt „## X.Y.Z – Datum“.\n"
    raise GitSchrittFehler(f"changelog_format: eins von {', '.join(CHANGELOG_FORMATE)}")


def changelog_pruefen(fmt, datei):
    if fmt not in CHANGELOG_FORMATE:
        raise GitSchrittFehler(f"changelog_format: eins von {', '.join(CHANGELOG_FORMATE)}")
    return {"changelog_format": fmt, "changelog_datei": _relativ_im_repo(datei, "changelog_datei")}


def changelog_anlegen(wurzel, fmt, datei, projekt=""):
    """CHANGELOG anlegen, wenn er fehlt – ein vorhandener wird nie überschrieben. Rückgabe: angelegt ja/nein."""
    c = changelog_pruefen(fmt, datei)
    pfad = os.path.join(wurzel, *c["changelog_datei"].split("/"))
    if os.path.exists(pfad):
        return False
    os.makedirs(os.path.dirname(pfad), exist_ok=True)
    with open(pfad, "x", encoding="utf-8", newline="\n") as f:
        f.write(changelog_vorlage(fmt, projekt))
    return True


# --- Sicherungsziel ---------------------------------------------------------------
def github_sichtbarkeit(konto, repo):
    """privat | öffentlich | unbekannt über die vorhandene gh-Anmeldung (kein Token in der AMW)."""
    rc, aus = _lauf(["gh", "api", f"repos/{konto}/{repo}", "--jq", ".private"], frist=30)
    if rc != 0:
        return UNBEKANNT
    return {"true": PRIVAT, "false": OEFFENTLICH}.get(aus.strip().lower(), UNBEKANNT)


def _ziel_form(z):
    from . import sicherung
    try:
        return sicherung.ziel_pruefen(z)
    except ValueError as e:
        raise GitSchrittFehler(f"sicherung_ziel: {e}") from None


def sicherungsziel_pruefen(ziel, info=None, sichtbarkeit=None):
    """Form prüfen, Remote-Namen auflösen, Sichtbarkeit feststellen. Rückgabe {"sicherung_ziel", "url", "sichtbarkeit"};
    leer = kein Ziel. Öffentlich → Fehler. sichtbarkeit(konto, repo) ist austauschbar (Vorgabe: gh)."""
    z = _ziel_form(ziel)
    if not z:
        return {"sicherung_ziel": "", "url": None, "sichtbarkeit": None}
    url = z
    if not re.search(r"[:/\\]", z):                              # Name eines Remotes
        remotes = (info or {}).get("remotes") or {}
        if z not in remotes:
            raise GitSchrittFehler(f"sicherung_ziel: Remote „{z}“ gibt es im Repo nicht")
        url = remotes[z]
        if re.match(r"[a-z]+://[^/]*@", url) and not url.startswith("ssh://git@"):
            raise GitSchrittFehler("sicherung_ziel: das Remote enthält Zugangsdaten in der URL")
    s = _sichtbarkeit(url, sichtbarkeit or github_sichtbarkeit)
    if s == OEFFENTLICH:
        raise GitSchrittFehler(f"sicherung_ziel: {anzeige(url)} ist öffentlich – die Sicherung muss privat sein")
    return {"sicherung_ziel": z, "url": anzeige(url), "sichtbarkeit": s}


def anzeige(url):
    return re.sub(r"(://)[^/@]*@", r"\1", url or "")


def _sichtbarkeit(url, frage):
    if url.startswith("file://") or os.path.isabs(url) or re.match(r"[A-Za-z]:[\\/]", url) or url.startswith("\\\\"):
        return PRIVAT                                            # Ordner/Freigabe: nicht im Netz veröffentlicht
    m = GITHUB.fullmatch(url)
    if m:
        s = frage(m.group(1), m.group(2))
        return s if s in (PRIVAT, OEFFENTLICH) else UNBEKANNT
    return UNBEKANNT


# --- Schritt prüfen / ausführen -------------------------------------------------------
def eingaben_mit_vorgaben(eingaben):
    e = dict(VORGABEN)
    e.update({k: v for k, v in (eingaben or {}).items() if v is not None})
    return e


def pruefen(eingaben, ordner, sichtbarkeit=None):
    """Schritt 3 prüfen, ohne etwas zu ändern. Rückgabe {"ok", "fehler": [..], "hinweise": [..], "info", "ergebnis"}."""
    e = eingaben_mit_vorgaben(eingaben)
    fehler, hinweise, ergebnis = [], [], {}
    try:
        pa._pruefe_kein_geheimnis(e, "git")
    except pa.GeheimnisFehler as x:
        return {"ok": False, "fehler": [str(x)], "hinweise": [], "info": None, "ergebnis": {}}
    if not ordner:
        return {"ok": False, "fehler": ["kein Projektordner (Schritt 2)"], "hinweise": [], "info": None, "ergebnis": {}}
    if not git_vorhanden():
        return {"ok": False, "fehler": ["git ist nicht installiert"], "hinweise": [], "info": None, "ergebnis": {}}
    info = erkennen(ordner)
    if e["repo"] not in REPO_MODI:
        fehler.append(f"repo: eins von {', '.join(REPO_MODI)}")
    elif e["repo"] == "neu":
        try:
            zweig_pruefen(e["zweig"])
        except GitSchrittFehler as x:
            fehler.append(str(x))
        if info["art"] == "repo":
            fehler.append(f"{info['ordner']} ist schon ein Git-Repo – „vorhanden“ wählen")
        elif info["art"] == "unterordner" or (info["art"] == "fehlt" and info["wurzel"]):
            fehler.append(f"{info['ordner']} liegt in einem anderen Repo ({info['wurzel']})")
    else:
        if info["art"] == "fehlt":
            fehler.append(f"Ordner fehlt: {info['ordner']}")
        elif info["art"] == "kein_repo":
            fehler.append(f"{info['ordner']} ist kein Git-Repo – „neu“ wählen")
        elif info["art"] == "unterordner":
            fehler.append(f"{info['ordner']} ist nur ein Unterordner von {info['wurzel']} – die Wurzel wählen")
        elif info["sauber"] is False:
            hinweise.append("im Repo gibt es nicht eingecheckte Änderungen")
    for teil in (lambda: release_pruefen(e["release_modus"], e["version_datei"], info),
                 lambda: changelog_pruefen(e["changelog_format"], e["changelog_datei"]),
                 lambda: sicherungsziel_pruefen(e["sicherung_ziel"], info, sichtbarkeit)):
        try:
            ergebnis.update(teil())
        except GitSchrittFehler as x:
            fehler.append(str(x))
    if ergebnis.get("release_modus") == "tag" and info["art"] == "repo" and not ergebnis.get("version"):
        hinweise.append("noch kein Tag vX.Y.Z – die erste Version beginnt bei 0.1.0")
    if ergebnis.get("sichtbarkeit") == UNBEKANNT and not e.get("sicherung_privat_bestaetigt"):
        fehler.append("sicherung_ziel: Sichtbarkeit nicht feststellbar – bitte bestätigen, dass das Ziel privat ist")
    if not ergebnis.get("sicherung_ziel"):
        hinweise.append("kein Sicherungsziel – die tägliche Sicherung bleibt aus")
    return {"ok": not fehler, "fehler": fehler, "hinweise": hinweise, "info": info, "ergebnis": ergebnis}


def ausfuehren(eingaben, ordner, projekt="", sichtbarkeit=None):
    """Prüfen, dann Repo anlegen oder einbinden und CHANGELOG anlegen (falls er fehlt). Rückgabe wie pruefen() plus
    "aenderungen". Bei Fehlern wird nichts verändert."""
    p = pruefen(eingaben, ordner, sichtbarkeit)
    p["aenderungen"] = []
    if not p["ok"]:
        return p
    e = eingaben_mit_vorgaben(eingaben)
    if e["repo"] == "neu":
        info = neu_anlegen(ordner, e["zweig"])
        p["aenderungen"].append(f"Git-Repo angelegt (Zweig {zweig_pruefen(e['zweig'])})")
    else:
        info = einbinden(ordner)
        p["aenderungen"].append("vorhandenes Git-Repo eingebunden")
    p["info"] = info
    if changelog_anlegen(info["wurzel"], e["changelog_format"], e["changelog_datei"], projekt):
        p["aenderungen"].append(f"{p['ergebnis']['changelog_datei']} angelegt ({e['changelog_format']})")
    return p


def einstellungen(ergebnis):
    """Projekt-Einstellungen aus dem geprüften Ergebnis (release_modus, version_datei, changelog_format, changelog_datei,
    sicherung_ziel) – zum Übernehmen in Schritt 10."""
    aus = {k: ergebnis.get(k) for k in ("release_modus", "changelog_format", "changelog_datei")}
    if ergebnis.get("release_modus") == "datei":
        aus["version_datei"] = ergebnis.get("version_datei")
    if ergebnis.get("sicherung_ziel"):
        aus["sicherung_ziel"] = ergebnis["sicherung_ziel"]
    return aus


def schritt(assistent, ordner, eingaben=None, projekt="", sichtbarkeit=None, anwenden=False):
    """Schritt 3 im Assistenten: Eingaben speichern (ohne Geheimnisse), prüfen bzw. ausführen, Status setzen."""
    if eingaben is not None:
        assistent.eingabe_setzen(SCHRITT, eingaben)
    e = assistent.eingaben[pa._schritt_name(SCHRITT)]
    r = (ausfuehren if anwenden else pruefen)(e, ordner, **({"projekt": projekt} if anwenden else {}),
                                              sichtbarkeit=sichtbarkeit)
    assistent.pruefen(SCHRITT, gueltig=r["ok"])
    return r
