"""A2530 (Marcel 14:57, B3017): Entscheidungen, die nur der Mensch trifft, als Frage unter „Für dich“ mit Knöpfen und Empfehlung – nie nur
als Text im Terminal eines Agenten oder als Befehl zum Abtippen; für alle Projekte.

Gemeinsamer Helfer: stellen() legt die Frage der AMW an den Menschen an und merkt sich ihre Art und Daten (plan_ereignis MERK);
beantwortet() – aus kern.frage_antworten – führt die Handlung der Art aus, wenn der Mensch eine Option gewählt hat.
Teil 1: PLANER_GRENZE – die Tagesgrenze der Planer ist erreicht: A „heute auf 2×“ / B „morgen weiter“.
WOCHENLIMIT (A2532) – Halt beim Wochenlimit. BILDSCHIRM (A2533) – ein Lauf mit Fenster wartet: A „60 min freigeben“ / B „nicht jetzt“."""
import json

from . import db, kern, rechte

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
    return handlung(con, pid, option, {**(d.get("daten") or {}), "frage": int(fid)}) if handlung else None   # A2851: mit F-Nummer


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


# --- A2658 (Lead #42730): AMW-Einrichtung im Agentenordner fehlt (Hooks/Statuszeile) -------------------------------------------
EINRICHTUNG = "einrichtung"


def einrichtung_fragen(con, pid, k, ordner, fehlt):
    """Hook-Ereignisse fehlen und im Ordner des Agenten fehlt die Einrichtung: einmal je Agent und Ordner die Frage an den Menschen
    (Einstellungen eines Agenten ändert nur er). Rückgabe: F-Nummer oder None (schon gefragt)."""
    if gestellt(con, pid, EINRICHTUNG, agent=k, ordner=ordner):
        return None
    return stellen(con, pid, EINRICHTUNG, f"{k}: AMW-Einrichtung im Ordner fehlt (Hooks/Statuszeile) – neu einrichten?",
                   [("A", "Einrichten – die AMW ergänzt Hooks und Statuszeile und bittet den Agenten um einen Neustart"),
                    ("B", "Lassen – nichts ändern")],
                   "A", f"Im Ordner {ordner} fehlt: {', '.join(fehlt)}. Ohne Hooks sieht die AMW nicht, was {k} tut (der Leitstand zeigt "
                   "„Hook-Ereignisse fehlen“).", daten={"agent": k, "ordner": ordner}, worum=f"{k} · {ordner}")


def _einrichtung(con, pid, option, daten):
    from . import einrichtung
    if option != "A":
        return "Einrichtung: nichts geändert"
    k, ordner = daten.get("agent"), daten.get("ordner")
    projekt = con.execute("SELECT name FROM projekt WHERE id = ?", (pid,)).fetchone()[0]
    try:
        aenderungen = einrichtung.agenten_ordner_einrichten(ordner, projekt=projekt)
    except (OSError, ValueError) as e:
        return f"Einrichtung in {ordner} ging nicht: {e}"
    kern._posten(con, pid, "AMW", k, "auftrag", "Einrichtung im Ordner ergänzt – bitte Sitzung neu starten",
                 f"Im Ordner {ordner} fehlten Hooks/Statuszeile; die AMW hat ergänzt: {', '.join(aenderungen) or 'nichts (war schon da)'}."
                 " Hooks wirken erst in einer neuen bzw. fortgesetzten Sitzung: Sitzung beenden und neu starten (claude --continue).")
    return f"Einrichtung in {ordner}: {', '.join(aenderungen) or 'war schon da'} – {k} um Neustart gebeten"


# --- A2851 (Marcel 12.12.): ohne Arbeitsordner kein Start – der Mensch legt ihn fest ---------------------------------------------
ARBEITSORDNER = "arbeitsordner"


def arbeitsordner_fragen(con, pid, projekt, ordner):
    """Höchstens eine offene Frage je Projekt: A = Vorschlag, B = anderer Ordner (Pfad als Antworttext). Vorschlag nach TH169 Fassung 2
    (B2987, Marcel 12.12. 06:40): „<Projektordner>-Arbeit“ – gibt es schon „<Projektordner>-work“, wird der übernommen.
    Rückgabe: F-Nummer oder None (eine Frage ist schon offen)."""
    import os
    if offene_frage(con, pid, ARBEITSORDNER):
        return None
    stamm = ordner.rstrip("\\/")
    vorschlag = stamm + "-work" if os.path.isdir(stamm + "-work") else stamm + "-Arbeit"
    return stellen(con, pid, ARBEITSORDNER, f"Arbeitsordner für {projekt} festlegen",
                   [("A", f"{vorschlag} (Vorschlag)"), ("B", "Anderer Ordner – den Pfad als Antwort schreiben")],
                   "A", f"Ohne Arbeitsordner startet für {projekt} kein Agent und kein Lauf. Im Projektordner {ordner} wird nur das Projekt"
                   " gebaut; alles Temporäre der Agenten liegt im Arbeitsordner.", daten={"vorschlag": vorschlag}, worum=projekt)


