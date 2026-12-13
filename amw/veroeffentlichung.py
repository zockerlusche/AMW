"""Releases in drei Ebenen (A1928, TH158).

(1) Lokal live: `amw release ausliefern` – Sicherung, main per Fast-Forward, lokaler Tag, Dienst neu, Versionszeile, Aufgaben
fertig, Web-Abzug (AMW online). (3) Veröffentlichung – Push von main und den Tags, ein GitHub-Release – löst die AMW selbst aus,
wenn ein Meilenstein fertig ist und der Mensch ihn abgenommen hat (`amw bogen abnehmen N` bzw. „Abnehmen“ unter „Für dich“):
einmal, gebündelt über alle Versionen seit der letzten Veröffentlichung, die CHANGELOG-Abschnitte zusammen in einem Release.

Projekt-Einstellung veroeffentlichen = meilenstein (Vorgabe) | sofort (wie früher: Push und Release bei jeder Auslieferung).

A2679 (Marcel 08.12. 06:46, TH158 F6 Ebene 3): Das Abschluss-Ja des Menschen im Projektweg ist die Freigabe (KR15) – es gibt keinen
zweiten Knopf „Abnehmen“ mehr. nach_abschluss_ja() schreibt mit dem Ja die Abnahme (bogen_abgenommen, quelle abschluss_ja); die Runde
des Dienstes (runde) veröffentlicht danach einmal – auch für Meilensteine, die der Mensch vor A2679 per Abschluss-Ja abgenommen hat
(seit der letzten Veröffentlichung fertig, Ereignis meilenstein_frei abschluss vom Menschen). Ohne Remote origin wird nichts
veröffentlicht (nur Protokoll: veroeffentlichung_ohne_ziel); ein Fehler bei Push oder Release steht als Warnung im Leitstand
(veroeffentlichung_fehler, bis eine Veröffentlichung gelingt). Bei „sofort“ ändert das Abschluss-Ja nichts.
Ohne Schemaänderung: Ereignisse lokal_live {version, sha}, bogen_abgenommen (bogen_id), veroeffentlicht {version, versionen,
bogen}. Welche Versionen noch nicht veröffentlicht sind, sagt git selbst: lokale Tags v…, die es bei origin noch nicht gibt.
"""
import json
import os
import re
import subprocess
import tempfile

from . import db, kern

LOKAL, ABNAHME, FERTIG = "lokal_live", "bogen_abgenommen", "veroeffentlicht"
OHNE_ZIEL, FEHLER = "veroeffentlichung_ohne_ziel", "veroeffentlichung_fehler"     # A2679
QUELLE_JA = "abschluss_ja"                                                         # A2679: Abnahme durch das Abschluss-Ja


def modus(con, pid):
    return kern.projekt_wahl(con, pid, "veroeffentlichen")


