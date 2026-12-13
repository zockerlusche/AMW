"""Wartegründe als Verweis und Wecken (→ doc/automatismen.md).

Eine Aufgabe, die wartet oder blockiert ist, nennt, worauf: F12, A120, L7, CC2, Entwickler oder Monitor:<was>. Jeder
Grund ist eine Zeile in `wartegrund`. Wird ein Grund erledigt (Frage beantwortet, Aufgabe fertig, Lauf zu Ende, Agent
meldet sich zur Aufgabe, der Entwickler antwortet), weckt die AMW den Besitzer der Aufgabe, Kopie an den Lead.
Die Leerlauf-Prüfung im Dienst weckt Agenten, die frei sind, obwohl eine ihrer Aufgaben auf nichts mehr wartet.
Alle Funktionen außer `setzen`/`leerlauf` laufen innerhalb eines offenen Schreibvorgangs des Aufrufers.

Feste Art (A2053, TH155): jeder Grund hat eine Sorte – wartet_pruefung · wartet_stapel · wartet_lauf · wartet_antwort ·
wartet_paket. Ohne Schemaänderung (Lead F5388): Prüfung und Stapel stehen als maschinenlesbares Stichwort im Bezug
(Art „monitor“, Bezug „pruefung:P604“ / „stapel:stapel41“; mit --art auch „pruefung:CCamwTL“); L… ist wartet_lauf, A… wartet_paket,
alles andere wartet_antwort (sicher: hält fest). Nur stichwort()/sorte() kennen diese Speicherung – eine spätere Migration
tauscht nur sie. Prüfung, Stapel und Lauf geben den Agenten frei (die AMW verteilt weiter, verteilen.freie_agenten); Antwort
und Paket erst nach HALTEN_MIN.
"""
import json
import re
import time

from . import db, kern

LEERLAUF_MIN = 10         # so lange frei, dann Weckruf, wenn Arbeit da ist (L3; A2316: 10 statt 30)
LEER_MIN = 10             # A1884: so lange frei OHNE Arbeit, dann ein Weckruf an den Lead (Projekt: leerlauf_lead_min)
LEER_FREI_ZEIGEN = 8      # so viele freie Aufgaben der aktiven Meilensteine nennt dieser Weckruf
ENTWICKLER_ZEILE_H = 6    # wartet alles auf den Entwickler: höchstens so oft eine Zeile an den Lead
ARBEIT_ZEIGEN = 3         # so viele freie Aufgaben nennt der Weckruf
LEERLAUF_AGENT = "leerlauf_agent"         # A2990: plan_ereignis „<Agent>:<Liste>“ – für dieselbe Liste weckt die AMW nur einmal
LEERLAUF_ENDSTAND = "leerlauf_endstand"   # A2990: plan_ereignis „<Agent>:<Nachricht>“ – Endstand mit Arbeit einmal an den Lead
ENDSTAND = re.compile(r"\s*(endstand|fertig)\b", re.I)   # A2990: so beginnt die Schlussmeldung eines Agenten

ERLEDIGT_TEXT = {"frage": "beantwortet", "aufgabe": "abgeschlossen", "lauf": "zu Ende"}
SORTEN = ("wartet_pruefung", "wartet_stapel", "wartet_lauf", "wartet_antwort", "wartet_paket")
FREIGEBEND = ("wartet_pruefung", "wartet_stapel", "wartet_lauf")   # der Agent ist frei für anderes, sofort
HALTEN_MIN = 10           # wartet_antwort/wartet_paket halten den Agenten so lange fest, dann ist er frei für anderes
STICHWORT = ("pruefung", "stapel", "lauf", "antwort", "paket")


def stichwort(sorte, ref):
    """(art, bezug) für eine Sorte mit Verweis – die einzige Stelle, die die Speicherung als Stichwort kennt."""
    kurz = sorte.removeprefix("wartet_")
    return "monitor", f"{kurz}:{ref}"


def sorte(art, bezug, text=None):
    """Sorte eines Grundes aus (art, bezug); ohne Grund aus dem Freitext (grob, unbekannt = wartet_antwort)."""
    if art is None:
        return _sorte_text(text)
    m = re.match(r"(pruefung|stapel|lauf|antwort|paket):", bezug or "")
    if art == "monitor" and m:
        return "wartet_" + m.group(1)
    return {"lauf": "wartet_lauf", "aufgabe": "wartet_paket"}.get(art, "wartet_antwort")


def _sorte_text(text):
    t = (text or "").lower()
    if re.search(r"prüf|pruef|\bp\d+", t):
        return "wartet_pruefung"
    if re.search(r"stapel|release|auslieferung|kette", t):
        return "wartet_stapel"
    if re.search(r"\bl\d+|gesamtlauf", t):
        return "wartet_lauf"
    return "wartet_antwort"


def _sek(utc):
    return db.utc_sek(utc)


def bezug_lesen(con, pid, teil, art=None):
    """„F12“ → ("frage", "F12"); ebenso A…, L…, Agent-Kennung, Entwickler (oder sein eingestellter Name), Monitor[:was];
    A2053: P604 / pruefung:P604 → Prüfung, stapel:<zweig> → Stapel. art (--art: pruefung|stapel|lauf|antwort|paket) setzt die
    Sorte, wenn der Verweis sie nicht schon hat (z. B. --auf CCamwTL --art pruefung)."""
    t = teil.strip()
    m = re.fullmatch(r"(?i)(pruefung|stapel|lauf|antwort|paket)\s*:\s*(.+)", t)
    if m and not art:
        return bezug_lesen(con, pid, m.group(2), m.group(1).lower())
    if art:
        art = art.lower().removeprefix("wartet_")
        if art not in STICHWORT:
            raise kern.AmwFehler(f"Art „{art}“ – erlaubt: {', '.join(STICHWORT)}")
    m = re.fullmatch(r"[Pp]\s*(\d+)", t)
    if m:
        if not con.execute("SELECT 1 FROM pruefung WHERE id = ? AND projekt_id = ?", (int(m.group(1)), pid)).fetchone():
            raise kern.AmwFehler(f"P{m.group(1)} gibt es nicht")
        return stichwort("wartet_" + (art or "pruefung"), f"P{m.group(1)}")
    if art == "stapel":
        if not re.fullmatch(r"[\w./-]{1,80}", t):
            raise kern.AmwFehler(f"stapel:<zweig> – „{t}“ ist kein Zweig")
        return stichwort("wartet_stapel", t)
    a, b = _bezug_alt(con, pid, t)
    if art and sorte(a, b) != "wartet_" + art:
        return stichwort("wartet_" + art, b)
    return a, b


def _bezug_alt(con, pid, t):
    m = re.fullmatch(r"([FfAaLl])\s*(\d+)", t)
    if m:
        art, tabelle = {"f": ("frage", "frage"), "a": ("aufgabe", "aufgabe"), "l": ("lauf", "lauf")}[m.group(1).lower()]
        if not con.execute(f"SELECT 1 FROM {tabelle} WHERE id = ? AND projekt_id = ?", (int(m.group(2)), pid)).fetchone():
            raise kern.AmwFehler(f"{m.group(1).upper()}{m.group(2)} gibt es nicht")
        return art, f"{m.group(1).upper()}{m.group(2)}"
    if t.lower() in (kern.ENTWICKLER.lower(), kern.entwickler_name(con, pid).lower()):
        return "entwickler", kern.ENTWICKLER
    m = re.fullmatch(r"(?i)monitor(?:\s*:\s*(.+))?", t)
    if m:
        return "monitor", "Monitor" + (f": {m.group(1).strip()}" if m.group(1) else "")
    try:
        return "agent", kern.agent_zeile(con, pid, t)["kennung"]
    except kern.AmwFehler:
        raise kern.AmwFehler(f"„{t}“ ist kein Wartegrund – erlaubt: F<nr>, A<nr>, L<nr>, P<nr>, stapel:<zweig>, Name eines Agenten,"
                             " Entwickler, Monitor:<was>")


def teile(text):
    return [t for t in re.split(r"[,;]", text or "") if t.strip()]


def offene(con, aid):
    k = _offene_alle(con)
    if k is not None:
        return list(k.get(aid, ()))
    return con.execute("SELECT * FROM wartegrund WHERE aufgabe_id = ? AND erledigt_utc IS NULL ORDER BY id", (aid,)).fetchall()


