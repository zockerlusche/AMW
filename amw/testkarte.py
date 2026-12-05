"""A2439 (B2993 Punkt 1, Zuarbeit für A2440): Datei → Tests-Karte – welche Testmodule prüfen eine geänderte Datei, und wie lange
brauchen sie im letzten Volltest. Nur Lesen, keine Befehle (die CLI und der Prüfbefehl kommen mit A2440).

tests_fuer(dateien) – Regeln, einfach und lieber zu viel als zu wenig:
  (a) das Testmodul importiert das Modul (from amw import x · from amw.x import … · import amw.x),
  (b) das Testmodul nennt die Datei per Name im Quelltext (z. B. „schema.sql“, „08-wissen.js“, „seite.html“),
  (c) die Wächter aus testlauf.WAECHTER immer,
  (d) Dateien der Workbench (Skripte, Stile, Texte, seite.html) → die Seitentests, die sie laden – dieselbe Auswahl wie die Klick-Tests
      im Gesamtlauf (testlauf.klick_auswahl); kann sie nicht eingrenzen (gemeinsamer Baustein), kommen alle Seitentests dazu;
      bei einem Skript zusätzlich die Tests, die eine seiner Funktionen aufrufen oder eine Klasse nutzen, die nur es setzt (der
      Leitstand hängt an der Seite „start“),
  dazu: eine geänderte Testdatei sich selbst, eine Hilfsdatei unter tests/ die Module, die sie laden.
dauer(module) – Sekunden aus dem letzten Volltest (daten/laeufe/L<nr>.txt, Zeilen „[n/m] modul ok 12.3s“); ein Modul ohne Messung
zählt OHNE_MESSUNG_S (vorsichtig, für die 5-Minuten-Grenze)."""
import os
import re

from . import testlauf

WURZEL = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OHNE_MESSUNG_S = 30.0
ZEILE = re.compile(r"^\[\d+/\d+\] (test_\w+) \S+ ([\d.]+)s\b", re.M)
VOLLTEST = re.compile(r"^# AMW L\d+ · [^·]+ · Gesamtlauf\b")
FUNKTION = re.compile(r"^(?:async\s+)?function\s+(\w+)", re.M)
KLASSE = re.compile(r"""class:\s*["']([^"']+)["']""")


def _lesen(pfad):
    try:
        with open(pfad, encoding="utf-8", errors="replace") as f:
            return f.read()
    except OSError:
        return ""


def _importiert(modul, text):
    """Lädt der Test-Quelltext das Modul amw.<modul>?"""
    m = re.escape(modul)
    if re.search(rf"^\s*(?:from amw\.{m}\b|import amw\.{m}\b)", text, re.M):
        return True
    listen = re.findall(r"^\s*from amw import \(([^)]*)\)", text, re.M) + re.findall(r"^\s*from amw import ([^(\n]+)$", text, re.M)
    return any(modul in {x.strip().split(" as ")[0].strip() for x in re.split(r"[,\n]", liste.split("#")[0])} for liste in listen)


