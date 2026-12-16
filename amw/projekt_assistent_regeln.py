"""Projekt-Assistent (TH177), Schritte 6, 7 und 9 – bündelt vorhandene Befehle, erfindet keine neuen Einstellungen.

Schritt 6 „regeln“: Grund-Regelwerk übernehmen (A1521, amw/regelwerk.py), Freigaben je Projekt (A2032: thema_, grobplan_,
feinplan_, abschluss_freigabe) und der Projekt-Schalter aus | probe | an (A1926, amw/schalter.py).
Schritt 7 „rang_kosten“: Rang (PC-Einstellung projekt_rang, Vorrang), Zeitfenster schwerer Läufe (lauf_fenster), Ressourcen
(Arbeitsplätze plaetze), Wochenlimit-Anteil (limit_halt) und Tagesgrenze der Planer (planer_tagesgrenze_usd).
Schritt 9 „benutzer_rechte“ (TH150): vorerst nur Zustand und Hinweistext – ist online noch nichts da, gilt er als „offen, später“.

Vorgaben neuer Projekte kommen nur aus kern.neue_projekt_einstellungen (A2185, seit A3021 nur Anlegewerte) bzw. dem ersten Wert
in kern.PROJEKT_WAHL – hier wird nichts doppelt gepflegt. Freigaben und Kosten setzt nur der Mensch (A2186): *_freigabe, sicherung_ziel und eine höhere
planer_tagesgrenze_usd; senken darf auch der Lead.
"""

from __future__ import annotations

import json

from . import kern, rechte
from .projekt_assistent import GEPRUEFT, OFFEN, UEBERSPRUNGEN, AssistentFehler

FREIGABEN = ("grobplan_freigabe", "feinplan_freigabe", "abschluss_freigabe")   # A2032; thema_freigabe ist seit A3021 eine Regel (kern)
NUR_MENSCH = FREIGABEN + ("sicherung_ziel",)                                                     # A2186
SCHALTER = ("aus", "probe", "an")
RANG_KOSTEN_PROJEKT = ("lauf_fenster", "plaetze", "limit_halt", "planer_tagesgrenze_usd")
OFFEN_SPAETER = "offen, später"
HINWEIS_BENUTZER = ("Benutzer und Rechte (TH150) richtest du ein, sobald die Online-Seite steht: Workbench › Einstellungen ›"
                    " Benutzer (Rollen Leser, Bearbeiter, Projekt-Admin, System-Admin; anlegen und freischalten nur der Mensch)."
                    " Bis dahin bleibt der Schritt offen, später – der Assistent geht trotzdem weiter.")


def _einstellungen(con, pid):
    r = con.execute("SELECT einstellungen FROM projekt WHERE id = ?", (pid,)).fetchone()
    if not r:
        raise AssistentFehler(f"Projekt {pid} gibt es nicht")
    try:
        e = json.loads(r[0] or "{}")
    except ValueError:
        e = {}
    return e if isinstance(e, dict) else {}


def _projekt_name(con, pid):
    r = con.execute("SELECT name FROM projekt WHERE id = ?", (pid,)).fetchone()
    return r[0] if r else f"P{pid}"


def vorgaben_neu():
    """Was ein neues Projekt ohne Eintrag bekommt: die Anlegewerte (kern.neue_projekt_einstellungen), sonst der erste Wert in
    kern.PROJEKT_WAHL."""
    aus = {k: kern.PROJEKT_WAHL[k][0] for k in FREIGABEN}
    aus.update(json.loads(kern.neue_projekt_einstellungen()))
    return aus


def _nur_mensch(von, was):
    if not rechte.ist_mensch(von):
        raise kern.AmwFehler(f"{was}: setzt nur der Mensch (Workbench › Einstellungen oder --von Entwickler) – A2186")


# --- Schritt 6: Regeln, Freigaben, Schalter --------------------------------------------------------------------------------

