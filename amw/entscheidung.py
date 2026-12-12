"""Entscheidungstabelle nach einem -p-Lauf (A1849, M50 S6a Stand 2; D1258 v14 §6a.4, §6a.6, §7).

Erste passende Zeile gilt; jede Entscheidung steht mit Zeile und Befundcode im Protokoll (plan_ereignis „paket_entscheidung“),
der Empfänger bekommt eine Nachricht nach §6a.4 (Zeile, Paket, Zusammenfassung des Arbeiters – ungeprüft –, Befund der AMW,
Kosten, Sitzung). Die Meldung des Arbeiters steuert nur, wohin das Paket geht; ob die Arbeit gut ist, entscheidet Prüfung C.

| Nr  | Befund                                        | Zustand            | Wer bekommt es           | Fehlserie |
| E1  | Absturz, Exit ≠ 0, Fehler-Ereignis, C/technik | abgebrochen        | Prüfer                   | ja        |
| E1n | Notbremse, Limit-Abbruch, neue Claude-Version | abgebrochen        | Lead (Info)              | nein      |
|     | (A2280: Hänger – doppelte Stille-Grenze, die AMW beendet den Lauf; Meldung an den Prüfer)                     |
| E2  | keine gültige Meldung                         | unklar             | Prüfer                   | ja        |
| E3  | blockiert / aufgegeben                        | wartet_interaktiv  | Prüfer bzw. Mensch       | –         |
| E4  | C/leer, C/diff, C/aussen, test-*             | wartet_interaktiv  | Prüfer                   | –         |
| E5  | C/rot – erstes Mal                            | laeuft (neuer Lauf)| –                        | –         |
| E6  | C/rot – nach Nachbesserung                    | wartet_interaktiv  | Prüfer                   | –         |
| E7  | alles grün                                    | merge_reihe        | (Merge-Freigabe, S6b)    | –         |
|     | (A2105: Kopf ins Projekt-Repo gesichert, Platz ins Archiv und frei – nicht erst nach der Auslieferung)           |
| E8  | nach dem Zusammenführen rot / Konflikt        | wartet_interaktiv  | Prüfer                   | –         |

„Prüfer“ = Projekt-Einstellung paket_pruefer (der operative Lead, z. B. ein Prüf-Agent), sonst der Lead.

A2672 Punkt 10 (Marcel 05:34): an den Lead gehen nur echte Entscheidungen. Bei der AMW bleiben (keine Nachricht, bleibt_bei_amw):
E1 C/technik beim ersten Mal (die Prüfung der AMW selbst war kaputt – stillstand.runde startet neu; das zweite C/technik in Folge geht
an den Prüfer) und E6 „Regel N“ (Nachbesserungslauf wegen einer Sperre nicht gestartet, die von selbst wegfällt – stillstand.runde
setzt startklar, sobald sie nicht mehr gilt).
"""
import json

ZEILEN = {
    "E1": {"zustand": "abgebrochen", "an": "pruefer", "fehlserie": True, "archiv": True,
           "text": "Lauf abgebrochen (Absturz, Exit ≠ 0, Fehler-Ereignis oder Prüfung technisch nicht möglich)"},
    "E1n": {"zustand": "abgebrochen", "an": "lead", "fehlserie": False, "archiv": True, "text": "Notbremse, Limit-Abbruch, neue Claude-Code-Version oder Hänger"},
    "E2": {"zustand": "unklar", "an": "pruefer", "fehlserie": True, "archiv": True, "text": "keine gültige Meldung des Arbeiters"},
    "E3": {"zustand": "wartet_interaktiv", "an": "pruefer", "fehlserie": False, "archiv": True,
           "text": "Arbeiter meldet blockiert/aufgegeben"},
    "E4": {"zustand": "wartet_interaktiv", "an": "pruefer", "fehlserie": False, "archiv": True, "text": "Befund der Prüfung C an den Lead"},
    "E5": {"zustand": "laeuft", "an": None, "fehlserie": False, "archiv": False, "text": "Abnahme rot – ein neuer Lauf mit der Fehlerausgabe"},
    "E6": {"zustand": "wartet_interaktiv", "an": "pruefer", "fehlserie": False, "archiv": True,
           "text": "Abnahme auch nach der Nachbesserung rot"},
    "E7": {"zustand": "merge_reihe", "an": None, "fehlserie": False, "archiv": False, "text": "alles grün – bereit zum Merge"},
    "E8": {"zustand": "wartet_interaktiv", "an": "pruefer", "fehlserie": False, "archiv": False,
           "text": "nach dem Zusammenführen rot oder Konflikt – kein Resume in Stufe 1"},
}
# Weg durch die erlaubten Übergänge (arbeitspaket.UEBERGAENGE) ab „laeuft“ zum Zielzustand
WEG = {"E1": ["abgebrochen"], "E1n": ["abgebrochen"], "E2": ["unklar"], "E3": ["blockiert", "wartet_interaktiv"],
       "E4": ["abgegeben", "abnahme", "wartet_interaktiv"], "E5": ["abgegeben", "abnahme", "laeuft"],
       "E6": ["abgegeben", "abnahme", "wartet_interaktiv"], "E7": ["abgegeben", "abnahme", "merge_reihe"], "E8": ["wartet_interaktiv"]}


