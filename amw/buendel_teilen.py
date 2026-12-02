"""Rotes Bündel teilen (A2122): halbieren, bis das schuldige Paket feststeht.

`teilen` ist rein – keine Datenbank, kein git, keine Uhr: den Gesamtlauf macht der übergebene Prüfer.
- Jede Hälfte läuft auf dem, was schon grün ist (in der Reihenfolge des Bündels). So läuft nie ein Paket ohne seinen Vorgänger, und
  zwei Pakete, die nur zusammen rot sind, werden gefunden: schuldig ist das spätere.
- Hälfte grün → sie zählt zum Grünen, das schuldige Paket steckt im Rest. Hälfte rot → dort weiter. Bleibt eines, steht es fest; es
  geht als Befund heraus, seine Nachfolger warten. Danach läuft alles Übrige zusammen: grün → fertig, rot → nächstes schuldiges.
- Freigegeben wird nur eine Menge, die genau so grün gelaufen ist.
- Beschuldigt wird nie auf Verdacht: wäre es das erste Paket auf main, läuft zuerst main allein (rot → BASIS_ROT); waren alle
  Hälften grün, läuft das Ganze noch einmal (grün → WACKELIG). Ein Lauf ohne klares Ergebnis hält an (UNKLAR). In diesen drei
  Fällen wird nichts freigegeben; schon feststehende Befunde bleiben.
- Pakete der Release-Kette (Regel release_main aus buendel_zusammensetzen) sind als „Lead liest“ markiert, ebenso Pakete ohne
  Einordnung. Ist eines davon unter den grünen, gibt der Lead die Menge frei, sonst die AMW.
- Zusammen (A2298): „nach“ (vor, dazu ein Wartegrund A<n> auf ein früheres Paket) hält schon die Reihenfolge – nie ein Lauf ohne den
  Vorgänger, die Nachfolger eines schuldigen Pakets warten. Pakete, die sich gegenseitig brauchen (Paare aus `zusammen`, etwa eine
  Testdatei, die ein Modul des anderen nennt), bilden eine Gruppe; halbiert wird nur zwischen Gruppen, jeder Lauf in der Reihenfolge des
  Bündels. Eine schuldige Gruppe geht als Befund je Paket heraus („gruppe“ nennt die anderen) – sonst trennte das Teilen eine
  Korrektur von dem, was sie korrigiert, und alle Teile wären rot.
- Wächter (A2298): meldet der Prüfer bei einem roten Lauf „waechter“ (Gesamtlauf nach den Wächter-Modulen abgebrochen), wird nicht
  weiter halbiert – Status WAECHTER, die Meldung nennt die Wächter-Fehler für den Lead, nichts wird frei.
- Eine Gruppe auflösen (A2377, Marcel 02.12.: Teilen soll das Hinterherrennen verhindern – Schuldigen raus, Rest ausliefern): Nie
  läuft dieselbe Menge zweimal – was schon lief (auch der rote Bündel-Lauf, `rot`), gilt mit seinem Ergebnis. Ist nur noch eine
  Gruppe übrig, deren Lauf rot war, ordnet das Teilen die roten Module den Paketen zu (`beruehrt`: welche Testmodule ein Paket
  berühren kann). Gehören alle roten Module zu genau einem Paket mit bekannter Zuordnung, ist es schuldig, ohne eigenen Lauf; der Rest läuft ohne es.
  Sonst läuft die Gruppe je Kandidat einmal ohne ihn (Paare sind kein Zwang, nur ein Konfliktrisiko), höchstens KANDIDATEN_MAX
  Läufe: zuerst die Pakete mit den meisten roten Modulen, dann die übrigen, jeweils spätere zuerst. Der erste grüne Lauf
  ohne einen Kandidaten belegt ihn als schuldig; bleibt jeder rot → UNKLAR.
"""
import copy

from .buendel_zusammensetzen import RELEASE_MAIN

GETEILT, BASIS_ROT, WACKELIG, UNKLAR, WAECHTER = "geteilt", "basis_rot", "wackelig", "unklar", "waechter"
EINORDNUNG = "einordnung"                                         # Regel aus buendel_zusammensetzen: Einordnung nicht möglich
KANDIDATEN_MAX = 3                                                # A2377: Läufe je Gruppe ohne je einen Kandidaten


class _Halt(Exception):
    def __init__(self, status, meldung):
        super().__init__(meldung)
        self.status, self.meldung = status, meldung


