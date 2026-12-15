"""A2958: Benutzer-Test – Anleitung je Punkt für einen Prüfpunkt (Haltepunkt der Art pruefpunkt, A2560/A2096).

Der Benutzer-Test ist der vorhandene Prüfpunkt (gleiche Wirkung, gleiches „weiter“, kein zweiter Weg). Dieses Modul leitet nur die
Anleitung dazu ab – beim Lesen, nichts wird gepflegt oder geschrieben (B2907). haltepunkte.py und zwischenpruefung.py bleiben, wie
sie sind; gelesen wird aufgabe, dokument und plan_ereignis.

Welche Pakete (Lead 13.12.):
  - fertige: Pakete des Projekts mit status fertig und fertig_utc nach der Grenze, nach fertig_utc. Grenze = Zeit des letzten
    haltepunkt_weiter zu einem früheren Prüfpunkt (der vorige Benutzer-Test); gibt es keinen, die Zeit, zu der dieser Prüfpunkt
    gesetzt wurde. Ist dieser Prüfpunkt selbst schon gelaufen, zählt nur, was bis zu seinem weiter fertig wurde.
  - danach die noch offenen Pakete aus dem Weg (folge) bis zu diesem Prüfpunkt. Am Ende der Reihe ({"ende": True}) gleich – bis
    zum Wegende.

Je Punkt (Quelle je Punkt, nichts erfinden – KR10):
  Was      – aufgabe.hinweis (der Satz für die Versionshinweise, in Nutzersprache); fehlt er, aufgabe.titel.
  Wo       – die aktuellen Bild- und Mockup-Dokumente des Pakets (bezug_art aufgabe, bezug_id = Paket) als „D<nr> <Titel>“;
             fehlen sie, entfällt Wo.
  Klickweg – aufgabe.klickweg (A3026, Schema 46): wo der Punkt zu finden ist (Seite › Menü › …), gesetzt mit klickweg_setzen
             (amw aufgabe klickweg A<nr> --text „…“); leer entfällt er.
"""
from . import haltepunkte

KLICKWEG_FELD = "klickweg"    # A3026: das Feld an aufgabe (Schema 46)
KLICKWEG_LAENGE = 200
WO_ARTEN = ("bild", "mockup")


class BenutzertestFehler(ValueError):
    pass


def _zeiten(con, pid):
    """plan_ereignis-id → zeit_utc der Haltepunkt-Ereignisse (haltepunkte.lesen liefert die Zeit nicht mit)."""
    return {r[0]: r[1] for r in con.execute(
        "SELECT id, zeit_utc FROM plan_ereignis WHERE projekt_id = ? AND art IN (?, ?)", (pid, haltepunkte.ART, haltepunkte.WEITER))}


def _weiter_ereignisse(ereignisse):
    """[(ereignis-id, haltepunkt-id)] aller haltepunkt_weiter in Reihenfolge."""
    return [(e["id"], haltepunkte._daten(e).get("haltepunkt")) for e in sorted(ereignisse, key=lambda x: x["id"])
            if e["art"] == haltepunkte.WEITER]


def grenzen(ereignisse, zeiten, hid):
    """(Grenze, Ende) für den Prüfpunkt hid. Grenze: Zeit des letzten weiter zu einem früheren Prüfpunkt, sonst die Zeit, zu der hid
    gesetzt wurde. Ende: Zeit des weiter zu hid selbst (schon gelaufen) oder None."""
    pruef = {h["id"]: h for h in haltepunkte.haltepunkte(ereignisse) if h["art"] == "pruefpunkt"}
    if hid not in pruef:
        raise BenutzertestFehler(f"Haltepunkt {hid} ist kein Prüfpunkt")
    weiter = _weiter_ereignisse(ereignisse)
    eigenes = next((eid for eid, h in weiter if h == hid), None)
    frueher = [eid for eid, h in weiter if h in pruef and h != hid and (eigenes is None or eid < eigenes)]
    grenze = zeiten.get(frueher[-1]) if frueher else zeiten.get(hid)
    return grenze, (zeiten.get(eigenes) if eigenes is not None else None)


def pakete(plan, ereignisse, hid, aufgaben, zeiten):
    """Die Pakete des Benutzer-Tests am Prüfpunkt hid: [aid] – erst die fertigen (nach fertig_utc), dann die offenen aus dem Weg bis
    zum Prüfpunkt. aufgaben: aid → {"status", "fertig_utc", …} (nur Pakete des Projekts)."""
    grenze, ende = grenzen(ereignisse, zeiten, hid)
    fertig = sorted(((a["fertig_utc"] or "", aid) for aid, a in aufgaben.items()
                     if a["status"] == "fertig" and a.get("fertig_utc") and (grenze is None or a["fertig_utc"] > grenze)
                     and (ende is None or a["fertig_utc"] <= ende)))
    aus = [aid for _, aid in fertig]
    h = next((x for x in haltepunkte.zustaende(plan, ereignisse, {a for a, x in aufgaben.items() if x["status"] == "fertig"})
              if x["id"] == hid), None)
    if h is not None:
        folge, _ = haltepunkte._folge(plan)
        for aid in folge[:h["punkt"]]:
            a = aufgaben.get(aid)
            if a and a["status"] not in ("fertig", "verworfen") and aid not in aus:
                aus.append(aid)
    return aus


