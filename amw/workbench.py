"""Workbench-Oberfläche: kleiner HTTP-Server auf 127.0.0.1, auf Wunsch auch fürs Heimnetz (→ doc/architektur.md).

Liefert eine Seite (seite() aus den Bausteinen in amw/workbench/, A2005) und eine JSON-Schnittstelle. Läuft als Faden im amw-dienst oder allein:
  python -X utf8 -m amw.workbench [--port 8780]
Sicherheit (Stufe 1): nur 127.0.0.1 – mit Einstellung „heimnetz“ (A1643) zusätzlich Geräte aus diesem privaten Bereich (zugelassen(),
host_ok(): Absender-IP im Bereich, Host/Origin nur localhost oder IP aus dem Bereich); Schreibwege nur mit dem Sitzungs-Schlüssel der Seite (X-AMW-Token, bei jedem
Serverstart neu) und passendem Host/Origin; nur parametrisierte Abfragen; die Seite setzt Text nur über textContent.
Schreibt ausschließlich über kern (als „Entwickler“).
"""
import argparse
import datetime
import json
import re
import os
import sys
import time
from http.server import BaseHTTPRequestHandler
from urllib.parse import parse_qs, urlparse

from . import aktionen, anfragezeit, db, einmal, herzschlag, kern, stand
from . import workbench_zugang
from .workbench_zugang import Server, heimnetz, host_ok, zugelassen  # noqa: F401 – Paket 2729: Zugang steht dort, die Namen bleiben hier
from .betrieb import speicher_frei_gb, speicher_grenze

STANDARD_PORT = 8780
HIER = os.path.dirname(os.path.abspath(__file__))
BAUSTEINE = os.path.join(HIER, "workbench")          # A2005: die Seite in Bausteinen – eine Quelle (F5386 A)


def _lesen(*teile):
    with open(os.path.join(BAUSTEINE, *teile), encoding="utf-8", newline="") as f:
        return f.read()


def texte(sprache):
    """A2005: die festen Texte einer Sprache aus texte/<sprache>.json – {Schlüssel: Text}, Reihenfolge wie in der Datei."""
    return json.loads(_lesen("texte", f"{sprache}.json"))


def _texte(sprache):
    """Die Sprachdatei als Teil des TEXTE-Objekts im Skript, wie es vorher von Hand stand: „  de: {", dann Zeilen mit
    „schluessel: "Text", …“, dann „  },“ (Schlüssel sind Bezeichner, die Texte JSON-Strings – gültiges JavaScript, gewohnt lesbar)."""
    teile = [f"{k}: {json.dumps(v, ensure_ascii=False)}" for k, v in texte(sprache).items()]
    zeilen = [", ".join(teile[i:i + 6]) + "," for i in range(0, len(teile), 6)]
    return f"  {sprache}: {{\n" + "".join(f"    {z}\n" for z in zeilen) + "  },\n"


def seite():
    """A2005: die ganze Seite aus amw/workbench/ – Gerüst (seite.html), Stil-Teile (stil/*.css), Sprachdateien (texte/de.json,
    texte/en.json) und Skript-Bausteine (skript/*.js), je Ordner in der Reihenfolge der Dateinamen. Ersetzt das frühere
    amw/workbench.html (verschoben, nicht gelöscht – Git behält sie); alle Leser holen die Seite nur hierüber."""
    def ordner(name):
        return "".join(_lesen(name, f) for f in sorted(os.listdir(os.path.join(BAUSTEINE, name))))
    skript = ordner("skript").replace("@@TEXTE_DE@@\n", _texte("de")).replace("@@TEXTE_EN@@\n", _texte("en"))
    return _lesen("seite.html").replace("@@STIL@@\n", ordner("stil")).replace("@@SKRIPT@@\n", skript)


HILFE = os.path.join(HIER, "hilfe")          # Bilder der Anleitungen in der Workbench (z. B. „Neues Projekt“)


def zeilen(cur):
    return [dict(r) for r in cur.fetchall()]


# --- Lesen ---------------------------------------------------------------------------------------

def altbestand_bis(con, pid):
    """Letzte Nachricht aus dem alten Bus (Übernahme); offene Empfänge davor zählen als Altbestand."""
    e = json.loads(con.execute("SELECT einstellungen FROM projekt WHERE id = ?", (pid,)).fetchone()[0] or "{}")
    return int(e.get("altbestand_bis", 0))


AUFGABE_IN_TEXT = re.compile(r"\bA(\d{3,5})\b")


def gerade(con, pid, kennung, sitzung_taetigkeit=None):
    """Was der Agent gerade macht – A1953: von der AMW abgeleitet (Lauf › Aufgabe › Meldung, eigene Angabe nur Ergänzung;
    amw/gerade.py). Rückgabe: (text, aufgabe_id, quelle). sitzung_taetigkeit wird nicht mehr gebraucht (bleibt für Aufrufer)."""
    g = gerade_daten(con, pid, kennung)
    return (g["text"], g["aufgabe"], g["quelle"]) if g else (None, None, None)


def gerade_daten(con, pid, kennung):
    """Felder für Kachel und Übersicht: gerade, gerade_aufgabe, gerade_quelle, gerade_seit, gerade_ergaenzung, gerade_puls,
    gerade_veraltet (A1953: jeder Wert mit Quelle und Alter)."""
    from . import gerade as _g
    return _g.ableiten(con, pid, kennung)


def gerade_felder(con, pid, kennung):
    g = gerade_daten(con, pid, kennung) or {}
    return {"gerade": g.get("text"), "gerade_aufgabe": g.get("aufgabe"), "gerade_quelle": g.get("quelle"),
            "gerade_seit": g.get("seit_utc"), "gerade_ergaenzung": g.get("ergaenzung"), "gerade_puls": g.get("puls_utc"),
            "gerade_veraltet": g.get("veraltet"), "gerade_gebaut": g.get("gebaut")}


def aktiv_felder(con, pid, kennung, s):
    """A2316 (Kernmotor): „arbeitet“ bzw. „still seit“ aus denselben echten Signalen wie verteilen.ruhig (verteilen.aktivitaet_agent;
    ohne git – zu teuer für den Takt der Seite). s = Zeile mit den Sitzungsfeldern (ereignis, ereignis_text, ereignis_utc, status_utc,
    letzter_puls_utc, gestartet_utc, zustand). still_lang: länger still als ruhe_min (Handlungsbedarf, Farbe)."""
    if not s or s["zustand"] != "aktiv":
        return {"aktiv_arbeitet": None, "aktiv_seit": None, "still_lang": False, "hook_fehlt": False}
    from . import verteilen
    t, _, arbeitet = verteilen.aktivitaet_agent(con, pid, kennung, s)
    t = max(x for x in (t, s["gestartet_utc"], "") if x is not None) or None
    hook = verteilen.hook_fehlt(con, pid, kennung, s)     # A2658: dann „Hook-Ereignisse fehlen – Hook prüfen“ statt „still“
    lang = bool(not arbeitet and not hook and t and (time.time() - verteilen.wartegrund._sek(t)) / 60 >= verteilen._ruhe_min(con, pid))
    return {"aktiv_arbeitet": arbeitet, "aktiv_seit": None if arbeitet else t, "still_lang": lang, "hook_fehlt": hook}


def _naechster_test(con, pid):
    from . import termine
    try:
        return termine.naechster_test(con, pid)
    except Exception:                    # Termine dürfen die Startseite nie verhindern
        return None


def daten_themen(con, pid):
    """Die Themen-Liste; A2200 (Marcel 27.11.): je Zeile, was sich an der wartenden Fassung gegenüber der Freigabe geändert hat
    (aenderung), und welcher Plan zu dem Thema auf den Menschen wartet (plan_wartet) – nach denselben Regeln wie die Zeile
    „Wartet auf dich“ (tore.stand), damit Zähler und Liste dieselbe Menge zeigen."""
    from . import planansicht, themen, tore
    liste = themen.liste(con, pid)
    mensch = {art: themen.freigabe_regel(con, pid, art) != "co+lead" for art in ("grob", "plan")}
    aus_plan = {}                                       # Lead P861: Meilenstein → Themen nur über echte Verweise – angelegt vom Plan-Ja
    for (text,) in con.execute("SELECT text FROM plan_ereignis WHERE projekt_id = ? AND art = 'thema_plan_ja'", (pid,)):
        try:
            e = json.loads(text or "{}")
            for v in (e.get("angelegt") or {}).values():
                if str(v).startswith("M") and str(v)[1:].isdigit():
                    aus_plan.setdefault(int(str(v)[1:]), set()).add(int(e["thema"]))
        except (ValueError, TypeError, KeyError):
            continue
    plaene = {}
    for m in tore._meilensteine(con, pid):
        if m["status"] != "geplant":
            continue
        was = ("grob" if mensch["grob"] and not m["grob"] else
               "plan" if mensch["plan"] and m["grob"] and m["pakete"] and not m["plan"] else None)
        if not was:
            continue
        th = {tid for a in planansicht._pakete(con, pid, m["id"]) for tid in themen.verweise(con, pid, a["id"])} | aus_plan.get(m["nr"], set())
        for tid in th:                                  # nie aus einem Textfund im Ziel („parallel zu TH177“)
            plaene.setdefault(tid, []).append({"was": was, "m": m["nr"], "titel": m["titel"]})
    for x in liste:
        frei = themen._freigegebener_text(con, x["id"], x["zustand"])
        neu = (themen._fassung(con, x["id"]) or {"text": ""})["text"] if frei else ""
        x["aenderung"] = _aenderung(frei["text"], neu) if frei else None
        x["plan_wartet"] = sorted(plaene.get(x["id"], []), key=lambda p: p["m"])
    return liste


def _aenderung(alt, neu, laenge=110):
    """Ein Satz, was sich geändert hat: die erste neue Zeile (sonst die erste gestrichene) und wie viele Stellen noch. None ohne Änderung."""
    zeilen = lambda s: [z.strip() for z in (s or "").splitlines() if z.strip()]
    a, n = zeilen(alt), zeilen(neu)
    dazu, weg = [z for z in n if z not in set(a)], [z for z in a if z not in set(n)]
    if not dazu and not weg:
        return None
    z = (dazu or weg)[0]
    return {"art": "neu" if dazu else "weg", "zeile": z if len(z) <= laenge else z[:laenge].rstrip() + "…",
            "mehr": max(len(dazu), len(weg)) - 1}                                    # eine geänderte Zeile ist eine Stelle


def daten_thema(con, pid, tid):
    from . import dokumente, themen
    s = themen.seite(con, pid, int(tid) if str(tid).isdigit() else tid)
    for d in s["dokumente"]:
        d["vorschau"] = dokumente.FORMATE.get(d["endung"], ("", "", "download"))[2]
    return s


def daten_listen(con, pid):
    """Arbeitslisten je Agent in Reihenfolge und der Pool (Workbench › Aufgaben › Listen, auch online)."""
    from . import arbeitsliste
    agenten = []
    for g in con.execute("SELECT kennung, rolle, fachgebiet FROM agent WHERE projekt_id = ? AND entfernt_utc IS NULL ORDER BY id", (pid,)).fetchall():
        l = arbeitsliste.liste(con, pid, g["kennung"])
        if l:
            agenten.append({"kennung": g["kennung"], "rolle": g["rolle"], "fachgebiet": g["fachgebiet"],
                            "liste": [{k: x[k] for k in ("id", "pos", "titel", "status", "gruende", "wartet_auf", "rang")} for x in l]})
    agenten.sort(key=lambda a: (a["rolle"] != "lead", (a["fachgebiet"] or "~").casefold()))
    eigene = arbeitsliste.liste(con, pid, kern.ENTWICKLER)          # „Deine Aufgaben“ – die Liste des Entwicklers zuerst
    if eigene:
        agenten.insert(0, {"kennung": kern.ENTWICKLER, "rolle": "entwickler", "name": kern.entwickler_name(con, pid),
                           "liste": [{k: x[k] for k in ("id", "pos", "titel", "status", "gruende", "wartet_auf", "rang")} for x in eigene]})
    return {"agenten": agenten, "pool": [{k: x[k] for k in ("id", "titel", "status", "agent", "einstufung")}
                                          for x in arbeitsliste.pool(con, pid)]}


VERWEIS = re.compile(r"\b([FDB])(\d{1,6})(?:\s*[–-]\s*\1?(\d{1,6}))?\b")


def verweise(*texte):
    """F/D/B-Nummern aus Titel und Auftrag, auch Bereiche „D94–D101“ (höchstens 30 je Bereich)."""
    aus = {"F": [], "D": [], "B": []}
    for m in VERWEIS.finditer(" ".join(t or "" for t in texte)):
        a = int(m.group(2))
        b = int(m.group(3)) if m.group(3) and 0 < int(m.group(3)) - a <= 30 else a
        for n in range(a, b + 1):
            if n not in aus[m.group(1)]:
                aus[m.group(1)].append(n)
    return aus


def fragen_stand(con, pid, aid, titel, auftrag):
    """Fragen zu einer Aufgabe (verknüpft, als Wartegrund oder im Text genannt) mit Stand – für Karte und Ansicht."""
    ids = verweise(titel, auftrag)["F"]
    ids += [r[0] for r in con.execute("SELECT id FROM frage WHERE projekt_id = ? AND aufgabe_id = ?", (pid, aid))]
    ids += [int(r[0][1:]) for r in con.execute("SELECT bezug FROM wartegrund WHERE aufgabe_id = ? AND bezug LIKE 'F%'", (aid,))
            if r[0][1:].isdigit()]
    aus = []
    for fid in dict.fromkeys(ids):
        f = con.execute("SELECT id, kurz, status, antwort_art, antwort, antwort_utc, geparkt_utc FROM frage WHERE id = ? AND projekt_id = ?",
                        (fid, pid)).fetchone()
        if f:
            aus.append(dict(f))
    return aus


def daten_aufgabe(con, pid, aid):
    """Eine Aufgabe ganz: Auftrag, Stand, Wartegründe, Verlauf, Fragen, Dokumente, Beschlüsse, Läufe, Prüfungen."""
    a = con.execute("SELECT a.*, b.titel AS bogen_titel FROM aufgabe a LEFT JOIN bogen b ON b.id = a.bogen_id"
                    " WHERE a.id = ? AND a.projekt_id = ?", (int(aid), pid)).fetchone()
    if not a:
        raise LookupError(f"A{aid} gibt es nicht")
    a = dict(a)
    from . import dokumente
    v = verweise(a["titel"], a["auftrag"])
    a["zustaendig"] = kern.zustaendig(con, pid, a["id"])
    a["wartegruende"] = zeilen(con.execute("SELECT art, bezug, angelegt_utc, angelegt_von, erledigt_utc, erledigt_durch FROM wartegrund"
                                           " WHERE aufgabe_id = ? ORDER BY id", (a["id"],)))
    a["fragen"] = fragen_stand(con, pid, a["id"], a["titel"], a["auftrag"])
    a["verlauf"] = list(reversed(zeilen(con.execute(        # die letzten 30 Nachrichten dazu, älteste zuerst
        "SELECT id, zeit_utc, von, art, kurz, substr(text, 1, 3000) AS text FROM nachricht WHERE projekt_id = ? AND aufgabe_id = ?"
        " ORDER BY id DESC LIMIT 30", (pid, a["id"])))))
    dok = zeilen(con.execute(
        "SELECT d.id, d.titel, d.art, d.online, v.endung FROM dokument d JOIN dokument_version v ON v.dokument_id = d.id"
        " AND v.nr = (SELECT max(nr) FROM dokument_version WHERE dokument_id = d.id) WHERE d.projekt_id = ? AND d.status != 'geloescht'"
        " AND ((d.bezug_art = 'aufgabe' AND d.bezug_id = ?) OR d.id IN (SELECT value FROM json_each(?))) ORDER BY d.id",
        (pid, a["id"], json.dumps(v["D"]))))
    for d in dok:
        d["vorschau"] = dokumente.FORMATE.get(d["endung"], ("", "", "download"))[2]
    a["dokumente"] = dok
    a["beschluesse"] = zeilen(con.execute(
        "SELECT id, stichwort, regel, status FROM beschluss WHERE projekt_id = ? AND (id IN (SELECT value FROM json_each(?))"
        " OR (',' || replace(replace(replace(coalesce(aufgabe_ids, ''), ' ', ''), '[', ''), ']', '') || ',') LIKE ?) ORDER BY id", (pid, json.dumps(v["B"]), f"%,{a['id']},%")))
    a["laeufe"] = zeilen(con.execute("SELECT id, agent, status, beschreibung, rc, start_utc, ende_utc FROM lauf WHERE aufgabe_id = ?"
                                     " ORDER BY id DESC LIMIT 10", (a["id"],)))
    a["pruefungen"] = zeilen(con.execute("SELECT id, pruefer, ergebnis, sha, bemerkung, ergebnis_utc FROM pruefung WHERE aufgabe_id = ?"
                                         " ORDER BY id DESC LIMIT 10", (a["id"],)))
    from .betrieb import ist_ersetzt                  # A2219: ersetzt ist ein eigener Anzeige-Zustand (grau), kein „rot“
    for p in a["pruefungen"]:
        if ist_ersetzt(p):
            p["ergebnis"] = "ersetzt"
    a["fuer_dich"] = a["agent"] == kern.ENTWICKLER
    from . import arbeitsliste                        # läuft beim Agenten gerade ein anderes Stück? (Knopf „Dazwischenschieben“)
    x = arbeitsliste.laufend(con, pid, a["agent"]) if a["status"] in ("wartet", "blockiert") else None
    a["laufend_id"] = x["id"] if x and x["id"] != a["id"] else None
    from . import aufwand                             # gemessener Verbrauch (A1611 E1, Näherung)
    a["verbrauch"] = aufwand.je_aufgabe(con, pid, a["id"])
    from . import messung                                 # A1844: Zeiten, erfasste Läufe, Lücken
    a["messung"] = messung.je_aufgabe(con, pid, a["id"])
    from . import empfehlung                          # Größe × Art → Modell/Denkaufwand, nur Empfehlung (A1611 E2)
    a["empfehlung"] = empfehlung.fuer_aufgabe(con, pid, a["id"])
    a["eingriffe"] = eingriffe_paket(con, pid, a)
    return a


def eingriffe_paket(con, pid, a):
    """A2159: was der Mensch an diesem Paket tun kann – nur lesend, die Grenzen rechnen die Eingriffe selbst. schieben: je Richtung
    {"geht", "art", "grund", "x"} (paket_schieben.moeglich); pruefpunkt: das offene Prüfpunkt-Paket dahinter (zum Wegnehmen);
    ist_pruefpunkt: dieses Paket ist selbst einer. None bei fertigen und verworfenen."""
    if a["status"] in ("fertig", "verworfen"):
        return None
    from . import paket_schieben, zwischenpruefung
    try:
        schieben = paket_schieben.moeglich(con, pid, a["id"])
    except kern.AmwFehler:
        schieben = None
    offen = zwischenpruefung.offene(con, pid)
    hinter = next((p["paket"] for p in offen if p["nach"] == a["id"]), None)
    ist_pp = any(p["paket"] == a["id"] for p in offen)
    wartet = None                                     # wer hinter einem neuen Prüfpunkt warten würde (A2102, lesend); leer: er hielte nichts auf
    if not hinter and not ist_pp and a["bogen_id"]:
        wartet = [x["id"] if isinstance(x, dict) else x for x in zwischenpruefung.wartende(con, pid, a["id"])["wartet"]]
    from . import parken                              # A2436: geparkt (mit Grund) und ein Lauf, der beim Parken weiterläuft
    geparkt = parken.geparkte_aufgaben(con, pid).get(a["id"])
    return {"schieben": schieben, "pruefpunkt": hinter, "ist_pruefpunkt": ist_pp, "pruefpunkt_wartet": wartet,
            "geparkt": geparkt, "lauf": parken.lauf_des_pakets(con, pid, a["id"])}