def _anmerkung(con, pid, fid):
    r = con.execute("SELECT text FROM wortlaut WHERE projekt_id = ? AND bemerkung LIKE ? ORDER BY id DESC LIMIT 1",
                    (pid, f"Anmerkung zur Antwort auf F{int(fid)} (%")).fetchone()
    return (r[0] if r else "").strip()


def _arbeitsordner(con, pid, option, daten):
    """A: der Vorschlag; B: der Pfad aus dem Antworttext bzw. der Anmerkung neben B. Gesetzt über kern.projekt_einstellen (dieselben
    Prüfungen wie in den Einstellungen); der Ordner wird angelegt."""
    import os
    ziel = daten.get("vorschlag") if option == "A" else (daten.get("ordner") or _anmerkung(con, pid, daten.get("frage") or 0))
    ziel = (ziel or "").strip().strip("\"'")
    if not ziel:
        return "Arbeitsordner: kein Pfad angegeben – die Frage kommt beim nächsten Start wieder"
    try:
        kern.projekt_einstellen(con, pid, kern.ENTWICKLER, platz_wurzel=ziel)
        os.makedirs(ziel, exist_ok=True)
    except (kern.AmwFehler, OSError) as e:
        return f"Arbeitsordner {ziel} nicht gesetzt: {e} – die Frage kommt beim nächsten Start wieder"
    return f"Arbeitsordner festgelegt: {ziel}"


def _deuten_arbeitsordner(text, daten):
    """Ein Text, der wie ein vollständiger Pfad aussieht → B mit diesem Ordner; „a“/„ja“/„vorschlag“ → A."""
    import os
    import re
    t = (text or "").strip().strip("\"'")
    if os.path.isabs(t) or re.match(r"^[A-Za-z]:[\\/]", t):
        return "B", {**daten, "ordner": t}
    if re.fullmatch(r"(?i)a|ja|ok|vorschlag|passt", t):
        return "A", daten
    return None


# --- A2673: eine Ablehnung, die nur der Mensch lösen kann ---------------------------------------------------------------------
ABLEHNUNG = "ablehnung"


def _ablehnung(con, pid, option, daten):
    """Der Mensch hat entschieden: A erledigt er selbst, B verworfen – der Absender erfährt es; der Fall ist gelöst (ablehnung.offene)."""
    text = "Mensch erledigt es selbst" if option == "A" else "verworfen"
    if daten.get("absender") and not rechte.amw_oder_mensch(daten["absender"]):
        with db.schreiben(con):
            kern._posten(con, pid, "AMW", daten["absender"], "info", f"Ablehnung #{daten.get('nachricht')}: {text}")
    return f"Ablehnung #{daten.get('nachricht')}: {text}"


THEMA_STILL = "thema_still"                  # A2738: freigegebenes Thema, Planer kann nicht starten – Jetzt planen / Nichts zu bauen
PLAN_JA = "plan_ja"                          # A2738: Planentwurf liegt vor – Ja, anlegen / Neu planen


def _thema_still(con, pid, option, daten):
    from . import planer, themen
    tid = int(daten["thema"])
    if option == "B":
        themen.nichts_zu_bauen(con, pid, kern.ENTWICKLER, f"TH{tid}", "Für dich: nichts zu bauen")
        return f"TH{tid}: nichts zu bauen vermerkt"
    return planer.anstossen(con, pid, tid, daten.get("fassung"), von=kern.ENTWICKLER, erneut=True, trotz_aus=True) or f"TH{tid}: –"


def _plan_ja(con, pid, option, daten):
    from . import planer, themen
    tid = int(daten["thema"])
    if option == "B":
        st = themen.status(con, themen.finden(con, pid, tid))
        return planer.anstossen(con, pid, tid, st.get("fassung"), von=kern.ENTWICKLER, erneut=True, trotz_aus=True) or f"TH{tid}: –"
    angelegt = planer.uebernehmen(con, pid, kern.ENTWICKLER, tid, int(daten["entwurf"]))
    return f"TH{tid}: Plan angelegt ({', '.join(sorted(set(angelegt.values()))[:8])})"


def _leerlauf(con, pid, option, daten):
    from . import ueberwachung                     # A2672 Stufe 3: nichts läuft, der Lead hat nicht angestoßen
    return ueberwachung.leerlauf_beantwortet(con, pid, option, daten)


HANDLUNGEN = {PLANER_GRENZE: _planer_grenze, WOCHENLIMIT: _wochenlimit, BILDSCHIRM: _bildschirm, EINRICHTUNG: _einrichtung,
              ABLEHNUNG: _ablehnung, "leerlauf": _leerlauf, THEMA_STILL: _thema_still, PLAN_JA: _plan_ja,
              ARBEITSORDNER: _arbeitsordner}


