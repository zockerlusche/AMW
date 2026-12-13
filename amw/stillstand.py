"""A2671/A2672 (Befund #43008, Marcel 08.12. „AMW steht“): Kein Stillstand ohne Grund.

Vom 06.12. 13:44 bis 08.12. 04:30 lief kein Paket: vier p-Pakete lagen beim Lead (E1 C/technik, E6 Regel 7) – ohne Erinnerung –, und
alle anderen hingen als Nachfolger daran und zeigten nur „wartet“. Dieses Modul hält die Teile, die die Überwachung (ueberwachung.py,
Art „leerlauf“), der Dienst, `aufgabe zeige` und der Leitstand gemeinsam brauchen:

- beim_lead(): offene p-Pakete in wartet_interaktiv, abgebrochen oder blockiert, mit dem Grund des Zustandswechsels.
- echte_entscheidung(): liegt dort eine Entscheidung, die nur der Lead treffen kann (A2672 Punkt 10)? E3 (der Arbeiter fragt),
  E6 C/rot nach der Nachbesserung, E4 (der Lead liest), E8 (Konflikt beim Zusammenführen), das zweite C/technik in Folge. Alles andere
  (E1/E1n/E2, E6 „Regel N“) ist kein offener Grund – die AMW löst es selbst.
- runde(): jede Runde des Dienstes – E6 „Regel 7/8“ und die Sperre gilt nicht mehr → startklar; E1 C/technik beim ersten Mal (ohne
  Nachricht an den Lead, entscheidung.bleibt_bei_amw) → startklar, die AMW versucht es noch einmal. Mit Grund im Planungs-Protokoll.
- loesen(): Stufe 1 des Leerlaufs (ueberwachung.leerlauf, A2951 auch bei teilweisem Betrieb) – alles ohne offenen Grund wieder
  startklar bzw. wartet; dazu Entwürfe im aktiven Meilenstein ohne offenen Vorgänger und Pakete, deren Wartetext des Leads die AMW
  geleert hat (wartetext_erfuellt).
- warum(): sichtbarer Grund eines wartenden Pakets – „Entscheidung beim Lead seit …“, offene Vorgänger samt deren Grund.

Ereignisse: plan_ereignis „selbst_geloest“ {"aufgabe", "von", "nach", "grund"} je Paket, das die AMW selbst gelöst hat.
"""
import datetime
import json
import re

from . import db

BEIM_LEAD = ("wartet_interaktiv", "abgebrochen", "blockiert")
EREIGNIS = "selbst_geloest"
SPERRE = re.compile(r"^E6 Regel (7|8)\b")
ECHT = re.compile(r"^(E3|E4|E8|E6 C/rot)\b")


