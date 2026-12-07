"""Eingriff „Paket früher oder später“ (A2094, TH164 „Eingriffe“) – seit A2669 (TH180 OP1/OP2/OP5) die Befehlsform der Ablauf-Ordnung.

Früher tauscht das Paket mit dem Chip davor, später mit dem dahinter – in derselben Zeile, am Rand mit dem letzten der Zeile
davor bzw. dem ersten der Zeile danach – in den Zeilen der Zone „offen“
im Menü „Ablauf“ (ablauf_api.ansicht, mit geltender Ordnung). Das Ergebnis wird als Ablauf-Ordnung gespeichert (reihenfolge.ORDNUNG,
mit Paket, Richtung und Grund); reihenfolge.berechnen folgt ihr – damit Disponent, Verteilen, Zeitplan, Prognose, Weckruf und
„schritt naechster“ (reihenfolge.nachziehen). Die Ordnung endet nur durch „Verwerfen“. Der Plan-Stand bleibt, wie er ist.

Gesperrt mit Grund: ganz vorn (oder ein laufendes Paket steht davor), ganz hinten, und wenn die Prüfung der Ansicht (ablauf_api.pruefen)
durch den Tausch neu rot wird – Abhängigkeit („braucht …“), derselbe Agent in einer Zeile, gemeinsamer Bereich, „nie gleichzeitig“,
gleiche Ressource. Die Grenze des Meilensteins gilt nicht mehr (OP2: der Chip zeigt „vor M<n>“). Rechte (OP5): der Mensch und der
Co-Entwickler frei, der Lead nur mit Grund. Das Paar-Modell von A2094 (Paare, Verfall, Vorrang des Menschen) entfällt; alte Paare
wirken nicht mehr. Jeder Handgriff steht weiter als Ereignis ART im Verlauf und beendet die Prio des Pakets (kern.merkmale).
"""
import json

from . import db, kern

ART = "paket_schieben"
ENDE = "paket_schieben_ende"                             # nur noch alte Einträge (Verlauf), A2669 schreibt keine mehr
RICHTUNGEN = ("frueher", "spaeter")
WORT = {"frueher": "früher", "spaeter": "später"}


def _gesperrt(art, text, x=None):
    return {"geht": False, "art": art, "grund": text, "x": x}          # x: Titel bzw. Name – die Seite setzt ihn in ihre Sprache ein


# --- Was geht? ---------------------------------------------------------------------------------------------------------------

def _stand(con, pid):
    """(Ansicht, Zeilen [[aid]], Chips {aid: Chip}, rote Gründe vorher) der Zone „offen“."""
    from . import ablauf_api, reihenfolge
    d = ablauf_api.ansicht(con, pid)
    zeilen = [[c["aid"] for c in z] for z in d["offen"]]
    chips = {c["aid"]: c for z in d["offen"] for c in z}
    return d, zeilen, chips, reihenfolge._rot(ablauf_api.pruefen(zeilen, chips, d["kopf"]["plaetze"]))


def _tausch(zeilen, aid, richtung):
    """(Nachbar, neue Zeilen) – oder (None, None), wenn davor bzw. dahinter nichts mehr steht. Der Nachbar ist der Chip davor bzw.
    dahinter: in derselben Zeile (die Reihenfolge darin zählt, wenn nicht alle zugleich starten können), sonst der letzte der Zeile
    davor bzw. der erste der Zeile danach."""
    i = next(n for n, z in enumerate(zeilen) if aid in z)
    k, z = zeilen[i].index(aid), zeilen[i]
    if richtung == "frueher" and k > 0:
        n = z[k - 1]
    elif richtung == "spaeter" and k < len(z) - 1:
        n = z[k + 1]
    else:
        j = i - 1 if richtung == "frueher" else i + 1
        if not 0 <= j < len(zeilen):
            return None, None
        n = zeilen[j][-1] if richtung == "frueher" else zeilen[j][0]
    return n, [[n if x == aid else aid if x == n else x for x in z] for z in zeilen]


def _richtung(stand, aid, richtung):
    from . import ablauf_api, reihenfolge
    d, zeilen, chips, alt = stand
    n, neu = _tausch(zeilen, aid, richtung)
    if n is None:
        if richtung == "spaeter":
            return _gesperrt("hinten", "steht schon hinten")
        if d["laeuft"]:
            t = d["laeuft"][-1]["titel"]
            return _gesperrt("laeuft", f"„{t}“ läuft schon", t)
        return _gesperrt("vorn", "steht schon vorn")
    dazu = sorted(reihenfolge._rot(ablauf_api.pruefen(neu, chips, d["kopf"]["plaetze"])) - alt)
    if dazu:
        rot = [(a, c, json.loads(w)) for a, c, w in dazu]
        titel = lambda x: chips[x]["titel"] if x in chips else f"A{x}"
        for a, code, w in rot:
            if code == "vor" and a == aid:
                return _gesperrt("braucht", f"braucht „{titel(w['a'])}“", titel(w["a"]))
            if code == "vor" and w.get("a") == aid:
                return _gesperrt("braucht_es", f"„{titel(a)}“ braucht es", titel(a))
        a, code, w = rot[0]
        return _gesperrt(code, (f"A{a}: " if a != aid else "") + ablauf_api.grund_text([code, w]))
    return {"geht": True, "art": None, "grund": None, "mit": n, "x": chips[n]["titel"], "zeilen": neu}


def _ohne_zeilen(m):
    return {k: v for k, v in m.items() if k != "zeilen"}


def moeglich_alle(con, pid, von=kern.ENTWICKLER):
    """{aid: {"frueher": {"geht", "grund", "art", "mit", "x"}, "spaeter": …}} für alle Pakete der Zone „offen“. von: wie bisher (die
    Rechte prüft verschieben)."""
    stand = _stand(con, pid)
    return {aid: {r: _ohne_zeilen(_richtung(stand, aid, r)) for r in RICHTUNGEN} for aid in stand[2]}