def regeln_stand(con, pid):
    """{"regelwerk": {"uebernommen", "fehlen"}, "freigaben": {schluessel: wert}, "probe": {…} | None, "befehle"}.
    A2430 (B2985): kein Schalter-Schritt mehr – der Schalter sperrt seit A2419 nichts; die letzte Probe bleibt als Information."""
    from . import regelwerk, schalter
    _einstellungen(con, pid)
    uebernommen = con.execute("SELECT count(*) FROM regel WHERE projekt_id = ? AND vorlage IS NOT NULL", (pid,)).fetchone()[0]
    fehlen = regelwerk.alle_fehlenden(con, pid)
    return {
        "regelwerk": {"uebernommen": uebernommen, "fehlen": fehlen},
        "freigaben": {k: kern.projekt_wahl(con, pid, k) for k in FREIGABEN},
        "probe": schalter.letzte_probe(con, pid),
        "befehle": [
            "amw regelwerk abgleich" if uebernommen else "amw regelwerk uebernehmen G1 …",
            *(f"amw projekt einstellen {k}=mensch|co+lead --von Entwickler" for k in FREIGABEN),
        ],
    }


def regelwerk_uebernehmen(con, pid, von, auswahl=None, sprache="de"):
    """Grund-Regelwerk (A1521): hat das Projekt noch keine Arbeitsregeln, alles auf einmal (regelwerk.uebernehmen) – sonst
    einzeln nachziehen, was fehlt (regelwerk.nachziehen). Nur Lead und Mensch. Rückgabe: Liste der übernommenen Nummern."""
    from . import regelwerk
    if not kern.ist_lead(con, pid, von):
        raise kern.AmwFehler("Grundregeln übernehmen dürfen nur Lead und Mensch")
    if not con.execute("SELECT 1 FROM regel WHERE projekt_id = ? AND ebene = 'arbeit'", (pid,)).fetchone():
        nummern = regelwerk.vorgabe(sprache=sprache) if auswahl is None else list(auswahl)
        regelwerk.uebernehmen(con, pid, von, auswahl=nummern, sprache=sprache)
        return nummern
    fehlen = regelwerk.alle_fehlenden(con, pid, sprache)
    nummern = fehlen if auswahl is None else [n for n in auswahl if n in fehlen]
    for n in nummern:
        regelwerk.nachziehen(con, pid, von, n, sprache=sprache)
    return nummern


def freigaben_setzen(con, pid, von, **werte):
    """Freigaben je Projekt (A2032) und sicherung_ziel – nur der Mensch (A2186). Werte wie in kern.projekt_einstellen."""
    fremd = [k for k in werte if k not in NUR_MENSCH]
    if fremd:
        raise kern.AmwFehler(f"keine Freigabe: {', '.join(fremd)} – {' | '.join(NUR_MENSCH)}")
    _nur_mensch(von, ", ".join(werte) or "Freigaben")
    if werte:
        kern.projekt_einstellen(con, pid, von, **werte)
    return {k: kern.projekt_wahl(con, pid, k) for k in FREIGABEN}


def schalter_stellen(con, pid, von, stufe):
    """Projekt-Schalter (A1926): probe (Lead oder Mensch) über schalter.probe, an | aus (nur der Mensch, an erst nach
    bestandener Probe) über schalter.umschalten. Rückgabe: neue Stufe."""
    from . import schalter
    if stufe not in SCHALTER:
        raise kern.AmwFehler(f"Schalter: {' | '.join(SCHALTER)}")
    if stufe == "probe":
        return schalter.probe(con, pid, von)["stufe"]
    return schalter.umschalten(con, pid, von, stufe)[1]


