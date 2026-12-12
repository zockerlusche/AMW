"""Release-Kette und Merge-OK (Paket 2728, D2290 Gruppe 3; vorher in betrieb.py): die Regel der Prüfbitte zu fremden A-Nummern
im Betreff (A1988), die Abnahme-Kette (Projekt-Einstellung abnahme_kette, Merge-Dienst), das Merge-OK des Leads bzw. Entwicklers
(merge_ok, freigabe_merge) und die Gesamtlauf-Ausnahme. Gesperrt (abnahme.GESPERRT, Grund „Merge-Reihe, Auslieferung“) –
betrieb.py mit Läufen, Prüfungen und Meldungen ist frei und reicht die Namen weiter.
"""
import json
import re

from . import db, kern


def fremde_a_nummern(con, pid, sha, aufgabe_id):
    """A1988 (Befund #30955): die Release-Kette (Kette.staende) nimmt jede A-Nummer im Betreff eines Commits in main..sha als
    Aufgabe dieses Commits – ein Zitat wie „(A1984: bis 20 s)“ hielt erst beim Ausliefern an. Gehören dürfen: die Aufgabe der
    Prüfbitte und die Aufgaben, die ein Versions-Commit („1.2.3: …“) des Bereichs nennt (Stapel). Rückgabe: [(Commit, A-Nummer)]
    für jede andere Aufgabe dieses Projekts; ohne Projektordner oder git: []."""
    from . import versionsnummer
    ordner = kern.projekt_ordner(con, pid)
    aus = versionsnummer._git(ordner, "log", "--format=%H%x09%s", f"main..{sha}") if ordner else None
    if not aus:
        return []
    zeilen = [z.split("\t", 1) for z in aus.splitlines() if "\t" in z]
    nummern = lambda betreff: [int(x) for x in re.findall(r"\bA(\d{1,6})\b", betreff)]          # noqa: E731 – wie die Kette
    erlaubt = {aufgabe_id} | {n for _, b in zeilen if re.match(r"\d+\.\d+\.\d+:", b) for n in nummern(b)}
    fremd = []
    for c, betreff in zeilen:
        for n in dict.fromkeys(nummern(betreff)):
            if n not in erlaubt and con.execute("SELECT 1 FROM aufgabe WHERE id = ? AND projekt_id = ?", (n, pid)).fetchone():
                fremd.append((c, n))
    return fremd


# --- Abnahme-Kette (Projekt-Einstellung abnahme_kette, Vorgabe aus) --------------------------------

def merge_dienst(con, pid):
    r = con.execute("SELECT einstellungen FROM projekt WHERE id = ?", (pid,)).fetchone()
    return json.loads(r[0] or "{}").get("merge_dienst") if r else None


def kette_an(con, pid):
    return kern.projekt_wahl(con, pid, "abnahme_kette") == "an" and bool(merge_dienst(con, pid))


def merge_ok(con, pid, aufgabe_id, zweig=None):
    """Gilt das Merge-OK des Leads (bzw. Entwicklers) für diese Aufgabe (und diesen Zweig)? Der jüngste Eintrag zählt.
    A1911: Ein Merge-OK für ein Bündel (buendel-X.Y.Z), dessen Gesamtlauf ohne Release zu Ende ist, überdeckt das Merge-OK
    für einen anderen Zweig (paket-A<n>) nicht – sonst fand `amw paket buendeln --alle` nach einem abgebrochenen Bündel kein
    Paket mehr (21.11., S8). Eine Rücknahme zählt immer."""
    for r in con.execute("SELECT * FROM plan_ereignis WHERE projekt_id = ? AND aufgabe_id = ? AND art IN ('merge_ok', 'merge_ok_zurueck')"
                         " ORDER BY id DESC LIMIT 20", (pid, aufgabe_id)).fetchall():
        if (r["art"] == "merge_ok" and zweig and r["text"] and r["text"] != zweig and r["text"].startswith("buendel-")
                and buendel_beendet(con, pid, r["text"])):
            continue
        if r["art"] != "merge_ok" or (r["text"] and zweig and r["text"] != zweig):
            return None
        return r if _stand_gilt(con, pid, aufgabe_id, r["id"]) else None
    return None


MERGE_OK_STAND = "merge_ok_stand"     # A2858: das Merge-OK aus dem GRÜN des Leads gilt nur für genau diesen Stand (text: Commit)


