"""Richtlinien in der Datenbank (A2867, TH195 Punkt 5 und 15).

Eine Tabelle für alle Richtlinien, die heute verstreut stehen: die Arbeitsregeln eines Projekts (KR, aus der Tabelle `regel`), die
Grundregeln der Vorlage (amw/vorlagen/grundregelwerk.de.json) und die beiden festen Regelsätze des Headless-Auftrags
(amw/vorlagen/auftrag_p.md, A2708). Jede Richtlinie hat eine Fassung; jede Fassung steht im Verlauf (`richtlinie_fassung`) –
ändern heißt neue Fassung, die alte bleibt lesbar.

Der Import übernimmt den heutigen Wortlaut unverändert und legt nur an, was noch fehlt – eine schon geänderte Fassung überschreibt
er nie. Tabellen in amw/schema.sql (Schema 40 – migration_40.sql über db.migrieren, das vorher sichert, KR17); der Verlauf wird
nie überschrieben oder gelöscht (Trigger). Zugriff über die vorhandene Datenbank-Schicht (amw/db.py); dieses Modul legt kein Schema an.
"""
import os
import re

from . import db

KR = "kr"                 # Arbeitsregel eines Projekts – Kennung KR<n>
GRUNDREGEL = "grundregel"  # Grundregel der Vorlage – Kennung wie dort (G1 …), für alle Projekte
AUFTRAG = "auftrag"       # fester Regelsatz des Headless-Auftrags – Kennung AP1, AP2, für alle Projekte
ARTEN = (KR, GRUNDREGEL, AUFTRAG)

AUFTRAG_VORLAGE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "vorlagen", "auftrag_p.md")
# A2708: die beiden Regelsätze des Headless-Auftrags im Wortlaut – Fassung 1 beim Import. Seit A2873 stehen sie nicht mehr in
# auftrag_p.md: die AMW fügt sie aus der Datenbank ein (rueckmeldung.auftrag → kurzform), eine geänderte Fassung gilt.
# A3041 (B3092): AP1 „nichts vom Auftrag weglassen; Abgelöstes entfernen“ – im Bestand setzt der Lead ihn mit amw richtlinie aendern.
AUFTRAG_SAETZE = ("Baue nur, was im Ziel steht – nichts Sichtbares dazu, nichts vom Auftrag weglassen; was du ablöst, entfernst du (KR28).",
                  "Klarstellungen und Nachträge im Ziel gehen vor dem Titel.")
IMPORT_VON = "Import"
EREIGNIS = "richtlinien_import"   # plan_ereignis.art: die AMW hat Richtlinien übernommen (runde)

# --- Import des heutigen Stands --------------------------------------------------------------------------------------------

def _grundregeln(sprache="de"):
    from . import regelwerk
    v = regelwerk.vorlage(sprache)
    return [(GRUNDREGEL, r["nr"], r["titel"], r["text"], f"grundregelwerk.{sprache}.json/{v['nummer']}") for r in v["regeln"]]


def _auftrag_saetze():
    """Die beiden Regelsätze des Headless-Auftrags (A2708) im Wortlaut – seit A2873 nicht mehr aus auftrag_p.md gelesen."""
    return [(AUFTRAG, f"AP{i}", None, satz, "auftrag_p.md") for i, satz in enumerate(AUFTRAG_SAETZE, 1)]


def _kr(con, pid):
    return [(KR, f"KR{r['nr']}", None, r["text"], r["vorlage"])
            for r in con.execute("SELECT nr, text, vorlage FROM regel WHERE projekt_id = ? AND ebene = 'arbeit' ORDER BY nr", (pid,))]


def _fehlt(con, p, kennung):
    return not con.execute("SELECT 1 FROM richtlinie WHERE ifnull(projekt_id, 0) = ifnull(?, 0) AND kennung = ?", (p, kennung)).fetchone()


