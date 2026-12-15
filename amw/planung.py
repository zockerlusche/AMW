"""Projektplanung (Stufe E, → doc/ausbau.md §6, Methode: doc/recherche/planung.md).

Leitbild (Ziel, Kennzahlen, Nicht-Ziele, Prinzipien mit Prüffrage, Definition of Done) → Bögen (Meilensteine mit
prüfbarem Abnahmekriterium, Zieldatum, Baseline) → Spezifikation je Bogen in drei Teilen mit Freigabe durch den
Menschen (`[KLÄREN: …]` wird zur Frage und blockiert die Freigabe) → Schritte (Aufgaben mit Bogen, Kriterien,
Abhängigkeiten, Schätzung, Komplexität, Plan) → nächster Schritt, Plan-Gate, Abnahme → Prognose (Monte Carlo aus dem
Durchsatz) und Plan-Check. Alles, was eine Freigabe oder Entscheidung ist, landet in plan_ereignis.
Regeln für „fertig“ gelten nur für Schritte in einem Bogen – bestehende Abläufe ohne Bogen bleiben wie sie sind.
"""
import datetime
import json
import random
import re

from . import db, einmal, kern

TEILE = ("anforderungen", "entwurf", "schritte")
KLAEREN = re.compile(r"\[KL(?:Ä|AE)REN:\s*([^\]]+)\]", re.IGNORECASE)
ANFORDERUNG = re.compile(r"\b(R\d{1,3})\b")
PLAN_AB_KOMPLEXITAET = 7
STRATEGIEN = ("vermeiden", "mindern", "uebertragen", "akzeptieren")
MENSCH = kern.ENTWICKLER


def _lead(con, pid, von, was):
    if not kern.rechte.lenkt(con, pid, von):                     # A2380: Pakete anlegen/ändern auch der Co-Entwickler
        raise kern.AmwFehler(f"{was} dürfen nur Lead, Entwickler und Co-Entwickler")


def _log(con, pid, von, art, text, bogen_id=None, aufgabe_id=None):
    db.einfuegen(con, "plan_ereignis", projekt_id=pid, zeit_utc=db.jetzt(), von=von, art=art, text=text,
                 bogen_id=bogen_id, aufgabe_id=aufgabe_id)


def _json(x, vorgabe):
    try:
        return json.loads(x) if x else vorgabe
    except ValueError:
        return vorgabe


def _datum(v):
    if v in (None, ""):
        return None
    try:
        return datetime.date.fromisoformat(str(v).strip()).isoformat()
    except ValueError:
        raise kern.AmwFehler("Datum als JJJJ-MM-TT") from None


# --- Leitbild ------------------------------------------------------------------------------------

def leitbild(con, pid):
    p = con.execute("SELECT leitbild, dod FROM projekt WHERE id = ?", (pid,)).fetchone()
    lb = {"ziel": "", "kennzahlen": [], "nicht_ziele": [], "prinzipien": [], **_json(p["leitbild"], {})}
    return {**lb, "dod": _json(p["dod"], [])}


def leitbild_setzen(con, pid, von, ziel=None, kennzahlen=None, nicht_ziele=None, prinzipien=None, dod=None):
    """Listen ersetzen die bisherigen (None = unverändert). prinzipien: [{"text", "pruefung"}] oder ["Text|Prüffrage"]."""
    _lead(con, pid, von, "Das Leitbild ändern")
    lb = leitbild(con, pid)
    alt_dod = lb.pop("dod")
    if ziel is not None:
        lb["ziel"] = ziel.strip()
    if kennzahlen is not None:
        lb["kennzahlen"] = [k.strip() for k in kennzahlen if k.strip()]
    if nicht_ziele is not None:
        lb["nicht_ziele"] = [k.strip() for k in nicht_ziele if k.strip()]
    if prinzipien is not None:
        lb["prinzipien"] = [p if isinstance(p, dict) else dict(zip(("text", "pruefung"), (p.split("|", 1) + [""])[:2]))
                            for p in prinzipien if (p.get("text") if isinstance(p, dict) else p.strip())]
    neu_dod = alt_dod if dod is None else [d.strip() for d in dod if d.strip()]
    with db.schreiben(con):
        con.execute("UPDATE projekt SET leitbild = ?, dod = ? WHERE id = ?",
                    (json.dumps(lb, ensure_ascii=False), json.dumps(neu_dod, ensure_ascii=False), pid))
        _log(con, pid, von, "leitbild", "Leitbild/DoD geändert")
    return leitbild(con, pid)


# --- Bögen ---------------------------------------------------------------------------------------

def bogen_zeile(con, pid, bid):
    b = con.execute("SELECT * FROM bogen WHERE id = ? AND projekt_id = ?", (bid, pid)).fetchone()
    if not b:
        from . import meilensteine
        raise kern.AmwFehler(meilensteine.unbekannt(bid))
    return b


VORSCHLAG = "ms_vorschlag"      # A2517: Meilenstein eines Agenten – wartet im Grobplan auf die Grob-Freigabe


def bogen_neu(con, pid, von, titel, ziel=None, abnahme=None, zieldatum=None, nr=None, direkt=False, thema=None):
    """A2517 (Marcel 12:17, TL #41394): neue Meilensteine nur über die Grobplanung – legt ein Agent (auch der Lead) an, ist es ein
    Vorschlag (VORSCHLAG): er steht im Grobplan und wartet auf die Grob-Freigabe (planansicht.freigeben). Direkt legt nur der Mensch
    an – und direkt=True: das Grobplan-Ja und der Planer, die selbst das Ja des Menschen sind.
    A2929: thema (TH… oder Name) wird gleich verknüpft (bogen_thema, Stufe 1); ohne thema ist es für einen Agenten ein Treffer der
    Sperre (sperre_thema): Abbruch vor dem Anlegen."""
    from . import sperre_thema, themen, verknuepfung
    tid = themen.finden(con, pid, thema)["id"] if thema else None
    vorschlag = not direkt and not kern.rechte.ist_mensch(von)
    if vorschlag:
        if not con.execute("SELECT 1 FROM agent WHERE projekt_id = ? AND kennung = ? AND entfernt_utc IS NULL", (pid, von)).fetchone():
            raise kern.AmwFehler(f"Meilensteine schlägt ein Agent dieses Projekts vor – {von} ist keiner")
    else:
        _lead(con, pid, von, "Meilensteine anlegen")
    if not (titel or "").strip():
        raise kern.AmwFehler("Titel fehlt")
    sperre_thema.bogen_neu(con, pid, von, thema, direkt)
    with db.schreiben(con):
        if nr is None:
            nr = (con.execute("SELECT max(nr) FROM bogen WHERE projekt_id = ?", (pid,)).fetchone()[0] or 0) + 1
        bid = db.einfuegen(con, "bogen", projekt_id=pid, nr=int(nr), titel=titel.strip(), ziel=ziel, abnahme=abnahme,
                           zieldatum=_datum(zieldatum), angelegt_von=von, angelegt_utc=db.jetzt())
        # A1939 (K3): keine Spezifikation mehr – das Konzept steht in Themen; alte Meilensteine behalten ihre (alter Bestand)
        _log(con, pid, von, "bogen_neu", titel.strip(), bogen_id=bid)
        if vorschlag:
            _log(con, pid, von, VORSCHLAG, titel.strip(), bogen_id=bid)
            nr_ = con.execute("SELECT nr FROM bogen WHERE id = ?", (bid,)).fetchone()[0]
            lead = kern.lead(con, pid)
            if lead and lead != von:                     # der Lead erfährt den Vorschlag eines Agenten
                kern._posten(con, pid, "AMW", lead, "meldung", f"Meilenstein-Vorschlag M{nr_} von {von}: {titel.strip()}"[:140],
                             f"M{nr_} „{titel.strip()}“ steht als Vorschlag im Grobplan und wartet auf die Grob-Freigabe.")
    if tid:
        verknuepfung.meilenstein_verknuepfen(con, bid, tid, von)
    return bid


def ist_vorschlag(con, pid, bid):
    """A2517: ein vorgeschlagener Meilenstein, dessen Grob-Freigabe noch fehlt."""
    if not con.execute("SELECT 1 FROM plan_ereignis WHERE projekt_id = ? AND bogen_id = ? AND art = ?", (pid, bid, VORSCHLAG)).fetchone():
        return False
    from . import planansicht
    return not (planansicht._zustaende(con, pid).get((bid, "grob")) or {}).get("an")


def bogen_aendern(con, pid, von, bid, titel=None, ziel=None, abnahme=None, zieldatum=None, nr=None, grund=None):
    """Zieldatum eines aktiven Bogens mit Baseline ändern = Änderungssteuerung: nur mit Grund, wird protokolliert."""
    _lead(con, pid, von, "Meilensteine ändern")
    b = bogen_zeile(con, pid, bid)
    from . import meilensteine
    felder = {k: v for k, v in (("titel", titel), ("ziel", ziel), ("abnahme", abnahme), ("nr", nr)) if v is not None}
    if zieldatum is not None:
        neu = _datum(zieldatum)
        if b["baseline_datum"] and neu != b["zieldatum"] and not (grund or "").strip():
            raise kern.AmwFehler(f"{meilensteine.name(con, bid)} hat eine Baseline ({b['baseline_datum']}) – neues Zieldatum nur mit --grund")
        felder["zieldatum"] = neu
    if not felder:
        return b
    with db.schreiben(con):
        con.execute(f"UPDATE bogen SET {', '.join(k + ' = ?' for k in felder)}, geaendert_utc = ? WHERE id = ?",
                    (*felder.values(), db.jetzt(), bid))       # Spaltennamen nur aus der festen Liste oben
        if "zieldatum" in felder and b["baseline_datum"]:
            con.execute("UPDATE bogen SET baseline_grund = ? WHERE id = ?", (grund, bid))
            _log(con, pid, von, "baseline", f"Zieldatum {b['zieldatum']} → {felder['zieldatum']}: {grund}", bogen_id=bid)
        else:
            _log(con, pid, von, "bogen_aendern", ", ".join(felder), bogen_id=bid)
    return bogen_zeile(con, pid, bid)


def bogen_vorziehen(con, pid, von, bid):
    """A1777 (Marcel 15.11., F5342): der Mensch zieht einen offenen Meilenstein eins nach vorn – vor den nächsten offenen
    davor; die Reihenfolge (nr) aller Meilensteine wird dabei neu durchgezählt. Der Lead bekommt eine Meldung."""
    if von != MENSCH:
        raise kern.AmwFehler("Vorziehen ist der Knopf des Menschen – der Lead ändert die Reihenfolge mit `amw bogen aendern --nr`")
    from . import meilensteine
    b = bogen_zeile(con, pid, bid)
    if b["status"] not in ("geplant", "aktiv"):
        raise kern.AmwFehler(f"{meilensteine.name(con, bid)} ist {b['status']} – vorziehen geht nur bei geplanten und aktiven")
    alle = con.execute("SELECT id, titel, status FROM bogen WHERE projekt_id = ? ORDER BY nr, id", (pid,)).fetchall()
    i = next(n for n, x in enumerate(alle) if x["id"] == bid)
    vor = next((n for n in range(i - 1, -1, -1) if alle[n]["status"] in ("geplant", "aktiv")), None)
    if vor is None:
        raise kern.AmwFehler(f"{meilensteine.name(con, bid)} steht schon vorn")
    neu = [x["id"] for x in alle]
    neu.insert(vor, neu.pop(i))
    with db.schreiben(con):
        for nr, x in enumerate(neu, 1):
            con.execute("UPDATE bogen SET nr = ? WHERE id = ?", (nr, x))
        con.execute("UPDATE bogen SET geaendert_utc = ? WHERE id = ?", (db.jetzt(), bid))
        _log(con, pid, von, "bogen_vorziehen", f"vor {meilensteine.name(con, alle[vor]['id'])}", bogen_id=bid)
        lead = kern.lead(con, pid)
        if lead:
            kern._posten(con, pid, von, lead, "info", f"{meilensteine.name(con, bid)} „{b['titel'][:80]}“ vorgezogen – steht jetzt vor "
                         f"{meilensteine.name(con, alle[vor]['id'])} „{alle[vor]['titel'][:60]}“",
                         "Bitte die Reihenfolge der Aufgaben danach ausrichten (amw bogen liste).", bezug=f"M{bid}")
    return {"bogen": bid, "vor": alle[vor]["id"]}


# A2926 (TH200 J1): gespeicherte Werte – „Entwurf“ und „wartet auf Abnahme“ sind nur Anzeige
STATUS = ("geplant", "aktiv", "fertig", "verworfen", "zurueckgestellt")
ABGLEICH = "bogen_status_abgleich"                       # Korrektur der Dienst-Runde (status_abgleich) – keine Entscheidung
WECHSEL = "bogen_status_wechsel"                         # A3047 (TH200 J2): Status-Historie je Meilenstein
DIENST_AUSLOESER = "AMW Dienst-Abgleich"                 # Auslöser eines Wechsels ohne Entscheidung


