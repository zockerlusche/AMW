"""A2228: Live-Protokoll für den Leitstand v4 – ein Strom, neueste zuerst, nur Werte (die Seite setzt die Sätze).

strom(con, pid, grenze=GRENZE) → [{"id", "zeit_utc", "art", "was", "projekt", "gegenstand", "paket", "agent", "grund", ...}]

Arten (ARTEN) und was darin vorkommt:
- entscheidung: Entscheidungen der Verteilung – verteilt (an wen), headless_start (von Hand oder von der AMW); wie
  leitstand_daten.entscheidungen, aber ohne Satz und ohne Wächter (der steht als eigene Art).
- pruefung: Prüfbitte gestellt, gruen, rot, ersetzt (rot mit „ersetzt – …“ oder alt „veraltet – …“, betrieb.ist_ersetzt – A2219); grund = Bemerkung.
- rueckmeldung: paket_ergebnis (was = Status der Meldung, Feld herkunft: p | agent) und die E-Zeile der Entscheidung (was = Zeile, z. B. E7).
- waechter: Absage des Wächters (Text „A… nicht gestartet, Regel N: …“), Feld regel, grund = Text der Regel.
- lauf: gestartet, fertig (auch abgebrochen, Feld status) mit rc; gegenstand L-Nummer; grund nur bei rot
  („Rückgabewert N“ bzw. „abgebrochen“), bei rc 0 keiner (A2311).
- halt: halt / weiter (Sperre der Art halt gesetzt und aufgehoben; agent = für wen), pause / pause_aus (pause.AN/AUS),
  weiter (waechter_weiter), wartung (Wartungsmodus an, aus waechter.zustand – nur der gerade geltende, er steht nicht in der DB).
- abschluss: abschluss_ergebnis (was = erfuellt | nicht_erfuellt | nicht_pruefbar | nacharbeit | fehler) und abschluss_bericht;
  gegenstand M-Nummer.

gegenstand: A/P/L/M-Nummer (oder None), paket: A-Nummer oder None, agent: Kennung (Headless bei p-Paketen) oder None.
Bei gleicher Sekunde gilt die Reihenfolge der Quelle in ARTEN, dann die Nummer – fest. Höchstens eine Abfrage je Quelle:
Projekt, plan_ereignis (alle Arten zusammen, mit Paket und Meilenstein), pruefung, lauf, sperre; je Quelle höchstens grenze Zeilen.
"""
from . import abschluss as _abschluss, paketliste, pause, verlauf_quellen, waechter

GRENZE = 100
ARTEN = ("entscheidung", "pruefung", "rueckmeldung", "waechter", "lauf", "halt", "abschluss")
HEADLESS = "Headless"
EREIGNISSE = {"verteilt": "entscheidung", "headless_start": "entscheidung", "paket_ergebnis": "rueckmeldung",
              "paket_entscheidung": "rueckmeldung", "waechter": "waechter", pause.AN: "halt", pause.AUS: "halt",
              "waechter_weiter": "halt", "abschluss_ergebnis": "abschluss", "abschluss_bericht": "abschluss"}


def _eintrag(quelle, nr, zeit, art, was, projekt, gegenstand=None, paket=None, agent=None, grund=None, ende=False, **mehr):
    """ende: der zweite Eintrag derselben Zeile (Ergebnis der Prüfung, Ende des Laufs, Halt aufgehoben)."""
    return {"id": f"{quelle}:{nr}" + ("e" if ende else ""), "zeit_utc": zeit, "art": art, "was": was, "projekt": projekt,
            "gegenstand": gegenstand, "paket": paket, "agent": agent, "grund": grund, **mehr, "_rang": (ARTEN.index(art), quelle, nr, ende)}


def _kurz(text):
    t = " ".join(str(text or "").split())
    return t or None