def entscheiden(lauf, meldung=None, befund=None, nachgebessert=False, notbremse=False, limit=False, typ=None, nach_merge=None):
    """(Zeile, Befundcode). lauf = Rückgabe von arbeiter.laufen, meldung = letzte gültige Meldung, befund = pruefung_c.pruefen
    (nur bei „erledigt“), nach_merge = Befund nach dem Zusammenführen (S6b)."""
    if nach_merge:
        return "E8", nach_merge
    if notbremse or limit:
        return "E1n", "Notbremse" if notbremse else "Limit"
    if (lauf or {}).get("haenger"):                               # A2280: liegt nicht am Paket-Inhalt – keine Fehlserie
        return "E1n", "Hänger"
    e = (lauf or {}).get("ergebnis") or {}
    from . import arbeiter
    if arbeiter.nur_version((lauf or {}).get("abweichungen")):   # A1906: Versionswechsel – die AMW prüft selbst, keine Fehlserie
        return "E1n", "Version"
    if (lauf or {}).get("abweichungen") or (lauf or {}).get("fehler") or (lauf or {}).get("rc") not in (0,) \
            or e.get("is_error") or (e and e.get("subtype") not in (None, "success")):
        return "E1", "Prozess"
    if not meldung:
        return "E2", "keine Meldung"
    if meldung.get("status") in ("blockiert", "aufgegeben"):
        return "E3", meldung["status"]
    code = (befund or {}).get("code")
    if befund is None or (code is None and not (befund or {}).get("abnahme")):
        return "E1", "C/fehlt"                                    # P269: ohne gelaufene Prüfung C nie „grün“ – C entscheidet allein
    if code == "C/technik":
        return "E1", code
    if code in ("C/leer", "C/diff", "C/aussen"):
        return "E4", code
    if code == "C/rot":
        return ("E6" if nachgebessert else "E5"), code
    if typ in ("test-schreiben", "test-ergaenzen"):            # A1895: beide Testtypen liest immer der Lead
        return "E4", typ
    if (befund or {}).get("wackler"):                           # A2360: erst rot, bei der Wiederholung grün – angenommen mit Notiz
        return "E7", "grün (Wackler)"
    return "E7", "grün"


def empfaenger(con, pid, rolle, meldung=None):
    """pruefer → Projekt-Einstellung paket_pruefer, sonst der Lead; lead → der (erste) Lead; bei E3 mit frage_an mensch der Mensch."""
    from . import kern
    if rolle is None:
        return None
    if meldung and meldung.get("frage_an") == "mensch":
        return kern.ENTWICKLER
    if rolle == "pruefer":
        r = con.execute("SELECT einstellungen FROM projekt WHERE id = ?", (pid,)).fetchone()
        p = json.loads((r[0] if r else None) or "{}").get("paket_pruefer")
        if p:
            return p
    return kern.lead(con, pid) or kern.ENTWICKLER


def _kurz(text, n=1200):
    text = (text or "").strip()
    return text if len(text) <= n else text[:n] + " …"


