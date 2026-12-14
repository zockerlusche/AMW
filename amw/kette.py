"""Kette TH › M › A (A2923, TH200): für jedes Stück – Thema, Meilenstein, Arbeitsgang – die Kette nach oben und nach unten, in der
Reihenfolge Thema › Meilenstein › Arbeitsgang, aus den gespeicherten Verknüpfungen (amw/verknuepfung.py, A2922), nicht aus Text-Verweisen.

Eine Kette hat immer drei Stellen; was fehlt, steht als „–“ (wie A2385). Hat ein Meilenstein mehrere Themen (B2), steht das erste
(nach Stufe, dann Name) und die Anzahl der weiteren. Die Themen eines Arbeitsgangs sind seine eigenen (aufgabe_thema); hat er keine,
die seines Meilensteins. Nach unten gehört ein Arbeitsgang genau dann zu einem Thema, wenn das Thema in seiner Kette nach oben steht.
erstes_thema (A2938): nur das erste Thema eines Meilensteins oder Arbeitsgangs plus die Anzahl weiterer – für Feinplanung und Umsetzung.
"""
from . import verknuepfung as vk

ARTEN = ("TH", "M", "A")


def _text(th, weitere, m, a):
    erst = "–" if th is None else f"TH{th}" + (f" +{weitere}" if weitere else "")
    return " › ".join((erst, "–" if m is None else f"M{m}", "–" if a is None else f"A{a}"))


def _glied(th_ids, bogen_id, nr, aid):
    """Eine Kette als dict: th (erstes Thema), th_alle, th_weitere, bogen_id, m (Meilenstein-Nr.), a (Arbeitsgang), text."""
    th = th_ids[0] if th_ids else None
    weitere = max(len(th_ids) - 1, 0)
    return {"th": th, "th_alle": list(th_ids), "th_weitere": weitere, "bogen_id": bogen_id, "m": nr, "a": aid,
            "text": _text(th, weitere, nr, aid)}


def _nr(con, bogen_id):
    if bogen_id is None:
        return None
    r = con.execute("SELECT nr FROM bogen WHERE id = ?", (bogen_id,)).fetchone()
    return r["nr"] if r else None


def _themen_m(con, bogen_id):
    return [t["thema_id"] for t in vk.themen_meilenstein(con, bogen_id)] if bogen_id is not None else []


def _themen_a(con, aid, bogen_id):
    eigene = [t["thema_id"] for t in vk.themen_arbeitsgang(con, aid)]
    return eigene or _themen_m(con, bogen_id)


def _bogen_a(con, aid):
    if con.execute("SELECT 1 FROM aufgabe WHERE id = ?", (aid,)).fetchone() is None:
        raise ValueError(f"Kette: Arbeitsgang {aid} gibt es nicht")
    return vk.meilenstein(con, aid)


def _oben_a(con, aid):
    b = _bogen_a(con, aid)
    return _glied(_themen_a(con, aid, b), b, _nr(con, b), aid)


def _unten_m(con, bogen_id, thema=None):
    """Ketten unter dem Meilenstein: je Arbeitsgang eine; ohne Arbeitsgang die des Meilensteins selbst. Mit thema nur die
    Arbeitsgänge, in deren Kette nach oben das Thema steht – und das Thema vorn."""
    nr, aus_m = _nr(con, bogen_id), _themen_m(con, bogen_id)
    ketten = []
    for a in vk.arbeitsgaenge_meilenstein(con, bogen_id):
        ths = [t["thema_id"] for t in vk.themen_arbeitsgang(con, a["aufgabe_id"])] or aus_m
        if thema is not None:
            if thema not in ths:
                continue
            ths = [thema]
        ketten.append(_glied(ths, bogen_id, nr, a["aufgabe_id"]))
    if not ketten:
        ketten.append(_glied([thema] if thema is not None else aus_m, bogen_id, nr, None))
    return ketten


def kette(con, art, nr):
    """Die Kette des Stücks art ("TH" Thema-Nummer, "M" Bogen-Nummer bogen.id, "A" Aufgaben-Nummer) nr.
    Rückgabe {"oben": Kette, "unten": [Ketten]} – jede Kette ein dict (siehe _glied) mit text „TH › M › A“.
    oben: vom Stück bis hinauf zum Thema (das Stück selbst steht drin). unten: je Blatt unter dem Stück eine ganze Kette; beim
    Arbeitsgang leer. Unbekanntes → ValueError."""
    if art not in ARTEN:
        raise ValueError(f"Kette: Art ist eine von {', '.join(ARTEN)}, nicht {art!r}")
    if art == "A":
        return {"oben": _oben_a(con, nr), "unten": []}
    if art == "M":
        if con.execute("SELECT 1 FROM bogen WHERE id = ?", (nr,)).fetchone() is None:
            raise ValueError(f"Kette: Meilenstein {nr} gibt es nicht")
        return {"oben": _glied(_themen_m(con, nr), nr, _nr(con, nr), None), "unten": _unten_m(con, nr)}
    if con.execute("SELECT 1 FROM thema WHERE id = ?", (nr,)).fetchone() is None:
        raise ValueError(f"Kette: Thema {nr} gibt es nicht")
    boegen = [m["bogen_id"] for m in vk.meilensteine_thema(con, nr)]          # nach Stufe, dann Reihenfolge
    for a in vk.arbeitsgaenge_thema(con, nr):                                   # eigenes Thema am Arbeitsgang, Meilenstein ohne es
        if a["bogen_id"] is not None and a["bogen_id"] not in boegen:
            boegen.append(a["bogen_id"])
    unten = [k for b in boegen for k in _unten_m(con, b, thema=nr)]
    return {"oben": _glied([nr], None, None, None), "unten": unten}


def erstes_thema(con, art, nr):
    """A2938: das erste Thema eines Stücks (Meilenstein „M“ oder Arbeitsgang „A“) aus seiner Kette nach oben plus die Anzahl der
    weiteren – {"th", "name", "weitere", "text"} (text „TH5 +2“); ohne Thema th/name None und text „–“. Unbekanntes → ValueError."""
    if art not in ("M", "A"):
        raise ValueError(f"Kette: erstes Thema gibt es für M oder A, nicht {art!r}")
    oben = kette(con, art, nr)["oben"]
    th = oben["th"]
    r = con.execute("SELECT name FROM thema WHERE id = ?", (th,)).fetchone() if th is not None else None
    return {"th": th, "name": r["name"] if r else None, "weitere": oben["th_weitere"],
            "text": "–" if th is None else f"TH{th}" + (f" +{oben['th_weitere']}" if oben["th_weitere"] else "")}
