"""A2142: „Für dich“ – alles, was der Mensch tun muss, genau einmal. Nur lesend; Grundlage der Seite (A2113).

sammeln(con, pid) → {"eintraege": [...], "zahl": n, "geparkt": [...], "ueberarbeitet": [...], "fehler": [{"quelle", "text"}]}. Nichts wird hier neu entschieden: ob etwas auf den
Menschen wartet, sagen die Module, die den Weg führen; hier kommt es zusammen.

Eintrag: {"art": frage|thema|grob|plan|aenderung|start|abnahme|aufgabe|pruefpunkt|vorschlag|eigene|nachricht,
 "id": Kürzel zum Anzeigen (F12, TH3, G2 = Grobplan Fassung 2, M4 = Projektnummer, A7, N99, „M4-entwurf“ = Spezifikation, sonst die
       Kennung); mit art zusammen eindeutig,
 "titel", "was": beantworten|freigeben|abnehmen|testen|starten|lesen|erledigen, "seit_utc",
 "ziel": {"sicht", "nr", …} – nr ist die interne Nummer des Dings (Meilenstein: bogen.id, Grobplan: Fassung, Agent: Kennung); sicht
         „aufgabe“ und „agent“ sind die Dialoge, alles andere eine Seite, "blockiert": bool (nur Fragen)}

A2291 (TH156 Regel 6): Bewusst Geparktes (Meilensteine, Pakete – parken.py) steht nicht oben, sondern in "geparkt" mit seinem Grund;
ein Plan in Überarbeitung (Feinplaner läuft oder hat eine offene Frage) nicht als Freigabe, sondern grau in "ueberarbeitet". Beide zählen
nicht in "zahl". Jeder Eintrag trägt "empfehlung" von Lead und Co mit ihrer Folge (empfehlungen.py): {"text", "von", "folge",
"pakete", "tage"} | {"option"} (Frage) | {"liegen": Grund} (geparkt) | None.
A2305: Themen tragen "gegen" – was der Gegenleser zur vorgelegten Fassung sagt (_gegen).

Reihenfolge: blockierende Fragen, dann Freigaben und Abnahmen, dann der Rest; innen die ältesten zuerst. Steht ein Ding in zwei Quellen,
gilt die erste (QUELLEN). Scheitert eine Quelle, stehen die anderen da, und sie steht in "fehler". Nie dabei: was der Lead klärt oder Co
und Lead freigeben, was auf Auslieferung wartet, was der Mensch zurückgegeben hat (bis es neu vorliegt), Kleinproben, Infos.
"""
import logging
import re

from . import einmal, kern, planung

FREIGABEN = ("thema", "grob", "plan", "aenderung", "start", "abnahme", "aufgabe", "pruefpunkt")
KLEINPROBE = re.compile(r"(?:[^:–]{0,60}[:–]\s*)?Kleinproben?(?![-\w])", re.IGNORECASE)      # „Kleinprobe …“ oder „Seite: Kleinprobe“
# Meldungen, die nur sagen, was ein Eintrag schon zeigt (tore, grobplan, feinplanung, urteil, planung, kern)
M_BEREIT = re.compile(r"Meilenstein (\d+) .*bereit zur Abnahme \(D")
M_GROB = re.compile(r"Grobplan Fassung \d+: \d+ Meilensteine")
M_FEIN = re.compile(r"Feinplan (M\d+(?:, M\d+)*) Fassung \d+: \d+ Pakete angelegt")
M_AUFGABE = re.compile(r"A(\d+) bereit zur Abnahme\b")
M_PLAN = re.compile(r"Plan für A(\d+) zur Freigabe")
M_FRAGE = re.compile(r"Frage F(\d+)\b")


def _eintrag(ding, art, kuerzel, titel, was, seit, ziel, blockiert=False, **mehr):
    """ding: woran „genau einmal“ hängt – dasselbe Ding aus zwei Quellen hat denselben Wert (nur intern)."""
    return ding, {"art": art, "id": str(kuerzel), "titel": titel, "was": was, "seit_utc": seit, "ziel": ziel, "blockiert": bool(blockiert), **mehr}


