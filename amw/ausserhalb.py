"""A2848 (Marcel 12.12. 06:20/06:25, TL #46595, PRIO): Was liegt außerhalb von Projekt- und Arbeitsordner? Im Projektordner wird das
Projekt erstellt, im Arbeitsordner darunter liegt alles Temporäre und dort wird gelöscht – sonst nirgends. NOCH NICHTS ENTFERNEN:
diese Liste liest nur.

liste(con) sammelt je Projekt
- Worktrees aller Projekt-Repos (git worktree list im Projektordner und im Live-Ordner pfad_repo), die weder unter dem Projekt- noch
  unter dem Arbeitsordner des Projekts liegen,
- Ordner in den Laufwerkswurzeln aus ordnerregeln.pruefen(con), Regel „wurzel“ (A2827 – nicht neu gesucht),
- den alten Temp-Ort <Work>/<projekt>/temp (vor A2847; heute <Arbeitsordner>/temp) – die Aufräumrunde sieht ihn nicht mehr.
Je Eintrag: Pfad, Projekt, Paket (aus dem Ordnernamen bzw. Zweig) mit Status, Größe und ob er nach den Regeln von
work_aufraeumen (lage, in_gebrauch, Live-Ordner, NIE) „sicher wegräumbar“ wäre – mit Grund.

bericht(con, pid, von) legt die Liste als Dokument (Art bericht) ab und meldet sie dem Lead. Sonst ändert nichts im Dateisystem.
"""
import os

from . import db, kern, ordnerregeln
from . import work_aufraeumen as wa

ARTEN = {"worktree": "Worktree", "wurzel": "Ordner in der Laufwerkswurzel", "temp": "alter Temp-Ort"}


def _repos(p, con):
    """Die Repos eines Projekts: Projektordner und Live-Ordner (pfad_repo), ohne Doppel, nur vorhandene."""
    r = con.execute("SELECT pfad_repo FROM projekt WHERE id = ?", (p["id"],)).fetchone()
    aus, gesehen = [], set()
    for x in (p["ordner"], r[0] if r else None):
        if x and os.path.isdir(x) and ordnerregeln._norm(x) not in gesehen:
            gesehen.add(ordnerregeln._norm(x))
            aus.append(x)
    return aus


def worktrees(repo):
    """[(pfad, zweig)] aus git worktree list – ohne den Haupteintrag (das Repo selbst) und ohne Einträge, deren Ordner fehlt."""
    liste = wa._aus(repo, "worktree", "list", "--porcelain")
    if liste is None:
        return []
    aus, x, erster = [], None, True
    for zeile in liste.splitlines() + [""]:
        if zeile.startswith("worktree "):
            x = [os.path.normpath(zeile[len("worktree "):]), None]
        elif zeile.startswith("branch ") and x:
            x[1] = zeile[len("branch "):].removeprefix("refs/heads/")
        elif not zeile and x:
            if not erster and os.path.isdir(x[0]):
                aus.append(tuple(x))
            erster, x = False, None
    return aus


def _ausserhalb(pfad, p):
    return not any(w and ordnerregeln._unter(pfad, w) for w in (p["ordner"], ordnerregeln.work(p)))


def alter_temp(con, p):
    """Der alte Temp-Ort <Work>/<projekt-kurzname>/temp (laufdienst vor A2847) – None, wenn er nicht da ist oder der heutige ist."""
    from . import laufdienst
    alt = os.path.join(laufdienst.work_ordner(), db.kurzname(p["name"] or "", f"projekt-{p['id']}"), laufdienst.TEMP_ORDNER)
    if not os.path.isdir(alt) or ordnerregeln._norm(alt) == ordnerregeln._norm(laufdienst.temp_wurzel(con, p["id"])):
        return None
    return alt


