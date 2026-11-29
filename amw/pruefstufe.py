"""Prüfstufe einer Prüfbitte aus den geänderten Dateien (A1656).

Die AMW sieht nach, welche Dateien ein Stand gegenüber der Basis (main) ändert, und ordnet ihn einer Stufe zu: hoch
(Datenbank, Anmeldung, Rechte, Dateiaustausch, Warteschlange, Auslieferung …), sobald eine Datei ein Hoch-Muster trifft;
niedrig nur, wenn ALLE Dateien Niedrig-Mustern folgen (Doku, Tests, Versionsnummer); sonst mittel (TL 14.11.: niedrig =
nur Doku/Tests). Die Muster stehen je Projekt in den Projekt-Einstellungen („pruef_muster“: {"hoch": [...], "mittel": [...],
"niedrig": [...]}); ohne Eintrag gilt die Vorgabe unten. Muster wie bei fnmatch – „*“ passt auch über „/“ hinweg.

Wort: „Prüfstufe“ – „Risiko“ heißt in der AMW schon etwas anderes (Planung › Risiken). Nur lesen, ändert nichts.
"""
import fnmatch
import json
import subprocess

# hoch: alles mit Rechte- oder Sicherheitsprüfungen (TL 14.11., P157) – Befehlszeile (Kanal, Läufe), Online-Aktionen, Workbench
# (Host/Heimnetz, Schlüssel), Dienst (Weckruf, Aufpasser), KI (beendet Prozesse), PC-Einstellungen (Netzbereiche), Lead-Runde, PHP
VORGABE = {"hoch": ["amw/migration_*.sql", "amw/schema.sql", "amw/db.py", "amw/benutzer.py", "amw/anmeldung*", "amw/kern.py",
                    "amw/rechte.py", "amw/hook.py", "amw/bruecke.py", "amw/laufdienst.py", "amw/auslieferung.py", "amw/betrieb.py",
                    "amw/cli.py", "amw/aktionen.py", "amw/workbench.py", "amw/dienst.py", "amw/ki.py", "amw/einstellungen.py", "amw/runde.py",
                    "web/*.php"],
           "mittel": ["amw/workbench/*", "web/*", "doc/hilfe/*"],
           "niedrig": ["doc/*", "tests/*", "*.md", "amw/__init__.py", "web/inc/VERSION"]}
STUFEN = ("niedrig", "mittel", "hoch")
UNBEKANNT = "unbekannt"


def muster(con, pid):
    """Muster des Projekts, sonst die Vorgabe."""
    r = con.execute("SELECT einstellungen FROM projekt WHERE id = ?", (pid,)).fetchone()
    m = json.loads(r[0] or "{}").get("pruef_muster") if r else None
    if isinstance(m, dict) and any(m.get(k) for k in ("hoch", "mittel", "niedrig")):
        return {k: list(m.get(k) or []) for k in ("hoch", "mittel", "niedrig")}
    return VORGABE


def dateien(ordner, sha, basis="main"):
    """Geänderte Dateien von basis bis sha (ab dem gemeinsamen Vorfahren), None wenn Git sie nicht liefert."""
    if not ordner or not sha:
        return None
    try:
        r = subprocess.run(["git", "-C", ordner, "diff", "--name-only", f"{basis}...{sha}"], capture_output=True, text=True,
                           timeout=60, stdin=subprocess.DEVNULL, encoding="utf-8", errors="replace", creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.TimeoutExpired):
        return None
    if r.returncode != 0:
        return None
    return [z.strip() for z in r.stdout.splitlines() if z.strip()]


def einstufen(liste, m):
    """(stufe, [Dateien, die die Stufe bestimmen]) – None als Liste ergibt „unbekannt“."""
    if liste is None:
        return UNBEKANNT, []
    passt = lambda d, stufe: any(fnmatch.fnmatch(d, x) for x in m.get(stufe) or [])
    for stufe in ("hoch", "mittel"):
        treffer = [d for d in liste if passt(d, stufe)]
        if treffer:
            return stufe, treffer
    rest = [d for d in liste if not passt(d, "niedrig")]
    return ("mittel", rest) if rest else ("niedrig", [])   # niedrig nur, wenn alles Doku/Tests ist


