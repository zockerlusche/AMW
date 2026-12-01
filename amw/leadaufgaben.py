"""A2170 (Marcel W2494, TH157 F7 „Lead-Aufgaben“): Arbeit für den Lead ist Teil des Programms wie Pakete für Coder. Die AMW führt eine Liste
der Lead-Aufgaben – abgeleitet aus dem Bestand, ohne eigene Tabelle – und teilt sie dem Lead nacheinander zu: ist er frei (keine zugeteilte
Lead-Aufgabe mehr offen), weckt sie ihn mit genau einer, samt Befehl. Erst wenn sie endet, kommt die nächste.

Arten (Reihenfolge der Liste: kritischer Pfad zuerst, dann Alter):
- pruefung: offene Prüfbitte an den Lead. Endet mit seinem Urteil oder wenn die AMW sie schließt (A2169: Paket fertig/verworfen, durch eine
  neuere ersetzt – betrieb.pruefungen_veraltet). Kritischer Pfad: Paket in einem aktiven Meilenstein; Stapel/Bündel vor Einzel.
  „Gelesen, wartet auf Gesamtlauf“ (TH157): nennt der Lead die Prüfbitte nach ihrer Anfrage in einer eigenen Nachricht (Bezug oder Text
  „P812“), ist sie gelesen – sie bleibt offen, bis das Grün mit dem Lauf kommt, hält aber die nächste Lead-Aufgabe nicht auf.
- meilenstein (Vorlage an Marcel, Lead #34649): ein aktiver Meilenstein ist bereit zur Abnahme, aber noch nicht abnehmbar – je Lage der
  Abschlussprüfung (abschlusslage.lage): „fehlt“ → Prüfung starten; „fehler“ → neu starten (Tagesgrenze: erst fällig, wenn die Grenze
  wieder Luft hat); „nicht_erfuellt“/„nicht_pruefbar“ → Nacharbeit schneiden oder Ziel klären; „bericht“ → Abschlussbericht ablegen.
  Der Schlüssel enthält die Lage – ändert sie sich (neue Prüfung, Nacharbeit, Bericht), ist die Aufgabe erledigt.
- planung (Planungs-Weckruf, B2898): der Anlass aus disponent.weckruf_anlass gilt noch (alle p-Pakete eines aktiven Meilensteins fertig,
  oder Headless frei und nichts startklar); er ersetzt die frühere Meldung, damit nichts doppelt kommt.

Zuteilen: Ereignis „lead_aufgabe“ (plan_ereignis, text = Schlüssel wie „P812“) und eine Nachricht der Art auftrag an den Lead – sie weckt
über den vorhandenen Weg (auch den Lead im Chat), Nachwecken wie bei jeder Nachricht (dienst.nachwecken). Nie im Halt oder in der Pause.
Ist der Gegenstand vorher weg, steht er nicht mehr in der Liste – die Lead-Aufgabe ist damit von selbst geschlossen."""
import re

from . import db, kern

EREIGNIS = "lead_aufgabe"


def _stapel(con, pid, zweig):
    from . import buendel_nachfolger
    return buendel_nachfolger.stapelzweig(con, pid, zweig)


