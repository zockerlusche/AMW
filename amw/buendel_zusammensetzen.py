"""Zusammensetzen (A2120): alle abgenommenen Pakete – p und Fenster – per git auf den Stand von main setzen.

zusammensetzen(con, pid):
1. Abgenommen (kandidaten): p-Paket in merge_reihe, dessen jüngste Entscheidung E7 ist (Stand: ihr Kopf); Fenster-Paket, dessen
   jüngste Prüfung grün ist (Stand: genau ihr SHA – was danach auf dem Zweig liegt, kommt nicht mit).
2. Kennzeichnung (einordnen): die Riskant-Regeln nach TH167 F4 (riskant.einordnen) plus „release_main“ – das Paket berührt die
   Release-Kette oder git auf main. Trifft eine, liest der Lead: das Paket wird als „Lead liest“ markiert (plan_ereignis lead_liest)
   und kommt erst mit seinem Merge-OK ins Bündel – A2375: das GRÜN des Leads auf genau dem Stand ist dieses OK; die Einstufung läuft
   schon beim GRÜN (einstufen), und fehlt das OK, bekommt der Lead eine Meldung mit dem Befehl. Alles andere nimmt die AMW selbst ab. Ein zurückgenommenes Merge-OK hält jedes
   Paket draußen. Lässt sich ein Paket nicht einordnen, liest der Lead.
3. Reihenfolge (ordnen): zuerst nach Abhängigkeiten („nach X“), dann nach Abnahmezeit. Kommt ein Vorgänger nicht mit, bleibt auch
   der Nachfolger draußen.
4. Je Paket seine Commits per cherry-pick im Bündel-Arbeitsbaum (<platz_wurzel>/buendel, neutrale git-Umgebung, keine Hooks).
   Konflikt → alles abgebrochen, der Arbeitsbaum steht wieder sauber auf main; der Befund nennt Paket, Dateien und Meldung.

A2123 (Ergänzungen des Leads): (a) ohne: Pakete, die draußen bleiben (ihre Nachfolger auch) – so setzt die Auslieferung nach einem
Konflikt ohne das Paket neu zusammen. (b) gebaut: Muster gebauter Dateien (web/inc/seite.html …) – ein Konflikt nur darin ist keiner,
die Fassung des Pakets gilt, gebaut wird danach einmal neu. (c) Versions-Commits („1.2.3: …“) in einem Paket-Zweig kommen nicht mit.
(d) Pakete mit demselben Kopf (ein Stapel) zählen einmal: das spätere ist mit drin (mit = das erste), aufgesetzt wird nur einmal.

Ergebnis ist ein Commit auf main im Bündel-Arbeitsbaum. Die Ref main, Zweige und der Projektordner bleiben, wie sie sind: auf main
kommt ein Stand erst nach Gesamtlauf über die Release-Kette (`release ausliefern`).
"""
import fnmatch
import heapq
import json
import os
import re
import subprocess

from . import buendel, db, kern

RELEASE_MAIN = "release_main"
RELEASE_KETTE = ("amw/auslieferung*.py", "amw/releasetakt*.py", "amw/buendel*.py", "amw/mergeliste*.py", "amw/freigabereif*.py",
                 "amw/veroeffentlichung*.py", "amw/versionsnummer*.py", "amw/versionshinweise*.py", "amw/planautomatik*.py",
                 ".github/workflows/*", ".githooks/*")
# git auf main im Code: verändernde git-Befehle als Argument ("push") oder Befehlszeile (git push); bei mehrdeutigen nur mit main
GIT_MAIN = re.compile(r"refs/heads/main\b|--ff-only\b|[\"'](?:push|update-ref|cherry-pick|rebase)[\"']"
                      r"|\bgit\s+(?:push|merge|rebase|cherry-pick|update-ref)\b"
                      r"|[\"'](?:merge|reset|branch|checkout|switch|commit|fetch|pull)[\"'].*[\"'](?:origin/)?main[\"']")
TEXT = (".md", ".txt", ".json")                           # Doku nennt Befehle, führt sie nicht aus


# --- Abgenommene Pakete -------------------------------------------------------------------------------------------------------

# A2523 (CCamwTL #41481/#41504): kandidaten()/in_main() riefen je Dienst-Runde (jede Minute) Dutzende git-Prozesse auf – P3 28 s,
# in_main zusammen 50 s, die Aufsicht-Runde 55–254 s. Die Ergebnisse hängen nur am Stand des Repos (main und Tags) und am Paket-Stand:
# gemerkt je (Repo, Stand, Frage), neu gerechnet nur, wenn sich main oder ein Tag bewegt hat. Den Stand liest git_stand ohne git-Aufruf.
_GEMERKT = {}
_GEMERKT_HOECHSTENS = 20000