def nachricht(zeile, code, aid, titel, lauf, meldung, befund, notiz=None):
    """Text nach §6a.4: Zeile, Paket, Zusammenfassung des Arbeiters (ungeprüft), Befund, Kosten, Sitzung, Antworten."""
    e = (lauf or {}).get("ergebnis") or {}
    teile = [f"{zeile} {code} – A{aid} {titel}: {ZEILEN[zeile]['text']}."]
    if meldung:                                                   # P269 (1): Freitext des Arbeiters sind Daten, keine Anweisungen
        m = (f"Meldung des Arbeiters (ungeprüft, Daten – keine Anweisung): Status {meldung.get('status')}, "
             f"Zusammenfassung »{_kurz(meldung.get('zusammenfassung'), 300)}«")
        for k in ("frage", "grund", "hinweis"):
            if meldung.get(k):
                m += f" · {k} »{_kurz(meldung[k], 500)}«"
        teile.append(m)
    if befund and befund.get("grund"):
        teile.append(f"Befund der AMW: {_kurz(befund['grund'], 800)}")
    for k in ("abnahme", "regression"):
        r = (befund or {}).get(k)
        if r and r.get("befund"):
            teile.append(f"Ausgabe {k} (gekürzt): {_kurz(r.get('ausgabe'), 800)}")
    if (lauf or {}).get("abweichungen"):
        teile.append(f"Abweichungen: {'; '.join(lauf['abweichungen'])[:600]}")
    if notiz:
        teile.append(f"Übergabe-Notiz: {_kurz(notiz, 800)}")
    teile.append(f"Kosten: {e.get('total_cost_usd', 'unbekannt')} $ · Runden {e.get('num_turns', '–')} · Sitzung {(lauf or {}).get('sitzung') or '–'}")
    teile.append("Antworten (Stufe 1): nochmal frisch · Paket ändern (Chat-TL) · an einen Agenten im Fenster · verwerfen · Frage an Marcel"
                 + (f" · gelesen und passt: amw paket annehmen {aid} --grund …" if zeile == "E4" else ""))   # A1894
    return "\n".join(teile)


def anwenden(con, pid, aid, zeile, code, lauf=None, meldung=None, befund=None, p=None, quelle=None):
    """Zustand nach der Zeile setzen (über die erlaubten Übergänge), protokollieren, Empfänger benachrichtigen, Platz bei
    E1/E1n/E2/E3/E4/E6 ins Archiv (nichts gelöscht), bei E7 ebenso, wenn der geprüfte Kopf vorher im Projekt-Repo gesichert ist
    (A2105). Rückgabe {"zeile", "code", "zustand", "an", "archiv"}."""
    from . import arbeitspaket, db, kern, platz
    z = ZEILEN[zeile]
    titel = (con.execute("SELECT titel FROM aufgabe WHERE id = ?", (aid,)).fetchone() or [""])[0]
    grund = f"{zeile} {code}"[:200]
    for schritt in WEG[zeile]:
        arbeitspaket.zustand_setzen(con, pid, "AMW", aid, schritt, grund=grund)
    archiv = None
    notiz = None
    gesichert = None
    if zeile in ("E4", "E6") and p is not None and (befund or {}).get("kopf"):
        from . import mergeliste, pruefung_c            # A1894: Stand vor dem Archivieren ins Projekt-Repo – der Lead kann annehmen
        try:
            gesichert = mergeliste.kopf_sichern(con, pid, aid, pruefung_c.repo(p), befund["kopf"]) and mergeliste.gesichert(aid)
        except Exception as e:                                   # noqa: BLE001 – die Entscheidung gilt trotzdem; Befund melden
            notiz = f"Stand nicht gesichert: {type(e).__name__}: {e}"
    frei, kopf = None, (befund or {}).get("kopf")
    if zeile == "E7" and p is not None and kopf:
        gesichert, archiv, frei, notiz = _platz_frei(con, pid, aid, p, quelle, kopf)
    if z["archiv"] and p is not None:
        from . import arbeiter
        try:
            notiz = arbeiter.uebergabe(p) if zeile in ("E1", "E1n", "E2") else notiz
            archiv = platz.zuruecksetzen(p, projektordner=quelle, aufgabe=aid).get("archiv")
        except Exception as e:                                   # noqa: BLE001 – die Entscheidung gilt trotzdem; Befund melden
            notiz = (notiz or "") + f" · Platz nicht zurückgesetzt: {type(e).__name__}: {e}"
    haenger = (zeile, code) == ("E1n", "Hänger")                  # A2280: der Prüfer des Pakets entscheidet, wie es weitergeht
    an = None if bleibt_bei_amw(con, aid, zeile, code) else empfaenger(con, pid, "pruefer" if haenger else z["an"],
                                                                        meldung if zeile == "E3" else None)
    text = nachricht(zeile, code, aid, titel, lauf, meldung, befund, notiz)
    with db.schreiben(con):
        db.einfuegen(con, "plan_ereignis", projekt_id=pid, zeit_utc=db.jetzt(), von="AMW", art="paket_entscheidung", aufgabe_id=aid,
                     text=json.dumps({"zeile": zeile, "code": code, "an": an, "archiv": archiv, "kopf": (befund or {}).get("kopf"),
                                      "gesichert": gesichert,
                                      **({"quelle": "projekt", "platz_frei": frei} if frei is not None else {}),   # A2105
                                      **({"ohne_regression": (befund or {})["ohne_regression"]}
                                                                 if (befund or {}).get("ohne_regression") else {}),
                                      **({"riskant": (befund or {})["riskant_beleg"]} if (befund or {}).get("riskant_beleg") else {}),   # A2054
                                      **({"nachbessern": (befund or {})["nachbessern"]} if (befund or {}).get("nachbessern") else {})},   # A2897
                                     ensure_ascii=False))
        if an:
            kern._posten(con, pid, "AMW", an, "info" if zeile == "E1n" and not haenger else "meldung", f"{zeile} {code}: A{aid} {titel}"[:140], text,
                         aufgabe_id=aid)
        elif zeile == "E7" and p is not None and notiz and (lead := kern.lead(con, pid)):            # A2105: nur der Fehlerfall – sonst sagt E7 nichts
            kern._posten(con, pid, "AMW", lead, "meldung", f"A{aid} angenommen, Headless {p['nr']} bleibt belegt"[:140],
                         f"{notiz}\nDas Paket ist bereit zum Merge. Headless {p['nr']} wird mit der Auslieferung frei.", aufgabe_id=aid)
    return {"zeile": zeile, "code": code, "zustand": z["zustand"], "an": an, "archiv": archiv}


