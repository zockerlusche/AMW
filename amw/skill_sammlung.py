"""Skill-Sammlung in der AMW-Datenbank (A2866, TH195 Punkt 6–8).

Je Skill: Name, wofür (ein Satz), Art (regel | fach), Inhalt, Kategorien (Tätigkeit/Paketart, Rolle, Projektart), Ebene
(allgemein | projektart | projekt), Quelle, Lizenz, Lizenztext, Urheber, Stand (Fassung oder Commit) und zugeordnete Projekte.

Tabellen: skill (Name, einmal), skill_fassung (alles Inhaltliche, je Änderung eine neue Zeile – überschrieben oder gelöscht wird eine
Fassung nie, Trigger) und skill_projekt (Zuordnung zu Projekten; fällt mit dem Projekt weg). Ein übernommener Fach-Skill hat einen
festen Stand (Quelle und Stand sind Pflicht) und ändert sich nie von selbst: es gibt nichts, was ihn nachzieht – nur aendern(), und
das legt eine neue Fassung an.

Migration (KR17): einrichten() legt die Tabellen in einer Transaktion an – vorher eine vollständige Sicherung neben der Datenbank
(db.sichern), nur wenn wirklich etwas anzulegen ist. Schreibende Zugriffe richten selbst ein; lesende migrieren nie (ohne Tabellen:
leer). Fremder Code (Live-Schutz, A1862) migriert nicht. Zugriff nur über die Datenbank-Schicht (amw/db.py).
"""
import json
import re

from . import db

ARTEN = ("regel", "fach")
EBENEN = ("allgemein", "projektart", "projekt")
KATEGORIEN = ("taetigkeit", "rolle", "projektart")
FELDER = ("wofuer", "art", "inhalt", "kategorien", "ebene", "quelle", "lizenz", "lizenztext", "urheber", "stand")
TABELLEN = ("skill", "skill_fassung", "skill_projekt")

SCHEMA = [
    "CREATE TABLE skill ("
    " id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE, angelegt_utc TEXT NOT NULL, herkunft TEXT NOT NULL DEFAULT '')",
    "CREATE TABLE skill_fassung ("
    " id INTEGER PRIMARY KEY, skill_id INTEGER NOT NULL REFERENCES skill(id), nr INTEGER NOT NULL,"
    " wofuer TEXT NOT NULL, art TEXT NOT NULL CHECK (art IN ('regel', 'fach')), inhalt TEXT NOT NULL,"
    " kategorien TEXT NOT NULL DEFAULT '{}',"                                   # JSON: taetigkeit, rolle, projektart – je eine Liste
    " ebene TEXT NOT NULL CHECK (ebene IN ('allgemein', 'projektart', 'projekt')),"
    " quelle TEXT, lizenz TEXT, lizenztext TEXT, urheber TEXT, stand TEXT,"     # stand: Fassung oder Commit der Quelle (fest)
    " angelegt_utc TEXT NOT NULL, herkunft TEXT NOT NULL DEFAULT '',"
    " CHECK (art != 'fach' OR (quelle IS NOT NULL AND stand IS NOT NULL)), UNIQUE (skill_id, nr))",
    "CREATE TABLE skill_projekt ("
    " skill_id INTEGER NOT NULL REFERENCES skill(id), projekt_id INTEGER NOT NULL REFERENCES projekt(id),"
    " angelegt_utc TEXT NOT NULL, herkunft TEXT NOT NULL DEFAULT '', PRIMARY KEY (skill_id, projekt_id))",
    "CREATE INDEX skill_projekt_projekt ON skill_projekt (projekt_id)",
    "CREATE TRIGGER skill_fassung_nie_aendern BEFORE UPDATE ON skill_fassung"
    " BEGIN SELECT RAISE(ABORT, 'Skill-Sammlung: eine Fassung wird nie überschrieben – aendern() legt eine neue an'); END",
    "CREATE TRIGGER skill_fassung_nie_loeschen BEFORE DELETE ON skill_fassung"
    " BEGIN SELECT RAISE(ABORT, 'Skill-Sammlung: eine Fassung wird nie gelöscht'); END",
]

_OFFEN = object()                                  # aendern(): Feld nicht genannt


# --- Migration -----------------------------------------------------------------------------------------------------------------

def _vorhanden(con):
    da = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name IN (?, ?, ?)", TABELLEN)}
    return len(da) == len(TABELLEN)


def einrichten(con):
    """Legt die Tabellen der Skill-Sammlung an, falls sie fehlen. Vorher eine Sicherung der Datenbank (KR17) – unter der Sperre,
    damit zwei gleichzeitige Aufrufe nur einmal sichern. Rückgabe: True, wenn angelegt wurde."""
    if _vorhanden(con):
        return False
    with db.schreiben(con):                        # fremder Code: LiveSchutz, bevor irgendetwas gesichert oder angelegt wird
        if _vorhanden(con):                        # inzwischen von einem anderen Prozess erledigt
            return False
        datei = next((r[2] for r in con.execute("PRAGMA database_list") if r[1] == "main"), "")
        if datei:
            db.sichern(pfad=datei)                 # KR17: erst sichern, dann ändern
        for sql in SCHEMA:
            con.execute(sql)
    return True


