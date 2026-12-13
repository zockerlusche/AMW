"""Schritt 2 Grobplanung nach TH200 E – die Daten der Seite (A2936), ohne Anzeige.

daten(con, pid) liefert, was die Liste und das Seitenfenster zeigen:
- stand: "vorschlag" (jüngste Fassung wartet auf das Ja) · "laeuft" (der Planer schreibt eine Fassung) · "fehler" (die jüngste Fassung
  passte nicht zum Schema) · "angenommen" (nach dem Ja ist der Schritt leer, E4 – nur noch das Delta, E5) · "leer" (noch kein Grobplan).
- aenderungen: Block „Änderungen“ oben, eine Karte je geändertem Thema (aenderungen_karten, A2933).
- vorschlag (nur bei stand "vorschlag"):
  kopf {"fassung", "zeit_utc", "themen", "meilensteine", "ohne"} – „Vorschlag · t Themen → m Meilensteine“;
  themen [{"id", "name", "fassung", "meilensteine": [{"schluessel", "siehe_oben"}], "ohne", "abdeckung"}] – Thema vorne, Meilensteine
    darunter, ab dem 2. Mal „(siehe oben)“, ohne Meilenstein rot (mit dem Grund aus einem Befund „abdeckung“, falls genannt);
  meilensteine {schluessel: alle Felder aus E3 + "platz" (Reihenfolge-Nummer, E6) + "neu" / "geaendert" gegenüber der vorigen Fassung};
  entfallen [Titel] – Meilensteine der vorigen Fassung, die es nicht mehr gibt;
  funde {"befunde": [...], "fragen": [{"nr", "frage", "empfehlung", "themen", "beantwortet"}]} – „Was der Planer gefunden hat“;
    die Fragen selbst zählen nur im Menü „Fragen“ (C5);
  grund, modell, usd, fassungen (Verlauf), hinweise (offene Hinweise an den Planer);
  knoepfe {"uebernehmen": {"weg", "fassung", "geht", "fehlt"}, "ueberarbeiten": {"weg"}} – gesperrt nur bei offenen Fragen
    („erst n Fragen unter Fragen beantworten“, TL #48355: Plan übernehmen ersetzt das „passt“ je Meilenstein); die vorhandenen Wege
    (/api/projektweg/grob-freigeben → grobplan.annehmen, /api/projektweg/ueberarbeiten → planhinweis), nichts Neues.
Nur lesend."""
from . import aenderungen_karten, grobplan, planhinweis

WEG_UEBERNEHMEN = "/api/projektweg/grob-freigeben"
WEG_UEBERARBEITEN = "/api/projektweg/ueberarbeiten"
FELDER = ("titel", "ziel", "fertig_wenn", "endet_mit", "themen", "nach", "gleichzeitig", "aufwand", "tage", "usd")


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


def _vergleich(d, vorige):
    return planhinweis.vergleich(vorige, d)["meilensteine"] if vorige else {"neu": [], "geaendert": [], "entfallen": []}


def _meilensteine(d, vorige):
    v = _vergleich(d, vorige)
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


def _themen(con, pid, e, ms, befunde):
    stand = {int(k): v for k, v in (e.get("themen") or {}).items()}
    namen = {r["id"]: r["name"] for r in con.execute("SELECT id, name FROM thema WHERE projekt_id = ?", (pid,))}
    abdeckung = {}
    for b in befunde:
        if b.get("art") == "abdeckung":
            for t in b.get("themen") or []:
                abdeckung.setdefault(_tid(t), b.get("text"))
    gesehen, aus = set(), []
    for tid in sorted(stand):
        zeilen = []
        for m in ms.values():
            if tid in m["themen"]:
                zeilen.append({"schluessel": m["schluessel"], "siehe_oben": m["schluessel"] in gesehen})
                gesehen.add(m["schluessel"])
        aus.append({"id": tid, "name": namen.get(tid, f"TH{tid}"), "fassung": stand[tid], "meilensteine": zeilen,
                    "ohne": not zeilen, "abdeckung": abdeckung.get(tid) if not zeilen else None})
    return aus


def vorschlag(con, pid, e):
    d = e["entwurf"]
    vorige = _vorige(con, pid, e)
    ms = _meilensteine(d, vorige)
    befunde = [{"art": b.get("art"), "themen": [_tid(t) for t in b.get("themen") or []], "text": b.get("text"), "vorschlag": b.get("vorschlag")}
               for b in d.get("befunde") or []]
    themen = _themen(con, pid, e, ms, befunde)
    antworten = (grobplan.durchsprache(con, pid).get(e.get("fassung")) or {}).get("antworten") or {}
    fragen = [{"nr": i, "frage": q.get("frage"), "empfehlung": q.get("empfehlung"), "themen": [_tid(t) for t in q.get("themen") or []],
               "beantwortet": str(i) in antworten} for i, q in enumerate(d.get("fragen") or [])]
    offen = sum(1 for q in fragen if not q["beantwortet"])         # TL #48355 (A): nur offene Fragen sperren, kein „passt“ je Meilenstein
    fehlt = [f"erst {offen} Frage{'' if offen == 1 else 'n'} unter „Fragen“ beantworten"] if offen else []
    return {"kopf": {"fassung": e.get("fassung"), "zeit_utc": e["zeit_utc"], "themen": len(themen), "meilensteine": len(ms),
                     "ohne": sum(1 for t in themen if t["ohne"])},
            "themen": themen, "meilensteine": ms, "entfallen": _vergleich(d, vorige)["entfallen"], "funde": {"befunde": befunde, "fragen": fragen}, "grund": d.get("grund"),
            "modell": e.get("modell"), "usd": e.get("usd"),
            "fassungen": [{k: f.get(k) for k in ("fassung", "zeit_utc", "modell", "usd", "fehler")} for f in grobplan.fassungen(con, pid)
                          if not f.get("laeuft")],
            "hinweise": planhinweis.offene(con, pid, "grob"),
            "knoepfe": {"uebernehmen": {"weg": WEG_UEBERNEHMEN, "fassung": e.get("fassung"), "geht": not fehlt, "fehlt": fehlt},
                        "ueberarbeiten": {"weg": WEG_UEBERARBEITEN}}}


def daten(con, pid):
    aus = {"stand": "leer", "aenderungen": aenderungen_karten.karten(con, pid), "vorschlag": None, "fehler": None,
           "laeuft": bool(grobplan.laeuft(con, pid))}
    if grobplan.angenommen(con, pid):
        aus["stand"] = "angenommen"
        return aus
    e = grobplan.entwurf(con, pid)
    if aus["laeuft"]:
        aus["stand"] = "laeuft"
    elif e and not e.get("entwurf"):
        aus.update(stand="fehler", fehler={"fassung": e.get("fassung"), "funde": e.get("fehler") or []})
    elif e:
        aus.update(stand="vorschlag", vorschlag=vorschlag(con, pid, e))
    return aus