# Was jede Sicht zeigt – ändert sich hier etwas (neue Zeile, neuer Stand), zeichnet die Workbench die offene Sicht neu.
# Start und Betrieb laden ohnehin alle 15 s; Einstellungen nie von selbst (dort tippt man). Kind-Tabellen über ihr Projekt.
_STAND_QUELLEN = {
    "frage": "frage WHERE projekt_id = :p",
    "frage_verlauf": "frage_verlauf x JOIN frage f ON f.id = x.frage_id WHERE f.projekt_id = :p",
    "aufgabe": "aufgabe WHERE projekt_id = :p",
    "abhaengigkeit": "abhaengigkeit x JOIN aufgabe a ON a.id = x.nach WHERE a.projekt_id = :p",
    "pruefung": "pruefung WHERE projekt_id = :p",
    "lauf": "lauf WHERE projekt_id = :p",
    "bogen": "bogen WHERE projekt_id = :p",
    "spezifikation": "spezifikation x JOIN bogen b ON b.id = x.bogen_id WHERE b.projekt_id = :p",
    "risiko": "risiko WHERE projekt_id = :p",
    "rueckblick": "rueckblick WHERE projekt_id = :p",
    "plan_ereignis": "plan_ereignis WHERE projekt_id = :p",
    "termin": "termin WHERE projekt_id = :p",
    "nachricht": "nachricht WHERE projekt_id = :p",
    "beschluss": "beschluss WHERE projekt_id = :p",
    "regel": "regel WHERE projekt_id = :p",
    "wortlaut": "wortlaut WHERE projekt_id = :p",
    "notiz": "notiz WHERE projekt_id = :p",
    "thema": "thema WHERE projekt_id = :p",
    "thema_fassung": "thema_fassung x JOIN thema t ON t.id = x.thema_id WHERE t.projekt_id = :p",
    "dokument": "dokument WHERE projekt_id = :p",
    "dokument_version": "dokument_version x JOIN dokument d ON d.id = x.dokument_id WHERE d.projekt_id = :p",
    "release": "release WHERE projekt_id = :p",
}
STAND_SICHTEN = {
    "fragen": ("frage", "frage_verlauf", "dokument"),
    "termine": ("termin", "bogen"),                                                                                    # A2018
    "planung": ("bogen", "aufgabe", "abhaengigkeit", "spezifikation", "risiko", "rueckblick", "plan_ereignis", "termin", "frage"),
    "projektweg": ("bogen", "aufgabe", "abhaengigkeit", "plan_ereignis", "frage", "thema", "thema_fassung", "lauf"),   # A2033
    "verlauf": ("nachricht", "aufgabe", "lauf", "pruefung", "beschluss"),
    "wissen": ("beschluss", "regel", "wortlaut", "notiz", "thema", "thema_fassung"),
    "dokumente": ("dokument", "dokument_version"),
    "releases": ("release",),
    "ablauf": ("aufgabe", "abhaengigkeit", "pruefung", "lauf", "release", "plan_ereignis"),                          # A2564
    "teamchat": ("nachricht",),
    "nachrichten": ("nachricht",),   # A1844 (TL #28701): neue Nachrichten erscheinen ohne Seitenwechsel; eigenes „gelesen“
                                     # ändert nur empfang und zeichnet die Seite darum nicht neu (Klick und Neuzeichnen kreuzten sich)
}


def stand_je_sicht(con, pid):
    """Änderungs-Stempel je Sicht: jüngste Änderung und Anzahl der Zeilen ihrer Tabellen (Anzahl: auch Löschen zählt)."""
    teile = {t: con.execute(f"SELECT coalesce(max({'x.' if ' x ' in q else ''}geaendert_utc), '') || '/' || count(*) FROM {q}",
                            {"p": pid}).fetchone()[0] for t, q in _STAND_QUELLEN.items()}
    return {s: ";".join(teile[t] for t in tabellen) for s, tabellen in STAND_SICHTEN.items()}


INFO_ABLAGE_H = 24


def _ablage_grenze(con, pid):
    import json as _j
    import time as _t
    r = con.execute("SELECT einstellungen FROM projekt WHERE id = ?", (pid,)).fetchone()
    try:
        h = float(_j.loads(r[0] or "{}").get("info_ablage_h", INFO_ABLAGE_H)) if r else INFO_ABLAGE_H
    except ValueError:
        h = INFO_ABLAGE_H
    return _t.strftime("%Y-%m-%dT%H:%M:%SZ", _t.gmtime(_t.time() - h * 3600))


def _uebersicht(con, pid, gesund):
    """A1657, ab A2006 knapp: der Zustand des Dienstes (Kopfzeile) und die Kosten heute (Projektdetails im Leitstand). Was die
    Karten „Läuft gerade“, „Stand“ und „Zustand“ brauchten (Meilensteine, Pakete ohne Meilenstein, Läufe, Synchronisierung),
    fällt mit ihnen weg – das zeigt der Leitstand aus /api/leitstand, die Synchronisierung steht unter Betrieb."""
    try:
        from . import statusline
        v = statusline.verbrauch_tage(con, pid, 1)
        kosten = round(sum(t.get(v["tage"][-1], 0.0) for t in v["agenten"].values()), 2)
    except Exception:
        kosten = None
    teile = {g["teil"]: g for g in gesund["teile"]}
    return {"kosten_heute": kosten, "dienst": teile.get("hauptschleife", {}).get("zustand")}


def _themen_fuer_dich(con, pid):
    """A1896: Themen, die auf den Menschen warten – unter „Für dich“, springt zum Thema (F5355 A)."""
    try:
        from . import themen
        return themen.fuer_dich(con, pid)
    except Exception:
        return []


PW_FREIGABEN = ("grob", "start", "abnahme", "aufgabe", "pruefpunkt")   # A2389: früher nur unter „Für dich“
# A2513 (B3014): in welchem Schritt des Projektwegs ein Ding der Menüzahl wartet – „wartet auf dich (n)“ an der Schrittzeile
PW_SCHRITT_DER_ART = {"grob": "grob", "start": "fein", "plan": "fein", "abnahme": "abschluss",
                      "aufgabe": "umsetzung", "pruefpunkt": "umsetzung"}


def _projektweg_dinge(con, pid, wartet, themen_dich, fd=None, ms_ae=()):
    """A2018 (TH156): was die Zahl am Menüpunkt Projektweg zählt – jedes Ding einmal und nur, was der Mensch tun muss: seine Themen,
    vorgelegte Spezifikationen (wenn nicht der Lead sie freigibt), Pläne, für die er verantwortlich ist, und seine eigenen Aufgaben ohne
    geparkte. Entwürfe zählen nicht, auch keine zurückgestellten (A2118). Aus Daten, die die Startseite ohnehin lädt.
    A2389 (B2967 Punkt 6, Lead #39350): dazu alles, was bisher unter „Für dich“ stand und jetzt an seiner Stelle wartet – Grobplan,
    Plan-Änderung, Meilenstein-Start und fertiger Plan (Feinplanung), Abnahme, Urteil, Prüfpunkt (fd: fuer_dich.sammeln).
    A2513: {Ding: Schritt} – das erste Vorkommen bestimmt den Schritt (eine eigene Aufgabe ist Umsetzung, auch wenn „Für dich“ sie nennt);
    A2936 (TH200 C5): Fragen des Planers zählen nur am Menü „Fragen“ (dort stehen sie als echte Fragen), nicht hier.
    A2861: ms_ae (projektweg_seite.ms_aenderungen) – eigene Änderungen an einem Meilenstein nach der Prüfung, je eins im Grobplan."""
    lead_frei = bool(wartet["spezifikationen"]) and kern.projekt_wahl(con, pid, "spec_frei") == "lead" and kern.lead(con, pid)
    dinge: dict[tuple, str] = {} if lead_frei else {("S", x["bogen_id"], x["teil"]): "fein" for x in wartet["spezifikationen"]}
    for a in wartet["plaene"] + [a for a in wartet["eigene"] if a.get("einstufung") != "geparkt"]:
        dinge.setdefault(("A", a["id"]), "umsetzung")
    for x in themen_dich or []:                       # A2860: „wartet auf dich“ trägt im Projektweg den Knopf Freigeben (themen.handlungen) –
        if x["status"] == "dich":                     # dieselbe Quelle wie der Knopf, auch wenn laut Einstellung Co und Lead freigeben
            dinge.setdefault(("TH", x["id"]), "konzept")
    for e in (fd or {}).get("eintraege") or []:
        if e["art"] in PW_FREIGABEN or (e["art"] == "plan" and (e.get("ziel") or {}).get("sicht") == "projektweg"):
            k = str(e["id"])
            spec = e["art"] == "plan" and re.fullmatch(r"M\d+-(\w+)", k)   # A2863: eine Spezifikation (M<nr>-<teil>) springt jetzt auch in den
            dinge.setdefault(("A", int(k[1:])) if k[:1] == "A" and k[1:].isdigit()       # Projektweg – dasselbe Ding wie oben (Bogen, Teil)
                             else ("S", e["ziel"]["nr"], spec[1]) if spec else (e["art"], k), PW_SCHRITT_DER_ART[e["art"]])
    for x in (fd or {}).get("abnahmen_bei_dir") or []:   # A2570: auch „Prüfung fehlt/ging nicht“, wenn die Zeile „wartet auf dich“ sagt
        dinge.setdefault(("abnahme", f"M{x['nr']}"), "abschluss")
    for x in ms_ae:                                    # A2861: eigene Änderung an einem Meilenstein, geprüft – Ja/Verwerfen an seiner Zeile
        if x["stand"] != "prueft":
            dinge.setdefault(("ms_aenderung", x["aenderung"], x["bogen"]), "grob")
    return dinge


def _projektweg_zahl(con, pid, wartet, themen_dich, fd=None):
    """Die Zahl am Menüpunkt Projektweg (A2018) – die Summe von „wartet auf dich (n)“ an den Schrittzeilen (A2513)."""
    return len(_projektweg_dinge(con, pid, wartet, themen_dich, fd))


def _pw_meilensteine(con, pid, dinge):
    """A2705 (Nachtrag A2513): jedes Ding der Menüzahl trägt seinen Meilenstein – aus derselben Liste wie pw_dich (TH156 Regel 8).
    Aufgabe (eigene, Plan, Urteil, Prüfpunkt) → ihr bogen_id; Spezifikation → ihr Bogen; Abnahme M<nr> → der Bogen mit der Nummer.
    Eine Aufgabe in einem noch nicht laufenden Meilenstein (geplant) wartet in der Feinplanung, nicht in der Umsetzung.
    Rückgabe: (dinge mit berichtigtem Schritt, {Schritt: {str(bogen): ["A12", …]}}) – Summe = Zahl am Menü."""
    aids = [k[1] for k in dinge if k[0] == "A"]
    bogen = {}
    if aids:
        bogen = {r[0]: (r[1], r[2]) for r in con.execute(
            f"SELECT a.id, a.bogen_id, b.status FROM aufgabe a LEFT JOIN bogen b ON b.id = a.bogen_id WHERE a.id IN ({','.join('?' * len(aids))})", aids)}
    nr = {}
    if any(k[0] == "abnahme" for k in dinge):
        nr = {f"M{r[1]}": r[0] for r in con.execute("SELECT id, nr FROM bogen WHERE projekt_id = ?", (pid,))}
    aus, je = {}, {}
    for k, schritt in dinge.items():
        b = None
        if k[0] == "A":
            b, st = bogen.get(k[1], (None, None))
            if schritt == "umsetzung" and st == "geplant":
                schritt = "fein"
        elif k[0] == "S":
            b = k[1]
        elif k[0] == "abnahme":
            b = nr.get(k[1])
        elif k[0] == "ms_aenderung":                  # A2861: die Änderung gehört zu ihrem Meilenstein
            b = k[2]
        aus[k] = schritt
        if b is not None:
            je.setdefault(schritt, {}).setdefault(str(b), []).append(f"A{k[1]}" if k[0] == "A" else "-".join(str(x) for x in k))
    return aus, je


def _nur_entscheidungen(con, pid, dinge):
    """A2725 (Marcel 09.12. 02:08: „Wenn da eine Info ist, heißt das, ich muss eine Entscheidung treffen“): eine Aufgabe zählt nur, wenn
    eine offene Frage an den Entwickler zu ihr steht oder ihr Freigabe-/Abnahme-Eintrag gilt, weil sie auf nichts anderes mehr wartet
    (wartegrund.entscheidung). Wartet sie noch auf ein Paket, einen Lauf, einen Agenten – oder auf den Entwickler ohne Frage –, zählt
    sie nicht. Rückgabe: (dinge ohne diese, {"A12": F-Nummer})."""
    from . import wartegrund
    lage = wartegrund.entscheidung(con, pid, [k[1] for k in dinge if k[0] == "A"])
    frage = {f"A{a}": w for a, (z, w) in lage.items() if z == "frage"}
    # A2860 (Marcel 12.12.): jede Entscheidung zählt an EINER Stelle – steht eine Frage dahinter, zählt sie bei „Fragen“, nicht hier
    return {k: v for k, v in dinge.items() if k[0] != "A" or lage[k[1]][0] == "eintrag"}, frage


def _je_schritt(dinge):
    """A2513: {Schritt: Anzahl} für „wartet auf dich (n)“ – zusammen genau die Zahl am Menü."""
    aus = {}
    for s in dinge.values():
        aus[s] = aus.get(s, 0) + 1
    return aus


def _pruefpunkte(con, pid):
    """A2096: die offenen Prüfpunkte mit Zustand (packt | wartet_mensch | zurueck) und den Paketen, die warten."""
    from . import zwischenpruefung
    try:
        return zwischenpruefung.uebersicht(con, pid)
    except Exception as e:                                     # noqa: BLE001 – die Startdaten gehen auch ohne, aber nicht still
        import logging
        logging.getLogger("amw.workbench").warning("Prüfpunkte: %s: %s", type(e).__name__, e)
        return []


def _aufgaben_zur_abnahme(con, pid):
    """A1939 (K3): Aufgaben, die an einem Urteil hängen und bereit sind – unter „Für dich“, ein Ja genügt."""
    try:
        from . import urteil
        return urteil.zur_abnahme(con, pid)
    except Exception:
        return []


def _startvorschlaege(con, pid):
    """A1867: „X starten?“ unter „Für dich“ – nie eine Ansicht kaputt machen, wenn etwas fehlt."""
    try:
        from . import steuerung
        return steuerung.startvorschlaege(con, pid)
    except Exception:
        return []


def daten_leitstand(con, pid):
    """A2006: der Leitstand (Startseite) – Fortschritt, Zuletzt, Jetzt, Als Nächstes, Entscheidungen, Zeitplan (leitstand_daten).
    Eigener Abruf, nicht in /api/start: die Prognose ist zu teuer für den 15-s-Takt; die Seite holt ihn beim Zeichnen."""
    from . import leitstand_daten
    return leitstand_daten.daten(con, pid)


def daten_leitstand_system(con, pid):
    """A2235 (Leitstand v4): die neuen Bausteine (Statuszeile, Sync, Version, Protokoll, Warten, Plätze, Abschluss,
    Kosten) – eigener Abruf mit eigener Obergrenze, damit /api/leitstand bei höchstens 60 Abfragen bleibt (leitstand.system)."""
    from . import leitstand
    return leitstand.system(con, pid)


def _testlauf(con, pid):
    """A2385: nur der laufende Gesamtlauf (Fortschritt aus der Ausgabe) – die Seite fragt das alle 10 s, solange er läuft."""
    from . import leitstand_amw
    return leitstand_amw.testlauf(con, pid)


