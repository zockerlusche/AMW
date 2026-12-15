"""Umzug der Text-Verweise in die Verknüpfungen (A2928, TH200): einmalig, nur auf Kommando.

Heute stehen die Themen eines Meilensteins als Text-Verweis „TH…“ in seinem Ziel oder Titel (so legt sie der Grobplan an,
feinplanung.themen_der), die eines Arbeitsgangs als Verweis-Ereignisse (themen.verweise_protokoll). Der Umzug überträgt sie in die
Verknüpfungstabellen bogen_thema und aufgabe_thema (A2922, amw/verknuepfung.py) – dieses Modul legt kein Schema an.

Ablauf von umziehen():
1. vorher die Datenbank sichern (db.sichern, KR17) – ohne Sicherung kein Umzug;
2. eindeutige Verweise verknüpfen (vorhandene Verknüpfungen bleiben, wie sie sind). Die Stufe eines neuen Meilensteins zählt je
   Thema in der Reihenfolge der Meilensteine weiter (B1);
3. Unklares wird nicht geraten, sondern kommt als Entscheidungskarte (Frage mit Optionen an den Lead) in die Fragen – je
   Meilenstein bzw. Arbeitsgang eine, nur für nicht abgeschlossene, und nie doppelt, solange die gleiche Karte offen ist.
   Unklar ist: ein Verweis auf ein Thema, das es in diesem Projekt nicht gibt, und ein Arbeitsgang mit Themen-Verweis, der zu
   keinem Meilenstein gehört (B4: ohne Meilenstein kein Thema);
4. offene Arbeitsgänge ohne aufgabe_thema-Zeile (A3028, TH200 M2): mit Meilenstein bekommen sie dessen Themen (bogen_thema) über
   bezug_erben.zuordnen, ohne solche Themen das Auffang-Thema „gilt für alle“; ohne Meilenstein kommt eine Entscheidungskarte
   (B4). Fertiges und Verworfenes bleibt unangetastet. Die Ausgabe nennt die Anzahl je Projekt;
5. danach den Status neu berechnen (status_abgleich.runde).

Kommando: python -m amw.umzug_verweise [--db <amw.db>] [--projekt N] – ohne --projekt alle Projekte. Nichts ruft den Umzug von
selbst auf.
"""
import argparse
import re
import sys

from . import bezug_erben, db, kern, status_abgleich, themen, verknuepfung

VON = "AMW"
_TH = re.compile(r"\bTH(\d+)\b")
ABGESCHLOSSEN_BOGEN = ("fertig", "verworfen")
ABGESCHLOSSEN_AUFGABE = ("fertig", "verworfen")


def _themen_des_projekts(con, pid):
    return {r[0] for r in con.execute("SELECT id FROM thema WHERE projekt_id = ?", (pid,))}


def _verweise_meilenstein(b):
    """TH-Nummern im Ziel und Titel des Meilensteins, in der Reihenfolge des Auftretens, ohne Doppelte."""
    return list(dict.fromkeys(int(t) for t in _TH.findall(" ".join(str(b[k] or "") for k in ("ziel", "titel")))))


def plan(con, pid):
    """Was der Umzug täte – nur lesend. Rückgabe: {"meilensteine": [(bogen_id, thema_id)], "arbeitsgaenge": [(aufgabe_id,
    thema_id)], "unklar": [{"art": "meilenstein"|"arbeitsgang", "nr", "titel", "status", "themen": [...], "grund"}]}."""
    vorhanden = _themen_des_projekts(con, pid)
    aus = {"meilensteine": [], "arbeitsgaenge": [], "unklar": []}
    for b in con.execute("SELECT id, nr, titel, ziel, status FROM bogen WHERE projekt_id = ? ORDER BY nr, id", (pid,)).fetchall():
        fehlt = []
        for t in _verweise_meilenstein(b):
            if t not in vorhanden:
                fehlt.append(t)
            elif not con.execute("SELECT 1 FROM bogen_thema WHERE bogen_id = ? AND thema_id = ?", (b["id"], t)).fetchone():
                aus["meilensteine"].append((b["id"], t))
        if fehlt:
            aus["unklar"].append({"art": "meilenstein", "nr": b["id"], "titel": b["titel"], "status": b["status"], "themen": fehlt,
                                  "grund": "gibt_es_nicht", "anzeige": f"M{b['nr']}"})
    protokoll = themen.verweise_protokoll(con, pid)          # A3013: verweise() liest jetzt die Verknüpfung – hier zählt das Protokoll
    for a in con.execute("SELECT id, titel, status, bogen_id FROM aufgabe WHERE projekt_id = ? ORDER BY id", (pid,)).fetchall():
        tids = protokoll.get(a["id"], [])
        if not tids:
            continue
        fehlt = [t for t in tids if t not in vorhanden]
        if fehlt:
            aus["unklar"].append({"art": "arbeitsgang", "nr": a["id"], "titel": a["titel"], "status": a["status"], "themen": fehlt,
                                  "grund": "gibt_es_nicht", "anzeige": f"A{a['id']}"})
        da = [t for t in tids if t in vorhanden]
        if da and a["bogen_id"] is None:
            aus["unklar"].append({"art": "arbeitsgang", "nr": a["id"], "titel": a["titel"], "status": a["status"], "themen": da,
                                  "grund": "ohne_meilenstein", "anzeige": f"A{a['id']}"})
            continue
        for t in da:
            if not con.execute("SELECT 1 FROM aufgabe_thema WHERE aufgabe_id = ? AND thema_id = ?", (a["id"], t)).fetchone():
                aus["arbeitsgaenge"].append((a["id"], t))
    return aus