def bewerten(con, pfad, art, pid=None, zweig=None):
    """Ein Eintrag mit Paket, Status, Größe und „sicher wegräumbar“ nach den Regeln von work_aufraeumen – liest nur.
    {"pfad", "art", "projekt_id", "zweig", "paket", "status", "bytes", "sicher", "grund"}."""
    x = {"pfad": pfad, "art": art, "projekt_id": pid, "zweig": zweig, "paket": None, "status": None, "bytes": None,
         "sicher": False, "grund": None}
    l = wa.lage(pfad)
    x["zweig"] = l.get("zweig") or zweig
    x["paket"] = wa.paket(os.path.basename(pfad), x["zweig"])
    if x["paket"] is not None:
        r = con.execute("SELECT status, projekt_id FROM aufgabe WHERE id = ?", (x["paket"],)).fetchone()
        if r:
            x["status"] = r[0]
            x["projekt_id"] = x["projekt_id"] or r[1]
    if x["projekt_id"] is None and l.get("haupt"):              # Ordner in der Wurzel, der ein Worktree eines Projekt-Repos ist
        h = ordnerregeln._norm(l["haupt"])
        x["projekt_id"] = next((p["id"] for p in ordnerregeln.projekte(con) for rp in _repos(p, con)
                                if ordnerregeln._norm(rp) == h), None)
    x["bytes"], mit_git = wa._messen(pfad)
    x["sicher"], x["grund"] = _sicher(con, pfad, art, x, l, mit_git)
    return x


def _sicher(con, pfad, art, x, l, mit_git):
    p = wa._norm(pfad)
    schutz = wa._geschuetzt(con)
    if os.path.basename(pfad).lower() in wa.NIE:
        return False, "Ordner der AMW (Bündel, Nachtlauf, Archiv)"
    if any(s and (wa._in(p, s) or wa._in(s, p)) and "Live-Ordner" in g for s, g in schutz.items()):
        return False, "Live-Ordner eines Projekts (oder enthält ihn)"
    if any(ordnerregeln._unter(q["ordner"], pfad) for q in ordnerregeln.projekte(con) if q["ordner"]):
        return False, "enthält einen Projektordner"
    if l["art"] == "klon":
        return False, "eigener Klon (.git-Ordner) – nicht angefasst"
    gebrauch = next((g for s, g in schutz.items() if s and wa._in(s, p)), None) or wa.in_gebrauch(con, pfad, x["zweig"])
    if gebrauch:
        return False, gebrauch
    if l["art"] == "worktree":
        if not l["haupt"]:
            return False, "git antwortet nicht"
        if not l["sauber"]:
            return False, "ungesicherte Änderungen (git status nicht leer)"
        if not l["gesichert"]:
            return False, "Commit nur in diesem Ordner (in keinem Zweig)"
    elif mit_git:
        return False, "enthält git-Ordner oder Worktrees"
    if art == "temp" and l["art"] == "ordner":
        return True, "alter Temp-Ort – kein Lauf darin in den letzten 24 h, kein Agent, kein git"
    if x["paket"] is None or x["status"] is None:
        return False, "kein Paket zugeordnet"
    if x["status"] not in wa.SCHLUSS:
        return False, f"Paket A{x['paket']} noch offen ({x['status']})"
    if l["art"] == "worktree":
        return True, f"Paket A{x['paket']} {x['status']} – Worktree sauber, Stand im Zweig gesichert"
    return True, f"Paket A{x['paket']} {x['status']} – Ordner ohne git"


def liste(con):
    """Alles außerhalb von Projekt- und Arbeitsordner: [Eintrag aus bewerten] – je Pfad einmal (ein Worktree in der Wurzel als
    Worktree). Nur lesen."""
    ps = ordnerregeln.projekte(con)
    aus, gesehen = [], set()

    def dazu(pfad, art, pid=None, zweig=None):
        k = ordnerregeln._norm(pfad)
        if k not in gesehen:
            gesehen.add(k)
            aus.append(bewerten(con, pfad, art, pid, zweig))

    for p in ps:
        for repo in _repos(p, con):
            for pfad, zweig in worktrees(repo):
                if _ausserhalb(pfad, p):
                    dazu(pfad, "worktree", p["id"], zweig)
    for v in ordnerregeln.pruefen(con):
        if v["regel"] == "wurzel" and not v["ok"] and v["pfad"] and os.path.isdir(v["pfad"]):
            dazu(v["pfad"], "wurzel")
    for p in ps:
        alt = alter_temp(con, p)
        if alt:
            dazu(alt, "temp", p["id"])
    return aus