def _stand_gilt(con, pid, aufgabe_id, ok_id):
    """A2858: Kam das Merge-OK aus dem GRÜN des Leads (Vermerk merge_ok_stand gleich danach), gilt es nur, solange die jüngste Prüfung
    des Pakets genau diesen Commit prüft – ein neuer Stand braucht ein neues GRÜN (A2375). Ein OK von Hand gilt wie bisher weiter."""
    s = con.execute("SELECT text FROM plan_ereignis WHERE projekt_id = ? AND aufgabe_id = ? AND art = ? AND id > ? ORDER BY id LIMIT 1",
                    (pid, aufgabe_id, MERGE_OK_STAND, ok_id)).fetchone()
    if not s:
        return True
    from . import arbeitspaket
    if arbeitspaket.lesen(con, aufgabe_id).get("art") == "p":   # A2896: ein p-Paket – sein Stand ist der Kopf der jüngsten Entscheidung
        e = con.execute("SELECT text FROM plan_ereignis WHERE projekt_id = ? AND aufgabe_id = ? AND art = 'paket_entscheidung'"
                        " ORDER BY id DESC LIMIT 1", (pid, aufgabe_id)).fetchone()   # (wie im Bündel); auf agent umgestellt: die Prüfung
        try:
            kopf = json.loads((e[0] if e else None) or "{}").get("kopf")
        except ValueError:
            kopf = None
        if kopf:
            return kopf == s["text"]
    p = con.execute("SELECT sha FROM pruefung WHERE projekt_id = ? AND aufgabe_id = ? AND zweig NOT LIKE 'buendel-%' ORDER BY id DESC LIMIT 1",
                    (pid, aufgabe_id)).fetchone()
    return bool(p and p["sha"] == s["text"])


def buendel_beendet(con, pid, zweig):
    """A1911: Ist der Gesamtlauf des jüngsten Bündels `zweig` zu Ende (buendel_ende nach dem letzten Vermerk)? Ausgeliefert
    oder nicht, sagt das nicht – ein ausgeliefertes Bündel macht seine Aufgaben fertig. Ohne Vermerk: nein."""
    muster = f'%"zweig": "{zweig}"%'
    v = con.execute("SELECT max(id) FROM plan_ereignis WHERE projekt_id = ? AND art = 'buendel' AND text LIKE ?", (pid, muster)).fetchone()[0]
    return bool(v and con.execute("SELECT 1 FROM plan_ereignis WHERE projekt_id = ? AND art = 'buendel_ende' AND id > ? AND text LIKE ?",
                                  (pid, v, muster)).fetchone())


def _neuere_pruefung(con, pid, p):
    return con.execute("SELECT id, sha, ergebnis FROM pruefung WHERE projekt_id = ? AND aufgabe_id = ? AND zweig = ? AND id > ?"
                       " ORDER BY id DESC LIMIT 1", (pid, p["aufgabe_id"], p["zweig"], p["id"])).fetchone()


def _merge_bitte(con, pid, p, ok):
    """Merge-Bitte an den Merge-Dienst für genau den grünen Stand – höchstens einmal je Prüfung, nie für einen überholten
    Stand. In der Transaktion des Aufrufers. Rückgabe: Text, was geschah."""
    neuer = _neuere_pruefung(con, pid, p)
    if neuer:
        return f"keine Merge-Bitte: P{p['id']} ist überholt (P{neuer['id']} auf {neuer['sha'][:8]}, {neuer['ergebnis']})"
    if con.execute("SELECT 1 FROM plan_ereignis WHERE projekt_id = ? AND art = 'merge_bitte' AND text = ?",
                   (pid, f"P{p['id']}")).fetchone():
        return f"Merge-Bitte für P{p['id']} ist schon raus"
    dienst = merge_dienst(con, pid)
    a = p["aufgabe_id"]
    kurz = f"Merge-Bitte A{a}: {p['zweig']}@{p['sha'][:8]} (P{p['id']} GRÜN, Merge-OK {ok['von']})"
    kern._posten(con, pid, "AMW", dienst, "auftrag", kurz,
                 f"Zweig {p['zweig']}, genau dieser Stand: {p['sha']}\nPrüfung P{p['id']} von {p['pruefer']}: GRÜN"
                 f"\nMerge-OK: {ok['von']} am {ok['zeit_utc'][:16].replace('T', ' ')} UTC\nGebaut von: {p['bauer']}"
                 "\n\nNur genau diesen SHA mergen (anderer Stand = neue Prüfung). Ergebnis bitte mit"
                 f" `amw posten --an zustaendig --aufgabe {a} --art meldung --kurz …` melden.", aufgabe_id=a)
    kopie = [x for x in dict.fromkeys([p["bauer"], kern.zustaendig(con, pid, a), kern.lead(con, pid)]) if x and x != dienst]
    if kopie:
        kern._posten(con, pid, "AMW", ",".join(kopie), "info", f"Kopie: {kurz} → {dienst}", aufgabe_id=a)
    db.einfuegen(con, "plan_ereignis", projekt_id=pid, zeit_utc=db.jetzt(), von="AMW", art="merge_bitte", aufgabe_id=a,
                 text=f"P{p['id']}")
    return f"Merge-Bitte an {dienst}: {p['zweig']}@{p['sha'][:8]} (P{p['id']})"


