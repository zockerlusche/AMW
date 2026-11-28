"""Kosten heute und in der laufenden Woche für den Leitstand v4 (A2234, Lücke aus D2179): nur Werte, keine Texte.

Die Zahlen kommen aus tokens_kosten (A2233): dieselben Posten (Sitzungs-Zähler und erfasste Läufe), dieselbe Summe
(fehlende Werte None, nie 0) und dieselbe Einteilung nach Tag und ISO-Woche in Ortszeit – darum zeigen Leitstand und
Tokens dieselbe Zahl. Je gewähltem Projekt und gesamt (alle Projekte). Liest nur, kein Schema, kein KI-Aufruf.
"""
import datetime

from . import tokens_kosten as tk


def _utc(t):
    return t.astimezone(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _beginn_der_woche(jetzt, zone):
    """Montag 00:00 der laufenden ISO-Woche in Ortszeit (oder `zone`) als UTC-Text."""
    lokal = jetzt.astimezone(zone) if zone is not None else jetzt.astimezone()
    montag = (lokal - datetime.timedelta(days=lokal.weekday())).replace(hour=0, minute=0, second=0, microsecond=0)
    return _utc(montag)


def _teilen(liste, jetzt, zone):
    """(heute, woche) als summe() – eingeteilt mit tk.tag/tk.woche, genau wie tk.auswerten(…, "tag"/"woche")."""
    t, w = tk.tag(_utc(jetzt), zone), tk.woche(_utc(jetzt), zone)
    je_tag, je_woche = tk.auswerten(liste, "tag", zone), tk.auswerten(liste, "woche", zone)
    return je_tag.get(t) or tk.summe([]), je_woche.get(w) or tk.summe([]), t, w


def kosten(con, pid=None, jetzt=None, zone=None):
    """{"tag": „JJJJ-MM-TT“, "woche": „JJJJ-Www“, "projekt_id", "projekt": {"heute", "woche"}, "gesamt": {"heute", "woche"}}.
    Jeder Wert ist tk.summe() (usd, total_cost_usd, Rohwerte, fehlt, luecken, quellen, n). pid=None: "projekt" ist None.
    jetzt: datetime mit Zeitzone (Standard: jetzt), zone: Ortszeit (Standard: die des PCs); bis ausschließlich jetzt+1 s."""
    jetzt = jetzt or datetime.datetime.now(datetime.timezone.utc)
    seit, bis = _beginn_der_woche(jetzt, zone), _utc(jetzt + datetime.timedelta(seconds=1))
    alle = tk.posten(con, seit=seit, bis=bis)
    g_heute, g_woche, tag, woche = _teilen(alle, jetzt, zone)
    aus = {"tag": tag, "woche": woche, "projekt_id": pid, "projekt": None,
           "gesamt": {"heute": g_heute, "woche": g_woche}}
    if pid is not None:
        p_heute, p_woche, _, _ = _teilen([x for x in alle if x["projekt_id"] == pid], jetzt, zone)
        aus["projekt"] = {"heute": p_heute, "woche": p_woche}
    return aus
