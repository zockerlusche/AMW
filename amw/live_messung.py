"""A2587: Messung Zeit „fertig programmiert“ → „live“ je Paket (Ziel unter 15 min) – für den Leitstand, mit Tagesmittel.

Nur lesen bis auf das Erfassen, kein Schema. Je Paket zwei Zeitpunkte (UTC-Text), je Zeitpunkt einzeln die beste Quelle:
- fertig programmiert: erfasst (plan_ereignis ART, schritt „fertig“) → Art p: Zustand „abgegeben“ → erste Prüfbitte.
- live: erfasst (schritt „live“) → Art p: Zustand „gemergt“ → fertig_utc der Aufgabe (Auslieferung).
Je Schritt zählt der erste erfasste Zeitpunkt. Liegt „live“ vor „fertig“ (z. B. Auslieferung ohne Prüfbitte), ist die Dauer 0.
Ein Paket ohne „fertig programmiert“ wird nicht gemessen (Lücke, nicht geschätzt). Fertig, aber noch nicht live: offen, mit der
bisher gelaufenen Zeit (laeuft_s) bis jetzt.
Tag = Ortszeit des PCs (wie messung._tag); ein Paket zählt an dem Tag, an dem es live ging. Ziel: dauer_s < ZIEL_S.
"""
import datetime
import json
import statistics

from . import db, kern, messung

ART = "live_messung"                              # plan_ereignis {"schritt": "fertig" | "live"}
SCHRITTE = ("fertig", "live")
ZIEL_S = 15 * 60
TAGE = 7


