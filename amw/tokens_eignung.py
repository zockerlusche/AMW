"""A2238 (TH168 MESSEN): die gemessene Eignungstabelle als Werte für die Tokens-Ansicht – je Modell und Pakettyp.

Quelle sind allein die Messzeilen aus eignung.zeilen (nichts von Hand gepflegt, eignung wird nur gelesen). Je Paar
(Modell-Kurzname, Pakettyp) eine Zeile: Anzahl, Anteil ohne Nacharbeit, Kosten und Dauer als Median und P85 (wie
eignung.tabelle), die gemessenen Efforts mit Anzahl und ob die Zeile schon MIN_N Messungen hat. Dazu je Modell eine Summe
über alle Pakettypen. Keine sichtbaren Texte – die Ansicht formatiert selbst.
"""
from . import eignung


def _werte(zs):
    efforts = {}
    for z in zs:
        e = z["paar"].partition("/")[2] or "?"
        efforts[e] = efforts.get(e, 0) + 1
    n = len(zs)
    return {"n": n, "genug": n >= eignung.MIN_N,
            "ohne_anteil": round(sum(1 for z in zs if z["ohne"]) / n, 2) if n else None,
            "kosten_median": eignung._median(z["usd"] for z in zs), "kosten_p85": eignung._p85(z["usd"] for z in zs),
            "kosten_summe": round(sum(z["usd"] for z in zs if z["usd"] is not None), 4) if any(z["usd"] is not None for z in zs)
            else None,
            "dauer_median_s": eignung._median(z["dauer_s"] for z in zs), "dauer_p85_s": eignung._p85(z["dauer_s"] for z in zs),
            "efforts": efforts}


def modell(paar):
    """„opus/high“ → „opus“; fremde Anbieter (anbieter@modell/effort) bleiben ohne den Effort."""
    return (paar or "").rpartition("/")[0] or (paar or "?")


def werte(con, pid, messzeilen=None):
    """{"zeilen": [{"modell", "pakettyp", "n", "genug", "ohne_anteil", "kosten_median", "kosten_p85", "kosten_summe",
    "dauer_median_s", "dauer_p85_s", "efforts"}], "modelle": [{"modell", … dieselben Werte über alle Pakettypen,
    "pakettypen": {typ: n}}], "min_n": MIN_N, "n": Anzahl Messungen}. Sortiert nach Modell, dann Pakettyp."""
    zs = eignung.zeilen(con, pid) if messzeilen is None else messzeilen
    paare, je_modell = {}, {}
    for z in zs:
        m = modell(z["paar"])
        paare.setdefault((m, z["pakettyp"] or "?"), []).append(z)
        je_modell.setdefault(m, []).append(z)
    zeilen = [dict(modell=m, pakettyp=t, **_werte(paare[(m, t)])) for m, t in sorted(paare)]
    modelle = []
    for m in sorted(je_modell):
        typen = {}
        for z in je_modell[m]:
            t = z["pakettyp"] or "?"
            typen[t] = typen.get(t, 0) + 1
        modelle.append(dict(modell=m, pakettypen=typen, **_werte(je_modell[m])))
    return {"zeilen": zeilen, "modelle": modelle, "min_n": eignung.MIN_N, "n": len(zs)}


def zeile(w, modell_, pakettyp):
    """Die Zeile für (Modell, Pakettyp) aus werte() – oder None, wenn es dafür keine Messung gibt."""
    return next((z for z in w["zeilen"] if z["modell"] == modell_ and z["pakettyp"] == pakettyp), None)
