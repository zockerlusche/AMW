"""Projekt-Assistent, Schritt 4 und 5 (A2204): Technik und Agenten.

Schritt 4 „technik“: Sprache/Engine, Sprach-Server (Prüfung C, Einstellung sprachpruefung), Abnahme-Befehl als Vorgabe
für Pakete, Kurz-Testsuite (regression_befehl) mit Zeitlimit (abnahme_frist_min), Sperrliste des Projekts (sperrmuster)
und Werkzeug-Umgebung (arbeiter_umgebung). Die AMW schlägt aus den Dateien im Projektordner vor; geprüft wird mit
denselben Regeln wie in den Projekt-Einstellungen.

Schritt 5 „agenten“: der Lead, Fenster-Agenten mit Rolle (Fachgebiet), Modell und Denkstufe, Headless-Plätze für
p-Pakete und lokale KI (nur lokale Endpunkte). Angelegt wird über den vorhandenen Weg (A1865): Agent anlegen, Startprofil
setzen (steuerung.profil_setzen), Startskript erzeugen (steuerung.startskript). Für interaktive Agenten entsteht nur der
Startbefehl zum Kopieren – gestartet wird hier nie etwas.

Die Funktionen *_pruefen arbeiten ohne Datenbank (der Assistent läuft, bevor es das Projekt gibt); *_anwenden schreibt
in ein angelegtes Projekt.
"""

from __future__ import annotations

import os
import re
import shutil

ZEITLIMIT_MIN = (1, 720)            # wie abnahme_frist_min in kern.projekt_einstellen
ZEITLIMIT_VORGABE = 10              # die Kurzsuite soll kurz sein
BEFEHL_MAX = 500                    # wie regression_befehl
# Abnahme und Kurzsuite laufen als ein einzelner Befehl im frischen Checkout – ohne cd, Verkettung oder Umleitung
_VERKETTUNG = re.compile(r"&&|\|\||[;|<>&`]|\$\(|(^|\s)cd(\s|$)|(^|\s)Set-Location(\s|$)", re.IGNORECASE)
_KENNUNG = re.compile(r"[A-Za-z][A-Za-z0-9_-]{0,31}")
_MODELL = re.compile(r"[A-Za-z0-9][A-Za-z0-9._\-\[\]]{0,79}")
SCHNITTSTELLEN_LOKAL = ("ollama", "comfyui")

# (Merkmal im Projektordner, Sprache, Engine, Abnahme, Kurzsuite, Sprach-Server, Sperrmuster, Werkzeug-Variablen)
# Reihenfolge: Engines vor Sprachen (ein Unity-Projekt hat auch .csproj-Dateien).
_ERKENNUNG = (
    ("project.godot", "GDScript", "Godot", "godot --headless --path . -s res://tests/alle.gd",
     "godot --headless --path . -s res://tests/kurz.gd", "aus", ["project.godot", "export_presets.cfg"], []),
    ("ProjectSettings/ProjectVersion.txt", "C#", "Unity",
     "Unity -batchmode -nographics -projectPath . -runTests -testPlatform EditMode",
     "Unity -batchmode -nographics -projectPath . -runTests -testPlatform EditMode -testCategory Kurz", "aus",
     ["ProjectSettings/*", "Packages/manifest.json"], []),
    ("*.uproject", "C++", "Unreal", "", "", "aus", ["Config/*", "*.uproject"], []),
    ("pyproject.toml", "Python", "", "python -m unittest discover -s tests", "python -m unittest discover -s tests",
     "pyright", ["pyproject.toml"], []),
    ("setup.py", "Python", "", "python -m unittest discover -s tests", "python -m unittest discover -s tests",
     "pyright", ["setup.py"], []),
    ("tsconfig.json", "TypeScript", "", "npm test", "npm test", "aus", ["package-lock.json"], []),
    ("package.json", "JavaScript", "", "npm test", "npm test", "aus", ["package-lock.json"], []),
    ("Cargo.toml", "Rust", "", "cargo test", "cargo test --lib", "aus", ["Cargo.lock"], []),
    ("go.mod", "Go", "", "go test ./...", "go test -short ./...", "aus", ["go.sum"], []),
    ("pom.xml", "Java", "", "mvn -q test", "mvn -q -o test", "aus", [], ["JAVA_HOME"]),
    ("build.gradle", "Java", "", "gradle test", "gradle test --offline", "aus", [], ["JAVA_HOME"]),
    ("build.gradle.kts", "Kotlin", "", "gradle test", "gradle test --offline", "aus", [], ["JAVA_HOME"]),
    ("*.sln", "C#", "", "dotnet test", "dotnet test --no-build", "aus", [], ["DOTNET_ROOT"]),
    ("*.csproj", "C#", "", "dotnet test", "dotnet test --no-build", "aus", [], ["DOTNET_ROOT"]),
    ("CMakeLists.txt", "C++", "", "ctest --test-dir build", "ctest --test-dir build -L kurz", "aus", [], []),
    ("composer.json", "PHP", "", "vendor/bin/phpunit", "vendor/bin/phpunit --group kurz", "aus", ["composer.lock"], []),
    ("*.py", "Python", "", "python -m unittest discover -s tests", "python -m unittest discover -s tests", "pyright", [], []),
)
# Was nie in ein Paket gehört, gleich welche Sprache – als Vorschlag für die Sperrliste des Projekts
SPERRMUSTER_IMMER = [".env", "*.pem", "*.pfx"]


