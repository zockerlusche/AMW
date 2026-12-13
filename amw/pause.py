"""A2042 (D1531 §1/§7, V1): eine Pause für alles – ein Schalter statt dreier Wege.

„Pause an“ (Lead oder Mensch) setzt zugleich:
- einen Halt für alle Agenten des Projekts (stopp-Nachricht: aktuelle Arbeit sauber beenden, nichts Neues anfangen) – er hält auch
  die Lauf-Schlange an, denn ein Halt lässt keinen Lauf starten oder nachrücken (betrieb),
- keine neuen Headless-Pakete im Projekt (Wächter-Regel 20 liest dieses Ereignis, waechter.pause_fuer; laufende laufen zu Ende),
- optional ein Ende (bis): danach gilt der Halt nicht mehr (sperre.bis_utc), Regel 20 hält nicht mehr, und die AMW hebt die
  Pause in ihrer nächsten Runde auf und gibt allen „weiter“.
A2989: alles nur im eigenen Projekt – die Pause schreibt nichts mehr in den PC-weiten Zustand des Wächters.
„Pause aus“ hebt alles wieder auf. Was gerade läuft, wird nicht abgebrochen – die Rückmeldung je Agent zeigt, wo jeder steht:
„wird pausiert“ (stopp noch nicht zugestellt), „beendet Schritt“ (arbeitet noch), „pausiert“ (steht oder keine Sitzung); dazu
„läuft zu Ende“ für Headless-Pakete und Läufe, die schon liefen – und für einen Agenten ohne laufenden Schritt, dessen eigener
Lauf oder Headless-Paket noch läuft (A2043).

Ereignisse (plan_ereignis): pause_an {"bis", "grund", "halt", "stopp", "haltepunkt"?} · pause_aus {"durch"}

A2561 (A2188): ein Haltepunkt „pause“ (haltepunkte.py) schaltet beim Erreichen diese Pause mit seinem bis an (an(…, haltepunkt=id)).
Sie endet wie jede mit bis (runde) oder „Pause aus“ – oder mit weiter am Haltepunkt; aus() macht den Haltepunkt dann gelaufen.
"""
import datetime
import json

from . import db, kern

AN, AUS = "pause_an", "pause_aus"
ARBEITET_S = 120                                       # wie der Dienst: Lebenszeichen jünger als das = arbeitet gerade


def _jetzt():
    return datetime.datetime.now(datetime.timezone.utc)


def _iso(t):
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


def _letzte(con, pid):
    """Das jüngste pause_an ohne späteres pause_aus (dict) oder None."""
    r = con.execute("SELECT id, zeit_utc, von, text FROM plan_ereignis WHERE projekt_id = ? AND art IN (?, ?) ORDER BY id DESC LIMIT 1",
                    (pid, AN, AUS)).fetchone()
    if not r or r["text"] is None:
        return None
    d = json.loads(r["text"] or "{}")
    return {**d, "id": r["id"], "seit": r["zeit_utc"], "von": r["von"]} if d.get("art") == AN else None


def aktuell(con, pid):
    """A2561: die Pause, die gerade an ist (dict mit bis, grund, haltepunkt …), oder None."""
    return _letzte(con, pid)


def bis_aus(text, jetzt=None):
    """„HH:MM“ (heute, sonst morgen) oder „2h“/„90min“ → UTC-ISO; None bei leer."""
    if not text:
        return None
    jetzt = jetzt or _jetzt()
    t = str(text).strip().lower().replace(" ", "")
    try:
        if t.endswith("h"):
            return _iso(jetzt + datetime.timedelta(hours=float(t[:-1].replace(",", "."))))
        if t.endswith("min"):
            return _iso(jetzt + datetime.timedelta(minutes=float(t[:-3])))
        h, m = (int(x) for x in t.split(":"))
        lokal = datetime.datetime.now().astimezone()
        ziel = lokal.replace(hour=h, minute=m, second=0, microsecond=0)
        if ziel <= lokal:
            ziel += datetime.timedelta(days=1)
        return _iso(ziel.astimezone(datetime.timezone.utc))
    except (ValueError, TypeError):
        raise kern.AmwFehler(f"Ende „{text}“: HH:MM, 2h oder 90min") from None


