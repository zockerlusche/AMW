"""Feinplanung und Timeline (A1941, K5; TH164 „Reihenfolge und Timeline“; Entwurf #30232, Antwort #30233).

Die AMW rechnet die Arbeitsreihenfolge selbst – aus Paketen, Abhängigkeiten, Größe und gemessener Dauer. Handpflege ist die
Ausnahme mit Grund. Ohne Schemaänderung: Ereignisse ablauf_ordnung (Handordnung), plan_stand (Stand bei „Jetzt starten“).

Dauer je Paket (Stunden), in dieser Reihenfolge:
1. gemessen: Median der Dauer aus der Eignungstabelle (A1930) für die Zelle Art-Gruppe × Größe, ab MIN_MESSUNGEN Messungen,
2. geschätzt: aufgabe.schaetzung_h,
3. Vorgabe je Größe (S 1 h, M 3 h, L 8 h, XL 20 h), ohne Größe OHNE_H.

Reihenfolge (berechnen):
0. Prio (A2562, TH180 Teil 1 Nr. 3): sofort vor allem, irgendwann zuletzt – was läuft, zählt als normal,
0b. Ablauf-Ordnung (A2565, TH180 Offene Punkte 1): die im Menü „Ablauf“ gespeicherte Ordnung – ein Paket darin steht an seiner Stelle,
   neue normale Pakete dahinter; was läuft, steht davor. Prio „sofort“ geht auch hier vor (A2566, Befund P1592): wer ein Paket der
   Ordnung danach auf sofort setzt, holt es nach vorn; Ziehen und Speichern beendet die Prio (ablauf_api.ordnung_speichern),
1. aktiver Meilenstein vor geplantem vor „ohne Meilenstein“, dann nach Nummer des Meilensteins,
2. was läuft vor startklar vor wartend (startklar = wartet ohne offenen Wartegrund und ohne offenen Vorgänger),
3. längerer Rest-Pfad zuerst – kritischer Pfad über die Abhängigkeiten „nach“ (Summe der Dauern bis zum Ende),
4. Rang (nur noch Gleichstand-Brecher), dann Nummer.
„Paket früher/später“ (paket_schieben) schreibt seit A2669 die Ablauf-Ordnung (0b) – über Meilensteine hinweg.
„nie gleichzeitig“ und „gleiche Ressource“ rechnet die Reihenfolge nicht – das bleibt bei Disponent und Lauf-Schlange.

Handordnung (A2566, TH180 Offene Punkte 1): eine Quelle – die Ablauf-Ordnung. `amw liste ordnen <Agent> A… --grund …`, `liste
schieben` und „Dazwischen“ schreiben sie: die Pakete des Agenten behalten ihre Plätze in den Zeilen der Zone „offen“ und werden darin
umgereiht. Sie endet nur durch „Verwerfen“; neue Pakete ordnet die AMW nach der Prio ein (liste_hand gibt es nicht mehr).
"""
import json

from . import db, kern

VORGABE_H = {"S": 1.0, "M": 3.0, "L": 8.0, "XL": 20.0}
OHNE_H = 3.0
MIN_MESSUNGEN = 3
PLAN_STAND = "plan_stand"
OFFEN = ("wartet", "laeuft", "blockiert")


def _offene(con, pid):
    return con.execute("SELECT a.*, b.status AS b_status, b.nr AS b_nr FROM aufgabe a LEFT JOIN bogen b ON b.id = a.bogen_id"
                       " WHERE a.projekt_id = ? AND a.status IN ('wartet', 'laeuft', 'blockiert') AND a.einstufung IN ('aktiv', 'keine_prio')",
                       (pid,)).fetchall()