def strom(con, pid, grenze=GRENZE):
    """Alle sieben Arten in einem Strom, neueste zuerst, höchstens grenze Einträge – Aufbau: Kopf dieses Moduls."""
    zeile = con.execute("SELECT name FROM projekt WHERE id = ?", (pid,)).fetchone()
    projekt = zeile["name"] if zeile else None
    aus = _ereignisse(con, pid, projekt, grenze) + _pruefungen(con, pid, projekt, grenze) + _laeufe(con, pid, projekt, grenze)
    aus += _halte(con, pid, projekt, grenze) + _wartung(projekt)
    aus.sort(key=lambda e: (e["zeit_utc"] or "", e["_rang"]), reverse=True)
    return [{k: v for k, v in e.items() if k != "_rang"} for e in aus[:grenze]]


def _ereignisse(con, pid, projekt, grenze):
    arten = list(EREIGNISSE)
    zeilen = con.execute(
        "SELECT e.id, e.zeit_utc, e.von, e.art, e.text, e.aufgabe_id, a.agent, b.nr, (SELECT 1 FROM paket k WHERE k.aufgabe_id = e.aufgabe_id"
        f" AND k.art = 'p') AS p FROM plan_ereignis e LEFT JOIN aufgabe a ON a.id = e.aufgabe_id LEFT JOIN bogen b ON b.id = coalesce(e.bogen_id, a.bogen_id)"
        f" WHERE e.projekt_id = ? AND e.art IN ({', '.join('?' * len(arten))}) ORDER BY e.zeit_utc DESC, e.id DESC LIMIT ?",
        (pid, *arten, grenze)).fetchall()
    aus = []
    for r in zeilen:
        d = verlauf_quellen._json(r["text"])
        paket = f"A{r['aufgabe_id']}" if r["aufgabe_id"] else None
        wer = HEADLESS if r["p"] else r["agent"]

        def e(was, gegenstand=paket, agent=wer, grund=None, r=r, **mehr):
            aus.append(_eintrag("e", r["id"], r["zeit_utc"], EREIGNISSE[r["art"]], was, projekt, gegenstand, paket, agent, grund, **mehr))
        if r["art"] == "verteilt":
            e("verteilt", agent=d.get("agent") or r["agent"], von=r["von"])
        elif r["art"] == "headless_start":
            e("headless_start", agent=HEADLESS, von=d.get("von") or r["von"])
        elif r["art"] == "paket_ergebnis":
            roh = d.get("meldung")
            meldung: dict = roh if isinstance(roh, dict) else {}
            e(meldung.get("status") or "?", agent=HEADLESS if d.get("quelle") == "p" else r["von"], herkunft=d.get("quelle"),
              grund=_kurz(meldung.get("grund") or meldung.get("frage") or meldung.get("zusammenfassung")))
        elif r["art"] == "paket_entscheidung":
            e(str(d.get("zeile") or "?"), grund=_kurz(d.get("grund") or d.get("code")), zeile=d.get("zeile"), code=d.get("code"), von=r["von"])
        elif r["art"] == "waechter":
            treffer = paketliste._REGEL.match(r["text"] or "")
            if treffer:                                    # nur Absagen; andere Wächter-Einträge gehören nicht in den Strom
                e("absage", grund=_kurz(treffer.group(2)), regel=int(treffer.group(1)))
        elif r["art"] in (pause.AN, pause.AUS):
            e("pause" if r["art"] == pause.AN else "pause_aus", gegenstand=None, agent=r["von"],
              grund=_kurz(d.get("grund")) if r["art"] == pause.AN else None, bis=d.get("bis") if r["art"] == pause.AN else None)
        elif r["art"] == "waechter_weiter":
            e("weiter", gegenstand=None, agent=r["von"])
        else:
            m = f"M{r['nr']}" if r["nr"] is not None else None
            if r["art"] == "abschluss_bericht":
                e("bericht", gegenstand=m, agent=r["von"], grund=_kurz(d.get("dokument")))
            elif d.get("fehler"):
                e("fehler", gegenstand=m, agent=r["von"], grund=",".join(g["art"] for g in _abschluss.deuten(d["fehler"])) or None)
            elif d.get("angelegt"):
                e("nacharbeit", gegenstand=m, agent=r["von"], grund=str(len(d["angelegt"])))
            else:
                e(_abschluss.wort(d).replace("ü", "ue").replace(" ", "_"), gegenstand=m, agent=r["von"])
    return aus