# --- Prüfen --------------------------------------------------------------------------------------------------------------------

def _text(wert, feld, pflicht=False):
    if wert is None:
        if pflicht:
            raise ValueError(f"Skill: {feld} fehlt")
        return None
    if not isinstance(wert, str):
        raise ValueError(f"Skill: {feld} muss Text sein")
    wert = wert.strip() if feld not in ("inhalt", "lizenztext") else wert
    if not wert.strip():
        if pflicht:
            raise ValueError(f"Skill: {feld} fehlt")
        return None
    return wert


def _ein_satz(wofuer):
    wofuer = _text(wofuer, "wofuer", pflicht=True)
    if "\n" in wofuer or re.search(r"(?<!\b\w)[.!?]\s+\S", wofuer):
        raise ValueError("Skill: „wofür“ ist genau ein Satz")
    return wofuer


def _kategorien(werte):
    werte = werte or {}
    if not isinstance(werte, dict):
        raise ValueError("Skill: Kategorien als {taetigkeit: [...], rolle: [...], projektart: [...]}")
    fremd = set(werte) - set(KATEGORIEN)
    if fremd:
        raise ValueError(f"Skill: unbekannte Kategorie {sorted(fremd)} – erlaubt: {', '.join(KATEGORIEN)}")
    aus = {}
    for k in KATEGORIEN:
        liste = werte.get(k) or []
        if isinstance(liste, str) or not all(isinstance(x, str) and x.strip() for x in liste):
            raise ValueError(f"Skill: Kategorie {k} ist eine Liste von Namen")
        aus[k] = list(dict.fromkeys(x.strip() for x in liste))
    return aus


def _projekte(con, projekte):
    projekte = list(dict.fromkeys(int(p) for p in (projekte or [])))
    if projekte:
        da = {r[0] for r in con.execute(f"SELECT id FROM projekt WHERE id IN ({', '.join('?' * len(projekte))})", projekte)}
        fehlt = [p for p in projekte if p not in da]
        if fehlt:
            raise ValueError(f"Skill: Projekt {fehlt} gibt es nicht")
    return projekte


def _fassung(f, projekte):
    """Prüft und vereinheitlicht die Felder einer Fassung (dict mit allen FELDER)."""
    aus = {"wofuer": _ein_satz(f["wofuer"]), "inhalt": _text(f["inhalt"], "inhalt", pflicht=True),
           "kategorien": _kategorien(f["kategorien"])}
    if f["art"] not in ARTEN:
        raise ValueError(f"Skill: Art ist {' oder '.join(ARTEN)}")
    if f["ebene"] not in EBENEN:
        raise ValueError(f"Skill: Ebene ist {', '.join(EBENEN)}")
    aus["art"], aus["ebene"] = f["art"], f["ebene"]
    for k in ("quelle", "lizenz", "lizenztext", "urheber", "stand"):
        aus[k] = _text(f[k], k)
    if aus["art"] == "fach" and not (aus["quelle"] and aus["stand"]):
        raise ValueError("Skill: ein übernommener Fach-Skill braucht Quelle und festen Stand (Fassung oder Commit)")
    if aus["ebene"] == "projektart" and not aus["kategorien"]["projektart"]:
        raise ValueError("Skill: Ebene projektart braucht mindestens eine Projektart in den Kategorien")
    if aus["ebene"] == "projekt" and not projekte:
        raise ValueError("Skill: Ebene projekt braucht mindestens ein zugeordnetes Projekt")
    return aus


def _name(name):
    name = _text(name, "name", pflicht=True)
    if "\n" in name:
        raise ValueError("Skill: Name ist eine Zeile")
    return name


# --- Zugriff -------------------------------------------------------------------------------------------------------------------

def _skill(con, wer):
    if isinstance(wer, int):
        return con.execute("SELECT * FROM skill WHERE id = ?", (wer,)).fetchone()
    return con.execute("SELECT * FROM skill WHERE name = ?", ((wer or "").strip(),)).fetchone()


def _neue_fassung(con, sid, nr, f):
    werte = dict(f, kategorien=json.dumps(f["kategorien"], ensure_ascii=False))
    db.einfuegen(con, "skill_fassung", skill_id=sid, nr=nr, angelegt_utc=db.jetzt(), **werte)


def anlegen(con, name, wofuer, art, inhalt, kategorien=None, ebene="allgemein", quelle=None, lizenz=None, lizenztext=None,
            urheber=None, stand=None, projekte=None):
    """Neuer Skill mit Fassung 1. Rückgabe: seine id. ValueError bei ungültigen Feldern oder vergebenem Namen."""
    einrichten(con)
    name = _name(name)
    with db.schreiben(con):
        projekte = _projekte(con, projekte)
        f = _fassung(dict(wofuer=wofuer, art=art, inhalt=inhalt, kategorien=kategorien, ebene=ebene, quelle=quelle, lizenz=lizenz,
                          lizenztext=lizenztext, urheber=urheber, stand=stand), projekte)
        if _skill(con, name):
            raise ValueError(f"Skill: {name} gibt es schon – ändern statt neu anlegen")
        sid = db.einfuegen(con, "skill", name=name, angelegt_utc=db.jetzt())
        _neue_fassung(con, sid, 1, f)
        for p in projekte:
            db.einfuegen(con, "skill_projekt", skill_id=sid, projekt_id=p, angelegt_utc=db.jetzt())
    return sid