def an(con, pid, von, bis=None, grund=None, haltepunkt=None) -> dict:
    """Pause für alles. bis: UTC-ISO (bis_aus) oder None (bis „Pause aus“). Lead oder Mensch.
    haltepunkt: id des Haltepunkts, der sie anschaltet (A2561) – aus() vermerkt ihn dann als gelaufen."""
    if not kern.ist_lead(con, pid, von):
        raise kern.AmwFehler("Die Pause schalten der Lead oder der Mensch")
    if _letzte(con, pid):
        raise kern.AmwFehler("Die Pause ist schon an – erst „Pause aus“")
    grund = (grund or "").strip()[:300] or "Pause"
    text = grund + (f" (bis {bis[11:16]} UTC)" if bis else "")
    sid = kern.halt(con, pid, von, "alle", text)
    with db.schreiben(con):
        if bis:
            con.execute("UPDATE sperre SET bis_utc = ? WHERE id = ?", (bis, sid))
        stopp = con.execute("SELECT max(id) FROM nachricht WHERE projekt_id = ? AND art = 'stopp'", (pid,)).fetchone()[0]
        daten = {"art": AN, "bis": bis, "grund": grund, "halt": sid, "stopp": stopp}
        if haltepunkt is not None:
            daten["haltepunkt"] = haltepunkt
        db.einfuegen(con, "plan_ereignis", projekt_id=pid, zeit_utc=db.jetzt(), von=von, art=AN,
                     text=json.dumps(daten, ensure_ascii=False))
    return {"an": True, "bis": bis, "halt": sid}


def an_alle(con, von, bis=None, grund=None) -> dict:
    """A2989 (Marcel 13.12. 19:25): die Pause in allen Projekten – nur ausdrücklich und nur der Mensch. Je Projekt die Pause von Hand mit
    eigenem Ereignis (kein PC-weiter Weg); ein Projekt, das schon pausiert, bleibt, wie es ist. Rückgabe {"projekte": [ids], "schon": [ids]}."""
    from . import rechte
    if not rechte.ist_mensch(von):
        raise kern.AmwFehler("Die Pause in allen Projekten schaltet nur der Mensch – sonst „amw pause an“ für das eigene Projekt")
    neu, schon = [], []
    for (pid,) in con.execute("SELECT id FROM projekt ORDER BY id").fetchall():
        if _letzte(con, pid):
            schon.append(pid)
            continue
        an(con, pid, von, bis, grund)
        neu.append(pid)
    return {"an": True, "bis": bis, "projekte": neu, "schon": schon}


def aus_alle(con, von) -> dict:
    """A2989: die Pause in allen Projekten aufheben, in denen eine steht – nur der Mensch. Rückgabe {"projekte": [ids]}."""
    from . import rechte
    if not rechte.ist_mensch(von):
        raise kern.AmwFehler("Die Pause in allen Projekten hebt nur der Mensch auf")
    aus_ = []
    for (pid,) in con.execute("SELECT id FROM projekt ORDER BY id").fetchall():
        if _letzte(con, pid):
            aus(con, pid, von)
            aus_.append(pid)
    return {"an": False, "projekte": aus_}


def aus(con, pid, von, durch=None):
    """Pause aufheben: Halt weg (alle bekommen „weiter“). Lead oder Mensch; die AMW selbst nach dem Ende. A2989: Ausfall und Fehlserie
    gelten für den PC und bleiben – die hebt `amw waechter weiter` auf."""
    p = _letzte(con, pid)
    if not p:
        raise kern.AmwFehler("Die Pause ist nicht an")
    if von != "AMW" and not kern.ist_lead(con, pid, von):
        raise kern.AmwFehler("Die Pause heben der Lead oder der Mensch auf")
    with db.schreiben(con):
        con.execute("UPDATE sperre SET aufgehoben_utc = ? WHERE id = ? AND aufgehoben_utc IS NULL", (db.jetzt(), p.get("halt")))
        kern._posten(con, pid, von, "alle", "freigabe", "WEITER: Pause vorbei", f"Die Pause ist aufgehoben ({durch or von}).")
        db.einfuegen(con, "plan_ereignis", projekt_id=pid, zeit_utc=db.jetzt(), von=von, art=AUS,
                     text=json.dumps({"art": AUS, "durch": durch or von}, ensure_ascii=False))
        if p.get("haltepunkt") is not None:              # A2561: die Pause eines Haltepunkts ist vorbei – er ist gelaufen
            from . import haltepunkte
            haltepunkte.pause_vorbei(con, pid, p["haltepunkt"], von, f"Pause vorbei ({durch or von})")
    return {"an": False}