# --- A2710: Text-Antwort des Menschen statt Option -------------------------------------------------------------------------------
# Befund Lead 08.12. 19:30: F5537 „Heute weiter mit max 20$“ blieb ohne Wirkung – die Handlung lief nur bei einer gewählten Option.
TEXT_GEDEUTET = "menschfrage_text"          # plan_ereignis {"frage", "ergebnis"}: die Text-Antwort ist verarbeitet (gedeutet oder an den Lead)


def _deuten_grenze(text, daten):
    """Planer-Tagesgrenze: ein Betrag („max 20$“, „20 Dollar“, „auf 12,5“) → A mit diesem Betrag; „morgen“ → B; „ja/weiter“ → A."""
    import re
    t = (text or "").lower()
    m = re.search(r"(\d+(?:[.,]\d+)?)", t)
    if m:
        return "A", {**daten, "neu": float(m.group(1).replace(",", "."))}
    if "morgen" in t:
        return "B", daten
    if re.search(r"\b(ja|weiter|ok|okay|gerne|passt)\b", t):
        return "A", daten
    return None


DEUTEN = {PLANER_GRENZE: _deuten_grenze, ARBEITSORDNER: _deuten_arbeitsordner}


def _deuten_option(con, fid, text):
    """Allgemein: der Text ist genau der Kennbuchstabe oder der Text einer Option → diese Option, sonst None."""
    f = con.execute("SELECT optionen FROM frage WHERE id = ?", (fid,)).fetchone()
    t = " ".join((text or "").split()).strip(" .)!").lower()
    for o in json.loads((f["optionen"] if f else None) or "[]"):
        if t and t in (str(o["kenn"]).lower(), " ".join(str(o["text"]).split()).lower()):
            return o["kenn"]
    return None


def mit_handlung(con, pid, fid):
    """Ist F<fid> eine Frage dieses Helfers mit einer Handlung?"""
    d = _merk(con, pid, fid)
    return bool(d and d.get("art") in HANDLUNGEN)


def text_gedeutet(con, pid, fid):
    return con.execute("SELECT 1 FROM plan_ereignis WHERE projekt_id = ? AND art = ? AND text LIKE ?",
                       (pid, TEXT_GEDEUTET, f'{{"frage": {int(fid)},%')).fetchone() is not None


def gedeutet_merken(con, pid, fid, ergebnis):
    with db.schreiben(con):
        db.einfuegen(con, "plan_ereignis", projekt_id=pid, zeit_utc=db.jetzt(), von="AMW", art=TEXT_GEDEUTET,
                     text=json.dumps({"frage": int(fid), "ergebnis": (ergebnis or "")[:300]}, ensure_ascii=False))


def text_beantwortet(con, pid, fid, von, text):
    """Aus kern.frage_antworten (außerhalb einer Transaktion): der Mensch hat F<fid> per Text beantwortet. Lässt sich der Text eindeutig
    einer Option zuordnen, führt die AMW deren Handlung aus. Rückgabe: Text für den Verlauf oder None (nicht zuzuordnen)."""
    d = _merk(con, pid, fid)
    if not d or not rechte.ist_mensch(von) or d.get("art") not in HANDLUNGEN:
        return None
    daten = d.get("daten") or {}
    deuten = DEUTEN.get(d.get("art"))
    r = deuten(text, daten) if deuten else None
    if r is None and (k := _deuten_option(con, fid, text)):
        r = (k, daten)
    if r is None:
        return None
    erg = HANDLUNGEN[d["art"]](con, pid, r[0], r[1]) or f"Option {r[0]}"
    gedeutet_merken(con, pid, fid, erg)
    return f"Text-Antwort als {r[0]} gedeutet: {erg}"


def text_nachholen(con, pid):
    """A2710 (3): Text-Antworten des Menschen von heute auf Fragen dieses Helfers, die noch niemand verarbeitet hat (vor dem Paket
    verworfen), einmal über denselben Weg wie kern.frage_antworten nachholen. Ältere bleiben, wie sie sind. Rückgabe: F-Nummern."""
    from . import planer
    heute, aus = planer._tag(), []
    for f in con.execute("SELECT id, antwort, antwort_utc FROM frage WHERE projekt_id = ? AND von = 'AMW' AND status = 'beantwortet'"
                         " AND antwort_art = 'text' AND antwort_utc IS NOT NULL ORDER BY id", (pid,)).fetchall():
        if planer._tag(f["antwort_utc"]) != heute or not mit_handlung(con, pid, f["id"]) or text_gedeutet(con, pid, f["id"]):
            continue
        v = con.execute("SELECT von FROM frage_verlauf WHERE frage_id = ? AND art = 'antwort' ORDER BY id DESC LIMIT 1",
                        (f["id"],)).fetchone()
        if not v or not rechte.ist_mensch(v["von"]):
            continue
        kern.text_antwort_handeln(con, pid, f["id"], v["von"], f["antwort"])
        aus.append(f["id"])
    return aus
