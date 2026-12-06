"""Einstellungen dieses PCs (→ doc/installation.md): Datenbank-Pfad, Port, Takte des Wächters, Brücke.

Datei: %LOCALAPPDATA%\\amw\\einstellungen.json (je Windows-Benutzer, nie im Repo; der Turso-Zugang liegt getrennt in
turso.json). Fehlt ein Wert, gilt die Vorgabe unten. Die Umgebungsvariable AMW_DB geht dem Datenbank-Pfad vor (Tests).
Projekt- und Agenten-Einstellungen liegen in der Datenbank (projekt.einstellungen, Tabelle agent), die der Online-Seite
im Online-Speicher (zustand „web_einstellungen“). Änderungen hier wirken beim nächsten Start des Wächters.
Kein Import von db – db fragt hier nach dem Pfad.
"""
import json
import os
import re
import socket

WURZEL = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# Schlüssel → (Vorgabe, Prüfung). Die Prüfung gibt den bereinigten Wert zurück oder wirft ValueError.
def _ganz(lo, hi):
    def pruefe(v):
        v = int(v)
        if not lo <= v <= hi:
            raise ValueError(f"muss zwischen {lo} und {hi} liegen")
        return v
    return pruefe


def _dezimal(lo, hi):
    def pruefe(v):
        v = round(float(v), 1)
        if not lo <= v <= hi:
            raise ValueError(f"muss zwischen {lo} und {hi} liegen")
        return v
    return pruefe


def _pfad(v):
    v = str(v).strip()
    if not v.lower().endswith(".db") or not os.path.isabs(v):
        raise ValueError("vollständiger Pfad zu einer .db-Datei")
    if not os.path.isdir(os.path.dirname(v)):
        raise ValueError(f"Ordner gibt es nicht: {os.path.dirname(v)}")
    return v


def _ordner_oder_leer(v):
    v = str(v or "").strip()
    if not v:
        return ""
    if not os.path.isabs(v):
        raise ValueError("vollständiger Pfad zu einem Ordner, z. B. E:\\Archiv\\amw")
    if not os.path.isdir(v):
        raise ValueError(f"Ordner gibt es nicht: {v}")
    return v


def _wahr(v):
    if isinstance(v, bool):
        return v
    if str(v).lower() in ("1", "true", "ja", "an", "on"):
        return True
    if str(v).lower() in ("0", "false", "nein", "aus", "off", ""):
        return False
    raise ValueError("an oder aus")


def _befehl(v):
    v = str(v).strip()
    if len(v) > 500 or "\n" in v:
        raise ValueError("ein Befehl in einer Zeile (bis 500 Zeichen)")
    return v


def _prozess(v):
    v = str(v or "").strip().lower()
    if v and not re.fullmatch(r"[a-z0-9_.\- ]{1,60}\.exe", v):
        raise ValueError("Programmname wie fernwartung.exe (leer = aus)")
    return v


def _name(v):
    v = " ".join(str(v or "").split())
    if not 1 <= len(v) <= 40:
        raise ValueError("1 bis 40 Zeichen")
    return v


def _kennung_leer(v):
    """Kennung oder leer (= aus)."""
    v = str(v or "").strip()
    return _kennung(v) if v else ""


def _kennung(v):
    v = str(v).strip()
    if not v or len(v) > 20 or not all(c.isalnum() or c in "-_" for c in v):
        raise ValueError("Name eines Agenten (Buchstaben, Ziffern, - _)")
    return v


def _fenster(v):
    """Uhrzeit-Fenster „22-06“ oder „21:30-05:45“ (Ortszeit, darf über Mitternacht gehen); leer = kein Fenster."""
    v = str(v or "").strip().replace("–", "-").replace(" ", "")
    if not v:
        return ""
    m = re.fullmatch(r"(\d{1,2})(?::(\d{2}))?-(\d{1,2})(?::(\d{2}))?", v)
    if not m:
        raise ValueError("Fenster wie 22-06 oder 21:30-05:45 (leer = keins)")
    a, b = (int(m[1]), int(m[2] or 0)), (int(m[3]), int(m[4] or 0))
    if any(h > 24 or mi > 59 or (h == 24 and mi) for h, mi in (a, b)) or a == b:
        raise ValueError("Uhrzeiten 0–24, Anfang ≠ Ende")
    return f"{a[0]:02d}:{a[1]:02d}-{b[0]:02d}:{b[1]:02d}"


