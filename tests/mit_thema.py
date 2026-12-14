"""A2930: Meilenstein in Test-Daten anlegen, wie ein Agent es seit der Sperre muss – mit Thema (sperre_thema.bogen_neu bricht
ohne --thema ab). Ohne Angabe nimmt der Helfer das erste Thema des Projekts; ein Projekt ohne Themen bleibt ohne."""
from amw import planung


def erstes(con, pid):
    r = con.execute("SELECT min(id) FROM thema WHERE projekt_id = ?", (pid,)).fetchone()
    return f"TH{r[0]}" if r and r[0] else None


def bogen_neu(con, pid, von, titel, **kw):
    if not kw.get("thema"):
        kw["thema"] = erstes(con, pid)
    return planung.bogen_neu(con, pid, von, titel, **kw)
