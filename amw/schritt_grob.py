"""Schritt 2 Grobplanung nach TH200 E (Fassung 9: „schlicht wie Schritt 1“, Marcel 13.12. 15:34–15:38) – die Daten der Seite
(A2936), ohne Anzeige. Nur lesend.

daten(con, pid):
- stand: "vorschlag" (jüngste Fassung wartet auf „Meilensteine anlegen“) · "laeuft" (der Planer schreibt eine Fassung) · "fehler" (die
  jüngste Fassung passte nicht zum Schema) · "angenommen" (die Meilensteine sind angelegt – der Schritt zeigt nur noch das Delta, E4/E5)
  · "leer" (noch kein Grobplan).
- kopf {"fassung", "themen", "meilensteine"} – „2 Grobplanung · n Themen → m Meilensteine“ (nur beim Vorschlag).
- themen: eine Liste, Thema vorne, darunter seine Meilensteine mit Reihenfolge-Zahl, „nach M…“, Aufwand und Kosten, ab dem 2. Mal
  „(siehe oben)“. Ein geändertes Thema trägt in seiner Zeile "aenderung" {"fassung", "betroffen_durch"} (aenderungen_karten, A2933);
  seine betroffenen Meilensteine stehen darunter, markiert mit dem Stand – kein eigener Block „Änderungen“. Nach dem Anlegen stehen
  nur noch geänderte Themen da.
- meilensteine {schluessel: alle Felder aus E3, Reihenfolge-Zahl, "neu"/"geaendert" gegenüber der vorigen Fassung} – fürs
  Seitenfenster; dazu begruendung (die des Planers) und fassung.
- zurueckgestellt, verworfen: die Meilensteine dieser Stände (unten eingeklappt).
- knoepfe: "anlegen" (gesperrt mit kurzem Grund, solange Fragen des Planers offen sind – TL #48355: kein „passt“ je Meilenstein)
  und "ueberarbeiten" – die vorhandenen Wege grobplan.annehmen und planhinweis.
Nicht (TH200 E9): „Was der Planer gefunden hat“, rotes Thema ohne Meilenstein, Fragen-Zeile – Fragen zählen nur im Menü „Fragen“."""
from . import aenderungen_karten, grobplan, planhinweis

WEG_ANLEGEN = "/api/projektweg/grob-freigeben"
WEG_UEBERARBEITEN = "/api/projektweg/ueberarbeiten"
FELDER = ("titel", "ziel", "fertig_wenn", "endet_mit", "nach", "gleichzeitig", "aufwand", "tage", "usd")


def _tid(x):
    s = str(x).upper()
    return int(s[2:]) if s.startswith("TH") else int(s)


def _vorige(con, pid, e):
    """Der Entwurf der gültigen Fassung vor e (ohne Fehler-Fassungen) oder None."""
    vor = None
    for f in grobplan.fassungen(con, pid):
        if f.get("laeuft") or f.get("id") == e["id"]:
            break
        x = grobplan.entwurf(con, pid, f["fassung"])
        if x and x.get("entwurf"):
            vor = x["entwurf"]
    return vor


def _meilensteine(d, vorige):
    v = planhinweis.vergleich(vorige, d)["meilensteine"] if vorige else {"neu": [], "geaendert": []}
    geaendert = dict(v["geaendert"])
    try:
        reihe = [m["schluessel"] for m in grobplan.reihenfolge(d)]
    except Exception:                                    # noqa: BLE001 – ein Kreis wäre schon bei der Prüfung aufgefallen
        reihe = [m["schluessel"] for m in d.get("meilensteine") or []]
    aus = {}
    for m in d.get("meilensteine") or []:
        aus[m["schluessel"]] = {**{k: m.get(k) for k in FELDER}, "schluessel": m["schluessel"],
                                "themen": [_tid(t) for t in m.get("themen") or []],
                                "platz": reihe.index(m["schluessel"]) + 1 if m["schluessel"] in reihe else None,
                                "neu": bool(vorige) and m.get("titel") in v["neu"],
                                "geaendert": list(geaendert.get(m.get("titel")) or [])}
    return aus


