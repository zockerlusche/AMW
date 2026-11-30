"""A2338 (TH177 F6 P4b-1, Bericht D2429): Nummern je Projekt – Befehle verstehen A3, TH1, F2, B1, D4 im Projekt.

Projekte mit der Einstellung nummern=je_projekt (nur neue Projekte; in kern.NEUE_PROJEKTE erst mit der Ausgabe P4b-2/A2344,
Lead #37459 – kein Stand, in dem Eingabe und Ausgabe verschiedene Nummern zeigen) zählen Aufgaben, Themen, Fragen,
Beschlüsse und Dokumente ab 1: die Nummer ist die Stelle der Zeile im Projekt nach der Reihenfolge der id. Nichts löscht einzelne
Zeilen, neue bekommen immer die größte id – keine Nummer verschiebt sich (D2429). Gespeichert wird weiter die interne id.

- Eingabe: der argparse-Typ `typ` merkt sich „A3“ als Angabe; cli.main löst nach dem Öffnen der Datenbank im Projekt des
  Befehls auf (`aufloesen`, wie meilensteine für M). In Projekten ohne je_projekt (AMW, LayerIT, GlassWorld) ist A2280 wie bisher
  die interne Nummer 2280. Eine nackte Zahl bleibt immer die interne Nummer (Skripte).
- L, P und # bleiben über alle Projekte (eine Schlange, eine Prüfliste, ein Postfach); M zählt schon je Projekt (bogen.nr).
- Ausgabe (A2344, P4b-2): befehl_umleiten schreibt Befehlsausgaben über text() um, Texte der Eingabe über text_ein() auf
  interne ids; Weckrufe des Dienstes über text(). Gespeichert wird immer die interne id.
"""
import re

from . import kern

ARTEN = {"A": "aufgabe", "TH": "thema", "F": "frage", "B": "beschluss", "D": "dokument"}
JE_PROJEKT = "je_projekt"
_KUERZEL = re.compile(r"\s*(TH|[AFBD])(\d+)\s*", re.IGNORECASE)


class Angabe:
    """„A3“ auf der Befehlszeile, noch nicht aufgelöst."""

    def __init__(self, art, zahl):
        self.art, self.zahl = art, zahl

    def __repr__(self):
        return f"{self.art}{self.zahl}"


def typ(text):
    """argparse-Typ für Nummern: „A3“, „TH1“, „F2“, „B1“, „D4“ → Angabe; sonst wie cli.nummer („57“, „L12“, „#16000“, „P5“)."""
    m = _KUERZEL.fullmatch(str(text))
    if m:
        return Angabe(m.group(1).upper(), int(m.group(2)))
    from . import cli
    return cli.nummer(text)


def je_projekt(con, pid):
    return bool(pid) and kern.projekt_wahl(con, pid, "nummern") == JE_PROJEKT


def zu_id(con, pid, art, nr):
    """Nummer im Projekt → interne id (nur bei je_projekt; sonst ist die Nummer die id)."""
    if not je_projekt(con, pid):
        return int(nr)
    r = con.execute(f"SELECT id FROM {ARTEN[art]} WHERE projekt_id = ? ORDER BY id LIMIT 1 OFFSET ?",
                    (pid, int(nr) - 1)).fetchone() if int(nr) >= 1 else None
    if not r:
        raise kern.AmwFehler(f"{art}{nr} gibt es in diesem Projekt nicht")
    return r[0]


def nr(con, pid, art, id_):
    """Interne id → Nummer im Projekt (bei je_projekt; sonst die id). None, wenn die Zeile nicht zu diesem Projekt gehört."""
    if not je_projekt(con, pid):
        return int(id_)
    if not con.execute(f"SELECT 1 FROM {ARTEN[art]} WHERE projekt_id = ? AND id = ?", (pid, int(id_))).fetchone():
        return None
    return con.execute(f"SELECT count(*) FROM {ARTEN[art]} WHERE projekt_id = ? AND id <= ?", (pid, int(id_))).fetchone()[0]


def aufloesen(con, pid, a):
    """Nach dem Öffnen der Datenbank: jede Angabe im Namespace (auch in Listen) durch die interne id ersetzen. pid: Funktion."""
    projekt = []

    def eins(v):
        if not isinstance(v, Angabe):
            return v
        if not projekt:
            projekt.append(pid())
        return zu_id(con, projekt[0], v.art, v.zahl)
    for k, v in list(vars(a).items()):
        if isinstance(v, Angabe):
            setattr(a, k, eins(v))
        elif isinstance(v, list) and any(isinstance(x, Angabe) for x in v):
            setattr(a, k, [eins(x) for x in v])


# --- A2344 (P4b-2): Ausgabe über eine Übersetzungsstelle --------------------------------------------------------------------
# Kürzel in einem Text wie in der Workbench (mitRefs): nie mitten in Wörtern, Pfaden oder Versionsnummern.
_IM_TEXT = re.compile(r"(?<![A-Za-z0-9_#&./-])(TH|[AFBD])(\d+)(?![A-Za-z0-9_]|[.,]\d)")
# Optionen, die Namen, Pfade oder Befehle sind – nie umschreiben (alles andere mit Text: --text, --kurz, --bezug …)
OHNE_TEXT = frozenset({"cmd", "aktion", "von", "projekt", "agent", "pruefer", "verantwortlich", "fuer", "zustaendig", "an",
                       "text_datei", "datei", "pfad", "ordner", "zusatz", "ergebnis", "zweig", "sha", "befehl"})


