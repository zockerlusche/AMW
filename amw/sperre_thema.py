"""Sperre am Thema vorbei (A2929, TH200 A5/M2): kein Arbeitsgang, kein Meilenstein, kein Start und kein Status an einem Thema vorbei.

Die Sperre wirkt dort, wo die Befehle sie aufrufen: cli.py (aufgabe neu), planung.py (bogen_neu, bogen_status) und
reihenfolge.starten (jeder Start eines Meilensteins).
Wege, die sie prüft:
- „aufgabe neu“ ohne --thema – ohne fachliches Thema: --thema "gilt für alle" (das Auffang-Thema, bezug_erben, A2930);
- „aufgabe neu --ohne-bogen“ von einem Agenten;
- „bogen neu“ ohne --thema von einem Agenten (direkte Wege der AMW – Grobplan-Ja, Planer – nicht);
- „bogen starten“ ohne Plan-Freigabe von einem Agenten;
- „bogen status“ von einem Agenten, auch dem Lead – den Status setzen nur der Mensch und die AMW selbst (automatik).
Jeder Treffer bricht ab, bevor etwas angelegt oder gesetzt ist, und steht im Protokoll (plan_ereignis ART: wer, welcher Weg).
Die Einführungs-Stufe mit Hinweis-Modus (Projekt-Einstellung thema_pflicht, Lead #47635) ist mit A2930 weg (KR28): das Protokoll
der Hinweis-Stufe hatte keinen Treffer (Lead #49358). Bestehende Pakete ohne Thema starten und enden wie bisher – die Sperre
prüft nur das Anlegen. Ein Projekt ohne Themen sperrt nichts: dort gibt es kein Thema, auf das man verweisen könnte.
"""
import json

from . import db, kern, rechte

ART = "sperre_thema"                  # {"wer", "weg", **bezug} (ältere Einträge haben dazu „stufe“)


def _hat_themen(con, pid):
    return bool(con.execute("SELECT 1 FROM thema WHERE projekt_id = ? LIMIT 1", (pid,)).fetchone())


def treffer(con, pid, von, weg, text, nichts="angelegt", **bezug):
    """Ein Weg am Thema vorbei: protokollieren und abbrechen (AmwFehler). Ohne Themen im Projekt: None."""
    if not _hat_themen(con, pid):
        return None
    with db.schreiben(con):
        db.einfuegen(con, "plan_ereignis", projekt_id=pid, zeit_utc=db.jetzt(), von=von, art=ART,
                     text=json.dumps({"wer": von, "weg": weg, **bezug}, ensure_ascii=False))
    raise kern.AmwFehler(f"{text} – nichts {nichts}")


def aufgabe_neu(con, pid, von, thema, ohne_bogen):
    """Vor dem Anlegen (cli aufgabe neu): ohne --thema bzw. mit --ohne-bogen eines Agenten AmwFehler."""
    if not thema:
        treffer(con, pid, von, "aufgabe neu", "Zu welchem Thema gehört die Aufgabe? --thema TH… (amw thema liste) – ohne"
                " fachliches Thema (z. B. ein Fehler ohne erkennbare Herkunft): --thema \"gilt für alle\"")
    if ohne_bogen and not rechte.ist_mensch(von):
        treffer(con, pid, von, "aufgabe neu --ohne-bogen",
                "Ein Arbeitsgang gehört zu genau einem Meilenstein – --bogen M… statt --ohne-bogen (TH200 B4)")


def bogen_neu(con, pid, von, thema, direkt):
    """Vor dem Anlegen eines Meilensteins (planung.bogen_neu): von einem Agenten ohne --thema AmwFehler."""
    if thema or direkt or rechte.ist_mensch(von):
        return
    treffer(con, pid, von, "bogen neu", "Zu welchem Thema gehört der Meilenstein? --thema TH… (TH200 A5)")


def plan_frei(con, pid, bid):
    """Ist der Plan (Feinplan) des Meilensteins freigegeben – und seitdem nicht geändert (Fingerabdruck, planansicht)?"""
    from . import planansicht
    return bool((planansicht._zustaende(con, pid).get((bid, "plan")) or {}).get("an"))


def bogen_starten(con, pid, von, bid):
    """In reihenfolge.starten (eine Stelle für alle Wege: cli, Workbench, Feinplanung): ohne Plan-Freigabe ein Treffer –
    außer beim Menschen: AmwFehler."""
    if rechte.ist_mensch(von) or plan_frei(con, pid, bid):
        return
    treffer(con, pid, von, "bogen starten", "Der Plan des Meilensteins ist nicht freigegeben – gestartet wird nach der"
                   " Plan-Freigabe (amw bogen freigeben M… --art plan --starten)", nichts="gestartet", bogen=bid)


def bogen_status(con, pid, von, bid, status, automatik):
    """Vor dem Setzen des Meilenstein-Status (planung.bogen_status): von einem Agenten AmwFehler."""
    if automatik or rechte.ist_mensch(von):
        return
    treffer(con, pid, von, "bogen status", "Den Meilenstein-Status setzt die AMW aus Arbeitsgängen und Entscheidungen"
                   " (TH200) – nicht ein Agent", nichts="geändert", bogen=bid, status=status)