def _aenderung(k):
    return {"fassung": k["fassung"], "betroffen_durch": k["betroffen_durch"]}


def _betroffene(k):
    return [{"bogen": m["bogen"], "nr": m["nr"], "titel": m["titel"], "stand": m["stand"], "stand_text": m["stand_text"]}
            for m in k["meilensteine"]]


def _zeilen_vorschlag(con, pid, e, ms, karten):
    stand = {int(k): v for k, v in (e.get("themen") or {}).items()}
    namen = {r["id"]: r["name"] for r in con.execute("SELECT id, name FROM thema WHERE projekt_id = ?", (pid,))}
    gesehen, aus = set(), []
    for tid in sorted(stand):
        zeilen = []
        for m in sorted(ms.values(), key=lambda x: x["platz"] or 0):
            if tid in m["themen"]:
                zeilen.append({"schluessel": m["schluessel"], "titel": m["titel"], "platz": m["platz"], "nach": m["nach"],
                               "aufwand": m["aufwand"], "usd": m["usd"], "siehe_oben": m["schluessel"] in gesehen})
                gesehen.add(m["schluessel"])
        k = karten.get(tid)
        aus.append({"id": tid, "name": namen.get(tid, f"TH{tid}"), "fassung": stand[tid], "meilensteine": zeilen,
                    "aenderung": _aenderung(k) if k else None, "betroffen": _betroffene(k) if k else []})
    return aus


def _boegen(con, pid, status):
    return [{"bogen": r["id"], "nr": r["nr"], "titel": r["titel"]}
            for r in con.execute("SELECT id, nr, titel FROM bogen WHERE projekt_id = ? AND status = ? ORDER BY nr, id", (pid, status))]


def vorschlag(con, pid, e, karten):
    d = e["entwurf"]
    ms = _meilensteine(d, _vorige(con, pid, e))
    themen = _zeilen_vorschlag(con, pid, e, ms, karten)
    antworten = (grobplan.durchsprache(con, pid).get(e.get("fassung")) or {}).get("antworten") or {}
    offen = sum(1 for i in range(len(d.get("fragen") or [])) if str(i) not in antworten)
    grund = f"erst {offen} Frage{'' if offen == 1 else 'n'} unter „Fragen“ beantworten" if offen else None
    return {"kopf": {"fassung": e.get("fassung"), "themen": len(themen), "meilensteine": len(ms)}, "themen": themen,
            "meilensteine": ms, "begruendung": d.get("grund"), "fassung": {"nr": e.get("fassung"), "zeit_utc": e["zeit_utc"],
                                                                           "modell": e.get("modell"), "usd": e.get("usd")},
            "hinweise": planhinweis.offene(con, pid, "grob"),
            "knoepfe": {"anlegen": {"weg": WEG_ANLEGEN, "fassung": e.get("fassung"), "geht": not offen, "grund": grund},
                        "ueberarbeiten": {"weg": WEG_UEBERARBEITEN}}}


def daten(con, pid):
    karten = {k["thema"]: k for k in aenderungen_karten.karten(con, pid)}
    aus = {"stand": "leer", "vorschlag": None, "fehler": None, "laeuft": bool(grobplan.laeuft(con, pid)), "themen": [],
           "zurueckgestellt": _boegen(con, pid, "zurueckgestellt"), "verworfen": _boegen(con, pid, "verworfen")}
    if grobplan.angenommen(con, pid):
        aus["stand"] = "angenommen"
        aus["themen"] = [{"id": k["thema"], "name": k["name"], "fassung": k["fassung"], "meilensteine": [],
                          "aenderung": _aenderung(k), "betroffen": _betroffene(k)} for k in karten.values()]   # nur das Delta (E5)
        return aus
    e = grobplan.entwurf(con, pid)
    if aus["laeuft"]:
        aus["stand"] = "laeuft"
    elif e and not e.get("entwurf"):
        aus.update(stand="fehler", fehler={"fassung": e.get("fassung"), "funde": e.get("fehler") or []})
    elif e:
        v = vorschlag(con, pid, e, karten)
        aus.update(stand="vorschlag", vorschlag=v, themen=v["themen"])
    return aus
