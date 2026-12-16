"""Design-Dokument je Thema (→ doc/automatismen.md): eine Seite „gilt jetzt“ je System (Netz, Rezepte, Maßstab, Stil …).

Die Seite entsteht aus den geltenden Beschlüssen des Themas (beschluss.thema) – sie kann nicht veralten. Dazu kommt eine
kurze, gepflegte Zusammenfassung (jede Fassung bleibt) mit einem Pfleger. Ein neuer Beschluss im Thema macht die
Zusammenfassung „veraltet seit B…“ und weckt den Pfleger, bis er sie anpasst (`thema pflegen`) oder bestätigt
(`thema bestaetigen`). Alte Beschlüsse werden nicht gelöscht, sondern „ueberholt“ (ersetzt durch B…) oder „unklar“.
Ein Thema kann der Projekt-Stil sein (stil): Grafik-Arbeit richtet sich danach, Bilder hängen als Dokumente daran.
"""
import re

from . import db, einmal, kern


def _lead_oder_pfleger(con, pid, von, t, was):
    if not (kern.ist_lead(con, pid, von) or (t["pfleger"] and t["pfleger"] == von)):
        raise kern.AmwFehler(f"{was}: nur der Pfleger ({t['pfleger'] or '–'}) oder der Lead")


def finden(con, pid, name):
    """Thema nach Nummer (T… nicht – Themen haben „TH12“ oder 12) oder Name (Groß/klein egal, sonst eindeutiger Anfang)."""
    n = str(name or "").strip()
    if not n:
        raise kern.AmwFehler("welches Thema? amw thema liste")
    nr = n[2:] if n.upper().startswith("TH") and n[2:].isdigit() else n if n.isdigit() else None
    if nr and n[:1].isalpha():                       # A2338: „TH1“ in Projekten mit nummern=je_projekt = erstes Thema dort
        from . import nummern
        nr = nummern.zu_id(con, pid, "TH", int(nr))
    if nr:
        t = con.execute("SELECT * FROM thema WHERE projekt_id = ? AND id = ?", (pid, int(nr))).fetchone()
        if t:
            return t
    t = con.execute("SELECT * FROM thema WHERE projekt_id = ? AND name = ? COLLATE NOCASE", (pid, n)).fetchone()
    if t:
        return t
    l = con.execute("SELECT * FROM thema WHERE projekt_id = ? AND (name LIKE ? OR name LIKE ?) ORDER BY name",
                    (pid, n + "%", f"% {n}%")).fetchall()
    if len(l) == 1:
        return l[0]
    if l:
        raise kern.AmwFehler(f"„{n}“ passt zu mehreren Themen: " + "; ".join(f"TH{x['id']} {x['name']}" for x in l[:8]))
    raise kern.AmwFehler(f"Thema „{n}“ gibt es nicht – amw thema liste (neu: amw thema neu \"…\")")


def _fassung(con, tid):
    return con.execute("SELECT * FROM thema_fassung WHERE thema_id = ? ORDER BY nr DESC LIMIT 1", (tid,)).fetchone()


def stand(con, t):
    """(stand, veraltet_seit): ohne (keine Zusammenfassung) | aktuell | veraltet (B-Nummer des ersten neueren Beschlusses)."""
    f = _fassung(con, t["id"])
    if not f:
        return "ohne", None
    grenze = max(f["zeit_utc"], t["bestaetigt_utc"] or "")
    b = con.execute("SELECT min(id) FROM beschluss WHERE projekt_id = ? AND thema = ? COLLATE NOCASE AND status = 'gilt'"
                    " AND angelegt_utc > ?", (t["projekt_id"], t["name"], grenze)).fetchone()[0]
    return ("veraltet", b) if b else ("aktuell", None)


def veraltet(con, t):
    """A2555 (TL #42001): {"b": B-Nummer, "titel": Stichwort} des ersten Beschlusses nach der Zusammenfassung – sonst None."""
    s, b = stand(con, t)
    if s != "veraltet":
        return None
    r = con.execute("SELECT stichwort FROM beschluss WHERE id = ?", (b,)).fetchone()
    return {"b": b, "titel": r["stichwort"] if r else ""}


def liste(con, pid):
    aus = []
    for t in con.execute("SELECT * FROM thema WHERE projekt_id = ? ORDER BY name", (pid,)).fetchall():
        z = con.execute("SELECT sum(status = 'gilt'), sum(status = 'ueberholt'), sum(status = 'unklar'), max(angelegt_utc)"
                        " FROM beschluss WHERE projekt_id = ? AND thema = ? COLLATE NOCASE", (pid, t["name"])).fetchone()
        s, seit = stand(con, t)
        aus.append({"id": t["id"], "name": t["name"], "pfleger": t["pfleger"], "stil": bool(t["stil"]), "gilt": z[0] or 0,
                    "ueberholt": z[1] or 0, "unklar": z[2] or 0, "zuletzt_utc": z[3], "stand": s, "veraltet_seit": seit,
                    "zustand": status(con, t), "neu_erlaubt": MENSCH_LEGT_AN,   # A1896: Status für den Menschen (abgeleitet)
                    "veraltet": veraltet(con, t)})                              # A2555: „veraltet seit B… (Titel)“
    return aus


def seite(con, pid, name):
    from . import schritt_konzept
    t = finden(con, pid, name)
    s, seit = stand(con, t)
    f = _fassung(con, t["id"])
    b = [dict(r) for r in con.execute(
        "SELECT id, zeit_utc, stichwort, regel, quelle, status, ersetzt_durch FROM beschluss WHERE projekt_id = ?"
        " AND thema = ? COLLATE NOCASE ORDER BY id DESC", (pid, t["name"]))]
    dok = [dict(r) for r in con.execute(
        "SELECT d.id, d.titel, d.art, d.online, v.endung FROM thema_dokument x JOIN dokument d ON d.id = x.dokument_id"
        " JOIN dokument_version v ON v.dokument_id = d.id AND v.nr = (SELECT max(nr) FROM dokument_version WHERE dokument_id = d.id)"
        " WHERE x.thema_id = ? AND d.status != 'geloescht' ORDER BY d.id", (t["id"],))]
    return {"id": t["id"], "name": t["name"], "pfleger": t["pfleger"], "stil": bool(t["stil"]), "stand": s, "veraltet_seit": seit,
            "veraltet": veraltet(con, t),                                                 # A2555
            "zusammenfassung": dict(f) if f else None, "bestaetigt_utc": t["bestaetigt_utc"], "bestaetigt_von": t["bestaetigt_von"],
            "gilt": [x for x in b if x["status"] == "gilt"], "unklar": [x for x in b if x["status"] == "unklar"],
            "ueberholt": [x for x in b if x["status"] == "ueberholt"], "dokumente": dok,
            "zustand": (z := status(con, t)), "handlungen": list(handlungen(z)),           # A1896
            "freigegeben_text": _freigegebener_text(con, t["id"], z),                     # F5358: Unterschied zur Freigabe
            "tor": tor(con, pid, t["id"]),                                                # A1913: Hinweis vor dem Schließen
            "gegengelesen": _gegengelesen(con, pid, t["id"]),                             # A1914: Ergebnis des Gegenlesers
            "konzept": schritt_konzept.fenster(con, pid, t["id"])}                        # A2935: Seitenfenster im Projektweg (Baum, Verlauf)


def _gegengelesen(con, pid, tid):
    """A1914: das jüngste Gegenlesen (Fassung, Modell, Einwände oder Fehler, Kosten, Zeit) – oder None."""
    from . import gegenlesen
    e = gegenlesen.letztes(con, pid, tid)
    if not e:
        return None
    aus = {k: e.get(k) for k in ("fassung", "modell", "einwaende", "fehler", "usd", "lauf", "zeit_utc")}
    a = gegenlesen.antwort(con, pid, tid, e.get("fassung"))           # A2305: Antwort des Pflegers und ob noch etwas offen ist
    aus["antwort"] = {"text": a.get("text"), "von": a["von"], "zeit_utc": a["zeit_utc"]} if a else None
    aus["offen"] = bool(gegenlesen.offen(con, pid, tid, e.get("fassung")))
    return aus


def neu(con, pid, von, name, pfleger=None, stil=False):
    """Thema anlegen: Lead und Mensch – und der Co-Entwickler (A1908, W2408/B2905: er verantwortet das Konzept, Themen sind
    Konzept, nicht Planung). Wer Co-Entwickler ist, steht in der Projekt-Einstellung co_entwickler, die nur Lead oder Mensch
    setzen (kern.projekt_einstellen) – sich selbst dazu machen geht nicht. Pfleger und Stil bleiben beim Lead (wie einstellen)."""
    co = not kern.ist_lead(con, pid, von) and kern.ist_co(con, pid, von)
    if not (kern.ist_lead(con, pid, von) or co):
        raise kern.AmwFehler("Themen anlegen dürfen Lead, Entwickler und der Co-Entwickler")
    if co and (pfleger or stil):
        raise kern.AmwFehler("Pfleger und Stil setzen dürfen Lead und Entwickler – das Thema ohne --pfleger/--stil anlegen")
    name = " ".join((name or "").split())
    if not name or len(name) > 120:
        raise kern.AmwFehler("Name des Themas: 1–120 Zeichen")
    if con.execute("SELECT 1 FROM thema WHERE projekt_id = ? AND name = ? COLLATE NOCASE", (pid, name)).fetchone():
        raise kern.AmwFehler(f"Thema „{name}“ gibt es schon")
    with db.schreiben(con):
        tid = db.einfuegen(con, "thema", projekt_id=pid, name=name, pfleger=kern.bearbeiter(con, pid, pfleger) if pfleger else None,
                           stil=int(bool(stil)), angelegt_von=von, angelegt_utc=db.jetzt())
        if stil:
            con.execute("UPDATE thema SET stil = 0 WHERE projekt_id = ? AND id != ?", (pid, tid))
    return tid


def einstellen(con, pid, von, name, pfleger=None, stil=None):
    """Pfleger setzen (leer = keiner) bzw. als Projekt-Stil markieren (es gibt höchstens einen). Nur der Lead."""
    if not kern.ist_lead(con, pid, von):
        raise kern.AmwFehler("Pfleger und Stil setzen dürfen Lead und Entwickler")
    t = finden(con, pid, name)
    with db.schreiben(con):
        if pfleger is not None:
            p = kern.bearbeiter(con, pid, pfleger) if pfleger.strip() else None
            con.execute("UPDATE thema SET pfleger = ? WHERE id = ?", (p, t["id"]))
            if p and p != von and p != kern.ENTWICKLER:
                kern._posten(con, pid, von, p, "auftrag", f"Du pflegst jetzt das Thema „{t['name']}“",
                             f"Zusammenfassung „gilt jetzt“ aktuell halten: amw thema zeige TH{t['id']} · amw thema pflegen"
                             f" TH{t['id']} --text-datei … · nach einem neuen Beschluss ohne Änderung: amw thema bestaetigen TH{t['id']}")
        if stil is not None:
            if stil:
                con.execute("UPDATE thema SET stil = 0 WHERE projekt_id = ?", (pid,))
            con.execute("UPDATE thema SET stil = ? WHERE id = ?", (int(bool(stil)), t["id"]))
    return finden(con, pid, t["id"])


