"""A2372 (Leitstand neu 2/4, Mockup D2646 Fassung 6, Marcel B2954): Daten der AMW-Karte – nur lesend.

karte(con, pid) liefert, was die Karte zeigt, ohne eigenen Abruf der Seite (Schlüssel „amw“ in /api/leitstand):
- kette: der laufende (oder letzte) Bündel-Ablauf, Schritte seit dem letzten Anstoß (plan_ereignis buendel_auslieferung), älteste zuerst.
- wartet (Lücke L2): die letzte Bündel-Runde ohne Anstoß – {"zeit", "bereit", "n"} (plan_ereignis buendel_wartet, nur bei Änderung).
- test: der laufende Gesamtlauf des Projekts – {"lauf", "start_utc", "n", "gesamt", "ueblich_min"}; n/gesamt (Lücke L1) liest die
  letzte Fortschrittszeile „[n/N] …“ aus der Ausgabe des Laufs (testlauf schreibt sie je fertigem Modul), ueblich_min = Mittel der
  letzten fünf grünen Gesamtläufe.
- ziel: {"version"} während eines Ablaufs, sonst {"bis_utc"} = letzte Auslieferung + x Stunden (Bündel-Auslöser).
- herzschlag: die letzten Taten der AMW als Fakten (A2389: Stichwörter, kein „ich“), neueste zuerst; schritte: dazu jeder zugestellte
  Weckruf und die eigenen Läufe – das Ergebnis eines Gesamtlaufs nur einmal (Bündel-Schritt oder Lauf), rot mit den roten Modulen.
  Je Zeile {"zeit", "gruppe", "art", "w", "bezug", "schritt"} – art ist der Textschlüssel der Seite (amw_s_<art>), w die Werte;
  bezug „M › TH › A“ – eine fehlende Stelle fällt weg („M18 › A2370“), ohne jeden Bezug leer (A2381, F5436; vorher „–“, TL #38182).
- bahnen: je Bahn des Maschinenraums der letzte gespeicherte Zeitpunkt (die 30-s-Aufsicht schreibt keinen – Lücke).
- versuche (A2389): die Gesamtläufe des aktuellen Bündels (dieselbe Version, auch Teil-Läufe und frühere Anstöße), älteste zuerst –
  {"lauf", "rc", "laeuft"}; der letzte ist der aktuelle Versuch.
- team (A2373): Läufe, kurzlebige Arbeiter der AMW und je Paket Bezug und Satz für das Team – Aufbau: team().
- saetze (A2374): je Paket der Satz für den Menschen (hinweis), für „Als Nächstes“ und „Heute fertig“.
- nacht (A2516, TH188 Abschnitt 8): der letzte Nacht-Volltest als eine Zeile – {"zustand": gruen|zurueck|suche|gemeldet, "text"
  (nachtzeile, deutsch), "pakete", "zeit", "lauf", "module"} oder None ohne Ergebnis. Der Herzschlag zeigt kein „Bündel wartet“ mehr.
- team.pakete[…]["stufe"] (A2516): die Stufe je Paket aus paketstufe.stufe – {"stufe", "farbe", "grund"}.

Abfragen: eine feste Zahl je Aufruf, unabhängig von der Zahl der Ereignisse (Bezüge gesammelt in je einer Abfrage).
"""
import datetime
import json
import re

from . import einmal

GRUPPEN = ("buendel", "pruefen", "verteilen", "schlange", "wecken", "planen", "waechter", "zehn", "faeden", "takt")   # A2381: dazu Runden, Fäden, Takt
ZEHN = ("tor_stand", "prognose_ist", "luecke_gemeldet", "delta_angehalten", "delta_frei", "pruefung_alt")   # die langsame 10-min-Runde
FAEDEN = ("sicherung_push", "auto_fertig", "buendel_ablauf")                                           # eigene Fäden des Dienstes
ARTEN = ("buendel_auslieferung", "headless_start", "paket_entscheidung", "sprache_befund", "fenster_pruefung_ergebnis",
         "verteilt", "verteil_vorschlag", "lead_aufgabe", "startklar_geweckt", "nachgeweckt", "ruhig", "ruhig_lead", "ruhig_push",
         "feinplan_faellig", "feinplan_angestossen", "thema_gegenlesen", "thema_gegengelesen", "waechter", "limit_halt", "test_wackelt", "nacht_ende")
WARTET = "buendel_wartet"                  # Lücke L2: je Bündel-Runde ohne Anstoß, nur wenn sich „k von n bereit“ ändert
HERZ, SCHRITTE = 15, 40                    # so viele Zeilen
FORTSCHRITT = re.compile(r"^\[(\d+)/(\d+)\] ", re.M)
SCHLUSS_KB = 64                            # aus der Ausgabe des Gesamtlaufs nur das Ende lesen
TESTZEILEN = 12                            # A2389 (Punkt 9): so viele Testzeilen des laufenden Laufs für den Maschinenraum
ZEILE = re.compile(r"^\[\d+/\d+\] .*$", re.M)
ANZAHL = re.compile(r"(\d+) Pakete? bereit \(ab (\d+)\)")
STUNDEN = re.compile(r"(\d+(?:\.\d+)?) h seit")
BLOCKIERT = re.compile(r"wartet auf ((?:A\d+(?:, )?)+)")
_ROT: dict = {}                            # Lauf -> „modul, modul“ (fertige Läufe ändern sich nicht)


def _j(t):
    try:
        d = json.loads(t or "{}")
    except ValueError:
        return {}
    return d if isinstance(d, dict) else {}