def liste(con, pid):
    """[{schluessel, art, titel, befehl, seit_utc, kritisch, aufgabe_id}] in der Reihenfolge der Zuteilung."""
    from . import themen
    r = con.execute("SELECT (SELECT kennung FROM agent WHERE projekt_id = ? AND rolle = 'lead' AND entfernt_utc IS NULL ORDER BY id LIMIT 1),"
                    " (SELECT einstellungen FROM projekt WHERE id = ?)", (pid, pid)).fetchone()   # = kern.lead + die Freigabe-Regel in
    lead, regel = r[0], themen.regel_aus(r[1])                                                      # einer Abfrage (A2351, Lead #37756)
    if not lead:
        return []
    aktiv = {r[0] for r in con.execute("SELECT id FROM bogen WHERE projekt_id = ? AND status = 'aktiv'", (pid,))}
    gelesen = _gelesen(con, pid, lead)
    aus = []
    for p in con.execute("SELECT p.id, p.aufgabe_id, p.zweig, p.sha, p.bauer, p.angefragt_utc, a.titel, a.bogen_id FROM pruefung p"
                         " LEFT JOIN aufgabe a ON a.id = p.aufgabe_id WHERE p.projekt_id = ? AND p.pruefer = ? AND p.ergebnis = 'offen'",
                         (pid, lead)).fetchall():
        stapel = _stapel(con, pid, p["zweig"])
        auf_weg = p["bogen_id"] in aktiv
        aus.append({"schluessel": f"P{p['id']}", "art": "pruefung",
                    "titel": f"P{p['id']} prüfen: A{p['aufgabe_id']} „{p['titel'] or '?'}“ auf {p['zweig']}@{p['sha'][:8]} (von {p['bauer']})",
                    "kurz": f"A{p['aufgabe_id']} {p['titel'] or '?'} · {p['bauer']}",          # für den Leitstand, ohne Zweig@Stand
                    "stand": f"{p['zweig']}@{p['sha'][:8]}",
                    "befehl": f"amw pruefung zeige {p['id']} · Urteil: amw pruefung gruen|rot {p['id']} --bemerkung …",
                    "seit_utc": p["angefragt_utc"], "kritisch": (0 if auf_weg else 1, 0 if stapel else 1), "aufgabe_id": p["aufgabe_id"],
                    "gelesen": gelesen.get(p["id"], "") >= (p["angefragt_utc"] or "")})
    aus += _themen_ja(con, pid, regel) + _meilensteine(con, pid) + _planung(con, pid)
    aus.sort(key=lambda x: (x["kritisch"], x["seit_utc"] or "", x["schluessel"]))
    return aus


MEILENSTEIN = {"fehlt": ("Abschlussprüfung starten", "amw bogen pruefung-starten M{nr}"),
               "fehler": ("Abschlussprüfung neu starten", "amw bogen pruefung-starten M{nr}"),
               "nicht_erfuellt": ("Nacharbeit schneiden oder Ziel klären", "amw bogen nacharbeit M{nr} --hinweis „was fehlt“"),
               "nicht_pruefbar": ("Nacharbeit schneiden oder Ziel klären", "amw bogen nacharbeit M{nr} --hinweis „was fehlt“"),
               "bericht": ("Abschlussbericht ablegen", "amw dokument ablegen <bericht.md> --art bericht --bogen M{nr}")}


def _meilensteine(con, pid):
    """Vorlagen an Marcel: was am bereiten, aber noch nicht abnehmbaren aktiven Meilenstein der Lead tun muss."""
    from . import abschluss, abschlusslage, planer
    aus = []
    # nur Kandidaten (mit Paketen, keins offen – Bedingung von planautomatik.bereit_zur_abnahme) in einer Abfrage: die Lage je Meilenstein
    # kostet Abfragen, und der Leitstand darf nicht mit den Meilensteinen wachsen (Obergrenze A2006)
    for b in con.execute("SELECT * FROM bogen b WHERE projekt_id = ? AND status = 'aktiv' AND EXISTS (SELECT 1 FROM aufgabe a WHERE a.bogen_id = b.id)"
                         " AND NOT EXISTS (SELECT 1 FROM aufgabe a WHERE a.bogen_id = b.id AND a.status NOT IN ('fertig', 'verworfen')) ORDER BY nr",
                         (pid,)).fetchall():
        lage = abschlusslage.lage(con, pid, b)
        if lage not in MEILENSTEIN:
            continue                                             # nicht bereit, läuft, wartet auf Auslieferung oder abnehmbar
        was, befehl = MEILENSTEIN[lage]
        e = abschlusslage.ergebnis(con, pid, b) or {}
        if lage == "fehler" and any(x["art"] == "grenze" for x in abschluss.deuten(e.get("fehler"))):
            grenze = planer.tagesgrenze(con, pid)
            if grenze is not None and planer.heute_usd(con, pid) >= grenze:
                continue                                         # Lead #34649 (1c): erst fällig, wenn die Tagesgrenze wieder Luft hat
            was = "Abschlussprüfung neu starten – die Tagesgrenze hat wieder Luft"
        seit = con.execute("SELECT max(zeit_utc) FROM plan_ereignis WHERE bogen_id = ?", (b["id"],)).fetchone()[0]
        aus.append({"schluessel": f"M{b['nr']}-{lage}", "art": "meilenstein", "titel": f"M{b['nr']} „{b['titel']}“: {was}",
                    "befehl": befehl.format(nr=b["nr"]), "seit_utc": seit or b["angelegt_utc"], "kritisch": (0, 0), "aufgabe_id": None})
    return aus