def lead_gruende(p):
    """Warum der Lead das Paket liest: [(Regel, Begründung)] – leer = muss er nicht."""
    if p.get("gruende") is None:
        return [(EINORDNUNG, "Paket ist nicht eingeordnet")]
    return [(r, g) for r, g in p["gruende"] if r in (RELEASE_MAIN, EINORDNUNG)]


def _pruefen(reihe, vor):
    ids = [p["id"] for p in reihe]
    if not ids:
        raise ValueError("leeres Bündel")
    if len(set(ids)) != len(ids):
        raise ValueError("ein Paket steht doppelt im Bündel")
    stelle = {i: n for n, i in enumerate(ids)}
    for i in ids:
        for v in vor.get(i, ()):
            if v in stelle and stelle[v] >= stelle[i]:
                raise ValueError(f"A{i} steht vor seinem Vorgänger A{v}")


def gruppen(reihe, vor, zusammen=()):
    """A2298: Pakete in Gruppen, die zusammen bleiben – verbunden über die Paare aus zusammen. Reihenfolge: nach dem ersten Paket jeder
    Gruppe, darin wie im Bündel. Liegt ein Vorgänger (vor) eines Mitglieds hinter dem ersten Paket der Gruppe, gehört er dazu – sonst
    liefe die Gruppe ohne ihn."""
    ids = [p["id"] for p in reihe]
    stelle = {i: n for n, i in enumerate(ids)}
    oben = {i: i for i in ids}

    def wurzel(i):
        while oben[i] != i:
            oben[i] = oben[oben[i]]
            i = oben[i]
        return i
    for a, b in zusammen:
        if a in oben and b in oben:
            oben[wurzel(a)] = wurzel(b)
    while True:
        erstes = {}
        for i in ids:
            erstes.setdefault(wurzel(i), stelle[i])
        dazu = [(i, v) for i in ids for v in vor.get(i, ()) if v in oben and wurzel(v) != wurzel(i) and stelle[v] > erstes[wurzel(i)]]
        if not dazu:
            break
        for i, v in dazu:
            oben[wurzel(v)] = wurzel(i)
    reihen = {}
    for p in reihe:
        reihen.setdefault(wurzel(p["id"]), []).append(p)
    return list(reihen.values())