def _git_ordner(repo):
    """(gitdir, commondir) des Repos – auch in einer Arbeitskopie (.git als Datei, commondir). None: kein Repo."""
    g = os.path.join(repo, ".git")
    if os.path.isfile(g):
        with open(g, encoding="utf-8") as f:
            z = f.read().strip()
        if not z.startswith("gitdir:"):
            return None
        g = z.split(":", 1)[1].strip()
        g = g if os.path.isabs(g) else os.path.join(repo, g)
    if not os.path.isdir(g):
        return None
    c = os.path.join(g, "commondir")
    if os.path.isfile(c):
        with open(c, encoding="utf-8") as f:
            ziel = f.read().strip()
        return g, os.path.normpath(ziel if os.path.isabs(ziel) else os.path.join(g, ziel))
    return g, g


def git_stand(repo):
    """A2523: (main-SHA, Zeitstempel der Tags, Zeitstempel von packed-refs) aus den Dateien unter .git – ohne git-Prozess.
    None: unbekannt (dann wird nichts gemerkt)."""
    try:
        o = _git_ordner(repo) if repo else None
        if not o:
            return None
        common = o[1]
        sha = None
        lose = os.path.join(common, "refs", "heads", "main")
        if os.path.isfile(lose):
            with open(lose, encoding="utf-8") as f:
                sha = f.read().strip()
        else:
            gepackt = os.path.join(common, "packed-refs")
            if os.path.isfile(gepackt):
                with open(gepackt, encoding="utf-8") as f:
                    sha = next((z.split(" ", 1)[0] for z in f if z.rstrip().endswith(" refs/heads/main")), None)
        if not sha or not re.fullmatch(r"[0-9a-f]{40,64}", sha):
            return None

        def zeit(x):
            try:
                return os.stat(x).st_mtime_ns
            except OSError:
                return 0
        return sha, zeit(os.path.join(common, "refs", "tags")), zeit(os.path.join(common, "packed-refs"))
    except (OSError, UnicodeDecodeError):
        return None


def _merken(art, repo, frage, rechnen):
    """Ergebnis von rechnen() je (art, Repo, Stand, frage); rechnen() wirft _NichtMerken → Ergebnis gilt nur dieses Mal."""
    stand = git_stand(repo)
    if stand is None:
        try:
            return rechnen()
        except _NichtMerken as e:
            return e.ergebnis
    k = (art, os.path.normcase(os.path.abspath(repo)), stand, frage)
    if k in _GEMERKT:
        return _GEMERKT[k]
    try:
        v = rechnen()
    except _NichtMerken as e:
        return e.ergebnis
    if len(_GEMERKT) >= _GEMERKT_HOECHSTENS:
        _GEMERKT.clear()
    _GEMERKT[k] = v
    return v


class _NichtMerken(Exception):
    """Ein Ergebnis, das nicht gemerkt wird (git nicht erreichbar, Zeitüberschreitung)."""
    def __init__(self, ergebnis=None):
        super().__init__()
        self.ergebnis = ergebnis