def bogen_soll(con, bid):
    """A2926 (TH200 J1): der Sollwert des Meilenstein-Status → (status, grund). Entscheidungen sind die Wechsel im Verlauf
    (plan_ereignis bogen_status „alt → neu“; Plan-Ja = Start → aktiv) und das Zurücknehmen einer Abnahme (→ aktiv); die jüngste gilt.
    Parken (parken.bogen_parken, A2731) ist die Entscheidung „zurückgestellt“, Wiederaufnehmen hebt sie auf.
    1. jüngste Entscheidung verworfen oder fertig → dieser Wert (auch wenn er geparkt ist)
    2. geparkt bzw. zurückgestellt → zurueckgestellt
    3. jüngste Entscheidung aktiv → aktiv
    4. sonst ein begonnener Arbeitsgang (begonnen, läuft oder fertig) → aktiv
    5. sonst geplant.
    fertig nie aus den Arbeitsgängen allein – nur mit der Abnahme (bzw. dem Abschluss der Automatik, beide über bogen_status)."""
    return _soll(con, bid)[:2]


def _soll(con, bid):
    """bogen_soll mit Auslöser (A3047): → (status, grund, von) – von ist der Absender der Entscheidung, die den Sollwert bestimmt
    (bzw. des Wiederaufnehmens, das ihn freigibt), sonst None (Arbeitsgänge, kein Plan-Ja)."""
    from .parken import BOGEN as GEPARKT
    from .planansicht import ABNAHME_ZURUECK
    letzte, geparkt, aufgenommen = None, None, None
    for art, text, von in con.execute("SELECT art, text, von FROM plan_ereignis WHERE bogen_id = ? AND art IN ('bogen_status', ?, ?)"
                                      " ORDER BY zeit_utc, id", (bid, ABNAHME_ZURUECK, GEPARKT)):
        aufgenommen = None
        if art == GEPARKT:
            d = _json(text, {})
            geparkt = ("zurueckgestellt", f"geparkt: {d.get('grund') or ''}".strip(), von) if d.get("an") else None
            aufgenommen = None if d.get("an") else von
        elif art == ABNAHME_ZURUECK:
            letzte, geparkt = ("aktiv", "Abnahme zurückgenommen", von), None
        elif (neu := (text or "").rpartition("→")[2].strip()) in STATUS:
            letzte = (neu, f"Entscheidung {' '.join((text or '').split())}", von)
            geparkt = letzte if neu == "zurueckgestellt" else None
    if letzte and letzte[0] in ("verworfen", "fertig"):
        return letzte
    if geparkt:
        return geparkt
    if letzte and letzte[0] == "aktiv":
        return letzte[0], letzte[1], aufgenommen or letzte[2]
    n = con.execute("SELECT count(*) FROM aufgabe WHERE bogen_id = ? AND status != 'verworfen'"
                    " AND (begonnen_utc IS NOT NULL OR status IN ('laeuft', 'fertig'))", (bid,)).fetchone()[0]
    if n:
        return "aktiv", f"{n} Arbeitsg{'ang' if n == 1 else 'änge'} begonnen", aufgenommen
    return "geplant", letzte[1] if letzte else "kein Plan-Ja", aufgenommen or (letzte[2] if letzte else None)


def bogen_status(con, pid, von, bid, status, erzwingen=False, automatik=False):
    """automatik (A1742, nur die AMW selbst): ein Meilenstein, dessen Aufgaben alle fertig sind, schließt ohne Lead – die
    Versions-Pflicht gilt trotzdem.
    A2926: status None (nur automatik) schreibt den Sollwert (bogen_soll) – die Korrektur der Dienst-Runde; sie wird als
    bogen_status_abgleich protokolliert, nicht als Entscheidung, und prüft nichts neu (die Entscheidung ist schon gefallen)."""
    if status is None:
        if not automatik:
            raise kern.AmwFehler("Den Sollwert schreibt nur die AMW selbst")
        return _soll_schreiben(con, pid, von, bid)
    if not automatik:
        _lead(con, pid, von, "Den Meilenstein-Status setzen")
    if status not in STATUS:
        raise kern.AmwFehler("Status: " + " | ".join(STATUS))
    from . import sperre_thema                        # A2929: den Status setzen nur der Mensch und die AMW (automatik)
    sperre_thema.bogen_status(con, pid, von, bid, status, automatik)
    b = bogen_zeile(con, pid, bid)
    from . import meilensteine
    if status == "fertig" and not erzwingen:
        offen = con.execute("SELECT count(*) FROM aufgabe WHERE bogen_id = ? AND status NOT IN ('fertig', 'verworfen')",
                            (bid,)).fetchone()[0]
        if offen:
            raise kern.AmwFehler(f"{meilensteine.name(con, bid)} hat noch {'ein offenes Paket' if offen == 1 else f'{offen} offene Pakete'}"
                                 " – erst abschließen")
    if status == "fertig" and not (erzwingen and von == kern.ENTWICKLER):   # Versions-Pflicht: nur der Mensch kann darüber hinweg
        from . import auslieferstand                  # A2116: dieselbe Frage wie vor der Abnahme
        if fehlt := auslieferstand.fehlt(con, pid, bid):
            from . import buendel_auslieferung
            raise kern.AmwFehler(auslieferstand.satz(b["nr"], fehlt) + (  # dem Menschen nie ein Befehl; der Lead im Terminal bekommt ihn
                "" if von == kern.ENTWICKLER or automatik
                else " Ausgeliefert wird mit dem nächsten Bündel der AMW." if buendel_auslieferung.agenten_aus(con, pid)   # A2125
                else " Erst ausliefern und die Version eintragen:"
                f" amw release version --version {kern.versions_stand(con, pid)['vorschlag'][0]} --titel …"))
    with db.schreiben(con):                                  # A2927 (TH200 J1): die Entscheidung in den Verlauf, gespeichert wird
        _log(con, pid, von, "bogen_status", f"{b['status']} → {status}", bogen_id=bid)   # der Sollwert, der daraus folgt
        soll, grund = _soll_setzen(con, b)
    return {"bogen": bid, "alt": b["status"], "entscheidung": status, "status": soll, "grund": grund}


def _soll_setzen(con, b):
    """A2927: der EINE Schreiber von bogen.status – schreibt den Sollwert (bogen_soll), in der Transaktion des Aufrufers, nachdem
    dieser seine Entscheidung (plan_ereignis) eingetragen hat. Beim Wechsel nach aktiv friert die Baseline ein, fertig setzt
    fertig_utc, jeder andere Wert leert es. → (soll, grund).
    A3047 (TH200 J2): jeder Wechsel steht als plan_ereignis bogen_status_wechsel {"alt", "neu", "von"} im Verlauf – von ist der
    Name dessen, dessen Entscheidung den Sollwert bestimmt, sonst „AMW Dienst-Abgleich“."""
    soll, grund, von = _soll(con, b["id"])
    if soll != b["status"]:
        name = (kern.entwickler_name(con, b["projekt_id"]) if von == kern.ENTWICKLER else von) or DIENST_AUSLOESER
        _log(con, b["projekt_id"], von or kern.rechte.AMW, WECHSEL,
             json.dumps({"alt": b["status"], "neu": soll, "von": name}, ensure_ascii=False), bogen_id=b["id"])
        felder: dict = {"status": soll, "geaendert_utc": db.jetzt()}
        if soll == "aktiv" and not b["baseline_datum"] and b["zieldatum"]:
            felder["baseline_datum"] = b["zieldatum"]       # Baseline einfrieren
        if soll == "fertig" and not b["fertig_utc"]:
            felder["fertig_utc"] = db.jetzt()
        elif soll != "fertig" and b["fertig_utc"]:
            felder["fertig_utc"] = None
        con.execute(f"UPDATE bogen SET {', '.join(k + ' = ?' for k in felder)} WHERE id = ?", (*felder.values(), b["id"]))
    return soll, grund


def bogen_soll_setzen(con, pid, bid):
    """A2927: nach einer Entscheidung, die nicht über bogen_status läuft (Abnahme zurücknehmen), den Sollwert schreiben – in der
    Transaktion des Aufrufers. → (soll, grund)."""
    return _soll_setzen(con, bogen_zeile(con, pid, bid))


def status_historie(con, bid):
    """A3047 (TH200 J2): die Status-Wechsel eines Meilensteins, zeitlich sortiert (älteste zuerst) →
    [{"zeit_utc", "alt", "neu", "von"}] – Grundlage für Liste und Seitenfenster (J3)."""
    aus = []
    for zeit, text in con.execute("SELECT zeit_utc, text FROM plan_ereignis WHERE bogen_id = ? AND art = ? ORDER BY zeit_utc, id",
                                  (bid, WECHSEL)):
        d = _json(text, {})
        aus.append({"zeit_utc": zeit, "alt": d.get("alt"), "neu": d.get("neu"), "von": d.get("von")})
    return aus


def _soll_schreiben(con, pid, von, bid):
    """→ {"bogen", "alt", "soll", "grund"} oder None (stimmt schon)."""
    b = bogen_zeile(con, pid, bid)
    if bogen_soll(con, bid)[0] == b["status"]:
        return None
    with db.schreiben(con):
        soll, grund = _soll_setzen(con, b)
        aus = {"bogen": bid, "alt": b["status"], "soll": soll, "grund": grund}
        _log(con, pid, von, ABGLEICH, json.dumps(aus, ensure_ascii=False), bogen_id=bid)
    return aus


def boegen(con, pid):
    aus = []
    for b in con.execute("SELECT * FROM bogen WHERE projekt_id = ? ORDER BY nr, id", (pid,)).fetchall():
        z = con.execute("SELECT count(*) AS gesamt, sum(status = 'fertig') AS fertig, sum(status = 'verworfen') AS verworfen,"
                        " sum(status = 'laeuft') AS laeuft FROM aufgabe WHERE bogen_id = ?", (b["id"],)).fetchone()
        spec = {s["teil"]: s["status"] for s in con.execute(f"SELECT teil, status FROM spezifikation WHERE bogen_id = ? AND {MIT_INHALT}",
                                                            (b["id"],))}
        blockiert = sum(1 for (aid,) in con.execute("SELECT id FROM aufgabe WHERE bogen_id = ? AND status NOT IN ('fertig', 'verworfen')",
                                                    (b["id"],)).fetchall() if offene_vorgaenger(con, aid))
        aus.append({**dict(b), "gesamt": z["gesamt"] or 0, "fertig": z["fertig"] or 0, "verworfen": z["verworfen"] or 0,
                    "laeuft": z["laeuft"] or 0, "blockiert": blockiert, "spec": spec, "zuwachs": zuwachs(con, b)})
    return aus


def zuwachs(con, b):
    """A1739: Was seit dem Start des Meilensteins dazukam und fertig wurde – damit sichtbar ist, warum ein Balken nicht kürzer
    wird. Start = erster Wechsel auf „aktiv“ (sonst angelegt). Hinzugekommen: danach angelegt oder danach hineingezogen
    (plan_ereignis aufgabe_bogen); verworfene zählen nicht. Für geplante Meilensteine None."""
    if b["status"] not in ("aktiv", "fertig"):
        return None
    r = con.execute("SELECT min(zeit_utc) FROM plan_ereignis WHERE bogen_id = ? AND art = 'bogen_status' AND text LIKE '%→ aktiv'",
                    (b["id"],)).fetchone()
    seit = r[0] or b["angelegt_utc"]
    neu = con.execute(
        "SELECT count(*) FROM aufgabe a WHERE a.bogen_id = ? AND a.status != 'verworfen' AND (a.angelegt_utc > ? OR EXISTS ("
        "SELECT 1 FROM plan_ereignis e WHERE e.aufgabe_id = a.id AND e.art = 'aufgabe_bogen' AND e.bogen_id = a.bogen_id"
        " AND e.zeit_utc > ?))", (b["id"], seit, seit)).fetchone()[0]
    erledigt, offen = con.execute(
        "SELECT sum(status = 'fertig' AND fertig_utc >= ?), sum(status NOT IN ('fertig', 'verworfen')) FROM aufgabe WHERE bogen_id = ?",
        (seit, b["id"])).fetchone()
    return {"seit": seit, "neu": neu, "erledigt": erledigt or 0, "offen": offen or 0}


# --- Spezifikation -------------------------------------------------------------------------------

MIT_INHALT = "trim(coalesce(text, '')) != ''"     # A1968: leere Entwurfszeilen aus „bogen neu“ (vor K3) sind keine Spezifikation


def hat_spec(con, bid):
    """A1939 (K3): nur Meilensteine aus der Zeit vor den Themen haben eine Spezifikation (alter Bestand)."""
    return bool(con.execute("SELECT 1 FROM spezifikation WHERE bogen_id = ? LIMIT 1", (bid,)).fetchone())


def spec(con, bid, teil):
    s = con.execute("SELECT * FROM spezifikation WHERE bogen_id = ? AND teil = ?", (bid, teil)).fetchone()
    if not s:
        if not hat_spec(con, bid):
            from . import meilensteine
            raise kern.AmwFehler(f"{meilensteine.name(con, bid)} hat keine Spezifikation – das Konzept steht in Themen"
                                 " (amw thema …; Aufgaben verweisen mit amw aufgabe aendern <nr> --thema TH<n>)")
        raise kern.AmwFehler(f"Teil {teil} gibt es nicht (anforderungen | entwurf | schritte)")
    return s


DIFF_ZEILEN = 80


def spec_unterschied(alt, neu):
    """Unterschied zweier Fassungen (unified diff, gekürzt) – für die Meldung „Freigabe aufgehoben“."""
    import difflib
    z = list(difflib.unified_diff((alt or "").splitlines(), (neu or "").splitlines(), "alt", "neu", lineterm="", n=1))[2:]
    if len(z) > DIFF_ZEILEN:
        z = z[:DIFF_ZEILEN] + [f"… und {len(z) - DIFF_ZEILEN} Zeilen mehr (amw spec zeigen)"]
    return "\n".join(z) or "(Text unverändert)"


