"""A2338 (TH177 F6 P4b-1, Bericht D2429): Nummern je Projekt – Befehle verstehen A3, TH1, F2, B1, D4 im Projekt.

Projekte mit der Einstellung nummern=je_projekt (nur neue Projekte; in kern.NEUE_PROJEKTE erst mit der Ausgabe P4b-2/A2344,
Lead #37459 – kein Stand, in dem Eingabe und Ausgabe verschiedene Nummern zeigen) zählen Aufgaben, Themen, Fragen,
Beschlüsse und Dokumente ab 1: die Nummer ist die Stelle der Zeile im Projekt nach der Reihenfolge der id. Nichts löscht einzelne
Zeilen, neue bekommen immer die größte id – keine Nummer verschiebt sich (D2429). Gespeichert wird weiter die interne id.

- Eingabe: der argparse-Typ `typ` merkt sich „A3“ als Angabe; cli.main löst nach dem Öffnen der Datenbank im Projekt des
  Befehls auf (`aufloesen`, wie meilensteine für M). In Projekten ohne je_projekt (AMW, LayerIT, GlassWorld) ist A2280 wie bisher
  die interne Nummer 2280. Eine nackte Zahl bleibt immer die interne Nummer (Skripte).
- L, P und # bleiben über alle Projekte (eine Schlange, eine Prüfliste, ein Postfach); M zählt schon je Projekt (bogen.nr).
- Ausgabe (die Kürzel in Texten umschreiben) folgt in P4b-2.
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