def satz(art, text, aid):
    """(gruppe, Textschlüssel ohne „amw_s_“, Werte) – None, wenn das Ereignis keinen Satz für den Menschen trägt."""
    j = _j(text) if (text or "").startswith("{") else {}
    a = f"A{aid}" if aid else (f"A{j['aufgabe']}" if j.get("aufgabe") else "")
    if art == "buendel_auslieferung":
        sc, v = j.get("schritt"), j.get("version") or ""
        raus = ", ".join(f"A{r['id']}" for r in j.get("raus") or [] if isinstance(r, dict) and r.get("id"))
        if sc == "angestossen":
            return "buendel", "angestossen", _anlass(j)
        if sc == "zusammengesetzt":
            return "buendel", "zusammengesetzt_raus" if raus else "zusammengesetzt", {"v": v, "n": len(j.get("aufgaben") or []), "raus": raus,
                                                                                      "liste": ", ".join(f"A{x}" for x in j.get("aufgaben") or [])}
        if sc == "gesamtlauf":
            return "buendel", "gesamtlauf_gruen" if j.get("rc") == 0 else "gesamtlauf_rot", {"lauf": j.get("lauf") or ""}
        if sc == "freigabe":
            return "buendel", "freigabe", {"v": v, "lauf": j.get("lauf") or ""}
        if sc == "ausgeliefert":
            return "buendel", "ausgeliefert", {"v": v}
        if sc in ("teil", "geteilt"):
            return "buendel", "geteilt", {"v": v}
        if sc == "nichts":
            return "buendel", "nichts_raus" if raus else "nichts", {"raus": raus}
        return None
    if art == WARTET:                                                                 # A2456: ein neu bereites Paket mit Nummer
        if j.get("neu"):
            return "buendel", "wartet_neu", {"a": f"A{j['neu']}", "k": j.get("bereit", 0), "n": j.get("n", 0)}
        return "buendel", "wartet", {"k": j.get("bereit", 0), "n": j.get("n", 0)}
    if art == "headless_start":
        return "pruefen", "headless_start", {"a": a, "platz": j.get("platz") or "–"}
    if art == "paket_entscheidung":
        z = j.get("zeile") or ""
        return "pruefen", "entscheidung_" + z if z in ("E1", "E5", "E6", "E7") else "entscheidung", {"a": a, "code": j.get("code") or z}
    if art == "sprache_befund":
        return "pruefen", "sprache", {"p": j.get("pruefung") or "", "n": j.get("neu", "?")}
    if art == "fenster_pruefung_ergebnis":
        return "pruefen", "pruefung_fertig", {"a": a}
    if art == "verteilt":
        return "verteilen", "verteilt", {"a": f"A{j.get('aufgabe')}" if j.get("aufgabe") else a, "agent": j.get("agent") or "",
                                         "grund": (j.get("grund") or "").split(";")[0]}
    if art == "verteil_vorschlag":
        ag, _, nr = (text or "").partition(":")
        return "verteilen", "vorschlag", {"a": f"A{nr}", "agent": ag}
    if art == "lead_aufgabe":
        return "verteilen", "lead_aufgabe", {"was": (text or "").split(",")[0].split(":")[0][:30]}
    if art == "startklar_geweckt":
        return "wecken", "startklar", {"a": f"A{(text or '').split(':')[0]}"}
    if art == "nachgeweckt":
        return "wecken", "nachgeweckt", {"nr": text or ""}
    if art in ("ruhig", "ruhig_lead", "ruhig_push"):
        t = (text or "").split(":")
        return "wecken", art, {"agent": t[1] if len(t) > 1 else "?", "a": f" (A{t[2]})" if len(t) > 2 and t[2] else ""}
    if art in ("feinplan_faellig", "feinplan_angestossen"):
        b = ", ".join(str(x) for x in j.get("boegen") or [])
        return "planen", "feinplan_ms" if b else "feinplan", {"ms": b}
    if art == "thema_gegenlesen":
        return "planen", "gegenlesen", {"th": j.get("thema") or "", "f": j.get("fassung") or "", "modell": j.get("modell") or ""}
    if art == "thema_gegengelesen":
        n = sum(1 for z in (j.get("einwaende") or "").splitlines() if z.strip().startswith("-"))
        return "planen", "gegengelesen", {"th": j.get("thema") or "", "f": j.get("fassung") or "", "n": n}
    if art == "waechter":
        t = text or ""
        grund = re.split(r"Regel \d+: ", t, maxsplit=1)[-1].split(" – ")[0][:60]
        if re.search(r"Regel 7: ", t):                     # A2671 (B3010): auch alte Einträge („Wartungsmodus aktiv“) mit dem neuen Namen
            from . import waechter
            grund = waechter.REGELN[7]
        bis = t.split("Pause bis ")[1][:16] if "Pause bis " in t else ""
        return "waechter", "waechter_bis" if bis else "waechter", {"wer": t.split(" nicht gestartet")[0], "grund": grund,
                                                                   "bis": (bis.replace(" ", "T") + ":00Z") if len(bis) == 16 else ""}
    if art == "limit_halt":
        return "waechter", "limit_halt", {}
    if art == "test_wackelt":
        return "schlange", "wackelt", {"modul": j.get("modul") or "", "lauf": j.get("lauf") or ""}
    if art == "nacht_ende":                                                           # A2707 Punkt 3: statt der Nacht-Zeile oben
        z = j.get("zustand")
        if z == "zurueck":
            return "schlange", "nacht_zurueck", {"x": ", ".join(f"A{n}" for n in j.get("pakete") or [])}
        return ("schlange", "nacht_gruen", {}) if z == "gruen" else ("schlange", "nacht_gemeldet", {})
    return None


