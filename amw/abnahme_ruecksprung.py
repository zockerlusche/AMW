"""A2939 (TH200 H5, H10–H13): Prüfanleitung je Punkt und Rücksprung je Art der Ablehnung – nur Logik (Befehl/Knopf kommt mit
der Oberfläche).

Prüfanleitung (H5): je Paket des Meilensteins (nicht verworfen; fertige zuerst nach fertig_utc, dann die offenen) ein Punkt über
benutzertest.punkt – dieselbe Quelle wie der Benutzer-Test, kein zweiter Weg: Was = aufgabe.hinweis, sonst Titel; Wo = aktuelle
Bild-/Mockup-Dokumente; Klickweg = benutzertest.klickweg (leer, solange KLICKWEG_FELD None ist – Lead #49657).

Rücksprung (H10, H11): eine Ablehnung des Menschen wird eingeordnet; Ereignis abnahme_ruecksprung {art, ziel, grund, aid, thema,
folge} am Meilenstein, dann je Art:
  fehler             anders als beschlossen (Fehler, unfertig) → 3 Feinplanung: Nachtrag zum Paket im selben Meilenstein; der
                     Meilenstein geht über den Sollwert zurück in die Umsetzung. Ein fertiger nie (TH200: fertig → nie angefasst).
  anders_gewollt     wie beschlossen, jetzt anders gewollt → 1 Konzept: themen.zurueck als der Mensch (die Ablehnung ist seine)
                     – Ereignis am Thema und Auftrag an den Pfleger für die neue Fassung.
  falsch_geschnitten → 2 Grobplanung: Auftrag an den Lead („Grobplanung: M… falsch geschnitten – Grund“).
  ganz_weg           → Zurückrollen, nur der Mensch: ein fertiger Meilenstein über planansicht.abnahme_zuruecknehmen (A2894),
                     sonst Auftrag an den Lead. Zurückrollen per git ist nicht Teil dieses Pakets.
Einordnen dürfen Lead, Co und der Mensch (planansicht.darf_freigeben); ganz_weg nur der Mensch. Ohne Grund kein Rücksprung."""
import json

from . import benutzertest, db, kern, rechte

EREIGNIS = "abnahme_ruecksprung"
ZIEL = {"fehler": "feinplanung", "anders_gewollt": "konzept", "falsch_geschnitten": "grobplanung", "ganz_weg": "zurueckrollen"}


def _bogen(con, pid, bid):
    b = con.execute("SELECT * FROM bogen WHERE id = ? AND projekt_id = ?", (bid, pid)).fetchone()
    if not b:
        raise kern.AmwFehler("Diesen Meilenstein gibt es in diesem Projekt nicht")
    return b


def pruefanleitung(con, pid, bid):
    """Die Prüfanleitung des Meilensteins: [Punkt wie benutzertest.punkt] je Paket, fertige zuerst (nach fertig_utc), dann offene."""
    _bogen(con, pid, bid)
    cur = con.execute("SELECT * FROM aufgabe WHERE projekt_id = ? AND bogen_id = ? AND status != 'verworfen'", (pid, bid))
    namen = [c[0] for c in cur.description]
    pakete = [dict(zip(namen, r)) for r in cur]
    pakete.sort(key=lambda a: (a["status"] != "fertig", a.get("fertig_utc") or "", a["id"]))
    return [benutzertest.punkt(a, benutzertest._dokumente(con, pid, a["id"])) for a in pakete]


def zeilen(punkte):
    """Die Prüfanleitung als Text – wie beim Benutzer-Test."""
    return benutzertest.zeilen(punkte)


def _thema(con, bid, thema):
    from . import verknuepfung
    alle = verknuepfung.themen_meilenstein(con, bid)
    if thema is not None:
        tid = int(str(thema).upper().removeprefix("TH"))
        if tid not in {t["thema_id"] for t in alle}:
            raise kern.AmwFehler(f"TH{tid} gehört nicht zu diesem Meilenstein")
        return tid
    if len(alle) != 1:
        raise kern.AmwFehler("Welches Thema soll eine neue Fassung bekommen? " + (", ".join(f"TH{t['thema_id']}" for t in alle)
                                                                                  or "Der Meilenstein hat kein Thema"))
    return alle[0]["thema_id"]


