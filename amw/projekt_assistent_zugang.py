"""Projekt-Assistent, Schritt 8 „zugang“ (A2206): Projekt-Schlüssel und Connector-Eintrag.

- Der Projekt-Schlüssel wird mit mcp_schluessel erzeugt: Gespeichert wird nur Hash und Salz, und zwar nur lokal
  (%LOCALAPPDATA%\\amw\\mcp\\<projekt>.schluessel) – nie in einer Repo-Datei, nie im Zustand des Assistenten. Den Klartext
  bekommt der Aufrufer genau einmal zurück.
- Der Connector-Eintrag für die Claude-Desktop-App (claude_desktop_config.json, unter "mcpServers") enthält keinen Schlüssel.
  Ist die Konfigurationsdatei erreichbar, wird der Eintrag dort ergänzt (andere Einträge bleiben). Fehlt der Zugriff, gibt es
  stattdessen eine Anleitung zum Eintragen von Hand.
- Für den Zustand des Assistenten gibt es nur Eingaben ohne Schlüssel (zustand_eingaben).
"""

from __future__ import annotations

import json
import os
import re
import tempfile

from . import mcp_schluessel

SCHRITT = "zugang"

# Ordner, die bei der Suche nach dem Schlüssel in Repo-Dateien übersprungen werden.
_NICHT_DURCHSUCHEN = {".git", "__pycache__", ".venv", "venv", "node_modules", ".mypy_cache", ".pytest_cache"}


def _wurzel_standard():
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _im_ordner(pfad, ordner):
    try:
        p, o = os.path.normcase(os.path.abspath(pfad)), os.path.normcase(os.path.abspath(ordner))
        return os.path.commonpath([p, o]) == o
    except ValueError:            # andere Laufwerke unter Windows
        return False


# --- Schlüssel -----------------------------------------------------------------
ERSETZT = "Der alte Projekt-Schlüssel gilt nicht mehr – den neuen Schlüssel im Connector der Desktop-App neu eintragen."
BLEIBT = ("Den Projekt-Schlüssel gibt es schon, er bleibt (der eingetragene Connector arbeitet weiter). Neuer Schlüssel nur"
          " ausdrücklich mit --neu – das ersetzt den Schlüssel, danach den Connector neu eintragen.")


def schluessel_erzeugen(projekt, wurzel=None, neu=False):
    """Neuer Projekt-Schlüssel. Rückgabe: der Klartext – einmal, nirgends gespeichert.

    Gibt es schon einen, wird er nur mit neu=True (--neu) ersetzt – sonst bricht der laufende Connector still (CCamwTL #37251).
    Liegt der lokale Ablageort im Repository, wird abgebrochen: Der Schlüssel (auch sein Hash) gehört nie ins Repo."""
    if not str(projekt or "").strip():
        raise ValueError("Projektname fehlt")
    if not neu and mcp_schluessel.stand(projekt)["da"]:
        raise ValueError(BLEIBT)
    wurzel = wurzel or _wurzel_standard()
    if _im_ordner(mcp_schluessel.ordner(), wurzel):
        raise ValueError(f"Ablage {mcp_schluessel.ordner()} liegt im Repository {wurzel} – Schlüssel nur lokal außerhalb")
    return mcp_schluessel.erzeugen(projekt)


def schluessel_stand(projekt):
    """{"da": bool, "erzeugt_utc": …} – ohne Hash, Salz und Klartext."""
    return mcp_schluessel.stand(projekt)


def schluessel_in_dateien(schluessel, wurzel=None):
    """Dateien unter wurzel (Repository), in denen der Schlüssel steht – leer heißt: nirgends."""
    if not schluessel:
        return []
    wurzel = wurzel or _wurzel_standard()
    nadel = schluessel.encode("utf-8")
    treffer = []
    for ordner, unter, dateien in os.walk(wurzel):
        unter[:] = [u for u in unter if u not in _NICHT_DURCHSUCHEN]
        for d in dateien:
            p = os.path.join(ordner, d)
            try:
                with open(p, "rb") as f:
                    if nadel in f.read():
                        treffer.append(p)
            except OSError:
                continue
    return treffer


# --- Connector-Eintrag -----------------------------------------------------------
def connector_name(projekt):
    return "amw-" + (re.sub(r"[^a-z0-9]+", "-", str(projekt).lower()).strip("-") or "projekt")


def connector_eintrag(projekt, lead, wurzel=None):
    """{name: {"command", "args"}} für "mcpServers" – ohne Schlüssel."""
    wurzel = (wurzel or _wurzel_standard()).replace("\\", "/")
    return {connector_name(projekt): {
        "command": "python",
        "args": [f"{wurzel}/amw-mcp.py", "--projekt", str(projekt), "--von", str(lead)],
    }}


def desktop_konfig_pfad():
    """Ort der claude_desktop_config.json (Windows: %APPDATA%\\Claude, macOS: ~/Library/Application Support/Claude)."""
    if os.name == "nt":
        basis = os.environ.get("APPDATA") or os.path.join(os.path.expanduser("~"), "AppData", "Roaming")
    elif os.path.isdir(os.path.expanduser("~/Library/Application Support")):
        basis = os.path.expanduser("~/Library/Application Support")
    else:
        basis = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    return os.path.join(basis, "Claude", "claude_desktop_config.json")


