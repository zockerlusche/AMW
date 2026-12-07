"""Arbeitsliste je Agent: geordnete Aufgaben, eins nach dem anderen, die nächste von selbst (→ doc/automatismen.md).

Die Reihenfolge ist das Feld `rang` der Aufgabe (kleiner = weiter oben); der Lead ordnet und sortiert aus dem Eingang ein.
Ein Agent arbeitet seine Liste von oben nach unten ab. Muss er warten (Prüfung, Lauf, Frage – Wartegründe), darf er die
nächste nehmen. Das laufende Stück steht fest: Nichts lässt sich davor einordnen, und ein zweites lässt sich nicht
starten, solange eines läuft – es wird erst fertig, wartet mit Grund, oder der Mensch schiebt bewusst etwas dazwischen.
Wird eine obere wieder frei, kommt sie dran, sobald das laufende Stück fertig ist. Aufgaben des Menschen bleiben frei.
"""
from . import db, kern, wartegrund

OFFEN = ("wartet", "laeuft", "blockiert")
IN_LISTE = ("aktiv", "keine_prio")              # geparkt und pool stehen nicht in der Liste
ABSTAND = 10                                    # rang-Schritte beim Neu-Nummerieren (Platz zum Einschieben von Hand)


def liste(con, pid, agent):
    """Die Liste eines Agenten in Reihenfolge: dict je Aufgabe mit pos und offenen Gründen. A1941 (K5): die Reihenfolge rechnet
    die AMW (reihenfolge.berechnen – kritischer Pfad), das laufende Stück vorn; eine Handordnung (liste ordnen/schieben, dazwischen)
    steht seit A2566 als Ablauf-Ordnung darin. d["hand"]: die geltende Handordnung, wenn die Ablauf-Ordnung Pakete der Liste nennt."""
    from . import reihenfolge
    zeilen = con.execute("SELECT * FROM aufgabe WHERE projekt_id = ? AND agent = ? AND status IN ('wartet', 'laeuft', 'blockiert')"
                         " AND einstufung IN ('aktiv', 'keine_prio') ORDER BY rang, id", (pid, agent)).fetchall()
    h = reihenfolge.hand(con, pid, agent, [r["id"] for r in zeilen]) if zeilen else None
    if len(zeilen) > 1:
        platz = reihenfolge.plaetze(con, pid)
        zeilen = sorted(zeilen, key=lambda r: (r["status"] != "laeuft", platz.get(r["id"], 10 ** 9), r["id"]))
    aus = []
    for i, r in enumerate(zeilen, 1):
        d = dict(r)
        d["pos"] = i
        d["gruende"] = [g["bezug"] for g in wartegrund.offene(con, r["id"])]
        d["hand"] = h
        aus.append(d)
    return aus


def pool(con, pid):
    """Ideen und Aufgaben ohne Platz in einer Liste: Einstufung pool, oder offen ohne Agent."""
    return [dict(r) for r in con.execute(
        "SELECT * FROM aufgabe WHERE projekt_id = ? AND status IN ('wartet', 'laeuft', 'blockiert')"
        " AND (einstufung = 'pool' OR ((agent IS NULL OR agent = '') AND einstufung != 'geparkt')) ORDER BY rang, id", (pid,))]


def position(con, pid, aid):
    """(agent, pos, laenge) einer Aufgabe in ihrer Liste, oder None."""
    a = con.execute("SELECT agent FROM aufgabe WHERE id = ? AND projekt_id = ?", (aid, pid)).fetchone()
    if not a or not a["agent"]:
        return None
    l = liste(con, pid, a["agent"])
    for x in l:
        if x["id"] == aid:
            return a["agent"], x["pos"], len(l)
    return None


def laufend(con, pid, agent):
    """Das laufende Stück eines Agenten in seiner Liste (dict) oder None. Der Mensch hat keins – seine Aufgaben bleiben frei."""
    if not agent or agent == kern.ENTWICKLER:
        return None
    r = con.execute("SELECT * FROM aufgabe WHERE projekt_id = ? AND agent = ? AND status = 'laeuft'"
                    " AND einstufung IN ('aktiv', 'keine_prio') ORDER BY rang, id LIMIT 1", (pid, agent)).fetchone()
    return dict(r) if r else None