def _themen_ja(con, pid, regel):
    """A2351 (W2527): ein Thema wartet auf das Ja des Leads als Prüfer (Autor der Fassung ist nicht er) – Ja oder mit Grund zurück.
    Nur bei der Regel co+lead; sonst keine Abfrage (Lead #37756: /api/leitstand fragt gleich oft wie vorher)."""
    from . import themen
    aus = []
    if regel != "co+lead":
        return aus
    for t, s, r, _wer in themen.warten_auf_ja(con, pid, regel):
        if r != "lead":
            continue
        aus.append({"schluessel": f"TH{t['id']}-F{s['fassung']}", "art": "thema_ja",
                    "titel": f"TH{t['id']} „{t['name']}“ Fassung {s['fassung']}: dein Ja als Prüfer", "kurz": f"TH{t['id']} {t['name']} · Ja",
                    "befehl": f"amw thema freigeben TH{t['id']} · nicht einverstanden: amw thema zurueck TH{t['id']} --notiz „Grund“",
                    "seit_utc": s.get("ja_seit") or db.jetzt(), "kritisch": (0, 0), "aufgabe_id": None})
    return aus


def _planung(con, pid):
    """Planungs-Weckruf als Lead-Aufgabe – solange sein Anlass gilt."""
    from . import disponent
    letzte = con.execute("SELECT zeit_utc, text FROM plan_ereignis WHERE projekt_id = ? AND art = 'planung_weckruf' ORDER BY id DESC LIMIT 1",
                         (pid,)).fetchone()
    a = disponent.weckruf_anlass(con, pid, True)
    if not a or not letzte or letzte["text"] != a["signatur"]:
        return []                                                # nur, was der Disponent (mit freiem Platz) festgestellt hat und noch gilt
    seit = letzte["zeit_utc"]
    return [{"schluessel": f"planung:{a['signatur']}", "art": "planung", "titel": a["kurz"], "befehl": a["was"],
             "seit_utc": seit or db.jetzt(), "kritisch": (0, 1), "aufgabe_id": None}]


def _gelesen(con, pid, lead):
    """{Prüfbitte: Zeit der jüngsten Nachricht des Leads, die sie nennt} – aus Bezug, Kurztext und Text (P<n> als ganze Nummer)."""
    erst = con.execute("SELECT min(angefragt_utc) FROM pruefung WHERE projekt_id = ? AND pruefer = ? AND ergebnis = 'offen'",
                       (pid, lead)).fetchone()[0]
    if not erst:
        return {}
    aus = {}
    for n in con.execute("SELECT zeit_utc, kurz, text, bezug FROM nachricht WHERE projekt_id = ? AND von = ? AND zeit_utc >= ?",
                         (pid, lead, erst)).fetchall():
        text = " ".join(str(x or "") for x in (n["bezug"], n["kurz"], n["text"]))
        nummern = {int(x) for x in re.findall(r"(?<![\w])P(\d+)(?!\d)", text)}
        for a, b in re.findall(r"(?<![\w])P(\d+)\s*[–-]\s*P?(\d+)(?!\d)", text):      # „P798–P801“: alle dazwischen
            if 0 <= int(b) - int(a) <= 20:
                nummern |= set(range(int(a), int(b) + 1))
        for nr in nummern:
            aus[nr] = max(aus.get(nr, ""), n["zeit_utc"])
    return aus