def _liegt_da(ordner, merkmal):
    if not ordner or not os.path.isdir(ordner):
        return False
    if "*" in merkmal:
        import fnmatch
        try:
            return any(fnmatch.fnmatch(n.lower(), merkmal.lower()) for n in os.listdir(ordner))
        except OSError:
            return False
    return os.path.exists(os.path.join(ordner, *merkmal.split("/")))


def projektordner(assistent):
    """Der Projektordner aus Schritt 2 (ordner, A2202 schritt_ordner: eingaben["ordner"]["vorschlag"]["projekt"]) – oder None."""
    v = ((assistent.eingaben.get("ordner") or {}).get("vorschlag") or {}).get("projekt")
    return (str(v).strip() or None) if v else None


# --- Schritt 4: Technik ---------------------------------------------------------------------------------------------

def technik_vorschlag(ordner):
    """Vorschlag aus den Dateien im Projektordner: {sprache, engine, sprachpruefung, abnahme_befehl, kurzsuite,
    zeitlimit_min, sperrmuster, umgebung, erkannt}. Ohne Treffer: leere Befehle (der Mensch trägt sie ein)."""
    for merkmal, sprache, engine, abnahme, kurz, server, sperr, variablen in _ERKENNUNG:
        if _liegt_da(ordner, merkmal):
            return {"sprache": sprache, "engine": engine, "sprachpruefung": server, "abnahme_befehl": abnahme,
                    "kurzsuite": kurz, "zeitlimit_min": ZEITLIMIT_VORGABE,
                    "sperrmuster": list(dict.fromkeys(sperr + SPERRMUSTER_IMMER)),
                    "umgebung": {"variablen": list(variablen)} if variablen else {}, "erkannt": merkmal}
    return {"sprache": "", "engine": "", "sprachpruefung": "aus", "abnahme_befehl": "", "kurzsuite": "",
            "zeitlimit_min": ZEITLIMIT_VORGABE, "sperrmuster": list(SPERRMUSTER_IMMER), "umgebung": {}, "erkannt": None}


def _befehl_pruefen(feld, v, fehler, pflicht=True):
    v = str(v if v is not None else "").strip()
    if not v:
        if pflicht:
            fehler.append(f"{feld}: fehlt – ein Befehl, der im frischen Checkout läuft")
        return v
    if "\n" in v or "\r" in v or len(v) > BEFEHL_MAX:
        fehler.append(f"{feld}: ein Befehl in einer Zeile, bis {BEFEHL_MAX} Zeichen")
    elif _VERKETTUNG.search(v):
        fehler.append(f"{feld}: ein einzelner Befehl – ohne cd, ohne Verkettung (&&, ;, |) und ohne Umleitung (<, >)")
    return v


def _programm_da(befehl, pfade):
    """Findet sich das Programm des Befehls (erstes Wort) im PATH oder in den Pfaden der Werkzeug-Umgebung?"""
    erstes = befehl.split()[0].strip("'\"") if befehl.split() else ""
    if not erstes or "/" in erstes or "\\" in erstes:
        return True                                   # Pfad im Projekt (vendor/bin/…) – erst im Checkout prüfbar
    suche = os.pathsep.join([*pfade, os.environ.get("PATH", "")])
    return shutil.which(erstes, path=suche) is not None


