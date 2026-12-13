"""A2033 (TH164 F2, Kleinprobe D1516 v3): die Daten für die Seite „Projektweg“ – fünf Schritte als Leiste, je Schritt die Ansicht,
dazu Verlauf, laufende Planer (Fortschritt) und offene Fragen. Nur lesen und zusammenstellen; der Browser hält keinen eigenen
Zustand (G12) – alles kommt aus den Modulen, die den Weg schon führen:

- Leiste: projektweg.sicht (A2023) – Zustand je Schritt, wer dran ist;
- Konzept: themen (Status je Thema, Tor), grobplan.abgeschlossen (A2030);
- Grobplan: grobplan.fassungen/entwurf (jede Fassung bleibt), planhinweis (A2028: Hinweise, Änderungen gegenüber der vorigen);
- Feinplan: Meilensteine mit ihren Paketen in Stufen (planung.wellen), Freigaben (planansicht), Feinplaner (A2031), offene
  Delta-Entwürfe der Planer je Thema (A2027, planansicht.entwuerfe);
- Umsetzung: laufende Meilensteine mit Paket-Status;
- Abschluss: Prüf-Ergebnis (A2029), Abschlussbericht und Abnahme je Meilenstein;
- Verlauf: verlauf.projektweg (A2024), Fortschritt: planer_fortschritt.laufende (A2025).

Handlungen (Konzept abschließen, Grobplan freigeben, Hinweis, Überarbeiten lassen) laufen über aktionen.py → die Module selbst;
sie prüfen Rechte und Reihenfolge (projektweg.uebergang_pruefen, Freigaben je Projekt A2032).
"""
import re

from . import kern, projektweg

AUFTRAG_KURZ = 600                              # A2075: so viel steht gleich da, „mehr“ holt den ganzen Auftrag des Pakets
VERLAUF_GRENZE = 400                            # A2063: je Schritt gefiltert – darum mehr als früher 80
SCHRITT_NR = {s: i for i, s in enumerate(projektweg.SCHRITTE)}


def _themen(con, pid):
    from . import planer, themen
    aus = []
    texte = {}                                                       # A2408: der Thementext steht im Seitenfenster (kein Sprung ins Menü Themen)
    for r in con.execute("SELECT f.thema_id, f.nr, f.text FROM thema_fassung f JOIN thema t ON t.id = f.thema_id WHERE t.projekt_id = ?", (pid,)):
        texte.setdefault(r[0], {})[r[1]] = r[2]
    for t in themen.liste(con, pid):
        z = t.get("zustand") or {}
        fs = texte.get(t["id"]) or {}                                  # P1292: die freigegebene Fassung, sonst die jüngste
        nr = z.get("freigegeben") if z.get("freigegeben") in fs else max(fs, default=None)
        aus.append({"id": t["id"], "name": t["name"], "status": z.get("status"), "markiert": bool(z.get("markiert")),
                    "freigeben": "freigeben" in themen.handlungen(z),          # A2331: der Mensch gibt auch hier frei
                    "handlungen": list(themen.handlungen(z)),                   # A2520 (1): Zurück/Bearbeiten im Seitenfenster statt Themen-Seite
                    "pfleger": t.get("pfleger"), "grund": z.get("grund"),       # A2520 (2): wer dran ist; „neu prüfen“ seit B…
                    "ja_fehlt": z.get("ja_fehlt") or [],                        # A2331: fehlendes Ja von Co/Lead
                    "ja_warten": z.get("ja_warten") or [],                      # A2351: Status „ja“ – wessen Ja vor dem Menschen fehlt
                    "ja_wer": z.get("ja_wer") or [],                            # A2555: mit Namen
                    "freigeben_ohne_ja": bool(z.get("freigeben_ohne_ja")),      # A2555: der Mensch darf trotzdem (mit Rückfrage)
                    "zur_freigabe": ({"fassung": z.get("fassung"), "text": fs.get(z.get("fassung"))}   # A2555: zur Freigabe nur die neueste
                                     if z.get("status") in ("dich", "ja", "pruefen") and z.get("fassung") in fs else None),
                    "veraltet": t.get("veraltet"),                              # A2555 (TL #42001): „veraltet seit B… (Titel)“
                    "gegenlesen": z.get("gegenlesen"),                          # A2345: ohne Knopf steht der Grund im Fenster –
                    "einwaende_offen": z.get("einwaende_offen"),               # dieselben Daten wie die Themen-Seite
                    "text": fs.get(nr) if nr is not None else None, "fassung": nr,
                    "plan": planer.plan_zustand(con, pid, t["id"]) if z.get("status") == "frei" else None})   # A2738 (4)
    return aus


def bestand(con, pid):
    """A2061: Meilensteine aus der Zeit vor dem Grobplan (Projekt mit Bestand, ohne Grobplan-Ja und ohne Grobplan-Fassung) –
    neueste zuerst; [] bei einem neuen Projekt oder sobald es einen Grobplan gibt. A2030 kennt noch keine Übernahme
    (Themen den vorhandenen Meilensteinen zuordnen) – bis dahin zeigt die Seite den Bestand und kein „Konzept abschließen“."""
    from . import grobplan
    if grobplan.angenommen(con, pid) or grobplan.fassungen(con, pid):
        return []
    return alle_meilensteine(con, pid)


def alle_meilensteine(con, pid):
    """A2709 (B3041 Punkt 1): alle Meilensteine des Projekts (geplant, laufend, fertig) mit Zahl der Pakete – laufende zuerst, dann geplante,
    dann fertige, je neueste zuerst. Dieselbe Liste wie der Bestand (A2061), auch mit Grobplan."""
    return [{"bogen": r["id"], "nr": r["nr"], "titel": r["titel"], "status": r["status"], "pakete": r["n"] or 0, "fertig": r["f"] or 0}
            for r in con.execute("SELECT b.id, b.nr, b.titel, b.status, (SELECT count(*) FROM aufgabe a WHERE a.bogen_id = b.id AND a.status != 'verworfen') n,"
                                 " (SELECT count(*) FROM aufgabe a WHERE a.bogen_id = b.id AND a.status = 'fertig') f FROM bogen b"
                                 " WHERE b.projekt_id = ? AND b.status IN ('geplant', 'aktiv', 'fertig')"   # A2949: zurückgestellt zählt hier nicht (Teil „Zurückgestellt“)
                                 " ORDER BY CASE b.status WHEN 'aktiv' THEN 0 WHEN 'geplant' THEN 1 ELSE 2 END, b.id DESC", (pid,))]


def konzept(con, pid, best=None):
    from . import grobplan, themen
    tor = themen.tor(con, pid)
    best = bestand(con, pid) if best is None else best
    return {"themen": _themen(con, pid), "n": tor["n"], "g": tor["g"], "zu": bool(tor["konzept_zu"]),
            "abgeschlossen": bool(grobplan.abgeschlossen(con, pid)), "grob_angenommen": bool(grobplan.angenommen(con, pid)),
            "grob_laeuft": bool(grobplan.laeuft(con, pid)), "bestand": len(best)}


