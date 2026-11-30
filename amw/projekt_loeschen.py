"""Projekt löschen (A2336, TH177 F6, W2514; G12/KR14, KR17).

Nur der Mensch (--von Entwickler im eigenen Terminal oder die Workbench am PC). Vorher eine vollständige Sicherung der
Datenbank (KR17) – ihr Pfad steht in der Meldung. Bestätigt wird, indem der Mensch den Projektnamen eintippt. Das Projekt
AMW lässt sich nicht löschen; solange ein Lauf des Projekts angemeldet ist oder läuft, auch nicht.

Entfernt wird alles des Projekts aus der Datenbank: jede Zeile mit seiner projekt_id (Lead-Runde: von ihm oder an ihn),
dann – bis nichts mehr dazukommt – jede Zeile, die über einen Fremdschlüssel an einer gelöschten Zeile hängt (Pakete an
Aufgaben, Empfang an Nachrichten, Fassungen an Themen, Herkunft an Läufen …), damit nichts verwaist. Zeilen ANDERER Projekte,
die nur nebenbei auf eine gelöschte Zeile zeigten (eine erlaubte leere Verweis-Spalte), bleiben und verlieren nur den
Verweis. Was zum Rechner gehört (KIs, Modelle, Benutzer, Schirm), bleibt. Die Schutz-Trigger („nie löschen“) ruhen dafür
innerhalb derselben Transaktion und stehen danach unverändert wieder da; vor dem Abschluss prüft foreign_key_check, dass
keine neue Verletzung entstanden ist – sonst wird nichts geändert.

Auf der Platte bleibt alles: Projektordner und Dokument-Ablage werden nur angezeigt. Nur die Schlüsseldatei des MCP-Servers
(%LOCALAPPDATA%\\amw\\mcp\\<projekt>.schluessel) fällt weg – sonst nähme ein späteres Projekt gleichen Namens den alten
Schlüssel an.
"""
import os

from . import db, kern, rechte

GESCHUETZT = ("amw",)                                 # Namen (klein), die sich nie löschen lassen
LAUF_OFFEN = ("angemeldet", "laeuft")
PROJEKT_SPALTEN = ("projekt_id", "von_projekt_id", "an_projekt_id")   # runde: von ihm oder an ihn


def _tabellen(con):
    return [r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
                                      " ORDER BY name")]


def _spalten(con, t):
    return {r[1]: bool(r[3]) for r in con.execute(f'PRAGMA table_info("{t}")')}


def _verweise(con, tabellen):
    """(tabelle, spalte, eltern, zielspalte, pflicht) für jeden Fremdschlüssel."""
    aus = []
    for t in tabellen:
        pflicht = _spalten(con, t)
        for fk in con.execute(f'PRAGMA foreign_key_list("{t}")').fetchall():
            aus.append((t, fk[3], fk[2], fk[4] or "id", pflicht.get(fk[3], False)))
    return aus


def _projekt(con, pid):
    r = con.execute("SELECT id, name FROM projekt WHERE id = ?", (pid,)).fetchone()
    if not r:
        raise kern.AmwFehler(f"Projekt {pid} gibt es nicht")
    return r


def _plan(con, pid):
    """Was weg muss und welche Verweise anderer Zeilen leer werden – nur lesen. Rückgabe: (weg, leer) mit
    weg = {tabelle: {rowid}}, leer = {(tabelle, spalte): {rowid}}."""
    tabellen = _tabellen(con)
    spalten = {t: _spalten(con, t) for t in tabellen}
    verweise = _verweise(con, tabellen)
    weg = {t: set() for t in tabellen}
    weg["projekt"] = {pid}
    for t in tabellen:
        for s in PROJEKT_SPALTEN:
            if t != "projekt" and s in spalten[t]:
                weg[t] |= {r[0] for r in con.execute(f'SELECT rowid FROM "{t}" WHERE "{s}" = ?', (pid,))}
    eigen = {t for t in tabellen if any(s in spalten[t] for s in PROJEKT_SPALTEN)}   # gehört über eine eigene Spalte einem Projekt
    mit_pflicht = {t for t, _, _, _, p in verweise if p}
    leer = {}
    while True:
        neu = 0
        for t, spalte, eltern, ziel, pflicht in verweise:
            if not weg[eltern] or t == "projekt":
                continue
            werte = _werte(con, eltern, ziel, weg[eltern])
            if not werte:
                continue
            treffer = _zeilen_mit(con, t, spalte, werte) - weg[t]
            if not treffer:
                continue
            # Pflicht-Verweis: die Zeile hängt daran → weg. Erlaubt leer: in einer Tabelle mit eigener Projekt-Spalte (die Zeile
            # gehört einem anderen Projekt) oder mit einem anderen Pflicht-Verweis (sie hängt woanders) bleibt sie, nur der Verweis
            # wird leer; sonst (z. B. paket.aufgabe_id) hängt sie an nichts mehr → weg.
            if pflicht or (t not in eigen and t not in mit_pflicht):
                weg[t] |= treffer
                neu += len(treffer)
            else:
                leer.setdefault((t, spalte), set()).update(treffer)
        if not neu:
            break
    leer = {k: v - weg[k[0]] for k, v in leer.items()}
    return {t: v for t, v in weg.items() if v}, {k: v for k, v in leer.items() if v}


