"""Schritt 5 Abnahme und Archiv nach TH200 H und I – die Daten der Seite (A2942), ohne Anzeige. Lesend bis auf die zwei Wege der
Knöpfe am Ende (nachbessern, zurueckrollen).

daten(con, pid):
- karten: je Meilenstein, der auf seine Abnahme wartet (bereit, noch kein Abschluss-Ja), die Karte aus projektweg_seite.abschluss
  (Lage, wer dran ist, hängende Punkte mit Grund/wer/Frist – H1/H2, Prüf-Ergebnis) und dazu:
    themen      [{"id", "name"}] – „TH › M“ (TH200 G2: mehrere Themen zeigt die Seite als erstes + „+n“)
    geprueft    eine Zeile (H7): {"test": True|False|None (kein Gesamttest), "konzept": True|False|"nicht_pruefbar"|None (noch kein Urteil)}
    anleitung   Prüfanleitung je Punkt (H5) aus abnahme_ruecksprung.pruefanleitung – Was, Wo, Klickweg (aufgabe.klickweg, A3026 – leer entfällt er)
    haengt      hängende Punkte mit Grund, wer und Frist (H2 – vollständig aus abnahme_frist.offen)
    knoepfe     "abnehmen" (nur wenn abnehmbar – H1: sonst Frage, nie Abnahme), "nachbessern", "zurueckrollen" (H8; Zurückrollen
                entscheidet nur der Mensch – die Rechte prüft der Weg dahinter); "nachbessern" fehlt, solange der Lead die letzte
                Nachbesserung noch nicht eingeordnet hat
    nachbessern {"zeit_utc", "an", "n"} – „Lead ordnet ein …“ (H10), bis nach der Nachbesserung ein Rücksprung eingeordnet ist; sonst None
  „Ansehen“ (H6) gibt es nicht: kein Startbefehl je Projekt (Lead #49764, KR10).
- archiv: die abgenommenen Meilensteine (I1), neueste zuerst: TH › M · Titel · wann · von; ohne Abschluss-Ja „ohne Abnahme“ (I2,
  alter Weg ehrlich) mit dem Zeitpunkt von fertig. n: Anzahl („Abgenommen (n)“, eingeklappt).
- fenster: {bogen: fenster(…, anleitung=False)} je Karte und Archiv-Eintrag – das Seitenfenster öffnet ohne Nachladen (J3: Liste und
  Seitenfenster zeigen denselben Stand); die Prüfanleitung steht schon an der Karte.

fenster(con, pid, bid): Seitenfenster eines Meilensteins in Schritt 5 – Kopf, Prüfanleitung, Verlauf der Abnahme (Ja, Zurücknehmen,
Rücksprünge) und "zuruecknehmen": ob „Abnahme zurücknehmen“ angeboten wird (nur ein abgenommener Meilenstein; nur der Mensch, mit Grund
– planansicht.abnahme_zuruecknehmen, H13).

nachbessern(con, pid, von, bid, punkte): „Nachbessern …“ (H9, H10) – der Mensch schreibt je Punkt der Prüfanleitung, was nicht passt
(punkte: [{"aid": A oder None für „Sonst“, "text", "dokumente": [D…]}]; die Dateien hat die Seite vorher über den vorhandenen
Hochlade-Weg als Dokumente am Paket abgelegt). Die AMW ordnet nichts selbst ein (A16): Auftrag an den Lead mit den Punkten und
D-Nummern; er ordnet mit `amw abnahme einordnen` ein (abnahme_ruecksprung.einordnen). Ereignis abnahme_nachbessern am Meilenstein.
zurueckrollen(con, pid, von, bid, grund): „Zurückrollen …“ (H8, H11 ganz weg) – nur der Mensch, Grund Pflicht: einordnen(ganz_weg).

A3012 (TH200 H6) „Ansehen“: Einstellung ansehen je Projekt (kern.FEHLERWEG_EINSTELLUNGEN, Lead oder Mensch, Onboarding-Schritt Live,
Einstellungen › Projekt). ansehen(con, pid): None (leer – kein Knopf, auch beim Projekt AMW: keine Sonderregel, B3091) |
{"art": "adresse", "wert"} (http/https: die Seite öffnet sie, auch online) | {"art": "befehl"} (der Befehl bleibt am PC);
ansehen_starten(con, pid, von): startet den Befehl losgelöst im Projektordner, ohne zu warten – nur der Mensch."""
import json
import os
import subprocess

from . import db, kern

KNOEPFE = ("abnehmen", "nachbessern", "zurueckrollen")
LOSGELOEST = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)


def _starten(befehl, ordner):
    """Startet den Befehl des Projekts losgelöst (Spiel, App) – die AMW wartet nicht und beendet ihn nie (KR14: der Mensch schließt es)."""
    return subprocess.Popen(befehl, cwd=ordner, shell=True, creationflags=LOSGELOEST, stdin=subprocess.DEVNULL,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).pid