def _stufen(con, neue):
    """Stufe je neuer Meilenstein-Verknüpfung: je Thema nach der höchsten vorhandenen weiter, in der Reihenfolge der Meilensteine."""
    naechste, aus = {}, {}
    for bid, tid in neue:                                    # neue kommen schon nach nr sortiert
        if tid not in naechste:
            naechste[tid] = (con.execute("SELECT max(stufe) FROM bogen_thema WHERE thema_id = ?", (tid,)).fetchone()[0] or 0) + 1
        aus[(bid, tid)] = naechste[tid]
        naechste[tid] += 1
    return aus


def _karte(u):
    """(kurz, worum, optionen, empfehlung) der Entscheidungskarte zu einem unklaren Eintrag."""
    ths = ", ".join(f"TH{t}" for t in u["themen"])
    wer = f"{u['anzeige']} „{u['titel']}“"
    if u["grund"] == "gibt_es_nicht":
        kurz = f"Umzug der Text-Verweise: {wer} verweist auf {ths} – gibt es in diesem Projekt nicht. Wie weiter?"
        worum = ("Beim Umzug der Text-Verweise in die Verknüpfungen (A2928) ließ sich der Verweis keinem Thema dieses Projekts "
                 "zuordnen. Er wurde nicht verknüpft.")
        optionen = [("A", "Verweis nicht übernehmen"), ("B", "Ein anderes Thema verknüpfen (Nummer als Antwort nennen)")]
    elif u["grund"] == "ohne_thema":
        kurz = f"Umzug der Text-Verweise: {wer} hat kein Thema und gehört zu keinem Meilenstein. Wie weiter?"
        worum = ("Beim Zuordnen offener Arbeitsgänge ohne Thema (A3028): ein Arbeitsgang bekommt ein Thema nur über seinen "
                 "Meilenstein (B4). Er wurde nicht zugeordnet.")
        optionen = [("A", "Einem Meilenstein zuordnen (Meilenstein als Antwort nennen)"), ("B", "Ohne Thema lassen")]
    else:
        kurz = f"Umzug der Text-Verweise: {wer} verweist auf {ths}, gehört aber zu keinem Meilenstein. Wie weiter?"
        worum = ("Beim Umzug der Text-Verweise in die Verknüpfungen (A2928): ein Arbeitsgang bekommt ein Thema nur über seinen "
                 "Meilenstein (B4). Der Verweis wurde nicht verknüpft.")
        optionen = [("A", "Verweis nicht übernehmen"), ("B", "Einem Meilenstein zuordnen, dann verknüpfen (Meilenstein als Antwort nennen)")]
    return kurz, worum, optionen, None


def _karte_offen(con, pid, kurz):
    return con.execute("SELECT 1 FROM frage WHERE projekt_id = ? AND kurz = ? AND status = 'offen' LIMIT 1", (pid, kurz)).fetchone()


def _sichern(con):
    datei = next((r[2] for r in con.execute("PRAGMA database_list") if r[1] == "main"), "")
    if not datei:
        raise kern.AmwFehler("Umzug der Text-Verweise: die Datenbank hat keine Datei – ohne Sicherung kein Umzug")
    return db.sichern(pfad=datei)


def _offene_zuordnen(con, pid, von, fragen):
    """A3028: offene Arbeitsgänge ohne aufgabe_thema-Zeile – mit Meilenstein erben sie dessen Themen (sonst „gilt für alle“), ohne
    Meilenstein kommt eine Karte. Rückgabe: [(aufgabe_id, [thema_id])]; neue Karten werden an fragen angehängt."""
    zugeordnet = []
    protokoll = themen.verweise_protokoll(con, pid)
    offene = con.execute(
        "SELECT id, titel, status, bogen_id FROM aufgabe WHERE projekt_id = ? AND status NOT IN (?, ?) "
        "AND NOT EXISTS (SELECT 1 FROM aufgabe_thema x WHERE x.aufgabe_id = aufgabe.id) ORDER BY id",
        (pid, *ABGESCHLOSSEN_AUFGABE)).fetchall()
    for a in offene:
        if a["bogen_id"] is None:
            if protokoll.get(a["id"]):
                continue                                     # trägt schon die Karte „ohne Meilenstein“ aus plan()
            kurz, worum, optionen, empfehlung = _karte({"nr": a["id"], "titel": a["titel"], "themen": [], "grund": "ohne_thema",
                                                         "anzeige": f"A{a['id']}"})
            if not _karte_offen(con, pid, kurz):
                fragen.append(kern.frage_neu(con, pid, von, "tl", kurz, optionen, empfehlung=empfehlung, worum=worum,
                                             grund="A3028: Ohne Meilenstein kein Thema (B4) – das wird entschieden.",
                                             aufgabe_id=a["id"], pruefen=False))
            continue
        tids = bezug_erben.zuordnen(con, pid, von, a["id"], bezug_erben.meilenstein_themen(con, a["bogen_id"]))
        if tids:
            zugeordnet.append((a["id"], tids))
    return zugeordnet