def text(con, pid, s, merk=None):
    """Ausgabe: interne ids im Text → Nummer im Projekt (nur bei je_projekt; sonst unverändert, auch kein Abfragen).
    Eine id, die nicht zu diesem Projekt gehört, bleibt stehen. merk: Zwischenspeicher für mehrere Texte eines Befehls."""
    if not isinstance(s, str) or not s or not je_projekt(con, pid):
        return s
    merk = {} if merk is None else merk

    def eins(m):
        k = (m.group(1), int(m.group(2)))
        if k not in merk:
            n = nr(con, pid, *k)
            if n is None:                    # nicht (noch nicht) in diesem Projekt – nicht merken, kann im Befehl entstehen
                return m.group(0)
            merk[k] = n
        return f"{k[0]}{merk[k]}"
    return _IM_TEXT.sub(eins, s)


def text_ein(con, pid, s):
    """Eingabe in freiem Text (--text, --kurz, Textdatei …): Nummer im Projekt → interne id, damit gespeicherte Texte und
    Verweise interne ids tragen (die Ausgabe schreibt sie wieder um). Eine Nummer, die es im Projekt nicht gibt, bleibt stehen."""
    if not isinstance(s, str) or not s or not je_projekt(con, pid):
        return s

    def eins(m):
        try:
            return f"{m.group(1)}{zu_id(con, pid, m.group(1), int(m.group(2)))}"
        except kern.AmwFehler:
            return m.group(0)
    return _IM_TEXT.sub(eins, s)


def daten(con, pid, x, merk=None):
    """Ausgabe für JSON-Antworten: jeder Text in Listen und Wörterbüchern wie text(); Zahlen und Schlüssel bleiben."""
    if not je_projekt(con, pid):
        return x
    merk = {} if merk is None else merk
    if isinstance(x, str):
        return text(con, pid, x, merk)
    if isinstance(x, list):
        return [daten(con, pid, y, merk) for y in x]
    if isinstance(x, dict):
        return {k: daten(con, pid, v, merk) for k, v in x.items()}
    return x


def karte(con, pid):
    """Für die Workbench (wie bogen_nr für M): {"A": {"<id>": nr, …}, "TH": …} – je Art die Zeilen des Projekts nach id."""
    return {art: {str(r[0]): i for i, r in enumerate(con.execute(f"SELECT id FROM {tab} WHERE projekt_id = ? ORDER BY id", (pid,)), 1)}
            for art, tab in ARTEN.items()}


class _Strom:
    """Schreibt alles, was ein Befehl ausgibt, über text() – die eine Stelle für alle Befehlsausgaben."""

    def __init__(self, strom, con, pid):
        self._strom, self._con, self._pid, self._merk = strom, con, pid, {}

    def write(self, s):
        return self._strom.write(text(self._con, self._pid, s, self._merk))

    def __getattr__(self, name):
        return getattr(self._strom, name)


class Umleitung:
    """Was befehl_umleiten zurückgibt: zurueck() stellt stdout/stderr zurück und räumt die Kopie der Textdatei weg; text()
    übersetzt eine Fehlermeldung des Befehls (cli.main gibt sie erst nach dem Zurückstellen aus)."""

    def __init__(self, con=None, pid=None, alt=None, kopie=None):
        self._con, self._pid, self._alt, self._kopie = con, pid, alt, kopie

    def zurueck(self):
        import os
        import sys
        if self._alt:
            sys.stdout, sys.stderr = self._alt
            self._alt = None
        if self._kopie:
            os.remove(self._kopie)
            self._kopie = None

    def text(self, s):
        return text(self._con, self._pid, s) if self._con is not None else s


def befehl_umleiten(con, pid, a):
    """cli.main vor dem Befehl: in Projekten mit je_projekt die Texte der Eingabe auf interne ids (text_ein, auch der Inhalt
    von --text-datei als Kopie) und stdout/stderr über die Übersetzung. pid: Funktion (ohne Projekt: nichts). Rückgabe: Umleitung
    – zurueck() im finally, vor dem Schließen der Datenbank. In allen anderen Projekten (AMW …) geschieht nichts."""
    import os
    import sys
    import tempfile
    try:
        p = pid()
    except (kern.AmwFehler, LookupError):
        p = None
    if not je_projekt(con, p):
        return Umleitung()
    for k, v in list(vars(a).items()):
        if k not in OHNE_TEXT and isinstance(v, str):
            setattr(a, k, text_ein(con, p, v))
    kopie = None
    if getattr(a, "text_datei", None):
        with open(a.text_datei, encoding="utf-8") as f:
            inhalt = f.read()
        neu = text_ein(con, p, inhalt)
        if neu != inhalt:
            fd, kopie = tempfile.mkstemp(suffix=".txt", prefix="amw-nummern-")
            with os.fdopen(fd, "w", encoding="utf-8", newline="") as f:
                f.write(neu)
            a.text_datei = kopie
    alt = sys.stdout, sys.stderr
    sys.stdout, sys.stderr = _Strom(sys.stdout, con, p), _Strom(sys.stderr, con, p)
    return Umleitung(con, p, alt, kopie)
