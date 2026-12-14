"""A2935 (TH200 Abschnitt D, Fassung 8; Kleinprobe D3911 Fassung 4, Marcel 13.12. F5655 A): Projektweg › 1 Konzept.

Eine Liste aller Themen nach Nummer, Zurückgestellte und Abgelöste/Zurückgezogene darunter eingeklappt. Je Zeile genau ein
Zustand – oder, wenn der Mensch handeln muss, der Knopf an seiner Stelle. Kopf: Themen · freigegeben · anzupassen.
Seitenfenster (fenster): Text der Fassung, Beschlüsse, Baum Meilenstein › Arbeitsgang, Verlauf.

Der Zustand kommt aus dem, was die AMW schon führt (TH200 A3/A4, Lead #48052 F4), ohne eigenes Statusfeld:
- abgelöst / zurückgezogen: thema.status (A2931);
- muss angepasst werden: ein Beschluss nach der Zusammenfassung (themen.veraltet);
- wartet auf dich: themen.status dich/ja/pruefen;
- Entwurf / in Arbeit: themen.status arbeit, vor bzw. nach einer Freigabe;
- gilt für alle: das Auffang-Thema (themen.status quer, A2930) – ruhig, zählt nicht im Kopf;
- freigegeben: nach den verknüpften Meilensteinen (bogen_thema, A2923) – alle fertig = fertig, einer aktiv = in Umsetzung,
  sonst Plan läuft; ohne Verknüpfung „nichts zu bauen“ nur mit Vermerk (themen.nichts_vermerkt), sonst bleibt die Stelle leer (F8: nichts raten).
"""
from . import themen, verknuepfung

GRUPPEN = ("zurueck", "abgeloest")              # unten, eingeklappt; alles andere steht in der einen Liste


def _zustand(t, z, ms, status, nichts):
    """(k, gruppe) – k ist der Schlüssel für Wort und Farbe in der Workbench (pjw_k_<k>)."""
    if status in ("abgeloest", "zurueckgezogen"):
        return status, "abgeloest"
    if z.get("status") == "quer":                    # A2930: das Auffang-Thema – eine ruhige Zeile, kein Freigabe-Weg
        return "quer", None
    gruppe = "zurueck" if ms and all(m["status"] == "zurueckgestellt" for m in ms) else None
    if z.get("markiert"):
        return "markiert", gruppe
    if t.get("veraltet"):
        return "anpassen", gruppe
    s = z.get("status")
    if s in ("dich", "ja", "pruefen"):
        return "dich", gruppe
    if s != "frei":
        return ("arbeit" if z.get("freigegeben") else "entwurf"), gruppe
    lebend = [m for m in ms if m["status"] != "verworfen"]
    if lebend and all(m["status"] == "fertig" for m in lebend):
        return "fertig", gruppe
    if any(m["status"] == "aktiv" for m in lebend):
        return "umsetzung", gruppe
    if lebend:
        return "plan", gruppe
    return ("nichts" if nichts else "leer"), gruppe


