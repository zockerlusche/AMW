"""Verteilen an interaktive Agenten (A1927, TH157 „Wecken und Verteilen“).

Ist ein interaktiver Agent frei, gibt die AMW ihm das nächste passende startklare Paket nach dem Plan des Leads – kritischer
Pfad zuerst. Fällt ein Agent aus, geht sein Paket mit Übergabe-Notiz zurück. Eine neue Sitzung startet nur der Mensch; die AMW
schlägt sie vor.

- Frei: Agent im Terminal mit aktiver Sitzung (A2316: auch der Lead), nicht Co-Entwickler, kein Halt, ohne Aufgabe in „läuft“ und ohne
  Aufgabe ohne Wartegrund (wartegrund.freie_arbeit leer). A2053: Warten auf Prüfung, Stapel oder Lauf gibt ihn sofort frei,
  Warten auf eine Antwort oder ein anderes Paket erst nach 10 Minuten (wartegrund.haelt_fest).
- Kandidaten: offene Aufgaben ohne Bearbeiter in aktiven Meilensteinen, Art agent, startklar: Status wartet,
  kein offener Wartegrund, kein Wartetext, kein offener Vorgänger. Reihenfolge: Rang, dann kritischer Pfad (die längere
  Kette offener Nachfolger zuerst), dann Nummer. p-Pakete gehen nur an Headless (Disponent); nur wenn die Headless gesperrt
  sind (Wächter-Regel 9, 10, 17: Pause, keine Plätze, Ausfall), darf ein startklares p-Paket an einen freien
  Fenster-Coder – es wird dann Art agent, und der Lead bekommt eine Meldung mit dem Grund (A2198).
- Passt: passt() – Größe gegen das Profil (empfehlung) und Fachgebiet gegen die Art (Projekt-Einstellung verteilen_fach).
- Projekt-Einstellung verteilen = vorschlag (Vorgabe: der Lead bekommt die Zuteilung als Frage) | an (die AMW teilt zu: Auftrag
  an den Agenten mit Begründung, Meldung an den Lead) | aus.
- Ausfall: ein Agent mit Aufgabe in „läuft“, dessen Sitzung seit ausfall_min (Vorgabe 30) beendet ist (die Aufsicht des Dienstes
  prüft die Pipe – ein stiller, wartender Agent hat Puls) und keine neue hat. Die Aufgabe geht in den Pool zurück (ohne
  Bearbeiter, wartet) mit Übergabe-Notiz (letzter Commit, letzte Tätigkeit, offene Punkte); Meldung an den Lead; der Mensch
  bekommt eine Frage „Sitzung neu starten?“ – gestartet wird nie von selbst.
Ohne Schemaänderung: Ereignisse verteilt, verteil_vorschlag, ausfall (plan_ereignis).
"""
import json
import os
import re
import subprocess
import time

from . import buendel_nachfolger, db, kern, wartegrund

AUSFALL_MIN = 30
RUHE_MIN = 15             # A2160/A2316: Vorgabe für ruhe_min – so lange ohne Aktivität am Paket je Stufe (Frage, Lead, Push)
# A2147: eine Nachricht, die ganz im Weckruf stand, gilt beim Wecken als gelesen (gelesen_utc = geweckt_utc) – das ist keine
# Reaktion des Agenten. Reagiert hat er erst, wenn er selbst liest, etwas sendet oder seine Sitzung ein Hook-Ereignis meldet.
UNGELESEN_SQL = "(e.status = 'offen' OR e.gelesen_utc <= e.geweckt_utc)"


def reagiert(s, geweckt_utc):
    """Hat die Sitzung seit dem Weckruf ein Hook-Ereignis (Prompt angenommen, Halt …) gemeldet? A2316: die Leerlauf-Notiz von Claude
    Code (idle_prompt, 60 s nach dem Halt) ist keine Reaktion."""
    t = sitzung_aktiv_utc(s)
    return bool(t and geweckt_utc and t > geweckt_utc)


def sitzung_aktiv_utc(s):
    """A2316: Zeit des letzten Hook-Ereignisses, das Aktivität ist – Prompt angenommen, Halt, Fehler, Rückfrage. Nicht: die
    Leerlauf-Notiz (Notification idle_prompt → frei mit Text), Statusleiste, Puls und Selbstmeldung (Tätigkeit)."""
    if s is None or not s["ereignis_utc"]:
        return None
    if s["ereignis"] == "frei" and s["ereignis_text"]:
        return None
    return s["ereignis_utc"]
# Vorgabe Art → Fachgebiete (Teilwort, Groß/klein egal); je Projekt überschreibbar (verteilen_fach). Leere Liste = jedes.
FACH_VORGABE = {"text": ["text", "doku", "code"], "mechanisch": ["code"], "fehlersuche": ["code"], "oberflaeche": ["code", "grafik"],
                "sicherheit": ["code"], "konzept": ["konzept"]}
MODELL_RANG = ("haiku", "sonnet", "opus", "fable")
STUFE_RANG = ("low", "medium", "high", "xhigh", "max")


def einstellung(con, pid):
    return kern.projekt_wahl(con, pid, "verteilen")


def _einst(con, pid, k):
    r = con.execute("SELECT einstellungen FROM projekt WHERE id = ?", (pid,)).fetchone()
    try:
        return json.loads((r[0] if r else None) or "{}").get(k)
    except ValueError:
        return None


def fach_tabelle(con, pid):
    t = dict(FACH_VORGABE)
    t.update(_einst(con, pid, "verteilen_fach") or {})
    return t


def fach_pruefen(v):
    """Projekt-Einstellung verteilen_fach: {art: [Fachgebiete]} (JSON); nur bekannte Arten, je höchstens 10 Wörter."""
    from .empfehlung import ARTEN
    if isinstance(v, str):
        try:
            v = json.loads(v) if v.strip() else {}
        except ValueError:
            raise ValueError("JSON, z. B. {\"oberflaeche\": [\"code\", \"grafik\"]}") from None
    if not isinstance(v, dict):
        raise ValueError("eine Zuordnung Art → Liste von Fachgebieten")
    aus = {}
    for art, liste in v.items():
        if art not in ARTEN:
            raise ValueError(f"Art „{art}“ – bekannt: {', '.join(ARTEN)}")
        if not isinstance(liste, list) or len(liste) > 10 or not all(isinstance(x, str) and 0 < len(x.strip()) <= 40 for x in liste):
            raise ValueError(f"{art}: Liste von höchstens 10 Fachgebieten (je bis 40 Zeichen)")
        aus[art] = [x.strip().lower() for x in liste]
    return aus


# --- frei, Kandidaten, passt -----------------------------------------------------------------------------------------------

MAX_OFFEN = 2                                            # A2174: so viele zugeteilte, nicht fertige Pakete je Agent (Vorgabe)


def max_offen(con, pid):
    """A2174: Einstellung verteilen_max_offen (1–5, Vorgabe 2)."""
    try:
        return min(5, max(1, int(_einst(con, pid, "verteilen_max_offen") or MAX_OFFEN)))
    except (TypeError, ValueError):
        return MAX_OFFEN


def offene_pakete(con, pid, k):
    """A2174: die aktiven Pakete des Agenten, die noch Arbeit von ihm brauchen – läuft, wartet, blockiert; gebaute, die nur auf eine Prüfung oder
    auf Stapel/Bündel warten (Wartegrund-Sorte wartet_pruefung, wartet_stapel), zählen nicht."""
    aus = []
    for a in con.execute("SELECT id FROM aufgabe WHERE projekt_id = ? AND agent = ? AND status IN ('laeuft', 'wartet', 'blockiert')"
                         " AND einstufung = 'aktiv'", (pid, k)).fetchall():          # geparkt oder im Pool: kein Platz (Lead #34482)
        sorten = {wartegrund.sorte(g["art"], g["bezug"]) for g in wartegrund.offene(con, a["id"])}
        if sorten & {"wartet_pruefung", "wartet_stapel"}:
            continue
        aus.append(a["id"])
    return aus