def runde(con):
    """Vom Dienst: Pausen mit abgelaufenem Ende aufheben (alle bekommen „weiter“). Rückgabe [(Projekt, Text)]."""
    aus_ = []
    for (pid,) in con.execute("SELECT id FROM projekt").fetchall():
        p = _letzte(con, pid)
        if p and p.get("bis") and p["bis"] <= db.jetzt():
            aus(con, pid, "AMW", durch=f"Ende {p['bis'][11:16]} UTC erreicht")
            aus_.append((pid, "Pause vorbei"))
    return aus_


def _noch(con, pid, kennung):
    """A2043/A2190: was der Agent noch zu Ende bringt – seine laufenden Läufe und Headless-Pakete, je {"ref", "titel"}."""
    return ([{"ref": f"L{r['id']}", "titel": r["beschreibung"] or ""} for r in con.execute(
                "SELECT id, beschreibung FROM lauf WHERE projekt_id = ? AND agent = ? AND status = 'laeuft' ORDER BY id", (pid, kennung))]
            + [{"ref": f"A{r['id']}", "titel": r["titel"]} for r in con.execute(
                "SELECT a.id, a.titel FROM paket k JOIN aufgabe a ON a.id = k.aufgabe_id WHERE a.projekt_id = ? AND a.agent = ?"
                " AND k.art = 'p' AND k.zustand = 'laeuft' ORDER BY a.id", (pid, kennung))])


def zustand(con, pid) -> dict:
    """Rückmeldung: {"an", "bis", "grund", "seit", "agenten": [{"kennung", "zustand"}], "pakete": [{"aid", "titel", "zustand"}],
    "laeufe": [{"lauf", "beschreibung", "zustand"}], "alle_stehen"} – für die Workbench (/api/pause, Leitstand) und `amw pause zeige`.
    Je Agent zusätzlich "noch": was er noch zu Ende bringt (A2190: „beendet noch: L…, A…“ im Leitstand)."""
    p = _letzte(con, pid)
    if not p:
        return {"an": False}
    grenze = _iso(_jetzt() - datetime.timedelta(seconds=ARBEITET_S))
    agenten = []
    for g in con.execute("SELECT id, kennung FROM agent WHERE projekt_id = ? AND entfernt_utc IS NULL ORDER BY kennung", (pid,)).fetchall():
        s = con.execute("SELECT ereignis, letzter_puls_utc FROM sitzung WHERE agent_id = ? AND beendet_utc IS NULL ORDER BY id DESC LIMIT 1",
                        (g["id"],)).fetchone()
        zu = con.execute("SELECT geweckt_utc FROM empfang WHERE nachricht_id = ? AND agent = ?", (p.get("stopp"), g["kennung"])).fetchone()
        if not s:
            z = "pausiert"                               # keine Sitzung: es läuft nichts
        elif zu is not None and not zu["geweckt_utc"]:
            z = "wird pausiert"                          # stopp noch nicht zugestellt
        elif s["ereignis"] == "arbeitet" and (s["letzter_puls_utc"] or "") >= grenze:
            z = "beendet Schritt"
        else:
            z = "pausiert"
        noch = _noch(con, pid, g["kennung"])
        if z == "pausiert" and noch:
            z = "läuft zu Ende"                          # A2043: sein Lauf oder Headless-Paket läuft noch
        agenten.append({"kennung": g["kennung"], "zustand": z, "noch": noch})
    pakete = [{"aid": r["id"], "titel": r["titel"], "zustand": "läuft zu Ende"} for r in con.execute(
        "SELECT a.id, a.titel FROM paket k JOIN aufgabe a ON a.id = k.aufgabe_id WHERE a.projekt_id = ? AND k.art = 'p'"
        " AND k.zustand = 'laeuft' ORDER BY a.id", (pid,))]
    laeufe = [{"lauf": r["id"], "beschreibung": r["beschreibung"], "zustand": "läuft zu Ende" if r["status"] == "laeuft" else "wartet"}
              for r in con.execute("SELECT id, beschreibung, status FROM lauf WHERE projekt_id = ? AND status IN ('laeuft', 'angemeldet')"
                                   " ORDER BY id", (pid,))]
    alle = all(a["zustand"] == "pausiert" for a in agenten) and not pakete and not any(x["zustand"] == "läuft zu Ende" for x in laeufe)
    return {"an": True, "bis": p.get("bis"), "grund": p.get("grund"), "seit": p["seit"], "agenten": agenten, "pakete": pakete,
            "laeufe": laeufe, "alle_stehen": alle}
