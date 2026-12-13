"""Besprechen je Stück (A2934): zu einem Stück – Thema, Meilenstein, Arbeitsgang – die Kette nach oben und unten (amw/kette.py, A2923)
und der gespeicherte Gesprächsverlauf dieses Stücks; neue Beiträge werden gespeichert.

Grundlage ist der Begleiter (TH177, amw/onboarding_agent.py): der Verlauf je Stück liegt in der Begleiter-Sitzung des Projekts unter
„besprechen“, je Kennung (TH…, M…, A…) eine Liste von Beiträgen {wer, text, zeit_utc} – wie der Verlauf des Begleiters. Gibt es noch
keine Sitzung, entsteht sie mit dem ersten Beitrag (begleiter_anlegen); Lesen legt nichts an. Der Text wird unverändert gespeichert (KR9).
Gelesen und geschrieben wird nur im eigenen Projekt: ein Stück eines anderen Projekts gibt es hier nicht.
"""
import threading

from . import kern, kette as kette_mod, onboarding_agent as oa

TABELLE = {"TH": "thema", "M": "bogen", "A": "aufgabe"}
WER = ("mensch", "agent", "amw")                     # wie im Verlauf des Begleiters
_SPERRE = threading.Lock()                           # Beiträge nie gleichzeitig in dieselbe Sitzungsdatei


def _pruefen(con, pid, art, nr):
    """Art und Nummer des Stücks prüfen → (art, nr, kennung). Das Stück muss im Projekt pid liegen."""
    if art not in TABELLE:
        raise kern.AmwFehler(f"Besprechen: Art ist eine von {', '.join(TABELLE)}, nicht {art!r}")
    try:
        nr = int(nr)
    except (TypeError, ValueError):
        raise kern.AmwFehler(f"Besprechen: keine Nummer: {nr!r}") from None
    r = con.execute(f"SELECT projekt_id FROM {TABELLE[art]} WHERE id = ?", (nr,)).fetchone()
    if r is None or r[0] != pid:
        raise kern.AmwFehler(f"Besprechen: {art}{nr} gibt es in diesem Projekt nicht")
    return art, nr, f"{art}{nr}"


def _verlauf(z, kennung):
    return list(((z or {}).get("besprechen") or {}).get(kennung) or [])


def kontext(con, pid, art, nr):
    """Was „Besprechen“ zum Stück braucht: {"stueck": {art, nr, kennung}, "kette": {"oben", "unten"} (wie kette.kette),
    "verlauf": [{wer, text, zeit_utc}] (älteste zuerst), "sitzung": id der Begleiter-Sitzung oder None}."""
    art, nr, kennung = _pruefen(con, pid, art, nr)
    z = oa.begleiter_sitzung(con, pid)
    return {"stueck": {"art": art, "nr": nr, "kennung": kennung}, "kette": kette_mod.kette(con, art, nr),
            "verlauf": _verlauf(z, kennung), "sitzung": z["id"] if z else None}


def beitrag(con, pid, art, nr, text, wer="mensch"):
    """Einen Beitrag zum Stück speichern (Wortlaut unverändert) und den neuen Kontext zurückgeben. Leerer Text oder unbekanntes
    wer → AmwFehler."""
    art, nr, kennung = _pruefen(con, pid, art, nr)
    if wer not in WER:
        raise kern.AmwFehler(f"Besprechen: wer ist eins von {', '.join(WER)}, nicht {wer!r}")
    if not isinstance(text, str) or not text.strip():
        raise kern.AmwFehler("Besprechen: leerer Beitrag")
    with _SPERRE:
        z = oa.begleiter_anlegen(con, pid)
        z = oa.laden(z["id"])                        # frisch lesen – der Begleiter schreibt dieselbe Datei
        z.setdefault("besprechen", {}).setdefault(kennung, []).append({"wer": wer, "text": text, "zeit_utc": oa._jetzt()})
        oa.speichern(z)
    return kontext(con, pid, art, nr)
