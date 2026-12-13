"""Gemeinsames der Planer (Grob-Planer grobplan.py, Feinplaner feinplanung.py, Prüfer zum Abschluss abschluss.py): das Paket-Schema
und seine Prüfung (pruefen, reihenfolge, Kreise, Dateikonflikte), die p-Vorgabe, die gemeinsame Tagesgrenze der Planer und der
Einstieg amw-planer.py (--grob, --fein, --abschluss). Den Planer je Thema (K4/A1940) samt Delta-Weg gibt es seit A2950 nicht mehr:
eine freigegebene Fassung zieht ihre Folgen über die Meilensteine (themen.nach_freigabe → Feinplaner), ein Thema ohne Meilenstein
geht als Vorschlag an den Lead (KR28: der alte Weg ist entfernt).

Schema des Planer-Ergebnisses (JSON):
  {"nichts_zu_bauen": false,
   "meilensteine": [{"schluessel": "M1", "titel": "…", "endet_mit": "vorfuehrung|bericht"}  |  {"schluessel": "M1", "bestehend": 3}],   (Projektnummer, M3)
   "pakete": [{"schluessel": "P1", "meilenstein": "M1", "titel": "…", "auftrag": "…", "groesse": "S|M|L|XL",
               "art": "text|mechanisch|fehlersuche|oberflaeche|sicherheit|konzept", "ausfuehrung": "agent|p",
               "modell": "haiku|sonnet|opus", "effort": "low|medium|high", "fertig_quelle": "commit|release|thema|dokument|frist|ja",
               "nach": ["P0", "A1234"], "abnahme_befehl": "python -m unittest tests.test_x" | null,
               "bereiche": "amw/x.py, tests/test_x.py" | null, "pakettyp": "normal|test-schreiben|test-ergaenzen" | null,
               "interaktiv_grund": "…" | null, "lead_liest": true | false,
               "nie_gleichzeitig": ["P2", "A1234"] | [], "gleiche_ressource": "Testdatenbank" | null}]}
  oder {"nichts_zu_bauen": true, "grund": "…"}

  p ist die Vorgabe (A2004, TH161/TH164/TH166, A2262): jedes Paket, das keine Oberfläche ist und einen Abnahme-Befehl hat – gleich
  welcher Größe und Art, auch fehlersuche und sicherheit –, läuft mit "ausfuehrung": "p", mit "abnahme_befehl" (vor dem Bau rot: ein neuer Test im Paket, "pakettyp": "test-schreiben", oder ein
  vorgezogenes Test-Paket als Vorgänger) und engen "bereiche" (Dateien/Ordner, die es ändern darf). "modell"/"effort" weglassen
  heißt: nach der Empfehlung des Projekts. "ausfuehrung": "agent" für so ein Paket nur mit "interaktiv_grund" (Oberfläche,
  Bildschirm- oder Fenster-Lauf, Konzepttext, Vorführung, gesperrter Bereich) – sonst meldet die AMW beim Ja „Achtung“. "lead_liest": true bei Urteils-Arbeit (Konzepttexte,
  Architektur): dieses Paket nimmt die AMW nie selbst ab, der Lead liest es (A2054, TH167 F4). "nach" nur, wenn ein Paket das
  Ergebnis des anderen braucht – sonst laufen sie parallel (TH161). Pakete, die gleichzeitig laufen können (ohne "nach" dazwischen,
  auch mittelbar, und ohne "nie_gleichzeitig"), ändern nie dieselben Dateien: trennt die Bereiche oder setzt "nie_gleichzeitig" –
  gemeinsame Dateien sind kein Grund für "nach" (A2133, A2262).
  Ein p-Paket mit Testdatei in "bereiche" setzt die AMW selbst auf test-schreiben, wenn kein Testtyp angegeben ist (A2139).
  "nie_gleichzeitig": Pakete, die nie zur selben Zeit arbeiten dürfen, obwohl sie andere Dateien ändern (z. B. dieselbe
  Testumgebung); "gleiche_ressource": Pakete mit demselben Namen laufen nacheinander (A2153, TH165). Das zweite wartet, bis das
  erste nicht mehr arbeitet – reihenfolge gibt es nicht vor, dafür ist "nach" da.
"""
import difflib
import json
import os
import re
import sys

from . import db, kern

FERTIG_QUELLEN = ("commit", "release", "thema", "dokument", "frist", "ja")     # K2 (TH155 2/3/6)
AUSFUEHRUNG = ("agent", "p")
MODELLE = ("haiku", "sonnet", "opus")
EFFORTS = ("low", "medium", "high")
MAX_PAKETE, MAX_MEILENSTEINE = 30, 5
LAENGE = {"titel": 120, "auftrag": 4000, "grund": 1000, "abnahme_befehl": 300, "bereiche": 400, "interaktiv_grund": 300,
          "gleiche_ressource": 60}
PAKETTYPEN = ("normal", "test-schreiben", "test-ergaenzen")