def freie_agenten(con, pid):
    """[(kennung, sitzung)] – frei im Sinne von TH157, die am längsten freien zuerst."""
    from . import herausnehmen
    co = kern.co_entwickler(con, pid)                       # A2316: der Lead im Terminal bekommt Nachschub wie jeder Coder
    aus = []
    for s in con.execute("SELECT s.*, a.kennung FROM sitzung s JOIN agent a ON a.id = s.agent_id WHERE a.projekt_id = ? AND a.soll = 'an'"
                         " AND a.entfernt_utc IS NULL AND coalesce(a.arbeitsweise, 'terminal') = 'terminal'"
                         " AND s.zustand = 'aktiv' AND s.schluessel_datei IS NOT NULL ORDER BY coalesce(s.ereignis_utc, s.gestartet_utc)",
                         (pid,)).fetchall():
        k = s["kennung"]
        if k == co or kern.halt_gilt(con, pid, k) or herausnehmen.ist(con, pid, k) or wartegrund.freie_arbeit(con, pid, k):
            continue                                                                        # A2095: ein Herausgenommener bekommt nichts
        if wartegrund.haelt_fest(con, pid, k):                # A2053: Antwort/Paket in den ersten 10 min – Prüfung/Stapel/Lauf nie
            continue
        if len(offene_pakete(con, pid, k)) >= max_offen(con, pid):   # A2174: kein Horten, während er auf seine Läufe wartet
            continue
        if k not in [x for x, _ in aus]:
            aus.append((k, s))
    return aus


def _tiefe(con, aid, gesehen=None):
    """Länge der längsten Kette offener Nachfolger (kritischer Pfad ab dieser Aufgabe)."""
    gesehen = (gesehen or set()) | {aid}
    nach = [r[0] for r in con.execute("SELECT d.nach FROM abhaengigkeit d JOIN aufgabe a ON a.id = d.nach WHERE d.vor = ?"
                                      " AND a.status NOT IN ('fertig', 'verworfen')", (aid,)) if r[0] not in gesehen]
    return 1 + max((_tiefe(con, n, gesehen) for n in nach), default=0) if nach else 0


HEADLESS_GESPERRT = (9, 10, 17)         # A2198: Wächter-Regeln, die alle Headless sperren (Pause, keine Plätze, Ausfall) – nicht 8:
#                                         das Wochenlimit ist ein Kostenhalt für alle, kein Fenster-Coder überbrückt ihn (P1048, G12)


def p_ausweich(con, pid):
    """A2198 (TH161, #34944 d): p-Pakete gehen nur an Headless (Disponent). Nur wenn die Headless gesperrt sind, darf ein startklares
    p-Paket ohne Bearbeiter an einen freien Fenster-Coder – {aid: Grund des Wächters}. Sonst leer: das p-Paket wartet auf den Platz."""
    from . import waechter
    aus = {}
    for r in con.execute("SELECT a.id FROM aufgabe a JOIN bogen b ON b.id = a.bogen_id JOIN paket k ON k.aufgabe_id = a.id"
                         " WHERE a.projekt_id = ? AND b.status = 'aktiv' AND coalesce(a.agent, '') = '' AND a.status = 'wartet'"
                         " AND a.einstufung = 'aktiv' AND k.art = 'p' AND k.zustand = 'startklar' ORDER BY a.id", (pid,)).fetchall():
        w = waechter.pruefen(con, pid, r["id"])
        if w.get("regel") in HEADLESS_GESPERRT:
            aus[r["id"]] = w["grund"]
    return aus


def kandidaten(con, pid, p_ids=()):
    """Startklare Aufgaben ohne Bearbeiter in aktiven Meilensteinen, Art agent – in der Reihenfolge der Zuteilung. A2148: ein Vorgänger,
    der gebaut im Bündel steht (Prüfbitte auf einem Bündel-/Stapelzweig, nicht rot), zählt als erfüllt. p_ids (A2198): p-Pakete, die
    wegen gesperrter Headless mit in die Reihe dürfen (p_ausweich)."""
    aus = []
    halt = haltepunkt_gruende(con, pid)                  # A2567: hinter einem Stopp startet nichts (ein Prüfpunkt hält nur das Live)
    for aid in [r["id"] for r in wartegrund.freie_bogen_aufgaben(con, pid)] + list(p_ids):
        a = con.execute("SELECT * FROM aufgabe WHERE id = ?", (aid,)).fetchone()
        if a["status"] != "wartet" or buendel_nachfolger.offene_gruende(con, a["id"]) or (a["wartet_auf"] or "").strip() \
                or buendel_nachfolger.offen(con, a["id"]) or _haelt(halt, aid, "start"):
            continue
        aus.append((a["rang"] if a["rang"] is not None else 999999, -_tiefe(con, a["id"]), a["id"], a))
    if not aus:
        return []
    from . import reihenfolge                            # A1941 (K5): kritischer Pfad vor Rang – die berechnete Reihenfolge
    platz = reihenfolge.plaetze(con, pid)
    return [(x[3], -x[1]) for x in sorted(aus, key=lambda x: (platz.get(x[2], 10 ** 9), x[2]))]


# --- A2567 (TH180 Teil 3, offener Punkt 4): Haltepunkte (A2560) als Wartegrund --------------------------------------------------
# Stopp: Verteilen startet nichts dahinter. Prüfpunkt: bauen und testen laufen weiter, nur der Live-Schritt wartet
# (haltepunkt_grund(…, "live") für den Live-Schritt). Der Weg sind die Zeilen aus zeitplan.berechnen ("zeilen": Stufe 0 = läuft,
# dann je geplanter Startminute); ohne "zeilen" bildet _zeilen sie gleich. Ein Haltepunkt an einem Paket oder einer Zeile, die
# nicht mehr im Weg steht (Paket fertig, Zeile gelaufen), steht vorne: er hält weiter, bis der Mensch weiter sagt – im Zweifel
# hält er, statt zu verschwinden.

def _zeilen(pakete):
    """Zeilen wie im Zeitplan: Laufendes in Stufe 0, sonst je geplanter Startminute eine Zeile (1, 2, …)."""
    laeuft = [x["aid"] for x in pakete if x["zustand"] == "laeuft"]
    je_start = {}
    for x in pakete:
        if x["zustand"] != "laeuft":
            je_start.setdefault(x["start_utc"][:16], []).append(x["aid"])
    return ([{"stufe": 0, "pakete": laeuft}] if laeuft else []) + [{"stufe": n, "pakete": je_start[m]}
                                                                    for n, m in enumerate(sorted(je_start), 1)]


def haltepunkt_weg(con, pid, ereignisse=None):
    """Der Weg für haltepunkte: [{"zeile", "pakete"}] in Reihenfolge – Stellen, die nicht mehr im Weg stehen, vorne."""
    from . import haltepunkte, zeitplan
    ereignisse = haltepunkte.lesen(con, pid) if ereignisse is None else ereignisse
    z = zeitplan.berechnen(con, pid)
    plan = [{"zeile": x["stufe"], "pakete": list(x["pakete"])} for x in (z.get("zeilen") or _zeilen(z["pakete"]))]
    im_weg, zeilen = {a for x in plan for a in x["pakete"]}, {x["zeile"] for x in plan}
    vorne, gelaufen = [], []
    for h in haltepunkte.haltepunkte(ereignisse):
        k, v = h["stelle"]
        if k == "zeile" and v not in zeilen and haltepunkte.zeile_im_weg(plan, v) is None:   # A2568: "A<aid>" im Weg zählt
            zeilen.add(v)
            vorne.append({"zeile": v, "pakete": []})
        elif k == "paket" and v not in im_weg:
            im_weg.add(v)
            gelaufen.append(v)
    return ([{"zeile": "gelaufen", "pakete": gelaufen}] if gelaufen else []) + vorne + plan