def _sperre(con, pid, aid):
    """Warum sich ein Paket gar nicht schieben lässt – oder None."""
    a = con.execute("SELECT status, einstufung FROM aufgabe WHERE id = ? AND projekt_id = ?", (aid, pid)).fetchone()
    if not a:
        raise kern.AmwFehler(f"A{aid} gibt es nicht")
    if a["status"] in ("fertig", "verworfen"):
        return _gesperrt("zu", f"ist schon {a['status']}")
    if a["status"] == "laeuft":
        return _gesperrt("laeuft_selbst", "läuft schon")
    if a["einstufung"] not in ("aktiv", "keine_prio"):
        return _gesperrt("zurueckgestellt", "ist zurückgestellt")
    return None


def _moeglich(con, pid, aid):
    """{"frueher": …, "spaeter": …} mit den neuen Zeilen (intern)."""
    g = _sperre(con, pid, aid)
    if not g:
        stand = _stand(con, pid)
        if aid in stand[2]:
            return {r: _richtung(stand, aid, r) for r in RICHTUNGEN}
        g = _gesperrt("zu", "steht nicht in der Reihenfolge")
    return {"frueher": g, "spaeter": dict(g)}


def moeglich(con, pid, aid, von=kern.ENTWICKLER):
    """{"frueher": …, "spaeter": …} für ein Paket; lässt es sich gar nicht schieben, sind beide mit demselben Grund gesperrt."""
    return {r: _ohne_zeilen(m) for r, m in _moeglich(con, pid, aid).items()}


# --- Schieben ----------------------------------------------------------------------------------------------------------------

def _lage(con, pid, aid, bid):
    """Platz, geplante Zeiten und Prognose eines Pakets und seines Meilensteins – für vorher/nachher."""
    from . import planung, zeitplan
    z = next((x for x in zeitplan.berechnen(con, pid)["pakete"] if x["aid"] == aid), None) or {}
    prog = planung.prognose(con, pid, laeufe=300)
    return {"platz": z.get("platz"), "start_utc": z.get("start_utc"), "ende_utc": z.get("ende_utc"),
            "paket_p50": (prog["schritte"].get(aid) or {}).get("p50"), "meilenstein_p50": (prog["boegen"].get(bid) or {}).get("p50") if bid else None}


def verschieben(con, pid, von, aid, richtung, grund=None):
    """Ein Paket mit seinem Nachbarn in der Zone „offen“ tauschen und als Ablauf-Ordnung speichern (Mensch und Lead; der Lead mit Grund).
    Rückgabe: {"aufgabe", "richtung", "mit", "vorher", "nachher", "moeglich"}."""
    from . import reihenfolge
    if richtung not in RICHTUNGEN:
        raise kern.AmwFehler("wohin? frueher | spaeter")
    if not kern.rechte.lenkt(con, pid, von):
        raise kern.AmwFehler("Pakete verschieben der Mensch oder der Lead (auch der Co-Entwickler)")
    grund = " ".join((grund or "").split())[:300]
    if not grund and not kern.rechte.steuert(con, pid, von):
        raise kern.AmwFehler("Die Reihenfolge rechnet die AMW (kritischer Pfad) – von Hand verschieben nur mit Grund: --grund …")

    def pruefen():
        m = _moeglich(con, pid, aid)[richtung]
        if not m["geht"]:
            raise kern.AmwFehler(f"A{aid} {WORT[richtung]} geht nicht: {m['grund']}")
        return m
    pruefen()
    bid, nr = con.execute("SELECT a.bogen_id, b.nr FROM aufgabe a LEFT JOIN bogen b ON b.id = a.bogen_id WHERE a.id = ?", (aid,)).fetchone()
    vorher = _lage(con, pid, aid, bid)
    with db.schreiben(con):
        m = pruefen()                                                          # in der Transaktion noch einmal: es kann sich geändert haben
        n = m["mit"]
        v, h = (aid, n) if richtung == "frueher" else (n, aid)
        titel = {r["id"]: r["titel"] for r in con.execute("SELECT id, titel FROM aufgabe WHERE id IN (?, ?)", (aid, n))}
        db.einfuegen(con, "plan_ereignis", projekt_id=pid, zeit_utc=db.jetzt(), von=von, art=reihenfolge.ORDNUNG,
                     text=json.dumps({"zeilen": m["zeilen"], "aufgabe": aid, "richtung": richtung, "grund": grund or None}, ensure_ascii=False))
        db.einfuegen(con, "plan_ereignis", projekt_id=pid, zeit_utc=db.jetzt(), von=von, art=ART, aufgabe_id=aid, bogen_id=bid,
                     text=json.dumps({"vor": v, "nach": h, "richtung": richtung, "grund": grund or None}, ensure_ascii=False))
        lead, wo = kern.lead(con, pid), "vor" if richtung == "frueher" else "hinter"
        if lead and lead != von:
            kern._posten(con, pid, von, lead, "info", (f"M{nr}: " if nr is not None else "") + f"A{aid} {WORT[richtung]} – jetzt {wo} A{n}",
                         f"„{titel[aid]}“ steht jetzt {wo} „{titel[n]}“" + (f". Grund: {grund}" if grund else "")
                         + ". Reihenfolge, Zeitplan und Prognose sind neu gerechnet.", aufgabe_id=aid)
    return {"aufgabe": aid, "richtung": richtung, "mit": n, "vorher": vorher, "nachher": _lage(con, pid, aid, bid),
            "moeglich": moeglich(con, pid, aid, von)}