def p_vorgabe(p):
    """A2004 (TH164/TH166, TL #31229), A2262 (TH161): soll dieses Paket als p laufen? Keine Oberfläche und – S, M bei Art mechanisch,
    oder ein Abnahme-Befehl oder Bereiche, gleich welcher Größe und Art (auch fehlersuche und sicherheit)."""
    if p.get("art") == "oberflaeche":
        return False
    if p.get("abnahme_befehl") or p.get("bereiche"):
        return True
    return p.get("groesse") == "S" or (p.get("groesse") == "M" and p.get("art") == "mechanisch")


def achtung(entwurf):
    """A2004: Pakete, die nach der Vorgabe p wären, aber interaktiv ohne Grund geplant sind – Texte für „Achtung“ beim Ja."""
    if not entwurf or entwurf.get("nichts_zu_bauen"):
        return []
    return [f"{p['schluessel']} „{p['titel']}“ ({p['groesse']} · {p['art']}) läuft interaktiv ohne Grund – p wäre die Vorgabe"
            for p in entwurf.get("pakete") or [] if p_vorgabe(p) and p.get("ausfuehrung") != "p" and not p.get("interaktiv_grund")]


def p_modell(con, pid, p):
    """A2004: Modell/Effort eines p-Pakets – aus dem Plan, sonst nach der Empfehlung des Projekts (Gruppe × Größe)."""
    from . import empfehlung
    modell, effort = p.get("modell"), p.get("effort")
    if (modell and effort) or not p.get("art") or not p.get("groesse"):
        return modell, effort
    try:
        m, _, s = empfehlung.tabelle(con, pid)[empfehlung.GRUPPE[p["art"]]][p["groesse"]].partition("/")
    except (KeyError, ValueError):
        return modell, effort
    return modell or m, effort or ({"xhigh": "high", "max": "high"}.get(s, s) if s in EFFORTS + ("xhigh", "max") else None)
ENDET_MIT = {"vorfuehrung": "Vorführung", "bericht": "Bericht"}   # TH164: ein Meilenstein endet mit Vorführung oder Bericht
AEHNLICH = 0.85                                                     # A1976: Titel-Ähnlichkeit, ab der ein Paket „schon gebaut“ ist


class PlanFehler(kern.AmwFehler):
    """Der Entwurf passt nicht zum Schema – .fehler ist die Liste der Funde (alle auf einmal, nicht nur der erste)."""
    def __init__(self, fehler):
        self.fehler = list(fehler)
        super().__init__("Entwurf passt nicht zum Schema: " + "; ".join(self.fehler[:8]) + (" …" if len(self.fehler) > 8 else ""))


def _text(x, feld, wo, f, pflicht=True):
    v = " ".join(str(x).split()) if feld in ("titel",) and isinstance(x, str) else (x.strip() if isinstance(x, str) else x)
    if v is None or v == "":
        if pflicht:
            f.append(f"{wo}: {feld} fehlt")
        return None
    if not isinstance(v, str):
        f.append(f"{wo}: {feld} ist kein Text")
        return None
    if len(v) > LAENGE[feld]:
        f.append(f"{wo}: {feld} länger als {LAENGE[feld]} Zeichen")
    return v


def _wahl(x, erlaubt, feld, wo, f, klein=True):
    v = str(x).strip() if x is not None else ""
    v = v.lower() if klein else v.upper()
    if v not in erlaubt:
        f.append(f"{wo}: {feld} „{x}“ – erlaubt: {' | '.join(erlaubt)}")
        return None
    return v


def _woerter(text):
    """Bedeutungstragende Wörter eines Titels (klein, ohne Satzzeichen, ab 4 Zeichen) – für den Vergleich mit dem Bestand."""
    return {w for w in re.findall(r"\w+", (text or "").lower()) if len(w) >= 4}


def aehnlich(a, b):
    """A1976: Sind zwei Paket-Titel so ähnlich, dass es dasselbe Paket ist? Fast gleiche Zeichenfolge, oder (ab zwei Wörtern)
    drei Viertel der Wörter des kürzeren Titels stecken im längeren."""
    x, y = " ".join((a or "").lower().split()), " ".join((b or "").lower().split())
    if not x or not y:
        return False
    if difflib.SequenceMatcher(None, x, y).ratio() >= AEHNLICH:
        return True
    wa, wb = _woerter(x), _woerter(y)
    kurz = min(len(wa), len(wb))
    return kurz >= 2 and len(wa & wb) / kurz >= 0.75


def gebaut_zum_thema(con, pid, tid):
    """Fertige Pakete, die auf das Thema verweisen: [(id, titel)]."""
    from . import themen
    return [(a["id"], a["titel"]) for a in themen.aufgaben_zu(con, pid, tid, alle=True) if a["status"] == "fertig"]