def _meilenstein(m):
    return {k: m.get(k) for k in ("schluessel", "titel", "ziel", "themen", "fertig_wenn", "endet_mit", "nach", "gleichzeitig",
                                  "aufwand", "tage", "usd", "bestehend", "status")}          # A2062: übernommener Bestand


def grob(con, pid):
    """Alle Fassungen des Grobplans (älteste zuerst) mit Meilensteinen, Befunden, Fragen und den Änderungen gegenüber der vorigen
    gültigen Fassung; dazu die Hinweise an den Planer und ob er gerade läuft oder der Grobplan schon angenommen ist."""
    from . import grobplan, planhinweis
    fassungen, vorige = [], None
    ja = grobplan.angenommen(con, pid)
    weg = _verworfene_schluessel(con, pid, ja)
    sprache = grobplan.durchsprache(con, pid)                          # A2408: passt je Meilenstein, Antworten auf Planer-Fragen
    for f in grobplan.fassungen(con, pid):
        if f.get("laeuft"):
            continue
        e = grobplan.entwurf(con, pid, f["fassung"]) or {}
        d = e.get("entwurf")
        x = {"fassung": f["fassung"], "id": f["id"], "zeit_utc": f["zeit_utc"], "modell": f.get("modell"), "usd": f.get("usd"),
             "fehler": f.get("fehler"), "angenommen": f.get("angenommen"), "meilensteine": [], "befunde": [], "fragen": [],
             "grund": None, "aenderung": None, "passt": [], "antworten": {}, "antwort_zeit": {}, "durchgesprochen": False}
        if d:
            x.update(meilensteine=[_meilenstein(m) for m in d.get("meilensteine") or []], befunde=d.get("befunde") or [],
                     fragen=d.get("fragen") or [], grund=d.get("grund"))
            if vorige is not None:
                v = planhinweis.vergleich(vorige, d)["meilensteine"]
                x["aenderung"] = {"neu": v["neu"], "geaendert": [{"titel": t, "felder": fe} for t, fe in v["geaendert"]],
                                  "entfallen": v["entfallen"]}
            vorige = d
            sp = sprache.get(f["fassung"]) or {"passt": set(), "antworten": {}}
            x["passt"] = [m["schluessel"] for m in x["meilensteine"] if m["schluessel"] in sp["passt"]]
            x["antworten"] = sp["antworten"]
            x["antwort_zeit"] = sp.get("zeit") or {}                # A2513 Punkt 8: wann beantwortet (Zeile oder „Fragen“)
            x["durchgesprochen"] = (len(x["passt"]) == len(x["meilensteine"]) > 0
                                    and all(str(i) in sp["antworten"] for i in range(len(x["fragen"]))))
            if ja and weg and f["fassung"] == ja.get("fassung"):           # A2086 (1): verworfene auch in Liste und Zuordnung weglassen
                x["meilensteine"] = [{**m, **{k: [y for y in m.get(k) or [] if y not in weg] for k in ("nach", "gleichzeitig")}}
                                     for m in x["meilensteine"] if m.get("schluessel") not in weg]
        fassungen.append(x)
    return {"fassungen": fassungen, "laeuft": bool(grobplan.laeuft(con, pid)), "bestand": bestand(con, pid), "alle": alle_meilensteine(con, pid),
            "aenderungen": ms_aenderungen(con, pid),                                               # A2861: Ja/Verwerfen an der Zeile
            "angenommen": {"fassung": ja.get("fassung"), "angelegt": ja.get("angelegt") or {}, "n": _gueltige(con, pid, ja)} if ja else None,
            "hinweise": planhinweis.alle(con, pid, "grob") if fassungen else []}


def ms_aenderungen(con, pid):
    """A2861 (A1957): eigene Änderungen des Menschen an einem Meilenstein, über die noch nicht entschieden ist – je Eintrag der Bogen,
    damit Ja/Verwerfen an seiner Zeile stehen. stand: prueft (ohne Knöpfe) | wartet | fehler."""
    from . import planansicht
    return [{**x, "bogen": x["id"]} for x in planansicht._aenderungen(con, pid) if x.get("ebene") == "meilenstein"]


def freigaben(con, pid):
    """A2863 (aus #planung): vorgelegte Spezifikationen und Pläne, die der Mensch freigibt – je Eintrag sein Meilenstein, damit der Knopf
    an dessen Zeile steht. Gibt laut Einstellung der Lead Spezifikationen frei (spec_frei = lead), ist der Mensch dort nicht dran."""
    from . import planung
    w = planung.freigaben_offen(con, pid)
    lead_frei = kern.projekt_wahl(con, pid, "spec_frei") == "lead" and kern.lead(con, pid)
    return {"spezifikationen": [] if lead_frei else [{"bogen": x["bogen_id"], "teil": x["teil"], "version": x["version"], "titel": x["titel"],
                                                       "von": x["vorgelegt_von"]} for x in w["spezifikationen"]],
            "plaene": [{"id": a["id"], "titel": a["titel"], "agent": a["agent"], "plan": a["plan"],
                        "bogen": con.execute("SELECT bogen_id FROM aufgabe WHERE id = ?", (a["id"],)).fetchone()[0]} for a in w["plaene"]]}


def _gueltige(con, pid, ja):
    """A2075: Meilensteine des angenommenen Grobplans ohne die verworfenen – wie der Verlauf „Bestand übernommen: n“."""
    nrn = {int(str(v).lstrip("Mm")) for v in (ja.get("angelegt") or {}).values() if str(v).lstrip("Mm").isdigit()}
    return len(nrn - _verworfene(con, pid))


def _verworfene(con, pid):
    return {r[0] for r in con.execute("SELECT nr FROM bogen WHERE projekt_id = ? AND status = 'verworfen'", (pid,))}


def _verworfene_schluessel(con, pid, ja):
    """A2086 (1): die Schlüssel („M4“) des angenommenen Grobplans, deren Meilenstein verworfen ist – nur für die Anzeige."""
    weg = {f"M{n}" for n in _verworfene(con, pid)}
    return {k for k, v in ((ja or {}).get("angelegt") or {}).items() if str(v).upper() in weg}


def _wer(ap, aufgabe):
    """„Headless · Sonnet“ bzw. „Fenster · CC1“ – Wörter wie im Wörterbuch (TL #31722: nicht „-p sonnet“)."""
    modell = (ap.get("modell") or "").split("/")[-1].split("-")[0].strip()
    if ap.get("art") == "p":
        return "Headless" + (f" · {modell.capitalize()}" if modell else "")
    return "Fenster" + (f" · {aufgabe['agent']}" if aufgabe["agent"] else "")