def regeln_pruefen(con, pid):
    """Fehler für Schritt 6 (leer = geprüft): Grund-Regelwerk übernommen (oder bewusst eigene Arbeitsregeln)."""
    fehler = []
    if not con.execute("SELECT 1 FROM regel WHERE projekt_id = ? AND ebene = 'arbeit'", (pid,)).fetchone():
        fehler.append("noch keine Arbeitsregeln – Grund-Regelwerk übernehmen (amw regelwerk) oder eigene Regeln anlegen")
    return fehler


# --- Schritt 7: Rang, Zeitfenster, Ressourcen, Wochenlimit-Anteil, Tagesgrenze --------------------------------------------

def rang_kosten_stand(con, pid):
    """{"rang": Stelle (1…) | None, "rang_liste", "vorrang", "lauf_fenster", "plaetze", "limit_halt", "planer_tagesgrenze_usd",
    "tagesgrenze_vorgabe"} – lauf_fenster/limit_halt None = nicht gesetzt (Vorgabe gilt), Tagesgrenze None = keine Grenze."""
    from . import betrieb, einstellungen, planer
    e = _einstellungen(con, pid)
    rang = betrieb.projekt_rang_stellen(con)
    return {
        "rang": rang[pid] + 1 if pid in rang else None,
        "rang_liste": list(einstellungen.wert("projekt_rang") or []),
        "vorrang": betrieb.vorrang_stufe(con, pid),
        "lauf_fenster": e.get("lauf_fenster") or None,
        "plaetze": int(e.get("plaetze") or 0),
        "limit_halt": e.get("limit_halt"),
        "limit_halt_pc": einstellungen.wert("limit_halt"),
        "planer_tagesgrenze_usd": planer.tagesgrenze(con, pid),
        "tagesgrenze_vorgabe": planer.TAGESGRENZE_USD,
    }


def _grenze_neu(v):
    """Wie kern.projekt_einstellen den Wert liest: None = Vorgabe, 0 = keine Grenze (→ unendlich)."""
    from . import planer
    s = str(v if v is not None else "").strip().replace(",", ".")
    try:
        x = float(s) if s else planer.TAGESGRENZE_USD
    except ValueError:
        return None                                   # kern meldet den Fehler
    return float("inf") if x <= 0 else x


def rang_kosten_setzen(con, pid, von, rang=None, vorrang=None, **werte):
    """Schritt 7 setzen – über die vorhandenen Wege:
    rang (Stelle 1…, PC-Einstellung projekt_rang) und vorrang (hoch | normal | niedrig, PC) nur der Mensch;
    lauf_fenster und limit_halt Lead oder Mensch (kern.projekt_einstellen); plaetze nur der Mensch (kern);
    planer_tagesgrenze_usd senken Lead oder Mensch, erhöhen nur der Mensch (A2186)."""
    from . import einstellungen, planer
    fremd = [k for k in werte if k not in RANG_KOSTEN_PROJEKT]
    if fremd:
        raise kern.AmwFehler(f"nicht in Schritt 7: {', '.join(fremd)}")
    if not kern.ist_lead(con, pid, von):
        raise kern.AmwFehler("Rang und Kosten stellen nur Lead und Mensch")
    if "planer_tagesgrenze_usd" in werte:
        alt = planer.tagesgrenze(con, pid)
        alt = float("inf") if alt is None else alt
        neu = _grenze_neu(werte["planer_tagesgrenze_usd"])
        if neu is not None and neu > alt:
            _nur_mensch(von, "planer_tagesgrenze_usd erhöhen")
    pc = {}
    if rang is not None or vorrang is not None:
        _nur_mensch(von, "Rang und Vorrang der Projekte")
        name = _projekt_name(con, pid)
        if rang is not None:
            try:
                stelle = int(rang)
            except (TypeError, ValueError):
                raise kern.AmwFehler("rang: Stelle 1, 2, 3 …") from None
            if stelle < 1:
                raise kern.AmwFehler("rang: Stelle 1, 2, 3 …")
            liste = [n for n in einstellungen.wert("projekt_rang") or [] if n.lower() != name.lower()]
            liste.insert(min(stelle - 1, len(liste)), name)
            pc["projekt_rang"] = liste
        if vorrang is not None:
            v = dict(einstellungen.wert("vorrang") or {})
            v[name] = str(vorrang).strip().lower()
            pc["vorrang"] = v
    if werte:
        kern.projekt_einstellen(con, pid, von, **werte)   # prüft Werte und die Rechte für plaetze/limit_halt/lauf_fenster
    if pc:
        try:
            einstellungen.speichern(pc)
        except ValueError as f:
            raise kern.AmwFehler(str(f)) from None
    return rang_kosten_stand(con, pid)


