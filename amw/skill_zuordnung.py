"""Zuordnung je Projekt: Tätigkeit/Paketart bzw. Rolle → genau ein Skill (A2871, TH195 Zuständigkeit).

Je Projekt wird festgelegt, welcher Skill für welchen Wert einer Kategorie gilt – Tätigkeit (darin die Paketart) oder Rolle. Je
Wert höchstens ein Skill; neu festlegen ersetzt. „Paketart“ ist seit A2967 (TH195 Fassung 10 Punkt 7/16) die inhaltliche Art der
Aufgabe (aufgabe.art, Liste empfehlung.ARTEN), abgelegt in der Skill-Kategorie Tätigkeit – dieselbe Bedeutung wie in
amw/skill_messung.py. Andere Werte nimmt die Tätigkeit nicht an; alte Werte hat Schema 45 entfernt (migration_45.sql).

Die Ebenen kommen aus der Skill-Sammlung (A2866): festlegen nimmt nur einen Skill, der zum Projekt passt – Ebene allgemein überall,
Ebene projektart nur, wenn die Projektart des Projekts (projekt.einstellungen „projektart“) in seinen Kategorien steht, Ebene projekt
nur für ein ihm zugeordnetes Projekt – und der den Wert in der Kategorie führt. Abgelegt wird die Zuordnung in projekt.einstellungen
unter „skill_zuordnung“ ({taetigkeit: {wert: skill_id}, rolle: {…}}); andere Einstellungen bleiben unberührt.

skill_fuer() und nachschlagen() schlagen nur nach und entscheiden nichts neu: genau der festgelegte Skill (aktuelle Fassung) oder None;
ohne Art (Aufgabe ohne aufgabe.art) gibt es keinen Skill und keinen Fehler.
"""
import json

from . import db, skill_sammlung as ss
from .empfehlung import ARTEN

KATEGORIEN = ("taetigkeit", "rolle")
SCHLUESSEL = "skill_zuordnung"
SEIT = "skill_zuordnung_seit"                # A3094: {kategorie: {wert: Zeit der Zuordnung}} – Einführung für die Messung (E5)


def _einstellungen(con, projekt):
    r = con.execute("SELECT einstellungen FROM projekt WHERE id = ?", (int(projekt),)).fetchone()
    if not r:
        raise LookupError(f"Zuordnung: Projekt {projekt} gibt es nicht")
    return json.loads(r[0] or "{}")


def _aus(e):
    roh = e.get(SCHLUESSEL) or {}
    return {k: {str(w): int(s) for w, s in (roh.get(k) or {}).items()} for k in KATEGORIEN}


def zuordnung(con, projekt):
    """Die Zuordnung eines Projekts: {taetigkeit: {wert: skill_id}, rolle: {wert: skill_id}}. LookupError ohne Projekt."""
    return _aus(_einstellungen(con, projekt))


def _kategorie(kategorie, wert):
    if kategorie not in KATEGORIEN:
        raise ValueError(f"Zuordnung: Kategorie ist {' oder '.join(KATEGORIEN)}")
    if not isinstance(wert, str) or not wert.strip():
        raise ValueError("Zuordnung: Wert fehlt")
    if kategorie == "taetigkeit" and wert.strip() not in ARTEN:
        raise ValueError(f"Zuordnung: Paketart ist {' | '.join(ARTEN)} (Art der Aufgabe)")
    return wert.strip()


def _passt(con, projekt, e, s):
    """ValueError, wenn der Skill nach seiner Ebene nicht zum Projekt passt."""
    if s["ebene"] == "projektart":
        art = (e.get("projektart") or "").strip()
        if not art or art not in s["kategorien"]["projektart"]:
            raise ValueError(f"Zuordnung: {s['name']} gilt nur für Projektart {', '.join(s['kategorien']['projektart'])}"
                             f" – das Projekt hat {art or 'keine'}")
    elif s["ebene"] == "projekt" and int(projekt) not in s["projekte"]:
        raise ValueError(f"Zuordnung: {s['name']} ist einem anderen Projekt zugeordnet")


def festlegen(con, projekt, kategorie, wert, skill):
    """Legt für das Projekt fest, welcher Skill (Name oder id) für den Wert der Kategorie gilt; skill=None hebt die Zuordnung auf.
    ValueError, wenn der Skill nicht passt; LookupError, wenn es Projekt oder Skill nicht gibt."""
    wert = _kategorie(kategorie, wert)
    with db.schreiben(con):
        e = _einstellungen(con, projekt)
        z = _aus(e)
        if skill is None:
            z[kategorie].pop(wert, None)
        else:
            s = ss.lesen(con, skill)
            if not s:
                raise LookupError(f"Zuordnung: Skill {skill} gibt es nicht")
            if wert not in s["kategorien"][kategorie]:
                raise ValueError(f"Zuordnung: {s['name']} führt {wert} nicht in der Kategorie {kategorie}")
            _passt(con, projekt, e, s)
            z[kategorie][wert] = s["id"]
        e[SCHLUESSEL] = z
        seit_ = {k: dict(v) for k, v in (e.get(SEIT) or {}).items()}
        if skill is None:
            seit_.get(kategorie, {}).pop(wert, None)
        else:
            seit_.setdefault(kategorie, {})[wert] = db.jetzt()
        e[SEIT] = seit_
        con.execute("UPDATE projekt SET einstellungen = ?, geaendert_utc = ? WHERE id = ?",
                    (json.dumps(e, ensure_ascii=False), db.jetzt(), int(projekt)))


def seit(con, projekt, kategorie, wert):
    """Zeit (UTC) der Zuordnung des Werts zum festgelegten Skill – None ohne Zuordnung oder ohne gespeicherte Zeit."""
    wert = _kategorie(kategorie, wert)
    if wert not in zuordnung(con, projekt)[kategorie]:
        return None
    return ((_einstellungen(con, projekt).get(SEIT) or {}).get(kategorie) or {}).get(wert)


def nachschlagen(con, projekt, kategorie, wert):
    """Der für den Wert der Kategorie festgelegte Skill des Projekts (dict wie skill_sammlung.lesen) oder None. Entscheidet nichts."""
    wert = _kategorie(kategorie, wert)
    sid = zuordnung(con, projekt)[kategorie].get(wert)
    return ss.lesen(con, sid) if sid is not None else None


def skill_fuer(con, projekt, art):
    """Der Skill des Projekts für die Art der Aufgabe (aufgabe.art, Kategorie Tätigkeit) – genau einer oder None; ohne Art None.
    ValueError bei einem Wert, der keine Art ist."""
    if art is None or not str(art).strip():
        return None
    return nachschlagen(con, projekt, "taetigkeit", art)


def skill_fuer_aufgabe(con, projekt, aufgabe_id):
    """Der Skill für eine Aufgabe nach ihrer Art (aufgabe.art) – für die Übergabe an den Auftrag (Headless A2873, Fenster A2874)."""
    r = con.execute("SELECT art FROM aufgabe WHERE id = ?", (int(aufgabe_id),)).fetchone()
    return skill_fuer(con, projekt, r[0] if r else None)