def _pruefungen(con, pid, projekt, grenze):
    from .betrieb import ist_ersetzt                  # A2219: eine Stelle für „ersetzt“ (betrieb lädt viel – erst hier)
    aus = []
    for r in con.execute("SELECT id, aufgabe_id, bauer, pruefer, ergebnis, bemerkung, angefragt_utc, ergebnis_utc FROM pruefung WHERE projekt_id = ?"
                         " ORDER BY max(angefragt_utc, coalesce(ergebnis_utc, '')) DESC, id DESC LIMIT ?", (pid, grenze)):
        paket = f"A{r['aufgabe_id']}" if r["aufgabe_id"] else None
        aus.append(_eintrag("p", r["id"], r["angefragt_utc"], "pruefung", "gestellt", projekt, f"P{r['id']}", paket, r["bauer"]))
        if r["ergebnis"] in ("gruen", "rot") and r["ergebnis_utc"]:
            bem = r["bemerkung"] or ""
            was = "ersetzt" if ist_ersetzt(r) else r["ergebnis"]          # A2219: „ersetzt – …“ und die alten „veraltet – …“
            aus.append(_eintrag("p", r["id"], r["ergebnis_utc"], "pruefung", was, projekt, f"P{r['id']}", paket, r["pruefer"], _kurz(bem), ende=True))
    return aus


def _laeufe(con, pid, projekt, grenze):
    aus = []
    for r in con.execute("SELECT id, agent, status, start_utc, ende_utc, rc, aufgabe_id FROM lauf WHERE projekt_id = ? AND start_utc IS NOT NULL"
                         " ORDER BY coalesce(ende_utc, start_utc) DESC, id DESC LIMIT ?", (pid, grenze)):
        paket = f"A{r['aufgabe_id']}" if r["aufgabe_id"] else None
        aus.append(_eintrag("l", r["id"], r["start_utc"], "lauf", "gestartet", projekt, f"L{r['id']}", paket, r["agent"]))
        if r["ende_utc"] and r["status"] in ("fertig", "abgebrochen"):
            aus.append(_eintrag("l", r["id"], r["ende_utc"], "lauf", "fertig", projekt, f"L{r['id']}", paket, r["agent"],
                                _lauf_grund(r["status"], r["rc"]), ende=True, rc=r["rc"], status=r["status"]))
    return aus


def _lauf_grund(status, rc):
    """A2311: nur bei rot ein lesbarer Grund – grün (rc 0) und ohne rc kein Grund, abgebrochen geht vor."""
    if status == "abgebrochen":
        return "abgebrochen"
    return None if rc in (None, 0) else f"Rückgabewert {rc}"


def _halte(con, pid, projekt, grenze):
    aus = []
    for r in con.execute("SELECT id, gilt_fuer, von, text, seit_utc, aufgehoben_utc FROM sperre WHERE projekt_id = ? AND art = 'halt'"
                         " ORDER BY coalesce(aufgehoben_utc, seit_utc) DESC, id DESC LIMIT ?", (pid, grenze)):
        aus.append(_eintrag("s", r["id"], r["seit_utc"], "halt", "halt", projekt, None, None, r["gilt_fuer"], _kurz(r["text"]), von=r["von"]))
        if r["aufgehoben_utc"]:
            aus.append(_eintrag("s", r["id"], r["aufgehoben_utc"], "halt", "weiter", projekt, None, None, r["gilt_fuer"], ende=True))
    return aus


def _wartung(projekt):
    w = waechter.zustand()["wartung"]
    if not w or not w.get("seit"):
        return []
    return [_eintrag("w", 0, w["seit"], "halt", "wartung", projekt, grund=_kurz(w.get("grund")))]