def haltepunkt_gruende(con, pid):
    """aid → [{"haltepunkt", "art", "schritt" (start | live), "text"}] – leer ohne Haltepunkte (dann rechnet nichts)."""
    from . import haltepunkte
    ereignisse = haltepunkte.lesen(con, pid)
    if not any(e["art"] == haltepunkte.ART for e in ereignisse):
        return {}
    fertig = {r[0] for r in con.execute("SELECT id FROM aufgabe WHERE projekt_id = ? AND status = 'fertig'", (pid,))}
    return haltepunkte.wartegruende(haltepunkt_weg(con, pid, ereignisse), ereignisse, fertig)


def haltepunkt_wirken(con, pid):
    """A2568 (Lead aus A2561): erreichte Haltepunkte mit Wirkung tun ihre Arbeit – je Runde und Projekt aus runde(); der Volltest
    rechnet in einem eigenen Faden mit dem Pfad dieser Datenbank (die Runde wartet nie). Ohne Haltepunkte rechnet nichts."""
    from . import haltepunkte
    ereignisse = haltepunkte.lesen(con, pid)
    if not any(e["art"] == haltepunkte.ART for e in ereignisse):
        return []
    fertig = {r[0] for r in con.execute("SELECT id FROM aufgabe WHERE projekt_id = ? AND status = 'fertig'", (pid,))}
    pfad = next((r[2] for r in con.execute("PRAGMA database_list") if r[1] == "main"), None) or None
    return [f"Projekt {pid}: {z}" for z in haltepunkte.wirken(con, pid, haltepunkt_weg(con, pid, ereignisse), fertig, pfad=pfad)]


def _haelt(gruende, aid, schritt):
    """Text des vordersten Haltepunkts, der den Schritt hält (start: nur Stopp; live: Stopp und Prüfpunkt), sonst None."""
    return next((g["text"] for g in gruende.get(aid, []) if schritt == "live" or g["schritt"] == "start"), None)


def haltepunkt_grund(con, pid, aid, schritt="start"):
    """Wartet Schritt `schritt` (start | live) des Pakets `aid` auf einen Haltepunkt? Text oder None."""
    return _haelt(haltepunkt_gruende(con, pid), aid, schritt)


def _rang(liste, wert):
    w = str(wert or "").lower()
    return max((i for i, x in enumerate(liste) if x in w), default=None)


def passt(con, pid, kennung, a):
    """(ergebnis, Gründe) mit ergebnis „ja“ | „schwach“ | „nein“ (CCamwTL #29773, Option A).
    Größe: das Profil (Modell/Denkaufwand) ist nicht schwächer als die Empfehlung für die Aufgabe (empfehlung). Schwächer →
    „schwach“: nie selbst zuteilen, nur dem Lead vorschlagen – Modell und Denkaufwand wechseln in einer laufenden Sitzung nicht
    (TH159). Ein Profil ohne Modell oder Denkaufwand passt („offen“). Fachgebiet: ein Wort aus der Tabelle der Art
    (verteilen_fach) steht im Fachgebiet des Agenten; sonst „nein“. Ohne Fachgebiet oder ohne Art passt es. Die Gründe nennen
    beide Treffer, damit der Lead die Zuteilung nachvollziehen kann."""
    from . import empfehlung
    g = con.execute("SELECT modell, denkstufe, fachgebiet FROM agent WHERE projekt_id = ? AND kennung = ?", (pid, kennung)).fetchone()
    fach = (g["fachgebiet"] or "").strip() if g else ""
    if fach and a["art"]:
        erlaubt = fach_tabelle(con, pid).get(a["art"]) or []
        treffer = [w for w in erlaubt if w in fach.lower()]
        if erlaubt and not treffer:
            return "nein", [f"Fachgebiet „{fach}“ passt nicht zur Art {a['art']} ({', '.join(erlaubt)})"]
        fach_grund = (f"Fach-Treffer „{treffer[0]}“ im Fachgebiet {fach} (Art {a['art']})" if treffer
                      else f"Fach: Art {a['art']} ohne Vorgabe")
    else:
        fach_grund = "Fach: " + ("Aufgabe ohne Art" if fach else f"{kennung} ohne Fachgebiet")
    v = empfehlung.fuer_aufgabe(con, pid, a["id"])
    if not v:
        groesse_grund = "Größe: Aufgabe ohne Größe oder Art – keine Empfehlung"
    elif not (g and g["modell"] and g["denkstufe"]):
        groesse_grund = f"Größe: Profil offen (Empfehlung {v['modell']}/{v['denkstufe']})"
    else:
        m, s = _rang(MODELL_RANG, g["modell"]), _rang(STUFE_RANG, g["denkstufe"])
        vm, vs = MODELL_RANG.index(v["modell"]), STUFE_RANG.index(v["denkstufe"])
        if m is not None and s is not None and (m < vm or (m == vm and s < vs)):
            return "schwach", [f"A{a['id']} bräuchte {v['modell']}/{v['denkstufe']}, {kennung} hat {g['modell']}/{g['denkstufe']}",
                               fach_grund]
        groesse_grund = f"Größe: Profil {g['modell']}/{g['denkstufe']} ≥ Empfehlung {v['modell']}/{v['denkstufe']} ({a['groesse']}, {a['art']})"
    return "ja", [fach_grund, groesse_grund]


# --- Verteilen -------------------------------------------------------------------------------------------------------------

def offener_vorschlag(con, pid, kennung):
    """A1927 (P374): die Aufgabe eines noch offenen Vorschlags an diesen Agenten (noch ohne Bearbeiter, nicht fertig) oder None."""
    for r in con.execute("SELECT aufgabe_id FROM plan_ereignis WHERE projekt_id = ? AND art = 'verteil_vorschlag' AND text LIKE ?"
                         " ORDER BY id DESC", (pid, f"{kennung}:%")).fetchall():
        a = con.execute("SELECT id FROM aufgabe WHERE id = ? AND coalesce(agent, '') = '' AND status NOT IN ('fertig', 'verworfen')",
                        (r[0],)).fetchone()
        if a:
            return a["id"]
    return None


def _schon(con, pid, art, text):
    return con.execute("SELECT 1 FROM plan_ereignis WHERE projekt_id = ? AND art = ? AND text = ?", (pid, art, text)).fetchone()