def _anlass(j):
    """A2389 (B2967 Punkt 2): der Anlass eines Anstoßes als Werte – „5 bereit (ab 4) · 3,6 h seit Auslieferung“ bzw. „Auslöser: Lead“.
    Der Auslöser (buendel_ausloeser.entscheiden) schreibt deutsche Sätze; die Seite setzt die Werte in ihrer Sprache zusammen."""
    from . import rechte
    von, g = j.get("von") or "AMW", j.get("grund") or ""
    if von != "AMW":
        return {"wer": "du" if rechte.ist_mensch(von) else "lead"}
    w = {}
    m = ANZAHL.search(g)
    if m:
        w["bereit"], w["ab"] = int(m.group(1)), int(m.group(2))
    m = STUNDEN.search(g)
    if m:
        w["h"] = float(m.group(1))
    if "Leerlauf" in g:
        w["leerlauf"] = True
    m = BLOCKIERT.search(g)
    if m:
        w["blockiert"] = m.group(1).rstrip(", ")
    return w


class _Bezug:
    """„M › TH › A“ je Zeile – mit festen Abfragen: Meilenstein je Aufgabe und Themen je Aufgabe einmal für das ganze Projekt."""

    def __init__(self, con, pid):
        self.con, self.pid = con, pid
        self._ms = None
        self._th = {}
        self._th_ms = None

    def _laden(self):
        from . import themen
        if self._ms is None:
            self._ms = {r[0]: r[1] for r in self.con.execute(
                "SELECT a.id, b.nr FROM aufgabe a LEFT JOIN bogen b ON b.id = a.bogen_id WHERE a.projekt_id = ?", (self.pid,))}
            self._th = einmal.einmal(self.con, ("verweise", self.pid), lambda: themen._verweise_aus(self.con.execute(
                "SELECT aufgabe_id, text FROM plan_ereignis WHERE projekt_id = ? AND art = ? ORDER BY id", (self.pid, themen.VERWEIS))))
            je = {}
            for aid, ths in self._th.items():                # Meilenstein eines Themas über seine Pakete: der höchste (TL #38182)
                if self._ms.get(aid) is not None:
                    for t in ths:
                        je[t] = max(je.get(t, 0), self._ms[aid])
            self._th_ms = je

    def __call__(self, aid=None, thema=None, meilenstein=None):
        aid = int(str(aid)) if str(aid or "").isdigit() else None
        thema = int(str(thema)) if str(thema or "").isdigit() else None
        if not (aid or thema or meilenstein):
            return ""
        self._laden()
        ms, th_ms = self._ms or {}, self._th_ms or {}
        m = meilenstein
        if aid:
            m = ms.get(aid, m)
            th = self._th.get(aid) or []
            thema = th[0] if th else thema
        if thema and m is None:
            m = th_ms.get(thema)
        return " › ".join((f"M{m}" if m is not None else "–", f"TH{thema}" if thema else "–", f"A{aid}" if aid else "–"))   # A2385: immer dreistellig


def _versionen(reihen):
    """A2389: je Bündel-Schritt die Version seines Ablaufs (Freigabe und Teilung tragen keine) – über die Reihen in Zeitfolge."""
    je, v = {}, ""
    for r in reversed(reihen):
        if r["art"] != "buendel_auslieferung":
            continue
        j = _j(r["text"])
        if j.get("schritt") == "angestossen":
            v = ""
        v = j.get("version") or v
        je[r["id"]] = v
    return je


def _ereignisse(con, pid, bezug, n):
    zeilen = []
    platz = ",".join("?" * len(ARTEN))
    reihen = con.execute(f"SELECT id, zeit_utc, art, text, aufgabe_id FROM plan_ereignis WHERE projekt_id = ? AND art IN ({platz})"
                         " ORDER BY id DESC LIMIT 160", (pid, *ARTEN)).fetchall()
    version = _versionen(reihen)
    for r in reihen:
        s = satz(r["art"], r["text"], r["aufgabe_id"])
        if s and "v" in s[2] and not s[2]["v"]:
            s[2]["v"] = version.get(r["id"], "")
        if not s or any(z["art"] == s[1] and z["w"] == s[2] for z in zeilen[-6:]):    # dieselbe Meldung kurz hintereinander nur einmal
            continue
        j = _j(r["text"]) if (r["text"] or "").startswith("{") else {}
        aid = r["aufgabe_id"] or j.get("aufgabe") or ((j.get("aufgaben") or [None])[0] if r["art"] == "buendel_auslieferung" else None)
        zeilen.append({"zeit": r["zeit_utc"], "gruppe": s[0], "art": s[1], "w": s[2], "bezug": bezug(aid, j.get("thema")), "schritt": False})
        if len(zeilen) >= n:
            break
    return zeilen


def _limit_weiter(con, pid):
    """A2374 (vorher „Zuletzt“, A2214 (6)): die AMW hebt ihren Halt beim Wochenlimit auf – je Aufhebung ein Satz."""
    from . import limithalt
    return [{"zeit": r[0], "gruppe": "waechter", "art": "limit_weiter", "w": {}, "bezug": "", "schritt": False} for r in con.execute(
        "SELECT aufgehoben_utc FROM sperre WHERE projekt_id = ? AND art = 'halt' AND von = 'AMW' AND text LIKE ? AND aufgehoben_utc IS NOT NULL"
        " ORDER BY aufgehoben_utc DESC LIMIT 5", (pid, limithalt.TEXT + "%"))]