def spec_schreiben(con, pid, von, bid, teil, text):
    """Neuer Text. War der Teil schon freigegeben oder vorgelegt, beginnt eine neue Version (muss neu vorgelegt werden) –
    Entwickler und Lead erfahren das mit dem Unterschied (nie still zurücksetzen)."""
    from . import meilensteine
    b = bogen_zeile(con, pid, bid)
    s = spec(con, bid, teil)
    with db.schreiben(con):
        version = s["version"] + (1 if s["status"] in ("frei", "vorgelegt") else 0)
        con.execute("UPDATE spezifikation SET text = ?, status = 'entwurf', version = ?, geschrieben_von = ?, geaendert_utc = ?"
                    " WHERE id = ?", (text, version, von, db.jetzt(), s["id"]))
        _log(con, pid, von, "spec_geschrieben", f"{teil} v{version}", bogen_id=bid)
        if s["status"] in ("frei", "vorgelegt"):
            was = "Freigabe" if s["status"] == "frei" else "Vorlage"
            an = ",".join(x for x in dict.fromkeys([MENSCH, kern.lead(con, pid) or MENSCH]) if x != von)
            if an:
                kern._posten(con, pid, "AMW", an, "meldung",
                             f"{meilensteine.name(con, bid)} „{b['titel']}“: {was} von {teil} v{s['version']} aufgehoben – {von} schreibt v{version}"
                             " (muss neu vorgelegt werden)", text=spec_unterschied(s["text"], text))
    return version


def spec_wer(con, bid, teil, version):
    """Wer hat diese Fassung vorgelegt bzw. freigegeben (aus dem Planungs-Protokoll)? (vorgelegt_von, frei_von)"""
    def letzter(art):
        r = con.execute("SELECT von FROM plan_ereignis WHERE bogen_id = ? AND art = ? AND (text = ? OR text LIKE ?)"
                        " ORDER BY id DESC LIMIT 1", (bid, art, f"{teil} v{version}", f"{teil} v{version}%")).fetchone()
        return r[0] if r else None
    return letzter("spec_vorgelegt"), letzter("spec_frei")


def _offene_klaerungen(con, pid, bid, teil):
    return con.execute("SELECT id, kurz FROM frage WHERE projekt_id = ? AND fundstellen = ? AND status = 'offen'",
                       (pid, f"bogen:{bid}:{teil}")).fetchall()


def spec_vorlegen(con, pid, von, bid, teil):
    """Zur Freigabe vorlegen. Reihenfolge wie Spec Kit: Entwurf erst nach freigegebenen Anforderungen, Schritte erst
    nach freigegebenem Entwurf. Jede Stelle [KLÄREN: …] wird eine Frage an den Entwickler (blockiert die Freigabe)."""
    from . import meilensteine
    b = bogen_zeile(con, pid, bid)
    if kern.projekt_wahl(con, pid, "spec_vorlegen") == "lead" and not kern.ist_lead(con, pid, von):
        raise kern.AmwFehler(f"Spezifikationen legt in diesem Projekt nur der Lead vor – melde {kern.lead(con, pid) or 'dem Lead'},"
                             f" dass {teil} fertig ist (amw posten --an {kern.lead(con, pid) or '<Lead>'} --art meldung …)")
    s = spec(con, bid, teil)
    if not s["text"].strip():
        raise kern.AmwFehler(f"{teil} ist leer")
    vorher = TEILE[TEILE.index(teil) - 1] if teil != TEILE[0] else None
    if vorher and spec(con, bid, vorher)["status"] != "frei":
        raise kern.AmwFehler(f"erst „{vorher}“ freigeben lassen")
    fragen = []
    for punkt in KLAEREN.findall(s["text"]):
        if not con.execute("SELECT 1 FROM frage WHERE projekt_id = ? AND fundstellen = ? AND kurz = ?",
                           (pid, f"bogen:{bid}:{teil}", punkt.strip()[:300])).fetchone():
            fragen.append(kern.frage_neu(con, pid, von, "entwickler", punkt.strip()[:300],
                                         [("A", "beantworten (Text)")], "A", f"Klärung für {meilensteine.name(con, bid)} „{b['titel']}“, Teil {teil}",
                                         worum=f"Spezifikation {meilensteine.name(con, bid)} ({teil}) enthält: [KLÄREN: {punkt.strip()}]",
                                         fundstellen=f"bogen:{bid}:{teil}", blockiert=True,
                                         geprueft=f"von der AMW gestellt (KLÄREN in {meilensteine.name(con, bid)})", pruefen=False))
    with db.schreiben(con):
        con.execute("UPDATE spezifikation SET status = 'vorgelegt', geaendert_utc = ? WHERE id = ?", (db.jetzt(), s["id"]))
        _log(con, pid, von, "spec_vorgelegt", f"{teil} v{s['version']}" + (f", {len(fragen)} Klärung(en)" if fragen else ""),
             bogen_id=bid)
    return fragen


def spec_entscheiden(con, pid, von, bid, teil, frei, kommentar=None):
    """Der Mensch gibt frei (Gate) – und der Lead, wo das Projekt es erlaubt (spec_frei = lead). Offene Klärungen blockieren
    die Freigabe. Der Verfasser wird benachrichtigt."""
    if von != MENSCH and not (kern.projekt_wahl(con, pid, "spec_frei") == "lead" and kern.ist_lead(con, pid, von)):
        raise kern.AmwFehler("Spezifikationen gibt nur der Entwickler frei" + ("" if kern.projekt_wahl(con, pid, "spec_frei") == "lead"
                             else " (der Lead nur, wenn das Projekt es erlaubt: Einstellung spec_frei = lead)"))
    from . import meilensteine
    b = bogen_zeile(con, pid, bid)
    s = spec(con, bid, teil)
    if s["status"] != "vorgelegt":
        raise kern.AmwFehler(f"{teil} ist nicht vorgelegt (Status {s['status']})")
    if frei and _offene_klaerungen(con, pid, bid, teil):
        raise kern.AmwFehler("erst die offenen Klärungsfragen beantworten: "
                             + ", ".join(f"F{f['id']}" for f in _offene_klaerungen(con, pid, bid, teil)))
    if not frei and not (kommentar or "").strip():
        raise kern.AmwFehler("Zurück nur mit Kommentar, was zu ändern ist")
    with db.schreiben(con):
        con.execute("UPDATE spezifikation SET status = ?, kommentar = ?, freigabe_utc = ?, geaendert_utc = ? WHERE id = ?",
                    ("frei" if frei else "zurueck", kommentar, db.jetzt() if frei else None, db.jetzt(), s["id"]))
        _log(con, pid, von, "spec_frei" if frei else "spec_zurueck", f"{teil} v{s['version']}" + (f": {kommentar}" if kommentar else ""),
             bogen_id=bid)
        an = s["geschrieben_von"] or ",".join(r["kennung"] for r in con.execute(
            "SELECT kennung FROM agent WHERE projekt_id = ? AND rolle = 'lead'", (pid,)))
        if an and an != MENSCH:
            kern._posten(con, pid, von, an, "freigabe" if frei else "korrektur",
                         f"{meilensteine.name(con, bid)} „{b['titel']}“: {teil} {'FREIGEGEBEN' if frei else 'ZURÜCK'}", kommentar)


# --- Abhängigkeiten ------------------------------------------------------------------------------

def _kanten(con):
    """A2145: alle Abhängigkeiten mit dem Status des Vorgängers, {nach: [(vor, art, status)]} in der Reihenfolge der Tabelle – in einer
    Anfrage oder Runde (einmal.merken) nur einmal gelesen statt je Paket. None außerhalb davon und in einer Schreib-Transaktion: dann
    fragen vorgaenger/offene_vorgaenger einzeln wie bisher; jede Änderung macht den Merker leer, Geschriebenes ist sofort sichtbar."""
    if getattr(con, "merker", None) is None or (con.in_transaction and not getattr(con, "schnappschuss", False)):
        return None

    def lesen():
        k = {}
        for r in con.execute("SELECT d.nach, d.vor, d.art, a.status FROM abhaengigkeit d LEFT JOIN aufgabe a ON a.id = d.vor ORDER BY d.rowid"):
            k.setdefault(r[0], []).append((r[1], r[2], r[3]))
        return k
    return einmal.einmal(con, ("abhaengigkeit",), lesen)


def vorgaenger(con, aid):
    k = _kanten(con)
    if k is not None:
        return sorted(v for v, _, _ in k.get(aid, ()))
    return [r[0] for r in con.execute("SELECT vor FROM abhaengigkeit WHERE nach = ? ORDER BY vor", (aid,))]


def offene_vorgaenger(con, aid):
    k = _kanten(con)
    if k is not None:
        return [v for v, art, st in k.get(aid, ()) if art == "FS" and st is not None and st not in ("fertig", "verworfen")]
    return [r[0] for r in con.execute("SELECT d.vor FROM abhaengigkeit d JOIN aufgabe a ON a.id = d.vor WHERE d.nach = ?"
                                      " AND d.art = 'FS' AND a.status NOT IN ('fertig', 'verworfen')", (aid,))]


def _erreichbar(con, start, ziel):
    """Kommt man von start über Nachfolger zu ziel? (Zyklusprüfung)"""
    gesehen, stapel = set(), [start]
    while stapel:
        x = stapel.pop()
        if x == ziel:
            return True
        if x in gesehen:
            continue
        gesehen.add(x)
        stapel += [r[0] for r in con.execute("SELECT nach FROM abhaengigkeit WHERE vor = ?", (x,))]
    return False


def abhaengigkeit_setzen(con, pid, von, nach, vor_liste, art="FS", entfernen=False):
    if not entfernen:                                # A2096: Nacharbeit vor einem Prüfpunkt – seine eigene Kante dorthin weicht
        from . import zwischenpruefung
        zwischenpruefung.nacharbeit(con, pid, nach, vor_liste)
    for v in vor_liste:
        for x in (v, nach):
            if not con.execute("SELECT 1 FROM aufgabe WHERE id = ? AND projekt_id = ?", (x, pid)).fetchone():
                raise kern.AmwFehler(f"A{x} gibt es nicht")
        if v == nach or (not entfernen and _erreichbar(con, nach, v)):
            raise kern.AmwFehler(f"A{v} → A{nach} ergäbe einen Kreis")
    with db.schreiben(con):
        for v in vor_liste:
            if entfernen:
                con.execute("DELETE FROM abhaengigkeit WHERE vor = ? AND nach = ?", (v, nach))
            else:
                con.execute("INSERT OR REPLACE INTO abhaengigkeit (vor, nach, art) VALUES (?, ?, ?)", (v, nach, art))
    if not entfernen:                                # A2096: steht ein Prüfpunkt davor, wartet auch der neue Nachfolger
        from . import zwischenpruefung
        zwischenpruefung.nachziehen(con, pid)


def wellen(con, aids):
    """Schritte in Wellen: Welle 1 hat keine offenen Vorgänger in der Menge, Welle n hängt nur an Wellen < n."""
    menge, stufe = set(aids), {}
    def tiefe(a, pfad=()):
        if a in stufe:
            return stufe[a]
        vor = [v for v in vorgaenger(con, a) if v in menge and v not in pfad]
        stufe[a] = 1 + max((tiefe(v, pfad + (a,)) for v in vor), default=0)
        return stufe[a]
    for a in aids:
        tiefe(a)
    return stufe


# --- Schritte (Aufgaben erweitert) ---------------------------------------------------------------

FELDER = ("bogen_id", "kriterien", "schaetzung_h", "komplexitaet", "verantwortlich", "pruefbefehl", "dateibereich",
          "anforderungen", "auftrag", "rang", "titel", "agent", "pruefer", "zusammenfassung", "groesse", "art")


def _bearbeiter(con, pid, x):
    return kern.bearbeiter(con, pid, x)