def verteilen(con, pid):
    """Eine Runde für ein Projekt: je freiem Agenten das erste passende Paket – zugeteilt (an) oder vorgeschlagen. Rückgabe: Texte."""
    wie = einstellung(con, pid)
    if wie == "aus":
        return []
    lead = kern.lead(con, pid)
    frei = freie_agenten(con, pid)
    if not frei:
        return []
    vergeben, aus = set(), []
    ausweich = p_ausweich(con, pid)                              # A2198: p nur, wenn die Headless gesperrt sind
    liste = kandidaten(con, pid, ausweich)
    for k, _ in frei:
        for a, tiefe in liste:
            if a["id"] in vergeben:
                continue
            from . import arbeitspaket, waechter
            if n := arbeitspaket.nebenlaeufer(con, pid, a["id"]):   # A2153 (TH165): wartet, bis das andere nicht mehr arbeitet
                waechter.protokollieren(con, pid, a["id"], waechter._nein(16, n[1]))
                vergeben.add(a["id"])
                continue
            ergebnis, gruende = passt(con, pid, k, a)
            if ergebnis == "nein":
                continue
            p = ausweich.get(a["id"])                                # A2198: p-Paket, weil die Headless gesperrt sind
            grund = "; ".join([f"Rang {a['rang']}", f"kritischer Pfad: {tiefe} offene Nachfolger" if tiefe else "ohne Nachfolger",
                               *gruende, *([f"p-Paket, Headless gesperrt: {p}"] if p else [])])
            if ergebnis == "schwach":                            # #29773 (2): nie selbst zuteilen, nur vorschlagen
                zeichen = f"{k}:{a['id']}"
                if not _schon(con, pid, "verteil_vorschlag", zeichen) and lead:
                    with db.schreiben(con):
                        db.einfuegen(con, "plan_ereignis", projekt_id=pid, zeit_utc=db.jetzt(), von="AMW", art="verteil_vorschlag",
                                     aufgabe_id=a["id"], text=zeichen)
                        kern._posten(con, pid, "AMW", lead, "frage", f"Vorschlag: A{a['id']} an {k}? – {gruende[0]}"[:200],
                                     f"{k} ist frei, A{a['id']} „{a['titel'][:90]}“ ist das nächste startklare Paket nach deinem Plan"
                                     f" ({grund}). Das Profil ist schwächer als die Empfehlung – Modell und Denkaufwand wechseln in einer"
                                     " laufenden Sitzung nicht (TH159), deshalb teilt die AMW nicht selbst zu.\nTrotzdem zuteilen:"
                                     f" amw aufgabe aendern {a['id']} --agent {k} · oder eine passende Sitzung starten lassen.",
                                     aufgabe_id=a["id"])
                    aus.append(f"Vorschlag A{a['id']} an {k} (Profil schwächer)")
                vergeben.add(a["id"])
                break                                            # der Plan geht vor: nicht am kritischen Pfad vorbei zuteilen
            basis = buendel_nachfolger.basis(con, a["id"])               # A2148: baut auf einem Paket im Bündel
            auf = ("\n" + buendel_nachfolger.text(basis)) if basis else ""
            if wie == "an":
                with db.schreiben(con):
                    n = con.execute("UPDATE aufgabe SET agent = ? WHERE id = ? AND coalesce(agent, '') = ''", (k, a["id"])).rowcount
                    if not n:
                        continue                                 # inzwischen von jemandem zugeteilt
                    db.einfuegen(con, "plan_ereignis", projekt_id=pid, zeit_utc=db.jetzt(), von="AMW", art="verteilt", aufgabe_id=a["id"],
                                 text=json.dumps({"aufgabe": a["id"], "agent": k, "grund": grund}, ensure_ascii=False))
                    kern._posten(con, pid, "AMW", k, "auftrag", f"A{a['id']} ist dir zugeteilt: {a['titel'][:90]}",
                                 f"Du warst frei, und A{a['id']} ist das nächste passende startklare Paket nach dem Plan ({grund}).\n"
                                 f"Starten: amw aufgabe start {a['id']} · ganz lesen: amw aufgabe zeige {a['id']}" + auf, aufgabe_id=a["id"])
                    buendel_nachfolger.merken(con, pid, a["id"], basis)
                    if lead and lead != k and p:                 # A2198: immer melden, auch ohne Verteilt-Meldung
                        kern._posten(con, pid, "AMW", lead, "meldung", f"p-Paket A{a['id']} an {k}, weil Headless gesperrt: {p}"[:200],
                                     f"A{a['id']} „{a['titel'][:90]}“ ist ein p-Paket und läuft sonst nur headless. Die Headless sind gesperrt"
                                     f" ({p}), {k} war frei – deshalb bekommt {k} es interaktiv (Paket jetzt Art agent). {grund}.\nZurück"
                                     f" an die Headless: amw aufgabe aendern {a['id']} --paket p und den Bearbeiter zurücknehmen", aufgabe_id=a["id"])
                    elif lead and lead != k:
                        kern._posten(con, pid, "AMW", lead, "meldung", f"Verteilt: A{a['id']} an {k}",
                                     f"{k} war frei. A{a['id']} „{a['titel'][:90]}“ – {grund}. Zurück: amw aufgabe aendern {a['id']}"
                                     " --agent <andere> · abschalten: amw projekt einstellen verteilen=vorschlag|aus", aufgabe_id=a["id"])
                if p:                                            # sonst startete der Disponent es zusätzlich, sobald ein Platz frei wird
                    arbeitspaket.setzen(con, pid, "AMW", a["id"], art="agent")
                aus.append(f"A{a['id']} an {k} ({grund})")
            else:
                zeichen = f"{k}:{a['id']}"
                if _schon(con, pid, "verteil_vorschlag", zeichen) or not lead:
                    vergeben.add(a["id"])
                    break                                        # schon vorgeschlagen: nicht jede Runde wieder
                with db.schreiben(con):
                    db.einfuegen(con, "plan_ereignis", projekt_id=pid, zeit_utc=db.jetzt(), von="AMW", art="verteil_vorschlag",
                                 aufgabe_id=a["id"], text=zeichen)
                    kern._posten(con, pid, "AMW", lead, "frage", f"Vorschlag: A{a['id']} an {k}? ({a['titel'][:70]})",
                                 f"{k} ist frei. Nächstes passendes startklares Paket nach deinem Plan: A{a['id']} „{a['titel'][:90]}“ –"
                                 f" {grund}.\nZuteilen: amw aufgabe aendern {a['id']} --agent {k}" + (" --paket agent" if p else "")
                                 + " · die AMW selbst zuteilen lassen:"
                                 " amw projekt einstellen verteilen=an" + auf, aufgabe_id=a["id"])
                aus.append(f"Vorschlag A{a['id']} an {k} ({grund})")
            vergeben.add(a["id"])
            break
    return aus


# --- Ausfall ---------------------------------------------------------------------------------------------------------------

def _letzter_commit(con, pid, aid):
    ordner = kern.projekt_ordner(con, pid)
    if not ordner:
        return None
    try:
        r = subprocess.run(["git", "-C", ordner, "log", "--all", "-1", "--format=%h %s (%cr)", f"--grep=A{aid}\\b"], capture_output=True,
                           text=True, encoding="utf-8", errors="replace", timeout=30, stdin=subprocess.DEVNULL,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return r.stdout.strip()[:200] or None
    except (OSError, subprocess.SubprocessError):
        return None


def uebergabe(con, pid, a, s=None):
    """Übergabe-Notiz für den, der übernimmt: letzter Commit zur Aufgabe, letzte Tätigkeit, offene Kriterien und Wartegründe."""
    from . import planung
    teile = [f"letzter Commit: {_letzter_commit(con, pid, a['id']) or '–'}"]
    if s is not None and s["taetigkeit"]:
        teile.append(f"zuletzt: {s['taetigkeit'][:200]}")
    offen = [k["text"] for k in planung._json(a["kriterien"], []) if not k.get("erfuellt")]
    if offen:
        teile.append("offene Kriterien: " + " | ".join(x[:80] for x in offen[:5]))
    gr = [g["bezug"] for g in wartegrund.offene(con, a["id"])]
    if gr:
        teile.append("Wartegründe: " + ", ".join(gr))
    return " · ".join(teile)


def _frist_min(con, pid):
    try:
        return int(_einst(con, pid, "ausfall_min") or AUSFALL_MIN)
    except (TypeError, ValueError):
        return AUSFALL_MIN


def _ruhe_min(con, pid):
    try:
        return int(_einst(con, pid, "ruhe_min") or RUHE_MIN)
    except (TypeError, ValueError):
        return RUHE_MIN


def commit_muster(aid):
    """Muster für git log -E --grep: A<aid> als ganzes Wort – nicht A<aid>0 oder XA<aid>. Ohne \\b (GNU-Erweiterung, nicht in jeder
    git-Fassung) mit Zeichenklassen, die jede ERE kennt."""
    return f"(^|[^0-9A-Za-z_])A{aid}([^0-9A-Za-z_]|$)"


def _commit_zeit(con, pid, aid):
    """UTC-ISO des letzten Commits zur Aufgabe (Betreff nennt A<aid>, alle Zweige – auch die der Arbeitsbäume) oder None."""
    ordner = kern.projekt_ordner(con, pid)
    if not ordner:
        return None
    try:
        r = subprocess.run(["git", "-C", ordner, "log", "--all", "-1", "-E", "--format=%ct", f"--grep={commit_muster(aid)}"], capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=30, stdin=subprocess.DEVNULL,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        t = r.stdout.strip()
        return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(int(t))) if t.isdigit() else None
    except (OSError, subprocess.SubprocessError):
        return None


def _iso(t):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))


