"""A2673 (B3034, Marcel 08.12. 05:44; TH157 F12 GRUNDSATZ „Die AMW steuert“): „Darf/kann ich nicht“ ist keine Info, sondern eine Warnung.

Eine Nachricht der Art „abgelehnt“ (Schema 38) weckt den Absender immer. Meldet ein Agent eine Ablehnung als info oder antwort (MUSTER:
„darf ich nicht“, „geht von mir nicht“, „nur Lead/Mensch“ …), speichert kern.posten sie als „abgelehnt“. Danach (nachlauf):
- fragt die AMW den Ablehnenden mit einem Satz nach, was schiefgelaufen ist; seine Antwort steht im Protokoll (GRUND);
- löst sie den Fall selbst: nennt der Auftrag (oder die Ablehnung) einen Befehl, den nur der Mensch darf (rechte.auftrag_verboten), geht
  er als Frage mit Knopf an den Menschen; sonst gibt sie den Auftrag an den Lead – es sei denn, der Lead hat ihn selbst gegeben, dann
  entscheidet er (die Ablehnung weckt ihn ja).
Der Fall steht als Warnung im Leitstand (warnungen), bis alle Empfänger der Ablehnung und der Weitergabe sie erledigt haben bzw. die Frage
an den Menschen beantwortet ist. Umverteilen und Headless neu starten bei stehenden Paketen macht der Stillstand-Wächter (A2671/A2672)."""
import datetime
import json
import re

from . import db, kern, rechte

ART = "abgelehnt"
MERK = "ablehnung"                 # plan_ereignis: {"nachricht", "absender", "von", "auftrag", "weg", "weiter", "frage", "nachfrage"}
GRUND = "ablehnung_grund"          # plan_ereignis: Antwort des Ablehnenden auf die Nachfrage
MUSTER = re.compile(r"\bdarf ich nicht\b|\bdarf ich leider nicht\b|\bgeht von mir (?:aus )?nicht\b|\bdarf nur (?:der )?(?:lead|mensch)\b"
                    r"|\bnur (?:der )?(?:lead|mensch)\s*(?:/|oder|und)\s*(?:der )?(?:lead|mensch)\b", re.I)


FRAGE_NR = re.compile(r"\bF(\d+)\b")


def ist_ablehnung(von, art, kurz, text, con=None, pid=None, antwort_auf=None, bezug=None):
    """Eine info/antwort eines Agenten, die nach Ablehnung klingt (MUSTER) – wird als „abgelehnt“ gespeichert.
    A2973: keine Ablehnung ist (mit con/pid) 1. die Antwort auf eine Nachfrage der AMW zu einer Ablehnung (MERK „nachfrage“) und
    2. eine Erklärung, deren Fall schon beim Menschen liegt: eine offene Frage an den Menschen mit demselben Bezug (F<nr> oder die Aufgabe
    A<nr>) oder eine offene F<nr> an den Menschen im Text."""
    inhalt = f"{kurz or ''}\n{text or ''}"
    if not (art in ("info", "antwort") and not rechte.amw_oder_mensch(von) and MUSTER.search(inhalt)):
        return False
    if con is None or pid is None:
        return True
    if antwort_auf and _merk(con, pid, nachfrage=antwort_auf):
        return False
    return not _beim_menschen(con, pid, bezug, inhalt)


def _beim_menschen(con, pid, bezug, inhalt):
    """Gibt es schon eine offene Frage an den Menschen zum Bezug oder eine im Text genannte offene F<nr>?"""
    nummern = {int(m.group(1)) for m in FRAGE_NR.finditer(inhalt)}
    if bezug and bezug[0] == "F" and bezug[1:].isdigit():
        nummern.add(int(bezug[1:]))
    for nr in nummern:
        if con.execute("SELECT 1 FROM frage WHERE id = ? AND projekt_id = ? AND an = 'entwickler' AND status = 'offen'",
                       (nr, pid)).fetchone():
            return True
    if bezug and bezug[0] == "A" and bezug[1:].isdigit():
        return bool(con.execute("SELECT 1 FROM frage WHERE aufgabe_id = ? AND projekt_id = ? AND an = 'entwickler' AND status = 'offen'",
                                (int(bezug[1:]), pid)).fetchone())
    return False


def auftrag_zu(con, pid, von, namen, antwort_auf, bezug):
    """Der Auftrag, auf den eine Nachricht von `von` an `namen` antwortet: antwort_auf, wenn es ein Auftrag an `von` ist; sonst der jüngste
    Auftrag eines Empfängers an `von` mit demselben Bezug (höchstens kern.FADEN_TAGE alt), auf den `von` noch nicht geantwortet hat (F5527:
    die AMW erkennt die Antwort am Bezug). → Zeile (id, von, kurz, text) oder None."""
    if antwort_auf:
        r = con.execute("SELECT n.id, n.von, n.kurz, n.text FROM nachricht n JOIN empfang e ON e.nachricht_id = n.id AND e.agent = ?"
                        " WHERE n.id = ? AND n.art = 'auftrag'", (von, antwort_auf)).fetchone()
        return r
    if not bezug or not namen:
        return None
    grenze = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=kern.FADEN_TAGE)).strftime("%Y-%m-%dT%H:%M:%SZ")
    platz = ", ".join("?" for _ in namen)
    return con.execute(
        "SELECT n.id, n.von, n.kurz, n.text FROM nachricht n JOIN empfang e ON e.nachricht_id = n.id AND e.agent = ?"
        f" WHERE n.projekt_id = ? AND n.art = 'auftrag' AND n.bezug = ? AND n.von IN ({platz}) AND n.zeit_utc >= ?"
        " AND NOT EXISTS (SELECT 1 FROM nachricht a WHERE a.antwort_auf = n.id AND a.von = ?) ORDER BY n.id DESC LIMIT 1",
        (von, pid, bezug, *namen, grenze, von)).fetchone()


