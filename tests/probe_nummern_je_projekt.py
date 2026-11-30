"""A2337 (TH177 F6, Kleinprobe P4a): Nummern je Projekt – berechnet aus der Reihenfolge der id im Projekt, ohne Schemaänderung.

Aufruf: python -X utf8 tests/probe_nummern_je_projekt.py [Pfad zur Datenbank]
Liest nur (mode=ro). Misst je Art: Zeilen, Projekte, Dauer der Abfrage „Nummer je Projekt“ für alle Zeilen und für eine einzelne
Nummer (Anzeige) bzw. eine Rückübersetzung (Befehl versteht A3 im Projekt X). Prüft, dass die berechnete Nummer der Reihenfolge der
id folgt (stabil, solange keine Einzelzeile gelöscht wird – das prüft der Bericht im Code, nicht diese Probe).
"""
import os
import sqlite3
import sys
import time

ARTEN = {"TH": "thema", "M": "bogen", "A": "aufgabe", "F": "frage", "B": "beschluss", "D": "dokument", "P": "pruefung", "L": "lauf"}


def verbinden(pfad):
    con = sqlite3.connect(f"file:{pfad}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    return con


def zeit(con, sql, args=(), n=20):
    t = time.perf_counter()
    for _ in range(n):
        con.execute(sql, args).fetchall()
    return (time.perf_counter() - t) / n * 1000


def probe(pfad):
    con = verbinden(pfad)
    print(f"Datenbank: {pfad} (nur lesen)")
    projekte = {r["id"]: r["name"] for r in con.execute("SELECT id, name FROM projekt")}
    print(f"Projekte: {len(projekte)} – " + ", ".join(f"{i}={n}" for i, n in sorted(projekte.items())))
    for kurz, tab in ARTEN.items():
        spalten = [r[1] for r in con.execute(f"PRAGMA table_info({tab})")]
        if "projekt_id" not in spalten:
            print(f"{kurz:3} {tab:10} ohne projekt_id – übersprungen")
            continue
        alle = (f"SELECT id, projekt_id, ROW_NUMBER() OVER (PARTITION BY projekt_id ORDER BY id) AS pnr FROM {tab}")
        zeilen = con.execute(alle).fetchall()
        je = {}
        for r in zeilen:
            je.setdefault(r["projekt_id"], []).append((r["id"], r["pnr"]))
        stabil = all([p for _, p in v] == list(range(1, len(v) + 1)) and [i for i, _ in v] == sorted(i for i, _ in v)
                     for v in je.values())
        ms_alle = zeit(con, alle)
        beispiel = max(je.items(), key=lambda kv: len(kv[1])) if je else (None, [])
        pid, liste = beispiel
        letzte_id = liste[-1][0] if liste else 0
        eins = (f"SELECT count(*) FROM {tab} WHERE projekt_id = ? AND id <= ?")              # Anzeige: id → Nummer
        zurueck = (f"SELECT id FROM {tab} WHERE projekt_id = ? ORDER BY id LIMIT 1 OFFSET ?")  # Befehl: Nummer → id
        ms_eins = zeit(con, eins, (pid, letzte_id), 200) if liste else 0
        ms_zurueck = zeit(con, zurueck, (pid, max(0, len(liste) - 1)), 200) if liste else 0
        bereits = " (nr je Projekt gibt es schon: bogen.nr)" if tab == "bogen" and "nr" in spalten else ""
        print(f"{kurz:3} {tab:10} {len(zeilen):6} Zeilen in {len(je)} Projekten · stabil={stabil} · alle {ms_alle:6.2f} ms"
              f" · id→Nr {ms_eins:5.3f} ms · Nr→id {ms_zurueck:5.3f} ms{bereits}")
        for p, v in sorted(je.items()):
            if p != pid and v:
                print(f"      Projekt {p} ({projekte.get(p)}): {kurz}1 = id {v[0][0]}, {kurz}{len(v)} = id {v[-1][0]}")
    con.close()


if __name__ == "__main__":
    probe(sys.argv[1] if len(sys.argv) > 1 else os.environ.get("AMW_DB") or r"F:\amw\daten\amw.db")