def _pakete(con, pid, bid):
    from . import arbeitspaket, planung
    rows = con.execute("SELECT * FROM aufgabe WHERE projekt_id = ? AND bogen_id = ? AND status != 'verworfen' ORDER BY rang, id",
                       (pid, bid)).fetchall()
    stufe = planung.wellen(con, [r["id"] for r in rows])
    from . import einmal, leitstand_amw
    bezug = einmal.einmal(con, ("pw_bezug", pid), lambda: leitstand_amw._Bezug(con, pid))   # A2705: M › TH › A wie im Leitstand
    aus = []
    for r in rows:
        ap = arbeitspaket.lesen(con, r["id"])
        nach = [x[0] for x in con.execute("SELECT vor FROM abhaengigkeit WHERE nach = ?", (r["id"],))]
        aus.append({"id": r["id"], "titel": r["titel"], "status": r["status"], "stufe": stufe.get(r["id"], 1), "agent": r["agent"],
                    "art": ap.get("art"), "wer": _wer(ap, r), "modell": ap.get("modell"), "effort": ap.get("effort"),
                    "groesse": r["groesse"], "auftrag": (r["auftrag"] or "")[:AUFTRAG_KURZ], "auftrag_mehr": len(r["auftrag"] or "") > AUFTRAG_KURZ, "pruefbefehl": r["pruefbefehl"],
                    "dateibereich": r["dateibereich"], "nach": nach, "beleg": r["beleg"],
                    "geparkt": r["einstufung"] == "geparkt",           # A2436: im Projektweg markiert
                    "bezug": bezug(r["id"]), "themen": list((bezug._th or {}).get(r["id"]) or [])})   # A2733: M › TH › A im Baum
    return aus


def _meilensteine(con, pid):                         # A2949: zurückgestellte stehen im Teil „Zurückgestellt“ (zurueckgestellt())
    return con.execute("SELECT * FROM bogen WHERE projekt_id = ? AND status IN ('geplant', 'aktiv', 'fertig') ORDER BY nr, id",
                       (pid,)).fetchall()


def fein(con, pid, freigaben):
    """Je Meilenstein: Pakete in Stufen, Plan frei?, Feinplaner läuft?; dazu offene Entwürfe der Planer je Thema (Delta, A2027)."""
    from . import delta_start, feinplanung, planansicht, planfunde, planhinweis
    fehlt = delta_start.unvollstaendig(con, pid)
    warten = delta_start.wartende(con, pid)                  # A2080: aus einer freigegebenen Änderung, noch nicht gestartet
    frei = {f["bogen"]: f["frei"] for f in freigaben["fein"]}
    entwuerfe = feinplanung._ereignisse(con, pid, feinplanung.ENTWURF)
    z = planansicht._zustaende(con, pid)
    aus = []
    for b in _meilensteine(con, pid):
        pakete = _pakete(con, pid, b["id"])
        laeuft = bool(feinplanung.laeuft(con, pid, [b["id"]]))
        letzter = next((e for e in reversed(entwuerfe) if b["id"] in (e.get("boegen") or [])), None)
        fehler = letzter.get("fehler") if letzter and not pakete and not laeuft else None   # A2056: ein abgelehnter Feinplan ist sichtbar
        if not pakete and not laeuft and not fehler:
            continue
        aus.append({"bogen": b["id"], "nr": b["nr"], "titel": b["titel"], "status": b["status"], "ziel": b["ziel"],
                    "abnahme": b["abnahme"], "frei": bool(frei.get(b["id"])), "laeuft": laeuft, "pakete": pakete,
                    "frei_utc": (z.get((b["id"], "plan")) or {}).get("zeit_utc") if frei.get(b["id"]) else None,   # A2709: Plan freigegeben am
                    "ms_frei": bool((z.get((b["id"], "grob")) or {}).get("an")),   # A2569 (6): ist der Meilenstein selbst (grob) frei?
                    "fehler": ([fehler] if isinstance(fehler, str) else list(fehler)) if fehler else None,
                    "gruende": planfunde.deuten(con, pid, fehler) if fehler else [],          # A2076: in Menschensprache
                    "fassung": letzter.get("fassung") if letzter else None,
                    "start_fehlt": fehlt.get(b["id"]) or [],
                    "delta_start": (lambda w: {"thema": w["thema"], "fehler": w["fehler"]} if w else None)(warten.get(b["id"]))})
    namen = {t["id"]: t["name"] for t in _themen(con, pid)}
    e = planansicht.entwuerfe(con, pid, namen)
    from . import planer
    delta, delta_fehler = [], []
    for x in e["entwuerfe"]:
        letzter = planer.letzter_entwurf(con, pid, x["thema"]) or {}
        d = letzter.get("entwurf") or {}
        if letzter.get("fehler") and _ist_aenderung(con, pid, x["thema"], letzter):    # A2076: gescheiterte Änderung – mit Grund
            delta_fehler.append({"thema": x["thema"], "name": x["name"], "eid": x["eid"], "fassung": letzter.get("fassung"),
                                 "gruende": planfunde.deuten(con, pid, letzter["fehler"]),
                                 "hinweise": planhinweis.offene(con, pid, x["thema"])})
        if d.get("delta"):
            ja = x.get("ja") or planansicht.aenderung_ja(con, pid, d)           # A2112: derselbe Knopf wie in Planung › Meilensteine
            delta.append({**{k: v for k, v in x.items() if k != "zeilen"}, "wer": delta_start.wer(con, pid, d), "ja": ja,
                          "neuer_ms": ja["neuer_ms"], "startet": ja["startet"], **_entwurf_karten(con, pid, d),
                          "hinweise": planhinweis.offene(con, pid, x["thema"])})
    delta_fehler += _teilweise(con, pid, namen)
    da = {x["bogen"] for x in aus}
    naechster = next(({"bogen": b["id"], "nr": b["nr"], "titel": b["titel"]} for b in _meilensteine(con, pid)      # A2086 (8)
                      if b["status"] == "geplant" and b["id"] not in da), None)
    ohne_plan = [{"bogen": b["id"], "nr": b["nr"], "titel": b["titel"], "status": b["status"],            # A2408: je offenem Meilenstein eine Zeile
                  "ziel": b["ziel"], "abnahme": b["abnahme"]}                                           # A2520 (3): fürs Seitenfenster
                 for b in _meilensteine(con, pid) if b["status"] in ("geplant", "aktiv") and b["id"] not in da]
    return {"meilensteine": aus, "delta": delta, "delta_fehler": delta_fehler, "lead_klaert": lead_klaert(con, pid), "naechster": naechster,
            "ohne_plan": ohne_plan}


def lead_klaert(con, pid):
    """B2938: Ein gescheiterter Planer ist zuerst Sache des Leads – sein Name, oder None (kein Lead: der Mensch)."""
    lead = kern.lead(con, pid)
    return lead if lead and lead != kern.ENTWICKLER else None