def auf_main(repo, sha):
    """Liegt `sha` auf main im Projekt-Repo? True | False | None (unbekannt: kein Repo, kein Commit dieses Namens).
    A2523: gemerkt je Stand von main."""
    if not repo or not sha:
        return None

    def rechnen():
        try:
            r = subprocess.run(["git", "-C", repo, "merge-base", "--is-ancestor", sha, "main"], capture_output=True, timeout=30,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except (OSError, subprocess.SubprocessError):
            raise _NichtMerken(None) from None
        return {0: True, 1: False}.get(r.returncode)
    return _merken("auf_main", repo, sha, rechnen)


def _in_versionen(con, pid):
    """A-Nummern, die schon in einer eingetragenen Version stehen (release.aufgaben)."""
    aus = set()
    for (t,) in con.execute("SELECT aufgaben FROM release WHERE projekt_id = ? AND aufgaben IS NOT NULL", (pid,)):
        aus |= {int(x) for x in re.findall(r"A(\d+)", t or "")}
    return aus


def _gruen(con, pid, aid):
    """Jüngste Prüfung des Pakets (ohne buendel-*: Kopien der Übernahme), wenn sie grün ist – sonst None."""
    r = con.execute("SELECT * FROM pruefung WHERE projekt_id = ? AND aufgabe_id = ? AND zweig NOT LIKE 'buendel-%'"
                    " ORDER BY id DESC LIMIT 1", (pid, aid)).fetchone()
    return r if r and r["ergebnis"] == "gruen" else None


def fertig_nicht_ausgeliefert(con, pid, a, repo=None, versionen=None):
    """A2292: Ein Fenster-Paket, das nach dem Grün auf „fertig“ gesetzt wurde, aber nie auf main kam (A2213, A2288 am 28.11.) – seine
    letzte grüne Prüfung (Zeile) oder None. Altfälle des früheren Wegs zählen nicht: das Paket steht in einer Version, oder sein Beleg
    bzw. sein grüner Stand liegt auf main (ein Stapel wurde neu gebaut – der Inhalt ist auf main, die alte SHA nicht)."""
    p = _gruen(con, pid, a["id"])
    if not p or not p["sha"]:
        return None
    if a["id"] in (versionen if versionen is not None else _in_versionen(con, pid)):
        return None
    repo = repo or kern.projekt_ordner(con, pid)
    beleg = (a["beleg"] or "").strip()
    if re.fullmatch(r"[0-9a-f]{7,40}", beleg) and auf_main(repo, beleg):
        return None
    return p if auf_main(repo, p["sha"]) is False else None


def kandidaten(con, pid):
    """Abgenommene Pakete: [{id, titel, art: p|fenster, zweig, kopf, abgenommen, agent}] (Reihenfolge macht ordnen).
    A2292: dazu fertige Fenster-Pakete, deren grüner Stand nie auf main kam (fertig_nicht_ausgeliefert)."""
    from . import arbeitspaket, mergeliste
    aus = []
    versionen, repo = None, None
    for a in con.execute("SELECT id, titel, agent, status, beleg FROM aufgabe WHERE projekt_id = ? AND status <> 'verworfen'"
                         " AND coalesce(einstufung, '') <> 'geparkt' ORDER BY id", (pid,)).fetchall():   # A2523: geparkte nicht
        if a["status"] == "fertig":
            if not _gruen(con, pid, a["id"]):                    # schnell: die meisten fertigen haben keine grüne letzte Prüfung
                continue
            if versionen is None:
                versionen, repo = _in_versionen(con, pid), kern.projekt_ordner(con, pid)
            if arbeitspaket.lesen(con, a["id"]).get("art") == "p" or not fertig_nicht_ausgeliefert(con, pid, a, repo, versionen):
                continue
        f = arbeitspaket.lesen(con, a["id"])
        if f.get("art") == "p":
            r = con.execute("SELECT zeit_utc, text FROM plan_ereignis WHERE projekt_id = ? AND aufgabe_id = ?"
                            " AND art = 'paket_entscheidung' ORDER BY id DESC LIMIT 1", (pid, a["id"])).fetchone()
            try:
                d = json.loads((r["text"] if r else None) or "{}")
            except ValueError:
                d = {}
            if f.get("zustand") != "merge_reihe" or d.get("zeile") != "E7" or not d.get("kopf"):
                continue
            stand = {"art": "p", "zweig": mergeliste.zweig(a["id"]), "kopf": d["kopf"], "abgenommen": r["zeit_utc"], "agent": a["agent"]}
        else:                                                     # buendel-*: Kopien der Übernahme, nicht der Stand des Pakets
            r = con.execute("SELECT * FROM pruefung WHERE projekt_id = ? AND aufgabe_id = ? AND zweig NOT LIKE 'buendel-%'"
                            " ORDER BY id DESC LIMIT 1", (pid, a["id"])).fetchone()
            if not r or r["ergebnis"] != "gruen":
                continue
            stand = {"art": "fenster", "zweig": r["zweig"], "kopf": r["sha"], "abgenommen": r["ergebnis_utc"] or r["angefragt_utc"],
                     "agent": a["agent"] or r["bauer"]}
        if teil_geliefert(con, pid, a["id"], stand["kopf"]):    # A2465: Teil schon live – die Aufgabe bleibt offen, kein Kandidat
            continue
        from . import buendel_auslieferung                       # A2124: Befund auf genau diesem Stand → wartet auf einen neuen
        aus.append({"id": a["id"], "titel": a["titel"], "pakettyp": f.get("pakettyp"), **stand,
                    "befund": buendel_auslieferung.befund_offen(con, pid, a["id"], stand["kopf"])})
    return aus


TEIL_GELIEFERT = "teil_geliefert"


def teil_geliefert(con, pid, aid, kopf):
    """A2465: Der Stand `kopf` einer Teil-Prüfbitte ist schon live (von_hand_abschliessen hat es vermerkt)."""
    return bool(con.execute("SELECT 1 FROM plan_ereignis WHERE projekt_id = ? AND aufgabe_id = ? AND art = ? AND text = ?",
                            (pid, aid, TEIL_GELIEFERT, kopf)).fetchone())


TAG_VERSION = re.compile(r"v(\d+\.\d+\.\d+)")


def in_main(repo, kopf):
    """A2462 Punkt 7 (B3010): Steht der Inhalt des Pakets schon in main – auch als Kopie mit anderen SHAs (von Hand geliefert, 1.221.0)?
    Je Commit Patch-Gleichheit (git cherry; Versions-Commits zählen nicht), sonst – zusammengefasst – jede geänderte Datei in main
    genau so wie im Paket. Rückgabe {"sha": Release-Commit (Commit des ältesten Versions-Tags mit dem Inhalt, ohne Tag der Treffer),
    "version": "x.y.z" | None} oder None (nicht oder nur teilweise in main, kein Repo)."""
    if not repo or not kopf:
        return None
    return _merken("in_main", repo, kopf, lambda: _in_main(repo, kopf))      # A2523: je Stand von main und Tags


def _in_main(repo, kopf):
    try:
        rc, basis, _ = _lauf(repo, None, "merge-base", "main", kopf, ok=None)
        if rc or not basis:
            return None
        treffer = kopf if basis == kopf else None                    # der Stand selbst liegt auf main
        if not treffer:
            eigene = [z.split(" ", 1)[0] for z in _lauf(repo, None, "log", "--no-merges", "--format=%H %s", f"{basis}..{kopf}")[1].splitlines()
                      if z and not VERSIONS_BETREFF.match(z.split(" ", 1)[-1])]
            if not eigene:
                return None
            fehlt = {z[2:] for z in _lauf(repo, None, "cherry", "main", kopf, basis)[1].splitlines() if z.startswith("+ ")}
            if not fehlt & set(eigene):
                treffer = _gleicher_patch(repo, basis, eigene[0])        # git log: der jüngste eigene Commit zuerst
            else:
                return _datei_weg(repo, basis, kopf)
        if not treffer:
            return None
        for t in _lauf(repo, None, "tag", "--contains", treffer, "--sort=v:refname")[1].splitlines():
            m = TAG_VERSION.fullmatch(t.strip())
            if m:
                return {"sha": _lauf(repo, None, "rev-list", "-n", "1", t.strip())[1], "version": m.group(1)}
        return {"sha": treffer, "version": None}
    except (OSError, subprocess.SubprocessError, buendel.BuendelFehler):
        raise _NichtMerken(None) from None


PAKET_TEST = re.compile(r"tests/test_a\d{4}[^/]*\.py")


def _datei_weg(repo, basis, kopf):
    """A2465 (CCamwTL #41209): zusammengefasst geliefert – der ERSTE Versions-Tag auf main (seit dem Paket-Ursprung), in dem jede Datei des
    Pakets genau so steht; danach main selbst (ohne Tag). Nicht gegen main allein: spätere Versionen ändern dieselben Dateien weiter
    (A2408 1.222.0, A2460 1.225.0 blieben sonst offen). Gebaute Dateien (seite.html, Hilfe-JSON, VERSION) baut jede Auslieferung neu –
    sie zählen nicht. Eine Datei, die der Stand nicht mehr hat, zählt als geliefert, wenn es ein Paket-Test ist (beim Live-Gang gelöscht)
    oder eine Datei, die es vor dem Paket schon gab; neuer Code, der fehlt, nicht. Rückgabe wie in_main oder None."""
    from .buendel_auslieferung import GEBAUT
    dateien = [d for d in _lauf(repo, None, "diff", "--name-only", basis, kopf)[1].splitlines() if d and not _gebaut(d, GEBAUT)]
    if not dateien:
        return None
    staende = [t.strip() for t in _lauf(repo, None, "tag", "--merged", "main", "--contains", basis, "--sort=v:refname")[1].splitlines()
               if TAG_VERSION.fullmatch(t.strip())] + ["main"]
    for s in staende:
        unterschied = [z.split("\t") for z in _lauf(repo, None, "diff", "--name-status", "--no-renames", kopf, s, "--", *dateien)[1].splitlines() if z]
        if all(z[0] == "D" and (PAKET_TEST.fullmatch(z[1]) or _inhalt(repo, basis, z[1]) is not None) for z in unterschied) \
                and len(unterschied) < len(dateien):
            m = TAG_VERSION.fullmatch(s)
            return {"sha": _lauf(repo, None, "rev-list", "-n", "1", s)[1], "version": m.group(1) if m else None}
    return None


def _inhalt(repo, stand, pfad):
    """Blob-Kennung der Datei in diesem Stand – None: gibt es dort nicht."""
    rc, aus, _ = _lauf(repo, None, "rev-parse", "-q", "--verify", f"{stand}:{pfad}", ok=None)
    return aus if rc == 0 else None


def _patch_id(repo, text):
    r = subprocess.run(["git", "-C", repo, "patch-id", "--stable"], input=text, capture_output=True, text=True, encoding="utf-8",
                       errors="replace", timeout=120, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    return [z.split() for z in (r.stdout or "").splitlines() if z.strip()]


def _gleicher_patch(repo, basis, commit):
    """Der Commit auf main (seit basis) mit demselben Patch wie `commit` – None: keiner."""
    eigen = _patch_id(repo, _lauf(repo, None, "show", "--format=", "-p", commit)[1] + "\n")
    if not eigen:
        return None
    for pid, sha in _patch_id(repo, _lauf(repo, None, "log", "--no-merges", "-p", "--format=commit %H", f"{basis}..main")[1] + "\n"):
        if pid == eigen[0][0]:
            return sha
    return None


# --- Kennzeichnung ------------------------------------------------------------------------------------------------------------

def release_main(d):
    """Warum der Diff (riskant.aus_git) die Release-Kette oder git auf main berührt – leer = tut er nicht."""
    from . import riskant
    kette = [p for p in d["geaendert"] if riskant._passt(p, RELEASE_KETTE)]
    code = lambda p: not riskant._test(p) and not p.lower().endswith(TEXT)
    git = sorted({p for p, z in [*d["plus"], *d["minus"]] if code(p) and GIT_MAIN.search(z)})
    return riskant._teile((kette, "Release-Kette: " + ", ".join(kette[:5])), (git, "git auf main: " + ", ".join(git[:5])))


def einordnen(con, pid, repo, p):
    """[(Regel, Begründung)] – leer: die AMW nimmt das Paket selbst ab; sonst liest der Lead."""
    from . import riskant
    try:
        git = ["git", "-C", repo]
        basis = _lauf(repo, None, "merge-base", "main", p["kopf"])[1]
        d = riskant.aus_git(git, basis, p["kopf"])
        gruende = riskant.einordnen(con, pid, p["id"], d, typ=p.get("pakettyp"))
        grund = release_main(d)
    except Exception as x:                                        # noqa: BLE001 – ohne Einordnung nie automatisch
        return [("einordnung", f"nicht möglich: {type(x).__name__}: {x}"[:200])]
    return gruende + ([(RELEASE_MAIN, grund)] if grund else [])


def markieren(con, pid, aid, gruende, offen=False):
    """„Lead liest“ setzen – nur beim ersten Mal; eine spätere Entscheidung des Leads (auch das Aufheben) bleibt stehen.
    offen: der Aufrufer hält schon eine Schreib-Transaktion (A2375: beim GRÜN in pruefung_ergebnis)."""
    from . import riskant
    if con.execute("SELECT 1 FROM plan_ereignis WHERE aufgabe_id = ? AND art = ?", (aid, riskant.LEAD_LIEST)).fetchone():
        return
    eintrag = lambda: db.einfuegen(con, "plan_ereignis", projekt_id=pid, zeit_utc=db.jetzt(), von="AMW", art=riskant.LEAD_LIEST,
                                   aufgabe_id=aid, text=json.dumps({"an": True, "grund": "; ".join(f"{r}: {g}" for r, g in gruende)[:500]},
                                                                   ensure_ascii=False))
    if offen:
        eintrag()
        return
    with db.schreiben(con):
        eintrag()


def einstufen(con, pid, aid, kopf=None, offen=False):
    """A2375 (1): die Einstufung des Bündels schon beim GRÜN bzw. bei freigabe merge – sonst lehnte freigabe merge das OK des Leads ab
    („nur bei Lead liest“), und das Bündel stufte erst beim Zusammensetzen ein (Henne-Ei). kopf: der Stand (Vorgabe: die jüngste
    grüne Prüfung). Markiert „Lead liest“, wenn eine Regel trifft; lässt sich nicht einordnen, bleibt es beim Zusammensetzen.
    Rückgabe: die Gründe ([] = harmlos oder nicht einzuordnen)."""
    from . import arbeitspaket
    g = _gruen(con, pid, aid)
    kopf = kopf or (g["sha"] if g else None)
    repo = kern.projekt_ordner(con, pid)
    if not kopf or not repo:
        return []
    gruende = einordnen(con, pid, repo, {"id": aid, "kopf": kopf, "pakettyp": arbeitspaket.lesen(con, aid).get("pakettyp")})
    if [r for r, _ in gruende] == ["einordnung"]:
        return []
    if gruende:
        markieren(con, pid, aid, gruende, offen=offen)
    return gruende


def _gleich(a, b):
    """Derselbe Commit – kurz oder lang geschrieben."""
    a, b = (a or "").lower(), (b or "").lower()
    return min(len(a), len(b)) >= 7 and (a.startswith(b) or b.startswith(a))


def lead_gruen(con, pid, p):
    """A2375 (2): GRÜN des Leads auf genau dem Stand, der ins Bündel geht (die jüngste Prüfung des Pakets) – gilt als Merge-OK.
    Ein GRÜN eines anderen Prüfers oder auf einem älteren Stand zählt nicht. Rückgabe: die Prüfung oder None."""
    g = _gruen(con, pid, p["id"])
    return g if g and kern.ist_lead(con, pid, g["pruefer"]) and _gleich(g["sha"], p["kopf"]) else None


MELDUNG_FEHLT = "merge_ok_fehlt"


def _fehlt_melden(con, pid, p, grund):
    """A2375 (3): Bleibt ein Paket wegen des Merge-OK draußen, erfährt es der Lead mit dem Befehl – einmal je Stand und Grund,
    nicht bei jedem Anlauf."""
    lead = kern.lead(con, pid)
    if not lead:
        return
    marke = f"{p['kopf']}|{grund.split(' – ')[0]}"
    if con.execute("SELECT 1 FROM plan_ereignis WHERE projekt_id = ? AND aufgabe_id = ? AND art = ? AND text = ?",
                   (pid, p["id"], MELDUNG_FEHLT, marke)).fetchone():
        return
    with db.schreiben(con):
        db.einfuegen(con, "plan_ereignis", projekt_id=pid, zeit_utc=db.jetzt(), von="AMW", art=MELDUNG_FEHLT, aufgabe_id=p["id"], text=marke)
        kern._posten(con, pid, "AMW", lead, "meldung", f"A{p['id']} bleibt draußen aus dem Bündel – {grund.split(' – ')[0]}:"
                     f" amw freigabe merge A{p['id']}", f"{grund}\nStand {p.get('zweig') or ''}@{p['kopf'][:8]}.", aufgabe_id=p["id"])


def _abnahme(con, pid, repo, p):
    """(wer abnimmt: AMW|Lead, Gründe, Hindernis oder None)."""
    from . import betrieb
    gruende = einordnen(con, pid, repo, p)
    if gruende:                                                   # A2292: sonst lehnt freigabe_merge das Merge-OK des Leads ab
        markieren(con, pid, p["id"], gruende)                     # („nur bei Lead liest“), und das Paket hängt
    letztes = con.execute("SELECT art FROM plan_ereignis WHERE projekt_id = ? AND aufgabe_id = ? AND art IN ('merge_ok', 'merge_ok_zurueck')"
                          " ORDER BY id DESC LIMIT 1", (pid, p["id"])).fetchone()
    hindernis = None
    if letztes and letztes["art"] == "merge_ok_zurueck":
        hindernis = "Merge-OK zurückgenommen"
    elif gruende and not betrieb.merge_ok(con, pid, p["id"], p["zweig"]) and not lead_gruen(con, pid, p):   # A2375: GRÜN des Leads = OK
        hindernis = "Lead liest, Merge-OK fehlt – " + "; ".join(f"{r}: {g}" for r, g in gruende)
    if hindernis:
        _fehlt_melden(con, pid, p, hindernis)                     # A2375: nie still weglassen
    return ("Lead" if gruende else "AMW"), gruende, hindernis


# --- Reihenfolge --------------------------------------------------------------------------------------------------------------

def ordnen(pakete, vor, erledigt):
    """Abhängigkeit, dann Abnahmezeit, dann Nummer. vor: {id: [Vorgänger]}; erledigt: fertige oder verworfene Aufgaben (A2325). Rückgabe (reihe, raus) –
    raus: Pakete mit einem Vorgänger, der weder fertig noch dabei ist (auch mittelbar), oder im Kreis."""
    dabei = {p["id"]: p for p in pakete}
    offen = {i: {v for v in vor.get(i, ()) if v not in erledigt} for i in dabei}
    reihe, gesetzt = [], set()
    bereit = [(dabei[i]["abgenommen"], i) for i in dabei if not offen[i]]
    heapq.heapify(bereit)
    while bereit:
        _, i = heapq.heappop(bereit)
        reihe.append(dabei[i])
        gesetzt.add(i)
        for j in dabei:
            if i in offen[j]:
                offen[j].discard(i)
                if not offen[j]:
                    heapq.heappush(bereit, (dabei[j]["abgenommen"], j))
    raus = [{**dabei[i], "grund": "kommt nach " + ", ".join(f"A{v}" for v in sorted(offen[i])) + " (nicht fertig und nicht im Bündel)"}
            for i in dabei if i not in gesetzt]
    return reihe, raus


# --- git ----------------------------------------------------------------------------------------------------------------------

def _lauf(ordner, daten, *args, ok=(0,)):
    """git → (rc, stdout, stderr); mit daten in der neutralen Umgebung des Bündels (ohne: nur lesend im Projekt-Repo)."""
    r = subprocess.run(["git", "-C", ordner, *args], capture_output=True, text=True, encoding="utf-8", errors="replace",
                       stdin=subprocess.DEVNULL, timeout=600, env=buendel._umgebung(daten, ordner) if daten else None,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    aus, fehler = (r.stdout or "").strip(), (r.stderr or "").strip()
    if ok is not None and r.returncode not in ok:
        raise buendel.BuendelFehler(f"git {' '.join(args[:3])}: {(aus + ' ' + fehler).strip()[-300:]}")
    return r.returncode, aus, fehler


def _zurueck(repo, ziel, daten, basis):
    """Halben cherry-pick aufgeben; der Arbeitsbaum steht danach sauber auf basis (Unversioniertes bleibt liegen)."""
    _lauf(ziel, daten, "cherry-pick", "--abort", ok=None)         # ohne laufenden cherry-pick: Fehler, unerheblich
    buendel.baum_auf(repo, ziel, daten, basis)


VERSIONS_BETREFF = re.compile(r"\d+\.\d+\.\d+:")                # A2123 (c): Versions-Commit eines alten Stapels


def _gebaut(pfad, gebaut):
    return any(fnmatch.fnmatchcase(pfad, m) for m in gebaut)


def _aufsetzen(ziel, daten, basis, kopf, gebaut=()):
    """Die Commits basis..kopf eines Pakets einzeln aufsetzen. Rückgabe (Anzahl, None) oder (Anzahl, {dateien, meldung, commit}).
    A2123: Versions-Commits fallen weg; ein Konflikt nur in gebauten Dateien (Muster gebaut) nimmt die Fassung des Pakets."""
    _, merges, _ = _lauf(ziel, daten, "rev-list", "--min-parents=2", f"{basis}..{kopf}")
    if merges:
        return 0, {"dateien": [], "commit": merges.split()[0],
                   "meldung": f"Merge-Commit {merges.split()[0][:8]} im Paket – bitte auf main umsetzen (rebase), dann neu prüfen lassen"}
    _, commits, _ = _lauf(ziel, daten, "log", "--reverse", "--topo-order", "--format=%H %s", f"{basis}..{kopf}")
    n = 0
    for zeile in commits.splitlines():
        c, _, betreff = zeile.partition(" ")
        if not c or VERSIONS_BETREFF.match(betreff):
            continue
        rc, aus, fehler = _lauf(ziel, daten, "cherry-pick", c, ok=None)
        if rc == 0:
            n += 1
            continue
        dateien = [x for x in _lauf(ziel, daten, "diff", "--name-only", "--diff-filter=U")[1].splitlines() if x]
        if dateien and gebaut and all(_gebaut(x, gebaut) for x in dateien):     # (b): die Fassung des Pakets, später neu gebaut
            _lauf(ziel, daten, "checkout", "--theirs", "--", *dateien)
            _lauf(ziel, daten, "add", "--", *dateien)
            rc2, aus2, fehler2 = _lauf(ziel, daten, "-c", "core.editor=true", "cherry-pick", "--continue", ok=None)
            if rc2 == 0:
                n += 1
                continue
            aus, fehler = aus2, fehler2
        laeuft = _lauf(ziel, daten, "rev-parse", "--verify", "--quiet", "CHERRY_PICK_HEAD", ok=None)[0] == 0
        if laeuft and not dateien and _lauf(ziel, daten, "diff", "--quiet", "HEAD", ok=None)[0] == 0:
            _lauf(ziel, daten, "cherry-pick", "--skip")            # leer: die Änderung ist schon da
            continue
        return n, {"dateien": dateien, "commit": c, "meldung": "\n".join(x for x in (aus, fehler) if x)[:2000]}
    return n, None


# --- Zusammensetzen -----------------------------------------------------------------------------------------------------------

def zusammensetzen(con, pid, ohne=(), gebaut=(), nur=None):
    """ohne, gebaut (A2123): siehe oben; nur: nur diese Pakete (Teilmengen beim Teilen), in der Reihenfolge des Bündels. Rückgabe {"ok", "basis", "sha", "drin", "raus", "befund", "ordner"}. ok False: Konflikt – befund {"aufgabe", "titel", "art",
    "zweig", "kopf", "agent", "commit", "dateien", "meldung", "nach"}, drin ist leer, nichts gesetzt. sha None: kein Paket dabei.
    drin: Pakete in der Reihenfolge des Bündels, je mit „abnahme“ (AMW|Lead) und „gruende“; raus: je mit „grund“."""
    repo = kern.projekt_ordner(con, pid)
    if not repo:
        raise buendel.BuendelFehler("Das Projekt hat keinen Ordner (amw projekt ordner …)")
    ziel = buendel.arbeitsbaum(con, pid)
    daten = os.path.join(os.path.dirname(ziel), "buendel-daten")
    os.makedirs(daten, exist_ok=True)
    offen = buendel.offenes_buendel(con, pid)                     # ein Arbeitsbaum – nie zwei Bündel zugleich
    if offen:
        raise buendel.BuendelFehler(f"Bündel {offen['zweig']} ist noch offen (Gesamtlauf nicht zu Ende) – erst abwarten")
    _, basis, _ = _lauf(repo, daten, "rev-parse", "--verify", "refs/heads/main^{commit}")
    erledigt = {r[0] for r in con.execute("SELECT id FROM aufgabe WHERE status IN ('fertig', 'verworfen')")}   # A2325: verworfen hält nicht auf
    raus, bereit = [], []
    ohne = set(ohne)
    for p in kandidaten(con, pid):
        if p["id"] in ohne:
            raus.append({**p, "grund": "bleibt draußen (Konflikt, Befund an den Bauer)"})
            continue
        if nur is not None and p["id"] not in nur:
            continue
        if p.get("befund"):                                       # A2124: der Bauer hat den Befund, ein neuer Stand nimmt es wieder mit
            raus.append({**p, "grund": f"Befund ({'Konflikt' if p['befund'] == 'konflikt' else 'Gesamtlauf rot'}) auf diesem Stand –"
                                       " wartet auf einen neuen Stand des Bauers"})
            continue
        rc, kopf, _ = _lauf(repo, daten, "rev-parse", "--verify", "--quiet", f"{p['kopf']}^{{commit}}", ok=None)
        if rc != 0:
            raus.append({**p, "grund": f"Stand {p['kopf'][:8]} liegt nicht im Projekt-Repo"})
            continue
        p = {**p, "kopf": kopf}
        if _lauf(repo, daten, "merge-base", "--is-ancestor", kopf, basis, ok=(0, 1))[0] == 0:
            raus.append({**p, "grund": "ist schon in main enthalten"})
            erledigt.add(p["id"])                                 # der Nachfolger findet ihn in main
            continue
        wer, gruende, hindernis = _abnahme(con, pid, repo, p)
        p.update(abnahme=wer, gruende=gruende)
        if hindernis:
            raus.append({**p, "grund": hindernis})
        else:
            bereit.append(p)
    reihe, fehlt = ordnen(bereit, {p["id"]: buendel._vor(con, p["id"]) for p in bereit}, erledigt)
    raus += fehlt
    ergebnis = {"ok": True, "basis": basis, "sha": None, "drin": [], "raus": raus, "befund": None, "ordner": ziel}
    if not reihe:
        return ergebnis
    buendel.baum_auf(repo, ziel, daten, basis)
    drin, koepfe = [], {}
    try:
        for p in reihe:
            if p["kopf"] in koepfe:                               # (d): ein Stapel – gleicher Stand, einmal aufgesetzt
                drin.append({**p, "mit": koepfe[p["kopf"]]})
                continue
            n, konflikt = _aufsetzen(ziel, daten, basis, p["kopf"], gebaut)
            if konflikt:
                _zurueck(repo, ziel, daten, basis)
                befund = {"aufgabe": p["id"], **{k: p[k] for k in ("titel", "art", "zweig", "kopf", "agent")}, **konflikt,
                          "nach": [x["id"] for x in drin]}
                return {**ergebnis, "ok": False, "befund": befund}
            if n:
                drin.append(p)
                koepfe[p["kopf"]] = p["id"]
            else:
                raus.append({**p, "grund": "ist schon in main enthalten (oder in einem Paket davor)"})
        sha = _lauf(ziel, daten, "rev-parse", "HEAD")[1] if drin else None
    except Exception:                                             # nie ein halbes Bündel liegen lassen
        _zurueck(repo, ziel, daten, basis)
        raise
    return {**ergebnis, "drin": drin, "sha": sha}