def schritt_setzen(con, pid, von, aid=None, titel=None, nach=None, **werte):
    """Neu (aid=None) oder ändern. kriterien: Liste von Texten (neu) – erfüllt-Stand bleibt bei gleichem Text erhalten."""
    if aid is None and werte.get("bogen_id"):
        _lead(con, pid, von, "Schritte in einem Meilenstein planen")
    if "agent" in werte:
        werte["agent"] = _bearbeiter(con, pid, werte["agent"])
        if werte["agent"]:
            from . import herausnehmen                  # A2095
            herausnehmen.zuweisen_pruefen(con, pid, werte["agent"], aid)
    if werte.get("bogen_id") is not None:
        bogen_zeile(con, pid, werte["bogen_id"])
    if werte.get("komplexitaet") is not None and not 1 <= int(werte["komplexitaet"]) <= 10:
        raise kern.AmwFehler("Komplexität 1–10")
    from . import empfehlung                         # Größe und Art (A1611 E2): daraus die Empfehlung Modell/Denkaufwand
    empfehlung.felder_pruefen(werte)
    for v in nach or []:                            # erst prüfen, dann anlegen – kein halber Schritt
        if not con.execute("SELECT 1 FROM aufgabe WHERE id = ? AND projekt_id = ?", (v, pid)).fetchone():
            raise kern.AmwFehler(f"A{v} gibt es nicht (Vorgänger)")
    if aid is None:
        if not (titel or "").strip():
            raise kern.AmwFehler("Titel fehlt")
        with db.schreiben(con):
            aid = db.einfuegen(con, "aufgabe", projekt_id=pid, titel=titel.strip(), angelegt_von=von, angelegt_utc=db.jetzt(),
                               rang=werte.pop("rang", None) or 50)
    alt = con.execute("SELECT * FROM aufgabe WHERE id = ? AND projekt_id = ?", (aid, pid)).fetchone()
    if not alt:
        raise kern.AmwFehler(f"A{aid} gibt es nicht")
    if titel and titel.strip() != alt["titel"]:
        werte["titel"] = titel.strip()
    if werte.get("kriterien") is not None:
        bisher = {k["text"]: k.get("erfuellt", False) for k in _json(alt["kriterien"], [])}
        werte["kriterien"] = json.dumps([{"text": k, "erfuellt": bisher.get(k, False)} for k in werte["kriterien"] if k.strip()],
                                        ensure_ascii=False)
    satz = {k: v for k, v in werte.items() if k in FELDER and v is not None}
    if satz:
        with db.schreiben(con):
            con.execute(f"UPDATE aufgabe SET {', '.join(k + ' = ?' for k in satz)}, geaendert_utc = ? WHERE id = ?",
                        (*satz.values(), db.jetzt(), aid))      # Spaltennamen nur aus FELDER
            if "bogen_id" in satz and satz["bogen_id"] != alt["bogen_id"]:   # Zuwachs je Meilenstein (A1739): wann hineingezogen
                _log(con, pid, von, "aufgabe_bogen", f"{alt['bogen_id'] or '–'} → {satz['bogen_id']}", bogen_id=satz["bogen_id"], aufgabe_id=aid)
                if alt["bogen_id"] is None:                  # A3013 (B4): mit dem Meilenstein wird der Verweis zur Verknüpfung
                    from . import bezug_erben, themen
                    for tid in themen.verweise_protokoll(con, pid, aid).get(aid, []):
                        bezug_erben.arbeitsgang_eintragen(con, aid, tid, von)
    if nach:
        abhaengigkeit_setzen(con, pid, von, aid, nach)
    return aid


def kriterium(con, pid, von, aid, nr, erfuellt=True):
    a = kern._aufgabe_fuer_aenderung(con, pid, von, aid)
    liste = _json(a["kriterien"], [])
    if not 1 <= nr <= len(liste):
        raise kern.AmwFehler(f"A{aid} hat {len(liste)} Kriterien")
    liste[nr - 1]["erfuellt"] = bool(erfuellt)
    with db.schreiben(con):
        con.execute("UPDATE aufgabe SET kriterien = ?, geaendert_utc = ? WHERE id = ?",
                    (json.dumps(liste, ensure_ascii=False), db.jetzt(), aid))
    return liste


def plan_vorlegen(con, pid, von, aid, text):
    a = kern._aufgabe_fuer_aenderung(con, pid, von, aid)
    if not (text or "").strip():
        raise kern.AmwFehler("Plan ist leer")
    with db.schreiben(con):
        con.execute("UPDATE aufgabe SET plan = ?, plan_status = 'vorgelegt', geaendert_utc = ? WHERE id = ?", (text, db.jetzt(), aid))
        _log(con, pid, von, "plan_vorgelegt", a["titel"], bogen_id=a["bogen_id"], aufgabe_id=aid)
        an = a["verantwortlich"] or ",".join(r["kennung"] for r in con.execute(
            "SELECT kennung FROM agent WHERE projekt_id = ? AND rolle = 'lead'", (pid,)))
        if an and an != von:
            kern._posten(con, pid, von, an, "frage", f"Plan für A{aid} zur Freigabe: {a['titel'][:100]}", text, aufgabe_id=aid)


def plan_entscheiden(con, pid, von, aid, frei, kommentar=None):
    _lead(con, pid, von, "Pläne freigeben")
    a = con.execute("SELECT * FROM aufgabe WHERE id = ? AND projekt_id = ?", (aid, pid)).fetchone()
    if not a or a["plan_status"] != "vorgelegt":
        raise kern.AmwFehler(f"A{aid}: kein Plan vorgelegt")
    if not frei and not (kommentar or "").strip():
        raise kern.AmwFehler("Zurück nur mit Kommentar")
    with db.schreiben(con):
        con.execute("UPDATE aufgabe SET plan_status = ?, geaendert_utc = ? WHERE id = ?", ("frei" if frei else "zurueck", db.jetzt(), aid))
        _log(con, pid, von, "plan_frei" if frei else "plan_zurueck", kommentar or a["titel"], bogen_id=a["bogen_id"], aufgabe_id=aid)
        if a["agent"] and a["agent"] != von and a["agent"] != MENSCH:
            kern._posten(con, pid, von, a["agent"], "freigabe" if frei else "korrektur",
                         f"Plan A{aid} {'FREIGEGEBEN – umsetzen' if frei else 'ZURÜCK'}", kommentar, aufgabe_id=aid)


def fertig_im_buendel(con, a, von):
    """A2292: Bei Bündeln ohne Agent (buendel_ausliefern = an) schließt die AMW ein Fenster-Paket mit dem Bündel ab. Ein Agent, der
    es nach dem Grün selbst auf „fertig“ setzt, nähme es aus dem Bündel – abgewiesen, solange der grüne Stand nicht auf main ist.
    Der Mensch und die AMW selbst dürfen weiter."""
    from . import arbeitspaket, buendel_auslieferung, buendel_zusammensetzen as bz
    if von in ("AMW", kern.ENTWICKLER) or not buendel_auslieferung.agenten_aus(con, a["projekt_id"]):
        return
    if arbeitspaket.lesen(con, a["id"]).get("art") == "p":
        return
    p = bz._gruen(con, a["projekt_id"], a["id"])
    if p and p["sha"] and bz.auf_main(kern.projekt_ordner(con, a["projekt_id"]), p["sha"]) is False:
        raise kern.AmwFehler(f"A{a['id']} ist grün (P{p['id']}, {p['zweig']}@{p['sha'][:8]}) und kommt mit dem nächsten Bündel auf main –"
                             " die AMW schließt es dann selbst ab. Bitte nichts weiter tun (Bündeln ohne Agent).")


def pruefe_status(con, a, neu, zusammenfassung=None, kriterien_sperren=True, von=None):
    """Regeln für Bogen-Schritte (von kern.aufgabe_status aufgerufen). Wirft AmwFehler mit dem Grund. Aufgaben ohne Bogen
    bleiben frei – auch die aus alten Textangaben übernommenen Abhängigkeiten sperren sie nicht.
    von (A2292): wer es setzt – bei „fertig“ von einem Agenten gilt fertig_im_buendel (auch ohne Bogen)."""
    if neu == "fertig" and von is not None and kriterien_sperren:
        fertig_im_buendel(con, a, von)
    if not a["bogen_id"]:
        return
    if neu == "laeuft":
        from . import buendel_nachfolger                # A2148: ein Vorgänger gebaut im Bündel hält den Start nicht auf
        offen = buendel_nachfolger.offen(con, a["id"])
        if offen:
            raise kern.AmwFehler(f"A{a['id']} wartet auf " + ", ".join(f"A{x}" for x in offen) + " (Abhängigkeit)")
        if (a["komplexitaet"] or 0) >= PLAN_AB_KOMPLEXITAET and a["plan_status"] != "frei":
            raise kern.AmwFehler(f"A{a['id']} hat Komplexität {a['komplexitaet']} – erst Plan vorlegen und freigeben lassen"
                                 f" (amw aufgabe plan {a['id']} --text …)")
    if neu == "fertig":
        offen = [k["text"] for k in _json(a["kriterien"], []) if not k.get("erfuellt")]
        if offen and kriterien_sperren:
            raise kern.AmwFehler(f"A{a['id']}: Kriterien nicht erfüllt: " + " | ".join(offen[:5])
                                 + f" (amw aufgabe kriterium {a['id']} <nr>)")
        if not (zusammenfassung or a["zusammenfassung"] or "").strip():
            raise kern.AmwFehler(f"A{a['id']}: Schritte eines Meilensteins brauchen beim Abschluss --zusammenfassung")


def naechster(con, pid, von, nehmen=False):
    """Nächster bereiter Schritt für von: eigene oder freie, aktiver Bogen zuerst (nach Bogen-Nr), dann Rang.
    nehmen=True übernimmt ihn in derselben Transaktion (Bearbeiter = von, Status läuft)."""
    if nehmen and kern.halt_gilt(con, pid, von):
        raise kern.AmwFehler("HALT gilt – keine neuen Schritte")
    from . import arbeitspaket, buendel_nachfolger, herausnehmen, wartegrund   # A2095, A2148, A2318
    if t := herausnehmen.sperrtext(con, pid, von):
        raise kern.AmwFehler(t)
    from . import reihenfolge                            # A2669: dieselbe Auswahl, die Ablauf-Ordnung gilt auch hier
    with db.schreiben(con) if nehmen else _nichts():
        merkmale = kern.merkmale(con, pid)               # A2562: Prio wie in reihenfolge.berechnen – sofort zuerst, irgendwann zuletzt
        for a in reihenfolge.nachziehen(con, pid, sorted(con.execute(
                "SELECT a.* FROM aufgabe a LEFT JOIN bogen b ON b.id = a.bogen_id WHERE a.projekt_id = ? AND a.status = 'wartet'"
                " AND a.einstufung IN ('aktiv', 'keine_prio') AND (a.agent = ? OR a.agent IS NULL OR a.agent = '')"
                " AND (b.id IS NULL OR b.status = 'aktiv')"
                " ORDER BY (b.id IS NULL), b.nr, (a.agent IS NULL), a.rang, a.id", (pid, von)).fetchall(),
                key=lambda a: reihenfolge.prio_rang(merkmale, a["id"]))):
            if buendel_nachfolger.offen(con, a["id"]):      # A2148
                continue
            if arbeitspaket.lesen(con, a["id"])["art"] == "p" or wartegrund.offene(con, a["id"]):
                continue                                 # A2318: p-Pakete laufen nur headless; ein offener Wartegrund hält das Paket an
            if nehmen:
                if (a["komplexitaet"] or 0) >= PLAN_AB_KOMPLEXITAET and a["plan_status"] != "frei":
                    con.execute("UPDATE aufgabe SET agent = ?, geaendert_utc = ? WHERE id = ?", (von, db.jetzt(), a["id"]))
                    return dict(a) | {"agent": von, "hinweis": "Komplexität ≥ 7: erst Plan vorlegen (amw aufgabe plan)"}
                t = db.jetzt()
                con.execute("UPDATE aufgabe SET agent = ?, status = 'laeuft', begonnen_utc = coalesce(begonnen_utc, ?),"
                            " geaendert_utc = ? WHERE id = ? AND status = 'wartet'", (von, t, t, a["id"]))
                _log(con, pid, von, "schritt_genommen", a["titel"], bogen_id=a["bogen_id"], aufgabe_id=a["id"])
                return dict(a) | {"agent": von, "status": "laeuft"}
            return dict(a)
    return None


class _nichts:
    def __enter__(self):
        return None

    def __exit__(self, *a):
        return False


# --- Risiken -------------------------------------------------------------------------------------

def risiko_setzen(con, pid, von, rid=None, **werte):
    if rid is None and not (werte.get("titel") or "").strip():
        raise kern.AmwFehler("Titel fehlt")
    for k in ("wahrscheinlichkeit", "auswirkung"):
        if werte.get(k) is not None and not 1 <= int(werte[k]) <= 5:
            raise kern.AmwFehler(f"{k} 1–5")
    if werte.get("strategie") and werte["strategie"] not in STRATEGIEN:
        raise kern.AmwFehler("Strategie: " + ", ".join(STRATEGIEN))
    if werte.get("status") and werte["status"] not in ("offen", "eingetreten", "erledigt"):
        raise kern.AmwFehler("Status: offen | eingetreten | erledigt")
    erlaubt = ("titel", "ursache", "wirkung", "wahrscheinlichkeit", "auswirkung", "strategie", "massnahme", "verantwortlich",
               "ausloeser", "status", "bogen_id")
    satz = {k: v for k, v in werte.items() if k in erlaubt and v is not None}
    with db.schreiben(con):
        if rid is None:
            rid = db.einfuegen(con, "risiko", projekt_id=pid, angelegt_von=von, angelegt_utc=db.jetzt(), **satz)
            _log(con, pid, von, "risiko_neu", satz.get("titel"), bogen_id=satz.get("bogen_id"))
        elif satz:
            if not con.execute("SELECT 1 FROM risiko WHERE id = ? AND projekt_id = ?", (rid, pid)).fetchone():
                raise kern.AmwFehler(f"Risiko {rid} gibt es nicht")
            con.execute(f"UPDATE risiko SET {', '.join(k + ' = ?' for k in satz)}, geaendert_utc = ? WHERE id = ?",
                        (*satz.values(), db.jetzt(), rid))
            if satz.get("status"):
                _log(con, pid, von, "risiko_status", f"Risiko {rid} → {satz['status']}")
    return rid


def risiken(con, pid):
    return [dict(r) | {"wert": r["wahrscheinlichkeit"] * r["auswirkung"]} for r in con.execute(
        "SELECT * FROM risiko WHERE projekt_id = ? ORDER BY status = 'erledigt', wahrscheinlichkeit * auswirkung DESC, id", (pid,))]


# --- Prognose (Monte Carlo) ----------------------------------------------------------------------