def _teilweise(con, pid, namen):
    """A2080 (4): das jüngste Ja zu einer Änderung brach beim Anlegen ab – solange kein neuer Entwurf vorliegt, steht es da."""
    from . import planer, planhinweis
    aus = []
    for tid, name in sorted(namen.items()):
        ja = planer._ereignisse(con, pid, tid, planer.JA)
        e = planer.letzter_entwurf(con, pid, tid) if ja and ja[-1].get("abgebrochen") else None
        if e and e["id"] < ja[-1]["id"] and (e.get("entwurf") or {}).get("delta") and not planer.laeuft(con, pid, tid):
            def titel(liste):
                return ", ".join(f"„{t or a}“" for a in liste for t in [_paket_titel(con, pid, a)[1]])
            j = ja[-1]
            bestehend = {m["schluessel"] for m in (e.get("entwurf") or {}).get("meilensteine") or [] if m.get("bestehend")}
            da = ", ".join(str(v) for k, v in (j.get("angelegt") or {}).items() if k not in bestehend)
            gruende = [{"art": "teil_" + art, "x": {"x": text}} for art, text in (
                ("angelegt", da), ("geaendert", titel(j.get("geaendert") or [])), ("verworfen", titel(j.get("verworfen") or [])),
                ("offen", ", ".join(y for y in (titel(j.get("offen") or []), ", ".join(f"„{t}“" for t in j.get("offen_neu") or [])) if y))) if text]
            aus.append({"thema": tid, "name": name, "eid": e["id"], "fassung": e.get("fassung"), "teilweise": True,
                        "gruende": gruende + [{"art": "teil_lead", "x": {}}], "hinweise": planhinweis.offene(con, pid, tid)})
    return aus


def _fehler_wort(fehler):
    """A2086 (4): nur teilweise umgesetzt ist kein „Plan passte nicht“."""
    teil = sum(1 for x in fehler if x.get("teilweise"))
    return "teilweise umgesetzt" if teil == len(fehler) else "der Plan passte nicht" if not teil else "zu klären"


def _ist_aenderung(con, pid, tid, e):
    """Gehört dieser abgelehnte Entwurf zur freigegebenen Fassung und war er eine Konzeptänderung? Ältere Ereignisse ohne das Feld
    delta: nach dem heutigen Stand des Themas."""
    from . import planer, planer_delta, themen
    if themen.status(con, themen.finden(con, pid, tid)).get("freigegeben") != e.get("fassung") or planer.geklaert(con, pid, tid, e["id"]):
        return False
    return bool(e.get("delta")) or planer_delta.kontext(con, pid, tid) is not None


def _paket_titel(con, pid, ref):
    try:
        aid = int(str(ref).lstrip("Aa"))
    except ValueError:
        return None, None
    r = con.execute("SELECT id, titel FROM aufgabe WHERE id = ? AND projekt_id = ?", (aid, pid)).fetchone()
    return (r["id"], r["titel"]) if r else (aid, None)


def _entwurf_karten(con, pid, d):
    """A2065: ein Entwurf des Planers (auch ein Delta) als Karten – neue Pakete in Stufen (aus „nach“ innerhalb des Entwurfs),
    „wer“ in Worten, Ziel-Meilenstein mit Projektnummer (bestehend) oder als neu; dazu geändert/verworfen mit dem bisherigen Titel.
    Auftrag, Abnahme-Befehl, Bereiche und Grund nur für das Seitenfenster."""
    ms = {m.get("schluessel"): m for m in d.get("meilensteine") or []}

    def ziel(k):
        m = ms.get(k) or {}
        if m.get("bestehend"):
            r = con.execute("SELECT nr, titel FROM bogen WHERE projekt_id = ? AND nr = ?", (pid, m["bestehend"])).fetchone()   # die Projektnummer
            return {"nr": m["bestehend"], "titel": r["titel"] if r else None, "neu": False}
        return {"nr": None, "titel": m.get("titel") or k, "neu": True}
    pakete = d.get("pakete") or []
    nach_key = {x.get("schluessel"): [v for v in x.get("nach") or [] if v in {y.get("schluessel") for y in pakete}] for x in pakete}
    stufe = {}

    def tiefe(k, pfad=()):
        if k in stufe:
            return stufe[k]
        if k in pfad:
            return 1
        stufe[k] = 1 + max((tiefe(v, pfad + (k,)) for v in nach_key.get(k) or []), default=0)
        return stufe[k]
    karten = []
    for x in pakete:
        modell = (x.get("modell") or "").capitalize()
        karten.append({"schluessel": x.get("schluessel"), "titel": x.get("titel"), "stufe": tiefe(x.get("schluessel")),
                       "wer": ("Headless" + (f" · {modell}" if modell else "")) if x.get("ausfuehrung") == "p" else "Fenster",
                       "groesse": x.get("groesse"), "ziel": ziel(x.get("meilenstein")), "auftrag": x.get("auftrag") or "",
                       "abnahme": x.get("abnahme_befehl"), "bereiche": x.get("bereiche"), "grund": x.get("interaktiv_grund"),
                       "nach": x.get("nach") or []})
    aendern, verwerfen, nacharbeit = [], [], []
    for y in d.get("aendern") or []:
        aid, alt = _paket_titel(con, pid, y.get("paket"))
        aendern.append({"aufgabe": aid, "alt": alt, "titel": y.get("titel"), "grund": y.get("grund")})
    for y in d.get("verwerfen") or []:
        aid, alt = _paket_titel(con, pid, y.get("paket"))
        verwerfen.append({"aufgabe": aid, "alt": alt, "grund": y.get("grund")})
    for y in d.get("nacharbeit") or []:                      # A2059: nur, was der Planer ausdrücklich als Nacharbeit nennt
        aid, alt = _paket_titel(con, pid, y.get("paket"))
        nacharbeit.append({"aufgabe": aid, "alt": alt, "grund": y.get("grund")})
    ziele = []
    for k in karten:
        z = k["ziel"]
        if z not in ziele:
            ziele.append(z)
    return {"karten": karten, "aendern": aendern, "verwerfen": verwerfen, "nacharbeit": nacharbeit, "ziele": ziele}


def umsetzung(con, pid, fein_):
    """Die laufenden Meilensteine mit ihren Paketen. A2513 (5, TL #41360): ALLE aktiven – auch einer, den die Feinplanung nicht kennt
    (ohne Pakete, z. B. von Hand angelegt), steht da; je Meilenstein fertig/offen für die zugeklappte Zeile."""
    laufend = [m for m in fein_["meilensteine"] if m["status"] == "aktiv"]
    da = {m["bogen"] for m in laufend}
    laufend += [{"bogen": b["id"], "nr": b["nr"], "titel": b["titel"], "status": b["status"], "ziel": b["ziel"], "abnahme": b["abnahme"],
                 "frei": False, "laeuft": False, "pakete": [], "fehler": None, "gruende": [], "fassung": None, "start_fehlt": [], "delta_start": None}
                for b in _meilensteine(con, pid) if b["status"] == "aktiv" and b["id"] not in da]
    laufend.sort(key=lambda m: (m["nr"], m["bogen"]))
    for m in laufend:
        m["fertig"] = sum(p["status"] == "fertig" for p in m["pakete"])
        m["offen"] = sum(p["status"] not in ("fertig", "verworfen") and not p.get("geparkt") for p in m["pakete"])   # A2731: ohne Zurückgestellte
    return {"meilensteine": laufend, "ohne_ms": _ohne_ms(con, pid)}