def tests_fuer(dateien, wurzel=WURZEL, vorher=None):
    """Die Testmodule (sortiert, ohne Doppel), die diese geänderten Dateien prüfen. vorher(datei): Inhalt im Basis-Stand (für die
    geänderten Schlüssel einer Sprachdatei, wie testlauf.klick_auswahl) – ohne: die Seitentests aller Seiten, die Texte nutzen."""
    module = testlauf.module(wurzel)
    texte = {n: _lesen(p) for n, p in module}
    aus = set(testlauf.WAECHTER)                                                                                 # (c)
    workbench = []
    for d in sorted({x.replace("\\", "/") for x in dateien}):
        name = os.path.basename(d)
        if d.startswith("amw/") and d.endswith(".py") and d.count("/") == 1:                                   # (a)
            mod = name[:-3]
            aus |= {n for n, t in texte.items() if _importiert(mod, t)}
        if d.startswith("tests/") and d.endswith(".py"):
            if name[:-3] in texte:
                aus.add(name[:-3])                                                                              # die Testdatei selbst
            elif not name.startswith("test_"):
                aus |= {n for n, t in texte.items() if re.search(rf"\b{re.escape(name[:-3])}\b", t)}          # Hilfe: wer sie lädt
        aus |= {n for n, t in texte.items() if name and name in t}                                              # (b)
        if d.startswith(testlauf.WORKBENCH):
            workbench.append(d)
        if d.startswith(testlauf.SKRIPT) and d.endswith(".js"):                                                 # (d) auch: der Test ruft
            namen = {f for f in FUNKTION.findall(_lesen(os.path.join(wurzel, *d.split("/")))) if len(f) >= 6}   # eine Funktion der Datei
            if namen:                                                                                           # (Leitstand: Seite „start“,
                muster = re.compile(r"\b(?:%s)\b" % "|".join(map(re.escape, sorted(namen))))                    #  Datei 17-leitstand.js)
                aus |= {n for n, t in texte.items() if muster.search(t)}
            eigene = _klassen(wurzel, d)                                                                        # … oder eine Klasse, die nur
            if eigene:                                                                                          # diese Datei setzt (.ls-amw)
                muster = re.compile(r"\.(?:%s)(?![\w-])" % "|".join(map(re.escape, sorted(eigene))))
                aus |= {n for n, t in texte.items() if muster.search(t)}
    if workbench:                                                                                               # (d)
        namen = testlauf.klick_auswahl(workbench, wurzel, vorher)[0]
        if namen is None:
            namen = {n for n, p in module if testlauf.ist_browser(p)}
        aus |= set(namen)
    return sorted(aus)


def _klassen_in(text):
    return {k for wert in KLASSE.findall(text) for k in wert.split() if "-" in k and len(k) >= 5}


def _klassen(wurzel, datei):
    """CSS-Klassen, die nur diese Skriptdatei setzt (class: "…") – keine andere Datei unter skript/."""
    ordner = os.path.join(wurzel, *testlauf.SKRIPT.strip("/").split("/"))
    andere = set()
    for f in os.listdir(ordner) if os.path.isdir(ordner) else []:
        if f.endswith(".js") and testlauf.SKRIPT + f != datei:
            andere |= _klassen_in(_lesen(os.path.join(ordner, f)))
    return _klassen_in(_lesen(os.path.join(wurzel, *datei.split("/")))) - andere


def letzter_volltest(ordner=None):
    """Die Ausgabe des jüngsten Volltests (Kopfzeile „# AMW L<nr> · … · Gesamtlauf …“) – None, wenn es keinen gibt."""
    ordner = ordner or _laeufe()
    try:
        namen = [f for f in os.listdir(ordner) if re.fullmatch(r"L\d+\.txt", f)]
    except OSError:
        return None
    for f in sorted(namen, key=lambda x: int(x[1:-4]), reverse=True):
        pfad = os.path.join(ordner, f)
        try:
            with open(pfad, encoding="utf-8", errors="replace") as h:
                kopf = h.readline()
        except OSError:
            continue
        if VOLLTEST.match(kopf):
            return pfad
    return None


def zeiten(ordner=None):
    """{Modul: Sekunden} aus dem letzten Volltest."""
    pfad = letzter_volltest(ordner)
    return {m: float(s) for m, s in ZEILE.findall(_lesen(pfad))} if pfad else {}


def dauer(module, ordner=None):
    """Sekunden für diese Module nach dem letzten Volltest; ohne Messung OHNE_MESSUNG_S je Modul."""
    z = zeiten(ordner)
    return round(sum(z.get(m, OHNE_MESSUNG_S) for m in set(module)), 1)


def _laeufe():
    from . import db
    return os.path.join(os.path.dirname(db.db_pfad()), "laeufe")
