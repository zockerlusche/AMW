"""Ordnerregeln (Paket 2782, TH169, B2892): prüfbare Schutzregeln für Pfade – je Prüfung {"erlaubt": bool, "grund": str}.

- neu_anlegen(): nichts Neues direkt in F:\\ – kein Ordner und keine Datei unmittelbar unter einer Laufwerkswurzel.
- agent_ordner(): interaktive Agenten arbeiten unter dem Projektordner oder unter dem Work-Verzeichnis (F:\\amw-work).
- platz_ordner(): -p-Plätze liegen unter der Platz-Wurzel des Projekts (AMW: F:\\amw\\arbeitsplaetze\\platz<n>) und nur auf F:.

Pfade werden als Windows-Pfade gelesen (ntpath: „/“ wie „\\“, Groß/Klein egal, „..“ aufgelöst) – auch in Tests unter anderem System.
Nur Lesen: die Funktionen ändern nichts im Dateisystem.
"""
import ntpath

LAUFWERK_PLAETZE = "F:"


def _norm(pfad):
    p = ntpath.normcase(ntpath.normpath(str(pfad or "").strip()))
    return p.rstrip("\\") if len(p) > 3 else p


def _unter(pfad, wurzel):
    """Liegt pfad in wurzel (oder ist es wurzel)? Ganze Ordnernamen – „F:\\amw-workx“ liegt nicht unter „F:\\amw-work“."""
    p, w = _norm(pfad), _norm(wurzel)
    if not p or not w:
        return False
    return p == w or p.startswith(w if w.endswith("\\") else w + "\\")


def _ok():
    return {"erlaubt": True, "grund": ""}


def _nein(grund):
    return {"erlaubt": False, "grund": grund}


def neu_anlegen(pfad):
    """Darf hier etwas Neues entstehen? Nie direkt unter einer Laufwerkswurzel (B2892), und die Wurzel selbst ist nichts Neues."""
    p = _norm(pfad)
    if not p:
        return _nein("kein Pfad angegeben")
    laufwerk, rest = ntpath.splitdrive(p)
    teile = [t for t in rest.split("\\") if t]
    if len(teile) <= 1:
        return _nein(f"{pfad}: nichts Neues direkt in der Laufwerkswurzel {laufwerk.upper()}\\ – in einen Ordner darunter (z. B. den Temp-Pfad)")
    return _ok()


def agent_ordner(pfad, projektordner, work):
    """Arbeitsordner eines interaktiven Agenten: unter dem Projektordner oder dem Work-Verzeichnis, nie direkt in einer Laufwerkswurzel."""
    r = neu_anlegen(pfad)
    if not r["erlaubt"]:
        return r
    if any(w and _unter(pfad, w) for w in (projektordner, work)):
        return _ok()
    return _nein(f"{pfad}: ein Agent arbeitet unter dem Projektordner ({projektordner or '–'}) oder unter {work or 'dem Work-Verzeichnis'}")


def platz_ordner(pfad, platz_wurzel):
    """Ordner eines -p-Platzes: unter der Platz-Wurzel des Projekts und nur auf F:."""
    if not (platz_wurzel or "").strip():
        return _nein("keine Platz-Wurzel eingestellt – ein Platz liegt immer unter der Platz-Wurzel des Projekts")
    if ntpath.splitdrive(_norm(pfad))[0].upper() != LAUFWERK_PLAETZE:
        return _nein(f"{pfad}: Plätze liegen nur auf {LAUFWERK_PLAETZE}")
    r = neu_anlegen(pfad)
    if not r["erlaubt"]:
        return r
    if not _unter(pfad, platz_wurzel):
        return _nein(f"{pfad}: ein Platz liegt unter der Platz-Wurzel des Projekts ({platz_wurzel})")
    return _ok()
