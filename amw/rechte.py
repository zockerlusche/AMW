"""Rechte-Kern der AMW (A2300, D2290 Gruppe 3): wer der Mensch ist, wer Lead und wer Co-Entwickler, und welche Projekt-Einstellungen
nur der Mensch bzw. Lead oder Mensch umstellen. Jede Rechte-Entscheidung läuft hierüber – kern.py und die Fach-Module rufen diese
Funktionen auf, statt selbst mit ENTWICKLER zu vergleichen (tests/test_sperrliste.py, Gegenrichtung). Gesperrt (abnahme.GESPERRT).
Wie in kern.py: die Prüfungen schützen vor Versehen, nicht vor Absicht – Agenten laufen unter dem Benutzer des Entwicklers."""
import json
import re

from . import db

ENTWICKLER = "Entwickler"       # der Mensch: Absender für Eingaben über die Workbench
AMW = "AMW"                     # die AMW selbst als Absender

# Projekt-Einstellungen, die nur der Mensch umstellt (Workbench › Einstellungen oder --von Entwickler)
NUR_MENSCH_WAHL = ("merge_blick", "merge_aussen_pruefung", "buendel_ausliefern")
# A1951 (Marcel W2460, B2914: „Wir sind Dev und TL“): Lead oder Mensch – nie ein anderer Agent; ändert der Lead, steht es im Protokoll
LEAD_ODER_MENSCH_WAHL = ("thema_freigabe", "sicherung_ziel", "grobplan_freigabe", "feinplan_freigabe", "abschluss_freigabe")
LEAD_GRUND = "W2460/B2914"
# A2186 (D2099, G12): Kosten-Grenzen – senken darf der Lead, lockern nur der Mensch (nur_mensch_lockern)
NUR_MENSCH_LOCKERN = ("planer_tagesgrenze_usd",)


def ist_mensch(von):
    """Handelt der Mensch selbst (Workbench, --von Entwickler)?"""
    return von == ENTWICKLER


def ist_mensch_name(kennung):
    """Ist der Name der des Menschen (groß/klein egal) – z. B. als Kennung eines Agenten reserviert?"""
    return (kennung or "").lower() == ENTWICKLER.lower()


def amw_oder_mensch(von):
    """Absender ohne eigene Agenten-Zeile, die keine Antwort-Pflicht haben: die AMW selbst oder der Mensch."""
    return von in (AMW, ENTWICKLER)


def ohne_agent(von):
    """Wie amw_oder_mensch, dazu der frühere Entwickler-Kanal (db.produkt_entwickler, heute immer None)."""
    return von in (ENTWICKLER, AMW, db.produkt_entwickler())


def ist_lead(con, pid, kennung):
    """Der Mensch gilt immer als Lead; sonst ein nicht entfernter Agent mit der Rolle „lead“."""
    if ist_mensch(kennung):
        return True
    r = con.execute("SELECT rolle FROM agent WHERE projekt_id = ? AND kennung = ? AND entfernt_utc IS NULL", (pid, kennung)).fetchone()
    return bool(r) and r["rolle"] == "lead"


def mensch_oder_lead(con, pid, von):
    """Darf der Mensch oder der Lead (die häufigste Rechte-Prüfung)."""
    return ist_mensch(von) or ist_lead(con, pid, von)


def co_entwickler(con, pid):
    """A1887 (B2904): Kennung des Co-Entwicklers (Projekt-Einstellung co_entwickler) oder None – ein Agent, der mit dem
    Menschen Konzepte erarbeitet: Wortlaut, Beschlüsse, Fragen direkt an den Menschen, Dokumente, Lesen; er plant nicht,
    prüft nicht und gibt kein Merge-OK. Über den Dateiaustausch des Projekts handelt er unter seinem Namen."""
    r = con.execute("SELECT einstellungen FROM projekt WHERE id = ?", (pid,)).fetchone()
    try:
        k = str(json.loads((r[0] if r else None) or "{}").get("co_entwickler") or "").strip()
    except ValueError:
        return None
    return k or None


def ist_co(con, pid, kennung):
    return bool(kennung) and kennung == co_entwickler(con, pid)


STEUERT = "der Mensch oder der Co-Entwickler"   # A2380: so heißt es in Meldungen, wo früher „nur der Mensch“ stand


def steuert(con, pid, von):
    """A2380 (Marcel W2555, B2959: „Ein Co-Dev ist ein Dev.“): Steuerrechte des Menschen – der Mensch oder der Co-Entwickler.
    Gilt für vorziehen (auch über Projekte), Reihenfolge, Zuteilung, Pakete anlegen/ändern, Halt setzen/lösen, herausnehmen,
    dazwischenschieben. Nicht dafür: G12 (Veröffentlichen ohne Prüfkette, Kosten, Löschen, Schema), Agenten starten (B2897),
    eigene Themen-Texte freigeben, Nur-Mensch-Einstellungen (nur_mensch_wahl) – die prüfen weiter ist_mensch."""
    return ist_mensch(von) or ist_co(con, pid, von)


def lenkt(con, pid, von):
    """A2380: steuert oder Lead – die Steuer-Prüfung, die früher „nur Lead und Entwickler“ hieß."""
    return steuert(con, pid, von) or ist_lead(con, pid, von)