def pflegen(con, pid, von, name, text):
    t = finden(con, pid, name)
    _lead_oder_pfleger(con, pid, von, t, "Zusammenfassung pflegen")
    if not (text or "").strip():
        raise kern.AmwFehler("Text fehlt (--text oder --text-datei)")
    with db.schreiben(con):
        f = _fassung(con, t["id"])
        nr = (f["nr"] if f else 0) + 1
        db.einfuegen(con, "thema_fassung", thema_id=t["id"], nr=nr, text=text.strip(), von=von, zeit_utc=db.jetzt())
        if von != kern.ENTWICKLER:                   # A1896: Vorlage eines Agenten → wartet auf den Menschen
            _ereignis(con, pid, von, "vorgelegt", t["id"], fassung=nr)
    if von != kern.ENTWICKLER:                       # A1914: erst gegenlesen, dann wartet sie auf den Menschen
        from . import gegenlesen
        gegenlesen.anstossen(con, pid, t["id"], nr, von=von)
    thema_geaendert(con, pid, t["id"], nr)           # A1915: betroffene Aufgaben prüfen lassen
    return nr


def bestaetigen(con, pid, von, name):
    """„Gilt weiter“ ohne Textänderung (Pfleger oder Lead). F5359 A: ein vom Menschen freigegebenes Thema bleibt freigegeben und
    „neu prüfen“ ist aufgehoben; sonst wartet die Fassung wie eine Vorlage auf den Menschen (die Auslegung steht in _status)."""
    t = finden(con, pid, name)
    _lead_oder_pfleger(con, pid, von, t, "Zusammenfassung bestätigen")
    if not _fassung(con, t["id"]):
        raise kern.AmwFehler("es gibt noch keine Zusammenfassung – amw thema pflegen …")
    vorher = tor(con, pid)
    with db.schreiben(con):
        con.execute("UPDATE thema SET bestaetigt_utc = ?, bestaetigt_von = ? WHERE id = ?", (db.jetzt(), von, t["id"]))
        if von != kern.ENTWICKLER:                   # A1896/A2130: wer, wann, welche Fassung und bis zu welchem Beschluss
            bis = con.execute("SELECT coalesce(max(id), 0) FROM beschluss").fetchone()[0]
            _ereignis(con, pid, von, "vorgelegt", t["id"], fassung=_fassung(con, t["id"])["nr"], bestaetigt=True, bis_beschluss=bis)
            _tor_nachher(con, pid, von, vorher)      # A1913: hebt sie das letzte „neu prüfen“ auf, schließt das Tor wieder


def dokument(con, pid, von, name, did, loesen=False):
    """Ein Dokument (z. B. Bild für den Stil) an die Seite hängen bzw. lösen. Pfleger oder Lead."""
    t = finden(con, pid, name)
    _lead_oder_pfleger(con, pid, von, t, "Dokumente an das Thema hängen")
    if not con.execute("SELECT 1 FROM dokument WHERE id = ? AND projekt_id = ?", (did, pid)).fetchone():
        raise kern.AmwFehler(f"D{did} gibt es nicht")
    with db.schreiben(con):
        if loesen:
            con.execute("DELETE FROM thema_dokument WHERE thema_id = ? AND dokument_id = ?", (t["id"], did))
        else:
            con.execute("INSERT OR IGNORE INTO thema_dokument (thema_id, dokument_id, von, zeit_utc) VALUES (?, ?, ?, ?)",
                        (t["id"], did, von, db.jetzt()))


def zum_beschluss(con, pid, von, thema, neues_thema=False):
    """Für beschluss neu (Transaktion läuft noch nicht): gibt den Namen des Themas zurück – vorhandenes (Groß/klein egal,
    eindeutiger Anfang) oder mit neues_thema ein neues. Ohne Thema nur, solange das Projekt keine Themen hat."""
    if not (thema or "").strip():
        if con.execute("SELECT 1 FROM thema WHERE projekt_id = ? LIMIT 1", (pid,)).fetchone():
            raise kern.AmwFehler("--thema fehlt: jeder Beschluss gehört zu einem Thema (amw thema liste)")
        return None
    if neues_thema:
        try:
            return finden(con, pid, thema)["name"]
        except kern.AmwFehler:
            neu(con, pid, von, thema)
            return finden(con, pid, thema)["name"]
    return finden(con, pid, thema)["name"]


def nach_beschluss(con, pid, von, bid, thema):
    """Nach beschluss neu (eigene Transaktion): den Pfleger wecken, Hinweise für den Anlegenden zurückgeben."""
    if not thema:
        return []
    t = finden(con, pid, thema)
    andere = con.execute("SELECT id, stichwort FROM beschluss WHERE projekt_id = ? AND thema = ? COLLATE NOCASE AND status = 'gilt'"
                         " AND id != ? ORDER BY id DESC LIMIT 5", (pid, t["name"], bid)).fetchall()
    hinweise = []
    if andere:
        hinweise.append(f"Geltend im Thema TH{t['id']} „{t['name']}“ (neueste): "
                        + "; ".join(f"B{x['id']} {x['stichwort'][:50]}" for x in andere)
                        + f" – ersetzt B{bid} einen davon? amw beschluss ueberholt B… --durch B{bid}")
    if _fassung(con, t["id"]):
        wer = t["pfleger"]
        if wer and wer != von and wer != kern.ENTWICKLER:
            with db.schreiben(con):
                kern._posten(con, pid, "AMW", wer, "meldung", f"Thema „{t['name'][:60]}“: B{bid} neu – Zusammenfassung prüfen",
                             f"amw thema zeige TH{t['id']} · anpassen: amw thema pflegen TH{t['id']} --text-datei … · gilt"
                             f" weiter: amw thema bestaetigen TH{t['id']}")
        else:
            hinweise.append(f"Die Zusammenfassung von TH{t['id']} ist damit veraltet – amw thema pflegen|bestaetigen TH{t['id']}")
    return hinweise


# --- Themen-Bereich für den Menschen (A1896, D1319, W2429–W2431, Einordnung D1326 Teil A): ein Status je Thema (B2907) -------
# Fakten: Fassungen (thema_fassung.nr), Beschlüsse im Thema und feste Ereignisse je Handlung (plan_ereignis, Text JSON mit
# "thema" vorn) – ohne Schemaänderung. Den Status setzt niemand von Hand.
STATUS_TEXT = {"dich": "wartet auf dich", "ja": "wartet auf Ja", "pruefen": "neu prüfen", "arbeit": "in Arbeit", "frei": "freigegeben",
               "quer": "gilt für alle"}
# A2930 (P2100, TH200 B5/D5): „quer“ = das Auffang-Thema (bezug_erben.ist_auffang) – ein Querschnitt-Thema ohne Freigabe: es wartet
# nie auf dich, zählt nicht im Tor Konzept, geht nicht in den Grobplan (keine Freigabe → nicht in grobplan.themen_frei) und ist keine
# Lücke „freigegeben ohne Paket“. Die eine Stelle dafür ist _status; dazu nimmt nur _tor_aus es aus der Zählung.
VORRANG = ("markiert", "dich", "ja", "pruefen", "frei", "arbeit", "quer")   # A2351: „ja“ = wartet auf das Ja des Prüfers (W2527)        # D1326 A16: fester Vorrang, die Sortierung folgt ihm
EREIGNIS = {"vorgelegt": "thema_vorgelegt", "freigegeben": "thema_freigegeben", "zurueck": "thema_zurueck",
            "bearbeitet": "thema_bearbeitet", "markiert": "thema_loeschen_markiert", "entmarkiert": "thema_markierung_aufgehoben",
            "ja": "thema_ja", "nur_mensch": "thema_nur_mensch",                    # A1937 (B2913): Ja von Co/Lead, nur der Mensch
            "abgeloest": "thema_abgeloest", "zurueckgezogen": "thema_zurueckgezogen"}   # A2931: thema_abloesen.setzen
ROLLEN_JA = {"co": "Co-Entwickler", "lead": "Lead"}
NUR_MENSCH = ("freigegeben", "zurueck", "bearbeitet", "markiert", "entmarkiert")
HANDLUNGEN = {"dich": ("freigeben", "zurueck", "bearbeiten", "markieren"), "pruefen": ("freigeben", "zurueck", "bearbeiten", "markieren"),
              "ja": ("zurueck", "bearbeiten", "markieren"),                    # A2351 (W2527): kein Hauptknopf vor dem Ja des Prüfers –
              # A2555 (KR12): der Mensch gibt trotzdem frei (freigeben_ohne_ja; die Seite fragt eigens nach, A2520)
              "frei": ("zurueck", "bearbeiten", "markieren"), "arbeit": ("bearbeiten", "markieren"), "quer": ()}
# Marcels offene Antworten (D1326 B) – je eine Stelle; bis zur Antwort gilt die Empfehlung A des Leads
BEARBEITEN_GIBT_FREI = True      # F5358 A: deine eigene Bearbeitung gilt als von dir freigegeben (B: zurück auf „in Arbeit“)
NEU_PRUEFEN_FUER_DICH = False    # F5359 A: „neu prüfen“ prüft erst die KI, nicht unter „Für dich“ (B: auch unter „Für dich“)
MENSCH_LEGT_AN = True            # F5360 A: „+ Thema“ für den Menschen (B: Themen nur aus dem Gespräch)


def ereignisse_je_thema(con, pid):
    """A2145: alle Ereignisse des Projekts, deren Text mit {"thema": … beginnt, nach dem Text zwischen „{"thema": “ und dem ersten Komma
    (dem Thema, wie es LIKE '{"thema": <tid>,%' trifft; dazu genau '{"thema": <tid>}', vermerkt als ohne Komma) – in einer Anfrage oder Runde (einmal.merken) nur einmal gelesen statt je Thema.
    None außerhalb davon und in einer Schreib-Transaktion: dann einzeln wie bisher; jede Änderung macht den Merker leer."""
    if getattr(con, "merker", None) is None or (con.in_transaction and not getattr(con, "schnappschuss", False)):
        return None

    def lesen():
        k = {}                                     # Thema -> [(mit_komma, Zeile)]; ohne Komma nur genau '{"thema": N}' (A2140, thema_nichts_ja)
        for r in con.execute("""SELECT id, art, von, zeit_utc, text FROM plan_ereignis WHERE projekt_id = ? AND text LIKE '{"thema": %' ORDER BY id""",
                             (pid,)):
            t, i = r["text"], r["text"].find(",")
            if i > 10:
                k.setdefault(t[10:i], []).append((True, dict(r)))
            elif i < 0 and t.startswith('{"thema": ') and t.endswith("}") and len(t) > 11:
                k.setdefault(t[10:-1], []).append((False, dict(r)))
        return k
    return einmal.einmal(con, ("thema_ereignisse", pid), lesen)