def _ohne_ms(con, pid):
    """A2731: offene Pakete ohne Meilenstein (Eingang) – eine eigene Zeile „Ohne Meilenstein“ in der Umsetzung."""
    from . import leitstand_amw
    bezug = leitstand_amw._Bezug(con, pid)
    return [{"id": r["id"], "titel": r["titel"], "status": r["status"], "agent": r["agent"], "stufe": 1, "nach": [], "bezug": bezug(r["id"])}
            for r in con.execute("SELECT id, titel, status, agent FROM aufgabe WHERE projekt_id = ? AND bogen_id IS NULL"
                                 " AND status IN ('wartet', 'laeuft', 'blockiert') AND einstufung != 'geparkt' ORDER BY rang, id", (pid,))]


# A2731: in welchem Schritt ein geparktes Paket steht – nach dem Stand seines Meilensteins (ohne Meilenstein: Umsetzung, wie der Eingang)
ZURUECK_MS = {"fein": ("geplant",), "umsetzung": (None, "aktiv", "verworfen"), "abschluss": ("fertig",)}


def zurueckgestellt(con, pid):
    """A2731 (Marcel F5568): je Schritt, was zurückgestellt ist – [{"art": "aufgabe"|"bogen", "id", "titel", "bezug", "grund", "von",
    "zeit_utc"}]. Grobplanung: geparkte Meilensteine; Feinplanung, Umsetzung, Abschluss: geparkte Pakete nach dem Stand ihres Meilensteins.
    Themen kennen kein Parken – das Konzept bleibt leer (nichts erfunden). Zurückgestellte Plan-Entwürfe (A2118) zeigt die Seite in der
    Feinplanung aus fein.delta."""
    from . import leitstand_amw, parken
    aus = {s: [] for s in projektweg.SCHRITTE}
    for bid, g in parken.geparkte_boegen(con, pid).items():
        b = con.execute("SELECT nr, titel FROM bogen WHERE id = ? AND projekt_id = ?", (bid, pid)).fetchone()
        if b:
            aus["grob"].append({"art": "bogen", "id": bid, "titel": b["titel"], "bezug": f"M{b['nr']}", "grund": g.get("grund") or "",
                                "von": g.get("von"), "zeit_utc": g.get("zeit_utc")})
    gp = parken.geparkte_aufgaben(con, pid)
    if gp:
        bezug = leitstand_amw._Bezug(con, pid)
        for r in con.execute(f"SELECT a.id, a.titel, b.status AS ms FROM aufgabe a LEFT JOIN bogen b ON b.id = a.bogen_id"
                             f" WHERE a.id IN ({','.join('?' * len(gp))}) ORDER BY a.id", tuple(gp)):
            s = next((k for k, ms in ZURUECK_MS.items() if r["ms"] in ms), "umsetzung")
            g = gp[r["id"]]
            aus[s].append({"art": "aufgabe", "id": r["id"], "titel": r["titel"], "bezug": bezug(r["id"]), "grund": g.get("grund") or "",
                           "von": g.get("von"), "zeit_utc": g.get("zeit_utc")})
    return aus


def _fein_wirklich_fertig(con, pid, schritte, f, ich):
    """A2513 (4, B3014): ✓ an der Feinplanung nur, wenn sie wirklich fertig ist – kein Meilenstein mehr geplant (alle Pläne frei und
    gestartet). Das Tor schließt schon, sobald einer läuft (tore.stand: Umsetzung darf beginnen); das bleibt – nur die Anzeige und
    wer dran ist: ● statt ✓, solange noch ein Meilenstein auf seinen Plan, sein Ja oder seinen Start wartet."""
    x = next(s for s in schritte if s["schritt"] == "fein")
    if x["zustand"] != "erledigt":
        return
    alle = f["meilensteine"] + f["ohne_plan"]
    if not any(m["status"] == "geplant" for m in alle):
        return
    wartet = any(m["status"] == "geplant" and m.get("pakete") and not m.get("frei") for m in alle)
    wer = projektweg._freigebende(con, pid, "plan") if wartet else projektweg._lead(con, pid)
    x.update(zustand="dran", zeichen=projektweg.ZEICHEN["dran"], wer=wer, bei_dir=ich in wer)


MS_VERWERFEN_PAKETE = ("ohne", "mit")


def meilenstein_verwerfen(con, pid, von, bid, grund, pakete="ohne"):
    """A2569 (7, TL #41367): „Meilenstein verwerfen“ an der Zeile im Projektweg – nur der Mensch, mit Grund. Die offenen Pakete gehen
    ohne Meilenstein weiter („ohne“) oder werden mit ihm verworfen („mit“; ein laufendes Paket verwirft die Seite nicht – dann „ohne“).
    {"meilenstein", "pakete": [A…], "wie"}"""
    from . import db, meilensteine, planung
    if von != kern.ENTWICKLER:
        raise kern.AmwFehler("Einen Meilenstein verwirft nur der Mensch")
    grund = " ".join(str(grund or "").split())
    if not grund:
        raise kern.AmwFehler("Ohne Grund wird kein Meilenstein verworfen")
    if pakete not in MS_VERWERFEN_PAKETE:
        raise kern.AmwFehler("Pakete: ohne | mit")
    b = planung.bogen_zeile(con, pid, bid)
    m = meilensteine.name(con, bid)
    if b["status"] not in ("geplant", "aktiv"):
        raise kern.AmwFehler(f"{m} ist {b['status']}")
    offen = con.execute("SELECT id, status FROM aufgabe WHERE bogen_id = ? AND status NOT IN ('fertig', 'verworfen') ORDER BY id",
                        (bid,)).fetchall()
    if pakete == "mit" and (laeuft := [f"A{r['id']}" for r in offen if r["status"] == "laeuft"]):
        raise kern.AmwFehler(f"{', '.join(laeuft)} läuft gerade – mit dem Meilenstein verwerfen geht dann nicht; „ohne Meilenstein weiter“ wählen")
    if pakete == "mit":
        for r in offen:
            kern.aufgabe_status(con, pid, von, r["id"], "verwerfen", beleg=f"{m} verworfen: {grund}", automatik=True)
    else:
        with db.schreiben(con):
            for r in offen:
                con.execute("UPDATE aufgabe SET bogen_id = NULL, geaendert_utc = ? WHERE id = ?", (db.jetzt(), r["id"]))
                planung._log(con, pid, von, "aufgabe_bogen", f"{bid} → –", aufgabe_id=r["id"])   # wie schritt_setzen (workbench liest „<bogen> → …“)
    planung.bogen_status(con, pid, von, bid, "verworfen")
    with db.schreiben(con):
        planung._log(con, pid, von, "bogen_verworfen", grund, bogen_id=bid)
    return {"meilenstein": m, "pakete": [f"A{r['id']}" for r in offen], "wie": pakete}


