"""A2304 (D2290 Gruppe 5, F5409 A): der eine Weg, auf dem Planer- und Prüfer-Module einen claude -p starten (gesperrt).

Planer, Grob- und Feinplaner, Gegenleser, Stil-Leser und Folgen-Prüfer bauen nur noch Auftrag und Dateien; wie claude -p startet,
steht nur hier und in arbeiter.py (beide gesperrt). Deshalb sind die sechs Module selbst frei (abnahme.GESPERRT).

- zuarbeit(): ein frischer claude -p in einem eigenen Ordner (Platz mit leerem git), immer nur lesend (nur_lesen fest, kein
  Parameter – F5409 Punkt 1) über arbeiter.laufen mit seinen festen Flags (--restricted usw.). Das Modul wählt Modell, Effort und
  Frist; Programm und Zusatz-Umgebung gibt es nur für die Test-Attrappe. Mit quelle (A3075: der Projektordner) ist der Platz ein
  Klon dieses Repos (git clone --shared) – der Planer sieht das Gebaute, ändert aber nichts (nur lesende Werkzeuge, eigener Ordner).
- losgeloest(): der losgelöste Hintergrundprozess (eigene Prozessgruppe, ohne Fenster) – nur für die Einstiege aus EINSTIEGE,
  kein freier Pfad (F5409 Punkt 2); Argumente nur Schalter und Zahlen.

Sprachprüfung (vorpruefung) und Gesamttest (abschluss) starten andere Prozesse (pyright/git, Shell-Testlauf), gehören zur
Prüfkette und bleiben gesperrt (D2290 Gruppe 2).
"""
import os
import re
import subprocess
import sys
import tempfile

WURZEL = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OHNE_FENSTER = getattr(subprocess, "CREATE_NO_WINDOW", 0)
LOSGELOEST = 0x00000008 | 0x00000200            # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP

EINSTIEGE = {                                    # Name → Einstiegsdatei im Wurzelordner (fest)
    "planer": "amw-planer.py",                   # Planer, Grob- und Feinplaner (--grob/--fein)
    "gegenlesen": "amw-gegenlesen.py",
    "stil": "amw-stil.py",
    "folgen": "amw-folgen.py",
}
ARGUMENT = re.compile(r"^(--[a-z][a-z-]*|[0-9][0-9,]*)$")
ATTRAPPE = os.path.join(WURZEL, "tests", "arbeiter_attrappe.py")


class StartFehler(OSError):
    """Ein Start, den es so nicht gibt – die Module fangen OSError schon ab („ließ sich nicht starten: …“)."""


def einstieg(name):
    if name not in EINSTIEGE:
        raise StartFehler(f"Einstieg „{name}“ gibt es nicht – erlaubt: {', '.join(sorted(EINSTIEGE))}")
    return os.path.join(WURZEL, EINSTIEGE[name])


def losgeloest(name, *args):
    """Einstieg `name` als losgelösten Prozess starten (python -I -X utf8 …). Rückgabe: Prozessnummer."""
    args = [str(a) for a in args]
    falsch = [a for a in args if not ARGUMENT.match(a)]
    if falsch:
        raise StartFehler(f"Argumente nur Schalter und Zahlen: {falsch[:3]}")
    befehl = [sys.executable, "-I", "-X", "utf8", einstieg(name), *args]
    flags = (LOSGELOEST | OHNE_FENSTER) if os.name == "nt" else 0
    return subprocess.Popen(befehl, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True,
                            creationflags=flags, start_new_session=os.name != "nt").pid


def _attrappe(prog, zusatz):
    """Programm und Zusatz-Umgebung nur für die Test-Attrappe: prog None (das echte claude) oder [python, …, arbeiter_attrappe.py];
    zusatz nur Schlüssel ATTRAPPE_*."""
    if prog is not None:
        teile = list(prog) if isinstance(prog, (list, tuple)) else [prog]
        if not teile or os.path.normcase(os.path.abspath(str(teile[-1]))) != os.path.normcase(ATTRAPPE):
            raise StartFehler("Programm: nur das echte claude oder die Test-Attrappe")
    falsch = [k for k in (zusatz or {}) if not str(k).startswith("ATTRAPPE_")]
    if falsch:
        raise StartFehler(f"Zusatz-Umgebung nur ATTRAPPE_*: {falsch[:3]}")


def zuarbeit(con, art, vorbereiten, modell, effort, prog=None, zusatz=None, frist_s=None, quelle=None):
    """Ein frischer claude -p, der nur liest, in einem eigenen Ordner – leer, oder mit quelle (A3075) ein Klon des Repos dort.
    `vorbereiten(klon)` legt die Dateien in den Ordner und gibt den ganzen Auftrag zurück. Rückgabe wie arbeiter.laufen ({"rc",
    "abweichungen", "ergebnis", "fehler", …})."""
    from . import arbeiter, platz, versionsprobe
    _attrappe(prog, zusatz)
    if not re.match(r"^[a-z]+$", art or ""):
        raise StartFehler(f"Art „{art}“: nur Kleinbuchstaben")
    with tempfile.TemporaryDirectory(prefix=f"amw-{art}-", ignore_cleanup_errors=True) as ordner:
        p = platz.pfade(os.path.join(ordner, "plaetze"), 1)
        os.makedirs(p["klon"])
        befehl = (["git", "clone", "-q", "--shared", quelle, p["klon"]] if quelle and os.path.isdir(os.path.join(quelle, ".git"))
                  else ["git", "init", "-q", "-b", "main", p["klon"]])
        subprocess.run(befehl, check=True, capture_output=True, creationflags=OHNE_FENSTER)
        auftrag = vorbereiten(p["klon"])
        return arbeiter.laufen(p, auftrag, None, modell=modell, effort=effort, prog=prog, zusatz=zusatz, nur_lesen=True,
                               geprueft=versionsprobe.geprueft(con), frist_s=frist_s)