def _ereignisse(con, pid, tid):
    import json
    aus = []
    k = ereignisse_je_thema(con, pid)
    arten = set(EREIGNIS.values())
    zeilen = ([r for komma, r in k.get(str(tid), ()) if komma and r["art"] in arten] if k is not None else con.execute(
        f"SELECT id, art, von, zeit_utc, text FROM plan_ereignis WHERE projekt_id = ? AND art IN"
        f" ({','.join('?' * len(EREIGNIS))}) AND text LIKE ? ORDER BY id", (pid, *EREIGNIS.values(), f'{{"thema": {tid},%')))
    for r in zeilen:
        try:
            aus.append({**dict(r), **json.loads(r["text"])})
        except ValueError:
            continue
    return aus


def _ereignis(con, pid, von, art, tid, regel=False, **extra):
    """In der Transaktion des Aufrufers. Die Handlungen des Menschen schreibt nur der Mensch (D1326 A35) – außer der Freigabe
    nach B2913 (regel=True: Co-Entwickler und Lead haben beide Ja gesagt, A1937)."""
    import json
    if art in NUR_MENSCH and von != kern.ENTWICKLER and not regel:
        raise kern.AmwFehler("Das darf nur der Mensch")
    db.einfuegen(con, "plan_ereignis", projekt_id=pid, zeit_utc=db.jetzt(), von=von, art=EREIGNIS[art],
                 text=json.dumps({"thema": tid, **extra}, ensure_ascii=False))


def _neuer_beschluss(con, t, seit, bis=None):
    """Der erste geltende Beschluss nach der Zeit `seit` – mit `bis` (B-Nummer) auch ein späterer in derselben Sekunde (A2130)."""
    return con.execute("SELECT id, stichwort, angelegt_utc FROM beschluss WHERE projekt_id = ? AND thema = ? COLLATE NOCASE"
                       " AND status = 'gilt' AND (angelegt_utc > ? OR (angelegt_utc = ? AND id > ?)) ORDER BY id LIMIT 1",
                       (t["projekt_id"], t["name"], seit, seit, 2 ** 62 if bis is None else bis)).fetchone()


def status(con, t):
    """Wie _status – je Anfrage bzw. Runde und Thema nur einmal (A2081)."""
    from . import einmal
    return einmal.einmal(con, ("themen.status", t["id"]), lambda: _status(con, t), kopie=True)


def _status(con, t):
    """{"status", "text", "grund", "markiert", "fassung", "freigegeben"} nach festem Vorrang (D1326 A16):
    1 Löschen markiert (Flag, Status darunter bleibt) → 2 wartet auf dich: die neueste Fassung ist eine Vorlage eines Agenten (oder
    seine Bestätigung) ohne Freigabe/Zurück/Bearbeitung danach → 3 neu prüfen: nach der letzten Freigabe kam ein neuer Beschluss →
    4 freigegeben: die letzte Freigabe zeigt auf die neueste Fassung → 5 in Arbeit. Der Grund ist ein abgeleiteter Wert.
    A2130 (F5359 A): die Bestätigung genau der Fassung, die der Mensch zuletzt selbst freigegeben hat, ist keine Vorlage – sie hebt
    „neu prüfen“ auf, bis danach wieder ein Beschluss kommt."""
    f = _fassung(con, t["id"])
    nr = f["nr"] if f else None
    from . import bezug_erben
    if bezug_erben.ist_auffang(t["name"]):                  # A2930: Querschnitt-Thema – kein Freigabe-Weg
        return {"status": "quer", "text": STATUS_TEXT["quer"], "grund": None, "markiert": False, "fassung": nr, "freigegeben": None,
                "frei_utc": None, "gegenlesen": None, "einwaende_offen": None}
    ev = _ereignisse(con, t["projekt_id"], t["id"])
    markiert = False
    for e in ev:
        if e["art"] in (EREIGNIS["markiert"], EREIGNIS["entmarkiert"]):
            markiert = e["art"] == EREIGNIS["markiert"]
    # jüngste Handlung des Menschen und jüngste Vorlage (Zeit, Rang: bei gleicher Sekunde gilt das spätere Ereignis)
    mensch = [e for e in ev if e["art"] in (EREIGNIS["freigegeben"], EREIGNIS["zurueck"], EREIGNIS["bearbeitet"])]
    # Reihenfolge: (Zeit, Ereignis-Nummer) – bei gleicher Sekunde gilt das spätere Ereignis; Fassungen ohne Ereignis (vor A1896)
    # zählen mit Nummer 0
    vorlagen = [(f["zeit_utc"], 0)] if f and f["von"] != kern.ENTWICKLER else []
    vorgelegt = [e for e in ev if e["art"] == EREIGNIS["vorgelegt"]]
    bestaetigt = [(e["zeit_utc"], e["id"], e.get("bis_beschluss")) for e in vorgelegt if e.get("bestaetigt") and e.get("fassung") == nr]
    if t["bestaetigt_utc"] and t["bestaetigt_von"] != kern.ENTWICKLER:        # auch ohne Ereignis (vor A1896)
        bestaetigt.append((t["bestaetigt_utc"], 0, None))
    letzte_mensch = mensch[-1] if mensch else None
    freigaben = [e for e in mensch if e["art"] == EREIGNIS["freigegeben"]
                 or (BEARBEITEN_GIBT_FREI and e["art"] == EREIGNIS["bearbeitet"])]
    letzte_frei = freigaben[-1] if freigaben else None
    frei_nr = letzte_frei.get("fassung") if letzte_frei else None
    frei_gilt = letzte_frei is not None and nr is not None and frei_nr == nr and letzte_mensch is letzte_frei
    # A2130: nur die Freigabe des Menschen selbst trägt eine Bestätigung (die von Co und Lead schreibt AMW – dort wie bisher)
    selbst = [e for e in mensch if e["von"] == kern.ENTWICKLER]
    bleibt_frei = frei_gilt and bool(selbst) and selbst[-1] in freigaben and selbst[-1].get("fassung") == nr
    vorlagen += [(e["zeit_utc"], e["id"]) for e in vorgelegt if not (bleibt_frei and e.get("bestaetigt"))]
    if not bleibt_frei:
        vorlagen += [x[:2] for x in bestaetigt]
    letzte_vorlage = max(vorlagen) if vorlagen else None
    st, grund, liest, einwaende = "arbeit", None, None, None
    if letzte_vorlage and (not letzte_mensch or letzte_vorlage > (letzte_mensch["zeit_utc"], letzte_mensch["id"])):
        st = "dich"
        b = _neuer_beschluss(con, t, letzte_vorlage[0])
        if b:                                          # die Vorlage ist schon wieder überholt → die KI ist dran
            st = "arbeit"
        elif nr is not None:                           # A1914: liest gerade ein Gegenleser, ist sie noch nicht beim Menschen
            from . import gegenlesen
            g = gegenlesen.laeuft(con, t["projekt_id"], t["id"], nr)
            if g:
                st, liest = "arbeit", {"seit_utc": g["zeit_utc"], "modell": g.get("modell"), "fassung": nr}
            elif (o := gegenlesen.offen(con, t["projekt_id"], t["id"], nr)):   # A2305: Einwände offen → der Pfleger ist dran
                einwaende = {"fassung": nr, "anzahl": gegenlesen.anzahl(o["einwaende"]), "zeit_utc": o["zeit_utc"],
                             "an_dich": gegenlesen.runden(con, t["projekt_id"], t["id"]) >= gegenlesen.RUNDEN_BIS_MENSCH}
                if not einwaende["an_dich"]:                   # TH163 F4 (c): nach zwei Runden entscheidet der Mensch
                    st = "arbeit"
    elif letzte_frei and frei_gilt:
        seit = (letzte_frei["zeit_utc"], letzte_frei["id"], None)
        if bleibt_frei:                                # „gilt weiter“ nach der Freigabe: erst ein Beschluss danach zählt
            seit = max([seit, *bestaetigt], key=lambda x: x[:2])
        b = _neuer_beschluss(con, t, seit[0], seit[2])
        if b:
            st, grund = "pruefen", f"B{b['id']} · {b['angelegt_utc'][8:10]}.{b['angelegt_utc'][5:7]}."
        else:
            st = "frei"
    aus = {"status": st, "text": STATUS_TEXT[st], "grund": grund, "markiert": markiert, "fassung": nr, "freigegeben": frei_nr,
           "frei_utc": letzte_frei["zeit_utc"] if letzte_frei else None,          # A2691: wann die geltende Freigabe kam
           "gegenlesen": liest, "einwaende_offen": einwaende}
    if freigabe_regel(con, t["projekt_id"]) == "co+lead":          # A1937: wessen Ja fehlt (nur, wo eine Freigabe ansteht)
        aus["nur_mensch"] = nur_mensch(ev)
        if st in ("dich", "pruefen") and nr is not None and not aus["nur_mensch"]:
            j = jas(ev, nr)
            aus["ja"] = j
            aus["ja_fehlt"] = [ROLLEN_JA[r] for r in ROLLEN_JA if not j.get(r)]
            # A2351 (W2527, ersetzt A2331): vor dem Menschen das Ja des Prüfers, der nicht Autor der Fassung ist – nicht nach zwei
            # Runden Einwänden (dann entscheidet der Mensch, TH163 F4 c; ein Ja geht da nicht)
            if st == "dich" and f is not None and not (einwaende and einwaende.get("an_dich")):
                warten = [r for r in ja_noetig(con, t["projekt_id"], f["von"]) if not j.get(r)]
                if warten:
                    wer = [{"rolle": r, "wer": pruefer_name(con, t["projekt_id"], r)} for r in warten]   # A2555: mit Namen
                    aus.update(status="ja", text=STATUS_TEXT["ja"] + " von " + ja_wer_text(wer), ja_warten=warten, ja_wer=wer,
                               ja_seit=f["zeit_utc"], freigeben_ohne_ja=True)
    return aus


def pruefer_name(con, pid, rolle):
    """A2555: die Kennung hinter einer Prüfer-Rolle (co → Co-Entwickler, lead → Lead)."""
    return (kern.co_entwickler(con, pid) if rolle == "co" else kern.lead(con, pid)) or ROLLEN_JA[rolle]


def ja_wer_text(wer):
    """A2555: „TL (Lead)“ bzw. „CO (Co-Entwickler), TL (Lead)“ – wessen Ja fehlt, mit Namen und Rolle."""
    return ", ".join(f"{w['wer']} ({ROLLEN_JA[w['rolle']]})" for w in wer)


def ja_noetig(con, pid, autor):
    """A2351 (W2527, TH163 F7 FREIGABE-ABLAUF): wessen Ja eine Fassung braucht, bevor der Mensch sie freigeben kann – das des Prüfers,
    der NICHT Autor ist: Text vom Co-Entwickler → Lead; vom Lead → Co-Entwickler; vom Menschen → keins. Text eines anderen Agenten
    (Pfleger ohne Rolle) → Lead. Das Ja des Autors wird nie verlangt; gibt es die Rolle im Projekt nicht, ist kein Ja nötig."""
    if not autor or autor == kern.ENTWICKLER:
        return []
    rolle = "co" if kern.ist_lead(con, pid, autor) and not kern.ist_co(con, pid, autor) else "lead"
    wer = kern.co_entwickler(con, pid) if rolle == "co" else kern.lead(con, pid)
    return [rolle] if wer and wer != autor else []