def _an_lead(con, pid, kurz, text):
    an = kern.lead(con, pid)
    if an:
        kern._posten(con, pid, "AMW", an, "auftrag", kurz, text)
    return an


def einordnen(con, pid, von, bid, art, grund, aid=None, thema=None):
    """Eine Ablehnung bei der Abnahme einordnen und den Rücksprung auslösen (siehe Kopf). aid: das Paket des Punkts (Pflicht bei
    fehler); thema: TH bei anders_gewollt (ohne: das einzige Thema des Meilensteins). Rückgabe: Text."""
    from . import planansicht
    if art not in ZIEL:
        raise kern.AmwFehler("Art der Ablehnung: " + " | ".join(ZIEL))
    grund = " ".join(str(grund or "").split())
    if not grund:
        raise kern.AmwFehler("Ohne Grund kein Rücksprung")
    if art == "ganz_weg" and not rechte.ist_mensch(von):
        raise kern.AmwFehler("Zurückrollen entscheidet nur der Mensch")
    if not planansicht.darf_freigeben(con, pid, von):
        raise kern.AmwFehler("Eine Ablehnung ordnen Co, Lead oder der Mensch ein")
    b = _bogen(con, pid, bid)
    m = f"M{b['nr']} „{b['titel'][:50]}“"
    folge, tid = {}, None
    if art == "fehler":
        if b["status"] == "fertig":
            raise kern.AmwFehler(f"{m} ist fertig und wird nie angefasst – Nachtrag als neuer Meilenstein über die Grobplanung")
        a = con.execute("SELECT * FROM aufgabe WHERE id = ? AND projekt_id = ?", (aid, pid)).fetchone() if aid else None
        if not a or a["bogen_id"] != bid:
            raise kern.AmwFehler("Fehler: welches Paket dieses Meilensteins? (aid)")
        nid = kern.aufgabe_nachtrag(con, pid, von, aid, "Abnahme: nachbessern", auftrag=f"Bei der Abnahme von {m} abgelehnt: {grund}",
                                    bogen_id=bid)
        from . import planung
        planung.bogen_soll_setzen(con, pid, bid)
        folge, text = {"nachtrag": nid}, f"{m}: Nachtrag A{nid} zu A{aid} – zurück in die Umsetzung"
    elif art == "anders_gewollt":
        from . import themen
        tid = _thema(con, bid, thema)
        themen.zurueck(con, pid, kern.ENTWICKLER, f"TH{tid}", f"Abnahme {m}: {grund}")
        text = f"{m}: TH{tid} zurück ins Konzept – der Pfleger liefert eine neue Fassung"
    elif art == "falsch_geschnitten":
        an = _an_lead(con, pid, f"Grobplanung: M{b['nr']} falsch geschnitten – {grund[:60]}",
                      f"Bei der Abnahme von {m} als falsch geschnitten abgelehnt:\n{grund}\n\nZurück in die Grobplanung.")
        folge, text = {"an": an}, f"{m}: zurück in die Grobplanung – Auftrag an {an or 'niemanden (kein Lead)'}"
    elif b["status"] == "fertig":
        text = planansicht.abnahme_zuruecknehmen(con, pid, von, bid, grund)
        folge = {"abnahme_zurueck": True}
    else:
        an = _an_lead(con, pid, f"Zurückrollen: M{b['nr']} ganz weg – {grund[:60]}",
                      f"Der Mensch will {m} ganz weg haben (Abnahme abgelehnt):\n{grund}")
        folge, text = {"an": an}, f"{m}: ganz weg – Auftrag an {an or 'niemanden (kein Lead)'}"
    with db.schreiben(con):
        db.einfuegen(con, "plan_ereignis", projekt_id=pid, zeit_utc=db.jetzt(), von=von, art=EREIGNIS, bogen_id=bid,
                     text=json.dumps({"art": art, "ziel": ZIEL[art], "grund": grund[:2000], "aid": aid,
                                      "thema": tid, "folge": folge}, ensure_ascii=False))
    return text