def stufe(con, pid, sha, basis="main"):
    """Für eine Prüfbitte: {"stufe", "treffer", "dateien"} aus dem Projektordner."""
    from . import kern
    liste = dateien(kern.projekt_ordner(con, pid), sha, basis)
    s, treffer = einstufen(liste, muster(con, pid))
    return {"stufe": s, "treffer": treffer, "dateien": liste}


def hoeher(a, b):
    """Die höhere von zwei Stufen (unbekannt zählt wie hoch)."""
    rang = {"niedrig": 0, "mittel": 1, "hoch": 2, UNBEKANNT: 2}
    return a if rang[a] >= rang[b] else b


def regel(con, pid, info, bauer, pruefer, angegeben=None):
    """Nur mit Projekt-Wahl „pruefstufen = an“: hoch → der Lead prüft, mittel → nicht der Bauer selbst. angegeben: der
    Bauer stuft höher ein (nie niedriger). Rückgabe: die geltende Stufe; Verstoß → AmwFehler."""
    from . import kern
    s = info["stufe"]
    if angegeben:
        if angegeben not in STUFEN:
            raise kern.AmwFehler(f"--stufe: {' | '.join(STUFEN)}")
        if hoeher(angegeben, s) != angegeben:
            raise kern.AmwFehler(f"Prüfstufe {s} aus den geänderten Dateien – niedriger einstufen geht nicht")
        s = angegeben
    if kern.projekt_wahl(con, pid, "pruefstufen") != "an":
        return s
    if s in ("hoch", UNBEKANNT) and not kern.ist_lead(con, pid, pruefer):
        lead = kern.lead(con, pid) or "der Lead"
        raise kern.AmwFehler(f"Prüfstufe {s} ({', '.join(info['treffer'][:3]) or 'geänderte Dateien unbekannt'}) – prüfen muss {lead}:"
                             f" --pruefer {lead}")
    if s == "mittel" and pruefer == bauer:
        raise kern.AmwFehler("Prüfstufe mittel – ein anderer Agent prüft, nicht der Bauer selbst")
    return s


def zeile(info, hoechstens=4):
    """„Prüfstufe hoch – amw/bruecke.py, amw/db.py (+2)“ für die Prüfbitte-Nachricht."""
    s, treffer = info["stufe"], info["treffer"]
    if s == UNBEKANNT:
        return "Prüfstufe unbekannt – geänderte Dateien nicht lesbar (Projektordner oder Stand fehlt)"
    if not treffer:
        return f"Prüfstufe {s} – {len(info['dateien'] or [])} Datei(en), nur Doku und Tests"
    mehr = f" (+{len(treffer) - hoechstens})" if len(treffer) > hoechstens else ""
    return f"Prüfstufe {s} – {', '.join(treffer[:hoechstens])}{mehr}"


# --- A1902: Diff fast nur aus Zeilenenden/Leerzeichen (P309: CHANGELOG.md ganz auf CRLF, 4705 Zeilen) -------------------------
GRENZE_LEER = 50


def _numstat(ordner, basis, sha, *mehr):
    try:
        r = subprocess.run(["git", "-C", ordner, "diff", "--numstat", *mehr, f"{basis}...{sha}"], capture_output=True, text=True,
                           timeout=60, stdin=subprocess.DEVNULL, encoding="utf-8", errors="replace", creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.TimeoutExpired):
        return None
    if r.returncode != 0:
        return None
    zahlen = {}
    for z in r.stdout.splitlines():
        t = z.split("\t", 2)
        if len(t) == 3 and t[0].isdigit() and t[1].isdigit():             # Binärdateien („-  -“) zählen nicht
            zahlen[t[2]] = int(t[0]) + int(t[1])
    return zahlen


def nur_leerzeichen(ordner, sha, basis="main", grenze=GRENZE_LEER):
    """[(datei, zeilen, zeilen_ohne_leerzeichen)] – Dateien, deren Diff um mehr als `grenze` Zeilen größer ist als mit -w
    (typisch: ganze Datei auf CRLF umgeschrieben). Leer, wenn Git nichts liefert."""
    if not ordner or not sha:
        return []
    voll, ohne = _numstat(ordner, basis, sha), _numstat(ordner, basis, sha, "-w")
    if voll is None or ohne is None:
        return []
    return sorted(((d, n, ohne.get(d, 0)) for d, n in voll.items() if n - ohne.get(d, 0) > grenze), key=lambda x: x[0])