def _werte(con, t, spalte, rowids):
    """Werte der Zielspalte für diese Zeilen (INTEGER PRIMARY KEY ist die rowid selbst)."""
    if any(r[1] == spalte and r[5] == 1 and (r[2] or "").upper() == "INTEGER" for r in con.execute(f'PRAGMA table_info("{t}")')):
        return set(rowids)
    return _hole(con, t, spalte, rowids)


def _hole(con, t, spalte, rowids):
    aus, liste = set(), list(rowids)
    for i in range(0, len(liste), 500):
        teil = liste[i:i + 500]
        aus |= {r[0] for r in con.execute(f'SELECT "{spalte}" FROM "{t}" WHERE rowid IN ({",".join("?" * len(teil))})', teil)}
    return aus - {None}


def _zeilen_mit(con, t, spalte, werte):
    aus, liste = set(), list(werte)
    for i in range(0, len(liste), 500):
        teil = liste[i:i + 500]
        aus |= {r[0] for r in con.execute(f'SELECT rowid FROM "{t}" WHERE "{spalte}" IN ({",".join("?" * len(teil))})', teil)}
    return aus


def vorschau(con, pid):
    """Was ein Löschen träfe – ohne etwas zu ändern: Zeilen je Tabelle, geleerte Verweise anderer Projekte, Ordner."""
    p = _projekt(con, pid)
    weg, leer = _plan(con, pid)
    return {"projekt": p["name"], "id": p["id"], "zeilen": {t: len(v) for t, v in sorted(weg.items())},
            "geleert": {f"{t}.{s}": len(v) for (t, s), v in sorted(leer.items())}, "ordner": ordner(con, pid),
            "sperre": sperre(con, pid)}


def ordner(con, pid):
    """Was auf der Platte bleibt (wird nur angezeigt)."""
    from . import dokumente, mcp_schluessel
    name = _projekt(con, pid)["name"]
    aus = []
    if kern.projekt_ordner(con, pid):
        aus.append({"was": "projektordner", "pfad": kern.projekt_ordner(con, pid)})
    try:
        aus.append({"was": "dokumente", "pfad": dokumente.ordner()})   # gemeinsame Ablage (nach Inhalt) – andere Projekte nutzen sie mit
    except Exception:                                   # noqa: BLE001 – nur Anzeige
        pass
    if os.path.exists(mcp_schluessel.pfad(name)):
        aus.append({"was": "mcp_schluessel", "pfad": mcp_schluessel.pfad(name)})
    return aus


def sperre(con, pid):
    """Grund, warum das Projekt (jetzt) nicht löschbar ist – oder None."""
    p = _projekt(con, pid)
    if p["name"].strip().lower() in GESCHUETZT:
        return f"Das Projekt {p['name']} lässt sich nicht löschen"
    n = con.execute(f"SELECT count(*) FROM lauf WHERE projekt_id = ? AND status IN ({','.join('?' * len(LAUF_OFFEN))})",
                    (pid, *LAUF_OFFEN)).fetchone()[0]
    if n:
        return f"{n} Lauf/Läufe von {p['name']} angemeldet oder laufend – erst abwarten oder abbrechen"
    return None


