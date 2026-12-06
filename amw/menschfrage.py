"""A2530 (Marcel 14:57, B3017): Entscheidungen, die nur der Mensch trifft, als Frage unter „Für dich“ mit Knöpfen und Empfehlung – nie nur
als Text im Terminal eines Agenten oder als Befehl zum Abtippen; für alle Projekte.

Gemeinsamer Helfer: stellen() legt die Frage der AMW an den Menschen an und merkt sich ihre Art und Daten (plan_ereignis MERK);
beantwortet() – aus kern.frage_antworten – führt die Handlung der Art aus, wenn der Mensch eine Option gewählt hat.
Teil 1: PLANER_GRENZE – die Tagesgrenze der Planer ist erreicht: A „heute auf 2×“ / B „morgen weiter“.
WOCHENLIMIT (A2532) – Halt beim Wochenlimit. BILDSCHIRM (A2533) – ein Lauf mit Fenster wartet: A „60 min freigeben“ / B „nicht jetzt“."""
import json

from . import db, kern

MERK = "menschfrage"                       # plan_ereignis: {"frage", "art", "daten"}
PLANER_GRENZE = "planer_grenze"


def stellen(con, pid, art, kurz, optionen, empfehlung, grund, daten=None, worum=None):
    """Frage der AMW an den Menschen mit Knöpfen; Art und Daten für die Handlung bei der Antwort. Eigene Transaktionen. → F-Nummer."""
    fid = kern.frage_neu(con, pid, "AMW", "entwickler", kurz, optionen, empfehlung=empfehlung, grund=grund, worum=worum, pruefen=False)
    with db.schreiben(con):
        db.einfuegen(con, "plan_ereignis", projekt_id=pid, zeit_utc=db.jetzt(), von="AMW", art=MERK,
                     text=json.dumps({"frage": fid, "art": art, "daten": daten or {}}, ensure_ascii=False))
    return fid


def _merk(con, pid, fid):
    for (t,) in con.execute("SELECT text FROM plan_ereignis WHERE projekt_id = ? AND art = ? ORDER BY id DESC", (pid, MERK)):
        try:
            d = json.loads(t or "{}")
        except ValueError:
            continue
        if d.get("frage") == int(fid):
            return d
    return None


def gestellt(con, pid, art, **daten):
    """Gibt es schon eine Frage dieser Art mit diesen Daten (z. B. derselbe Tag)?"""
    for (t,) in con.execute("SELECT text FROM plan_ereignis WHERE projekt_id = ? AND art = ?", (pid, MERK)):
        try:
            d = json.loads(t or "{}")
        except ValueError:
            continue
        if d.get("art") == art and all((d.get("daten") or {}).get(k) == v for k, v in daten.items()):
            return True
    return False


def offene_frage(con, pid, art, **daten):
    """A2532: die noch offene Frage dieser Art (mit diesen Daten) – F-Nummer oder None (für den Weg aus Leitstand/Team dorthin)."""
    for (t,) in con.execute("SELECT text FROM plan_ereignis WHERE projekt_id = ? AND art = ? ORDER BY id DESC", (pid, MERK)):
        try:
            d = json.loads(t or "{}")
        except ValueError:
            continue
        if d.get("art") == art and all((d.get("daten") or {}).get(k) == v for k, v in daten.items()):
            f = con.execute("SELECT status FROM frage WHERE id = ?", (d.get("frage"),)).fetchone()
            if f and f["status"] == "offen":
                return d["frage"]
    return None


def offene(con, pid):
    """A2532: alle noch offenen Fragen dieses Helfers – [{"frage", "art", "kurz"}] (für die Warnzeile im Leitstand)."""
    aus = []
    for (t,) in con.execute("SELECT text FROM plan_ereignis WHERE projekt_id = ? AND art = ? ORDER BY id", (pid, MERK)):
        try:
            d = json.loads(t or "{}")
        except ValueError:
            continue
        f = con.execute("SELECT kurz, status FROM frage WHERE id = ?", (d.get("frage"),)).fetchone()
        if f and f["status"] == "offen":
            aus.append({"frage": d["frage"], "art": d.get("art"), "kurz": f["kurz"]})
    return aus


def beantwortet(con, pid, fid, von, option):
    """Aus kern.frage_antworten (nach dem Speichern der Antwort, außerhalb einer Transaktion): Handlung der Art – nur, wenn der Mensch
    selbst gewählt hat. Rückgabe: Text für den Verlauf oder None (keine Frage dieses Helfers)."""
    from . import rechte
    d = _merk(con, pid, fid)
    if not d or not rechte.ist_mensch(von):
        return None
    handlung = HANDLUNGEN.get(d.get("art"))
    return handlung(con, pid, option, d.get("daten") or {}) if handlung else None


# --- Teil 1: Tagesgrenze der Planer --------------------------------------------------------------------------------------------

def planer_grenze_fragen(con, pid):
    """Die Tagesgrenze der Planer ist erreicht: einmal am Tag die Frage an den Menschen. Rückgabe: F-Nummer oder None (schon gefragt)."""
    from . import planer
    tag, grenze = planer._tag(), planer.tagesgrenze(con, pid)
    if grenze is None or gestellt(con, pid, PLANER_GRENZE, tag=tag):
        return None
    usd, neu = planer.heute_usd(con, pid), round(grenze * 2, 2)
    wartet = sorted(t for t in planer._wartet(con, pid) if t is not None)
    themen = ", ".join(f"TH{t}" for t in wartet) or "–"
    de = lambda x, f: format(x, f).replace(".", ",")      # noqa: E731 – Texte der AMW an den Menschen: deutsches Zahlenformat
    return stellen(con, pid, PLANER_GRENZE, f"Planer: Tagesgrenze {de(grenze, 'g')} $ erreicht ({de(usd, '.2f')} $) – heute weiter?",
                   [("A", f"Grenze heute auf {de(neu, 'g')} $ – die wartenden Planer laufen gleich weiter"),
                    ("B", "Morgen weiter – die AMW plant morgen selbst")],
                   "A", f"Es warten {len(wartet)} Planer ({themen}); ohne sie wartet die Planung bis morgen.",
                   daten={"tag": tag, "grenze": grenze, "neu": neu})


