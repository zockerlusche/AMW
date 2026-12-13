"""Dienst-Abgleich des Meilenstein-Status (A2926, TH200 J1): vergleicht je Meilenstein den Sollwert (planung.bogen_soll) mit dem
gespeicherten Wert und korrigiert Abweichungen über den zentralen Schreiber planung.bogen_status (Wert None = Sollwert). Jede
Korrektur steht als plan_ereignis bogen_status_abgleich {"bogen", "alt", "soll", "grund"} von AMW im Verlauf – keine
Entscheidung. Erst nur lesend: ohne Abweichung wird nichts geschrieben. Ein Fehler an einem Meilenstein hält die Runde nicht an.

abweichungen(con, pid=None) → [{"bogen", "projekt", "nr", "alt", "soll", "grund"}] (nur lesend)
neue(con, bekannt)          → (Abweichungen, die neu sind oder einen anderen Stand haben; Stand zum Merken) – nur lesend
runde(con, pid=None)        → die korrigierten Abweichungen, bei einem Fehler mit "fehler".
P1957 (TL): der Dienst meldet erst nur (neue, je Abweichung einmal); runde() schaltet später der Lead mit einer Zeile ein.
Liste zum Ansehen: python -m amw.status_abgleich [--db <amw.db>] [--projekt N] (nur lesend)."""
import argparse
import sys

from . import db, kern, planung

ART = planung.ABGLEICH


def abweichungen(con, pid=None):
    wo, arg = (" WHERE projekt_id = ?", (pid,)) if pid is not None else ("", ())
    aus = []
    for b in con.execute(f"SELECT id, projekt_id, nr, status FROM bogen{wo} ORDER BY projekt_id, nr, id", arg).fetchall():
        soll, grund = planung.bogen_soll(con, b["id"])
        if soll != b["status"]:
            aus.append({"bogen": b["id"], "projekt": b["projekt_id"], "nr": b["nr"], "alt": b["status"], "soll": soll, "grund": grund})
    return aus


def neue(con, bekannt):
    """bekannt: {bogen: (alt, soll)} aus der letzten Runde. Zurück: (neue oder geänderte Abweichungen, Stand für die nächste Runde)."""
    liste = abweichungen(con)
    stand = {d["bogen"]: (d["alt"], d["soll"]) for d in liste}
    return [d for d in liste if (bekannt or {}).get(d["bogen"]) != stand[d["bogen"]]], stand


def runde(con, pid=None):
    aus = []
    for d in abweichungen(con, pid):
        try:
            planung.bogen_status(con, d["projekt"], "AMW", d["bogen"], None, automatik=True)
            aus.append(d)
        except (kern.AmwFehler, LookupError, ValueError) as e:
            aus.append({**d, "fehler": str(e)[:200]})
    return aus


def main(argv=None):
    for strom in (sys.stdout, sys.stderr):                     # wie amw-cli: „→“ gibt es in cp1252 nicht
        try:
            strom.reconfigure(encoding="utf-8")                # type: ignore[union-attr]
        except AttributeError:
            pass
    ap =argparse.ArgumentParser(prog="python -m amw.status_abgleich", description="Meilensteine, deren Status vom Sollwert abweicht (nur lesend)")
    ap.add_argument("--db", default=None, help="Datenbank (Vorgabe: die der AMW), wird nur gelesen")
    ap.add_argument("--projekt", type=int, default=None)
    a = ap.parse_args(argv)
    con = db.verbinde(a.db, nur_lesen=True)
    try:
        liste = abweichungen(con, a.projekt)
    finally:
        con.close()
    for d in liste:
        print(f"Projekt {d['projekt']} M{d['nr']}: {d['alt']} → {d['soll']} ({d['grund']})")
    print(f"{len(liste)} Abweichung{'' if len(liste) == 1 else 'en'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