def typ_mit_tests(bereiche, typ):
    """A2139: der Pakettyp eines p-Pakets – Testdateien in den Bereichen sind nur mit einem Testtyp frei, also ist es test-schreiben.
    Eine Regel für Planer, Feinplaner und Prüfer."""
    from . import abnahme
    if typ in abnahme.TESTTYPEN or len(abnahme.startregel(bereiche, abnahme.TEST_SCHREIBEN)) == len(abnahme.startregel(bereiche, typ)):
        return typ
    return abnahme.TEST_SCHREIBEN


GESPERRT_GRUND = "gesperrter Bereich"


def gesperrt_grund(gesperrt):
    """A2591 (Befund TL, dreimal am 06.12.): Schneidet der Planer ein p-Paket mit gesperrten Pfaden, lehnte die Schema-Prüfung den
    ganzen Entwurf (bzw. die Nacharbeit) ab, auch die Nachbesserung scheiterte. Jetzt stellt die AMW das Paket selbst auf agent um –
    der Grund nennt die Pfade und steht als „Interaktiv, Grund: …“ im Entwurf."""
    pfade = [b for b, _ in gesperrt]
    return (f"{GESPERRT_GRUND}: {', '.join(pfade[:3])}" + (f" (+{len(pfade) - 3})" if len(pfade) > 3 else "")
            + " – von der AMW auf agent umgestellt")[:LAENGE["interaktiv_grund"]]