def pruefung_starten(con, pid, von, bid):
    """A2064 (TL #32217): Meilensteine, die vor A2029 „bereit zur Abnahme“ wurden, bekommen ihre Prüfung nie von selbst – der
    Mensch (oder der Lead) holt sie nach: Gesamttest und Prüfer gegen das Konzept (abschluss.vor_bereit, Tagesgrenze der Planer
    gilt). Rückgabe {"ergebnis": "pruefung" | "melden" | "nacharbeit"}."""
    from . import abschluss as ab, abschlusslage, planautomatik
    if not (von == kern.ENTWICKLER or kern.ist_lead(con, pid, von)):
        raise kern.AmwFehler("Die Abschlussprüfung holen der Mensch oder der Lead nach")
    b = con.execute("SELECT * FROM bogen WHERE id = ? AND projekt_id = ?", (bid, pid)).fetchone()
    if not b:
        from . import meilensteine
        raise kern.AmwFehler(meilensteine.unbekannt(bid))
    if abschlusslage.ruht(con, b):
        raise kern.AmwFehler(f"M{b['nr']} ist laufend – die Prüfung startet, wenn er vorgelegt wird: amw bogen vorlegen M{b['nr']}")
    if not planautomatik.bereit_zur_abnahme(con, b):
        raise kern.AmwFehler(f"M{b['nr']} ist nicht bereit zur Abnahme – die Prüfung startet die AMW selbst, wenn alle Pakete fertig sind")
    e = abschlusslage.ergebnis(con, pid, b)
    if e and not ab.erneut_moeglich(con, pid, e):                  # A2072: ein Ergebnis mit Fehler zählt nicht – erneut starten geht; A2088: auch
        raise kern.AmwFehler(f"M{b['nr']} hat schon ein Prüf-Ergebnis – bei Bedarf Nacharbeit anfordern")
    stand = abschlusslage.stand(con, b)
    if ab._laeuft(con, pid, bid, stand):
        raise kern.AmwFehler(f"M{b['nr']}: die Prüfung läuft schon")
    return {"ergebnis": ab.vor_bereit(con, pid, b, stand, erneut=True)}


def abschluss(con, pid, freigaben):
    from . import abschluss as ab, abschlusslage, veroeffentlichung
    aus, ver = [], veroeffentlichung.modus(con, pid) == "meilenstein"
    for a in freigaben["abnahme"]:
        b = con.execute("SELECT * FROM bogen WHERE id = ?", (a["bogen"],)).fetchone()
        lage = abschlusslage.lage(con, pid, b)            # A2082: wie es steht und wer dran ist – die Seite rechnet nichts davon selbst
        e = {} if lage == "laeuft" else (abschlusslage.ergebnis(con, pid, b) if lage else ab.ergebnis(con, pid, a["bogen"])) or {}
        aus.append({"bogen": a["bogen"], "nr": a["nr"], "titel": a["titel"], "status": b["status"], "frei": a["frei"],
                    "bereit": lage is not None, "bericht": a["bericht"], "lage": lage,
                    "veroeffentlicht": veroeffentlichung.stand(con, pid, a["bogen"]) if a["frei"] else None,                   # A2679
                    "veroeffentlichen": ver,                     # A2894: die Rückfrage vor der Abnahme sagt, dass danach veröffentlicht wird
                    "auslieferung": abschlusslage.auslieferung(con, pid, b) if lage == abschlusslage.AUSLIEFERUNG else [],               # A2116
                    "bei_dir": abschlusslage.bei_mensch(con, pid, lage),
                    "lage_zaehlt": abschlusslage.wie_vorbehalt(con, pid, lage),
                    "pruefung_laeuft": lage == "laeuft",
                    "pakete": con.execute("SELECT count(*) FROM aufgabe WHERE bogen_id = ? AND status != 'verworfen'", (a["bogen"],)).fetchone()[0],
                    "pruefung": {"test": e.get("test"), "themen": e.get("themen") or [], "vorfuehrung": e.get("vorfuehrung") or [],
                                 "ok": e.get("ok"), "fehler": bool(e.get("fehler")), "gruende": ab.deuten(e.get("fehler")),
                                 "ziel": ab.ohne_vorsatz(e.get("ziel")), "zielsatz": ab.zielsatz(b), **_belege(con, e, a["frei"])} if e else None})
    return aus


def _belege(con, e, frei):
    """A2088: Vorbehalte und – solange nicht abgenommen – die geprüften Pakete je Thema für die Karte (Einzelheiten auf Klick)."""
    from . import abschluss as ab
    aus = {"vorbehalte": e.get("vorbehalte") or [], "alt": ab.alt(con, e), "nicht_pruefbar": bool(e.get("nicht_pruefbar")), "stand": None, "pakete": []}
    b = e.get("belege")
    if b and not frei:
        aus["stand"] = {"zweig": b.get("zweig"), "sha": (b.get("sha") or "")[:8] or None}
        aus["pakete"] = [{"id": p["paket"], "titel": p["titel"], "befund": p["befund"], "grund": p["grund"], "sha": (p["sha"] or "")[:8] or None,
                          "commits": [s[:8] for s in p.get("commits") or []], "dateien": p["dateien"], "mehr": p["mehr"], "themen": [f"TH{t}" for t in p["themen"]]} for p in b["pakete"]]
    return aus


def laufende(con, pid):
    """A2082: Meilensteine, die als laufend geschaltet sind – [{"bogen", "nr", "titel", "ruht"}]; ruht: noch nicht vorgelegt."""
    from . import abschlusslage
    return [{"bogen": b["id"], "nr": b["nr"], "titel": b["titel"], "ruht": abschlusslage.ruht(con, b)}
            for b in con.execute("SELECT * FROM bogen WHERE projekt_id = ? AND status IN ('geplant', 'aktiv') ORDER BY nr, id", (pid,)).fetchall()   # A2949: zurückgestellt zählt hier nicht
            if abschlusslage.laufend(con, b["id"])]


def fragen(con, pid):
    """Offene Fragen an den Menschen wie auf der Seite „Fragen“ (workbench.daten_fragen – dieselbe Karte, dort beantwortbar), je
    Frage dazu, woraus sie stammt: Paket (Titel, Meilenstein) oder ohne Paket (vom Planer bzw. Lead, A2021)."""
    from . import workbench
    lead, aus = kern.lead(con, pid), []
    for f in workbench.daten_fragen(con, pid):
        paket = con.execute("SELECT titel, bogen_id FROM aufgabe WHERE id = ?", (f["aufgabe_id"],)).fetchone() if f.get("aufgabe_id") else None
        aus.append({**f, "paket": paket["titel"] if paket else None, "bogen": paket["bogen_id"] if paket else None,
                    "vom_lead": f.get("von") == lead})
    return aus


