"""Dateien der Agenten aus der Datenbank erzeugen (A2885, TH195 Fassung 9, „Weg vom Heutigen“, R2).

Die festen Skills amw-befehle, amw-automatismen, amw-anleitungen, amw-hilfe, amw-fehlerbehebung und der Skill „Bestand sichten“
(B2952) stehen mit ihrem Inhalt in der Skill-Sammlung (skill_sammlung, A2866); die Dateien erzeugt die AMW daraus – am gleichen Ort
und mit gleichem Namen wie bisher (DATEIEN), ohne Handpflege: eine von Hand geänderte Datei zieht erzeugen() wieder auf den Stand
der Sammlung. Geschrieben wird nur, was sich geändert hat.

importieren() übernimmt den heutigen Wortlaut der Dateien einmal (Fassung 1, nur was in der Sammlung fehlt; eine geänderte Fassung
überschreibt es nie). Danach ist die Sammlung die einzige Quelle; `amw skills bauen` (skills.bauen) geht denselben Weg.
richtlinien_db.runde ruft runde() für jedes Projekt nach skill_regeln auf.

Keine CLAUDE.md: sie wird hier weder erzeugt noch angefasst (Lead 16.12., #51073 – Klärung beim Pfleger von TH195). Pflichtkontext
(Start-Hook, A2874) und vorlagen/auftrag_p.md (A2873) bleiben eigene Wege.
"""
import os
import re

from . import db, kern, skill_sammlung as ss

WURZEL = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FESTE_SKILLS = ("amw-befehle", "amw-automatismen", "amw-fehlerbehebung", "amw-anleitungen", "amw-hilfe")
# Die eine Zuordnung Skill der Sammlung → Datei (Pfad vom AMW-Ordner aus, wie bisher).
DATEIEN = tuple((n, f".claude/skills/{n}/SKILL.md") for n in FESTE_SKILLS) + (
    ("bestand-sichten", "amw/vorlagen/onboarding-plugin/skills/bestand-sichten/SKILL.md"),
)
EREIGNIS_FEHLER = "agenten_dateien_fehler"   # plan_ereignis.art: Dateien der Agenten ließen sich nicht erzeugen (runde)
_WURZEL_HINWEIS = " (Pfade vom Repo-Wurzelordner aus)"


def _lies(pfad):
    with open(pfad, encoding="utf-8") as f:
        return f.read()


def _wofuer(text, name):
    """Ein Satz für die Sammlung: der erste Satz der Beschreibung im Kopf der Datei (der Inhalt bleibt im Wortlaut)."""
    m = re.search(r"^description:\s*(.+)$", text, re.M)
    b = (m.group(1).strip() if m else "").strip('"').strip()
    b = re.split(r"(?<=[.!?])(?<!\b\w[.!?])\s+", b)[0] if b else ""
    return b or f"Skill {name}."


def importieren(con):
    """Den heutigen Wortlaut der Dateien in die Sammlung übernehmen – nur was dort fehlt (Fassung 1). Rückgabe: Zahl angelegter."""
    neu = 0
    for name, rel in DATEIEN:
        pfad = os.path.join(WURZEL, *rel.split("/"))
        if ss.lesen(con, name) is not None or not os.path.isfile(pfad):
            continue
        text = _lies(pfad)
        ss.anlegen(con, name, wofuer=_wofuer(text, name), art="fach", inhalt=text, ebene="allgemein", quelle=ss.EIGEN_QUELLE,
                   stand="Fassung 1", urheber=kern.ENTWICKLER)
        neu += 1
    return neu


def _absolut(text):
    """Für einen anderen Ordner: Verweise `pfad` auf Dateien im AMW-Ordner absolut machen."""
    def ersetzen(m):
        p = m.group(1)
        if os.path.isabs(p) or not os.path.isfile(os.path.join(WURZEL, *p.split("/"))):
            return m.group(0)
        return "`" + os.path.join(WURZEL, *p.split("/")).replace(os.sep, "/") + "`"
    return re.sub(r"`([^`\s]+)`", ersetzen, text.replace(_WURZEL_HINWEIS, ""))


def inhalt(con, name, absolut=False):
    """Der Inhalt der Datei zum Skill – aus der Sammlung; None, wenn er dort fehlt."""
    s = ss.lesen(con, name)
    if s is None:
        return None
    return _absolut(s["inhalt"]) if absolut else s["inhalt"]


def erzeugen(con, pid=None, wurzel=None, namen=None, absolut=False):
    """Die Dateien aus der Sammlung schreiben (LF) – nur geänderte. pid: nur Skills, die für das Projekt gelten (allgemein oder ihm
    zugeordnet); wurzel: Zielordner (sonst der AMW-Ordner); namen: nur diese Skills; absolut: Verweise auf Dateien im AMW-Ordner
    absolut (für den Agenten-Ordner eines anderen Projekts). Rückgabe: die geschriebenen Pfade (relativ, wie in DATEIEN)."""
    wurzel = wurzel or WURZEL
    aus = []
    for name, rel in DATEIEN:
        if namen is not None and name not in namen:
            continue
        s = ss.lesen(con, name)
        if s is None or (pid is not None and s["ebene"] == "projekt" and pid not in s["projekte"]):
            continue
        text = _absolut(s["inhalt"]) if absolut else s["inhalt"]
        pfad = os.path.join(wurzel, *rel.split("/"))
        if os.path.isfile(pfad) and _lies(pfad) == text:
            continue
        os.makedirs(os.path.dirname(pfad), exist_ok=True)
        with open(pfad, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        aus.append(rel)
    return aus


def runde(con, pid):
    """Für richtlinien_db.runde: importieren() und erzeugen() für das Projekt – ein Fehler wird als Ereignis des Projekts gemeldet
    und nicht weitergereicht (ein Projekt hält die anderen nicht auf)."""
    try:
        importieren(con)
        return erzeugen(con, pid)
    except Exception as e:  # noqa: BLE001 – ein Projekt hält die anderen nicht auf
        if con.in_transaction:
            con.rollback()
        with db.schreiben(con):
            db.einfuegen(con, "plan_ereignis", projekt_id=pid, zeit_utc=db.jetzt(), von="AMW", art=EREIGNIS_FEHLER,
                         text=f"Dateien der Agenten nicht erzeugt: {type(e).__name__}: {e}")
        return []