def _utc(d):
    return d.astimezone(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def erfassen(con, pid, aid, schritt, zeit_utc=None, von="AMW"):
    """Zeitpunkt „fertig“ oder „live“ eines Pakets festhalten (Vorgabe: jetzt). Rückgabe: der Zeitpunkt (UTC-Text)."""
    if schritt not in SCHRITTE:
        raise kern.AmwFehler(f"Schritt „{schritt}“ unbekannt – erlaubt: {', '.join(SCHRITTE)}")
    if not con.execute("SELECT 1 FROM aufgabe WHERE id = ? AND projekt_id = ?", (aid, pid)).fetchone():
        raise kern.AmwFehler(f"A{aid} gibt es in diesem Projekt nicht")
    zeit = zeit_utc or db.jetzt()
    with db.schreiben(con):
        db.einfuegen(con, "plan_ereignis", projekt_id=pid, zeit_utc=zeit, von=von, art=ART, aufgabe_id=aid,
                     text=json.dumps({"schritt": schritt}, ensure_ascii=False))
    return zeit


def _erfasst(con, pid, aid):
    """{schritt: erster erfasster Zeitpunkt}."""
    aus = {}
    for r in con.execute("SELECT zeit_utc, text FROM plan_ereignis WHERE projekt_id = ? AND aufgabe_id = ? AND art = ?"
                         " ORDER BY zeit_utc, id", (pid, aid, ART)):
        try:
            s = json.loads(r["text"] or "{}").get("schritt")
        except (ValueError, AttributeError):
            continue
        if s in SCHRITTE and s not in aus:
            aus[s] = r["zeit_utc"]
    return aus


def paket(con, pid, aid, jetzt=None):
    """{"aufgabe", "fertig_utc", "live_utc", "dauer_s", "im_ziel", "offen", "laeuft_s", "quelle": {schritt: Quelle}} – None, wenn es
    die Aufgabe nicht gibt oder sie noch nicht fertig programmiert ist."""
    jetzt = jetzt or datetime.datetime.now(datetime.timezone.utc)
    a = con.execute("SELECT status, fertig_utc FROM aufgabe WHERE id = ? AND projekt_id = ?", (aid, pid)).fetchone()
    if not a:
        return None
    from . import arbeitspaket
    try:
        zp = arbeitspaket.zeitpunkte(con, aid) or {}
    except Exception:                                    # noqa: BLE001 – eine Messung darf den Leitstand nie verhindern
        zp = {}
    e = _erfasst(con, pid, aid)
    quelle = {}
    if e.get("fertig"):
        fertig, quelle["fertig"] = e["fertig"], "erfasst"
    elif zp.get("abgegeben"):
        fertig, quelle["fertig"] = zp["abgegeben"], "abgegeben"
    else:
        fertig = con.execute("SELECT min(angefragt_utc) FROM pruefung WHERE aufgabe_id = ?", (aid,)).fetchone()[0]
        quelle["fertig"] = "pruefbitte" if fertig else None
    if not fertig:
        return None
    if e.get("live"):
        live, quelle["live"] = e["live"], "erfasst"
    elif zp.get("gemergt"):
        live, quelle["live"] = zp["gemergt"], "gemergt"
    elif a["status"] == "fertig" and a["fertig_utc"]:
        live, quelle["live"] = a["fertig_utc"], "ausgeliefert"
    else:
        live, quelle["live"] = None, None
    t_fertig = messung._t(fertig)
    dauer = round(max(0.0, (messung._t(live) - t_fertig).total_seconds())) if live else None
    return {"aufgabe": aid, "fertig_utc": fertig, "live_utc": live, "dauer_s": dauer,
            "im_ziel": None if dauer is None else dauer < ZIEL_S, "offen": live is None,
            "laeuft_s": round(max(0.0, (jetzt - t_fertig).total_seconds())) if live is None else None, "quelle": quelle}


def _kandidaten(con, pid, von_utc, bis_utc):
    """Aufgaben, die im Zeitraum live gegangen sein können: fertig im Zeitraum, mit erfasstem Zeitpunkt darin, oder noch offen."""
    ids = set()
    for sql, p in (("SELECT id FROM aufgabe WHERE projekt_id = ? AND fertig_utc >= ? AND fertig_utc < ?", (pid, von_utc, bis_utc)),
                   ("SELECT DISTINCT aufgabe_id FROM plan_ereignis WHERE projekt_id = ? AND art = ? AND zeit_utc >= ? AND zeit_utc < ?"
                    " AND aufgabe_id IS NOT NULL", (pid, ART, von_utc, bis_utc)),
                   ("SELECT id FROM aufgabe WHERE projekt_id = ? AND status NOT IN ('fertig', 'verworfen') AND begonnen_utc IS NOT NULL",
                    (pid,))):
        ids.update(r[0] for r in con.execute(sql, p))
    return sorted(ids)


def _mittel(xs):
    return round(statistics.mean(xs)) if xs else None


def _median(xs):
    return round(statistics.median(xs)) if xs else None


def leitstand(con, pid, tag=None, jetzt=None):
    """Für den Leitstand: die Pakete, die am Ortszeit-Tag `tag` (ISO, Vorgabe heute) live gingen, mit Dauer fertig → live,
    Tagesmittel und Median, Anzahl im/über dem Ziel, dazu die offenen (fertig programmiert, noch nicht live)."""
    jetzt = jetzt or datetime.datetime.now(datetime.timezone.utc)
    tag = tag or jetzt.astimezone().date().isoformat()
    beginn = datetime.datetime.combine(datetime.date.fromisoformat(tag), datetime.time()).astimezone()
    von_utc, bis_utc = _utc(beginn - datetime.timedelta(days=1)), _utc(beginn + datetime.timedelta(days=2))  # Rand: Ortszeit/erfasst
    pakete, offen = [], []
    for aid in _kandidaten(con, pid, von_utc, bis_utc):
        m = paket(con, pid, aid, jetzt)
        if not m:
            continue
        if m["offen"]:
            offen.append(m)
        elif messung._tag(m["live_utc"]) == tag:
            pakete.append(m)
    pakete.sort(key=lambda m: (m["live_utc"], m["aufgabe"]))
    offen.sort(key=lambda m: (m["fertig_utc"], m["aufgabe"]))
    dauern = [m["dauer_s"] for m in pakete]
    mittel = _mittel(dauern)
    return {"tag": tag, "ziel_s": ZIEL_S, "anzahl": len(pakete), "mittel_s": mittel, "median_s": _median(dauern),
            "max_s": max(dauern) if dauern else None, "im_ziel": sum(1 for m in pakete if m["im_ziel"]),
            "ueber_ziel": sum(1 for m in pakete if not m["im_ziel"]),
            "mittel_im_ziel": None if mittel is None else mittel < ZIEL_S, "pakete": pakete, "offen": offen}


def tage(con, pid, anzahl=TAGE, jetzt=None):
    """Die letzten `anzahl` Ortszeit-Tage (ältester zuerst, heute zuletzt) je mit leitstand() – für den Verlauf im Leitstand."""
    jetzt = jetzt or datetime.datetime.now(datetime.timezone.utc)
    heute = jetzt.astimezone().date()
    return [leitstand(con, pid, (heute - datetime.timedelta(days=i)).isoformat(), jetzt) for i in range(anzahl - 1, -1, -1)]
