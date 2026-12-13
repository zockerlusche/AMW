"""A2911: Frist-Weg für hängende Abnahmen.

Ein hängender Punkt der Abnahme eines Meilensteins (auch „nicht prüfbar“) bekommt Grund, Verantwortlichen und Frist – alle drei
Pflicht. Ist die Frist abgelaufen und der Punkt noch offen, entsteht eine Frage an den Menschen (einmal je Punkt und Frist). Die Karte
zur Abnahme erscheint erst, wenn nichts mehr offen ist. Einen Weg „Trotzdem selbst entscheiden“ gibt es nicht: ein Punkt ist erst
weg, wenn er erledigt ist.

Ereignisse (plan_ereignis, Text JSON, bogen_id = Meilenstein):
  abnahme_haengt           {"punkt", "grund", "verantwortlich", "frist_utc"}   – der letzte Eintrag je Punkt gilt
  abnahme_haengt_erledigt  {"punkt"}
  abnahme_frist_frage      {"punkt", "frist_utc", "frage"}                       – einmal je Punkt und Frist
"""
import json

from . import db, kern

HAENGT, ERLEDIGT, FRAGE = "abnahme_haengt", "abnahme_haengt_erledigt", "abnahme_frist_frage"


def _ereignis(con, pid, von, art, bid, **werte):
    return db.einfuegen(con, "plan_ereignis", projekt_id=pid, zeit_utc=db.jetzt(), von=von, art=art, bogen_id=bid,
                        text=json.dumps(werte, ensure_ascii=False))


def _bogen(con, pid, bid):
    b = con.execute("SELECT * FROM bogen WHERE id = ? AND projekt_id = ?", (bid, pid)).fetchone()
    if not b:
        raise kern.AmwFehler("Diesen Meilenstein gibt es in diesem Projekt nicht")
    return b


def _text(wert, was):
    t = (wert or "").strip() if isinstance(wert, str) else ""
    if not t:
        raise kern.AmwFehler(f"Hängender Punkt: {was} fehlt")
    return t


def haengen(con, pid, von, bid, punkt, grund, verantwortlich, frist_utc):
    """Einen Punkt der Abnahme als hängend eintragen – Grund, Verantwortlicher und Frist (UTC) sind Pflicht. Ein neuer Eintrag zum
    selben Punkt ersetzt den alten (z. B. neue Frist). Rückgabe: id des Ereignisses."""
    _bogen(con, pid, bid)
    punkt, grund, verantwortlich = _text(punkt, "Punkt"), _text(grund, "Grund"), _text(verantwortlich, "Verantwortlicher")
    try:
        frist = db.utc_lesen(frist_utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    except ValueError:
        raise kern.AmwFehler(f"Hängender Punkt: Frist „{frist_utc}“ ist keine UTC-Zeit") from None
    with db.schreiben(con):
        return _ereignis(con, pid, von, HAENGT, bid, punkt=punkt, grund=grund, verantwortlich=verantwortlich, frist_utc=frist)


def erledigen(con, pid, von, bid, punkt):
    """Der Punkt hängt nicht mehr. Fehler, wenn er nicht offen ist."""
    _bogen(con, pid, bid)
    punkt = _text(punkt, "Punkt")
    if punkt not in {p["punkt"] for p in offen(con, bid)}:
        raise kern.AmwFehler(f"Punkt „{punkt}“ hängt nicht")
    with db.schreiben(con):
        return _ereignis(con, pid, von, ERLEDIGT, bid, punkt=punkt)


def offen(con, bid):
    """Die offenen Punkte des Meilensteins: [{punkt, grund, verantwortlich, frist_utc, seit_utc, von}] in der Reihenfolge des Eintrags."""
    stand = {}
    for r in con.execute("SELECT zeit_utc, von, art, text FROM plan_ereignis WHERE bogen_id = ? AND art IN (?, ?) ORDER BY id",
                         (bid, HAENGT, ERLEDIGT)):
        w = json.loads(r["text"] or "{}")
        stand.pop(w.get("punkt"), None)
        if r["art"] == HAENGT:
            stand[w["punkt"]] = {**w, "seit_utc": r["zeit_utc"], "von": r["von"]}
    return list(stand.values())


def karte_zeigen(con, bid):
    """Erscheint die Karte zur Abnahme? Nur, wenn nichts mehr offen ist."""
    return not offen(con, bid)


def _gefragt(con, bid):
    return {(w.get("punkt"), w.get("frist_utc")) for w in
            (json.loads(r[0] or "{}") for r in con.execute("SELECT text FROM plan_ereignis WHERE bogen_id = ? AND art = ?", (bid, FRAGE)))}


def runde(con, pid, jetzt=None):
    """Je offenem Punkt mit abgelaufener Frist: eine Frage an den Menschen – einmal je Punkt und Frist. Rückgabe: [Frage-ids]."""
    jetzt_s = db.utc_sek(jetzt or db.jetzt())
    neu = []
    for b in con.execute("SELECT DISTINCT b.* FROM bogen b JOIN plan_ereignis e ON e.bogen_id = b.id WHERE b.projekt_id = ? AND e.art = ?"
                         " ORDER BY b.id", (pid, HAENGT)).fetchall():
        schon = _gefragt(con, b["id"])
        for p in offen(con, b["id"]):
            if db.utc_sek(p["frist_utc"]) > jetzt_s or (p["punkt"], p["frist_utc"]) in schon:
                continue
            fid = kern.frage_neu(con, pid, "AMW", "entwickler",
                                 f"M{b['nr']} „{b['titel'][:60]}“: Abnahme hängt – Frist für „{p['punkt'][:60]}“ ist abgelaufen", [],
                                 worum=(f"Punkt: {p['punkt']}\nGrund: {p['grund']}\nVerantwortlich: {p['verantwortlich']}\n"
                                        f"Frist: {p['frist_utc']}\nDie Karte zur Abnahme erscheint erst, wenn nichts mehr offen ist."),
                                 pruefen=False)
            with db.schreiben(con):
                _ereignis(con, pid, "AMW", FRAGE, b["id"], punkt=p["punkt"], frist_utc=p["frist_utc"], frage=fid)
            neu.append(fid)
    return neu