def _mensch_gibt(con, pid, stufe):
    """Gibt der Mensch diese Stufe frei (A2032)? Sonst Co und Lead."""
    from . import projektweg
    return kern.entwickler_name(con, pid) in projektweg._freigebende(con, pid, stufe)


def _wert(con, sql, *par):
    r = con.execute(sql, par).fetchone()
    return r[0] if r else None


# --- die Quellen ---------------------------------------------------------------------------------------------------------------
# je Quelle (con, pid, merk) → [(ding, eintrag)]; merk: was die Nachrichten von den anderen Quellen wissen müssen

def _fragen(con, pid, merk):
    from . import fragentopf
    return [_eintrag(f"F{f['id']}", "frage", f"F{f['id']}", f["kurz"], "beantworten", f["zeit_utc"], {"sicht": "fragen", "nr": f["id"]},
                     fragentopf.blockiert(con, pid, f["id"]), _option=_option(f)) for f in kern.offene_fragen(con, pid, an="entwickler")]


def _option(f):
    """Die empfohlene Option einer Frage als „A) Text“ – oder None."""
    import json
    try:
        return next((f"{o['kenn']}) {o['text']}" for o in json.loads(f["optionen"] or "[]") if o["kenn"] == f["empfehlung"]), None)
    except (ValueError, KeyError, TypeError):
        return None


def _planer_fragt(con, pid):
    """Nummern der Meilensteine, zu denen der Feinplaner noch eine offene Frage hat (Plan in Überarbeitung, A2291)."""
    aus = set()
    for f in kern.offene_fragen(con, pid):
        if f["von"] == "AMW" and f["kurz"].startswith("Feinplan "):
            aus |= {int(x[1:]) for x in re.findall(r"M\d+", f["kurz"][len("Feinplan "):].split(":", 1)[0])}
    return aus


def _themen(con, pid, merk):
    from . import themen
    aus, mensch = [], _mensch_gibt(con, pid, "thema")
    for t in themen.fuer_dich(con, pid):
        if t["status"] != "dich" or not (mensch or t.get("nur_mensch")):
            continue
        seit = _wert(con, "SELECT max(f.zeit_utc, coalesce(t.bestaetigt_utc, '')) FROM thema t JOIN thema_fassung f ON f.thema_id = t.id"
                          " WHERE t.id = ? ORDER BY f.nr DESC LIMIT 1", t["id"])
        aus.append(_eintrag(f"TH{t['id']}", "thema", f"TH{t['id']}", t["name"], "freigeben", seit, {"sicht": "themen", "nr": t["id"]},
                            gegen=_gegen(con, pid, t)))
    return aus


def _gegen(con, pid, t):
    """A2305 (F5410): was der Gegenleser zur vorgelegten Fassung sagt – eine Zeile unter der Empfehlung. {"keine": True} |
    {"keine": False, "anzahl", "von": wer geantwortet hat oder None, "an_dich": nach zwei Runden noch offen} | None (nicht gegengelesen)."""
    from . import gegenlesen
    e = gegenlesen.letztes(con, pid, t["id"])
    if not e or e.get("fehler") or e.get("fassung") != t.get("fassung"):
        return None
    if gegenlesen.keine_einwaende(e.get("einwaende")):
        return {"keine": True}
    a = gegenlesen.antwort(con, pid, t["id"], e["fassung"])
    return {"keine": False, "anzahl": gegenlesen.anzahl(e["einwaende"]), "von": a["von"] if a else None,
            "an_dich": bool((t.get("einwaende_offen") or {}).get("an_dich"))}


