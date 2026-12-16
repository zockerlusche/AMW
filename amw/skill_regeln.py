"""Regel-Skills aus den Richtlinien zusammenstellen (A2884, TH195 Fassung 9, Punkt 5 und R1).

Die Regel-Skills entstehen nur aus den durchgesehenen Richtlinien (A2879) der Datenbank (richtlinien_db, A2867) und aus der
geltenden Fassung des Stil-Themas (thema.stil = 1, wie stil.py) und liegen in der Skill-Sammlung (skill_sammlung, A2866) mit Art
regel. Der Wortlaut geht unverändert hinein. Ändert sich eine Quelle, bekommt der Skill eine neue Fassung; ist alles gleich, wird
nichts geschrieben. richtlinien_db.runde ruft zusammenstellen() für jedes Projekt auf.

Die Zuordnung Skill → Quelle steht nur hier (ZUORDNUNG; Lead + TL 16.12., D4348/B3092, #50805). Projekt-Skills heißen
„<Name> (<Projektname>)“ – der Name ist in der Skill-Sammlung eindeutig (#51041); Headless gilt allgemein und heißt ohne Zusatz.
"""
import re
from typing import Any

from . import db, richtlinien_db as rl, skill_sammlung as ss

ART = "regel"
EREIGNIS_FEHLER = "skill_regeln_fehler"   # plan_ereignis.art: Regel-Skills eines Projekts ließen sich nicht zusammenstellen (runde)
STIL_ABSCHNITT = "regeln für jede seite"

# Die eine Quelle der Zuordnung: je Skill Name, wofür, Ebene und Quelle (kr/auftrag mit Kennungen oder stil mit Regelnummern).
ZUORDNUNG = (
    {"name": "Grundregeln", "ebene": "projekt", "quelle": "kr", "ohne": ("KR20", "KR25"),
     "wofuer": "Die Projektregeln (KR) außer KR20 und KR25 im Wortlaut."},
    {"name": "Lead", "ebene": "projekt", "quelle": "kr", "nur": ("KR20",),
     "wofuer": "Die Regel zur Lead-Runde (KR20) im Wortlaut."},
    {"name": "Chat-TL", "ebene": "projekt", "quelle": "kr", "nur": ("KR25",),
     "wofuer": "Die Regel zum Rhythmus für einen Lead, der als Chat arbeitet (KR25), im Wortlaut."},
    {"name": "Oberfläche", "ebene": "projekt", "quelle": "stil", "regeln": tuple(range(1, 11)),
     "wofuer": "Regel 1 bis 10 aus „Regeln für jede Seite“ im Stil-Thema des Projekts im Wortlaut."},
    {"name": "Headless", "ebene": "allgemein", "quelle": "auftrag", "nur": ("AP1", "AP2"),
     "wofuer": "Die festen Regelsätze des Headless-Auftrags (AP1 und AP2) im Wortlaut."},
)


# --- Quellen ----------------------------------------------------------------------------------------------------------------

def _richtlinien(con, pid, z):
    """(inhalt, quelle, stand) aus den Richtlinien – None, wenn keine der zugeordneten Richtlinien da ist."""
    if z["quelle"] == "kr":
        rs = [r for r in rl.liste(con, pid, art=rl.KR) if r["projekt_id"] == pid]
    else:
        rs = rl.liste(con, art=rl.AUFTRAG)
    if "nur" in z:
        rs = sorted((r for r in rs if r["kennung"] in z["nur"]), key=lambda r: z["nur"].index(r["kennung"]))
    else:
        rs = [r for r in rs if r["kennung"] not in z.get("ohne", ())]
    if not rs:
        return None
    inhalt = "\n\n".join(f"{r['kennung']}: {r['text']}" for r in rs) + "\n"
    stand = " · ".join(f"{r['kennung']} Fassung {r['fassung']}" for r in rs)
    return inhalt, f"Richtlinien ({', '.join(r['kennung'] for r in rs)})", stand


_NUMMER = re.compile(r"^\s*(?:[-*]\s*)?(?:\*\*)?(?:Regel\s+)?(\d+)[.):]")