def _gb(b):
    return "?" if b is None else f"{b / 2 ** 30:.2f}".replace(".", ",")


def markdown(con, eintraege):
    """Die Liste je Projekt als Markdown."""
    namen = {p["id"]: p for p in ordnerregeln.projekte(con)}
    sicher = [x for x in eintraege if x["sicher"]]
    zeilen = ["# Außerhalb von Projekt- und Arbeitsordner (A2848)", "",
              "Nur gelesen – nichts entfernt. Projektordner: hier wird das Projekt erstellt; Arbeitsordner: alles Temporäre, nur dort"
              " wird gelöscht.", "",
              f"- Einträge: {len(eintraege)}, {_gb(sum(x['bytes'] or 0 for x in eintraege))} GB",
              f"- sicher wegräumbar: {len(sicher)}, {_gb(sum(x['bytes'] or 0 for x in sicher))} GB"]
    reihe = sorted({x["projekt_id"] for x in eintraege}, key=lambda i: (i is None, i or 0))
    for pid in reihe:
        p = namen.get(pid)
        kopf = (f"## {p['name']} – Projektordner {p['ordner'] or '–'}, Arbeitsordner {ordnerregeln.work(p) or '–'}" if p
                else "## ohne Projekt")
        zeilen += ["", kopf, "", "| Pfad | Art | Paket | Größe (GB) | sicher wegräumbar | Grund |", "|---|---|---|---|---|---|"]
        for x in sorted((x for x in eintraege if x["projekt_id"] == pid), key=lambda x: -(x["bytes"] or 0)):
            paket = f"A{x['paket']} ({x['status'] or 'unbekannt'})" if x["paket"] is not None else "–"
            zeilen.append(f"| {x['pfad']} | {ARTEN[x['art']]}{' · ' + x['zweig'] if x['zweig'] else ''} | {paket} | {_gb(x['bytes'])}"
                          f" | {'ja' if x['sicher'] else 'nein'} | {x['grund']} |")
    if not eintraege:
        zeilen += ["", "Nichts außerhalb von Projekt- und Arbeitsordner."]
    return "\n".join(zeilen) + "\n"


def bericht(con, pid, von="AMW", eintraege=None):
    """Liste als Dokument (Art bericht) im Projekt `pid` und Meldung an dessen Lead. Rückgabe (Dokument-Nr., Nachricht-Nr. oder None,
    Einträge)."""
    from . import dokumente
    eintraege = liste(con) if eintraege is None else eintraege
    text = markdown(con, eintraege)
    did = dokumente.ablegen_inhalt(con, pid, von, text.encode("utf-8"), "ausserhalb.md",
                                   titel="Außerhalb von Projekt- und Arbeitsordner (A2848)", art="bericht")
    sicher = [x for x in eintraege if x["sicher"]]
    lead, nid = kern.lead(con, pid), None
    if lead:
        kurz = (f"Außerhalb von Projekt- und Arbeitsordner: {len(eintraege)} Einträge, {len(sicher)} sicher wegräumbar"
                f" ({_gb(sum(x['bytes'] or 0 for x in sicher))} GB) – Liste D{did}")
        with db.schreiben(con):
            nid, _ = kern._posten(con, pid, "AMW", lead, "meldung", kurz,
                                  f"{kurz}. Nichts entfernt. Ansehen: amw dokument zeigen {did} · neu: amw rechner ausserhalb",
                                  bezug=f"D{did}")
    return did, nid, eintraege
