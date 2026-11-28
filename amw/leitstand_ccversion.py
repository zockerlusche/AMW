"""A2227 (Lücke aus D2179): Daten des Leitstands v4 – die eingesetzte Claude-Code-Version und, falls die AMW sie kennt, der
Stand der Versionsprobe. Nur lesend über amw.versionsprobe (installiert, geprueft, proben, die Ereignisse der Freigabe); die
Probe selbst bleibt unverändert. Werte, keine sichtbaren Texte – die Seite macht daraus Sätze.

daten(con, version=None) → {
  "version":  installierte Version („2.1.330“) oder None (nicht ermittelbar),
  "geprueft": True/False, None ohne Version,
  "gesperrt": True, wenn Arbeiter wegen der Version nicht starten (Startregel 11: ermittelt, aber nicht geprüft),
  "herkunft": wie die Version geprüft ist – "grundbestand" | "probe" | "hand" | None (nicht geprüft oder ohne Version),
  "probe":    None (keine Probe für diese Version bekannt) oder
              {"zustand": "laeuft" | "bestanden" | "nicht bestanden" | "unklar", "angestossen_utc", "ende_utc",
               "dokument" (Nummer des Berichts oder None), "lauf" (Nummer oder None), "versuche" (Zahl der Anstöße)}
}
Nur die Probe der Version selbst zählt (Anbieter-Proben, A1931, nicht). Mehrere Probe-Ereignisse: das neueste gilt.
"""
from . import versionsprobe

LAEUFT = "laeuft"
HERKUNFT_GRUNDBESTAND = "grundbestand"
HERKUNFT_PROBE = "probe"
HERKUNFT_HAND = "hand"


def _grundbestand():
    from . import arbeiter
    return tuple(arbeiter.GEPRUEFT)


def _herkunft(con, version):
    """Wie die Version geprüft ist; ein eingetragenes Ereignis geht vor dem Grundbestand (es ist die jüngere Aussage)."""
    eintraege = [e for e in versionsprobe._ereignisse(con, versionsprobe.GEPRUEFT_ART) if e.get("version") == version]
    if eintraege:
        return HERKUNFT_HAND if eintraege[-1].get("hand") else HERKUNFT_PROBE
    if version in _grundbestand():
        return HERKUNFT_GRUNDBESTAND
    return None


def _probe(con, version):
    ereignisse = versionsprobe.proben(con, version)
    if not ereignisse:
        return None
    letzte = ereignisse[-1]
    angestossen = [e for e in ereignisse if e.get("schritt") == "angestossen"]
    ende = letzte if letzte.get("schritt") == "ende" else None
    return {"zustand": (ende.get("ergebnis") or "unklar") if ende else LAEUFT,
            "angestossen_utc": angestossen[-1]["zeit_utc"] if angestossen else None,
            "ende_utc": ende["zeit_utc"] if ende else None,
            "dokument": ende.get("dokument") if ende else None,
            "lauf": ende.get("lauf") if ende else None,
            "versuche": len(angestossen)}


def daten(con, version=None):
    """Werte für den Leitstand v4 – Aufbau: Kopf dieses Moduls. version: vorgegeben (Tests), sonst die installierte."""
    v = version if version is not None else versionsprobe.installiert()
    if not v:
        return {"version": None, "geprueft": None, "gesperrt": False, "herkunft": None, "probe": None}
    ok = v in versionsprobe.geprueft(con)
    return {"version": v, "geprueft": ok, "gesperrt": not ok, "herkunft": _herkunft(con, v) if ok else None,
            "probe": _probe(con, v)}
