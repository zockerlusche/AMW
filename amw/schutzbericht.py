"""Schutzregel-Bericht (Paket 2831, M29 Kriterium „Bericht“, TH169): jede Regel aus TH169 mit der Stelle, an der sie geprüft wird, und –
wo es eine Laufzeit-Prüfung gibt – ihrem Ergebnis als Wert (ok | Verstoß), ohne Erklärprosa (B2953).

Laufzeit-Prüfungen: G13 Geheimnis-Fundstellen in den Repo-Dateien (git ls-files) und den Text-Einträgen der Datenbank (geheimnis.py,
nur maskiert), Ordner (ordnerregeln.pruefen), Startprofile (startprofil_pruefung.pruefen je Agent mit Ordner; „läuft schon“ ist dort ein
Grund, nicht zu starten, und hier kein Verstoß). Die übrigen Regeln prüfen Tests und Anschlüsse; der Bericht nennt sie, führt sie nicht aus.

Nicht im Bericht: die allgemeinen Grundregeln aus dem Auszug von TH169 ohne eigene Schutzprüfung – G15 (nur geprüfte Stände
ausliefern, seit A3041 in G12), G18 (Fehler sofort melden), G19 (eins nach dem anderen), W1–W2 (neutrale Texte, fremde Software).
Die Stufe-2-Punkte (Auto-Merge hinter harten Toren, Warnung bei doppelter Sitzungs-ID) stehen als Zeile „– Stufe 2, nicht geprüft“.

Nur lesend: die Datenbank wird schreibgeschützt geöffnet, nichts wird in amw.db geschrieben.
Aufruf: python -m amw.schutzbericht [--db <amw.db>] [--repo <ordner>] [--json]"""
import argparse
import json
import os
import subprocess
import sys

from . import db, geheimnis, ordnerregeln, startprofil_pruefung

WURZEL = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))     # Stellen relativ zum Code der AMW

# (Regel, Kurzname, Stellen: Modul, Test oder Anschluss)
REGELN = (
    ("G13", "Keine Geheimnisse", ("amw/geheimnis.py", "tests/test_geheimnis.py", "amw/startprofil_pruefung.py")),
    ("G14", "Löschen nur Eigenes, rekursiv nur abgesichert", ("amw/work_aufraeumen.py", "tests/test_th169_aufraeumen.py",   # A3041: mit G22
                                                                 "tests/test_agent_temp.py")),
    ("Sicherungen", "Sicherungen der Datenbank (B3002)", ("amw/platte.py", "tests/test_platte.py")),
    ("G17", "Sichern vor Daten und Schema, Live-DB geschützt", ("amw/db.py", "tests/test_th169_live_db.py")),
    ("G21", "Nur über die Schnittstelle", ("amw/regelwerk.py", "tests/test_regelwerk.py")),
    ("Rechte", "Rechte-Einstellungen und Starts", ("amw/rechte.py", "tests/test_th169_rechte.py")),
    ("Startprofile", "Vorabprüfung je Startprofil", ("amw/startprofil_pruefung.py", "tests/test_startprofil.py")),
    ("Ordner", "Zwei-Ordner-Regel, Worktrees", ("amw/ordnerregeln.py", "amw/hook.py", "tests/test_ordnerregeln.py",
                                                  "tests/test_worktree_ort.py")),
    ("Auto-Merge", "nur hinter harten Toren", ()),
    ("Sitzungs-ID", "Warnung bei doppelter Sitzungs-ID", ()),
)
STUFE2 = {"Auto-Merge", "Sitzungs-ID"}                                     # TH169: erst in Stufe 2
OK, VERSTOSS = "ok", "Verstoß"


def _repo_dateien(repo):
    r = subprocess.run(["git", "-C", repo, "ls-files", "-z"], capture_output=True, check=False, stdin=subprocess.DEVNULL, timeout=120,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    return [x for x in r.stdout.decode("utf-8", "replace").split("\0") if x] if r.returncode == 0 else None


def _geheimnisse(con, repo):
    funde = []
    dateien = _repo_dateien(repo) if repo else None
    if dateien is not None:
        funde += [f"repo {f['ort']}:{f['zeile']} {f['art']} {f['maske']}" for f in geheimnis.dateien_pruefen(repo, dateien)]
    funde += [f"db {f['ort']}:{f['zeile']} {f['art']} {f['maske']}" for f in geheimnis.datenbank_pruefen(con)]
    return funde


def _ordner(con):
    return [f"{r['regel']} {r['pfad']}: {r['grund']}" for r in ordnerregeln.pruefen(con) if not r["ok"]]


def _startprofile(con):
    funde = []
    for a in con.execute("SELECT projekt_id, kennung FROM agent WHERE entfernt_utc IS NULL AND coalesce(arbeitsweise, 'terminal') = 'terminal'"
                         " AND coalesce(ordner, '') != '' ORDER BY projekt_id, kennung").fetchall():
        for b in startprofil_pruefung.pruefen(con, a["projekt_id"], a["kennung"])["befunde"]:
            if b["befund"] == "rot" and b["pruefung"] != "laeuft":
                funde.append(f"{a['kennung']} {b['pruefung']}: {b['grund']}")
    return funde


LAUFZEIT = {"G13": lambda con, repo: _geheimnisse(con, repo), "Ordner": lambda con, repo: _ordner(con),
            "Startprofile": lambda con, repo: _startprofile(con)}


def bericht(con, repo=None):
    """[{regel, name, stellen, ergebnis: ok|Verstoß|None (ohne Laufzeit-Prüfung), funde}] in der Reihenfolge von TH169."""
    aus = []
    for regel, name, stellen in REGELN:
        da = [s for s in stellen if os.path.exists(os.path.join(WURZEL, s))]
        ergebnis, funde = None, []
        if regel in LAUFZEIT:
            funde = LAUFZEIT[regel](con, repo)
            ergebnis = VERSTOSS if funde else OK
        aus.append({"regel": regel, "name": name, "stellen": da, "ergebnis": ergebnis, "funde": funde, "stufe2": regel in STUFE2})
    return aus


def text(zeilen):
    aus = []
    for z in zeilen:
        if z.get("stufe2"):
            aus.append(f"{z['regel']}  – Stufe 2, nicht geprüft  {z['name']}")
        elif z["stellen"]:
            aus.append(f"{z['regel']}  {z['ergebnis'] or '–'}  {z['name']}  · {', '.join(z['stellen'])}")
        else:
            aus.append(f"{z['regel']}  nicht geprüft  {z['name']}")
        aus += [f"    {f}" for f in z["funde"]]
    return "\n".join(aus)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m amw.schutzbericht", description="Schutzregeln aus TH169: Stelle und Ergebnis (nur lesend)")
    ap.add_argument("--db", default=None, help="Datenbank (Vorgabe: die der AMW), wird nur gelesen")
    ap.add_argument("--repo", default=WURZEL, help="Repo für die Geheimnis-Prüfung (Vorgabe: der Code der AMW)")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    con = db.verbinde(a.db, nur_lesen=True)
    try:
        zeilen = bericht(con, a.repo)
    finally:
        con.close()
    print(json.dumps(zeilen, ensure_ascii=False, indent=1) if a.json else text(zeilen))
    return 0


if __name__ == "__main__":
    sys.exit(main())
