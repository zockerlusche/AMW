"""Thema abgelöst oder zurückgezogen (A2931, TH200 D „Änderungen“: ganz ungültig → abgelöst/zurückgezogen, stößt den Planer an).

Das Thema bekommt den Zustand in thema.status (Schema 44, amw/schema.sql + migration_44.sql über db.migrieren, das vorher sichert,
KR17); wer, wann und warum steht als Themen-Ereignis im Verlauf. Nichts wird gelöscht, nichts still überschrieben. Dieses Modul legt
kein Schema an. Rücknahme (wieder aktiv) gibt es nicht (KR10).

Betroffen sind die Meilensteine und Arbeitsgänge, die über bogen_thema/aufgabe_thema (A2922) am Thema hängen – Text-Verweise „TH…“
im Ziel zieht erst A2928 in die Verknüpfungen um. „Lebt“ heißt: hängt noch an einem aktiven Thema.
- Arbeitsgang, der nur noch an abgelösten/zurückgezogenen Themen hängt: wartend/blockiert → verworfen (Beleg: das Thema-Ereignis);
  laufend → baut zu Ende, dazu EINE Frage an den Lead (mit Empfehlung „zu Ende bauen“).
- Meilenstein, der nur noch an solchen Themen hängt und nicht fertig ist → verworfen (planung.bogen_status, automatik), mit allen
  seinen offenen Arbeitsgängen wie oben. Fertig oder schon verworfen → nie angefasst.
- Meilenstein mit einem weiteren aktiven Thema – Folgen je Stand (TH200): noch nicht fein geplant → nichts (geplant wird später mit
  dem neuen Stand); fein geplant, nicht gestartet → der Feinplaner plant neu; läuft (auch: wartet auf Abnahme) → Feinplaner mit
  Nacharbeit (Nachtrag); die Arbeitsgänge des Themas sind schon oben behandelt, die übrigen laufen weiter. Planer = Feinplaner,
  nie der Themen-Planer – A3075: EIN Anstoß für alle betroffenen Meilensteine zusammen (feinplanung.folgen_anstossen).
"""
from . import db, feinplanung, kern, planung, rechte, themen, verknuepfung

ARTEN = {"abgeloest": "abgelöst", "zurueckgezogen": "zurückgezogen"}
OFFEN_WARTEND = ("wartet", "blockiert")


def _lebt(con, tabelle, spalte, nr):
    """Hängt Meilenstein/Arbeitsgang nr noch an einem aktiven Thema?"""
    return bool(con.execute(f"SELECT 1 FROM {tabelle} v JOIN thema t ON t.id = v.thema_id WHERE v.{spalte} = ? AND t.status = 'aktiv'"
                            " LIMIT 1", (nr,)).fetchone())


def _fein_geplant(con, pid, bid):
    return feinplanung._hat_pakete(con, bid) or any(bid in (e.get("boegen") or [])
                                                     for e in feinplanung._ereignisse(con, pid, feinplanung.ENTWURF))


def setzen(con, pid, von, thema, art, grund, durch=None):
    """Thema (Nummer oder Name) als abgelöst bzw. zurückgezogen kennzeichnen – der Mensch oder der Lead, mit Grund – und die Folgen
    ziehen. abgelöst kann ein ablösendes Thema durch nennen (aktiv, im selben Projekt). Rückgabe: was geschah (dict)."""
    if art not in ARTEN:
        raise kern.AmwFehler("Art: abgeloest | zurueckgezogen")
    if not rechte.mensch_oder_lead(con, pid, von):
        raise kern.AmwFehler(f"Ein Thema {ARTEN[art]} setzen: nur der Mensch oder der Lead")
    grund = (grund or "").strip()
    if not grund:
        raise kern.AmwFehler(f"Thema {ARTEN[art]}: der Grund gehört dazu")
    t = themen.finden(con, pid, thema)
    if t["status"] != "aktiv":
        raise kern.AmwFehler(f"TH{t['id']} ist schon {ARTEN[t['status']]}")
    nach = None
    if durch is not None:
        if art != "abgeloest":
            raise kern.AmwFehler("Ein ablösendes Thema gibt es nur bei „abgelöst“")
        nach = themen.finden(con, pid, durch)
        if nach["id"] == t["id"] or nach["status"] != "aktiv":
            raise kern.AmwFehler(f"TH{nach['id']} kann TH{t['id']} nicht ablösen – es muss ein anderes, aktives Thema sein")
    tid = t["id"]
    with db.schreiben(con):
        con.execute("UPDATE thema SET status = ?, abgeloest_durch = ? WHERE id = ?", (art, nach["id"] if nach else None, tid))
        themen._ereignis(con, pid, von, art, tid, grund=grund, **({"durch": nach["id"]} if nach else {}))
        eid = con.execute("SELECT max(id) FROM plan_ereignis WHERE projekt_id = ? AND art = ?", (pid, themen.EREIGNIS[art])).fetchone()[0]
    return {"thema": tid, "art": art, **folgen(con, pid, tid, f"TH{tid} {ARTEN[art]} (Ereignis {eid}): {grund}")}