def themen_liste(con, pid):
    """Alle Themen des Projekts mit Zustand – nach Nummer. Ersetzt projektweg_seite._themen (KR28); die Felder, die Schritt 2 und das
    Seitenfenster brauchen (handlungen, zur_freigabe …), bleiben dieselben."""
    texte = {}                                                       # A2408: der Thementext steht im Seitenfenster
    for r in con.execute("SELECT f.thema_id, f.nr, f.text FROM thema_fassung f JOIN thema t ON t.id = f.thema_id WHERE t.projekt_id = ?", (pid,)):
        texte.setdefault(r[0], {})[r[1]] = r[2]
    nichts = themen.nichts_vermerkt(con, pid)                     # A2950: der Vermerk statt des Plan-Zustands je Thema
    status = dict(con.execute("SELECT id, status FROM thema WHERE projekt_id = ?", (pid,)).fetchall())
    aus = []
    for t in themen.liste(con, pid):
        z = t.get("zustand") or {}
        fs = texte.get(t["id"]) or {}                                  # P1292: die freigegebene Fassung, sonst die jüngste
        nr = z.get("freigegeben") if z.get("freigegeben") in fs else max(fs, default=None)
        ms = verknuepfung.meilensteine_thema(con, t["id"])
        k, gruppe = _zustand(t, z, ms, status.get(t["id"]), t["id"] in nichts)
        aus.append({"id": t["id"], "name": t["name"], "k": k, "gruppe": gruppe, "status": z.get("status"), "markiert": bool(z.get("markiert")),
                    "freigeben": "freigeben" in themen.handlungen(z),          # A2331: der Mensch gibt auch hier frei
                    "handlungen": list(themen.handlungen(z)),
                    "pfleger": t.get("pfleger"), "grund": z.get("grund"),
                    "ja_fehlt": z.get("ja_fehlt") or [], "ja_warten": z.get("ja_warten") or [],   # A2331/A2351: wessen Ja vor dem Menschen fehlt
                    "ja_wer": z.get("ja_wer") or [],                            # A2555: mit Namen
                    "freigeben_ohne_ja": bool(z.get("freigeben_ohne_ja")),      # A2555: der Mensch darf trotzdem (mit Rückfrage)
                    "zur_freigabe": ({"fassung": z.get("fassung"), "text": fs.get(z.get("fassung"))}   # A2555: zur Freigabe nur die neueste
                                     if z.get("status") in ("dich", "ja", "pruefen") and z.get("fassung") in fs else None),
                    "veraltet": t.get("veraltet"), "gegenlesen": z.get("gegenlesen"), "einwaende_offen": z.get("einwaende_offen"),
                    "text": fs.get(nr) if nr is not None else None, "fassung": nr, "freigegeben": z.get("freigegeben"),
                    "meilensteine": [{"bogen": m["bogen_id"], "nr": m["nr"], "status": m["status"]} for m in ms]})
    aus.sort(key=lambda x: x["id"])
    return aus


def zaehler(liste):
    """Kopf: Themen (ohne Abgelöste/Zurückgezogene und ohne das Auffang-Thema, A2930) · freigegeben · anzupassen."""
    lebend = [x for x in liste if x["gruppe"] != "abgeloest" and x["k"] != "quer"]
    return {"themen": len(lebend), "frei": sum(1 for x in lebend if x["status"] == "frei" and x["k"] != "anpassen"),
            "anpassen": sum(1 for x in lebend if x["k"] == "anpassen")}


def fenster(con, pid, tid):
    """Was das Seitenfenster eines Themas erst beim Öffnen braucht: Baum Meilenstein › Arbeitsgang, gültige Beschlüsse,
    Fassungen und Ereignisse (jüngste zuerst)."""
    t = con.execute("SELECT id, name FROM thema WHERE id = ? AND projekt_id = ?", (tid, pid)).fetchone()
    if not t:
        return None
    baum = [{"bogen": m["bogen_id"], "nr": m["nr"], "titel": m["titel"], "status": m["status"],
             "arbeitsgaenge": [{"id": a["aufgabe_id"], "titel": a["titel"], "status": a["status"]}
                               for a in verknuepfung.arbeitsgaenge_meilenstein(con, m["bogen_id"]) if a["status"] != "verworfen"]}
            for m in verknuepfung.meilensteine_thema(con, tid)]
    beschluesse = [dict(r) for r in con.execute(
        "SELECT id, stichwort FROM beschluss WHERE projekt_id = ? AND thema = ? COLLATE NOCASE AND status = 'gilt' ORDER BY id DESC",
        (pid, t["name"]))]
    fassungen = [dict(r) for r in con.execute(
        "SELECT nr, von, zeit_utc FROM thema_fassung WHERE thema_id = ? ORDER BY nr DESC", (tid,))]
    ereignisse = [{"art": e["art"], "von": e["von"], "zeit_utc": e["zeit_utc"]} for e in themen._ereignisse(con, pid, tid)][::-1]
    return {"thema": tid, "meilensteine": baum, "beschluesse": beschluesse, "fassungen": fassungen, "ereignisse": ereignisse}