def pruefen(daten, con=None, pid=None, tid=None):
    """Prüft ein Planer-Ergebnis (dict oder JSON-Text) gegen das Schema und gibt es vereinheitlicht zurück. Mit con/pid auch:
    „bestehend“ ist ein OFFENER Meilenstein des Projekts, Aufgaben (Verweise „A1234“) gibt es im Projekt; mit tid (A1976) auch:
    kein Paket wiederholt ein fertiges Paket desselben Themas („schon gebaut: A…“). Fehler: PlanFehler mit allen Funden."""
    from . import empfehlung
    if isinstance(daten, str):
        try:
            daten = json.loads(daten)
        except ValueError as e:
            raise PlanFehler([f"kein JSON: {e}"]) from None
    if not isinstance(daten, dict):
        raise PlanFehler(["oben muss ein Objekt stehen"])
    f = []
    unbekannt = set(daten) - {"nichts_zu_bauen", "grund", "meilensteine", "pakete"}
    if unbekannt:
        f.append("unbekannte Felder: " + ", ".join(sorted(unbekannt)))
    if daten.get("nichts_zu_bauen") is True:
        grund = daten.get("grund")
        if isinstance(grund, str) and len(grund.strip()) > LAENGE["grund"]:      # A2118 (TH167, L3368): zu lang ist kein Scheitern
            grund = grund.strip()[:LAENGE["grund"] - 1].rstrip() + "…"
        grund = _text(grund, "grund", "nichts zu bauen", f)
        if daten.get("meilensteine") or daten.get("pakete"):
            f.append("nichts zu bauen, aber Meilensteine oder Pakete angegeben")
        if f:
            raise PlanFehler(f)
        return {"nichts_zu_bauen": True, "grund": grund}
    ms, ps = daten.get("meilensteine"), daten.get("pakete")
    if not isinstance(ms, list) or not ms:
        f.append("meilensteine: mindestens einer")
    if not isinstance(ps, list) or not ps:
        f.append("pakete: mindestens eins")
    ms = ms if isinstance(ms, list) else []
    ps = ps if isinstance(ps, list) else []
    if len(ms) > MAX_MEILENSTEINE:
        f.append(f"höchstens {MAX_MEILENSTEINE} Meilensteine je Thema")
    if len(ps) > MAX_PAKETE:
        f.append(f"höchstens {MAX_PAKETE} Pakete je Thema")
    aus_m, aus_p, schluessel = [], [], set()
    for i, m in enumerate(ms, 1):
        wo = f"Meilenstein {i}"
        if not isinstance(m, dict):
            f.append(f"{wo}: kein Objekt")
            continue
        s = str(m.get("schluessel") or "").strip()
        if not s:
            f.append(f"{wo}: schluessel fehlt")
        elif s in schluessel:
            f.append(f"{wo}: Schlüssel {s} doppelt")
        schluessel.add(s)
        wo = f"Meilenstein {s or i}"
        if m.get("bestehend") is not None:
            try:
                nr = int(str(m["bestehend"]).lstrip("Mm"))
            except ValueError:
                f.append(f"{wo}: bestehend ist keine Meilenstein-Nummer")
                continue
            b = con.execute("SELECT status FROM bogen WHERE projekt_id = ? AND nr = ?", (pid, nr)).fetchone() if con is not None else None
            if con is not None and not b:
                f.append(f"{wo}: Meilenstein {nr} gibt es im Projekt nicht")
            elif b and b["status"] not in ("geplant", "aktiv"):     # A1976: nur offene Meilensteine dieses Projekts
                f.append(f"{wo}: Meilenstein {nr} ist {b['status']} – „bestehend“ nur ein offener Meilenstein (geplant oder aktiv)")
            aus_m.append({"schluessel": s, "bestehend": nr})
            continue
        if m.get("ziel") or m.get("abnahme"):           # TH164: Ziel und Abnahme als Verweis (aufs Thema), nicht als Freitext
            f.append(f"{wo}: ziel/abnahme nicht als Text – ein Meilenstein verweist auf seine Themen und endet_mit")
        aus_m.append({"schluessel": s, "titel": _text(m.get("titel"), "titel", wo, f),
                      "endet_mit": _wahl(m.get("endet_mit"), tuple(ENDET_MIT), "endet_mit", wo, f)})
    m_namen = {m["schluessel"] for m in aus_m}
    p_namen = [str(p.get("schluessel") or "").strip() for p in ps if isinstance(p, dict)]
    for i, p in enumerate(ps, 1):
        wo = f"Paket {i}"
        if not isinstance(p, dict):
            f.append(f"{wo}: kein Objekt")
            continue
        s = str(p.get("schluessel") or "").strip()
        if not s:
            f.append(f"{wo}: schluessel fehlt")
        elif s in schluessel:
            f.append(f"{wo}: Schlüssel {s} doppelt")
        schluessel.add(s)
        wo = f"Paket {s or i}"
        m = str(p.get("meilenstein") or "").strip()
        if m not in m_namen:
            f.append(f"{wo}: Meilenstein „{m}“ steht nicht in meilensteine")
        nach = []
        for v in p.get("nach") or []:
            v = str(v).strip()
            if v in p_namen:
                nach.append(v)
            elif v[:1] in "Aa" and v[1:].isdigit():
                if con is not None and not con.execute("SELECT 1 FROM aufgabe WHERE projekt_id = ? AND id = ?", (pid, int(v[1:]))).fetchone():
                    f.append(f"{wo}: nach {v} – die Aufgabe gibt es im Projekt nicht")
                nach.append("A" + v[1:])
            else:
                f.append(f"{wo}: nach „{v}“ ist weder ein Paket dieses Entwurfs noch eine Aufgabe (A1234)")
        if s and s in nach:
            f.append(f"{wo}: hängt von sich selbst ab")
        nie, roh = [], p.get("nie_gleichzeitig") or []
        for v in (roh.split(",") if isinstance(roh, str) else roh if isinstance(roh, list) else [roh]):   # A2153 (TH165)
            v = str(v).strip()
            if not v:
                continue
            if v == s:
                f.append(f"{wo}: nie_gleichzeitig mit sich selbst")
            elif v in p_namen:
                nie.append(v)
            elif v[:1] in "Aa" and v[1:].isdigit():
                if con is not None and not con.execute("SELECT 1 FROM aufgabe WHERE projekt_id = ? AND id = ?", (pid, int(v[1:]))).fetchone():
                    f.append(f"{wo}: nie_gleichzeitig {v} – die Aufgabe gibt es im Projekt nicht")
                nie.append("A" + v[1:])
            else:
                f.append(f"{wo}: nie_gleichzeitig „{v}“ ist weder ein Paket dieses Entwurfs noch eine Aufgabe (A1234)")
        groesse = _wahl(p.get("groesse"), empfehlung.GROESSEN, "groesse", wo, f, klein=False)
        aus_p.append({"schluessel": s, "meilenstein": m, "titel": _text(p.get("titel"), "titel", wo, f),
                      "auftrag": _text(p.get("auftrag"), "auftrag", wo, f), "groesse": groesse,
                      "art": _wahl(p.get("art"), empfehlung.ARTEN, "art", wo, f),
                      "ausfuehrung": _wahl(p.get("ausfuehrung") or "agent", AUSFUEHRUNG, "ausfuehrung", wo, f),
                      "modell": _wahl(p.get("modell"), MODELLE, "modell", wo, f) if p.get("modell") else None,
                      "effort": _wahl(p.get("effort"), EFFORTS, "effort", wo, f) if p.get("effort") else None,
                      "fertig_quelle": _wahl(p.get("fertig_quelle"), FERTIG_QUELLEN, "fertig_quelle", wo, f),
                      "nach": nach, "abnahme_befehl": _text(p.get("abnahme_befehl"), "abnahme_befehl", wo, f, pflicht=False),
                      "bereiche": _text(p.get("bereiche"), "bereiche", wo, f, pflicht=False),          # A2004
                      "pakettyp": _wahl(p.get("pakettyp"), PAKETTYPEN, "pakettyp", wo, f) if p.get("pakettyp") else None,
                      "interaktiv_grund": _text(p.get("interaktiv_grund"), "interaktiv_grund", wo, f, pflicht=False),
                      "lead_liest": p.get("lead_liest") is True,                                      # A2054
                      "nie_gleichzeitig": nie,                                                        # A2153
                      "gleiche_ressource": _text(p.get("gleiche_ressource"), "gleiche_ressource", wo, f, pflicht=False)})
        if aus_p[-1]["ausfuehrung"] == "p" and aus_p[-1]["bereiche"]:
            from . import abnahme
            bereiche = [x.strip() for x in aus_p[-1]["bereiche"].replace(";", ",").split(",") if x.strip()]
            typ = typ_mit_tests(bereiche, aus_p[-1]["pakettyp"])
            gesperrt = abnahme.startregel(bereiche, typ)
            if gesperrt:                                 # A2591: Automatismus statt Ablehnung – die AMW stellt selbst auf agent um
                aus_p[-1].update(ausfuehrung="agent", interaktiv_grund=gesperrt_grund(gesperrt))
            else:
                aus_p[-1]["pakettyp"] = typ
        if aus_p[-1]["ausfuehrung"] == "p" and aus_p[-1]["art"] == "oberflaeche":   # A1976 (TH156): zuerst eine Kleinprobe
            f.append(f"{wo}: ein Oberflächen-Paket nie als p – ausfuehrung agent, mit Kleinprobe zuerst (TH156)")
        if aus_p[-1]["ausfuehrung"] == "p" and not aus_p[-1]["abnahme_befehl"]:
            f.append(f"{wo}: ein p-Paket braucht einen Abnahme-Befehl (die AMW nimmt es selbst ab)")
        if aus_p[-1]["ausfuehrung"] == "p" and not aus_p[-1]["bereiche"]:          # A2004: sonst startet der Wächter es nie
            f.append(f"{wo}: ein p-Paket braucht enge Bereiche (bereiche: Dateien/Ordner, die es ändern darf)")
        if aus_p[-1]["abnahme_befehl"]:                  # P462 (2): wie beim Start des Arbeiters – ein Befehl, keine Verkettung
            from . import arbeiter
            try:
                arbeiter.freigabe(aus_p[-1]["abnahme_befehl"])
            except arbeiter.ArbeiterFehler as x:
                f.append(f"{wo}: {x}")
    if con is not None and tid is not None:              # A1976: Fertiges nie neu vorschlagen
        gebaut = gebaut_zum_thema(con, pid, tid)
        for p in aus_p:
            treffer = [f"A{i} „{t}“" for i, t in gebaut if aehnlich(p["titel"], t)]
            if treffer:
                f.append(f"Paket {p['schluessel']}: schon gebaut: " + ", ".join(treffer[:3]))
    kreis = _kreis({p["schluessel"]: [v for v in p["nach"] if v in p_namen] for p in aus_p})
    if kreis:
        f.append("Abhängigkeiten im Kreis: " + " → ".join(kreis))
    f += _dateikonflikte(aus_p)
    leer = sorted(m_namen - {p["meilenstein"] for p in aus_p} - {m["schluessel"] for m in aus_m if m.get("bestehend")})
    if leer:
        f.append("neue Meilensteine ohne Pakete: " + ", ".join(leer))
    if f:
        raise PlanFehler(f)
    aus = {"nichts_zu_bauen": False, "meilensteine": aus_m, "pakete": aus_p}
    return aus