def _datei(con):
    r = con.execute("PRAGMA database_list").fetchall()
    return next((x[2] for x in r if x[1] == "main"), None) or db.db_pfad()


def loeschen(con, pid, von, bestaetigung, ziel=None):
    """Löscht das Projekt pid ganz aus der Datenbank. bestaetigung: der eingetippte Projektname (genau). ziel: Ort der
    Sicherung (Vorgabe: neben der Datenbank). Rückgabe: Projekt, Sicherung, gelöschte Zeilen je Tabelle, geleerte Verweise,
    Ordner (bleiben), ob der MCP-Schlüssel entfernt wurde."""
    if not rechte.ist_mensch(von):
        raise kern.AmwFehler("Ein Projekt löscht nur der Mensch (Workbench am PC oder --von Entwickler im eigenen Terminal)")
    p = _projekt(con, pid)
    grund = sperre(con, pid)
    if grund:
        raise kern.AmwFehler(grund)
    if (bestaetigung or "").strip() != p["name"]:
        raise kern.AmwFehler(f"Zur Bestätigung den Projektnamen genau eintippen: {p['name']}")
    if con.execute("SELECT count(*) FROM projekt").fetchone()[0] < 2:
        raise kern.AmwFehler("Das einzige Projekt lässt sich nicht löschen")
    bleibt = ordner(con, pid)
    sicherung = db.sichern(ziel, pfad=_datei(con))                     # KR17: vorher – schlägt sie fehl, bleibt alles
    with db.schreiben(con):
        weg, leer = _plan(con, pid)                                    # in der Sperre neu: nichts kommt dazwischen
        vorher = {tuple(r) for r in con.execute("PRAGMA foreign_key_check")}
        con.execute("PRAGMA defer_foreign_keys = ON")
        trigger = con.execute("SELECT name, sql FROM sqlite_master WHERE type = 'trigger'").fetchall()
        for name, _ in trigger:
            con.execute(f'DROP TRIGGER "{name}"')
        for (t, spalte), rowids in leer.items():
            _je_teil(con, f'UPDATE "{t}" SET "{spalte}" = NULL WHERE rowid IN ({{}})', rowids)
        for t, rowids in weg.items():
            _je_teil(con, f'DELETE FROM "{t}" WHERE rowid IN ({{}})', rowids)
        for _, sql in trigger:
            con.execute(sql)
        kaputt = sorted({tuple(r) for r in con.execute("PRAGMA foreign_key_check")} - vorher)
        if kaputt:
            raise kern.AmwFehler(f"Löschen abgebrochen, nichts geändert – Fremdschlüssel verletzt {kaputt[:3]}")
    schluessel = False
    for o in bleibt:
        if o["was"] == "mcp_schluessel":
            try:
                os.remove(o["pfad"])
                schluessel = True
            except OSError:
                pass
    return {"projekt": p["name"], "id": p["id"], "sicherung": sicherung,
            "zeilen": {t: len(v) for t, v in sorted(weg.items())}, "geleert": {f"{t}.{s}": len(v) for (t, s), v in sorted(leer.items())},
            "ordner": [o for o in bleibt if o["was"] != "mcp_schluessel"], "mcp_schluessel_entfernt": schluessel}


def _je_teil(con, sql, rowids):
    liste = sorted(rowids)
    for i in range(0, len(liste), 500):
        teil = liste[i:i + 500]
        con.execute(sql.format(",".join("?" * len(teil))), teil)


def meldung(r):
    """Ein Text für CLI und Workbench."""
    n = sum(r["zeilen"].values())
    teile = [f"Projekt {r['projekt']} gelöscht – {n} Zeilen in {len(r['zeilen'])} Tabellen", f"Sicherung vorher: {r['sicherung']}"]
    if r["geleert"]:
        teile.append("Verweise anderer Projekte geleert: " + ", ".join(f"{k} {v}" for k, v in r["geleert"].items()))
    for o in r["ordner"]:
        was = {"projektordner": "Projektordner bleibt", "dokumente": "Dokument-Ablage bleibt"}.get(str(o["was"])) or str(o["was"])
        teile.append(f"{was}: {o['pfad']}")
    if r["mcp_schluessel_entfernt"]:
        teile.append("MCP-Schlüssel des Projekts entfernt")
    return "\n".join(teile)