def gesamtlauf_ausnahme(con, pid, aufgabe_id, baum_gleich=None):
    """Ausnahme vom Gesamtlauf, die Lead/Entwickler mit dem Merge-OK vermerkt hat (freigabe merge … --ausnahme „Grund“) –
    die Zeile oder None. Gilt nur, solange danach kein neues Merge-OK ohne Ausnahme und keine Rücknahme kam (A1644, TL P138).
    A1932 (22.11., stapel2): ein Merge-OK, das die AMW nur übertragen hat (von AMW, A1814), hebt sie nicht auf, wenn der Stand,
    für den die Ausnahme galt, denselben Baum hat wie der Stand jetzt – baum_gleich(sha) → bool (die Kette fragt git).
    Ohne baum_gleich zählt jedes neuere Merge-OK wie bisher."""
    uebertragen = False
    for r in con.execute("SELECT * FROM plan_ereignis WHERE projekt_id = ? AND aufgabe_id = ? AND art IN ('merge_ok', 'merge_ok_zurueck',"
                         " 'gesamtlauf_ausnahme') ORDER BY id DESC LIMIT 30", (pid, aufgabe_id)).fetchall():
        if r["art"] == "gesamtlauf_ausnahme":
            if not uebertragen:
                return r
            ok = con.execute("SELECT text FROM plan_ereignis WHERE projekt_id = ? AND aufgabe_id = ? AND art = 'merge_ok' AND id < ?"
                             " ORDER BY id DESC LIMIT 1", (pid, aufgabe_id, r["id"])).fetchone()
            p = con.execute("SELECT sha FROM pruefung WHERE projekt_id = ? AND aufgabe_id = ? AND ergebnis = 'gruen' AND zweig = ?"
                            " AND ergebnis_utc <= ? ORDER BY id DESC LIMIT 1",
                            (pid, aufgabe_id, (ok["text"] if ok else "") or "", r["zeit_utc"])).fetchone() if ok else None
            return r if p and baum_gleich is not None and baum_gleich(p["sha"]) else None
        if r["art"] == "merge_ok" and r["von"] == "AMW" and baum_gleich is not None:
            uebertragen = True                         # übertragen: weiter zurück, die Ausnahme davor zählt bei gleichem Baum
            continue
        return None
    return None


def _pruefer_recht(con, pid, von, aufgabe_id, zweig, ausnahme):
    """A1864: enges Recht ohne volle Lead-Rechte – das Merge-OK (und seine Rücknahme) gibt auch, wer als Prüfer der jüngsten
    Prüfung dieser Aufgabe (dieses Zweigs) eingetragen ist, wenn sie grün ist. Eine Ausnahme vom Gesamtlauf bleibt beim Lead."""
    if ausnahme:
        raise kern.AmwFehler("Eine Ausnahme vom Gesamtlauf vermerken nur Lead und Entwickler")
    sql = "SELECT pruefer, ergebnis FROM pruefung WHERE projekt_id = ? AND aufgabe_id = ?" + (" AND zweig = ?" if zweig else "")
    p = con.execute(sql + " ORDER BY id DESC LIMIT 1", (pid, aufgabe_id, *([zweig] if zweig else []))).fetchone()
    if not p or p["pruefer"] != von or p["ergebnis"] != "gruen":
        raise kern.AmwFehler("Das Merge-OK geben Lead und Entwickler – oder der Prüfer, der die jüngste Prüfung dieser Aufgabe"
                             " grün gesetzt hat")