def _dateikonflikte(pakete):
    """A2133: Pakete ohne Abhängigkeit zueinander (auch mittelbar), deren Bereiche sich überschneiden – je Paar ein Fund mit beiden
    Schlüsseln und der Datei; was sich überschneidet, entscheidet der Wächter (waechter._ueberschneiden)."""
    from . import waechter
    nach = {p["schluessel"]: set(p["nach"]) for p in pakete}

    def davor(k):                                        # alles, was vor k fertig sein muss
        alle, offen = set(), list(nach.get(k, ()))
        while offen:
            v = offen.pop()
            if v not in alle:
                alle.add(v)
                offen += nach.get(v, ())
        return alle
    vor = {k: davor(k) for k in nach}
    nie = {p["schluessel"]: set(p.get("nie_gleichzeitig") or ()) for p in pakete}    # A2262 (TH161): nie_gleichzeitig statt Kette
    mit = [(p["schluessel"], waechter.bereiche(p["bereiche"])) for p in pakete if p["schluessel"] and p["bereiche"]]
    aus = []
    for i, (a, ba) in enumerate(mit):
        for b, bb in mit[i + 1:]:
            if a == b or a in vor[b] or b in vor[a] or b in nie.get(a, ()) or a in nie.get(b, ()):
                continue
            dateien = list(dict.fromkeys(max(x, y, key=len) for x in ba for y in bb if waechter._ueberschneiden([x], [y])))
            if dateien:
                aus.append(f"Pakete {a} und {b} können gleichzeitig laufen und ändern beide {', '.join(dateien[:3])}"
                           " – nie_gleichzeitig setzen oder die Bereiche trennen (nach nur, wenn eins das Ergebnis des anderen braucht)")
    return aus


