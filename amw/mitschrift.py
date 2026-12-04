"""Feine Mitschrift der Arbeitsschritte (A2390, B2967 P7, Marcel 03.12.).

Je Arbeitsschritt eine Zeile in daten/mitschrift.log (neben der Datenbank, rotierend: GROESSE, BEHALTEN Vorgänger) – Bündel,
Lauf, Wecken, Verteilen, Prüfung, Aufsicht-Runde. Stichwörter, kein „ich“, keine Sätze (B2953): „bündel   merge A2386 · ok“.
Schalter: Einstellungen › PC „Mitschrift fein“ (mitschrift_fein; aus = keine Zeile). Eine Zeile wirft nie einen Fehler nach außen.

Lesen: Leser (nur Dateien, keine Datenbank) – die Mitschrift und die Lauf-Logs daten/laeufe/L*.txt, die noch laufen (ohne
„# Ende:“). Das Fenster dazu öffnet das Symbol im Infobereich (tray, Menü „Mitschrift“) als eigenen Prozess:
pythonw -m amw.mitschrift
"""
import glob
import logging
import logging.handlers
import os
import re
import sys
import threading
import time

from . import db, einstellungen

DATEI = "mitschrift.log"
GROESSE = 1_000_000
BEHALTEN = 3
BREITE = 8                                               # Spalte des Bereichs: „bündel  “, „lauf    “ …
LAUF_FRISCH_S = 6 * 3600                                 # ein Lauf-Log ohne „# Ende:“, länger nicht geschrieben: liegen geblieben
log = logging.getLogger("amw.mitschrift")
log.propagate = False                                    # nicht ins Dienst-Protokoll
_schloss = threading.Lock()
_offen: dict = {"pfad": None}


class _Datei(logging.handlers.RotatingFileHandler):
    def handleError(self, record):                       # Datei gerade belegt (Windows, zweiter Prozess): Zeile fällt weg
        pass


def pfad():
    return os.path.join(os.path.dirname(db.db_pfad()), DATEI)


def an():
    try:
        return bool(einstellungen.wert("mitschrift_fein"))
    except (KeyError, ValueError):
        return False


def _handler():
    p = pfad()
    with _schloss:
        if _offen["pfad"] == p:
            return
        _schliessen()
        os.makedirs(os.path.dirname(p), exist_ok=True)
        h = _Datei(p, maxBytes=GROESSE, backupCount=BEHALTEN, encoding="utf-8", delay=True)
        h.setFormatter(logging.Formatter("%(asctime)s %(message)s", "%Y-%m-%d %H:%M:%S"))
        log.addHandler(h)
        log.setLevel(logging.INFO)
        _offen["pfad"] = p


def _schliessen():
    for h in list(log.handlers):
        log.removeHandler(h)
        h.close()
    _offen["pfad"] = None


def schliessen():
    with _schloss:
        _schliessen()


def zeile(bereich, *teile):
    """Eine Zeile „<bereich> teil · teil“ (leere Teile fallen weg). Rückgabe: der Text, None = nichts geschrieben."""
    try:
        if not an():
            return None
        text = f"{bereich:<{BREITE}} " + " · ".join(str(t) for t in teile if t not in (None, "", [], ()))
        _handler()
        log.info(text)
        return text
    except Exception:                                    # noqa: BLE001 – die Mitschrift hält nie einen Arbeitsschritt auf
        return None


def buendel_schritt(text, werte):
    """Zeilen zu einem Schritt der Bündel-Auslieferung (Auslieferung.schritt): der Schritt, dazu die Pakete und je Paket draußen."""
    aufgaben = " ".join(f"A{a}" for a in werte.get("aufgaben") or [] if a)
    aus = [" · ".join(x for x in (text, aufgaben if werte.get("schritt") == "zusammengesetzt" else "") if x)]
    for r in werte.get("raus") or []:
        if isinstance(r, dict) and r.get("id"):
            aus.append(f"A{r['id']} draußen · {r.get('grund') or '–'}")
    return aus


# --- Lesen (Fenster am Symbol) – nur Dateien --------------------------------------------------------------------------------
class Leser:
    """Neue ganze Zeilen aus der Mitschrift und den laufenden Lauf-Logs seit dem letzten Aufruf. ordner: der Daten-Ordner."""

    def __init__(self, ordner=None):
        self.ordner = ordner or os.path.dirname(db.db_pfad())
        self.stelle: dict = {}
        self.rest: dict = {}

    def dateien(self, jetzt=None):
        jetzt = jetzt or time.time()
        aus = [("mitschrift", os.path.join(self.ordner, DATEI))]
        for p in sorted(glob.glob(os.path.join(self.ordner, "laeufe", "L*.txt")), key=_nummer):
            try:
                if jetzt - os.path.getmtime(p) > LAUF_FRISCH_S or _beendet(p):
                    continue
            except OSError:
                continue
            aus.append((os.path.basename(p)[:-4], p))
        return aus

    def neue(self, jetzt=None):
        aus = []
        for quelle, p in self.dateien(jetzt):
            try:
                with open(p, "rb") as f:
                    groesse = os.fstat(f.fileno()).st_size
                    stelle = self.stelle.get(p, 0)
                    if groesse < stelle:                 # rotiert oder neu: von vorn
                        stelle, self.rest[p] = 0, b""
                    f.seek(stelle)
                    roh = self.rest.get(p, b"") + f.read()
                    self.stelle[p] = f.tell()
            except OSError:
                continue
            *ganz, self.rest[p] = roh.split(b"\n")
            aus += [(quelle, z.decode("utf-8", "replace").rstrip("\r")) for z in ganz if z.strip()]
        return aus


def _nummer(p):
    m = re.search(r"L(\d+)\.txt$", p)
    return int(m.group(1)) if m else 0


def _beendet(p):
    try:
        with open(p, "rb") as f:
            f.seek(max(0, os.fstat(f.fileno()).st_size - 400))
            return b"# Ende:" in f.read()
    except OSError:
        return True


def fenster():
    """Ein kleines Fenster (tkinter): neue Zeilen alle 2 s, die Quelle vorn. Nur Dateien."""
    import tkinter as tk
    le = Leser()
    w = tk.Tk()
    w.title("AMW · Mitschrift")
    w.geometry("900x420")
    t = tk.Text(w, wrap="none", font=("Consolas", 9))
    t.pack(fill="both", expand=True)

    def nachziehen():
        neu = le.neue()
        if neu:
            unten = t.yview()[1] >= 0.999
            t.insert("end", "".join(f"{q:<10} {z}\n" for q, z in neu))
            if int(t.index("end-1c").split(".")[0]) > 5000:
                t.delete("1.0", "1000.0")
            if unten:
                t.see("end")
        w.after(2000, nachziehen)
    nachziehen()
    w.mainloop()


if __name__ == "__main__":
    sys.exit(fenster())