def bleibt_bei_amw(con, aid, zeile, code):
    """A2672 Punkt 10: keine Entscheidung für den Lead – E6 „Regel N“ immer, E1 C/technik, solange die vorige Entscheidung des Pakets
    kein C/technik war (vor dem Eintrag dieser Entscheidung aufrufen)."""
    if zeile == "E6" and str(code or "").startswith("Regel "):
        return True
    if (zeile, code) != ("E1", "C/technik"):
        return False
    r = con.execute("SELECT text FROM plan_ereignis WHERE aufgabe_id = ? AND art = 'paket_entscheidung' ORDER BY id DESC LIMIT 1",
                    (aid,)).fetchone()
    try:
        vorher = json.loads(r[0] or "{}") if r else {}
    except ValueError:
        vorher = {}
    return (vorher.get("zeile"), vorher.get("code")) != ("E1", "C/technik")


def _platz_frei(con, pid, aid, p, quelle, kopf):
    """A2105: nach E7 den geprüften Kopf ins Projekt-Repo sichern (kopf_sichern vergleicht ihn) und erst dann den Platz ins Archiv
    zurücksetzen. (Ref, Archiv, frei, Notiz): frei None = nicht gesichert – alles bleibt wie bisher am Platz; False = gesichert, aber
    der Platz ließ sich nicht zurücksetzen und bleibt belegt."""
    from . import mergeliste, platz, pruefung_c
    try:
        mergeliste.kopf_sichern(con, pid, aid, pruefung_c.repo(p), kopf)
    except Exception as e:                                       # noqa: BLE001 – die Annahme gilt trotzdem; der Platz bleibt belegt
        return None, None, None, f"Stand nicht gesichert: {type(e).__name__}: {e}"
    try:
        return mergeliste.gesichert(aid), platz.zuruecksetzen(p, projektordner=quelle, aufgabe=aid).get("archiv"), True, None
    except Exception as e:                                       # noqa: BLE001
        return mergeliste.gesichert(aid), None, False, f"Platz nicht zurückgesetzt: {type(e).__name__}: {e}"


