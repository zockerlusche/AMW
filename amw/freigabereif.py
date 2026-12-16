"""Gesamtlauf-Erkennung und „Gesamtlauf rot“ an Prüfer und Bauer (A1897, Befund Marcel 21.11. ~09:40: „es arbeitet keiner“). Die
Meldung „freigabereif“ an den Prüfer ist weg (A3074): das Merge-OK gibt in jedem Projekt die AMW im Bündel (A2125).

- Gesamtlauf (A1961, eine Erkennung für Release-Kette und Bündel): hat der Lauf einen Befehl, zählt nur
  der Befehl – er enthält den gesamtlauf_befehl des Projekts, und danach folgt kein weiteres Argument (also kein -k, -p, kein
  einzelnes Modul), nur das Ende oder ein Trenner der Shell. Ohne Befehl (von Hand angemeldet) zählt wie bisher „Gesamtlauf“
  in der Beschreibung. Ein Teil-Lauf mit „Gesamtlauf“ in der Beschreibung zählt nicht (#30422: L3033, 3× ein Test).
- Stand = „Stand <sha> sauber“ im Ergebnis des Laufs (dasselbe Merkmal, an dem die Release-Kette den Lauf erkennt).
- Rot (rc ≠ 0) → „Gesamtlauf rot“ an Prüfer und Bauer der Prüfungen auf diesem Stand.
- Eine Meldung je Prüfung, Stand und Lauf (plan_ereignis „gesamtlauf_rot“), keine Doppelungen.
"""
import json
import re

from . import db, kern

STAND = re.compile(r"Stand ([0-9a-f]{40}) sauber")


def _gesamtlauf_befehl(con, pid, amw=False):
    """Der Befehl der ganzen Suite: Projekt-Einstellung gesamtlauf_befehl, für die AMW selbst deren Vorgabe; sonst None."""
    from . import buendel
    try:
        return buendel.einstellungen(con, pid)["gesamtlauf_befehl"]
    except kern.AmwFehler:
        pass
    r = con.execute("SELECT einstellungen FROM projekt WHERE id = ?", (pid,)).fetchone()
    try:
        b = json.loads((r[0] if r else None) or "{}").get("gesamtlauf_befehl")
    except ValueError:
        b = None
    return b or (buendel.vorgaben_amw()["gesamtlauf_befehl"] if amw else None)


TRENNER = r"\s*(?:$|&&?|\|\|?|;|>|\)|\^)"         # nach dem Befehl nur Ende oder Shell-Trenner – kein weiteres Argument


def ist_gesamtlauf(con, pid, l, amw=False):
    """A1961: Lief die ganze Suite? Mit Befehl entscheidet nur der Befehl; ohne Befehl die Beschreibung (von Hand angemeldet).
    Kennt das Projekt keinen gesamtlauf_befehl (und ist nicht die AMW), bleibt es bei der Beschreibung."""
    try:
        befehl = " ".join(json.loads(l["befehl"] or "[]"))
    except (ValueError, TypeError):
        befehl = str(l["befehl"] or "")
    befehl = " ".join(befehl.split())
    b = " ".join((_gesamtlauf_befehl(con, pid, amw) or "").split())
    if not befehl or not b:
        return "gesamtlauf" in (l["beschreibung"] or "").lower()
    from . import buendel                            # A1966: parallel und seriell sind dieselbe ganze Suite
    gleich = (buendel.GESAMTLAUF_PARALLEL, buendel.GESAMTLAUF_SERIELL)
    return any(re.search(re.escape(x) + TRENNER, befehl) for x in ((b,) + (gleich if b in gleich else ())))


def gruener_gesamtlauf(con, pid, sha, amw=False):
    """A1961: der neueste grüne Gesamtlauf, der genau diesen Stand sauber geprüft hat (Zeile) oder None."""
    from . import betrieb
    for l in con.execute("SELECT * FROM lauf WHERE projekt_id = ? AND status = 'fertig' AND rc = 0 AND ergebnis LIKE ? ORDER BY id DESC",
                         (pid, f"%{betrieb.stand_text(('', sha, True))}%")).fetchall():
        if ist_gesamtlauf(con, pid, l, amw):
            return l
    return None


def stand(l):
    """Der sauber geprüfte Stand eines Laufs (voller SHA) oder None."""
    m = STAND.search(l["ergebnis"] or "")
    return m.group(1) if m else None


