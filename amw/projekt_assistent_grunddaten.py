"""Projekt-Assistent, Schritt 1 und 2 (A2202): Grunddaten prüfen, Ordner vorschlagen, prüfen und anlegen.

Schritt 1 „grunddaten“: Name, Kennung (eindeutig, nur zulässige Zeichen), Beschreibung und Sprache (de/en).
Schritt 2 „ordner“: Vorschlag nach festem Muster – der Projektordner `<basis>/<kennung>` und daneben, getrennt
davon, der Arbeitsordner-Stamm `<basis>/<kennung>-arbeit` mit einem Ordner je Agent bzw. Headless-Platz
(`<agent>` bzw. `platz<N>`). Geprüft werden Trennung, freier Platz und Schreibrecht; erst danach legt die AMW die
Ordner an. Baut auf dem Gerüst aus amw/projekt_assistent.py (P1) auf.
"""

from __future__ import annotations

import os
import re
import shutil
import tempfile
import unicodedata

from amw.projekt_assistent import GEPRUEFT, AssistentFehler

SPRACHEN = ("de", "en")
NAME_MAX = 80
BESCHREIBUNG_MAX = 2000
KENNUNG_MIN, KENNUNG_MAX = 2, 40
# Kleinbuchstaben, Ziffern und einzelne Bindestriche; beginnt mit Buchstaben, endet nicht mit Bindestrich.
_KENNUNG = re.compile(r"^[a-z][a-z0-9]*(-[a-z0-9]+)*$")
# Unter Windows als Datei-/Ordnername nicht nutzbar.
_RESERVIERT = {"con", "prn", "aux", "nul"} | {f"com{i}" for i in range(1, 10)} | {f"lpt{i}" for i in range(1, 10)}
ARBEIT_ENDUNG = "-arbeit"
MIN_FREI = 1024 ** 3          # Vorgabe: mindestens 1 GiB frei
_STEUERZEICHEN = re.compile(r"[\x00-\x1f\x7f]")


class OrdnerFehler(AssistentFehler):
    """Die Ordner lassen sich nicht anlegen (Prüfung nicht bestanden)."""


# --- Schritt 1: Grunddaten ------------------------------------------------
def kennung_vorschlagen(name):
    """Kennung aus dem Namen: Umlaute umschreiben, Kleinbuchstaben, sonst Bindestrich."""
    t = str(name or "").strip().lower()
    for a, b in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("ß", "ss")):
        t = t.replace(a, b)
    t = unicodedata.normalize("NFKD", t).encode("ascii", "ignore").decode("ascii")
    t = re.sub(r"[^a-z0-9]+", "-", t).strip("-")
    t = re.sub(r"^[0-9-]+", "", t)
    t = t[:KENNUNG_MAX].rstrip("-")
    return t


def kennung_fehler(kennung, vorhandene=()):
    """Fehlertext zur Kennung oder None."""
    if not isinstance(kennung, str) or not kennung:
        return "Kennung fehlt"
    if not (KENNUNG_MIN <= len(kennung) <= KENNUNG_MAX):
        return f"Kennung braucht {KENNUNG_MIN} bis {KENNUNG_MAX} Zeichen"
    if not _KENNUNG.match(kennung):
        return ("Kennung: nur Kleinbuchstaben a–z, Ziffern und einzelne Bindestriche; "
                "beginnt mit einem Buchstaben, endet nicht mit Bindestrich")
    if kennung in _RESERVIERT:
        return f"Kennung {kennung} ist unter Windows als Ordnername reserviert"
    if kennung.endswith(ARBEIT_ENDUNG):
        return f"Kennung darf nicht auf {ARBEIT_ENDUNG} enden (so heißt der Arbeitsordner-Stamm)"
    if kennung.casefold() in {str(v).casefold() for v in vorhandene or ()}:
        return f"Kennung {kennung} gibt es schon"
    return None


def vorhandene_kennungen(con):
    """Kennungen der eingetragenen Projekte (Spalte projekt.name ist eindeutig)."""
    return {r[0] for r in con.execute("SELECT name FROM projekt").fetchall()}