def technik_pruefen(daten, ordner=None):
    """Prüft die Eingaben von Schritt 4. Rückgabe {ok, fehler, hinweise, werte}; werte sind bereinigt."""
    from . import abnahme, arbeiter, kern
    daten = dict(daten or {})
    fehler, hinweise = [], []
    sprache = str(daten.get("sprache") or "").strip()
    engine = str(daten.get("engine") or "").strip()
    if not sprache and not engine:
        fehler.append("sprache: Sprache oder Engine angeben (z. B. Python, Godot)")
    wahl = kern.PROJEKT_WAHL["sprachpruefung"]
    server = str(daten.get("sprachpruefung") or wahl[0]).strip().lower()
    if server not in wahl:
        fehler.append(f"sprachpruefung: {' | '.join(wahl)}")
    elif server == "pyright" and sprache and sprache.lower() != "python":
        hinweise.append(f"sprachpruefung pyright prüft nur Python – bei {sprache} eher „aus“")
    abn = _befehl_pruefen("abnahme_befehl", daten.get("abnahme_befehl"), fehler)
    kurz = _befehl_pruefen("kurzsuite", daten.get("kurzsuite"), fehler)
    try:
        zeit = int(daten.get("zeitlimit_min") if daten.get("zeitlimit_min") not in (None, "") else ZEITLIMIT_VORGABE)
        if not ZEITLIMIT_MIN[0] <= zeit <= ZEITLIMIT_MIN[1]:
            raise ValueError
    except (TypeError, ValueError):
        fehler.append(f"zeitlimit_min: Minuten {ZEITLIMIT_MIN[0]}–{ZEITLIMIT_MIN[1]}")
        zeit = None
    try:
        sperr = abnahme.muster_pruefen(daten.get("sperrmuster") or [])
    except ValueError as f:
        fehler.append(f"sperrmuster: {f}")
        sperr = []
    try:
        umg = arbeiter.werkzeuge_pruefen(daten.get("umgebung") or {})
    except (ValueError, TypeError) as f:
        fehler.append(f"umgebung: {f}")
        umg = {}
    for p in umg.get("pfade", []):
        if not os.path.isdir(p):
            hinweise.append(f"umgebung: Ordner {p} gibt es auf diesem PC nicht")
    for feld, b in (("abnahme_befehl", abn), ("kurzsuite", kurz)):
        if b and not _VERKETTUNG.search(b) and not _programm_da(b, umg.get("pfade", [])):
            hinweise.append(f"{feld}: Programm „{b.split()[0]}“ nicht gefunden – im PATH oder in der Werkzeug-Umgebung eintragen")
    if ordner and sperr:
        hinweise += [f"sperrmuster: {m} betrifft keine Datei im Projektordner" for m in sperr
                     if "*" not in m and not os.path.exists(os.path.join(ordner, *m.split("/")))
                     and m not in SPERRMUSTER_IMMER]
    werte = {"sprache": sprache, "engine": engine, "sprachpruefung": server, "abnahme_befehl": abn, "kurzsuite": kurz,
             "zeitlimit_min": zeit, "sperrmuster": sperr, "umgebung": umg}
    return {"ok": not fehler, "fehler": fehler, "hinweise": hinweise, "werte": werte}


def technik_einstellungen(werte):
    """Die Projekt-Einstellungen aus geprüften Werten (für kern.projekt_einstellen)."""
    return {"regression_befehl": werte["kurzsuite"], "abnahme_frist_min": werte["zeitlimit_min"],
            "sprachpruefung": werte["sprachpruefung"], "sperrmuster": werte["sperrmuster"],
            "arbeiter_umgebung": werte["umgebung"]}


def technik_anwenden(con, pid, von, werte):
    """Schreibt die geprüften Technik-Werte in das Projekt – über kern.projekt_einstellen (dieselben Regeln, dieselbe
    Berechtigung). Rückgabe: die Einstellungen und der Abnahme-Befehl als Vorgabe für neue Pakete."""
    from . import kern
    pr = technik_pruefen(werte)
    if not pr["ok"]:
        raise kern.AmwFehler("Technik: " + "; ".join(pr["fehler"]))
    einst = technik_einstellungen(pr["werte"])
    kern.projekt_einstellen(con, pid, von, **einst)
    return {"einstellungen": einst, "abnahme_befehl": pr["werte"]["abnahme_befehl"]}