# --- A2658 (Marcel 07.12. 17:06, Lead #42698): Datei im Arbeitsbaum des Pakets; Hook-Ereignisse fehlen statt „still“ ------------------
MERKEN_S = 60                                            # git worktree list und die jüngste Datei je Baum so lange merken (Takt der Seite)
DATEIEN_HOECHSTENS = 20000                               # je Baum höchstens so viele Einträge ansehen (billig)
NICHT_ANSEHEN = {".git", "node_modules", "__pycache__", ".venv", "venv", ".mypy_cache", ".pytest_cache", ".ruff_cache"}
HOOK_MIN = 10                                            # so lange nach dem letzten Hook-Ereignis zählt etwas Getanes als „Ereignis fehlt“
_BAEUME, _DATEI = {}, {}


def merker_leeren():
    _BAEUME.clear()
    _DATEI.clear()


def paket_baeume_aus(porzellan):
    """Aus `git worktree list --porcelain`: {aid: [Pfad]} für Zweige a<Nummer> und <Präfix>-a<Nummer> (auch …-v2; nicht a123x)."""
    aus, pfad = {}, None
    for z in porzellan.splitlines():
        if z.startswith("worktree "):
            pfad = z[9:].strip()
        elif z.startswith("branch ") and pfad:
            m = re.fullmatch(r"(?:[A-Za-z0-9_]+-)*[aA](\d+)(?:[-_.].*)?", z[7:].strip().rsplit("/", 1)[-1])   # P1563: auch ccamw-a2653
            if m:
                aus.setdefault(int(m.group(1)), []).append(pfad)
    return aus


