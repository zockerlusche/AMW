"""Wächter für kopflose Arbeiter (M50 S4 / A1847) – harte Startregeln, Plätze, Wartungsmodus, Protokoll (D1258 v4 §5;
D1270 Nr. 6, 9, 14, 17, 34, 35; Regel 8 nach Marcel F5344 / B2891).

Bevor die AMW ein Paket der Art p startet, fragt sie hier. Jede Regel hat eine Nummer; „nicht gestartet, Regel N“ steht
im Planungs-Protokoll (plan_ereignis „waechter“, nur bei Änderung – kein Protokoll-Rauschen bei jeder Runde).
Regel 10 ist der Aus-Schalter: ohne eingerichtete Plätze (plaetze = 0) startet nichts, die AMW arbeitet wie bisher.
Regel 6 („Abnahme vor dem Bau rot“) braucht den vorbereiteten Platz – der Starter (S5) prüft sie mit abnahme.rot_vor_bau
und meldet das Ergebnis über `regel6`.

Wartungsmodus und Pause sind ein Zustand dieses PCs (%LOCALAPPDATA%\\amw\\waechter.json): eine Auslieferung (jedes Projekts) setzt
den Wartungsmodus und wartet, bis laufende p-Pakete enden; zweimal hintereinander „unklar“/„abgebrochen“ setzt die Pause.
Beides hebt der Lead oder der Mensch auf (amw waechter weiter); die Pause nach einer Fehlserie endet seit A2280 auch von selbst
(FEHLSERIE_PAUSE_MIN), danach zählen nur neue Enden.
"""
import datetime
import json
import os
import re
import time

from . import db

REGELN = {
    1: "Art p ohne Abnahme-Befehl oder ohne Bereiche",
    2: "Bereiche überschneiden sich mit einem anderen Paket",
    3: "Art p mit Grafikkarte/Bildschirm oder Gewicht schwer – nicht in Stufe 1",
    4: "alle Headless-Agenten belegt",
    5: "gesperrte Bereiche im Paket",
    6: "Abnahme vor dem Bau schon grün – sie prüft nichts",
    7: "Grüne Pakete warten auf das Live",                              # A2671 (B3010): nicht mehr „Wartungsmodus“
    8: "Wochenlimit des Kontos an der Grenze (Einstellung limit_halt)",
    9: "zweimal hintereinander unklar oder abgebrochen – Pause",
    10: "keine Headless-Agenten eingerichtet",
    11: "neue Claude-Code-Version noch nicht geprüft – die AMW prüft sie selbst (Negativprobe)",
    12: "Projekt ausgeschaltet (Projekt-Schalter aus oder probe)",
    13: "Anbieter in diesem Projekt nicht freigegeben (gibt nur der Mensch frei)",
    14: "Anbieter mit dieser Claude-Code-Version noch nicht geprüft – die AMW prüft ihn selbst (Negativprobe)",
    16: "wartet auf ein Paket, mit dem es nacheinander laufen soll",      # A2153: nie gleichzeitig / gleiche Ressource
    17: "ein Headless-Lauf fiel aus (Anmeldung, Netz oder Limit) – keine neuen Starts bis amw waechter weiter",   # A2289
    18: "Festplatte fast voll (rot) – kein neuer Headless-Start",                                       # A2280
    19: "kein Arbeitsordner für das Projekt – Frage an dich in „Für dich“",                              # A2851
    20: "Pause für alles",                          # A2855: die Pause von Hand (pause.an, Workbench) – nicht Regel 9 (Fehlserie)
    21: "wartet hinter einem Haltepunkt im Ablauf – startet nach „weiter“",   # A2891: Stopp, Backup, Volltest, Pause (kein Prüfpunkt)
}
ARBEITSORDNER = 19
HALTEPUNKT = 21
ARBEITEND = ("laeuft", "abgegeben", "abnahme")   # A1925: zählt für die PC-Grenze (plaetze_pc) – merge_reihe arbeitet nicht mehr
WARTEN = {2, 4, 7, 8, 9, 11, 14, 15, 16, 17, 18, 19, 20, 21}               # vorübergehend: später erneut prüfen; die anderen: nicht starten, Lead melden
def limit_grenze(con, pid):
    """A2178 (Marcel 26.11.): die Grenze für Headless ist die Einstellung limit_halt (Vorgabe 95, PC-weit; ein Projekt nur strenger),
    nicht fest 80 %. None = aus (keine Grenze)."""
    from . import limithalt
    return limithalt.schwelle(con, pid)