def _kreis(nach):
    """Ein Kreis in den Abhängigkeiten als Liste von Schlüsseln (erster = letzter) – oder None."""
    farbe = {}

    def tief(k, weg):
        farbe[k] = 1
        for v in nach.get(k, []):
            if farbe.get(v) == 1:
                return weg[weg.index(v):] + [v]
            if not farbe.get(v):
                r = tief(v, weg + [v])
                if r:
                    return r
        farbe[k] = 2
        return None

    for k in nach:
        if not farbe.get(k):
            r = tief(k, [k])
            if r:
                return r
    return None


def reihenfolge(entwurf):
    """Pakete so sortiert, dass jedes nach seinen Vorgängern im Entwurf kommt (stabil: sonst wie geliefert)."""
    rest, fertig, aus = list(entwurf["pakete"]), set(), []
    while rest:
        for p in rest:
            if all(v in fertig or v.startswith("A") for v in p["nach"]):
                aus.append(p)
                fertig.add(p["schluessel"])
                rest.remove(p)
                break
        else:                                            # kann nach pruefen() nicht vorkommen (kein Kreis)
            raise PlanFehler(["Abhängigkeiten im Kreis"])
    return aus


# --- Ereignisse -----------------------------------------------------------------------------------------------------------


def zusammenfassung(entwurf):
    if entwurf["nichts_zu_bauen"]:
        return f"Nichts zu bauen: {entwurf['grund']}"
    zeilen = []
    for m in entwurf["meilensteine"]:
        zeilen.append(f"{m['schluessel']} " + (f"(bestehender Meilenstein {m['bestehend']})" if m.get("bestehend")
                                                else f"{m['titel']} · endet mit {ENDET_MIT[m['endet_mit']]}"))
        for p in reihenfolge(entwurf):
            if p["meilenstein"] == m["schluessel"]:
                zeilen.append(f"  {p['schluessel']} {p['titel']} · {p['groesse']} · {p['art']} · {p['ausfuehrung']}"
                              + (f" {p['modell']}" if p["modell"] else "") + f" · fertig: {p['fertig_quelle']}"
                              + (f" · nach {', '.join(p['nach'])}" if p["nach"] else ""))
                zeilen.append(f"    Auftrag: {' '.join((p['auftrag'] or '').split())[:600]}")   # P462 (2): was angelegt wird
                if p["abnahme_befehl"]:
                    zeilen.append(f"    Abnahme-Befehl: {p['abnahme_befehl']}")
                if p.get("bereiche"):
                    zeilen.append(f"    Bereiche: {p['bereiche']}" + (f" · {p['pakettyp']}" if p.get("pakettyp") else ""))
                if p.get("interaktiv_grund"):                                                       # A2004
                    zeilen.append(f"    Interaktiv, Grund: {p['interaktiv_grund']}")
    hinweise = achtung(entwurf)
    if hinweise:
        zeilen += ["", "Achtung (p ist die Vorgabe):"] + [f"  {h}" for h in hinweise]
    return "\n".join(zeilen)


# --- Ja des Leads: anlegen -----------------------------------------------------------------------------------------------


def nie_gleichzeitig_setzen(con, pid, von, entwurf, angelegt):
    """A2153 (TH165): „nie_gleichzeitig“ des Entwurfs an die angelegten Pakete – Schlüssel P… werden zu deren Nummern, A… bleibt;
    ein Schlüssel, der nicht angelegt wurde, fällt weg."""
    from . import arbeitspaket
    for p in entwurf.get("pakete") or []:
        if not p.get("nie_gleichzeitig") or p["schluessel"] not in angelegt:
            continue
        nrn = [int(angelegt[v][1:]) if v in angelegt else int(v[1:]) for v in p["nie_gleichzeitig"]
               if v in angelegt or (v[:1] == "A" and v[1:].isdigit())]
        if nrn:
            arbeitspaket.setzen(con, pid, von, int(angelegt[p["schluessel"]][1:]), nie_gleichzeitig=nrn)


def fertig_aus_plan(wert, tid):
    """A1996 (K2): Fertig-Quelle des Plans → Fertig-Quelle des Pakets (fertigquelle.quelle_lesen-Form).
    commit/release → commit (die Kette schließt beim Release); thema → das Thema des Plans; ja/dokument → ja (Urteil – eine
    Quelle „dokument“ gibt es nicht); frist → ja, bis Tage und Version gesetzt sind (stehen nicht im Plan)."""
    if wert in ("commit", "release"):
        return {"art": "commit", "aus_plan": wert}
    if wert == "thema":
        return {"art": "thema", "thema": int(tid), "aus_plan": wert}
    return {"art": "ja", "aus_plan": wert}