def _grob(con, pid, merk):
    """Der Grobplan: die neueste Fassung, solange sie gilt und keiner angenommen ist."""
    from . import projektweg_seite
    g = projektweg_seite.grob(con, pid)
    if not g["fassungen"] or g["angenommen"] or g["laeuft"] or g["fassungen"][-1]["fehler"] or not _mensch_gibt(con, pid, "grob"):
        return []
    f = g["fassungen"][-1]
    return [_eintrag("G", "grob", f"G{f['fassung']}", f"Grobplan Fassung {f['fassung']}", "freigeben", f["zeit_utc"],
                     {"sicht": "projektweg", "schritt": "grob", "nr": f["fassung"]})]


def _abnahmen(con, pid, merk):
    from . import planansicht, projektweg, projektweg_seite, tore
    karten = projektweg_seite.abschluss(con, pid, projektweg.freigaben(con, pid))
    aus, noch_dran, bei_dir = [], set(), []
    if _mensch_gibt(con, pid, "abschluss"):
        z = planansicht._zustaende(con, pid)
        berichte = {}
        for e in tore._ereignisse(con, pid, tore.BERICHT):
            berichte[e.get("bogen")] = e
        for x in karten:
            if not x["bei_dir"] or x["frei"]:
                continue
            bei_dir.append({"bogen": x["bogen"], "nr": x["nr"]})       # A2570: die Abschluss-Zeile sagt „wartet auf dich“
            if x["lage"] != "abnehmbar":
                noch_dran.add(x["bogen"])                        # niemand holt die Prüfung nach: seine Meldung bleibt stehen
                continue
            v, b = z.get((x["bogen"], "abschluss")) or {}, berichte.get(x["bogen"]) or {}
            if v.get("notiz") and b.get("eid", 0) < v["id"]:
                continue                                         # zurückgegeben, noch kein neuer Bericht: der Lead ist dran
            aus.append(_eintrag(("bogen", x["bogen"]), "abnahme", f"M{x['nr']}", x["titel"], "abnehmen", b.get("zeit_utc"),
                                {"sicht": "projektweg", "schritt": "abschluss", "nr": x["bogen"]}))
    merk["noch_dran"] = noch_dran
    merk["abnahmen_bei_dir"] = bei_dir
    return aus