def _schon(con, pid, art, schluessel):
    return con.execute("SELECT 1 FROM plan_ereignis WHERE projekt_id = ? AND art = ? AND text = ?", (pid, art, schluessel)).fetchone()


def _pruefungen(con, pid, sha, ergebnisse=("gruen",)):
    """Je Aufgabe die neueste Prüfung auf genau diesem Stand (SHA voll oder ≥7 Zeichen als Anfang)."""
    aus, gesehen = [], set()
    for p in con.execute(f"SELECT * FROM pruefung WHERE projekt_id = ? AND ergebnis IN ({','.join('?' * len(ergebnisse))})"
                         " ORDER BY id DESC", (pid, *ergebnisse)).fetchall():
        s = p["sha"] or ""
        if len(s) < 7 or not sha.startswith(s) or p["aufgabe_id"] in gesehen:
            continue
        gesehen.add(p["aufgabe_id"])
        aus.append(p)
    return aus



BUENDEL_LAUF = re.compile(r"^Gesamtlauf Bündel \S+ @([0-9a-f]{7,40})\b")


def buendel_pakete(con, pid, l):
    """A2294: Gesamtlauf eines Bündels ohne Agent („Gesamtlauf Bündel X @sha“)? Dann die Pakete genau dieses Stands (Ereignis
    „zusammengesetzt“ bzw. „teil“ mit diesem SHA) als Menge – auch leer, wenn keiner passt; sonst None (kein Bündel-Lauf)."""
    from . import buendel_auslieferung as ba
    m = BUENDEL_LAUF.match(l["beschreibung"] or "")
    if not m:
        return None
    for (text,) in con.execute("SELECT text FROM plan_ereignis WHERE projekt_id = ? AND art = ? ORDER BY id DESC", (pid, ba.ART)):
        try:
            d = json.loads(text or "{}")
        except ValueError:
            continue
        if isinstance(d, dict) and d.get("schritt") in ("zusammengesetzt", "teil") and str(d.get("sha") or "").startswith(m.group(1)):
            return set(d.get("aufgaben") or [])
    return set()


def nach_lauf(con, pid, lid):
    """Nach dem Ende eines Laufs (betrieb.lauf_ende): Gesamtlauf rot. Rückgabe: Texte. A2294: bei einem Bündel-Lauf
    nur an die Pakete genau dieses Bündels – nie an die einer früheren Auslieferung, auf deren Stand der Baum zufällig stand."""
    l = con.execute("SELECT * FROM lauf WHERE id = ? AND projekt_id = ?", (lid, pid)).fetchone()
    if not l or l["status"] != "fertig" or l["rc"] == 0 or not ist_gesamtlauf(con, pid, l):
        return []
    sha = stand(l)
    if not sha:
        return []
    m = BUENDEL_LAUF.match(l["beschreibung"] or "")
    if m and not sha.startswith(m.group(1)):
        return []                                    # A2294: der Bündel-Lauf hat gar nicht seinen Stand gerechnet – niemand ist gemeint
    nur = buendel_pakete(con, pid, l)
    gehoert = lambda p: nur is None or p["aufgabe_id"] in nur
    aus = []
    for p in filter(gehoert, _pruefungen(con, pid, sha, ("gruen", "offen"))):
        schluessel = f"P{p['id']}:{sha}:L{lid}"
        if not p["aufgabe_id"] or _schon(con, pid, "gesamtlauf_rot", schluessel):
            continue
        kurz = f"A{p['aufgabe_id']}: Gesamtlauf L{lid} rot (rc {l['rc']}) auf {sha[:8]} – kein Merge"
        with db.schreiben(con):
            db.einfuegen(con, "plan_ereignis", projekt_id=pid, zeit_utc=db.jetzt(), von="AMW", art="gesamtlauf_rot",
                         aufgabe_id=p["aufgabe_id"], text=schluessel)
            an = ",".join(dict.fromkeys(x for x in (p["pruefer"], p["bauer"]) if x and x != "AMW"))
            if an:
                kern._posten(con, pid, "AMW", an, "meldung", kurz[:200], f"{kurz}. Ergebnis: {(l['ergebnis'] or '')[:300]}",
                             aufgabe_id=p["aufgabe_id"])
        aus.append(kurz)
    return aus