def _laeufe(con, pid, bezug, reihen=None):
    """Start und Ende der AMW-eigenen Läufe (Gesamtlauf, automatische Läufe, Prüfung C) als Schritte. reihen: die Läufe (sonst abgefragt)."""
    aus = []
    for r in reihen if reihen is not None else _lauf_reihen(con, pid):
        was = r["beschreibung"].split(" (")[0].split(" @")[0]
        bz = bezug(r["aufgabe_id"])
        aus.append({"zeit": r["start_utc"], "gruppe": "schlange", "art": "lauf_start", "w": {"was": was, "lauf": r["id"]}, "bezug": bz, "schritt": True})
        if r["ende_utc"]:
            aus.append({"zeit": r["ende_utc"], "gruppe": "schlange", "art": "lauf_gruen" if r["rc"] == 0 else "lauf_rot",
                        "w": {"was": was, "lauf": r["id"]}, "bezug": bz, "schritt": True})
    return aus


def _lauf_reihen(con, pid):
    return con.execute("SELECT id, beschreibung, start_utc, ende_utc, rc, aufgabe_id, ergebnis_datei FROM lauf WHERE projekt_id = ?"
                       " AND start_utc IS NOT NULL AND (beschreibung LIKE 'Gesamtlauf%' OR beschreibung LIKE '%automatisch%'"
                       " OR beschreibung LIKE 'Prüfung C%') ORDER BY id DESC LIMIT 20", (pid,)).fetchall()


def rote_module(r):
    """A2389: die roten Module eines fertigen Laufs („test_a, test_b“) aus seiner Ausgabe – einmal je Lauf gelesen, leer ohne Ausgabe."""
    from . import laufdienst, nachtlauf
    if r["id"] not in _ROT:
        try:
            with open(laufdienst.ergebnis_pfad(r), encoding="utf-8", errors="replace") as f:
                m = [x["modul"] for x in nachtlauf.rote_module(f.read())]
            _ROT[r["id"]] = ", ".join(m[:3]) + (" …" if len(m) > 3 else "")
        except (OSError, TypeError, ValueError, KeyError, IndexError):
            return ""
    return _ROT[r["id"]]


def _versuche(reihen, version):
    """A2389 (Punkt 10): die Gesamtläufe des Bündels dieser Version, älteste zuerst."""
    if not version:
        return []
    return [{"lauf": r["id"], "rc": r["rc"], "laeuft": not r["ende_utc"]} for r in reversed(reihen)
            if (r["beschreibung"] or "").startswith("Gesamtlauf") and re.search(rf"(?<![\d.]){re.escape(version)}(?![\d.])", r["beschreibung"])]


def _ohne_doppelte(zeilen):
    """A2389 (B2967 Punkt 2): keine doppelten Zeilen – dieselbe Art mit denselben Werten in derselben Minute steht einmal
    (z. B. der Halt beim Wochenlimit, den die AMW für jeden Agenten einzeln aufhebt)."""
    schon, aus = set(), []
    for z in zeilen:
        k = (z["art"], json.dumps(z.get("w") or {}, sort_keys=True), (z.get("zeit") or "")[:16], z.get("bezug") or "")
        if k not in schon:
            schon.add(k)
            aus.append(z)
    return aus


def _einmal_je_lauf(herz, laeufe, reihen):
    """A2389 (Punkt 2): das Ergebnis eines Gesamtlaufs steht nur einmal – als Bündel-Schritt; rot mit den roten Modulen."""
    je = {r["id"]: r for r in reihen}
    schon = {z["w"].get("lauf") for z in herz if z["art"] in ("gesamtlauf_gruen", "gesamtlauf_rot")}
    for z in herz + laeufe:
        r = je.get(z["w"].get("lauf"))
        if z["art"] in ("gesamtlauf_rot", "lauf_rot") and r is not None and r["ende_utc"]:
            z["w"]["module"] = rote_module(r)
    return [z for z in laeufe if not (z["art"] in ("lauf_gruen", "lauf_rot") and z["w"].get("lauf") in schon)]


def _weckrufe(con, pid, bezug):
    """A2381 (Punkt 10, B2953): ein Weckruf je Agent und Zeitpunkt mit der Zahl der Nachrichten – „Ich wecke CC1 (2 Nachrichten)“, kein Zitat.
    Bezug nur, wenn alle Nachrichten dieses Weckrufs denselben haben."""
    aus = []
    for r in con.execute("SELECT e.geweckt_utc, e.agent, count(*) AS n, count(DISTINCT coalesce(n.bezug, '')) AS nb, max(n.bezug) AS bezug"
                         " FROM empfang e JOIN nachricht n ON n.id = e.nachricht_id WHERE n.projekt_id = ? AND e.geweckt_utc IS NOT NULL"
                         " GROUP BY e.geweckt_utc, e.agent ORDER BY e.geweckt_utc DESC LIMIT 40", (pid,)).fetchall():
        b = (r["bezug"] or "").strip() if r["nb"] == 1 else ""
        bz = (bezug(aid=b[1:]) if b[:1] == "A" else bezug(thema=b[2:]) if b[:2] == "TH" else
              bezug(meilenstein=int(b[1:])) if b[:1] == "M" and b[1:].isdigit() else "")
        aus.append({"zeit": r["geweckt_utc"], "gruppe": "wecken", "art": "weckruf", "bezug": bz, "schritt": True,
                    "w": {"agent": r["agent"], "n": r["n"]}})
    return aus