def _fein(con, pid, merk):
    """Feinpläne (vorher ihr Meilenstein, wenn er noch nicht frei ist), Änderungen und was aus einer Änderung noch zu starten ist."""
    from . import planansicht, planpruefung, projektweg, projektweg_seite
    f = projektweg_seite.fein(con, pid, projektweg.freigaben(con, pid))
    z = planansicht._zustaende(con, pid)
    aus, fragt = [], _planer_fragt(con, pid)
    for m in f["meilensteine"]:
        bid = m["bogen"]
        if m["status"] != "geplant" or not m["pakete"]:
            continue
        ueber = bool(m["laeuft"]) or m["nr"] in fragt                           # A2291: Plan in Überarbeitung – grau, keine Freigabe
        seit, stand = con.execute("SELECT max(angelegt_utc), max(geaendert_utc) FROM aufgabe WHERE bogen_id = ? AND status != 'verworfen'", (bid,)).fetchone()
        ziel = {"sicht": "projektweg", "schritt": "fein", "nr": bid}
        if m["delta_start"]:
            aus.append(_eintrag(("bogen", bid), "start", f"M{m['nr']}", m["titel"], "starten", seit, {**ziel, "thema": m["delta_start"]["thema"]}))
            continue
        if m["frei"]:                                    # A2861: Plan frei, noch nicht gestartet – der Start (Knopf an der Zeile) zählt
            if not ueber:
                aus.append(_eintrag(("bogen", bid), "start", f"M{m['nr']}", m["titel"], "starten", seit, ziel))
            continue
        # A2353 (TH156 Regel 6, Marcel 01.12.): EIN Eintrag „M<n> starten?“ – ein Klick gibt Meilenstein und Plan frei und startet
        # ihn (feinplanung.meilenstein_starten). Er steht erst da, wenn der Plan da ist (Pakete); was noch frei werden muss, gibt der
        # Mensch frei (sonst sind Co und Lead dran); andere Meilensteine spielen keine Rolle.
        offen = [a for a in ("grob", "plan") if not (z.get((bid, a)) or {}).get("an")]
        if planpruefung.durchgefallen(con, pid, bid):                             # A2263: durchgefallen – der Lead ist dran
            continue
        if any((v := z.get((bid, a)) or {}).get("notiz") and (stand or "") <= v["zeit_utc"] for a in ("grob", "plan")):
            continue                                                             # zurückgegeben, seitdem nichts geändert: der Lead ist dran
        if all(_mensch_gibt(con, pid, a) for a in offen):
            aus.append(_eintrag(("bogen", bid), "plan", f"M{m['nr']}", m["titel"], "warten" if ueber else "starten", seit, ziel,
                                start=_start_werte(con, pid, m), **({"ueberarbeitet": True} if ueber else {})))
    from . import parken                               # A2949: zurückgestellte Meilensteine zählen hier – _trennen legt sie unter „Geparkt“
    da = {e["id"] for _, e in aus}
    for bid in parken.geparkte_boegen(con, pid):
        b = con.execute("SELECT nr, titel FROM bogen WHERE id = ?", (bid,)).fetchone()
        if b and f"M{b['nr']}" not in da:
            seit = con.execute("SELECT max(angelegt_utc) FROM aufgabe WHERE bogen_id = ? AND status != 'verworfen'", (bid,)).fetchone()[0]
            aus.append(_eintrag(("bogen", bid), "plan", f"M{b['nr']}", b["titel"], "starten", seit,
                                {"sicht": "projektweg", "schritt": "grob", "nr": bid}))
    ich = kern.entwickler_name(con, pid)
    for x in f["delta"]:
        if ich in x["wer"]:
            aus.append(_eintrag(f"E{x['eid']}", "aenderung", f"TH{x['thema']}", x["name"], "freigeben", x["zeit_utc"],
                                {"sicht": "projektweg", "schritt": "fein", "nr": x["eid"], "thema": x["thema"]}, delta=_delta_werte(x)))
    return aus


def _delta_werte(x):
    """A2353 Punkt 7 (Marcel 01.12.: „TH156 ist doch frei, wieso noch mal freigeben?“): ein Plan-Delta sagt, was es startet –
    „4 neue Pakete aus TH156 (Stil) – starten?“; Paketnamen und Nacharbeiten stehen auf Klick (aus projektweg_seite._entwurf_karten)."""
    alt = lambda y: y.get("alt") or y.get("titel") or (f"A{y['aufgabe']}" if y.get("aufgabe") else "")
    return {"thema": x["thema"], "name": x["name"], "neu": [k["titel"] for k in x.get("karten") or []],
            "aendern": [alt(y) for y in x.get("aendern") or []], "verwerfen": [alt(y) for y in x.get("verwerfen") or []],
            "nacharbeit": [{"aufgabe": y.get("aufgabe"), "titel": alt(y), "grund": y.get("grund") or ""} for y in x.get("nacharbeit") or []]}


def _start_werte(con, pid, m):
    """A2353: was am Eintrag „M<n> starten?“ steht – Ziel, Paketzahl, geschätzte Kosten (wie Planung › Meilensteine)."""
    from . import planansicht
    n = con.execute("SELECT count(*) FROM aufgabe WHERE bogen_id = ? AND status != 'verworfen'", (m["bogen"],)).fetchone()[0]
    return {"bogen": m["bogen"], "nr": m["nr"], "ziel": m["ziel"] or "", "pakete": n, "usd": planansicht.schaetzung(con, pid, m["bogen"])}


def meilenstein_steht(con, pid, nr):
    """A2353 (6): steht „M<nr> starten?“ gerade in „Für dich“? Dann stellt der Lead dazu keine eigene Frage."""
    return any(e["art"] == "plan" and e.get("start") and e["id"] == f"M{nr}" for _, e in _fein(con, pid, {}))