def _ueberschrift(zeile):
    s = zeile.strip()
    return s.startswith("#") or (len(s) > 3 and s == s.upper() and any(c.isalpha() for c in s) and not _NUMMER.match(s))


def stil_regeln(text, nummern):
    """Die Regeln mit den genannten Nummern aus dem Abschnitt „Regeln für jede Seite“ – je Regel ihr Wortlaut (auch über mehrere
    Zeilen), in der Reihenfolge des Themas. Leer, wenn es den Abschnitt nicht gibt."""
    regeln, im_abschnitt, aktuell = [], False, None
    for zeile in (text or "").splitlines():
        if STIL_ABSCHNITT in zeile.lower() and not _NUMMER.match(zeile):
            im_abschnitt, aktuell = True, None
            continue
        if not im_abschnitt:
            continue
        if _ueberschrift(zeile):
            break
        m = _NUMMER.match(zeile)
        if m:
            aktuell = [int(m.group(1)), zeile.rstrip()]
            regeln.append(aktuell)
        elif aktuell is not None and zeile.strip():
            aktuell[1] += "\n" + zeile.rstrip()
        elif not zeile.strip():
            aktuell = None
    return [t for n, t in regeln if n in nummern]


def _stil(con, pid, z):
    from . import stil, themen
    t, text = stil.stil_thema(con, pid)
    if not t or not text:
        return None
    regeln = stil_regeln(text, z["regeln"])
    if not regeln:
        return None
    s = themen.status(con, t)
    nr = s.get("freigegeben") or s.get("aktuell") or s.get("fassung")
    return "\n".join(regeln) + "\n", f"TH{t['id']} ({t['name']})", f"Fassung {nr}" if nr else None


def _quelle(con, pid, z):
    return _stil(con, pid, z) if z["quelle"] == "stil" else _richtlinien(con, pid, z)


# --- Zusammenstellen --------------------------------------------------------------------------------------------------------

def name(z, projektname):
    return f"{z['name']} ({projektname})" if z["ebene"] == "projekt" else z["name"]


def zusammenstellen(con, pid):
    """Die Regel-Skills für ein Projekt (und den allgemeinen Headless-Skill) aus den Quellen anlegen oder nachziehen. Geschrieben
    wird nur, was neu ist oder sich geändert hat. Rückgabe: {Skill-Name: nun aktuelle Fassung} – nur Angelegtes und Geändertes."""
    p = con.execute("SELECT name FROM projekt WHERE id = ?", (pid,)).fetchone()
    if not p:
        raise LookupError(f"Projekt {pid} gibt es nicht")
    aus = {}
    for z in ZUORDNUNG:
        q = _quelle(con, pid, z)
        if q is None:
            continue
        inhalt, quelle, stand = q
        n = name(z, p["name"])
        projekte = [pid] if z["ebene"] == "projekt" else []
        felder: dict[str, Any] = dict(wofuer=z["wofuer"], art=ART, inhalt=inhalt, ebene=z["ebene"], quelle=quelle, stand=stand)
        alt = ss.lesen(con, n)
        if alt is None:
            ss.anlegen(con, n, projekte=projekte, **felder)
            aus[n] = 1
            continue
        if alt["art"] != ART:
            raise ValueError(f"Skill {n} gibt es schon als {alt['art']} – kein Regel-Skill")
        if any(alt[k] != v for k, v in felder.items()) or alt["projekte"] != projekte:
            nr = ss.aendern(con, n, projekte=projekte, **felder)
            if nr != alt["fassung"]:
                aus[n] = nr
    return aus


def runde(con, pid):
    """Für richtlinien_db.runde: zusammenstellen() – ein Fehler wird als Ereignis des Projekts gemeldet und nicht weitergereicht."""
    try:
        return zusammenstellen(con, pid)
    except Exception as e:  # noqa: BLE001 – ein Projekt hält die anderen nicht auf
        if con.in_transaction:
            con.rollback()
        with db.schreiben(con):
            db.einfuegen(con, "plan_ereignis", projekt_id=pid, zeit_utc=db.jetzt(), von="AMW", art=EREIGNIS_FEHLER,
                         text=f"Regel-Skills nicht zusammengestellt: {type(e).__name__}: {e}")
        return {}