# --- Schritt 5: Agenten ---------------------------------------------------------------------------------------------

def agenten_vorschlag(projekt="", ordner=None):
    """Vorschlag: ein Lead als Chat, ein Fenster-Agent im Projektordner, keine Headless-Plätze, keine lokale KI."""
    kurz = re.sub(r"[^A-Za-z0-9]", "", projekt or "")[:6] or "P"
    return {"lead": {"kennung": f"{kurz}TL", "arbeitsweise": "chat", "modell": "", "denkstufe": "high"},
            "fenster": [{"kennung": f"{kurz}1", "rolle": "Code", "modell": "", "denkstufe": "high", "ordner": ordner or "",
                         "rechte": "vorgabe", "startsatz": f"Du bist {kurz}1. Lies deinen Stand in der AMW."}],
            "headless": {"plaetze": 0, "platz_wurzel": ""}, "lokale_ki": []}


def _agent_pruefen(a, wo, fehler, hinweise, lead=False):
    from . import kern, steuerung
    if not isinstance(a, dict):
        fehler.append(f"{wo}: Angaben fehlen")
        return None
    k = str(a.get("kennung") or "").strip()
    if not _KENNUNG.fullmatch(k):
        fehler.append(f"{wo}: Kennung „{k[:40]}“ – Buchstabe zuerst, dann Buchstaben, Ziffern, _ oder - (bis 32)")
    weise = str(a.get("arbeitsweise") or "terminal").strip()
    if weise not in kern.ARBEITSWEISEN:
        fehler.append(f"{wo}: arbeitsweise {' | '.join(kern.ARBEITSWEISEN)}")
    modell = str(a.get("modell") or "").strip()
    if modell and not _MODELL.fullmatch(modell):
        fehler.append(f"{wo}: Modell „{modell[:40]}“ – ein Name wie opus oder claude-opus-5-5")
    stufe = str(a.get("denkstufe") or "").strip()
    if stufe and stufe not in steuerung.DENKSTUFEN:
        fehler.append(f"{wo}: Denkstufe {' | '.join(steuerung.DENKSTUFEN)}")
    rechte = str(a.get("rechte") or "vorgabe").strip()
    if rechte not in steuerung.RECHTE:
        fehler.append(f"{wo}: Rechte {' | '.join(steuerung.RECHTE)}")
    elif rechte == "umgehen":
        hinweise.append(f"{wo}: Rechte „umgehen“ – der Agent fragt nie nach, bevor er etwas ausführt")
    ordner = str(a.get("ordner") or "").strip()
    zusatz = [str(x).strip() for x in (a.get("zusatzordner") or []) if str(x).strip()]
    if weise == "terminal":
        if not ordner:
            fehler.append(f"{wo}: Ordner fehlt – ohne Ordner gibt es keinen Startbefehl")
        elif not os.path.isdir(ordner):
            fehler.append(f"{wo}: Ordner {ordner} gibt es nicht")
        for z in zusatz:
            if not os.path.isdir(z):
                fehler.append(f"{wo}: Zusatzordner {z} gibt es nicht")
    rolle = str(a.get("rolle") or "").strip()[:60]
    if not lead and not rolle:
        hinweise.append(f"{wo}: ohne Rolle (Fachgebiet) verteilt die AMW nach Kennung")
    return {"kennung": k, "lead": lead, "rolle": rolle, "arbeitsweise": weise, "modell": modell, "denkstufe": stufe,
            "rechte": rechte, "ordner": ordner, "zusatzordner": zusatz,
            "startsatz": str(a.get("startsatz") or "").strip()[:4000], "fernsteuerung": bool(a.get("fernsteuerung"))}