def _kleinprobe(con, pid, a):
    """Nimmt der Co sie ab? Ausdrücklich (aufgabe.verantwortlich) oder als Kleinprobe nach dem Titel; ohne Co bleibt sie beim Menschen."""
    co = kern.co_entwickler(con, pid)
    if not co or a["verantwortlich"] == planung.MENSCH:
        return False
    return a["verantwortlich"] == co or bool(KLEINPROBE.match(a["titel"]))


def _aufgaben(con, pid, merk):
    from . import urteil
    aus = []
    for x in urteil.zur_abnahme(con, pid):
        a = con.execute("SELECT * FROM aufgabe WHERE id = ?", (x["id"],)).fetchone()
        if not x["pruefpunkt"] and _kleinprobe(con, pid, a):
            continue
        if x["grund_art"] == "gemeldet":
            seit = urteil._letztes(con, x["id"], urteil.BEREIT)["zeit_utc"]
        else:
            tab, spalte = {"pruefung": ("pruefung", "coalesce(ergebnis_utc, angefragt_utc)"), "dokument": ("dokument", "angelegt_utc")}[x["grund_art"]]
            seit = _wert(con, f"SELECT {spalte} FROM {tab} WHERE id = ?", int(x["grund_ref"][1:]))
        aus.append(_eintrag(f"A{x['id']}", "pruefpunkt" if x["pruefpunkt"] else "aufgabe", f"A{x['id']}", x["titel"],
                            "testen" if x["pruefpunkt"] else "abnehmen", seit, {"sicht": "aufgabe", "nr": x["id"]}))
    return aus


def _startvorschlaege(con, pid, merk):
    from . import steuerung
    aus = []
    for v in steuerung.startvorschlaege(con, pid):
        seit = _wert(con, "SELECT s.beendet_utc FROM sitzung s JOIN agent g ON g.id = s.agent_id WHERE g.projekt_id = ? AND g.kennung = ?"
                          " ORDER BY s.id DESC LIMIT 1", pid, v["kennung"])
        seit = seit or _wert(con, "SELECT angelegt_utc FROM aufgabe WHERE id = ?", v["aufgabe"])
        aus.append(_eintrag(f"@{v['kennung']}", "vorschlag", v["kennung"], f"{v['kennung']}: {v['text']}", "starten", seit,
                            {"sicht": "agent", "nr": v["kennung"]}))
    return aus


def _planung(con, pid, merk):
    """Vorgelegte Spezifikationen und Pläne, für die er verantwortlich ist, und seine eigenen Aufgaben (ohne geparkte)."""
    p, aus = planung.freigaben_offen(con, pid), []
    if not (kern.projekt_wahl(con, pid, "spec_frei") == "lead" and kern.lead(con, pid)):
        for s in p["spezifikationen"]:
            nr = _wert(con, "SELECT nr FROM bogen WHERE id = ?", s["bogen_id"])
            aus.append(_eintrag(f"S{s['bogen_id']}-{s['teil']}", "plan", f"M{nr}-{s['teil']}", s["titel"], "freigeben", s["geaendert_utc"],
                                {"sicht": "projektweg", "schritt": "fein", "nr": s["bogen_id"]}))   # A2863: Knopf an der Zeile im Projektweg
    for a in p["plaene"]:                               # A2863: „Entscheiden“ an seinem Meilenstein – geplant: Feinplanung, sonst Umsetzung
        b = con.execute("SELECT b.id, b.status FROM aufgabe a LEFT JOIN bogen b ON b.id = a.bogen_id WHERE a.id = ?", (a["id"],)).fetchone()
        ziel = {"sicht": "projektweg", "schritt": "fein" if b["status"] == "geplant" else "umsetzung", "nr": b["id"]} if b and b["id"] else {"sicht": "aufgabe", "nr": a["id"]}
        aus.append(_eintrag(f"A{a['id']}", "plan", f"A{a['id']}", a["titel"], "freigeben", a["geaendert_utc"], ziel))
    for a in p["eigene"]:                               # geparkte auch: sammeln stellt sie unter „Geparkt“ mit Grund (A2291)
        r = con.execute("SELECT angelegt_utc FROM aufgabe WHERE id = ?", (a["id"],)).fetchone()
        aus.append(_eintrag(f"A{a['id']}", "eigene", f"A{a['id']}", a["titel"], "erledigen", r["angelegt_utc"], {"sicht": "aufgabe", "nr": a["id"]}))
    return aus


