"""Messung nach E5 (A2876): Vorher/Nachher je Paketart und Skill – nur aus vorhandenen Daten, ohne Extra-Läufe.

Liest nur, schreibt nichts und startet nichts. Quellen:
- Pakete des Projekts (p- und Fenster-Pakete, A3094) mit mindestens einer Paket-Entscheidung (wie die Eignungstabelle): Paketart = Art der Aufgabe
  (aufgabe.art, empfehlung.ARTEN – seit A2967 wie die Skill-Zuordnung; ohne Art zählt das Paket nicht),
  Start = begonnen_utc (sonst angelegt_utc) der Aufgabe, Kosten und Dauer aus den Kosten-Ereignissen (eignung._kosten).
- Nacharbeit: rot = Entscheidungen mit Prüfung C rot (E5/E6 oder Code C/rot), Nachträge = Aufgaben „Nachtrag A<nr>: …“
  (kern.aufgabe_nachtrag).
- Skills aus der Skill-Sammlung (skill_sammlung): Paketarten aus der Kategorie Tätigkeit/Paketart – nennt ein Skill keine
  Paketart, gilt er für alle vorhandenen. Ebene projekt gilt nur in zugeordneten Projekten. Einführung je Paketart = Zeit der Zuordnung
  des Skills zur Paketart (skill_zuordnung.festlegen, A3094); ohne gespeicherte Zuordnung wie früher die Anlage des Skills bzw.
  bei einer Zuordnung zum Projekt die spätere der beiden Zeiten. Gehört die Paketart einem anderen Skill, zählt sie nicht.

auswertung() gibt je Skill und Paketart die Pakete vor und ab der Einführung: Anzahl, Median Kosten, Anteil rot, Anteil mit
Nachtrag, Median Dauer (ohne Pakete: n 0, sonst None).
"""
import re

from . import eignung, skill_sammlung, skill_zuordnung
from .empfehlung import ARTEN

_NACHTRAG = re.compile(r"^Nachtrag A(\d+):")


def _rot(entscheidungen):
    return sum(1 for z, c in entscheidungen if z in ("E5", "E6") or c == "C/rot")


def _nachtraege(con, pid):
    aus = {}
    for (t,) in con.execute("SELECT titel FROM aufgabe WHERE projekt_id = ? AND titel LIKE 'Nachtrag A%'", (pid,)):
        m = _NACHTRAG.match(t or "")
        if m:
            aus[int(m.group(1))] = aus.get(int(m.group(1)), 0) + 1
    return aus


def paket_zeilen(con, pid):
    """[{"aufgabe", "paketart", "start_utc", "usd", "dauer_s", "rot", "nachtraege"}] je p-Paket mit Entscheidung, nach Nummer."""
    nach = _nachtraege(con, pid)
    aus = []
    for r in con.execute("SELECT a.id, a.angelegt_utc, a.begonnen_utc, a.art FROM aufgabe a JOIN paket k ON k.aufgabe_id = a.id"
                         " WHERE a.projekt_id = ? AND a.art IS NOT NULL ORDER BY a.id", (pid,)).fetchall():
        e = eignung._entscheidungen(con, r["id"])
        if not e:
            continue
        usd, dauer = eignung._kosten(con, r["id"])
        aus.append({"aufgabe": r["id"], "paketart": r["art"], "start_utc": r["begonnen_utc"] or r["angelegt_utc"],
                    "usd": usd, "dauer_s": dauer, "rot": _rot(e), "nachtraege": nach.get(r["id"], 0)})
    return aus


def _einfuehrung(con, pid, s):
    """Einführung des Skills im Projekt – None, wenn er dort nicht gilt."""
    zu = con.execute("SELECT angelegt_utc FROM skill_projekt WHERE skill_id = ? AND projekt_id = ?", (s["id"], pid)).fetchone()
    if s["ebene"] == "projekt" and not zu:
        return None
    beginn = con.execute("SELECT angelegt_utc FROM skill WHERE id = ?", (s["id"],)).fetchone()[0]
    return max(beginn, zu[0]) if zu else beginn


def _einfuehrung_art(con, pid, s, art, grund):
    """Einführung des Skills für die Paketart: Zeit der Zuordnung; None, wenn die Art einem anderen Skill gehört; sonst `grund`."""
    sid = skill_zuordnung.zuordnung(con, pid)["taetigkeit"].get(art)
    if sid is None:
        return grund
    if sid != s["id"]:
        return None
    return skill_zuordnung.seit(con, pid, "taetigkeit", art) or grund


def _anteil(zs, feld):
    return round(sum(1 for z in zs if z[feld]) / len(zs), 2) if zs else None


def _werte(zs):
    return {"n": len(zs), "kosten_median": eignung._median(z["usd"] for z in zs), "rot_anteil": _anteil(zs, "rot"),
            "nachtrag_anteil": _anteil(zs, "nachtraege"), "dauer_median_s": eignung._median(z["dauer_s"] for z in zs)}


def _reihe(art):
    return (ARTEN.index(art) if art in ARTEN else len(ARTEN), art)


def auswertung(con, pid, zeilen=None):
    """[{"skill", "paketart", "einfuehrung_utc", "vorher": {…}, "nachher": {…}}] nach Skill-Name und Paketart."""
    zeilen = paket_zeilen(con, pid) if zeilen is None else zeilen
    vorhanden = sorted({z["paketart"] for z in zeilen}, key=_reihe)
    aus = []
    for s in skill_sammlung.liste(con):
        grund = _einfuehrung(con, pid, s)
        if grund is None:
            continue
        arten = [t for t in s["kategorien"]["taetigkeit"] if t in ARTEN] or vorhanden
        for art in sorted(set(arten), key=_reihe):
            ein = _einfuehrung_art(con, pid, s, art, grund)
            if ein is None:
                continue
            zs = [z for z in zeilen if z["paketart"] == art and z["start_utc"]]
            aus.append({"skill": s["name"], "paketart": art, "einfuehrung_utc": ein,
                        "vorher": _werte([z for z in zs if z["start_utc"] < ein]),
                        "nachher": _werte([z for z in zs if z["start_utc"] >= ein])})
    return aus
