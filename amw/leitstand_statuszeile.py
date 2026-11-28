"""A2225 (Lücke aus D2179): Daten der Statuszeile im Leitstand v4 – der Zustand der AMW als Werte, aus denen sich ein Satz bilden lässt.

statuszeile(con, pid, jetzt=None) → {"zustand", "grund", "grund_text", "seit_utc", "bis_utc", "anzahl", "fragen_offen", "schalter",
"schluessel", "grund_schluessel"}. Die AMW leitet den Zustand selbst ab (B2907) – nichts wird von Hand gepflegt. Es gibt hier keine
sichtbaren Texte: nur Werte und Text-Schlüssel; Wortlaut DE/EN und Einbau in den Leitstand macht P10.

Genau ein Zustand, der erste zutreffende in dieser Reihenfolge (ZUSTAENDE):
- aus: Projekt-Schalter aus (kern.projekt_schalter) – grund "schalter", seit unbekannt (None).
- wartung: Wartungsmodus des Wächters (PC-weit) – grund "auslieferung" (von einer Auslieferung gesetzt) oder "von_hand"; seit, grund_text.
- pause: „Pause für alles“ des Projekts (pause._letzte) – grund "von_hand"; sonst die Wächter-Pause (PC-weit) – grund "unklar"
  (Regel 9, zweimal hintereinander unklar oder abgebrochen). seit, bis (wenn gesetzt), grund_text.
- limit: Wochenlimit-Halt der AMW (limithalt.aktive) – grund "wochenlimit", seit: der älteste Halt, anzahl: angehaltene Coder.
- arbeitet: es läuft etwas (Lauf, Headless-Paket, Paket im Fenster) – grund "lauf" | "headless" | "fenster" (die Art des am längsten
  laufenden Stücks), seit: dessen Beginn, anzahl: laufende Stücke.
- wartet_mensch: nichts läuft, aber Fragen an den Menschen sind offen (nicht geparkt) – grund "frage", seit: die älteste, anzahl.
- ruhig: nichts läuft, nichts wartet auf den Menschen – grund None, seit: das letzte Ende (Lauf oder Paket) oder None.

fragen_offen zählt die offenen Fragen an den Menschen immer mit (auch wenn die AMW arbeitet) – für einen Nachsatz.
schalter: "an" | "probe" | "aus". Zeiten als UTC-ISO-Text wie in der Datenbank.
"""
import datetime

from . import kern

UTC = datetime.timezone.utc
ZUSTAENDE = ("aus", "wartung", "pause", "limit", "arbeitet", "wartet_mensch", "ruhig")
GRUENDE = ("schalter", "auslieferung", "von_hand", "unklar", "wochenlimit", "lauf", "headless", "fenster", "frage")
SCHLUESSEL = "leitstand.status."                 # Text-Schlüssel: leitstand.status.<zustand>, leitstand.status.grund.<grund>
ARBEITEND = ("laeuft", "abgegeben", "abnahme")   # wie waechter.ARBEITEND: Headless-Paket arbeitet noch


def statuszeile(con, pid, jetzt=None):
    """Der Zustand der AMW für die Statuszeile – Aufbau: Kopf dieses Moduls. jetzt (datetime, UTC) nur für Tests."""
    schalter = kern.projekt_schalter(con, pid)
    fragen = _fragen(con, pid)
    z = (_aus(schalter) or _wartung() or _pause(con, pid, jetzt) or _limit(con, pid) or _arbeitet(con, pid)
         or (_satz("wartet_mensch", "frage", seit=fragen[1], anzahl=fragen[0]) if fragen[0] else None) or _ruhig(con, pid))
    return {**z, "fragen_offen": fragen[0], "schalter": schalter, "schluessel": SCHLUESSEL + z["zustand"],
            "grund_schluessel": SCHLUESSEL + "grund." + z["grund"] if z["grund"] else None}


def _satz(zustand, grund=None, seit=None, bis=None, text=None, anzahl=None):
    return {"zustand": zustand, "grund": grund, "grund_text": text or None, "seit_utc": seit or None, "bis_utc": bis or None, "anzahl": anzahl}


