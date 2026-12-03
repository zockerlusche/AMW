"""A2235 (Leitstand v4, Kleinprobe A2218/D2178): die EINE Stelle, an der die Datenbausteine des Leitstands v4 je Abruf
zusammengesetzt werden – ein Aufruf je Baustein (A2225–A2234), keine weiteren Abfragen. Die Seite holt das über
/api/leitstand_system, gleichzeitig mit /api/leitstand (A2006/A2214, höchstens 60 Abfragen). Fehlt dieser Teil, zeigt sie den
anderen trotzdem. Das Stand-Modul (A2154) hängt das später nur um.

Jeder Baustein für sich: scheitert einer, steht er als None da und sein Name unter "fehlt" – die übrigen kommen trotzdem.
Nur Werte und Schlüssel, keine sichtbaren Texte (die baut 17-leitstand.js). Liest nur.
"""
import logging

from . import einmal, stand

log = logging.getLogger(__name__)


def _bausteine():
    from . import (leitstand_abschluss, leitstand_ccversion, leitstand_konzeptaenderung, leitstand_kosten, leitstand_plaetze,
                   leitstand_protokoll, leitstand_statuszeile, leitstand_sync, leitstand_warten)
    return (
        ("status", lambda con, pid: leitstand_statuszeile.statuszeile(con, pid)),                   # A2225
        ("sync", lambda con, pid: leitstand_sync.daten()),                                          # A2226
        ("version", lambda con, pid: leitstand_ccversion.daten(con)),                               # A2227
        ("protokoll", lambda con, pid: stand.teil(con, pid, "protokoll",                           # A2228; A2158: nur Datenbank
                                                  lambda c, p: leitstand_protokoll.strom(c, p, PROTOKOLL))),
        ("warten", lambda con, pid: leitstand_warten.daten(con, pid)),                              # A2229
        ("plaetze", lambda con, pid: leitstand_plaetze.plaetze(con, pid)),                          # A2230
        ("abschluss", lambda con, pid: leitstand_abschluss.eintraege(con, pid, ABSCHLUSS)),         # A2231
        ("konzept", lambda con, pid: leitstand_konzeptaenderung.daten(con, pid)),                   # A2232
        ("kosten", lambda con, pid: stand.teil(con, pid, "kosten", leitstand_kosten.kosten, "tag")),   # A2234; A2158: heute/Woche
    )


PROTOKOLL = 30            # so viele Einträge des Live-Protokolls zeigt die Seite höchstens
ABSCHLUSS = 5             # so viele Abschlussprüfungen kommen in „Zuletzt“


def system(con, pid):
    """{name: Daten des Bausteins | None, …, "fehlt": [name …]} – in einem einmal.merken (geteilte Lesungen nur einmal)."""
    aus, fehlt = {}, []
    with einmal.merken(con):
        for name, f in _bausteine():
            try:
                aus[name] = f(con, pid)
            except Exception as e:                       # noqa: BLE001 – ein Baustein darf den Leitstand nie leer machen
                log.warning("Leitstand-Baustein %s: %s: %s", name, type(e).__name__, e)
                aus[name] = None
                fehlt.append(name)
    aus["fehlt"] = fehlt
    return aus