def regel_aus(einstellungen, stufe="thema"):
    """A2351 (Lead #37756): freigabe_regel aus dem schon gelesenen projekt.einstellungen – ohne eigene Abfrage (/api/leitstand)."""
    import json
    k = FREIGABE_EINSTELLUNG[stufe]
    e = json.loads(einstellungen or "{}")
    if k == "thema_freigabe":                                  # A3021: Regel wie kern.projekt_wahl – mit Co-Entwickler co+lead, sonst der Mensch
        return "co+lead" if str(e.get("co_entwickler") or "").strip() else "mensch"
    v = e.get(k)
    return v if v in kern.PROJEKT_WAHL[k] else kern.PROJEKT_WAHL[k][0]


def warten_auf_ja(con, pid, regel=None):
    """A2351: [(Thema, Status, Rolle, Kennung)] – Themen, die auf das Ja eines Prüfers warten, je fehlender Rolle mit der Kennung.
    regel: schon bekannte freigabe_regel (spart die Abfrage)."""
    aus = []
    if (regel or freigabe_regel(con, pid)) != "co+lead":
        return aus
    for t in con.execute("SELECT * FROM thema WHERE projekt_id = ? ORDER BY id", (pid,)).fetchall():
        s = status(con, t)
        for r in (s.get("ja_warten") or []) if s["status"] == "ja" and not s["markiert"] else []:
            wer = kern.co_entwickler(con, pid) if r == "co" else kern.lead(con, pid)
            if wer:
                aus.append((t, s, r, wer))
    return aus


JA_AUFTRAG = "thema_ja_auftrag"


def ja_runde(con):
    """A2351 (W2527 Schritt 5): das fehlende Ja ist eine Aufgabe des Prüfers. Der Lead bekommt sie als Lead-Aufgabe (leadaufgaben,
    nacheinander wie Prüfbitten); den Co-Entwickler weckt die AMW hier mit einem Auftrag – einmal je Thema und Fassung (Ereignis
    thema_ja_auftrag), nie im Halt. Rückgabe: Texte fürs Protokoll."""
    import json
    aus = []
    for p in con.execute("SELECT id FROM projekt").fetchall():
        pid = p["id"]
        n = ja_auftraege_schliessen(con, pid)
        if n:
            aus.append(f"Ja-Aufträge von selbst beendet: {n}")
        for t, s, r, wer in warten_auf_ja(con, pid):
            if r != "co" or kern.halt_gilt(con, pid, wer):
                continue
            schluessel = json.dumps({"thema": t["id"], "fassung": s["fassung"], "an": wer}, ensure_ascii=False)
            if con.execute("SELECT 1 FROM plan_ereignis WHERE projekt_id = ? AND art = ? AND text = ?", (pid, JA_AUFTRAG, schluessel)).fetchone():
                continue
            with db.schreiben(con):
                db.einfuegen(con, "plan_ereignis", projekt_id=pid, zeit_utc=db.jetzt(), von="AMW", art=JA_AUFTRAG, text=schluessel)
                kern._posten(con, pid, "AMW", wer, "auftrag", f"TH{t['id']} „{t['name'][:60]}“ Fassung {s['fassung']}: dein Ja als Prüfer",
                             ja_auftrag_text(t, s))
            aus.append(f"Ja-Auftrag an {wer}: TH{t['id']} Fassung {s['fassung']}")
    return aus


JA_KURZ = re.compile(r"TH(\d+) „.*“ Fassung (\d+): dein Ja als Prüfer")


def ja_auftraege_schliessen(con, pid):
    """A2351 (Lead #37701, Gegenleser-Einwand 5 zu TH163 F7): kommt eine neue Fassung, geht das Thema zurück oder ist das Ja gegeben,
    beendet die AMW die offenen Ja-Aufträge (an den Co) und Lead-Aufgaben-Weckrufe (an den Lead) der alten Lage selbst – bei allen
    Empfängern. Erkannt am Kurztext „TH<n> „…“ Fassung <f>: dein Ja als Prüfer“. Anzahl der beendeten Empfänge."""
    offen = con.execute("SELECT e.rowid AS rid, n.kurz FROM empfang e JOIN nachricht n ON n.id = e.nachricht_id WHERE n.projekt_id = ?"
                        " AND n.von = 'AMW' AND n.art = 'auftrag' AND e.status != 'erledigt' AND n.kurz LIKE '%: dein Ja als Prüfer%'",
                        (pid,)).fetchall()
    if not offen:
        return 0
    warten = {(t["id"], s["fassung"]) for t, s, _r, _w in warten_auf_ja(con, pid)}
    weg = []
    for o in offen:
        m = JA_KURZ.search(o["kurz"])
        if m and (int(m.group(1)), int(m.group(2))) not in warten:
            weg.append(o["rid"])
    if weg:
        with db.schreiben(con):
            con.executemany("UPDATE empfang SET status = 'erledigt', erledigt_utc = ?, bemerkung = coalesce(bemerkung, ?) WHERE rowid = ?",
                            [(db.jetzt(), "von selbst beendet: neue Fassung, zurück oder Ja gegeben", r) for r in weg])
    return len(weg)


def ja_auftrag_text(t, s):
    return (f"TH{t['id']} „{t['name']}“ Fassung {s['fassung']} wartet auf dein Ja (du bist der Prüfer, nicht der Autor – W2527). "
            f"Erst danach kann der Mensch freigeben.\n"
            f"Einverstanden: amw thema freigeben TH{t['id']}\n"
            f"Nicht einverstanden: amw thema zurueck TH{t['id']} --notiz „Grund“ (geht als Auftrag an den Pfleger)")


def ist_pruefer(con, pid, von, s):
    """A2351: von ist der Prüfer, auf dessen Ja das Thema wartet (Status „ja“) – er darf Ja geben oder mit Grund zurückgeben."""
    w = s.get("ja_warten") or []
    if s.get("status") != "ja" or not von or von == kern.ENTWICKLER:
        return False
    return ("co" in w and kern.ist_co(con, pid, von)) or ("lead" in w and kern.ist_lead(con, pid, von) and not kern.ist_co(con, pid, von))


FREIGABE_EINSTELLUNG = {"thema": "thema_freigabe", "konzept": "thema_freigabe", "grob": "grobplan_freigabe",
                        "plan": "feinplan_freigabe", "fein": "feinplan_freigabe", "abschluss": "abschluss_freigabe"}


def freigabe_regel(con, pid, stufe="thema"):
    """A1937 (B2913): wer freigibt – mensch (Vorgabe) | co+lead (Co-Entwickler und Lead je ein Ja; Marcel jederzeit). A2032: je
    Stufe eine Einstellung – thema/konzept: thema_freigabe, grob: grobplan_freigabe, plan/fein: feinplan_freigabe,
    abschluss: abschluss_freigabe."""
    return kern.projekt_wahl(con, pid, FREIGABE_EINSTELLUNG[stufe])


def nur_mensch(ev):
    """A1937: Thema bleibt beim Menschen (Löschen, Kosten, Schema, Außenwirkung – G12): letzter Merker gesetzt?"""
    an = False
    for e in ev:
        if e["art"] == EREIGNIS["nur_mensch"]:
            an = bool(e.get("an"))
    return an


def jas(ev, fassung):
    """{"co": Kennung, "lead": Kennung} – die Ja zu genau dieser Fassung."""
    aus = {}
    for e in ev:
        if e["art"] == EREIGNIS["ja"] and e.get("fassung") == fassung:
            aus[e.get("rolle")] = e["von"]
    return aus


def _freigegebener_text(con, tid, s):
    """F5358 (Ergänzung #29401): wartet eine neuere Fassung auf den Menschen und gab es vorher eine Freigabe, der freigegebene
    Text – für „Unterschied anzeigen“ (freigegebene Fassung gegen die neueste). Sonst None."""
    if s["status"] != "dich" or not s["freigegeben"] or s["freigegeben"] == s["fassung"]:
        return None
    r = con.execute("SELECT nr, text FROM thema_fassung WHERE thema_id = ? AND nr = ?", (tid, s["freigegeben"])).fetchone()
    return {"nr": r["nr"], "text": r["text"]} if r else None


def rang(s):
    return VORRANG.index("markiert" if s["markiert"] else s["status"])


def handlungen(s):
    return ("entmarkieren",) if s["markiert"] else HANDLUNGEN[s["status"]]


def _nur_mensch(von, was):
    if von != kern.ENTWICKLER:
        raise kern.AmwFehler(f"{was}: nur der Mensch (Workbench am PC oder sein eigenes Terminal)")


def _an_pfleger(con, pid, t):
    k = t["pfleger"] or kern.lead(con, pid)
    return k if k and k != kern.ENTWICKLER else None


def _einwaende_sperren(t, s, mensch=False):
    """A2305 (TH164 F7): keine Freigabe und kein Ja, solange der Gegenleser offene Einwände hat – auch nicht für Co und Lead
    (TH163 F4 a). Nach zwei Runden mit Einwänden entscheidet der Mensch (F4 c): dann darf nur er freigeben."""
    e = s.get("einwaende_offen")
    if e and e.get("an_dich") and not mensch:
        raise kern.AmwFehler(f"TH{t['id']} Fassung {e['fassung']}: zwei Runden mit Einwänden – jetzt entscheidet der Mensch, ein Ja"
                             " von Co oder Lead geht hier nicht")
    if e and not e.get("an_dich"):
        raise kern.AmwFehler(f"TH{t['id']} Fassung {e['fassung']}: der Gegenleser hat {e['anzahl']} offene Einwände – erst antwortet"
                             f" der Pfleger (neue Fassung oder amw thema einwaende-erledigt TH{t['id']} --text-datei …), dann wartet"
                             " das Thema auf die Freigabe")


def einwaende_erledigt(con, pid, von, name, text):
    """A2305: der Pfleger (oder Lead) erledigt die offenen Einwände zur neuesten Fassung begründet – je Einwand ein Satz (eine
    Zeile). Danach wartet das Thema auf den Menschen; Einwände und Antwort stehen neben dem Knopf."""
    from . import gegenlesen
    t = finden(con, pid, name)
    _lead_oder_pfleger(con, pid, von, t, "Einwände erledigen")
    f = _fassung(con, t["id"])
    o = gegenlesen.offen(con, pid, t["id"], f["nr"]) if f else None
    if not o:
        raise kern.AmwFehler(f"TH{t['id']}: zur neuesten Fassung gibt es keine offenen Einwände des Gegenlesers")
    zeilen = [z.strip() for z in (text or "").splitlines() if z.strip()]
    n = gegenlesen.anzahl(o["einwaende"])
    if len(zeilen) < n:
        raise kern.AmwFehler(f"je Einwand ein Satz: {n} Einwände, aber {len(zeilen)} Zeile(n) – eine Zeile je Einwand, warum er erledigt ist")
    import json
    with db.schreiben(con):
        db.einfuegen(con, "plan_ereignis", projekt_id=pid, zeit_utc=db.jetzt(), von=von, art=gegenlesen.ERLEDIGT,
                     text=json.dumps({"thema": t["id"], "fassung": f["nr"], "text": "\n".join(zeilen)}, ensure_ascii=False))
    return status(con, finden(con, pid, t["id"]))


