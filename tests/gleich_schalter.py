"""A3021 (B3091, Lead F5746 A): Hilfe für Tests. Die Schalter in kern.GLEICH_FUER_ALLE gelten für alle Projekte gleich; die Wege der
anderen Werte sind weg (A3074). Tests, die lebenden Code prüfen (Release-Kette, Abschlusslage, Veröffentlichen), nehmen im setUp den
lebenden Weg: Merge-OK vom Menschen (merge_ok), Stände mit Versions-Commit auf einem Zweig wie im Bündel (buendel-X.Y.Z). Schreibt nur
in die Test-DB, nie in eine echte."""
import json

from amw import db


def merge_ok(con, pid, aufgabe_id, zweig=None, **kw):
    """A3074: das Merge-OK auf dem lebenden Weg – der Mensch gibt es (der Lead nur noch bei „Lead liest“, A2125)."""
    from amw import betrieb, kern
    return betrieb.freigabe_merge(con, pid, kern.ENTWICKLER, aufgabe_id, zweig, **kw)


def ausgeliefert(con, pid, titel="ausgeliefert", zeit=None):
    """A3074: Versionen sind in jedem Projekt Pflicht – nach fertigen Paketen die nächste Version eintragen, wie es die Auslieferung tut
    (sonst wartet der Meilenstein auf die Auslieferung). zeit: Zeitpunkt der Version (für Tests mit fertig_utc in der Zukunft).
    Rückgabe: die Version."""
    from amw import kern, wissen
    version = kern.versions_stand(con, pid)["vorschlag"][0]
    wissen.release_version(con, pid, kern.ENTWICKLER, version, titel)
    if zeit:
        with db.schreiben(con):
            con.execute("UPDATE release SET zeit_utc = ? WHERE projekt_id = ? AND art = 'version' AND version = ?", (zeit, pid, version))
    return version


def passt_nicht(con, pid, kennung, aufgabe_id):
    """A3074: Verteilen ist für alle an – damit die AMW ein startklares Paket nicht selbst zuteilt (etwa für die Leerlauf-Meldung an den
    Lead), passt es fachlich nicht zum Agenten: Fachgebiet Grafik, Art konzept (verteilen.passt → „nein“)."""
    with db.schreiben(con):
        con.execute("UPDATE agent SET fachgebiet = 'Grafik' WHERE projekt_id = ? AND kennung = ?", (pid, kennung))
        con.execute("UPDATE aufgabe SET art = 'konzept' WHERE id = ?", (aufgabe_id,))


def sdk_python(con, pid, pfad="python"):
    """A3021: p_motor ist für alle sdk, fällt ohne sdk_python aber auf cli zurück – Tests, die den SDK-Weg als Projekt-Vorgabe brauchen,
    tragen ein sdk_python in die Test-DB ein (direkt, ohne Prüfung der Datei)."""
    with db.schreiben(con):
        e = json.loads(con.execute("SELECT einstellungen FROM projekt WHERE id = ?", (pid,)).fetchone()[0] or "{}")
        e["sdk_python"] = pfad
        con.execute("UPDATE projekt SET einstellungen = ? WHERE id = ?", (json.dumps(e), pid))
