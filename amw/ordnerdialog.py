"""A2335 (TH177 Fassung 7, A2): einen Ordner über den normalen Windows-Dialog „Ordner auswählen“ wählen. Ein Browser liefert
keinen Pfad – deshalb öffnet der AMW-Dienst den Dialog auf dem PC; nur am PC, nur der Mensch (Workbench, Kanal „seite“).

Der Dialog läuft in einem eigenen Prozess (pythonw, ohne Konsole): tkinter gehört nicht in die Threads des Servers, und ein
hängender Dialog hält den Dienst nicht auf. Er liegt über allen Fenstern (topmost); den Fokus gibt Windows einem
Hintergrundprozess nicht – ein Klick in den Dialog (Kleinprobe L4760, D2430; Lead #37336: kein Fokus-Trick). Bis dahin blinkt er
in der Taskleiste (FlashWindowEx), und die Workbench sagt, dass er offen ist. Abbrechen oder Schließen: leerer Pfad, das Feld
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
    "import ctypes, ctypes.wintypes as wt, os, sys, threading, time, tkinter\n"
    "from tkinter import filedialog\n"
    "titel, start, ziel = sys.argv[1], sys.argv[2], sys.argv[3]\n"
    "class FLASHWINFO(ctypes.Structure):\n"
    "    _fields_ = [('cbSize', wt.UINT), ('hwnd', wt.HWND), ('dwFlags', wt.DWORD), ('uCount', wt.UINT), ('dwTimeout', wt.DWORD)]\n"
    "def blinken():\n"
    "    # Taskleiste blinken, bis der Mensch den Dialog anklickt (FLASHW_ALL | FLASHW_TIMERNOFG) - kein Fokus-Trick\n"
    "    u, ich, cb = ctypes.windll.user32, os.getpid(), ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)\n"
    "    for _ in range(100):\n"
    "        gefunden = []\n"
    "        def je(h, _):\n"
    "            p, k = wt.DWORD(), ctypes.create_unicode_buffer(16)\n"
    "            u.GetWindowThreadProcessId(h, ctypes.byref(p))\n"
    "            u.GetClassNameW(h, k, 16)\n"
    "            if p.value == ich and k.value == '#32770' and u.IsWindowVisible(h):\n"
    "                gefunden.append(h)\n"
    "            return True\n"
    "        u.EnumWindows(cb(je), 0)\n"
    "        if gefunden:\n"
    "            u.FlashWindowEx(ctypes.byref(FLASHWINFO(ctypes.sizeof(FLASHWINFO), gefunden[0], 3 | 12, 0, 0)))\n"
    "            return\n"
    "        time.sleep(0.1)\n"
    "threading.Thread(target=blinken, daemon=True).start()\n"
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
