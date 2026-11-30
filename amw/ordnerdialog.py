"""A2335 (TH177 Fassung 7, A2): einen Ordner über den normalen Windows-Dialog „Ordner auswählen“ wählen. Ein Browser liefert
keinen Pfad – deshalb öffnet der AMW-Dienst den Dialog auf dem PC; nur am PC, nur der Mensch (Workbench, Kanal „seite“).

Der Dialog läuft in einem eigenen Prozess (pythonw, ohne Konsole): tkinter gehört nicht in die Threads des Servers, und ein
hängender Dialog hält den Dienst nicht auf. Er liegt über allen Fenstern (topmost); den Fokus gibt Windows einem
Hintergrundprozess nicht – ein Klick in den Dialog (Kleinprobe L4760, D2430). Abbrechen oder Schließen: leerer Pfad, das Feld
bleibt, wie es war. Das Textfeld bleibt die Alternative. Ein Dialog zur Zeit; nach FRIST_S schließt die AMW ihn (= Abbrechen).
"""
import os
import subprocess
import tempfile
import threading

from . import kern

FRIST_S = 600
_OFFEN = threading.Lock()

KIND = (
    "import sys, tkinter\n"
    "from tkinter import filedialog\n"
    "titel, start, ziel = sys.argv[1], sys.argv[2], sys.argv[3]\n"
    "root = tkinter.Tk()\n"
    "root.withdraw()\n"
    "root.attributes('-topmost', True)\n"
    "root.update()\n"
    "pfad = filedialog.askdirectory(parent=root, title=titel, initialdir=start or None, mustexist=True)\n"
    "with open(ziel, 'w', encoding='utf-8', newline='') as f:\n"
    "    f.write(pfad or '')\n"
)


def _starten(titel, start, ziel, frist_s):
    """Startet den Dialog-Prozess und wartet auf ihn (eigene Funktion – Tests ersetzen sie)."""
    from . import einrichtung
    subprocess.run([einrichtung.pythonw(), "-c", KIND, titel, start, ziel], timeout=frist_s, stdin=subprocess.DEVNULL,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


def waehlen(titel=None, start=None, frist_s=FRIST_S):
    """{"pfad": gewählter Ordner (Windows-Schreibweise) oder "" bei Abbruch}. start: Ordner, in dem der Dialog beginnt (nur wenn es ihn gibt)."""
    if os.name != "nt":
        raise kern.AmwFehler("Den Ordnerdialog gibt es nur unter Windows – trag den Pfad ins Feld ein")
    if not _OFFEN.acquire(blocking=False):
        raise kern.AmwFehler("Ein Ordnerdialog ist schon offen – schau auf dem PC nach")
    try:
        start = (start or "").strip().strip('"')
        start = start if start and os.path.isdir(start) else ""
        fd, ziel = tempfile.mkstemp(prefix="amw-ordner-", suffix=".txt")
        os.close(fd)
        try:
            try:
                _starten((titel or "Ordner auswählen")[:120], start, ziel, frist_s)
            except subprocess.TimeoutExpired:                # subprocess.run beendet seinen eigenen Dialog-Prozess
                return {"pfad": "", "frist": True}
            with open(ziel, encoding="utf-8") as f:
                pfad = f.read().strip()
        finally:
            try:
                os.remove(ziel)                              # eigene Temp-Datei dieses Aufrufs
            except OSError:
                pass
        return {"pfad": os.path.normpath(pfad) if pfad else ""}
    finally:
        _OFFEN.release()