def _gemessen(con, pid):
    """{(gruppe, groesse): (median_h, n)} aus den Messzeilen der Eignungstabelle."""
    from . import eignung
    je = {}
    try:
        zeilen = eignung.zeilen(con, pid)
    except Exception:                                    # noqa: BLE001 – ohne Messung rechnet die Reihenfolge mit Schätzung/Vorgabe
        return {}
    for z in zeilen:
        if z.get("zelle") and z.get("dauer_s"):
            je.setdefault(tuple(z["zelle"]), []).append(z["dauer_s"])
    aus = {}
    for zelle, xs in je.items():
        if len(xs) >= MIN_MESSUNGEN:
            xs = sorted(xs)
            m = xs[len(xs) // 2] if len(xs) % 2 else (xs[len(xs) // 2 - 1] + xs[len(xs) // 2]) / 2
            aus[zelle] = (round(m / 3600, 2), len(xs))
    return aus


def dauer(a, gemessen):
    """(Stunden, Quelle) für eine Aufgabe."""
    from . import empfehlung
    zelle = (empfehlung.GRUPPE.get(a["art"]), a["groesse"]) if a["art"] and a["groesse"] else None
    if zelle and zelle in gemessen:
        h, n = gemessen[zelle]
        return max(h, 0.05), f"gemessen ({n})"
    if a["schaetzung_h"]:
        return float(a["schaetzung_h"]), "geschätzt"
    if a["groesse"] in VORGABE_H:
        return VORGABE_H[a["groesse"]], f"Vorgabe {a['groesse']}"
    return OHNE_H, "ohne Größe"


def _nachfolger(con, ids):
    from . import planung
    menge, nach = set(ids), {i: [] for i in ids}
    for i in ids:
        for v in planung.vorgaenger(con, i):
            if v in menge:
                nach[v].append(i)
    return nach


def rest_pfad(con, ids, dauern):
    """{aid: Stunden} – Dauer des Pakets plus die längste Kette offener Nachfolger (kritischer Pfad). Kreise brechen ab."""
    nach = _nachfolger(con, ids)
    rest = {}

    def tiefe(a, pfad=()):
        if a in rest:
            return rest[a]
        weiter = [tiefe(n, pfad + (a,)) for n in nach.get(a, []) if n not in pfad]
        rest[a] = round(dauern[a] + max(weiter, default=0.0), 2)
        return rest[a]
    for i in ids:
        tiefe(i)
    return rest


def berechnen(con, pid):
    """Wie _berechnen – je Anfrage bzw. Runde nur einmal (A2081)."""
    from . import einmal
    return einmal.einmal(con, ("reihenfolge", pid), lambda: _berechnen(con, pid), kopie=True)


def _berechnen(con, pid):
    """Die Reihenfolge aller offenen Pakete: [{aid, titel, agent, bogen, platz, dauer_h, quelle, rest_h, zustand, grund}]."""
    from . import planung, wartegrund
    offen = _offene(con, pid)
    gemessen = _gemessen(con, pid)
    d = {a["id"]: dauer(a, gemessen) for a in offen}
    rest = rest_pfad(con, [a["id"] for a in offen], {k: v[0] for k, v in d.items()})
    interaktiv = _wartet_interaktiv(con, [a["id"] for a in offen])
    merkmale = kern.merkmale(con, pid)                   # A2562: Prio – eine Abfrage für alle
    hand_zeilen = (ordnung(con, pid) or {}).get("zeilen") or []                      # A2565: Ablauf-Ordnung
    stellen = {a: n for n, a in enumerate(a for z in hand_zeilen for a in z)}         # Stelle: Zeile für Zeile, links nach rechts
    zeile_von = {a: i + 1 for i, z in enumerate(hand_zeilen) for a in z}
    zeilen = []
    for a in offen:
        # ein p-Paket, das auf den interaktiven Agenten wartet (Aufgabe blockiert), ist für ihn jetzt dran – startklar
        bereit = a["status"] == "wartet" or (a["status"] == "blockiert" and a["id"] in interaktiv)
        if a["status"] == "laeuft":
            zustand = "laeuft"
        elif bereit and not wartegrund.offene(con, a["id"]) and not planung.offene_vorgaenger(con, a["id"]):
            zustand = "startklar"
        else:
            zustand = "wartet"
        bogen = {"aktiv": 0, "geplant": 1}.get(a["b_status"], 2)
        prio = 1 if zustand == "laeuft" else prio_rang(merkmale, a["id"])   # A2562: sofort vor allem, irgendwann zuletzt
        stelle = 0                                       # A2565: ohne Ablauf-Ordnung zählt die Stelle nicht
        if stellen and zustand == "laeuft":
            stelle = -1
        elif stellen and a["id"] in stellen:             # in der Ordnung: seine Stelle – nur „sofort“ geht vor (A2566, Befund P1592)
            prio, stelle = (0 if prio == 0 else 1), stellen[a["id"]]
        elif stellen:
            stelle = len(stellen) + 1                    # neu und normal: hinter die letzte Zeile der Ordnung
        schluessel = (prio, stelle, bogen, a["b_nr"] if a["b_nr"] is not None else 99999, {"laeuft": 0, "startklar": 1}.get(zustand, 2),
                      -rest[a["id"]], a["rang"] if a["rang"] is not None else 999999, a["id"])
        zeilen.append((schluessel, {"aid": a["id"], "titel": a["titel"], "agent": a["agent"], "bogen": a["bogen_id"],
                                    "dauer_h": d[a["id"]][0], "quelle": d[a["id"]][1], "rest_h": rest[a["id"]], "zustand": zustand,
                                    **({"ablauf_zeile": zeile_von[a["id"]]} if a["id"] in stellen and zustand != "laeuft" else {})}))
    zeilen.sort(key=lambda x: x[0])
    from . import paket_schieben                         # A2669: der letzte Handgriff „früher/später“ steht in der Ordnung
    o = ordnung(con, pid) if stellen else None
    aus = []
    for i, z in enumerate((z for _, z in zeilen), 1):
        z["platz"] = i
        z["grund"] = (f"{'läuft' if z['zustand'] == 'laeuft' else z['zustand']} · Rest-Pfad {z['rest_h']:g} h"
                      f" · {z['dauer_h']:g} h {z['quelle']}")
        if z.get("ablauf_zeile"):
            z["grund"] += f" · Ablauf von Hand (Zeile {z['ablauf_zeile']})"
        if o and o.get("aufgabe") == z["aid"] and o.get("richtung") in paket_schieben.WORT:
            wer = kern.entwickler_name(con, pid) if o["von"] == kern.ENTWICKLER else o["von"]
            z["grund"] += f" · von Hand {paket_schieben.WORT[o['richtung']]} ({wer}" + (f": {o['grund']}" if o["grund"] else "") + ")"
        aus.append(z)
    return aus


def prio_rang(merkmale, aid):
    """A2562 (TH180 Teil 1 Nr. 3): 0 sofort, 1 normal (die bisherigen Regeln), 2 irgendwann – der erste Sortierschlüssel."""
    return kern.PRIO_RANG[merkmale.get(aid, kern.MERKMAL_VORGABE)["prio"]]


def _wartet_interaktiv(con, ids):
    """Die Aufgaben unter ids, deren p-Paket auf den interaktiven Agenten wartet."""
    if not ids:
        return set()
    try:
        return {r[0] for r in con.execute(f"SELECT aufgabe_id FROM paket WHERE zustand = 'wartet_interaktiv'"
                                          f" AND aufgabe_id IN ({','.join('?' * len(ids))})", ids)}
    except Exception:                                      # ältere Datenbank ohne Tabelle paket
        return set()


def plaetze(con, pid):
    """{aid: Platz} der berechneten Reihenfolge."""
    return {z["aid"]: z["platz"] for z in berechnen(con, pid)}


# --- A2565 (TH180 Offene Punkte 1): Ablauf-Ordnung – die gespeicherte Ordnung aus dem Menü „Ablauf“ ----------------------------

ORDNUNG = "ablauf_ordnung"
ORDNUNG_ENDE = "ablauf_ordnung_ende"


def ordnung(con, pid):
    """Die geltende Ablauf-Ordnung {"zeilen": [[aid]], "von", "grund", "zeit_utc", "aufgabe", "richtung"} oder None (aufgabe/richtung:
    gesetzt von „früher/später“, A2669). Sie gilt, bis „Verwerfen“ sie beendet (ORDNUNG_ENDE)
    oder eine neue sie ersetzt; fertige und verworfene Pakete fallen beim Lesen der Rechnung heraus (sie sind nicht mehr offen)."""
    r = con.execute("SELECT von, art, text, zeit_utc FROM plan_ereignis WHERE projekt_id = ? AND art IN (?, ?) ORDER BY id DESC LIMIT 1",
                    (pid, ORDNUNG, ORDNUNG_ENDE)).fetchone()
    if not r or r["art"] != ORDNUNG:
        return None
    try:
        d = json.loads(r["text"] or "{}")
        zeilen = [[int(x) for x in z] for z in d.get("zeilen") or [] if isinstance(z, list)]
    except (ValueError, TypeError, AttributeError):
        return None
    return {"zeilen": [z for z in zeilen if z], "von": r["von"], "grund": d.get("grund") or None, "zeit_utc": r["zeit_utc"],
            "aufgabe": d.get("aufgabe"), "richtung": d.get("richtung")}


def nachziehen(con, pid, zeilen):
    """A2669 (statt der Paare aus A2094): für Weckruf und „schritt naechster“ – dieselbe Auswahl (Zeilen mit id, status); nur Pakete der
    Ablauf-Ordnung (nicht laufend, nicht Prio „sofort“) tauschen untereinander die Plätze, in der Folge der Ordnung. Sonst unverändert."""
    o = ordnung(con, pid) if len(zeilen) > 1 else None
    if not o:
        return zeilen
    stelle = {a: n for n, a in enumerate(a for z in o["zeilen"] for a in z)}
    merk = kern.merkmale(con, pid)
    plaetze = [i for i, z in enumerate(zeilen) if z["id"] in stelle and z["status"] != "laeuft"
               and merk.get(z["id"], kern.MERKMAL_VORGABE)["prio"] != "sofort"]
    aus = list(zeilen)
    for i, z in zip(plaetze, sorted((zeilen[i] for i in plaetze), key=lambda z: stelle[z["id"]])):
        aus[i] = z
    return aus


# --- Handordnung (A2566): Liste eines Agenten → Ablauf-Ordnung ----------------------------------------------------------------

def hand(con, pid, agent, ids_offen):
    """Die geltende Handordnung für die Liste des Agenten ({von, grund, zeit_utc}) oder None: es gibt eine Ablauf-Ordnung, und sie nennt
    eines seiner offenen Pakete. Die Reihenfolge selbst steht in berechnen (die Ordnung zählt dort)."""
    o = ordnung(con, pid)
    if not o or not set(ids_offen) & {a for z in o["zeilen"] for a in z}:
        return None
    return {"von": o["von"], "grund": o["grund"], "zeit_utc": o["zeit_utc"]}


def _rot(bef):
    return {(aid, code, json.dumps(werte, sort_keys=True)) for aid, gruende in bef.items() for code, werte in gruende}


def ordnung_liste(con, pid, von, agent, ids, grund, streng=True):
    """In der Transaktion des Aufrufers (liste ordnen/schieben, dazwischen): die Liste des Agenten in dieser Reihenfolge als Ablauf-
    Ordnung speichern. Ausgang sind die Zeilen der Zone „offen“ (mit der geltenden Ordnung); die Pakete aus ids behalten deren Plätze
    und werden darin nur umgereiht – laufende und solche auf dem Weg stehen nicht in „offen“ und bleiben, wo sie sind. streng: wird die
    Prüfung der Ansicht dadurch neu rot (z. B. „wartet auf A… – steht nicht davor“), weist die AMW ab. Rückgabe: die Zeilen oder None."""
    from . import ablauf_api
    d = ablauf_api.ansicht(con, pid)
    zeilen = [[c["aid"] for c in z] for z in d["offen"]]
    chips = {c["aid"]: c for z in d["offen"] for c in z}
    reihe = [a for a in dict.fromkeys(ids) if a in chips]
    if not reihe:
        return None
    menge, folge = set(reihe), iter(reihe)
    neu = [[next(folge) if a in menge else a for a in z] for z in zeilen]
    if streng:
        alt = _rot(ablauf_api.pruefen(zeilen, chips, d["kopf"]["plaetze"]))
        bef = ablauf_api.pruefen(neu, chips, d["kopf"]["plaetze"])
        dazu = [f"A{a}: {ablauf_api.grund_text([c, json.loads(w)])}" for a, c, w in sorted(_rot(bef) - alt)]
        if dazu:
            raise kern.AmwFehler("Diese Reihenfolge geht nicht – " + "; ".join(dazu))
    db.einfuegen(con, "plan_ereignis", projekt_id=pid, zeit_utc=db.jetzt(), von=von, art=ORDNUNG,
                 text=json.dumps({"zeilen": neu, "agent": agent, "grund": grund or None}, ensure_ascii=False))
    return neu


def neue_startklar(con, pid, starter, bid, aids):
    """A2083 (aus delta_start, A2080): in einem LAUFENDEN Meilenstein nur diese – gerade angelegten – Pakete startklar setzen
    (Pflichtfelder wie starten) und verteilen. Kein anderes Paket (zurückgehaltene bleiben), der Plan-Stand bleibt – der erste
    Start eines Meilensteins ist starten. Rückgabe: {aid: [fehlende Felder]}."""
    from . import arbeitspaket, verteilen
    fehlt = {}
    aids = {int(a) for a in aids}
    if not aids:
        return fehlt
    for a in con.execute("SELECT * FROM aufgabe WHERE bogen_id = ? AND projekt_id = ? AND status IN ('wartet', 'laeuft', 'blockiert') ORDER BY id",
                         (bid, pid)).fetchall():
        if a["id"] not in aids:
            continue
        f_ = fehlende_felder(con, pid, a)
        if f_:
            fehlt[a["id"]] = f_
            continue
        f = arbeitspaket.lesen(con, a["id"])
        if f["art"] == "p" and f["zustand"] in (None, "entwurf"):
            arbeitspaket.zustand_setzen(con, pid, starter, a["id"], "startklar", grund="mit neuen Paketen gestartet")
    verteilen.verteilen(con, pid)
    return fehlt


# --- Plan-Stand und Abweichung ------------------------------------------------------------------------------------------------

def plan_stand_merken(con, pid, von, bid):
    """In der Transaktion des Aufrufers: P50 je Paket und Meilenstein beim Start – Grundlage der Abweichung."""
    from . import planung
    prog = planung.prognose(con, pid, laeufe=300)
    pakete = {str(a["id"]): (prog["schritte"].get(a["id"]) or {}).get("p50")
              for a in con.execute("SELECT id FROM aufgabe WHERE bogen_id = ? AND status IN ('wartet', 'laeuft', 'blockiert')", (bid,))}
    db.einfuegen(con, "plan_ereignis", projekt_id=pid, zeit_utc=db.jetzt(), von=von, art=PLAN_STAND, bogen_id=bid,
                 text=json.dumps({"bogen": (prog["boegen"].get(bid) or {}).get("p50"), "pakete": pakete}))


def abweichung(con, pid, bid, prog=None):
    """{"bogen": Tage, "pakete": {aid: Tage}, "seit": Zeit} gegenüber dem Plan-Stand beim Start – oder None ohne Plan-Stand.
    Positiv = später als geplant."""
    import datetime
    from . import planung
    r = con.execute("SELECT text, zeit_utc FROM plan_ereignis WHERE bogen_id = ? AND art = ? ORDER BY id DESC LIMIT 1",
                    (bid, PLAN_STAND)).fetchone()
    if not r:
        return None
    alt = json.loads(r["text"])
    prog = prog or planung.prognose(con, pid, laeufe=300)
    tage = lambda a, b: (datetime.date.fromisoformat(b) - datetime.date.fromisoformat(a)).days if a and b else None
    pakete = {}
    for aid, p50 in (alt.get("pakete") or {}).items():
        jetzt = (prog["schritte"].get(int(aid)) or {}).get("p50")
        if jetzt and p50:
            pakete[int(aid)] = tage(p50, jetzt)
    return {"bogen": tage(alt.get("bogen"), (prog["boegen"].get(bid) or {}).get("p50")), "pakete": pakete, "seit": r["zeit_utc"]}


# --- „Jetzt starten“ ------------------------------------------------------------------------------------------------------

def fehlende_felder(con, pid, a):
    """Pflichtfelder nach TH165, die einem Paket fehlen (leer = startklar zu planen)."""
    from . import arbeitspaket, fertigquelle, themen
    fehlt = []
    if not (a["auftrag"] or "").strip():
        fehlt.append("Ziel (Auftrag)")
    if not themen.verweise(con, pid, a["id"]):
        fehlt.append("Thema")
    if not fertigquelle.lesen(con, a["id"]):
        fehlt.append("Fertig-Quelle")
    if arbeitspaket.lesen(con, a["id"])["art"] == "p":
        if not (a["pruefbefehl"] or "").strip():
            fehlt.append("Abnahme-Befehl")
        if not (a["dateibereich"] or "").strip():
            fehlt.append("Bereiche")
    return fehlt


def starten(con, pid, von, bid):
    """`amw bogen starten N` (Lead oder Mensch): Meilenstein aktiv, Plan-Stand merken, startklare Pakete an den Disponenten
    (Art p: Zustand startklar; Art agent: eine Verteil-Runde), Meldung an den Lead. Pakete ohne Pflichtfelder bleiben Entwurf
    und stehen mit dem fehlenden Feld in der Meldung. Rückgabe {"startklar": [aid], "fehlt": {aid: [Felder]}, "verteilt": [Texte],
    "hinweis"?: Text der Sperre am Thema vorbei (A2929, ohne Plan-Freigabe)}."""
    from . import arbeitspaket, planung, verteilen
    if not kern.ist_lead(con, pid, von):
        raise kern.AmwFehler("Einen Meilenstein startet der Lead oder der Mensch")
    b = planung.bogen_zeile(con, pid, bid)
    if b["status"] in ("fertig", "verworfen"):
        raise kern.AmwFehler(f"M{b['nr']} ist {b['status']}")
    pakete = con.execute("SELECT * FROM aufgabe WHERE bogen_id = ? AND status IN ('wartet', 'laeuft', 'blockiert') ORDER BY id",
                         (bid,)).fetchall()
    if not pakete:
        raise kern.AmwFehler(f"M{b['nr']} hat keine offenen Pakete")
    from . import sperre_thema                        # A2929: ohne Plan-Freigabe ein Treffer (thema_pflicht=an: Abbruch, nichts geändert)
    hinweis = sperre_thema.bogen_starten(con, pid, von, bid)
    fehlt = {a["id"]: f for a in pakete if (f := fehlende_felder(con, pid, a))}
    if b["status"] != "aktiv":                       # der Start ist der Weg der AMW – kein Status von Hand (A2929)
        planung.bogen_status(con, pid, von, bid, "aktiv", automatik=True)
    klar = [a["id"] for a in pakete if a["id"] not in fehlt]
    for aid in klar:
        f = arbeitspaket.lesen(con, aid)
        if f["art"] == "p" and f["zustand"] in (None, "entwurf"):
            arbeitspaket.zustand_setzen(con, pid, von, aid, "startklar", grund=f"M{b['nr']} gestartet")
    with db.schreiben(con):
        plan_stand_merken(con, pid, von, bid)
    verteilt = verteilen.verteilen(con, pid)
    reihe = [z for z in berechnen(con, pid) if z["bogen"] == bid]
    lead = kern.lead(con, pid)
    if lead and lead != von:
        with db.schreiben(con):
            kern._posten(con, pid, "AMW", lead, "info", f"M{b['nr']} „{b['titel'][:80]}“ gestartet – {len(klar)} Pakete startklar",
                         "Reihenfolge (die AMW rechnet sie):\n" + "\n".join(f"{z['platz']}. A{z['aid']} {z['titel'][:70]} – {z['grund']}"
                                                                            for z in reihe[:30])
                         + ("\nNoch nicht startklar: " + "; ".join(f"A{k}: {', '.join(v)}" for k, v in fehlt.items()) if fehlt else ""))
    return {"startklar": klar, "fehlt": fehlt, "verteilt": verteilt, **({"hinweis": hinweis} if hinweis else {})}
