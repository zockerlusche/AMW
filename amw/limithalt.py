"""Wochenlimit-Halt (A1888, Marcel 20.11., D1305): Ab einer einstellbaren Schwelle hält die AMW alle Coder des Projekts an.

- Einstellung `limit_halt` des PCs (Prozent 1–100, Vorgabe 95; 0 = aus) gilt für alle Projekte (A1925); ein Projektwert zählt nur,
  wenn er strenger ist – nur Mensch oder Lead (kern.projekt_einstellen). Dieselbe Grenze gilt für Headless (Regel 8, A2178).
- Messung wie Startregel 8 (tokenprognose.lage_gemerkt). Ab der Schwelle: je Coder (alle Agenten außer Leads, nicht
  ausgeschaltet/entfernt) ein Halt (Tabelle sperre, art halt, von AMW, Text „Wochenlimit …“) mit STOPP-Nachricht; Meldung an
  Lead und Mensch. Ein Halt beendet nichts hart: laufende Arbeit endet sauber mit Zwischenstand und Übergabe-Notiz.
- Höchstens einmal je Woche (seit dem letzten Reset): heben Lead oder Mensch den Halt auf (amw weiter / Workbench), kommt er
  in derselben Woche nicht wieder.
- Von selbst aufgehoben, wenn der Verbrauch unter der Schwelle liegt (nach dem Wochenwechsel) oder die Einstellung aus ist.
  Ohne Messung bleibt ein gesetzter Halt stehen – außer (A2183) der angekündigte Reset ist vorbei und die letzte Messung älter
  als er: dann ist ihr Wert überholt (alle Coder angehalten und still, es käme sonst nie eine neue Messung). Die erste neue
  Messung zählt wieder normal; aus einem überholten Wert entsteht kein neuer Halt."""
import datetime
import json

from . import db, kern

TEXT = "Wochenlimit"                                # Anfang des Halt-Texts – daran erkennt die AMW ihre eigenen Halte


def schwelle(con, pid):
    """Schwelle in Prozent oder None (aus). A1925 (E4, #29883): Das Konto ist eines – es gilt die PC-Einstellung limit_halt
    (Vorgabe 95, 0 = aus) für alle Projekte; ein Wert des Projekts gilt nur, wenn er strenger (kleiner) ist."""
    from . import einstellungen
    pc = einstellungen.wert("limit_halt")
    r = con.execute("SELECT einstellungen FROM projekt WHERE id = ?", (pid,)).fetchone()
    try:
        e = json.loads((r[0] if r else None) or "{}")
        eigen = int(e.get("limit_halt") or 0)
    except (TypeError, ValueError):
        eigen = 0
    werte = [v for v in (pc, eigen) if 1 <= v <= 100]
    return min(werte) if werte else None


def aktive(con, pid):
    return con.execute("SELECT * FROM sperre WHERE projekt_id = ? AND art = 'halt' AND von = 'AMW' AND text LIKE ?"
                       " AND aufgehoben_utc IS NULL ORDER BY id", (pid, TEXT + "%")).fetchall()


def coder(con, pid):
    """Wen der Halt trifft: alle Agenten des Projekts außer Leads, nicht ausgeschaltet, nicht entfernt."""
    return [r["kennung"] for r in con.execute(
        "SELECT kennung FROM agent WHERE projekt_id = ? AND entfernt_utc IS NULL AND soll != 'aus' ORDER BY kennung", (pid,))
        if not kern.ist_lead(con, pid, r["kennung"])]


def _lage(con):
    from . import tokenprognose
    try:
        return tokenprognose.lage_gemerkt(con) or {}
    except Exception:                                # Messung ist Zusatz – ohne sie entscheidet die AMW nichts
        return {}


def _zeit(x):
    """datetime (UTC) aus datetime oder ISO-Text, sonst None."""
    if isinstance(x, datetime.datetime):
        return x if x.tzinfo else x.replace(tzinfo=datetime.timezone.utc)
    if not x:
        return None
    try:
        t = datetime.datetime.fromisoformat(str(x).strip().replace(" ", "T").replace("Z", "+00:00"))
    except ValueError:
        return None
    return t if t.tzinfo else t.replace(tzinfo=datetime.timezone.utc)


def ueberholt(lage, jetzt=None):
    """A2183: Ist der letzte Messwert durch den Wochenwechsel überholt? Ja, wenn der angekündigte Reset (Statuszeile der
    zuletzt gemeldeten Sitzung, sonst eine Woche nach dem letzten beobachteten) vorbei ist und die Messung davor liegt."""
    gemessen = _zeit(lage.get("gemessen_utc"))
    reset, letzter = _zeit(lage.get("angekuendigt_utc")), _zeit(lage.get("letzter_reset_utc"))
    if reset is None and letzter is not None:
        reset = letzter + datetime.timedelta(days=7)
    jetzt = _zeit(jetzt) or datetime.datetime.now(datetime.timezone.utc)
    return bool(gemessen and reset and gemessen < reset <= jetzt)


def wert_fuer_start(con, lage=None, jetzt=None):
    """A2280: Wochenlimit in Prozent für die Startregel der Headless (waechter Regel 8, Nachbesserungslauf) – (wert, überholt).
    Ist der Wochenwechsel vorbei und die Messung von davor (ueberholt), gilt sie nicht mehr: (None, True) – der Halt hebt sich
    nach dem Reset selbst auf, auch ohne neue Messung. Ohne Messung (None, False)."""
    lage = dict(_lage(con) if lage is None else lage)
    if not lage:
        return None, False
    if "angekuendigt_utc" not in lage:
        try:
            from . import tokenprognose
            lage["angekuendigt_utc"] = tokenprognose.reset_angekuendigt(con)
        except Exception:                            # noqa: BLE001 – ohne Ankündigung gilt der beobachtete Reset + 7 Tage
            pass
    if ueberholt(lage, jetzt):
        return None, True
    return lage.get("wert"), False