def _handlung(con, pid, von, name, was):
    t = finden(con, pid, name)
    s = status(con, t)
    if not (was == "zurueck" and ist_pruefer(con, pid, von, s)):       # A2351: der Prüfer, auf dessen Ja es wartet, gibt mit Grund zurück
        _nur_mensch(von, {"freigeben": "Freigeben", "zurueck": "Zurückgeben", "bearbeiten": "Bearbeiten", "markieren": "Löschen markieren",
                          "entmarkieren": "Markierung aufheben"}[was])
    if was == "freigeben":
        _einwaende_sperren(t, s, mensch=True)
    if was not in handlungen(s) and not (was == "freigeben" and s.get("freigeben_ohne_ja") and not s["markiert"]):   # A2555
        raise kern.AmwFehler(f"TH{t['id']} ist „{'zum Löschen markiert' if s['markiert'] else s['text']}“ – das geht gerade nicht"
                             f" (möglich: {', '.join(handlungen(s))})")
    return t, s


def freigeben(con, pid, von, name, erwartet=None):
    """erwartet (A2555): die Fassung, die der Mensch gesehen hat – nur die neueste wird freigegeben. Ist das Thema veraltet (neuer
    Beschluss nach der Zusammenfassung), heißt die Freigabe „gilt trotzdem weiter“: danach ist es nicht mehr veraltet."""
    t, s = _handlung(con, pid, von, name, "freigeben")
    if erwartet not in (None, "") and s["fassung"] != int(erwartet):
        raise kern.AmwFehler(f"TH{t['id']} hat inzwischen Fassung {s['fassung']} (du hast Fassung {erwartet} gesehen) – nichts"
                             " freigegeben; neu laden und die neueste Fassung ansehen")
    an = _an_pfleger(con, pid, t)
    vorher = tor(con, pid)
    uebergangen = s.get("ja_wer") if s["status"] == "ja" else None           # A2555: der Mensch gibt ohne das Ja des Prüfers frei
    alt = veraltet(con, t)
    extra = {**({"ja_uebergangen": uebergangen} if uebergangen else {}), **({"gilt_weiter": alt["b"]} if alt else {})}
    with db.schreiben(con):
        _ereignis(con, pid, von, "freigegeben", t["id"], fassung=s["fassung"], **extra)
        if alt:                                                               # A2555: „gilt trotzdem weiter“ – nicht mehr veraltet
            con.execute("UPDATE thema SET bestaetigt_utc = ?, bestaetigt_von = ? WHERE id = ?", (db.jetzt(), von, t["id"]))
        for w in uebergangen or []:
            if w["wer"] != kern.ENTWICKLER and w["wer"] in (kern.co_entwickler(con, pid), kern.lead(con, pid)):
                kern._posten(con, pid, "AMW", w["wer"], "info", f"TH{t['id']} „{t['name'][:60]}“ freigegeben ohne dein Ja (Fassung {s['fassung']})",
                             f"{kern.entwickler_name(con, pid)} hat Fassung {s['fassung']} selbst freigegeben – dein Ja als Prüfer"
                             " wird nicht mehr gebraucht (KR12: der Mensch entscheidet).")
        _tor_nachher(con, pid, von, vorher)                                   # A1913: die letzte Freigabe schließt das Tor
        if an:
            kern._posten(con, pid, "AMW", an, "info", f"Thema „{t['name'][:60]}“ freigegeben (Fassung {s['fassung']})",
                         f"TH{t['id']}: {kern.entwickler_name(con, pid)} hat Fassung {s['fassung']} freigegeben.")
    nach_freigabe(con, pid, t["id"], s["fassung"])   # A2950: Grob → Fein, kein Planer je Thema mehr
    return status(con, finden(con, pid, t["id"]))


OHNE_MEILENSTEIN = "thema_ohne_meilenstein"     # A2950 {"thema", "fassung"} – Auftrag an den Lead: Meilenstein vorschlagen


def nach_freigabe(con, pid, tid, fassung, von="AMW"):
    """A2950 (TH200 D „Folgen je Stand“, Grob → Fein für alle Projekte): eine Fassung ist freigegeben (Mensch, Co und Lead oder
    eigene Bearbeitung). Je verknüpftem offenem Meilenstein dieselben Folgen wie beim Ablösen (thema_abloesen.meilenstein_folgen):
    nicht fein geplant → nichts, fein geplant → Feinplaner plant neu, aktiv → Feinplaner mit Nacharbeit, fertig → nichts – A3075:
    angestoßen wird EINMAL je Thema und Fassung für alle zusammen (feinplanung.folgen_anstossen, nur der Unterschied). Ein Thema
    ohne Meilenstein in einem Projekt mit angenommenem Grobplan bekommt EINEN Auftrag an den Lead (je Fassung): Meilenstein
    vorschlagen (Vorschlagsweg A2517, danach plant der Feinplaner). Ohne Grobplan geht es über „Konzept abschließen“ (Grobplaner).
    Nichts bei „nichts zu bauen“ oder einem Thema, das nicht mehr aktiv ist. Rückgabe {"neu_geplant", "nacharbeit", "nichts",
    "auftrag"}."""
    from . import feinplanung, grobplan, thema_abloesen, verknuepfung
    aus = {"neu_geplant": [], "nacharbeit": [], "nichts": [], "auftrag": None}
    t = con.execute("SELECT status FROM thema WHERE id = ? AND projekt_id = ?", (int(tid), pid)).fetchone()
    if not t or t["status"] != "aktiv" or int(tid) in nichts_vermerkt(con, pid):
        return aus
    beleg = f"TH{tid} Fassung {fassung}"
    ms = verknuepfung.meilensteine_thema(con, tid)
    for m in ms:
        if m["status"] not in ("fertig", "verworfen"):
            aus[thema_abloesen.meilenstein_folgen(con, pid, m["bogen_id"], m["status"])].append(m["bogen_id"])
    feinplanung.folgen_anstossen(con, pid, int(tid), fassung, aus["neu_geplant"], aus["nacharbeit"], beleg, von=von)
    lead = kern.lead(con, pid)
    if not ms and lead and grobplan.angenommen(con, pid):
        if any(d.get("thema") == int(tid) and d.get("fassung") == fassung for d in _json_zeilen(con, pid, OHNE_MEILENSTEIN)):
            return aus
        with db.schreiben(con):
            _ereignis_frei(con, pid, von, OHNE_MEILENSTEIN, {"thema": int(tid), "fassung": fassung})
            aus["auftrag"] = kern._posten(con, pid, "AMW", lead, "auftrag",
                                          f"TH{tid} freigegeben, ohne Meilenstein – Meilenstein vorschlagen: amw bogen neu --thema TH{tid}",
                                          f"{beleg} ist freigegeben und hängt an keinem Meilenstein. Schlage einen vor (amw bogen neu"
                                          f" --thema TH{tid} …); nach der Grob-Freigabe plant der Feinplaner die Arbeitsgänge.")
    return aus


def ja_geben(con, pid, von, name):
    """A1937 (B2913): Co-Entwickler oder Lead gibt sein Ja zur aktuellen Fassung. Mit beiden Ja ist das Thema freigegeben
    (Ereignis thema_freigegeben, von AMW, „durch“ beide). Nur bei thema_freigabe = co+lead und nicht bei Themen „nur der Mensch“."""
    if freigabe_regel(con, pid) != "co+lead":
        raise kern.AmwFehler("Themen gibt in diesem Projekt der Mensch frei (thema_freigabe = mensch)")
    if kern.ist_co(con, pid, von):
        rolle = "co"
    elif von != kern.ENTWICKLER and kern.ist_lead(con, pid, von):
        rolle = "lead"
    else:
        raise kern.AmwFehler("Ein Ja zur Freigabe geben der Co-Entwickler und der Lead (B2913) – sonst gibt der Mensch frei")
    t = finden(con, pid, name)
    s = status(con, t)
    _einwaende_sperren(t, s)
    if s.get("nur_mensch"):
        raise kern.AmwFehler(f"TH{t['id']} bleibt beim Menschen (Löschen, Kosten, Schema oder Außenwirkung) – er gibt es frei")
    if s["markiert"] or s["status"] not in ("dich", "ja", "pruefen") or s["fassung"] is None:     # A2351: „ja“ wartet gerade auf dieses Ja
        raise kern.AmwFehler(f"TH{t['id']} ist „{s['text']}“ – da steht keine Freigabe an")
    an = _an_pfleger(con, pid, t)
    vorher = tor(con, pid)
    with db.schreiben(con):
        _ereignis(con, pid, von, "ja", t["id"], fassung=s["fassung"], rolle=rolle)
        j = jas(_ereignisse(con, pid, t["id"]), s["fassung"])
        frei = bool(j.get("co") and j.get("lead"))
        if frei:
            _ereignis(con, pid, "AMW", "freigegeben", t["id"], regel=True, fassung=s["fassung"], durch=[j["co"], j["lead"]], regel_von="B2913")
            _tor_nachher(con, pid, "AMW", vorher)
            for k in dict.fromkeys(x for x in (an, kern.ENTWICKLER) if x):
                kern._posten(con, pid, "AMW", k, "info", f"Thema „{t['name'][:60]}“ freigegeben von Co und Lead (Fassung {s['fassung']})",
                             f"TH{t['id']}: {j['co']} (Co-Entwickler) und {j['lead']} (Lead) haben Fassung {s['fassung']} freigegeben (B2913)."
                             " Zurückholen kann der Mensch jederzeit: amw thema zurueck … --notiz …")
    if frei:                                         # A2950: auch die Freigabe durch Co und Lead zieht die Folgen
        nach_freigabe(con, pid, t["id"], s["fassung"])
    return status(con, finden(con, pid, t["id"]))


def nur_mensch_setzen(con, pid, von, name, an=True):
    """A1937: Merker „nur der Mensch gibt frei“ – setzen Pfleger, Lead oder Mensch; aufheben nur der Mensch."""
    t = finden(con, pid, name)
    if an and not (von == kern.ENTWICKLER or von == t["pfleger"] or kern.ist_lead(con, pid, von)):
        raise kern.AmwFehler("„nur der Mensch“ setzen Pfleger, Lead oder Mensch")
    if not an and von != kern.ENTWICKLER:
        raise kern.AmwFehler("„nur der Mensch“ aufheben darf nur der Mensch")
    with db.schreiben(con):
        _ereignis(con, pid, von, "nur_mensch", t["id"], an=bool(an))
    return status(con, finden(con, pid, t["id"]))