def start_pruefen(con, pid, von, a):
    """Vor dem Start einer Aufgabe: Läuft beim Bearbeiter schon ein anderes Stück, wird abgewiesen – eins nach dem anderen."""
    agent = a["agent"] or von
    x = laufend(con, pid, agent)
    if x and x["id"] != a["id"]:
        raise kern.AmwFehler(
            f"A{x['id']} läuft noch – eins nach dem anderen. Erst A{x['id']} abschließen (amw aufgabe fertig {x['id']} --beleg …)"
            f" oder mit Grund warten lassen (amw aufgabe wartet {x['id']} --auf …). Soll A{a['id']} wirklich dazwischen,"
            " entscheidet das der Mensch.")


def _hinter_laufendem(con, pid, agent, ids):
    """Reihenfolge so, dass das laufende Stück vorn bleibt – Rückgabe (ids, verschoben?)."""
    x = laufend(con, pid, agent)
    if not x or not ids or ids[0] == x["id"] or x["id"] not in ids:
        return ids, False
    return [x["id"]] + [i for i in ids if i != x["id"]], True


def dazwischen(con, pid, von, aid, grund):
    """Eine Aufgabe bewusst vor das laufende Stück ihres Agenten schieben – das entscheidet nur der Mensch. Schlägt es der
    Lead vor, wird daraus eine Ja/Nein-Frage an den Menschen; „Ja“ führt es aus. Rückgabe: („ausgefuehrt“, unterbrochen
    oder None) bzw. („frage“, Fragen-Nummer)."""
    grund = (grund or "").strip()
    if not grund:
        raise kern.AmwFehler("Dazwischenschieben nur mit Grund (--grund …)")
    a = con.execute("SELECT * FROM aufgabe WHERE id = ? AND projekt_id = ?", (aid, pid)).fetchone()
    if not a:
        raise kern.AmwFehler(f"A{aid} gibt es nicht")
    if a["status"] not in ("wartet", "blockiert"):
        raise kern.AmwFehler(f"A{aid} ist {a['status']} – dazwischenschieben lässt sich nur eine offene, nicht laufende Aufgabe")
    if not a["agent"] or a["agent"] == kern.ENTWICKLER:
        raise kern.AmwFehler(f"A{aid} gehört keinem Agenten – deine eigenen Aufgaben ordnest du frei")
    x = laufend(con, pid, a["agent"])
    if not kern.rechte.steuert(con, pid, von):                   # A2380: der Mensch oder der Co-Entwickler schiebt selbst
        if not kern.ist_lead(con, pid, von):
            raise kern.AmwFehler("Dazwischenschieben entscheidet der Mensch – der Lead kann es vorschlagen")
        bei = f" – {a['agent']} arbeitet gerade an A{x['id']}" if x else ""
        fid = kern.frage_neu(con, pid, von, "entwickler", f"A{aid} dazwischenschieben?{bei}",
                             [("A", "Ja – jetzt dazwischenschieben"), ("B", "Nein – nach dem laufenden Stück")], "A", grund,
                             aufgabe_id=aid, geprueft="Vorschlag des Leads (amw aufgabe dazwischen)", pruefen=False)
        with db.schreiben(con):
            db.einfuegen(con, "plan_ereignis", projekt_id=pid, zeit_utc=db.jetzt(), von=von, art="dazwischen_vorschlag",
                         aufgabe_id=aid, text=f"F{fid}|{grund}")
        return "frage", fid
    with db.schreiben(con):
        return "ausgefuehrt", dazwischen_ausfuehren(con, pid, von, a, grund)