def _vorrang(v):
    """Vorrang der Projekte in der Warteschlange dieses PCs: {Projektname: hoch|normal|niedrig} (auch als JSON-Text).
    Gespeichert wird nur, was nicht „normal“ ist."""
    if isinstance(v, str):
        v = json.loads(v or "{}")
    if not isinstance(v, dict):
        raise ValueError("je Projekt hoch, normal oder niedrig")
    aus = {}
    for name, stufe in v.items():
        name, stufe = " ".join(str(name).split()), str(stufe or "normal").strip().lower()
        if stufe not in ("hoch", "normal", "niedrig") or not 1 <= len(name) <= 60:
            raise ValueError("je Projekt hoch, normal oder niedrig")
        if stufe != "normal":
            aus[name] = stufe
    return aus


def _projekt_rang(v):
    """A1925 (W2449): Rangfolge der Projekte für den Disponenten – Liste von Projektnamen (oder mit Komma getrennt)."""
    if isinstance(v, str):
        s = v.strip()
        v = json.loads(s) if s.startswith("[") else [x for x in s.split(",")]
    if not isinstance(v, list):
        raise ValueError("Projektnamen in der Reihenfolge, z. B. AMW, GlassWorld, LayerIT")
    aus = []
    for name in v:
        name = " ".join(str(name).split())
        if not name:
            continue
        if len(name) > 60:
            raise ValueError("Projektnamen bis 60 Zeichen")
        if name.lower() not in [x.lower() for x in aus]:
            aus.append(name)
    if len(aus) > 30:
        raise ValueError("höchstens 30 Projekte")
    return aus


