"""Projekt-Assistent (TH177) – Logik-Gerüst ohne Oberfläche.

Zehn Schritte mit Status offen/geprüft/übersprungen. Eingaben je Schritt
werden in einer Zustandsdatei (JSON) gespeichert, damit man unterbrechen und
später fortsetzen kann. „Weiter“ geht erst, wenn der aktuelle Schritt geprüft
(oder bewusst übersprungen) ist. Schlüssel, Token und private Schlüssel
gehören nie in die Zustandsdatei – solche Eingaben werden abgewiesen.
"""

from __future__ import annotations

import json
import os
import re
import tempfile

OFFEN = "offen"
GEPRUEFT = "geprüft"
UEBERSPRUNGEN = "übersprungen"
STATI = (OFFEN, GEPRUEFT, UEBERSPRUNGEN)

VERSION = 1

# (Nummer, Name, Phase aus dem Plan TH177)
SCHRITTE = (
    (1, "grunddaten", "P2"),
    (2, "ordner", "P2"),
    (3, "git", "P3"),
    (4, "technik", "P4"),
    (5, "agenten", "P4"),
    (6, "regeln", "P5"),
    (7, "rang_kosten", "P5"),
    (8, "zugang", "P6"),
    (9, "benutzer_rechte", "P5"),
    (10, "abschluss", "P9"),
)
SCHRITT_NAMEN = tuple(name for _, name, _ in SCHRITTE)

# Feldnamen, die nach Geheimnis klingen – ihr Inhalt wird nie gespeichert.
_GEHEIM_FELD = re.compile(
    r"(^|[_-])(passwort|password|passwd|secret|geheim|token|api[_-]?key|key|schluessel|schlüssel)$",
    re.IGNORECASE,
)
# Werte, die wie echte Schlüssel aussehen.
_GEHEIM_WERT = (
    re.compile(r"sk-[A-Za-z0-9_-]{20,}"),
    re.compile(r"gh[pousr]_[A-Za-z0-9]{30,}"),
    re.compile(r"github_pat_[A-Za-z0-9_]{20,}"),
    re.compile(r"AKIA[0-9A-Z]{16}"),
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
)


class AssistentFehler(ValueError):
    """Ungültige Aktion im Assistenten (z. B. Weiter ohne Prüfung)."""


class GeheimnisFehler(AssistentFehler):
    """Eine Eingabe enthält einen Schlüssel – wird nicht gespeichert."""


def _pruefe_kein_geheimnis(wert, pfad="eingabe"):
    if isinstance(wert, dict):
        for k, v in wert.items():
            if _GEHEIM_FELD.search(str(k)) and v not in (None, "", False):
                raise GeheimnisFehler(f"{pfad}.{k}: Schlüssel gehören nicht in die Zustandsdatei")
            _pruefe_kein_geheimnis(v, f"{pfad}.{k}")
    elif isinstance(wert, (list, tuple)):
        for i, v in enumerate(wert):
            _pruefe_kein_geheimnis(v, f"{pfad}[{i}]")
    elif isinstance(wert, str):
        for muster in _GEHEIM_WERT:
            if muster.search(wert):
                raise GeheimnisFehler(f"{pfad}: sieht wie ein Schlüssel aus – wird nicht gespeichert")


def _schritt_name(schritt):
    if isinstance(schritt, int) and not isinstance(schritt, bool):
        if 1 <= schritt <= len(SCHRITTE):
            return SCHRITTE[schritt - 1][1]
    elif schritt in SCHRITT_NAMEN:
        return schritt
    raise AssistentFehler(f"unbekannter Schritt: {schritt!r}")