def dazwischen_ausfuehren(con, pid, von, a, grund):
    """Läuft in der Transaktion des Aufrufers. Das laufende Stück wartet auf die eingeschobene Aufgabe (Wartegrund A…) und
    kommt danach von selbst wieder dran; der Agent bekommt die Bitte, seinen Stand zu sichern. Rückgabe: unterbrochene Nummer."""
    aid, agent, t = a["id"], a["agent"], db.jetzt()
    x = laufend(con, pid, agent)
    con.execute("UPDATE aufgabe SET einstufung = 'aktiv' WHERE id = ? AND einstufung IN ('pool', 'geparkt')", (aid,))
    if x:
        con.execute("UPDATE aufgabe SET status = 'wartet' WHERE id = ?", (x["id"],))
        wartegrund.anlegen(con, pid, von, x["id"], f"A{aid}")
        db.einfuegen(con, "plan_ereignis", projekt_id=pid, zeit_utc=t, von=von, art="unterbrochen", aufgabe_id=x["id"],
                     text=f"für A{aid}: {grund}")
    rest = [y["id"] for y in liste(con, pid, agent) if y["id"] not in (aid, x["id"] if x else None)]
    reihe = [aid] + ([x["id"]] if x else []) + rest
    from . import paket_schieben                         # A2094: der neueste Handgriff gilt
    paket_schieben.liste_geordnet(con, pid, von, reihe)
    _nummerieren(con, reihe)
    from . import reihenfolge                            # A2566: eine Entscheidung des Menschen – in die Ablauf-Ordnung, mit seinem Grund
    reihenfolge.ordnung_liste(con, pid, von, agent, reihe, f"dazwischen: {grund}", streng=False)
    _prio_endet(con, pid, von, [aid])
    if x:
        kern._posten(con, pid, "AMW", agent, "auftrag", f"Dazwischen: A{aid} vor A{x['id']} – {grund}"[:200],
                     f"Speichere deinen Stand zu A{x['id']}: Zwischenstand committen (eigener Zweig) und in drei Zeilen notieren,"
                     f" wo du stehst. Dann A{aid} starten. A{x['id']} wartet auf A{aid} und kommt danach von selbst wieder dran.",
                     aufgabe_id=aid)
    else:
        kern._posten(con, pid, "AMW", agent, "auftrag", f"Als Nächstes: A{aid} – {grund}"[:200], aufgabe_id=aid)
    l = kern.lead(con, pid)
    if l and l != agent:
        kern._posten(con, pid, "AMW", l, "meldung", f"{kern.entwickler_name(con, pid)} hat A{aid} bei {agent} dazwischengeschoben"
                     + (f" (A{x['id']} wartet)" if x else ""), grund, aufgabe_id=aid)
    return x["id"] if x else None


def _nummerieren(con, ids):
    for i, aid in enumerate(ids, 1):
        con.execute("UPDATE aufgabe SET rang = ? WHERE id = ?", (i * ABSTAND, aid))


def ordnen(con, pid, von, agent, ids, grund=None):
    """Lead: diese Aufgaben in dieser Reihenfolge oben in die Liste des Agenten (aus dem Pool oder ohne Agent: werden
    ihm zugeteilt), der Rest seiner Liste folgt dahinter in bisheriger Reihenfolge. A1941: nur mit Grund – die Reihenfolge
    rechnet sonst die AMW; die Handordnung wird Ablauf-Ordnung (A2566) und gilt bis „Verwerfen“."""
    if not kern.rechte.lenkt(con, pid, von):
        raise kern.AmwFehler("Listen ordnen dürfen nur Lead, Entwickler und Co-Entwickler")
    if not (grund or "").strip():
        raise kern.AmwFehler("Die Reihenfolge rechnet die AMW (kritischer Pfad) – von Hand ordnen nur mit Grund: --grund …")
    agent = kern.bearbeiter(con, pid, agent)
    from . import herausnehmen                           # A2095: an einen Herausgenommenen geht nichts Neues
    for aid in ids:
        herausnehmen.zuweisen_pruefen(con, pid, agent, aid)
    if len(set(ids)) != len(ids):
        raise kern.AmwFehler("eine Aufgabe doppelt genannt")
    with db.schreiben(con):
        for aid in ids:
            a = con.execute("SELECT * FROM aufgabe WHERE id = ? AND projekt_id = ?", (aid, pid)).fetchone()
            if not a:
                raise kern.AmwFehler(f"A{aid} gibt es nicht")
            if a["status"] not in OFFEN:
                raise kern.AmwFehler(f"A{aid} ist {a['status']} – nur offene Aufgaben in die Liste")
            if a["agent"] and a["agent"] != agent:
                raise kern.AmwFehler(f"A{aid} gehört {a['agent']} – erst dort herausnehmen (amw aufgabe aendern {aid} --agent {agent})")
            con.execute("UPDATE aufgabe SET agent = ?, einstufung = CASE WHEN einstufung IN ('pool', 'geparkt')"
                        " THEN 'aktiv' ELSE einstufung END WHERE id = ?", (agent, aid))
        rest = [x["id"] for x in liste(con, pid, agent) if x["id"] not in ids]
        reihe, _ = _hinter_laufendem(con, pid, agent, list(ids) + rest)   # das laufende Stück bleibt vorn
        from . import paket_schieben, reihenfolge
        paket_schieben.liste_geordnet(con, pid, von, reihe)               # A2094: ein Handgriff des Menschen bleibt stehen
        _nummerieren(con, reihe)
        reihenfolge.ordnung_liste(con, pid, von, agent, reihe, grund.strip())
        _prio_endet(con, pid, von, ids)
    return liste(con, pid, agent)