def teilen(reihe, pruefer, vor=None, zusammen=(), rot=None, beruehrt=None):
    """reihe: Pakete des roten Bündels in seiner Reihenfolge (wie „drin“ von buendel_zusammensetzen, je mit „id“ und „gruende“) ·
    pruefer(pakete): Gesamtlauf über main + genau diese Pakete (leer = nur main) → {"ok": True|False, "meldung", "waechter"}; jedes
    andere ok und jeder Fehler heißt: kein Ergebnis; „waechter“ (Text) bei rot: nur die Wächter liefen, sie waren rot → WAECHTER. Lässt
    sich die Menge nicht zusammensetzen, ist das rot · vor: {id: [Vorgänger]} · zusammen: weitere Paare (a, b), die zusammen bleiben.
    Rückgabe {"status", "meldung" (None bei GETEILT), "frei", "freigabe", "befunde", "wartet", "lead_liest", "laeufe"}:
    frei: grüne Pakete, je mit „lead_liest“ · freigabe: wer sie freigibt, AMW|Lead (None = nichts frei) · befunde: je schuldigem
    Paket {"aufgabe", "titel", "art", "zweig", "kopf", "agent", "meldung", "nach" (lief auf diesen grünen Paketen), "lead_liest",
    "gruppe" (nur bei einer Gruppe: die anderen Pakete darin)} ·
    wartet: der Rest, je mit „grund“ und „lead_liest“ · lead_liest: [{"aufgabe", "gruende"}] zum Markieren · laeufe: was lief,
    [{"pakete", "ok", "meldung"}]. Jedes Paket steht in genau einer der Listen frei, befunde, wartet.
    A2377: rot = der rote Bündel-Lauf über die ganze reihe {"meldung", "module": [rote Testmodule]} – diese Menge läuft dann nicht
    noch einmal; der Prüfer darf „rot“ (Liste der roten Module) mitgeben · beruehrt: {id: Testmodule, die das Paket berühren kann}
    (fehlt ein Paket, berührt es alle). Ein Befund aus der Zuordnung trägt „zuordnung“ (seine roten Module)."""
    reihe, vor = list(reihe), {k: list(v) for k, v in (vor or {}).items()}
    _pruefen(reihe, vor)
    gruende = {p["id"]: lead_gruende(p) for p in reihe}
    laeufe, befunde, wartet = [], [], []
    stelle = {p["id"]: n for n, p in enumerate(reihe)}
    flach = lambda gs: sorted((p for g in gs for p in g), key=lambda p: stelle[p["id"]])   # jeder Lauf in der Reihenfolge des Bündels
    schluessel = lambda gs: tuple(p["id"] for p in flach(gs))
    gelaufen = {}                                                 # A2377: (ids) → (ok, Meldung, rote Module) – nie zweimal dieselbe Menge
    if rot is not None:
        gelaufen[schluessel([reihe])] = (False, str(rot.get("meldung") or "Bündel rot").strip(), list(rot.get("module") or []))

    def lauf(gs):
        teil = flach(gs)
        ids = [p["id"] for p in teil]
        if tuple(ids) in gelaufen:
            return gelaufen[tuple(ids)][:2]
        try:
            a = pruefer(copy.deepcopy(teil))
        except Exception as x:                                    # noqa: BLE001 – ohne Ergebnis wird niemand beschuldigt
            a = {"ok": None, "meldung": f"{type(x).__name__}: {x}"[:500]}
        a = a if isinstance(a, dict) else {}
        ok, meldung = a.get("ok"), str(a.get("meldung") or "").strip()
        ok = ok if isinstance(ok, bool) else None
        laeufe.append({"pakete": ids, "ok": ok, "meldung": meldung})
        w = str(a.get("waechter") or "").strip()
        if ok is False and w:                                     # A2298: nur die Wächter liefen – Halbieren fände nur dieselben Fehler
            raise _Halt(WAECHTER, "Wächter rot (" + (", ".join(f"A{i}" for i in ids) or "main") + ") – nicht weiter geteilt: " + w[:1500])
        if ok is None:
            raise _Halt(UNKLAR, "Gesamtlauf ohne Ergebnis (" + (", ".join(f"A{i}" for i in ids) or "main") + ")" + (f": {meldung}" if meldung else ""))
        r = a.get("rot")
        gelaufen[tuple(ids)] = (ok, meldung or "Gesamtlauf rot (ohne Meldung)", [str(m) for m in r] if isinstance(r, (list, tuple)) else [])
        return gelaufen[tuple(ids)][:2]

    def zugeordnet(p, module):
        b = (beruehrt or {}).get(p["id"])
        return set(module) if b is None else set(module) & set(b)

    def ohne_ihn(g, c):
        """c und alles in g, das (über vor) nach ihm kommt."""
        weg, neu = {c["id"]}, True
        while neu:
            neu = {p["id"] for p in g if p["id"] not in weg and set(vor.get(p["id"], ())) & weg}
            weg |= neu
        return weg

    def aufloesen(gruen, g, unbelegt):
        """A2377: die einzige übrige Gruppe g, deren Lauf (gruen + g) rot war → (Grünes, schuldiges Paket, Meldung, Zuordnung oder None)."""
        _, meldung, module = gelaufen[schluessel(gruen + [g])]
        if unbelegt and not gruen:                                # schon einmal ohne Lauf beschuldigt, Rest wieder rot: erst main allein
            ok, m = lauf([])
            if not ok:
                raise _Halt(BASIS_ROT, f"main ist schon ohne Pakete rot: {m}")
        zug = {p["id"]: zugeordnet(p, module) for p in g}
        ganz = [p for p in g if module and zug[p["id"]] == set(module)]
        if len(ganz) == 1 and ganz[0]["id"] in (beruehrt or {}):     # ohne Angabe nur Kandidat – nie allein aus der Zuordnung schuldig
            p = ganz[0]
            return gruen, p, f"{meldung} – rote Module gehören nur zu A{p['id']}: {', '.join(sorted(module))}", sorted(module)
        zuerst = sorted((p for p in g if zug[p["id"]]), key=lambda p: (-len(zug[p["id"]]), -stelle[p["id"]]))
        kandidaten = zuerst + sorted((p for p in g if not zug[p["id"]]), key=lambda p: -stelle[p["id"]])   # danach die übrigen
        versuche = 0
        for c in kandidaten:
            weg = ohne_ihn(g, c)
            teil = [p for p in g if p["id"] not in weg]
            if not teil or schluessel(gruen + [teil]) in gelaufen:
                continue
            if versuche >= KANDIDATEN_MAX:
                break
            versuche += 1
            if lauf(gruen + [teil])[0]:
                return gruen + [teil], c, f"{meldung} – ohne A{c['id']} grün", None
        raise _Halt(UNKLAR, "Gruppe " + ", ".join(f"A{p['id']}" for p in g) + " rot, kein einzelnes Paket schuldig (" +
                    (f"je ohne {', '.join('A' + str(c['id']) for c in kandidaten[:KANDIDATEN_MAX])} weiter rot" if versuche else "kein Lauf möglich") + ")")

    def suchen(gruen, rest, meldung, basis_gruen):
        """Das schuldige Paket in rest (gruen + rest ist rot) → (Grünes davor, Paket, Meldung seines roten Laufs)."""
        teil, ganz = rest, True                                   # ganz: gruen + teil ist noch die ganze Ausgangsmenge
        while len(teil) > 1:
            links, rechts = teil[:len(teil) // 2], teil[len(teil) // 2:]
            ok, m = lauf(gruen + links)
            if ok:
                gruen, teil = gruen + links, rechts
            else:
                teil, meldung, ganz = links, m, False
        if ganz:                                                  # alle Hälften grün: zählt nur, wenn das Rot sich wiederholt
            ok, meldung = lauf(gruen + teil)
            if ok:
                raise _Halt(WACKELIG, "Bündel war rot, dieselbe Menge läuft jetzt grün – kein Paket ist belegt schuldig")
        if not gruen and not basis_gruen:
            ok, m = lauf([])
            if not ok:
                raise _Halt(BASIS_ROT, f"main ist schon ohne Pakete rot: {m}")
        return gruen, teil[0], meldung

    def ergebnis(status, meldung, frei):
        marke = lambda p: {**p, "lead_liest": bool(gruende[p["id"]])}
        frei = [marke(p) for p in frei]
        return {"status": status, "meldung": meldung, "frei": frei,
                "freigabe": ("Lead" if any(p["lead_liest"] for p in frei) else "AMW") if frei else None,
                "befunde": befunde, "wartet": [marke(p) for p in wartet],
                "lead_liest": [{"aufgabe": i, "gruende": g} for i, g in gruende.items() if g], "laeufe": laeufe}

    gruen, rest, meldung, basis_gruen, unbelegt = [], gruppen(reihe, vor, zusammen), "", False, False
    try:
        while rest:
            zuordnung = None
            schl = schluessel(gruen + rest)
            if len(rest) == 1 and len(rest[0]) > 1 and schl in gelaufen and not gelaufen[schl][0]:   # A2377: einzige Gruppe, schon rot
                gruen, p, meldung, zuordnung = aufloesen(gruen, rest[0], unbelegt)
                g, fertig = [p], {x["id"] for x in flach(gruen)}
                rest = gruppen([x for x in rest[0] if x is not p and x["id"] not in fertig], vor, zusammen)
                if zuordnung is None:
                    basis_gruen = True                            # ohne den Schuldigen lief es grün
                else:
                    unbelegt = True
            else:
                gruen, g, meldung = suchen(gruen, rest, meldung, basis_gruen)
                basis_gruen = True                                # main lief allein oder unter grünen Paketen
            schuld = [p["id"] for p in g]
            for p in g:
                befunde.append({"aufgabe": p["id"], **{k: p.get(k) for k in ("titel", "art", "zweig", "kopf", "agent")},
                                "meldung": meldung, "nach": [x["id"] for x in flach(gruen)], "lead_liest": bool(gruende[p["id"]]),
                                **({"gruppe": [i for i in schuld if i != p["id"]]} if len(schuld) > 1 else {}),
                                **({"zuordnung": zuordnung} if zuordnung is not None else {})})
            fertig, draussen, neu = {x["id"] for x in flach(gruen)}, set(schuld) | {x["id"] for x in wartet}, []
            for x in rest:
                if x is g or x[0]["id"] in fertig:
                    continue
                fehlt = sorted({v for y in x for v in vor.get(y["id"], ()) if v in draussen})
                if fehlt:
                    draussen |= {y["id"] for y in x}
                    wartet += [{**y, "grund": "kommt nach " + ", ".join(f"A{v}" for v in fehlt) + " (schuldig oder wartet selbst)"} for y in x]
                else:
                    neu.append(x)
            rest = neu
            if rest:
                ok, meldung = lauf(gruen + rest)
                if ok:
                    gruen, rest = gruen + rest, []
    except _Halt as h:
        weg = {b["aufgabe"] for b in befunde} | {x["id"] for x in wartet}
        wartet += [{**x, "grund": h.meldung} for x in reihe if x["id"] not in weg]
        return ergebnis(h.status, h.meldung, [])
    return ergebnis(GETEILT, None, flach(gruen))