def _start_rechnen(con, pid):
    """A2154: der rechnende Teil von /api/start (Zeitklasse „minute“) – alles aus der Datenbank, dazu Uhr, Dateien, Prozesse."""
    gesund = herzschlag.gesundheit()
    alt = altbestand_bis(con, pid)
    agenten = zeilen(con.execute(
        "SELECT g.kennung, g.rufname, g.rolle, g.fachgebiet, coalesce(g.arbeitsweise, 'terminal') AS arbeitsweise, g.soll, g.zustaendig,"
        " (g.arbeitsweise = 'chat') AS chat, (coalesce(g.arbeitsweise, 'terminal') = 'terminal' AND g.ordner IS NOT NULL AND g.ordner != '') AS startbar, s.zustand, s.letzter_puls_utc, s.gestartet_utc, s.taetigkeit,"
        " s.taetigkeit_utc, s.ereignis, s.ereignis_text, s.ereignis_utc, s.kontext_prozent, s.limit_5h, s.limit_5h_reset_utc, s.limit_7t, s.limit_7t_reset_utc, s.kosten_usd, s.modell, s.denkstufe, s.status_utc,"
        " (SELECT count(*) FROM empfang e JOIN nachricht n ON n.id = e.nachricht_id JOIN nachricht_art k ON k.art = n.art"
        "   WHERE e.agent = g.kennung AND n.projekt_id = g.projekt_id AND e.status = 'offen' AND n.id > :alt"
        "   AND " + kern.WECKT_SQL + ") AS offen,"       # nur was weckt (Infos zählen nicht)
        " (SELECT count(*) FROM empfang e JOIN nachricht n ON n.id = e.nachricht_id"
        "   WHERE e.agent = g.kennung AND n.projekt_id = g.projekt_id AND e.status = 'offen' AND n.id <= :alt) AS offen_alt,"
        " (SELECT kurz FROM nachricht WHERE projekt_id = g.projekt_id AND von = g.kennung ORDER BY id DESC LIMIT 1) AS zuletzt,"
        " (SELECT zeit_utc FROM nachricht WHERE projekt_id = g.projekt_id AND von = g.kennung ORDER BY id DESC LIMIT 1) AS zuletzt_utc"
        " FROM agent g LEFT JOIN sitzung s ON s.id = (SELECT max(id) FROM sitzung WHERE agent_id = g.id)"
        " WHERE g.projekt_id = :p AND g.entfernt_utc IS NULL ORDER BY g.id", {"p": pid, "alt": alt}))
    co_k = kern.co_entwickler(con, pid)
    from . import herausnehmen
    heraus = herausnehmen.stand(con, pid)
    for a in agenten:
        from . import arbeitsliste                                        # Arbeitsliste: Länge und was in Arbeit ist
        l = stand.teil(con, pid, f"arbeitsliste:{a['kennung']}", lambda c, p, k=a["kennung"]: arbeitsliste.liste(c, p, k))   # A2158
        a["liste_n"], a["liste_lauf"] = len(l), next((x["pos"] for x in l if x["status"] == "laeuft"), None)
        boegen, gefuehrt = kern.fuehrt(con, pid, a["kennung"])          # Federführung auf der Kachel
        a["fuehrt"] = [f"M{b['nr']}" for b in boegen] + [f"A{x['id']}" for x in gefuehrt]
        a.update(gerade_felder(con, pid, a["kennung"]))                  # A1953: abgeleitet, mit Quelle und Alter
        a.update(aktiv_felder(con, pid, a["kennung"], a))                 # A2316: arbeitet / still seit
        a["in_arbeit"] = next((x["id"] for x in l if x["status"] == "laeuft"), None)   # A2385: Paket in Arbeit (geparkt/pool zählt nicht)
        a["still_lang"] = bool(a["still_lang"] and a["in_arbeit"])       # A2385 (W2563): still nur mit Arbeit
        a["gerade_geparkt"] = bool(a.get("gerade_aufgabe")) and a.get("gerade_aufgabe") not in {x["id"] for x in l}
        a["wartet"] = [{"aufgabe": r["aufgabe_id"], "auf": r["auf"]} for r in con.execute(   # Wartegründe auf der Kachel
            "SELECT w.aufgabe_id, group_concat(w.bezug, ', ') AS auf FROM wartegrund w JOIN aufgabe x ON x.id = w.aufgabe_id"
            " WHERE x.projekt_id = ? AND x.agent = ? AND x.status IN ('wartet', 'blockiert') AND x.einstufung = 'aktiv'"
            " AND w.erledigt_utc IS NULL GROUP BY w.aufgabe_id ORDER BY w.aufgabe_id LIMIT 2", (pid, a["kennung"]))]
        # Pfeile im Team-Baum und „wartet auf dich“: wer wartet auf wen (Agent/Mensch). Nur aktive Aufgaben – ein alter Grund
        # „Entwickler“ an einer Aufgabe im Eingang oder geparkt zeigte „wartet auf dich“, obwohl der Agent auf den TL wartete
        # (A1860, Marcel W2356); eine Frage an den Menschen zählt als „Entwickler“.
        a["wartet_auf"] = sorted({kern.ENTWICKLER if r["art"] == "frage" else r["bezug"] for r in con.execute(
            "SELECT w.art, w.bezug FROM wartegrund w JOIN aufgabe x ON x.id = w.aufgabe_id WHERE x.projekt_id = ? AND x.agent = ?"
            " AND x.status IN ('wartet', 'blockiert') AND x.einstufung = 'aktiv' AND w.erledigt_utc IS NULL"
            " AND (w.art IN ('agent', 'entwickler') OR (w.art = 'frage' AND EXISTS (SELECT 1 FROM frage f WHERE 'F' || f.id = w.bezug"
            " AND f.an = 'entwickler' AND f.status = 'offen')))", (pid, a["kennung"]))})
        l = con.execute("SELECT * FROM lauf WHERE projekt_id = ? AND agent = ? AND status = 'angemeldet' ORDER BY id LIMIT 1",
                        (pid, a["kennung"])).fetchone()
        from . import betrieb
        a["warteplatz"] = betrieb.warteposition(con, pid, l) if l else None   # Lauf in der Schlange des Rechners: Platz, auf wen
        a["heraus"] = heraus.get(a["kennung"])                           # A2095: {"von", "seit_utc", "laufendes", "stueck", "grund"} oder None
        a["co"] = a["kennung"] == co_k                                   # A2019 (W2482): angezeigt als „Co-Entwickler“
    # Lead zuerst, gleiche Fachgebiete nebeneinander, sonst in der angelegten Reihenfolge
    agenten.sort(key=lambda a: (a["rolle"] != "lead", (a["fachgebiet"] or "~").casefold()))
    fragen = zeilen(con.execute(           # nachtraege: ungelesene Nachträge im Verlauf der Frage (stehen dort, nicht doppelt)
        "SELECT f.id, f.kurz, f.von, f.zeit_utc, f.blockiert, (SELECT count(*) FROM frage_verlauf v JOIN empfang e"
        "   ON e.nachricht_id = v.nachricht_id AND e.agent = :e AND e.status = 'offen' WHERE v.frage_id = f.id) AS nachtraege"
        " FROM frage f WHERE f.projekt_id = :p AND f.an = 'entwickler' AND f.status = 'offen' AND f.geparkt_utc IS NULL"
        " ORDER BY f.blockiert DESC, f.id ASC LIMIT 20", {"p": pid, "e": kern.ENTWICKLER}))   # A1990: älteste zuerst (fehlen sonst)
    fragen = [_ueber_lead(con, pid, f) for f in fragen]                 # A2021: weitergeleitet fragt der Lead
    fragen_anzahl = con.execute("SELECT count(*) FROM frage WHERE projekt_id = ? AND an = 'entwickler' AND status = 'offen'"
                                " AND geparkt_utc IS NULL", (pid,)).fetchone()[0]   # A1993: alle offenen, nicht nur die geladenen 20
    from . import fragentopf                # A1990 (K10): blockiert auch, wenn ein Agent an ihr hängt und sonst nichts hat
    for f in fragen:
        f["blockiert"] = 1 if f["blockiert"] or fragentopf.blockiert(con, pid, f["id"]) else 0
    an_dich = zeilen(con.execute(           # ohne Nachträge zu offenen Fragen – die zeigt die Frage selbst (geparkte nicht)
        f"SELECT n.id, n.zeit_utc, n.von, n.art, n.kurz, n.text, n.antwort_auf, n.bis, {ZAEHLT} AS zaehlt FROM empfang e JOIN nachricht n"
        " ON n.id = e.nachricht_id WHERE n.projekt_id = ? AND e.agent = ? AND e.status != 'erledigt'"
        " AND n.id NOT IN (SELECT v.nachricht_id FROM frage_verlauf v WHERE v.nachricht_id IS NOT NULL)"   # Fragen und Nachträge: nur unter „Fragen“ (A1629)
        " ORDER BY n.id DESC LIMIT 30", (pid, kern.ENTWICKLER)))
    # info ohne Bezug, älter als info_ablage_h: eingeklappt unter „Ältere Infos“, zählt nicht mehr (Fehlerbericht Punkt 1c)
    ablage = _ablage_grenze(con, pid)
    for n in an_dich:
        n["abgelegt"] = n["art"] == "info" and not n["bis"] and n["zeit_utc"] < ablage
    from . import steuerung as _st                     # „Sichern & beenden“ ist ein Halt mit Frist – steht unter "ende", nicht als Halt
    halte = [dict(s) for s in kern.aktive_sperren(con, pid, art="halt") if not (s["bis_utc"] and s["text"].startswith(_st.ENDE_TEXT))]
    zaehler = dict(con.execute(
        "SELECT"
        " (SELECT count(*) FROM frage WHERE projekt_id = :p AND an = 'entwickler' AND status = 'offen'"
        "   AND geparkt_utc IS NULL) AS fragen,"
        " (SELECT count(*) FROM aufgabe WHERE projekt_id = :p AND status IN ('wartet','laeuft','blockiert')"
        "   AND einstufung IN ('aktiv','keine_prio')) AS offen,"
        " (SELECT count(*) FROM aufgabe WHERE projekt_id = :p AND einstufung = 'geparkt'"
        "   AND status NOT IN ('fertig','verworfen')) AS geparkt,"
        " (SELECT count(*) FROM beschluss WHERE projekt_id = :p AND status = 'gilt') AS beschluesse,"
        " (SELECT count(*) FROM regel WHERE projekt_id = :p) AS regeln,"
        " (SELECT count(*) FROM release WHERE projekt_id = :p) AS releases", {"p": pid}).fetchone())
    zaehler["an_dich"] = sum(1 for n in an_dich if n["zaehlt"])          # A2108
    zaehler["nachrichten"] = an_dich_zahl(con, pid)       # Menü: nur das oben gewählte Projekt (Marcel 13.11., B2691)
    from . import planung
    try:
        planung_wartet = planung.freigaben_offen(con, pid)
        for a in planung_wartet["eigene"]:            # Fragen dazu (im Titel/Auftrag genannt): „alle beantwortet“ auf der Karte
            f = fragen_stand(con, pid, a["id"], a["titel"], a.get("auftrag"))
            a["fragen_n"], a["fragen_offen"] = len(f), sum(1 for x in f if x["status"] == "offen")
            a.pop("auftrag", None)
    except Exception:
        planung_wartet = {"spezifikationen": [], "plaene": [], "eigene": []}
    themen_dich = stand.teil(con, pid, "themen_fuer_dich", _themen_fuer_dich)                       # A2158: nur Datenbank
    fd = stand.teil(con, pid, "fuer_dich", _fuer_dich, "viertel")                               # A2389: auch die Zahl am Projektweg
    from . import projektweg_seite
    pw_dinge = _projektweg_dinge(con, pid, planung_wartet, themen_dich, fd, projektweg_seite.ms_aenderungen(con, pid))   # A2861
    pw_dinge, pw_frage = _nur_entscheidungen(con, pid, pw_dinge)   # A2725: nur, was wirklich auf eine Entscheidung des Menschen wartet
    zaehler["projektweg"] = len(pw_dinge)                     # A2018: Menüzahl (Freigaben und Themen)
    pw_dinge, pw_ms = _pw_meilensteine(con, pid, pw_dinge)    # A2705: je Ding sein Meilenstein, dieselbe Liste
    from . import hook, ueberwachung
    try:
        unangemeldet = hook.unangemeldet(con, pid)     # laufende Agenten-Sitzungen, die der Wächter nicht wecken kann
    except Exception:
        unangemeldet = []
    try:
        warnungen = ueberwachung.warnungen(con, pid)   # Server aus, Weckruf unbeantwortet, Lauf überfällig
    except Exception:
        warnungen = []
    from . import schirm, steuerung
    sz = schirm.zustand(con)
    kurz = schirm.kurz_da_bis() if sz["frei"] else None   # A1746: „Ich bin kurz da“ (Symbol im Infobereich)
    sz["kurz_da_bis_utc"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(kurz)) if kurz else None
    sz["laeufe"] = zeilen(con.execute("SELECT id, agent, status, beschreibung FROM lauf WHERE projekt_id = ? AND schirm = 1"
                                      " AND status IN ('laeuft', 'angemeldet') ORDER BY id", (pid,)))
    ende = [{"kennung": e["kennung"], "bis_utc": e["bis_utc"]} for e in steuerung.ende_offen(con, pid)]   # „Sichern & beenden“ läuft
    from . import arbeitsliste, betrieb                # Auslastung des Rechners: Läufe aller Projekte, nur als Zahlen; Eingang
    return {"rechner": betrieb.auslastung(con, pid), "agenten": agenten, "fragen": fragen, "fragen_anzahl": fragen_anzahl, "an_dich": an_dich, "eingang": len(arbeitsliste.pool(con, pid)), "halt": halte, "ende": ende, "zaehler": zaehler,
            "unangemeldet": unangemeldet, "warnungen": warnungen, "planung_wartet": planung_wartet, "schirm": sz,
            "uebersicht": _uebersicht(con, pid, gesund),
            "eck": _eck(con, pid, [g["teil"] for g in gesund["teile"] if g["zustand"] == "rot"], halte),   # A2214 (W2500): Zustand und Wochenverbrauch
            "naechster_test": _naechster_test(con, pid), "stand": stand.teil(con, pid, "stand_je_sicht", stand_je_sicht),
            "startvorschlaege": stand.teil(con, pid, "startvorschlaege", _startvorschlaege, "viertel"),   # A2158: „Nicht jetzt“ in Stunden
            "themen_fuer_dich": themen_dich,
            "pw_dich": _je_schritt(pw_dinge),   # A2513: „wartet auf dich (n)“ je Schritt – Summe = Zahl am Menü
            "pw_frage": pw_frage,               # A2725: {"A12": F-Nummer} – „Entscheiden“ öffnet genau diese Frage
            "pw_dich_ms": pw_ms,                # A2705: {Schritt: {Bogen: [Dinge]}} – „wartet auf dich (n)“ an der Meilenstein-Zeile
            "fuer_dich": fd,   # A2158: „läuft“ bis LAEUFT_H, git-Stand; A2113: der EINE Ort (fuer_dich.sammeln, A2142) – Karte und Zahl
            "aufgaben_zur_abnahme": _aufgaben_zur_abnahme(con, pid), "pruefpunkte": _pruefpunkte(con, pid),
            "bogen_nr": {str(r[0]): r[1] for r in con.execute("SELECT id, nr FROM bogen WHERE projekt_id = ?", (pid,))},   # A2089: intern → Projektnummer
            **_nummern_karte(con, pid)}


def _start_jetzt(con, pid):
    """A2154: was /api/start bei jedem Abruf frisch liest (Zeitklasse „abruf“, ohne Rechnung): Version, Einstellungen, Kontingent
    (eigener 60-s-Merker), Zustand des Dienstes, Arbeitsspeicher, Uhr."""
    from . import __version__
    from . import einstellungen as _e, waechter
    gesund = herzschlag.gesundheit()
    frei, gesamt = speicher_frei_gb()
    p = waechter.pause_fuer(con, pid)                # A2989: der Schalter in der Kopfleiste – Pause dieses Projekts (hand) oder des PCs (pc)
    return {"version": __version__, "sprache_vorgabe": sprache_vorgabe(), "heimnetz": _e.wert("heimnetz") or None,
            "pause": {"lage": "hand" if p.get("art") == "hand" else "pc", "grund": p.get("grund"), "bis": p.get("bis")} if p else None,
            "token": _token_lage(con), "dienst_rot": [g["teil"] for g in gesund["teile"] if g["zustand"] == "rot"],
            "speicher": {"frei": frei, "gesamt": gesamt}, "zeit": db.jetzt()}


def daten_start(con, pid):
    """/api/start, frisch gerechnet (Schalter „Stand: aus“, Synchronisierung). Über die Route liest die Seite den fertigen Stand."""
    return {**_start_rechnen(con, pid), **_start_jetzt(con, pid)}


# A2154: die Ansichten aus Bausteinen (amw/stand.py, Format D2667). A2158: die Ansichten bleiben im Minutentakt; ihre teuren Teile
# merkt stand.teil() über die Minute hinweg (fest = nur Datenbank, viertel, tag) – an der Kopie geprüft (Uhr verstellt, Quelltext).
stand.baustein("start", "rechnen", zeit="minute", teil=True)(lambda con, pid: _start_rechnen(con, pid))
stand.baustein("start", "jetzt", zeit="abruf", teil=True)(lambda con, pid: _start_jetzt(con, pid))
stand.baustein("leitstand", "daten", zeit="minute", teil=True)(lambda con, pid: daten_leitstand(con, pid))
stand.baustein("leitstand_system", "system", zeit="minute", teil=True)(lambda con, pid: daten_leitstand_system(con, pid))
# A2155 (D1834 §6 Paket 4): Planung und Projektweg aus dem Stand – je eine ganze Ansicht, „minute“ wie der Leitstand (Datum heute,
# Prognose ab jetzt, Wochenlimit, Zeitfenster der KI, Dauer laufender Planer); feiner geschnitten wird in A2158.
stand.baustein("planung", "daten", zeit="minute", teil=True)(lambda con, pid: daten_planung(con, pid))
stand.baustein("projektweg", "daten", zeit="minute", teil=True)(lambda con, pid: daten_projektweg(con, pid))
# A2528: die Projektliste rechnete „Für dich“ je Projekt bei jedem Abruf neu (4–8 s, L6055) – jetzt einmal je Änderung, wie oben.
stand.baustein("projekte", "daten", zeit="minute", teil=True)(lambda con, pid: daten_projekte(con, pid))
# A2732 (Bericht D3673): /api/betrieb rechnete je Abruf (allein 2,8 s) – jetzt aus dem Stand, vom Hintergrund-Takt gerechnet.
stand.baustein("betrieb", "daten", zeit="minute", teil=True)(lambda con, pid: daten_betrieb(con, pid))


def _projekte_aus_dem_stand(con, pid):
    """A2528: /api/projekte aus dem Stand, ohne _stand (die Seite liest die Antwort wie bisher). Fehlt die Liste (der Baustein ist
    gescheitert), ein Fehler statt einer leeren Liste – sonst zeigte die Seite kein Projekt und bliebe leer; so fragt sie noch einmal."""
    d = stand.lesen(con, pid, "projekte")
    if "projekte" not in d:
        raise RuntimeError("Projektliste fehlt: " + ", ".join(d.get("fehlt") or ["?"]))
    return {k: v for k, v in d.items() if k != "_stand"}


def _nummern_karte(con, pid):
    """A2344 (P4b-2): Projekte mit nummern=je_projekt bekommen die Karte intern → Nummer im Projekt je Art (A, TH, F, B, D) –
    wie bogen_nr für M; die Anzeige im JS folgt in P4b-3. Andere Projekte (AMW …): kein Eintrag, die Antwort bleibt gleich."""
    from . import karte, nummern
    aus = {"nr_bereiche": karte.nummern(con, pid)}                    # A2733: welche Nummern es gibt – die Seite verlinkt nur diese
    return {"nummern": nummern.karte(con, pid), **aus} if nummern.je_projekt(con, pid) else aus


def _verschoben(text):
    """plan_ereignis aufgabe_bogen: „3 → 5“ / „– → 5“ / „5 → None“ → (alt, neu) als Zahlen oder None."""
    alt, _, neu = (text or "").partition(" → ")
    zahl = lambda x: int(x) if x.strip().isdigit() else None
    return zahl(alt), zahl(neu)


def _karte_lage(con, pid, s, schlange):
    """A1777 (Marcel 15.11., B2816): woran eine offene Aufgabe hängt – je offenem Wartegrund das, was der Mensch wissen
    muss, um einzugreifen (Frage an ihn, Lauf mit Platz in der Schlange, Aufgabe, Agent), dazu eine offene Prüfbitte.
    Fremde Projekte nur als Anzahl, nie mit Namen (die Ansicht geht auch online)."""
    gruende = []
    for w in con.execute("SELECT art, bezug, angelegt_utc FROM wartegrund WHERE aufgabe_id = ? AND erledigt_utc IS NULL ORDER BY id",
                         (s["id"],)):
        g = {"art": w["art"], "bezug": w["bezug"], "seit": w["angelegt_utc"]}
        nr = int(w["bezug"][1:]) if w["art"] in ("frage", "aufgabe", "lauf") and w["bezug"][1:].isdigit() else None
        if w["art"] == "frage" and nr:
            f = con.execute("SELECT kurz, an, status FROM frage WHERE id = ? AND projekt_id = ?", (nr, pid)).fetchone()
            if f:
                g.update(kurz=f["kurz"], an_dich=f["an"] == "entwickler" and f["status"] == "offen")
        elif w["art"] == "entwickler":
            g["an_dich"] = True
        elif w["art"] == "aufgabe" and nr:
            a = con.execute("SELECT titel, status, agent FROM aufgabe WHERE id = ? AND projekt_id = ?", (nr, pid)).fetchone()
            if a:
                g.update(kurz=a["titel"], status=a["status"], agent=a["agent"])
        elif w["art"] == "lauf" and nr:
            l = con.execute("SELECT beschreibung, status FROM lauf WHERE id = ? AND projekt_id = ?", (nr, pid)).fetchone()
            if l:
                g.update(kurz=l["beschreibung"], status=l["status"])
                platz = next((i for i, x in enumerate(schlange, 1) if x["id"] == nr), None)
                if platz:
                    g.update(platz=platz, von=len(schlange), vor_fremd=sum(1 for x in schlange[:platz - 1] if x["projekt_id"] != pid))
        gruende.append(g)
    p = con.execute("SELECT id, pruefer, angefragt_utc FROM pruefung WHERE aufgabe_id = ? AND ergebnis = 'offen' ORDER BY id DESC LIMIT 1",
                    (s["id"],)).fetchone()
    return gruende, ({"id": p["id"], "pruefer": p["pruefer"], "seit": p["angefragt_utc"]} if p else None)