def _laufen(befehl, ordner):
    from . import sicherung
    r = subprocess.run(befehl, cwd=ordner, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300,
                       env=sicherung.umgebung(), stdin=subprocess.DEVNULL,                       # A2976: nie ein Anmeldefenster
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    return r.returncode, (r.stdout + r.stderr).strip()


def offen(repo, lauf=None):
    """Lokale Versions-Tags (v1.2.3), die es bei origin noch nicht gibt – aufsteigend. None, wenn origin nicht erreichbar ist."""
    lauf = lauf or _laufen
    rc, fern = lauf(["git", "ls-remote", "--tags", "origin"], repo)
    if rc != 0:
        return None
    dort = {z.split("refs/tags/", 1)[1].removesuffix("^{}") for z in fern.splitlines() if "refs/tags/" in z}
    rc, hier = lauf(["git", "tag", "-l", "v*"], repo)
    tags = [t.strip() for t in hier.splitlines() if t.strip() and t.strip() not in dort and kern.version_teile(t.strip()[1:])]
    return sorted(tags, key=lambda t: kern.version_teile(t[1:]))


def notizen(repo, versionen, lauf=None, changelog="CHANGELOG.md"):
    """Titel und Text eines GitHub-Release für mehrere Versionen: die CHANGELOG-Abschnitte (Stand main), neueste zuerst.
    A1933: CHANGELOG des Projekts (changelog_datei), Abschnitte auch als „## [X.Y.Z] - Datum“ (Keep a Changelog)."""
    lauf = lauf or _laufen
    rc, log = lauf(["git", "show", f"main:{changelog}"], repo)
    teile = []
    for v in sorted(versionen, key=kern.version_teile, reverse=True):
        m = re.search(rf"^## \[?{re.escape(v)}\]?(?![\d.]).*?(?=^## |\Z)", log if rc == 0 else "", re.M | re.S)
        teile.append(m.group(0).strip() if m else f"## {v}")
    neu = max(versionen, key=kern.version_teile)
    kopf = (f"Veröffentlicht nach der Abnahme des Meilensteins – enthält {', '.join(sorted(versionen, key=kern.version_teile))}."
            if len(versionen) > 1 else "")
    return neu, ((kopf + "\n\n") if kopf else "") + "\n\n".join(teile) + "\n"


def veroeffentlichen(con, pid, von, bogen_id=None, lauf=None, repo=None):
    """Push von main und allen offenen Tags, ein GitHub-Release für die neueste Version mit allen Abschnitten. Ergebnis an Lead
    und Mensch. Rückgabe: Text. Ein Fehler wird gemeldet (kern.AmwFehler)."""
    lauf = lauf or _laufen
    repo = repo or kern.projekt_ordner(con, pid)
    if not repo:
        raise kern.AmwFehler("Das Projekt hat keinen Ordner (amw projekt ordner …)")

    def melden(kurz, text):
        lead = kern.lead(con, pid)
        with db.schreiben(con):
            for wer in dict.fromkeys(x for x in (lead, kern.ENTWICKLER) if x):       # A2108: der Mensch soll es nur wissen
                kern._posten(con, pid, "AMW", wer, "info" if wer == kern.ENTWICKLER else "meldung", kurz[:200], text)

    tags = offen(repo, lauf)
    if tags is None:
        melden("Veröffentlichung ging nicht – GitHub nicht erreichbar", "git ls-remote origin schlug fehl; die Abnahme bleibt"
               " vermerkt, `amw bogen abnehmen` noch einmal stößt die Veröffentlichung erneut an.")
        raise kern.AmwFehler("origin nicht erreichbar – nichts veröffentlicht")
    rc, aus = lauf(["git", "push", "-q", "origin", "main", *tags], repo)
    if rc != 0:
        from . import sicherung
        if sicherung.ANMELDUNG.search(aus):                                                   # A2976: sauber scheitern, nie warten
            melden("Veröffentlichung ging nicht – Anmeldung fehlt", f"{sicherung.ANMELDUNG_FEHLT}\ngit push: {aus[-300:]}")
            raise kern.AmwFehler(f"Push: {sicherung.ANMELDUNG_FEHLT}")
        melden("Veröffentlichung ging nicht – Push abgewiesen", f"git push: {aus[-300:]}")
        raise kern.AmwFehler(f"Push: {aus[-300:]}")
    if not tags:
        text = "main ist veröffentlicht; keine neue Version seit der letzten Veröffentlichung – kein GitHub-Release"
    else:
        versionen = [t[1:] for t in tags]
        e = json.loads((con.execute("SELECT einstellungen FROM projekt WHERE id = ?", (pid,)).fetchone() or ["{}"])[0] or "{}")
        neu, inhalt = notizen(repo, versionen, lauf, e.get("changelog_datei") or "CHANGELOG.md")
        with tempfile.NamedTemporaryFile("w", suffix=".md", delete=False, encoding="utf-8", newline="") as f:
            f.write(inhalt)
            datei = f.name
        try:
            rc, aus = lauf(["gh", "release", "create", f"v{neu}", "--title", neu, "--notes-file", datei, "--latest"], repo)
        finally:
            os.remove(datei)
        if rc != 0:
            melden(f"Veröffentlichung {neu}: Push gelungen, GitHub-Release nicht", f"gh release: {aus[-300:]} – von Hand nachholen:"
                   f" gh release create v{neu} --title {neu} --notes-file <CHANGELOG-Abschnitte>")
            raise kern.AmwFehler(f"GitHub-Release: {aus[-300:]}")
        with db.schreiben(con):
            db.einfuegen(con, "plan_ereignis", projekt_id=pid, zeit_utc=db.jetzt(), von=von, art=FERTIG, bogen_id=bogen_id,
                         text=json.dumps({"version": neu, "versionen": versionen, "bogen": bogen_id}, ensure_ascii=False))
        text = (f"Veröffentlicht: {neu}" + (f" (mit {', '.join(versionen[:-1])})" if len(versionen) > 1 else "")
                + " – main und Tags gepusht, ein GitHub-Release mit allen Abschnitten")
    from . import meilensteine
    melden(text + (f" ({meilensteine.name(con, bogen_id)} abgenommen)" if bogen_id else ""), text + ".")
    return text


def abgenommen(con, pid, bid):
    return con.execute("SELECT * FROM plan_ereignis WHERE projekt_id = ? AND art = ? AND bogen_id = ? ORDER BY id DESC LIMIT 1",
                       (pid, ABNAHME, bid)).fetchone()


def abnehmen(con, pid, von, bid, lauf=None, repo=None):
    """`amw bogen abnehmen N` / „Abnehmen“ unter „Für dich“: nur der Mensch, nur ein fertiger Meilenstein. Danach veröffentlicht
    die AMW einmal. Schon abgenommen: die Veröffentlichung wird erneut angestoßen (falls sie fehlgeschlagen war). Rückgabe: Text."""
    if von != kern.ENTWICKLER:
        raise kern.AmwFehler("Einen Meilenstein nimmt nur der Mensch ab")
    b = con.execute("SELECT * FROM bogen WHERE id = ? AND projekt_id = ?", (bid, pid)).fetchone()
    if not b:
        from . import meilensteine
        raise kern.AmwFehler(meilensteine.unbekannt(bid))
    if b["status"] != "fertig":
        raise kern.AmwFehler(f"M{b['nr']} ist {b['status']} – abnehmen lässt sich nur ein fertiger Meilenstein")
    if not abgenommen(con, pid, bid):
        with db.schreiben(con):
            db.einfuegen(con, "plan_ereignis", projekt_id=pid, zeit_utc=db.jetzt(), von=von, art=ABNAHME, bogen_id=bid,
                         text=f"M{b['nr']} abgenommen")
    return f"M{b['nr']} abgenommen. " + veroeffentlichen(con, pid, von, bid, lauf, repo)


def nach_abschluss_ja(con, pid, von, bid):
    """A2679: Das Abschluss-Ja des Menschen ist die Abnahme zur Veröffentlichung – schreibt bogen_abgenommen (quelle abschluss_ja),
    veröffentlicht wird in der nächsten Runde des Dienstes (runde). Nur der Mensch, nur bei veroeffentlichen = meilenstein, nur ein
    fertiger Meilenstein, nur einmal. Eigene Transaktion. Rückgabe: True, wenn die Abnahme neu geschrieben wurde."""
    if von != kern.ENTWICKLER or modus(con, pid) != "meilenstein" or abgenommen(con, pid, bid):
        return False
    b = con.execute("SELECT nr, status FROM bogen WHERE id = ? AND projekt_id = ?", (bid, pid)).fetchone()
    if not b or b["status"] != "fertig":
        return False
    with db.schreiben(con):
        db.einfuegen(con, "plan_ereignis", projekt_id=pid, zeit_utc=db.jetzt(), von=von, art=ABNAHME, bogen_id=bid,
                     text=json.dumps({"text": f"M{b['nr']} abgenommen", "quelle": QUELLE_JA}, ensure_ascii=False))
    return True


def _abschluss_ja_mensch(con, pid, bid):
    """Gab der Mensch das Abschluss-Ja zu diesem Meilenstein (jüngstes meilenstein_frei mit art abschluss, an, vom Menschen)?"""
    r = con.execute("SELECT von, text FROM plan_ereignis WHERE projekt_id = ? AND art = 'meilenstein_frei' AND bogen_id = ?"
                    " AND text LIKE '%\"abschluss\"%' ORDER BY id DESC LIMIT 1", (pid, bid)).fetchone()
    if not r:
        return False
    try:
        d = json.loads(r["text"] or "{}")
    except ValueError:
        return False
    return d.get("art") == "abschluss" and bool(d.get("an")) and r["von"] == kern.ENTWICKLER


def _offen_ja(con, pid):
    """Abnahmen aus dem Abschluss-Ja (quelle abschluss_ja), nach denen noch kein Versuch steht – [(bogen_id, zeit)]."""
    aus = []
    for r in con.execute("SELECT id, bogen_id, zeit_utc, text FROM plan_ereignis WHERE projekt_id = ? AND art = ? ORDER BY id", (pid, ABNAHME)):
        try:
            d = json.loads(r["text"] or "{}") if (r["text"] or "").startswith("{") else {}
        except ValueError:
            d = {}
        if d.get("quelle") != QUELLE_JA:
            continue
        if con.execute("SELECT 1 FROM plan_ereignis WHERE projekt_id = ? AND art IN (?, ?, ?) AND id > ? AND (bogen_id = ? OR art = ?)",
                       (pid, FERTIG, OHNE_ZIEL, FEHLER, r["id"], r["bogen_id"], FERTIG)).fetchone():
            continue
        aus.append((r["bogen_id"], r["zeit_utc"]))
    return aus


def runde(con, pid, lauf=None, repo=None):
    """A2679, je Runde des Dienstes: (1) fertige Meilensteine seit der letzten Veröffentlichung mit Abschluss-Ja des Menschen, aber
    ohne Abnahme (vor A2679 abgenommen, z. B. M16/M23 am 08.12.) → Abnahme schreiben; (2) jede Abnahme aus dem Abschluss-Ja ohne
    Versuch danach → einmal veröffentlichen (alle zusammen, ein Push, ein Release). Rückgabe: Sätze für das Protokoll."""
    if modus(con, pid) != "meilenstein":
        return []
    for b in zur_abnahme(con, pid):
        if _abschluss_ja_mensch(con, pid, b["id"]):
            nach_abschluss_ja(con, pid, kern.ENTWICKLER, b["id"])
    offen = _offen_ja(con, pid)
    if not offen:
        return []
    lauf = lauf or _laufen
    repo = repo or kern.projekt_ordner(con, pid)
    bogen = [bid for bid, _ in offen]
    if not repo or lauf(["git", "remote", "get-url", "origin"], repo)[0] != 0:
        with db.schreiben(con):
            for bid in bogen:
                db.einfuegen(con, "plan_ereignis", projekt_id=pid, zeit_utc=db.jetzt(), von="AMW", art=OHNE_ZIEL, bogen_id=bid,
                             text="kein Remote origin – nichts veröffentlicht")
        return [f"Veröffentlichung M{_nr(con, b)}: kein Remote origin – nichts veröffentlicht" for b in bogen]
    try:
        text = veroeffentlichen(con, pid, "AMW", bogen[-1], lauf, repo)
    except kern.AmwFehler as e:
        with db.schreiben(con):
            for bid in bogen:
                db.einfuegen(con, "plan_ereignis", projekt_id=pid, zeit_utc=db.jetzt(), von="AMW", art=FEHLER, bogen_id=bid, text=str(e)[:300])
        return [f"Veröffentlichung ging nicht: {e}"]
    with db.schreiben(con):                              # auch ohne neue Version (kein Release): erledigt für diese Abnahmen
        for bid in bogen:
            if not con.execute("SELECT 1 FROM plan_ereignis WHERE projekt_id = ? AND art = ? AND bogen_id = ? AND id > ?",
                               (pid, FERTIG, bid, _abnahme_id(con, pid, bid))).fetchone():
                db.einfuegen(con, "plan_ereignis", projekt_id=pid, zeit_utc=db.jetzt(), von="AMW", art=FERTIG, bogen_id=bid,
                             text=json.dumps({"version": None, "bogen": bid, "mit": bogen[-1]}, ensure_ascii=False))
    return [text]


def _nr(con, bid):
    r = con.execute("SELECT nr FROM bogen WHERE id = ?", (bid,)).fetchone()
    return r[0] if r else bid


def _abnahme_id(con, pid, bid):
    r = con.execute("SELECT max(id) FROM plan_ereignis WHERE projekt_id = ? AND art = ? AND bogen_id = ?", (pid, ABNAHME, bid)).fetchone()
    return (r[0] if r else None) or 0


def stand(con, pid, bid):
    """A2679, für den Projektweg: {"version"} nach der Veröffentlichung, {"fehler"} nach einem Fehler (bis eine gelingt),
    {"ohne_ziel": True} ohne Remote origin, {"wartet": True} abgenommen und noch nicht versucht – None ohne Abnahme."""
    if not abgenommen(con, pid, bid):
        return None
    r = con.execute("SELECT art, text FROM plan_ereignis WHERE projekt_id = ? AND art IN (?, ?, ?) AND (bogen_id = ? OR art = ?)"
                    " AND id > ? ORDER BY id DESC LIMIT 1", (pid, FERTIG, OHNE_ZIEL, FEHLER, bid, FERTIG, _abnahme_id(con, pid, bid))).fetchone()
    if not r:
        return {"wartet": True}
    if r["art"] == FEHLER:
        return {"fehler": r["text"]}
    if r["art"] == OHNE_ZIEL:
        return {"ohne_ziel": True}
    try:
        d = json.loads(r["text"] or "{}")
    except ValueError:
        d = {}
    v = d.get("version")
    if not v:                                            # ohne neue Version: die zuletzt veröffentlichte nennen
        for (t,) in con.execute("SELECT text FROM plan_ereignis WHERE projekt_id = ? AND art = ? ORDER BY id DESC", (pid, FERTIG)):
            try:
                v = json.loads(t or "{}").get("version")
            except ValueError:
                v = None
            if v:
                break
    return {"version": v}


def warnung(con, pid):
    """A2679: der Grund, wenn die jüngste Veröffentlichung scheiterte (bis eine gelingt) – sonst None. Für die Warnungen im Leitstand."""
    r = con.execute("SELECT art, text, bogen_id FROM plan_ereignis WHERE projekt_id = ? AND art IN (?, ?) ORDER BY id DESC LIMIT 1",
                    (pid, FERTIG, FEHLER)).fetchone()
    return {"grund": r["text"], "bogen": r["bogen_id"]} if r and r["art"] == FEHLER else None


def zur_abnahme(con, pid):
    """Für „Für dich“: fertige Meilensteine ohne Abnahme, die seit der letzten Veröffentlichung fertig wurden – nur mit
    veroeffentlichen = meilenstein und wenn seit der letzten Veröffentlichung etwas lokal live ging. Alte Meilensteine von vor
    A1928 stehen so nicht da."""
    if modus(con, pid) != "meilenstein":
        return []
    letzte = con.execute("SELECT max(zeit_utc) FROM plan_ereignis WHERE projekt_id = ? AND art = ?", (pid, FERTIG)).fetchone()[0]
    erste_lokal = con.execute("SELECT min(zeit_utc) FROM plan_ereignis WHERE projekt_id = ? AND art = ? AND zeit_utc > ?",
                              (pid, LOKAL, letzte or "")).fetchone()[0]
    if not erste_lokal:
        return []
    seit = letzte or erste_lokal
    return [dict(r) for r in con.execute(
        "SELECT b.id, b.nr, b.titel, b.fertig_utc FROM bogen b WHERE b.projekt_id = ? AND b.status = 'fertig' AND b.fertig_utc >= ?"
        " AND NOT EXISTS (SELECT 1 FROM plan_ereignis e WHERE e.projekt_id = b.projekt_id AND e.art = ? AND e.bogen_id = b.id)"
        " ORDER BY b.fertig_utc", (pid, seit, ABNAHME))]