class ProjektAssistent:
    """Zustand des Assistenten: Status und Eingaben je Schritt, aktueller Schritt."""

    def __init__(self):
        self.aktuell = 1
        self.status = {name: OFFEN for name in SCHRITT_NAMEN}
        self.eingaben = {name: {} for name in SCHRITT_NAMEN}

    # --- Abfragen -------------------------------------------------------
    @property
    def aktueller_name(self):
        return SCHRITT_NAMEN[self.aktuell - 1]

    def schritte(self):
        """Liste der Schritte mit Nummer, Name, Phase und Status."""
        return [
            {"nr": nr, "name": name, "phase": phase, "status": self.status[name]}
            for nr, name, phase in SCHRITTE
        ]

    def kann_weiter(self):
        return (self.status[self.aktueller_name] in (GEPRUEFT, UEBERSPRUNGEN)
                and self.aktuell < len(SCHRITTE))

    def fertig(self):
        return all(s != OFFEN for s in self.status.values())

    # --- Aktionen -------------------------------------------------------
    def eingabe_setzen(self, schritt, daten):
        """Eingaben eines Schritts speichern. Ändern setzt den Status auf offen."""
        name = _schritt_name(schritt)
        if not isinstance(daten, dict):
            raise AssistentFehler("Eingaben sind ein Wörterbuch")
        _pruefe_kein_geheimnis(daten, name)
        self.eingaben[name] = json.loads(json.dumps(daten))
        self.status[name] = OFFEN

    def pruefen(self, schritt=None, gueltig=True):
        """Schritt als geprüft markieren (oder bei gueltig=False offen lassen)."""
        name = _schritt_name(self.aktuell if schritt is None else schritt)
        self.status[name] = GEPRUEFT if gueltig else OFFEN
        return self.status[name]

    def ueberspringen(self, schritt=None):
        name = _schritt_name(self.aktuell if schritt is None else schritt)
        self.status[name] = UEBERSPRUNGEN
        return self.status[name]

    def weiter(self):
        """Zum nächsten Schritt – nur, wenn der aktuelle geprüft/übersprungen ist."""
        name = self.aktueller_name
        if self.status[name] == OFFEN:
            raise AssistentFehler(f"Schritt {self.aktuell} ({name}) ist noch nicht geprüft")
        if self.aktuell >= len(SCHRITTE):
            raise AssistentFehler("letzter Schritt erreicht")
        self.aktuell += 1
        return self.aktuell

    def zurueck(self):
        if self.aktuell > 1:
            self.aktuell -= 1
        return self.aktuell

    # --- Speichern / Laden ----------------------------------------------
    def als_dict(self):
        return {
            "version": VERSION,
            "aktuell": self.aktuell,
            "schritte": [
                {"nr": nr, "name": name, "status": self.status[name],
                 "eingaben": self.eingaben[name]}
                for nr, name, _ in SCHRITTE
            ],
        }

    @classmethod
    def aus_dict(cls, daten):
        a = cls()
        if not isinstance(daten, dict):
            return a
        for eintrag in daten.get("schritte") or []:
            name = eintrag.get("name") if isinstance(eintrag, dict) else None
            if name not in SCHRITT_NAMEN:
                continue
            st = eintrag.get("status")
            a.status[name] = st if st in STATI else OFFEN
            ein = eintrag.get("eingaben")
            if isinstance(ein, dict):
                try:
                    _pruefe_kein_geheimnis(ein, name)
                except GeheimnisFehler:
                    ein, a.status[name] = {}, OFFEN
                a.eingaben[name] = ein
        akt = daten.get("aktuell")
        if isinstance(akt, int) and not isinstance(akt, bool) and 1 <= akt <= len(SCHRITTE):
            a.aktuell = akt
        return a

    def speichern(self, pfad):
        daten = self.als_dict()
        for e in daten["schritte"]:
            _pruefe_kein_geheimnis(e["eingaben"], e["name"])
        ordner = os.path.dirname(os.path.abspath(pfad))
        os.makedirs(ordner, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=ordner, prefix=".assistent-", suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(daten, f, ensure_ascii=False, indent=2)
            os.replace(tmp, pfad)
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise

    @classmethod
    def laden(cls, pfad):
        """Zustand laden; fehlt die Datei oder ist sie kaputt, beginnt man neu."""
        try:
            with open(pfad, encoding="utf-8") as f:
                return cls.aus_dict(json.load(f))
        except (OSError, ValueError):
            return cls()