def _utc(text):
    try:
        return datetime.datetime.strptime((text or "")[:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=datetime.timezone.utc)
    except ValueError:
        return None


def _zeit(text):
    """UTC aus der Datenbank → Ortszeit des PCs, kurz (TT.MM. HH:MM) wie in `aufgabe zeige`."""
    u = _utc(text)
    return u.astimezone().strftime("%d.%m. %H:%M") if u else (text or "")


def _letzter_grund(con, aid):
    r = con.execute("SELECT text FROM plan_ereignis WHERE aufgabe_id = ? AND art = 'paket_zustand' ORDER BY id DESC LIMIT 1",
                    (aid,)).fetchone()
    return ((r[0] or "").partition(": ")[2] or None) if r else None


def _letzte_entscheidung(con, aid):
    r = con.execute("SELECT text FROM plan_ereignis WHERE aufgabe_id = ? AND art = 'paket_entscheidung' ORDER BY id DESC LIMIT 1",
                    (aid,)).fetchone()
    try:
        return json.loads(r[0] or "{}") if r else {}
    except ValueError:
        return {}


def beim_lead(con, pid, aid=None):
    """[{"id", "titel", "zustand", "seit", "grund"}] – offene p-Pakete in wartet_interaktiv, abgebrochen oder blockiert (geparkte nicht)."""
    sql = ("SELECT a.id, a.titel, k.zustand, k.zustand_utc FROM paket k JOIN aufgabe a ON a.id = k.aufgabe_id WHERE a.projekt_id = ?"
           f" AND k.art = 'p' AND k.zustand IN ({','.join('?' * len(BEIM_LEAD))}) AND a.status NOT IN ('fertig', 'verworfen')"
           " AND coalesce(a.einstufung, '') != 'geparkt'")
    werte = [pid, *BEIM_LEAD]
    if aid is not None:
        sql += " AND a.id = ?"
        werte.append(aid)
    return [{"id": r["id"], "titel": r["titel"], "zustand": r["zustand"], "seit": r["zustand_utc"], "grund": _letzter_grund(con, r["id"])}
            for r in con.execute(sql + " ORDER BY a.id", werte).fetchall()]


def echte_entscheidung(con, p):
    """Braucht das Paket (Eintrag aus beim_lead) eine Entscheidung des Lead? Siehe Kopf."""
    if ECHT.match(p["grund"] or ""):
        return True
    n = 0                                                # C/technik zweimal in Folge: die Prüfung bleibt kaputt – das entscheidet der Lead
    for (t,) in con.execute("SELECT text FROM plan_ereignis WHERE aufgabe_id = ? AND art = 'paket_entscheidung' ORDER BY id DESC LIMIT 2",
                            (p["id"],)):
        try:
            e = json.loads(t or "{}")
        except ValueError:
            break
        if (e.get("zeile"), e.get("code")) != ("E1", "C/technik"):
            break
        n += 1
    return n >= 2


def sperre_weg(con, pid, grund):
    """Kam das Paket über E6 Regel 7/8 dorthin und gilt die Sperre nicht mehr? → Regel-Nummer, sonst None."""
    m = SPERRE.match(grund or "")
    if not m:
        return None
    from . import disponent
    return int(m.group(1)) if disponent._regel_7_8(con, pid) is None else None


def _startklar(con, pid, p, grund):
    from . import arbeitspaket
    arbeitspaket.zustand_setzen(con, pid, "AMW", p["id"], "startklar", grund=grund)
    return _protokoll(con, pid, p, grund)


def _protokoll(con, pid, p, grund):
    with db.schreiben(con):
        db.einfuegen(con, "plan_ereignis", projekt_id=pid, zeit_utc=db.jetzt(), von="AMW", art=EREIGNIS, aufgabe_id=p["id"],
                     text=json.dumps({"aufgabe": p["id"], "von": p["zustand"], "nach": "startklar", "grund": grund}, ensure_ascii=False))
    return f"A{p['id']}: {grund}"


def runde(con, pid):
    """Jede Runde des Dienstes: was von selbst wegfällt, löst die AMW sofort. Rückgabe: Sätze für das Protokoll des Dienstes."""
    aus = []
    for p in beim_lead(con, pid):
        if (regel := sperre_weg(con, pid, p["grund"])) is not None:
            aus.append(_startklar(con, pid, p, f"Regel {regel} gilt nicht mehr ("
                                  + ("keine grünen Pakete mehr vor dem Live" if regel == 7 else "Wochenlimit nicht mehr an der Grenze")
                                  + ") – die AMW startet neu"))
            continue
        e = _letzte_entscheidung(con, p["id"])
        if p["zustand"] == "abgebrochen" and (e.get("zeile"), e.get("code")) == ("E1", "C/technik") and not e.get("an"):
            aus.append(_startklar(con, pid, p, "Prüfung der AMW war technisch kaputt (C/technik) – die AMW versucht es noch einmal"))
    return aus


def wartetext_erfuellt(con, p):
    """A2951: der Lead hat an ein Paket in wartet_interaktiv einen Wartetext geschrieben (die Bedingung), und die AMW hat ihn danach
    geleert (wartegrund.FREITEXT_GELEERT – sein letzter Grund ist erledigt); kein neuer Grund, kein neuer Text → der alte Text, sonst None."""
    from . import wartegrund
    if p["zustand"] != "wartet_interaktiv" or wartegrund.offene(con, p["id"]):
        return None
    if ((con.execute("SELECT wartet_auf FROM aufgabe WHERE id = ?", (p["id"],)).fetchone() or [None])[0] or "").strip():
        return None
    r = con.execute("SELECT id, text FROM plan_ereignis WHERE aufgabe_id = ? AND art = ? ORDER BY id DESC LIMIT 1",
                    (p["id"], wartegrund.FREITEXT_GELEERT)).fetchone()
    z = con.execute("SELECT max(id) FROM plan_ereignis WHERE aufgabe_id = ? AND art = 'paket_zustand'", (p["id"],)).fetchone()[0]
    if not r or (z is not None and r["id"] < z):                     # geleert vor dem Weg zum Lead: das war nicht seine Bedingung
        return None
    try:
        return (json.loads(r["text"] or "{}").get("text") or "").strip() or "Wartetext"
    except ValueError:
        return "Wartetext"


def _entwuerfe(con, pid):
    """A2951: p-Pakete im Entwurf in einem aktiven Meilenstein ohne offenen Vorgänger → startklar über reihenfolge.neue_startklar
    (dieselben Pflichtfelder wie beim Anlegen im laufenden Meilenstein). Rückgabe: Sätze je Paket."""
    from . import planung, reihenfolge
    je_bogen = {}
    for r in con.execute("SELECT a.id, a.bogen_id FROM aufgabe a JOIN bogen b ON b.id = a.bogen_id JOIN paket k ON k.aufgabe_id = a.id"
                         " WHERE a.projekt_id = ? AND b.status = 'aktiv' AND a.einstufung = 'aktiv' AND a.status IN ('wartet', 'blockiert')"
                         " AND k.art = 'p' AND coalesce(k.zustand, 'entwurf') = 'entwurf' ORDER BY a.id", (pid,)).fetchall():
        if not planung.offene_vorgaenger(con, r["id"]):
            je_bogen.setdefault(r["bogen_id"], []).append(r["id"])
    aus = []
    for bid, aids in je_bogen.items():
        reihenfolge.neue_startklar(con, pid, "AMW", bid, aids)
        for aid in aids:
            p = {"id": aid, "zustand": "entwurf"}
            if con.execute("SELECT zustand FROM paket WHERE aufgabe_id = ?", (aid,)).fetchone()[0] == "startklar":
                aus.append(_protokoll(con, pid, p, "Leerlauf: Entwurf im aktiven Meilenstein, kein Vorgänger offen – die AMW startet"))
    return aus


def loesen(con, pid):
    """Stufe 1 des Leerlaufs: p-Pakete beim Lead ohne echte Entscheidung → startklar; A2951: auch mit echter Entscheidung, wenn der
    Wartetext des Leads erfüllt ist (wartetext_erfuellt), und Entwürfe im aktiven Meilenstein (_entwuerfe); Aufgaben der Art agent auf
    blockiert ohne offenen Grund (Wartegrund, Freitext, Vorgänger) → wartet. Eine Sperre, die noch gilt (E6 Regel 7/8), bleibt.
    Rückgabe: Sätze je Paket."""
    from . import planung, wartegrund
    aus = []
    for p in beim_lead(con, pid):
        if SPERRE.match(p["grund"] or "") and sperre_weg(con, pid, p["grund"]) is None:
            continue
        if echte_entscheidung(con, p):
            if (text := wartetext_erfuellt(con, p)) is not None:
                aus.append(_startklar(con, pid, p, f"Wartetext des Leads erfüllt („{text[:120]}“), kein neuer Grund – die AMW startet neu"))
            continue
        aus.append(_startklar(con, pid, p, f"Leerlauf: kein offener Grund ({p['grund'] or p['zustand']}) – die AMW startet neu"))
    aus += _entwuerfe(con, pid)
    for a in con.execute("SELECT a.id FROM aufgabe a JOIN bogen b ON b.id = a.bogen_id LEFT JOIN paket k ON k.aufgabe_id = a.id"
                         " WHERE a.projekt_id = ? AND b.status = 'aktiv' AND a.status = 'blockiert' AND a.einstufung = 'aktiv'"
                         " AND coalesce(k.art, 'agent') != 'p' ORDER BY a.id", (pid,)).fetchall():
        aid = a["id"]
        r = con.execute("SELECT wartet_auf FROM aufgabe WHERE id = ?", (aid,)).fetchone()
        if wartegrund.offene(con, aid) or (r["wartet_auf"] or "").strip() or planung.offene_vorgaenger(con, aid):
            continue
        with db.schreiben(con):
            con.execute("UPDATE aufgabe SET status = 'wartet', geaendert_utc = ? WHERE id = ?", (db.jetzt(), aid))
            db.einfuegen(con, "plan_ereignis", projekt_id=pid, zeit_utc=db.jetzt(), von="AMW", art=EREIGNIS, aufgabe_id=aid,
                         text=json.dumps({"aufgabe": aid, "von": "blockiert", "nach": "wartet", "grund": "Leerlauf: kein offener Grund"},
                                         ensure_ascii=False))
        aus.append(f"A{aid}: blockiert ohne offenen Grund – wieder wartet")
    return aus


def warum(con, pid, aid, tiefe=1, gruende=True):
    """Sichtbarer Grund, warum Paket `aid` nicht läuft – Liste kurzer Sätze (leer: kein Grund bekannt). gruende (A2702): auch die
    offenen Wartegründe mit Besitzer („wartet auf F12 (Entwickler)“) – aus, wo sie schon daneben stehen (aufgabe zeige)."""
    from . import buendel_nachfolger, planung, wartegrund
    aus = []
    if gruende:
        for g in wartegrund.offene(con, aid):
            wer = wartegrund.besitzer(con, pid, g["art"], g["bezug"], aid)[0]
            aus.append(f"wartet auf {wartegrund.anzeige(con, pid, g)}" + (f" ({wer})" if wer else ""))
    for p in beim_lead(con, pid, aid):
        if SPERRE.match(p["grund"] or ""):
            aus.append(f"wartet seit {_zeit(p['seit'])}, bis {p['grund'][3:]} vorbei ist – die AMW startet es dann selbst")
        else:
            aus.append(f"Entscheidung beim Lead seit {_zeit(p['seit'])}" + (f" ({p['grund']})" if p["grund"] else ""))
    vor = []
    for v in planung.offene_vorgaenger(con, aid) + buendel_nachfolger.warte_vorgaenger(con, aid):
        if v not in vor and v != aid and not buendel_nachfolger.im_buendel(con, v):
            vor.append(v)
    for v in vor:
        r = con.execute("SELECT status FROM aufgabe WHERE id = ?", (v,)).fetchone()
        if not r or r["status"] in ("fertig", "verworfen"):
            continue
        dahinter = warum(con, pid, v, tiefe - 1, gruende) if tiefe > 0 else []
        aus.append(f"Vorgänger A{v}" + (f" ({dahinter[0]})" if dahinter else f" ({r['status']})"))
    return aus