def nur_mensch_wahl(von, schluessel, neu, alt):
    """Fehlertext, wenn jemand anderes als der Mensch eine Nur-Mensch-Einstellung ändern will (sonst None)."""
    if schluessel in NUR_MENSCH_WAHL and not ist_mensch(von) and neu != alt:
        return f"{schluessel}: stellt nur der Mensch (Workbench › Einstellungen oder --von Entwickler)"
    return None


def _grenze(v, vorgabe):
    """Eine Kosten-Grenze, wie sie gilt: leer = Vorgabe, 0 = keine Grenze (unendlich)."""
    v = vorgabe if v is None or str(v).strip() == "" else float(v)
    return float("inf") if v == 0 else v


def nur_mensch_lockern(von, schluessel, neu, alt, vorgabe):
    """A2186 (D2099, G12): ein Kostenrahmen – senken darf der Lead, lockern (höher; 0 = keine Grenze; leer, wenn die Vorgabe darüber
    liegt) nur der Mensch. Fehlertext oder None."""
    if schluessel in NUR_MENSCH_LOCKERN and not ist_mensch(von) and _grenze(neu, vorgabe) > _grenze(alt, vorgabe):
        return (f"{schluessel}: lockern (höher, 0 = keine Grenze oder leer über der Vorgabe) stellt nur der Mensch"
                " (Workbench › Einstellungen oder --von Entwickler) – senken darf der Lead")
    return None


# A2673 (Marcel 08.12. 05:40, TH157): „Darf ich nicht“ ist eine Warnung – ein Auftrag, der einen dieser Befehle nennt, geht nur an
# jemanden, der ihn ausführen darf (kern.posten). Nur erkennbare Befehle mit Nummer bzw. Kennung (<nr> zählt als Nummer), kein Raten in
# freiem Text. Wer darf: wie in den Befehlen selbst (arbeitspaket.zustand_setzen, cli.cmd_paket/cmd_agent/cmd_freigabe, betrieb).
_NR = r"\s+(?:A?\d+|<\w+>)"
AUFTRAG_BEFEHLE = (
    ("paket zustand", re.compile(r"\bpaket\s+zustand" + _NR, re.I), "lead"),
    ("paket starten", re.compile(r"\bpaket\s+starten" + _NR, re.I), "lead"),
    ("paket annehmen", re.compile(r"\bpaket\s+annehmen" + _NR, re.I), "lead"),
    ("paket buendeln", re.compile(r"\bpaket\s+buendeln(?:" + _NR + r"|\s+--alle)", re.I), "lead"),
    ("paket ausliefern-buendel", re.compile(r"\bpaket\s+ausliefern-buendel\b", re.I), "mensch"),
    ("freigabe merge", re.compile(r"\bfreigabe\s+merge\s+A?(\d+)", re.I), "merge"),
    ("freigabe fix", re.compile(r"\bfreigabe\s+fix" + _NR, re.I), "fix"),
    ("agent starten", re.compile(r"\bagent\s+starten\s+[\w-]+", re.I), "mensch"),
    ("agent beenden", re.compile(r"\bagent\s+beenden\s+([\w-]+)", re.I), "beenden"),
    ("agent alle-beenden", re.compile(r"\bagent\s+alle-beenden\b", re.I), "mensch"),
    ("agent entfernen", re.compile(r"\bagent\s+entfernen\s+[\w-]+", re.I), "mensch"),
)
WER = {"lead": "Lead, Mensch", "mensch": "Mensch", "merge": "Lead, Mensch, Prüfer der grünen Prüfung", "fix": "Mensch, Lead",
       "beenden": "Mensch"}


def _darf(con, pid, kennung, recht, m):
    if recht == "lead":
        return ist_lead(con, pid, kennung)
    if recht == "fix":
        return ist_lead(con, pid, kennung) or ist_co(con, pid, kennung)
    if recht == "merge":                             # betrieb._pruefer_recht: Prüfer der jüngsten Prüfung, wenn sie grün ist
        p = con.execute("SELECT pruefer, ergebnis FROM pruefung WHERE projekt_id = ? AND aufgabe_id = ? ORDER BY id DESC LIMIT 1",
                        (pid, int(m.group(1)))).fetchone()
        return ist_lead(con, pid, kennung) or bool(p) and p["pruefer"] == kennung and p["ergebnis"] == "gruen"
    if recht == "beenden":                           # die eigene Sitzung beendet jeder selbst, andere nur der Mensch
        return m.group(1).casefold() == kennung.casefold()
    return False                                     # mensch


def auftrag_verboten(con, pid, kennung, text):
    """A2673: [(Befehl, wer darf, nur der Mensch?)] für die erkennbaren Befehle im Text, die kennung nicht ausführen darf; der Mensch darf
    alles. Leer = in Ordnung."""
    if ist_mensch(kennung):
        return []
    aus = []
    for name, muster, recht in AUFTRAG_BEFEHLE:
        m = muster.search(text or "")
        if m and not _darf(con, pid, kennung, recht, m):
            aus.append((name, WER[recht], WER[recht] == "Mensch"))
    return aus


def lead_statt_mensch(von, schluessel, neu, alt):
    """Stellt der Lead (nicht der Mensch) eine Lead-oder-Mensch-Einstellung um? Dann gehört es ins Protokoll."""
    return schluessel in LEAD_ODER_MENSCH_WAHL and not ist_mensch(von) and neu != alt
