"""Verknüpfungen des Projektwegs (A2922, TH200 B3/B4): Thema → Meilenstein → Arbeitsgang.

Meilenstein↔Thema (mit Stufe) und Arbeitsgang↔Thema sind fest gespeichert, in den Tabellen bogen_thema und aufgabe_thema
(amw/schema.sql, Schema 42 – migration_42.sql über db.migrieren, das vorher sichert, KR17); dieses Modul legt kein Schema an.
Ein Meilenstein ist ein Bogen, ein Arbeitsgang eine Aufgabe. Ein Thema kann mehrere Meilensteine ergeben – die Stufe sagt, die
wievielte (B1); ein Meilenstein kann mehrere Themen haben (B2). Ein Arbeitsgang gehört zu genau einem Meilenstein (B4): der steht
an einer Stelle, in aufgabe.bogen_id; ohne Meilenstein bekommt ein Arbeitsgang kein Thema. Verknüpft wird nur im selben Projekt.
"""
from . import db


def _projekt(con, tabelle, nr, wort):
    r = con.execute(f"SELECT projekt_id FROM {tabelle} WHERE id = ?", (nr,)).fetchone()
    if r is None:
        raise ValueError(f"Verknüpfung: {wort} {nr} gibt es nicht")
    return r["projekt_id"]


def _pruefen(con, tabelle, nr, wort, thema_id, von):
    if not (von or "").strip():
        raise ValueError("Verknüpfung: wer verknüpft, gehört dazu")
    if _projekt(con, tabelle, nr, wort) != _projekt(con, "thema", thema_id, "Thema"):
        raise ValueError(f"Verknüpfung: {wort} {nr} und Thema {thema_id} gehören zu verschiedenen Projekten")


def meilenstein(con, aufgabe_id):
    """Der eine Meilenstein (Bogen-Nummer) des Arbeitsgangs; None, wenn er noch keinem gehört."""
    r = con.execute("SELECT bogen_id FROM aufgabe WHERE id = ?", (aufgabe_id,)).fetchone()
    return r["bogen_id"] if r else None


def meilenstein_verknuepfen(con, bogen_id, thema_id, von, stufe=1):
    """Meilenstein bogen_id gehört zum Thema thema_id als dessen Stufe stufe (ganze Zahl ab 1). Gibt es die Verknüpfung schon,
    wird nur die Stufe gesetzt. Rückgabe: Nummer der Verknüpfung. Falsche Stufe, Unbekanntes, fremdes Projekt → ValueError."""
    if type(stufe) is not int or stufe < 1:
        raise ValueError(f"Verknüpfung: Stufe ist eine ganze Zahl ab 1, nicht {stufe!r}")
    _pruefen(con, "bogen", bogen_id, "Meilenstein", thema_id, von)
    with db.schreiben(con):
        r = con.execute("SELECT id FROM bogen_thema WHERE bogen_id = ? AND thema_id = ?", (bogen_id, thema_id)).fetchone()
        if r:
            con.execute("UPDATE bogen_thema SET stufe = ? WHERE id = ?", (stufe, r["id"]))
            return r["id"]
        return db.einfuegen(con, "bogen_thema", bogen_id=bogen_id, thema_id=thema_id, stufe=stufe, angelegt_von=von.strip(),
                            angelegt_utc=db.jetzt())


def arbeitsgang_verknuepfen(con, aufgabe_id, thema_id, von):
    """Arbeitsgang aufgabe_id gehört zum Thema thema_id. Gibt es die Verknüpfung schon, bleibt sie, wie sie ist. Rückgabe: Nummer
    der Verknüpfung. Arbeitsgang ohne Meilenstein, Unbekanntes, fremdes Projekt → ValueError."""
    _pruefen(con, "aufgabe", aufgabe_id, "Arbeitsgang", thema_id, von)
    if meilenstein(con, aufgabe_id) is None:
        raise ValueError(f"Verknüpfung: Arbeitsgang {aufgabe_id} gehört zu keinem Meilenstein – ein Arbeitsgang gehört zu genau "
                         "einem Meilenstein")
    with db.schreiben(con):
        r = con.execute("SELECT id FROM aufgabe_thema WHERE aufgabe_id = ? AND thema_id = ?", (aufgabe_id, thema_id)).fetchone()
        if r:
            return r["id"]
        return db.einfuegen(con, "aufgabe_thema", aufgabe_id=aufgabe_id, thema_id=thema_id, angelegt_von=von.strip(),
                            angelegt_utc=db.jetzt())


def themen_meilenstein(con, bogen_id):
    """Die Themen des Meilensteins (dicts: thema_id, name, stufe), nach Stufe, dann Name."""
    return [dict(r) for r in con.execute(
        "SELECT v.thema_id, t.name, v.stufe FROM bogen_thema v JOIN thema t ON t.id = v.thema_id WHERE v.bogen_id = ?"
        " ORDER BY v.stufe, t.name COLLATE NOCASE", (bogen_id,))]


def meilensteine_thema(con, thema_id):
    """Die Meilensteine des Themas (dicts: bogen_id, nr, titel, status, stufe), nach Stufe, dann Reihenfolge."""
    return [dict(r) for r in con.execute(
        "SELECT v.bogen_id, b.nr, b.titel, b.status, v.stufe FROM bogen_thema v JOIN bogen b ON b.id = v.bogen_id"
        " WHERE v.thema_id = ? ORDER BY v.stufe, b.nr, b.id", (thema_id,))]


def themen_arbeitsgang(con, aufgabe_id):
    """Die Themen des Arbeitsgangs (dicts: thema_id, name), nach Name."""
    return [dict(r) for r in con.execute(
        "SELECT v.thema_id, t.name FROM aufgabe_thema v JOIN thema t ON t.id = v.thema_id WHERE v.aufgabe_id = ?"
        " ORDER BY t.name COLLATE NOCASE", (aufgabe_id,))]


def arbeitsgaenge_meilenstein(con, bogen_id):
    """A2923: die Arbeitsgänge des Meilensteins (dicts: aufgabe_id, titel, status), nach Nummer – aus aufgabe.bogen_id (B4)."""
    return [dict(r) for r in con.execute(
        "SELECT id AS aufgabe_id, titel, status FROM aufgabe WHERE bogen_id = ? ORDER BY id", (bogen_id,))]


def arbeitsgaenge_thema(con, thema_id):
    """Die Arbeitsgänge des Themas (dicts: aufgabe_id, titel, status, bogen_id), nach Nummer."""
    return [dict(r) for r in con.execute(
        "SELECT v.aufgabe_id, a.titel, a.status, a.bogen_id FROM aufgabe_thema v JOIN aufgabe a ON a.id = v.aufgabe_id"
        " WHERE v.thema_id = ? ORDER BY a.id", (thema_id,))]