def _projekt_umziehen(con, pid, von):
    p = plan(con, pid)
    stufen = _stufen(con, p["meilensteine"])
    for bid, tid in p["meilensteine"]:
        verknuepfung.meilenstein_verknuepfen(con, bid, tid, von, stufe=stufen[(bid, tid)])
    for aid, tid in p["arbeitsgaenge"]:
        verknuepfung.arbeitsgang_verknuepfen(con, aid, tid, von)
    fragen, ohne_karte = [], []
    for u in p["unklar"]:
        fertig = ABGESCHLOSSEN_BOGEN if u["art"] == "meilenstein" else ABGESCHLOSSEN_AUFGABE
        if u["status"] in fertig:
            ohne_karte.append(u)
            continue
        kurz, worum, optionen, empfehlung = _karte(u)
        if _karte_offen(con, pid, kurz):
            continue
        fragen.append(kern.frage_neu(con, pid, von, "tl", kurz, optionen, empfehlung=empfehlung, worum=worum,
                                     grund="A2928: Unklares wird nicht geraten, sondern entschieden.",
                                     aufgabe_id=u["nr"] if u["art"] == "arbeitsgang" else None, pruefen=False))
    zugeordnet = _offene_zuordnen(con, pid, von, fragen)
    status = status_abgleich.runde(con, pid)
    return {"meilensteine": p["meilensteine"], "arbeitsgaenge": p["arbeitsgaenge"], "fragen": fragen,
            "ohne_karte": ohne_karte, "zugeordnet": zugeordnet, "status": status}


def umziehen(con, pid=None, von=VON):
    """Der Umzug: erst sichern, dann je Projekt (pid oder alle) verknüpfen, Unklares als Entscheidungskarte, danach Status neu
    berechnen. Rückgabe: {"sicherung": Pfad, "projekte": {pid: {"meilensteine", "arbeitsgaenge", "fragen", "ohne_karte",
    "status"}}}."""
    if pid is not None and not con.execute("SELECT 1 FROM projekt WHERE id = ?", (pid,)).fetchone():
        raise kern.AmwFehler(f"Projekt {pid} gibt es nicht")
    sicherung = _sichern(con)                                 # KR17: vor jeder Änderung
    pids = [pid] if pid is not None else [r[0] for r in con.execute("SELECT id FROM projekt ORDER BY id")]
    return {"sicherung": sicherung, "projekte": {p: _projekt_umziehen(con, p, von) for p in pids}}


def main(argv=None):
    for strom in (sys.stdout, sys.stderr):                     # wie amw-cli: „→“ gibt es in cp1252 nicht
        try:
            strom.reconfigure(encoding="utf-8")                # type: ignore[union-attr]
        except AttributeError:
            pass
    ap = argparse.ArgumentParser(prog="python -m amw.umzug_verweise",
                                 description="Text-Verweise auf Themen in die Verknüpfungen übernehmen (sichert vorher)")
    ap.add_argument("--db", default=None, help="Datenbank (Vorgabe: die der AMW)")
    ap.add_argument("--projekt", type=int, default=None, help="nur dieses Projekt (Vorgabe: alle)")
    a = ap.parse_args(argv)
    try:
        con = db.verbinde(a.db)
    except (FileNotFoundError, db.LiveSchutz) as e:
        print(f"Fehler: {e}")
        return 1
    try:
        aus = umziehen(con, a.projekt)
    except (kern.AmwFehler, db.LiveSchutz) as e:
        print(f"Fehler: {e}")
        return 1
    finally:
        con.close()
    print(f"Sicherung: {aus['sicherung']}")
    for p, r in aus["projekte"].items():
        print(f"Projekt {p}: {len(r['meilensteine'])} Meilenstein-, {len(r['arbeitsgaenge'])} Arbeitsgang-Verknüpfung(en), "
              f"{len(r['zugeordnet'])} offene(r) Arbeitsgang/-gänge ohne Thema zugeordnet, {len(r['fragen'])} Entscheidungskarte(n)" + (f" ({', '.join(f'F{f}' for f in r['fragen'])})" if r["fragen"] else "")
              + (f", {len(r['ohne_karte'])} unklar bei Abgeschlossenem" if r["ohne_karte"] else "")
              + f", Status neu berechnet: {len(r['status'])} korrigiert")
    return 0


if __name__ == "__main__":
    sys.exit(main())