def daten_planung(con, pid):
    """Ansicht „Planung“: Leitbild, Bögen mit Fortschritt/Prognose/Spezifikation, Schritte in Wellen, Risiken,
    Plan-Check, Status (Ampel je Dimension), was auf den Menschen wartet, Planungs-Protokoll."""
    from . import planung, verlauf
    prog = planung.prognose(con, pid, laeufe=600)
    from . import tokenprognose                       # Wochenlimit des Kontos: Stand für Planung und Leitstand
    token = tokenprognose.lage_gemerkt(con)            # die Pause selbst trägt planung.prognose ein (eine Stelle für alle)
    boegen = planung.boegen(con, pid)
    from . import betrieb as _betrieb
    schlange = _betrieb.wartende(con)                  # A1777: Platz eines Laufs in der Schlange des Rechners (alle Projekte)
    from . import termine
    termin_liste = termine.vorkommen(con, pid, tage=28, mit_vergangenen_h=24)
    from . import reihenfolge                         # A1941 (K5): berechnete Reihenfolge und Abweichung seit „Jetzt starten“
    try:
        platz = reihenfolge.plaetze(con, pid)
    except Exception:
        platz = {}
    for b in boegen:
        b["prognose"] = prog["boegen"].get(b["id"])
        try:
            b["abweichung"] = reihenfolge.abweichung(con, pid, b["id"], prog)
        except Exception:
            b["abweichung"] = None
        b["specs"] = {s["teil"]: {**{k: s[k] for k in ("status", "version", "kommentar", "text", "geaendert_utc", "geschrieben_von")},
                                  **dict(zip(("vorgelegt_von", "frei_von"), planung.spec_wer(con, b["id"], s["teil"], s["version"])))}
                      for s in con.execute(f"SELECT * FROM spezifikation WHERE bogen_id = ? AND {planung.MIT_INHALT}", (b["id"],))}
        try:                                             # A1939 (K3): Themen des Meilensteins, Ziel und Abnahme als Verweis
            from . import urteil
            b["themen"] = urteil.bogen_themen(con, pid, b["id"])
            b["verweise"] = {f: [{**v, "text": urteil.verweis_text(v)} for v in urteil.verweise(con, pid, b[f])] for f in ("ziel", "abnahme")}
        except Exception:
            b["themen"], b["verweise"] = [], {"ziel": [], "abnahme": []}
        b["klaerungen"] = zeilen(con.execute("SELECT id, kurz, status, fundstellen FROM frage WHERE projekt_id = ? AND fundstellen LIKE ?",
                                             (pid, f"bogen:{b['id']}:%")))
        schritte = zeilen(con.execute(
            "SELECT id, titel, agent, status, einstufung, rang, kriterien, schaetzung_h, komplexitaet, plan_status, verantwortlich,"
            " anforderungen, zusammenfassung, fertig_utc, angelegt_utc, begonnen_utc FROM aufgabe WHERE bogen_id = ? ORDER BY rang, id",
            (b["id"],)))
        welle = planung.wellen(con, [s["id"] for s in schritte])
        for s in schritte:
            s["welle"] = welle.get(s["id"], 1)
            s["vorgaenger"] = planung.vorgaenger(con, s["id"])
            s["blockiert_durch"] = planung.offene_vorgaenger(con, s["id"]) if s["status"] not in ("fertig", "verworfen") else []
            s["kriterien"] = planung._json(s["kriterien"], [])
            s["prognose"] = prog["schritte"].get(s["id"])
            s["platz"] = platz.get(s["id"])
            s["gruende"], s["pruefung"] = _karte_lage(con, pid, s, schlange) if s["status"] not in ("fertig", "verworfen") else ([], None)
            hierher = con.execute("SELECT zeit_utc, text FROM plan_ereignis WHERE aufgabe_id = ? AND art = 'aufgabe_bogen' AND bogen_id = ?"
                                  " ORDER BY id DESC LIMIT 1", (s["id"], b["id"])).fetchone()      # A1777: „verschoben aus B… am …“
            alt = _verschoben(hierher["text"])[0] if hierher else None
            s["verschoben_aus"] = {"bogen": alt, "am": hierher["zeit_utc"]} if alt and alt != b["id"] else None
        b["schritte"] = schritte
        weg = {}                                         # A1777: aus diesem Meilenstein weggezogen (letzte Verschiebung je Aufgabe)
        for e in con.execute("SELECT e.aufgabe_id, e.zeit_utc, e.text, a.titel, a.bogen_id FROM plan_ereignis e JOIN aufgabe a ON a.id = e.aufgabe_id"
                             " WHERE e.projekt_id = ? AND e.art = 'aufgabe_bogen' AND e.text LIKE ? ORDER BY e.id", (pid, f"{b['id']} → %")):
            if e["bogen_id"] != b["id"]:
                weg[e["aufgabe_id"]] = {"id": e["aufgabe_id"], "titel": e["titel"], "nach": e["bogen_id"], "am": e["zeit_utc"]}
        b["weg"] = list(weg.values())
        b["rueckblick"] = verlauf.rueckblicke(con, pid, b["id"])
        b["dokumente"] = con.execute("SELECT count(*) FROM dokument WHERE projekt_id = ? AND bezug_art = 'bogen' AND bezug_id = ?"
                                     " AND status = 'aktuell'", (pid, b["id"])).fetchone()[0]
        for s in schritte:
            s["dokumente"] = con.execute("SELECT count(*) FROM dokument WHERE projekt_id = ? AND bezug_art = 'aufgabe'"
                                         " AND bezug_id = ? AND status = 'aktuell'", (pid, s["id"])).fetchone()[0]
        b["beginn_ist"] = (con.execute("SELECT min(coalesce(begonnen_utc, fertig_utc)) FROM aufgabe WHERE bogen_id = ?"
                                       " AND status != 'verworfen'", (b["id"],)).fetchone()[0] or "")[:10] or None   # Übersicht
    from . import ki
    f = ki.fenster()
    n, sek = ki.nachts_wartend(con)
    ki_fenster = {"von": f[0] if f else None, "bis": f[1] if f else None, "text": ki.fenster_text(f), "offen": ki.im_fenster(f=f),
                  "termin": ki.testtermin_vorrang(con), "wartend": n, "sekunden": sek}
    from . import betrieb                              # der Rechner heute: Läufe aller Projekte, fremde ohne Inhalt
    # „Wo stehen wir“ (A1639): was gerade läuft (auch ohne Meilenstein) und offene Aufgaben ohne Meilenstein – nichts verschwindet
    laeuft = zeilen(con.execute("SELECT id, titel, agent, bogen_id, begonnen_utc FROM aufgabe WHERE projekt_id = ? AND status = 'laeuft'"
                                " ORDER BY begonnen_utc, id", (pid,)))
    ohne_bogen = zeilen(con.execute("SELECT id, titel, agent, status, einstufung FROM aufgabe WHERE projekt_id = ? AND bogen_id IS NULL"
                                    " AND status NOT IN ('fertig', 'verworfen') ORDER BY status = 'laeuft' DESC, einstufung = 'pool', rang, id",
                                    (pid,)))
    from . import paket_schieben, planansicht, themen as _themen
    try:
        schieben = paket_schieben.moeglich_alle(con, pid)     # A2094: je Paket früher/später – geht oder gesperrt mit Grund
    except Exception as e:                                     # noqa: BLE001 – die Ansicht geht auch ohne, aber nicht still
        import logging
        logging.getLogger("amw.workbench").warning("Planung: was sich schieben lässt, ging nicht zu berechnen – %s: %s", type(e).__name__, e)
        schieben = {}
    return {"planansicht": planansicht.daten(con, pid), "schieben": schieben, "luecken": _themen.luecken(con, pid), "laeuft": laeuft, "ohne_bogen": ohne_bogen, "neue_aufgaben": kern.projekt_wahl(con, pid, "neue_aufgaben"), "rechner_heute": betrieb.tagesverlauf(con, pid), "token": tokenprognose.als_daten(token), "termine": termin_liste, "ki_fenster": ki_fenster, "leitbild": planung.leitbild(con, pid), "boegen": boegen, "risiken": planung.risiken(con, pid),
            "pruefung": planung.pruefen(con, pid, prog, mit_akzeptierten=True), "status": planung.status(con, pid, prog),
            "check_texte": {k: {"wer": v[1], "ziel": v[2], **v[3]} for k, v in planung.CHECKS.items()}, "lead": kern.lead(con, pid),
            "wartet": planung.freigaben_offen(con, pid), "heute": datetime.date.today().isoformat(),   # lokales Datum für die Heute-Linie
            "ereignisse": zeilen(con.execute("SELECT zeit_utc, von, art, bogen_id, aufgabe_id, text FROM plan_ereignis"
                                             " WHERE projekt_id = ? AND art != 'aufgabe_abschluss' ORDER BY id DESC LIMIT 80",
                                             (pid,)))}