def _ki_pruefen(eintraege, fehler):
    from . import kern, ki
    aus, namen = [], set()
    for i, e in enumerate(eintraege or []):
        wo = f"lokale_ki[{i}]"
        if not isinstance(e, dict):
            fehler.append(f"{wo}: Angaben fehlen")
            continue
        name = str(e.get("name") or "").strip()
        if not name or len(name) > 60:
            fehler.append(f"{wo}: Name fehlt (bis 60 Zeichen)")
        elif name.casefold() in namen:
            fehler.append(f"{wo}: {name} steht doppelt")
        namen.add(name.casefold())
        schnitt = str(e.get("schnittstelle") or "").strip().lower()
        if schnitt not in SCHNITTSTELLEN_LOKAL:
            fehler.append(f"{wo}: Schnittstelle {' | '.join(SCHNITTSTELLEN_LOKAL)}")
            continue
        art = str(e.get("art") or ("bild" if schnitt == "comfyui" else "sprache")).strip()
        if art not in ki.ARTEN:
            fehler.append(f"{wo}: Art {' | '.join(ki.ARTEN)}")
        try:
            endpunkt = ki._endpunkt(e.get("endpunkt"), schnitt)
        except kern.AmwFehler as f:
            fehler.append(f"{wo}: {f}")
            continue
        aus.append({"name": name, "schnittstelle": schnitt, "art": art, "endpunkt": endpunkt})
    return aus


def _profil_fuer_befehl(a, projekt):
    return {"kennung": a["kennung"], "projekt": projekt, "ordner": a["ordner"], "zusatzordner": a["zusatzordner"],
            "denkstufe": a["denkstufe"] or None, "modell": a["modell"] or None, "startsatz": a["startsatz"] or None,
            "rechte": a["rechte"], "fernsteuerung": a["fernsteuerung"]}


def startbefehl_vorschau(a, projekt=""):
    """PowerShell-Zeile zum Kopieren für einen interaktiven Agenten (Terminal) – aus denselben Bausteinen wie Startprofil
    und Startskript (A1865), ohne Sitzungs-ID (die vergibt das Anlegen). Startet nichts. None ohne Terminal/Ordner."""
    from . import steuerung
    if a.get("arbeitsweise") != "terminal" or not a.get("ordner"):
        return None
    p = _profil_fuer_befehl(a, projekt)
    teile = steuerung._optionen(p) + ([p["startsatz"]] if p["startsatz"] else [])
    umg = f"$env:AMW_AGENT = {steuerung._ps(p['kennung'])}; " + (f"$env:AMW_PROJEKT = {steuerung._ps(projekt)}; " if projekt else "")
    return f"Set-Location {steuerung._ps(p['ordner'])}; {umg}{steuerung._aufruf(teile, lesbar=True)}"


def agenten_pruefen(daten, projekt=""):
    """Prüft die Eingaben von Schritt 5: {lead, fenster: [...], headless: {plaetze, platz_wurzel}, lokale_ki: [...]}.
    Rückgabe {ok, fehler, hinweise, werte, startbefehle}; startbefehle: Kennung → Zeile zum Kopieren (nur Terminal)."""
    from . import platz
    daten = dict(daten or {})
    fehler, hinweise = [], []
    if daten.get("lead"):
        lead = _agent_pruefen(daten["lead"], "lead", fehler, hinweise, lead=True)
    else:
        lead = None
        fehler.append("lead: ein Lead führt das Projekt – Kennung und Arbeitsweise angeben")
    fenster = [x for x in (_agent_pruefen(a, f"fenster[{i}]", fehler, hinweise)
                           for i, a in enumerate(daten.get("fenster") or [])) if x]
    alle = ([lead] if lead else []) + fenster
    gesehen = set()
    for a in alle:
        if a["kennung"] and a["kennung"].casefold() in gesehen:
            fehler.append(f"{a['kennung']}: Kennung steht doppelt")
        gesehen.add(a["kennung"].casefold())
    h = daten.get("headless") or {}
    try:
        n = int(h.get("plaetze") or 0)
        if not 0 <= n <= platz.MAX_PLAETZE:
            raise ValueError
    except (TypeError, ValueError):
        fehler.append(f"headless.plaetze: 0–{platz.MAX_PLAETZE}")
        n = 0
    wurzel = str(h.get("platz_wurzel") or "").strip()
    if n and not wurzel:
        fehler.append("headless.platz_wurzel: ein Ordner für die Plätze (eigener Ordner, nicht im Projektordner)")
    elif wurzel and not os.path.isabs(wurzel):
        fehler.append("headless.platz_wurzel: ein vollständiger Pfad, z. B. D:\\arbeit\\amw\\plaetze")
    elif wurzel:
        for a in alle:
            if a["ordner"] and os.path.normcase(os.path.abspath(wurzel)).startswith(os.path.normcase(os.path.abspath(a["ordner"])) + os.sep):
                fehler.append(f"headless.platz_wurzel: liegt im Ordner von {a['kennung']} – ein eigener Ordner daneben")
                break
    if not fenster and not n:
        hinweise.append("weder Fenster-Agenten noch Headless-Plätze – dann arbeitet nur der Lead")
    ki_liste = _ki_pruefen(daten.get("lokale_ki"), fehler)
    befehle = {a["kennung"]: startbefehl_vorschau(a, projekt) for a in alle if a["arbeitsweise"] == "terminal" and a["ordner"]
               and os.path.isdir(a["ordner"])}
    werte = {"lead": lead, "fenster": fenster, "headless": {"plaetze": n, "platz_wurzel": wurzel}, "lokale_ki": ki_liste}
    return {"ok": not fehler, "fehler": fehler, "hinweise": hinweise, "werte": werte, "startbefehle": befehle}