def grunddaten_pruefen(daten, vorhandene=()):
    """Prüft Schritt 1. Ergebnis: {"ok", "fehler": {feld: text}, "werte": bereinigte Werte}."""
    daten = daten if isinstance(daten, dict) else {}
    fehler, werte = {}, {}

    name = daten.get("name")
    name = name.strip() if isinstance(name, str) else ""
    if not name:
        fehler["name"] = "Name fehlt"
    elif len(name) > NAME_MAX:
        fehler["name"] = f"Name ist länger als {NAME_MAX} Zeichen"
    elif _STEUERZEICHEN.search(name):
        fehler["name"] = "Name enthält Steuerzeichen"
    werte["name"] = name

    kennung = daten.get("kennung")
    kennung = kennung.strip() if isinstance(kennung, str) else ""
    if not kennung and name:
        kennung = kennung_vorschlagen(name)
    k_fehler = kennung_fehler(kennung, vorhandene)
    if k_fehler:
        fehler["kennung"] = k_fehler
    werte["kennung"] = kennung

    beschreibung = daten.get("beschreibung")
    if beschreibung is None:
        beschreibung = ""
    if not isinstance(beschreibung, str):
        fehler["beschreibung"] = "Beschreibung ist ein Text"
        beschreibung = ""
    beschreibung = beschreibung.strip()
    if len(beschreibung) > BESCHREIBUNG_MAX:
        fehler["beschreibung"] = f"Beschreibung ist länger als {BESCHREIBUNG_MAX} Zeichen"
    elif re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", beschreibung):
        fehler["beschreibung"] = "Beschreibung enthält Steuerzeichen"
    werte["beschreibung"] = beschreibung

    sprache = daten.get("sprache")
    sprache = sprache.strip().lower() if isinstance(sprache, str) else ""
    if sprache not in SPRACHEN:
        fehler["sprache"] = "Sprache: de oder en"
    werte["sprache"] = sprache

    return {"ok": not fehler, "fehler": fehler, "werte": werte}


def schritt_grunddaten(assistent, daten, vorhandene=()):
    """Schritt 1 im Assistenten: Eingaben speichern (bereinigt), prüfen, Status setzen."""
    erg = grunddaten_pruefen(daten, vorhandene)
    assistent.eingabe_setzen("grunddaten", erg["werte"])
    assistent.pruefen("grunddaten", gueltig=erg["ok"])
    return erg


# --- Schritt 2: Ordner ----------------------------------------------------
def _platz_name(agent):
    t = kennung_vorschlagen(agent)
    return t or None


def ordner_vorschlagen(kennung, basis, agenten=(), headless_plaetze=0):
    """Fester Vorschlag: Projektordner <basis>/<kennung>, Arbeitsordner je Agent bzw. Headless-Platz unter
    <basis>/<kennung>-arbeit (neben, nicht im Projektordner)."""
    if kennung_fehler(kennung):
        raise AssistentFehler(kennung_fehler(kennung))
    if not basis or not isinstance(basis, str):
        raise AssistentFehler("Basisordner fehlt")
    if not isinstance(headless_plaetze, int) or isinstance(headless_plaetze, bool) or headless_plaetze < 0:
        raise AssistentFehler("Zahl der Headless-Plätze ist eine ganze Zahl ab 0")
    basis = os.path.abspath(basis)
    stamm = os.path.join(basis, kennung + ARBEIT_ENDUNG)
    arbeit = {}
    for agent in agenten or ():
        n = _platz_name(agent)
        if not n:
            raise AssistentFehler(f"Agent {agent!r}: kein brauchbarer Ordnername")
        if n in arbeit:
            raise AssistentFehler(f"Agent {agent!r}: Ordner {n} gibt es im Vorschlag schon")
        arbeit[n] = os.path.join(stamm, n)
    for i in range(1, headless_plaetze + 1):
        n = f"platz{i}"
        if n in arbeit:
            raise AssistentFehler(f"Ordner {n} gibt es im Vorschlag schon")
        arbeit[n] = os.path.join(stamm, n)
    return {"projekt": os.path.join(basis, kennung), "arbeit_stamm": stamm, "arbeit": arbeit}


def _alle_ordner(vorschlag):
    return [vorschlag["projekt"], vorschlag["arbeit_stamm"], *vorschlag["arbeit"].values()]


def _norm(p):
    return os.path.normcase(os.path.abspath(p)).rstrip("\\/")


def _liegt_in(kind, eltern):
    k, e = _norm(kind), _norm(eltern)
    return k == e or k.startswith(e + os.sep)


def _naechster_vorhandener(pfad):
    p = os.path.abspath(pfad)
    while not os.path.exists(p):
        oben = os.path.dirname(p)
        if oben == p:
            return None
        p = oben
    return p


def _schreibbar(ordner):
    try:
        fd, tmp = tempfile.mkstemp(dir=ordner, prefix=".amw-schreibprobe-")
    except OSError:
        return False
    os.close(fd)
    try:
        os.unlink(tmp)
    except OSError:
        pass
    return True


