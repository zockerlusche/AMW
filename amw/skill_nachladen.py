"""Nachladen eines weiteren Skills – die Ausnahme (A2874).

Ein Fenster-Agent bekommt mit der Auftragsnachricht den Skill, den die Zuordnung des Projekts für die Tätigkeit liefert
(kern._posten, skill_zuordnung.skill_fuer). Lädt er trotzdem einen weiteren Skill nach, ist das eine Ausnahme: die AMW merkt sich
den Hinweis – wer, welcher Skill, warum, zu welcher Aufgabe – in der Tabelle skill_nachladen. Daran sieht man später, wo die
Zuordnung nicht reicht. Die Tabelle steht in amw/schema.sql (Schema 41 – migration_41.sql über db.migrieren, das vorher sichert,
KR17); dieses Modul legt kein Schema an. Gemerkte Hinweise werden nie geändert.
"""
from . import db

TABELLE = "skill_nachladen"


def merken(con, pid, agent, skill, hinweis, aufgabe_id=None):
    """Den Hinweis merken: agent hat zusätzlich skill nachgeladen, weil hinweis. Rückgabe: Nummer des Eintrags.
    Leerer Agent, Skill oder Hinweis → ValueError."""
    agent, skill, hinweis = ((x or "").strip() for x in (agent, skill, hinweis))
    if not agent or not skill:
        raise ValueError("Nachladen: Agent und Skill gehören dazu")
    if not hinweis:
        raise ValueError("Nachladen: ohne Hinweis, warum ein weiterer Skill nötig war, merkt die AMW nichts")
    with db.schreiben(con):
        return db.einfuegen(con, TABELLE, projekt_id=pid, agent=agent, skill=skill, hinweis=hinweis, aufgabe_id=aufgabe_id,
                            zeit_utc=db.jetzt())


def hinweise(con, pid, aufgabe_id=None):
    """Die gemerkten Hinweise des Projekts (dicts), älteste zuerst; mit aufgabe_id nur die zu dieser Aufgabe."""
    sql, par = f"SELECT * FROM {TABELLE} WHERE projekt_id = ?", [pid]
    if aufgabe_id is not None:
        sql += " AND aufgabe_id = ?"
        par.append(aufgabe_id)
    return [dict(r) for r in con.execute(sql + " ORDER BY id", par)]