def genannt(con, pid):
    """Schlüssel des letzten Weckrufs: die zugeteilte zuerst, dann die darin unter „außerdem offen“ genannten (TH157 F7). [] ohne Weckruf."""
    r = con.execute("SELECT text FROM plan_ereignis WHERE projekt_id = ? AND art = ? ORDER BY id DESC LIMIT 1", (pid, EREIGNIS)).fetchone()
    return r[0].split() if r and r[0] else []


def zugeteilt(con, pid):
    """Schlüssel der zuletzt zugeteilten Lead-Aufgabe oder None."""
    g = genannt(con, pid)
    return g[0] if g else None


def zuteilen(con, pid):
    """Ist der Lead frei, ihn mit genau einer Lead-Aufgabe wecken; was gleichzeitig offen ist, steht gebündelt darunter („außerdem offen:
    P…, M… (n)“, TH157 F7) und kommt nicht einzeln hinterher. Ein neuer Weckruf erst, wenn alles Genannte erledigt ist. Stopp, Korrektur
    und Nachrichten des Menschen gehen nicht hier durch, sie werden wie immer sofort zugestellt. Rückgabe: Text fürs Protokoll oder None."""
    from . import pause
    lead = kern.lead(con, pid)
    if not lead or kern.halt_gilt(con, pid, lead) or pause._letzte(con, pid):
        return None                                              # nie im Halt oder in der Pause
    l = [x for x in liste(con, pid) if not x.get("gelesen")]       # gelesen, wartet auf den Lauf: keine Arbeit mehr für den Lead
    offen = {x["schluessel"] for x in l}
    if offen & set(genannt(con, pid)):
        return None                                              # Genanntes ist noch offen – erst danach der nächste Weckruf
    if not l:
        return None
    x = l[0]
    with db.schreiben(con):
        db.einfuegen(con, "plan_ereignis", projekt_id=pid, zeit_utc=db.jetzt(), von="AMW", art=EREIGNIS, aufgabe_id=x["aufgabe_id"],
                     text=" ".join(y["schluessel"] for y in l))
        rest = l[1:]
        weiter = ("außerdem offen: " + ", ".join(_ref(y) for y in rest) + f" ({len(rest)}) – sie kommen nicht einzeln, die Liste steht "
                  "im Leitstand:\n" + "\n".join(f"- {y['titel']}: {y['befehl']}" for y in rest)) if rest else "Danach ist die Liste leer."
        kern._posten(con, pid, "AMW", lead, "auftrag", f"Lead-Aufgabe: {x['titel']}"[:140],
                     f"{x['titel']}\n{x['befehl']}\n" + weiter,
                     aufgabe_id=x["aufgabe_id"], bezug=x["schluessel"] if x["art"] == "pruefung" else None)
    return f"Lead-Aufgabe an {lead}: {x['schluessel']}"


def _ref(x):
    """Lesbare Nummer: P…, M… (Projektnummer), „Planung“ – nie der interne Schlüssel."""
    return "Planung" if x["art"] == "planung" else x["schluessel"].split("-")[0] if x["art"] in ("meilenstein", "thema_ja") else x["schluessel"]


def runde(con):
    """Dienst-Runde über alle Projekte."""
    aus = []
    for p in con.execute("SELECT id FROM projekt").fetchall():
        t = zuteilen(con, p["id"])
        if t:
            aus.append(t)
    return aus


def fuer_seite(con, pid):
    """Für den Leitstand: die Liste mit der zugeteilten vorn markiert."""
    g = set(genannt(con, pid))                                    # alles aus dem letzten Weckruf liegt beim Lead
    return [{**{k: v for k, v in x.items() if k != "kritisch"}, "zugeteilt": x["schluessel"] in g} for x in liste(con, pid)]