def _offene_alle(con):
    """A2006: alle offenen Gründe {Aufgabe: [Zeilen]} – in einer Anfrage oder Runde (einmal.merken) nur einmal gelesen statt je Aufgabe
    (Reihenfolge, Arbeitsliste). None außerhalb davon und in einer Schreib-Transaktion: dann einzeln wie bisher; jede Änderung macht den
    Merker leer, Geschriebenes ist sofort sichtbar (Muster A2145)."""
    if getattr(con, "merker", None) is None or (con.in_transaction and not getattr(con, "schnappschuss", False)):
        return None
    from . import einmal

    def lesen():
        k = {}
        for r in con.execute("SELECT * FROM wartegrund WHERE erledigt_utc IS NULL ORDER BY id"):
            k.setdefault(r["aufgabe_id"], []).append(r)
        return k
    return einmal.einmal(con, ("wartegrund_offen",), lesen)


# --- Besitzer und Frist (A2277, TH178) -------------------------------------------------------------
# Wer einen Grund lösen muss, ergibt sich aus dem Verweis selbst (B2793: ableiten statt abfragen). Rolle → Frist in Minuten
# (Vorgaben aus TH178: Bauer/Agent 60 min, Prüfer und Lead 4 h; der Mensch 24 h wie der zweite Push; ein Paket oder das Bündel
# braucht Bauzeit – 24 h). Ein Lauf zählt erst ab seinem Ende (in der Schlange und beim Rechnen ist nichts zu tun).
FRIST_MIN = {"agent": 60, "monitor": 60, "lauf": 60, "pruefung": 240, "lead": 240, "entwickler": 24 * 60, "paket": 24 * 60,
             "stapel": 24 * 60, "delta": 24 * 60}
FRIST_ART = "wartegrund_frist"   # plan_ereignis: Frist eines Grundes abgelaufen und gemeldet (Text: Grund-Nummer) – einmal je Grund
AMW = "AMW"
GUELTIG = ("F<nr> (Frage), A<nr> (Paket), L<nr> (Lauf), P<nr> (Prüfung), stapel:<zweig>, Name eines Agenten,"
           " Monitor:<was> (du beobachtest selbst) – auf den Menschen nur über eine Frage F<nr> (A2725)")


def besitzer(con, pid, art, bezug, aid=None):
    """(Kennung, Rolle) dessen, der den Grund lösen muss – oder (None, None), wenn er sich nicht bestimmen lässt. Rolle ist ein
    Schlüssel von FRIST_MIN. aid: die wartende Aufgabe (Monitor:<was> gehört ihrem Bearbeiter, ohne Bearbeiter dem Lead)."""
    lead = kern.lead(con, pid) or kern.ENTWICKLER        # ohne Lead plant der Mensch selbst
    if art == "frage":
        r = con.execute("SELECT an FROM frage WHERE id = ? AND projekt_id = ?", (int(bezug[1:]), pid)).fetchone()
        an = (r["an"] if r else "") or ""
        if an == "entwickler":
            return kern.ENTWICKLER, "entwickler"
        if an == "tl":
            return lead, "lead"
        return (an, "agent") if an else (None, None)
    if art == "aufgabe":
        r = con.execute("SELECT agent FROM aufgabe WHERE id = ? AND projekt_id = ?", (int(bezug[1:]), pid)).fetchone()
        return (r["agent"] if r else None) or lead, "paket"
    if art == "lauf":
        r = con.execute("SELECT agent FROM lauf WHERE id = ? AND projekt_id = ?", (int(bezug[1:]), pid)).fetchone()
        return (r["agent"], "lauf") if r and r["agent"] else (None, None)
    if art == "entwickler":
        return kern.ENTWICKLER, "entwickler"
    if art == "agent":
        return bezug, "agent"
    if art == "monitor":
        from . import delta_halt
        if delta_halt.ist(art, bezug):                   # A2140: angehalten von der AMW – freigeben Lead oder Co (TH178: 24 h)
            return lead, "delta"
        m = re.fullmatch(r"(pruefung|stapel|lauf|antwort|paket):(.+)", bezug or "")
        if m:
            sorte_, ref = m.groups()
            if sorte_ == "stapel":
                return AMW, "stapel"
            p = re.fullmatch(r"P(\d+)", ref)
            if p:
                r = con.execute("SELECT pruefer FROM pruefung WHERE id = ? AND projekt_id = ?", (int(p.group(1)), pid)).fetchone()
                return (r["pruefer"] if r else None) or lead, "pruefung"
            try:
                a2, b2 = _bezug_alt(con, pid, ref)
            except kern.AmwFehler:
                return None, None
            wer, rolle = besitzer(con, pid, a2, b2, aid)
            return wer, ("pruefung" if sorte_ == "pruefung" and wer else rolle)
        if bezug == "Monitor" or not aid:                # ohne <was> beobachtet niemand etwas Bestimmtes
            return None, None
        r = con.execute("SELECT agent FROM aufgabe WHERE id = ?", (aid,)).fetchone()
        return (r["agent"], "monitor") if r and r["agent"] else (lead, "monitor")     # Paket ohne Bearbeiter: der Lead (L4687)
    return None, None


def fristen(con, pid, jetzt=None):
    """Dienst-Runde (aus leerlauf): offene Gründe wartender Aufgaben, deren Frist (FRIST_MIN je Rolle des Besitzers) abgelaufen ist,
    einmal je Grund an den Besitzer und den Lead melden – je Empfänger und Runde eine Meldung mit der Liste (P1052). Gründe auf einen Agenten meldet schon warten_agent (A1997) – hier nicht."""
    jetzt = jetzt or time.time()
    lead = kern.lead(con, pid)
    aus = frist_meldungen_schliessen(con, pid)             # A2352: erst aufräumen, was die AMW früher gemeldet hat
    je_empfaenger = {}
    for g in con.execute("SELECT w.*, a.titel, a.agent AS bearbeiter FROM wartegrund w JOIN aufgabe a ON a.id = w.aufgabe_id"
                         " WHERE w.projekt_id = ? AND w.erledigt_utc IS NULL AND w.art != 'agent' AND a.status IN ('wartet', 'blockiert')"
                         " AND NOT EXISTS (SELECT 1 FROM plan_ereignis e WHERE e.projekt_id = w.projekt_id AND e.art = ?"
                         " AND e.text = CAST(w.id AS TEXT)) ORDER BY w.id", (pid, FRIST_ART)).fetchall():
        wer, rolle = besitzer(con, pid, g["art"], g["bezug"], g["aufgabe_id"])
        if not rolle:
            continue
        ab = g["angelegt_utc"]
        if g["art"] == "lauf":
            r = con.execute("SELECT status, ende_utc FROM lauf WHERE id = ?", (int(g["bezug"][1:]),)).fetchone()
            if not r or r["status"] in ("angemeldet", "laeuft"):
                continue                                 # wartet auf die Schlange oder rechnet: nichts zu tun
            ab = r["ende_utc"] or ab
        minuten = FRIST_MIN[rolle]
        if not ab or jetzt - _sek(ab) < minuten * 60:
            continue
        frist = f"{minuten // 60} h" if minuten >= 60 else f"{minuten} min"
        an = [k for k in dict.fromkeys([wer, lead]) if k and k != AMW
              and (k == kern.ENTWICKLER or con.execute("SELECT 1 FROM agent WHERE projekt_id = ? AND kennung = ? AND entfernt_utc IS NULL",
                                                       (pid, k)).fetchone())]
        with db.schreiben(con):
            db.einfuegen(con, "plan_ereignis", projekt_id=pid, zeit_utc=db.jetzt(), von=AMW, art=FRIST_ART, aufgabe_id=g["aufgabe_id"],
                         text=str(g["id"]))                # gemerkt je Grund: jeder Grund wird nur einmal gemeldet
        kurz = f"A{g['aufgabe_id']} wartet seit über {frist} auf {anzeige(con, pid, g)} ({wer})"
        zeile = (f"A{g['aufgabe_id']} „{(g['titel'] or '')[:90]}“ ({g['bearbeiter'] or '–'}) wartet seit {g['angelegt_utc']} auf"
                 f" {anzeige(con, pid, g)}. Zuständig: {wer} – Frist {frist}. Weiter: lösen, den Grund ändern"
                 f" (amw aufgabe wartet {g['aufgabe_id']} --auf …) oder abhaken (--erledigt {g['bezug']}).")
        for k in an:
            je_empfaenger.setdefault(k, []).append((g["aufgabe_id"], kurz, zeile))
        aus.append(f"Frist: A{g['aufgabe_id']} wartet auf {g['bezug']} ({wer}, {frist})")
    for k, liste in je_empfaenger.items():                 # P1052: je Empfänger und Runde EINE Meldung mit der Liste
        if len(liste) == 1:
            aid, kurz, zeile = liste[0]
            kopf, text = f"Frist abgelaufen: {kurz}", zeile
        else:
            aid, kopf = None, f"Frist abgelaufen: {len(liste)} Wartegründe"
            text = "\n".join(f"- {zeile}" for _, _, zeile in liste)
        with db.schreiben(con):
            kern._posten(con, pid, AMW, k, "meldung", kopf[:200], text, aufgabe_id=aid)
    return aus