# --- der Planer-Lauf (frischer claude -p, nur Lesen) – #30117 ----------------------------------------------------------------
# Auslöser: Freigabe eines Themas (auch die eigene Bearbeitung des Menschen, F5358 A) und `amw thema planen TH<n>` (Lead/Co).
# Projekt-Einstellung themen_planer = sonnet (Vorgabe) | aus. Er läuft wie der Gegenleser als angemeldeter Lauf der
# Lauf-Schlange (leicht) in einem losgelösten Prozess, liest Thema, Beschlüsse, Meilensteine und Pakete als Dateien und
TAGESGRENZE_USD = 5.0                            # Vorgabe der Projekt-Einstellung planer_tagesgrenze_usd (0 = keine Grenze)
REGELN_TH161 = (                    # A2262: steht im Auftrag aller drei Planer (je Thema, Grobplan, Feinplan)
    "Regeln für Ausführung und Reihenfolge (TH161, Maß nach TH164 Fassung 8):\n"
    "1. Logik mit Abnahme-Befehl ist p – unabhängig von Größe und Art. Auch fehlersuche und sicherheit sind kein Grund für agent.\n"
    "2. agent nur mit interaktiv_grund, und nur aus einem dieser Gründe: Oberfläche, Bildschirm- oder Fenster-Lauf, Konzepttext, "
    "Vorführung, gesperrter Bereich.\n"
    "3. nach nur, wenn ein Paket das Ergebnis eines anderen braucht – sonst laufen die Pakete parallel. Gemeinsame Dateien sind "
    "kein Grund für eine Kette: solche Pakete bekommen nie_gleichzeitig, nicht nach.\n"
    "4. Ziel: mindestens 50 % der geplanten Agentenzeit eines Meilensteins laufen als p (headless) – gemessen an der Zeit, nicht an "
    "der Zahl der Pakete; kleines Zerteilen schönt nichts.\n"
    "5. Kleinprobe und Vorführung sind Haltepunkte im Bau-Paket, keine eigenen Pakete (kein Paket, dessen Titel mit Kleinprobe oder "
    "Vorführung beginnt). Eine Kette aus nach mit mehr als 3 Gliedern braucht zwischen aufeinanderfolgenden Gliedern eine gemeinsame "
    "Datei in bereiche. Die AMW prüft 2, 3 und 5 vor der Freigabe; ein Plan, der durchfällt, kommt einmal zu dir zurück.")


GRENZE_HEUTE = "planer_grenze_heute"            # A2530: {"tag", "usd"} – der Mensch hat die Grenze für diesen Tag erhöht (Frage in Für dich)


def tagesgrenze(con, pid, tag=None):
    """A1970: Dollar je Projekt und Tag für alle Planer-Läufe zusammen – None = keine Grenze (Einstellung 0). A2530: hat der Mensch
    die Grenze für diesen Tag erhöht (menschfrage), gilt das, nur an diesem Tag."""
    r = con.execute("SELECT einstellungen FROM projekt WHERE id = ?", (pid,)).fetchone()
    v = (json.loads(r[0] or "{}") if r else {}).get("planer_tagesgrenze_usd")
    v = TAGESGRENZE_USD if v is None else float(v)
    if v <= 0:
        return None
    tag = tag or _tag()
    for (t,) in con.execute("SELECT text FROM plan_ereignis WHERE projekt_id = ? AND art = ? ORDER BY id DESC", (pid, GRENZE_HEUTE)):
        try:
            d = json.loads(t or "{}")
        except ValueError:
            continue
        if d.get("tag") == tag:
            return max(v, float(d.get("usd") or 0))
    return v


def stand(con, pid):
    """A2532 (Marcel 15:15): die Tagesgrenze der Planer für Leitstand/Team – {"heute_usd", "grenze", "erreicht", "frage" (offene
    Für-dich-Frage dazu oder None)}; None, wenn heute kein Planer lief und keine Grenze erreicht ist."""
    from . import menschfrage
    usd, grenze = heute_usd(con, pid), tagesgrenze(con, pid)
    erreicht = grenze is not None and usd >= grenze
    if not usd and not erreicht:
        return None
    return {"heute_usd": usd, "grenze": grenze, "erreicht": erreicht,
            "frage": menschfrage.offene_frage(con, pid, menschfrage.PLANER_GRENZE, tag=_tag()) if erreicht else None}


def wartende(con, pid):
    """F5660 (B3017): was an der Tagesgrenze wartet – Grob-Planer, vorgemerkte Feinpläne (auch Nacharbeit) und Abschlussprüfungen,
    je ein kurzer Name ("Grobplan", "Feinplan M3", "Abschluss M4")."""
    from . import abschluss, abschlusslage, feinplanung, grobplan
    aus = ["Grobplan"] if grobplan.grenze_offen(con, pid) else []
    gesehen = set()
    for w in reversed(feinplanung._ereignisse(con, pid, feinplanung.GRENZE)):
        ids = tuple(w.get("boegen") or [])
        if ids and ids not in gesehen and feinplanung._grenze_offen(con, pid, list(ids)):
            gesehen.add(ids)
            nr = [r[0] for r in con.execute("SELECT nr FROM bogen WHERE id IN (%s) ORDER BY nr" % ",".join("?" * len(ids)), ids)]
            aus.append("Feinplan " + ", ".join(f"M{n}" for n in nr))
    for b in con.execute("SELECT * FROM bogen WHERE projekt_id = ? AND status IN ('geplant', 'aktiv') ORDER BY nr, id", (pid,)).fetchall():
        if abschluss.an_der_grenze(abschluss.ergebnis(con, pid, b["id"], abschlusslage.stand(con, b))):
            aus.append(f"Abschluss M{b['nr']}")
    return aus