def _aus(schalter):
    return _satz("aus", "schalter") if schalter == "aus" else None


def _waechter():
    from . import waechter
    try:
        return waechter.zustand()
    except Exception:                                    # die Datei des Wächters ist Zusatz – ohne sie gilt: keine Wartung, keine Pause
        return {"wartung": None, "pause": None}


def _wartung():
    w = _waechter().get("wartung")
    if not w:
        return None
    return _satz("wartung", "auslieferung" if w.get("kette") else "von_hand", seit=w.get("seit"), text=w.get("grund"))


def _pause(con, pid, jetzt):
    from . import pause
    p = pause._letzte(con, pid)
    uhr = (jetzt or datetime.datetime.now(UTC)).strftime("%Y-%m-%dT%H:%M:%SZ")
    if p and not (p.get("bis") and p["bis"] <= uhr):     # abgelaufenes Ende: die AMW hebt sie in ihrer nächsten Runde auf
        return _satz("pause", "von_hand", seit=p.get("seit"), bis=p.get("bis"), text=p.get("grund"))
    w = _waechter().get("pause")
    if w:
        return _satz("pause", "unklar", seit=w.get("seit"), bis=w.get("bis"), text=w.get("grund"))
    return None


def _limit(con, pid):
    from . import limithalt
    halte = limithalt.aktive(con, pid)
    if not halte:
        return None
    return _satz("limit", "wochenlimit", seit=min(h["seit_utc"] for h in halte), text=halte[0]["text"],
                 anzahl=len({h["gilt_fuer"] for h in halte}))


def _arbeitet(con, pid):
    """Läufe, Headless-Pakete (Art p, arbeitend) und laufende Pakete im Fenster – drei Abfragen, gleich viele bei jeder Menge."""
    stuecke = [("lauf", r[0]) for r in con.execute(
        "SELECT coalesce(start_utc, angemeldet_utc) FROM lauf WHERE projekt_id = ? AND status = 'laeuft'", (pid,))]
    headless = set()
    for r in con.execute(
            "SELECT a.id, coalesce((SELECT max(e.zeit_utc) FROM plan_ereignis e WHERE e.aufgabe_id = a.id AND e.art = 'headless_start'),"
            " a.begonnen_utc) FROM paket k JOIN aufgabe a ON a.id = k.aufgabe_id WHERE a.projekt_id = ? AND k.art = 'p'"
            f" AND a.status NOT IN ('fertig', 'verworfen') AND (a.status = 'laeuft' OR k.zustand IN ({','.join('?' * len(ARBEITEND))}))",
            (pid, *ARBEITEND)):
        headless.add(r[0])
        stuecke.append(("headless", r[1]))
    for r in con.execute("SELECT id, begonnen_utc FROM aufgabe WHERE projekt_id = ? AND status = 'laeuft' AND (agent IS NULL OR agent != ?)",
                         (pid, kern.ENTWICKLER)):
        if r[0] not in headless:
            stuecke.append(("fenster", r[1]))
    if not stuecke:
        return None
    art, seit = min(stuecke, key=lambda s: (s[1] is None, s[1] or ""))     # das am längsten laufende; ohne Beginn zuletzt
    return _satz("arbeitet", art, seit=seit, anzahl=len(stuecke))


def _fragen(con, pid):
    """(Anzahl, älteste Zeit) der offenen, nicht geparkten Fragen an den Menschen."""
    r = con.execute("SELECT count(*), min(zeit_utc) FROM frage WHERE projekt_id = ? AND an = 'entwickler' AND status = 'offen'"
                    " AND geparkt_utc IS NULL", (pid,)).fetchone()
    return r[0] or 0, r[1]


def _ruhig(con, pid):
    r = con.execute("SELECT max(t) FROM (SELECT max(ende_utc) AS t FROM lauf WHERE projekt_id = ? AND status IN ('fertig', 'abgebrochen')"
                    " UNION ALL SELECT max(fertig_utc) FROM aufgabe WHERE projekt_id = ? AND status = 'fertig')", (pid, pid)).fetchone()
    return _satz("ruhig", seit=r[0] if r else None)
