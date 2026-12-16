"""Gesamtlauf parallel (A1966, Marcel W2465/W2466): die ganze Suite auf N Prozesse verteilt – Ausgabe wie unittest.

Aufruf (der gesamtlauf_befehl der AMW): `python -X utf8 -m amw.testlauf` im Wurzelordner des Repos.

- Module: alle tests/test_*.py, geladen wie `unittest discover -s tests` (Ordner tests vorn im Suchpfad, Namen test_x).
- Verteilen: nach gemessener Dauer (frühere Läufe, Datei DAUER_DATEI außerhalb des Repos; ohne Messung nach Dateigröße) –
  das längste Modul zuerst an den am wenigsten belasteten Prozess. Browser-Tests (Edge) laufen in eigenen Prozessen, je Prozess
  nacheinander – A2324: auf browser_spuren() (Umgebung AMW_BROWSER_SPUREN, sonst aus dem Rechner – A2441) Prozesse verteilt, ebenfalls nach Dauer; jeder
  Test startet Edge mit eigenem Profil im Temp-Ordner seines Prozesses und freien Ports, die Spuren teilen sich nichts.
- N: Umgebung AMW_TESTPROZESSE (setzt `amw lauf ausfuehren` aus der Projekt-Einstellung gesamtlauf_prozesse), sonst aus dem
  Rechner beim Start (A2441: freie Kerne nach Last, freier Speicher abzüglich 20 % Reserve). N = 1: alles in einem Prozess.
- Isolation: je Prozess ein eigener Temp-Ordner (TMP/TEMP/TMPDIR); AMW_DB, AMW_AGENT, AMW_PROJEKT sind leer – Tests öffnen nie
  die Live-Datenbank (tests.abschotten). Ports wählen die Tests selbst frei (bind auf Port 0).
- Ausgabe: die Fehlerberichte aller Prozesse, dann wie unittest „Ran N tests in X.XXXs“ und „OK (…)“ bzw. „FAILED (…)“ –
  daran erkennen freigabereif, Kette und fertigquelle den Lauf. rc 0 nur, wenn alles grün ist.
- Keine neue Abhängigkeit: nur die Standardbibliothek.
- Lebenszeichen statt Uhr (A2386, Marcel W2564): keine feste Testzeit. Jeder Arbeiter schreibt ein Protokoll – je Testmethode eine
  Zeile; spätestens 5 min (Einstellungen › Läufe: lauf_lebenszeichen_min; AMW_LEBENSZEICHEN_S als Zeitraffer in Tests) nach der
  letzten Zeile ein Lebenszeichen „lebt: Modul Methode
  N s“, auch mitten in einer langen Methode und in der Wiederholung. Die Lebenszeichen stehen auch in der Ausgabe des Laufs, und die
  Steuerung selbst schreibt spätestens nach 5 min eine Zeile. Bleibt das fällige Lebenszeichen aus, steht „?? Gnadenfrist: …“ da;
  erst nach der Gnadenfrist (lauf_gnadenfrist_min, Vorgabe 5 min; zusammen 10 min Stille) beendet die Steuerung genau diesen eigenen Prozess samt Kindern (Edge,
  php), meldet das Modul mit Testmethode als rot („Kein Lebenszeichen“, mit den letzten Protokollzeilen und der bisherigen Ausgabe)
  und lässt die restlichen Module dieses Arbeiters in einem neuen Prozess weiterlaufen. Ein langsamer Arbeiter, der lebt, läuft
  weiter. Fortschritt: je fertigem Modul eine Zeile „[n/N] modul ok|ROT Xs (pK)“.
- Frist (A2051) nur noch als bewusste Wahl: setzt `amw lauf ausfuehren --frist` AMW_LAUF_ENDE (Ende, Sekunden seit 1970), hört die
  Steuerung kurz davor selbst auf: je Arbeiter „Läuft gerade: …“ mit Modul, Testmethode und bisheriger Ausgabe, dann FAILED, rc 124.
- Baum (A2055): am Anfang und am Ende Stand (HEAD) und geänderte Dateien des Repos (git status, ohne daten/) samt Größe und
  Zeit; hat sich etwas geändert (jemand baut im selben Baum), steht „!! Baum während des Laufs geändert: …“ da, das Ergebnis
  ist FAILED und rc 3 – der Lauf gilt nicht als Beleg. Kein Git-Repo: keine Prüfung.
- Wächter zuerst (A2103): die schnellen Module WAECHTER (Sperrliste, Zeilenenden, Texte, Hilfe, Befehlsreferenz, Abschotten …) laufen vor allen
  anderen in einem Prozess, zusammen unter 30 s. Ist einer rot, endet der Lauf sofort (FAILED, rc 1) – nicht erst nach 50 Minuten.
- Wiederholung (A2279): jedes rote Modul (Fehlschlag, Fehler, lädt nicht, ohne Lebenszeichen beendet) läuft nach allen anderen
  einmal im selben Lauf, nacheinander in einem Prozess. Grün dabei: es zählt die Wiederholung, die Ausgabe nennt das Modul in
  einer Zeile „~~ wackelt: modul …“, der Lauf kann grün sein. Rot auch dabei: rot wie bisher. Nicht wiederholt: die Wächter
  (Sofort-Ende), ein Lauf an der Frist (rc 124), ein geänderter Baum (rc 3 – die Wiederholung ändert daran nichts).
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import typing
import unittest
from .browsertest import BROWSER, IMPORT_TEST, ist_browser   # noqa: F401 – A2739: die eine Erkennung (auch für den Lauf-Hook)

TESTS = "tests"
WAECHTER = ("test_sperrliste", "test_zeilenenden", "test_hilfen", "test_menue", "test_web_einbetten", "test_a2089_texte", "test_assistent", "test_paket",
            "test_dokumente_pruefen", "test_abschotten")  # A2103: schnell und ohne Browser; je Modul höchstens wenige Sekunden
# A2701: test_abschotten (Pflicht-Import in jeder Testdatei) gehört dazu – sonst rechnet ihn kein Kurztest und keine Prüfung C
MUSTER = re.compile(r"^test_\w+\.py$")
def _dauer_alt(umgebung):
    return os.path.join(umgebung.get("LOCALAPPDATA") or tempfile.gettempdir(), "AMW", "testdauer.json")


def dauer_pfad(umgebung=None):
    """A3044: die Datei der gemessenen Testdauern an festem Ort – AMW_TESTDAUER (der Dienst gibt sie Kurztest, Platz und Läufen mit),
    sonst testdauer.json neben der Datenbank. Vorher lag sie unter LOCALAPPDATA – im automatischen Kurztest ist das der Lauf-Ordner
    (leer, danach gelöscht). Unter Tests (tests/abschotten: AMW_TEST_LOKAL) bleibt sie im abgeschotteten LOCALAPPDATA."""
    u = os.environ if umgebung is None else umgebung
    if u.get("AMW_TEST_LOKAL"):
        return _dauer_alt(u)
    if u.get("AMW_TESTDAUER"):
        return u["AMW_TESTDAUER"]
    from . import db
    pfad = u.get("AMW_DB") or db.db_pfad()
    return os.path.join(os.path.dirname(os.path.abspath(pfad)), "testdauer.json")


def _dauer_uebernehmen(neu):
    """A3044: einmal die bisherige Datei unter %LOCALAPPDATA%\\AMW übernehmen, wenn die am festen Ort fehlt."""
    alt = _dauer_alt(os.environ)
    if os.path.normcase(alt) == os.path.normcase(neu) or os.path.exists(neu) or not os.path.isfile(alt) or not os.path.isdir(os.path.dirname(neu)):
        return
    try:
        shutil.copyfile(alt, neu)
    except OSError:
        pass                                              # Messung ist Zusatz – ohne sie wird geschätzt


DAUER_DATEI = dauer_pfad()
_dauer_uebernehmen(DAUER_DATEI)
DAUER_HOECHSTENS = 3600   # A3043: ab 1 h je Modul unplausibel (das längste gemessene ≈ 785 s; Zweige vor A3033 schrieben 10000 s)
PAKET_WURZEL = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))   # dort liegt amw/ – nur für den Start eines Prozesses
START = "import sys; sys.path.insert(1, {0!r}); from amw import testlauf; sys.exit(testlauf.main())"   # [0] = Arbeitsordner


def module(wurzel="."):
    """Testmodule (Namen wie bei discover -s tests) mit Pfad: [(name, pfad)]."""
    ordner = os.path.join(wurzel, TESTS)
    alle = [(f[:-3], os.path.join(ordner, f)) for f in sorted(os.listdir(ordner)) if MUSTER.match(f)]
    nur = {x.strip() for x in (os.environ.get(NUR_MODULE) or "").split(",") if x.strip()}
    return [x for x in alle if x[0] in nur] if nur else alle     # A2437: beim Teilen nur die roten Module (ohne Wächter, ohne Klick-Wahl)


# --- A2360 (Marcel 01.12. 13:40, B2949): Klick-Tests nur für die geänderten Bereiche -------------------------------------------
# Mit AMW_KLICK_BASIS (ein Commit oder Zweig) rechnet der Lauf die schnellen Tests ganz und von den Klick-Tests (Browser) nur die, die
# eine seit der Basis geänderte Datei berühren. Der Befehl bleibt derselbe – der Lauf zählt weiter als Gesamtlauf. Zuordnung ohne
# Handliste: ein amw-Modul über seinen Namen im Testmodul (Import), eine Workbench-Datei über die Seiten, die sie zeichnet
# (function sichtX; ohne eigene Seite über den Dateinamen) und die das Testmodul besucht („betrieb“, #betrieb). Die Testlauf-Mechanik
# und gemeinsame Seiten-Bausteine (Skript ohne eigene Seite, Stil, Seitenbau, seite.html) und jede andere Datei unter amw/workbench/
# nehmen alle Klick-Module mit. Texte (A2379): die Seiten der Skripte, die einen geänderten Schlüssel nutzen; nicht bestimmbar → alle.
KLICK_BASIS = "AMW_KLICK_BASIS"
KLICK_DATEIEN = "AMW_KLICK_DATEIEN"                       # statt einer Basis: die geänderten Dateien, mit „;“ getrennt (Prüfung C)
# Marcel 02.12. 06:56 (TH167): nach einem roten Gesamtlauf und der Nachbesserung nur die roten Klick-Module (mit „,“ getrennt) und die
# der seit dem roten Stand (AMW_KLICK_BASIS = dieser Stand, direkt verglichen – das Bündel wird neu zusammengesetzt) geänderten Dateien
KLICK_ROT = "AMW_KLICK_ROT"
# A2437 (B2993 Punkt 4): beim Teilen eines roten Bündels rechnen die Hälften nur die roten Module des Volltests (mit „,“ getrennt) –
# module() liefert dann nur sie; nie ein neuer Volltest zur Fehlersuche
NUR_MODULE = "AMW_NUR_MODULE"
# A2379: amw/dienst.py ist ein normales Modul (kein Klick-Test startet den Dienst); texte/*.json über die geänderten Schlüssel
ALLE_KLICK = ("amw/testlauf.py", "tests/rundgang.py", "tests/test_aktualisieren.py", "tests/abschotten.py", "amw/workbench.py",
              "amw/workbench/stil/", "amw/workbench/seite.html", "amw/workbench/texte/")
WORKBENCH = "amw/workbench/"                              # jede andere Datei darunter ohne Zuordnung → alle (lieber zu viel)
SKRIPT = "amw/workbench/skript/"
TEXTE = "amw/workbench/texte/"                            # Sprachdateien: nur die Seiten der geänderten Schlüssel (sonst alle)
SICHT = re.compile(r"function\s+sicht([A-Z]\w*)")
WORT = re.compile(r"""["'`]([A-Za-z0-9_]+)["'`]""")       # ein Schlüssel als Zeichenkette im Skript oder in seite.html (data-t="k")
PRAEFIX = re.compile(r"""["']([A-Za-z0-9_]*_)["']\s*\+|`([A-Za-z0-9_]*_)\$\{""")   # Präfix-Aufbau: "k_" + x, `k_${x}`


def _lesen(pfad):
    try:
        with open(pfad, encoding="utf-8", errors="replace") as f:
            return f.read()
    except OSError:
        return ""


def _seiten(wurzel, datei, alle_seiten):
    """Die Seiten, die eine Workbench-Skriptdatei zeichnet – leer: gemeinsamer Baustein."""
    eigene = {s.lower() for s in SICHT.findall(_lesen(os.path.join(wurzel, datei)))}
    if eigene:
        return eigene
    worte = set(re.findall(r"[a-z]+", os.path.basename(datei).lower()))
    return worte & alle_seiten


def _schluessel(roh):
    """Die Texte einer Sprachdatei als {Schlüssel: Text} – None, wenn sie keine solche ist (kaputtes JSON)."""
    try:
        d = json.loads(roh)
    except (TypeError, ValueError):
        return None
    return d if isinstance(d, dict) else None


def _schluessel_nutzer(wurzel, geaendert_s):
    """A2379: welche Skriptdateien nutzen diese Schlüssel? {Schlüssel: {Datei}} – als Zeichenkette ("k", 'k', `k`) oder über einen
    Präfix-Aufbau ("k_" + x, `k_${x}`). seite.html zählt als Nutzer (data-t)."""
    ordner = os.path.join(wurzel, *SKRIPT.strip("/").split("/"))
    dateien = [SKRIPT + f for f in (sorted(os.listdir(ordner)) if os.path.isdir(ordner) else []) if f.endswith(".js")]
    dateien.append(WORKBENCH + "seite.html")
    nutzer = {k: set() for k in geaendert_s}
    for d in dateien:
        t = _lesen(os.path.join(wurzel, *d.split("/")))
        worte = set(WORT.findall(t))
        praefixe = {a or b for a, b in PRAEFIX.findall(t)}
        for k in geaendert_s:
            if k in worte or any(k.startswith(p) for p in praefixe):
                nutzer[k].add(d)
    return nutzer


def _texte_klick(wurzel, d, vorher, alle_seiten, klick_fuer):
    """A2379: Klick-Module einer geänderten Sprachdatei über ihre geänderten Schlüssel – (Namen, Grund), Namen None heißt alle."""
    alt = _schluessel(vorher(d)) if vorher else None
    neu = _schluessel(_lesen(os.path.join(wurzel, *d.split("/"))))
    if alt is None or neu is None:
        return None, f"{d} (Schlüssel nicht bestimmbar)"
    geaendert_s = {k for k in set(alt) | set(neu) if alt.get(k) != neu.get(k)}
    namen = set()
    for k, wo in sorted(_schluessel_nutzer(wurzel, geaendert_s).items()):
        if not wo:
            if k in alt:                                   # vorhandener Schlüssel ohne Fundstelle: wird anders gebaut → alle
                return None, f"{d}: Schlüssel {k} ohne Fundstelle in den Skripten"
            continue                                       # neu und noch von keinem Skript genutzt
        for datei in sorted(wo):
            n = klick_fuer(datei, alle_seiten)
            if n is None:
                return None, f"{d}: Schlüssel {k} in {datei} (gemeinsamer Baustein)"
            namen |= n
    return namen, ""


def klick_auswahl(geaendert, wurzel=".", vorher=None):
    """Welche Klick-Module berühren diese geänderten Dateien? (Namen, Grund) – Namen None heißt: alle (Grund nennt die Datei).
    vorher(datei) liefert den Inhalt einer Datei im Basis-Stand (None: unbekannt) – für die geänderten Schlüssel der Texte."""
    mods = [(n, p) for n, p in module(wurzel) if ist_browser(p)]
    texte = {n: _lesen(p) for n, p in mods}
    ordner = os.path.join(wurzel, *SKRIPT.strip("/").split("/"))
    alle_seiten = set()
    if os.path.isdir(ordner):
        for f in os.listdir(ordner):
            alle_seiten |= {s.lower() for s in SICHT.findall(_lesen(os.path.join(ordner, f)))}

    def skript_klick(d, alle_seiten):
        """Klick-Module der Seiten einer Skriptdatei – None: gemeinsamer Baustein ohne eigene Seite (oder seite.html)."""
        seiten = _seiten(wurzel, d, alle_seiten) if d.startswith(SKRIPT) else set()
        if not seiten:
            return None
        muster = re.compile(r"""["'#](?:%s)["'\s]""" % "|".join(map(re.escape, sorted(seiten))))
        return {n for n, t in texte.items() if muster.search(t)}
    namen = set()
    for d in (x.replace("\\", "/") for x in geaendert):
        if d.startswith(TEXTE) and d.endswith(".json"):
            n, grund = _texte_klick(wurzel, d, vorher, alle_seiten, skript_klick)
            if n is None:
                return None, grund
            namen |= n
            continue
        if any(d == a or (a.endswith("/") and d.startswith(a)) for a in ALLE_KLICK):
            return None, f"{d} (Testlauf-Mechanik oder gemeinsamer Baustein)"
        if d.startswith(SKRIPT) and d.endswith(".js"):
            n = skript_klick(d, alle_seiten)
            if n is None:
                return None, f"{d} (gemeinsamer Baustein ohne eigene Seite)"
            namen |= n
        elif d.startswith(WORKBENCH):
            return None, f"{d} (Datei der Workbench ohne eigene Seite)"
        elif d.startswith("tests/") and d.endswith(".py"):
            name = os.path.basename(d)[:-3]
            if name in texte:
                namen.add(name)
            elif not name.startswith("test_"):                  # Hilfe für Tests: die Klick-Module, die sie laden
                namen |= {n for n, t in texte.items() if re.search(r"\b%s\b" % re.escape(name), t)}
        elif d.startswith("amw/") and d.endswith(".py") and d.count("/") == 1:
            name = os.path.basename(d)[:-3]
            namen |= {n for n, t in texte.items() if re.search(r"\b%s\b" % re.escape(name), t)}
    return namen, ""


def stand_lesen(stand, wurzel="."):
    """A2379: vorher(datei) für klick_auswahl – der Inhalt einer Datei im Stand `stand` (git show), None, wenn git ihn nicht liefert."""
    def vorher(datei):
        try:
            r = subprocess.run(["git", "-C", wurzel, "show", f"{stand}:{datei}"], capture_output=True, text=True, timeout=60,
                               stdin=subprocess.DEVNULL, encoding="utf-8", errors="replace",
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except (OSError, subprocess.SubprocessError):
            return None
        return r.stdout if r.returncode == 0 else None
    return vorher


# A2377: welche Testmodule eine Änderung berühren kann – für das Teilen eines roten Bündels (rote Module den Paketen zuordnen). Lieber
# zu viel: ein Modul zu viel macht nur keinen Schuldigen eindeutig, eines zu wenig beschuldigte den Falschen. Module, die den
# Quelltext durchgehen (Zeilenenden, Fenster, Sperrliste …), kann jede Änderung rot machen – sie gehören zu jedem Paket.
DURCHSUCHT = re.compile(r"os\.walk\(|os\.listdir\(|os\.scandir\(|glob\.i?glob\(|\.r?glob\(|ls-files")


def betroffene(geaendert, wurzel="."):
    """Testmodule (Namen), die die geänderten Dateien berühren können: Klick-Module wie klick_auswahl (alle bei gemeinsamen
    Bausteinen), dazu jedes Modul, das den Namen eines geänderten Moduls oder einer geänderten Datei nennt, ein geändertes oder neues
    Testmodul selbst und die Module, die den Quelltext durchgehen."""
    texte = {n: _lesen(p) for n, p in module(wurzel)}
    klick, _ = klick_auswahl(geaendert, wurzel)
    namen = {n for n, t in texte.items() if BROWSER.search(t)} if klick is None else set(klick)
    namen |= {n for n, t in texte.items() if DURCHSUCHT.search(t)}
    for d in (x.replace("\\", "/") for x in geaendert):
        datei = os.path.basename(d)
        stamm = datei.rsplit(".", 1)[0]
        if d.startswith("tests/") and MUSTER.match(datei):
            namen.add(stamm)                                  # auch ein neues Testmodul, das es auf main noch nicht gibt
        elif d.endswith(".py"):
            namen |= {n for n, t in texte.items() if re.search(r"\b%s\b" % re.escape(stamm), t)}
        else:
            namen |= {n for n, t in texte.items() if datei in t}
    return namen


def geaendert_seit(basis, wurzel=".", direkt=False, stand=None):
    """Dateien, die seit der gemeinsamen Basis mit `basis` geändert sind (git) – direkt: gegen `basis` selbst (Stand eines roten
    Laufs, kein Vorfahr). None, wenn git es nicht sagen kann. stand (Liste): bekommt den verglichenen Commit (A2379)."""
    try:
        mb = subprocess.run(["git", "-C", wurzel, "rev-parse", "--verify", "--quiet", f"{basis}^{{commit}}"] if direkt
                            else ["git", "-C", wurzel, "merge-base", basis, "HEAD"], capture_output=True, text=True, timeout=60,
                            stdin=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if mb.returncode != 0 or not mb.stdout.strip():
            return None
        r = subprocess.run(["git", "-C", wurzel, "diff", "--name-only", mb.stdout.strip(), "HEAD"], capture_output=True, text=True,
                           timeout=60, stdin=subprocess.DEVNULL, encoding="utf-8", errors="replace",
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.SubprocessError):
        return None
    if stand is not None:
        stand.append(mb.stdout.strip())
    return [z.strip() for z in r.stdout.splitlines() if z.strip()] if r.returncode == 0 else None


# --- A2440 (B2993 Punkt 1, TL #40362): Kurztest je Änderung – die AMW wählt die Module, nicht der Agent ---------------------------
# `python -X utf8 -m amw.testlauf --kurz [--basis main | --dateien a;b]`: geänderte Dateien → testkarte.tests_fuer() (A2439; fehlt sie:
# betroffene()) + Immer-Tests + geänderte/neue Testmodule. Über KURZ_GRENZE_S (bekannte Dauern): die langsamsten Browser-Module laufen
# zuletzt, die Kopfzeile nennt die Zahl – nichts wird weggelassen. Ein Kurztest ist kein Gesamtlauf (nach dem Befehl folgt --kurz).
# A2443: Zeitbudget (kurz_plan) – direkte Tests immer, übrige Treffer eines geänderten amw/*.py nach Dauer, solange das Budget
# (kurztest_min, verteilt auf die Prozesse) reicht; der Rest steht mit Zahl in der Kopfzeile und läuft im nächtlichen Volltest.
# A2459 (B3000, Marcel 06.12.): je Paket keine Browser-Tests (die rechnet nur die Nacht) und eine harte Grenze kurztest_min – an
# ihr endet der Kurztest (Zeitgrenze statt Überziehen); was nicht fertig war, steht mit Namen da, ist kein Fehler und läuft nachts.
KURZ_BEFEHL = "python -X utf8 -m amw.testlauf --kurz"
IMMER = WAECHTER + ("test_ohne_fenster", "test_platz", "test_speicher_eigen", "test_claude_start")   # A2459: nur Module ohne Browser
KURZ_GRENZE_S = 300
ZEITGRENZE_DIREKT = "Zeitgrenze: direkte Module nicht gelaufen – Kurztest nicht grün"   # A3017 (L9692)
KURZ_RESERVE_S = 10                                       # A2459: so früh vor der harten Grenze werden die Arbeiter beendet


KURZ_BUDGET = "AMW_KURZTEST_MIN"                          # A2443: setzt `amw lauf ausfuehren` aus der Projekt-Einstellung kurztest_min
# A2443: so viel bringt ein Testprozess im Kurztest tatsächlich (L5729: 119 min Testzeit in 13,7 min auf 24 Prozessen ≈ 36 %;
# lange Einzelmodule, Browser-Spuren, Last) – das Budget rechnet mit prozesse × KURZ_ANTEIL, nicht mit der vollen Zahl
KURZ_ANTEIL = 0.35


def kurz_budget_s(minuten=None):
    """A2443: Zeitbudget eines Kurztests in Sekunden – `minuten` (Projekt-Einstellung kurztest_min), sonst AMW_KURZTEST_MIN (setzt
    `amw lauf ausfuehren` daraus), Vorgabe 5 min."""
    try:
        m = int(minuten or os.environ.get(KURZ_BUDGET) or 0)
    except ValueError:
        m = 0
    return 60 * m if m >= 1 else KURZ_GRENZE_S


def nennt_datei(modul, stamm):
    """A2443: nennt der Name des Testmoduls die Datei (test_kern, test_kern_x, test_a1_kern – nicht test_kernzeit)?"""
    return bool(stamm) and re.search(rf"(?:^test|_){re.escape(stamm)}(?:_|$)", modul) is not None


def _karte(dateien, wurzel, vorher=None):
    if not dateien:
        return set()
    try:
        from . import testkarte                         # type: ignore[attr-defined]  # A2439 (CCamw3)
        return set(testkarte.tests_fuer(list(dateien), wurzel=os.path.abspath(wurzel), vorher=vorher))
    except ImportError:
        return set(betroffene(dateien, wurzel))


# --- A2865 (12.12.: A2734 → test_a2006_leitstand, A2733 → test_nummern_ausgabe, A2849 → test_hilfesaetze_kurz machten main rot) ------
# (1) Übergreifende Tests laufen in jedem Kurztest mit – sie prüfen Texte, Hilfe und Obergrenzen über alle Dateien, eine Änderung
#     irgendwo kann sie rot machen. Die eine Liste (Namen oder Muster wie test_texte*) steht hier.
# (2) Tests, die einen im Diff geänderten oder neuen Funktionsnamen aus amw/ nennen (Suche über tests/), laufen mit – unabhängig vom
#     Budget. Nur sehr häufige Namen (in mehr als FUNKTION_HOECHSTENS Modulen) zählen als gewöhnliche Treffer mit Budget.
UEBERGREIFEND = ("test_hilfesaetze_kurz", "test_texte*", "test_*_texte", "test_a2006_leitstand", "test_sperrliste")
FUNKTION_HOECHSTENS = 25
DEF = re.compile(r"^\s*(?:async\s+)?def\s+([A-Za-z_]\w*)\s*\(")
HUNK = re.compile(r"^@@ -\d+(?:,(\d+))? \+(\d+)(?:,(\d+))? @@(.*)$")


def uebergreifende(namen):
    """A2865: die Module aus UEBERGREIFEND unter diesen Namen (Muster wie test_texte* über fnmatch)."""
    import fnmatch
    return {n for n in namen for m in UEBERGREIFEND if fnmatch.fnmatchcase(n, m)}


def _umschliessende(quelltext, zeilen):
    """Namen der Funktionen (auch Methoden und äußere Funktionen), die eine dieser Zeilen (1-basiert) enthalten – leer, wenn der
    Quelltext nicht lesbar ist."""
    import ast
    try:
        baum = ast.parse(quelltext)
    except (SyntaxError, ValueError):
        return set()
    namen = set()
    for k in ast.walk(baum):
        if isinstance(k, (ast.FunctionDef, ast.AsyncFunctionDef)):
            anfang = min([k.lineno] + [d.lineno for d in k.decorator_list])
            ende = getattr(k, "end_lineno", None) or k.lineno
            if any(anfang <= z <= ende for z in zeilen):
                namen.add(k.name)
    return namen


def geaenderte_funktionen(diff, wurzel="."):
    """A2865: Namen der Funktionen aus amw/**.py, die ein Unified-Diff (git diff, gern -U0) ändert, neu anlegt oder entfernt –
    aus den def-Zeilen des Diffs, dem Funktionskopf der Hunks und den Funktionen der Datei (in `wurzel`), die geänderte Zeilen
    enthalten. Dunder-Namen (__init__ …) zählen nicht."""
    namen, zeilen, datei = set(), {}, None
    liste = (diff or "").splitlines()
    for i, z in enumerate(liste):
        if z.startswith("--- ") and i + 1 < len(liste) and liste[i + 1].startswith("+++ "):
            continue                                      # Kopf einer Datei: „--- a/x“ und gleich danach „+++ b/x“
        if z.startswith("+++ ") and i and liste[i - 1].startswith("--- "):
            pfad = z[4:].strip().split("\t")[0]
            if pfad == "/dev/null":                       # gelöschte Datei: ihre Funktionen zählen auch
                pfad = liste[i - 1][4:].strip().split("\t")[0]
            pfad = pfad[2:] if pfad[:2] in ("a/", "b/") else pfad
            datei = pfad if pfad.startswith("amw/") and pfad.endswith(".py") else None
            if datei:
                zeilen.setdefault(datei, set())
            continue
        if z.startswith("diff --git "):
            datei = None
            continue
        if datei is None:
            continue
        h = HUNK.match(z)
        if h:
            start, laenge = int(h.group(2)), int(h.group(3) if h.group(3) is not None else 1)
            zeilen[datei] |= set(range(start, start + laenge)) if laenge else {start, start + 1}
            namen |= set(re.findall(r"\bdef\s+([A-Za-z_]\w*)", h.group(4)))
        elif z[:1] in "+-":
            m = DEF.match(z[1:])
            if m:
                namen.add(m.group(1))
    for d, nr in zeilen.items():
        if nr:
            namen |= _umschliessende(_lesen(os.path.join(wurzel, *d.split("/"))), nr)
    return {n for n in namen if not (n.startswith("__") and n.endswith("__"))}


def funktion_diff(basis=None, wurzel=".", dateien=None):
    """A2865: Unified-Diff (-U0) der Python-Dateien unter amw/ – gegen die gemeinsame Basis mit `basis` (bis HEAD) bzw. für
    `dateien` die Arbeitskopie gegen die gemeinsame Basis mit main. Leer, wenn git es nicht sagen kann."""
    fl = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        mb = subprocess.run(["git", "-C", wurzel, "merge-base", basis or "main", "HEAD"], capture_output=True, text=True, timeout=60,
                            stdin=subprocess.DEVNULL, creationflags=fl)
        if mb.returncode != 0 or not mb.stdout.strip():
            return ""
        pfade = [d.replace("\\", "/") for d in (dateien or [])]
        pfade = [d for d in pfade if d.startswith("amw/") and d.endswith(".py")] if dateien else ["amw/"]
        if not pfade:
            return ""
        befehl = ["git", "-C", wurzel, "diff", "-U0", "--no-color", "--no-ext-diff", mb.stdout.strip()] + ([] if dateien else ["HEAD"])
        r = subprocess.run(befehl + ["--", *pfade], capture_output=True, text=True, timeout=60, stdin=subprocess.DEVNULL,
                           encoding="utf-8", errors="replace", creationflags=fl)
    except (OSError, subprocess.SubprocessError):
        return ""
    return r.stdout if r.returncode == 0 else ""


def funktion_tests(funktionen, wurzel="."):
    """A2865: (Module, die einen der Namen nennen – je Name höchstens FUNKTION_HOECHSTENS, Module zu häufiger Namen)."""
    if not funktionen:
        return set(), set()
    texte = {n: _lesen(p) for n, p in module(wurzel)}
    sicher, haeufig = set(), set()
    for f in sorted(funktionen):
        muster = re.compile(r"(?<![\w])%s(?![\w])" % re.escape(f))
        nennen = {n for n, t in texte.items() if muster.search(t)}
        (sicher if len(nennen) <= FUNKTION_HOECHSTENS else haeufig).update(nennen)
    return sicher, haeufig - sicher


def kurz_plan(geaendert, wurzel=".", dauern=None, budget_s=None, prozesse=1, vorher=None, diff=None):
    """A2443: (Module für diese Änderung, Module erst im Nachtlauf) – beide sortiert, nur vorhandene (Teile: kurz_teile)."""
    direkt, fueller, weg = kurz_teile(geaendert, wurzel, dauern, budget_s, prozesse, vorher, diff)
    return sorted(direkt + fueller), weg


def kurz_teile(geaendert, wurzel=".", dauern=None, budget_s=None, prozesse=1, vorher=None, diff=None, zu_lang=None):
    """A3017: (direkte Module, Füller, Module erst im Nachtlauf) – je sortiert, nur vorhandene. Direkt ist, was die Änderung selbst
    wählt; der Kurztest muss es rechnen (an der Zeitgrenze offen: nicht grün). Füller: die nicht gewählten IMMER-Module (laufen
    unabhängig vom Budget immer mit, offen zählen sie wie ein Füller – TL #50077) und die Treffer, solange die Zeit reicht.
    A2459 (B3000): Module mit Browser (ist_browser) laufen je Paket nie – sie stehen immer unter „erst im Nachtlauf“.
    A3035: ebenso ein direktes Modul, dessen gemessene Dauer allein ≥ KURZ_GRENZE_S × KURZ_ANTEIL ist (kurz_zu_lang; ohne Messwert
    bleibt es direkt) – seine Namen hängt kurz_teile an die Liste `zu_lang` an, falls angegeben.
    Immer: Wächter/Immer-Tests, die übergreifenden Tests (A2865, UEBERGREIFEND), geänderte/neue Testmodule, alle Treffer von Dateien
    außerhalb amw/*.py, die direkten Tests eines geänderten Moduls amw/<x>.py (Name nennt x) und die Tests, die eine im `diff`
    (Unified-Diff) geänderte Funktion aus amw/ nennen (A2865). Die übrigen Treffer der Karte (Import, Name im Text) nach Dauer
    aufsteigend, solange die geschätzte Summe auf `prozesse` verteilt (× KURZ_ANTEIL) im Budget bleibt; ohne budget_s alle (wie A2440)."""
    if not os.path.isdir(os.path.join(wurzel, TESTS)):  # Projekt ohne Python-Tests (z. B. nur .gd): keine Auswahl – wie vor A2443
        return [], [], []
    pfade = dict(module(wurzel))
    g = [x.replace("\\", "/") for x in geaendert]
    py = [d for d in g if d.startswith("amw/") and d.endswith(".py") and d.count("/") == 1]
    neu = {os.path.basename(d)[:-3] for d in g if d.startswith(TESTS + "/") and MUSTER.match(os.path.basename(d))}
    stamm = [os.path.basename(d)[:-3] for d in py]
    funk, funk_haeufig = funktion_tests(geaenderte_funktionen(diff, wurzel), wurzel) if diff else (set(), set())
    direkt = uebergreifende(pfade) | neu | funk | _karte([d for d in g if d not in py], wurzel, vorher) \
        | {n for n in pfade for s in stamm if nennt_datei(n, s)}
    direkt &= set(pfade)
    immer = (set(IMMER) & set(pfade)) - direkt           # A3017 (TL #50077): laufen immer mit, offen wie ein Füller
    treffer = ((_karte(py, wurzel, vorher) | funk_haeufig) & set(pfade)) - direkt - immer
    browser = {n for n in direkt | immer | treffer if ist_browser(pfade[n])}   # A2459 (B3000): je Paket keine Browser-Tests – die rechnet die Nacht
    direkt, immer, treffer = direkt - browser, immer - browser, treffer - browser
    dauern = dauern or {}
    lang = kurz_zu_lang(direkt, dauern)                  # A3035: allein zu lang für den Kurztest – rechnet der Nachtlauf
    if zu_lang is not None:
        zu_lang.extend(lang)
    direkt -= set(lang)
    browser |= set(lang)
    if budget_s is None:
        return sorted(direkt), sorted(immer | treffer), sorted(browser)
    rein: set[str] = set(immer)                          # IMMER unabhängig vom Budget
    summe, weg = sum(_geschaetzt(n, pfade[n], dauern) for n in direkt | immer), []
    for n in sorted(treffer, key=lambda x: (_geschaetzt(x, pfade[x], dauern), x)):
        d = _geschaetzt(n, pfade[n], dauern)
        if d <= budget_s and (summe + d) / max(1.0, prozesse * KURZ_ANTEIL) <= budget_s:
            summe += d
            rein.add(n)
        else:
            weg.append(n)
    return sorted(direkt), sorted(rein), sorted(set(weg) | browser)


def kurz_zu_lang(namen, dauern):
    """A3035 (15.12., P2186/L9843): die Module unter `namen` (sortiert), deren gemessene Dauer allein ≥ KURZ_GRENZE_S × KURZ_ANTEIL
    ist – sie können den Kurztest nie bestehen. Ohne Messwert: nicht dabei."""
    return sorted(n for n in namen if (dauern or {}).get(n, 0) >= KURZ_GRENZE_S * KURZ_ANTEIL)


def kurz_zu_lang_zeile(namen, dauern):
    """A3035: Kopfzeile für die Module, die allein zu lang für den Kurztest sind – leer, wenn keins."""
    if not namen:
        return ""
    return (f"zu lang für den Kurztest: {', '.join(f'{n} (gemessen {round(dauern[n])} s)' for n in namen)}"
            " – rechnet der Nachtlauf")


def kurz_auswahl(geaendert, wurzel=".", diff=None):
    """Namen der Testmodule für diese Änderung (sortiert, nur vorhandene, ohne Browser) – ohne Zeitbudget; diff: A2865."""
    return kurz_plan(geaendert, wurzel, diff=diff)[0]


def _geschaetzt(name, pfad, dauern):
    if name in dauern:
        return dauern[name]
    try:
        return os.path.getsize(pfad) / 20000
    except OSError:
        return 1.0


def kurz_reihenfolge(mods, dauern, browser):
    """(mods in Laufreihenfolge, Zeile): über KURZ_GRENZE_S rücken die Browser-Module ans Ende, das langsamste zuletzt."""
    summe = sum(_geschaetzt(n, p, dauern) for n, p in mods)
    zeile = f"Kurztest geschätzt {max(1, round(summe / 60))} min"
    if summe <= KURZ_GRENZE_S:
        return list(mods), zeile
    b = sorted((x for x in mods if x[0] in browser), key=lambda x: (_geschaetzt(x[0], x[1], dauern), x[0]))
    if not b:
        return list(mods), zeile + f" (über {KURZ_GRENZE_S // 60} min, keine Browser-Module)"
    return ([x for x in mods if x[0] not in browser] + b,
            zeile + f" (über {KURZ_GRENZE_S // 60} min): {len(b)} Browser-Module laufen zuletzt, das langsamste am Ende – {b[-1][0]}")


def dauern_lesen(datei=None):
    datei = datei or DAUER_DATEI                          # A3087: zur Laufzeit – tests/abschotten zieht den Pfad nach
    try:
        with open(datei, encoding="utf-8") as f:
            d = json.load(f)
        return {k: float(v) for k, v in d.items() if isinstance(v, (int, float)) and v < DAUER_HOECHSTENS}
    except (OSError, ValueError):
        return {}


def dauern_schreiben(neu, datei=None):
    datei = datei or DAUER_DATEI                          # A3087: wie dauern_lesen
    d = dauern_lesen(datei)                               # A3043: unplausible Werte schon beim Lesen weg – sie gehen nicht zurück
    d.update({k: round(v, 2) for k, v in neu.items() if v < DAUER_HOECHSTENS})
    try:
        os.makedirs(os.path.dirname(datei), exist_ok=True)
        tmp = datei + ".neu"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False, indent=0, sort_keys=True)
        os.replace(tmp, datei)
    except OSError:
        pass                                              # Messung ist Zusatz – der Lauf zählt trotzdem


# A2441 (B2994 Punkt 8): Prozesse und Browser-Spuren aus dem Rechner, auf dem der Lauf startet – kein Rechnerwissen im Code
PROZESS_GB = 1.0                                          # Arbeitsspeicher je Testprozess (Mittel der Suite)
BROWSER_GB = 1.5                                          # je Browser-Spur zusätzlich (Edge mit Seite)
RESERVE_ANTEIL = 0.2                                      # so viel des Arbeitsspeichers bleibt frei (für den Menschen am Rechner)
BROWSER_MIN, BROWSER_JE = 2, 3                            # Browser-Spuren: ein Drittel der Prozesse, mindestens 2 (wie A2324)


def _browser_zu(prozesse, speicher):
    nach_speicher_b = prozesse if speicher is None else int(max(0.0, speicher) // (PROZESS_GB + BROWSER_GB))
    browser = min(nach_speicher_b, max(BROWSER_MIN, prozesse // BROWSER_JE))   # P1270: gedeckelt – Browser-Tests wackeln unter Volllast
    return max(1, min(prozesse, browser))


def rechnung(kerne, gesamt_gb, frei_gb, last=0.0, belegt=0):
    """Rein: was ein Lauf hier jetzt bekommt. kerne: PHYSISCHE Kerne (A2445); belegt: Kerne der laufenden schweren Läufe (je
    Testprozess einer, je Browser-Spur einer dazu); die gemessene Last (0–1) zählt, wenn sie mehr Kerne belegt. A2445: Prozesse und
    Browser-Spuren des neuen Laufs zusammen passen in die freien Kerne – die Summe aller schweren Läufe bleibt ≤ Kerne.
    → {"kerne", "belegt", "frei_kerne", "prozesse" (≥ 1 – ein eingelassener Lauf rechnet immer), "browser" (≥ 1)}.
    Ohne Speicherangabe (anderes System) zählen nur die Kerne."""
    kerne = max(1, int(kerne or 1))
    belegt = max(int(belegt or 0), round(min(1.0, max(0.0, float(last or 0))) * kerne))
    frei_k = max(0, kerne - belegt)
    if frei_gb is None or gesamt_gb is None:
        speicher = None
    else:
        speicher = float(frei_gb) - RESERVE_ANTEIL * float(gesamt_gb)
    nach_speicher = frei_k if speicher is None else int(max(0.0, speicher) // PROZESS_GB)
    prozesse = max(1, min(frei_k, nach_speicher))
    while prozesse > 1 and prozesse + _browser_zu(prozesse, speicher) > frei_k:     # A2445: Browser-Spuren mitgerechnet
        prozesse -= 1
    return {"kerne": kerne, "belegt": belegt, "frei_kerne": frei_k, "prozesse": prozesse, "browser": _browser_zu(prozesse, speicher)}


_PHYSISCH: list = []


def _physisch_windows():
    import ctypes
    k = ctypes.windll.kernel32
    n = ctypes.c_ulong(0)
    k.GetLogicalProcessorInformationEx(0, None, ctypes.byref(n))   # 0 = RelationProcessorCore: ein Eintrag je physischem Kern
    if not n.value:
        return None
    puffer = ctypes.create_string_buffer(n.value)
    if not k.GetLogicalProcessorInformationEx(0, puffer, ctypes.byref(n)):
        return None
    roh, i, zahl = puffer.raw, 0, 0
    while i + 8 <= n.value:
        groesse = int.from_bytes(roh[i + 4:i + 8], "little")
        if groesse <= 0:
            break
        zahl, i = zahl + 1, i + groesse
    return zahl or None


def _physisch_linux():
    kerne, eintrag = set(), {}
    with open("/proc/cpuinfo", encoding="utf-8") as f:
        for z in f.read().splitlines() + [""]:
            if not z.strip():
                if "core id" in eintrag:
                    kerne.add((eintrag.get("physical id"), eintrag["core id"]))
                eintrag = {}
            elif ":" in z:
                s, w = z.split(":", 1)
                eintrag[s.strip()] = w.strip()
    return len(kerne) or None


def _physisch_mac():
    return int(subprocess.run(["sysctl", "-n", "hw.physicalcpu"], capture_output=True, text=True, timeout=5,
                              stdin=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout.strip()) or None


def physische_kerne():
    """A2445: physische Kerne dieses Rechners (Windows GetLogicalProcessorInformationEx, Linux /proc/cpuinfo, macOS sysctl);
    unbekannt: die Hälfte der logischen Kerne als vorsichtige Schätzung. Einmal je Prozess gemessen."""
    if not _PHYSISCH:
        n = None
        try:
            n = _physisch_windows() if os.name == "nt" else _physisch_mac() if sys.platform == "darwin" else _physisch_linux()
        except (OSError, ValueError, AttributeError, ImportError):
            n = None
        logisch = os.cpu_count() or 1
        _PHYSISCH.append(max(1, min(n, logisch)) if n else max(1, logisch // 2))
    return _PHYSISCH[0]


def cpu_last(dauer_s=0.3):
    """Auslastung aller Kerne jetzt (0–1): unter Windows aus zwei Messungen der Systemzeiten, sonst Lastmittel / Kerne; 0, wenn unbekannt."""
    if os.name == "nt":
        import ctypes

        def zeiten():
            i, k, u = (ctypes.c_ulonglong() for _ in range(3))
            if not ctypes.windll.kernel32.GetSystemTimes(ctypes.byref(i), ctypes.byref(k), ctypes.byref(u)):
                raise OSError("GetSystemTimes")
            return i.value, k.value + u.value                # Kernzeit enthält die Leerlaufzeit
        try:
            i0, g0 = zeiten()
            time.sleep(dauer_s)
            i1, g1 = zeiten()
        except (OSError, AttributeError):
            return 0.0
        return max(0.0, min(1.0, 1 - (i1 - i0) / (g1 - g0))) if g1 > g0 else 0.0
    try:
        return max(0.0, min(1.0, os.getloadavg()[0] / (os.cpu_count() or 1)))
    except (OSError, AttributeError):
        return 0.0


_LAST = [0.0, 0.0]                                        # (Zeitpunkt, Wert): die Warteschlange fragt oft – je 5 s eine Messung
LAST_GILT_S = 5


def messen():
    """(physische Kerne – A2445, Arbeitsspeicher gesamt GB, frei GB, Last 0–1) dieses Rechners – Speicher None, wenn er sich nicht
    lesen lässt."""
    from . import betrieb
    frei, gesamt = betrieb.speicher_frei_gb()
    if time.time() - _LAST[0] > LAST_GILT_S:
        _LAST[:] = [time.time(), cpu_last()]
    return physische_kerne(), gesamt, frei, _LAST[1]


def belegt_von_anderen():
    """A2445: Kerne, die die anderen laufenden Läufe dieses Rechners belegen (ihre Testprozesse und Browser-Spuren; gemerkt von
    „amw lauf ausfuehren“ und dem Dienst) – ohne den Lauf, zu dem dieser Prozess gehört."""
    from . import belegung
    try:
        liste = belegung.prozesse()
        da = {p["pid"] for p in liste}
        n = 0
        for wurzel in belegung.lauf_prozesse():
            if wurzel in da and os.getpid() not in belegung._nachkommen(liste, [wurzel]):
                n += belegung.lauf_kerne(liste, wurzel)
        return n
    except (OSError, ValueError):
        return 0


RECHNER: dict = {}                                        # A2445: die letzte Rechnung dieses Laufs – für seine Kopfzeile


def gebucht():
    """A2458: die bei der Zulassung gebuchten Kerne des Laufs, zu dem dieser Prozess gehört – None, wenn er keinen hat."""
    from . import belegung
    lid = belegung.eigener_lauf()
    return belegung.kerne_gebucht(lid) if lid else None


def _vom_rechner(schluessel):
    k, g, f, last = messen()
    RECHNER.clear()
    b = gebucht()
    if b:                                                 # A2458: genau die Buchung – Prozesse + Browser-Spuren darin
        RECHNER.update(rechnung(b, g, f, 0.0, 0))
        RECHNER["gebucht"], RECHNER["physisch"] = b, k
    else:
        RECHNER.update(rechnung(k, g, f, last, belegt_von_anderen()))
    return RECHNER[schluessel]


def rechner_text():
    """Für die Kopfzeile: „ (8 von 16 Kernen gebucht)“ (A2458) bzw. ohne Buchung „ (16 physische Kerne, 6 belegt)“ (A2445)."""
    if RECHNER.get("gebucht"):
        return f" ({RECHNER['gebucht']} von {RECHNER['physisch']} Kernen gebucht)"
    return f" ({RECHNER['kerne']} physische Kerne, {RECHNER['belegt']} belegt)" if RECHNER else ""


def browser_spuren():
    """A2324: so viele Prozesse teilen sich die Browser-Tests – Umgebung AMW_BROWSER_SPUREN, sonst aus dem Rechner (A2441)."""
    try:
        n = int(os.environ.get("AMW_BROWSER_SPUREN") or 0)
    except ValueError:
        n = 0
    return n if n >= 1 else _vom_rechner("browser")


def verteilen(mods, n, dauern, browser, spuren=None):
    """[[name, …] je Prozess]: Browser-Module in den ersten Prozessen – A2324: auf bis zu `spuren` (Vorgabe browser_spuren())
    verteilt, nie mehr als n − 1, damit ein Prozess ohne Browser bleibt –, der Rest nach Dauer (längstes zuerst an den leichtesten
    Prozess). Unbekannte Dauer: Dateigröße / 20 kB je Sekunde als grobe Schätzung."""
    def dauer(name, pfad):
        if name in dauern:
            return dauern[name]
        try:
            return os.path.getsize(pfad) / 20000
        except OSError:
            return 1.0
    b = [(name, dauer(name, p)) for name, p in mods if name in browser]
    rest = sorted(((name, dauer(name, p)) for name, p in mods if name not in browser), key=lambda x: (-x[1], x[0]))
    n = max(1, n)
    if n == 1:
        return [[name for name, _ in b] + [name for name, _ in rest]]
    k = min(len(b), max(1, spuren or browser_spuren()), n - 1) if b else 0
    gruppen, last = [[] for _ in range(n)], [0.0] * n
    for name, d in sorted(b, key=lambda x: (-x[1], x[0])):  # A2324: Browser-Module längstes zuerst auf die k Browser-Prozesse
        i = min(range(k), key=lambda j: last[j])
        gruppen[i].append(name)
        last[i] += d
    for name, d in rest:                                  # ein Browser-Prozess bekommt nur dann mehr, wenn er der leichteste ist
        i = min(range(k, n), key=lambda j: last[j])
        j = min(range(k), key=lambda j: last[j]) if k else None
        if j is not None and last[j] < last[i]:
            i = j
        gruppen[i].append(name)
        last[i] += d
    return [g for g in gruppen if g]


# --- ein Prozess ---------------------------------------------------------------------------------------------------------------

ZAEHLER = ("ran", "failures", "errors", "skipped", "expected_failures", "unexpected_successes")


def _dateien(bericht):
    """Neben dem Bericht: stand.txt (Modul und Test, die gerade laufen) und fortschritt.jsonl (je fertigem Modul eine Zeile)."""
    ordner = os.path.dirname(bericht)
    return os.path.join(ordner, "stand.txt"), os.path.join(ordner, "fortschritt.jsonl")


def _protokoll_datei(bericht):
    """A2386: protokoll.txt neben dem Bericht – je Testmethode eine Zeile und die Lebenszeichen; ihre Änderungszeit ist die letzte
    Meldung des Arbeiters."""
    return os.path.join(os.path.dirname(bericht), "protokoll.txt")


LEBENSZEICHEN_S = 300                                     # A2386 (Marcel W2564): spätestens so lange nach der letzten Zeile ein Lebenszeichen
LEBT = "lebt:"


GNADENFRIST_S = 300                                       # A2386: so lange wird nach einem fehlenden Lebenszeichen noch gewartet


def _umgebung_s(umgebung):
    """Sekunden aus der Umgebung (Zeitraffer), 0 wenn nicht gesetzt oder nicht lesbar."""
    try:
        return max(float(os.environ.get(umgebung) or 0), 0)
    except ValueError:
        return 0


def _sekunden(umgebung, schluessel, vorgabe):
    """Zeitraffer aus der Umgebung (Sekunden), sonst die PC-Einstellung (Minuten, Einstellungen › Läufe), sonst die Vorgabe."""
    s = _umgebung_s(umgebung)
    if s > 0:
        return s
    try:
        from . import einstellungen
        return float(einstellungen.wert(schluessel)) * 60
    except Exception:                                     # noqa: BLE001 – ohne lesbare Einstellung gilt die Vorgabe
        return vorgabe


def lebenszeichen_s():
    """Sekunden bis zum fälligen Lebenszeichen: AMW_LEBENSZEICHEN_S (Zeitraffer in Tests), sonst lauf_lebenszeichen_min (Vorgabe 5)."""
    return _sekunden("AMW_LEBENSZEICHEN_S", "lauf_lebenszeichen_min", LEBENSZEICHEN_S)


def gnadenfrist_s():
    """Sekunden Gnadenfrist nach dem fehlenden Lebenszeichen: AMW_GNADENFRIST_S, sonst lauf_gnadenfrist_min (Vorgabe 5). Steht nur
    AMW_LEBENSZEICHEN_S (Zeitraffer), gilt die Gnadenfrist gleich lang – sonst träfe ein Zeitraffer von Sekunden auf Minuten Gnade."""
    if not os.environ.get("AMW_GNADENFRIST_S") and _umgebung_s("AMW_LEBENSZEICHEN_S"):
        return lebenszeichen_s()
    return _sekunden("AMW_GNADENFRIST_S", "lauf_gnadenfrist_min", GNADENFRIST_S)


def stille_grenze():
    """Sekunden ohne jede Zeile im Protokoll, dann gilt ein Arbeiter als hängend (A2386: Lebenszeichen + Gnadenfrist, Vorgabe 10 min)."""
    return lebenszeichen_s() + gnadenfrist_s()


class _Leben:
    """A2386: Protokoll eines Arbeiters. Je Testmethode eine Zeile; ein Faden schreibt schon nach halbem `takt` (fällig nach `takt`)
    „lebt: Modul Methode N s“ – auch in langen Methoden. Steht der ganze Prozess (hält den Interpreter fest), kommt nichts mehr."""

    def __init__(self, datei, stand, takt):
        import threading
        self.datei, self.stand, self.takt = datei, stand, takt
        self.modul, self.test, self.seit = "", "", time.monotonic()
        self.letzte = time.monotonic()
        self.sperre = threading.Lock()
        self.halt = threading.Event()                     # A2393: wird nur zum Beenden gesetzt; wait(…) ist die Pause
        threading.Thread(target=self._wachen, daemon=True).start()

    def _schreiben(self, text):
        try:
            with open(self.datei, "a", encoding="utf-8") as f:
                f.write(f"{time.strftime('%H:%M:%S')} {text}\n")
        except OSError:
            pass                                          # Protokoll ist Zusatz – der Test läuft trotzdem
        self.letzte = time.monotonic()

    def zeile(self, modul, test=""):
        with self.sperre:
            self.modul, self.test, self.seit = modul, test, time.monotonic()
            _stand_schreiben(self.stand, modul, test)
            self._schreiben(f"{modul} {test}".rstrip())

    def _wachen(self):
        while not self.halt.wait(min(1.0, self.takt / 10)):   # A2393 (L5406): kein time.sleep – ersetzt ein Test es, drehte der Faden
            with self.sperre:                             # schon nach halbem Takt: unter Last kommt es trotzdem vor der Fälligkeit (L5317)
                if time.monotonic() - self.letzte >= self.takt / 2:
                    self._schreiben(f"{LEBT} {self.modul} {self.test or 'beim Laden'} {time.monotonic() - self.seit:.0f} s")


def _stand_schreiben(datei, modul, test=""):
    try:
        with open(datei, "w", encoding="utf-8") as f:
            f.write(f"{modul}\t{test}\n")
    except OSError:
        pass                                              # Lebenszeichen ist Zusatz – der Test läuft trotzdem


def _json_ersetzen(datei, daten):
    tmp = datei + ".neu"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(daten, f)
    os.replace(tmp, datei)


def arbeiter(namen, bericht):
    """Läuft im eigenen Prozess: die Module nacheinander, je Modul die Dauer. Der Bericht (JSON) steht nach jedem Modul
    aktuell auf der Platte – wird der Prozess ohne Lebenszeichen beendet, zählt, was schon fertig war."""
    sys.path.insert(0, os.path.abspath(TESTS))
    stand, fortschritt = _dateien(bericht)
    modul = [""]
    leben = _Leben(_protokoll_datei(bericht), stand, lebenszeichen_s())

    class Ergebnis(unittest.TextTestResult):
        def startTest(self, test):                        # A2386: je Testmethode eine Zeile im Protokoll
            leben.zeile(modul[0], test.id())
            super().startTest(test)

    loader = unittest.TestLoader()
    runner = unittest.TextTestRunner(stream=sys.stdout, verbosity=1, resultclass=typing.cast(typing.Any, Ergebnis))
    summe = {**{k: 0 for k in ZAEHLER}, "dauer": {}, "module": {}}
    for name in namen:
        modul[0] = name
        leben.zeile(name)
        t0 = time.monotonic()
        vorher = {k: summe[k] for k in ZAEHLER}
        try:
            suite = loader.loadTestsFromName(name)
        except Exception as e:                            # noqa: BLE001 – Modul lädt nicht (z. B. Syntaxfehler): ein Fehler, wie discover
            print("=" * 70 + f"\nERROR: {name} (Modul lädt nicht)\n" + "-" * 70 + f"\n{type(e).__name__}: {e}\n", flush=True)
            summe["errors"] += 1
            summe["ran"] += 1
        else:
            r = runner.run(suite)
            summe["ran"] += r.testsRun
            summe["failures"] += len(r.failures)
            summe["errors"] += len(r.errors)
            summe["skipped"] += len(r.skipped)
            summe["expected_failures"] += len(r.expectedFailures)
            summe["unexpected_successes"] += len(r.unexpectedSuccesses)
        summe["dauer"][name] = time.monotonic() - t0
        sys.stdout.flush()
        rot = any(summe[k] > vorher[k] for k in ("failures", "errors", "unexpected_successes"))
        summe["module"][name] = {k: summe[k] - vorher[k] for k in ZAEHLER}     # A2279: je Modul – eine Wiederholung ersetzt sie
        _json_ersetzen(bericht, summe)
        with open(fortschritt, "a", encoding="utf-8") as f:
            f.write(json.dumps({"modul": name, "dauer": round(summe["dauer"][name], 1), "rot": rot}) + "\n")
    _json_ersetzen(bericht, summe)
    return 0 if not (summe["failures"] or summe["errors"] or summe["unexpected_successes"]) else 1


# --- Steuerung -----------------------------------------------------------------------------------------------------------------

KEIN_LEBEN = "Kein Lebenszeichen"                         # A2386: ersetzt „Zeitgrenze“ (ohne neuen Test) in Ausgabe und Bericht
RESERVE_S = 45                                          # vor dem Ende der Frist: Zeit zum Aufschreiben und Beenden
SCHAU_S = 0.5


def prozesse():
    """Prozesse dieses Laufs – Umgebung AMW_TESTPROZESSE (Projekt-Einstellung gesamtlauf_prozesse), sonst aus dem Rechner (A2441)."""
    try:
        n = int(os.environ.get("AMW_TESTPROZESSE") or 0)
    except ValueError:
        n = 0
    return n if n >= 1 else _vom_rechner("prozesse")


def aufteilung():
    """A2445: (Prozesse, Browser-Spuren, aus dem Rechner?) dieses Laufs aus EINER Rechnung – getrennt gerechnet sähen beide einen
    anderen Stand der Belegung (L5755: 11 Prozesse nach 2 belegten, 3 Spuren nach 3 belegten – zusammen über den freien Kernen).
    Ausdrücklich gesetzte Zahlen (AMW_TESTPROZESSE, AMW_BROWSER_SPUREN) gelten."""
    def zahl(k):
        try:
            return max(0, int(os.environ.get(k) or 0))
        except ValueError:
            return 0
    n, spuren = zahl("AMW_TESTPROZESSE"), zahl("AMW_BROWSER_SPUREN")
    if n and spuren:
        return n, spuren, False
    _vom_rechner("prozesse")
    return n or RECHNER["prozesse"], spuren or RECHNER["browser"], not n


def _zeit(s):
    """„10 min“ bzw. „3 s“ (Zeitraffer) für Kopf- und Meldezeilen."""
    return f"{s / 60:g} min" if s >= 60 else f"{s:g} s"


def lauf_ende():
    """Ende der Frist des Laufs (time.time()-Sekunden) aus AMW_LAUF_ENDE, sonst None."""
    try:
        e = float(os.environ.get("AMW_LAUF_ENDE") or 0)
    except ValueError:
        return None
    return e or None


def ergebnis_zeile(s):
    teile = [f"{k}={s[k]}" for k in ("failures", "errors") if s[k]]
    teile += [f"{k}={s[k]}" for k in ("skipped",) if s[k]]
    teile += [f"expected failures={s['expected_failures']}"] if s["expected_failures"] else []
    teile += [f"unexpected successes={s['unexpected_successes']}"] if s["unexpected_successes"] else []
    rot = s["failures"] or s["errors"] or s["unexpected_successes"]
    return ("FAILED" if rot else "OK") + (f" ({', '.join(teile)})" if teile else "")


def _beenden(proc):
    """Nur den eigenen Arbeiter samt seinen Kindern (Edge, php -S) beenden – nie fremde Prozesse (KR14)."""
    if proc.poll() is not None:
        return
    if os.name == "nt":
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)], capture_output=True,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    else:
        import signal
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except OSError:
            proc.kill()
    try:
        proc.wait(timeout=30)
    except subprocess.TimeoutExpired:
        pass


class _Steuerung:
    def __init__(self, wurzel, aus, browser, gesamt):
        self.wurzel, self.aus, self.browser, self.gesamt = wurzel, aus, browser, gesamt
        self.basis = tempfile.mkdtemp(prefix="gl-")        # kurz und neutral: Tests suchen Texte wie „amw-test“ in Pfaden
        self.summe = {k: 0 for k in ZAEHLER}
        self.dauern, self.berichte, self.fertig, self.laufend = {}, [], 0, []
        self.je_modul, self.rote = {}, []                  # A2279: Zähler je Modul und die roten Module (Reihenfolge des Endes)
        self.offen = []                                    # A2459: an der Zeitgrenze des Kurztests nicht gelaufen
        self.leben_s, self.grenze_s = lebenszeichen_s(), stille_grenze()   # A2386: Lebenszeichen fällig nach leben_s, Abbruch nach grenze_s
        self.zuletzt = time.time()                         # letzte eigene Zeile in der Ausgabe – spätestens nach einem Takt eine neue

    def _sagen(self, text):
        print(text, file=self.aus, flush=True)
        self.zuletzt = time.time()

    def _rot(self, modul, zaehler=None):
        if modul and modul not in self.rote:
            self.rote.append(modul)
        if modul and zaehler is not None:
            self.je_modul[modul] = {**{k: 0 for k in ZAEHLER}, **zaehler}

    def starten(self, nr, namen, versuch=0):
        ordner = os.path.join(self.basis, f"p{nr}" + (f"-{versuch}" if versuch else ""))
        os.makedirs(os.path.join(ordner, "tmp"))
        liste, bericht, log = (os.path.join(ordner, x) for x in ("module.json", "bericht.json", "ausgabe.txt"))
        with open(liste, "w", encoding="utf-8") as f:
            json.dump(namen, f)
        env = {k: v for k, v in os.environ.items() if k not in ("AMW_DB", "AMW_AGENT", "AMW_PROJEKT", NUR_MODULE)}   # P1273: die Liste gilt nur dem Lauf
        env.update(TMP=os.path.join(ordner, "tmp"), TEMP=os.path.join(ordner, "tmp"), TMPDIR=os.path.join(ordner, "tmp"),
                   PYTHONIOENCODING="utf-8", AMW_LEBENSZEICHEN_S=f"{self.leben_s:g}")
        logf = open(log, "w", encoding="utf-8", errors="replace")
        browser = (nr == 0 and bool(self.browser)) or nr == "r"      # A2279: die Wiederholung rechnet allein – normale Priorität
        # kein PYTHONPATH: Tests, die selbst Python in einem anderen Repo starten, fänden sonst dieses Paket tests (test_abnahme).
        # -u (A2051): die Ausgabe steht sofort in der Datei – auch wenn der Arbeiter ohne Lebenszeichen beendet wird
        p = subprocess.Popen([sys.executable, "-u", "-X", "utf8", "-c", START.format(PAKET_WURZEL), "--arbeiter", liste, bericht],
                             cwd=self.wurzel, env=env, stdout=logf, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)
                             | (0 if browser or set(namen) & self.browser       # A2324: jeder Prozess mit Browser-Tests
                                else getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0)),
                             start_new_session=os.name != "nt")
        # Browser-Tests warten auf Zeichnen und Zeitgeber – unter Volllast wackeln sie; die anderen Prozesse treten zurück
        stand, fortschritt = _dateien(bericht)
        self.laufend.append({"nr": nr, "namen": namen, "proc": p, "log": log, "logf": logf, "bericht": bericht, "stand": stand,
                             "fortschritt": fortschritt, "gelesen": 0, "erledigt": [], "start": time.time(), "versuch": versuch,
                             "protokoll": _protokoll_datei(bericht), "p_gelesen": 0, "gnade": False})

    def _protokoll(self, w):
        """A2386: neue Zeilen im Protokoll des Arbeiters; seine Lebenszeichen („lebt: …“) gehen in die Ausgabe des Laufs."""
        try:
            with open(w["protokoll"], encoding="utf-8", errors="replace") as f:
                f.seek(w["p_gelesen"])
                neu = f.read()
        except OSError:
            return
        ganz = neu[:neu.rfind("\n") + 1]
        w["p_gelesen"] += len(ganz.encode("utf-8"))
        if ganz:
            w["gnade"] = False
        for z in ganz.splitlines():
            zeit, _, rest = z.partition(" ")
            if rest.startswith(LEBT):
                self._sagen(f"· {LEBT} p{w['nr']} {rest[len(LEBT):].strip()} ({zeit})")

    @staticmethod
    def _letzte_zeilen(w, n=15):
        try:
            with open(w["protokoll"], encoding="utf-8", errors="replace") as f:
                return "".join(f.readlines()[-n:])
        except OSError:
            return ""

    def _fortschritt(self, w):
        try:
            with open(w["fortschritt"], encoding="utf-8") as f:
                f.seek(w["gelesen"])
                neu = f.read()
        except OSError:
            return
        ganz = neu[:neu.rfind("\n") + 1]                   # nur ganze Zeilen
        w["gelesen"] += len(ganz.encode("utf-8"))
        for z in ganz.splitlines():
            try:
                d = json.loads(z)
            except ValueError:
                continue
            self.fertig += 1
            w["erledigt"].append(d["modul"])
            if d.get("rot"):
                self._rot(d["modul"])
            self._sagen(f"[{self.fertig}/{self.gesamt}] {d['modul']} {'ROT' if d.get('rot') else 'ok'} {d.get('dauer', 0):.1f}s (p{w['nr']})")

    @staticmethod
    def _stand(w):
        """(Modul, Test, Sekunden still) des Arbeiters – still: seit der letzten Zeile in seinem Protokoll (A2386)."""
        try:
            with open(w["stand"], encoding="utf-8") as f:
                modul, _, test = f.read().strip().partition("\t")
        except OSError:
            modul, test = (w["namen"][0] if w["namen"] else ""), ""
        try:
            seit = os.path.getmtime(w["protokoll"])
        except (OSError, KeyError):
            seit = w["start"]
        return modul, test, time.time() - max(seit, w["start"])

    @staticmethod
    def _text(w):
        try:
            with open(w["log"], encoding="utf-8", errors="replace") as f:
                return f.read()
        except OSError:
            return ""

    def _zaehlen(self, w):
        """Bericht des Arbeiters (auch unvollständig) in die Summe; Fehlerblöcke merken. False: kein Bericht da."""
        try:
            with open(w["bericht"], encoding="utf-8") as f:
                b = json.load(f)
        except (OSError, ValueError):
            return False
        for k in ZAEHLER:
            self.summe[k] += b[k]
        self.dauern.update(b["dauer"])
        self.je_modul.update(b.get("module") or {})
        if b["failures"] or b["errors"] or b["unexpected_successes"]:   # die Fehlerberichte (=== FAIL/ERROR …) wie unittest
            self.berichte.append(f"\n=== Prozess {w['nr']}: {ergebnis_zeile(b)}\n" + "\n".join(_berichte(self._text(w))))
        return True

    def abschliessen(self, w):
        w["logf"].close()
        self._fortschritt(w)
        if not self._zaehlen(w) and w["namen"]:              # der Prozess starb ohne Bericht: zählt als Fehler, Ausgabe zeigen
            self.summe["errors"] += 1
            offen = [m for m in w["namen"] if m not in w["erledigt"]] or list(w["namen"])
            for i, m in enumerate(offen):                    # A2279: der Fehler gehört dem ersten offenen Modul, alle offenen wiederholen
                self._rot(m, {"errors": 1} if i == 0 else None)
            self.berichte.append(f"\n=== Prozess {w['nr']} endete ohne Bericht (rc {w['proc'].returncode}) – Module: "
                                 f"{', '.join(w['namen'])}\n{self._text(w)[-20000:]}")

    def abbrechen(self, w, warum):
        """Arbeiter beenden (eigener Prozess samt Kindern), das laufende Modul als rot mit Testmethode und bisheriger Ausgabe.
        Rückgabe: die Module, die danach noch dran gewesen wären."""
        modul, test, still = self._stand(w)
        _beenden(w["proc"])
        w["logf"].close()
        self._fortschritt(w)
        self._zaehlen(w)
        self.summe["errors"] += 1
        self.summe["ran"] += 1
        self._rot(modul, {"errors": 1, "ran": 1})          # A2279: auch ein Modul ohne Lebenszeichen wird wiederholt
        self.berichte.append("=" * 70 + f"\nERROR: {test or modul} ({warum}: Prozess p{w['nr']} seit {still:.0f} s still – beendet)\n"
                             + "-" * 70 + f"\nModul {modul}. Letzte Zeilen des Protokolls:\n{self._letzte_zeilen(w)}"
                             + f"Bisherige Ausgabe des Arbeiters:\n{self._text(w)[-8000:]}\n")
        rest = [m for m in w["namen"] if m not in w["erledigt"] and m != modul]
        return modul, test, still, rest

    def runde(self, grenze_s=None):
        """A2386: Ein Arbeiter, der lebt, läuft weiter – egal wie lange. Fehlt das fällige Lebenszeichen (leben_s ohne Zeile), steht
        einmal die Gnadenfrist in der Ausgabe; erst nach grenze_s (Lebenszeichen + Gnadenfrist) ohne jede Zeile wird er beendet."""
        grenze_s = grenze_s or self.grenze_s
        leben_s = min(self.leben_s, grenze_s)
        for w in list(self.laufend):
            self._fortschritt(w)
            self._protokoll(w)
            if w["proc"].poll() is not None:
                self.laufend.remove(w)
                self.abschliessen(w)
                continue
            modul, test, still = self._stand(w)
            if still > grenze_s:
                self.laufend.remove(w)
                modul, test, still, rest = self.abbrechen(w, KEIN_LEBEN)
                self._sagen(f"!! {KEIN_LEBEN}: {modul} ({test or 'beim Laden'}) in p{w['nr']} seit {still:.0f} s still, Gnadenfrist um"
                            " – Prozess beendet" + (f", weiter mit {len(rest)} Modulen" if rest else ""))
                if rest:
                    self.starten(w["nr"], rest, w["versuch"] + 1)
            elif still > leben_s and not w["gnade"]:
                w["gnade"] = True
                self._sagen(f"?? Gnadenfrist: p{w['nr']} {test or modul} – fälliges Lebenszeichen fehlt (seit {still:.0f} s keine Zeile),"
                            f" Abbruch nach {_zeit(grenze_s)} Stille")
        if self.laufend and time.time() - self.zuletzt >= leben_s:   # die Ausgabe des Laufs bleibt nie länger still
            stand = [self._stand(w) for w in self.laufend]
            self._sagen(f"· {LEBT} " + ", ".join(f"p{w['nr']} {t or m}" for w, (m, t, _) in zip(self.laufend, stand)))

    def frist(self):
        """Kurz vor dem Ende der Frist: je Arbeiter festhalten, was gerade läuft, dann alle beenden."""
        print(f"\n=== Frist erreicht – Stand der Arbeiter ({len(self.laufend)} laufen noch)", file=self.aus, flush=True)
        for w in list(self.laufend):
            self.laufend.remove(w)
            modul, test, still, rest = self.abbrechen(w, "Frist")
            print(f"Läuft gerade: p{w['nr']} {modul} · {test or 'beim Laden'} (still seit {still:.0f} s)"
                  + (f" – danach noch {len(rest)} Module" if rest else ""), file=self.aus, flush=True)

    def zeitgrenze(self):
        """A2459 (B3000): Kurztest an seiner harten Grenze – alle Arbeiter beenden, was fertig war, zählt; die nicht fertigen Module
        sind kein Fehler, sie stehen in self.offen und laufen im Nachtlauf."""
        for w in list(self.laufend):
            self.laufend.remove(w)
            _beenden(w["proc"])
            w["logf"].close()
            self._fortschritt(w)
            self._zaehlen(w)
            self.offen += [m for m in w["namen"] if m not in w["erledigt"] and m not in self.offen]


RC_BAUM = 3
RC_OFFEN = 4                                              # A3017: Kurztest – ein direktes Modul blieb an der Zeitgrenze offen
AUSGENOMMEN = ("daten/",)                                 # Daten der AMW im Baum zählen nicht als Änderung


def baum_stand(wurzel="."):
    """(HEAD, {Pfad: (Kennung, Größe, Zeit)}) der geänderten und neuen Dateien – oder None ohne Git."""
    def git(*a):
        r = subprocess.run(["git", "-C", wurzel, *a], capture_output=True, text=True, encoding="utf-8", errors="replace",
                           stdin=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), timeout=120)
        return r.stdout if r.returncode == 0 else None
    try:
        kopf = git("rev-parse", "HEAD")
        status = git("status", "--porcelain", "-uall", "-z")
    except (OSError, subprocess.SubprocessError):
        return None
    if kopf is None or status is None:
        return None
    dateien = {}
    for eintrag in status.split("\0"):
        if len(eintrag) < 4:
            continue
        pfad = eintrag[3:]
        if pfad.startswith(AUSGENOMMEN):
            continue
        try:
            st = os.stat(os.path.join(wurzel, pfad))
            dateien[pfad] = (eintrag[:2], st.st_size, st.st_mtime_ns)
        except OSError:
            dateien[pfad] = (eintrag[:2], None, None)
    return kopf.strip(), dateien


def baum_unterschied(vorher, nachher):
    """Was sich zwischen zwei baum_stand geändert hat: [Text] (leer = gleich)."""
    if vorher is None or nachher is None:
        return []
    aus = [f"HEAD {vorher[0][:8]} → {nachher[0][:8]}"] if vorher[0] != nachher[0] else []
    for pfad in sorted(set(vorher[1]) | set(nachher[1])):
        if vorher[1].get(pfad) != nachher[1].get(pfad):
            aus.append(pfad)
    return aus


WACKELT = "~~ wackelt:"                                   # A2279: Zeile je Modul, das erst rot, bei der Wiederholung grün war


def wiederholen(s, warten):
    """A2279 (Marcel 00:42, Lead F5419 A): die roten Module des ersten Durchgangs einmal im selben Lauf, nacheinander in einem
    Prozess. Ihre Zähler aus dem ersten Durchgang fallen weg, die der Wiederholung zählen – grün bei der Wiederholung heißt
    „wackelt“, rot bleibt rot. Die Fehlerberichte beider Durchgänge bleiben stehen. Rückgabe (Frist erreicht, [wackelnde Module])."""
    rote, erst, berichte = list(s.rote), dict(s.summe), s.berichte
    alt = {m: s.je_modul.get(m) or {} for m in rote}
    s.summe, s.berichte, s.rote = {k: 0 for k in ZAEHLER}, [], []
    s.gesamt += len(rote)
    print(f"=== Wiederholung: {len(rote)} rote{'s' if len(rote) == 1 else ''} Modul{'e' if len(rote) != 1 else ''} einmal im selben Lauf:"
          f" {', '.join(rote)}", file=s.aus, flush=True)
    s.starten("r", rote)
    frist = warten()
    offen = set(s.offen) & set(rote)                      # A2459: an der Zeitgrenze nicht wiederholt – bleibt rot wie im ersten Durchgang
    noch = set(s.rote) | offen
    zweite = s.summe
    s.summe = {k: erst[k] - sum(alt[m].get(k, 0) for m in rote if m not in offen) + zweite[k] for k in ZAEHLER}
    s.berichte = ([f"\n=== Erster Durchgang (die roten Module liefen danach noch einmal: {', '.join(rote)})"] + berichte
                  + ([f"\n=== Wiederholung – noch rot: {', '.join(m for m in rote if m in noch)}"] + s.berichte if s.berichte else []))
    s.rote = [m for m in rote if m in noch]
    return frist, ([] if frist else [m for m in rote if m not in noch])


def wackler(text):
    """A2279: die Module, die in diesem Lauf wackelten (Zeilen „~~ wackelt: modul …“ der Ausgabe) – für Meldungen."""
    return [z[len(WACKELT):].split()[0] for z in (text or "").splitlines() if z.startswith(WACKELT) and z[len(WACKELT):].split()]


def steuern(n=None, wurzel=".", aus=sys.stdout, dauer_datei=None, grenze_s=None, ende=None, leben_s=None, kurz=None, kurz_dateien=None):
    t0 = time.monotonic()
    baum = baum_stand(wurzel)                             # A2055
    dauer_datei = dauer_datei or DAUER_DATEI
    # A2386: Lebenszeichen fällig nach leben_s, Abbruch nach grenze_s Stille; nur grenze_s angegeben (Tests): je die Hälfte
    leben_s = leben_s or (grenze_s / 2 if grenze_s else lebenszeichen_s())
    grenze_s = grenze_s or leben_s + gnadenfrist_s()
    ende = ende if ende is not None else lauf_ende()
    mods = module(wurzel)
    browser = {name for name, p in mods if ist_browser(p)}
    klick_zeile = ""
    basis = (os.environ.get(KLICK_BASIS) or "").strip()
    liste = [x.strip() for x in (os.environ.get(KLICK_DATEIEN) or "").split(";") if x.strip()]
    rot = sorted({x.strip() for x in (os.environ.get(KLICK_ROT) or "").split(",") if x.strip()} & browser) if basis else []
    art, kurz_zeile, zuletzt, kurz_ende, direkt, lang_zeile = "Gesamtlauf", "", [], None, set(), ""
    if kurz or kurz_dateien:                              # A2440: Kurztest – nur die Module dieser Änderung
        art, basis, liste = "Kurztest", "", []
        budget = kurz_budget_s()
        kurz_ende = time.time() + budget                  # A2459 (B3000): harte Grenze – Abbruch statt Überziehen
        grenze = f" · harte Grenze {_zeit(budget)}: was dann nicht fertig ist, läuft im Nachtlauf"
        g = list(kurz_dateien) if kurz_dateien else geaendert_seit(kurz, wurzel)
        if g is None:
            ohne = len(browser)
            mods, browser = [x for x in mods if x[0] not in browser], set()
            kurz_zeile = (f"Kurztest: Basis {kurz} nicht lesbar – alle {len(mods)} Module ohne Browser laufen"
                          f" ({ohne} Browser-Module erst im Nachtlauf){grenze}")
        else:
            n = n or prozesse()                           # A2443: das Budget gilt für die Prozesse dieses Laufs
            diff = funktion_diff(kurz, wurzel, kurz_dateien)   # A2865: Tests der geänderten Funktionen laufen mit
            lang: list[str] = []                          # A3035: direkte Module, allein zu lang für den Kurztest
            d, fueller, weg = kurz_teile(g, wurzel, dauern_lesen(dauer_datei), budget, n, diff=diff, zu_lang=lang)
            direkt, namen = set(d), set(d) | set(fueller)
            lang_zeile = kurz_zu_lang_zeile(lang, dauern_lesen(dauer_datei))
            vorher = len(mods)
            mods, kurz_zeile = kurz_reihenfolge([x for x in mods if x[0] in namen], dauern_lesen(dauer_datei), browser)
            nb = len(set(weg) & browser)
            nl = len(set(weg) - browser - set(lang))      # A3035: die zu langen nennt ihre eigene Zeile
            browser &= namen                              # leer: kurz_plan nimmt keine Browser-Module (A2459)
            zuletzt = [x[0] for x in mods if x[0] in browser]
            kurz_zeile = (f"Kurztest: {len(mods)} von {vorher} Modulen ({'Basis ' + kurz if kurz else 'Dateien'}, {len(g)} Dateien"
                          f" geändert) · {kurz_zeile}"
                          + (f" · {nb} Browser-Module erst im Nachtlauf" if nb else "")
                          + (f" · Budget {budget // 60} min auf {n} Prozessen: {nl} Module erst im Nachtlauf (Volltest)"
                             if nl else "") + grenze)
    if (basis or liste) and browser:                      # A2360: Klick-Tests nur für die geänderten Bereiche
        stand = []
        g = liste or geaendert_seit(basis, wurzel, direkt=bool(os.environ.get(KLICK_ROT)), stand=stand)
        basis = basis or "Paket"
        namen, grund = (klick_auswahl(g, wurzel, vorher=stand_lesen(stand[0], wurzel) if stand else None) if g is not None
                        else (None, f"Basis {basis} nicht lesbar"))
        if namen is None:
            klick_zeile = f"Klick-Tests alle (Basis {basis[:12]}): {grund}"
        else:
            namen |= set(rot)                             # nach rotem Lauf: die roten Klick-Module laufen wieder
            weg = sorted(browser - namen)
            klick_zeile = (f"Klick-Tests nur für geänderte Bereiche: {len(namen & browser)} von {len(browser)} (Basis {basis[:12]},"
                           f" {len(g or [])} Dateien geändert)" + (f" · rot im letzten Lauf: {', '.join(rot)}" if rot else "")
                           + (f" – nicht gelaufen: {', '.join(weg)}" if weg else ""))
            mods = [x for x in mods if x[0] not in weg]
            browser &= namen
    zuerst = [name for name, _ in mods if name in WAECHTER and name not in browser]
    vom_rechner = False
    if n:
        gruppen = verteilen([x for x in mods if x[0] not in zuerst], n, dauern_lesen(dauer_datei), browser)
    else:
        m, spuren, vom_rechner = aufteilung()                                   # A2445: eine Rechnung für beide Zahlen
        gruppen = verteilen([x for x in mods if x[0] not in zuerst], m, dauern_lesen(dauer_datei), browser, spuren=spuren)
    if direkt:                                            # A3017: je Prozess die direkten Module vor den Füllern – die Zeitgrenze
        gruppen = [[x for x in g if x in direkt] + [x for x in g if x not in direkt] for g in gruppen]   # trifft nur Füller
    if zuletzt and "zuletzt" in kurz_zeile:              # A2440: je Prozess die Browser-Module in der Kurztest-Reihenfolge ans Ende
        rang = {name: i for i, name in enumerate(zuletzt)}
        gruppen = [[x for x in g if x not in rang] + sorted((x for x in g if x in rang), key=lambda x: rang[x]) for g in gruppen]
    s = _Steuerung(wurzel, aus, browser, len(mods))
    s.leben_s, s.grenze_s = leben_s, grenze_s
    if kurz_zeile:
        print(kurz_zeile, file=aus, flush=True)
    if lang_zeile:                                        # A3035: eigene Zeile im Kopf
        print(lang_zeile, file=aus, flush=True)
    print(f"{art} parallel: {len(mods)} Module auf {len(gruppen)} Prozesse"
          + (rechner_text() if vom_rechner else "")
          + (f" (Browser-Tests: {len(browser)} Module in {sum(1 for g in gruppen if set(g) & browser)} Prozessen)" if browser else "")
          + (f" · Wächter zuerst: {len(zuerst)} Module" if zuerst else "") + f" · Abbruch nach {_zeit(grenze_s)} ohne Lebenszeichen"
          f" (Lebenszeichen spätestens {_zeit(leben_s)} nach der letzten Zeile, dann {_zeit(grenze_s - leben_s)} Gnadenfrist)", file=aus, flush=True)
    if klick_zeile:
        print(klick_zeile, file=aus, flush=True)

    def warten():
        while s.laufend:
            if ende and time.time() >= ende - RESERVE_S:
                s.frist()
                return True
            if kurz_ende and time.time() >= kurz_ende - KURZ_RESERVE_S:   # A2459: Kurztest an seiner harten Grenze
                s.zeitgrenze()
                return False
            time.sleep(SCHAU_S)
            s.runde(grenze_s)
        return False
    frist = False
    if zuerst:                                            # A2103
        s.starten("w", zuerst)
        frist = warten()
    rot = bool(s.summe["failures"] or s.summe["errors"] or s.summe["unexpected_successes"])
    if rot and not frist:
        print(f"!! Wächter rot – {art} nach {time.monotonic() - t0:.0f} s abgebrochen, {sum(len(g) for g in gruppen)} Module nicht gelaufen", file=aus, flush=True)
    wackler = []
    if not rot and not frist and s.offen:                 # A2459: schon die Wächter füllten die Zeit
        s.offen += [m for g in gruppen for m in g]
    elif not rot and not frist:
        for i, namen in enumerate(gruppen):
            s.starten(i, namen)
        frist = warten()
        if s.rote and not frist and not s.offen:          # A2279: jedes rote Modul einmal im selben Lauf, nacheinander
            frist, wackler = wiederholen(s, warten)
    for b in s.berichte:
        print(b, file=aus)
    if s.offen:                                           # A2459: nie stilles Weglassen – die Zahl und die Namen stehen da
        print(f"\n!! Zeitgrenze {_zeit(kurz_budget_s())} erreicht – {len(s.offen)} Module nicht gelaufen, erst im Nachtlauf:"
              f" {', '.join(s.offen)}", file=aus, flush=True)
    offen_direkt = [m for m in s.offen if m in direkt]
    if offen_direkt:                                      # A3017: was die Änderung braucht, lief nicht – nicht grün
        print(f"!! {ZEITGRENZE_DIREKT}: {len(offen_direkt)} – {', '.join(offen_direkt)}", file=aus, flush=True)
    dauern_schreiben(s.dauern, dauer_datei)
    shutil.rmtree(s.basis, ignore_errors=True)
    print("-" * 70, file=aus)
    geaendert = baum_unterschied(baum, baum_stand(wurzel))
    if geaendert:                                         # A2055: der geprüfte Stand ist nicht mehr der, der im Baum liegt
        print(f"!! Baum während des Laufs geändert: {', '.join(geaendert[:20])}" + (f" … und {len(geaendert) - 20} weitere"
              if len(geaendert) > 20 else "") + " – dieser Lauf gilt nicht als Beleg", file=aus)
    for m in wackler:
        print(f"{WACKELT} {m} – im ersten Durchgang rot, bei der Wiederholung grün", file=aus)
    print(f"Ran {s.summe['ran']} tests in {time.monotonic() - t0:.3f}s\n", file=aus)
    zeile = ergebnis_zeile(s.summe)
    if geaendert:
        zeile = "FAILED (baum geaendert" + (", " + zeile.split("(", 1)[1] if "(" in zeile else ")")
    elif offen_direkt and zeile.startswith("OK"):
        zeile = f"FAILED (nicht gelaufen={len(offen_direkt)}" + (", " + zeile.split("(", 1)[1] if "(" in zeile else ")")
    print(zeile, file=aus, flush=True)
    if frist:
        return 124
    if geaendert:
        return RC_BAUM
    if s.summe["failures"] or s.summe["errors"] or s.summe["unexpected_successes"]:
        return 1
    return RC_OFFEN if offen_direkt else 0


def haenger(text):
    """Für die Meldung an den Lead (A2051): die Zeilen „Läuft gerade: …“ und „!! Kein Lebenszeichen: …“ (früher „!! Zeitgrenze:“)
    aus der Ausgabe, sonst die letzte Fortschrittszeile."""
    z = [x.strip() for x in text.splitlines() if x.startswith(("Läuft gerade:", f"!! {KEIN_LEBEN}:", "!! Zeitgrenze:"))]
    if z:
        return z
    f = [x.strip() for x in text.splitlines() if re.match(r"^\[\d+/\d+\] ", x)]
    return [f"zuletzt fertig: {f[-1]}"] if f else []


def _berichte(text):
    """Aus der Ausgabe eines Prozesses nur die Fehlerblöcke (von „=====“ + FAIL/ERROR bis zur nächsten Trennlinie „-----“ vor
    „Ran …“) – die Punktreihen und Zusammenfassungen je Modul fallen weg."""
    zeilen, aus, drin = text.splitlines(), [], False
    for i, z in enumerate(zeilen):
        if z.startswith("=" * 70) and i + 1 < len(zeilen) and re.match(r"^(FAIL|ERROR|UNEXPECTED SUCCESS):", zeilen[i + 1]):
            drin = True
        elif z.startswith("-" * 70) and i + 1 < len(zeilen) and zeilen[i + 1].startswith("Ran "):
            drin = False
        if drin:
            aus.append(z)
    return aus


class _Beide:
    """A3017: schreibt in zwei Ströme – Standardausgabe und Datei."""

    def __init__(self, *stroeme):
        self.stroeme = stroeme

    def write(self, text):
        for s in self.stroeme:
            s.write(text)
        return len(text)

    def flush(self):
        for s in self.stroeme:
            s.flush()


def main(argv=None):
    from . import sicherung
    os.environ.update(sicherung.ohne_anmeldung({}))       # A2976: alle Kindprozesse des Testlaufs ohne Anmeldeabfrage (eigener Prozess)
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["--arbeiter"]:
        with open(argv[1], encoding="utf-8") as f:
            namen = json.load(f)
        return arbeiter(namen, argv[2])
    if "--kurz" in argv:                                  # A2440: --kurz [--basis main] [--dateien a;b]
        def wert(k, vorgabe=None):
            return argv[argv.index(k) + 1] if k in argv and argv.index(k) + 1 < len(argv) else vorgabe
        dateien = [x.strip() for x in (wert("--dateien") or "").split(";") if x.strip()]
        datei = wert("--ausgabe")                         # A3017: die ganze Ausgabe auch in diese Datei (Vorprüfung, L<nr>.txt)
        if not datei:
            return steuern(kurz=None if dateien else wert("--basis", "main"), kurz_dateien=dateien or None)
        with open(datei, "w", encoding="utf-8", newline="\n") as f:
            return steuern(kurz=None if dateien else wert("--basis", "main"), kurz_dateien=dateien or None, aus=_Beide(sys.stdout, f))
    return steuern()


if __name__ == "__main__":
    sys.exit(main())