def weiter_heute(con, pid):
    """A2530/F5660: der Mensch hat die Grenze für heute erhöht – was an der Grenze wartete, jetzt neu anstoßen: den Grob-Planer,
    die vorgemerkten Feinpläne mit denselben Werten (feinplanung.nachholen) und die Abschlussprüfungen (abschluss.nachholen).
    Rückgabe: Texte."""
    from . import abschluss, feinplanung, grobplan
    aus = []
    if grobplan.grenze_offen(con, pid):
        try:
            aus.append(grobplan.anstossen(con, pid))
        except kern.AmwFehler as e:                       # inzwischen angenommen o. Ä. – nichts mehr nachzuholen
            aus.append(str(e))
    return aus + feinplanung.nachholen(con, pid) + abschluss.nachholen(con, pid)


def _tag(zeit_utc=None):
    """Der Kalendertag in der Ortszeit des PCs (so meint der Mensch „heute“) – für zeit_utc oder jetzt."""
    import datetime
    if zeit_utc is None:
        return datetime.datetime.now().astimezone().date().isoformat()
    t = db.utc_lesen(zeit_utc)
    return t.astimezone().date().isoformat()


def heute_usd(con, pid, tag=None):
    """Kosten aller Planer-Läufe des Projekts an diesem Tag (aus den Entwürfen, auch fehlerhaften): die Grob-Planer über das ganze
    Konzept (grobplan_entwurf, A2030), die Feinplaner je Meilenstein (feinplan_entwurf, A2031) und die Prüfer zum Abschluss
    (abschluss_ergebnis, A2029) – eine gemeinsame Tagesgrenze. Den Planer je Thema gibt es seit A2950 nicht mehr."""
    tag = tag or _tag()
    summe = 0.0
    for r in con.execute("SELECT zeit_utc, text FROM plan_ereignis WHERE projekt_id = ? AND art IN ('grobplan_entwurf', 'feinplan_entwurf',"
                         " 'abschluss_ergebnis')", (pid,)):
        if _tag(r["zeit_utc"]) != tag:
            continue
        try:
            usd = json.loads(r["text"] or "{}").get("usd")
        except ValueError:
            continue
        if isinstance(usd, (int, float)):
            summe += usd
    return round(summe, 2)


def json_aus_text(text):
    """Das JSON-Objekt aus der Antwort (auch in einem Code-Block oder mit einem Satz drumherum) – oder der Text selbst."""
    s = (text or "").strip()
    a, b = s.find("{"), s.rfind("}")
    return s[a:b + 1] if 0 <= a < b else s


NACHBESSERN = (
    "NACHBESSERN: Deine erste Antwort passte nicht zum Schema bzw. zu den Regeln. Lies nachbessern.md (die Funde und deine erste "
    "Antwort), bessere genau diese Funde nach und antworte wieder nur mit dem vollständigen JSON.")


def nachbessern_geht_nicht(con, pid, usd_bisher=None):
    """Darf ein Planer noch einmal laufen (Nachbesserung, Rücklauf der Plan-Prüfung)? Grund, warum nicht – sonst None.
    Tagesgrenze samt den Kosten des ersten Laufs (der Projekt-Schalter zählt seit A2419 nicht, die Einstellung themen_planer gibt es
    seit A2950 nicht mehr)."""
    grenze = tagesgrenze(con, pid)
    stand = heute_usd(con, pid) + (usd_bisher if isinstance(usd_bisher, (int, float)) else 0)
    return ("die Tagesgrenze der Planer ist erreicht" if grenze is not None and stand >= grenze
            else ("der Planer ist aus" if os.environ.get("AMW_PLANER_AUS") else None))


def main(argv=None):
    """Einstieg amw-planer.py: --grob (Grob-Planer, A2030), --fein (Feinplaner je Meilenstein, A2031), --abschluss (Prüfer zum
    Abschluss, A2029). Den Planer je Thema gibt es seit A2950 nicht mehr."""
    argv = list(argv if argv is not None else sys.argv[1:])
    for schalter, modul in (("--grob", "grobplan"), ("--abschluss", "abschluss"), ("--fein", "feinplanung")):
        if schalter in argv:
            import importlib
            return importlib.import_module(f"amw.{modul}").main([x for x in argv if x != schalter])
    raise SystemExit("amw-planer: --grob, --fein oder --abschluss")