def agenten_anwenden(con, pid, von, werte, skript=True):
    """Legt Lead und Fenster-Agenten an (fehlende), setzt ihre Startprofile über steuerung.profil_setzen und erzeugt das
    Startskript (steuerung.startskript) – der vorhandene Weg aus A1865. Headless-Plätze über kern.projekt_einstellen (die
    Freigabe gibt dort nur der Mensch). Startet nichts: Rückgabe {agenten, startbefehle, startskript, lokale_ki}, dabei je
    interaktivem Agenten nur die Zeilen zum Kopieren (steuerung.startbefehle)."""
    from . import kern, steuerung
    pr = agenten_pruefen(werte)
    if not pr["ok"]:
        raise kern.AmwFehler("Agenten: " + "; ".join(pr["fehler"]))
    w = pr["werte"]
    alle = [w["lead"], *w["fenster"]]
    da = {r["kennung"].casefold() for r in con.execute("SELECT kennung FROM agent WHERE projekt_id = ?", (pid,))}
    for a in alle:
        if a["kennung"].casefold() not in da:
            kern.agent_neu(con, pid, a["kennung"], rolle="lead" if a["lead"] else None, fachgebiet=a["rolle"] or None,
                           arbeitsweise=a["arbeitsweise"])
    for a in alle:
        profil = {"modell": a["modell"], "denkstufe": a["denkstufe"], "rechte": a["rechte"], "startsatz": a["startsatz"]}
        if a["ordner"]:
            profil["ordner"] = a["ordner"]
        if a["zusatzordner"]:
            profil["zusatzordner"] = a["zusatzordner"]
        steuerung.profil_setzen(con, pid, von, a["kennung"], **profil)
    h = w["headless"]
    if h["plaetze"]:
        kern.projekt_einstellen(con, pid, von, platz_wurzel=h["platz_wurzel"], plaetze=h["plaetze"])
    terminal = [a["kennung"] for a in alle if a["arbeitsweise"] == "terminal" and a["ordner"]]
    befehle = {k: steuerung.startbefehle(con, pid, k)["befehle"] for k in terminal}
    text = steuerung.startskript(con, pid, kennungen=terminal) if skript and terminal else None
    return {"agenten": [a["kennung"] for a in alle], "startbefehle": befehle, "startskript": text, "lokale_ki": w["lokale_ki"]}


# --- Im Assistenten -------------------------------------------------------------------------------------------------

def _im_assistenten(assistent, schritt, ergebnis):
    assistent.pruefen(schritt, gueltig=ergebnis["ok"])
    return ergebnis


def schritt_technik(assistent):
    """Prüft Schritt 4 mit den gespeicherten Eingaben; geprüft nur ohne Fehler (sonst bleibt er offen)."""
    return _im_assistenten(assistent, "technik", technik_pruefen(assistent.eingaben.get("technik"), projektordner(assistent)))


def schritt_agenten(assistent):
    """Prüft Schritt 5 mit den gespeicherten Eingaben; geprüft nur ohne Fehler (sonst bleibt er offen)."""
    projekt = str((assistent.eingaben.get("grunddaten") or {}).get("name") or "").strip()
    return _im_assistenten(assistent, "agenten", agenten_pruefen(assistent.eingaben.get("agenten"), projekt))
