"""Dienst-Abgleich des Meilenstein-Status (A2926, TH200 J1): vergleicht je Meilenstein den Sollwert (planung.bogen_soll) mit dem
gespeicherten Wert und korrigiert Abweichungen über den zentralen Schreiber planung.bogen_status (Wert None = Sollwert). Jede
Korrektur steht als plan_ereignis bogen_status_abgleich {"bogen", "alt", "soll", "grund"} von AMW im Verlauf – keine
Entscheidung. Erst nur lesend: ohne Abweichung wird nichts geschrieben. Ein Fehler an einem Meilenstein hält die Runde nicht an.

abweichungen(con, pid=None) → [{"bogen", "projekt", "nr", "alt", "soll", "grund"}] (nur lesend)
runde(con, pid=None)        → die korrigierten Abweichungen, bei einem Fehler mit "fehler"."""
from . import kern, planung

ART = planung.ABGLEICH


def abweichungen(con, pid=None):
    wo, arg = (" WHERE projekt_id = ?", (pid,)) if pid is not None else ("", ())
    aus = []
    for b in con.execute(f"SELECT id, projekt_id, nr, status FROM bogen{wo} ORDER BY projekt_id, nr, id", arg).fetchall():
        soll, grund = planung.bogen_soll(con, b["id"])
        if soll != b["status"]:
            aus.append({"bogen": b["id"], "projekt": b["projekt_id"], "nr": b["nr"], "alt": b["status"], "soll": soll, "grund": grund})
    return aus


def runde(con, pid=None):
    aus = []
    for d in abweichungen(con, pid):
        try:
            planung.bogen_status(con, d["projekt"], "AMW", d["bogen"], None, automatik=True)
            aus.append(d)
        except (kern.AmwFehler, LookupError, ValueError) as e:
            aus.append({**d, "fehler": str(e)[:200]})
    return aus