LAUFEND = ("laeuft", "abgegeben", "abnahme", "merge_reihe")   # P245: der Platz bleibt bis zum Merge belegt (Resume nur dort)


def _datei():
    return os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"), "amw", "waechter.json")


def zustand():
    """{"wartung": {"seit", "grund"} | None, "pause": {"seit", "grund", "bis"?} | None} – PC-weit, nur Ausfall (Regel 17) und Fehlserie
    (Regel 9). Eine Pause mit abgelaufenem Ende (A2042) gilt nicht mehr. A2989: die Pause von Hand gilt nur im Projekt (pause_fuer) –
    eine Hand-Pause, die noch in der Datei steht (art hand oder ohne art und nicht die Fehlserie), gilt nicht mehr für alle."""
    try:
        with open(_datei(), encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError):
        d = {}
    pause = d.get("pause")
    if pause and pause.get("bis") and pause["bis"] <= _jetzt():
        pause = None
    if pause and not _pc_weit(pause):
        pause = None
    return {"wartung": d.get("wartung"), "pause": pause}


def _pc_weit(p):
    """Ausfall oder Fehlserie (auch eine Fehlserie von vor A2855 ohne art, an ihrem Text) – sonst war es die Pause von Hand."""
    return bool(p.get("ausfall")) or p.get("art") == "fehlserie" or (not p.get("art") and str(p.get("grund") or "").startswith("zweimal hintereinander"))


def pause_fuer(con, pid):
    """A2989: die Pause, die für das Projekt pid gilt – die des PCs (Ausfall, Fehlserie) oder die von Hand im Projekt (Ereignis pause_an,
    pause.aktuell; mit abgelaufenem Ende nicht mehr) als {"seit", "grund", "bis"?, "art": "hand"}; sonst None."""
    from . import pause
    if p := zustand()["pause"]:
        return p
    h = pause.aktuell(con, pid)
    if not h or (h.get("bis") and h["bis"] <= _jetzt()):
        return None
    return {"seit": h["seit"], "grund": h.get("grund"), "art": "hand", **({"bis": h["bis"]} if h.get("bis") else {})}


