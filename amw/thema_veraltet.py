"""Thema durch einen Beschluss veraltet: Aufgabe an den Pfleger (A3048, TH200 D „Veraltet durch einen Beschluss“, Fassung 9).

Die Erkennung ist themen.veraltet (A2555): ein geltender Beschluss zum Thema nach der Zusammenfassung. „Passt so“ ohne neue Fassung
ist themen.bestaetigen. Beides steht nur dort (KR28) – hier ist nur die Folge:
- runde(con, pid): für jedes Thema, das themen.veraltet meldet, genau EINE offene Aufgabe an den Pfleger (sonst den Lead,
  themen._an_pfleger) – „muss angepasst werden“ mit dem Grund (welcher Beschluss) und den Befehlen zum Pflegen bzw. Bestätigen.
  Fester Bezug auf das Thema (sperre_thema.aufgabe_neu, bezug_erben.verknuepfen). Wiederholbar ohne Doppel.
- Liefert themen.veraltet für das Thema None (neue Fassung oder bestätigt), erledigt die Runde die offene Aufgabe selbst.
Kein Schema: welche Aufgabe zu welchem Thema gehört, steht als plan_ereignis ART (aufgabe_id, {"thema", "b"}).
Den Anschluss an die Dienst-Runde macht A3049.
"""
import json

from . import bezug_erben, db, kern, sperre_thema, themen

ART = "veraltet_aufgabe"                  # plan_ereignis: aufgabe_id, text {"thema": tid, "b": B-Nummer}
OFFEN = ("fertig", "verworfen")


def offene(con, pid):
    """{Thema-Nummer: Aufgaben-Nummer} – die offenen Aufgaben dieser Runde (nicht fertig/verworfen)."""
    aus = {}
    for r in con.execute("SELECT e.aufgabe_id, e.text FROM plan_ereignis e JOIN aufgabe a ON a.id = e.aufgabe_id"
                         " WHERE e.projekt_id = ? AND e.art = ? AND a.status NOT IN (?, ?) ORDER BY e.id",
                         (pid, ART, *OFFEN)).fetchall():
        aus.setdefault(json.loads(r["text"]).get("thema"), r["aufgabe_id"])
    return aus


def auftrag(t, v):
    tid = t["id"]
    return (f"TH{tid} „{t['name']}“ muss angepasst werden: B{v['b']} „{v['titel']}“ gilt und ist neuer als die Zusammenfassung.\n"
            f"Anpassen: amw thema pflegen TH{tid} --text-datei …\n"
            f"Passt so (gilt weiter ohne neue Fassung): amw thema bestaetigen TH{tid}\n"
            f"Danach erledigt die AMW diese Aufgabe selbst.")


def runde(con, pid):
    """Aufgaben anlegen bzw. erledigen. Rückgabe: {"neu": [(Thema, Aufgabe)], "erledigt": [(Thema, Aufgabe)]}."""
    aus = {"neu": [], "erledigt": []}
    offen = offene(con, pid)
    for t in con.execute("SELECT * FROM thema WHERE projekt_id = ? ORDER BY id", (pid,)).fetchall():
        tid = t["id"]
        v = themen.veraltet(con, t)
        aid = offen.get(tid)
        if v is None:
            if aid:
                kern.aufgabe_status(con, pid, "AMW", aid, "fertig", automatik=True,
                                    beleg=f"TH{tid} ist nicht mehr veraltet (neue Fassung oder bestätigt)")
                aus["erledigt"].append((tid, aid))
            continue
        if aid:
            continue
        sperre_thema.aufgabe_neu(con, pid, "AMW", f"TH{tid}", False)
        aid = kern.aufgabe_neu(con, pid, "AMW", f"TH{tid} „{t['name'][:60]}“ muss angepasst werden (B{v['b']})",
                               agent=themen._an_pfleger(con, pid, t), auftrag=auftrag(t, v))
        with db.schreiben(con):
            bezug_erben.verknuepfen(con, pid, "AMW", aid, [tid])
            db.einfuegen(con, "plan_ereignis", projekt_id=pid, zeit_utc=db.jetzt(), von="AMW", art=ART, aufgabe_id=aid,
                         text=json.dumps({"thema": tid, "b": v["b"]}))
        aus["neu"].append((tid, aid))
    return aus