def zurueck(con, pid, von, name, notiz):
    if not (notiz or "").strip():
        raise kern.AmwFehler("Zurück nur mit Notiz: was soll anders werden?")
    t, s = _handlung(con, pid, von, name, "zurueck")
    pruefer = von != kern.ENTWICKLER                  # A2351: nur der Prüfer kommt als Agent bis hier (_handlung)
    an = _an_pfleger(con, pid, t)
    with db.schreiben(con):
        _ereignis(con, pid, von, "zurueck", t["id"], regel=pruefer, fassung=s["fassung"], notiz=notiz.strip()[:2000])
        zurueck_bei = s["freigegeben"]
        if an and an != von:
            kern._posten(con, pid, "AMW", an, "auftrag", f"Thema „{t['name'][:60]}“ zurück: {notiz.strip()[:80]}",
                         f"TH{t['id']} (Fassung {s['fassung']}) – Notiz von {von if pruefer else kern.entwickler_name(con, pid)}:\n{notiz.strip()}\n\n"
                         f"Neue Fassung: amw thema pflegen TH{t['id']} --text-datei …")
    if zurueck_bei:                                   # K8 (A1942): ein freigegebenes Thema zurück → Meilensteine prüfen
        from . import planansicht
        try:
            planansicht.folgen_melden(con, pid, t["id"], "zurück")
        except Exception:                            # noqa: BLE001 – das Zurückgeben selbst gilt; die Meldung ist Zusatz
            pass
    return status(con, finden(con, pid, t["id"]))


def bearbeiten(con, pid, von, name, text, erwartet=None):
    """Der Mensch ändert den Text selbst – nur gegen die erwartete Fassung (D1326 A40). F5358 A: gilt als von ihm freigegeben,
    der Pfleger bekommt einen Hinweis; B: in Arbeit, der Pfleger einen Auftrag."""
    t, s = _handlung(con, pid, von, name, "bearbeiten")
    if not (text or "").strip():
        raise kern.AmwFehler("Text fehlt")
    if erwartet not in (None, "") and s["fassung"] != int(erwartet):
        raise kern.AmwFehler(f"TH{t['id']} hat inzwischen Fassung {s['fassung']} (du hast Fassung {erwartet} bearbeitet) –"
                             " nichts gespeichert; neu laden und noch einmal")
    an = _an_pfleger(con, pid, t)
    vorher = tor(con, pid)
    with db.schreiben(con):
        f = _fassung(con, t["id"])
        nr = (f["nr"] if f else 0) + 1
        db.einfuegen(con, "thema_fassung", thema_id=t["id"], nr=nr, text=text.strip(), von=von, zeit_utc=db.jetzt())
        _ereignis(con, pid, von, "bearbeitet", t["id"], fassung=nr)
        _tor_nachher(con, pid, von, vorher)                                   # A1913: eigene Bearbeitung gilt als Freigabe
        if an:
            kern._posten(con, pid, "AMW", an, "info" if BEARBEITEN_GIBT_FREI else "auftrag",
                         f"Thema „{t['name'][:60]}“: Text von {kern.entwickler_name(con, pid)} geändert (Fassung {nr})",
                         f"TH{t['id']} Fassung {nr} stammt vom Menschen – "
                         + ("sie gilt als freigegeben; prüfe die Folgen für andere Themen und Aufgaben." if BEARBEITEN_GIBT_FREI
                            else f"bitte einarbeiten und als neue Fassung liefern: amw thema pflegen TH{t['id']} --text-datei …"))
    thema_geaendert(con, pid, t["id"], nr)           # A1915: betroffene Aufgaben prüfen lassen
    if BEARBEITEN_GIBT_FREI:                         # A2950: die eigene Bearbeitung gilt als Freigabe → Folgen je Meilenstein
        nach_freigabe(con, pid, t["id"], nr)
    return status(con, finden(con, pid, t["id"]))


def markieren(con, pid, von, name, an=True):
    """Löschen markieren (B2894: gelöscht wird nichts – löschen tut der Mensch) bzw. die Markierung aufheben."""
    t, _ = _handlung(con, pid, von, name, "markieren" if an else "entmarkieren")
    vorher = tor(con, pid)
    with db.schreiben(con):
        _ereignis(con, pid, von, "markiert" if an else "entmarkiert", t["id"], fassung=None)
        _tor_nachher(con, pid, von, vorher)                                   # A1913: markierte zählen nicht
    return status(con, finden(con, pid, t["id"]))


def anlegen_mensch(con, pid, von, name, text):
    """F5360 A: der Mensch legt ein Thema an (Titel und Text) – danach „in Arbeit“ für die KI; der Lead bekommt einen Auftrag."""
    if not MENSCH_LEGT_AN:
        raise kern.AmwFehler("Themen entstehen aus dem Gespräch mit dem Co-Entwickler")
    _nur_mensch(von, "Thema anlegen")
    tid = neu(con, pid, von, name)
    if (text or "").strip():
        with db.schreiben(con):
            db.einfuegen(con, "thema_fassung", thema_id=tid, nr=1, text=text.strip(), von=von, zeit_utc=db.jetzt())
    lead = kern.lead(con, pid)
    if lead and lead != kern.ENTWICKLER:
        with db.schreiben(con):
            kern._posten(con, pid, "AMW", lead, "auftrag", f"Neues Thema von {kern.entwickler_name(con, pid)}: „{name.strip()[:60]}“",
                         f"TH{tid}: Pfleger setzen (amw thema einstellen TH{tid} --pfleger …) und ausarbeiten.")
    return tid


def fuer_dich(con, pid):
    """Themen, die auf den Menschen warten (F5359: „neu prüfen“ nur mit NEU_PRUEFEN_FUER_DICH), nicht zum Löschen markiert."""
    zaehlt = ("dich", "pruefen") if NEU_PRUEFEN_FUER_DICH else ("dich",)
    aus = []
    for t in con.execute("SELECT * FROM thema WHERE projekt_id = ? ORDER BY name", (pid,)).fetchall():
        s = status(con, t)
        if not s["markiert"] and s["status"] in zaehlt:
            aus.append({"id": t["id"], "name": t["name"], **s})
    return aus


# --- Tor Konzept (A1913, D1304 v12 §2, Marcel W2449): kein Knopf „Tor schließen“ – das Tor schließt automatisch mit der letzten
# nötigen Freigabe; vorher sagt die Oberfläche „Damit schließt das Tor Konzept“. Der Zustand wird abgeleitet (kein Statusfeld):
# zu, wenn es zählende Themen gibt und alle freigegeben sind (markierte und das Auffang-Thema zählen nicht, A2930). Wird danach eines zurückgegeben, neu
# angelegt, neu vorgelegt oder auf „neu prüfen“ gesetzt, ist es wieder offen. Das Ereignis tor_geschlossen (Themen mit
# Fassungsnummern) hält nur fest, wann und womit es schloss – zur Nachvollziehbarkeit.
TORE = ("konzept", "grobplanung", "feinplanung", "umsetzung", "abschluss")
TOR_GESCHLOSSEN = "tor_geschlossen"


def _zustaende(con, pid):
    return {t["id"]: status(con, t) for t in con.execute("SELECT * FROM thema WHERE projekt_id = ?", (pid,)).fetchall()}


def _tor_aus(z):
    zaehlt = {k: s for k, s in z.items() if not s["markiert"] and s["status"] != "quer"}     # A2930: das Auffang-Thema zählt nicht
    n = sum(s["status"] == "frei" for s in zaehlt.values())
    zu = bool(zaehlt) and n == len(zaehlt)
    return {"tor": TORE[1] if zu else TORE[0], "konzept_zu": zu, "n": n, "g": len(zaehlt)}


def tor(con, pid, tid=None):
    """Wo das Projekt steht: {"tor": konzept|grobplanung, "konzept_zu", "n" (freigegeben), "g" (zählende Themen)}; mit tid dazu
    "schliesst": die Handlungen an diesem Thema, mit denen das Tor Konzept jetzt schlösse (für den Hinweis vorher)."""
    z = _zustaende(con, pid)
    aus = _tor_aus(z)
    if tid is not None and tid in z and not aus["konzept_zu"]:
        s = z[tid]
        nachher = {"freigeben": dict(s, status="frei", markiert=False),
                   "bearbeiten": dict(s, status="frei" if BEARBEITEN_GIBT_FREI else "arbeit", markiert=False),
                   "markieren": dict(s, markiert=True), "entmarkieren": dict(s, markiert=False)}
        hs = (*handlungen(s), *(("freigeben",) if s.get("freigeben_ohne_ja") and not s["markiert"] else ()))   # A2555
        aus["schliesst"] = [h for h in hs if h in nachher and _tor_aus({**z, tid: nachher[h]})["konzept_zu"]]
    elif tid is not None:
        aus["schliesst"] = []
    return aus


def _tor_nachher(con, pid, von, vorher):
    """In der Transaktion des Aufrufers, nach der Handlung: schloss sie das Tor Konzept, das Ereignis dazu schreiben."""
    import json
    z = _zustaende(con, pid)
    if vorher["konzept_zu"] or not _tor_aus(z)["konzept_zu"]:
        return
    themen_ = [{"thema": k, "fassung": s["fassung"]} for k, s in sorted(z.items()) if not s["markiert"] and s["status"] != "quer"]
    db.einfuegen(con, "plan_ereignis", projekt_id=pid, zeit_utc=db.jetzt(), von=von, art=TOR_GESCHLOSSEN,
                 text=json.dumps({"tor": TORE[0], "themen": themen_}, ensure_ascii=False))


def tor_ereignisse(con, pid):
    """Wann das Tor Konzept schloss und mit welchen Themen und Fassungen (neueste zuerst)."""
    import json
    aus = []
    for r in con.execute("SELECT id, von, zeit_utc, text FROM plan_ereignis WHERE projekt_id = ? AND art = ? ORDER BY id DESC",
                         (pid, TOR_GESCHLOSSEN)):
        try:
            aus.append({"id": r["id"], "von": r["von"], "zeit_utc": r["zeit_utc"], **json.loads(r["text"])})
        except ValueError:
            continue
    return aus