def durchsatz(con, pid, bearbeiter, tage=14, heute=None, ohne=None):
    """Erledigte Schritte je Tag der letzten `tage` Tage einschließlich heute (Liste). Ohne jede Erledigung: einer in der
    ganzen Zeit (sonst stünde die Prognose für immer still). ohne: Tage (JJJJ-MM-TT), an denen nicht gearbeitet werden
    konnte (Wochenlimit aufgebraucht) – sie fallen aus der Liste; bleibt kein Tag übrig, gelten alle."""
    heute = heute or datetime.date.today()
    ab = (heute - datetime.timedelta(days=tage - 1)).isoformat()
    zaehler = {}
    sql = ("SELECT substr(fertig_utc, 1, 10) AS tag, count(*) AS n FROM aufgabe WHERE projekt_id = ? AND status = 'fertig'"
           " AND fertig_utc >= ?" + (" AND agent = ?" if bearbeiter else "") + " GROUP BY tag")
    for r in con.execute(sql, (pid, ab, bearbeiter) if bearbeiter else (pid, ab)):
        zaehler[r["tag"]] = r["n"]
    alle = [(heute - datetime.timedelta(days=i)).isoformat() for i in range(tage)]
    gilt = [t for t in alle if t not in (ohne or ())] or alle
    liste = [zaehler.get(t, 0) for t in gilt]
    return liste if sum(liste) else [0] * (len(liste) - 1) + [1]


def _quantil(werte, q):
    s = sorted(werte)
    return s[min(len(s) - 1, int(q * len(s)))]


AUSLIEFERUNG_S = 86400          # A2161: ohne Messung gilt ein Tag von „abgegeben“ bis „gemergt“
AUSLIEFERUNG_TAGE = 30          # so weit zurück zählen ausgelieferte Pakete für den Median
AUSLIEFERUNG_N = 50             # höchstens so viele (die jüngsten)