def importieren(con, pid=None, sprache="de"):
    """Den heutigen Wortlaut übernehmen: Grundregeln und Auftrags-Regelsätze (für alle), mit pid dazu die KR dieses Projekts.
    Legt nur an, was fehlt (Fassung 1, im Verlauf); Vorhandenes bleibt wie es ist. Fehlt nichts, wird nicht geschrieben (keine
    Schreibsperre). Rückgabe: Zahl neu angelegter Richtlinien."""
    eintraege = _grundregeln(sprache) + _auftrag_saetze() + (_kr(con, pid) if pid is not None else [])
    if not any(_fehlt(con, pid if e[0] == KR else None, e[1]) for e in eintraege):
        return 0
    neu, jetzt = 0, db.jetzt()
    with db.schreiben(con):
        for art, kennung, titel, text, quelle in eintraege:
            p = pid if art == KR else None
            if not _fehlt(con, p, kennung):                 # unter der Sperre noch einmal: ein anderer Prozess war schneller
                continue
            rid = db.einfuegen(con, "richtlinie", projekt_id=p, art=art, kennung=kennung, titel=titel, text=text, fassung=1,
                               quelle=quelle, stand_utc=jetzt)
            db.einfuegen(con, "richtlinie_fassung", richtlinie_id=rid, fassung=1, titel=titel, text=text, von=IMPORT_VON,
                         grund=quelle, stand_utc=jetzt)
            neu += 1
    return neu


def runde(con):
    """Lead 12.12. (P1909): die AMW übernimmt den Wortlaut selbst – je Projekt importieren(), nur Fehlendes; kam etwas dazu, ein
    Ereignis (plan_ereignis, art richtlinien_import, von AMW) mit der Zahl. Läuft in der Aufsicht des Dienstes; ohne Neues wird
    nichts geschrieben. Rückgabe: {projekt_id: neu angelegt} – nur Projekte mit Neuem.
    A2884 (#51041): am Ende je Projekt skill_regeln.zusammenstellen – die Regel-Skills ziehen nach einer Änderung einer Richtlinie
    oder des Stil-Themas in dieser Runde nach (geschrieben nur bei geänderter Quelle); ein Fehler eines Projekts wird als Ereignis
    gemeldet und hält die anderen nicht auf.
    A2885 (#51073): danach je Projekt agenten_dateien.runde – die Dateien der Agenten aus der Skill-Sammlung (geschrieben nur bei
    Änderung; ein Fehler eines Projekts wird als Ereignis gemeldet und hält die anderen nicht auf)."""
    from . import agenten_dateien, skill_regeln
    aus = {}
    projekte = [pid for (pid,) in con.execute("SELECT id FROM projekt ORDER BY id").fetchall()]
    for pid in projekte:
        n = importieren(con, pid)
        if n:
            with db.schreiben(con):
                db.einfuegen(con, "plan_ereignis", projekt_id=pid, zeit_utc=db.jetzt(), von="AMW", art=EREIGNIS,
                             text=f"{n} Richtlinien neu angelegt (Wortlaut von heute, Fassung 1)")
            aus[pid] = n
    for pid in projekte:
        skill_regeln.runde(con, pid)
        agenten_dateien.runde(con, pid)
    return aus


# --- Lesen ------------------------------------------------------------------------------------------------------------------

def _zeile(con, kennung, pid):
    """Die Richtlinie zur Kennung: erst die des Projekts, sonst die für alle."""
    return con.execute("SELECT * FROM richtlinie WHERE kennung = ? AND (projekt_id = ? OR projekt_id IS NULL)"
                       " ORDER BY projekt_id IS NULL LIMIT 1", (kennung, pid)).fetchone()


def lesen(con, kennung, pid=None, fassung=None):
    """Eine Richtlinie als dict (geltende Fassung; mit fassung=n genau diese) – None, wenn es sie (oder die Fassung) nicht gibt."""
    r = _zeile(con, kennung, pid)
    if not r:
        return None
    aus = dict(r)
    if fassung is not None and fassung != r["fassung"]:
        f = con.execute("SELECT * FROM richtlinie_fassung WHERE richtlinie_id = ? AND fassung = ?", (r["id"], fassung)).fetchone()
        if not f:
            return None
        aus.update(titel=f["titel"], text=f["text"], fassung=f["fassung"], stand_utc=f["stand_utc"])
    return aus