STARTER = _starten
NACHBESSERN = "abnahme_nachbessern"
VERLAUF_ARTEN = ("meilenstein_frei", "bogen_abnahme_zurueck", "abnahme_ruecksprung", NACHBESSERN)


def _themen(con, bid):
    from . import verknuepfung
    return [{"id": t["thema_id"], "name": t["name"]} for t in verknuepfung.themen_meilenstein(con, bid)]


def _geprueft(karte):
    p = karte.get("pruefung")
    if not p:
        return {"test": None, "konzept": None}
    test = p.get("test") or {}
    themen = p.get("themen") or []
    teile = [*themen, *([p["ziel"]] if p.get("ziel") else [])]
    zustaende = [x.get("zustand") or ("erfuellt" if x.get("erfuellt") else "nicht_erfuellt") for x in teile]
    if not teile:
        konzept = None
    elif p.get("fehler") or "nicht_erfuellt" in zustaende:
        konzept = False
    else:                                                  # A2092: fehlen nur Belege, ist es „nicht prüfbar“ – nicht „nicht erfüllt“
        konzept = "nicht_pruefbar" if "nicht_pruefbar" in zustaende else True
    return {"test": None if not test.get("befehl") else test.get("rc") == 0, "konzept": konzept}


def _wer(con, pid, von):
    from . import rechte                                   # A2300: wer der Mensch ist, entscheidet nur rechte.py
    return kern.entwickler_name(con, pid) if rechte.ist_mensch(von) else von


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


def _offen_nachbessern(con, pid, bid):
    """Die letzte Nachbesserung, solange danach kein Rücksprung eingeordnet ist: {"zeit_utc", "an", "n"} oder None."""
    from . import abnahme_ruecksprung
    r = con.execute("SELECT art, zeit_utc, text FROM plan_ereignis WHERE projekt_id = ? AND bogen_id = ? AND art IN (?, ?) ORDER BY id DESC"
                    " LIMIT 1", (pid, bid, NACHBESSERN, abnahme_ruecksprung.EREIGNIS)).fetchone()
    if not r or r["art"] != NACHBESSERN:
        return None
    d = json.loads(r["text"] or "{}")
    return {"zeit_utc": r["zeit_utc"], "an": d.get("an"), "n": len(d.get("punkte") or [])}


def karten(con, pid):
    from . import abnahme_frist, abnahme_ruecksprung, projektweg, projektweg_seite, umzug_altlasten
    aus = []
    for k in projektweg_seite.abschluss(con, pid, projektweg.freigaben(con, pid)):
        if not k["bereit"] or k["frei"] or umzug_altlasten.pflege(con, k["bogen"]):    # A3025: Laufende Pflege nie in Schritt 5
            continue
        haengt = [{x: p.get(x) for x in ("punkt", "grund", "verantwortlich", "frist_utc")} for p in abnahme_frist.offen(con, k["bogen"])] if k["haengt"] else []
        nb = _offen_nachbessern(con, pid, k["bogen"])
        aus.append({**k, "haengt": haengt, "themen": _themen(con, k["bogen"]), "geprueft": _geprueft(k),
                    "anleitung": abnahme_ruecksprung.pruefanleitung(con, pid, k["bogen"]), "nachbessern": nb,
                    "knoepfe": [x for x in KNOEPFE if (x != "abnehmen" or k["lage"] == "abnehmbar") and (x != "nachbessern" or not nb)]})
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


def _ansehen_wert(con, pid):
    r = con.execute("SELECT einstellungen FROM projekt WHERE id = ?", (pid,)).fetchone()
    return str(json.loads((r[0] if r else None) or "{}").get("ansehen") or "").strip()


def ansehen(con, pid):
    """Siehe Kopf."""
    v = _ansehen_wert(con, pid)
    if not v:
        return None
    return {"art": "adresse", "wert": v} if v.lower().startswith(("http://", "https://")) else {"art": "befehl"}


def ansehen_starten(con, pid, von):
    """Siehe Kopf. Rückgabe: Text."""
    from . import rechte
    if not rechte.ist_mensch(von):
        raise kern.AmwFehler("„Ansehen“ startet nur der Mensch (Workbench am PC)")
    a = ansehen(con, pid)
    if not a or a["art"] != "befehl":
        raise kern.AmwFehler("Kein Befehl zum Ansehen eingestellt (Einstellungen › Projekt › Ansehen)")
    ordner = kern.projekt_ordner(con, pid)
    if not ordner or not os.path.isdir(ordner):
        raise kern.AmwFehler("Ansehen: der Projektordner fehlt (Einstellungen › Projekt)")
    STARTER(_ansehen_wert(con, pid), ordner)
    return "Gestartet – im eigenen Fenster"