def konzept_zeile(con, pid, kennung):
    """A1949 (Co #30170, W2458): was ein Agent nach Start oder Kompaktierung liest – das Einstiegs-Thema des Projekts
    (Projekt-Einstellung konzept_einstieg) und nur das Thema seines laufenden Pakets; keine Konzept-Dokumente. Ohne laufendes
    Paket nur der Einstieg; ohne beides None."""
    import json
    from . import arbeitsliste
    r = con.execute("SELECT einstellungen FROM projekt WHERE id = ?", (pid,)).fetchone()
    try:
        einstieg = json.loads((r[0] if r else None) or "{}").get("konzept_einstieg")
    except ValueError:
        einstieg = None
    teile = []
    if einstieg:
        try:
            t = finden(con, pid, einstieg)
            teile.append(f"TH{t['id']} {t['name']} (Einstieg)")
        except kern.AmwFehler:
            pass
    a = arbeitsliste.laufend(con, pid, kennung)
    lesen = [f"TH{t['id']}" for t in ([finden(con, pid, einstieg)] if teile else [])]
    if a:
        ts = [finden(con, pid, x) for x in verweise(con, pid, a["id"])]
        if ts:
            teile.append(f"dein Paket A{a['id']} → " + ", ".join(f"TH{t['id']} {t['name']} (Fassung {status(con, t)['fassung'] or '–'})"
                                                                for t in ts))
            lesen += [f"TH{t['id']}" for t in ts]
        else:
            teile.append(f"dein Paket A{a['id']} hat noch kein Thema")
    if not teile:
        return None
    return ("Konzept: " + " · ".join(teile) + " – lesen: " + " · ".join(f"amw thema zeige {x}" for x in dict.fromkeys(lesen))
            + (" (nur diese; abgelöste Konzept-Dokumente nicht)" if lesen else ""))


def kontext_zeilen(con, pid, kennung):
    z = []
    s = con.execute("SELECT * FROM thema WHERE projekt_id = ? AND stil = 1", (pid,)).fetchone()
    if s:
        z.append(f"Projekt-Stil: amw thema zeige TH{s['id']} („{s['name']}“, Pfleger {s['pfleger'] or '–'}) – Grafik-Arbeit"
                 " danach richten; eine Abweichung ist eine Frage")
    veraltet = [t for t in con.execute("SELECT * FROM thema WHERE projekt_id = ? AND pfleger = ?", (pid, kennung)).fetchall()
                if stand(con, t)[0] == "veraltet"]
    if veraltet:
        z.append("Du pflegst, veraltet: " + "; ".join(f"TH{t['id']} {t['name'][:50]} (seit B{stand(con, t)[1]})" for t in veraltet)
                 + " – amw thema pflegen|bestaetigen")
    return z


# --- Themen → Aufgaben (A1915, D1304 v12 §1.3/§6d): Änderungen wirken von oben nach unten, nur Betroffenes wird gemeldet ---------
# Je Setzen/Lösen ein Ereignis „aufgabe_thema“ (aufgabe_id, Text JSON {"aufgabe", "thema", "an"}) als Protokoll; die Quelle ist seit
# A3013 die Verknüpfung aufgabe_thema (verknuepfung, A3008 schreibt sie mit) – außer B4 (ohne Meilenstein). Den Status ändert das nie.
VERWEIS = "aufgabe_thema"


def verweise(con, pid, aid):
    """Themen (Nummern), zu denen der Arbeitsgang gehört – A3013 (TH200 B3/E4): aus der Verknüpfung aufgabe_thema; die
    Verweis-Ereignisse sind nur Protokoll. Ausnahme B4: ein Arbeitsgang ohne Meilenstein hat keine Zeile, für ihn gilt der Verweis."""
    if getattr(con, "merker", None) is None:
        return _verweise_alle(con, pid, aid).get(aid, [])
    return list(verweise_alle(con, pid).get(aid, []))       # A2081: in einer Anfrage oder Runde alle des Projekts mit einem Abruf


def verweise_alle(con, pid):
    """A3013: {Arbeitsgang: [Themen]} des ganzen Projekts wie verweise() – die eine Stelle, an der Leser die Themen ihrer Pakete
    holen (Karte, Leitstand, Planansicht, Konzeptänderung, Lücken). Nicht verändern: im Merker teilen sich alle denselben Wert."""
    from . import einmal
    return einmal.einmal(con, ("verweise", pid), lambda: _verweise_alle(con, pid))


def _verweise_alle(con, pid, aid=None):
    # Eine Abfrage (wie vorher – die Leitstand-Obergrenze zählt Abfragen, A2006): die Zeilen aus aufgabe_thema und, für B4, die
    # Verweis-Ereignisse der Arbeitsgänge ohne Meilenstein – ohne Zeile bleibt dort der jüngste Verweis je Thema die Angabe.
    nur = "" if aid is None else " AND a.id = ?"
    arg = (pid,) if aid is None else (pid, aid)
    je, b4 = {}, []
    for r in con.execute("SELECT 0 AS q, v.id AS n, v.aufgabe_id, v.thema_id, NULL AS text FROM aufgabe_thema v"
                         " JOIN aufgabe a ON a.id = v.aufgabe_id WHERE a.projekt_id = ?" + nur +
                         " UNION ALL SELECT 1, e.id, e.aufgabe_id, NULL, e.text FROM plan_ereignis e JOIN aufgabe a ON a.id = e.aufgabe_id"
                         " WHERE e.projekt_id = ? AND e.art = ? AND a.bogen_id IS NULL" + nur + " ORDER BY 1, 2", arg + arg[:1] + (VERWEIS,) + arg[1:]):
        if r["q"] == 0:
            je.setdefault(r["aufgabe_id"], []).append(r["thema_id"])
        else:
            b4.append(r)
    for a, ts in _verweise_aus(b4).items():
        if a not in je and ts:
            je[a] = ts
    return {a: sorted(ts) for a, ts in je.items()}


def verweise_protokoll(con, pid, aid=None):
    """{Arbeitsgang: [Themen]} nach den Verweis-Ereignissen (der jüngste Eintrag je Thema gilt) – nur das Protokoll; gelesen nur für
    B4 (oben) und vom einmaligen Umzug der Verweise in die Verknüpfungen (A2928). Alle anderen lesen verweise()/verweise_alle()."""
    return _verweise_aus(con.execute("SELECT aufgabe_id, text FROM plan_ereignis WHERE projekt_id = ? AND art = ?"
                                     + ("" if aid is None else " AND aufgabe_id = ?") + " ORDER BY id",
                                     (pid, VERWEIS) + (() if aid is None else (aid,))))


def _verweise_aus(zeilen):
    import json
    je = {}
    for r in zeilen:
        try:
            d = json.loads(r["text"])
        except ValueError:
            continue
        je.setdefault(r["aufgabe_id"], {})[d.get("thema")] = bool(d.get("an"))
    return {aid: sorted(k for k, v in an.items() if v and k) for aid, an in je.items()}


def verweise_setzen(con, pid, von, aid, namen, entfernen=False):
    """`amw aufgabe aendern N --thema TH3,TH5` (dazu) bzw. `--ohne-thema TH3` (lösen). Lead, Mensch, Co-Entwickler oder der
    Agent der Aufgabe. Rückgabe: die Themen danach."""
    import json
    from . import bezug_erben
    a = con.execute("SELECT * FROM aufgabe WHERE id = ? AND projekt_id = ?", (aid, pid)).fetchone()
    if not a:
        raise kern.AmwFehler(f"A{aid} gibt es nicht")
    if not (kern.ist_lead(con, pid, von) or kern.ist_co(con, pid, von) or (a["agent"] and a["agent"] == von)):
        raise kern.AmwFehler("Themen einer Aufgabe setzen Lead, Entwickler, Co-Entwickler oder ihr Agent")
    tids = list(dict.fromkeys(finden(con, pid, n)["id"] for n in namen if str(n).strip()))
    if not tids:
        raise kern.AmwFehler("welche Themen? z. B. --thema TH3,TH5")
    vorher = set(verweise(con, pid, aid))
    with db.schreiben(con):
        for tid in tids:
            if (tid in vorher) != (not entfernen):           # nur echte Änderungen eintragen
                db.einfuegen(con, "plan_ereignis", projekt_id=pid, zeit_utc=db.jetzt(), von=von, art=VERWEIS, aufgabe_id=aid,
                             text=json.dumps({"aufgabe": aid, "thema": tid, "an": not entfernen}))
            if entfernen:                                    # A3008: die feste Verknüpfung folgt dem Verweis
                con.execute("DELETE FROM aufgabe_thema WHERE aufgabe_id = ? AND thema_id = ?", (aid, tid))
            else:
                bezug_erben.arbeitsgang_eintragen(con, aid, tid, von)
    return verweise(con, pid, aid)


def aufgaben_zu(con, pid, tid, alle=False):
    """Offene Aufgaben (nicht fertig/verworfen), die gerade auf das Thema verweisen – mit alle=True auch fertige und verworfene
    (A1976: der Planer sieht, was zum Thema schon gebaut ist)."""
    aus = []
    for aid in sorted(a for a, ts in verweise_alle(con, pid).items() if int(tid) in ts):   # A3013: aus aufgabe_thema (B4: Verweis)
        a = con.execute("SELECT * FROM aufgabe WHERE id = ? AND projekt_id = ?", (aid, pid)).fetchone()
        if a and (alle or a["status"] not in ("fertig", "verworfen")):
            aus.append(a)
    return aus


def _war_freigegeben(con, pid, tid, nr):
    """Gab es vor Fassung `nr` eine Freigabe (bzw. eine eigene Bearbeitung des Menschen, F5358 A)?"""
    arten = (EREIGNIS["freigegeben"], EREIGNIS["bearbeitet"]) if BEARBEITEN_GIBT_FREI else (EREIGNIS["freigegeben"],)
    return any(e["art"] in arten and (e.get("fassung") or 0) < nr for e in _ereignisse(con, pid, tid))


def fassung_vorher(con, pid, tid, nr):
    """A3075: die zuletzt freigegebene Fassung vor Fassung `nr` (wie _war_freigegeben) – Grundlage des Unterschieds für den
    Nachtrag – oder None."""
    arten = (EREIGNIS["freigegeben"], EREIGNIS["bearbeitet"]) if BEARBEITEN_GIBT_FREI else (EREIGNIS["freigegeben"],)
    vor = [e["fassung"] for e in _ereignisse(con, pid, tid) if e["art"] in arten and 0 < (e.get("fassung") or 0) < nr]
    return max(vor) if vor else None


def thema_geaendert(con, pid, tid, nr):
    """A1915: Ein freigegebenes Thema hat eine neue Fassung (vom Pfleger oder vom Menschen) → die offenen Aufgaben mit Verweis
    gehen als „Thema geändert – prüfen“ an ihren Agenten, eine Nachricht je Agent. p-Pakete haben keinen eigenen Agenten:
    ihre Zeile geht an den Lead, ein laufendes wird nicht unterbrochen. Kein Status wird gesetzt. Rückgabe {Empfänger: [A…]}."""
    from . import arbeitspaket
    if not _war_freigegeben(con, pid, tid, nr):
        return {}
    try:                                              # K8 (A1942): auch die Ebene Meilenstein – Vorschlag an den Lead
        from . import planansicht
        planansicht.folgen_melden(con, pid, tid, f"Fassung {nr}")
    except Exception:                                 # noqa: BLE001 – die Meldung darf die Fassung nie verhindern
        pass
    t = finden(con, pid, tid)
    lead = kern.lead(con, pid)
    je = {}
    for a in aufgaben_zu(con, pid, tid):
        f = arbeitspaket.lesen(con, a["id"])
        p = f.get("art") == "p"
        an = lead if p or not a["agent"] or a["agent"] == kern.ENTWICKLER else a["agent"]
        if not an or an == kern.ENTWICKLER:
            continue
        zusatz = (" – p-Paket läuft weiter, nach dem Lauf prüfen" if f.get("zustand") == "laeuft" else " – p-Paket") if p else ""
        je.setdefault(an, []).append((a["id"], f"A{a['id']} [{a['status']}] {a['titel'][:90]}{zusatz}"))
    if not je:
        return {}
    with db.schreiben(con):
        for an, zeilen in je.items():
            kern._posten(con, pid, "AMW", an, "meldung",
                         f"Thema geändert – prüfen: TH{tid} „{t['name'][:60]}“ (Fassung {nr}), {len(zeilen)} Aufgabe(n)",
                         f"TH{tid} „{t['name']}“ hat Fassung {nr} – vorher war es freigegeben. Diese Aufgaben verweisen darauf:\n"
                         + "\n".join(f"- {z}" for _, z in zeilen)
                         + f"\n\nPrüfe, ob sie noch passen: amw thema zeige TH{tid}. Passt etwas nicht mehr, frage den Lead"
                           " oder passe die Aufgabe an. Der Status der Aufgaben bleibt, wie er ist.")
    return {an: [aid for aid, _ in zeilen] for an, zeilen in je.items()}