def freigabe_merge(con, pid, von, aufgabe_id, zweig=None, zurueck=False, ausnahme=None):
    """Merge-OK des Leads/Entwicklers für eine Aufgabe (optional nur einen Zweig) – „bei grüner Prüfung gilt mein OK“.
    Liegt schon ein GRÜN auf dem neuesten Stand vor, geht die Merge-Bitte sofort. zurueck: OK zurücknehmen.
    ausnahme: Grund, warum ohne eigenen Gesamtlauf ausgeliefert werden darf (liest amw release ausliefern)."""
    if not con.execute("SELECT 1 FROM aufgabe WHERE id = ? AND projekt_id = ?", (aufgabe_id, pid)).fetchone():
        raise kern.AmwFehler(f"A{aufgabe_id} gibt es nicht")
    zweig = (zweig or "").strip() or None
    ausnahme = (ausnahme or "").strip() or None
    if not kern.ist_lead(con, pid, von):
        _pruefer_recht(con, pid, von, aufgabe_id, zweig, ausnahme)
    if not zurueck and von not in ("AMW", kern.ENTWICKLER):     # A2125: bei Bündeln ohne Agent gibt das Merge-OK die AMW –
        from . import buendel_auslieferung, riskant              # der Lead nur noch für „Lead liest“ (Riskantes, TH167 F4)
        if buendel_auslieferung.agenten_aus(con, pid) and kern.ist_lead(con, pid, von) and not riskant.lead_liest(con, aufgabe_id):
            from . import buendel_zusammensetzen                 # A2375: noch nicht eingestuft → jetzt, statt das OK abzulehnen
            buendel_zusammensetzen.einstufen(con, pid, aufgabe_id)
        if buendel_auslieferung.agenten_aus(con, pid) and not (kern.ist_lead(con, pid, von) and riskant.lead_liest(con, aufgabe_id)):
            raise kern.AmwFehler(f"Merge-OK A{aufgabe_id}: {buendel_auslieferung.AGENTEN_AUS} – der Lead gibt es nur bei „Lead liest“")
    if ausnahme and zurueck:
        raise kern.AmwFehler("--ausnahme gehört zu einem Merge-OK, nicht zur Rücknahme")
    if not zurueck:                                      # A1754: Zweig aus der Prüfung statt von Hand (14.11.: falscher Zweig → 2 h Stillstand)
        pruef = con.execute("SELECT zweig, sha, ergebnis FROM pruefung WHERE projekt_id = ? AND aufgabe_id = ? AND ergebnis IN"
                            " ('gruen', 'offen') ORDER BY id DESC", (pid, aufgabe_id)).fetchall()
        gruen = [p for p in pruef if p["ergebnis"] == "gruen"]
        if zweig is None and gruen:
            zweig = gruen[0]["zweig"]                    # die jüngste grüne Prüfung dieser Aufgabe
        elif zweig is not None and pruef and zweig not in {p["zweig"] for p in pruef}:
            liste = ", ".join(dict.fromkeys(f"{p['zweig']} ({'GRÜN' if p['ergebnis'] == 'gruen' else 'offen'} {p['sha'][:8]})"
                                            for p in pruef))
            raise kern.AmwFehler(f"Zweig „{zweig}“ hat keine grüne oder offene Prüfung zu A{aufgabe_id} – passend: {liste}."
                                 " Ohne --zweig nimmt das Merge-OK die jüngste grüne Prüfung.")
    with db.schreiben(con):
        db.einfuegen(con, "plan_ereignis", projekt_id=pid, zeit_utc=db.jetzt(), von=von,
                     art="merge_ok_zurueck" if zurueck else "merge_ok", aufgabe_id=aufgabe_id, text=zweig)
        if ausnahme:                                     # nach dem Merge-OK: gilt, bis ein neues OK oder die Rücknahme kommt
            db.einfuegen(con, "plan_ereignis", projekt_id=pid, zeit_utc=db.jetzt(), von=von, art="gesamtlauf_ausnahme",
                         aufgabe_id=aufgabe_id, text=ausnahme[:300])
        if zurueck:
            return f"Merge-OK für A{aufgabe_id} zurückgenommen"
        status = con.execute("SELECT status FROM aufgabe WHERE id = ?", (aufgabe_id,)).fetchone()[0]
        if status in ("fertig", "verworfen"):            # z. B. schon von Hand gemergt – keine Bitte, kein Weckruf
            return f"Merge-OK für A{aufgabe_id} vermerkt – die Aufgabe ist {status}, keine Merge-Bitte"
        if not kette_an(con, pid):
            return (f"Merge-OK für A{aufgabe_id} vermerkt – die Abnahme-Kette ist aus (amw projekt einstellen abnahme_kette=an"
                    " merge_dienst=<Name>); die Merge-Bitte schickst du wie bisher selbst")
        sql = "SELECT * FROM pruefung WHERE projekt_id = ? AND aufgabe_id = ?" + (" AND zweig = ?" if zweig else "")
        p = con.execute(sql + " ORDER BY id DESC LIMIT 1", (pid, aufgabe_id, *([zweig] if zweig else []))).fetchone()
        if p and p["ergebnis"] == "gruen":
            return f"Merge-OK für A{aufgabe_id}: " + _merge_bitte(con, pid, p, merge_ok(con, pid, aufgabe_id, p["zweig"]))
        return (f"Merge-OK für A{aufgabe_id} vermerkt – die Merge-Bitte geht von selbst an {merge_dienst(con, pid)}, sobald eine"
                " Prüfung dieser Aufgabe GRÜN ist")