def _zeile(con, s, f):
    aus = {"id": s["id"], "name": s["name"], "fassung": f["nr"], "angelegt_utc": s["angelegt_utc"],
           "geaendert_utc": f["angelegt_utc"]}
    for k in FELDER:
        aus[k] = f[k]
    aus["kategorien"] = _kategorien(json.loads(f["kategorien"] or "{}"))
    aus["projekte"] = [r[0] for r in con.execute("SELECT projekt_id FROM skill_projekt WHERE skill_id = ? ORDER BY rowid", (s["id"],))]
    return aus


def lesen(con, wer, fassung=None):
    """Ein Skill (Name oder id) als dict – die aktuelle Fassung oder die genannte. None, wenn es ihn (oder die Fassung) nicht gibt."""
    if not _vorhanden(con):
        return None
    s = _skill(con, wer)
    if not s:
        return None
    if fassung is None:
        f = con.execute("SELECT * FROM skill_fassung WHERE skill_id = ? ORDER BY nr DESC LIMIT 1", (s["id"],)).fetchone()
    else:
        f = con.execute("SELECT * FROM skill_fassung WHERE skill_id = ? AND nr = ?", (s["id"], int(fassung))).fetchone()
    return _zeile(con, s, f) if f else None


def fassungen(con, wer):
    """Alle Fassungen eines Skills, älteste zuerst (je ein dict wie lesen())."""
    if not _vorhanden(con):
        return []
    s = _skill(con, wer)
    if not s:
        return []
    return [_zeile(con, s, f) for f in con.execute("SELECT * FROM skill_fassung WHERE skill_id = ? ORDER BY nr", (s["id"],))]


def aendern(con, wer, *, wofuer=_OFFEN, art=_OFFEN, inhalt=_OFFEN, kategorien=_OFFEN, ebene=_OFFEN, quelle=_OFFEN, lizenz=_OFFEN,
            lizenztext=_OFFEN, urheber=_OFFEN, stand=_OFFEN, projekte=_OFFEN):
    """Ändert einen Skill ausdrücklich: Genanntes ersetzt, Ungenanntes geht aus der aktuellen Fassung mit. Ändert sich ein Feld,
    entsteht eine neue Fassung (die alte bleibt unverändert); projekte ersetzt die Zuordnung. Rückgabe: Nummer der nun aktuellen
    Fassung. LookupError, wenn es den Skill nicht gibt."""
    neu = {k: v for k, v in dict(wofuer=wofuer, art=art, inhalt=inhalt, kategorien=kategorien, ebene=ebene, quelle=quelle,
                                 lizenz=lizenz, lizenztext=lizenztext, urheber=urheber, stand=stand).items() if v is not _OFFEN}
    einrichten(con)
    with db.schreiben(con):
        s = _skill(con, wer)
        if not s:
            raise LookupError(f"Skill: {wer} gibt es nicht")
        alt = lesen(con, s["id"])
        ziel = _projekte(con, projekte) if projekte is not _OFFEN else alt["projekte"]
        f = _fassung({k: neu.get(k, alt[k]) for k in FELDER}, ziel)
        nr = alt["fassung"]
        if any(f[k] != alt[k] for k in FELDER):
            nr += 1
            _neue_fassung(con, s["id"], nr, f)
        if ziel != alt["projekte"]:
            con.execute("DELETE FROM skill_projekt WHERE skill_id = ?", (s["id"],))
            for p in ziel:
                db.einfuegen(con, "skill_projekt", skill_id=s["id"], projekt_id=p, angelegt_utc=db.jetzt())
    return nr


def liste(con, art=None, ebene=None, projekt=None, taetigkeit=None, rolle=None, projektart=None):
    """Alle Skills in ihrer aktuellen Fassung, nach Name. Filter (je optional): Art, Ebene, zugeordnetes Projekt (id) und je eine
    Kategorie (Tätigkeit/Paketart, Rolle, Projektart)."""
    if not _vorhanden(con):
        return []
    aus = []
    for s in con.execute("SELECT * FROM skill ORDER BY name").fetchall():
        z = lesen(con, s["id"])
        if not z or (art and z["art"] != art) or (ebene and z["ebene"] != ebene):
            continue
        if projekt is not None and int(projekt) not in z["projekte"]:
            continue
        k = z["kategorien"]
        if (taetigkeit and taetigkeit not in k["taetigkeit"]) or (rolle and rolle not in k["rolle"]) \
                or (projektart and projektart not in k["projektart"]):
            continue
        aus.append(z)
    return aus
