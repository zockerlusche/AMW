"""A3021 (B3091, Lead F5746 A): Hilfe für Tests. Die Schalter in kern.GLEICH_FUER_ALLE gelten für alle Projekte gleich und lassen sich
nicht mehr je Projekt einstellen (kern.projekt_einstellen lehnt ab). Tests, die einen der anderen Wege prüfen (bis das Folgepaket sie
entfernt), schreiben den Wert direkt in die Test-DB – nie in eine echte."""
import json

from amw import db, kern


# die Vorgaben vor A3021 – für Tests der alten Wege (Lead liefert aus, Vorschlag an den Lead, Versionen empfohlen …)
ALT = {"buendel_ausliefern": "aus", "verteilen": "vorschlag", "versionen": "empfohlen", "meilenstein_fertig": "vorschlag", "p_motor": "cli"}


def alt(con, pid, *schluessel):
    """Die alte Vorgabe dieser Schalter in die Test-DB schreiben (wie ein Projekt ohne Eintrag vor A3021)."""
    setzen(con, pid, **{k: ALT[k] for k in schluessel})


def setzen(con, pid, **werte):
    """Schalter aus kern.GLEICH_FUER_ALLE direkt in projekt.einstellungen der Test-DB schreiben. thema_freigabe ist eine Regel
    (Co-Entwickler gesetzt → co+lead) und lässt sich so nicht setzen – dafür co_entwickler setzen."""
    fremd = sorted(set(werte) - set(kern.GLEICH_FUER_ALLE))
    if fremd or "thema_freigabe" in werte:
        raise ValueError(f"nur für gleiche Schalter (ohne thema_freigabe): {fremd or ['thema_freigabe']}")
    with db.schreiben(con):
        e = json.loads(con.execute("SELECT einstellungen FROM projekt WHERE id = ?", (pid,)).fetchone()[0] or "{}")
        e.update(werte)
        con.execute("UPDATE projekt SET einstellungen = ? WHERE id = ?", (json.dumps(e), pid))


def sdk_python(con, pid, pfad="python"):
    """A3021: p_motor ist für alle sdk, fällt ohne sdk_python aber auf cli zurück – Tests, die den SDK-Weg als Projekt-Vorgabe brauchen,
    tragen ein sdk_python in die Test-DB ein (direkt, ohne Prüfung der Datei)."""
    with db.schreiben(con):
        e = json.loads(con.execute("SELECT einstellungen FROM projekt WHERE id = ?", (pid,)).fetchone()[0] or "{}")
        e["sdk_python"] = pfad
        con.execute("UPDATE projekt SET einstellungen = ? WHERE id = ?", (json.dumps(e), pid))