_SCHRITT_ART = {
    "konzept": ("thema_vorgelegt", "thema_bearbeitet", "thema_freigegeben", "thema_zurueck", "thema_ja", "thema_loeschen_markiert",
                "thema_markierung_aufgehoben", "thema_gegenlesen", "thema_gegengelesen", "konzept_uebernommen", "konzept_abschluss_ja",
                "konzept_abschluss"),
    "grob": ("grobplan_angestossen", "grobplan_entwurf", "grobplan_ja_stimme", "grobplan_ja"),
    "fein": ("thema_planer", "thema_planentwurf", "thema_plan_ja", "thema_nichts_zu_bauen"),   # ein Planer zu einer Konzeptänderung gehört zu Fein
    "abschluss": ("abschluss_bericht",),
}
_ART_SCHRITT = {art: schritt for schritt, arten in _SCHRITT_ART.items() for art in arten}
ZEILE_MAX = 140
_TH = re.compile(r"\bTH(\d+)\b")
_KUERZEL = re.compile(r"(#\d+|\b[PF]\d+\b)")


def _schritt_des_eintrags(e):
    """Zu welchem Schritt gehört ein Eintrag im Verlauf? (A2063, TL #32153)"""
    art, text = e["art"], e.get("text") or ""
    if art in _ART_SCHRITT:
        return _ART_SCHRITT[art]
    if art in ("meilenstein_frei", "meilenstein_ja"):
        return "grob" if "Grobplan" in text else "abschluss" if "Abschluss" in text else "fein"
    if art == "plan_hinweis":
        return "grob" if "– Grobplan" in text else "fein"
    return {"pruefer": "abschluss", "planer": "fein"}.get(e.get("rolle"), "umsetzung")   # eigens gespeicherte Ereignisse (A2024)


def verlauf_lesbar(eintraege, namen, saetze=None):
    """Je Eintrag: Schritt, eine Zeile in Menschensprache (Thema mit Namen statt TH-Nummer, ohne interne Kürzel wie #…, P4, F4),
    der ganze Text nur, wenn er länger ist (auf Klick). saetze (A2076): macht aus den Funden eines Eintrags Sätze – als Grund auf Klick."""
    aus = []
    for e in eintraege:
        text = _TH.sub(lambda m: f"Thema „{namen[int(m.group(1))]}“" if int(m.group(1)) in namen else m.group(0), e.get("text") or "")
        text = re.sub(r"\s{2,}", " ", _KUERZEL.sub("", text)).strip(" ·–,")
        zeile = text if len(text) <= ZEILE_MAX else text[:ZEILE_MAX].rsplit(" ", 1)[0] + " …"
        lang = text if zeile != text else e.get("mehr")        # A2075: z. B. die Meilensteine einer Übernahme
        grund = saetze(e["fehler"]) if saetze and e.get("fehler") else None
        if grund:
            lang = (lang + " – " if lang else "") + " ".join(grund)
        aus.append({**{k: v for k, v in e.items() if k not in ("fehler", "mehr")}, "schritt": e.get("schritt") or _schritt_des_eintrags(e), "zeile": zeile, "lang": lang})
    return aus


def verlauf_gesamt(con, pid, namen=None):
    """Der Verlauf der Seite (A2077): gespeicherte Ereignisse des Projektwegs und die abgeleiteten (verlauf_quellen), je Schritt."""
    from . import planfunde, verlauf, verlauf_quellen
    if namen is None:
        namen = {r["id"]: r["name"] for r in con.execute("SELECT id, name FROM thema WHERE projekt_id = ?", (pid,))}
    weg = verlauf.projektweg(con, pid, grenze=VERLAUF_GRENZE, buendeln=True)
    return verlauf_lesbar(verlauf_quellen.gesamt(con, pid, weg, _schritt_des_eintrags), namen, lambda x: planfunde.saetze(con, pid, x))


def _abnahme_dran(con, pid, schritte, dran, f, u, ab, ich):
    """A2080 (7): wartet ein Meilenstein auf seine Abnahme, ist Abschluss dran; sind alle Pakete aller laufenden Meilensteine
    fertig, ist Umsetzung nicht mehr dran (erledigt, wenn nichts mehr geplant ist – sonst offen). Rückgabe: der Schritt, der dran ist."""
    je = {x["schritt"]: x for x in schritte}
    alles_fertig = bool(u["meilensteine"]) and all(m["pakete"] and all(p["status"] in ("fertig", "verworfen") for p in m["pakete"])
                                                   for m in u["meilensteine"])
    um = je["umsetzung"]
    if alles_fertig and um["zustand"] == "dran":
        geplant = con.execute("SELECT 1 FROM bogen WHERE projekt_id = ? AND status = 'geplant' LIMIT 1", (pid,)).fetchone()
        z = "offen" if geplant else "erledigt"
        um.update(zustand=z, zeichen=projektweg.ZEICHEN[z], wer=[], bei_dir=False)
    if any(x["bereit"] and not x["frei"] for x in ab):
        from . import abschlusslage
        offen = [x for x in ab if x["bereit"] and not x["frei"]]
        wer = ([] if all(x["lage"] == abschlusslage.AUSLIEFERUNG for x in offen) and not kern.lead(con, pid)      # A2116: niemand ist dran
               else projektweg._freigebende(con, pid, "abschluss") if any(x["bei_dir"] and not x["frei"] for x in ab)
               else projektweg._lead(con, pid))              # A2082 (B2938): fehlt die Prüfung oder ging sie nicht, ist der Lead dran
        je["abschluss"].update(zustand="dran", zeichen=projektweg.ZEICHEN["dran"], wer=wer, bei_dir=ich in wer)
        if dran is None or (dran == "umsetzung" and alles_fertig):
            dran = "abschluss"
    return dran


def _trotz_offenem_konzept(schritte, g, u, fr):
    """A2091 (10): wartet wieder eine Fassung im Konzept, gelten die Schritte danach als offen – laufen aber Meilensteine, stimmt die
    Anzeige ○ nicht: Umsetzung bleibt ●, die angenommene Grobplanung ✓. Nur die Anzeige; wer dran ist und jede Freigabe-Regel bleiben."""
    je = {x["schritt"]: x for x in schritte}
    if not any(p["status"] not in ("fertig", "verworfen") for m in u["meilensteine"] for p in m["pakete"]):
        return
    for s, z in (("grob", "erledigt" if g["angenommen"] and fr["grob"]["n"] == fr["grob"]["g"] else None), ("umsetzung", "dran")):
        if z and je[s]["zustand"] == "offen":
            je[s].update(zustand=z, zeichen=projektweg.ZEICHEN[z])