# A2352 (TH163 ENDZUSTAND): eine Frist-Meldung an den Entwickler schließt die AMW selbst, sobald ihr Gegenstand weg ist. Die Gründe
# einer Meldung stehen in ihren Zeilen („A<nr> „…“ … (--erledigt <bezug>).“) und im Ereignis wartegrund_frist (Text: Grund-Nummer),
# das dieselbe Runde vor der Meldung schreibt; ohne lesbare Zeile gilt die aufgabe_id der Meldung (Einzelmeldung).
_FRIST_ZEILE = re.compile(r"^(?:- )?A(\d+) „.*\(--erledigt (.+)\)\.\s*$")
FRIST_GESCHLOSSEN = "Grund erledigt – von der AMW geschlossen"


def _frist_gruende(con, pid, n):
    """[(Aufgabe, Grund-Nummer oder None)] einer Frist-Meldung – leer, wenn sich nichts zuordnen lässt."""
    paare = []
    for zeile in (n["text"] or "").splitlines():
        m = _FRIST_ZEILE.match(zeile.strip())
        if not m:
            continue
        aid, bezug = int(m.group(1)), m.group(2).strip()
        r = con.execute("SELECT w.id FROM wartegrund w JOIN plan_ereignis e ON e.projekt_id = w.projekt_id AND e.art = ?"
                        " AND e.text = CAST(w.id AS TEXT) WHERE w.projekt_id = ? AND w.aufgabe_id = ? AND w.bezug = ? AND e.zeit_utc <= ?"
                        " ORDER BY w.id DESC LIMIT 1", (FRIST_ART, pid, aid, bezug, n["zeit_utc"])).fetchone()
        paare.append((aid, r["id"] if r else None))
    if not paare and n["aufgabe_id"]:
        paare = [(n["aufgabe_id"], int(e["text"])) for e in con.execute(
            "SELECT text FROM plan_ereignis WHERE projekt_id = ? AND art = ? AND aufgabe_id = ? AND zeit_utc <= ?",
            (pid, FRIST_ART, n["aufgabe_id"], n["zeit_utc"])) if (e["text"] or "").isdigit()]
        paare = paare or [(n["aufgabe_id"], None)]
    return paare


def _frist_weg(con, aid, gid):
    """Gegenstand weg: die Aufgabe wartet nicht mehr (fertig, verworfen, läuft …) oder ihr Grund ist erledigt."""
    a = con.execute("SELECT status FROM aufgabe WHERE id = ?", (aid,)).fetchone()
    if not a or a["status"] not in ("wartet", "blockiert"):
        return True
    if gid is None:
        return False                                         # Grund unbekannt: offen lassen, solange die Aufgabe wartet
    g = con.execute("SELECT erledigt_utc FROM wartegrund WHERE id = ?", (gid,)).fetchone()
    return bool(g and g["erledigt_utc"])


def frist_meldungen_schliessen(con, pid):
    """Dienst-Runde (aus fristen): offene Frist-Meldungen an den Entwickler, deren Gründe alle weg sind, schließen – wie „erledigt für
    Entwickler“ (Bemerkung, Verlauf info_geschlossen), Absender AMW. Meldungen an Agenten bleiben, wie sie sind. Rückgabe: Texte."""
    aus = []
    for n in con.execute("SELECT DISTINCT n.id, n.zeit_utc, n.text, n.aufgabe_id FROM nachricht n JOIN empfang e ON e.nachricht_id = n.id"
                         " WHERE n.projekt_id = ? AND n.von = ? AND n.art = 'meldung' AND n.kurz LIKE 'Frist abgelaufen:%'"
                         " AND e.agent = ? AND e.status != 'erledigt' ORDER BY n.id", (pid, AMW, kern.ENTWICKLER)).fetchall():
        paare = _frist_gruende(con, pid, n)
        if not paare or not all(_frist_weg(con, aid, gid) for aid, gid in paare):
            continue
        with db.schreiben(con):
            k = con.execute("UPDATE empfang SET status = 'erledigt', erledigt_utc = ?, bemerkung = ? WHERE nachricht_id = ? AND agent = ?"
                            " AND status != 'erledigt'", (db.jetzt(), f"geschlossen von {AMW}: {FRIST_GESCHLOSSEN}", n["id"],
                                                          kern.ENTWICKLER)).rowcount
            if k:
                db.einfuegen(con, "plan_ereignis", projekt_id=pid, zeit_utc=db.jetzt(), von=AMW, art="info_geschlossen",
                             text=f"#{n['id']} für {kern.entwickler_name(con, pid)} geschlossen: {FRIST_GESCHLOSSEN}")
        if k:
            aus.append(f"Frist-Meldung #{n['id']} für {kern.ENTWICKLER} geschlossen (Gegenstand weg)")
    return aus


def anlegen(con, pid, von, aid, auf, art=None):
    """Neue Gründe zu einer Aufgabe (doppelte offene werden nicht noch einmal angelegt). Gibt die Bezüge zurück. A2277: jeder Grund
    braucht einen Besitzer (besitzer) – sonst wird er nicht angenommen, die Meldung nennt die gültigen Möglichkeiten."""
    neu = []
    schon = {r["bezug"] for r in offene(con, aid)}
    for t in teile(auf):
        art_db, bezug = bezug_lesen(con, pid, t, art)
        if art_db == "aufgabe" and bezug == f"A{aid}":
            raise kern.AmwFehler(f"A{aid} kann nicht auf sich selbst warten")
        if not besitzer(con, pid, art_db, bezug, aid)[0]:
            raise kern.AmwFehler(f"„{t.strip()}“: auf wen wird gewartet? Ohne Besitzer nimmt die AMW keinen Wartegrund an –"
                                 f" erlaubt: {GUELTIG}")
        if bezug in schon or bezug in neu:
            continue
        if art_db == "entwickler":                              # A2725 (F5561 A): auf den Menschen nur über eine Frage – auf jedem Weg
            raise kern.AmwFehler(f"„{t.strip()}“: auf den Menschen wartet eine Aufgabe nur über eine Frage. {als_frage(aid)}")
        if art_db == "lauf" and lauf_tot(con, pid, bezug):      # A2074: ein abgebrochener Lauf endet nicht mehr
            raise kern.AmwFehler(f"{bezug} ist abgebrochen – nenne den Ersatz (--auf L<neu>)")
        db.einfuegen(con, "wartegrund", projekt_id=pid, aufgabe_id=aid, art=art_db, bezug=bezug, angelegt_utc=db.jetzt(),
                     angelegt_von=von)
        neu.append(bezug)
        if art_db == "lauf":                                    # A2074: der Ersatz löst den abgebrochenen Lauf ab
            for g in offene(con, aid):
                if g["art"] == "lauf" and lauf_tot(con, pid, g["bezug"]):
                    con.execute("UPDATE wartegrund SET erledigt_utc = ?, erledigt_durch = ? WHERE id = ?",
                                (db.jetzt(), f"ersetzt durch {bezug}", g["id"]))
    return neu


# --- Abgebrochene Läufe (A2074) ------------------------------------------------------------------

UNBEKANNT = "lauf_unbekannt"     # plan_ereignis {"lauf": n}: zu Ende, aber der Rückgabewert ging verloren


def lauf_tot(con, pid, bezug):
    """Ist das ein Lauf ohne Ergebnis (abgebrochen oder Rückgabewert verloren)? Auf den wartet niemand mit Erfolg."""
    m = re.fullmatch(r"L(\d+)", bezug or "")
    if not m:
        return False
    r = con.execute("SELECT status FROM lauf WHERE id = ? AND projekt_id = ?", (int(m.group(1)), pid)).fetchone()
    return bool(r) and (r[0] == "abgebrochen" or con.execute("SELECT 1 FROM plan_ereignis WHERE projekt_id = ? AND art = ? AND text = ?",
                                                             (pid, UNBEKANNT, json.dumps({"lauf": int(m.group(1))}))).fetchone() is not None)


