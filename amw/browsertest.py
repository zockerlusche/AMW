"""Startet ein Testmodul oder ein Befehl einen Browser (Edge)? Die EINE Erkennung (A2739) – für den parallelen Testlauf (amw.testlauf:
Kurztest, Nachtlauf, Spuren), die Warteschlange (betrieb.mit_browser: schwer, A2151) und den Lauf-Hook (amw.schwer: Seitentests nur über
die Schlange, KR16). Leicht: nur os und re, keine Datenbank, kein Prozess – der Hook prüft jeden Shell-Befehl vor dem Start.
"""
import os
import re

BROWSER = re.compile(r"test_aktualisieren import|tests\.rundgang|from tests import rundgang|\bmsedge\b|--headless")
IMPORT_TEST = re.compile(r"^\s*(?:from tests import ([\w ,]+)|from tests\.(test_\w+) import|import tests\.(test_\w+))", re.MULTILINE)

# A2354: Befehle, die Tests ausführen – nur dann zählen genannte Testmodule (unittest, pytest, testlauf, „python [-opt …] tests/…“)
_PY_OPT = r"(?:\s+-(?!m\b)\w+(?:\s+(?!tests[./\\])[^\s\-&|;]\S*)?)*"          # Optionen wie -X utf8, nicht -m (das nennt ein Modul)
FUEHRT_TESTS = re.compile(r"\bunittest\b|\bpytest\b|\btestlauf\b|\bpython\S*" + _PY_OPT + r"\s+(?:-m\s+)?tests[./\\]", re.I)


def lesen(pfad):
    try:
        with open(pfad, encoding="utf-8", errors="replace") as f:
            return f.read()
    except OSError:
        return ""


def ist_browser(pfad):
    """Startet das Modul einen Browser? Direkt (BROWSER) oder über ein importiertes Testmodul, das selbst einen startet – eine Ebene
    (A2355, CCamwTL #41586: test_leitstand_scroll erbt die Seite aus test_a2214_jetzt_seite und lief sonst im Kurztest mit)."""
    text = lesen(pfad)
    if BROWSER.search(text):
        return True
    ordner = os.path.dirname(pfad)
    for liste, von, imp in IMPORT_TEST.findall(text):
        namen = [n.split(" as ")[0].strip() for n in liste.split(",")] if liste else [von or imp]
        for n in namen:
            if n.startswith("test_"):
                t = lesen(os.path.join(ordner, n + ".py"))
                if t and BROWSER.search(t):
                    return True
    return False


def mit_browser(befehl, ordner=None):
    """A2151: rechnet dieser Befehl Browser-Tests (Edge)? Im Befehl selbst (BROWSER) oder in einem genannten Testmodul (tests.test_x,
    tests.test_x.Klasse, tests/test_x.py, test_x – auch mehrere) im Ordner des Laufs („cd <pfad> &&“ oder ordner)."""
    text = " ".join(map(str, befehl)) if isinstance(befehl, (list, tuple)) else str(befehl or "")
    if not text:
        return False
    if BROWSER.search(text):
        return True
    if not FUEHRT_TESTS.search(text):                 # A2354: pyright, node --check, git, grep … mit Testdateien führen keine Tests aus
        return False
    m = re.match(r'\s*cd\s+(?:/d\s+)?("?)([^"&]+?)\1\s*&&', text, re.I)
    wurzel = (m.group(2).strip() if m else ordner) or ordner
    if not wurzel:
        return False
    for name in sorted(set(re.findall(r"\b(test_\w+)", text))):
        pfad = os.path.join(wurzel, "tests", name + ".py")
        if os.path.isfile(pfad) and ist_browser(pfad):
            return True
    return False
