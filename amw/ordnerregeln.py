"""Ordnerregeln (Paket 2782, TH169, B2892): prüfbare Schutzregeln für Pfade – je Prüfung {"erlaubt": bool, "grund": str}.

- neu_anlegen(): nichts Neues direkt in F:\\ – kein Ordner und keine Datei unmittelbar unter einer Laufwerkswurzel.
- agent_ordner(): interaktive Agenten arbeiten unter dem Projektordner oder unter dem Work-Verzeichnis (F:\\amw-work).
- platz_ordner(): -p-Plätze liegen unter der Platz-Wurzel des Projekts (AMW: F:\\amw\\arbeitsplaetze\\platz<n>) und nur auf F:.

A2827 (TH169, im selben Modul ergänzt):
- agent_hook(): der Agentenordner hat den AMW-Hook, der auf den AMW-Ordner zeigt (A1881; steuerung.amw_hooks).
- pruefen(con): alle Regeln mit den Pfaden aus den Einstellungen der AMW – je Regel ok oder je Verstoß {regel, ok, pfad, grund}:
  projektordner (kern.projekt_ordner, sonst pfad_repo, da), wurzel (neben den Projektordnern nur bekannte Einträge: Projekt-,
  Arbeits- und Platzordner; versteckte und System-Einträge zählen nicht), agentenordner (agent_ordner), agentenhook (agent_hook),
  plaetze (platz_ordner je Platz). Liest das Dateisystem und die Datenbank, ändert nichts.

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
    if any(w and len(_norm(w)) > 3 and _norm(pfad) == _norm(w) for w in (projektordner, work)):
        return _ok()                                   # A2827: der Projekt- bzw. Work-Ordner selbst ist da, nichts Neues (F:\amw)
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


# --- A2827: aus den Einstellungen der AMW ------------------------------------------------------------------------

REGELN = ("projektordner", "wurzel", "agentenordner", "agentenhook", "plaetze")
SYSTEM = ("$recycle.bin", "system volume information", "recovery", "config.msi", "msocache")


def agent_hook(ordner):
    """Meldet sich eine Sitzung in diesem Agentenordner bei der AMW an? Erlaubt nur, wenn ein SessionStart-Hook auf die amw-hook.py
    des AMW-Ordners zeigt – ein Hook aus einem Entwicklungsbaum zählt nicht."""
    from . import einrichtung, steuerung
    if steuerung.amw_hook_da(ordner):
        return _ok()
    if steuerung.amw_hooks(ordner):
        return _nein(f"der AMW-Hook in {ordner} zeigt nicht auf den AMW-Ordner {einrichtung.WURZEL}")
    return _nein(f"in {ordner} fehlt der AMW-Hook")


def projekte(con):
    """[{"id", "name", "ordner", "arbeit", "platz_wurzel", "plaetze"}] – Projektordner aus der Einstellung „ordner“
    (amw projekt ordner), sonst pfad_repo; Work-Verzeichnis: Platz-Wurzel, sonst pfad_arbeit."""
    import json
    aus = []
    for r in con.execute("SELECT id, name, pfad_repo, pfad_arbeit, einstellungen FROM projekt ORDER BY id"):
        try:
            e = json.loads(r["einstellungen"] or "{}")
        except ValueError:
            e = {}
        aus.append({"id": r["id"], "name": r["name"], "ordner": str(e.get("ordner") or r["pfad_repo"] or "").strip() or None,
                    "arbeit": (r["pfad_arbeit"] or "").strip() or None, "platz_wurzel": str(e.get("platz_wurzel") or "").strip() or None,
                    "plaetze": int(e.get("plaetze") or 0)})
    return aus


def work(p):
    """Das Work-Verzeichnis eines Projekts (AMW: F:\\amw-work) – Platz-Wurzel, sonst Arbeitsordner."""
    return p["platz_wurzel"] or p["arbeit"]


def _versteckt(wurzel, name):
    import os
    if name.startswith((".", "$")) or name.casefold() in SYSTEM:
        return True
    try:
        attr = os.stat(os.path.join(wurzel, name)).st_file_attributes        # Windows: versteckt (2) oder System (4)
    except (OSError, AttributeError):
        return False
    return bool(attr & 0x6)


def pruefen(con):
    import os
    from . import platz
    aus = []
    ps = projekte(con)

    def ergebnis(regel, verstoesse, gut):
        if verstoesse:
            aus.extend({"regel": regel, "ok": False, "pfad": pfad, "grund": grund} for pfad, grund in verstoesse)
        else:
            aus.append({"regel": regel, "ok": True, "pfad": None, "grund": gut})

    ergebnis("projektordner", [(p["ordner"], f"Projektordner von {p['name']} gibt es nicht") for p in ps if p["ordner"] and not os.path.isdir(p["ordner"])],
             "alle Projektordner sind da")

    bekannt = {_norm(x) for p in ps for x in (p["ordner"], p["arbeit"], p["platz_wurzel"]) if x}
    wurzeln = {_norm(ntpath.dirname(_norm(p["ordner"]))): os.path.dirname(os.path.abspath(p["ordner"])) for p in ps if p["ordner"]}
    neu = []
    for w in sorted(wurzeln.values()):
        try:
            namen = sorted(os.listdir(w))
        except OSError:
            continue
        neu += [(os.path.join(w, n), f"neu in {w} – kein Projekt-, Arbeits- oder Platzordner der AMW")
                for n in namen if _norm(os.path.join(w, n)) not in bekannt and not _versteckt(w, n)]
    ergebnis("wurzel", neu, "neben den Projektordnern liegt nur, was die AMW kennt")

    je = {p["id"]: p for p in ps}
    ort, hook = [], []
    for a in con.execute("SELECT projekt_id, kennung, ordner FROM agent WHERE entfernt_utc IS NULL AND coalesce(arbeitsweise, 'terminal') = 'terminal'"
                         " AND coalesce(ordner, '') != '' ORDER BY projekt_id, kennung"):
        p = je.get(a["projekt_id"]) or {"ordner": None, "arbeit": None, "platz_wurzel": None}
        r = agent_ordner(a["ordner"], p["ordner"], work(p))
        if not r["erlaubt"]:
            ort.append((a["ordner"], f"{a['kennung']}: {r['grund']}"))
        if os.path.isdir(a["ordner"]):
            h = agent_hook(a["ordner"])
            if not h["erlaubt"]:
                hook.append((a["ordner"], f"{a['kennung']}: {h['grund']}"))
    ergebnis("agentenordner", ort, "alle Agentenordner liegen unter ihrem Projektordner oder dem Work-Verzeichnis")
    ergebnis("agentenhook", hook, "alle Agentenordner haben den AMW-Hook")

    plaetze = []
    for p in ps:
        if p["plaetze"] <= 0:
            continue
        if not p["platz_wurzel"]:
            plaetze.append((None, f"{p['name']}: {p['plaetze']} Plätze, aber keine Platz-Wurzel"))
            continue
        for i in range(1, min(p["plaetze"], platz.MAX_PLAETZE) + 1):
            klon = ntpath.join(p["platz_wurzel"], f"platz{i}")
            r = platz_ordner(klon, p["platz_wurzel"])
            if not r["erlaubt"]:
                plaetze.append((klon, f"{p['name']}: {r['grund']}"))
    ergebnis("plaetze", plaetze, "die Plätze liegen unter ihrer Platz-Wurzel auf F:")
    return aus
