"""Schritt 5 Abnahme und Archiv nach TH200 H und I – die Daten der Seite (A2942), ohne Anzeige. Nur lesend.

daten(con, pid):
- karten: je Meilenstein, der auf seine Abnahme wartet (bereit, noch kein Abschluss-Ja), die Karte aus projektweg_seite.abschluss
  (Lage, wer dran ist, hängende Punkte mit Grund/wer/Frist – H1/H2, Prüf-Ergebnis) und dazu:
    themen      [{"id", "name"}] – „TH › M“ (TH200 G2: mehrere Themen zeigt die Seite als erstes + „+n“)
    geprueft    eine Zeile (H7): {"test": True|False|None (kein Gesamttest), "konzept": True|False|None (noch kein Urteil)}
    anleitung   Prüfanleitung je Punkt (H5) aus abnahme_ruecksprung.pruefanleitung – Was, Wo, Klickweg (leer bis zum Feld)
    knoepfe     "abnehmen" (nur wenn abnehmbar – H1: sonst Frage, nie Abnahme), "nachbessern", "zurueckrollen" (H8; Zurückrollen
                entscheidet nur der Mensch – die Rechte prüft der Weg dahinter)
  „Ansehen“ (H6) gibt es nicht: kein Startbefehl je Projekt (Lead #49764, KR10).
- archiv: die abgenommenen Meilensteine (I1), neueste zuerst: TH › M · Titel · wann · von; ohne Abschluss-Ja „ohne Abnahme“ (I2,
  alter Weg ehrlich) mit dem Zeitpunkt von fertig. n: Anzahl („Abgenommen (n)“, eingeklappt).

fenster(con, pid, bid): Seitenfenster eines Meilensteins in Schritt 5 – Kopf, Prüfanleitung, Verlauf der Abnahme (Ja, Zurücknehmen,
Rücksprünge) und "zuruecknehmen": ob „Abnahme zurücknehmen“ angeboten wird (nur ein abgenommener Meilenstein; nur der Mensch, mit Grund
– planansicht.abnahme_zuruecknehmen, H13)."""
import json

from . import kern

KNOEPFE = ("abnehmen", "nachbessern", "zurueckrollen")
VERLAUF_ARTEN = ("meilenstein_frei", "bogen_abnahme_zurueck", "abnahme_ruecksprung")


def _themen(con, bid):
    from . import verknuepfung
    return [{"id": t["thema_id"], "name": t["name"]} for t in verknuepfung.themen_meilenstein(con, bid)]


def _geprueft(karte):
    p = karte.get("pruefung")
    if not p:
        return {"test": None, "konzept": None}
    test = p.get("test") or {}
    themen = p.get("themen") or []
    konzept = None if not themen and not p.get("ziel") else (not p.get("fehler") and all(t.get("erfuellt") for t in themen)
                                                              and (p.get("ziel") or {}).get("erfuellt", True) is not False)
    return {"test": None if not test.get("befehl") else test.get("rc") == 0, "konzept": konzept}


def _wer(con, pid, von):
    return kern.entwickler_name(con, pid) if von == kern.ENTWICKLER else von


def _abnahmen(con, pid):
    """{bogen: (zeit_utc, von)} – das jüngste Abschluss-Ja je Meilenstein (meilenstein_frei, art abschluss, an), roh gelesen."""
    from . import planansicht
    aus = {}
    for r in con.execute("SELECT von, zeit_utc, text FROM plan_ereignis WHERE projekt_id = ? AND art = ? ORDER BY id", (pid, planansicht.FREI)):
        try:
            d = json.loads(r["text"] or "{}")
        except ValueError:
            continue
        if d.get("art") == "abschluss":
            if d.get("an"):
                aus[d.get("bogen")] = (r["zeit_utc"], r["von"])
            else:
                aus.pop(d.get("bogen"), None)
    return aus


def karten(con, pid):
    from . import abnahme_ruecksprung, projektweg, projektweg_seite
    aus = []
    for k in projektweg_seite.abschluss(con, pid, projektweg.freigaben(con, pid)):
        if not k["bereit"] or k["frei"]:
            continue
        aus.append({**k, "themen": _themen(con, k["bogen"]), "geprueft": _geprueft(k),
                    "anleitung": abnahme_ruecksprung.pruefanleitung(con, pid, k["bogen"]),
                    "knoepfe": [x for x in KNOEPFE if x != "abnehmen" or k["lage"] == "abnehmbar"]})
    return aus


def archiv(con, pid):
    ja = _abnahmen(con, pid)
    aus = []
    for b in con.execute("SELECT id, nr, titel, fertig_utc FROM bogen WHERE projekt_id = ? AND status = 'fertig'", (pid,)).fetchall():
        zeit, von = ja.get(b["id"], (None, None))
        aus.append({"bogen": b["id"], "nr": b["nr"], "titel": b["titel"], "themen": _themen(con, b["id"]),
                    "wann": zeit or b["fertig_utc"], "von": _wer(con, pid, von) if von else None, "ohne_abnahme": zeit is None})
    aus.sort(key=lambda x: (x["wann"] or "", x["bogen"]), reverse=True)
    return aus


def daten(con, pid):
    a = archiv(con, pid)
    return {"karten": karten(con, pid), "archiv": a, "n": len(a)}


def _verlauf(con, pid, bid):
    aus = []
    for r in con.execute(f"SELECT art, von, zeit_utc, text FROM plan_ereignis WHERE projekt_id = ? AND bogen_id = ? AND art IN"
                         f" ({', '.join('?' for _ in VERLAUF_ARTEN)}) ORDER BY id", (pid, bid, *VERLAUF_ARTEN)):
        try:
            d = json.loads(r["text"] or "{}")
        except ValueError:
            d = {}
        if r["art"] == "meilenstein_frei":
            if d.get("art") != "abschluss":
                continue
            was = "abgenommen" if d.get("an") else "zurueck"
        elif r["art"] == "bogen_abnahme_zurueck":
            was = "zurueckgenommen"
        else:
            was = "ruecksprung"
        aus.append({"was": was, "von": _wer(con, pid, r["von"]), "zeit_utc": r["zeit_utc"],
                    "grund": d.get("grund") or d.get("notiz"), "art": d.get("art") if was == "ruecksprung" else None})
    return aus


def fenster(con, pid, bid):
    from . import abnahme_ruecksprung
    b = con.execute("SELECT id, nr, titel, status, ziel, abnahme FROM bogen WHERE id = ? AND projekt_id = ?", (bid, pid)).fetchone()
    if not b:
        raise kern.AmwFehler("Diesen Meilenstein gibt es in diesem Projekt nicht")
    ja = _abnahmen(con, pid).get(bid)
    return {"bogen": b["id"], "nr": b["nr"], "titel": b["titel"], "status": b["status"], "ziel": b["ziel"], "endet_mit": b["abnahme"],
            "themen": _themen(con, bid), "anleitung": abnahme_ruecksprung.pruefanleitung(con, pid, bid),
            "abgenommen": {"wann": ja[0], "von": _wer(con, pid, ja[1])} if ja else None,
            "verlauf": _verlauf(con, pid, bid), "zuruecknehmen": b["status"] == "fertig"}