def schieben(con, pid, von, aid, vor=None, nach=None, pos=None, oben=False, unten=False, grund=None):
    """Lead: eine Aufgabe innerhalb ihrer Liste verschieben (vor/nach einer anderen, an Position pos, ganz oben/unten).
    A1941: Handordnung – mit Grund, oder als Verfeinerung einer geltenden Handordnung (deren Grund bleibt)."""
    if not kern.rechte.lenkt(con, pid, von):
        raise kern.AmwFehler("Listen ordnen dürfen nur Lead, Entwickler und Co-Entwickler")
    p = position(con, pid, aid)
    if not p:
        raise kern.AmwFehler(f"A{aid} steht in keiner Liste (offen, mit Agent, nicht geparkt/pool)")
    agent = p[0]
    alle = liste(con, pid, agent)
    grund = (grund or "").strip() or ((alle[0].get("hand") or {}).get("grund") if alle else None)
    if not grund:
        raise kern.AmwFehler("Die Reihenfolge rechnet die AMW (kritischer Pfad) – von Hand schieben nur mit Grund: --grund …")
    ids = [x["id"] for x in alle if x["id"] != aid]
    if oben:
        i = 0
    elif unten:
        i = len(ids)
    elif pos:
        i = max(0, min(len(ids), int(pos) - 1))
    elif vor or nach:
        bezug = vor or nach
        if bezug not in ids:
            raise kern.AmwFehler(f"A{bezug} steht nicht in der Liste von {agent}")
        i = ids.index(bezug) + (1 if nach else 0)
    else:
        raise kern.AmwFehler("wohin? --vor A… | --nach A… | --pos N | --oben | --unten")
    ids.insert(i, aid)
    ids, _ = _hinter_laufendem(con, pid, agent, ids)          # nie vor das laufende Stück
    with db.schreiben(con):
        from . import paket_schieben, reihenfolge
        paket_schieben.liste_geordnet(con, pid, von, ids)
        _nummerieren(con, ids)
        reihenfolge.ordnung_liste(con, pid, von, agent, ids, grund)
        _prio_endet(con, pid, von, [aid])
    return liste(con, pid, agent)


def _prio_endet(con, pid, von, ids):
    """A2562 (TH180 Teil 1 Nr. 3): von Hand gezogen – ab jetzt gilt nur diese Stelle, die Prio beim Anlegen wirkt nicht mehr."""
    m = kern.merkmale(con, pid)
    for aid in ids:
        if m.get(aid, kern.MERKMAL_VORGABE)["prio"] != "normal":
            kern.merkmal_setzen(con, pid, von, aid, prio=kern.PRIO_HAND)


def beim_abschluss(con, pid, a, geweckt):
    """In aufgabe_status nach fertig/verworfen (Transaktion läuft): den Besitzer mit der nächsten startbaren Aufgabe
    seiner Liste wecken – außer die AMW hat ihn gerade schon mit einer geweckt (geweckt: Nummern) oder er arbeitet schon
    an einer."""
    agent = a["agent"]
    if not agent or agent == kern.ENTWICKLER or not con.execute(
            "SELECT 1 FROM agent WHERE projekt_id = ? AND kennung = ?", (pid, agent)).fetchone():
        return None
    if con.execute("SELECT 1 FROM aufgabe WHERE projekt_id = ? AND agent = ? AND status = 'laeuft'", (pid, agent)).fetchone():
        return None
    from . import herausnehmen
    if herausnehmen.ist(con, pid, agent):                # A2095: kein „weiter in deiner Liste“
        return None
    eigene_geweckt = {x for x in geweckt or [] if con.execute("SELECT 1 FROM aufgabe WHERE id = ? AND agent = ?",
                                                              (x, agent)).fetchone()}
    if eigene_geweckt:
        return None
    frei = [x for x in wartegrund.freie_arbeit(con, pid, agent) if x["id"] != a["id"]]
    if not frei:
        return None
    n = frei[0]
    p = position(con, pid, n["id"])
    kern._posten(con, pid, "AMW", agent, "meldung",
                 f"A{a['id']} {a['status'] if a['status'] in ('fertig', 'verworfen') else 'abgeschlossen'} – weiter in deiner"
                 f" Liste: A{n['id']}" + (f" (Pos {p[1]}/{p[2]})" if p else "") + f": {n['titel'][:100]}",
                 f"amw aufgabe start {n['id']}", aufgabe_id=n["id"])
    return n["id"]