def daten(con, pid):
    a, k = archiv(con, pid), karten(con, pid)
    return {"karten": k, "archiv": a, "n": len(a), "ansehen": ansehen(con, pid),   # A3012
            "fenster": {str(x["bogen"]): fenster(con, pid, x["bogen"], anleitung=False) for x in [*k, *a]}}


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
        elif r["art"] == NACHBESSERN:
            was = "nachbessern"
            d = {"grund": " · ".join(f"A{p['aid']}: {p['text']}" if p.get("aid") else p["text"] for p in d.get("punkte") or [])}
        else:
            was = "ruecksprung"
        aus.append({"was": was, "von": _wer(con, pid, r["von"]), "zeit_utc": r["zeit_utc"],
                    "grund": d.get("grund") or d.get("notiz"), "art": d.get("art") if was == "ruecksprung" else None})
    return aus


def fenster(con, pid, bid, anleitung=True):
    from . import abnahme_ruecksprung
    b = con.execute("SELECT id, nr, titel, status, ziel, abnahme FROM bogen WHERE id = ? AND projekt_id = ?", (bid, pid)).fetchone()
    if not b:
        raise kern.AmwFehler("Diesen Meilenstein gibt es in diesem Projekt nicht")
    ja = _abnahmen(con, pid).get(bid)
    return {"bogen": b["id"], "nr": b["nr"], "titel": b["titel"], "status": b["status"], "ziel": b["ziel"], "endet_mit": b["abnahme"],
            "themen": _themen(con, bid), "anleitung": abnahme_ruecksprung.pruefanleitung(con, pid, bid) if anleitung else None,
            "abgenommen": {"wann": ja[0], "von": _wer(con, pid, ja[1])} if ja else None,
            "verlauf": _verlauf(con, pid, bid), "zuruecknehmen": b["status"] == "fertig"}


def _punkte(con, pid, bid, punkte):
    from . import abnahme_ruecksprung
    erlaubt = {p["aid"]: p["was"] for p in abnahme_ruecksprung.pruefanleitung(con, pid, bid)}
    aus = []
    for p in punkte or []:
        text = " ".join(str(p.get("text") or "").split())
        if not text:
            continue
        aid = int(str(p["aid"]).upper().removeprefix("A")) if p.get("aid") not in (None, "") else None
        if aid is not None and aid not in erlaubt:
            raise kern.AmwFehler(f"A{aid} ist kein Punkt der Prüfanleitung dieses Meilensteins")
        dok = [int(str(x).upper().removeprefix("D")) for x in p.get("dokumente") or []]
        aus.append({"aid": aid, "was": erlaubt.get(aid), "text": text[:2000], "dokumente": dok})
    if not aus:
        raise kern.AmwFehler("Nachbessern: je Punkt, was nicht passt – mindestens einer")
    return aus


def nachbessern(con, pid, von, bid, punkte):
    """Siehe Kopf. Rückgabe: {"text", "an"}."""
    from . import abnahme_ruecksprung, rechte
    if not rechte.ist_mensch(von):
        raise kern.AmwFehler("Nachbessern bei der Abnahme schreibt der Mensch (TH200 A14, H9)")
    b = abnahme_ruecksprung._bogen(con, pid, bid)
    if b["status"] != "aktiv":
        raise kern.AmwFehler(f"M{b['nr']} wartet nicht auf seine Abnahme – Nachbessern nur dort")
    liste = _punkte(con, pid, bid, punkte)
    m = f"M{b['nr']} „{b['titel'][:50]}“"
    zeilen = [f"- {'A' + str(p['aid']) + ' (' + (p['was'] or '')[:80] + ')' if p['aid'] else 'Sonst'}: {p['text']}"
              + (" [" + ", ".join(f"D{d}" for d in p["dokumente"]) + "]" if p["dokumente"] else "") for p in liste]
    an = abnahme_ruecksprung._an_lead(
        con, pid, f"Abnahme M{b['nr']}: nachbessern – bitte einordnen",
        f"Der Mensch will bei der Abnahme von {m} nachbessern lassen:\n" + "\n".join(zeilen)
        + f"\n\nEinordnen (TH200 H10/H11): amw abnahme einordnen M{b['nr']} --art fehler|anders_gewollt|falsch_geschnitten"
          " [--aufgabe A<nr> bei fehler] [--thema TH<nr> bei anders_gewollt] --grund „…“ – bei Unklarem über „Fragen“ mit Empfehlung.")
    with db.schreiben(con):
        db.einfuegen(con, "plan_ereignis", projekt_id=pid, zeit_utc=db.jetzt(), von=von, art=NACHBESSERN, bogen_id=bid,
                     text=json.dumps({"punkte": liste, "an": an}, ensure_ascii=False))
    return {"text": f"{m}: {len(liste)} Punkt{'' if len(liste) == 1 else 'e'} an {an or 'niemanden (kein Lead)'} – er ordnet ein", "an": an}


def zurueckrollen(con, pid, von, bid, grund):
    """Siehe Kopf. Rückgabe: Text."""
    from . import abnahme_ruecksprung
    return abnahme_ruecksprung.einordnen(con, pid, von, bid, "ganz_weg", grund)
