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


# --- A2301 (D2290 Gruppe 3): Sperren der Befehle (cli.py) – dort bleibt jede Prüfung eine Zeile mit „rechte.“, damit riskant.py
# (Regel schutz, rechte_entfernt) es merkt, wenn ein Paket eine streicht.
PC_NUR_MENSCH = ("projekt_rang", "limit_projekte")       # A1925 (E1), A2288: Einstellungen dieses PCs – nur der Mensch im eigenen Terminal
PC_LEAD_ODER_MENSCH = ("plaetze_pc", "limit_halt")        # A1925 (E2, E4): Lead oder Mensch, gesperrt wie RECHTE_EINSTELLUNGEN
# A1892 (P294): Projekt-Einstellungen, die Rechte vergeben (Freigeben in der Merge-Liste, Weckrufe, Halt) – gleiche Sperre wie
# „agent lead“; merge_blick/merge_aussen_pruefung setzt zusätzlich nur der Mensch (NUR_MENSCH_WAHL); thema_freigabe und
# sicherung_ziel Lead oder Mensch (A1951, LEAD_ODER_MENSCH_WAHL)
RECHTE_EINSTELLUNGEN = ("paket_pruefer", "leerlauf_lead", "limit_halt", "merge_blick", "merge_aussen_pruefung",
                        "co_entwickler",                  # A1908 (P352): der Co-Entwickler legt Themen an
                        "verteilen", "verteilen_fach",    # A1927 (#29773, P374): ob und wem die AMW Arbeit zuteilt
                        "veroeffentlichen",               # A1928 (#29781): wann die AMW nach außen veröffentlicht
                        "sperrmuster",                    # A1919: was p-Pakete im Projekt nie ändern dürfen
                        "packen_befehl",                  # A2096: was „Stand packen“ im Projekt heißt (nur ein Auftragstext)
                        "regression_befehl", "abnahme_frist_min",   # A1920: was Prüfung C je Projekt ausführt
                        "sprachpruefung",                 # A1962: Sprach-Server in Prüfung C (auto | pyright | aus)
                        "gesamtlauf_prozesse",            # A1966: Prozesse des parallelen Gesamtlaufs
                        "kurztest_min",                   # A2443: Zeitbudget je Kurztest
                        "nacht_volltest", "sofort_zurueck", "zurueck_frist_min",   # A2463: Fehlerweg je Projekt
                        "gesamtlauf_frist_min",           # A2051/A2386: Frist eines Gesamtlaufs nur als bewusste Wahl (0 = keine)
                        "planer_tagesgrenze_usd",         # A1970: Kosten der Planer je Projekt und Tag
                        "arbeiter_umgebung",              # A1922: Variablen und Pfade der Arbeiter
                        "sicherung_ziel",                 # A1929/A1951: wohin die tägliche Sicherung schiebt (Lead oder Mensch)
                        "thema_freigabe",                 # A1937/A1951: wer Themen freigibt (Lead oder Mensch)
                        "grobplan_freigabe", "feinplan_freigabe", "abschluss_freigabe",   # A2032: wer Meilensteine freigibt
                        "release_modus", "changelog_format",   # A1923: wie Bündel ihre Version und ihren CHANGELOG schreiben
                        "release_sicherung")              # A1933: Sicherung vor der Auslieferung eines Projekts


def aus_agenten_sitzung(kanal):
    """Läuft ein Befehl nicht im eigenen Terminal des Menschen? kanal: cli.KANAL (cli | bruecke | mcp | seite …). Dateiaustausch,
    MCP, Seite – oder aus einer Claude-Sitzung (AMW_AGENT, Postfach, CLAUDECODE – jede Sitzung, P256)."""
    import os
    return (kanal != "cli" or bool(os.environ.get("AMW_AGENT") or os.environ.get("CLAUDE_CODE_MESSAGING_SOCKET")
                                   or os.environ.get("CLAUDECODE")))


def mensch_im_terminal(von, kanal):
    """Der Mensch selbst, im eigenen Terminal (--von Entwickler, nicht aus einer Agenten-Sitzung) – die Bedingung für Nur-Mensch-Befehle."""
    return ist_mensch(von) and not aus_agenten_sitzung(kanal)


def mensch_aus_sitzung(von, kanal):
    """„--von Entwickler“ aus einer Agenten-Sitzung – gilt nie als der Mensch (B2913)."""
    return ist_mensch(von) and aus_agenten_sitzung(kanal)


def _fehler(text):
    from . import kern                                   # erst beim Aufruf: kern importiert rechte
    return kern.AmwFehler(text)