def daten_verlauf(con, pid, q):
    """Verlauf der letzten `tage` Tage (1–14, Vorgabe 3); gefiltert wird auf der Seite (geht so auch online)."""
    from . import verlauf
    try:
        tage = max(1, min(14, int(q.get("tage", ["3"])[0])))
    except ValueError:
        tage = 3
    # ab lokaler Mitternacht (in UTC umgerechnet) – ein sekundengenauer Start änderte den Inhalt bei jedem Abgleich
    tag = datetime.date.today() - datetime.timedelta(days=tage - 1)
    ab = datetime.datetime.combine(tag, datetime.time.min).astimezone(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return {"tage": tage, "ab": ab, "ereignisse": verlauf.verlauf(con, pid, ab, grenze=2500),
            "agenten": [r[0] for r in con.execute("SELECT kennung FROM agent WHERE projekt_id = ? ORDER BY id", (pid,))]}


def daten_seit(con, pid, q):
    """Zusammenfassung seit dem letzten Besuch (Zeitpunkt kommt von der Seite)."""
    from . import verlauf
    ab = q.get("ab", [""])[0]
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z", ab):
        raise LookupError("ab")
    return verlauf.zusammenfassung(con, pid, ab)


def daten_push(con):
    """Push-Einstellungen ohne Geheimnisse und das Versandprotokoll (nur am PC; nicht im Online-Spiegel)."""
    from . import push
    return {"einstellungen": push.oeffentlich(), "protokoll": push.protokoll(con, 30), "ereignisse": list(push.EREIGNISSE)}


def _seiten_adresse():
    """Adresse der Online-Seite (für Links in Benachrichtigungen und die Prüfung „Seite erreichbar?“)."""
    try:
        from . import push
        return push.laden().get("link") or ""
    except Exception:
        return ""


def verbindung_pruefen(was, con=None):
    """Prüf-Knöpfe im Zahnrad (nur am PC): Online-Speicher, Online-Seite, Liste aller Verbindungen."""
    from . import verbindung
    return verbindung.pruefen(was, con)


def _betriebsart_stand():
    from . import betriebsart
    return {"aktuell": betriebsart.aktuell(), "gewaehlt": betriebsart.gewaehlt()}


def _eck(con, pid, dienst_rot, halte=None):
    try:
        from . import leitstand_daten
        return leitstand_daten.eck(con, pid, dienst_rot, halte)
    except Exception:                                    # noqa: BLE001 – der Leitstand zeigt sich trotzdem
        import logging
        logging.getLogger("amw.workbench").exception("Eck-Information in Projekt %s", pid)
        return None


def _token_lage(con):
    """Wochenlimit des Kontos für den Leitstand (None ohne Messung)."""
    try:
        from . import tokenprognose
        return tokenprognose.als_daten(tokenprognose.lage_gemerkt(con))
    except Exception:
        return None


def sprache_vorgabe():
    try:
        from . import einstellungen
        return einstellungen.wert("sprache")
    except Exception:
        return "auto"


# A2108 (Marcel 25.11.): was beim Menschen zählt, ist nur, was er tun muss – Fragen, Prüfbitten, Aufträge, Korrekturen, Antworten auf seine
# eigenen Nachrichten und die Meldungen der AMW (die AMW schreibt ihm eine Meldung nur, wenn er etwas tun muss: abnehmen, Platz schaffen,
# anmelden, testen …; was er nur wissen soll, ist eine Info). Infos und Berichte der Agenten bleiben lesbar, zählen aber nie.
ZAEHLT_ARTEN = ("frage", "pruefbitte", "auftrag", "korrektur", "abgelehnt")   # A2673: Ablehnung = Warnung
ZAEHLT = ("(n.art IN ('" + "', '".join(ZAEHLT_ARTEN) + "') OR (n.art = 'meldung' AND n.von = 'AMW') OR (n.art = 'antwort' AND EXISTS"
          " (SELECT 1 FROM nachricht v WHERE v.id = n.antwort_auf AND v.von = '" + kern.ENTWICKLER + "')))")


def an_dich_zahl(con, pid):
    """Offene Nachrichten an den Menschen, wie Startseite, Menü und Eingang sie zählen (ZAEHLT): ohne Nachträge zu offenen Fragen
    (die zeigt die Frage)."""
    return con.execute(
        "SELECT count(*) FROM empfang e JOIN nachricht n ON n.id = e.nachricht_id WHERE n.projekt_id = ? AND e.agent = ?"
        f" AND e.status != 'erledigt' AND {ZAEHLT}"
        " AND n.id NOT IN (SELECT v.nachricht_id FROM frage_verlauf v WHERE v.nachricht_id IS NOT NULL)",            # Fragen und ihre Nachträge: nur unter „Fragen“ (A1629)
        (pid, kern.ENTWICKLER)).fetchone()[0]


def daten_nachrichten(con, pid, grenze=150):
    """Seite „Nachrichten“: Eingang (an den Menschen) und Gesendet (vom Menschen) mit Stand je Empfänger; Bezug aus Aufgabe,
    Spalte bezug (Schema 29) als Kürzel + Titel; beantwortet = es gibt eine Antwort darauf (antwort_auf)."""
    E = kern.ENTWICKLER

    texte = {}
    puid = con.execute("SELECT uid FROM projekt WHERE id = ?", (pid,)).fetchone()[0]

    def bezug(n):
        b = n["bezug"]
        if not b:
            return None
        if b not in texte:
            texte[b] = kern.bezug_text(con, b)
        return {"kuerzel": b, "art": "agent" if b[0] == "@" else b[0], "id": None if b[0] == "@" else int(b[1:]), "text": texte[b]}

    spalten = "n.id, n.zeit_utc, n.von, n.art, n.kurz, n.text, n.antwort_auf, n.bezug, n.benutzer"
    gesendet = []
    eigene = con.execute(f"SELECT {spalten} FROM nachricht n WHERE n.projekt_id = ? AND n.von = ? AND n.id NOT IN (SELECT v.nachricht_id FROM frage_verlauf v WHERE v.nachricht_id IS NOT NULL)"
                         " ORDER BY n.id DESC LIMIT ?", (pid, E, grenze)).fetchall()      # Antworten auf Fragen: unter „Fragen“
    ids = [n["id"] for n in eigene]
    platz = ",".join("?" * len(ids)) or "NULL"
    empf, antw = {}, {}                                  # je Nachricht gesammelt – eine Abfrage statt einer je Nachricht
    for x in zeilen(con.execute("SELECT nachricht_id, agent, status, gelesen_utc, erledigt_utc, geweckt_utc, bemerkung FROM empfang"
                                f" WHERE nachricht_id IN ({platz}) ORDER BY agent", ids)):
        empf.setdefault(x.pop("nachricht_id"), []).append(x)
    for x in zeilen(con.execute(f"SELECT antwort_auf, id, zeit_utc, von, kurz FROM nachricht WHERE antwort_auf IN ({platz}) ORDER BY id", ids)):
        antw.setdefault(x.pop("antwort_auf"), []).append(x)
    zu_fragen = {r[0] for r in con.execute(f"SELECT nachricht_id FROM frage_verlauf WHERE nachricht_id IN ({platz})", ids)}
    for n in eigene:
        emp, antworten = empf.get(n["id"], []), antw.get(n["id"], [])
        zurueck = bool(emp) and all(x["bemerkung"] == kern.ZURUECKGEZOGEN for x in emp)
        gesendet.append({**{k: n[k] for k in ("id", "zeit_utc", "art", "kurz", "text", "antwort_auf", "benutzer")}, "bezug": bezug(n), "projekt": puid,
                         "empfaenger": [{"agent": x["agent"], "stand": "zurueckgezogen" if zurueck else ("erledigt" if x["status"] == "erledigt" else
                                         "gelesen" if x["status"] == "gelesen" else "benachrichtigt" if x["geweckt_utc"] else "gesendet"),
                                         "gelesen_utc": x["gelesen_utc"], "erledigt_utc": x["erledigt_utc"], "benachrichtigt_utc": x["geweckt_utc"]} for x in emp],
                         "antworten": antworten, "zurueckgezogen": zurueck, "zu_frage": n["id"] in zu_fragen,
                         "zurueckziehbar": not zurueck and bool(emp) and n["id"] not in zu_fragen and all(x["status"] == "offen" for x in emp)})
    eingang = []
    for n in con.execute(f"SELECT {spalten}, e.status AS stand, {ZAEHLT} AS zaehlt FROM empfang e JOIN nachricht n ON n.id = e.nachricht_id"
                         " WHERE n.projekt_id = ? AND e.agent = ? AND n.id NOT IN (SELECT v.nachricht_id FROM frage_verlauf v WHERE v.nachricht_id IS NOT NULL) ORDER BY n.id DESC LIMIT ?", (pid, E, grenze)).fetchall():
        eingang.append({**{k: n[k] for k in ("id", "zeit_utc", "von", "art", "kurz", "text", "antwort_auf", "stand", "zaehlt")}, "bezug": bezug(n), "projekt": puid})
    fragen = con.execute("SELECT count(*) FROM frage WHERE projekt_id = ? AND an = 'entwickler' AND status = 'offen' AND geparkt_utc IS NULL",
                         (pid,)).fetchone()[0]
    return {"eingang": eingang, "gesendet": gesendet,
            "zaehler": {"eingang_offen": an_dich_zahl(con, pid), "fragen_offen": fragen}}


def daten_runde(con, pid):
    """Lead-Runde (A1658) für die Workbench am PC: nur lesen, ändert keinen Gelesen-Stand."""
    from . import runde
    return runde.ansicht(con, pid)


def daten_teamchat(con, pid, grenze=200):
    """Team-Chat (A1629, Marcel 13.11.): Agenten und Lead untereinander – Nachrichten, an denen der Mensch weder als Absender
    noch als Empfänger beteiligt ist, ohne Meldungen der Workbench selbst. Nur lesen, zählt nie; neueste zuerst."""
    E = kern.ENTWICKLER
    liste = zeilen(con.execute(
        "SELECT n.id, n.zeit_utc, n.von, n.art, n.kurz, n.text, n.antwort_auf, n.bezug FROM nachricht n"
        " WHERE n.projekt_id = ? AND n.von NOT IN (?, 'AMW')"
        " AND NOT EXISTS (SELECT 1 FROM empfang e WHERE e.nachricht_id = n.id AND e.agent = ?)"
        " ORDER BY n.id DESC LIMIT ?", (pid, E, E, grenze)))
    ids = [n["id"] for n in liste]
    an = {}
    for r in con.execute(f"SELECT nachricht_id, agent FROM empfang WHERE nachricht_id IN ({','.join('?' * len(ids)) or 'NULL'})"
                         " ORDER BY agent", ids):
        an.setdefault(r[0], []).append(r[1])
    texte = {}
    for n in liste:
        n["an"] = an.get(n["id"], [])
        b = n["bezug"]
        if b and b not in texte:
            texte[b] = kern.bezug_text(con, b)
        n["bezug"] = {"kuerzel": b, "art": "agent" if b[0] == "@" else b[0], "id": None if b[0] == "@" else int(b[1:]),
                      "text": texte[b]} if b else None
    return {"nachrichten": liste, "agenten": sorted({n["von"] for n in liste} | {a for n in liste for a in n["an"]})}


def daten_anlass(con, pid, q):
    """Betrieb › „Wofür das Geld geht“ (A1642): Verbrauch nach Anlass der letzten 1–30 Tage (Vorgabe 7) – nur am PC."""
    from . import anlass
    try:
        tage = max(1, min(30, int(q.get("tage", ["7"])[0])))
    except ValueError:
        tage = 7
    from . import nachlesen                         # A1757: Nachlesen nach Weckrufen + Kosten je Weckruf vor/nach 1.98.0
    return {"tage": tage, **anlass.anlaesse(con, pid, anlass.zeitraum(tage)),
            "nachlesen": nachlesen.auswertung(con, pid, anlass.zeitraum(tage))}


def daten_tokens(con, pid, q):
    """Betrieb › Verbrauch (A2240, TH168): Kosten je Paket und Agent, Wartezeit, Limits, Eignung – 7 oder 30 Tage."""
    from . import tokens_seite
    try:
        tage = int(q.get("tage", ["7"])[0])
    except ValueError:
        tage = 7
    return tokens_seite.daten(con, pid, tage)


def daten_benutzer(con, speicher=None):
    """Benutzer der Online-Seite für die Verwaltung am PC – mit Stand aus dem Online-Speicher (nie hochgeladen)."""
    from . import abgleich, benutzer
    sp = speicher if speicher is not None else abgleich.speicher_aus_zugang()
    with anfragezeit.messen("Abgleich"):              # A2035: Online-Speicher
        stand = benutzer.online_stand(sp)
    projekte = [{"id": r[0], "name": r[1]} for r in con.execute("SELECT id, name FROM projekt ORDER BY name")]
    liste = []
    for b in benutzer.liste(con):
        liste.append({k: b[k] for k in ("name", "anzeige", "email", "rolle", "gesperrt", "projekte")}
                     | {"online": stand.get(b["name"], {"stand": "neu"})})
    try:                                              # Firmen-Anmeldung (R2): Einstellungen und was die Seite meldet – ohne Geheimnis
        with anfragezeit.messen("Abgleich"):
            sso = abgleich.sso_einstellungen(sp) if sp is not None else None
    except (OSError, ValueError, KeyError):
        sso = None
    return {"benutzer": liste, "projekte": projekte, "rollen": list(benutzer.ROLLEN), "online": sp is not None, "sso": sso,
            "seite_adresse": _seiten_adresse()}


def _claude_kurz(c, n=8):
    """Claude-Ablagen für Dieser PC: die größten Sitzungsordner, je höchstens 3 Arbeitskopien."""
    return {"zeit_utc": c.get("zeit_utc"), "basis": c.get("basis"),
            "sitzungen": [{**{k: s.get(k) for k in ("ordner", "agent", "projekt", "bytes", "dateien", "tage")},
                           "arbeitskopien": (s.get("arbeitskopien") or [])[:3]} for s in (c.get("sitzungen") or [])[:n]]}


def _einst_konzept(con, pid, pe):
    """A2184: die Projektwerte, die D2099 als „fehlt in der Oberfläche“ führte – je mit der Vorgabe, wenn nichts gesetzt ist."""
    from . import abnahme, buendel_ausloeser, fragentopf, planer, verteilen
    b = buendel_ausloeser.einstellung(con, pid)
    wahl = {k: kern.projekt_wahl(con, pid, k) for k in ("verteilen", "veroeffentlichen", "buendel_ausliefern", "thema_freigabe",
                                                         "grobplan_freigabe", "feinplan_freigabe", "abschluss_freigabe", "sprachpruefung")}
    return {**wahl, "buendel_n": b["n"], "buendel_x_h": b["x_h"],
            "klick_nacht": str(pe.get("klick_nacht") or ""),     # A2467: „Volltest nachts um“ (Nacht-Volltest auf main), leer = 02:00
            "planer_tagesgrenze_usd": pe.get("planer_tagesgrenze_usd", planer.TAGESGRENZE_USD),
            "ausfall_min": pe.get("ausfall_min", verteilen.AUSFALL_MIN), "ruhe_min": pe.get("ruhe_min", verteilen.RUHE_MIN),
            "eskalation_min": pe.get("eskalation_min", kern.ESKALATION_MIN), "fragen_takt_h": pe.get("fragen_takt_h", fragentopf.TAKT_H),
            "fragen_frist_h": pe.get("fragen_frist_h", fragentopf.FRIST_H),
            "abnahme_frist_min": pe.get("abnahme_frist_min") or abnahme.FRIST_S // 60}


def _limit_halt(con, pid):
    from . import limithalt
    return limithalt.schwelle(con, pid)                  # None = aus (Feld leer)


RICHTLINIE_REITER = {"kr": "kr", "grundregel": "g", "auftrag": "ap"}   # Art in der Tabelle → Reiter der Seite


def daten_richtlinien(con, pid):
    """A2877 (TH195 Punkt 15): Einstellungen › Richtlinien – alle geltenden Richtlinien aus der Tabelle von A2867 je Reiter (kr: die
    Arbeitsregeln dieses Projekts, g: die Grundregeln der Vorlage, ap: die festen Sätze im Auftrag ohne Fenster), jede mit allen
    Fassungen. KR dazu: aus welcher Grundregel (vorlage) und ob der Wortlaut von ihr abweicht; Grundregeln: ihre Gruppe."""
    from . import regelwerk, richtlinien_db as rl
    v = regelwerk.vorlage("de")
    grund = {r["nr"]: r for r in v["regeln"]}
    aus = {"kr": [], "g": [], "ap": []}
    for r in rl.liste(con, pid):
        if r["art"] == rl.KR and r["projekt_id"] != pid:
            continue
        z = {k: r[k] for k in ("kennung", "titel", "text", "fassung", "stand_utc", "quelle")}
        z["fassungen"] = rl.verlauf(con, r["kennung"], r["projekt_id"])
        if r["art"] == rl.KR:
            g = grund.get((r["quelle"] or "").split("/")[0])
            z["vorlage"] = g["nr"] if g else None
            z["abweichend"] = bool(g) and r["text"] != regelwerk.regeltext(g)
        elif r["art"] == rl.GRUNDREGEL:
            g = grund.get(r["kennung"])
            z["gruppe"] = v["gruppen"].get(g["gruppe"], g["gruppe"]) if g else ""
        aus[RICHTLINIE_REITER[r["art"]]].append(z)
    folge = {name: i for i, name in enumerate(v["gruppen"].values())}     # Grundregeln nach Gruppe der Vorlage – je Gruppe eine Überschrift
    aus["g"].sort(key=lambda z: folge.get(z["gruppe"], len(folge)))       # (stabil: in der Gruppe bleibt G1 … G23, W1 …)
    return aus


def richtlinie_aendern(con, pid, d):
    """A2877: der Mensch ändert eine Richtlinie in der Workbench am PC – neue Fassung (die alte bleibt im Verlauf) und dazu ein
    Beschluss über den vorhandenen Weg (KR9, Lead #47295: Kennung, neue Fassung, Grund). Nur am PC: der Weg liegt im POST der
    Workbench, nicht in aktionen – über den Abgleich (online) kommt er nicht an. Bis die Übergabe aus der Datenbank gebaut ist
    (TH195 R2), schreibt er nur die Tabelle richtlinie (ein Stand, Lead #47295)."""
    from . import regelwerk, richtlinien_db as rl, wissen
    kennung = str(d.get("kennung") or "").strip()
    grund = str(d.get("grund") or "").strip() or None
    try:
        n = rl.aendern(con, kennung, str(d.get("text") or ""), kern.ENTWICKLER, grund, pid=pid)
    except (ValueError, LookupError) as e:
        raise kern.AmwFehler(str(e)) from None
    v = regelwerk.vorlage("de")
    bid = wissen.beschluss_neu(con, pid, kern.ENTWICKLER, f"Richtlinie {kennung}",
                               f"{kennung}: Fassung {n}" + (f" – Grund: {grund}" if grund else ""), "Einstellungen › Richtlinien",
                               **regelwerk._thema(con, pid, v))
    return {"kennung": kennung, "fassung": n, "beschluss": bid}


# --- A2878 (TH195 P13, Mockup D3872 abgenommen in F5621): Einstellungen › Skills ---------------------------------------------------
# Sammlung (A2866), Zuordnung je Projekt (A2871), Katalog aus den Quellen (A2869) mit Übernahme (A2870), Messwerte (A2876). Lesen
# über daten_skills (am PC und online); alles, was schreibt oder holt, nur über skill_api im POST der Workbench am PC – nie über den
# Abgleich. Ein auf der Seite angelegter Skill hat als Quelle skill_sammlung.EIGEN_QUELLE und als Stand „Fassung n“ (F5624); zu jeder
# neuen Fassung ein Beschluss wie bei den Richtlinien (KR9) – aus ihm zeigt der Verlauf den Grund.
SKILL_KATALOG_DATEI = "katalog.json"
SKILL_BESCHLUSS_QUELLE = "Einstellungen › Skills"


def _skill_katalog_pfad(quelle):
    """Der zuletzt geholte Katalog einer Quelle: neben ihren geholten Ordnern (%LOCALAPPDATA%\\amw\\skill_bezug\\<quelle>\\)."""
    from . import skill_quellen as sq
    return os.path.join(sq._ablage(), sq._kurzname(quelle), SKILL_KATALOG_DATEI)


def skill_katalog_speichern(katalog):
    """Den eben geholten Katalog ablegen – die Seite zeigt ihn, bis der Mensch wieder holt."""
    pfad = _skill_katalog_pfad(katalog.quelle)
    os.makedirs(os.path.dirname(pfad), exist_ok=True)
    neu = pfad + ".neu"
    with open(neu, "w", encoding="utf-8", newline="\n") as f:
        json.dump({"geholt_utc": db.jetzt(), "katalog": katalog.als_dict()}, f, ensure_ascii=False, indent=1)
    os.replace(neu, pfad)


def _skill_katalog(quelle):
    """(Katalog, geholt_utc) der Quelle – (None, None), solange nichts geholt wurde. Liest nur die abgelegte Datei, holt nie."""
    from . import skill_quellen as sq
    try:
        with open(_skill_katalog_pfad(quelle), encoding="utf-8") as f:
            d = json.load(f)
        return sq.Katalog.aus_dict(d["katalog"]), d.get("geholt_utc")
    except (OSError, ValueError, KeyError, TypeError):
        return None, None


_SKILL_FASSUNG = re.compile(r"^(?P<name>.+?): Fassung (?P<n>\d+)(?: – Grund: (?P<grund>.*))?$", re.S)


def _skill_gruende(con):
    """{(name, fassung): (Grund, Projekt des Beschlusses)} aus den Beschlüssen der Seite (der Skill gilt für alle Projekte, sein
    Verlauf auch; online bleibt nur der Grund aus dem eigenen Projekt – abgleich.ansichten)."""
    aus = {}
    for regel, projekt in con.execute("SELECT regel, projekt_id FROM beschluss WHERE quelle = ? ORDER BY id", (SKILL_BESCHLUSS_QUELLE,)):
        m = _SKILL_FASSUNG.match(regel or "")
        if m:
            aus[(m["name"], int(m["n"]))] = (m["grund"], projekt)
    return aus


def _skill_beschluss(con, pid, name, n, grund):
    from . import regelwerk, wissen
    return wissen.beschluss_neu(con, pid, kern.ENTWICKLER, f"Skill {name}", f"{name}: Fassung {n}" + (f" – Grund: {grund}" if grund else ""),
                                SKILL_BESCHLUSS_QUELLE, **regelwerk._thema(con, pid, regelwerk.vorlage("de")))


def daten_skills(con, pid):
    """A2878: alles für Einstellungen › Skills – nur lesen. Holt nie etwas aus dem Netz (das tut nur der Knopf „Katalog holen“)."""
    from . import skill_messung, skill_quellen as sq, skill_sammlung as ss, skill_uebernahme as su, skill_zuordnung as sz
    from .empfehlung import ARTEN
    gruende = _skill_gruende(con)
    sammlung = []
    for s in ss.liste(con):
        s["eigen"] = s["quelle"] == ss.EIGEN_QUELLE
        s["fassungen"] = [{"fassung": f["fassung"], "am": f["geaendert_utc"],
                           **dict(zip(("grund", "grund_projekt"), gruende.get((s["name"], f["fassung"]), (None, None))))}
                          for f in ss.fassungen(con, s["id"])]
        sammlung.append(s)
    namen = {s["name"] for s in sammlung}
    projekte = []
    for r in con.execute("SELECT id, name, einstellungen FROM projekt ORDER BY name").fetchall():
        e = json.loads(r["einstellungen"] or "{}")
        projekte.append({"id": r["id"], "name": r["name"], "projektart": str(e.get("projektart") or "").strip() or None,
                         "zuordnung": sz.zuordnung(con, r["id"])})
    kataloge = []
    for q in sq.laden():
        k, geholt = _skill_katalog(q)
        kataloge.append({"quelle": q, "geholt_utc": geholt, "stand": k.stand if k else None,
                         "eintraege": [{"name": e.name, "wofuer": su._ein_satz(e.beschreibung), "lizenz": e.lizenz, "skripte": list(e.skripte),
                                        "pfad": e.herkunft.get("pfad"), "in_sammlung": e.name in namen} for e in (k.eintraege if k else [])],
                         "abgelehnt": [{"pfad": a.pfad, "grund": a.grund} for a in (k.abgelehnt if k else [])]})
    return {"sammlung": sammlung, "projekt": pid, "projekte": projekte, "paketarten": list(ARTEN), "eigen_quelle": ss.EIGEN_QUELLE,
            "quellen": sq.laden(), "vorgabe": sq.VORGABE[0], "kataloge": kataloge,
            "messung": skill_messung.auswertung(con, pid) if sammlung else []}      # ohne Skill nichts zu rechnen


def _skill_felder(d):
    kat = d.get("kategorien") or {}
    return {"wofuer": str(d.get("wofuer") or ""), "inhalt": str(d.get("inhalt") or ""), "ebene": str(d.get("ebene") or "allgemein"),
            "kategorien": {k: list(kat.get(k) or []) for k in ("taetigkeit", "rolle", "projektart")},
            "projekte": [int(p) for p in d.get("projekte") or []]}


def _skill_katalog_fuer(quelle):
    k, _ = _skill_katalog(quelle)
    if k is None:
        raise ValueError(f"Für {quelle} ist noch kein Katalog geholt – erst „Katalog holen“")
    return k


def skill_api(con, pid, pfad, d):
    """A2878: die schreibenden Wege der Skill-Seite – nur im POST der Workbench am PC hinter workbench_zugang (Rechner + Schlüssel;
    nicht in aktionen, also nie online). Deshalb gilt der Aufruf als der Mensch am PC: am_pc=True (F5626) – nur hier."""
    from . import skill_quellen as sq, skill_sammlung as ss, skill_uebernahme as su, skill_zuordnung as sz
    name = str(d.get("name") or "").strip()
    grund = str(d.get("grund") or "").strip() or None
    try:
        if pfad == "/api/skill/anlegen":
            f = _skill_felder(d)
            ss.anlegen(con, name, art="fach", quelle=ss.EIGEN_QUELLE, stand="Fassung 1", urheber=kern.ENTWICKLER, **f)
            _skill_beschluss(con, pid, name, 1, grund)
            return {"name": name, "fassung": 1}
        if pfad == "/api/skill/aendern":
            alt = ss.lesen(con, name)
            if alt is None:
                raise LookupError(f"Skill {name} gibt es nicht")
            f = _skill_felder(d)
            projekte = f.pop("projekte")
            inhalt_neu = any((ss._kategorien(f["kategorien"]) if k == "kategorien" else (v.strip() if k == "wofuer" else v)) != alt[k]
                             for k, v in f.items())
            if not inhalt_neu and projekte == alt["projekte"]:
                raise ValueError("Nichts geändert – es gibt keine neue Fassung.")
            extra = {"stand": f"Fassung {alt['fassung'] + 1}"} if inhalt_neu and alt["quelle"] == ss.EIGEN_QUELLE else {}
            n = ss.aendern(con, name, projekte=projekte, **f, **extra)
            if n > alt["fassung"]:
                _skill_beschluss(con, pid, name, n, grund)
            return {"name": name, "fassung": n}
        if pfad == "/api/skill/zuordnung":
            sz.festlegen(con, int(d.get("projekt") or pid), str(d.get("kategorie") or ""), str(d.get("wert") or ""), d.get("skill") or None)
            return {"ok": True}
        if pfad == "/api/skill/quelle":
            q = str(d.get("quelle") or "")
            return {"quellen": sq.weg(q, am_pc=True) if d.get("weg") else sq.dazu(q, am_pc=True)}
        if pfad == "/api/skill/holen":
            k = sq.katalog_holen(str(d.get("quelle") or ""), am_pc=True)
            skill_katalog_speichern(k)
            return {"quelle": k.quelle, "stand": k.stand, "eintraege": len(k.eintraege), "abgelehnt": len(k.abgelehnt)}
        if pfad == "/api/skill/vorschlag":
            k = _skill_katalog_fuer(str(d.get("quelle") or ""))
            v = (su.update_vorschlagen if d.get("art") == "update" else su.vorschlagen)(con, k, name)
            import dataclasses
            return {**dataclasses.asdict(v), "uebernehmbar": v.uebernehmbar}
        if pfad == "/api/skill/uebernehmen":
            k = _skill_katalog_fuer(str(d.get("quelle") or ""))
            einordnung = {}
            if d.get("wofuer") is not None:
                f = _skill_felder(d)
                einordnung = {"wofuer": f["wofuer"], "kategorien": f["kategorien"], "ebene": f["ebene"], "projekte": tuple(f["projekte"])}
            art = "update" if d.get("art") == "update" else "neu"
            frei = su.Freigabe(name=name, fingerabdruck=str(d.get("fingerabdruck") or ""), art=art,
                               skripte_gelesen=bool(d.get("skripte_gelesen")), **einordnung)
            r = su.uebernehmen(con, k, frei, am_pc=True)
            n = 1 if art == "neu" else int(r)
            _skill_beschluss(con, pid, name, n, grund or f"aus dem Katalog übernommen ({k.quelle} @ {(k.stand or '')[:12]})")
            return {"name": name, "fassung": n}
    except (ValueError, LookupError, PermissionError, OSError, sq.BezugFehler) as e:
        raise kern.AmwFehler(str(e)) from None
    raise LookupError(pfad)


def daten_einstellungen(con, pid, speicher=None):
    """Zahnrad: alles, was einstellbar ist – nie Schlüssel oder Passwörter (der Turso-Schlüssel nur als „gespeichert“)."""
    from . import __version__, abgleich, einstellungen, ueberwachung
    p = con.execute("SELECT name, einstellungen FROM projekt WHERE id = ?", (pid,)).fetchone()
    pe = json.loads(p["einstellungen"] or "{}")
    from .betrieb import SPEICHER_GRENZE_GB
    from .dienst import TAKT_MIN
    agenten = zeilen(con.execute("SELECT kennung, rufname, rolle, fachgebiet, coalesce(arbeitsweise, 'terminal') AS arbeitsweise, zustaendig, fasst_nicht_an,"
                                 " soll, empfaengt_rund, puls_grenze_s, ordner, zusatzordner,"
                                 " denkstufe, modell, startsatz, rechte, fernsteuerung, neustart_auto, entfernt_utc FROM agent"
                                 " WHERE projekt_id = ? ORDER BY id", (pid,)))
    for a in agenten:
        a["verlauf"] = kern.agent_verlauf(con, pid, a["kennung"])        # entfernen/löschen: was am Agenten hängt
        z = con.execute("SELECT s.zustand FROM sitzung s JOIN agent g ON g.id = s.agent_id WHERE g.projekt_id = ? AND g.kennung = ?"
                        " ORDER BY s.id DESC LIMIT 1", (pid, a["kennung"])).fetchone()      # A1965: die jüngste Sitzung, wie agent liste
        a["laeuft"] = bool(z and z[0] == "aktiv")
        try:
            a["zusatzordner"] = json.loads(a["zusatzordner"] or "[]")
        except ValueError:
            a["zusatzordner"] = []
        from . import steuerung
        a["start"] = steuerung.startbefehle(con, pid, a["kennung"])         # Startbefehl zum Kopieren (A1610)
    try:
        with open(abgleich.zugang_pfad(), encoding="utf-8") as f:
            z = json.load(f)
    except (OSError, ValueError):
        z = {}
    sp = speicher or abgleich.speicher_aus_zugang(nur_wenn_an=False)
    try:
        with anfragezeit.messen("Abgleich"):
            web = abgleich.web_einstellungen(sp) if sp else None
    except (OSError, ValueError, KeyError):
        web = None
    from . import platte                              # Laufwerke und Aufräumvorschläge (alte Sicherungen) – nur Anzeige
    from . import empfehlung
    try:
        rechner = {"laufwerke": [{k: l[k] for k in ("laufwerk", "frei_gb", "gesamt_gb", "frei_prozent", "stufe")} for l in platte.laufwerke(con)],
                   "aufraeumen": platte.vorschlaege(con), "archiv": einstellungen.wert("archiv_ordner"),
                   "zuwaechse": platte.zuwaechse(con, pid), "ablagerungen": platte.ablagerungen(con, pid),
                   "claude": _claude_kurz(platte.claude_ablagen())}   # A1779: nur am PC (Pfade dieses PCs)
    except Exception:
        rechner = {"laufwerke": [], "aufraeumen": {"sicherungen": [], "bytes": 0, "ordner": ""}}
    from . import mcp_schluessel                       # A1826: Connector je Projekt – Zeile zum Kopieren, Stand des Schlüssels
    mcp = {"eintrag": mcp_schluessel.eintrag(p["name"], kern.lead(con, pid) or "TL"), **mcp_schluessel.stand(p["name"])}
    return {"version": __version__, "rechner": rechner, "mcp": mcp,
            "projekt": {"name": p["name"], "ordner": pe.get("ordner"), "arbeitsordner": pe.get("platz_wurzel") or "", "takt_min": pe.get("takt_min", TAKT_MIN),
                        "speicher_grenze_gb": pe.get("speicher_grenze_gb", SPEICHER_GRENZE_GB),
                        "stillstand_min": pe.get("stillstand_min", ueberwachung.STILLSTAND_MIN),
                        "lauf_ohne_angabe_min": pe.get("lauf_ohne_angabe_min", ueberwachung.LAUF_OHNE_ANGABE_MIN),
                        "entwickler_name": pe.get("entwickler_name", ""), "farbe": kern.projekt_wahl(con, pid, "farbe"),
                        "ansehen": pe.get("ansehen", ""),                                         # A3012 (TH200 H6)
                        "dateien_online": kern.projekt_wahl(con, pid, "dateien_online"),
                        "agentenfragen": kern.projekt_wahl(con, pid, "agentenfragen"),
                        "spec_vorlegen": kern.projekt_wahl(con, pid, "spec_vorlegen"),
                        "spec_frei": kern.projekt_wahl(con, pid, "spec_frei"),
                        "abnahme_kette": kern.projekt_wahl(con, pid, "abnahme_kette"), "merge_dienst": pe.get("merge_dienst", ""),
                        "pruefstufen": kern.projekt_wahl(con, pid, "pruefstufen"), "release_takt": kern.projekt_wahl(con, pid, "release_takt"),
                        "release_zeit": pe.get("release_zeit", ""), "plan_automatik": kern.projekt_wahl(con, pid, "plan_automatik"),
                        "neue_aufgaben": kern.projekt_wahl(con, pid, "neue_aufgaben"),
                        "meilenstein_fertig": kern.projekt_wahl(con, pid, "meilenstein_fertig"),
                        "merge_blick": kern.projekt_wahl(con, pid, "merge_blick"),             # A1858: nur der Mensch stellt sie
                        "merge_aussen_pruefung": kern.projekt_wahl(con, pid, "merge_aussen_pruefung"),
                        "versionen": kern.projekt_wahl(con, pid, "versionen"), "version_frist_tage": pe.get("version_frist_tage", kern.VERSION_FRIST_TAGE),
                        "ende_frist_min": pe.get("ende_frist_min", 5),
                        "schwere_befehle": pe.get("schwere_befehle") or [],
                        "info_ablage_h": pe.get("info_ablage_h", INFO_ABLAGE_H),
                        "limit_halt": _limit_halt(con, pid),                            # A1888: leer = aus
                        **_einst_konzept(con, pid, pe),                                 # A2184 (D2099, W2498): was das Konzept vorsieht
                        "empfehlung": empfehlung.tabelle(con, pid), "empfehlung_standard": empfehlung.STANDARD},
            "agenten": agenten,
            "pc": {**einstellungen.laden(), "datei": einstellungen.pfad(),
                   "vorrang_projekte": [r["name"] for r in con.execute("SELECT name FROM projekt ORDER BY name")]},
            # je Feld: die Vorgabe (zum Vergleich mit dem Wert) und ob der Wächter dafür neu starten muss
            "vorgaben": {"pc": {k: v[0] for k, v in einstellungen.FELDER.items() if k not in ("rechner", "db_pfad")},   # die beiden hängen am Rechner
                         "projekt": {"takt_min": TAKT_MIN, "speicher_grenze_gb": SPEICHER_GRENZE_GB,
                                     "stillstand_min": ueberwachung.STILLSTAND_MIN,
                                     "lauf_ohne_angabe_min": ueberwachung.LAUF_OHNE_ANGABE_MIN, "info_ablage_h": INFO_ABLAGE_H},
                         "web": {k: v[0] for k, v in abgleich.WEB_EINSTELLUNGEN.items()}},
            "neustart": list(einstellungen.NEUSTART),
            "betriebsart": _betriebsart_stand(),
            "seite": {"adresse": _seiten_adresse()},
            "turso": {"art": z.get("art") or "turso", "url": z.get("url", ""), "ca": z.get("ca", ""),
                      "abgleich": bool(z.get("abgleich")), "schluessel_gespeichert": bool(z.get("token")),
                      "datei": abgleich.zugang_pfad()},
            "web": web, "web_grenzen": {k: [lo, hi] for k, (_, lo, hi) in abgleich.WEB_EINSTELLUNGEN.items()},
            "richtlinien": daten_richtlinien(con, pid),                        # A2877: online nur lesen
            "skills": daten_skills(con, pid)}                                  # A2878: online nur lesen


def daten_regelwerk(sprache="de"):
    """Die mitgelieferte Vorlage für den Assistenten „Neues Projekt“: Regeln nach Gruppen, was ohne Auswahl übernommen wird."""
    from . import regelwerk
    return {"vorlage": regelwerk.vorlage(sprache), "vorgabe": regelwerk.vorgabe(False, sprache),
            "vorgabe_chat": regelwerk.vorgabe(True, sprache)}


def regeln_mit_herkunft(regeln):
    """Zu Regeln aus dem Grund-Regelwerk: Nummer, Titel, Gruppe, Erfahrung bzw. Warum (beide Sprachen) und ob der Wortlaut
    im Projekt angepasst wurde – die Oberfläche zeigt daraus die Gruppe „Grundregeln“."""
    from . import regelwerk
    for r in regeln:
        if r.get("vorlage"):
            r["grund"] = {s: regelwerk.herkunft(r["vorlage"], r["text"], s) for s in regelwerk.SPRACHEN}
            if not r["grund"]["de"]:
                r["grund"] = None
    return regeln


FACH_WORTE = {                                    # Fachgebiet aus der bisherigen Arbeit: Stichworte in Aufgaben-Titeln
    "Grafik": ("grafik", "sprite", "bild", "look", "icon", "logo", "optik", "textur", "karte"),
    "Code": ("code", "fix", "bug", "fehler", "test", "build", "refactor", "api", "funktion", "skript"),
    "Daten": ("daten", "json", "modell", "schema", "tabelle", "generator", "import", "export", "werte"),
    "Ausarbeiten": ("konzept", "analyse", "recherche", "bericht", "plan", "entwurf", "bewertung", "vergleich"),
    "Prüfen": ("prüf", "pruef", "abnahme", "review", "gegenlesen", "kontroll"),
    "Doku": ("doku", "anleitung", "hilfe", "readme", "handbuch"),
    "KI": ("ki-", "ki ", "prompt", "training", "comfy", "ollama"),
    "3D": ("3d", "mesh", "animation", "blender"),
}


def agent_vorschlag(con, pid, kennung):
    """Vorschlag für Fachgebiet und „Zuständig für“ aus der bisherigen Arbeit – der Lead bzw. der Mensch bestätigt ihn.
    Grundlage: die letzten fertigen Aufgaben (Titel, Meilensteine), abgelegte Dokumente, Prüfungen als Prüfer."""
    kern.agent_zeile(con, pid, kennung)
    aufgaben = con.execute("SELECT a.titel, b.titel AS bogen FROM aufgabe a LEFT JOIN bogen b ON b.id = a.bogen_id WHERE a.projekt_id = ?"
                           " AND a.agent = ? AND a.status = 'fertig' ORDER BY a.fertig_utc DESC LIMIT 60", (pid, kennung)).fetchall()
    dok = con.execute("SELECT count(*) FROM dokument WHERE projekt_id = ? AND angelegt_von = ?", (pid, kennung)).fetchone()[0]
    geprueft = con.execute("SELECT count(*) FROM pruefung WHERE projekt_id = ? AND pruefer = ? AND ergebnis != 'offen'", (pid, kennung)).fetchone()[0]
    grundlage = f"{len(aufgaben)} fertige Aufgaben, {dok} Dokumente, {geprueft} Prüfungen"
    if len(aufgaben) + geprueft < 3:
        return {"fachgebiet": None, "zustaendig": None, "grundlage": grundlage + " – zu wenig für einen Vorschlag"}
    punkte = {f: sum(any(w in (r["titel"] or "").lower() for w in worte) for r in aufgaben) for f, worte in FACH_WORTE.items()}
    if geprueft >= max(3, len(aufgaben)):          # prüft mehr, als er selbst abschließt
        fach = "Prüfen"
    else:
        fach, n = max(punkte.items(), key=lambda x: x[1])
        fach = fach if n >= max(2, len(aufgaben) // 5) else None
    boegen = {}
    for r in aufgaben:
        if r["bogen"]:
            boegen[r["bogen"]] = boegen.get(r["bogen"], 0) + 1
    oben = [b for b, _ in sorted(boegen.items(), key=lambda x: -x[1])[:3]]
    return {"fachgebiet": fach, "zustaendig": "; ".join(x[:60] for x in oben) or None, "grundlage": grundlage}


def daten_agent(con, pid, kennung):
    """Klick auf die Kachel: was macht er, was kommt noch, was liegt bei ihm."""
    a = con.execute("SELECT g.kennung, g.rufname, g.rolle, g.fachgebiet, coalesce(g.arbeitsweise, 'terminal') AS arbeitsweise, g.zustaendig, g.fasst_nicht_an,"
                    " g.soll, s.zustand, s.letzter_puls_utc, s.gestartet_utc,"
                    " s.ereignis, s.ereignis_text, s.ereignis_utc, s.kontext_prozent, s.limit_5h, s.limit_5h_reset_utc, s.limit_7t, s.limit_7t_reset_utc, s.kosten_usd, s.modell, s.denkstufe, s.status_utc, s.taetigkeit, s.taetigkeit_utc, s.claude_sitzung FROM agent g LEFT JOIN sitzung s ON s.id = (SELECT max(id) FROM sitzung WHERE agent_id = g.id)"
                    " WHERE g.projekt_id = ? AND g.kennung = ?", (pid, kennung)).fetchone()
    if not a:
        raise LookupError(kennung)
    alt = altbestand_bis(con, pid)
    aid = gerade(con, pid, kennung)[1]
    from . import aufwand, empfehlung, gespraech, herausnehmen, steuerung
    try:
        steuern = {"profil": steuerung.profil(con, pid, kennung), "prozess_laeuft": steuerung.laeuft(con, pid, kennung),
                   "fortsetzbar": bool(steuerung.letzte_sitzung(con, pid, kennung))}
    except Exception:                      # z. B. ohne Windows-API (Tests anderswo) – Anzeige geht trotzdem
        steuern = {}
    try:                                   # „In Claude öffnen“: laufende Sitzung mit Fernsteuerung
        steuern["claude_link"] = gespraech.link(a["claude_sitzung"]) if a["zustand"] == "aktiv" else None
    except Exception:
        steuern["claude_link"] = None
    return {
        **{k: v for k, v in dict(a).items() if k != "claude_sitzung"}, **steuern, **gerade_felder(con, pid, kennung),
        **aktiv_felder(con, pid, kennung, a),                                # A2316: arbeitet / still seit
        "co": kennung == kern.co_entwickler(con, pid),                       # A2019: angezeigt als „Co-Entwickler“
        "heraus": herausnehmen.stand(con, pid).get(kennung),                # A2159: herausgenommen? (von, seit_utc, laufendes, grund)
        "aufwand": aufwand.je_agent(con, pid, kennung),
        "empfehlung": empfehlung.fuer_agent(con, pid, kennung),
        "naechste": zeilen(con.execute(
            "SELECT id, titel, status, einstufung, rang, wartet_auf FROM aufgabe WHERE projekt_id = ? AND agent = ?"
            " AND status IN ('laeuft','wartet','blockiert') AND einstufung IN ('aktiv','keine_prio')"
            " AND id != coalesce(?, -1) ORDER BY CASE status WHEN 'laeuft' THEN 0 WHEN 'wartet' THEN 1 ELSE 2 END, rang, id LIMIT 8",
            (pid, kennung, aid))),
        "meldungen": zeilen(con.execute(
            "SELECT id, zeit_utc, art, kurz FROM nachricht WHERE projekt_id = ? AND von = ? ORDER BY id DESC LIMIT 5", (pid, kennung))),
        "an_ihn": zeilen(con.execute(
            "SELECT n.id, n.zeit_utc, n.von, n.art, n.kurz FROM empfang e JOIN nachricht n ON n.id = e.nachricht_id"
            " WHERE n.projekt_id = ? AND e.agent = ? AND e.status = 'offen' AND n.id > ? ORDER BY n.id DESC LIMIT 8",
            (pid, kennung, alt))),
        "offen_alt": con.execute("SELECT count(*) FROM empfang e JOIN nachricht n ON n.id = e.nachricht_id WHERE n.projekt_id = ?"
                                 " AND e.agent = ? AND e.status = 'offen' AND n.id <= ?", (pid, kennung, alt)).fetchone()[0],
        "laeufe": zeilen(con.execute(
            "SELECT id, beschreibung, status, coalesce(start_utc, angemeldet_utc) AS start_utc, aufgabe_id FROM lauf WHERE projekt_id = ? AND agent = ?"
            " AND status IN ('angemeldet','laeuft') ORDER BY id DESC", (pid, kennung))),
        "pruefungen": zeilen(con.execute(
            "SELECT id, aufgabe_id, zweig, sha, bauer, pruefer, angefragt_utc FROM pruefung WHERE projekt_id = ?"
            " AND ergebnis = 'offen' AND (pruefer = ? OR bauer = ?) ORDER BY id DESC LIMIT 8", (pid, kennung, kennung))),
    }


def daten_gespraech(con, pid, q):
    from . import gespraech
    zahl = lambda k: int(q[k][0]) if q.get(k, [""])[0].isdigit() else None
    return gespraech.daten(con, pid, q.get("kennung", [""])[0], q.get("sitzung", [""])[0] or None, vor=zahl("vor"), ab=zahl("ab"))


def daten_agenten_alle(con, pid):
    return {r["kennung"]: daten_agent(con, pid, r["kennung"])
            for r in con.execute("SELECT kennung FROM agent WHERE projekt_id = ? AND soll != 'aus'", (pid,))}


def vorgeschichte(con, pid, f):
    v = []
    if f["aufgabe_id"]:
        a = con.execute("SELECT id, titel, status, agent, bemerkung FROM aufgabe WHERE id = ?", (f["aufgabe_id"],)).fetchone()
        if a:
            v.append({"art": "aufgabe", "ref": f"A{a['id']}", "titel": a["titel"],
                      "text": (a["bemerkung"] or "")[-900:], "zusatz": f"{a['status']} · {a['agent'] or '–'}"})
    vor, tiefe = f["folge_von"], 0
    while vor and tiefe < 5:
        p = con.execute("SELECT id, kurz, antwort, folge_von FROM frage WHERE id = ?", (vor,)).fetchone()
        if not p:
            break
        v.append({"art": "frage", "ref": f"F{p['id']}", "titel": p["kurz"], "text": p["antwort"] or "(offen)"})
        vor, tiefe = p["folge_von"], tiefe + 1
    muster = [f"%Frage {f['id']}%", f"%F{f['id']} %", f"%F-{f['id']}%"]
    for b in con.execute("SELECT id, zeit_utc, stichwort, regel FROM beschluss WHERE projekt_id = ? AND"
                         " (regel LIKE ? OR regel LIKE ? OR regel LIKE ? OR quelle LIKE ?) ORDER BY id DESC LIMIT 5",
                         (pid, *muster, muster[0])):
        v.append({"art": "beschluss", "ref": f"B{b['id']}", "titel": b["stichwort"], "text": b["regel"][:600],
                  "zeit": b["zeit_utc"]})
    bedingung = "kurz LIKE ? OR kurz LIKE ? OR kurz LIKE ?"
    par = list(muster)
    if f["aufgabe_id"]:
        bedingung += " OR aufgabe_id = ?"
        par.append(f["aufgabe_id"])
    for n in con.execute(f"SELECT id, zeit_utc, von, kurz FROM nachricht WHERE projekt_id = ? AND ({bedingung})"
                         " ORDER BY id DESC LIMIT 6", (pid, *par)):
        v.append({"art": "nachricht", "ref": f"#{n['id']}", "titel": n["kurz"], "text": n["von"], "zeit": n["zeit_utc"]})
    return v


def haelt(con, pid, f):
    """Welche Aufgaben diese Frage aufhält: Wartegründe auf F…, sonst die Aufgabe einer blockierenden Frage."""
    aus = zeilen(con.execute(
        "SELECT a.id, a.agent, a.titel, min(w.angelegt_utc) AS seit FROM wartegrund w JOIN aufgabe a ON a.id = w.aufgabe_id"
        " WHERE w.projekt_id = ? AND w.art = 'frage' AND w.bezug = ? AND w.erledigt_utc IS NULL"
        " AND a.status IN ('wartet', 'blockiert') GROUP BY a.id ORDER BY a.id", (pid, f"F{f['id']}")))
    if f["blockiert"] and f["aufgabe_id"] and not any(x["id"] == f["aufgabe_id"] for x in aus):
        a = con.execute("SELECT id, agent, titel, status FROM aufgabe WHERE id = ?", (f["aufgabe_id"],)).fetchone()
        if a and a["status"] not in ("fertig", "verworfen"):
            aus.append({"id": a["id"], "agent": a["agent"], "titel": a["titel"], "seit": f["zeit_utc"]})
    return aus


def _ueber_lead(con, pid, d):
    """A2021: hat der Lead die Frage weitergeleitet, fragt er sie den Menschen – „von“ ist dann der Lead, der ursprüngliche
    Fragesteller steht in „fragesteller“ (und im Verlauf)."""
    u = kern.frage_ueber(con, pid, d["id"])
    if u and u != d.get("von"):
        d["fragesteller"], d["von"] = d.get("von"), u
    return d


def daten_fragen_erledigt(con, pid, grenze=60):
    """A1657 Fragen › Erledigt: die zuletzt beantworteten oder verworfenen Fragen an den Menschen, neueste zuerst."""
    aus = []
    for f in con.execute("SELECT id, von, kurz, status, antwort_art, antwort, antwort_utc, optionen FROM frage WHERE projekt_id = ?"
                         " AND an = 'entwickler' AND status != 'offen' ORDER BY coalesce(antwort_utc, zeit_utc) DESC, id DESC LIMIT ?",
                         (pid, grenze)).fetchall():
        d = _ueber_lead(con, pid, dict(f))
        if d["antwort_art"] == "option":                  # Text der gewählten Option dazu
            d["option_text"] = next((o.get("text") for o in json.loads(f["optionen"] or "[]") if o.get("kenn") == d["antwort"]), None)
        del d["optionen"]
        aus.append(d)
    return aus


def daten_fragen(con, pid, alle=False):
    from . import dokumente
    sql = "SELECT * FROM frage WHERE projekt_id = ? AND an = 'entwickler' AND status = 'offen'"
    if not alle:
        sql += " AND geparkt_utc IS NULL"
    aus = []
    for f in con.execute(sql + " ORDER BY geparkt_utc IS NOT NULL, blockiert DESC, id DESC LIMIT 80", (pid,)).fetchall():
        d = _ueber_lead(con, pid, dict(f))
        d["optionen"] = json.loads(f["optionen"] or "[]")
        d["vorgeschichte"] = vorgeschichte(con, pid, f)
        d["verlauf"] = zeilen(con.execute("SELECT zeit_utc, von, art, text FROM frage_verlauf WHERE frage_id = ?"
                                          " ORDER BY id", (f["id"],)))
        d["nachtrag_ids"] = [r[0] for r in con.execute(   # A1837: ungelesene Nachträge – die Seite markiert sie beim Anzeigen
            "SELECT v.nachricht_id FROM frage_verlauf v JOIN empfang e ON e.nachricht_id = v.nachricht_id AND e.agent = ?"
            " AND e.status = 'offen' WHERE v.frage_id = ?", (kern.ENTWICKLER, f["id"]))]
        d["wartet_auf_fragesteller"] = bool(d["verlauf"]) and d["verlauf"][-1]["art"] == "rueckfrage"
        d["haelt"] = haelt(con, pid, f)
        d["dokumente"] = zeilen(con.execute(
            "SELECT d.id, d.titel, d.art, d.online, v.endung FROM dokument d JOIN dokument_version v ON v.dokument_id = d.id AND v.nr ="
            " (SELECT max(nr) FROM dokument_version WHERE dokument_id = d.id) WHERE d.projekt_id = ? AND d.bezug_art = 'frage'"
            " AND d.bezug_id = ? AND d.status = 'aktuell' ORDER BY d.id", (pid, f["id"])))
        for x in d["dokumente"]:
            x["vorschau"] = dokumente.FORMATE.get(x["endung"], ("", "", "download"))[2]
        # Varianten: Dokument an einer Option (amw frage neu --anhang A=…) – auch eins, das woanders hängt
        for o in d["optionen"]:
            if o.get("dokument"):
                x = next((x for x in d["dokumente"] if x["id"] == o["dokument"]), None) or (zeilen(con.execute(
                    "SELECT d.id, d.titel, d.art, d.online, v.endung FROM dokument d JOIN dokument_version v ON v.dokument_id = d.id"
                    " AND v.nr = (SELECT max(nr) FROM dokument_version WHERE dokument_id = d.id) WHERE d.id = ? AND d.projekt_id = ?"
                    " AND d.status != 'geloescht'", (o["dokument"], pid))) or [None])[0]
                if x:
                    x["vorschau"] = dokumente.FORMATE.get(x["endung"], ("", "", "download"))[2]
                o["anhang"] = x
        varianten = {o["dokument"] for o in d["optionen"] if o.get("anhang")}
        d["dokumente"] = [x for x in d["dokumente"] if x["id"] not in varianten]
        aus.append(d)
    return aus


def daten_pakete(con, pid):
    """A1850 Arbeit › Pakete: p-Pakete mit Art, Zustand, Kosten, Startgrund; Plätze, Pause/Wartung (→ amw/paketliste.py)."""
    from . import paketliste
    return paketliste.daten(con, pid)


def daten_pause(con, pid):
    """A2042: Pause für alles – an/bis/grund und die Rückmeldung je Agent, Headless-Paket und Lauf (pause.zustand)."""
    from . import pause
    return pause.zustand(con, pid)


def daten_kosten(con, pid):
    """A2040 (D1531 §10): Kosten des Projekts – bisher (gemessen), noch (Schätzung offener Pakete), gesamt (messung.projekt_kosten)."""
    from . import messung
    return messung.projekt_kosten(con, pid)


def daten_mitlesen(con, pid, q):
    """A1850: was der Arbeiter auf Platz N gerade tut (stream-json) – nur am PC, geht nicht in die Synchronisierung."""
    from . import paketliste
    try:
        nr = int((q.get("platz") or ["1"])[0])
    except ValueError:
        nr = 0
    return paketliste.mitlesen(con, pid, nr)


def daten_lauf_ausgabe(con, pid, q):
    """A2044: das Ende der Ausgabedatei eines Laufs dieses Projekts (nur am PC – die Datei liegt hier; geht nicht in die
    Synchronisierung)."""
    from . import betrieb
    try:
        lid = int((q.get("lauf") or ["0"])[0])
    except ValueError:
        lid = 0
    return betrieb.ausgabe(con, pid, lid)


def daten_arbeitsgaenge(con, pid, bogen):
    """A2941 (TH200 G9): die Arbeitsgänge eines laufenden Meilensteins – erst beim Aufklappen in Schritt 4."""
    from . import schritt_fein_umsetzung
    try:
        bid = int(bogen)
    except (TypeError, ValueError):
        raise LookupError(bogen) from None
    return schritt_fein_umsetzung.arbeitsgaenge(con, pid, bid)


def daten_projektweg(con, pid):
    """A2033: die Seite „Projektweg“ – Leiste, Ansicht je Schritt, Verlauf, Fortschritt der Planer (projektweg_seite.daten)."""
    from . import projektweg_seite
    return projektweg_seite.daten(con, pid)


def daten_zeitplan(con, pid):
    """A2045 (V7): geplante Start- und Endzeit je offenem Paket (zeitplan.berechnen) – für Lagebild und Planung."""
    from . import zeitplan
    return zeitplan.berechnen(con, pid)


def daten_ende_stand(con, pid):
    """A2048 (V12): Rückmeldung zu „Alle speichern & beenden“ – je Agent sichert, abgemeldet oder beendet."""
    from . import steuerung
    return steuerung.ende_stand(con, pid)


def daten_aufgaben(con, pid, q):
    sql = ("SELECT id, titel, agent, status, einstufung, rang, wartet_auf, angelegt_utc, fertig_utc, geaendert_utc FROM aufgabe"
           " WHERE projekt_id = ?")
    par = [pid]
    sicht = q.get("sicht", ["offen"])[0]
    if sicht == "offen":
        sql += " AND status IN ('wartet','laeuft','blockiert') AND einstufung IN ('aktiv','keine_prio')"
    elif sicht == "geparkt":
        sql += " AND einstufung = 'geparkt' AND status NOT IN ('fertig','verworfen')"
    elif sicht == "pool":
        sql += " AND einstufung = 'pool' AND status NOT IN ('fertig','verworfen')"
    elif sicht == "erledigt":
        sql += " AND status IN ('fertig','verworfen')"
    if q.get("agent", [""])[0]:
        sql += " AND agent = ?"
        par.append(q["agent"][0])
    if q.get("q", [""])[0]:
        sql += " AND (titel LIKE ? OR bemerkung LIKE ?)"
        par += [f"%{q['q'][0]}%"] * 2
    ordnung = " ORDER BY fertig_utc DESC" if sicht == "erledigt" else " ORDER BY rang, id DESC"
    liste = zeilen(con.execute(sql + ordnung + " LIMIT 400", par))
    if sicht == "offen":                    # „läuft jetzt“: woran ein Agent mit laufender Sitzung gerade arbeitet
        jetzt = aktuelle_aufgaben(con, pid)
        for x in liste:
            x["jetzt"] = jetzt.get(x["id"])
    return liste


def aktuelle_aufgaben(con, pid):
    """Aufgabe → Agent, an der eine laufende Sitzung gerade arbeitet (Tätigkeit mit A1234, laufende Aufgabe, letzte Meldung).
    Agenten setzen den Aufgaben-Status selten auf „läuft“; so bleibt die Spalte trotzdem nicht leer."""
    erg = {}
    for a in con.execute("SELECT g.kennung, s.taetigkeit FROM agent g JOIN sitzung s ON s.agent_id = g.id AND s.zustand = 'aktiv'"
                         " WHERE g.projekt_id = ?", (pid,)).fetchall():
        aid = None
        m = AUFGABE_IN_TEXT.search(a["taetigkeit"] or "")
        if m:
            aid = int(m.group(1))
        else:
            aid = gerade(con, pid, a["kennung"])[1]
        if aid:
            erg.setdefault(aid, a["kennung"])
    return erg


def daten_wissen(con, pid, q):
    such = q.get("q", [""])[0].strip()
    muster = f"%{such}%"
    if such:
        b = con.execute("SELECT id, zeit_utc, thema, stichwort, regel, quelle, status FROM beschluss WHERE projekt_id = ?"
                        " AND (stichwort LIKE ? OR regel LIKE ? OR 'B' || id = upper(?)) ORDER BY 'B' || id = upper(?) DESC, id DESC LIMIT 80",
                        (pid, muster, muster, such, such))         # A2115: „B123“ findet auch den Beschluss selbst
        w = con.execute("SELECT id, zeit_utc, text, kanal FROM wortlaut WHERE projekt_id = ? AND (text LIKE ? OR 'W' || id = upper(?))"
                        " ORDER BY 'W' || id = upper(?) DESC, id DESC LIMIT 80", (pid, muster, such, such))
    else:
        b = con.execute("SELECT id, zeit_utc, thema, stichwort, regel, quelle, status FROM beschluss WHERE projekt_id = ?"
                        " AND status = 'gilt' ORDER BY id DESC LIMIT 60", (pid,))
        w = con.execute("SELECT id, zeit_utc, text, kanal FROM wortlaut WHERE projekt_id = ? ORDER BY id DESC LIMIT 60",
                        (pid,))
    r = con.execute("SELECT ebene, nr, teil, text, stand_utc, vorlage FROM regel WHERE projekt_id = ?"
                    + (" AND text LIKE ?" if such else "") + " ORDER BY ebene, nr", (pid, muster) if such else (pid,))
    n = con.execute("SELECT schluessel, wert, geaendert_utc FROM notiz WHERE projekt_id = ?"
                    + (" AND (schluessel LIKE ? OR wert LIKE ?)" if such else "") + " ORDER BY schluessel",
                    (pid, muster, muster) if such else (pid,))
    z = lambda sql, *par: con.execute(sql, (pid, *par)).fetchone()[0]
    anzahl = {"themen": z("SELECT count(*) FROM thema WHERE projekt_id = ?"),       # alle, nicht nur die gezeigten
              "beschluesse": z("SELECT count(*) FROM beschluss WHERE projekt_id = ? AND (stichwort LIKE ? OR regel LIKE ? OR 'B' || id = upper(?))",
                               muster, muster, such) if such else z("SELECT count(*) FROM beschluss WHERE projekt_id = ? AND status = 'gilt'"),
              "wortlaut": z("SELECT count(*) FROM wortlaut WHERE projekt_id = ? AND (text LIKE ? OR 'W' || id = upper(?))", muster, such) if such
              else z("SELECT count(*) FROM wortlaut WHERE projekt_id = ?")}
    from . import regelwerk
    return {"beschluesse": zeilen(b), "wortlaut": zeilen(w), "regeln": regeln_mit_herkunft(zeilen(r)), "notizen": zeilen(n), "anzahl": anzahl,
            "grundregeln": regelwerk.abgleich(con, pid)}


def daten_suche(con, pid, q):
    """Suche über alles im Projekt; mit alle=1 (A2014, Kopfzeile) danach die anderen Projekte dieser AMW, je Treffer mit
    „projekt“ (uid) und „projekt_name“ – das eigene Projekt bleibt vorn."""
    aus = _suche_projekt(con, pid, q)
    if q.get("alle", ["0"])[0] == "1" and len(q.get("q", [""])[0].strip()) >= 2:
        for p in con.execute("SELECT id, uid, name FROM projekt WHERE id != ? ORDER BY id", (pid,)).fetchall():
            aus += [{**x, "projekt": p["uid"], "projekt_name": p["name"]} for x in _suche_projekt(con, p["id"], q)]
    return aus


def _suche_projekt(con, pid, q):
    such = q.get("q", [""])[0].strip()
    if len(such) < 2:
        return []
    m = f"%{such}%"
    from . import meilensteine, nummernsuche              # A2089: „M19“ findet den Meilenstein und die Nachrichten mit Bezug auf ihn
    bezug = meilensteine.suchbezug(con, pid, such)
    aus = nummernsuche.treffer(con, pid, such)            # A2114: eine Nummer findet das Ding selbst zuerst
    for x in aus:
        if x["art"] == "pruefung":                        # A2115: eine Prüfung steht auf der Karte ihrer Aufgabe
            x["aufgabe"] = con.execute("SELECT aufgabe_id FROM pruefung WHERE projekt_id = ? AND id = ?",
                                       (pid, int(x["ref"][1:]))).fetchone()[0]
    da = {(x["art"], x["ref"]) for x in aus}
    teile = [
        ("meilenstein", "SELECT 'M' || nr AS ref, titel AS titel, status AS zusatz, angelegt_utc AS zeit FROM bogen"
                        " WHERE projekt_id = ? AND (titel LIKE ? OR ziel LIKE ? OR 'M' || nr = upper(?))", 4),
        ("aufgabe", "SELECT 'A' || id AS ref, titel AS titel, status AS zusatz, angelegt_utc AS zeit FROM aufgabe"
                    " WHERE projekt_id = ? AND (titel LIKE ? OR bemerkung LIKE ?)", 3),
        ("beschluss", "SELECT 'B' || id, stichwort, status, zeit_utc FROM beschluss WHERE projekt_id = ?"
                      " AND (stichwort LIKE ? OR regel LIKE ?)", 3),
        ("frage", "SELECT 'F' || id, kurz, status, zeit_utc FROM frage WHERE projekt_id = ? AND (kurz LIKE ? OR antwort LIKE ?)", 3),
        ("wortlaut", "SELECT 'W' || id, substr(text, 1, 200), kanal, zeit_utc FROM wortlaut WHERE projekt_id = ? AND text LIKE ?", 2),
        ("nachricht", "SELECT '#' || id, kurz, von, zeit_utc FROM nachricht WHERE projekt_id = ? AND (kurz LIKE ? OR text LIKE ? OR bezug = ?)", 4),
        ("dokument", "SELECT 'D' || d.id, d.titel, d.art, d.angelegt_utc FROM dokument d WHERE d.projekt_id = ? AND d.status != 'geloescht'"
                     " AND (d.titel LIKE ? OR EXISTS (SELECT 1 FROM dokument_version v WHERE v.dokument_id = d.id AND v.suchtext LIKE ?))", 3),
    ]
    for art, sql, n in teile:
        par = (pid, m, m, such) if art == "meilenstein" else (pid, m, m, bezug or "") if art == "nachricht" else (pid, *[m] * (n - 1))
        for r in con.execute(sql + " ORDER BY 4 DESC LIMIT 25", par):
            if (art, r[0]) not in da:
                aus.append({"art": art, "ref": r[0], "titel": r[1], "zusatz": r[2], "zeit": r[3]})
    return aus


def daten_dokumente(con, pid, q):
    """Bereich „Dokumente“: Liste mit Filtern (Art, Bezug, Agent, Suche, Status) und was es zum Filtern gibt."""
    from . import dokumente, planung
    w = lambda k: (q.get(k, [""])[0] or "").strip() or None
    status = w("status") or "aktuell"
    liste = dokumente.liste(con, pid, w("art"), w("bezug_art"), int(w("bezug_id")) if (w("bezug_id") or "").isdigit() else None,
                            w("von"), w("q"), None if status == "alle" else status)
    ki_doks = {r[0] for r in con.execute("SELECT DISTINCT v.dokument_id FROM ki_herkunft h JOIN dokument_version v"
                                         " ON v.id = h.dokument_version_id JOIN dokument d ON d.id = v.dokument_id WHERE d.projekt_id = ?", (pid,))}
    entscheid = {r[0]: r[1] for r in con.execute(
        "SELECT dokument_id, art FROM ki_vermerk WHERE id IN (SELECT max(id) FROM ki_vermerk WHERE projekt_id = ?"
        " AND art IN ('ausgewaehlt', 'verworfen') GROUP BY dokument_id)", (pid,))}
    for d in liste:
        d.pop("sha256", None)
        if d["id"] in ki_doks:                    # KI-Ergebnis: ausgewählt | verworfen | offen (Karte zeigt es)
            d["ki"] = entscheid.get(d["id"], "offen")
    zahl = lambda sql: {r[0]: r[1] for r in con.execute(sql, (pid,))}
    return {"dokumente": liste, "arten": zahl("SELECT art, count(*) FROM dokument WHERE projekt_id = ? AND status = 'aktuell' GROUP BY art"),
            "von": zahl("SELECT angelegt_von, count(*) FROM dokument WHERE projekt_id = ? AND status = 'aktuell' GROUP BY angelegt_von"),
            "archiviert": con.execute("SELECT count(*) FROM dokument WHERE projekt_id = ? AND status = 'archiviert'", (pid,)).fetchone()[0],
            "boegen": [{"id": b["id"], "titel": b["titel"]} for b in planung.boegen(con, pid)]}


def daten_dokument(con, pid, q, gespraech=None):
    """Ein Dokument: Versionen, Gespräch, wozu es gehört; bei Text-Formaten der Inhalt der gewählten Version.
    `gespraech`: schon geholt (der Abgleich holt die Gespräche aller Dokumente auf einmal)."""
    from . import dokumente
    did = int(q.get("id", ["0"])[0] or 0)
    d = dokumente.dokument(con, pid, did)
    for v in d["versionen"]:
        v.pop("sha256", None)
    d["gespraech"] = dokumente.gespraech(con, pid, did) if gespraech is None else gespraech
    if d["bezug_art"]:
        spalte = {"bogen": "titel", "aufgabe": "titel", "frage": "kurz", "beschluss": "stichwort"}[d["bezug_art"]]
        r = con.execute(f"SELECT {spalte} FROM {d['bezug_art']} WHERE id = ?", (d["bezug_id"],)).fetchone()
        d["bezug_titel"] = r[0] if r else None
    nr = int(q.get("v", ["0"])[0] or 0) or d["versionen"][-1]["nr"]
    v = next((x for x in d["versionen"] if x["nr"] == nr), d["versionen"][-1])
    d["gezeigt"] = v["nr"]
    from . import ki
    d["ki_herkunft"] = [{k: h[k] for k in ("nr", "ki", "ki_version", "modell", "modell_lizenz", "modelle", "vorlage", "prompt",
                                           "negativ", "seed", "lauf_id", "dauer_s", "vram_spitze_gb", "gegenprobe", "zeit_utc")}
                        for h in ki.herkunft_von(con, pid, did)]
    if d["ki_herkunft"]:
        d["ki_vermerke"] = ki.vermerke_von(con, pid, did)
    if v["vorschau"] == "text" and d["status"] != "geloescht":
        roh, _ = dokumente.inhalt(con, pid, did, v["nr"])
        d["text"] = roh.decode("utf-8", errors="replace")
    return d


def _sammeln(con, pid):
    """fuer_dich.sammeln einmal je Anfrage bzw. Runde (einmal, A2081) – Karte, Zahl am Menü und Projektliste rechnen dasselbe."""
    from . import einmal, fuer_dich
    return einmal.einmal(con, ("fuer_dich", pid), lambda: fuer_dich.sammeln(con, pid), kopie=True)


def _fuer_dich(con, pid):
    """A2113: „Für dich“ im Leitstand – dieselbe Quelle wie die Zahl am Menüpunkt und im Projektwechsel (fuer_dich, A2142)."""
    try:
        return _sammeln(con, pid)
    except Exception as x:                                # noqa: BLE001 – der Leitstand zeigt sich trotzdem, der Fehler ist sichtbar
        import logging
        logging.getLogger("amw.workbench").exception("für dich in Projekt %s", pid)
        return {"eintraege": [], "zahl": None, "fehler": [{"quelle": "alle", "text": f"{type(x).__name__}: {x}"[:300]}]}


def _fuer_dich_zahl(con, pid):
    """A2014: wie viel im Projekt auf den Menschen wartet – dieselbe Zahl wie „Für dich“ im Leitstand (fuer_dich, A2142)."""
    try:
        return _sammeln(con, pid)["zahl"]
    except Exception:                                     # noqa: BLE001 – ein Zähler darf die Projektwahl nie verhindern
        import logging
        logging.getLogger("amw.workbench").exception("für dich in Projekt %s", pid)
        return None


def daten_gesamtsicht(con, pid):
    """A2014 (Kleinprobe A2010, D1904): alle Projekte dieser AMW als Karten – für dich, Fortschritt der aktiven Meilensteine,
    Prognose mit Verzug, wie viele Agenten gerade arbeiten. Eigener Abruf (die Prognose ist teuer), erst beim Öffnen geholt."""
    from . import leitstand_daten
    aus = []
    for p in con.execute("SELECT id, uid, name FROM projekt ORDER BY id").fetchall():
        d = leitstand_daten.daten(con, p["id"])
        ms = [r["nr"] for r in con.execute("SELECT nr FROM bogen WHERE projekt_id = ? AND status = 'aktiv' ORDER BY nr", (p["id"],))]
        aus.append({"uid": p["uid"], "name": p["name"], "farbe": kern.projekt_wahl(con, p["id"], "farbe"), "aktiv": p["id"] == pid,
                    "fuer_dich": _fuer_dich_zahl(con, p["id"]), "fortschritt": d["fortschritt"], "meilensteine": ms,
                    "arbeiten": len(d["jetzt"])})
    return {"projekte": aus}


def daten_projekte(con, pid, fuer_dich=True):
    """Projekt-Auswahl: alle Projekte dieser AMW mit dem, was man ohne Wechsel sehen will (offene Fragen an den
    Entwickler, Halt). Umschalten ändert nur die Ansicht (doc/plan-projektwahl.md)."""
    from . import einstellungen
    aus = []
    for p in con.execute("SELECT id, uid, name, einstellungen, angelegt_utc FROM projekt ORDER BY id").fetchall():
        z = con.execute(
            "SELECT (SELECT count(*) FROM frage WHERE projekt_id = :p AND an = 'entwickler' AND status = 'offen'"
            "  AND geparkt_utc IS NULL) AS fragen,"
            " (SELECT count(*) FROM agent WHERE projekt_id = :p AND entfernt_utc IS NULL) AS agenten", {"p": p["id"]}).fetchone()
        aus.append({"uid": p["uid"], "name": p["name"], "farbe": kern.projekt_wahl(con, p["id"], "farbe"),
                    "fragen": z["fragen"], "agenten": z["agenten"], "seit": p["angelegt_utc"], "aktiv": p["id"] == pid,
                    "halt": bool(kern.aktive_sperren(con, p["id"], art="halt")),
                    **({"fuer_dich": _fuer_dich_zahl(con, p["id"])} if fuer_dich else {})})   # A2014: Zähler wie im Leitstand; nicht beim Abgleich
    rechner = einstellungen.wert("rechner")
    for e in aus:
        e["rechner"] = rechner
    # Projekte anderer Rechner: aus dem Verzeichnis im Online-Speicher (der Abgleich liest es mit); öffnen = Online-Seite
    from . import abgleich, push
    link = (push.laden().get("link") or "").rstrip("/")
    eigene = {e["uid"] for e in aus}
    grenze = time.time() - 7 * 86400
    from .projekt_loeschen import ist_rest
    for f in abgleich.VERZEICHNIS["projekte"]:
        if f["uid"] in eigene:
            continue
        if ist_rest(f, rechner):                      # A2363: dieser Rechner, kein lokales Projekt, nicht mehr aufgefrischt –
            aus.append({"uid": f["uid"], "name": f["name"], "farbe": "grau", "fragen": 0, "agenten": 0, "halt": False,   # kein
                        "aktiv": False, "fern": True, "rest": True, "rechner": f["rechner"], "online": ""})   # fremdes Projekt
            continue
        try:
            gesehen = db.utc_lesen(f["gesehen_utc"]).timestamp()
        except (TypeError, ValueError):
            gesehen = 0
        aus.append({"uid": f["uid"], "name": f["name"], "farbe": f["farbe"] or "bernstein", "fragen": int(f["fragen"] or 0),
                    "agenten": int(f["agenten"] or 0), "halt": bool(int(f["halt"] or 0)), "aktiv": False, "fern": True,
                    "rechner": f["rechner"], "erreichbar": gesehen > grenze,
                    "online": f"{link}/?projekt={f['uid']}" if link.startswith(("https://", "http://")) else ""})
    return {"projekte": aus, "rechner": rechner}


def daten_betrieb(con, pid):
    sitz = zeilen(con.execute(
        "SELECT g.kennung, s.zustand, s.gestartet_utc, s.letzter_puls_utc, s.beendet_utc FROM sitzung s"
        " JOIN agent g ON g.id = s.agent_id WHERE g.projekt_id = ? ORDER BY s.id DESC LIMIT 30", (pid,)))
    laeufe = zeilen(con.execute("SELECT id, agent, beschreibung, status, angemeldet_utc, start_utc, ende_utc, rc, gpu"
                                " FROM lauf WHERE projekt_id = ? ORDER BY id DESC LIMIT 30", (pid,)))
    # Grafikkarte und Schirm gibt es auf dem PC nur einmal: was ein anderes Projekt dort gerade belegt (ohne Inhalt)
    fremd = zeilen(con.execute("SELECT p.name AS projekt, l.gpu, l.schirm, l.start_utc FROM lauf l JOIN projekt p"
                               " ON p.id = l.projekt_id WHERE l.projekt_id != ? AND l.status = 'laeuft'"
                               " AND (l.gpu = 1 OR l.schirm = 1)", (pid,)))
    sperren = [dict(s) for s in kern.aktive_sperren(con, pid)]
    server = zeilen(con.execute("SELECT name, port, zustand, seit_utc, geprueft_utc, zustaendig, neustart, ausfaelle,"
                                " letzter_neustart_utc FROM server WHERE projekt_id = ? AND aktiv = 1 ORDER BY name", (pid,)))
    logdatei = os.path.join(os.path.dirname(db.db_pfad()), "dienst.log")
    log = []
    if os.path.exists(logdatei):
        with open(logdatei, encoding="utf-8", errors="replace") as f:
            log = f.readlines()[-25:]
    frei, gesamt = speicher_frei_gb()
    from . import statusline
    from . import ki
    from . import messung
    try:                                             # A2004: Kennzahl Anteil p (7 Tage, Ziel ≥ 50 %) – nur die Anzahl, ohne Kosten
        p_quote = messung.p_quote(con, pid, kosten=False)
    except Exception:                                # noqa: BLE001 – eine Kennzahl darf die Seite nie verhindern
        p_quote = None
    from . import betrieb_seite                      # A2013: Reiter Auslieferungen, Verbrauch, Rechner, Gesundheit
    return {"seite": betrieb_seite.daten(con, pid), "p_quote": p_quote, "sitzungen": sitz, "laeufe": laeufe, "fremd": fremd, "sperren": sperren, "server": server,
            "log": [z.rstrip() for z in log],
            "verbrauch": statusline.verbrauch_tage(con, pid, 7), "ki": ki.uebersicht(con, pid), "gesundheit": herzschlag.gesundheit(),
            "speicher": {"frei": frei, "gesamt": gesamt, "grenze": speicher_grenze(con, pid)}, "db": db.db_pfad()}


def daten_versionshinweise(con, pid):
    """Seite „Versionshinweise“: eingetragene Versionen (neueste zuerst) mit dem Text für alle und der Entwurf der
    nächsten Version aus den fertigen Aufgaben (ohne KI)."""
    from . import versionshinweise
    versionen = zeilen(con.execute("SELECT id, version, zeit_utc, titel, text_oeffentlich, text_intern, aufgaben FROM release"
                                   " WHERE projekt_id = ? AND art = 'version' ORDER BY zeit_utc DESC, id DESC LIMIT 200", (pid,)))
    return {"versionen": versionen, "entwurf": versionshinweise.entwurf(con, pid)}


def daten_releases(con, pid):
    return zeilen(con.execute("SELECT id, art, version, zeit_utc, commit_sha, titel, text_intern, aufgaben,"
                              " veroeffentlicht_utc FROM release WHERE projekt_id = ? ORDER BY zeit_utc DESC LIMIT 200",
                              (pid,)))


# --- Server --------------------------------------------------------------------------------------

def _bereich(kopf, laenge):
    """Range-Kopf „bytes=a-b“ / „bytes=a-“ / „bytes=-n“ → (von, bis) einschließlich; None = ganze Datei; "falsch" = 416.
    Mehrere Bereiche gibt es nicht (dann die ganze Datei)."""
    if not kopf or not kopf.startswith("bytes=") or "," in kopf:
        return None
    a, _, b = kopf[6:].strip().partition("-")
    try:
        if not a:
            n = int(b)
            return (max(0, laenge - n), laenge - 1) if n > 0 and laenge else "falsch"
        von, bis = int(a), int(b) if b else laenge - 1
    except ValueError:
        return None
    if von >= laenge or bis < von:
        return "falsch"
    return von, min(bis, laenge - 1)


def baue_handler(port, token, netz=None):
    anfragezeit.einhaengen()                          # A2035: externe Aufrufe je Anfrage mitzählen
    from . import __version__
    seite_ = seite().replace("__AMW_TOKEN__", token).replace("__AMW_VERSION__", __version__).encode("utf-8")   # A2005: aus den Bausteinen; A2366: mit Version

    class Handler(BaseHTTPRequestHandler):
        server_version = "amw-workbench"

        def log_message(self, *args):
            pass

        def _senden(self, code, daten, typ="application/json; charset=utf-8"):
            self._code = code
            body = daten if isinstance(daten, bytes) else json.dumps(daten, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", typ)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Referrer-Policy", "no-referrer")
            if typ.startswith("text/html"):
                self.send_header("Content-Security-Policy",
                                 "default-src 'none'; script-src 'self' 'unsafe-inline'; style-src 'unsafe-inline';"
                                 " connect-src 'self'; img-src 'self' data: blob:; media-src 'self'; frame-src 'self'; base-uri 'none';"
                                 " form-action 'none'")
            self.end_headers()
            self.wfile.write(body)

        def _datei(self, q):
            """Datei eines Dokuments. HTML (Mockup) und SVG laufen abgeschottet (CSP sandbox, eigener Ursprung) – sie
            kommen nicht an die Seite und ihr Token heran; Office nur als Download."""
            from . import dokumente
            try:
                con = db.verbinde(nur_lesen=True)
                try:
                    roh, endung = dokumente.inhalt(con, self._projekt(con, q), int(q.get("id", ["0"])[0] or 0),
                                                   int(q.get("v", ["0"])[0] or 0) or None)
                finally:
                    con.close()
            except (kern.AmwFehler, ValueError) as e:
                return self._senden(404, {"fehler": str(e)})
            _, typ, vorschau = dokumente.FORMATE[endung]
            bereich = _bereich(self.headers.get("Range"), len(roh))      # Video: Vor- und Zurückspulen
            if bereich == "falsch":
                self.send_response(416)
                self.send_header("Content-Range", f"bytes */{len(roh)}")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            if bereich:
                self.send_response(206)
                self.send_header("Content-Range", f"bytes {bereich[0]}-{bereich[1]}/{len(roh)}")
                roh = roh[bereich[0]:bereich[1] + 1]
            else:
                self.send_response(200)
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Type", typ)
            self.send_header("Content-Length", str(len(roh)))
            self.send_header("Cache-Control", "private, max-age=3600")   # Inhalt je Version unveränderlich
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "SAMEORIGIN")
            self.send_header("Referrer-Policy", "no-referrer")
            if vorschau == "mockup":
                self.send_header("Content-Security-Policy", "sandbox allow-scripts; default-src 'none'; script-src 'unsafe-inline';"
                                 " style-src 'unsafe-inline'; img-src data: blob:; font-src data:; media-src data: blob:")
            elif vorschau not in ("pdf", "video") and not (vorschau == "bild" and endung != ".svg"):   # wie api.php (A1675: Safari)
                self.send_header("Content-Security-Policy", "sandbox; default-src 'none'; style-src 'unsafe-inline'; img-src data:")
            name = f"D{q.get('id', ['0'])[0]}{endung}"
            self.send_header("Content-Disposition", f'{"attachment" if vorschau == "download" else "inline"}; filename="{name}"')
            self.end_headers()
            self.wfile.write(roh)

        def _projekt(self, con, q):
            name = q.get("projekt", [""])[0]
            pid = db.projekt_id(con, name) if name else con.execute("SELECT min(id) FROM projekt").fetchone()[0]
            anfragezeit.projekt(pid)
            return pid

        def do_GET(self):
            anfragezeit.start("GET " + self.path.split("?", 1)[0])     # A2035: ab 1 s eine Zeile in dienst.log
            try:
                self._get()
            finally:                                         # A2156: der Strom bleibt offen – keine langsame Anfrage
                strom = self.path.split("?", 1)[0] == "/api/strom"
                anfragezeit.ende(getattr(self, "_code", None), 1e9 if strom else None, eintragen=not strom)   # A2680: der Strom bleibt offen

        def do_POST(self):
            anfragezeit.start("POST " + self.path.split("?", 1)[0])
            try:
                self._post()
            finally:                                         # A2335: der Ordnerdialog wartet auf den Menschen – keine langsame Anfrage
                stand.handlung()                             # A2154: der nächste Abruf jeder Ansicht rechnet neu
                weg = self.path.split("?", 1)[0]             # A2680: der Ordnerdialog steht auch nicht in der Messung
                anfragezeit.ende(getattr(self, "_code", None), eintragen=weg != "/api/ordner/waehlen",
                                 grenze=None if weg != "/api/ordner/waehlen" else 1e9)

        def _get(self):
            if (nein := workbench_zugang.lesen(self, port, netz)):     # Paket 2729: Rechner und Host prüft workbench_zugang
                return self._senden(*nein)
            u = urlparse(self.path)
            q = parse_qs(u.query)
            if u.path in ("/", "/index.html"):
                return self._senden(200, seite_, "text/html; charset=utf-8")
            if u.path == "/api/dokument/datei":
                return self._datei(q)
            if u.path == "/api/strom":                     # A2156: Änderungen geschickt statt alle 15 s gefragt (amw/strom.py)
                from . import strom
                try:
                    con = db.verbinde(nur_lesen=True)
                    try:
                        pid = self._projekt(con, q)
                    finally:
                        con.close()
                except LookupError:
                    return self._senden(404, {"fehler": "unbekannt"})   # Projekt gibt es nicht (mehr)
                except kern.AmwFehler as e:
                    return self._senden(409, {"fehler": str(e)})
                return strom.senden(self, pid)
            if u.path.startswith("/hilfe/"):               # Bilder der Anleitungen (online: web/hilfe/, → amw web bauen)
                name = u.path[len("/hilfe/"):]
                m = re.fullmatch(r"([a-z0-9-]+)\.(de|en)\.json", name)      # Schritt-für-Schritt-Hilfe (doc/hilfe/, → amw/hilfen.py)
                if m:
                    from . import hilfen
                    try:
                        return self._senden(200, hilfen.lesen(m.group(1), m.group(2)))
                    except (LookupError, ValueError):
                        return self._senden(404, {"fehler": "unbekannt"})
                pfad = os.path.join(HILFE, name)
                if not re.fullmatch(r"[a-z0-9-]+\.webp", name) or not os.path.isfile(pfad):
                    return self._senden(404, {"fehler": "unbekannt"})
                with open(pfad, "rb") as f:
                    return self._senden(200, f.read(), "image/webp")
            wege = {"/api/start": lambda c, p: stand.lesen(c, p, "start"),
                    "/api/fragen": lambda c, p: (daten_fragen_erledigt(c, p) if q.get("erledigt", ["0"])[0] == "1"
                                                 else daten_fragen(c, p, q.get("alle", ["0"])[0] == "1")),
                    "/api/aufgaben": lambda c, p: daten_aufgaben(c, p, q),
                    "/api/listen": lambda c, p: daten_listen(c, p),
                    "/api/themen": lambda c, p: daten_themen(c, p),
                    "/api/bestand": lambda c, p: __import__("amw.bestand_lesen", fromlist=["stand"]).stand(c, p),   # A2110
                    "/api/tore": lambda c, p: __import__("amw.tore", fromlist=["stand"]).stand(c, p),   # K7 (A1944)
                    "/api/thema": lambda c, p: daten_thema(c, p, q.get("id", ["0"])[0]),
                    "/api/karte": lambda c, p: __import__("amw.karte", fromlist=["karte"]).karte(c, p, q.get("ref", [""])[0]),   # A2733
                    "/api/nummern": lambda c, p: __import__("amw.karte", fromlist=["nummern"]).nummern(c, p),                  # A2733
                    "/api/aufgabe": lambda c, p: daten_aufgabe(c, p, q.get("id", ["0"])[0] or 0),
                    "/api/wissen": lambda c, p: daten_wissen(c, p, q),
                    "/api/suche": lambda c, p: daten_suche(c, p, q),
                    "/api/betrieb": lambda c, p: {k: v for k, v in stand.lesen(c, p, "betrieb").items() if k != "_stand"},   # A2732
                    "/api/verbrauch/anlass": lambda c, p: daten_anlass(c, p, q),
                    "/api/verbrauch/tokens": lambda c, p: daten_tokens(c, p, q),     # A2240
                    "/api/releases": lambda c, p: daten_releases(c, p),
                    "/api/versionshinweise": lambda c, p: daten_versionshinweise(c, p),
                    "/api/einstellungen": lambda c, p: daten_einstellungen(c, p),
                    "/api/agent": lambda c, p: daten_agent(c, p, q.get("kennung", [""])[0]),
                    "/api/agent/vorschlag": lambda c, p: agent_vorschlag(c, p, q.get("kennung", [""])[0]),
                    "/api/regelwerk": lambda c, p: daten_regelwerk(q.get("sprache", ["de"])[0]),
                    "/api/pruefen": lambda c, p: verbindung_pruefen(q.get("was", [""])[0], c),
                    "/api/gespraech": lambda c, p: daten_gespraech(c, p, q),
                    "/api/push": lambda c, p: daten_push(c),
                    "/api/planung": lambda c, p: stand.lesen(c, p, "planung"),        # A2155
                    "/api/pakete": lambda c, p: daten_pakete(c, p),
                    "/api/paket/mitlesen": lambda c, p: daten_mitlesen(c, p, q),
                    "/api/pause": lambda c, p: daten_pause(c, p),
                    "/api/lauf/ausgabe": lambda c, p: daten_lauf_ausgabe(c, p, q),
                    "/api/zeitplan": lambda c, p: daten_zeitplan(c, p),
                    "/api/ablauf": lambda c, p: __import__("amw.ablauf_api", fromlist=["ansicht"]).ansicht(c, p),   # A2564 (TH180 P1)
                    "/api/leitstand": lambda c, p: stand.lesen(c, p, "leitstand"),
                    "/api/leitstand_system": lambda c, p: stand.lesen(c, p, "leitstand_system"),   # A2235
                    "/api/begleiter": lambda c, p: __import__("amw.onboarding_agent", fromlist=["begleiter"]).begleiter(c, p),   # A2408
                    "/api/testlauf": lambda c, p: _testlauf(c, p),                                   # A2385: Test-% live
                    "/api/gesamtsicht": lambda c, p: daten_gesamtsicht(c, p),
                    "/api/projektweg/arbeitsgaenge": lambda c, p: daten_arbeitsgaenge(c, p, q.get("bogen", ["0"])[0]),   # A2941 (G9)
                    "/api/projektweg": lambda c, p: {k: v for k, v in stand.lesen(c, p, "projektweg").items() if k != "_stand"},   # A2155: ohne
                    # _stand – die Seite vergleicht die ganze Antwort und zeichnet nur bei Änderung neu (A2060, kein Flackern)
                    "/api/agent/ende-stand": lambda c, p: daten_ende_stand(c, p),
                    "/api/kosten": lambda c, p: daten_kosten(c, p),
                    "/api/verlauf": lambda c, p: daten_verlauf(c, p, q),
                    "/api/seit": lambda c, p: daten_seit(c, p, q),
                    "/api/dokumente": lambda c, p: daten_dokumente(c, p, q),
                    "/api/dokument": lambda c, p: daten_dokument(c, p, q),
                    "/api/projekte": lambda c, p: _projekte_aus_dem_stand(c, p),       # A2528
                    "/api/benutzer": lambda c, p: daten_benutzer(c),
                    "/api/nachrichten": lambda c, p: daten_nachrichten(c, p),
                    "/api/teamchat": lambda c, p: daten_teamchat(c, p),
                    "/api/runde": lambda c, p: daten_runde(c, p)}   # Lead-Runde (A1658); online nur lesen, nur System-Admins (A1680)
            weg = wege.get(u.path)
            if not weg:
                return self._senden(404, {"fehler": "unbekannt"})
            try:
                con = db.verbinde(nur_lesen=True)
                try:
                    with einmal.merken(con, schnappschuss=True):          # A2081: je Anfrage dasselbe nur einmal rechnen
                        aus = weg(con, self._projekt(con, q))
                finally:
                    con.close()                       # A1979: erst schließen, dann antworten – der Client darf sofort aufräumen
                return self._senden(200, aus)
            except LookupError:
                return self._senden(404, {"fehler": "unbekannt"})
            except kern.AmwFehler as e:
                return self._senden(409, {"fehler": str(e)})
            except Exception as e:
                import logging
                logging.getLogger("amw.workbench").exception("Abruf %s: %s", u.path, e)   # A2528: der Grund steht im Protokoll
                return self._senden(500, {"fehler": f"{type(e).__name__}: {e}"})

        def _post(self):
            nein, daten = workbench_zugang.schreiben(self, port, token, netz)   # Paket 2729: Rechner, Host/Origin, Schlüssel, Körper
            if nein or daten is None:
                return self._senden(*(nein or (400, {"fehler": "JSON"})))
            u = urlparse(self.path)
            q = parse_qs(u.query)
            try:
                con = db.verbinde()
                try:                                  # A1979: erst die Verbindung schließen, dann antworten – sonst hält der
                    if u.path == "/api/projekt/rest-entfernen":   # A2363: Reste eines gelöschten Projekts online – nur hier am PC
                        from . import projekt_loeschen
                        try:
                            code, aus = 200, projekt_loeschen.rest_entfernen(con, str(daten.get("uid") or ""), kern.ENTWICKLER,
                                                                             daten.get("bestaetigung"))
                        except (OSError, ValueError, KeyError) as e:
                            code, aus = 400, {"fehler": str(e)}
                    elif u.path == "/api/richtlinie/aendern":    # A2877: nur hier am PC, nie über den Abgleich (online nur lesen)
                        code, aus = 200, richtlinie_aendern(con, self._projekt(con, q), daten)
                    elif u.path.startswith("/api/skill/"):       # A2878: nur hier am PC, nie über den Abgleich (online nur lesen)
                        code, aus = 200, skill_api(con, self._projekt(con, q), u.path, daten)
                    elif u.path.startswith("/api/onboarding/"):   # A2340: Onboarding-Agent – nur hier am PC, nie über den Abgleich
                        from . import onboarding_agent
                        code, aus = 200, onboarding_agent.api(con, self._projekt(con, q), u.path, daten)
                    elif u.path.startswith("/api/besprechen/"):   # A2937: Besprechen mit dem Projektassistenten – nur hier am PC
                        from . import besprechen
                        code, aus = 200, besprechen.api(con, self._projekt(con, q), u.path, daten)
                    else:
                        code, aus = 200, aktionen.ausfuehren(con, self._projekt(con, q), u.path, daten)   # Thread die Datei noch,
                except aktionen.Ungueltig as e:       # wenn der Client schon weitermacht (Tests: WinError 32 beim Aufräumen)
                    code, aus = 400, {"fehler": str(e)}
                except LookupError:
                    code, aus = 404, {"fehler": "unbekannt"}
                finally:
                    con.close()
                return self._senden(code, aus)
            except kern.AmwFehler as e:
                return self._senden(409, {"fehler": str(e)})
            except Exception as e:
                return self._senden(500, {"fehler": f"{type(e).__name__}: {e}"})

    return Handler


def starten(port=STANDARD_PORT, im_hintergrund=True, netz="einstellung"):
    """Heimnetz an (A1643): lauscht auf allen Adressen, jede Anfrage prüft workbench_zugang; sonst nur 127.0.0.1."""
    stand.vorrechnen_starten()                       # A2732: projekte, start, projektweg, betrieb rechnet der Hintergrund-Takt
    return workbench_zugang.starten(baue_handler, port, im_hintergrund, netz)


def main(argv=None):
    p = argparse.ArgumentParser(prog="amw-workbench")
    p.add_argument("--port", type=int, default=STANDARD_PORT)
    a = p.parse_args(argv)
    srv = starten(a.port, im_hintergrund=False)
    print(f"Workbench: http://127.0.0.1:{a.port}/  ({db.db_pfad()})", flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    sys.exit(main())