def chat_agenten(con, pid):
    """Kennungen der Agenten mit Arbeitsweise chat (arbeiten ohne eigene Läufe, antworten, wenn der Mensch schreibt)."""
    return {r[0] for r in con.execute("SELECT kennung FROM agent WHERE projekt_id = ? AND arbeitsweise = 'chat' AND entfernt_utc IS NULL",
                                      (pid,))}


def wartet_auf_menschen(con, pid, aid):
    """A2725: wartet die Aufgabe auf eine offene Frage (beim Menschen oder noch beim Lead, der sie weiterleitet) oder den alten Grund
    „Entwickler“? Dann schließt sie keine Auslieferung und kein gemergter PR (etwa „am Gerät bestätigen“ – heute als Frage)."""
    for g in offene(con, aid):
        if g["art"] == "entwickler":
            return True
        if g["art"] == "frage" and con.execute("SELECT 1 FROM frage WHERE id = ? AND projekt_id = ? AND status = 'offen'",
                                               (int(str(g["bezug"])[1:]), pid)).fetchone():
            return True
    return False


def beim_menschen(con, pid, aid, chat=None):
    """A2702: Wartet die Aufgabe offen auf den Menschen (Frage an den Entwickler, „Entwickler“) oder auf einen Chat-Agenten? Dann
    kann kein Agent sie anstoßen – das ist kein Leerlauf. chat: chat_agenten() (sonst gelesen)."""
    chat = chat_agenten(con, pid) if chat is None else chat
    for g in offene(con, aid):
        wer, rolle = besitzer(con, pid, g["art"], g["bezug"], aid)
        if rolle == "entwickler" or (wer and wer in chat):
            return True
    return False


def _nennt_menschen(con, pid, text):
    """A2705 (5): nennt ein Freitext-Wartegrund den Menschen – „Entwickler“, „Urteil“, „Mensch“ oder seinen Namen (nicht „Co-Entwickler“)?"""
    name = kern.entwickler_name(con, pid)
    muster = r"(?<![\w-])(entwickler\w*|urteil\w*|mensch\w*" + (rf"|{re.escape(name)}" if name else "") + r")(?![\w-])"
    return bool(text) and re.search(muster, text, re.IGNORECASE) is not None


def als_frage(aid):
    """A2705 (5, B3017), A2725 (F5561 A): der Weg, wenn eine Aufgabe auf eine Entscheidung des Menschen wartet – als Frage mit Knöpfen;
    den Grund F… setzt die AMW dabei selbst. Anhalten heißt parken."""
    return (f"Stell die Frage mit amw frage neu --an entwickler --kurz … --option A=… --option B=… --empfehlung A --grund … --aufgabe {aid};"
            f" der Wartegrund F… setzt sich dann selbst. Anhalten: amw aufgabe parken {aid} --grund …")


def mensch_ohne_frage(con, pid, aid, auf, wartet_auf=None):
    """A2705 (5, B3017: Entscheidungen des Menschen als Frage mit Knöpfen): `aufgabe wartet|blockiert` nennt den Menschen (--auf
    Entwickler bzw. sein Name, oder ein Freitext „Urteil …“/„Entwickler …“) ohne eine Frage F<nr> – dann der Fehlertext, sonst None.
    Nur an der Befehlszeile der Agenten; Abläufe der AMW selbst bleiben, wie sie sind."""
    arten = set()
    for teil in teile(auf):
        try:
            arten.add(bezug_lesen(con, pid, teil)[0])
        except kern.AmwFehler:
            pass                                       # ungültige Verweise meldet aufgabe_status mit seinem eigenen Text
    if "frage" in arten or ("entwickler" not in arten and not _nennt_menschen(con, pid, wartet_auf)):
        return None
    return f"A{aid} wartet auf eine Entscheidung des Menschen – als Frage mit Knöpfen stellen (B3017): {als_frage(aid)}"


def ohne_frage(con, pid):
    """A2705 (5): wartende Aufgaben, die den Menschen nennen (Grund Entwickler oder Freitext) und keine offene Frage haben – angelegt vor
    der Regel; der Lead sieht sie als Hinweis „als Frage stellen“. Nichts wird umgeschrieben. Geparkte nie (P1712: bewusst liegen gelassen)."""
    aus = []
    for a in con.execute("SELECT id, titel, wartet_auf FROM aufgabe WHERE projekt_id = ? AND status IN ('wartet', 'blockiert')"
                         " AND coalesce(einstufung, '') != 'geparkt' ORDER BY id", (pid,)).fetchall():
        arten = {g["art"] for g in offene(con, a["id"])}
        if "frage" not in arten and ("entwickler" in arten or _nennt_menschen(con, pid, a["wartet_auf"])):
            aus.append(a)
    return aus


ALTFAELLE = "entwickler_altfaelle"   # plan_ereignis: offene Gründe „Entwickler“ einmal an den Lead gemeldet (A2725, F5561 A)


def entscheidung(con, pid, aids):
    """A2725 (Marcel 09.12. 02:08): Wartet eine Aufgabe wirklich auf eine Entscheidung des Menschen? {aid: (zustand, wert)} mit
    - ("frage", F-Nummer): eine offene Frage an den Entwickler zu ihr – „Entscheiden“ öffnet genau diese Frage;
    - ("anderes", None): sie wartet noch auf etwas anderes (Paket, Lauf, Agent …) – nichts für den Menschen (z. B. ein Urteil, dessen
      Paket noch an einem anderen hängt);
    - ("altfall", None): nur noch der alte Grund „Entwickler“ ohne Frage – nichts zu entscheiden (altfaelle_melden);
    - ("eintrag", None): nichts sonst offen – der Freigabe-/Abnahme-Eintrag mit Knöpfen gilt.
    Eine Abfrage für die Fragen; die Gründe kommen aus offene() (in einer Runde einmal gelesen)."""
    aids = [int(a) for a in aids]
    if not aids:
        return {}
    fragen = {r[0]: r[1] for r in con.execute(
        f"SELECT aufgabe_id, min(id) FROM frage WHERE projekt_id = ? AND an = 'entwickler' AND status = 'offen' AND geparkt_utc IS NULL"
        f" AND aufgabe_id IN ({','.join('?' * len(aids))}) GROUP BY aufgabe_id", (pid, *aids))}
    aus = {}
    for aid in aids:
        arten = {g["art"] for g in offene(con, aid)}
        if aid in fragen:
            aus[aid] = ("frage", fragen[aid])
        elif arten - {"entwickler", "frage"}:
            aus[aid] = ("anderes", None)
        elif "entwickler" in arten:
            aus[aid] = ("altfall", None)
        else:
            aus[aid] = ("eintrag", None)
    return aus


def altfaelle_melden(con, pid):
    """A2725 (5, F5561 A: „wartet auf Entwickler“ gibt es nicht mehr): offene Gründe „Entwickler“ von früher EINMAL je Projekt als Liste
    an dessen Lead (ohne Lead an den Menschen) – je Paket „Frage stellen oder parken“. Nichts wird gelöscht oder umgeschrieben.
    Rückgabe: Sätze fürs Protokoll."""
    if con.execute("SELECT 1 FROM plan_ereignis WHERE projekt_id = ? AND art = ?", (pid, ALTFAELLE)).fetchone():
        return []
    alt = con.execute("SELECT DISTINCT a.id, a.titel, a.agent, a.einstufung FROM wartegrund w JOIN aufgabe a ON a.id = w.aufgabe_id"
                      " WHERE w.projekt_id = ? AND w.art = 'entwickler' AND w.erledigt_utc IS NULL"
                      " AND a.status NOT IN ('fertig', 'verworfen') ORDER BY a.id", (pid,)).fetchall()
    if not alt:
        return []
    an = kern.lead(con, pid) or kern.ENTWICKLER
    zeilen = [f"- A{a['id']} {(a['titel'] or '')[:70]} ({a['agent'] or '–'}{', geparkt' if a['einstufung'] == 'geparkt' else ''})" for a in alt]
    with db.schreiben(con):
        kern._posten(con, pid, AMW, an, "auftrag", f"„wartet auf Entwickler“ gibt es nicht mehr: {len(alt)} Pakete warten noch so",
                     "Auf den Menschen wartet ein Paket nur noch über eine Frage (Entscheidung F5561). Diese Pakete tragen noch den alten"
                     " Grund – je Paket: Frage stellen (amw frage neu --an entwickler … --aufgabe <nr>, der Grund F… setzt sich selbst,"
                     " danach amw aufgabe wartet <nr> --erledigt Entwickler) oder parken (amw aufgabe parken <nr> --grund …).\n" + "\n".join(zeilen))
        db.einfuegen(con, "plan_ereignis", projekt_id=pid, zeit_utc=db.jetzt(), von=AMW, art=ALTFAELLE,
                     text=json.dumps([a["id"] for a in alt]))
    return [f"Altfälle „Entwickler“: {len(alt)} Pakete an {an}"]