def _heimnetz(v):
    """Heimnetz (A1643): privater IPv4-Bereich in CIDR, z. B. 192.168.178.0/24 – leer = aus. Nur 10/8, 172.16/12, 192.168/16."""
    import ipaddress
    v = str(v or "").strip()
    if not v:
        return ""
    try:
        netz = ipaddress.ip_network(v, strict=False)
    except ValueError:
        raise ValueError("Netzbereich wie 192.168.178.0/24 (leer = aus)") from None
    privat = [ipaddress.ip_network(x) for x in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")]
    if netz.version != 4 or not any(netz.subnet_of(p) for p in privat):
        raise ValueError("nur ein privates Netz: 10.x, 172.16–31.x oder 192.168.x")
    return str(netz)


def _ki_namen(v):
    """KIs, die immer laufen sollen (A1649): Liste oder „a, b“ → sortierte Namen in Kleinbuchstaben; leer = alle nur bei Bedarf."""
    import re
    teile = v if isinstance(v, (list, tuple)) else str(v or "").replace(";", ",").split(",")
    namen = sorted({str(x).strip().lower() for x in teile if str(x).strip()})
    for n in namen:
        if not re.fullmatch(r"[a-z0-9][a-z0-9_.-]{0,39}", n):
            raise ValueError(f"„{n}“ ist kein KI-Name")
    return namen


def _sprache(v):
    v = str(v).strip().lower()
    if v not in ("auto", "de", "en"):
        raise ValueError("auto, de oder en")
    return v


def _betriebsart(v):
    v = str(v or "").strip().lower()
    if v not in ("", "pc", "server", "cloud"):
        raise ValueError("pc, server oder cloud (leer = nicht gewählt)")
    return v


# A2155: die Ansichten des fertigen Stands (amw/stand.py, angemeldet in workbench.py; test_stand_planung prüft die Gleichheit)
STAND_ANSICHTEN = ("start", "leitstand", "leitstand_system", "planung", "projektweg", "projekte")   # A2528: Projektliste


def _stand_ansichten(v):
    if isinstance(v, str):
        s = v.strip()
        v = json.loads(s) if s.startswith("[") else s.split(",")
    if not isinstance(v, list):
        raise ValueError(", ".join(STAND_ANSICHTEN))
    aus = []
    for name in (str(x).strip().lower() for x in v):
        if name and name not in STAND_ANSICHTEN:
            raise ValueError(f"{name}: {', '.join(STAND_ANSICHTEN)}")
        if name and name not in aus:
            aus.append(name)
    return aus


FELDER = {
    "db_pfad": (os.path.join(WURZEL, "daten", "amw.db"), _pfad),
    "port": (8780, _ganz(1024, 65535)),
    # Workbench aus dem Heimnetz (Handy/Tablet im WLAN): dieser private Bereich hat volle Rechte ohne Anmeldung; leer = aus
    "heimnetz": ("", _heimnetz),
    "aufsicht_s": (30, _ganz(5, 600)),
    "abgleich_hoch_s": (30, _ganz(10, 3600)),
    "abgleich_puls_s": (300, _ganz(60, 3600)),
    "abgleich_eingang_s": (15, _ganz(5, 600)),
    "bruecke_an": (False, _wahr),           # Datei-Brücke für einen Agenten ohne direkten DB-Zugriff
    "bruecke_absender": ("TL", _kennung),
    "bruecke_kopie_s": (60, _ganz(15, 3600)),
    "bruecke_lesekopie": (False, _wahr),          # A1780: Lese-Kopie für Leads (SQL) – Vorgabe aus, Leads nehmen `amw takt`
    "cpu_laeufe": (0, _ganz(0, 64)),        # A2441: nur Obergrenze (0 = keine) – sonst entscheiden die freien Kerne
    # Vorrang der Projekte in der Warteschlange: {Projektname: hoch|niedrig}, fehlt eins = normal (A1623)
    "vorrang": ({}, _vorrang),
    # A1925 (W2449): Disponent über Projekte – Rangfolge (nur der Mensch), gemeinsame Grenze für p-Arbeiter (0 = keine, wie bis
    # 1.15x) und Halt beim Wochenlimit für alle Projekte (das Konto ist eines; ein Projektwert gilt nur, wenn er strenger ist)
    "projekt_rang": ([], _projekt_rang),
    "plaetze_pc": (0, _ganz(0, 64)),
    "limit_halt": (95, _ganz(0, 100)),
    "vorrang_aufruecken_min": (30, _ganz(0, 1440)),   # wer so lange wartet, rückt eine Stufe höher (0 = aus)
    "vorrang_platz_freihalten": (True, _wahr),        # wartet ein Lauf mit Vorrang: andere nur, wenn sein Speicher frei bleibt
    # so viel Arbeitsspeicher bleibt frei, bevor die Warteschlange einen schweren Lauf einlässt (für den Menschen am Rechner)
    "speicher_reserve_gb": (3.0, _dezimal(0, 64)),
    "platte_gelb_prozent": (15.0, _dezimal(0, 100)),   # Laufwerk: darunter Warnung …
    "platte_rot_prozent": (5.0, _dezimal(0, 100)),     # … und darunter dringend
    "sicherungen_tage": (7, _ganz(1, 90)),             # A2460 (B3002): so viele Tage bleiben alle Sicherungen; ältere je Woche eine ins Archiv
    "archiv_ordner": ("", _ordner_oder_leer),           # dorthin verschiebt der Mensch Aufräumvorschläge (leer = kein Knopf)
    "dauer_ab_gb": (4.0, _dezimal(0, 256)),   # Programme außerhalb der Warteschlange ab so viel Arbeitsspeicher zeigen (0 = aus)
    # schwere Befehle (Test-Suite, Build …) abweisen und über die Warteschlange schicken (Hook in den Agenten-Ordnern)
    "mitschrift_fein": (True, _wahr),         # A2390: je Arbeitsschritt eine Zeile in daten/mitschrift.log
    "lauf_hook": (True, _wahr),               # schwere Läufe ohne Fenster/Grafikkarte zugleich (Lauf-Schlange, Spur CPU)
    "statusline_weiter": ("", _befehl),            # bisherige Statusline, die amw-statusline.py weiterreicht
    "claude_befehl": ("claude", _befehl),          # Claude Code starten (falls anders installiert: voller Pfad)
    # Schirm: dieses Programm läuft nur während einer Fernsitzung (Fernwartungs-Werkzeug) – leer = nicht prüfen
    "fernsitzung_prozess": ("", _prozess),
    # Bildschirm-Freigabe von selbst schließen – je Auslöser; aus = es wird auch nichts gemessen (Vorgabe: an, sicher)
    "schirm_zu_eingabe": (True, _wahr),            # Tastatur/Maus am PC (auch über eine Fernsitzung)
    "schirm_zu_fernsitzung": (True, _wahr),        # eine Fernsitzung beginnt (Programm aus fernsitzung_prozess)
    "schirm_zu_workbench": (True, _wahr),          # Eingabe in der Workbench am PC
    # Name dieses Rechners in der Projekt-Auswahl (mehrere Rechner an einem Online-Speicher, doc/plan-projektwahl.md)
    "rechner": ((socket.gethostname() or "PC")[:40], _name),
    # Entwickler-Kanal: dieser Agent entwickelt die AMW selbst und spricht mit den Leads aller Projekte – er darf in
    # jedem Projekt schreiben und angeschrieben werden, `amw lesen` zeigt ihm alle Projekte (leer = aus)
    "produkt_entwickler": ("", _kennung_leer),
    # KI-Fenster (Ortszeit): KI-Aufträge mit --nachts starten nur darin, nie in der Vorlaufzeit eines Testtermins
    "ki_fenster": ("22:00-06:00", _fenster),
    # Lokale KIs nur bei Bedarf (A1649): die AMW startet eine KI erst für einen Auftrag und beendet sie, wenn sie so lange
    # keinen hatte – nur, wenn sie sie selbst gestartet hat. Diese KIs dagegen hält sie am Laufen (immer an).
    "ki_leerlauf_min": (30, _ganz(5, 1440)),
    "leichte_laeufe": (max(2, min(8, (os.cpu_count() or 8) // 3)), _ganz(1, 32)),   # A1822: leichte Läufe zugleich (Vorgabe nach Kernen)
    # A2386 (Marcel W2564): keine feste Testzeit – ein Testprozess meldet sich spätestens nach lauf_lebenszeichen_min; bleibt das aus,
    # wartet der Lauf noch lauf_gnadenfrist_min, erst dann Abbruch. Gilt für alle Läufe dieses PCs (Gesamtlauf und Bündel); wirkt sofort
    "lauf_lebenszeichen_min": (5, _ganz(1, 60)),
    "lauf_gnadenfrist_min": (5, _ganz(1, 60)),
    "ki_immer_an": ([], _ki_namen),
    # A2288: Limit-Abbrüche (Hook, p-Läufe) nur aus diesen Projekten aufzeichnen; andere werden weder gelesen noch gespeichert.
    # Erweitern nur der Mensch (amw pc einstellen limit_projekte=AMW,GlassWorld) – Lead 28.11.: andere erst nach Marcels Ja
    "limit_projekte": (["AMW"], _projekt_rang),
    # Sprache der Oberfläche, solange im Browser nichts gewählt ist (auto = wie der Browser)
    "sprache": ("auto", _sprache),
    # Knopf „In Claude öffnen“ auf der Agenten-Seite (Link zu claude.ai für eine laufende Sitzung mit Fernsteuerung)
    "claude_link": (True, _wahr),
    # A2144: je Anfrage der Workbench die Datenbank-Abfragen zählen (Zeile „Langsame Anfrage“ in dienst.log); wirkt sofort
    "anfrage_zaehlen": (False, _wahr),
    # A2154 (D1834 §7): Seiten lesen den fertigen Stand (amw/stand.py); aus = jeder Abruf rechnet wie bisher. Wirkt sofort
    # (amw pc einstellen stand=aus) – Rückweg, bis Meilenstein 22 abgenommen ist
    "stand": (True, _wahr),
    # A2155 (D1834 §7: derselbe Schalter je Ansicht): diese Ansichten rechnen bei jedem Abruf wie bisher, z. B.
    # amw pc einstellen stand_aus=planung,projektweg; leer = alle aus dem Stand. Wirkt sofort
    "stand_aus": ([], _stand_ansichten),
    # A2156 (D1834 §7): die Seite bekommt Änderungen geschickt (amw/strom.py); aus = sie fragt alle 15 s wie bisher. Wirkt beim
    # nächsten Verbinden der Seite (amw pc einstellen seite_push=aus) – Rückweg, bis Meilenstein 22 abgenommen ist
    "seite_push": (True, _wahr),
    # A2157 (D1834 §6–7): die Online-Synchronisierung liest start/leitstand/… aus demselben Stand und filtert eine Kopie;
    # aus = sie rechnet jede Ansicht wie bisher selbst (amw pc einstellen stand_abgleich=aus). Wirkt sofort, Rückweg bis M22
    "stand_abgleich": (True, _wahr),
    # A2158 (D1834 §6–7): teure Teile einer Ansicht (Arbeitslisten, Für dich, Prognose, Kosten …) gelten über den Minutentakt hinweg,
    # solange die Datenbank gleich bleibt (stand.teil); aus = Minutentakt für alle Teile (amw pc einstellen stand_zeit=aus). Wirkt sofort
    "stand_zeit": (True, _wahr),
    # Betriebsart (amw/betriebsart.py): pc | server | cloud; leer = nicht gewählt, dann gilt, was bisher lief
    "betriebsart": ("", _betriebsart),
}
# Diese Werte liest der Wächter nur beim Start – eine Änderung wirkt nach `amw dienst neustart`
NEUSTART = ("db_pfad", "port", "heimnetz", "aufsicht_s", "abgleich_hoch_s", "abgleich_puls_s", "abgleich_eingang_s",
            "bruecke_an", "bruecke_absender", "bruecke_kopie_s", "bruecke_lesekopie")


def pfad():
    return os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"), "amw", "einstellungen.json")


def _datei():
    try:
        with open(pfad(), encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


LESEN_VERSUCHE, LESEN_PAUSE_S = 20, 0.05


def _datei_zum_schreiben():
    """Wie _datei(), aber nie „leer“ aus Versehen (A1703): Gibt es keine Datei, ist das {}. Ist sie gerade gesperrt (ein
    anderer Prozess schreibt oder liest unter Windows), wird kurz erneut gelesen. Bleibt sie unlesbar oder kaputt, wirft das
    – sonst schriebe speichern() nur die neuen Werte und alle anderen wären weg."""
    import time
    fehler = None
    for _ in range(LESEN_VERSUCHE):
        try:
            with open(pfad(), encoding="utf-8") as f:
                roh = f.read()
        except FileNotFoundError:
            return {}
        except OSError as e:                         # gesperrt (Freigabeverletzung) – gleich noch einmal
            fehler = e
            time.sleep(LESEN_PAUSE_S)
            continue
        try:
            d = json.loads(roh) if roh.strip() else None
        except ValueError as e:                      # halb geschrieben? kurz warten, dann gilt es als kaputt
            fehler = e
            time.sleep(LESEN_PAUSE_S)
            continue
        if isinstance(d, dict):
            return d
        fehler = ValueError("kein Objekt")
        time.sleep(LESEN_PAUSE_S)
    raise ValueError(f"Einstellungsdatei {pfad()} nicht lesbar ({fehler}) – nichts gespeichert, damit keine Einstellung verloren geht")


def laden():
    """Alle Werte: aus der Datei, sonst Vorgabe (ungültige Werte in der Datei fallen auf die Vorgabe zurück)."""
    d = _datei()
    aus = {}
    for k, (vorgabe, pruefe) in FELDER.items():
        try:
            aus[k] = pruefe(d[k]) if k in d else (dict(vorgabe) if isinstance(vorgabe, dict) else vorgabe)
        except (ValueError, TypeError):
            aus[k] = vorgabe
    return aus


def wert(schluessel):
    return laden()[schluessel]


def speichern(neu):
    """Prüft und speichert nur bekannte Schlüssel; gibt die gespeicherten Werte zurück. Wirft ValueError mit Feldnamen."""
    d = _datei_zum_schreiben()
    for k, v in neu.items():
        if k not in FELDER:
            raise ValueError(f"unbekannte Einstellung: {k}")
        try:
            d[k] = FELDER[k][1](v)
        except (ValueError, TypeError) as e:
            raise ValueError(f"{k}: {e}") from None
    os.makedirs(os.path.dirname(pfad()), exist_ok=True)
    tmp = f"{pfad()}.{os.getpid()}.neu"             # je Prozess eine eigene Zwischendatei – zwei Schreiber stören sich nicht
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=2)
    import time
    for versuch in range(LESEN_VERSUCHE):          # liest gerade jemand (Windows), geht das Ersetzen kurz nicht – erneut
        try:
            os.replace(tmp, pfad())
            break
        except PermissionError:
            if versuch == LESEN_VERSUCHE - 1:
                raise
            time.sleep(LESEN_PAUSE_S)
    return {k: d[k] for k in neu}