def _planer_grenze(con, pid, option, daten):
    from . import planer
    if option != "A":
        return "Planer: morgen weiter"
    if daten.get("tag") != planer._tag():
        return "Planer: die Frage galt für einen anderen Tag – nichts geändert"
    with db.schreiben(con):
        db.einfuegen(con, "plan_ereignis", projekt_id=pid, zeit_utc=db.jetzt(), von=kern.ENTWICKLER, art=planer.GRENZE_HEUTE,
                     text=json.dumps({"tag": daten["tag"], "usd": daten["neu"]}))
    erg = planer.weiter_heute(con, pid)
    return f"Planer: Grenze heute {daten['neu']:g} $" + (f" – {'; '.join(erg)}" if erg else "")


# --- A2532: Halt beim Wochenlimit ----------------------------------------------------------------------------------------------

WOCHENLIMIT = "wochenlimit"


def wochenlimit_fragen(con, pid, periode, wen, text):
    """Der Halt beim Wochenlimit ist gesetzt: einmal je Woche (periode) die Frage an den Menschen. Rückgabe: F-Nummer oder None."""
    if gestellt(con, pid, WOCHENLIMIT, periode=periode):
        return None
    return stellen(con, pid, WOCHENLIMIT, f"{text} – angehalten: {', '.join(wen)}. Weiter?",
                   [("A", "Weiter arbeiten – Halt aufheben, diese Woche kein neuer"),
                    ("B", "Angehalten lassen – nach dem Wochenwechsel geht es von selbst weiter")],
                   "B", "Das Wochenlimit ist fast verbraucht; was jetzt noch läuft, fehlt bis zum Wechsel.",
                   daten={"periode": periode, "wen": list(wen)})


def _wochenlimit(con, pid, option, daten):
    if option != "A":
        return "Wochenlimit: angehalten bis zum Wochenwechsel"
    for k in daten.get("wen") or []:
        try:
            kern.weiter(con, pid, kern.ENTWICKLER, k)
        except kern.AmwFehler:
            pass
    return "Wochenlimit: Halt aufgehoben für " + ", ".join(daten.get("wen") or [])


# --- Teil 2 (A2533): ein Lauf wartet auf die Bildschirmfreigabe ----------------------------------------------------------------
BILDSCHIRM = "bildschirm"
BILDSCHIRM_MIN = 60                         # „A“ gibt den Bildschirm so lange frei


def bildschirm_fragen(con, pid):
    """Ein Lauf mit Fenster (--schirm) wartet, der Bildschirm ist zu: einmal je Lauf die Frage an den Menschen. Rückgabe: neue F-Nummern."""
    from . import schirm
    if schirm.zustand(con)["frei"]:
        return []
    aus = []
    for l in con.execute("SELECT id, agent, beschreibung, aufgabe_id FROM lauf WHERE projekt_id = ? AND status = 'angemeldet' AND schirm = 1"
                         " ORDER BY id", (pid,)).fetchall():
        if gestellt(con, pid, BILDSCHIRM, lauf=l["id"]):
            continue
        was = (l["beschreibung"] or "").strip()[:80] or "Lauf mit Fenster"
        aus.append(stellen(con, pid, BILDSCHIRM, f"L{l['id']} ({l['agent']}) wartet auf den Bildschirm – jetzt freigeben?",
                           [("A", f"Bildschirm für {BILDSCHIRM_MIN} min freigeben – der Lauf startet gleich, Fenster gehen auf"),
                            ("B", "Nicht jetzt – der Lauf wartet weiter")],
                           "A", f"„{was}“ öffnet Fenster und läuft erst, wenn du den Bildschirm freigibst.",
                           daten={"lauf": l["id"]}, worum=f"L{l['id']}: {was}" + (f" (A{l['aufgabe_id']})" if l["aufgabe_id"] else "")))
    return aus


def _bildschirm(con, pid, option, daten):
    from datetime import datetime, timedelta

    from . import schirm
    if option != "A":
        return "Bildschirm bleibt zu"
    l = con.execute("SELECT status FROM lauf WHERE id = ?", (daten.get("lauf"),)).fetchone()
    if not l or l["status"] != "angemeldet":
        return f"L{daten.get('lauf')} wartet nicht mehr – Bildschirm bleibt, wie er ist"
    bis = (datetime.now() + timedelta(minutes=BILDSCHIRM_MIN)).strftime("%Y-%m-%d %H:%M")
    schirm.setzen(con, pid, kern.ENTWICKLER, True, grund=f"Für dich: L{daten['lauf']} wartete auf den Bildschirm", bis=bis, quelle="workbench")
    return f"Bildschirm frei bis {bis[-5:]} für L{daten['lauf']}"


HANDLUNGEN = {PLANER_GRENZE: _planer_grenze, WOCHENLIMIT: _wochenlimit, BILDSCHIRM: _bildschirm}
