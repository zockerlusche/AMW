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

Online (A2363): Zum selben Löschen gehört, was im Online-Speicher zum Projekt liegt (Verzeichnis-Eintrag, Ansichten, Briefkasten,
Datei-Zuordnung) – vorher als JSON neben der DB-Sicherung gesichert. Ist der Speicher nicht erreichbar, bleibt der Eintrag online
stehen; die Projektwahl zeigt ihn dann als Rest dieses Rechners und bietet „Reste entfernen“ an (gleiche Abfrage mit dem Namen).
"""
import os
import sqlite3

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
    r = con.execute("SELECT id, name, uid FROM projekt WHERE id = ?", (pid,)).fetchone()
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
            "sperre": sperre(con, pid), "online": online_vorschau(p["uid"]), "rechner": (n := rechner_anzahl()),
            "vorgabe_ueberall": vorgabe_ueberall(n)}


def rechner_anzahl(sp=None):
    """A2363 Punkt 5: wie viele Rechner Projekte online führen (dieser mitgezählt) – bei einem ist „2 = überall“ vorgewählt.
    Fragt den Online-Speicher selbst (das Verzeichnis ist nach einem Neustart noch leer). None = unbekannt (Speicher nicht
    erreichbar und Verzeichnis noch nie gelesen) – dann wird nichts vorgewählt."""
    from . import abgleich, einstellungen
    namen = {x.get("rechner") for x in abgleich.VERZEICHNIS["projekte"] if x.get("rechner")}
    sp = sp or _speicher()
    if sp:
        try:
            namen |= {z[0] for z in sp.ausfuehren([("SELECT DISTINCT rechner FROM projekt WHERE rechner IS NOT NULL", [])])[0] if z[0]}
        except (OSError, ValueError, KeyError, sqlite3.Error):
            if not abgleich.VERZEICHNIS["stand"]:
                return None
    return len(namen | {einstellungen.wert("rechner") or "?"})


def vorgabe_ueberall(anzahl):
    """True/False nur bei bekannter Zahl der Rechner; None (unbekannt) → keine Vorwahl, ohne Wahl (CLI) nur hier."""
    return None if anzahl is None else anzahl <= 1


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


def loeschen(con, pid, von, bestaetigung, ziel=None, ueberall=None):
    """Löscht das Projekt pid ganz aus der Datenbank. bestaetigung: der eingetippte Projektname (genau). ziel: Ort der
    Sicherung (Vorgabe: neben der Datenbank). Rückgabe: Projekt, Sicherung, gelöschte Zeilen je Tabelle, geleerte Verweise,
    Ordner (bleiben), ob der MCP-Schlüssel entfernt wurde. ueberall (A2363 Punkt 5): True = „2 = überall“ (lokal und online),
    False = „1 = nur auf diesem Rechner“ (der Online-Eintrag bleibt); None = Vorgabe – überall, solange es nachweislich nur einen Rechner gibt, sonst nur hier."""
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
    if ueberall is None:
        ueberall = bool(vorgabe_ueberall(rechner_anzahl()))
    try:                                                              # A2363: auch online – gesichert neben der DB-Sicherung
        online = online_loeschen(p["uid"], _online_ziel(sicherung, p["uid"])) if ueberall else {"nur_hier": True}
    except (OSError, ValueError, KeyError, sqlite3.Error) as e:        # lokal ist es weg; was online bleibt, ist ein Rest
        online = {"fehler": str(e)}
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
            "ordner": [o for o in bleibt if o["was"] != "mcp_schluessel"], "mcp_schluessel_entfernt": schluessel,
            "online": online}


# --- Online (A2363) -------------------------------------------------------------------------------------------------------
# Was im Online-Speicher zu einem Projekt gehört: der Verzeichnis-Eintrag, seine Ansichten („<uid>:/api/…“, auch Gespräche),
# „zuletzt gesehen“ und Gesprächs-Wünsche, die Zuordnung der Dateien (die Dateien selbst räumt der Abgleich weg, sobald kein
# Projekt sie mehr nennt) und der Briefkasten des Projekts. Gelöscht wird erst, wenn alles davon als Datei gesichert ist.
REST_ALT_S = 900        # so lange ohne Auffrischung (der Abgleich frischt alle PULS_S = 300 s auf), dann ist ein Eintrag ein Rest


def _online_teile(uid):
    return [("projekt", "uid = ?", [uid]),
            ("ansicht", "substr(weg, 1, ?) = ?", [len(uid) + 1, uid + ":"]),
            ("zustand", "schluessel = ? OR substr(schluessel, 1, ?) = ?", [f"pc_gesehen_utc:{uid}", len(uid) + 11, f"gespraech:{uid}:"]),
            ("datei_projekt", "projekt = ?", [uid]),
            ("eingang", "projekt = ?", [uid])]


def _speicher():
    from . import abgleich
    return abgleich.speicher_aus_zugang()


def online_vorschau(uid, sp=None):
    """Was online zum Projekt liegt: {"verzeichnis": bool, "zeilen": {tabelle: n}} – None ohne Online-Speicher,
    {"fehler": …}, wenn er nicht erreichbar ist (lokal löschen geht trotzdem; was online bleibt, zeigt die Projektwahl als Rest)."""
    sp = sp or _speicher()
    if not sp or not uid:
        return None
    try:
        r = sp.ausfuehren([(f"SELECT count(*) FROM {t} WHERE {w}", a) for t, w, a in _online_teile(uid)])
    except (OSError, ValueError, KeyError, sqlite3.Error) as e:
        return {"fehler": str(e)}
    zeilen = {t: int(x[0][0]) for (t, _, _), x in zip(_online_teile(uid), r) if int(x[0][0])}
    return {"verzeichnis": bool(zeilen.get("projekt")), "zeilen": zeilen}


def online_loeschen(uid, ziel, sp=None):
    """Sichert alles des Projekts aus dem Online-Speicher als JSON-Datei ziel und löscht es dann dort. Ohne Speicher: None.
    Schlägt die Sicherung fehl, bleibt online alles stehen (Ausnahme geht an den Aufrufer)."""
    sp = sp or _speicher()
    if not sp or not uid:
        return None
    teile = _online_teile(uid)
    spalten = sp.ausfuehren([("SELECT name FROM pragma_table_info(?)", [t]) for t, _, _ in teile])
    namen = {t: [z[0] for z in s] for (t, _, _), s in zip(teile, spalten)}
    daten = sp.ausfuehren([(f"SELECT {', '.join(namen[t])} FROM {t} WHERE {w}", a) for t, w, a in teile if namen[t]])
    tabellen, i = {}, 0
    for t, _, _ in teile:
        if namen[t]:
            tabellen[t] = {"spalten": namen[t], "zeilen": daten[i]}
            i += 1
    import json
    with open(ziel, "x", encoding="utf-8") as f:                         # KR17: erst gesichert, dann gelöscht
        json.dump({"uid": uid, "zeit_utc": db.jetzt(), "tabellen": tabellen}, f, ensure_ascii=False)
    sp.ausfuehren([(f"DELETE FROM {t} WHERE {w}", a) for t, w, a in teile if namen[t]])
    from . import abgleich
    abgleich.VERZEICHNIS["projekte"] = [x for x in abgleich.VERZEICHNIS["projekte"] if x.get("uid") != uid]
    return {"sicherung": ziel, "zeilen": {t: len(v["zeilen"]) for t, v in tabellen.items() if v["zeilen"]}}


def _online_ziel(neben, uid, con=None):
    """Datei für die Online-Sicherung: neben der DB-Sicherung, sonst neben der Datenbank (eine freie Nummer – nie überschreiben)."""
    from datetime import datetime
    if neben:
        return os.path.splitext(neben)[0] + "-online.json"
    basis = os.path.join(os.path.dirname(_datei(con)), f"sicherung-online-{uid[:12]}-{datetime.now().strftime('%Y-%m-%d-%H%M')}")
    ziel, n = basis + ".json", 1
    while os.path.exists(ziel):
        n += 1
        ziel = f"{basis}-{n}.json"
    return ziel


def ist_rest(eintrag, rechner, jetzt=None):
    """Ein Verzeichnis-Eintrag dieses Rechners ohne lokales Projekt, der nicht mehr aufgefrischt wird: ein Rest (A2363).
    Wird er noch aufgefrischt, hält ihn eine andere AMW auf demselben PC – dann ist er kein Rest und wird nie angeboten."""
    import time
    if not rechner or eintrag.get("rechner") != rechner:
        return False
    try:
        gesehen = db.utc_lesen(eintrag.get("gesehen_utc")).timestamp()
    except (TypeError, ValueError):
        gesehen = 0
    return (jetzt or time.time()) - gesehen > REST_ALT_S


def rest_entfernen(con, uid, von, bestaetigung, sp=None):
    """Reste eines gelöschten Projekts aus dem Online-Speicher entfernen – nur der Mensch, mit dem Projektnamen bestätigt,
    nur für einen Eintrag dieses Rechners ohne lokales Projekt, der nicht mehr aufgefrischt wird; vorher gesichert."""
    from . import einstellungen
    if not rechte.ist_mensch(von):
        raise kern.AmwFehler("Reste eines Projekts entfernt nur der Mensch (Workbench am PC)")
    sp = sp or _speicher()
    if not sp:
        raise kern.AmwFehler("Kein Online-Speicher eingerichtet")
    if con.execute("SELECT 1 FROM projekt WHERE uid = ?", (uid,)).fetchone():
        raise kern.AmwFehler("Das Projekt gibt es hier noch – löschen über Einstellungen › Projekt")
    spalten = ("uid", "name", "farbe", "rechner", "gesehen_utc")
    z = sp.ausfuehren([(f"SELECT {', '.join(spalten)} FROM projekt WHERE uid = ?", [uid])])[0]
    if not z:
        raise kern.AmwFehler("Diesen Eintrag gibt es online nicht mehr")
    e = dict(zip(spalten, z[0]))
    if not ist_rest(e, einstellungen.wert("rechner")):
        raise kern.AmwFehler(f"{e['name']} ist kein Rest dieses Rechners – nichts entfernt")
    if (bestaetigung or "").strip() != e["name"]:
        raise kern.AmwFehler(f"Zur Bestätigung den Projektnamen genau eintippen: {e['name']}")
    r = online_loeschen(uid, _online_ziel(None, uid, con), sp)
    assert r is not None                                              # Speicher ist da
    return {"projekt": e["name"], "uid": uid, "online": r,
            "text": f"Reste von {e['name']} online entfernt – {sum(r['zeilen'].values())} Zeilen\nSicherung vorher: {r['sicherung']}"}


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
    o = r.get("online")
    if o and o.get("nur_hier"):
        teile.append("Nur auf diesem Rechner gelöscht – der Online-Eintrag bleibt")
    elif o and o.get("fehler"):
        teile.append(f"Online nicht entfernt ({o['fehler']}) – die Projektwahl bietet den Rest zum Entfernen an")
    elif o:
        teile.append(f"Auch online entfernt: {sum(o['zeilen'].values())} Zeilen · Sicherung: {o['sicherung']}")
    return "\n".join(teile)