def anzeige(con, pid, g):
    return g["bezug"] + (" (abgebrochen)" if g["art"] == "lauf" and lauf_tot(con, pid, g["bezug"]) else "")


def wartet_auf_lauf(con, pid, lid):
    """Aufgaben, die noch offen auf diesen Lauf warten."""
    return con.execute("SELECT DISTINCT a.* FROM wartegrund w JOIN aufgabe a ON a.id = w.aufgabe_id WHERE w.projekt_id = ? AND w.art = 'lauf'"
                       " AND w.bezug = ? AND w.erledigt_utc IS NULL AND a.status IN ('wartet', 'blockiert') ORDER BY a.id",
                       (pid, f"L{lid}")).fetchall()


def warteliste(lid, warten):
    return ("\nEs warten: " + ", ".join(f"A{a['id']} ({a['agent'] or '–'})" for a in warten)
            + f" – der Grund bleibt offen. Ersatz nennen: amw aufgabe wartet <nr> --auf L<neu> · aufheben: --erledigt L{lid}")


def lauf_abgebrochen(con, pid, lid, agent, ergebnis=None, melden=True):
    """Ein Lauf endete ohne Ergebnis: die Gründe bleiben offen, bis ein Ersatz genannt oder der Grund aufgehoben wird. Eine
    Nachricht je Empfänger (Besitzer des Laufs, Besitzer der wartenden Aufgaben, Lead) mit der Liste – nur wenn jemand wartet."""
    if con.execute("SELECT status FROM lauf WHERE id = ?", (lid,)).fetchone()[0] != "abgebrochen":
        db.einfuegen(con, "plan_ereignis", projekt_id=pid, zeit_utc=db.jetzt(), von="AMW", art=UNBEKANNT, text=json.dumps({"lauf": lid}))
    warten = wartet_auf_lauf(con, pid, lid)
    if not melden or not warten:
        return warten
    an = dict.fromkeys([agent] + [a["agent"] for a in warten] + [kern.lead(con, pid)])
    an = [k for k in an if k and con.execute("SELECT 1 FROM agent WHERE projekt_id = ? AND kennung = ? AND entfernt_utc IS NULL", (pid, k)).fetchone()]
    if an:
        kern._posten(con, pid, "AMW", ",".join(an), "meldung",
                     f"L{lid} abgebrochen – {', '.join('A' + str(a['id']) for a in warten)}: Grund bleibt offen"[:140],
                     (ergebnis or "") + warteliste(lid, warten))
    return warten


def lauf_ersetzen(con, pid, alt, neu):
    """Die AMW hat einen Ersatz: offene Gründe auf L<alt> gelten jetzt für L<neu>, still."""
    for a in wartet_auf_lauf(con, pid, alt):
        if f"L{neu}" in {g["bezug"] for g in offene(con, a["id"])}:
            con.execute("UPDATE wartegrund SET erledigt_utc = ?, erledigt_durch = ? WHERE aufgabe_id = ? AND bezug = ? AND erledigt_utc IS NULL",
                        (db.jetzt(), f"ersetzt durch L{neu}", a["id"], f"L{alt}"))
        else:
            anlegen(con, pid, "AMW", a["id"], f"L{neu}")


FREITEXT_GELEERT = "wartetext_geleert"    # A2149: plan_ereignis – der Wartetext von Hand ging mit dem letzten Grund (Text: der alte)
HAENGT_H = 24                             # A2149: so lange wartet eine Aufgabe nur mit Freitext, dann nennt der Leitstand sie


def freitext_leeren(con, pid, aid, durch):
    """A2149: Sind alle Gründe einer Aufgabe erledigt, geht der Wartetext von Hand mit (wie beim Start) – er hält sie sonst für immer
    aus der Verteilung. Läuft im Schreibvorgang des Aufrufers. Rückgabe: der alte Text oder None."""
    if offene(con, aid):
        return None
    r = con.execute("SELECT wartet_auf FROM aufgabe WHERE id = ? AND status IN ('wartet', 'blockiert')", (aid,)).fetchone()
    alt = ((r[0] if r else None) or "").strip()
    if not alt:
        return None
    con.execute("UPDATE aufgabe SET wartet_auf = NULL WHERE id = ?", (aid,))
    db.einfuegen(con, "plan_ereignis", projekt_id=pid, zeit_utc=db.jetzt(), von="AMW", art=FREITEXT_GELEERT, aufgabe_id=aid,
                 text=json.dumps({"text": alt[:500], "durch": durch[:200]}, ensure_ascii=False))
    return alt


def haengt_ohne_grund(con, pid, jetzt=None):
    """A2149: Aufgaben, die seit mehr als HAENGT_H Stunden nur mit Freitext warten – ohne einen einzigen offenen Grund. Seit: der
    zuletzt erledigte Grund, ohne Grund das Anlegen (geaendert_utc taugt nicht – jede Änderung der Aufgabe setzt es neu).
    [{"id", "titel", "agent", "wartet_auf", "seit_utc"}], älteste zuerst."""
    grenze = (jetzt or time.time()) - HAENGT_H * 3600
    aus = []
    for a in con.execute("SELECT id, titel, agent, wartet_auf, coalesce((SELECT max(w.erledigt_utc) FROM wartegrund w WHERE w.aufgabe_id ="
                         " aufgabe.id), angelegt_utc) AS seit FROM aufgabe WHERE projekt_id = ? AND einstufung = 'aktiv'"
                         " AND status IN ('wartet', 'blockiert') AND trim(coalesce(wartet_auf, '')) != '' AND NOT EXISTS (SELECT 1 FROM"
                         " wartegrund w WHERE w.aufgabe_id = aufgabe.id AND w.erledigt_utc IS NULL) ORDER BY seit, id", (pid,)):
        if a["seit"] and _sek(a["seit"]) <= grenze:
            aus.append({"id": a["id"], "titel": a["titel"], "agent": a["agent"], "wartet_auf": a["wartet_auf"], "seit_utc": a["seit"]})
    return aus


def schliessen(con, aid, durch):
    """Alle offenen Gründe einer Aufgabe still erledigen (sie läuft wieder, ist fertig oder verworfen)."""
    con.execute("UPDATE wartegrund SET erledigt_utc = ?, erledigt_durch = ? WHERE aufgabe_id = ? AND erledigt_utc IS NULL",
                (db.jetzt(), durch, aid))


def von_hand(con, pid, von, aid, auf):
    """--erledigt F12,CC2: Gründe von Hand abhaken (z. B. der Lead nach dem Wort des Entwicklers im Chat). Weckt wie automatisch."""
    a = con.execute("SELECT * FROM aufgabe WHERE id = ? AND projekt_id = ?", (aid, pid)).fetchone()
    weg = []
    for t in teile(auf):
        from . import delta_halt
        halt = delta_halt.lesen(t)                         # A2140: „Änderung TH12“ – angehalten von der AMW
        if halt and not (kern.ist_lead(con, pid, von) or kern.ist_co(con, pid, von)):
            raise kern.AmwFehler("Ein angehaltenes Paket geben Lead, Co-Entwickler oder der Mensch frei")
        art, bezug = halt or bezug_lesen(con, pid, t)
        n = con.execute("UPDATE wartegrund SET erledigt_utc = ?, erledigt_durch = ? WHERE aufgabe_id = ? AND bezug = ?"
                        " AND erledigt_utc IS NULL", (db.jetzt(), f"von Hand: {von}", aid, bezug)).rowcount
        if not n:
            raise kern.AmwFehler(f"A{aid} wartet nicht (mehr) auf {bezug}")
        weg.append(bezug)
    freitext_leeren(con, pid, aid, f"{', '.join(weg)} erledigt ({von})")   # A2149
    if von != a["agent"]:
        _melden(con, pid, a, f"{', '.join(weg)} erledigt ({von})")
    return weg