# --- Schritt 9: Benutzer und Rechte (TH150) – nur Zustand und Hinweis ----------------------------------------------------

def benutzer_rechte_stand(con, pid, online=None):
    """{"zustand": "da" | OFFEN_SPAETER, "benutzer": Anzahl mit Zugang zum Projekt, "hinweis"}. online: ob die Online-Seite
    eingerichtet ist (None = an den Benutzern mit Zugang zum Projekt erkennen)."""
    try:
        n = con.execute("SELECT count(*) FROM benutzer_projekt WHERE projekt_id = ?", (pid,)).fetchone()[0]
    except Exception:                                  # ältere Datenbank ohne Benutzer-Tabellen
        n = 0
    da = bool(n) if online is None else bool(online) and bool(n)
    return {"zustand": "da" if da else OFFEN_SPAETER, "benutzer": n, "hinweis": HINWEIS_BENUTZER}


# --- Anbindung an den Assistenten -------------------------------------------------------------------------------------------

def uebernehmen(assistent, con, pid, online=None):
    """Stand der Schritte 6, 7 und 9 in den Assistenten (Eingaben ohne Geheimnisse) und Status setzen:
    6 geprüft, wenn Arbeitsregeln da sind; 7 geprüft (Vorgaben gelten, wenn nichts gesetzt ist); 9 geprüft, wenn online
    Benutzer da sind – sonst übersprungen mit Zustand „offen, später“ (Weiter bleibt möglich)."""
    r = regeln_stand(con, pid)
    probe = r["probe"] or {}
    assistent.eingabe_setzen("regeln", {"regelwerk_uebernommen": r["regelwerk"]["uebernommen"],
                                        "regelwerk_fehlen": r["regelwerk"]["fehlen"], "freigaben": r["freigaben"],
                                        "probe_bestanden": probe.get("bestanden")})
    assistent.pruefen("regeln", gueltig=not regeln_pruefen(con, pid))
    rk = rang_kosten_stand(con, pid)
    if rk["planer_tagesgrenze_usd"] is None:
        rk = {**rk, "planer_tagesgrenze_usd": 0}         # 0 = keine Grenze (JSON kennt kein unendlich)
    assistent.eingabe_setzen("rang_kosten", rk)
    assistent.pruefen("rang_kosten")
    b = benutzer_rechte_stand(con, pid, online)
    assistent.eingabe_setzen("benutzer_rechte", {"zustand": b["zustand"], "benutzer": b["benutzer"]})
    if b["zustand"] == "da":
        assistent.pruefen("benutzer_rechte")
    else:
        assistent.ueberspringen("benutzer_rechte")
    return {n: assistent.status[n] for n in ("regeln", "rang_kosten", "benutzer_rechte")}


__all__ = ["FREIGABEN", "NUR_MENSCH", "OFFEN_SPAETER", "HINWEIS_BENUTZER", "vorgaben_neu", "regeln_stand",
           "regelwerk_uebernehmen", "freigaben_setzen", "schalter_stellen", "regeln_pruefen", "rang_kosten_stand",
           "rang_kosten_setzen", "benutzer_rechte_stand", "uebernehmen", "GEPRUEFT", "OFFEN", "UEBERSPRUNGEN"]
