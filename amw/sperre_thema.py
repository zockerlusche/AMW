"""Sperre am Thema vorbei (A2929, TH200 A5/M2): kein Arbeitsgang, kein Meilenstein, kein Start und kein Status an einem Thema vorbei.

Die Sperre wirkt dort, wo die Befehle sie aufrufen: cli.py (aufgabe neu), planung.py (bogen_neu, bogen_status) und
reihenfolge.starten (jeder Start eines Meilensteins).
Wege, die sie prüft:
- „aufgabe neu“ ohne --thema (und ohne --ohne-thema-grund, das bis zum Auffang-Thema A2930 bleibt);
- „aufgabe neu --ohne-bogen“ von einem Agenten;
- „bogen neu“ ohne --thema von einem Agenten (direkte Wege der AMW – Grobplan-Ja, Planer – nicht);
- „bogen starten“ ohne Plan-Freigabe von einem Agenten;
- „bogen status“ von einem Agenten, auch dem Lead – den Status setzen nur der Mensch und die AMW selbst (automatik).
Einführungs-Stufe (Lead #47635) über die Projekt-Einstellung thema_pflicht: aus (Vorgabe) = Hinweis, an = Abbruch vor dem Anlegen
bzw. Setzen. Jeder Treffer steht im Protokoll (plan_ereignis ART: wer, welcher Weg, Stufe) – daran entscheidet A2930, wann der
Hinweis-Modus wegfällt. Ein Projekt ohne Themen sperrt nichts: dort gibt es kein Thema, auf das man verweisen könnte.
"""
import json

from . import db, kern, rechte

ART = "sperre_thema"                  # {"wer", "weg", "stufe": "hinweis" | "abbruch", **bezug}


def stufe(con, pid):
    return "abbruch" if kern.projekt_wahl(con, pid, "thema_pflicht") == "an" else "hinweis"


def _hat_themen(con, pid):
    return bool(con.execute("SELECT 1 FROM thema WHERE projekt_id = ? LIMIT 1", (pid,)).fetchone())


def treffer(con, pid, von, weg, text, nichts="angelegt", **bezug):
    """Ein Weg am Thema vorbei: protokollieren; thema_pflicht=an → AmwFehler, sonst der Hinweis (Text). Ohne Themen: None."""
    if not _hat_themen(con, pid):
        return None
    s = stufe(con, pid)
    with db.schreiben(con):
        db.einfuegen(con, "plan_ereignis", projekt_id=pid, zeit_utc=db.jetzt(), von=von, art=ART,
                     text=json.dumps({"wer": von, "weg": weg, "stufe": s, **bezug}, ensure_ascii=False))
    if s == "abbruch":
        raise kern.AmwFehler(f"{text} – nichts {nichts} (Projekt-Einstellung thema_pflicht=an)")
    return f"Hinweis: {text}"


def aufgabe_neu(con, pid, von, thema, ohne_thema_grund, ohne_bogen):
    """Vor dem Anlegen (cli aufgabe neu). Rückgabe: die Hinweise (Liste), bei thema_pflicht=an AmwFehler."""
    if ohne_thema_grund is not None and not ohne_thema_grund.strip():
        raise kern.AmwFehler("--ohne-thema-grund: bitte einen Grund (z. B. Aufräumen, Fehlerbehebung)")
    aus = []
    if not thema and not ohne_thema_grund:
        aus.append(treffer(con, pid, von, "aufgabe neu",
                           "Zu welchem Thema gehört die Aufgabe? --thema TH… (amw thema liste) – bewusst ohne (interne Pflege, z. B."
                           " Aufräumen, Fehlerbehebung): --ohne-thema-grund \"…\" – ohne Thema steht sie in der Planung unter"
                           " „Paket ohne Thema“"))
    if ohne_bogen and not rechte.ist_mensch(von):
        aus.append(treffer(con, pid, von, "aufgabe neu --ohne-bogen",
                           "Ein Arbeitsgang gehört zu genau einem Meilenstein – --bogen M… statt --ohne-bogen (TH200 B4)"))
    return [x for x in aus if x]


def bogen_neu(con, pid, von, thema, direkt):
    """Vor dem Anlegen eines Meilensteins (planung.bogen_neu). Rückgabe: Hinweis oder None."""
    if thema or direkt or rechte.ist_mensch(von):
        return None
    return treffer(con, pid, von, "bogen neu", "Zu welchem Thema gehört der Meilenstein? --thema TH… (TH200 A5)")


def plan_frei(con, pid, bid):
    """Ist der Plan (Feinplan) des Meilensteins freigegeben – und seitdem nicht geändert (Fingerabdruck, planansicht)?"""
    from . import planansicht
    return bool((planansicht._zustaende(con, pid).get((bid, "plan")) or {}).get("an"))


def bogen_starten(con, pid, von, bid):
    """In reihenfolge.starten (eine Stelle für alle Wege: cli, Workbench, Feinplanung, delta_start): ohne Plan-Freigabe ein Treffer –
    außer beim Menschen. Rückgabe: Hinweis oder None."""
    if rechte.ist_mensch(von) or plan_frei(con, pid, bid):
        return None
    return treffer(con, pid, von, "bogen starten", "Der Plan des Meilensteins ist nicht freigegeben – gestartet wird nach der"
                   " Plan-Freigabe (amw bogen freigeben M… --art plan --starten)", nichts="gestartet", bogen=bid)


def bogen_status(con, pid, von, bid, status, automatik):
    """Vor dem Setzen des Meilenstein-Status (planung.bogen_status). Rückgabe: Hinweis oder None."""
    if automatik or rechte.ist_mensch(von):
        return None
    return treffer(con, pid, von, "bogen status", "Den Meilenstein-Status setzt die AMW aus Arbeitsgängen und Entscheidungen"
                   " (TH200) – nicht ein Agent", nichts="geändert", bogen=bid, status=status)