def erledige(con, pid, art, bezug, durch, aufgabe_id=None, leise=False):
    """Ein Ereignis erledigt alle offenen Gründe art/bezug (nur die einer Aufgabe, wenn aufgabe_id) und weckt je
    Aufgabe den Besitzer, Kopie an den Lead (L2) – mit leise nicht (A2124: der Aufrufer weckt selbst oder gar nicht).
    Gibt die betroffenen Aufgaben-Nummern zurück."""
    sql = "SELECT * FROM wartegrund WHERE projekt_id = ? AND art = ? AND bezug = ? AND erledigt_utc IS NULL"
    par = [pid, art, bezug]
    if aufgabe_id:
        sql += " AND aufgabe_id = ?"
        par.append(aufgabe_id)
    gruende = con.execute(sql, par).fetchall()
    if not gruende:
        return []
    t = db.jetzt()
    for g in gruende:
        con.execute("UPDATE wartegrund SET erledigt_utc = ?, erledigt_durch = ? WHERE id = ?", (t, durch, g["id"]))
    aids = sorted({g["aufgabe_id"] for g in gruende})
    for aid in aids:                                   # A2149: der letzte Grund nimmt den Wartetext von Hand mit
        freitext_leeren(con, pid, aid, durch)
    for aid in aids if not leise else ():
        a = con.execute("SELECT * FROM aufgabe WHERE id = ?", (aid,)).fetchone()
        _melden(con, pid, a, durch)
    return aids


def _melden(con, pid, a, durch):
    if a["status"] not in ("wartet", "blockiert") or not a["agent"]:
        return
    rest = [r["bezug"] for r in offene(con, a["id"])]
    weiter = f"noch offen: {', '.join(rest)}" if rest else f"alle Gründe erledigt – weiter: amw aufgabe start {a['id']}"
    if not rest:                                       # Arbeitsliste: steht sie über der laufenden, zuerst diese
        from . import arbeitsliste
        p = arbeitsliste.position(con, pid, a["id"])
        unten = con.execute("SELECT id FROM aufgabe WHERE projekt_id = ? AND agent = ? AND status = 'laeuft' AND id != ?"
                            " AND (rang > ? OR (rang = ? AND id > ?)) LIMIT 1",
                            (pid, a["agent"], a["id"], a["rang"], a["rang"], a["id"])).fetchone()
        lauf = con.execute("SELECT id FROM aufgabe WHERE projekt_id = ? AND agent = ? AND status = 'laeuft' AND id != ? LIMIT 1",
                           (pid, a["agent"], a["id"])).fetchone()
        sofort = lauf and kern.merkmale(con, pid).get(a["id"], {}).get("prio") == "sofort"
        if sofort:                                     # A2741 (F5578 A): Prio sofort hat der Mensch schon entschieden – keine zweite Frage
            weiter = (f"alle Gründe erledigt – zuerst dieses (Prio sofort) – das laufende A{lauf['id']} mit"
                      f" amw aufgabe wartet {lauf['id']} --auf A{a['id']} beiseite")
        elif lauf:                                     # eins nach dem anderen: erst das laufende Stück abschließen
            weiter = f"alle Gründe erledigt – als Nächstes dran, sobald A{lauf['id']} fertig ist"
        elif p and unten:
            weiter += f" (Pos {p[1]} deiner Liste)"
    an = [a["agent"]] + ([kern.lead(con, pid)] if kern.lead(con, pid) else [])
    an = [k for k in an if con.execute("SELECT 1 FROM agent WHERE projekt_id = ? AND kennung = ?", (pid, k)).fetchone()]
    if an:
        kern._posten(con, pid, "AMW", ",".join(dict.fromkeys(an)), "meldung", f"A{a['id']}: {durch} – {weiter}",
                     text=a["titel"], aufgabe_id=a["id"])


# --- Leerlauf (L3) -------------------------------------------------------------------------------

def freie_arbeit(con, pid, kennung):
    """Aufgaben, an denen der Agent arbeiten kann: läuft, oder wartet/blockiert ohne offenen Grund, ohne Freitext,
    ohne offenen Vorgänger, nicht geparkt. A2990: nur Startbares wie verteilen.kandidaten – kein p-Paket (das rechnet der Arbeiter
    der AMW, nie der Agent; A1892) und keines hinter einem Stopp-Haltepunkt."""
    from . import planung, verteilen
    aus, halt = [], None
    for a in con.execute("SELECT a.* FROM aufgabe a LEFT JOIN paket k ON k.aufgabe_id = a.id WHERE a.projekt_id = ? AND a.agent = ?"
                         " AND a.einstufung = 'aktiv' AND a.status IN ('wartet', 'laeuft', 'blockiert')"
                         " AND coalesce(k.art, 'agent') != 'p' ORDER BY a.rang, a.id", (pid, kennung)):
        if a["status"] != "laeuft":
            if offene(con, a["id"]) or (a["wartet_auf"] or "").strip() or planung.offene_vorgaenger(con, a["id"]):
                continue
            halt = verteilen.haltepunkt_gruende(con, pid) if halt is None else halt
            if verteilen._haelt(halt, a["id"], "start"):
                continue
        aus.append(a)
    from . import reihenfolge                             # A2669: dieselbe Auswahl, die Ablauf-Ordnung gilt auch hier
    return reihenfolge.nachziehen(con, pid, aus)


def haelt_fest(con, pid, kennung, jetzt=None):
    """A2053: Hält eine wartende Aufgabe den Agenten fest? Prüfung, Stapel und Lauf nie (FREIGEBEND); Antwort und Paket nur in
    den ersten HALTEN_MIN Minuten (danach darf die AMW ihm anderes startklares geben). Rückgabe: der festhaltende Bezug oder None."""
    jetzt = jetzt or time.time()
    for a in con.execute("SELECT id, wartet_auf, geaendert_utc FROM aufgabe WHERE projekt_id = ? AND agent = ? AND einstufung = 'aktiv'"
                         " AND status IN ('wartet', 'blockiert')", (pid, kennung)).fetchall():
        gruende = offene(con, a["id"])
        if not gruende and (a["wartet_auf"] or "").strip():
            gruende = [{"art": None, "bezug": a["wartet_auf"], "angelegt_utc": a["geaendert_utc"]}]
        for g in gruende:
            from . import delta_halt
            if sorte(g["art"], g["bezug"], g["bezug"]) in FREIGEBEND or delta_halt.ist(g["art"], g["bezug"]):      # A2140: nie begonnen, bindet ihn nicht
                continue
            if g["angelegt_utc"] and (jetzt - _sek(g["angelegt_utc"])) / 60 < HALTEN_MIN:
                return g["bezug"]
    return None


def startklar_wecken(con, pid):
    """A2053 (4): Aufgabe mit Besitzer, „wartet“/„blockiert“ ohne offenen Grund und ohne Freitext, alle Vorgänger fertig, Besitzer
    ohne laufendes Stück → einmal ein Weckruf „A… ist startklar“ (je Aufgabe und Änderungsstand; nicht, wenn die AMW zu dieser
    Aufgabe seitdem schon geschrieben hat, z. B. „alle Gründe erledigt“). Rückgabe: Texte."""
    from . import herausnehmen, planung
    aus = []
    for a in con.execute("SELECT a.* FROM aufgabe a JOIN agent g ON g.projekt_id = a.projekt_id AND g.kennung = a.agent"
                         " LEFT JOIN paket k ON k.aufgabe_id = a.id WHERE a.projekt_id = ? AND a.status IN ('wartet', 'blockiert')"
                         " AND a.einstufung = 'aktiv' AND g.entfernt_utc IS NULL AND coalesce(k.art, 'agent') != 'p'", (pid,)).fetchall():
        if offene(con, a["id"]) or (a["wartet_auf"] or "").strip() or planung.offene_vorgaenger(con, a["id"]):
            continue
        if con.execute("SELECT 1 FROM aufgabe WHERE projekt_id = ? AND agent = ? AND status = 'laeuft'", (pid, a["agent"])).fetchone():
            continue                                    # eins nach dem anderen: er kommt dazu, wenn das laufende fertig ist
        h = herausnehmen.ist(con, pid, a["agent"])
        if h and a["id"] != h["stueck"]:
            continue                                    # A2095: herausgenommen – auch zu Gebautem keine Weckrufe
        zeichen = f"{a['id']}:{a['geaendert_utc']}"
        if con.execute("SELECT 1 FROM plan_ereignis WHERE projekt_id = ? AND art = 'startklar_geweckt' AND text = ?", (pid, zeichen)).fetchone():
            continue
        if con.execute("SELECT 1 FROM nachricht WHERE projekt_id = ? AND von = 'AMW' AND aufgabe_id = ? AND zeit_utc >= ?",
                       (pid, a["id"], a["geaendert_utc"] or "")).fetchone():
            continue                                    # schon geweckt (alle Gründe erledigt, zugeteilt …)
        with db.schreiben(con):
            db.einfuegen(con, "plan_ereignis", projekt_id=pid, zeit_utc=db.jetzt(), von="AMW", art="startklar_geweckt",
                         aufgabe_id=a["id"], text=zeichen)
            kern._posten(con, pid, "AMW", a["agent"], "auftrag", f"A{a['id']} ist startklar – weiter: amw aufgabe start {a['id']}",
                         f"„{a['titel'][:100]}“ wartet auf nichts mehr: kein offener Grund, alle Vorgänger fertig.",
                         aufgabe_id=a["id"])
        aus.append(f"{a['agent']} geweckt: A{a['id']} startklar")
    return aus