def paket_baeume(con, pid):
    """{aid: [Arbeitsbaum]} des Projekt-Repositorys (git worktree list, MERKEN_S gemerkt); ohne Projektordner leer."""
    ordner = kern.projekt_ordner(con, pid)
    if not ordner or not os.path.isdir(ordner):
        return {}
    m = _BAEUME.get(ordner)
    if m and time.time() - m[0] < MERKEN_S:
        return m[1]
    try:
        r = subprocess.run(["git", "-C", ordner, "worktree", "list", "--porcelain"], capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=20, stdin=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        baeume = paket_baeume_aus(r.stdout) if r.returncode == 0 else {}
    except (OSError, subprocess.SubprocessError):
        baeume = {}
    _BAEUME[ordner] = (time.time(), baeume)
    return baeume


def _juengste_datei(pfad):
    """mtime (Sekunden) der jüngsten Datei im Baum – ohne .git, Caches, node_modules; höchstens DATEIEN_HOECHSTENS Einträge."""
    m = _DATEI.get(pfad)
    if m and time.time() - m[0] < MERKEN_S:
        return m[1]
    neu, n, stapel = None, 0, [pfad]
    while stapel and n < DATEIEN_HOECHSTENS:
        try:
            with os.scandir(stapel.pop()) as it:
                for e in it:
                    n += 1
                    try:
                        if e.is_dir(follow_symlinks=False):
                            if e.name not in NICHT_ANSEHEN:
                                stapel.append(e.path)
                        elif e.is_file(follow_symlinks=False) and e.name not in NICHT_ANSEHEN:   # .git ist im Arbeitsbaum eine Datei
                            t = e.stat(follow_symlinks=False).st_mtime
                            neu = t if neu is None or t > neu else neu
                    except OSError:
                        continue
        except OSError:
            continue
    _DATEI[pfad] = (time.time(), neu)
    return neu


def datei_aktiv_utc(con, pid, k):
    """A2658: jüngste Dateiänderung in den Arbeitsbäumen der Pakete von `k` (läuft oder wartet) – UTC-ISO oder None."""
    try:
        baeume = paket_baeume(con, pid)
        if not baeume:
            return None
        ids = [r[0] for r in con.execute("SELECT id FROM aufgabe WHERE projekt_id = ? AND agent = ? AND status IN ('laeuft', 'wartet')",
                                         (pid, k))]
        zeiten = [t for aid in ids for p in baeume.get(aid, []) for t in [_juengste_datei(p)] if t]
        return _iso(max(zeiten)) if zeiten else None
    except Exception:                                    # noqa: BLE001 – ein Zusatz-Signal; ohne es bleibt alles wie vorher
        return None


def _feld(s, name):
    try:
        return s[name]
    except (KeyError, IndexError):
        return None


def hook_fehlt(con, pid, k, s, jetzt=None):
    """A2658: Hook-Ereignisse kommen nicht an – der Prozess lebt (Puls frisch), und nach dem letzten Hook-Ereignis hat der Agent
    nachweislich etwas getan (Nachricht, Lauf, Datei im Arbeitsbaum), länger als HOOK_MIN danach – nicht mitten in einem Arbeitsschritt. Nur Puls frisch und sonst nichts heißt:
    er wartet am Prompt (der Dienst schreibt den Puls, solange der Prozess lebt) – das ist kein Hook-Fehler."""
    if s is None or _feld(s, "ereignis") == "arbeitet":   # mitten in einem Arbeitsschritt kommen bis zum Halt keine Ereignisse
        return False
    jetzt = jetzt or time.time()
    puls = _feld(s, "letzter_puls_utc")
    if not puls or (jetzt - wartegrund._sek(puls)) / 60 > HOOK_MIN:
        return False
    e = _feld(s, "ereignis_utc")
    if e and (jetzt - wartegrund._sek(e)) / 60 <= HOOK_MIN:
        return False
    n = con.execute("SELECT max(zeit_utc) FROM nachricht WHERE projekt_id = ? AND von = ?", (pid, k)).fetchone()[0]
    l = con.execute("SELECT max(max(coalesce(angemeldet_utc, ''), coalesce(start_utc, ''), coalesce(ende_utc, ''))) FROM lauf"
                    " WHERE projekt_id = ? AND agent = ?", (pid, k)).fetchone()[0]
    getan = max([x for x in (n, l or None, datei_aktiv_utc(con, pid, k)) if x], default=None)   # harte Fakten, keine Selbstmeldung
    if not getan:
        return False
    return not e or (wartegrund._sek(getan) - wartegrund._sek(e)) / 60 > HOOK_MIN


def aktivitaet_agent(con, pid, k, s, jetzt=None):
    """A2316 (Kernmotor): die billigen echten Signale des Agenten `k` mit Sitzung `s` – (UTC-ISO, was, arbeitet). Zählt: eigene
    Nachricht, Lauf (Anmeldung, Start, Ende), Hook-Ereignis der Sitzung (sitzung_aktiv_utc). Ein angemeldeter oder laufender Lauf
    ist Aktivität bis jetzt (er wartet auf die Schlange – Fehlalarme vom 29.11.). Nicht: Statusleiste, Puls, Selbstmeldung.
    arbeitet: die Sitzung ist mitten in einem Arbeitsschritt (dienst.arbeitet_gerade) oder ein Lauf ist angemeldet/läuft."""
    from .dienst import arbeitet_gerade
    jetzt = jetzt or time.time()
    if con.execute("SELECT 1 FROM lauf WHERE projekt_id = ? AND agent = ? AND status IN ('angemeldet', 'laeuft') LIMIT 1",
                   (pid, k)).fetchone():
        return _iso(jetzt), "Lauf", True
    n = con.execute("SELECT max(zeit_utc) FROM nachricht WHERE projekt_id = ? AND von = ?", (pid, k)).fetchone()[0]
    l = con.execute("SELECT max(max(coalesce(angemeldet_utc, ''), coalesce(start_utc, ''), coalesce(ende_utc, ''))) FROM lauf"
                    " WHERE projekt_id = ? AND agent = ?", (pid, k)).fetchone()[0]
    t, was = max(((t, w) for t, w in ((l or None, "Lauf"), (n, "Nachricht"), (sitzung_aktiv_utc(s), "Sitzung"),
                                     (datei_aktiv_utc(con, pid, k), "Datei")) if t),             # A2658: Datei im Arbeitsbaum des Pakets
                 default=(None, None))
    return t, was, bool(s is not None and arbeitet_gerade(s, jetzt))


def letzte_aktivitaet(con, pid, a, s, grenze=None, jetzt=None):
    """A2160: (UTC-ISO, was) der jüngsten Aktivität am Paket `a` seines Agenten: Beginn, Commit zur Aufgabe, dazu die echten Signale
    aus aktivitaet_agent (A2316). Aktivität statt Schätzung (TH157). grenze (UTC-ISO): ist eine der billigen Aktivitäten jünger, fragt
    es git gar nicht (CCamwTL P788) – ein Commit kann sie dann nicht älter machen."""
    t, w, _ = aktivitaet_agent(con, pid, a["agent"], s, jetzt)
    billig = max(((x, y) for x, y in ((a["begonnen_utc"], "Beginn"), (t, w)) if x), default=(None, None))
    if grenze and billig[0] and billig[0] > grenze:
        return billig
    c = _commit_zeit(con, pid, a["id"])
    return max([x for x in (billig, (c, "Commit")) if x[0]], default=(None, None))


RUHIG_STUFEN = ("ruhig", "ruhig_lead", "ruhig_push")    # A2316: Frage an den Agenten → Meldung an den Lead → Push an den Menschen


def _mit_paket(con, pid):
    """A2316: je Agent im Terminal (nicht Lead, nicht Entwickler) das Paket, an dem er arbeiten kann (wartegrund.freie_arbeit: läuft,
    oder wartet ohne Grund) – das laufende zuerst. Ein Paket, das nur auf Prüfung, Stapel oder Lauf wartet, zählt nicht."""
    lead = kern.lead(con, pid)
    aus = []
    for g in con.execute("SELECT kennung FROM agent WHERE projekt_id = ? AND entfernt_utc IS NULL AND coalesce(rolle, '') != 'lead'"
                         " AND coalesce(arbeitsweise, 'terminal') = 'terminal' ORDER BY id", (pid,)).fetchall():
        k = g["kennung"]
        if k in (lead, kern.ENTWICKLER):
            continue
        arbeit = wartegrund.freie_arbeit(con, pid, k)
        if arbeit:
            aus.append(next((a for a in arbeit if a["status"] == "laeuft"), arbeit[0]))
    return aus


def ruhig(con, pid, jetzt=None):
    """A2160/A2316 (TH157 Ausfälle, Kernmotor): Ein Agent (nicht Lead) mit lebender Sitzung und einem Paket, an dem er arbeiten kann
    (_mit_paket), der seit `ruhe_min` (Vorgabe 15) keine echte Aktivität hat (letzte_aktivitaet) und nicht gerade arbeitet, wird in
    drei Stufen gemeldet – je Stufe einmal je Paket und Ruhephase (Zeichen mit der letzten Aktivität), jede Stufe `ruhe_min` nach der
    vorigen: 1. Frage an den Agenten „weiter oder Übergabe-Notiz?“, 2. Meldung an den Lead, 3. Push an den Menschen „Agent X steht –
    neu starten?“ (Ereignis ruhig_push, verschickt vom Push-Wächter, push.ereignisse). Nie im Halt oder in der Pause. Rückgabe: Texte."""
    from . import pause
    jetzt = jetzt or time.time()
    if pause._letzte(con, pid):
        return []
    grenze_min = _ruhe_min(con, pid)
    lead = kern.lead(con, pid)
    aus = []
    for a in _mit_paket(con, pid):
        k = a["agent"]
        if kern.halt_gilt(con, pid, k):
            continue
        s = con.execute("SELECT s.* FROM sitzung s JOIN agent g ON g.id = s.agent_id WHERE g.projekt_id = ? AND g.kennung = ?"
                        " AND s.zustand = 'aktiv' ORDER BY s.id DESC LIMIT 1", (pid, k)).fetchone()
        if not s:
            continue                                             # ohne lebende Sitzung greift der Ausfall
        if hook_fehlt(con, pid, k, s, jetzt):                    # A2658: statt „still“ einmal an den Lead – keine Rückfrage, kein Push
            zeichen = f"hook_fehlt:{k}:{s['id']}"
            if not con.execute("SELECT 1 FROM plan_ereignis WHERE projekt_id = ? AND art = 'hook_fehlt' AND text = ?",
                               (pid, zeichen)).fetchone():
                aus.append(_hook_melden(con, pid, a, k, s, lead, zeichen, jetzt))
            continue
        if aktivitaet_agent(con, pid, k, s, jetzt)[2]:
            continue                                             # wer arbeitet oder einen Lauf in der Schlange hat, ist aktiv
        if con.execute("SELECT 1 FROM lauf WHERE projekt_id = ? AND aufgabe_id = ? AND status IN ('angemeldet', 'laeuft') LIMIT 1",
                       (pid, a["id"])).fetchone():
            continue                                             # A2198 (A2309): auch ein Lauf zum Paket von anderen (z. B. Prüflauf)
        zuletzt, was = letzte_aktivitaet(con, pid, a, s, _iso(jetzt - grenze_min * 60), jetzt)
        if not zuletzt or (jetzt - wartegrund._sek(zuletzt)) / 60 < grenze_min:
            continue
        zeichen = f"ruhig:{k}:{a['id']}:{zuletzt}"
        vorige = None
        for stufe, art in enumerate(RUHIG_STUFEN, 1):
            r = con.execute("SELECT zeit_utc FROM plan_ereignis WHERE projekt_id = ? AND art = ? AND text = ?", (pid, art, zeichen)).fetchone()
            if r:
                vorige = r[0]
                continue
            if vorige and (jetzt - wartegrund._sek(vorige)) / 60 < grenze_min:
                break                                            # die nächste Stufe erst ruhe_min nach der vorigen
            aus.append(_ruhig_stufe(con, pid, stufe, art, a, k, lead, zeichen, f"{zuletzt[11:16]} UTC ({was})", grenze_min, jetzt))
            break
    return aus


def agent_ordner(con, pid, k, s):
    """Arbeitsordner des Agenten: agent.ordner (Profil), sonst sitzung.arbeitsordner (cwd beim Start) – oder None."""
    r = con.execute("SELECT ordner FROM agent WHERE projekt_id = ? AND kennung = ?", (pid, k)).fetchone()
    return (r and r["ordner"]) or _feld(s, "arbeitsordner") or None


def einrichtung_fehlt(ordner):
    """A2658 (Lead #42730): was an der AMW-Einrichtung im Ordner fehlt – Hooks und Statuszeile (agenten_ordner_einrichten mit
    schreiben=False, schreibt nichts). [] = alles da; None = Ordner unbekannt oder nicht prüfbar."""
    from . import einrichtung
    if not ordner:
        return None
    if not os.path.isdir(ordner):
        return [f"Ordner {ordner} gibt es nicht"]
    try:
        aenderungen = einrichtung.agenten_ordner_einrichten(ordner, schreiben=False)
    except (OSError, ValueError):
        return None
    return [x for x in aenderungen if x.startswith("Hook ") or x == "Statusline-Anbindung"]


def _hook_melden(con, pid, a, k, s, lead, zeichen, jetzt):
    """A2658: einmal je Sitzung „Hook-Ereignisse fehlen – Hook prüfen“ an den Lead (ohne Lead nur das Ereignis). Ergänzung (Lead
    #42730): erst den Agentenordner prüfen – fehlen Hooks oder Statuszeile, einmal eine Frage mit Knopf an den Menschen
    (menschfrage.einrichtung_fragen), die AMW schreibt ohne sein Ja nichts."""
    from . import menschfrage
    e = s["ereignis_utc"]
    ordner = agent_ordner(con, pid, k, s)
    fehlt = einrichtung_fehlt(ordner)
    if fehlt and ordner and os.path.isdir(ordner):
        with db.schreiben(con):
            db.einfuegen(con, "plan_ereignis", projekt_id=pid, zeit_utc=_iso(jetzt), von="AMW", art="hook_fehlt", aufgabe_id=a["id"], text=zeichen)
        fid = menschfrage.einrichtung_fragen(con, pid, k, ordner, fehlt)
        return f"Hook-Ereignisse fehlen: {k} – Einrichtung im Ordner fehlt ({', '.join(fehlt)})" + (f" – Frage F{fid}" if fid else "")
    with db.schreiben(con):
        db.einfuegen(con, "plan_ereignis", projekt_id=pid, zeit_utc=_iso(jetzt), von="AMW", art="hook_fehlt", aufgabe_id=a["id"], text=zeichen)
        if lead:
            kern._posten(con, pid, "AMW", lead, "meldung", f"Hook-Ereignisse fehlen: {k} – Hook prüfen",
                         f"{k} arbeitet (Prozess lebt, danach Nachricht, Lauf oder Datei im Arbeitsbaum von A{a['id']}), aber seit"
                         f" {(e or '–')[:16].replace('T', ' ')} UTC kommt kein Hook-Ereignis seiner Sitzung an. Der Leitstand zeigt deshalb"
                         " „Hook-Ereignisse fehlen“ statt „still“. "
                         + (f"Die Einrichtung im Ordner {ordner} ist vollständig – " if fehlt == [] else
                            f"Im Ordner {ordner}: {', '.join(fehlt)} – " if fehlt else "Agentenordner unbekannt – ")
                         + "prüfen: Hooks der Sitzung (amw hook <Ordner>), sonst Sitzung neu starten.", aufgabe_id=a["id"])
    return f"Hook-Ereignisse fehlen: {k} (A{a['id']})" + (" – Meldung an den Lead" if lead else "")


def _ruhig_stufe(con, pid, stufe, art, a, k, lead, zeichen, seit, grenze_min, jetzt):
    """Eine Stufe von ruhig(): Zeichen setzen und melden. Ohne Lead geht Stufe 2 still vorbei (Stufe 3 folgt)."""
    an = lead or kern.ENTWICKLER
    with db.schreiben(con):
        db.einfuegen(con, "plan_ereignis", projekt_id=pid, zeit_utc=_iso(jetzt), von="AMW", art=art, aufgabe_id=a["id"], text=zeichen)
        if stufe == 1:
            kern._posten(con, pid, "AMW", k, "frage", f"Weiter mit A{a['id']} oder Übergabe-Notiz? Kurz antworten",
                         f"Seit {seit} gab es zu A{a['id']} „{a['titel'][:90]}“ keinen Commit, keinen Lauf, keine Nachricht und kein Ereignis"
                         f" deiner Sitzung (über {grenze_min} min).\nWeiter: arbeite weiter und sag kurz Bescheid: amw posten --an {an}"
                         f" --aufgabe {a['id']} … · Übergabe: amw posten --an {an} --aufgabe {a['id']} „Übergabe: Stand, offene Punkte“"
                         f" · oder warten mit Grund: amw aufgabe wartet {a['id']} --auf …", aufgabe_id=a["id"])
            return f"Ruhig {k}: A{a['id']} seit {seit}"
        if stufe == 2:
            if lead:
                kern._posten(con, pid, "AMW", lead, "meldung", f"Steht: {k} – A{a['id']} seit {seit} ohne Aktivität",
                             f"A{a['id']} „{a['titel'][:90]}“ liegt bei {k}; seit {seit} keine Aktivität (Commit, Lauf, Nachricht, Hook), auch"
                             f" nicht auf die Frage „weiter oder Übergabe-Notiz?“. Übergabe: {uebergabe(con, pid, a)}\nNeu zuteilen: amw aufgabe"
                             f" aendern {a['id']} --agent <Agent>. Nach weiteren {grenze_min} min bekommt {kern.entwickler_name(con, pid)} einen"
                             " Push „neu starten?“ – die AMW startet nie selbst.", aufgabe_id=a["id"])
            return f"Steht {k}: A{a['id']} – Meldung an den Lead"
    return f"Steht {k}: A{a['id']} – Push an den Menschen"


def _laufende(con, pid):
    """Aufgaben in „läuft“ bei Agenten im Terminal, die nicht Lead sind."""
    return con.execute("SELECT a.* FROM aufgabe a JOIN agent g ON g.projekt_id = a.projekt_id AND g.kennung = a.agent WHERE a.projekt_id = ?"
                       " AND a.status = 'laeuft' AND coalesce(g.rolle, '') != 'lead' AND coalesce(g.arbeitsweise, 'terminal') = 'terminal'",
                       (pid,)).fetchall()


def _in_pool(con, pid, a, k, s, zeichen, lead, kurz, warum, frage=None, grund=None):
    """Aufgabe `a` von Agent `k` ohne Bearbeiter zurück in den Pool: Ereignisse `ausfall` (zeichen) und `uebergabe` (Notiz),
    Meldung an den Lead (`kurz`, `warum`), mit `frage` auch eine Frage an den Menschen (`grund`). Kein Prozess wird beendet,
    nichts gestartet."""
    notiz = uebergabe(con, pid, a, s)
    with db.schreiben(con):
        con.execute("UPDATE aufgabe SET agent = NULL, status = 'wartet' WHERE id = ?", (a["id"],))
        db.einfuegen(con, "plan_ereignis", projekt_id=pid, zeit_utc=db.jetzt(), von="AMW", art="ausfall", aufgabe_id=a["id"], text=zeichen)
        db.einfuegen(con, "plan_ereignis", projekt_id=pid, zeit_utc=db.jetzt(), von="AMW", art="uebergabe", aufgabe_id=a["id"],
                     text=json.dumps({"aufgabe": a["id"], "agent": k, "notiz": notiz}, ensure_ascii=False))
        if lead:
            kern._posten(con, pid, "AMW", lead, "meldung", kurz,
                         f"{warum} A{a['id']} „{a['titel'][:90]}“ lief bei {k} und steht jetzt ohne Bearbeiter im Pool.\nÜbergabe: {notiz}\n"
                         f"Neu zuteilen: amw aufgabe aendern {a['id']} --agent <Agent>. "
                         + (f"{kern.entwickler_name(con, pid)} hat die Frage, ob die Sitzung neu starten soll – " if frage else "")
                         + "die AMW startet nie selbst.", aufgabe_id=a["id"])
    if not frage:
        return
    try:
        kern.frage_neu(con, pid, "AMW", "entwickler", frage,
                       [("A", f"Ja – {k} in der Workbench › Agenten neu starten"), ("B", "Nein – die Aufgabe bekommt ein anderer")],
                       empfehlung="A", grund=grund, aufgabe_id=a["id"], pruefen=False)
    except kern.AmwFehler:
        pass


def ausfall(con, pid, jetzt=None):
    """Agenten mit Aufgabe in „läuft“, deren Sitzung seit ausfall_min beendet ist → Aufgabe zurück in den Pool. Rückgabe: Texte."""
    jetzt = jetzt or time.time()
    grenze_min = _frist_min(con, pid)
    lead = kern.lead(con, pid)
    aus = []
    for a in _laufende(con, pid):
        k = a["agent"]
        if k in (kern.ENTWICKLER, lead):
            continue
        s = con.execute("SELECT s.* FROM sitzung s JOIN agent g ON g.id = s.agent_id WHERE g.projekt_id = ? AND g.kennung = ?"
                        " ORDER BY s.id DESC LIMIT 1", (pid, k)).fetchone()
        if not s or s["zustand"] == "aktiv" or not s["beendet_utc"]:
            continue                                             # lebt (oder noch nie gestartet: kein Ausfall)
        if a["begonnen_utc"] and s["beendet_utc"] < a["begonnen_utc"]:
            continue                                             # Aufgabe nach dem Ende begonnen (z. B. von Hand)
        if (jetzt - wartegrund._sek(s["beendet_utc"])) / 60 < grenze_min:
            continue                                             # Zeit für einen Neustart
        zeichen = f"{k}:{s['id']}:{a['id']}"
        if _schon(con, pid, "ausfall", zeichen):
            continue
        _in_pool(con, pid, a, k, s, zeichen, lead, f"Ausfall: {k} – A{a['id']} zurück in den Pool",
                 f"Die Sitzung von {k} ist seit {s['beendet_utc'][11:16]} UTC beendet (seit über {grenze_min} min, keine neue).",
                 f"Sitzung von {k} neu starten? (beendet, A{a['id']} ging zurück in den Pool)",
                 f"{k} hatte A{a['id']} in Arbeit; die Übergabe-Notiz liegt beim Lead.")
        aus.append(f"Ausfall {k}: A{a['id']} zurück in den Pool")
    return aus


def still(con, pid, jetzt=None):
    """A2147 (TH157 Ausfälle): Ein Agent (nicht Lead) mit lebender Sitzung und laufendem Paket wurde geweckt, hat nicht geantwortet
    und wurde einmal nachgeweckt (Dienst.nachwecken, Ereignis „nachgeweckt“). Ist das Nachwecken `ausfall_min` her, die Nachricht
    noch ungelesen, hat er seit dem ersten Weckruf nichts gesendet und arbeitet er nicht gerade, geht sein Paket mit Übergabe-Notiz
    in den Pool mit Meldung an den Lead – aber nur mit `verteilen = an`; sonst bekommt der Lead einen Vorschlag (TL #33782; keine
    Frage an den Menschen). Nie im Halt oder in der Pause; kein Prozess wird beendet, nichts neu gestartet. Rückgabe: Texte."""
    from . import pause
    from .dienst import arbeitet_gerade
    jetzt = jetzt or time.time()
    if pause._letzte(con, pid):
        return []
    grenze_min = _frist_min(con, pid)
    grenze = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(jetzt - grenze_min * 60))
    lead = kern.lead(con, pid)
    aus = []
    for a in _laufende(con, pid):
        k = a["agent"]
        if k in (kern.ENTWICKLER, lead) or kern.halt_gilt(con, pid, k):
            continue
        s = con.execute("SELECT s.* FROM sitzung s JOIN agent g ON g.id = s.agent_id WHERE g.projekt_id = ? AND g.kennung = ?"
                        " AND s.zustand = 'aktiv' ORDER BY s.id DESC LIMIT 1", (pid, k)).fetchone()
        if not s or arbeitet_gerade(s, jetzt):
            continue                                             # ohne lebende Sitzung: das ist der Ausfall oben; wer arbeitet, behält
        n = con.execute(
            "SELECT n.id, n.kurz, e.geweckt_utc, p.zeit_utc AS nachgeweckt FROM empfang e JOIN nachricht n ON n.id = e.nachricht_id"
            " JOIN plan_ereignis p ON p.projekt_id = n.projekt_id AND p.art = 'nachgeweckt' AND p.text = CAST(n.id AS TEXT)"
            " WHERE e.agent = ? AND n.projekt_id = ? AND " + UNGELESEN_SQL + " AND e.geweckt_utc >= ? AND p.zeit_utc <= ?"
            " AND NOT EXISTS (SELECT 1 FROM nachricht x WHERE x.projekt_id = n.projekt_id AND x.von = e.agent AND x.zeit_utc > e.geweckt_utc)"
            " ORDER BY p.zeit_utc LIMIT 1", (k, pid, s["gestartet_utc"], grenze)).fetchone()
        if not n or reagiert(s, n["geweckt_utc"]):
            continue
        zeichen = f"still:{k}:{s['id']}:{a['id']}"
        warum = (f"{k} hat auf den Weckruf zu #{n['id']} „{(n['kurz'] or '')[:60]}“ ({n['geweckt_utc'][11:16]} UTC) und das Nachwecken"
                 f" ({n['nachgeweckt'][11:16]} UTC) über {grenze_min} min nicht reagiert und arbeitet nicht.")
        if einstellung(con, pid) == "an":                        # TL #33782: die AMW verteilt selbst – dann gibt sie auch zurück
            if _schon(con, pid, "ausfall", zeichen):
                continue
            _in_pool(con, pid, a, k, s, zeichen, lead, f"Still: {k} – A{a['id']} zurück in den Pool", warum)
            aus.append(f"Still {k}: A{a['id']} zurück in den Pool")
            continue
        if _schon(con, pid, "ausfall_vorschlag", zeichen) or not lead:   # vorschlag (und aus): nur ein Vorschlag an den Lead
            continue
        with db.schreiben(con):
            db.einfuegen(con, "plan_ereignis", projekt_id=pid, zeit_utc=db.jetzt(), von="AMW", art="ausfall_vorschlag", aufgabe_id=a["id"],
                         text=zeichen)
            kern._posten(con, pid, "AMW", lead, "frage", f"Vorschlag: A{a['id']} von {k} zurück in den Pool? – {k} ist still",
                         f"{warum} A{a['id']} „{a['titel'][:90]}“ läuft bei {k}.\nÜbergabe, falls du neu zuteilst: {uebergabe(con, pid, a, s)}\n"
                         f"Neu zuteilen: amw aufgabe aendern {a['id']} --agent <Agent> · die AMW selbst zurückgeben lassen:"
                         " amw projekt einstellen verteilen=an. Die AMW beendet und startet keine Sitzung.", aufgabe_id=a["id"])
        aus.append(f"Vorschlag: A{a['id']} von {k} zurück in den Pool ({k} still)")
    return aus