def _dargestellt(con, pid, n, dinge, noch_dran):
    """Sagt diese Nachricht nur, was ein Eintrag schon zeigt? dinge: {ding: art}; noch_dran: Meilensteine, die ohne Abnahme-Eintrag beim
    Menschen liegen (None: die Quelle ist gescheitert – dann bleibt die Meldung stehen)."""
    kurz, bezug = n["kurz"], n["bezug"] or ""
    if n["von"] == "AMW":
        if m := M_BEREIT.match(kurz):
            bid = int(bezug[1:]) if re.fullmatch(r"M\d+", bezug) else _bogen(con, pid, m.group(1))    # Altbestand ohne Bezug: die Nummer im Text
            return bid is not None and (("bogen", bid) in dinge or (noch_dran is not None and bid not in noch_dran))
        if M_GROB.match(kurz):
            return "G" in dinge
        if m := M_FEIN.match(kurz):
            return any(("bogen", _bogen(con, pid, x[1:])) in dinge for x in m.group(1).split(", "))
        if m := M_AUFGABE.match(kurz):
            return dinge.get(f"A{m.group(1)}") in ("aufgabe", "pruefpunkt")
        if bezug[:1] == "F" and bezug in dinge:
            return True
    if m := M_PLAN.match(kurz):
        return dinge.get(f"A{m.group(1)}") in ("plan", "aufgabe", "pruefpunkt")
    m = M_FRAGE.match(kurz)
    return bool(m) and f"F{m.group(1)}" in dinge


def _bogen(con, pid, nr):
    return _wert(con, "SELECT id FROM bogen WHERE projekt_id = ? AND nr = ? ORDER BY id LIMIT 1", pid, int(nr))


def _nachrichten(con, pid, merk):
    """Was beim Menschen zählt (workbench.ZAEHLT, wie workbench.an_dich_zahl), soweit es kein anderer Eintrag zeigt."""
    from . import workbench
    aus = []
    for n in con.execute("SELECT n.id, n.zeit_utc, n.von, n.art, n.kurz, n.bezug FROM empfang e JOIN nachricht n ON n.id = e.nachricht_id WHERE n.projekt_id = ?"
                         f" AND e.agent = ? AND e.status != 'erledigt' AND {workbench.ZAEHLT}"
                         " AND n.id NOT IN (SELECT v.nachricht_id FROM frage_verlauf v WHERE v.nachricht_id IS NOT NULL) ORDER BY n.id",
                         (pid, planung.MENSCH)).fetchall():
        if not _dargestellt(con, pid, n, merk["dinge"], merk.get("noch_dran")):
            aus.append(_eintrag(f"N{n['id']}", "nachricht", f"N{n['id']}", n["kurz"], "beantworten" if n["art"] == "frage" else "lesen", n["zeit_utc"],
                                {"sicht": "nachrichten", "nr": n["id"]}))
    return aus


# Reihenfolge = Vorrang bei Doppelten; die Nachrichten zuletzt (sie sehen, was schon dasteht)
QUELLEN = (("fragen", _fragen), ("themen", _themen), ("grob", _grob), ("abnahmen", _abnahmen), ("fein", _fein),
           ("aufgaben", _aufgaben), ("startvorschlaege", _startvorschlaege), ("planung", _planung), ("nachrichten", _nachrichten))