def _grob_fragen_offen(schritte, g, ich):
    """A2513 Punkt 8 (Marcel 14:46): kein ✓ am Grobplan, solange eine Frage des Planers zum angenommenen Grobplan offen ist – ● und bei
    dir (die Antwort gibt der Mensch, an der Meilenstein-Zeile). Nur die Anzeige; das Tor und die Freigaben bleiben."""
    ja = (g.get("angenommen") or {}).get("fassung")
    f = next((x for x in g["fassungen"] if x["fassung"] == ja), None) if ja is not None else None
    if not f or not any(str(i) not in (f.get("antworten") or {}) for i in range(len(f.get("fragen") or []))):
        return
    x = next(s for s in schritte if s["schritt"] == "grob")
    if x["zustand"] == "erledigt":
        x.update(zustand="dran", zeichen=projektweg.ZEICHEN["dran"], wer=[ich], bei_dir=True)


LAUF_SCHRITT = {"gegenlesen": "konzept", "grobplaner": "grob", "feinplaner": "fein", "planer": "fein", "abschluss": "abschluss"}


def laeufe(con, pid):
    """A2078: was gerade läuft – mit Schritt, wer es ausgelöst hat (Rolle) und ob der Mensch es selbst angeklickt hat („mein“:
    nur dann öffnet sich das Fenster). Alte Einträge ohne Auslöser: kein Fenster."""
    from . import abschluss as ab, planer_fortschritt
    aus = []
    for l in planer_fortschritt.laufende(con, pid) + ab.laufende(con, pid):
        a = l.get("ausloeser")
        rolle = ("mensch" if a == kern.ENTWICKLER else "amw" if a == "AMW" else "lead" if a and kern.ist_lead(con, pid, a)
                 else "co" if a and kern.ist_co(con, pid, a) else "agent" if a else None)
        aus.append({**l, "schritt": LAUF_SCHRITT.get(l.get("art"), "fein"), "rolle": rolle, "mein": rolle == "mensch" and l.get("anlass") == "klick"})
    return aus


def ms_themen(con, pid):
    """A2893 (3): Themen je Meilenstein {bogen_id: [TH-Nummern]} – dieselbe Ableitung wie tore._meilensteine (Themen seiner Pakete,
    TH… im Ziel), nicht nur aus der angenommenen Grobplan-Fassung."""
    from . import tore
    return {m["id"]: sorted(m["themen"]) for m in tore._meilensteine(con, pid)}


def daten(con, pid):
    """Alles für die Seite in einer Antwort (eine Anfrage je Neuzeichnen, auch online)."""
    s = projektweg.sicht(con, pid)
    fr = s["freigaben"]
    f = fein(con, pid, fr)
    ich = kern.entwickler_name(con, pid)
    g = grob(con, pid)
    schritte = []
    for x in s["schritte"]:
        wer = x.get("wer") or []
        if x["schritt"] == "grob" and x["zustand"] == "dran" and g["fassungen"] and not g["angenommen"] and not g["laeuft"]                 and not g["fassungen"][-1]["fehler"]:
            wer = projektweg._freigebende(con, pid, "grob")      # A2030: ein Grobplan liegt vor – das Ja gibt, wer Grobpläne freigibt
        schritte.append({**x, "wer": wer, "nr": SCHRITT_NR[x["schritt"]], "bei_dir": x["zustand"] == "dran" and ich in wer})
    dran = s["dran"]
    lead = f["lead_klaert"]
    fehler_wer = [lead] if lead else projektweg._freigebende(con, pid, "plan")      # A2076/B2938: zuerst der Lead, ohne Lead der Mensch
    if any(m["fehler"] and m["status"] == "geplant" for m in f["meilensteine"]) and not any(
            m["pakete"] and not m["frei"] and m["status"] == "geplant" for m in f["meilensteine"]):
        wer_plan = fehler_wer
        for x in schritte:
            if x["schritt"] == "fein" and x["zustand"] == "dran":
                x.update(wer=wer_plan, bei_dir=ich in wer_plan)
    start = [m for m in f["meilensteine"] if m["delta_start"]]         # A2080 (5): wartet auf „freigeben und starten“
    delta = [x for x in f["delta"] if not x.get("wartet")]        # A2118: ein zurückgestellter Entwurf wartet auf niemanden
    if delta or f["delta_fehler"] or start:                  # A2076: auch eine gescheiterte Änderung; A2068: eine offene Änderung wartet auf ihr Ja – auch nach erledigtem Feinplan
        wer_plan = delta[0]["wer"] if delta else [ich] if start else fehler_wer
        for x in schritte:
            if x["schritt"] == "fein":
                x.update(zustand="dran", zeichen=projektweg.ZEICHEN["dran"], wer=wer_plan, bei_dir=ich in wer_plan,
                         fehlt=(f"{len(delta)} Änderung(en) am Konzept warten auf das Ja" if delta
                                else f"{len(f['delta_fehler'])} Änderung(en) am Konzept: {_fehler_wort(f['delta_fehler'])}" if f["delta_fehler"]
                                else f"{len(start)} Meilenstein(e) einer Änderung warten auf das Starten"))
        nur_lead = lead and not delta and not start     # B2938: was der Lead klärt, holt den Menschen nicht von seinem Schritt weg
        if not nur_lead and dran in (None, "umsetzung", "abschluss") or (dran == "grob" and start and g["angenommen"]):   # früher Offenes geht vor –
            dran = "fein"                                # außer der Grobplan steht schon und nur der Start der Änderung fehlt
    k = konzept(con, pid, g["bestand"])
    g_themen = k["themen"]
    g["plaene_warten"] = sum(1 for t in g_themen if (t.get("plan") or {}).get("art") == "wartet")   # A2738 (4): Kopfzeile von Schritt 2
    u, ab = umsetzung(con, pid, f), abschluss(con, pid, fr)
    dran = _abnahme_dran(con, pid, schritte, dran, f, u, ab, ich)
    _trotz_offenem_konzept(schritte, g, u, fr)
    _fein_wirklich_fertig(con, pid, schritte, f, ich)
    _grob_fragen_offen(schritte, g, ich)
    return {"schritte": schritte, "dran": dran, "zeile": s["zeile"], "konzept": k, "grob": g,
            "fein": f, "umsetzung": u, "abschluss": ab, "laufende": laufende(con, pid), "fragen": fragen(con, pid),
            "zurueck": zurueckgestellt(con, pid),                                                   # A2731
            "freigaben": freigaben(con, pid),                                                       # A2863
            "laeufe": laeufe(con, pid), "ms_themen": ms_themen(con, pid),                         # A2893 (3)
            "verlauf": verlauf_gesamt(con, pid, {t["id"]: t["name"] for t in g_themen})}