def leerzeichen_warnung(con, pid, sha, aufgabe_id=None):
    """Zeile für die Prüfbitte (keine Sperre): welche Dateien fast nur Zeilenenden oder Leerzeichen ändern."""
    from . import kern
    ordner = kern.projekt_ordner(con, pid)
    if not ordner:
        return ""
    treffer = nur_leerzeichen(ordner, sha, _eigene_basis(con, pid, ordner, sha, aufgabe_id))
    if not treffer:
        return ""
    return ("\n\nAchtung: Diese Dateien ändern sich fast nur in Zeilenenden oder Leerzeichen (git diff gegen git diff -w) – "
            "vor dem Prüfen klären, ob das gewollt ist (Zeilenenden LF; in Python mit open(…, newline=\"\\n\") schreiben): "
            + ", ".join(f"{d} ({n} Zeilen, ohne Leerzeichen {w})" for d, n, w in treffer[:5])
            + (f" (+{len(treffer) - 5})" if len(treffer) > 5 else ""))


# --- A1755: sichtbare Änderung nur mit Bild (B2750, Lückenliste TL, Marcel W2168) -------------------------------------------
SICHTBAR = ("web/", "doc/hilfe/", "amw/workbench/")                 # A2005: Bausteine statt workbench.html


def _eigene_basis(con, pid, ordner, sha, aufgabe_id):
    """Womit der Stand verglichen wird: der jüngste Prüfstand einer ANDEREN Aufgabe, auf dem dieser Stand aufsetzt (Stapel) –
    sonst main. So zählt in einem Stapel nur die eigene Änderung."""
    for (andere,) in con.execute("SELECT sha FROM pruefung WHERE projekt_id = ? AND aufgabe_id IS NOT NULL AND aufgabe_id != ?"
                                 " AND ergebnis IN ('offen', 'gruen') ORDER BY id DESC LIMIT 40", (pid, aufgabe_id or 0)).fetchall():
        if andere == sha:
            continue
        try:
            r = subprocess.run(["git", "-C", ordner, "merge-base", "--is-ancestor", andere, sha], capture_output=True, timeout=30,
                               stdin=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except (OSError, subprocess.TimeoutExpired):
            continue
        if r.returncode == 0:
            return andere
    return "main"


def bilder_pruefen(con, pid, sha, aufgabe_id, ohne_bild=None):
    """Ändert der Stand etwas Sichtbares (Seite, Hilfe), muss an der Aufgabe mindestens ein Bild-Dokument hängen – sonst
    AmwFehler mit dem Weg; Ausnahme ohne_bild=<Grund>. Rückgabe: Zeile für die Prüfbitte (welche Bilder) oder „“."""
    from . import kern
    ordner = kern.projekt_ordner(con, pid)
    if not aufgabe_id or not ordner:
        return ""
    liste = dateien(ordner, sha, _eigene_basis(con, pid, ordner, sha, aufgabe_id)) or []
    sichtbar = [d for d in liste if d.startswith(SICHTBAR)]
    if not sichtbar:
        return ""
    if (ohne_bild or "").strip():
        return f"\n\nOhne Bild (sichtbar: {', '.join(sichtbar[:3])}): {ohne_bild.strip()[:300]}"
    bilder = con.execute("SELECT id, titel FROM dokument WHERE projekt_id = ? AND bezug_art = 'aufgabe' AND bezug_id = ?"
                         " AND art = 'bild' AND status = 'aktuell' ORDER BY id", (pid, aufgabe_id)).fetchall()
    if not bilder:
        raise kern.AmwFehler(f"Der Stand ändert Sichtbares ({', '.join(sichtbar[:3])}) – Prüfbitte nur mit Bild (PC und Handy 390 px):"
                             f" amw dokument ablegen <bild.png> --art bild --aufgabe {aufgabe_id} --titel …; ohne Bild nur mit"
                             " --ohne-bild <Grund>")
    return "\n\nBilder: " + ", ".join(f"D{b['id']} {b['titel'][:60]}" for b in bilder[-4:])