def _roh():
    try:
        with open(_datei(), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


LIVE_WARTET = "Grüne Pakete warten auf das Live – neue p-Pakete erst danach"


def live_wartet():
    """A2467 Punkt 13 (CCamwTL #41322): {"seit", "pakete"} solange ein grünes Paket der AMW auf das Live wartet, weil p-Pakete laufen –
    dann startet der Wächter keine neuen p-Pakete (die laufenden enden normal); sonst None. Kein Wartungsmodus: niemand wartet darauf."""
    return _roh().get("live_wartet") or None


def live_wartet_an(pakete):
    if (live_wartet() or {}).get("pakete") != list(pakete):
        _setzen(live_wartet={"seit": _jetzt(), "pakete": list(pakete)})


def live_wartet_aus():
    if live_wartet():
        _setzen(live_wartet=None)


def wartung_verlauf():
    """A2214 (W2500): die letzten Wechsel des Wartungsmodus [{"zeit", "an", "grund"}] – für „Zuletzt“ im Leitstand."""
    return list(_roh().get("wartung_verlauf") or [])


def _setzen(**werte):
    d = {**_roh(), **zustand()}                      # A2214: auch was zustand() nicht zeigt (wartung_verlauf) bleibt erhalten
    d.update(werte)
    os.makedirs(os.path.dirname(_datei()), exist_ok=True)
    tmp = _datei() + f".{os.getpid()}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False)
    os.replace(tmp, _datei())


def _jetzt():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def wartung_an(grund, kette=None):
    """kette (A2136): Prozess der Auslieferung, die ihn setzt – bricht sie ab, darf die nächste ihn übernehmen und beenden."""
    _setzen(wartung={"seit": _jetzt(), "grund": grund, **({"kette": kette} if kette else {})},
            wartung_verlauf=(wartung_verlauf() + [{"zeit": _jetzt(), "an": True, "grund": grund}])[-20:])


def wartung_von_kette():
    """Hat eine Auslieferung den Wartungsmodus gesetzt, die nicht mehr läuft (oder dieser Prozess selbst)? Ein von Hand gesetzter nie."""
    from . import steuerung
    k = (zustand()["wartung"] or {}).get("kette")
    return bool(k) and (k == os.getpid() or not steuerung.lebt(k))


def wartung_aus():
    if zustand()["wartung"]:                         # A2214: nur ein echter Wechsel kommt in den Verlauf
        _setzen(wartung=None, wartung_verlauf=(wartung_verlauf() + [{"zeit": _jetzt(), "an": False, "grund": None}])[-20:])
    else:
        _setzen(wartung=None)


def pause_an(grund, bis=None):
    """Die PC-weite Pause nach einer Fehlserie (Regel 9). bis (A2042): UTC-ISO – danach gilt sie nicht mehr (zustand). A2989: die Pause
    von Hand steht nicht hier, sondern im Projekt (pause.an)."""
    _setzen(pause={"seit": _jetzt(), "grund": grund, "art": "fehlserie", **({"bis": bis} if bis else {})})


def ausfall_an(art, beleg, aid=None):
    """A2289: ein p-Lauf fiel an Anmeldung, Netz oder Limit aus – das liegt am PC bzw. Konto, nicht am Paket: keine neuen Starts
    (Regel 17), bis der Lead oder der Mensch `amw waechter weiter` sagt. Gilt wie die Pause für den ganzen PC."""
    _setzen(pause={"seit": _jetzt(), "grund": f"Ausfall {art}" + (f" bei A{aid}" if aid else "") + f": {beleg}"[:200],
                   "ausfall": art, **({"aufgabe": aid} if aid else {})})


def weiter(con=None, pid=None, von="AMW"):
    """Wartungsmodus und Pause aufheben (Lead/Mensch). P253: Regel 9 zählt danach nur neue Enden, sonst setzte die alte Folge
    „unklar, unklar“ die Pause sofort wieder. P265 (b): der Merker ist ein Ereignis „waechter_weiter“ in der Datenbank selbst –
    nach dem Zurückspielen einer älteren DB gilt deren eigener Stand, nicht eine Zahl aus der Datei dieses PCs."""
    if con is not None and pid is not None:
        from . import db
        with db.schreiben(con):
            db.einfuegen(con, "plan_ereignis", projekt_id=pid, zeit_utc=db.jetzt(), von=von, art="waechter_weiter",
                         text="Wartungsmodus und Pause aufgehoben")
    _setzen(wartung=None, pause=None)


FEHLSERIE = "waechter_fehlserie"   # A2280: Pause nach einer Fehlserie gesetzt – gezählt werden danach nur neue Enden
FEHLSERIE_PAUSE_MIN = 60           # so lange hält die Pause nach einer Fehlserie, dann startet die AMW wieder


def fehlserie_pause(con, pid, minuten=None):
    """A2280: Pause nach „zweimal hintereinander unklar oder abgebrochen“ – immer mit Ende (bis), danach geht es weiter. Ein Ereignis
    merkt den Stand: nach dem Ende zählt _letzte_enden nur neue Enden (sonst setzte dieselbe Folge die Pause sofort wieder). Text."""
    minuten = minuten or FEHLSERIE_PAUSE_MIN
    bis = (datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(minutes=minuten)).strftime("%Y-%m-%dT%H:%M:%SZ")
    with db.schreiben(con):
        db.einfuegen(con, "plan_ereignis", projekt_id=pid, zeit_utc=db.jetzt(), von="AMW", art=FEHLSERIE, text=f"Pause bis {bis}")
    pause_an(f"zweimal hintereinander unklar oder abgebrochen – Pause bis {bis}", bis=bis)
    return f"Pause bis {bis}, danach weiter (amw waechter weiter hebt sie früher auf)"


def _fehlserie_nach(con):
    """Ereignis-Nummer der letzten Fehlserien-Pause (alle Projekte, wie _weiter_nach)."""
    return con.execute("SELECT coalesce(max(id), 0) FROM plan_ereignis WHERE art = ?", (FEHLSERIE,)).fetchone()[0] or 0


def platte_rot(con, pid):
    """A2280: Laufwerk der Datenbank oder des Projekts rot (platte.stufe)? Text mit dem knappsten, sonst None."""
    from . import platte
    try:
        rot = [x for x in platte.laufwerke(con) if x["stufe"] == "rot" and (x["daten"] or pid in x["projekte"])]
    except Exception:                                     # noqa: BLE001 – ohne Messung entscheidet die Platte nichts
        return None
    return f"{rot[0]['laufwerk']} {rot[0]['frei_prozent']:g} % frei ({rot[0]['frei_gb']:g} GB)" if rot else None


def _weiter_nach(con):
    """Ereignis-Nummer des letzten „weiter“ (alle Projekte – Pause und Wartungsmodus gelten für den ganzen PC)."""
    return con.execute("SELECT coalesce(max(id), 0) FROM plan_ereignis WHERE art = 'waechter_weiter'").fetchone()[0] or 0


def bereiche(text):
    """Freitext der Aufgabe (--dateien) → Liste: getrennt an Komma, Semikolon, Leerraum."""
    return [b for b in re.split(r"[,;\s]+", text or "") if b]


def _ueberschneiden(a, b):
    """Zwei Bereichslisten überschneiden sich, wenn ein Eintrag Präfix des anderen ist oder sie gleich sind (Klein)."""
    from . import abnahme
    for x in a:
        for y in b:
            x2, y2 = abnahme._klein(x), abnahme._klein(y)
            if x2 == y2 or x2.startswith(y2.rstrip("*")) or y2.startswith(x2.rstrip("*")):
                return True
    return False


def angenommen(con, aid):
    """Angenommen – Stand im Projekt-Repo, Platz schon archiviert: vom Lead nach E4 (A1897 Zusatz 3, #29493) oder von der AMW nach
    E7 (A2105). Ein solches Paket in merge_reihe belegt keinen Platz und hält keine Auslieferung an. platz_frei false: gesichert, aber
    der Platz ließ sich nicht zurücksetzen – er bleibt belegt."""
    r = con.execute("SELECT text FROM plan_ereignis WHERE aufgabe_id = ? AND art = 'paket_entscheidung' ORDER BY id DESC LIMIT 1",
                    (aid,)).fetchone()
    try:
        d = json.loads((r[0] if r else None) or "{}")
        return d.get("quelle") == "projekt" and d.get("platz_frei", True) is not False
    except ValueError:
        return False


def belegt(con, zeilen, id_spalte="aufgabe_id"):
    """Zeilen (mit Spalten id_spalte und zustand) ohne angenommene Pakete in merge_reihe."""
    return [r for r in zeilen if not (r["zustand"] == "merge_reihe" and angenommen(con, r[id_spalte]))]


def laufende(con, pid):
    """p-Pakete des Projekts, die einen Platz belegen: [{"id", "bereiche"}]."""
    return [{"id": r["id"], "bereiche": bereiche(r["dateibereich"])} for r in belegt(con, con.execute(
        "SELECT a.id, a.dateibereich, k.zustand FROM paket k JOIN aufgabe a ON a.id = k.aufgabe_id WHERE a.projekt_id = ? AND k.art = 'p'"
        f" AND k.zustand IN ({','.join('?' * len(LAUFEND))})", (pid, *LAUFEND)).fetchall(), "id")]


def offene_bereiche(con, pid):
    """A2105: alle p-Pakete, deren Dateien noch nicht ausgeliefert sind – die laufenden und alle bereit zum Merge, auch wenn ihr Platz
    schon frei ist (sonst gäbe es Konflikte im Bündel): [{"id", "titel", "bereiche", "angenommen"}]."""
    return [{"id": r["id"], "titel": r["titel"], "bereiche": bereiche(r["dateibereich"]), "angenommen": r["zustand"] == "merge_reihe"}
            for r in con.execute("SELECT a.id, a.titel, a.dateibereich, k.zustand FROM paket k JOIN aufgabe a ON a.id = k.aufgabe_id"
                                 f" WHERE a.projekt_id = ? AND k.art = 'p' AND k.zustand IN ({','.join('?' * len(LAUFEND))}) ORDER BY a.id",
                                 (pid, *LAUFEND)).fetchall()]


def _letzte_enden(con, pid, n=2, nach=0):
    """Die letzten n Enden von p-Läufen (Übergang aus „laeuft“) nach Ereignis `nach` (dem letzten „weiter“) – Zielzustand.
    A1849 (§6a.4 Fehlserie): ein Abbruch durch Notbremse oder Limit (E1n) zählt nicht – er wird übersprungen."""
    aus = []
    for r in con.execute("SELECT text FROM plan_ereignis WHERE projekt_id = ? AND art = 'paket_zustand' AND text LIKE 'laeuft → %'"
                         " AND id > ? ORDER BY id DESC", (pid, nach)):
        rest = r["text"].split("→", 1)[1]
        if ":" in rest and rest.split(":", 1)[1].strip().startswith("E1n"):
            continue
        aus.append(rest.split(":", 1)[0].strip())
        if len(aus) >= n:
            break
    return aus


def pruefen(con, pid, aid, limit=None):
    """Darf Paket `aid` jetzt starten? {"ok", "regel", "grund", "warten"} – Regel 6 prüft der Starter am Platz (regel6).
    limit: Wochenlimit in Prozent (sonst aus tokenprognose)."""
    from . import abnahme, arbeitspaket, platz
    a = con.execute("SELECT id, pruefbefehl, dateibereich, status, einstufung FROM aufgabe WHERE id = ? AND projekt_id = ?",
                    (aid, pid)).fetchone()
    if not a:
        from . import kern
        raise kern.AmwFehler(f"A{aid} gibt es nicht")
    if a["status"] in ("fertig", "verworfen") or a["einstufung"] == "geparkt":   # A2521 (TL #41460 Punkt 4): nie startklar
        return {"ok": False, "regel": None, "grund": f"A{aid} ist {'geparkt' if a['einstufung'] == 'geparkt' else a['status']}"
                                                     " – startet nicht", "warten": False}
    f = arbeitspaket.lesen(con, aid)
    if f["art"] != "p":
        return {"ok": False, "regel": None, "grund": "kein Paket der Art p – der Wächter startet nur p", "warten": False}
    if fehlt := arbeitsordner_fehlt(con, pid):             # A2851: vor Regel 10 – ohne Arbeitsordner gibt es auch keine Plätze
        return _nein(ARBEITSORDNER, fehlt)
    plaetze = platz.plaetze(con, pid)
    if not plaetze:
        return _nein(10)
    from . import verteilen
    if g := verteilen.haltepunkt_grund(con, pid, aid, "start"):   # A2891 (TH180 OP4): wie verteilen.kandidaten – ein Prüfpunkt hält nicht
        return _nein(HALTEPUNKT, g)
    # Regel 12 (Projekt-Schalter aus/probe) gilt seit A2419 nicht mehr (B2985, Marcel 05.12.): der Schalter ist keine Sperre.
    z = zustand()
    if z["wartung"]:
        return _nein(7, f"Auslieferung läuft: {z['wartung'].get('grund') or 'Wartung'}")
    if live_wartet():                                         # A2467 Punkt 13: grüne Pakete gehen vor – keine neuen p-Starts
        return _nein(7, "neue p-Pakete erst danach")
    if p := pause_fuer(con, pid):                             # A2989: PC (Ausfall, Fehlserie) oder die Pause von Hand dieses Projekts
        return pause_regel(p)
    from . import versionsprobe
    neu = versionsprobe.sperre(con)                           # A1906: ungeprüfte Version → kein Start, die Probe läuft
    if neu:
        return dict(_nein(11, f"Claude Code {neu}"), version=neu)
    enden = _letzte_enden(con, pid, nach=max(_weiter_nach(con), _fehlserie_nach(con)))
    if len(enden) == 2 and all(e in ("unklar", "abgebrochen") for e in enden):
        return _nein(9, fehlserie_pause(con, pid))
    if rot := platte_rot(con, pid):                       # A2280: kein neuer Start, der die Platte weiter füllt
        return _nein(18, rot)
    hinweis = None
    if limit is None:
        from . import limithalt
        limit, alt = limithalt.wert_fuer_start(con)       # A2280: nach dem Wochenwechsel gilt die alte Messung nicht mehr
        if alt:
            hinweis = "Wochenwechsel – alte Messung überholt, Start erlaubt"
    if limit is None:
        hinweis = hinweis or "Wochenlimit unbekannt – Start erlaubt"   # P245: Marcel will nicht 100 % überwachen, aber es steht im Protokoll
    elif (grenze := limit_grenze(con, pid)) is not None and limit >= grenze:
        return _nein(8, f"{limit:.0f} % verbraucht, Grenze {grenze} %")
    b = bereiche(a["dateibereich"])
    if not (a["pruefbefehl"] or "").strip() or not b:
        return _nein(1)
    if f["gewicht"] == "schwer" or f["ressourcen"]:
        return _nein(3)
    if f["anbieter"] != "anthropic":                     # A1931 (TH159): nur freigegebene Anbieter, lokale belegen die Grafikkarte
        from . import anbieter, versionsprobe
        e = anbieter.eintrag(con, pid, f["anbieter"])
        if not e:
            return _nein(13, f["anbieter"])
        if e.get("lokal"):
            return _nein(3, f"lokaler Anbieter {f['anbieter']} belegt die Grafikkarte")
        v = versionsprobe.installiert()
        if v and not versionsprobe.anbieter_geprueft(con, f["anbieter"], v):
            return dict(_nein(14, f"{f['anbieter']} mit Claude Code {v}"), anbieter=f["anbieter"], version=v)
    gesp = abnahme.startregel(b, f["pakettyp"], abnahme.projekt_muster(con, pid))   # A1919: feste Liste + Muster des Projekts
    if gesp:
        return _nein(5, ", ".join(f"{x} ({g})" for x, g in gesp))
    if n := arbeitspaket.nebenlaeufer(con, pid, aid):    # A2153 (TH165): nie gleichzeitig / gleiche Ressource
        return _nein(16, n[1])
    lauf = [x for x in laufende(con, pid) if x["id"] != aid]
    if len(lauf) >= len(plaetze):
        return _nein(4, f"{len(lauf)} von {len(plaetze)} belegt")
    pc = pc_belegt(con, aid)                             # A1925 (E2): gemeinsame Grenze über alle Projekte
    if pc["grenze"] and len(pc["arbeiten"]) >= pc["grenze"]:
        return _nein(4, f"wartet auf einen Platz (PC: {len(pc['arbeiten'])} von {pc['grenze']} belegt: "
                        + ", ".join(f"{n} A{a}" for n, a in pc["arbeiten"]) + ")")
    for x in offene_bereiche(con, pid):
        if x["id"] != aid and _ueberschneiden(b, x["bereiche"]):
            return _nein(2, f"mit A{x['id']} „{(x['titel'] or '')[:60]}“ – "
                            + ("angenommen, aber noch nicht ausgeliefert; startet danach" if x["angenommen"] else "läuft noch"))
    return {"ok": True, "regel": None, "grund": None, "warten": False, "hinweis": hinweis}


def arbeitsordner_fehlt(con, pid, fragen=True):
    """A2851 (Marcel 12.12. 06:20/06:25): Im Projektordner wird das Projekt erstellt, im Arbeitsordner (platz_wurzel) liegt alles
    Temporäre. Hat das Projekt einen Projektordner, aber keinen Arbeitsordner, startet kein Agent und kein Lauf. Rückgabe: None oder
    der Grund in einem Satz. fragen: dann steht (höchstens eine offene) Frage an den Menschen in „Für dich“ – nie innerhalb einer
    Schreib-Transaktion des Aufrufers."""
    import json
    r = con.execute("SELECT name, einstellungen FROM projekt WHERE id = ?", (pid,)).fetchone()
    try:
        e = json.loads((r["einstellungen"] if r else None) or "{}")
    except ValueError:
        return None
    ordner = str(e.get("ordner") or "").strip()
    if not ordner or str(e.get("platz_wurzel") or "").strip():
        return None
    if fragen and not con.in_transaction:
        from . import menschfrage
        menschfrage.arbeitsordner_fragen(con, pid, r["name"], ordner)
    return f"für {r['name']} ist kein Arbeitsordner festgelegt – die Frage dazu steht in „Für dich“"


def pause_regel(p):
    """A2855 (Marcel 12.12. 06:40): welche Regel eine aktive Pause ist – 17 Ausfall, 9 nur die echte Fehlserie (art fehlserie; eine
    Pause von vor A2855 ohne art an ihrem Text), sonst 20 „Pause für alles bis HH:MM – <Grund>“ (die Pause von Hand)."""
    grund = str(p.get("grund") or "")
    if p.get("ausfall"):
        return _nein(17, grund)
    if p.get("art") == "fehlserie" or (not p.get("art") and grund.startswith("zweimal hintereinander")):
        return _nein(9, grund)
    g = grund.removeprefix("Pause für alles:").strip()
    uhr = None
    if p.get("bis"):
        try:
            uhr = datetime.datetime.fromisoformat(str(p["bis"]).replace("Z", "+00:00")).astimezone().strftime("%H:%M")
        except ValueError:
            uhr = None
    text = REGELN[20] + (f" bis {uhr}" if uhr else "") + (f" – {g}" if g and g != "Pause" else "")
    return {"ok": False, "regel": 20, "grund": text, "warten": True}


def _nein(n, zusatz=None):
    return {"ok": False, "regel": n, "grund": REGELN[n] + (f" – {zusatz}" if zusatz else ""), "warten": n in WARTEN}


def regel6(ergebnis):
    """Ergebnis von abnahme.rot_vor_bau → Wächter-Antwort (der Starter prüft es am vorbereiteten Platz)."""
    return {"ok": True, "regel": None, "grund": None, "warten": False} if ergebnis.get("ok") else _nein(6, ergebnis.get("grund"))


def protokollieren(con, pid, aid, antwort, von="AMW"):
    """„A12 nicht gestartet, Regel 4: …“ ins Planungs-Protokoll – nur, wenn es sich gegenüber dem letzten Eintrag ändert."""
    if antwort.get("ok") and antwort.get("hinweis"):
        text = f"A{aid} darf starten – {antwort['hinweis']}"[:300]
    elif antwort.get("ok") or not antwort.get("regel"):
        return False
    else:
        text = f"A{aid} nicht gestartet, Regel {antwort['regel']}: {antwort['grund']}"[:300]
    letzt = con.execute("SELECT text FROM plan_ereignis WHERE projekt_id = ? AND art = 'waechter' AND aufgabe_id = ? ORDER BY id DESC LIMIT 1",
                        (pid, aid)).fetchone()
    if letzt and letzt["text"] == text:
        return False
    with db.schreiben(con):
        db.einfuegen(con, "plan_ereignis", projekt_id=pid, zeit_utc=db.jetzt(), von=von, art="waechter", aufgabe_id=aid, text=text)
    return True


def protokoll(con, pid, aid=None, grenze=50):
    sql = "SELECT zeit_utc, aufgabe_id, text FROM plan_ereignis WHERE projekt_id = ? AND art = 'waechter'"
    p = [pid]
    if aid:
        sql += " AND aufgabe_id = ?"
        p.append(aid)
    return [dict(r) for r in con.execute(sql + " ORDER BY id DESC LIMIT ?", (*p, grenze))]


def pc_belegt(con, ohne=None):
    """A1925: {"grenze": plaetze_pc (0 = keine), "arbeiten": [(Projektname, Aufgabe) …]} – p-Arbeiter aller Projekte, die
    gerade arbeiten (ARBEITEND), ohne die Aufgabe `ohne`."""
    from . import einstellungen
    zeilen = con.execute("SELECT a.id, p.name FROM paket k JOIN aufgabe a ON a.id = k.aufgabe_id JOIN projekt p ON p.id = a.projekt_id"
                         f" WHERE k.art = 'p' AND k.zustand IN ({','.join('?' * len(ARBEITEND))}) ORDER BY a.id",
                         ARBEITEND).fetchall()
    return {"grenze": einstellungen.wert("plaetze_pc"), "arbeiten": [(r["name"], r["id"]) for r in zeilen if r["id"] != ohne]}


def reihenfolge(con, pid):
    """Startklare p-Pakete in Startfolge – dieselbe Reihenfolge, die die AMW anzeigt (A2041, D1531 §8: reihenfolge.berechnen:
    aktiver Meilenstein zuerst, dann der längste Rest-Pfad, dann Rang und Nummer); was die Berechnung nicht kennt, kommt danach
    nach Rang und Nummer. Pakete, deren Vorgänger („nach X“) noch nicht fertig/gemergt sind, fehlen. A3034: Pakete mit offenem
    Wartegrund fehlen auch (gleich welcher Art – ein startklares Paket hat noch keinen eigenen Lauf, auf den es warten könnte; sonst
    blockiert der Arbeiter sofort). Die Regeln des Wächters gelten weiter (pruefen). [{"id", "titel", "rang", "platz"}]"""
    from . import reihenfolge as rf
    try:
        platz = {z["aid"]: z["platz"] for z in rf.berechnen(con, pid)}
    except Exception:                                    # noqa: BLE001 – ohne Berechnung startet der Disponent wie bisher
        platz = {}
    kandidaten = sorted(con.execute(
        "SELECT a.id, a.titel, a.rang FROM paket k JOIN aufgabe a ON a.id = k.aufgabe_id WHERE a.projekt_id = ? AND k.art = 'p'"
        " AND k.zustand = 'startklar' AND a.status NOT IN ('fertig', 'verworfen')"      # A2521: verworfene/fertige/geparkte nie
        " AND coalesce(a.einstufung, '') <> 'geparkt'"
        " AND NOT EXISTS (SELECT 1 FROM wartegrund w WHERE w.aufgabe_id = a.id AND w.erledigt_utc IS NULL)",   # A3034
        (pid,)).fetchall(),
        key=lambda k: (platz.get(k["id"], 10 ** 9), k["rang"] if k["rang"] is not None else 999999, k["id"]))
    aus = []
    for k in kandidaten:
        offen = con.execute(
            "SELECT 1 FROM abhaengigkeit d JOIN aufgabe v ON v.id = d.vor LEFT JOIN paket pv ON pv.aufgabe_id = v.id"
            " WHERE d.nach = ? AND d.extern IS NULL AND NOT (v.status IN ('fertig', 'verworfen') OR coalesce(pv.zustand, '') IN ('gemergt', 'fertig'))",
            (k["id"],)).fetchone()
        if not offen:
            aus.append({"id": k["id"], "titel": k["titel"], "rang": k["rang"], "platz": platz.get(k["id"])})
    return aus


def p_laufend(con):
    """Wird auf diesem PC an p-Paketen gearbeitet (alle Projekte)? Angenommene (merge_reihe) zählen nie (A2105). Ohne Tabelle paket
    (ältere Datenbank): nein."""
    import sqlite3
    try:
        return con.execute(f"SELECT 1 FROM paket WHERE art = 'p' AND zustand IN ({','.join('?' * len(ARBEITEND))}) LIMIT 1",
                           ARBEITEND).fetchone() is not None
    except sqlite3.Error:
        return False


def vor_auslieferung(con, frist_s=1800, warte_s=15, schlafen=time.sleep, grund="Auslieferung"):
    """Vor einer Auslieferung (jedes Projekts; die Kette setzt vorher selbst „Auslieferung von <Projekt>“, A3077): Wartungsmodus mit
    `grund` setzen, falls noch keiner an ist, und warten, bis an keinem p-Paket mehr gearbeitet wird (alle Projekte dieses PCs). Ein
    angenommenes Paket (merge_reihe) hält sie nie auf, ob es seinen Platz schon abgegeben hat oder nicht: frei wird es erst durch sie
    (1.194.0 wartete am 25.11. auf zwei solche und wäre nie fertig geworden; A2105).
    Rückgabe (fertig: bool, noch_laufend: [A-Nummern]). Ohne laufende p-Pakete sofort fertig."""
    from . import disponent                              # A2289: ein Paket, das nach einem Ausfall steht, hat keinen Prozess – es
    ids = lambda: [r["aufgabe_id"] for r in con.execute(  # hält die Auslieferung nicht auf (sie bräche sonst nach der Frist ab)
        f"SELECT k.aufgabe_id, a.projekt_id FROM paket k JOIN aufgabe a ON a.id = k.aufgabe_id WHERE k.art = 'p'"
        f" AND k.zustand IN ({','.join('?' * len(ARBEITEND))}) ORDER BY k.aufgabe_id", ARBEITEND).fetchall()
        if disponent.ausfall_offen(con, r["projekt_id"], r["aufgabe_id"]) is None]
    if not zustand()["wartung"]:
        wartung_an(grund)                                # A3090: projektneutral (vorher „Auslieferung der AMW“)
    ende = time.monotonic() + frist_s
    while True:
        lauf = ids()
        if not lauf:
            return True, []
        if time.monotonic() >= ende:
            return False, lauf
        schlafen(warte_s)