def wartet_auf_entwickler(con, pid, kennung):
    """Offene Gründe der Aufgaben des Agenten, wenn sie alle auf den Entwickler warten (direkt oder Frage an ihn), sonst []."""
    gruende = con.execute(
        "SELECT w.art, w.bezug FROM wartegrund w JOIN aufgabe a ON a.id = w.aufgabe_id WHERE a.projekt_id = ?"
        " AND a.agent = ? AND a.einstufung = 'aktiv' AND a.status IN ('wartet', 'blockiert') AND w.erledigt_utc IS NULL",
        (pid, kennung)).fetchall()
    if not gruende:
        return []
    for g in gruende:
        if g["art"] == "entwickler":
            continue
        if g["art"] == "frage":
            f = con.execute("SELECT an FROM frage WHERE id = ?", (int(g["bezug"][1:]),)).fetchone()
            if f and f["an"] == "entwickler":
                continue
        return []
    return sorted({g["bezug"] for g in gruende})


def wartet_auf_eigenes(con, pid, kennung):
    """A1884: Wartet der Agent auf einen eigenen Lauf oder auf die Prüfung seines Stands? Dann ist er nicht leer.
    Rückgabe: „L12“ / „P34“ oder None."""
    lauf = con.execute("SELECT id FROM lauf WHERE projekt_id = ? AND agent = ? AND status IN ('angemeldet', 'laeuft')"
                       " ORDER BY id DESC LIMIT 1", (pid, kennung)).fetchone()
    if lauf:
        return f"L{lauf['id']}"
    p = con.execute("SELECT id FROM pruefung WHERE projekt_id = ? AND bauer = ? AND ergebnis = 'offen' ORDER BY id DESC LIMIT 1",
                    (pid, kennung)).fetchone()
    return f"P{p['id']}" if p else None


def _einst(con, pid, schluessel):
    r = con.execute("SELECT einstellungen FROM projekt WHERE id = ?", (pid,)).fetchone()
    try:
        return json.loads((r[0] if r else None) or "{}").get(schluessel)
    except ValueError:
        return None


def leer_lead(con, pid):
    """A1884: Wer den Leerlauf-Weckruf bekommt – Projekt-Einstellung leerlauf_lead, sonst der Lead; nur ein Agent, der im
    Terminal arbeitet (einen Chat-Lead weckt die AMW nicht). None = in diesem Projekt kein Weckruf."""
    k = str(_einst(con, pid, "leerlauf_lead") or "").strip() or kern.lead(con, pid)
    if not k:
        return None
    r = con.execute("SELECT arbeitsweise FROM agent WHERE projekt_id = ? AND kennung = ? AND entfernt_utc IS NULL",
                    (pid, k)).fetchone()
    return k if r and r["arbeitsweise"] == "terminal" else None


def _bekommt_paket(con, pid, kennung):
    """A2053 (3): Mit „Verteilen an“ und einem startklaren Paket, das passt, teilt die AMW selbst zu – dann keine Meldung an den
    Lead. Die Meldung „nichts zu tun“ bleibt für den Fall startklarer Pakete, die nicht passen (A2975: ohne startklares keine)."""
    from . import verteilen
    if verteilen.einstellung(con, pid) != "an":
        return False
    return any(verteilen.passt(con, pid, kennung, a)[0] == "ja" for a, _ in verteilen.kandidaten(con, pid))


def _verteil_offen(con, pid, kennung):
    """A1927 (P374): Gibt es zu diesem Agenten einen offenen Vorschlag des Verteilens? Dann keine zweite Meldung „nichts zu tun“."""
    from . import verteilen
    return bool(verteilen.offener_vorschlag(con, pid, kennung))


def freie_bogen_aufgaben(con, pid):
    """Offene Aufgaben der aktiven Meilensteine ohne Bearbeiter – ohne p-Pakete (die führt der Arbeiter der AMW aus, nie ein
    interaktiver Agent; A1892)."""
    return con.execute("SELECT a.id, a.titel, a.bogen_id FROM aufgabe a JOIN bogen b ON b.id = a.bogen_id"
                       " LEFT JOIN paket k ON k.aufgabe_id = a.id WHERE a.projekt_id = ?"
                       " AND b.status = 'aktiv' AND coalesce(a.agent, '') = '' AND a.status NOT IN ('fertig', 'verworfen')"
                       " AND a.einstufung = 'aktiv' AND coalesce(k.art, 'agent') != 'p'"
                       " ORDER BY coalesce(a.rang, 999999), a.id", (pid,)).fetchall()


def _leer_weckruf(con, pid, lead, leere):
    """A1884: ein Weckruf mit Inhalt an den Lead – je Agent höchstens einmal je Ruhephase (Signatur Agent + Beginn). A2975: die Liste
    nennt nur Startbares (verteilen.kandidaten: Vorgänger, Wartegrund, Haltepunkt); ohne Startbares keine Meldung."""
    neu = []
    for k, seit, frei_min in leere:
        signatur = f"{k}:{seit}"
        if con.execute("SELECT 1 FROM plan_ereignis WHERE projekt_id = ? AND art = 'leerlauf_weckruf' AND text = ?",
                       (pid, signatur)).fetchone():
            continue                                    # diese Ruhephase ist schon gemeldet – bis sich etwas ändert
        neu.append((k, seit, frei_min, signatur))
    if not neu:
        return None
    from . import meilensteine, verteilen
    frei = [a for a, _ in verteilen.kandidaten(con, pid)]   # A2975: nur Startbares – dieselbe Auswahl wie beim Verteilen
    if not frei:                                        # A2975: nichts startbar – der Agent wartet zu Recht, keine Meldung an
        with db.schreiben(con):                         # den Lead; die Ruhephase gilt trotzdem als gemerkt (kommt nicht später)
            for *_, signatur in neu:
                db.einfuegen(con, "plan_ereignis", projekt_id=pid, zeit_utc=db.jetzt(), von="AMW", art="leerlauf_weckruf", text=signatur)
        return None
    namen = ", ".join(k for k, *_ in neu)
    kurz = f"Leerlauf: {namen} {'hat' if len(neu) == 1 else 'haben'} nichts zu tun"
    zeilen = [f"{k}: seit {seit[11:16]} UTC frei ({int(frei_min)} min), keine Aufgabe in „läuft“ oder ohne Wartegrund,"
              " wartet auf keinen eigenen Lauf und keine Prüfung." for k, seit, frei_min, _ in neu]
    zeilen.append("Startbare Aufgaben in aktiven Meilensteinen (ohne Bearbeiter): "
                  + "; ".join(f"A{a['id']} {a['titel'][:70]} ({meilensteine.name(con, a['bogen_id'])})" for a in frei[:LEER_FREI_ZEIGEN])
                  + (f" … und {len(frei) - LEER_FREI_ZEIGEN} weitere" if len(frei) > LEER_FREI_ZEIGEN else ""))
    zeilen.append(f"Was fehlt: eine Aufgabe zuteilen (amw aufgabe aendern <nr> --agent {neu[0][0]}) oder neue schneiden.")
    with db.schreiben(con):
        for *_, signatur in neu:
            db.einfuegen(con, "plan_ereignis", projekt_id=pid, zeit_utc=db.jetzt(), von="AMW", art="leerlauf_weckruf", text=signatur)
        kern._posten(con, pid, "AMW", lead, "meldung", kurz[:140], "\n".join(zeilen))
    return f"Lead {lead}: {kurz}"


