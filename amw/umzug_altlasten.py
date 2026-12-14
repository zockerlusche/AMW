"""Umzug Altlast (A2940, TH200 B5/K3): M18 wird Laufende Pflege neben dem Projektweg – einmalig, nur auf Kommando.

Lead 13.12. (TH200 F9 D6/K4): der Teil „Leitbild nach Rahmen“ entfällt – das Leitbild bleibt in Einstellungen › Projekt, dieses
Modul fasst es nicht an. Es bleibt nur: M18 wird zur Laufenden Pflege neben dem Projektweg und nie abgenommen.

Ablauf von umziehen():
1. prüfen, ob es den Meilenstein gibt und er offen ist (geplant oder aktiv) – ein abgenommener, verworfener oder zurückgestellter
   wird nicht angefasst;
2. vorher die Datenbank sichern (db.sichern, KR17) – ohne Sicherung kein Umzug;
3. der Meilenstein wird laufend geschaltet (abschlusslage, Ereignis bogen_laufend {"an": true}) – auch wenn er es schon war: das
   frische Ereignis macht eine frühere Vorlage ungültig (abschlusslage.ruht), er kommt also nicht zur Abnahme;
4. dazu die Markierung Laufende Pflege (plan_ereignis laufende_pflege {"an": true}), einmal je Meilenstein.
Status, Pakete, Ziel und Abnahme-Text bleiben, wie sie sind.

Kommando: python -m amw.umzug_altlasten --projekt N [--meilenstein 18] [--db <amw.db>]. Nichts ruft den Umzug von selbst auf.
"""
import argparse
import json
import sys

from . import abschlusslage, db, kern

VON = "AMW"
MEILENSTEIN = 18                                   # M18 – Projektnummer (bogen.nr), nicht die interne
PFLEGE = "laufende_pflege"                         # plan_ereignis: {"an": true}
OFFEN = ("geplant", "aktiv")


def pflege(con, bid):
    """Ist der Meilenstein als Laufende Pflege markiert? (jüngste Markierung gilt)"""
    r = con.execute("SELECT text FROM plan_ereignis WHERE bogen_id = ? AND art = ? ORDER BY id DESC LIMIT 1", (bid, PFLEGE)).fetchone()
    return bool(r and json.loads(r["text"] or "{}").get("an"))


def _meilenstein(con, pid, nr):
    if not con.execute("SELECT 1 FROM projekt WHERE id = ?", (pid,)).fetchone():
        raise kern.AmwFehler(f"Projekt {pid} gibt es nicht")
    b = con.execute("SELECT * FROM bogen WHERE projekt_id = ? AND nr = ? ORDER BY id", (pid, nr)).fetchall()
    if not b:
        raise kern.AmwFehler(f"M{nr} gibt es in Projekt {pid} nicht")
    if len(b) > 1:
        raise kern.AmwFehler(f"M{nr} gibt es in Projekt {pid} mehrmals – nicht eindeutig, kein Umzug")
    b = b[0]
    if b["status"] not in OFFEN:
        raise kern.AmwFehler(f"M{nr} „{b['titel']}“ ist {b['status']} – nur ein offener Meilenstein wird Laufende Pflege")
    return b


def _sichern(con):
    datei = next((r[2] for r in con.execute("PRAGMA database_list") if r[1] == "main"), "")
    if not datei:
        raise kern.AmwFehler("Umzug Altlast: die Datenbank hat keine Datei – ohne Sicherung kein Umzug")
    return db.sichern(pfad=datei)


def umziehen(con, pid, nr=MEILENSTEIN, von=VON):
    """Erst prüfen, dann sichern, dann M<nr> laufend schalten und als Laufende Pflege markieren.
    Rückgabe: {"sicherung": Pfad, "bogen": interne Nummer, "nr", "titel", "war_laufend": bool, "war_pflege": bool}."""
    b = _meilenstein(con, pid, nr)
    war_laufend, war_pflege = abschlusslage.laufend(con, b["id"]), pflege(con, b["id"])
    sicherung = _sichern(con)                                  # KR17: vor jeder Änderung
    with db.schreiben(con):
        abschlusslage._ereignis(con, pid, von, abschlusslage.LAUFEND, b["id"], an=True)   # auch erneut: frühere Vorlage gilt nicht mehr
        if not war_pflege:
            abschlusslage._ereignis(con, pid, von, PFLEGE, b["id"], an=True)
    return {"sicherung": sicherung, "bogen": b["id"], "nr": b["nr"], "titel": b["titel"], "war_laufend": war_laufend,
            "war_pflege": war_pflege}


def main(argv=None):
    for strom in (sys.stdout, sys.stderr):                     # wie amw-cli: „→“ gibt es in cp1252 nicht
        try:
            strom.reconfigure(encoding="utf-8")                # type: ignore[union-attr]
        except AttributeError:
            pass
    ap = argparse.ArgumentParser(prog="python -m amw.umzug_altlasten",
                                 description="M18 wird Laufende Pflege neben dem Projektweg, nie abgenommen (sichert vorher)")
    ap.add_argument("--db", default=None, help="Datenbank (Vorgabe: die der AMW)")
    ap.add_argument("--projekt", type=int, required=True, help="das Projekt des Meilensteins")
    ap.add_argument("--meilenstein", type=int, default=MEILENSTEIN, help=f"Nummer des Meilensteins im Projekt (Vorgabe: {MEILENSTEIN})")
    a = ap.parse_args(argv)
    try:
        con = db.verbinde(a.db)
    except (FileNotFoundError, db.LiveSchutz) as e:
        print(f"Fehler: {e}")
        return 1
    try:
        aus = umziehen(con, a.projekt, a.meilenstein)
    except (kern.AmwFehler, db.LiveSchutz) as e:
        print(f"Fehler: {e}")
        return 1
    finally:
        con.close()
    print(f"Sicherung: {aus['sicherung']}")
    print(f"M{aus['nr']} „{aus['titel']}“ ist Laufende Pflege – laufend, kommt nicht zur Abnahme"
          + (" (war schon laufend)" if aus["war_laufend"] else "") + (" (war schon markiert)" if aus["war_pflege"] else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