def _runden(con, pid):
    """A2381 (Punkt 10): die langsame 10-min-Runde und die eigenen Fäden als Schritte – je Ereignis eine Zeile, das Stichwort aus der Art."""
    arten = ZEHN + FAEDEN
    return [{"zeit": r[0], "gruppe": "zehn" if r[1] in ZEHN else "faeden", "art": "runde_zehn" if r[1] in ZEHN else "faden",
             "w": {"was": r[1]}, "bezug": "", "schritt": True}
            for r in con.execute(f"SELECT zeit_utc, art FROM plan_ereignis WHERE projekt_id = ? AND art IN ({','.join('?' * len(arten))})"
                                 " ORDER BY id DESC LIMIT 30", (pid, *arten))]


def kette(con, pid):
    """Der laufende (oder letzte) Bündel-Ablauf: Schritte seit dem letzten Anstoß, älteste zuerst."""
    schritte = []
    for r in con.execute("SELECT zeit_utc, text FROM plan_ereignis WHERE projekt_id = ? AND art = 'buendel_auslieferung' ORDER BY id DESC LIMIT 30",
                         (pid,)).fetchall():
        j = _j(r["text"])
        if not j.get("schritt"):
            continue
        schritte.append(dict(j, zeit=r["zeit_utc"]))
        if j["schritt"] == "angestossen":
            break
    return list(reversed(schritte))


def fortschritt(text):
    """(n, N) aus der letzten Zeile „[n/N] modul …“ der Ausgabe eines Gesamtlaufs – None ohne solche Zeile."""
    m = None
    for m in FORTSCHRITT.finditer(text or ""):
        pass
    return (int(m.group(1)), int(m.group(2))) if m else None