def _rang(e):
    gruppe = 0 if e["art"] == "frage" and e["blockiert"] else 1 if e["art"] in FREIGABEN else 2
    return gruppe, e["seit_utc"] or "9", e["art"], len(e["id"]), e["id"]


def _empfehlen(con, pid, alle):
    """A2291: je Eintrag die Empfehlung von Lead und Co mit ihrer Folge (siehe oben); die Prognose nur, wenn ein Meilenstein sie braucht."""
    from . import empfehlungen
    emp, prog = empfehlungen.alle(con, pid), None
    for ding, e in alle:
        x = emp.get(e["id"])
        option, liegen = e.pop("_option", None), (e.get("geparkt") or {}).get("grund")
        if x:
            e["empfehlung"] = {"text": x["text"], "von": x["von"], "folge": x["folge"]}
            if not x["folge"] and isinstance(ding, tuple) and ding[0] == "bogen":
                if prog is None:
                    prog = planung.prognose(con, pid, laeufe=200)
                e["empfehlung"].update(empfehlungen.folge_meilenstein(con, ding[1], prog) or {})
        elif option:
            e["empfehlung"] = {"option": option}
        elif "geparkt" in e:
            e["empfehlung"] = {"liegen": liegen or ""}
        else:
            e["empfehlung"] = None


def _trennen(con, pid, paare):
    """A2291: Geparktes und Pläne in Überarbeitung aus der Liste nehmen – (oben, geparkt, ueberarbeitet) als [(ding, eintrag)]."""
    from . import parken
    boegen, aufgaben = parken.geparkte_boegen(con, pid), parken.geparkte_aufgaben(con, pid)
    oben, geparkt, ueber = [], [], []
    for ding, e in paare:
        p = boegen.get(ding[1]) if isinstance(ding, tuple) and ding[0] == "bogen" else (
            aufgaben.get(int(e["id"][1:])) if re.fullmatch(r"A\d+", e["id"]) else None)
        if p is not None:
            e["geparkt"] = p
            geparkt.append((ding, e))
        elif e.get("ueberarbeitet"):
            ueber.append((ding, e))
        else:
            oben.append((ding, e))
    return oben, geparkt, ueber


def sammeln(con, pid):
    paare, fehler, dinge = [], [], {}
    merk = {"dinge": dinge}
    with einmal.merken(con):
        for name, quelle in QUELLEN:
            try:
                neu = quelle(con, pid, merk)
            except Exception as x:                               # noqa: BLE001 – die anderen Quellen gehen auch ohne, aber nicht still
                text = f"{type(x).__name__}: {x}"
                logging.getLogger("amw.fuer_dich").warning("%s: %s", name, text)
                fehler.append({"quelle": name, "text": text[:300]})
                continue
            for ding, e in neu:
                if ding not in dinge:
                    dinge[ding] = e["art"]
                    paare.append((ding, e))
        oben, geparkt, ueber = _trennen(con, pid, paare)
        try:
            _empfehlen(con, pid, paare)
        except Exception as x:                                   # noqa: BLE001 – ohne Empfehlung steht der Eintrag trotzdem da
            logging.getLogger("amw.fuer_dich").warning("empfehlung: %s", x)
            fehler.append({"quelle": "empfehlung", "text": f"{type(x).__name__}: {x}"[:300]})
            for _, e in paare:
                e.pop("_option", None)
                e.setdefault("empfehlung", None)
    liste = lambda p: sorted((e for _, e in p), key=_rang)
    eintraege = liste(oben)
    return {"eintraege": eintraege, "zahl": len(eintraege), "geparkt": liste(geparkt), "ueberarbeitet": liste(ueber), "fehler": fehler,
            "abnahmen_bei_dir": merk.get("abnahmen_bei_dir") or []}   # A2570: für die Menüzahl Projektweg (Schritt Abschluss)
