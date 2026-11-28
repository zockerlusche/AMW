"""A2291: Die Empfehlung von Lead und Co je Eintrag in „Für dich“ – mit ihrer Folge.

Am 28.11. hat der Mensch eine Empfehlung des Leads nicht gesehen, weil sie nur im Chat stand. Deshalb steht sie jetzt am Eintrag selbst,
in einer Zeile: „Empfehlung (Lead): freigeben – 23 Pakete, ca. 5 Tage“ oder „liegen lassen – bis nach M17“.

Woher sie kommt (die erste, die passt):
1. ausdrücklich: `amw empfehlen <Bezug> --text „freigeben“ [--folge …]` vom Lead oder Co (Bezug: M22, A123, TH5, G3, F12, …);
2. bei einer Frage: die empfohlene Option der Frage;
3. bei Geparktem: „liegen lassen“ mit dem Grund.
Die Folge eines Meilensteins (Pakete, Tage) rechnet die AMW aus Plan und Prognose, wenn --folge fehlt.

Ereignis (plan_ereignis, ohne Schemaänderung): fd_empfehlung {"bezug", "text", "folge"}; das jüngste je Bezug gilt, leerer Text nimmt sie
zurück.
"""
import datetime
import json
import re

from . import db, kern

ART = "fd_empfehlung"
_BEZUG = re.compile(r"^(M|A|TH|G|F|E|N|S)\d+(-[a-z]+)?$")
MAX_TEXT = 200


def setzen(con, pid, von, bezug, text, folge=None):
    """Empfehlung festhalten (Lead oder Co); leerer Text nimmt sie zurück. Rückgabe: Satz für die Ausgabe."""
    if not (kern.ist_lead(con, pid, von) and von != kern.ENTWICKLER or kern.ist_co(con, pid, von)):
        raise kern.AmwFehler("Empfehlungen geben der Lead und der Co-Entwickler")
    bezug = (bezug or "").strip()
    if not _BEZUG.match(bezug):
        raise kern.AmwFehler(f"Bezug „{bezug}“: M<nr>, A<nr>, TH<nr>, G<Fassung>, F<nr> …")
    text = " ".join((text or "").split())[:MAX_TEXT]
    folge = " ".join((folge or "").split())[:MAX_TEXT] or None
    with db.schreiben(con):
        db.einfuegen(con, "plan_ereignis", projekt_id=pid, zeit_utc=db.jetzt(), von=von, art=ART,
                     text=json.dumps({"bezug": bezug, "text": text, "folge": folge}, ensure_ascii=False))
    return f"{bezug}: " + (f"Empfehlung „{text}“" + (f" – {folge}" if folge else "") if text else "Empfehlung zurückgenommen")


def alle(con, pid):
    """{bezug: {"text", "folge", "von", "zeit_utc"}} – die geltenden Empfehlungen."""
    aus = {}
    for r in con.execute("SELECT zeit_utc, von, text FROM plan_ereignis WHERE projekt_id = ? AND art = ? ORDER BY id", (pid, ART)):
        try:
            t = json.loads(r["text"] or "{}")
        except ValueError:
            continue
        if t.get("text"):
            aus[t.get("bezug")] = {"text": t["text"], "folge": t.get("folge"), "von": r["von"], "zeit_utc": r["zeit_utc"]}
        else:
            aus.pop(t.get("bezug"), None)
    return aus


def folge_meilenstein(con, bid, prog):
    """„23 Pakete, ca. 5 Tage“ aus dem Plan (Pakete des Meilensteins) und der Prognose (Start bis Median-Ende); ohne Pakete None."""
    n = con.execute("SELECT count(*) FROM aufgabe WHERE bogen_id = ? AND status NOT IN ('verworfen')", (bid,)).fetchone()[0]
    if not n:
        return None
    p = (prog or {}).get("boegen", {}).get(bid) or {}
    tage = None
    if p.get("start") and p.get("p50"):
        tage = max(1, (datetime.date.fromisoformat(p["p50"]) - datetime.date.fromisoformat(p["start"])).days)
    return {"pakete": n, "tage": tage}