def _test(con, pid):
    from . import laufdienst
    r = con.execute("SELECT * FROM lauf WHERE projekt_id = ? AND status = 'laeuft' AND beschreibung LIKE 'Gesamtlauf%' ORDER BY id DESC LIMIT 1",
                    (pid,)).fetchone()
    dauern = sorted(d for (d,) in con.execute(
        "SELECT (julianday(ende_utc) - julianday(start_utc)) * 1440 FROM lauf WHERE projekt_id = ? AND beschreibung LIKE 'Gesamtlauf%'"
        " AND status = 'fertig' AND rc = 0 AND start_utc IS NOT NULL AND ende_utc IS NOT NULL ORDER BY id DESC LIMIT 5", (pid,)) if d)
    ueblich = round(dauern[len(dauern) // 2]) if dauern else None
    if not r:
        return {"lauf": None, "ueblich_min": ueblich}
    n, zeilen = None, []
    try:
        with open(laufdienst.ergebnis_pfad(r), "rb") as f:
            f.seek(0, 2)
            f.seek(max(0, f.tell() - SCHLUSS_KB * 1024))
            text = f.read().decode("utf-8", "replace")
        n = fortschritt(text)
        zeilen = [z.rstrip() for z in ZEILE.findall(text)][-TESTZEILEN:]           # A2389 (Punkt 9): die Testzeilen für den Maschinenraum
    except (OSError, TypeError, ValueError, KeyError, IndexError):
        n = None
    return {"lauf": r["id"], "start_utc": r["start_utc"], "n": n[0] if n else None, "gesamt": n[1] if n else None, "ueblich_min": ueblich,
            "zeilen": zeilen}


def testlauf(con, pid):
    """A2385: der laufende Gesamtlauf für /api/testlauf – {"lauf", "start_utc", "n", "gesamt", "ueblich_min", "zeilen"} (lauf None ohne)."""
    return _test(con, pid)


def _wartet(con, pid):
    r = con.execute("SELECT zeit_utc, text FROM plan_ereignis WHERE projekt_id = ? AND art = ? ORDER BY id DESC LIMIT 1", (pid, WARTET)).fetchone()
    if not r:
        return None
    j = _j(r["text"])
    return {"zeit": r["zeit_utc"], "bereit": j.get("bereit", 0), "n": j.get("n", 0),
            "wann": j.get("wann"), "volltest_min": j.get("volltest_min"), "nacht": j.get("nacht"),   # A2456: sofort oder nachts,
            "pakete": list(j.get("pakete") or []), "fehlen": list(j.get("fehlen") or [])}             # welche bereit, welche fehlen


def _bahnen(con, pid):
    def zuletzt(sql, *a):
        return (con.execute(sql, a).fetchone() or [None])[0]
    return {
        "sekunde": zuletzt("SELECT max(e.geweckt_utc) FROM empfang e JOIN nachricht n ON n.id = e.nachricht_id WHERE n.projekt_id = ?", pid),
        "zehn": zuletzt(f"SELECT max(zeit_utc) FROM plan_ereignis WHERE projekt_id = ? AND art IN ({','.join('?' * len(ZEHN))})", pid, *ZEHN),
        "faeden": zuletzt(f"SELECT max(zeit_utc) FROM plan_ereignis WHERE projekt_id = ? AND art IN ({','.join('?' * len(FAEDEN))})", pid, *FAEDEN),
    }


def team(con, pid, bezug, live_seit=None):
    """A2373: was das Team neben den Agenten aus /api/start braucht – Fakten, kein Text.
    laeufe: laufende und wartende Läufe des Projekts {"id", "agent", "aufgabe", "status", "gesamt"} (gesamt: ein Gesamtlauf – der gehört
    der AMW, A2362); kurz: laufende Arbeiter der AMW (Gegenlesen, Planer, Prüfung C, Sprachprüfung) {"id", "was", "start_utc", "bezug"};
    pakete: je laufendem oder wartendem Paket – und je Paket, das die Tätigkeit eines aktiven Agenten nennt (A2385, P1214) –
    {"bezug", "satz" (hinweis, sonst Titel), "titel" (A2433: die dritte Zeile im Team), "status", "buendel" (wartet auf das Bündel), "motor" (A2389: cli | sdk, ohne eigenen die
    Vorgabe p_motor des Projekts), "p" (A2571: ein p-Paket – baut headless, auch wenn seine Prüfung unter der Kennung des Leads läuft),
    "worauf" (offene Wartegründe außer dem Bündel, z. B. „L5316“)};
    ruhe_min: ab so vielen Minuten ohne Signal ist ein Agent still (verteilen)."""
    from . import verteilen
    laeufe, kurz = [], []
    for r in con.execute("SELECT id, agent, aufgabe_id, beschreibung, status, start_utc FROM lauf WHERE projekt_id = ? AND status IN ('laeuft', 'angemeldet')"
                         " ORDER BY id", (pid,)).fetchall():
        b = r["beschreibung"] or ""
        if r["status"] == "laeuft" and b.startswith(("Gegenlesen", "Planer", "Prüfung C")):   # A2389: Gesamtlauf, Sprachprüfung in der AMW-Karte
            th = re.search(r"TH(\d+)", b)
            kurz.append({"id": r["id"], "was": b.split(" (")[0][:60], "start_utc": r["start_utc"],
                         "bezug": bezug(r["aufgabe_id"]) if r["aufgabe_id"] else bezug(thema=th.group(1)) if th else ""})
        laeufe.append({"id": r["id"], "agent": r["agent"], "aufgabe": r["aufgabe_id"], "status": r["status"], "gesamt": b.startswith("Gesamtlauf")})
    buendel, worauf = set(), {}
    for r in con.execute("SELECT aufgabe_id, bezug FROM wartegrund WHERE projekt_id = ? AND erledigt_utc IS NULL ORDER BY id", (pid,)):
        if "stapel:" in r[1]:
            buendel.add(r[0])
        else:
            worauf.setdefault(r[0], []).append(r[1])                         # A2385 (P1209 e): worauf ein Paket wartet
    pakete = {}                                                                  # A2385 (P1214): auch „A2376 · …“ aus der Tätigkeit – in derselben Abfrage
    #                                                                              A2533: aber nie ein fertiges – dann zählt die Notiz nicht
    for r in con.execute("SELECT a.id, a.titel, a.hinweis, a.status, coalesce(k.motor, (SELECT CASE WHEN json_valid(p.einstellungen)"
                         " AND json_extract(p.einstellungen, '$.p_motor') = 'sdk' THEN 'sdk' ELSE 'cli' END FROM projekt p WHERE p.id = a.projekt_id))"
                         " AS motor, k.art AS paket_art FROM aufgabe a LEFT JOIN paket k ON k.aufgabe_id = a.id WHERE a.projekt_id = ? AND (a.status IN ('laeuft', 'wartet')"
                         " OR a.status != 'fertig' AND a.id IN (SELECT CAST(substr(s.taetigkeit, 2) AS INTEGER) FROM agent g JOIN sitzung s ON s.agent_id = g.id"
                         " AND s.zustand = 'aktiv' WHERE g.projekt_id = ? AND s.taetigkeit GLOB 'A[0-9]*')"
                         " OR a.id IN (SELECT aufgabe_id FROM plan_ereignis WHERE projekt_id = ? AND art = 'auto_fertig' AND zeit_utc >= ?))",
                         (pid, pid, pid, live_seit or "9")).fetchall():                # A2707 Punkt 2: live ✓ bis zum nächsten Takt mit Tat
        pakete[f"A{r['id']}"] = {"bezug": bezug(r["id"]), "satz": (r["hinweis"] or "").strip() or r["titel"], "titel": r["titel"], "status": r["status"], "buendel": r["id"] in buendel,
                                 "worauf": worauf.get(r["id"], []), "motor": r["motor"], "p": r["paket_art"] == "p"}
    stufen = _stufen(con, pid, {int(k[1:]): v["status"] for k, v in pakete.items()},
                     {x["aufgabe"] for x in laeufe if x["aufgabe"] and not x["gesamt"]})
    for k, v in pakete.items():
        v["stufe"] = stufen[int(k[1:])]                                          # A2516: Stufen-Chip je Paket
    from . import gegenlesen, planer
    return {"laeufe": laeufe, "kurz": kurz, "pakete": pakete, "ruhe_min": verteilen._ruhe_min(con, pid),
            "planer": planer.stand(con, pid),                                   # A2532: Tagesgrenze der Planer sichtbar
            "gegenleser": gegenlesen.heute_usd(con, pid) or None}               # A2532 (TL #41802): nur die Kosten heute, keine Grenze


def _rueckweg(con, pid):
    """{"fehlerweg": [(id, Zeit, Daten)], "klick_nacht": [...]} – Fehlerwege (A2463) und Nacht-Volltests (nachtlauf), älteste zuerst;
    je Stand in EINER Abfrage gelesen (Stufen und Nacht-Zeile teilen sie, A2516: feste Zahl Abfragen)."""
    from . import nachtlauf

    def lesen():
        aus = {"fehlerweg": [], nachtlauf.ART: []}
        for r in con.execute("SELECT id, zeit_utc, art, text FROM plan_ereignis WHERE projekt_id = ? AND art IN ('fehlerweg', ?) ORDER BY id",
                             (pid, nachtlauf.ART)):
            aus[r["art"]].append((r["id"], r["zeit_utc"] or "", _j(r["text"])))
        return aus
    return einmal.einmal(con, ("rueckweg", pid), lesen)


def _fehlerwege(con, pid):
    return _rueckweg(con, pid)["fehlerweg"]


def _ruecknahmen(con, pid):
    """{Aufgabe: (Zeit, Grund)} – Pakete, die der Fehlerweg zurückgenommen hat; die jüngste zählt."""
    aus = {}
    for _, zeit, d in _fehlerwege(con, pid):
        for n in d.get("zurueck") or []:
            aus[int(n)] = (zeit, str(d.get("grund") or ""))
    return aus


def _stufen(con, pid, status, laufend):
    """A2516 (TH188 Abschnitt 8): je Paket {Aufgabe: Status} die Stufe aus paketstufe.stufe – jüngste Prüfung, eigener Lauf,
    auto_fertig, Rücknahme. Eine Rücknahme zählt nicht mehr, wenn danach eine neue Prüfung angefragt wurde (neu gebaut). Ein wartendes
    Paket ohne jede Spur (keine Prüfung, kein Lauf, nicht live, nicht zurückgenommen) ist noch nicht programmiert: None (Regel 8)."""
    ids = list(status)
    from . import paketstufe
    if not ids:
        return {}
    platz = ",".join("?" * len(ids))
    pruefung, auto = {}, set()
    for r in con.execute(f"SELECT 'p', aufgabe_id, ergebnis, angefragt_utc, id FROM pruefung WHERE projekt_id = ? AND aufgabe_id IN ({platz})"
                         f" UNION ALL SELECT 'a', aufgabe_id, NULL, NULL, id FROM plan_ereignis WHERE projekt_id = ? AND art = 'auto_fertig'"
                         f" AND aufgabe_id IN ({platz}) ORDER BY 1, 5", (pid, *ids, pid, *ids)):   # eine Abfrage: Prüfungen und auto_fertig
        if r[0] == "a":
            auto.add(r[1])
        else:
            pruefung[r[1]] = (r[2], r[3] or "")
    rueck = _ruecknahmen(con, pid)
    aus = {}
    for i in ids:
        p, z = pruefung.get(i, (None, ""))
        r = rueck.get(i)
        zurueck = r[1] if r and r[0] >= z else None
        spur = p is not None or i in laufend or i in auto or zurueck is not None
        aus[i] = paketstufe.stufe(pruefung=p, lauf_laeuft=i in laufend, auto_fertig=i in auto, ruecknahme=zurueck)             if spur or status[i] == "laeuft" else None
    return aus


def letzter_takt(herz, takt_s=None):
    """A2707 Punkt 1 (B2990): der letzte Takt mit Tat für die Takt-Zeile nach dem Neuladen – {"zeit": jüngste Zeile, "zeilen": die
    Herzschlag-Zeilen innerhalb eines Takts davor}, im Format der Strom-Zeile. None ohne jede Zeile."""
    if not herz or not herz[0].get("zeit"):
        return None
    if takt_s is None:
        from . import dienst
        takt_s = float(getattr(dienst, "AUFSICHT_S", 30) or 30)
    neu = herz[0]["zeit"]
    ab = (datetime.datetime.strptime(neu[:19], "%Y-%m-%dT%H:%M:%S") - datetime.timedelta(seconds=takt_s)).strftime("%Y-%m-%dT%H:%M:%S")
    return {"zeit": neu, "zeilen": [z for z in herz if (z.get("zeit") or "")[:19] >= ab]}


def saetze(con, pid):
    """A2374: je Paket der Satz für den Menschen (aufgabe.hinweis) – offene und heute fertige; fehlt er, kommt das Paket nicht vor."""
    return {f"A{r[0]}": r[1].strip() for r in con.execute(
        "SELECT id, hinweis FROM aufgabe WHERE projekt_id = ? AND trim(coalesce(hinweis, '')) != ''"
        " AND (status IN ('laeuft', 'wartet') OR substr(coalesce(fertig_utc, ''), 1, 10) >= date('now', '-1 day'))", (pid,))}


def _vt(v):
    try:
        return tuple(int(x) for x in str(v).split("."))
    except ValueError:
        return None


def schon_live(version):
    """A2381 (P1198): ein Bündel, dessen Version der Dienst schon fährt, ist ausgeliefert – auch wenn der Schritt „ausgeliefert“ fehlt
    (Sicherung mitten in der Auslieferung, Kette am Stopp): keine Häkchen eines ausgelieferten Bündels."""
    from . import __version__
    a, b = _vt(version), _vt(__version__)
    return bool(a and b and a <= b)


def _ausgeliefert(con, pid, version):
    """A2385 (P1209 b): die Version steht im Release-Verzeichnis – ausgeliefert, auch wenn der Dienst noch die alte fährt."""
    return bool(version) and con.execute("SELECT 1 FROM release WHERE projekt_id = ? AND art = 'version' AND version = ?",
                                         (pid, version)).fetchone() is not None


def karte(con, pid):
    """Daten der AMW-Karte – Aufbau: Kopf dieses Moduls."""
    from . import buendel_ausloeser, projektzustand, stand
    with einmal.merken(con):
        bezug = _Bezug(con, pid)
        k = kette(con, pid)
        letzte = (con.execute("SELECT max(zeit_utc) FROM release WHERE projekt_id = ? AND art = 'version'", (pid,)).fetchone() or [None])[0]
        version = next((s.get("version") for s in k if s.get("version")), None)
        offen = (bool(k) and k[-1].get("schritt") not in ("ausgeliefert", "abgebrochen", "nichts", "bereit") and not schon_live(version)
                 and not _ausgeliefert(con, pid, version))
        herz = _ohne_doppelte(sorted(_ereignisse(con, pid, bezug, HERZ) + _limit_weiter(con, pid), key=lambda z: z["zeit"] or "", reverse=True))[:HERZ]
        reihen = _lauf_reihen(con, pid)
        takt = letzter_takt(herz)
        laeufe = _einmal_je_lauf(herz, _laeufe(con, pid, bezug, reihen), reihen)         # A2389: L5348 rot nur einmal
        schritte = _ohne_doppelte(sorted(herz + laeufe + _weckrufe(con, pid, bezug) + _runden(con, pid),   # A2381: alles dazwischen
                                         key=lambda z: z["zeit"] or "", reverse=True))[:SCHRITTE]
        return {"kette": k, "offen": offen, "wartet": _wartet(con, pid), "test": _test(con, pid), "versuche": _versuche(reihen, version),
                "ziel": {"version": version} if offen else {"letzte_utc": letzte, "x_h": buendel_ausloeser.einstellung(con, pid)["x_h"]},
                "herzschlag": herz, "schritte": schritte, "bahnen": _bahnen(con, pid), "team": team(con, pid, bezug, takt and takt["zeilen"][-1]["zeit"]),
                "saetze": saetze(con, pid), "takt": takt,
                "zustand": projektzustand.zustand(con, pid),                                    # A2734: ehrlicher Zustand
                "statistik": stand.teil(con, pid, "statistik", projektzustand.statistik, "viertel") if stand.in_rechnung() else None}   # A2734/A2857: nur im Stand, nie je Abruf


# --- A2533 (Marcels Idee, TL #41734/#41739): die Tätigkeit nennt ein fertiges Paket → einmal nachfragen ---------------------------
TAETIGKEIT_FERTIG = "taetigkeit_fertig"      # plan_ereignis: {"agent", "taetigkeit"} – je Notiz nur einmal gefragt


def taetigkeit_fertig_fragen(con):
    """Im Takt: nennt die Tätigkeit eines aktiven Agenten ein Paket seines Projekts, das fertig ist, fragt die AMW ihn EINMAL je Notiz:
    „Deine Tätigkeit zeigt A…, das ist seit hh:mm fertig. Ist noch etwas offen? Wenn nein: amw taetigkeit … – wenn ja: kurz melden.“
    Solange die Notiz gleich bleibt, nicht noch einmal. Die Team-Zeile zeigt das Paket da schon nicht mehr (team()). Rückgabe: Ereignisse."""
    from datetime import datetime

    from . import db, kern
    aus = []
    for r in con.execute(
            "SELECT g.projekt_id AS pid, g.kennung, s.taetigkeit, a.id AS aid, a.fertig_utc FROM sitzung s JOIN agent g ON g.id = s.agent_id"
            " JOIN aufgabe a ON a.projekt_id = g.projekt_id AND a.id = CAST(substr(s.taetigkeit, 2) AS INTEGER)"
            " WHERE s.zustand = 'aktiv' AND g.entfernt_utc IS NULL AND s.taetigkeit GLOB 'A[0-9]*' AND a.status = 'fertig'"
            " ORDER BY s.id").fetchall():
        m = re.match(r"A(\d+)\b", r["taetigkeit"] or "")
        if not m or int(m.group(1)) != r["aid"]:
            continue                                                   # „A12x …“: keine Paketnummer
        merk = json.dumps({"agent": r["kennung"], "taetigkeit": r["taetigkeit"]}, ensure_ascii=False)
        if con.execute("SELECT 1 FROM plan_ereignis WHERE projekt_id = ? AND art = ? AND text = ? LIMIT 1",
                       (r["pid"], TAETIGKEIT_FERTIG, merk)).fetchone():
            continue                                                   # diese Notiz schon gefragt
        try:
            seit = datetime.fromtimestamp(db.utc_lesen(r["fertig_utc"]).timestamp()).strftime("%H:%M")
        except (TypeError, ValueError):
            seit = "kurzem"
        lead = kern.lead(con, r["pid"]) or kern.ENTWICKLER
        with db.schreiben(con):
            kern._posten(con, r["pid"], "AMW", r["kennung"], "meldung",
                         f"Deine Tätigkeit zeigt A{r['aid']}, das ist seit {seit} fertig. Ist noch etwas offen?",
                         text=f"Wenn nein: Tätigkeit umstellen – amw taetigkeit \"<was du jetzt tust>\" --von {r['kennung']}"
                              f" (leer: amw taetigkeit \"\" --von {r['kennung']}). Wenn ja: kurz melden – amw posten --an {lead}"
                              f" --aufgabe {r['aid']} --art info --kurz \"…\" --von {r['kennung']}.",
                         aufgabe_id=r["aid"])
            db.einfuegen(con, "plan_ereignis", projekt_id=r["pid"], zeit_utc=db.jetzt(), von="AMW", art=TAETIGKEIT_FERTIG, text=merk)
        aus.append(f"{r['kennung']}: Tätigkeit zeigt fertiges A{r['aid']} – einmal nachgefragt")
    return aus
