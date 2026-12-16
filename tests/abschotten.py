"""Tests arbeiten nie im echten Zugangs-Ordner des PCs.

Jede Testdatei importiert dieses Modul als Allererstes (tests/test_abschotten.py prüft das). Es setzt LOCALAPPDATA auf
einen leeren, eigenen Ordner – dort liegen bei der AMW Zugänge (Online-Speicher, Benachrichtigungen), Einstellungen des
PCs und Protokolle. So kann kein Test den echten Zugang lesen, überschreiben oder vom Zustand des PCs abhängen. Der
Ordner gilt für den ganzen Testlauf (auch für Kindprozesse) und wird am Ende gelöscht. Tests, die einen eigenen Ordner
brauchen, setzen LOCALAPPDATA weiter selbst.
"""
import atexit
import os
import shutil
import sys
import tempfile

if not os.environ.get("AMW_TEST_LOKAL"):
    ORDNER = tempfile.mkdtemp(prefix="amw-test-lokal-")
    os.makedirs(os.path.join(ORDNER, "amw"), exist_ok=True)
    os.environ["AMW_TEST_LOKAL"] = ORDNER
    os.environ["LOCALAPPDATA"] = ORDNER
    os.environ["AMW_CLAUDE_BASIS"] = os.path.join(ORDNER, "claude")   # A1779: nie die echten Claude-Ablagen messen
    os.environ["AMW_TEMP_BASIS"] = os.path.join(ORDNER, "temp")       # A2370: nie das echte %TEMP% zählen oder leeren
    os.environ["AMW_WORK"] = os.path.join(ORDNER, "work")             # A2370: TEMP-Ordner der Läufe nie im echten Work-Verzeichnis
    os.environ["AMW_STARTSKRIPT"] = os.path.join(ORDNER, "agenten-start.bat")   # A1883: nie ins Repo (Arbeitsordner/Prüfklon)
    os.environ["AMW_CLAUDE_VERSION"] = "2.1.326"   # A1906: nie vom installierten Claude Code abhängen (Grundbestand, wie die Attrappe)
    os.environ["AMW_GEGENLESEN_AUS"] = "1"         # A1914: thema pflegen stößt in Tests nie einen echten Gegenleser an
    os.environ["AMW_BESTAND_AUS"] = "1"            # A2110: in Tests startet nie ein echter Lese-Agent für den Bestand
    os.environ["AMW_STIL_AUS"] = "1"               # A1973: eine Prüfbitte mit Bildern stößt in Tests nie einen echten Stil-Leser an
    os.environ["AMW_SPRACHE_AUS"] = "1"            # A2004: eine Prüfbitte stößt in Tests nie eine echte Sprachprüfung an
    os.environ["AMW_KURZTEST_AUS"] = "1"           # A3011: eine Prüfbitte stößt in Tests nie einen echten Kurztest an
    os.environ["AMW_FOLGEN_AUS"] = "1"             # A1957: eigene Änderungen des Menschen gelten in Tests sofort (ohne Prüfer)
    os.environ["AMW_PLANER_AUS"] = "1"             # A1940: thema freigeben stößt in Tests nie einen echten Planer an
    os.environ["AMW_STAND_RUHE_S"] = "0"           # A2154: Tests schreiben und lesen sofort – die 10-s-Ruhe prüft test_stand eigens
    os.environ["AMW_STAND_WACHE"] = "aus"          # A2154: keine dauerhafte Verbindung auf die Probe-DB (Windows löscht sie sonst nicht)
    os.environ["AMW_STROM"] = "aus"                # A2156: Seiten fragen alle 15 s wie bisher – den Strom prüfen test_strom, test_strom_seite
    os.environ["AMW_SYSTEMLAUFWERK"] = "-"         # A1921: Test-Ordner liegen auf dem Systemlaufwerk – die Sperre prüft test_platz
    # git fragt in Tests nie nach einer Anmeldung (kein Fenster des Credential Managers beim Menschen, keine Eingabe, die wartet),
    # und GitHub-Adressen zeigen auf einen Ordner, den es nicht gibt: ein Test, der git gegen origin = GitHub ruft, scheitert sofort
    # und lokal. Gilt auch für Kindprozesse (Läufe, Ketten im Test).
    os.environ["GIT_TERMINAL_PROMPT"] = "0"
    os.environ["GCM_INTERACTIVE"] = "never"
    _git = [("credential.interactive", "never"),             # kein leerer Wert: unter Windows löscht "" die Variable, git bricht dann ab
            (f"url.{(os.path.join(ORDNER, 'kein-remote') + '/').replace(os.sep, '/')}.insteadOf", "https://github.com/"),
            (f"url.{(os.path.join(ORDNER, 'kein-remote') + '/').replace(os.sep, '/')}.insteadOf", "git@github.com:")]
    _n = int(os.environ.get("GIT_CONFIG_COUNT") or 0)
    for _i, (_k, _v) in enumerate(_git, _n):
        os.environ[f"GIT_CONFIG_KEY_{_i}"], os.environ[f"GIT_CONFIG_VALUE_{_i}"] = _k, _v
    os.environ["GIT_CONFIG_COUNT"] = str(_n + len(_git))
    atexit.register(shutil.rmtree, ORDNER, True)
else:
    ORDNER = os.environ["AMW_TEST_LOKAL"]
# A3087: nie die echte Datei der Testdauern – Läufe des Dienstes geben AMW_TESTDAUER mit (A3044), und der Arbeiter des parallelen
# Laufs lädt amw.testlauf vor diesem Modul (testlauf.START): dort den beim Import festgelegten Pfad nachziehen
os.environ.pop("AMW_TESTDAUER", None)
if "amw.testlauf" in sys.modules:
    setattr(sys.modules["amw.testlauf"], "DAUER_DATEI", sys.modules["amw.testlauf"].dauer_pfad())
KEIN_REMOTE = (os.path.join(ORDNER, "kein-remote") + "/").replace(os.sep, "/")   # Ziel der umgelenkten GitHub-Adressen (gibt es nicht)