def _utc(d):
    return d.astimezone(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _platz(n):
    return ",".join("?" * n)


def _t(x):
    try:
        return db.utc_lesen(x) if x else None
    except ValueError:
        return None


def auslieferung_s(con, pid, jetzt=None):
    """A2161: Median „abgegeben → gemergt“ der zuletzt ausgelieferten Pakete in Sekunden (wie messung.zeiten abgabe_s: Ende = gemergt
    bzw. fertig, Abgabe = abgegeben bzw. erste Prüfbitte, nie vor dem Beginn); ohne einen Messwert AUSLIEFERUNG_S. A2261: mit festen
    zwei Abfragen für alle diese Pakete statt messung.zeiten je Paket, in einer Anfrage (einmal.merken) nur einmal je Minute."""
    jetzt = jetzt or datetime.datetime.now(datetime.timezone.utc)
    return einmal.einmal(con, ("auslieferung_s", pid, _utc(jetzt)[:16]), lambda: _auslieferung_s(con, pid, jetzt))


def _auslieferung_s(con, pid, jetzt):
    import statistics
    rows = con.execute("SELECT id, begonnen_utc, fertig_utc, (SELECT min(angefragt_utc) FROM pruefung p WHERE p.aufgabe_id = aufgabe.id) AS erste"
                       " FROM aufgabe WHERE projekt_id = ? AND status = 'fertig' AND begonnen_utc IS NOT NULL"
                       " AND fertig_utc >= ? AND fertig_utc <= ? ORDER BY fertig_utc DESC, id DESC LIMIT ?",
                       (pid, _utc(jetzt - datetime.timedelta(days=AUSLIEFERUNG_TAGE)), _utc(jetzt), AUSLIEFERUNG_N)).fetchall()
    if not rows:
        return AUSLIEFERUNG_S
    ids = [r["id"] for r in rows]
    zp = {}                                              # wie arbeitspaket.zeitpunkte: erstes Erreichen eines Zustands (nur p-Pakete)
    for r in con.execute(f"SELECT e.aufgabe_id, e.zeit_utc, e.text FROM plan_ereignis e WHERE e.art = 'paket_zustand' AND e.aufgabe_id IN"
                         f" ({_platz(len(ids))}) AND EXISTS (SELECT 1 FROM paket k WHERE k.aufgabe_id = e.aufgabe_id AND k.art = 'p')"
                         " ORDER BY e.id", ids):
        neu = (r["text"] or "").partition(": ")[0].partition(" → ")[2]
        zp.setdefault(r["aufgabe_id"], {}).setdefault(neu, r["zeit_utc"])
    erste = {r["id"]: r["erste"] for r in rows}
    werte = []
    for r in rows:
        z = zp.get(r["id"], {})
        beginn = _t(z.get("laeuft") or r["begonnen_utc"])
        ende = _t(z.get("gemergt") or r["fertig_utc"]) or jetzt
        p = _t(z.get("abgegeben") or erste.get(r["id"]))
        abgabe = max(p, beginn) if p and beginn else None
        if abgabe and ende > abgabe and round((ende - abgabe).total_seconds()) > 0:
            werte.append(round((ende - abgabe).total_seconds()))
    return statistics.median(werte) if werte else AUSLIEFERUNG_S


GEBAUT_SPALTEN = (", (SELECT p.ergebnis FROM pruefung p WHERE p.aufgabe_id = a.id ORDER BY p.id DESC LIMIT 1) AS p_ergebnis"
                  ", (SELECT p.angefragt_utc FROM pruefung p WHERE p.aufgabe_id = a.id ORDER BY p.id DESC LIMIT 1) AS p_angefragt"
                  ", (SELECT group_concat(l.id) FROM lauf l WHERE l.aufgabe_id = a.id AND l.status != 'abgebrochen') AS p_laeufe")


def _gebaut_daten(con, pid, zeilen=None):
    """A2261: was gebaut_wartet je Paket braucht, für alle Pakete des Projekts: offene Wartegründe {aid: [Zeilen]}, jüngste Prüfung
    {aid: Zeile}, Läufe {(lauf, aid)} (nicht abgebrochen). Mit zeilen (Abfrage der Pakete mit GEBAUT_SPALTEN): Prüfung und Läufe aus
    diesen Spalten, Wartegründe aus dem Merker der Anfrage (wartegrund._offene_alle) – ohne eigene Abfrage. Sonst drei Abfragen."""
    if zeilen is None:
        return einmal.einmal(con, ("gebaut_daten", pid), lambda: _gebaut_lesen(con, pid))
    from . import wartegrund
    gruende = wartegrund._offene_alle(con)
    if gruende is None:
        gruende = _gebaut_lesen(con, pid, nur_gruende=True)
    pruefung, laeufe = {}, set()
    for z in zeilen:
        if z["p_ergebnis"] is not None or z["p_angefragt"] is not None:
            pruefung[z["id"]] = {"ergebnis": z["p_ergebnis"], "angefragt_utc": z["p_angefragt"]}
        laeufe |= {(int(x), z["id"]) for x in str(z["p_laeufe"] or "").split(",") if x}
    return gruende, pruefung, laeufe


def _gebaut_lesen(con, pid, nur_gruende=False):
    gruende = {}
    for g in con.execute("SELECT w.* FROM wartegrund w JOIN aufgabe a ON a.id = w.aufgabe_id WHERE a.projekt_id = ? AND w.erledigt_utc IS NULL"
                         " ORDER BY w.id", (pid,)):
        gruende.setdefault(g["aufgabe_id"], []).append(g)
    if nur_gruende:
        return gruende
    pruefung = {}
    for p in con.execute("SELECT aufgabe_id, ergebnis, angefragt_utc FROM pruefung WHERE projekt_id = ? AND aufgabe_id IS NOT NULL"
                         " ORDER BY id DESC", (pid,)):
        pruefung.setdefault(p["aufgabe_id"], p)
    laeufe = {(r[0], r[1]) for r in con.execute("SELECT id, aufgabe_id FROM lauf WHERE projekt_id = ? AND aufgabe_id IS NOT NULL"
                                                " AND status != 'abgebrochen'", (pid,))}
    return gruende, pruefung, laeufe


def gebaut_wartet(con, aid, daten=None, zeile=None):
    """A2161: Ist das Paket fertig gebaut und wartet nur noch auf Prüfung, Stapel/Bündel oder den Lauf auf seinem Stand? Dann braucht es
    keine Arbeit seines Bauers mehr. Voraussetzung: es läuft nicht, jeder offene Grund gibt den Agenten frei (Prüfung, Stapel, Lauf –
    keine Antwort, kein anderes Paket) und es gibt einen Beleg für den gebauten Stand: ein Grund Prüfung oder Stapel (auch stapel:buendel),
    die jüngste Prüfbitte offen oder grün, oder ein Lauf dieses Pakets. Rückgabe {"art": pruefung|buendel|lauf, "seit_utc"} oder None.
    A2261: daten (_gebaut_daten) und zeile (status, wartet_auf, geaendert_utc) vorgeladen – dann keine Abfrage je Paket."""
    from . import wartegrund
    a = zeile or con.execute("SELECT status, wartet_auf, geaendert_utc, projekt_id FROM aufgabe WHERE id = ?", (aid,)).fetchone()
    if not a or a["status"] not in ("wartet", "blockiert"):
        return None
    if daten is None:
        daten = (
            {aid: wartegrund.offene(con, aid)},
            {aid: p} if (p := con.execute("SELECT ergebnis, angefragt_utc FROM pruefung WHERE aufgabe_id = ? ORDER BY id DESC LIMIT 1",
                                          (aid,)).fetchone()) else {},
            {(r[0], aid) for r in con.execute("SELECT id FROM lauf WHERE aufgabe_id = ? AND status != 'abgebrochen'", (aid,))})
    offene, pruefungen, laeufe = daten
    gruende = [(g["art"], g["bezug"], g["angelegt_utc"]) for g in offene.get(aid, ())]
    if not gruende and (a["wartet_auf"] or "").strip():
        gruende = [(None, a["wartet_auf"], a["geaendert_utc"])]
    sorten, eigener_lauf, seit = set(), False, []
    for art, bezug, angelegt in gruende:
        s = wartegrund.sorte(art, bezug, bezug)
        if s not in wartegrund.FREIGEBEND:
            return None                                  # wartet auf eine Antwort oder ein anderes Paket: noch nicht gebaut
        if art is None:
            continue                                     # ein Freitext hält höchstens auf – als Beleg für den gebauten Stand reicht er nicht
        sorten.add(s)
        seit.append(angelegt or "")
        m = re.fullmatch(r"L(\d+)", bezug or "") if art == "lauf" else None
        if m and (int(m.group(1)), aid) in laeufe:
            eigener_lauf = True
    p = pruefungen.get(aid)
    pruefbitte = p is not None and p["ergebnis"] in ("offen", "gruen")
    if "wartet_stapel" in sorten:
        art = "buendel"
    elif "wartet_pruefung" in sorten or pruefbitte:
        art = "pruefung"
    elif eigener_lauf:
        art = "lauf"
    else:
        return None
    zeit = p["angefragt_utc"] if p and pruefbitte else min((x for x in seit if x), default=None)
    return {"art": art, "seit_utc": zeit}


def _coder(con, pid):
    """A2161: Agenten, die ein nicht zugeteiltes Paket übernehmen können – im Projekt, an, nicht entfernt; nicht Lead, Co-Entwickler
    oder der Mensch (Reihenfolge wie angelegt); in einer Anfrage (einmal.merken) nur einmal gelesen (A2261)."""
    def lesen():                                         # eine Abfrage: Leads schließt die Rolle aus, den Co-Entwickler die Einstellung
        zeilen = con.execute(
            "SELECT kennung, (SELECT einstellungen FROM projekt WHERE id = ?) AS einstellungen FROM agent WHERE projekt_id = ?"
            " AND entfernt_utc IS NULL AND soll = 'an' AND coalesce(rolle, '') != 'lead' ORDER BY id", (pid, pid)).fetchall()
        if not zeilen:
            return []
        try:                                             # wie kern.co_entwickler
            co = str(json.loads(zeilen[0]["einstellungen"] or "{}").get("co_entwickler") or "").strip() or None
        except ValueError:
            co = None
        weg = {co, MENSCH}
        return [r["kennung"] for r in zeilen if r["kennung"] not in weg]
    return list(einmal.einmal(con, ("coder", pid), lesen))


def prognose(con, pid, laeufe=1000, heute=None, zufall=None, jetzt=None):
    """{"schritte": {aid: {"p50","p85","bearbeiter"}}, "boegen": {bid: {"start","p50","p85","ampel"}}} – Daten als JJJJ-MM-TT;
    start = Median des Tages, an dem der erste offene Schritt des Bogens beginnt (Bearbeiter frei, Vorgänger fertig).
    Je Bearbeiter (Agent, Mensch, „frei“ = Team) eine Warteschlange in Planreihenfolge; je Lauf zieht jeder Tag einen
    zufälligen Tageswert aus seinem Durchsatz; ein Schritt endet nie vor seinen Vorgängern. Pause des Projekts (A2138, in ganzen Tagen):
    bis zu ihrem Ende beginnt kein Schritt, Laufendes läuft zu Ende; ohne Ende gelten die Daten „frühestens“ (wartet_auf „Pause“).
    A2161: Ein gebautes Paket (gebaut_wartet) steht in keiner Schlange – es belegt seinen Bauer nicht und endet nach der Restzeit bis
    zur Auslieferung (Median „abgegeben → gemergt“, auslieferung_s, abzüglich der Zeit seit der Abgabe; schritte[…]["gebaut"]).
    Nicht zugeteilte Pakete warten auf den nächsten freien Coder (_coder) und laufen mit dessen Durchsatz; ohne Coder wie bisher
    mit dem Team-Durchsatz. jetzt: Uhr für die Restzeit (Vorgabe: jetzt, mit gedachtem heute dessen Mittag UTC)."""
    echt = heute is None                               # die Pause durch das Wochenlimit gilt ab jetzt – nicht für ein gedachtes Heute
    heute = heute or datetime.date.today()
    if jetzt is None:
        jetzt = (datetime.datetime.now(datetime.timezone.utc) if echt
                 else datetime.datetime.combine(heute, datetime.time(12), datetime.timezone.utc))
    zufall = zufall or random.Random(42)
    offen = con.execute(
        "SELECT a.id, a.agent, a.bogen_id, a.status, a.wartet_auf, a.geaendert_utc" + GEBAUT_SPALTEN +
        " FROM aufgabe a LEFT JOIN bogen b ON b.id = a.bogen_id WHERE a.projekt_id = ?"
        " AND a.status IN ('wartet', 'laeuft', 'blockiert') AND a.einstufung IN ('aktiv', 'keine_prio') AND a.bogen_id IS NOT NULL"
        " AND b.status IN ('geplant', 'aktiv') ORDER BY b.status != 'aktiv', b.nr, a.status != 'laeuft', a.rang, a.id", (pid,)).fetchall()   # A2949: zurückgestellt zählt hier nicht (Prognose)
    if not offen:
        return {"schritte": {}, "boegen": {}}
    from . import reihenfolge                            # A1941 (K5): Warteschlangen in der berechneten Reihenfolge
    platz = reihenfolge.plaetze(con, pid)
    offen = sorted(offen, key=lambda a: (platz.get(a["id"], 10 ** 9), a["id"]))
    laufend = {a["id"] for a in offen if a["status"] == "laeuft"}
    daten = _gebaut_daten(con, pid, offen)              # A2261: aus den Spalten dieser Abfrage, keine Abfrage je Paket
    gebaut = {a["id"]: g for a in offen if a["status"] != "laeuft" and (g := gebaut_wartet(con, a["id"], daten, a))}   # A2161
    restzeit = {}
    if gebaut:
        median = auslieferung_s(con, pid, jetzt)
        for i, g in gebaut.items():
            try:
                seit = (jetzt - db.utc_lesen(g["seit_utc"])).total_seconds() if g["seit_utc"] else 0
            except ValueError:
                seit = 0
            restzeit[i] = max(1, -(-int(max(0.0, median - max(0.0, seit))) // 86400))     # ganze Tage, frühestens morgen
    pool = [a["id"] for a in offen if not a["agent"] and a["id"] not in gebaut and a["id"] not in laufend]
    coder = _coder(con, pid) if pool else []
    if not coder:
        pool = []                                        # niemand, der übernimmt: der Team-Durchsatz wie bisher
    schlangen = {}
    for a in offen:
        if a["id"] not in gebaut and a["id"] not in pool:
            schlangen.setdefault(a["agent"] or "", []).append(a["id"])
    from . import tokenprognose                        # Tage ohne Kontingent zählen nicht – die Pause steht eigens am Datum
    ohne = tokenprognose.pausentage_aus(con)
    raten = {b: durchsatz(con, pid, b or None, heute=heute, ohne=ohne) for b in [*schlangen, *(c for c in coder if c not in schlangen)]}
    ids = [a["id"] for a in offen]
    vor = {i: [v for v in vorgaenger(con, i) if v in set(ids)] for i in ids}
    ende = {i: [] for i in ids}
    beginn = {i: [] for i in ids}
    from . import zeitplan                             # A2138: Tage bis zum Ende der Pause – davor beginnt kein Schritt
    pause_an, pause_ende = zeitplan.pause_lage(con, pid)
    pause = max(0, (pause_ende.astimezone().date() - heute).days) if pause_ende else 0
    letzter = pause + 3650
    spaeter = lambda i, v: pause if i in laufend and v not in laufend else 0   # die Pause hält den Vorgänger auf, nicht das Laufende dahinter
    for _ in range(laeufe):
        tag, ab, stand = {}, {}, {}
        for b, schlange in schlangen.items():
            d, rest, frei, uebrig = 0, list(schlange), 0, 0
            while rest and d < letzter:
                if d < pause and laufend.isdisjoint(rest):
                    d = pause                                     # nichts läuft mehr: weiter geht es nach der Pause
                d += 1
                n = zufall.choice(raten[b])
                for k in range(n):
                    x = next((y for y in rest if d > pause or y in laufend), None)
                    if x is not None:
                        rest.remove(x)
                        tag[x], ab[x], frei = d, frei if x in laufend else max(frei, pause), d   # beginnt, wenn der Bearbeiter frei wird
                    elif not rest:
                        uebrig = n - k                            # A2161: was an diesem Tag noch ginge, nimmt ein freies Paket
                        break
            for x in rest:
                tag[x], ab[x] = letzter, letzter
            stand[b] = (letzter, 0) if rest else (frei, uebrig)
        frueh = lambda k: (lambda f, u: f if u and f > pause else max(f, pause) + 1)(*stand.get(k, (0, 0)))   # frühester Tag, an dem k eins abschließt
        for x in pool:                                   # A2161: der nächste freie Coder übernimmt – nicht pauschal morgen
            c = min(coder, key=frueh)
            f, u = stand.get(c, (0, 0))
            if u and f > pause:
                tag[x], ab[x], stand[c] = f, f, (f, u - 1)
                continue
            d, n = max(f, pause), 0
            while d < letzter:
                d += 1
                n = zufall.choice(raten[c])
                if n:
                    break
            tag[x], ab[x], stand[c] = d, max(f, pause), (d, max(0, n - 1))
        for x, t in restzeit.items():                    # A2161: gebaut – nur noch die Auslieferung
            tag[x], ab[x] = t, 0
        for i in ids:                                    # Vorgänger: nie vor ihnen fertig (Reihenfolge der Liste genügt meist)
            for _ in range(2):
                if vor[i]:
                    frueh = max(tag[v] - spaeter(i, v) for v in vor[i])
                    tag[i] = max(tag[i], frueh + 1)
                    ab[i] = max(ab[i], frueh)
        for i in ids:
            ende[i].append(tag[i])
            beginn[i].append(ab[i])
    datum = lambda d: (heute + datetime.timedelta(days=d)).isoformat()
    schritte = {i: {"p50": datum(_quantil(ende[i], .5)), "p85": datum(_quantil(ende[i], .85)),
                    "bearbeiter": next(a["agent"] for a in offen if a["id"] == i) or ""} | ({"gebaut": gebaut[i]["art"]} if i in gebaut else {})
                for i in ids}
    boegen_p = {}
    for a in offen:
        boegen_p.setdefault(a["bogen_id"], []).append(a["id"])
    aus_b = {}
    for bid, liste in boegen_p.items():
        laeufe_max = [max(ende[i][k] for i in liste) for k in range(laeufe)]
        p50, p85 = datum(_quantil(laeufe_max, .5)), datum(_quantil(laeufe_max, .85))
        start = datum(_quantil([min(beginn[i][k] for i in liste) for k in range(laeufe)], .5))
        ziel = con.execute("SELECT zieldatum FROM bogen WHERE id = ?", (bid,)).fetchone()[0]
        ampel = None if not ziel else "gruen" if p85 <= ziel else "gelb" if p50 <= ziel else "rot"
        aus_b[bid] = {"start": start, "p50": p50, "p85": p85, "ampel": ampel}
    aus = {"schritte": schritte, "boegen": aus_b}
    from . import zwischenpruefung                     # A2096: hinter einem Prüfpunkt ist die Zeit unbekannt – die Daten gelten dann „frühestens“
    hinter = zwischenpruefung.dahinter(con, pid)
    name = kern.entwickler_name(con, pid) if hinter else None
    ruht = set(ids) - laufend if pause_an and pause_ende is None else set()   # A2138: ebenso in einer Pause ohne Ende – der Prüfpunkt geht vor
    for menge, text in ((ruht, zeitplan.PAUSE), (hinter, name)):
        for i in ids:
            if i in menge:
                schritte[i]["wartet_auf"] = text
        for bid, liste in boegen_p.items():
            if any(i in menge for i in liste):
                aus_b[bid]["wartet_auf"] = text
    if echt:
        tokenprognose.einrechnen(con, aus)
    return aus


# --- Plan-Check (Lückenprüfung) und Status -------------------------------------------------------

# Plan-Check: wie Jira Plans („Warnungen“: Art, Grund, betroffene Einträge) und MS Project („Task Inspector“: Problem,
# Ursache, Abhilfe) – je Befund: was los ist, was es bedeutet, was zu tun ist und wer. Warnungen und Hinweise lassen
# sich mit Begründung bewusst akzeptieren (plan_ereignis check_akzeptiert/check_wieder, letzter Eintrag gilt).
# Je Art: Stufe, wer handelt (lead | du), wohin die Workbench springt, Texte de/en (Titel, Bedeutung, Abhilfe).
CHECKS = {
    "kein_ziel": ("fehler", "du", "leitbild", {
        "de": ("Kein Projektziel im Leitbild",
               "Ohne Ziel gibt es keinen Maßstab: Meilensteine, Nicht-Ziele und Abnahmen lassen sich nicht dagegen prüfen, Agenten wissen nicht, wofür sie bauen.",
               "Im Leitbild das Ziel in einem prüfbaren Satz eintragen (was ist am Ende anders?)."),
        "en": ("No project goal in the charter",
               "Without a goal there is no yardstick: milestones, non-goals and acceptance can't be checked against it, agents don't know what they build for.",
               "Enter the goal in the charter as one testable sentence (what is different at the end?).")}),
    "keine_nicht_ziele": ("warnung", "du", "leitbild", {
        "de": ("Keine Nicht-Ziele",
               "Agenten bauen gern mehr als verlangt. Nicht-Ziele sind die Grenze, auf die sie und der Lead sich berufen können.",
               "Im Leitbild 2–5 Dinge eintragen, die ausdrücklich nicht gemacht werden."),
        "en": ("No non-goals",
               "Agents tend to build more than asked. Non-goals are the boundary they and the lead can point to.",
               "Add 2–5 things to the charter that are explicitly out of scope.")}),
    "keine_dod": ("warnung", "du", "leitbild", {
        "de": ("Keine Definition of Done",
               "Ohne gemeinsame Definition entscheidet jeder Agent selbst, wann etwas „fertig“ ist – Prüfungen und Abnahmen werden beliebig.",
               "Im Leitbild festlegen, was für jeden Schritt gilt (z. B. Tests grün, geprüft, Zusammenfassung geschrieben)."),
        "en": ("No definition of done",
               "Without a shared definition every agent decides on its own when something is “done” – reviews and acceptance become arbitrary.",
               "Define in the charter what applies to every step (e.g. tests green, reviewed, summary written).")}),
    "ohne_version": ("fehler", "lead", "versionen", {
        "de": ("Noch keine Version eingetragen",
               "In diesem Projekt sind Versionen Pflicht. Ohne eingetragene Version weiß niemand, was ausgeliefert ist; Versionshinweise und Meilensteine haben keinen Bezugspunkt.",
               "Die aktuelle Version eintragen: amw release version --version {vorschlag} --titel … (Lead oder Mensch)."),
        "en": ("No version recorded yet",
               "Versions are mandatory in this project. Without a recorded version nobody knows what has been shipped; release notes and milestones have no reference point.",
               "Record the current version: amw release version --version {vorschlag} --titel … (lead or human).")}),
    "ohne_version_hinweis": ("hinweis", "lead", "versionen", {
        "de": ("Noch keine Version eingetragen",
               "Versionen sind empfohlen: Mit ihnen sieht jeder, was ausgeliefert ist, und die Versionshinweise ordnen sich danach.",
               "Die aktuelle Version eintragen: amw release version --version {vorschlag} --titel … – oder Versionen in den Projekt-Einstellungen ausschalten."),
        "en": ("No version recorded yet",
               "Versions are recommended: they show everyone what has been shipped, and release notes are grouped by them.",
               "Record the current version: amw release version --version {vorschlag} --titel … – or switch versions off in the project settings.")}),
    "unveroeffentlicht": ("warnung", "lead", "versionen", {
        "de": ("{n} fertige Aufgaben seit {tage} Tagen ohne Version",
               "Seit der letzten Version ({letzte}) ist Fertiges liegen geblieben, das ältere seit {seit}. Ausgeliefert oder nicht – die Liste weiß es nicht.",
               "Ausliefern und die Version eintragen (als Nächstes passt {vorschlag}) – oder, wenn bewusst gewartet wird, akzeptieren."),
        "en": ("{n} finished tasks for {tage} days without a version",
               "Since the last version ({letzte}) finished work has piled up, the oldest since {seit}. Shipped or not – the list cannot tell.",
               "Ship and record the version (next fits {vorschlag}) – or, if waiting on purpose, accept.")}),
    "keine_boegen": ("hinweis", "lead", "zeitleiste", {
        "de": ("Noch keine Meilensteine",
               "Ohne Meilensteine (Etappen) gibt es keine Prognose, keine Zeitleiste und keinen Rückblick.",
               "Den Plan in Etappen mit Ziel, Abnahme und Zieldatum gliedern („Neuer Meilenstein“)."),
        "en": ("No milestones yet",
               "Without milestones there is no forecast, no timeline and no retrospective.",
               "Split the plan into milestones with goal, acceptance and target date (“New milestone”).")}),
    "bogen_ohne_abnahme": ("fehler", "lead", "bogen", {
        "de": ("Meilenstein {b} „{titel}“ hat kein Abnahmekriterium",
               "Niemand kann sagen, wann der Meilenstein fertig ist – das Abschließen wird Bauchgefühl, und Agenten arbeiten ins Offene.",
               "Im Meilenstein eine prüfbare Abnahme eintragen (wer prüft was, woran sieht man es)."),
        "en": ("Milestone {b} “{titel}” has no acceptance criterion",
               "Nobody can tell when the milestone is done – closing it becomes gut feeling and agents work open-ended.",
               "Add a testable acceptance to the milestone (who checks what, how can it be seen).")}),
    "bogen_ohne_zieldatum": ("warnung", "du", "bogen", {
        "de": ("Meilenstein {b} „{titel}“ hat kein Zieldatum",
               "Die Prognose läuft ({p50} – {p85}), aber es gibt keinen Termin zum Vergleichen: die Termin-Ampel bleibt grau, Verzug fällt niemandem auf.",
               "Ein Zieldatum setzen – realistisch ist der P85-Wert der Prognose. Ist der Meilenstein bewusst ohne Termin, akzeptieren."),
        "en": ("Milestone {b} “{titel}” has no target date",
               "The forecast runs ({p50} – {p85}), but there is no date to compare with: the schedule light stays grey and nobody notices a slip.",
               "Set a target date – the forecast's P85 is realistic. If the milestone deliberately has no date, accept.")}),
    "prognose_rot": ("fehler", "du", "bogen", {
        "de": ("Meilenstein {b} „{titel}“ wird voraussichtlich zu spät fertig",
               "Schon die mittlere Prognose ({p50}) liegt nach dem Zieldatum {ziel}: wahrscheinlicher verspätet als pünktlich.",
               "Entscheiden: Umfang kürzen, Schritte auf mehr Agenten verteilen oder das Zieldatum mit Grund verschieben (die Baseline bleibt sichtbar)."),
        "en": ("Milestone {b} “{titel}” is likely to finish late",
               "Even the median forecast ({p50}) is after the target date {ziel}: more likely late than on time.",
               "Decide: cut scope, spread steps over more agents or move the target date with a reason (the baseline stays visible).")}),
    "prognose_gelb": ("warnung", "du", "bogen", {
        "de": ("Meilenstein {b} „{titel}“: Termin wackelt",
               "Der Termin {ziel} ist nur zu 50–85 % zu halten (sicher erst {p85}). Kleine Störungen reichen für Verzug.",
               "Beobachten; wenn es wichtig ist: Puffer schaffen (Umfang, Reihenfolge, Bearbeiter)."),
        "en": ("Milestone {b} “{titel}”: date at risk",
               "The date {ziel} holds only with 50–85 % (safe from {p85}). Small disruptions are enough for a slip.",
               "Keep an eye on it; if it matters: create buffer (scope, order, assignees).")}),
    "anforderung_ungedeckt": ("warnung", "lead", "spec_anforderungen", {
        "de": ("Meilenstein {b}: {n} Anforderung(en) ohne Schritt – {liste}",
               "Für diese Anforderungen ist nach heutigem Plan keine Arbeit vorgesehen. Die Abnahme des Meilensteins würde daran scheitern.",
               "Schritte dafür anlegen oder vorhandenen Schritten zuordnen (amw aufgabe aendern <Nr> --anforderungen R1,R2). Fällt eine weg: Anforderungen ändern."),
        "en": ("Milestone {b}: {n} requirement(s) without a step – {liste}",
               "Today's plan has no work for these requirements. Accepting the milestone would fail on them.",
               "Create steps for them or assign them to existing steps (amw aufgabe aendern <no> --anforderungen R1,R2). If one is dropped: change the requirements.")}),
    "schritt_ohne_kriterien": ("warnung", "lead", "schritt", {
        "de": ("A{a} „{titel}“ hat keine Abnahmekriterien",
               "Der Bearbeiter weiß nicht genau, wann er fertig ist, der Prüfer hat keinen Maßstab – typische Quelle für Nacharbeit.",
               "2–4 prüfbare Kriterien ergänzen (amw aufgabe aendern {a} --kriterium … --kriterium …)."),
        "en": ("A{a} “{titel}” has no acceptance criteria",
               "The assignee doesn't know exactly when it's done, the reviewer has no yardstick – a typical source of rework.",
               "Add 2–4 testable criteria (amw aufgabe aendern {a} --kriterium … --kriterium …).")}),
    "schritt_ohne_bearbeiter": ("hinweis", "lead", "schritt", {
        "de": ("A{a} „{titel}“ hat keinen Bearbeiter",
               "Der Schritt liegt im freien Vorrat – irgendein Agent nimmt ihn mit „schritt naechster“. Die Prognose rechnet mit dem Team-Durchsatz.",
               "Nur nötig, wenn ein bestimmter Agent ihn machen soll: Bearbeiter setzen."),
        "en": ("A{a} “{titel}” has no assignee",
               "The step is in the open pool – any agent picks it up with “schritt naechster”. The forecast uses team throughput.",
               "Only needed if a particular agent should do it: set an assignee.")}),
    "plan_fehlt": ("hinweis", "lead", "schritt", {
        "de": ("A{a}: Komplexität {k} – Plan fehlt oder ist nicht freigegeben",
               "Ab Komplexität {ab} darf der Schritt erst starten, wenn sein Plan freigegeben ist – sonst bleibt er stehen.",
               "Der Bearbeiter legt den Plan vor (amw aufgabe plan {a} --text …), der Verantwortliche gibt ihn frei."),
        "en": ("A{a}: complexity {k} – plan missing or not approved",
               "From complexity {ab} the step may only start once its plan is approved – otherwise it stalls.",
               "The assignee submits the plan (amw aufgabe plan {a} --text …), the responsible person approves it.")}),
    "zu_komplex": ("warnung", "lead", "schritt", {
        "de": ("A{a}: Komplexität {k} – besser teilen",
               "Sehr große Schritte sind schwer zu schätzen und zu prüfen; sie laufen am häufigsten aus dem Ruder.",
               "In 2–3 kleinere Schritte mit eigenen Kriterien teilen."),
        "en": ("A{a}: complexity {k} – better split",
               "Very large steps are hard to estimate and review; they are the most likely to get out of hand.",
               "Split into 2–3 smaller steps with their own criteria.")}),
    "ohne_zusammenfassung": ("hinweis", "lead", "schritt", {
        "de": ("Meilenstein {b}: {n} fertige(r) Schritt(e) ohne Zusammenfassung – {liste}",
               "Rückblick, Verlauf und „Seit du weg warst“ zeigen dann nicht, was herausgekommen ist.",
               "Zusammenfassung nachtragen (amw aufgabe aendern <Nr> --zusammenfassung …) oder akzeptieren."),
        "en": ("Milestone {b}: {n} finished step(s) without summary – {liste}",
               "Retrospective, history and “since you were away” then don't show what came out of it.",
               "Add the summary (amw aufgabe aendern <no> --zusammenfassung …) or accept.")}),
    "risiko_ohne_massnahme": ("warnung", "du", "risiko", {
        "de": ("Risiko {r} „{titel}“ ohne Maßnahme oder Verantwortlichen",
               "Ein erkanntes Risiko ohne Maßnahme ist nur eine Notiz – tritt es ein, ist niemand vorbereitet.",
               "Maßnahme und Verantwortlichen eintragen – oder die Strategie „akzeptieren“ wählen."),
        "en": ("Risk {r} “{titel}” without mitigation or owner",
               "A known risk without mitigation is just a note – if it happens nobody is prepared.",
               "Enter mitigation and owner – or choose the strategy “accept”.")}),
    "risiko_eingetreten": ("fehler", "du", "risiko", {
        "de": ("Risiko {r} „{titel}“ ist eingetreten",
               "Das Risiko ist kein Risiko mehr, sondern ein Problem – Termine und Plan stimmen vermutlich nicht mehr.",
               "Folgen bewerten, Plan anpassen (Schritte, Termine) und das Risiko danach auf „erledigt“ setzen."),
        "en": ("Risk {r} “{titel}” has occurred",
               "The risk is now a problem – dates and plan are probably no longer right.",
               "Assess the impact, adjust the plan (steps, dates) and then set the risk to “done”.")}),
    "haengt_an_verworfenem": ("warnung", "lead", "schritt", {
        "de": ("A{a} „{titel}“ hängt an verworfener A{v}",
               "Der Vorgänger wird nie fertig. Der Schritt wartet deshalb auf etwas, das es nicht mehr gibt.",
               "Abhängigkeit lösen (amw aufgabe aendern {a} --ohne-vorgaenger {v}) oder durch den Ersatz-Schritt ersetzen (--nach <Nr>)."),
        "en": ("A{a} “{titel}” depends on discarded A{v}",
               "The predecessor will never be finished, so the step waits for something that no longer exists.",
               "Remove the dependency (amw aufgabe aendern {a} --ohne-vorgaenger {v}) or replace it with the successor step (--nach <no>).")}),
}
STUFEN = ("fehler", "warnung", "hinweis")


def check_entscheidungen(con, pid):
    """{schluessel: {"grund", "von", "zeit_utc"}} – bewusst akzeptierte Befunde (letzter Eintrag je Schlüssel gilt)."""
    aus = {}
    for r in con.execute("SELECT zeit_utc, von, art, text FROM plan_ereignis WHERE projekt_id = ? AND art IN"
                         " ('check_akzeptiert', 'check_wieder') ORDER BY id", (pid,)):
        schluessel, _, grund = (r["text"] or "").partition(" – ")
        if r["art"] == "check_akzeptiert":
            aus[schluessel] = {"grund": grund, "von": r["von"], "zeit_utc": r["zeit_utc"]}
        else:
            aus.pop(schluessel, None)
    return aus


def pruefen(con, pid, prog=None, mit_akzeptierten=False):
    """Befunde [{code, stufe, wer, ziel, text, werte, gruppe, ref, schluessel, bogen_id, aufgabe_id, risiko_id, akzeptiert}].
    text = deutscher Titel (Kommandozeile); die Workbench setzt Titel/Bedeutung/Abhilfe aus CHECKS je Sprache zusammen.
    Ohne mit_akzeptierten fehlen bewusst akzeptierte Befunde."""
    aus = []

    def add(code, ref, gruppe="projekt", bogen_id=None, aufgabe_id=None, risiko_id=None, **werte):
        stufe, wer, ziel, texte = CHECKS[code]
        aus.append({"code": code, "stufe": stufe, "wer": wer, "ziel": ziel, "text": texte["de"][0].format(**werte),
                    "werte": werte, "gruppe": gruppe, "ref": ref, "schluessel": f"{code}:{ref}" if ref else code,
                    "bogen_id": bogen_id, "aufgabe_id": aufgabe_id, "risiko_id": risiko_id, "akzeptiert": None})

    lb = leitbild(con, pid)
    if not lb["ziel"]:
        add("kein_ziel", None)
    if not lb["nicht_ziele"]:
        add("keine_nicht_ziele", None)
    if not lb["dod"]:
        add("keine_dod", None)
    vs = kern.versions_stand(con, pid)                 # Grund-Regelwerk G-2: Versionen
    if vs["versionen"] != "aus" and not vs["letzte"]:
        add("ohne_version" if vs["versionen"] == "pflicht" else "ohne_version_hinweis", None, vorschlag=vs["vorschlag"][0])
    elif vs["versionen"] != "aus" and vs["fertig_seit"] and vs["aeltestes_utc"]:
        tage = (datetime.datetime.now(datetime.timezone.utc)
                - datetime.datetime.fromisoformat(vs["aeltestes_utc"].replace("Z", "+00:00"))).days
        if tage >= vs["frist_tage"]:
            a = vs["aeltestes_utc"]
            add("unveroeffentlicht", vs["letzte"], n=vs["fertig_seit"], tage=tage, letzte=vs["letzte"],
                seit=f"{a[8:10]}.{a[5:7]}.{a[:4]}", vorschlag=" / ".join(vs["vorschlag"]))
    bs = boegen(con, pid)
    if not bs:
        add("keine_boegen", None)
    prog = prog if prog is not None else prognose(con, pid, laeufe=300)
    for b in bs:
        if b["status"] in ("fertig", "verworfen"):
            continue
        g, bid, r = f"bogen:{b['id']}", b["id"], f"B{b['id']}"
        p = prog["boegen"].get(b["id"]) or {}
        tt = lambda x: f"{x[8:10]}.{x[5:7]}.{x[:4]}" if x else "–"          # Texte lesen Menschen: TT.MM.JJJJ
        bw = {"b": b["nr"], "titel": b["titel"], "ziel": tt(b["zieldatum"]), "p50": tt(p.get("p50")), "p85": tt(p.get("p85"))}
        if not (b["abnahme"] or "").strip():
            add("bogen_ohne_abnahme", r, g, bid, **bw)
        if not b["zieldatum"]:
            add("bogen_ohne_zieldatum", r, g, bid, **bw)
        if p.get("ampel") == "rot":
            add("prognose_rot", r, g, bid, **bw)
        elif p.get("ampel") == "gelb":
            add("prognose_gelb", r, g, bid, **bw)
        anf = set(ANFORDERUNG.findall(spec(con, b["id"], "anforderungen")["text"])) if b["spec"].get("anforderungen") else set()
        gedeckt = set()
        for (x,) in con.execute("SELECT anforderungen FROM aufgabe WHERE bogen_id = ? AND status != 'verworfen'", (b["id"],)):
            gedeckt |= set(ANFORDERUNG.findall(x or ""))
        fehlt = sorted(anf - gedeckt, key=lambda x: int(x[1:]))
        if fehlt:
            add("anforderung_ungedeckt", f"{r}:{','.join(fehlt)}", g, bid, n=len(fehlt), liste=", ".join(fehlt), **bw)
        for a in con.execute("SELECT * FROM aufgabe WHERE bogen_id = ? AND status NOT IN ('fertig', 'verworfen') ORDER BY rang, id",
                             (b["id"],)):
            aw = {"a": a["id"], "titel": a["titel"], "k": a["komplexitaet"], "ab": PLAN_AB_KOMPLEXITAET, "b": b["nr"]}
            ra = f"A{a['id']}"
            if b["status"] == "aktiv" and not _json(a["kriterien"], []):
                add("schritt_ohne_kriterien", ra, g, bid, a["id"], **aw)
            if b["status"] == "aktiv" and not a["agent"]:
                add("schritt_ohne_bearbeiter", ra, g, bid, a["id"], **aw)
            if (a["komplexitaet"] or 0) >= PLAN_AB_KOMPLEXITAET and a["plan_status"] != "frei":
                add("plan_fehlt", ra, g, bid, a["id"], **aw)
            if (a["komplexitaet"] or 0) >= 9:
                add("zu_komplex", ra, g, bid, a["id"], **aw)
        ohne = [f"A{x}" for (x,) in con.execute("SELECT id FROM aufgabe WHERE bogen_id = ? AND status = 'fertig'"
                                               " AND coalesce(zusammenfassung, '') = '' ORDER BY id", (b["id"],))]
        if ohne:
            add("ohne_zusammenfassung", f"{r}:{','.join(ohne)}", g, bid, n=len(ohne), liste=", ".join(ohne), **bw)
    for x in risiken(con, pid):
        rw = {"r": x["id"], "titel": x["titel"]}
        g = f"bogen:{x['bogen_id']}" if x["bogen_id"] else "risiken"
        if x["status"] != "erledigt" and (not x["massnahme"] or not x["verantwortlich"]) and x["strategie"] != "akzeptieren":
            add("risiko_ohne_massnahme", f"R{x['id']}", g, x["bogen_id"], risiko_id=x["id"], **rw)
        if x["status"] == "eingetreten":
            add("risiko_eingetreten", f"R{x['id']}", g, x["bogen_id"], risiko_id=x["id"], **rw)
    for z in con.execute("SELECT b.id AS nach, b.titel, b.bogen_id, a.id AS vor FROM abhaengigkeit d JOIN aufgabe a ON a.id = d.vor"
                         " JOIN aufgabe b ON b.id = d.nach WHERE a.status = 'verworfen' AND b.status NOT IN ('fertig', 'verworfen')"
                         " AND b.projekt_id = ? ORDER BY b.id", (pid,)):
        add("haengt_an_verworfenem", f"A{z['nach']}:A{z['vor']}", f"bogen:{z['bogen_id']}" if z["bogen_id"] else "projekt",
            z["bogen_id"], z["nach"], a=z["nach"], v=z["vor"], titel=z["titel"])
    akzeptiert = check_entscheidungen(con, pid)
    for x in aus:
        if x["stufe"] != "fehler":
            x["akzeptiert"] = akzeptiert.get(x["schluessel"])
    if not mit_akzeptierten:
        aus = [x for x in aus if not x["akzeptiert"]]
    return aus


def check_akzeptieren(con, pid, von, schluessel, grund):
    """Befund bewusst so lassen (nur Warnungen/Hinweise, nur Lead/Entwickler, mit Grund) – er zählt dann nicht mehr."""
    _lead(con, pid, von, "Befunde akzeptieren")
    grund = (grund or "").strip()
    if not grund:
        raise kern.AmwFehler("Bitte einen Grund angeben – warum ist es so in Ordnung?")
    x = next((x for x in pruefen(con, pid, mit_akzeptierten=True) if x["schluessel"] == schluessel), None)
    if not x:
        raise kern.AmwFehler(f"Befund „{schluessel}“ gibt es (nicht mehr)")
    if x["stufe"] == "fehler":
        raise kern.AmwFehler("Fehler lassen sich nicht akzeptieren – sie müssen behoben werden")
    with db.schreiben(con):
        _log(con, pid, von, "check_akzeptiert", f"{schluessel} – {grund}", bogen_id=x["bogen_id"], aufgabe_id=x["aufgabe_id"])
    return x


def check_wieder(con, pid, von, schluessel):
    """Akzeptanz zurücknehmen – der Befund zählt wieder."""
    _lead(con, pid, von, "Befunde wieder prüfen")
    if schluessel not in check_entscheidungen(con, pid):
        raise kern.AmwFehler(f"„{schluessel}“ ist nicht akzeptiert")
    with db.schreiben(con):
        _log(con, pid, von, "check_wieder", schluessel)


def status(con, pid, prog=None):
    """RAG je Dimension mit Begründung (nach Regeln, nicht Bauchgefühl)."""
    prog = prog if prog is not None else prognose(con, pid, laeufe=300)
    ampeln = [p["ampel"] for b, p in prog["boegen"].items() if p["ampel"]]
    termin = "rot" if "rot" in ampeln else "gelb" if "gelb" in ampeln else "gruen" if ampeln else None
    rs = [r for r in risiken(con, pid) if r["status"] != "erledigt"]
    risiko = "rot" if any(r["wert"] >= 15 or r["status"] == "eingetreten" for r in rs) else "gelb" if any(r["wert"] >= 9 for r in rs) else "gruen"
    ab = (datetime.date.today() - datetime.timedelta(days=7)).isoformat()
    from .betrieb import rot_echt_sql                 # A2219: ersetzte Prüfbitten sind kein Qualitätsproblem
    q = con.execute(f"SELECT sum({rot_echt_sql()}), sum(ergebnis = 'gruen') FROM pruefung WHERE projekt_id = ? AND ergebnis_utc >= ?",
                    (pid, ab)).fetchone()
    rot, gruen = q[0] or 0, q[1] or 0
    qualitaet = None if rot + gruen == 0 else "rot" if rot > gruen else "gelb" if rot else "gruen"
    return {"termin": termin, "risiko": risiko, "qualitaet": qualitaet,
            "begruendung": {"termin": f"{ampeln.count('rot')} rot, {ampeln.count('gelb')} gelb von {len(ampeln)} Meilensteinen mit Zieldatum",
                            "risiko": f"{len(rs)} offene Risiken, höchster Wert {max((r['wert'] for r in rs), default=0)}",
                            "qualitaet": f"Prüfungen 7 Tage: {gruen} grün, {rot} rot"}}


def freigaben_offen(con, pid):
    """Was auf den Menschen wartet: vorgelegte Spezifikationen und Pläne, für die er verantwortlich ist, eigene Schritte."""
    spec_ = [dict(s) for s in con.execute(
        "SELECT s.bogen_id, s.teil, s.version, s.geaendert_utc, s.geschrieben_von, b.titel FROM spezifikation s"
        " JOIN bogen b ON b.id = s.bogen_id WHERE b.projekt_id = ? AND s.status = 'vorgelegt' ORDER BY s.geaendert_utc", (pid,))]
    for x in spec_:
        x["vorgelegt_von"] = spec_wer(con, x["bogen_id"], x["teil"], x["version"])[0]
    plaene = [dict(a) for a in con.execute(
        "SELECT id, titel, agent, plan, geaendert_utc FROM aufgabe WHERE projekt_id = ? AND plan_status = 'vorgelegt'"
        " AND verantwortlich = ?", (pid, MENSCH))]
    eigene = [dict(a) for a in con.execute(
        "SELECT id, titel, auftrag, status, einstufung, bogen_id FROM aufgabe WHERE projekt_id = ? AND agent = ? AND status IN ('wartet', 'laeuft', 'blockiert')"
        " ORDER BY rang, id", (pid, MENSCH))]
    return {"spezifikationen": spec_, "plaene": plaene, "eigene": eigene}


def kontext_zeilen(con, pid, kennung):
    """Für den Pflicht-Kontext der Agenten: Leitbild kurz, aktive Bögen, eigener nächster Schritt."""
    z = []
    lb = leitbild(con, pid)
    if lb["ziel"]:
        z.append("Projektziel: " + lb["ziel"] + (" · Nicht-Ziele: " + "; ".join(lb["nicht_ziele"]) if lb["nicht_ziele"] else ""))
    elif kern.ist_lead(con, pid, kennung):         # neues Projekt: der erste Agent soll nicht raten, worum es geht
        z.append("Projekt NEU – noch kein Leitbild: frage den Entwickler nach Ziel, Nicht-Zielen und Prinzipien (`amw frage neu"
                 " --an entwickler …`), trage sie mit `amw leitbild` ein, dann Meilensteine (`amw bogen neu`) und erste Aufgaben."
                 " Lies vorher, was im Projektordner schon liegt (README, CLAUDE.md, Code).")
    else:
        an = kern.lead(con, pid) or MENSCH
        z.append(f"Projekt NEU – noch kein Leitbild: rate nicht, worum es geht. Melde dich bei {an}"
                 f" (`amw posten --an {an} --art info --bis aufgabe --kurz \"bin da …\"` – die Meldung erledigt sich, sobald du"
                 " eine Aufgabe hast) und warte auf deine erste Aufgabe; sieh dich bis dahin nur lesend im Projektordner um.")
    if kern.ist_lead(con, pid, kennung) and kennung != MENSCH:
        wege = []
        if kern.projekt_wahl(con, pid, "agentenfragen") == "lead":
            wege.append("Fragen deiner Agenten an den Entwickler kommen zuerst zu dir (`amw frage liste --an tl`): selbst"
                        " beantworten oder `amw frage weiterleiten <F> [--text …]`")
        if kern.projekt_wahl(con, pid, "spec_vorlegen") == "lead":
            wege.append("Spezifikationen legst nur du vor (nach deiner Prüfung)")
        if kern.projekt_wahl(con, pid, "spec_frei") == "lead":
            wege.append("konforme Spezifikationen gibst du selbst frei (`amw spec frei <Meilenstein> <teil>`), an den Entwickler nur"
                        " Einzelfragen")
        wege.append("veraltete Meldungen an den Entwickler schließt du mit `amw erledigt <nr> --fuer Entwickler --bemerkung …`")
        from . import betrieb, buendel_auslieferung
        if buendel_auslieferung.agenten_aus(con, pid):              # A2125: Bündeln ohne Agent
            wege.append("Bündeln ohne Agent an: Stapeln, Nummerieren, Merge-OK und Ausliefern macht die AMW – dein Merge-OK"
                        " (`amw freigabe merge A<nr>`) nur noch für Pakete mit „Lead liest“")
        elif betrieb.kette_an(con, pid):
            wege.append(f"Abnahme-Kette an: dein Merge-OK je Aufgabe (`amw freigabe merge A<nr>`) – nach grüner Prüfung geht die"
                        f" Merge-Bitte für genau diesen Stand von selbst an {betrieb.merge_dienst(con, pid)}")
        z.append("Wege im Projekt: " + "; ".join(wege) + ".")
    from . import betrieb, buendel_auslieferung
    if betrieb.kette_an(con, pid) and betrieb.merge_dienst(con, pid) == kennung and not buendel_auslieferung.agenten_aus(con, pid):
        z.append("Du bist Merge-Dienst (Abnahme-Kette): Merge-Bitten kommen von der AMW mit Zweig und genauem SHA – nur genau"
                 " diesen Stand mergen, Ergebnis mit `--aufgabe` melden.")
    pe = db.produkt_entwickler_name()                 # A1758: kein Entwickler-Kanal mehr – Wünsche über die Lead-Runde
    heim = con.execute("SELECT g.projekt_id, p.name FROM agent g JOIN projekt p ON p.id = g.projekt_id WHERE lower(g.kennung) = lower(?)"
                       " ORDER BY g.id LIMIT 1", (pe,)).fetchone() if pe else None
    if heim and heim[0] != pid and kern.ist_lead(con, pid, kennung) and kennung != MENSCH:
        z.append(f"Wünsche, Fehler und Fragen zur AMW selbst: über die Lead-Runde an den AMW-Lead (`amw runde schreiben --an {heim[1]}"
                 " --kurz …`) – nicht an den Entwickler der AMW direkt.")
    if lb["prinzipien"]:
        z.append("Prinzipien: " + " | ".join(p["text"] + (f" (Prüffrage: {p['pruefung']})" if p.get("pruefung") else "")
                                             for p in lb["prinzipien"]))
    if lb["dod"]:
        z.append("Definition of Done: " + " | ".join(lb["dod"]))
    aktiv = [b for b in boegen(con, pid) if b["status"] == "aktiv"]
    if aktiv:
        z.append("Aktive Meilensteine: " + "; ".join(f"Meilenstein {b['nr']} „{b['titel']}“ {b['fertig']}/{b['gesamt'] - b['verworfen']} fertig"
                                               + (f", Ziel {b['zieldatum']}" if b["zieldatum"] else "") for b in aktiv)
                 + " – nächster Schritt: amw schritt naechster --von " + kennung)
    return z