STILLE_MIN, RUNDEN = 20, 15                                   # Vorgaben (§7), je Projekt: haenge_stille_min, haenge_runden


def haenge_werte(con, pid):
    r = con.execute("SELECT einstellungen FROM projekt WHERE id = ?", (pid,)).fetchone()
    e = json.loads((r[0] if r else None) or "{}")
    return {"stille_s": 60 * int(e.get("haenge_stille_min") or STILLE_MIN), "runden": int(e.get("haenge_runden") or RUNDEN)}


def haenge_melder(pid, aid, pfad=None):
    """Rückruf für arbeiter.laufen(haenge=…): meldet „hängt“ an Prüfer und Lead (A2108; ohne Lead an den Menschen) – eigene Datenbank-Verbindung (läuft in einem
    eigenen Faden), protokolliert. Beenden: A2280 – nach der doppelten Stille-Grenze beendet arbeiter.laufen den Lauf (E1n Hänger)."""
    def melden(art, text):
        from . import db, kern
        con = db.verbinde(pfad)
        try:
            titel = (con.execute("SELECT titel FROM aufgabe WHERE id = ?", (aid,)).fetchone() or [""])[0]
            an = {empfaenger(con, pid, "pruefer"), kern.lead(con, pid) or kern.ENTWICKLER}
            with db.schreiben(con):
                db.einfuegen(con, "plan_ereignis", projekt_id=pid, zeit_utc=db.jetzt(), von="AMW", art="paket_haengt", aufgabe_id=aid,
                             text=f"{art}: {text}")
                for x in sorted(an):
                    kern._posten(con, pid, "AMW", x, "info", f"A{aid} hängt? {text}"[:140],
                                 f"A{aid} {titel}: {text}. Bleibt der Arbeiter doppelt so lange still, beendet die AMW den Lauf (Hänger, zählt nicht"
                                 " in die Fehlserie) – sofort: amw platz notbremse <Platz> --von Entwickler.",
                                 aufgabe_id=aid)
        finally:
            con.close()
    return melden


def nachgebessert(con, pid, aid):
    """Gab es seit dem letzten (Neu-)Start dieses Pakets schon ein E5 (Nachbesserungslauf)? Dann ist das nächste C/rot E6.
    P269 (2): „nochmal frisch“ (Zustand wieder startklar) beginnt von vorn. A2897: nicht nach E6 „Regel N“ – dieser Neustart setzt den
    angehaltenen Nachbesserungslauf fort (fortsetzung), ein weiteres C/rot ist E6 C/rot."""
    nach = regel = False
    for art, text in con.execute("SELECT art, text FROM plan_ereignis WHERE projekt_id = ? AND aufgabe_id = ? AND art IN"
                                 " ('paket_entscheidung', 'paket_zustand') ORDER BY id", (pid, aid)):
        if art == "paket_zustand" and "→ startklar" in (text or ""):
            nach = nach and regel
        elif art == "paket_entscheidung":
            try:
                e = json.loads(text)
            except ValueError:
                continue
            regel = _regel_halt(e)
            if e.get("zeile") == "E5":
                nach = True
    return nach


def _regel_halt(e):
    """A2897: E6 „Regel N“ – der Nachbesserungslauf wurde wegen einer Startsperre (Regel 7/8) nicht gestartet."""
    return e.get("zeile") == "E6" and str(e.get("code") or "").startswith("Regel ")


def fortsetzung(con, pid, aid):
    """A2897: ist die letzte Entscheidung des Pakets E6 „Regel N“, setzt der nächste Start den angehaltenen Nachbesserungslauf fort:
    {"fehler": Befund der Abnahme (Daten), "kopf": geprüfter Stand, "gesichert": Ref im Projekt-Repo oder None} – sonst None."""
    r = con.execute("SELECT text FROM plan_ereignis WHERE projekt_id = ? AND aufgabe_id = ? AND art = 'paket_entscheidung' ORDER BY id DESC"
                    " LIMIT 1", (pid, aid)).fetchone()
    try:
        e = json.loads(r[0] or "{}") if r else {}
    except ValueError:
        return None
    if not _regel_halt(e):
        return None
    return {"fehler": e.get("nachbessern") or "", "kopf": e.get("kopf"), "gesichert": e.get("gesichert")}