def kein_mensch_aus_sitzung(von, kanal, was):
    """--von Entwickler gilt nur im eigenen Terminal des Menschen (oder in der Workbench am PC), nie aus einer Agenten-Sitzung –
    sonst gäbe eine Sitzung als Mensch allein frei (B2913). Wirft kern.AmwFehler."""
    if mensch_aus_sitzung(von, kanal):
        raise _fehler(f"{was}: als Entwickler nur im eigenen Terminal des Menschen oder in der Workbench am PC –"
                      " nicht aus einer Agenten-Sitzung")


def nur_mensch_oder_lead(con, pid, von, kanal, was):
    """A1887 (P293): Wer die Führung vergibt, ist der Lead – oder der Mensch, aber „--von Entwickler“ gilt dafür nur im
    eigenen Terminal des Menschen. Sonst könnte sich jeder Agent mit --von Entwickler selbst zum Lead machen. Wirft kern.AmwFehler."""
    kein_mensch_aus_sitzung(von, kanal, was)
    if not ist_lead(con, pid, von):
        raise _fehler(f"{was}: nur der Lead oder der Mensch")


def nur_mensch_im_terminal(von, kanal, text):
    """Nur der Mensch im eigenen Terminal; sonst kern.AmwFehler(text)."""
    if not mensch_im_terminal(von, kanal):
        raise _fehler(text)


def mcp_schluessel_erlaubt(von, kanal):
    """Den MCP-Schlüssel erzeugt nur der Mensch im Terminal – nie aus einer Agenten-/Claude-Sitzung (AMW_AGENT, Postfach). CLAUDECODE
    zählt hier bewusst nicht (wie vor A2301): der Schlüssel entsteht auch aus der Workbench am PC."""
    import os
    return kanal == "cli" and ist_mensch(von) and not (os.environ.get("AMW_AGENT") or os.environ.get("CLAUDE_CODE_MESSAGING_SOCKET"))


# --- A2301 (D2290 Gruppe 3): Sperren der Oberflächen-Aktionen (aktionen.py). kanal „seite“ = Workbench am PC (Token), „netz“ = Online-
# Seite über den Briefkasten (abgleich.py). Erster Treffer gilt; ein Muster mit „*“ am Ende gilt für alle Wege, die so anfangen.
# Wer ist es online? benutzer.darf (Rolle, Zuweisung) – hier aufgerufen, damit aktionen.py nur eine Zeile mit „rechte.“ hat.
AM_PC = ("seite",)
PC_ODER_ONLINE = ("seite", "netz")
NUR_ONLINE = ("netz",)
NICHT_ONLINE = "nicht netz"                            # alles außer der Online-Seite (wie bisher: kanal == "netz" → nein)
FREIGABE_ONLINE = "pc, online nur Freigaben"           # A2224: am PC alles, online nur die Wege aus benutzer.FREIGABE_WEGE
_STEUERUNG = "Sitzungen und den Dienst steuerst du nur am PC"
_START_STOP = "Agenten starten und beenden geht nur am PC"
AKTION_KANAL = (
    ("/api/agent/startvorschlag_nein", AM_PC, "Startvorschläge beantwortest du am PC"),
    ("/api/agent/start", AM_PC, _START_STOP),
    ("/api/agent/stop", AM_PC, _START_STOP),
    ("/api/agent/ende", AM_PC, _STEUERUNG),
    ("/api/agent/start-fehlende", AM_PC, _STEUERUNG),
    ("/api/dienst/neustart", AM_PC, _STEUERUNG),
    ("/api/hochladen", AM_PC, "Hochladen läuft online über die Seite"),
    ("/api/aufgabe/abnehmen", AM_PC, "Abnehmen geht am PC (Workbench), im Fenster des Pakets"),
    ("/api/dokument/loeschen", AM_PC, "Endgültig löschen geht nur am PC"),
    ("/api/benutzer/eingerichtet", NUR_ONLINE, "Diese Meldung kommt nur von der Online-Seite"),
    ("/api/benutzer/freischalten", AM_PC, "Den Freischalt-Code erzeugst du am PC"),
    ("/api/benutzer/*", PC_ODER_ONLINE, "Benutzer verwaltest du am PC oder auf der Online-Seite"),
    ("/api/projekt/neu", AM_PC, "Ein neues Projekt legst du am PC an"),
    ("/api/mcp/schluessel", NICHT_ONLINE, "Den MCP-Schlüssel erzeugst du am PC"),
    ("/api/bogen/abnehmen", PC_ODER_ONLINE, "Einen Meilenstein nimmst du in der Workbench oder auf der Online-Seite ab, unter Projektweg › Abschluss"),
    ("/api/meilenstein/*", FREIGABE_ONLINE, "Das geht nur am PC (Workbench) – online gibst du Meilensteine und Pläne frei"),
    ("/api/projektweg/*", FREIGABE_ONLINE, "Das geht nur am PC (Workbench) – online gibst du den Grobplan frei, beantwortest Fragen und lässt überarbeiten"),
    ("/api/thema/*", AM_PC, "Themen freigeben und bearbeiten geht nur am PC (Workbench), online liest du mit"),
    ("/api/paket/*", AM_PC, "Arbeitspakete steuerst du nur am PC (Workbench), nicht online"),
    ("/api/push/probe", AM_PC, "Die Probe geht nur am PC"),
    ("/api/pause", PC_ODER_ONLINE, "Die Pause gibt es nur in der Workbench am PC oder auf der Online-Seite"),
    ("/api/halt", PC_ODER_ONLINE, "Halt und Weiter gibt es nur in der Workbench am PC oder auf der Online-Seite"),
    ("/api/weiter", PC_ODER_ONLINE, "Halt und Weiter gibt es nur in der Workbench am PC oder auf der Online-Seite"),
    ("/api/einstellungen/pc", AM_PC, "Diese Einstellung lässt sich nur am PC ändern"),
    ("/api/einstellungen/turso", AM_PC, "Diese Einstellung lässt sich nur am PC ändern"),
    ("/api/einstellungen/push", AM_PC, "Diese Einstellung lässt sich nur am PC ändern"),
    ("/api/einstellungen/profil", AM_PC, "Diese Einstellung lässt sich nur am PC ändern"),   # Ordner/Startsatz landen in einem Befehl
    ("/api/einstellungen/sso", AM_PC, "Die Firmen-Anmeldung stellst du am PC ein"),
)