def _arbeitsgang(con, pid, aid, beleg, aus):
    a = con.execute("SELECT status FROM aufgabe WHERE id = ?", (aid,)).fetchone()
    if a["status"] in OFFEN_WARTEND:
        kern.aufgabe_status(con, pid, "AMW", aid, "verworfen", beleg=beleg, automatik=True)
        aus["verworfen"].append(aid)
    elif a["status"] == "laeuft":
        aus["laufen_zu_ende"].append(aid)


def meilenstein_folgen(con, pid, bid, status):
    """Folge je Stand (TH200) für einen offenen Meilenstein, der an einem geänderten, weiter gültigen Thema hängt – EIN Weg für das
    Ablösen hier und die Freigabe einer Fassung (themen.nach_freigabe, A2950). Stößt selbst nichts an: die Aufrufer sammeln und
    stoßen EINMAL für alle an (feinplanung.folgen_anstossen, A3075). Rückgabe: "nichts" | "nacharbeit" | "neu_geplant"."""
    if status == "zurueckgestellt":                                            # angehalten (A2925): geplant wird beim Wiederaufnehmen
        return "nichts"
    if status == "aktiv":                                                      # läuft oder wartet auf Abnahme → Nachtrag
        return "nacharbeit"
    if _fein_geplant(con, pid, bid):                                           # fein geplant, nicht gestartet → neu planen
        return "neu_geplant"
    return "nichts"                                                            # noch nicht fein geplant → später mit neuem Stand


def folgen(con, pid, tid, beleg):
    """Die Folgen für Meilensteine und Arbeitsgänge am Thema tid (nach dem Setzen). Rückgabe: {"meilensteine_verworfen",
    "verworfen", "laufen_zu_ende", "neu_geplant", "nacharbeit", "nichts", "frage"}."""
    aus = {"meilensteine_verworfen": [], "verworfen": [], "laufen_zu_ende": [], "neu_geplant": [], "nacharbeit": [], "nichts": [],
           "frage": None}
    for x in verknuepfung.arbeitsgaenge_thema(con, tid):                       # die eigenen Arbeitsgänge des Themas
        if not _lebt(con, "aufgabe_thema", "aufgabe_id", x["aufgabe_id"]):
            _arbeitsgang(con, pid, x["aufgabe_id"], beleg, aus)
    for m in verknuepfung.meilensteine_thema(con, tid):
        bid = m["bogen_id"]
        status = con.execute("SELECT status FROM bogen WHERE id = ?", (bid,)).fetchone()[0]
        if status in ("fertig", "verworfen"):
            continue
        if not _lebt(con, "bogen_thema", "bogen_id", bid):                     # hängt nur noch an ungültigen Themen
            for (aid,) in con.execute("SELECT id FROM aufgabe WHERE bogen_id = ? AND status NOT IN ('fertig', 'verworfen') ORDER BY id",
                                      (bid,)).fetchall():
                if aid not in aus["verworfen"] and aid not in aus["laufen_zu_ende"]:
                    _arbeitsgang(con, pid, aid, beleg, aus)
            planung.bogen_status(con, pid, "AMW", bid, "verworfen", automatik=True)
            aus["meilensteine_verworfen"].append(bid)
        else:
            aus[meilenstein_folgen(con, pid, bid, status)].append(bid)
    feinplanung.folgen_anstossen(con, pid, tid, None, aus["neu_geplant"], aus["nacharbeit"], beleg)   # A3075: einmal für alle
    if aus["laufen_zu_ende"]:
        liste = ", ".join(f"A{a}" for a in aus["laufen_zu_ende"])
        aus["frage"] = kern.frage_neu(
            con, pid, "AMW", "tl", f"TH{tid} ist ungültig – laufende Arbeitsgänge {liste}: zu Ende bauen?",
            [("A", "Zu Ende bauen und wie geplant abschließen"), ("B", "Anhalten und verwerfen")], empfehlung="A",
            grund=f"TH200: laufende bauen zu Ende. {beleg}", pruefen=False)
    return aus