def _merk(con, pid, **wo):
    for e in con.execute("SELECT id, text FROM plan_ereignis WHERE projekt_id = ? AND art = ? ORDER BY id DESC", (pid, MERK)):
        try:
            d = json.loads(e["text"] or "{}")
        except ValueError:
            continue
        if all(d.get(k) == v for k, v in wo.items()):
            return d
    return None


def nachlauf(con, pid, nid, von, namen, auftrag):
    """Nach dem Speichern einer Ablehnung (außerhalb einer Transaktion): Nachfrage an den Ablehnenden, Fall weitergeben, merken."""
    n = con.execute("SELECT kurz, text FROM nachricht WHERE id = ?", (nid,)).fetchone()
    absender = auftrag["von"] if auftrag else (namen[0] if namen else None)
    worum = f"„{(auftrag['kurz'] if auftrag else n['kurz'])[:80]}“"
    inhalt = "\n".join(x or "" for x in ((auftrag["kurz"], auftrag["text"]) if auftrag else ()) + (n["kurz"], n["text"]))
    verboten = rechte.auftrag_verboten(con, pid, von, inhalt)
    lead = kern.lead(con, pid)
    d = {"nachricht": nid, "absender": absender, "von": von, "auftrag": auftrag["id"] if auftrag else None,
         "weg": "absender", "weiter": None, "frage": None, "nachfrage": None}
    with db.schreiben(con):
        if not rechte.amw_oder_mensch(von):
            d["nachfrage"], _ = kern._posten(
                con, pid, "AMW", von, "frage", f"Abgelehnt (#{nid}): was ist schiefgelaufen? Ein Satz",
                f"Du hast {worum} abgelehnt. Was ist schiefgelaufen – in einem Satz: amw posten --an {absender or 'lead'} --art antwort"
                f" --antwort-auf <diese Nummer> --kurz „…“. Den Fall gibt die AMW selbst weiter.")
        if not (verboten and verboten[0][2]) and lead and lead not in (von, absender):
            d["weg"] = f"lead:{lead}"
            d["weiter"], _ = kern._posten(
                con, pid, "AMW", lead, "auftrag", f"Abgelehnt von {von}: {worum} – bitte du (erledigen oder verwerfen)"[:300],
                (f"{von} hat den Auftrag von {absender} abgelehnt (#{nid}): {n['kurz']}" + (f"\n\nAuftrag: {auftrag['kurz']}\n{auftrag['text'] or ''}"
                                                                                           if auftrag else "")).strip(), antwort_auf=nid)
    if verboten and verboten[0][2]:                                     # nur der Mensch darf es: Frage mit Knopf
        from . import menschfrage
        d["weg"] = "mensch"
        d["frage"] = menschfrage.stellen(
            con, pid, menschfrage.ABLEHNUNG, f"{von} darf „{verboten[0][0]}“ nicht – nur du: {worum}"[:200],
            [("A", "Mache ich selbst – Fall erledigt"), ("B", "Verwerfen – nicht nötig")], "A",
            f"{absender or '?'} hat {von} beauftragt, {von} hat abgelehnt (#{nid}). „{verboten[0][0]}“ darf nur der Mensch.",
            daten={"nachricht": nid, "absender": absender}, worum=f"#{nid}")
    with db.schreiben(con):
        db.einfuegen(con, "plan_ereignis", projekt_id=pid, zeit_utc=db.jetzt(), von="AMW", art=MERK, text=json.dumps(d, ensure_ascii=False))
    return d


def grund_merken(con, pid, von, antwort_auf, kurz, text):
    """Antwortet der Ablehnende auf die Nachfrage, steht sein Satz im Protokoll (GRUND). In der Transaktion von kern.posten."""
    if not antwort_auf:
        return
    d = _merk(con, pid, nachfrage=antwort_auf)
    if d and d.get("von") == von:
        db.einfuegen(con, "plan_ereignis", projekt_id=pid, zeit_utc=db.jetzt(), von=von, art=GRUND,
                     text=json.dumps({"nachricht": d["nachricht"], "grund": (kurz + ("\n" + text if text else "")).strip()}, ensure_ascii=False))


def _offen(con, nid):
    return bool(nid) and bool(con.execute("SELECT 1 FROM empfang WHERE nachricht_id = ? AND status != 'erledigt'", (nid,)).fetchone())


def offene(con, pid):
    """Fälle, die noch nicht gelöst sind: [{"nachricht", "von", "absender", "weg", "kurz"}] – für die Warnung im Leitstand."""
    aus = []
    for (t,) in con.execute("SELECT text FROM plan_ereignis WHERE projekt_id = ? AND art = ? ORDER BY id", (pid, MERK)).fetchall():
        try:
            d = json.loads(t or "{}")
        except ValueError:
            continue
        f = con.execute("SELECT status FROM frage WHERE id = ?", (d["frage"],)).fetchone() if d.get("frage") else None
        if _offen(con, d.get("nachricht")) or _offen(con, d.get("weiter")) or (f and f["status"] == "offen"):
            n = con.execute("SELECT kurz FROM nachricht WHERE id = ?", (d["nachricht"],)).fetchone()
            aus.append({**d, "kurz": n["kurz"] if n else ""})
    return aus