def _kanal_eintrag(weg):
    for muster, kanaele, text in AKTION_KANAL:
        if weg == muster or (muster.endswith("*") and weg.startswith(muster[:-1])):
            return kanaele, text
    return None, None


def kanal_fehler(weg, kanal):
    """Darf diese Aktion von diesem Kanal kommen? Fehlertext oder None (Weg ohne Eintrag: von jedem Kanal)."""
    kanaele, text = _kanal_eintrag(weg)
    if kanaele is None:
        return None
    if kanaele == NICHT_ONLINE:
        return text if kanal == "netz" else None
    if kanaele == FREIGABE_ONLINE:
        from . import benutzer
        return None if kanal == "seite" or (kanal == "netz" and weg in benutzer.FREIGABE_WEGE) else text
    return None if kanal in kanaele else text


def aktion_fehler(con, pid, weg, daten, kanal, name):
    """Die Sperre jeder Oberflächen-Aktion vor dem Ausführen (aktionen.ausfuehren): online (kanal netz) erst Rolle und Zuweisung
    des angemeldeten Benutzers (benutzer.darf – immer, auch ohne Namen: dann nur Altbetrieb), dann der Kanal. Fehlertext oder None."""
    if kanal == "netz":
        from . import benutzer
        ok, grund = benutzer.darf(con, name, pid, benutzer.klasse(weg, daten))
        if not ok:
            return f"Nicht erlaubt: {grund}"
    return kanal_fehler(weg, kanal)


def schirm_frei_online(con, wer):
    """Bildschirm freigeben darf online nur ein System-Admin: der Zugang der Seite oder ein nicht gesperrter Benutzer mit dieser Rolle.
    Rückgabe (darf, benutzer-Zeile oder None)."""
    from . import benutzer
    b = benutzer.finden(con, wer) if wer and wer != benutzer.ZUGANG else None
    return (wer == benutzer.ZUGANG or bool(b and b["rolle"] == "system_admin" and not b["gesperrt"])), b


def benutzer_verwalten_fehler(con, wer, name, rolle, projekte, gesperrt, neu):
    """Online handelt der angemeldete Benutzer: benutzer.darf_verwalten prüft noch einmal, was die Seite schon geprüft hat.
    Fehlertext oder None."""
    from . import benutzer
    ok, grund = benutzer.darf_verwalten(con, wer, name, rolle, projekte, gesperrt, neu=neu)
    return None if ok else f"Nicht erlaubt: {grund}"


def code_online_fehler(con, wer, name):
    """Hat der Online-Benutzer `wer` den Freischalt-Code für `name` erzeugen dürfen? Fehlergrund oder None."""
    from . import benutzer
    b = benutzer.finden(con, name)
    ok, grund = benutzer.darf_verwalten(con, wer, name, freischalten=True) if b else (False, f"Benutzer {name} gibt es nicht")
    if ok and b and b["gesperrt"]:
        ok, grund = False, f"{name} ist gesperrt"
    return None if ok else grund