def runde(con, jetzt=None):
    """Dienst-Runde über alle Projekte: erst Ausfall, dann Verteilen. Rückgabe: Texte fürs Protokoll."""
    from . import herausnehmen
    aus = []
    for p in con.execute("SELECT id FROM projekt").fetchall():
        aus += ausfall(con, p["id"], jetzt)
        aus += still(con, p["id"], jetzt)                                # A2147
        aus += ruhig(con, p["id"], jetzt)                                # A2160
        aus += herausnehmen.nachziehen(con, p["id"])                     # A2095
        aus += buendel_nachfolger.abgleichen(con, p["id"], jetzt)        # A2148: Basis im Bündel nachhalten
        try:                                                             # A2568: Haltepunkte mit Wirkung (Backup, Volltest, Pause)
            aus += haltepunkt_wirken(con, p["id"])
        except Exception as e:                                           # noqa: BLE001 – Verteilen läuft trotzdem
            aus.append(f"Projekt {p['id']}: Haltepunkte: {type(e).__name__}: {e}")
        aus += verteilen(con, p["id"])
    from . import leadaufgaben
    aus += leadaufgaben.runde(con)                                       # A2170: Lead-Aufgaben nacheinander zuteilen
    from . import themen
    aus += themen.ja_runde(con)                                          # A2351 (W2527): das fehlende Ja des Co-Entwicklers als Auftrag
    return aus