def ordner_pruefen(vorschlag, min_frei=MIN_FREI, platz=None, schreibbar=None):
    """Prüft den Vorschlag vor dem Anlegen. Ergebnis: {"ok", "fehler": [texte], "frei": {wurzel: bytes}}.
    `platz(pfad) -> freie Bytes` und `schreibbar(ordner) -> bool` sind für Tests austauschbar."""
    platz = platz or (lambda p: shutil.disk_usage(p).free)
    schreibbar = schreibbar or _schreibbar
    fehler, frei = [], {}
    projekt = vorschlag["projekt"]
    for name, pfad in vorschlag["arbeit"].items():
        if _liegt_in(pfad, projekt) or _liegt_in(projekt, pfad):
            fehler.append(f"Arbeitsordner {name} liegt nicht getrennt vom Projektordner")
    if _liegt_in(vorschlag["arbeit_stamm"], projekt) or _liegt_in(projekt, vorschlag["arbeit_stamm"]):
        fehler.append("Arbeitsordner-Stamm liegt nicht getrennt vom Projektordner")
    arbeit = list(vorschlag["arbeit"].items())
    for i, (n1, p1) in enumerate(arbeit):
        for n2, p2 in arbeit[i + 1:]:
            if _liegt_in(p1, p2) or _liegt_in(p2, p1):
                fehler.append(f"Arbeitsordner {n1} und {n2} überschneiden sich")
    for pfad in _alle_ordner(vorschlag):
        if os.path.exists(pfad):
            if not os.path.isdir(pfad):
                fehler.append(f"{pfad} gibt es schon als Datei")
            elif pfad != vorschlag["arbeit_stamm"] and os.listdir(pfad):
                fehler.append(f"{pfad} gibt es schon und ist nicht leer")
    geprueft = set()
    for pfad in _alle_ordner(vorschlag):
        wurzel = _naechster_vorhandener(pfad)
        if wurzel is None or not os.path.isdir(wurzel):
            fehler.append(f"{pfad}: kein vorhandener Ordner darüber")
            continue
        if _norm(wurzel) in geprueft:
            continue
        geprueft.add(_norm(wurzel))
        if not schreibbar(wurzel):
            fehler.append(f"kein Schreibrecht in {wurzel}")
        try:
            f = platz(wurzel)
        except OSError as e:
            fehler.append(f"freier Platz in {wurzel} unbekannt: {e}")
            continue
        frei[wurzel] = f
        if f < min_frei:
            fehler.append(f"zu wenig freier Platz in {wurzel}: {f // 1024 ** 2} MiB, nötig {min_frei // 1024 ** 2} MiB")
    return {"ok": not fehler, "fehler": fehler, "frei": frei}


def ordner_anlegen(vorschlag, **pruef_arg):
    """Prüft und legt danach alle Ordner an. Bei nicht bestandener Prüfung wird nichts angelegt."""
    erg = ordner_pruefen(vorschlag, **pruef_arg)
    if not erg["ok"]:
        raise OrdnerFehler("; ".join(erg["fehler"]))
    angelegt = []
    for pfad in _alle_ordner(vorschlag):
        if not os.path.isdir(pfad):
            os.makedirs(pfad)
            angelegt.append(pfad)
    return angelegt


def schritt_ordner(assistent, basis, agenten=(), headless_plaetze=0, anlegen=True, **pruef_arg):
    """Schritt 2 im Assistenten: braucht geprüfte Grunddaten; schlägt vor, prüft, legt (wenn gewünscht) an."""
    if assistent.status["grunddaten"] != GEPRUEFT:
        raise AssistentFehler("Schritt 1 (grunddaten) ist noch nicht geprüft")
    vorschlag = ordner_vorschlagen(assistent.eingaben["grunddaten"].get("kennung"), basis, agenten, headless_plaetze)
    erg = ordner_pruefen(vorschlag, **pruef_arg)
    angelegt = []
    if erg["ok"] and anlegen:
        angelegt = ordner_anlegen(vorschlag, **pruef_arg)
    assistent.eingabe_setzen("ordner", {"basis": os.path.abspath(basis), "agenten": list(agenten or ()),
                                        "headless_plaetze": headless_plaetze, "vorschlag": vorschlag,
                                        "angelegt": bool(erg["ok"] and anlegen)})
    assistent.pruefen("ordner", gueltig=erg["ok"] and anlegen)
    return {"vorschlag": vorschlag, "pruefung": erg, "angelegt": angelegt,
            "status": assistent.status["ordner"]}