def anleitung(projekt, lead, konfig_pfad=None, wurzel=None, grund=None):
    """Text zum Eintragen von Hand, wenn der Assistent die Konfigurationsdatei nicht schreiben kann."""
    konfig_pfad = konfig_pfad or desktop_konfig_pfad()
    eintrag = connector_eintrag(projekt, lead, wurzel)
    block = json.dumps({"mcpServers": eintrag}, ensure_ascii=False, indent=2)
    zeilen = []
    if grund:
        zeilen.append(f"Die Konfigurationsdatei ließ sich nicht schreiben ({grund}).")
    zeilen += [
        "So trägst du den Connector von Hand ein:",
        "1. Claude-Desktop-App beenden.",
        f"2. Datei öffnen (oder anlegen): {konfig_pfad}",
        f"3. Unter \"mcpServers\" den Eintrag \"{connector_name(projekt)}\" ergänzen"
        " (andere Einträge bleiben stehen):",
        block,
        "4. Speichern und die App neu starten.",
        "5. Den Projekt-Schlüssel nur in die Projekt-Anweisungen des Lead-Chats eintragen – nicht in diese Datei.",
    ]
    return "\n".join(zeilen)


def eintragen(projekt, lead, konfig_pfad=None, wurzel=None):
    """Connector-Eintrag in claude_desktop_config.json ergänzen.

    Rückgabe: {"eingetragen": True, "pfad", "name"} oder – ohne Zugriff – {"eingetragen": False, "pfad", "name", "anleitung"}."""
    konfig_pfad = konfig_pfad or desktop_konfig_pfad()
    name = connector_name(projekt)
    ergebnis = {"pfad": konfig_pfad, "name": name}
    ordner = os.path.dirname(os.path.abspath(konfig_pfad))
    try:
        if not os.path.isdir(ordner):
            raise OSError("Ordner der Claude-Desktop-App fehlt")
        daten = {}
        if os.path.exists(konfig_pfad):
            with open(konfig_pfad, encoding="utf-8") as f:
                text = f.read()
            if text.strip():
                daten = json.loads(text)
            if not isinstance(daten, dict):
                raise ValueError("Inhalt ist kein JSON-Objekt")
        server = daten.get("mcpServers")
        if server is None:
            server = daten["mcpServers"] = {}
        if not isinstance(server, dict):
            raise ValueError("\"mcpServers\" ist kein JSON-Objekt")
        server.update(connector_eintrag(projekt, lead, wurzel))
        fd, tmp = tempfile.mkstemp(dir=ordner, prefix=".claude-config-", suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(daten, f, ensure_ascii=False, indent=2)
            os.replace(tmp, konfig_pfad)
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise
    except (OSError, ValueError) as e:
        return {**ergebnis, "eingetragen": False,
                "anleitung": anleitung(projekt, lead, konfig_pfad, wurzel, grund=str(e))}
    return {**ergebnis, "eingetragen": True}


# --- Schritt im Assistenten ------------------------------------------------------
def zustand_eingaben(projekt, ergebnis=None):
    """Eingaben für den Zustand des Assistenten – nur Stand und Connector, nie der Schlüssel."""
    st = schluessel_stand(projekt)
    d = {"projekt": str(projekt), "schluessel_da": st["da"], "erzeugt_utc": st["erzeugt_utc"],
         "connector": connector_name(projekt)}
    if ergebnis:
        d["eingetragen"] = bool(ergebnis.get("eingetragen"))
        d["konfig_pfad"] = ergebnis.get("pfad")
    return d


def schritt_ausfuehren(assistent, projekt, lead, konfig_pfad=None, wurzel=None, neu=False):
    """Schritt 8: Schlüssel erzeugen, Connector eintragen (oder Anleitung), Zustand ohne Schlüssel setzen.

    Gibt es den Schlüssel schon, bleibt er (erneuter Lauf bricht den Connector nicht); neu=True ersetzt ihn mit Hinweis.
    Rückgabe: {"schluessel": Klartext (nur hier, einmal) oder None, wenn der alte bleibt, "eintrag": Ergebnis von eintragen,
    "hinweis": Text oder None}."""
    da =mcp_schluessel.stand(projekt)["da"]
    schluessel = schluessel_erzeugen(projekt, wurzel, neu=True) if neu or not da else None
    hinweis = (ERSETZT if da else None) if schluessel else BLEIBT
    ergebnis = eintragen(projekt, lead, konfig_pfad, wurzel)
    eingaben = zustand_eingaben(projekt, ergebnis)
    if schluessel and schluessel in json.dumps(eingaben, ensure_ascii=False):
        raise ValueError("Schlüssel im Zustand – abgebrochen")
    assistent.eingabe_setzen(SCHRITT, eingaben)
    if mcp_schluessel.pruefen(projekt, schluessel) if schluessel else mcp_schluessel.stand(projekt)["da"]:
        assistent.pruefen(SCHRITT)
    return {"schluessel": schluessel, "eintrag": ergebnis, "hinweis": hinweis}