def _an_lead_und_mensch(con, pid):
    return ",".join(dict.fromkeys([k for k in (kern.lead(con, pid), kern.ENTWICKLER) if k]))


def _frage_schliessen(con, pid, grund):
    """A2854 (Marcel 12.12. 06:40): hebt die AMW den Halt selbst auf, gilt die offene Wochenlimit-Frage an den Menschen als erledigt –
    beantwortet von der AMW mit „von selbst weiter: <Grund>“ (normaler Antwort-Weg, Verlauf). Damit fällt auch die Warnung im Leitstand
    weg, denn die zeigt nur offene Fragen der AMW (menschfrage.offene). Fehler stören die Runde nie."""
    from . import menschfrage
    for q in menschfrage.offene(con, pid):
        if q.get("art") != menschfrage.WOCHENLIMIT:
            continue
        try:
            kern.frage_antworten(con, pid, q["frage"], "text", f"von selbst weiter: {grund}", "amw", von="AMW")
        except kern.AmwFehler:
            pass


def runde(con, lage=None, jetzt=None):
    """Dienst-Runde über alle Projekte. lage: {"wert", "letzter_reset_utc", "gemessen_utc", "angekuendigt_utc"} (Tests); sonst
    gemessen. Rückgabe: Ereignisse."""
    if lage is None:
        lage = dict(_lage(con))
        try:
            from . import tokenprognose
            lage.setdefault("angekuendigt_utc", tokenprognose.reset_angekuendigt(con))
        except Exception:                            # noqa: BLE001 – ohne Ankündigung gilt der beobachtete Reset + 7 Tage
            pass
    alt = ueberholt(lage, jetzt)                     # A2183: Wochenwechsel vorbei, Messung von davor
    wert = None if alt else lage.get("wert")
    periode = str(lage.get("letzter_reset_utc") or "ohne Reset")
    ereignisse = []
    for (pid,) in con.execute("SELECT id FROM projekt").fetchall():
        s = schwelle(con, pid)
        halte = aktive(con, pid)
        if halte and (s is None or alt or (wert is not None and wert < s)):
            grund = ("Halt beim Wochenlimit ist aus" if s is None else "Wochenwechsel – alte Messung überholt" if alt
                     else f"Wochenlimit bei {wert:.0f} % – unter {s} %")
            with db.schreiben(con):
                con.execute(f"UPDATE sperre SET aufgehoben_utc = ? WHERE id IN ({','.join('?' * len(halte))})",
                            (db.jetzt(), *[h["id"] for h in halte]))
                kern._posten(con, pid, "AMW", ",".join(dict.fromkeys(h["gilt_fuer"] for h in halte)), "freigabe",
                             f"WEITER: {grund}", "Der Halt beim Wochenlimit ist aufgehoben – weiter mit deiner Liste.")
                kern._posten(con, pid, "AMW", _an_lead_und_mensch(con, pid), "info", f"Halt beim Wochenlimit aufgehoben: {grund}")
            _frage_schliessen(con, pid, grund)          # A2854: die Frage an den Menschen (und damit ihre Warnung) erledigt sich
            ereignisse.append(f"P{pid}: Halt aufgehoben ({grund})")
            continue
        if s is None or wert is None or wert < s or halte:
            continue
        if con.execute("SELECT 1 FROM plan_ereignis WHERE projekt_id = ? AND art = 'limit_halt' AND text = ?",
                       (pid, periode)).fetchone():
            continue                                    # diese Woche schon angehalten – von Hand aufgehoben, gilt
        wen = coder(con, pid)
        if not wen:
            continue
        text = f"{TEXT} bei {wert:.0f} % (Schwelle {s} %)"
        jetzt = db.jetzt()
        with db.schreiben(con):
            for k in wen:
                db.einfuegen(con, "sperre", projekt_id=pid, art="halt", gilt_fuer=k, von="AMW", text=text, seit_utc=jetzt)
            db.einfuegen(con, "plan_ereignis", projekt_id=pid, zeit_utc=jetzt, von="AMW", art="limit_halt", text=periode)
            kern._posten(con, pid, "AMW", ",".join(wen), "stopp", f"HALT: {text}",
                         "Laufende Arbeit sauber beenden: Zwischenstand auf deinen Zweig committen, Übergabe-Notiz an die Aufgabe,"
                         " keine neuen Läufe, keine Auslieferung, nichts Neues anfangen – bis „weiter“ kommt (Lead oder Mensch,"
                         " sonst von selbst nach dem Wochenwechsel).")
            lead = kern.lead(con, pid)                   # A2532 (B3017): der Mensch entscheidet in „Für dich“ – dem Lead die Meldung
            if lead and lead != kern.ENTWICKLER:
                kern._posten(con, pid, "AMW", lead, "meldung", f"Wochenlimit-Halt: {text}",
                             f"Angehalten: {', '.join(wen)}. Auch du: nichts Neues anfangen, nur noch Weckrufe, bei denen sonst etwas"
                             " kaputtginge. Ob es diese Woche weitergeht, entscheidet der Mensch in „Für dich“; sonst hebt die AMW den"
                             " Halt nach dem Wochenwechsel selbst auf.")
        from . import menschfrage
        menschfrage.wochenlimit_fragen(con, pid, periode, wen, text)
        ereignisse.append(f"P{pid}: Halt für {', '.join(wen)} ({text})")
    return ereignisse