def _endstand(con, pid, kennung):
    """A2990: Die letzte eigene Nachricht des Agenten ist ein Endstand („Endstand …“, „Fertig …“), und seither wurde ihm nichts
    zugeteilt und er hat nichts gestartet (keine seiner Aufgaben geändert) – die Nachricht, sonst None."""
    n = con.execute("SELECT id, kurz, zeit_utc FROM nachricht WHERE projekt_id = ? AND von = ? ORDER BY id DESC LIMIT 1",
                    (pid, kennung)).fetchone()
    if not n or not ENDSTAND.match(n["kurz"] or ""):
        return None
    if con.execute("SELECT 1 FROM aufgabe WHERE projekt_id = ? AND agent = ? AND geaendert_utc > ? LIMIT 1",
                   (pid, kennung, n["zeit_utc"])).fetchone():
        return None
    return n


def _endstand_melden(con, pid, lead, k, n, arbeit):
    """A2990: einmal je Endstand an den Lead (wie leer_lead) – der Agent selbst wird dafür nicht geweckt."""
    signatur = f"{k}:{n['id']}"
    if not lead or con.execute("SELECT 1 FROM plan_ereignis WHERE projekt_id = ? AND art = ? AND text = ?",
                               (pid, LEERLAUF_ENDSTAND, signatur)).fetchone():
        return None
    liste = "; ".join(f"A{a['id']} [{a['status']}] {a['titel'][:70]}" for a in arbeit[:ARBEIT_ZEIGEN])
    with db.schreiben(con):
        db.einfuegen(con, "plan_ereignis", projekt_id=pid, zeit_utc=db.jetzt(), von="AMW", art=LEERLAUF_ENDSTAND, text=signatur)
        kern._posten(con, pid, "AMW", lead, "meldung", f"Leerlauf: {k} hat Endstand gemeldet, hat aber noch Arbeit – {liste}"[:140],
                     f"{k} meldete {n['zeit_utc'][11:16]} UTC „{(n['kurz'] or '')[:120]}“; seither nichts zugeteilt und nichts "
                     f"gestartet. Die AMW weckt {k} dafür nicht. Was fehlt: {k} die Aufgabe ausdrücklich geben "
                     f"(amw posten --an {k} --aufgabe {arbeit[0]['id']} …) oder sie umhängen "
                     f"(amw aufgabe aendern {arbeit[0]['id']} --agent …).", aufgabe_id=arbeit[0]["id"])
    return f"Lead {lead}: {k} Endstand mit Arbeit (A{arbeit[0]['id']})"


def leerlauf(con, jetzt=None):
    """Dienst-Runde: freie Sitzungen mit Arbeit wecken, „alles wartet auf den Entwickler“ höchstens alle 6 h an den Lead."""
    from . import herausnehmen
    jetzt = jetzt or time.time()
    ereignisse = []
    for p in con.execute("SELECT id FROM projekt").fetchall():
        pid = p["id"]
        ereignisse += startklar_wecken(con, pid)        # A2053 (4)
        ereignisse += fristen(con, pid, jetzt)          # A2277: Frist je Grund abgelaufen → Besitzer und Lead
        ereignisse += altfaelle_melden(con, pid)        # A2725 (5): alte Gründe „Entwickler“ einmal je Projekt an den Lead
        entwickler, leere = [], []
        leer_an = leer_lead(con, pid)                   # A1884: nur mit einem Lead im Terminal
        try:
            leer_min = int(_einst(con, pid, "leerlauf_lead_min") or LEER_MIN)
        except (TypeError, ValueError):
            leer_min = LEER_MIN
        for s in con.execute(
                "SELECT s.id, s.ereignis_utc, a.kennung, a.arbeitsweise FROM sitzung s JOIN agent a ON a.id = s.agent_id"
                " WHERE a.projekt_id = ? AND a.soll = 'an' AND s.zustand = 'aktiv' AND s.schluessel_datei IS NOT NULL"
                " AND s.ereignis = 'frei' AND s.ereignis_utc IS NOT NULL", (pid,)).fetchall():
            k = s["kennung"]
            frei_min = (jetzt - _sek(s["ereignis_utc"])) / 60
            if frei_min < min(LEERLAUF_MIN, leer_min) or kern.halt_gilt(con, pid, k) or herausnehmen.ist(con, pid, k):
                continue                                # A2095: ein Herausgenommener ist nicht „ohne Arbeit“
            if con.execute("SELECT 1 FROM empfang e JOIN nachricht n ON n.id = e.nachricht_id WHERE n.projekt_id = ?"
                           " AND e.agent = ? AND e.status = 'offen' AND n.zeit_utc > ? LIMIT 1", (pid, k, s["ereignis_utc"])).fetchone():
                continue                                # neue Post seit dem Halt: dafür gibt es Wecken und Stillstand – A2316: alte
                #                                         ungelesene Post zählt nicht (160–370 offene je Agent hielten den Leerlauf stumm)
            arbeit = freie_arbeit(con, pid, k)
            if arbeit:
                if frei_min < LEERLAUF_MIN:
                    continue
                n = _endstand(con, pid, k)
                if n:                                   # A2990: Schluss gemeldet, nichts Neues – nicht wecken, einmal an den Lead
                    e = _endstand_melden(con, pid, leer_an, k, n, arbeit)
                    if e:
                        ereignisse.append(e)
                    continue
                signatur = f"{k}:" + ",".join(f"{a['id']}/{a['status']}" for a in arbeit)
                letzt = con.execute("SELECT text FROM plan_ereignis WHERE projekt_id = ? AND art = ? AND substr(text, 1, ?) = ?"
                                    " ORDER BY id DESC LIMIT 1", (pid, LEERLAUF_AGENT, len(k) + 1, f"{k}:")).fetchone()
                if letzt and letzt["text"] == signatur:
                    continue                            # A2990: für dieselbe Liste schon geweckt – erst eine geänderte weckt wieder
                liste = "; ".join(f"A{a['id']} [{a['status']}] {a['titel'][:70]}" for a in arbeit[:ARBEIT_ZEIGEN])
                with db.schreiben(con):
                    db.einfuegen(con, "plan_ereignis", projekt_id=pid, zeit_utc=db.jetzt(), von="AMW", art=LEERLAUF_AGENT,
                                 text=signatur)
                    kern._posten(con, pid, "AMW", k, "meldung",
                                 f"Leerlauf: seit {int(frei_min)} min frei, Arbeit liegt vor – {liste}",
                                 text="Weiter mit der ersten – oder, wenn sie wirklich wartet: "
                                      f"amw aufgabe wartet {arbeit[0]['id']} --auf F…/A…/L…/Agent/Monitor:… – "
                                      f"oder, wenn du nicht weiterkommst, eine Übergabe-Notiz an den Lead (amw posten --an "
                                      f"{kern.lead(con, pid) or kern.ENTWICKLER} --aufgabe {arbeit[0]['id']} …)",
                                 aufgabe_id=arbeit[0]["id"])
                ereignisse.append(f"{k} benachrichtigt (Leerlauf, A{arbeit[0]['id']})")
            else:
                worauf = wartet_auf_entwickler(con, pid, k)
                if worauf:
                    if frei_min >= LEERLAUF_MIN:
                        entwickler.append(f"{k} ({', '.join(worauf)})")
                elif (leer_an and k != leer_an and s["arbeitsweise"] == "terminal" and frei_min >= leer_min
                      and not wartet_auf_eigenes(con, pid, k) and not _verteil_offen(con, pid, k)
                      and not _bekommt_paket(con, pid, k)):
                    leere.append((k, s["ereignis_utc"], frei_min))   # A1884: nichts zu tun → Lead wecken
        if leere:
            e = _leer_weckruf(con, pid, leer_an, leere)
            if e:
                ereignisse.append(e)
        lead = kern.lead(con, pid)
        if entwickler and lead:
            grenze = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(jetzt - ENTWICKLER_ZEILE_H * 3600))
            if not con.execute("SELECT 1 FROM nachricht WHERE projekt_id = ? AND von = 'AMW' AND kurz LIKE 'Leerlauf: warten auf %'"
                               " AND zeit_utc >= ?", (pid, grenze)).fetchone():
                with db.schreiben(con):
                    kern._posten(con, pid, "AMW", lead, "info",
                                 f"Leerlauf: warten auf {kern.entwickler_name(con, pid)} – " + "; ".join(entwickler))
                ereignisse.append("Lead: alles wartet auf den Entwickler")
    return ereignisse