def klickweg(aufgabe):
    """Der Klickweg eines Pakets aus aufgabe.klickweg – leer: None (entfällt)."""
    if not KLICKWEG_FELD:
        return None
    try:
        return aufgabe[KLICKWEG_FELD] or None
    except (KeyError, IndexError):
        return None


def klickweg_setzen(con, pid, von, aid, text):
    """A3026 (TH200 H5): den Klickweg eines Pakets setzen – der Bearbeiter (beim Abliefern), der Lead oder der Mensch. Leerraum wird
    zusammengezogen; leer löscht ihn (der Punkt zeigt dann keinen Klickweg). Höchstens KLICKWEG_LAENGE Zeichen."""
    from . import db, kern, rechte
    a = con.execute("SELECT agent FROM aufgabe WHERE id = ? AND projekt_id = ?", (aid, pid)).fetchone()
    if not a:
        raise kern.AmwFehler(f"A{aid} gibt es in diesem Projekt nicht")
    if von != a["agent"] and not rechte.ist_mensch(von) and not kern.ist_lead(con, pid, von):
        raise kern.AmwFehler("Den Klickweg setzen der Bearbeiter des Pakets, der Lead oder der Mensch")
    text = " ".join((text or "").split())
    if len(text) > KLICKWEG_LAENGE:
        raise kern.AmwFehler(f"Klickweg höchstens {KLICKWEG_LAENGE} Zeichen ({len(text)}) – nur der Weg, z. B. „Ablauf › Zeile 2 › Haltepunkt“")
    with db.schreiben(con):
        con.execute(f"UPDATE aufgabe SET {KLICKWEG_FELD} = ? WHERE id = ?", (text or None, aid))
    return text or None


def punkt(aufgabe, dokumente):
    """Ein Punkt der Anleitung: {"aid", "fertig", "was", "wo": [{"id", "titel", "art", "text"}], "klickweg"}."""
    was = (aufgabe.get("hinweis") or "").strip() or aufgabe["titel"]
    wo = [{"id": d["id"], "titel": d["titel"], "art": d["art"], "text": f"D{d['id']} {d['titel']}"} for d in dokumente]
    return {"aid": aufgabe["id"], "fertig": aufgabe["status"] == "fertig", "was": was, "wo": wo, "klickweg": klickweg(aufgabe)}


def _aufgaben(con, pid):
    cur = con.execute("SELECT * FROM aufgabe WHERE projekt_id = ?", (pid,))
    namen = [c[0] for c in cur.description]
    return {a["id"]: a for a in (dict(zip(namen, r)) for r in cur)}


def _dokumente(con, pid, aid):
    return [{"id": r[0], "titel": r[1], "art": r[2]} for r in con.execute(
        "SELECT id, titel, art FROM dokument WHERE projekt_id = ? AND bezug_art = 'aufgabe' AND bezug_id = ? AND status = 'aktuell'"
        f" AND art IN ({', '.join('?' for _ in WO_ARTEN)}) ORDER BY id", (pid, aid, *WO_ARTEN))]


def anleitung(con, pid, hid, plan=None):
    """Die Anleitung zum Prüfpunkt hid: [Punkt] je Paket seit dem vorigen Benutzer-Test (siehe pakete, punkt). plan: der Weg der
    Haltepunkte (ohne: verteilen.haltepunkt_weg)."""
    ereignisse = haltepunkte.lesen(con, pid)
    if plan is None:
        from . import verteilen
        plan = verteilen.haltepunkt_weg(con, pid, ereignisse)
    aufgaben = _aufgaben(con, pid)
    return [punkt(aufgaben[aid], _dokumente(con, pid, aid))
            for aid in pakete(plan, ereignisse, hid, aufgaben, _zeiten(con, pid))]


def zeilen(punkte):
    """Die Anleitung als Text: je Punkt „A<aid>: <was>“, darunter „Wo: …“ und „Klickweg: …“, soweit vorhanden."""
    aus = []
    for p in punkte:
        aus.append(f"A{p['aid']}: {p['was']}")
        if p["wo"]:
            aus.append("  Wo: " + "; ".join(d["text"] for d in p["wo"]))
        if p["klickweg"]:
            aus.append(f"  Klickweg: {p['klickweg']}")
    return aus
