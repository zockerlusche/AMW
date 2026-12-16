"""Kleiner Startkontext, Anleitungen als Skills (A1956, TH168 Hebel 7, Marcel W2461).

Der Pflichtkontext beim Start bleibt kurz (Rolle, Konzept, Kurzregeln, Arbeitsweise); die ausführlichen Anleitungen stehen als
Claude-Code-Skills im Repo (.claude/skills/amw-<thema>/SKILL.md) – Claude Code lädt einen Skill erst, wenn seine Beschreibung zur
Aufgabe passt. Seit A2885 steht der Inhalt der Skills in der Skill-Sammlung der Datenbank (die einzige Quelle); `amw skills bauen`
und die Runde der Richtlinien erzeugen die Dateien daraus (agenten_dateien) – der frühere Weg aus doc/ ist entfallen (KR28).

Messung vorher/nachher (TH168 „Messen“): kontext_masse() je Agent (Zeilen/Zeichen von Pflichtkontext und Regeln) und die Kosten
je abgenommenem Paket (Median der letzten 10 je Agent) – `amw messung --hebel7 [--basis]` schreibt mit --basis das Ereignis
basis_hebel7.
"""
import json
import os
import re

from . import db, kern

WURZEL = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ZIEL = os.path.join(WURZEL, ".claude", "skills")
BASIS = "basis_hebel7"


def bauen(con, ziel=ZIEL):
    """Die festen Skills (agenten_dateien.FESTE_SKILLS) aus der Skill-Sammlung nach <ziel> schreiben – über agenten_dateien.erzeugen
    (A2885, KR28: kein Weg mehr aus den Doku-Seiten; was in der Sammlung fehlt, wird vorher einmal aus dem heutigen Wortlaut
    übernommen). Nur Geändertes wird geschrieben; in einem anderen Ordner zeigen die Verweise absolut auf den AMW-Ordner. Verwaiste
    amw-* Skills bleiben liegen und werden genannt (nichts löschen, B2894). Rückgabe: (["<name>/SKILL.md", …], [verwaiste Ordner])."""
    from . import agenten_dateien as ad
    ad.importieren(con)
    wurzel = os.path.dirname(os.path.dirname(os.path.abspath(ziel)))       # ziel = <wurzel>/.claude/skills
    fremd = os.path.normcase(wurzel) != os.path.normcase(os.path.abspath(ad.WURZEL))
    ad.erzeugen(con, wurzel=wurzel, namen=ad.FESTE_SKILLS, absolut=fremd)
    namen = [n for n in ad.FESTE_SKILLS if ad.inhalt(con, n) is not None]
    da = {d for d in os.listdir(ziel) if d.startswith("amw-")} if os.path.isdir(ziel) else set()
    verwaist = sorted(da - set(namen))
    return sorted(f"{n}/SKILL.md" for n in namen), verwaist


def kurzregeln(con, pid):
    """„KR1 Versionen (G1) · KR2 Fertig heißt belegt (G2) · …“ – je Regel nur der Titel (erster Satz, gekürzt, im Wortlaut der Regel)
    und die Kennung aus dem Grund-Regelwerk, auf die sich Nachrichten und Doku beziehen."""
    aus = []
    for r in con.execute("SELECT ebene, nr, text, vorlage FROM regel WHERE projekt_id = ? ORDER BY ebene, nr", (pid,)).fetchall():
        t = (r["text"] or "").strip()
        titel = re.split(r"(?<=[.!?])\s", t)[0].rstrip(".")
        if len(titel) > 48:
            titel = titel[:46].rsplit(" ", 1)[0] + " …"
        g = f" ({r['vorlage'].split('/')[0]})" if r["vorlage"] else ""
        aus.append(f"{'KR' if r['ebene'] == 'arbeit' else 'PR'}{r['nr']} {titel}{g}")
    return aus


def kontext_masse(con, pid):
    """[{agent, kontext_zeilen, kontext_zeichen, regeln_zeilen, regeln_zeichen, usd_median, n}] je (nicht entferntem) Agenten."""
    from . import aufwand
    regeln = "\n\n".join(r["text"] for r in con.execute("SELECT text FROM regel WHERE projekt_id = ? ORDER BY ebene, nr", (pid,)))
    aus = []
    for (k,) in con.execute("SELECT kennung FROM agent WHERE projekt_id = ? AND entfernt_utc IS NULL ORDER BY kennung", (pid,)).fetchall():
        t = kern.kontext(con, pid, k)
        t = "\n".join(t) if isinstance(t, list) else str(t)
        try:
            ja = aufwand.je_agent(con, pid, k, letzte=10)
        except Exception:                                # noqa: BLE001 – ohne Messwerte gibt es keinen Median
            ja = None
        aus.append({"agent": k, "kontext_zeilen": len(t.splitlines()), "kontext_zeichen": len(t),
                    "regeln_zeilen": len(regeln.splitlines()), "regeln_zeichen": len(regeln),
                    "usd_median": ja["median"] if ja else None, "n": ja["n"] if ja else 0})
    return aus


def basis_merken(con, pid, von):
    m = kontext_masse(con, pid)
    with db.schreiben(con):
        db.einfuegen(con, "plan_ereignis", projekt_id=pid, zeit_utc=db.jetzt(), von=von, art=BASIS,
                     text=json.dumps({"agenten": m}, ensure_ascii=False))
    return m
