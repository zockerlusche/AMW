"""Feine Mitschrift der Arbeitsschritte (A2390, B2967 P7, Marcel 03.12.).

Je Arbeitsschritt eine Zeile in daten/mitschrift.log (neben der Datenbank, rotierend: GROESSE, BEHALTEN Vorgänger) – Bündel,
Lauf, Wecken, Verteilen, Prüfung, Aufsicht-Runde. Stichwörter, kein „ich“, keine Sätze (B2953): „bündel   merge A2386 · ok“.
Schalter: Einstellungen › PC „Mitschrift fein“ (mitschrift_fein; aus = keine Zeile). Eine Zeile wirft nie einen Fehler nach außen.

Mehrere Prozesse schreiben (Dienst, Befehlszeile, Bündel): je Zeile öffnen, anhängen, schließen – niemand hält die Datei offen. Das
Rotieren geschieht unter einer Sperre (mitschrift.log.lock, msvcrt), dazu jede Zeile; so rotiert nie zweimal zugleich, und keine
Zeile geht beim Umbenennen verloren (P1247). Liest gerade jemand (Windows verweigert dann das Umbenennen), rotiert die nächste Zeile.

Lesen: Leser (nur Dateien, keine Datenbank) – die Mitschrift und die Lauf-Logs daten/laeufe/L*.txt, die noch laufen (ohne
„# Ende:“). Das Fenster dazu öffnet das Symbol im Infobereich (tray, Menü „Mitschrift“) als eigenen Prozess:
pythonw -m amw.mitschrift
"""
import contextlib
import glob
import os
import re
import sys
import time

from . import db, einstellungen

DATEI = "mitschrift.log"
GROESSE = 1_000_000
BEHALTEN = 3
BREITE = 8                                               # Spalte des Bereichs: „bündel  “, „lauf    “ …
LAUF_FRISCH_S = 6 * 3600                                 # ein Lauf-Log ohne „# Ende:“, länger nicht geschrieben: liegen geblieben


def pfad():
    return os.path.join(os.path.dirname(db.db_pfad()), DATEI)


def an():
    try:
        return bool(einstellungen.wert("mitschrift_fein"))
    except (KeyError, ValueError):
        return False


@contextlib.contextmanager
def _sperre(p):
    """Sperre über Prozesse hinweg (Windows: msvcrt.locking, wartet bis etwa 10 s). Ohne Sperre geht es trotzdem weiter."""
    f = open(p + ".lock", "a+b")
    gesperrt = False
    try:
        try:
            import msvcrt
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_LOCK, 1)
            gesperrt = True
        except (ImportError, OSError):
            pass
        yield
    finally:
        if gesperrt:
            import msvcrt
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
        f.close()


def _rotieren(p):
    for i in range(BEHALTEN - 1, 0, -1):
        if os.path.exists(f"{p}.{i}"):
            os.replace(f"{p}.{i}", f"{p}.{i + 1}")
    os.replace(p, p + ".1")


def _schreiben(p, text):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with _sperre(p):
        try:
            if os.path.getsize(p) >= GROESSE:
                _rotieren(p)
        except OSError:                                  # noch keine Datei, oder gerade gelesen: die nächste Zeile rotiert
            pass
        with open(p, "a", encoding="utf-8", newline="\n") as f:
            f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {text}\n")


def schliessen():
    """Nichts offen zu halten (je Zeile geöffnet und geschlossen) – bleibt für Aufrufer und Tests."""


def zeile(bereich, *teile):
    """Eine Zeile „<bereich> teil · teil“ (leere Teile fallen weg). Rückgabe: der Text, None = nichts geschrieben."""
    try:
        if not an():
            return None
        text = f"{bereich:<{BREITE}} " + " · ".join(str(t) for t in teile if t not in (None, "", [], ()))
        _schreiben(pfad(), text)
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


def fenster(ordner=None, bild=None):
    """Ein kleines Fenster (tkinter): neue Zeilen alle 2 s, die Quelle vorn. Nur Dateien. bild: Pfad – nach dem ersten Füllen ein
    Bild des Fensters (PNG, für Prüfbitte und Hilfe), dann zu."""
    import tkinter as tk
    le = Leser(ordner)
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

    def aufnehmen(ziel):
        from PIL import ImageGrab                        # nur für Bilder (Prüfbitte, Hilfe) – kein Teil des Betriebs
        w.lift()
        w.update()
        x, y = w.winfo_rootx(), w.winfo_rooty()
        ImageGrab.grab(bbox=(x, y, x + w.winfo_width(), y + w.winfo_height())).save(ziel)
        w.destroy()
    nachziehen()
    if bild:
        w.attributes("-topmost", True)
        w.after(1500, aufnehmen, str(bild))
    w.mainloop()


if __name__ == "__main__":
    sys.exit(fenster())