# --- Lücken Thema ↔ Paket (A1947, Marcel W2458, Co #30113): kein Paket ohne Thema, kein freigegebenes Thema ohne Paket ---------
# Die AMW zeigt beide Lücken selbst (Planung, Fakt-Zeile) und weckt den Lead einmal je neuer Lücke (Dienst-Runde). Vermerke ohne
# Schemaänderung als Ereignisse: „nichts zu bauen“ je Thema (Grund; auch der Planer aus A1940 schreibt es) und „ohne Thema“ je
# Aufgabe (Grund: interne Pflege – Aufräumen, Fehlerbehebung).
NICHTS_ZU_BAUEN = "thema_nichts_zu_bauen"      # {"thema", "grund", "an"} – ohne "an" (Planer, A1940) gilt es als gesetzt
OHNE_THEMA = "aufgabe_ohne_thema"              # {"aufgabe", "grund"} – alte Vermerke, nur noch gelesen (A2930: Auffang-Thema statt Grund)
LUECKE_GEMELDET = "luecke_gemeldet"            # {"art": "thema" | "paket", "id"} – je Lücke einmal an den Lead


def nichts_zu_bauen(con, pid, von, name, grund, aufheben=False):
    """`amw thema vermerk TH<n> --nichts-zu-bauen --grund …` (bzw. --aufheben): Lead, Mensch oder Co-Entwickler."""
    if not (kern.ist_lead(con, pid, von) or kern.ist_co(con, pid, von)):
        raise kern.AmwFehler("„nichts zu bauen“ vermerken Lead, Mensch oder Co-Entwickler")
    if not aufheben and not (grund or "").strip():
        raise kern.AmwFehler("Grund fehlt: warum braucht das Thema kein Paket? (--grund …)")
    t = finden(con, pid, name)
    with db.schreiben(con):
        _ereignis_frei(con, pid, von, NICHTS_ZU_BAUEN, {"thema": t["id"], "grund": (grund or "").strip()[:1000], "an": not aufheben})
    return t["id"]


def _ereignis_frei(con, pid, von, art, daten, aufgabe_id=None):
    import json
    db.einfuegen(con, "plan_ereignis", projekt_id=pid, zeit_utc=db.jetzt(), von=von, art=art, aufgabe_id=aufgabe_id,
                 text=json.dumps(daten, ensure_ascii=False))


def erben(con, pid, von, alt, neu):
    """A2697/A2930: der Nachtrag `neu` übernimmt die Themen-Verweise der Aufgabe `alt` – ohne sie das Auffang-Thema „gilt für alle“
    (bezug_erben). In der Transaktion des Aufrufers, ohne Rechteprüfung (die hat aufgabe_nachtrag schon gemacht)."""
    from . import bezug_erben
    return bezug_erben.zuordnen(con, pid, von, neu, verweise(con, pid, alt), offen=True)


def _json_zeilen(con, pid, art):
    import json
    for r in con.execute("SELECT text FROM plan_ereignis WHERE projekt_id = ? AND art = ? ORDER BY id", (pid, art)):
        try:
            yield json.loads(r[0])
        except ValueError:
            continue


def nichts_vermerkt(con, pid):
    """{Thema: Grund} – Themen mit gültigem Vermerk „nichts zu bauen“ (der jüngste Eintrag je Thema gilt)."""
    aus = {}
    for d in _json_zeilen(con, pid, NICHTS_ZU_BAUEN):
        if d.get("an", True):
            aus[d.get("thema")] = d.get("grund") or ""
        else:
            aus.pop(d.get("thema"), None)
    return aus


def luecken(con, pid):
    """{"thema_ohne_paket": [{id, name}], "paket_ohne_thema": [{id, titel, agent, status}]} – nur, wenn das Projekt Themen hat.
    Thema ohne Paket: freigegeben (nicht zum Löschen markiert), keine verknüpfte Aufgabe (offen oder fertig; verworfene zählen
    nicht) und kein Vermerk „nichts zu bauen“. Paket ohne Thema: offene Aufgabe (nicht fertig/verworfen) ohne Thema-Verweis und
    ohne Vermerk „ohne Thema“."""
    themen_ = con.execute("SELECT * FROM thema WHERE projekt_id = ? ORDER BY name", (pid,)).fetchall()
    if not themen_:
        return {"thema_ohne_paket": [], "paket_ohne_thema": []}
    verweis = verweise_alle(con, pid)                # A3013: Aufgabe → Themen aus aufgabe_thema (B4: Verweis)
    status =dict(con.execute("SELECT id, status FROM aufgabe WHERE projekt_id = ?", (pid,)).fetchall())
    verknuepft = {t for aid, ts in verweis.items() if status.get(aid) not in (None, "verworfen") for t in ts}
    nichts = nichts_vermerkt(con, pid)
    ohne = {d.get("aufgabe") for d in _json_zeilen(con, pid, OHNE_THEMA)}
    tl = []
    for t in themen_:
        s = status_(con, t)
        if s["status"] == "frei" and not s["markiert"] and t["id"] not in verknuepft and t["id"] not in nichts:
            tl.append({"id": t["id"], "name": t["name"]})
    pl = [{"id": a["id"], "titel": a["titel"], "agent": a["agent"], "status": a["status"]}
          for a in con.execute("SELECT id, titel, agent, status FROM aufgabe WHERE projekt_id = ? AND status NOT IN ('fertig', 'verworfen')"
                               " ORDER BY id", (pid,)).fetchall()
          if not verweis.get(a["id"]) and a["id"] not in ohne]
    return {"thema_ohne_paket": tl, "paket_ohne_thema": pl}


status_ = status                                 # luecken() hat eine lokale Variable „status“


LUECKE_KURZ = "Lücken Thema ↔ Paket: "


def luecken_erledigen(con, pid):
    """A2172: offene Lücken-Fragen (A1947) schließen, wenn keine der darin genannten Lücken mehr offen ist (Paket fertig, verworfen
    oder verknüpft; Thema mit Paket oder „nichts zu bauen“). Gekürzte Fragen („… und n weitere“) bleiben offen. In der Transaktion
    des Aufrufers. Rückgabe: geschlossene Nachrichten."""
    import re
    offen = con.execute("SELECT DISTINCT n.id, n.text FROM nachricht n JOIN empfang e ON e.nachricht_id = n.id WHERE n.projekt_id = ?"
                        " AND n.von = 'AMW' AND n.kurz LIKE ? AND e.status != 'erledigt'", (pid, LUECKE_KURZ + "%")).fetchall()
    if not offen:
        return []
    l = luecken(con, pid)
    noch = {f"TH{x['id']}" for x in l["thema_ohne_paket"]} | {f"A{x['id']}" for x in l["paket_ohne_thema"]}
    zu = [n["id"] for n in offen if "… und " not in (n["text"] or "")
          and not set(re.findall(r"^- ((?:TH|A)\d+) ", n["text"] or "", re.M)) & noch]
    if zu:
        con.execute(f"UPDATE empfang SET status = 'erledigt', erledigt_utc = ?, bemerkung = coalesce(bemerkung, ?) WHERE status != 'erledigt'"
                    f" AND nachricht_id IN ({','.join('?' * len(zu))})", (db.jetzt(), "von der AMW geschlossen: keine Lücke mehr offen", *zu))
    return zu


def luecken_melden(con, pid):
    """Dienst-Runde: neue Lücken (noch nie gemeldet) einmal als Frage an den Lead – nicht täglich wiederholt. Rückgabe: Texte."""
    lead = kern.lead(con, pid)
    if not lead or lead == kern.ENTWICKLER:
        return []
    l = luecken(con, pid)
    schon = {(d.get("art"), d.get("id")) for d in _json_zeilen(con, pid, LUECKE_GEMELDET)}
    neu_t = [x for x in l["thema_ohne_paket"] if ("thema", x["id"]) not in schon]
    neu_p = [x for x in l["paket_ohne_thema"] if ("paket", x["id"]) not in schon]
    with db.schreiben(con):                          # A2172: auch Lücken schließen, die über Themen wegfielen
        luecken_erledigen(con, pid)
    if not neu_t and not neu_p:
        return []
    teile = ([f"{len(neu_t)} freigegebene(s) Thema/Themen ohne Paket"] if neu_t else []) + ([f"{len(neu_p)} Paket(e) ohne Thema"] if neu_p else [])
    text = ("Die AMW hat Lücken zwischen Themen und Paketen gefunden (A1947):\n"
            + "".join(f"\n- TH{x['id']} {x['name']} – freigegeben, aber kein Paket" for x in neu_t)
            + "".join(f"\n- A{x['id']} {x['titel'][:80]} ({x['agent'] or '–'}, {x['status']}) – ohne Thema" for x in neu_p[:40])
            + (f"\n- … und {len(neu_p) - 40} weitere" if len(neu_p) > 40 else "")
            + "\n\nSchließen: Paket anlegen bzw. verknüpfen (amw aufgabe aendern <nr> --thema TH…), „nichts zu bauen“ vermerken"
              " (amw thema vermerk TH… --nichts-zu-bauen --grund …) oder ohne fachliches Thema an das Auffang-Thema"
              " (amw aufgabe aendern <nr> --thema \"gilt für alle\"). Jede Lücke meldet die AMW nur einmal; offen stehen sie in der Planung.")
    with db.schreiben(con):
        kern._posten(con, pid, "AMW", lead, "frage", LUECKE_KURZ + " · ".join(teile), text)
        for x in neu_t:
            _ereignis_frei(con, pid, "AMW", LUECKE_GEMELDET, {"art": "thema", "id": x["id"]})
        for x in neu_p:
            _ereignis_frei(con, pid, "AMW", LUECKE_GEMELDET, {"art": "paket", "id": x["id"]}, aufgabe_id=x["id"])
    return [f"{pid}: " + " · ".join(teile)]