def _nr(kennung):
    m = re.search(r"\d+", kennung)
    return int(m.group()) if m else 0


def liste(con, pid=None, art=None):
    """Alle geltenden Richtlinien (dicts): die für alle, mit pid dazu die des Projekts; art grenzt ein. Sortiert nach Art, Buchstaben und Nummer (G1 … G23, W1 …)."""
    sql, par = "SELECT * FROM richtlinie WHERE (projekt_id IS NULL OR projekt_id = ?)", [pid]
    if art:
        sql += " AND art = ?"
        par.append(art)
    return sorted((dict(r) for r in con.execute(sql, par)), key=lambda r: (ARTEN.index(r["art"]), r["kennung"].rstrip("0123456789"),
                                                                    _nr(r["kennung"])))


def verlauf(con, kennung, pid=None):
    """Alle Fassungen einer Richtlinie, älteste zuerst (dicts mit fassung, titel, text, von, grund, stand_utc)."""
    r = _zeile(con, kennung, pid)
    if not r:
        return []
    return [dict(f) for f in con.execute("SELECT fassung, titel, text, von, grund, stand_utc FROM richtlinie_fassung"
                                         " WHERE richtlinie_id = ? ORDER BY fassung", (r["id"],))]


# --- Ändern -----------------------------------------------------------------------------------------------------------------

def aendern(con, kennung, text, von, grund=None, pid=None, titel=None):
    """Neuer Wortlaut → neue Fassung (die alte bleibt im Verlauf). Rückgabe: die neue Fassungsnummer.
    Leerer oder unveränderter Wortlaut → ValueError; unbekannte Kennung → LookupError."""
    text = (text or "").strip()
    if not text:
        raise ValueError(f"{kennung}: leerer Wortlaut")
    with db.schreiben(con):
        r = _zeile(con, kennung, pid)
        if not r:
            raise LookupError(f"Richtlinie {kennung} gibt es nicht")
        neuer_titel = r["titel"] if titel is None else titel
        if text == r["text"] and neuer_titel == r["titel"]:
            raise ValueError(f"{kennung}: Wortlaut unverändert – keine neue Fassung")
        n, jetzt = r["fassung"] + 1, db.jetzt()
        con.execute("UPDATE richtlinie SET text = ?, titel = ?, fassung = ?, stand_utc = ? WHERE id = ?",
                    (text, neuer_titel, n, jetzt, r["id"]))
        db.einfuegen(con, "richtlinie_fassung", richtlinie_id=r["id"], fassung=n, titel=neuer_titel, text=text, von=von,
                     grund=grund, stand_utc=jetzt)
    return n


# --- Kurzform für den Headless-Auftrag ----------------------------------------------------------------------------------------

def _titel(r):
    """Kurztitel wie im Pflichtkontext (skills.kurzregeln): erster Satz, gekürzt, im Wortlaut."""
    if r["titel"]:
        return r["titel"]
    t = re.split(r"(?<=[.!?])\s", (r["text"] or "").strip())[0].rstrip(".")
    return t[:46].rsplit(" ", 1)[0] + " …" if len(t) > 48 else t


def kurzform(con, pid):
    """Text für den Headless-Auftrag: die Auftrags-Regelsätze im Wortlaut (je eine Zeile „- …“), die KR des Projekts als Titel,
    die Wortlaut-Regeln (A2708: G9/G10) ganz. Leer, solange nichts importiert ist."""
    from . import kern
    saetze, kr = liste(con, art=AUFTRAG), liste(con, pid, art=KR)
    kr = [r for r in kr if r["projekt_id"] == pid]
    z = [f"- {r['text']}" for r in saetze]
    if kr:
        z.append("Regeln: " + " · ".join(
            f"{r['kennung']} {_titel(r)}" + (f" ({r['quelle'].split('/')[0]})" if r["quelle"] else "") for r in kr))
        z += [f"{r['kennung']} im Wortlaut: {r['text']}" for r in kr
              if (r["quelle"] or "").split("/")[0] in kern.WORTLAUT_REGELN]
    return "\n".join(z)
