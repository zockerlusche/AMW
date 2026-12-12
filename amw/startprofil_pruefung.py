"""A2827 (TH169 „Startprofile“, B2897, A1881): die Vorabprüfung eines Startprofils – nur lesen, nichts ändern, nichts starten.

pruefen(con, pid, kennung) → {"start": bool, "befunde": [{"pruefung", "befund": "ok"|"rot", "grund"}]}. Geprüft wird:
- laeuft: läuft die Kennung schon (steuerung.laeuft)?
- ordner: ist der Ordner im Profil eingetragen und da?
- ort: liegt er, wo Agenten arbeiten dürfen – unter dem Projektordner (kern.projekt_ordner) oder dem Work-Verzeichnis des Projekts
  (Platz-Wurzel bzw. Arbeitsordner aus den Einstellungen; ordnerregeln.agent_ordner, A2782)?
- zwilling: gäbe es einen Zwilling, etwa unter einem fremden Live-Ordner (steuerung.zwilling)?
- hook: hat der Ordner den AMW-Hook auf den AMW-Ordner (ordnerregeln.agent_hook)?
- geheimnis: enthält das Profil kein Geheimnis (geheimnis.pruefen, G13; genannt wird nur die Art, nie der Wert)?
Start ist nur, wenn kein Befund rot ist. Die Warnung bei doppelter Sitzungs-ID (TH169: Stufe 2) gehört nicht dazu; den Anschluss
an den Agentenstart macht ein eigenes Paket.
"""
import os

from . import kern, ordnerregeln

PRUEFUNGEN = ("laeuft", "ordner", "ort", "zwilling", "hook", "geheimnis")


def _geheimnisse(p):
    from . import geheimnis                                # der Geheimnis-Prüfer der AMW (G13) – ein Weg je Sache
    texte = [str(p.get(k) or "") for k in ("ordner", "modell", "startsatz", "denkstufe", "rechte")] + [str(x) for x in p.get("zusatzordner") or []]
    return sorted({f["art"] for t in texte for f in geheimnis.pruefen(t, "Startprofil")})


def pruefen(con, pid, kennung):
    from . import steuerung
    p = steuerung.profil(con, pid, kennung)
    befunde = []

    def befund(pruefung, grund_rot, grund_ok):
        befunde.append({"pruefung": pruefung, "befund": "rot" if grund_rot else "ok", "grund": grund_rot or grund_ok})

    befund("laeuft", f"{kennung} läuft schon" if steuerung.laeuft(con, pid, kennung) else None, f"{kennung} läuft nicht")
    ordner = (p["ordner"] or "").strip()
    da = bool(ordner) and os.path.isdir(ordner)
    befund("ordner", None if da else (f"Ordner {ordner} gibt es nicht" if ordner else "kein Ordner im Profil"), f"Ordner {ordner} ist da")
    if da:
        pr = next((x for x in ordnerregeln.projekte(con) if x["id"] == pid), None) or {"ordner": None, "arbeit": None, "platz_wurzel": None}
        ort = ordnerregeln.agent_ordner(ordner, pr["ordner"], ordnerregeln.work(pr))
        befund("ort", None if ort["erlaubt"] else ort["grund"], f"{ordner} liegt unter dem Projektordner oder dem Work-Verzeichnis")
        befund("zwilling", steuerung.zwilling(con, pid, p), "kein Zwilling")
        h = ordnerregeln.agent_hook(ordner)
        befund("hook", None if h["erlaubt"] else f"{h['grund']} – einrichten: {kern.BEFEHL} einrichten agenten-ordner {ordner} --projekt {p['projekt']}",
               "der AMW-Hook ist da")
    else:
        for x in ("ort", "zwilling", "hook"):
            befund(x, "nicht prüfbar ohne Ordner", "")
    arten = _geheimnisse(p)
    befund("geheimnis", f"das Profil enthält etwas wie ein Geheimnis ({', '.join(arten)}) – Geheimnisse gehören nie ins Profil" if arten else None,
           "kein Geheimnis im Profil")
    return {"start": not any(b["befund"] == "rot" for b in befunde), "befunde": befunde}
