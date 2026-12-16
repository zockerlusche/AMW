"""A2031 (TH164 F2 Schritt 3, TL #31457 a): rollende Feinplanung – kein Stillstand zwischen Meilensteinen.

Voll geplant wird immer nur der nächste Meilenstein. Die AMW stößt seine Feinplanung selbst an:
- nach dem Grobplan, solange noch kein Meilenstein läuft: für den ersten,
- sobald der laufende Meilenstein „bereit zur Abnahme“ ist (A2002) oder nur noch sein letztes Paket läuft: für den nächsten.
Der Mensch gibt den Plan von M(n+1) frei, während M(n) noch auf seine Abnahme wartet. Das Ja zum Feinplan ist zugleich der
Start (plan_starten): freigeben und – sobald frei – den Meilenstein an den Disponenten übergeben (reihenfolge.starten).

„Nächster“ = der geplante Meilenstein mit der kleinsten Nummer, dessen Grob-Freigabe steht und der noch keine Pakete hat.
Meilensteine, die laut Grobplan „gleichzeitig mit“ ihm laufen dürfen (grobplan_ja, A2030), werden zusammen fein geplant – in
einem Lauf, damit Abhängigkeiten zwischen ihnen sichtbar werden. Einmal je Meilenstein (plan_ereignis FAELLIG).

Der Feinplaner ist ein frischer claude -p (headless, nur Lesen, gründliches Modell) als angemeldeter Lauf der Lauf-Schlange –
das Muster von grobplan.py. Er liest Meilenstein(e), ihre Themen, Beschlüsse, die übrigen Meilensteine, offene und fertige
Pakete und liefert Pakete nach dem Paket-Schema von planer.py (zusätzlich je Paket sein Thema). Die AMW prüft den Entwurf
(planer.pruefen: Schema, p-Regeln, Abnahme-Befehl, gesperrte Bereiche, kein Kreis; dazu: Thema gehört zum Meilenstein, nichts
schon Gebautes) und legt die Pakete gleich an (Status wartet, nichts startet). Der Plan wartet dann auf das Ja – „Plan freigeben
und starten“. „Überarbeiten lassen“ (neu_planen mit Hinweis) plant eine neue Fassung; die nicht begonnenen Pakete der vorigen
Fassung werden verworfen (nie gelöscht). Fragen des Planers gehen an den Lead (A2021). Kosten zählen zur gemeinsamen
Tagesgrenze der Planer (planer.heute_usd), der Fortschritt erscheint wie bei den anderen Planern (A2025, Art „feinplaner“).

Ereignisse (plan_ereignis, ohne Schemaänderung, Text JSON):
  feinplan_faellig      {"bogen", "nr", "anlass"}                                    – einmal je Meilenstein
  feinplan_angestossen  {"boegen", "fassung", "modell", "hinweis", "prozess", "nacharbeit"?, "aenderung"?: {"thema", "alt", "neu"}}
  feinplan_nachtrag     {"thema", "fassung", "neu_geplant", "nacharbeit"}           – A3075: einmal je Thema und Fassung
  feinplan_entwurf      {"boegen", "fassung", "modell", "usd", "lauf", "entwurf", "angelegt"} | {…, "fehler"}

Schema des Feinplans (JSON):
  {"pakete": [{"schluessel": "P1", "meilenstein": "M7", "thema": "TH12", "titel": "…", "auftrag": "…", "groesse": "S|M|L|XL",
               "art": "text|mechanisch|fehlersuche|oberflaeche|sicherheit|konzept", "ausfuehrung": "agent|p",
               "modell": "haiku|sonnet|opus", "effort": "low|medium|high", "fertig_quelle": "commit|release|thema|dokument|frist|ja",
               "nach": ["P0", "A1234"], "abnahme_befehl": "python -m unittest tests.test_x" | null,
               "bereiche": "amw/x.py, tests/test_x.py" | null, "pakettyp": "normal|test-schreiben|test-ergaenzen" | null,
               "interaktiv_grund": "…" | null, "lead_liest": true | false,
               "nie_gleichzeitig": ["P2", "A1234"] | [], "gleiche_ressource": "Testdatenbank" | null,
               "bestand": "amw/x.py:120" | "fehlt: …"}],
   "fragen": [{"frage": "…", "optionen": {"A": "…", "B": "…"}, "empfehlung": "A", "grund": "…"}],
   "grund": "warum dieser Schnitt und diese Reihenfolge"}

  "meilenstein" ist die Nummer eines der zu planenden Meilensteine (M7), "thema" eines seiner Themen. Jeder dieser Meilensteine
  bekommt mindestens ein Paket. p ist die Vorgabe (A2004, TH161, A2262): jedes Paket, das keine Oberfläche ist und einen
  Abnahme-Befehl hat – gleich welcher Größe und Art –, läuft mit "ausfuehrung": "p", mit "abnahme_befehl" und engen "bereiche";
  "agent" nur mit "interaktiv_grund".
  "lead_liest": true bei Urteils-Arbeit (Konzepttexte, Architektur) – das Paket nimmt die AMW nie selbst ab (A2054).
  Ein p-Paket mit Testdatei in "bereiche" setzt die AMW selbst auf test-schreiben, wenn kein Testtyp angegeben ist (A2139).
  "nach": erst wenn das andere Paket gemergt ist – nur, wenn ein Paket dessen Ergebnis braucht; sonst laufen sie parallel und
  gemeinsame Dateien regelt "nie_gleichzeitig" (TH161). Die Arbeitsschritte im Paket plant niemand vorher.
  "nie_gleichzeitig": diese Pakete arbeiten nie zur selben Zeit, auch mit getrennten Dateien (z. B. dieselbe Testumgebung);
  "gleiche_ressource": Pakete mit demselben Namen laufen nacheinander (A2153, TH165). Eine Reihenfolge legt erst "nach" fest.
  "bestand" (Pflicht, A3075): was du im Projektordner zu diesem Paket vorgefunden hast – Datei:Zeile des Vorhandenen, das das Paket
  erweitert (mehrere mit Komma), oder „fehlt: <was>“. Ohne Beleg oder mit einer Datei, die es nicht gibt, legt die AMW nichts an.
  Ein Nachtrag (hinweise.md) darf "pakete": [] liefern – dann ist nichts zu bauen.
"""
import datetime
import functools
import json
import os
import re
import time

from . import claude_start, db, kern, planer, rechte

FAELLIG ="feinplan_faellig"        # plan_ereignis.art – {"bogen", "nr", "anlass"}, einmal je Meilenstein
ANGESTOSSEN, ENTWURF = "feinplan_angestossen", "feinplan_entwurf"
FORTSCHRITT = "feinplaner"          # planer_fortschritt.art
MODELL, EFFORT = "opus", "high"     # TH164: gründliches Modell (Einstellung je Projekt kommt mit den Freigaben, A2032)
FRIST_S = 20 * 60
LAEUFT_H = 6
MAX_FRAGEN = 5
SCHEMA_TEXT = (__doc__ or "")[(__doc__ or "").find("Schema des Feinplans"):].strip()
_TH = re.compile(r"\bTH(\d+)\b")

AUFTRAG = (
    "Du bist der Planer eines Software-Projekts und machst die Feinplanung für den nächsten Meilenstein (oder die Meilensteine, "
    "die gleichzeitig laufen dürfen). Lies meilenstein.md (was zu planen ist: Ziel, fertig wenn, Themen), jede Datei unter "
    "themen/, beschluesse.md, meilensteine.md (der ganze Grobplan), pakete.md (offene Pakete), gebaut.md (alle Pakete dieser "
    "Meilensteine mit Status, auch verworfene, und die fertigen zu diesen Themen – nichts davon noch einmal planen, Verworfenes kommt "
    "nicht wieder), hinweise.md (Hinweise des Menschen, falls vorhanden), sperrliste.md (Pfade, "
    "die ein p-Paket nie ändern darf), befehle.md (Befehle, die als Abnahme-Befehl gesperrt sind – kein python -c, nichts Verkettetes) und schema.md (das Antwort-Format). Zerlege jeden Meilenstein in Arbeitspakete: je Paket Ziel (auftrag), Thema, Dateien (bereiche), Abnahme "
    "mit Prüfbefehl, Abhängigkeiten (nach), Größe und Art, und die Entscheidung, wer es ausführt: p (headless) ist die Vorgabe "
    "für jedes Paket ohne Oberfläche mit Abnahme-Befehl, sonst ein Agent im Fenster mit Grund (Regeln unten); Modell und Denkstufe nur, wenn sie von der "
    "Empfehlung abweichen sollen. Ein p-Paket nennt in bereiche nie einen Pfad aus sperrliste.md: Testdateien (tests/…) nur mit "
    "pakettyp test-schreiben oder test-ergaenzen; braucht ein Paket andere gesperrte Pfade, läuft es als agent mit interaktiv_grund "
    "„gesperrter Bereich“ (A2067). Pakete, die gleichzeitig laufen, ändern nie dieselben Dateien – teilen sie Dateien, bekommen "
    "sie nie_gleichzeitig, keine Kette. Die Arbeitsschritte im Paket "
    "planst du nicht. Der Ordner, in dem du arbeitest, ist der Stand des Projekts (nur lesen): sieh vor jedem Paket nach, was es "
    "schon gibt, und trag es in bestand ein (Datei:Zeile oder „fehlt: …“). Unklares, das den Schnitt ändert, stellst du als Frage mit Optionen, Empfehlung und Grund. Antworte NUR "
    "mit dem JSON-Objekt nach schema.md – kein Text davor oder danach. Du änderst nichts, du schreibst keine Dateien, du führst "
    "nichts aus.\n\n" + planer.REGELN_TH161)


# --- Wann fein planen ------------------------------------------------------------------------------------------------------

def _zustaende(con, pid):
    from . import planansicht
    return planansicht._zustaende(con, pid)


def _grob_offen(con, pid):
    z = _zustaende(con, pid)
    return any(not (z.get((r[0], "grob")) or {}).get("an")
               for r in con.execute("SELECT id FROM bogen WHERE projekt_id = ? AND status = 'geplant'", (pid,)))


def _offene(con, bid):
    return [r[0] for r in con.execute("SELECT status FROM aufgabe WHERE bogen_id = ? AND status NOT IN ('fertig', 'verworfen')", (bid,))]


def _hat_pakete(con, bid):
    return bool(con.execute("SELECT 1 FROM aufgabe WHERE bogen_id = ? AND status != 'verworfen' LIMIT 1", (bid,)).fetchone())


def letztes_laeuft(con, bid):
    """Nur noch laufende Pakete offen (mindestens eins) – nichts wartet mehr auf einen Start."""
    offen = _offene(con, bid)
    return bool(offen) and all(s == "laeuft" for s in offen)


def anlass(con, pid):
    """Warum jetzt fein planen? „erster“ (kein Meilenstein läuft), „bereit“ (der laufende ist bereit zur Abnahme), „letztes“
    (sein letztes Paket läuft) – oder None, solange ein laufender noch Pakete vor sich hat."""
    from . import abschlusslage, planautomatik
    aktiv = [b for b in con.execute("SELECT * FROM bogen WHERE projekt_id = ? AND status = 'aktiv' ORDER BY nr, id", (pid,)).fetchall()
             if not abschlusslage.laufend(con, b["id"])]     # A2082: ein laufender hat kein Ende – er hält den nächsten nicht auf
    if not aktiv:
        return "erster"
    for b in aktiv:
        if not (planautomatik.bereit_zur_abnahme(con, b) or letztes_laeuft(con, b["id"])):
            return None                              # ein laufender hat noch Arbeit vor sich – nicht vorplanen
    return "bereit" if all(planautomatik.bereit_zur_abnahme(con, b) for b in aktiv) else "letztes"


def naechster(con, pid):
    """Der nächste Meilenstein, der fein geplant werden muss (Zeile) – oder None. Der Reihe nach (Nummer): steht davor ein
    Meilenstein, dessen Grob-Freigabe fehlt oder dessen Plan noch auf das Ja wartet, wird nichts vorgeplant."""
    z = _zustaende(con, pid)
    for b in con.execute("SELECT * FROM bogen WHERE projekt_id = ? AND status = 'geplant' ORDER BY nr, id", (pid,)).fetchall():
        if not (z.get((b["id"], "grob")) or {}).get("an"):
            return None                              # erst wenn sein Meilenstein freigegeben ist
        if not _hat_pakete(con, b["id"]):
            return b
        if not (z.get((b["id"], "plan")) or {}).get("an"):
            return None                              # ein Plan wartet schon auf das Ja – nur der nächste ist voll geplant
    return None


def gruppe(con, pid, b):
    """Der Meilenstein und die, die laut Grobplan gleichzeitig mit ihm laufen dürfen und noch fein zu planen sind (geplant,
    Grob-Freigabe, ohne Pakete) – Zeilen, nach Nummer."""
    from . import grobplan
    ja = grobplan.angenommen(con, pid) or {}
    gleich = ja.get("gleichzeitig") or {}
    nrs = {f"M{b['nr']}"} | set(gleich.get(f"M{b['nr']}") or []) | {k for k, v in gleich.items() if f"M{b['nr']}" in (v or [])}
    z = _zustaende(con, pid)
    aus = [b]
    for x in con.execute("SELECT * FROM bogen WHERE projekt_id = ? AND status = 'geplant' AND id != ? ORDER BY nr, id",
                         (pid, b["id"])).fetchall():
        if f"M{x['nr']}" in nrs and (z.get((x["id"], "grob")) or {}).get("an") and not _hat_pakete(con, x["id"]):
            aus.append(x)
    return sorted(aus, key=lambda x: (x["nr"], x["id"]))


def _schon(con, pid, bid):
    return con.execute("SELECT 1 FROM plan_ereignis WHERE projekt_id = ? AND art = ? AND bogen_id = ?", (pid, FAELLIG, bid)).fetchone()


def _lead_beauftragen(con, pid, boegen, grund):
    """Wenn kein Feinplaner laufen kann (aus, Tagesgrenze): der Lead zerlegt den Meilenstein selbst in Pakete."""
    lead = kern.lead(con, pid)
    if not lead:
        return
    namen = ", ".join(f"{b['nr']} „{b['titel'][:50]}“" for b in boegen)
    with db.schreiben(con):
        kern._posten(con, pid, "AMW", lead, "auftrag", f"Meilenstein {namen} jetzt fein planen"[:140],
                     f"{grund}. Pakete für Meilenstein {namen} anlegen (Ziel, Thema, Dateien, Abnahme, Abhängigkeiten, Dauer)"
                     " und den Plan zur Freigabe stellen – das Ja startet ihn.")


GRENZE = "feinplan_grenze"          # A2681 – {"boegen", "grund", "hinweis", "nacharbeit"}: an der Tagesgrenze, die AMW holt es nach
GRENZE_ERLEDIGT = "feinplan_grenze_erledigt"   # {"boegen", "warum"}


def _planer_anstossen(con, pid, boegen, grund):
    """Der Weg für fällige Meilensteine: den Feinplaner anstoßen; geht das nicht, plant der Lead – außer an der Tagesgrenze der
    Planer (A2681): dann merkt die AMW ihn vor, sagt es dem Lead nur zur Kenntnis und stößt ihn selbst neu an (nachholen)."""
    erg = anstossen(con, pid, [b["id"] for b in boegen])
    if erg["gestartet"]:
        return
    if "Tagesgrenze" in erg["text"]:                  # vorgemerkt und gefragt hat anstossen schon (F5660)
        return
    _lead_beauftragen(con, pid, boegen, f"{grund}. Feinplaner nicht gestartet: {erg['text']}")


def _grenze_offen(con, pid, ids):
    """Das jüngste Vormerken für genau diese Meilensteine, solange kein Anstoßen und kein „erledigt“ danach kam – oder None."""
    w = _ereignisse(con, pid, GRENZE, ids)
    if not w:
        return None
    spaeter = [e for art in (ANGESTOSSEN, GRENZE_ERLEDIGT) for e in _ereignisse(con, pid, art, ids) if e["id"] > w[-1]["id"]]
    return None if spaeter else w[-1]


def nachholen(con, pid):
    """A2681 (B3034): Dienst-Runde – vorgemerkte Feinpläne neu anstoßen, sobald die Tagesgrenze der Planer wieder Luft hat. Sind die
    Meilensteine inzwischen geplant (Pakete da) oder nicht mehr offen, ist das Vormerken erledigt. Ohne Nachricht an den Lead. Texte."""
    from . import planer
    grenze = planer.tagesgrenze(con, pid)
    if grenze is not None and planer.heute_usd(con, pid) >= grenze:
        return []
    aus, gesehen = [], set()
    for w in reversed(_ereignisse(con, pid, GRENZE)):
        ids = tuple(w.get("boegen") or [])
        if ids in gesehen or not ids or not _grenze_offen(con, pid, list(ids)):
            continue
        gesehen.add(ids)
        boegen = [b for b in (con.execute("SELECT * FROM bogen WHERE id = ? AND projekt_id = ?", (i, pid)).fetchone() for i in ids) if b]
        warum = ("nicht mehr offen" if len(boegen) < len(ids) or any(b["status"] not in ("geplant", "aktiv") for b in boegen)
                 else "schon geplant" if any(con.execute("SELECT 1 FROM aufgabe WHERE bogen_id = ?", (b["id"],)).fetchone() for b in boegen)
                 else None)
        if warum:
            with db.schreiben(con):
                _ereignis(con, pid, "AMW", GRENZE_ERLEDIGT, boegen=list(ids), warum=warum)
            continue
        erg = anstossen(con, pid, list(ids), hinweis=w.get("hinweis"), nacharbeit=bool(w.get("nacharbeit")),   # F5660: dieselben Werte
                        aenderung=w.get("aenderung"))
        if erg["gestartet"]:
            aus.append(erg["text"])
        elif "Tagesgrenze" in erg["text"]:
            break
    return aus


ANSTOSSEN = _planer_anstossen        # Tests setzen eine Attrappe

GRUND = {"erster": "Der Grobplan steht, noch läuft kein Meilenstein",
         "bereit": "Der laufende Meilenstein ist bereit zur Abnahme",
         "letztes": "Im laufenden Meilenstein läuft das letzte Paket"}


def projekt(con, pid):
    """Eine Runde für ein Projekt: Feinplanung des nächsten Meilensteins (mit seinen gleichzeitigen) anstoßen, wenn es Zeit
    ist – einmal je Meilenstein. Rückgabe [(Bogen-Id, Anlass)]."""
    from . import planautomatik
    if not planautomatik.an(con, pid):
        return []
    a = anlass(con, pid)
    if a == "erster" and _grob_offen(con, pid):
        return []                                    # „nach dem Grobplan“: erst wenn alle geplanten Meilensteine frei sind
    b = naechster(con, pid) if a else None
    if not a or not b or _schon(con, pid, b["id"]):
        return []
    boegen = [x for x in gruppe(con, pid, b) if x["id"] == b["id"] or not _schon(con, pid, x["id"])]
    with db.schreiben(con):
        for x in boegen:
            db.einfuegen(con, "plan_ereignis", projekt_id=pid, zeit_utc=db.jetzt(), von="AMW", art=FAELLIG, bogen_id=x["id"],
                         text=json.dumps({"bogen": x["id"], "nr": x["nr"], "anlass": a}, ensure_ascii=False))
    ANSTOSSEN(con, pid, boegen, GRUND[a])
    return [(x["id"], a) for x in boegen]


def runde(con):
    """Vom Dienst je Aufsichtsrunde: alle Projekte; ein Projekt hält die anderen nie auf."""
    aus = []
    for (pid,) in con.execute("SELECT id FROM projekt").fetchall():
        try:
            aus += projekt(con, pid)
        except Exception as x:                       # noqa: BLE001
            aus.append((0, f"Projekt {pid}: {type(x).__name__}: {x}"))
    return aus


def plan_starten(con, pid, von, bid) -> dict:
    """„Plan freigeben und starten“ – ein Klick: das Ja zum Feinplan; ist der Plan damit frei (Mensch allein, oder das zweite Ja
    von Co bzw. Lead), geht der Meilenstein sofort in die Umsetzung (reihenfolge.starten: aktiv, startklar, verteilen) –
    auch während der vorige noch auf seine Abnahme wartet. {"frei", "ja_fehlt"?, "gestartet"?}"""
    from . import planansicht, reihenfolge
    r = planansicht.freigeben(con, pid, von, bid, "plan")
    if not r.get("frei"):
        return r
    starter = von if kern.ist_lead(con, pid, von) else (kern.lead(con, pid) or kern.ENTWICKLER)
    return {**r, "gestartet": reihenfolge.starten(con, pid, starter, bid)}


def meilenstein_starten(con, pid, von, bid) -> dict:
    """A2353 („M<n> starten?“ in „Für dich“, TH156 Regel 6): ein Klick – Meilenstein (grob) freigeben, falls noch nicht, dann
    „Plan freigeben und starten“ (plan_starten); ist der Plan schon frei, nur starten. Hängt nicht an anderen Meilensteinen.
    Vorher geprüft, damit nicht nur die Hälfte frei wird: geplant, mit Paketen. {"frei", "ja_fehlt"?, "gestartet"?}"""
    from . import planansicht, reihenfolge
    b = planansicht._bogen(con, pid, bid)
    if b["status"] != "geplant":
        raise kern.AmwFehler(f"Meilenstein {b['nr']} ist {b['status']}")
    if not planansicht._pakete(con, pid, bid):
        raise kern.AmwFehler(f"Meilenstein {b['nr']} hat noch keinen Plan")
    z = planansicht._zustaende(con, pid)
    if not (z.get((bid, "grob")) or {}).get("an"):
        r = planansicht.freigeben(con, pid, von, bid, "grob")
        if not r.get("frei"):
            return r
    if not (z.get((bid, "plan")) or {}).get("an"):
        return plan_starten(con, pid, von, bid)
    starter = von if kern.ist_lead(con, pid, von) else (kern.lead(con, pid) or kern.ENTWICKLER)
    return {"frei": True, "gestartet": reihenfolge.starten(con, pid, starter, bid)}


# --- Ereignisse ------------------------------------------------------------------------------------------------------------

def _ereignis(con, pid, von, art, **werte):
    """In der Transaktion des Aufrufers."""
    return db.einfuegen(con, "plan_ereignis", projekt_id=pid, zeit_utc=db.jetzt(), von=von, art=art,
                        bogen_id=(werte.get("boegen") or [None])[0], text=json.dumps(werte, ensure_ascii=False))


def _ereignisse(con, pid, art, boegen=None):
    aus = []
    for r in con.execute("SELECT id, von, zeit_utc, text FROM plan_ereignis WHERE projekt_id = ? AND art = ? ORDER BY id", (pid, art)):
        try:
            d = json.loads(r["text"] or "{}")
        except ValueError:
            continue
        if isinstance(d, dict) and (boegen is None or d.get("boegen") == sorted(boegen)):
            aus.append({**d, "id": r["id"], "von": r["von"], "zeit_utc": r["zeit_utc"]})
    return aus


def _zeilen(con, pid, boegen):
    aus = []
    for bid in boegen:
        b = con.execute("SELECT * FROM bogen WHERE id = ? AND projekt_id = ?", (bid, pid)).fetchone()
        if not b:
            from . import meilensteine
            raise kern.AmwFehler(meilensteine.unbekannt(bid))
        aus.append(b)
    return sorted(aus, key=lambda x: (x["nr"], x["id"]))


def themen_der(con, pid, b):
    """Die Themen eines Meilensteins (TH-Verweise im Ziel – so legt sie der Grobplan an, A2030), nur vorhandene."""
    aus = []
    for t in _TH.findall(" ".join(str(b[k] or "") for k in ("ziel", "titel"))):
        if int(t) not in aus and con.execute("SELECT 1 FROM thema WHERE id = ? AND projekt_id = ?", (int(t), pid)).fetchone():
            aus.append(int(t))
    return aus


# --- Feinplaner anstoßen und laufen lassen ---------------------------------------------------------------------------------

def laeuft(con, pid, boegen):
    """Läuft gerade ein Feinplaner für genau diese Meilensteine? Das jüngste „angestoßen“ ohne Entwurf derselben Fassung."""
    an = _ereignisse(con, pid, ANGESTOSSEN, boegen)
    if not an:
        return None
    if any(e.get("fassung") == an[-1].get("fassung") for e in _ereignisse(con, pid, ENTWURF, boegen)):
        return None
    t = db.utc_lesen(an[-1]["zeit_utc"])
    return None if (datetime.datetime.now(datetime.timezone.utc) - t).total_seconds() > LAEUFT_H * 3600 else an[-1]


def _naechste_fassung(con, pid, boegen):
    return 1 + max([e.get("fassung") or 0 for e in _ereignisse(con, pid, ANGESTOSSEN, boegen)] or [0])


def _spawn(pid, boegen, fassung):
    return claude_start.losgeloest("planer", "--fein", "--projekt-id", pid, "--boegen", ",".join(str(b) for b in boegen),
                                   "--fassung", fassung)     # A2304


STARTER = _spawn             # Tests setzen eine Attrappe; tests/abschotten schaltet das Anstoßen ganz ab (AMW_PLANER_AUS)


def anstossen(con, pid, boegen, von="AMW", hinweis=None, nacharbeit=False, aenderung=None) -> dict:
    """Den Feinplaner für diese Meilensteine anstoßen (nacharbeit, A2029: neue Pakete in einem laufenden Meilenstein, die gleich
    starten) – außer er ist aus, einer läuft schon oder die Tagesgrenze der Planer ist erreicht. A2419: der Projekt-Schalter
    sperrt ihn nicht (der Planer liest nur; der Schalter sperrt die Umsetzung). aenderung (A3075) {"thema", "alt", "neu"}: der
    Planer bekommt für dieses Thema nur den Unterschied der Fassungen. Rückgabe {"gestartet": bool, "text"}."""
    from . import planer, planer_fortschritt
    boegen = sorted(boegen)
    if os.environ.get("AMW_PLANER_AUS"):
        return {"gestartet": False, "text": "Planer ist aus"}
    zeilen = _zeilen(con, pid, boegen)
    with db.schreiben(con):                               # in einer Schreib-Transaktion: nie doppelt angestoßen
        if laeuft(con, pid, boegen):
            return {"gestartet": False, "text": "Es plant schon ein Feinplaner"}
        grenze = planer.tagesgrenze(con, pid)
        usd = planer.heute_usd(con, pid)
        an_grenze = grenze is not None and usd >= grenze
        if an_grenze and not _grenze_offen(con, pid, boegen):   # F5660 (B3017): vormerken mit denselben Werten, dann einmal am Tag fragen
            _ereignis(con, pid, "AMW", GRENZE, boegen=boegen, grund="Tagesgrenze der Planer", hinweis=(hinweis or "").strip()[:2000] or None,
                      **({"nacharbeit": True} if nacharbeit else {}), **({"aenderung": aenderung} if aenderung else {}))
        if not an_grenze:
            fassung = _naechste_fassung(con, pid, boegen)
            werte = {"boegen": boegen, "fassung": fassung, "modell": MODELL, "hinweis": (hinweis or "").strip()[:2000] or None,
                     **({"nacharbeit": True} if nacharbeit else {}), **({"aenderung": aenderung} if aenderung else {}),
                     **planer_fortschritt.ausloeser(von)}
            eid = _ereignis(con, pid, von, ANGESTOSSEN, **werte)
    if an_grenze:                                         # nach der Transaktion: die Frage an den Menschen (einmal am Tag)
        from . import menschfrage
        menschfrage.planer_grenze_fragen(con, pid)
        return {"gestartet": False, "text": f"Tagesgrenze der Planer erreicht ({usd:.2f} von {grenze:.2f} $) – vorgemerkt; die AMW plant"
                                            " neu, sobald die Grenze Luft hat (neuer Tag oder höhere Grenze in „Für dich“)"}
    try:
        prozess = STARTER(pid, boegen, fassung)
    except OSError as e:
        entwurf_eintragen(con, pid, boegen, fassung, None, modell=MODELL, fehler=f"Feinplaner ließ sich nicht starten: {e}")
        return {"gestartet": False, "text": f"Feinplaner ließ sich nicht starten ({e})"}
    with db.schreiben(con):
        con.execute("UPDATE plan_ereignis SET text = ? WHERE id = ?", (json.dumps({**werte, "prozess": prozess}, ensure_ascii=False), eid))
    namen = ", ".join(f"M{b['nr']}" for b in zeilen)
    return {"gestartet": True, "text": f"Feinplan {namen} Fassung {fassung}: Planer ({MODELL}) angestoßen"}


NACHTRAG = "feinplan_nachtrag"      # A3075 {"thema", "fassung", "neu_geplant", "nacharbeit"} – einmal je Thema und Fassung


def folgen_anstossen(con, pid, tid, fassung, neu, nach, beleg, von="AMW"):
    """A3075: der EINE Anstoß nach einer Änderung am Thema tid (neue Fassung; fassung None beim Ablösen) – themen.nach_freigabe,
    thema_abloesen.folgen und aenderungen_karten.entscheiden rufen nur diese Funktion. Einmal je Thema und Fassung (das Ereignis
    sperrt jeden weiteren Anstoß): die fein geplanten, nicht gestarteten Meilensteine (neu) plant der Feinplaner neu, die
    laufenden (nach) bekommen zusammen EINEN Nachtrag – bei einer neuen Fassung nur mit dem Unterschied zur vorigen. Rückgabe:
    True, wenn angestoßen wurde (False: schon einmal für diese Fassung, oder nichts betroffen)."""
    from . import themen
    neu, nach = sorted(neu or []), sorted(nach or [])
    if not neu and not nach:
        return False
    with db.schreiben(con):
        if any(e.get("thema") == tid and e.get("fassung") == fassung for e in _ereignisse(con, pid, NACHTRAG)):
            return False
        _ereignis(con, pid, von, NACHTRAG, thema=tid, fassung=fassung, neu_geplant=neu, nacharbeit=nach)
    wer: dict = {"von": von} if von != "AMW" else {}                     # nur Abweichendes – der Aufruf bleibt wie bisher
    if neu:
        anstossen(con, pid, neu, hinweis=f"neu geplant wegen {beleg}", **wer)
    if nach:
        alt = themen.fassung_vorher(con, pid, tid, fassung) if fassung else None
        mehr: dict = {"aenderung": {"thema": tid, "alt": alt, "neu": fassung}} if alt else {}
        anstossen(con, pid, nach, hinweis=f"Nachtrag: {beleg}", nacharbeit=True, **wer, **mehr)
    return True


def neu_planen(con, pid, von, bid, hinweis=None) -> dict:
    """„Überarbeiten lassen“: eine neue Fassung des Feinplans, mit Hinweis an den Planer – Lead oder Mensch, solange der Plan
    nicht freigegeben ist und der Meilenstein noch nicht läuft."""
    if not rechte.mensch_oder_lead(con, pid, von):
        raise kern.AmwFehler("Neu fein planen lassen der Lead oder der Mensch")
    b = _zeilen(con, pid, [bid])[0]
    if b["status"] != "geplant":
        raise kern.AmwFehler(f"Meilenstein {b['nr']} ist {b['status']} – fein geplant wird nur ein geplanter Meilenstein")
    if (_zustaende(con, pid).get((bid, "plan")) or {}).get("an"):
        raise kern.AmwFehler(f"Der Plan von Meilenstein {b['nr']} ist schon freigegeben – erst zurückholen")
    letzte = [e for e in _ereignisse(con, pid, ENTWURF) if bid in (e.get("boegen") or [])]
    boegen = letzte[-1]["boegen"] if letzte else [bid]
    return anstossen(con, pid, boegen, von=von, hinweis=hinweis)


def antworten_text(con, pid, zeilen):
    """A2195: Antworten auf die Fragen, die frühere Feinpläne dieser Meilensteine gestellt haben – Teil von hinweise.md."""
    nrs = {f"M{b['nr']}" for b in zeilen}
    aus = []
    for f in kern.antworten_an_amw(con, pid, "Feinplan "):
        kopf = f["kurz"][len("Feinplan "):].split(":", 1)[0]
        if nrs & {x.strip() for x in kopf.split(",")}:
            aus.append(f"- F{f['id']} {f['kurz']}\n  Antwort ({f['von'] or '–'}): {f['antwort']}")
    return ("\n## Antworten auf deine Fragen (gelten für diesen Plan)\n\n" + "\n".join(aus) + "\n") if aus else ""


def unterschied(con, tid, alt, neu):
    """A3075: themen/TH….md eines Nachtrags – nur der Unterschied der Fassungen alt → neu (unified diff ohne Kontext)."""
    import difflib
    text = {nr: (con.execute("SELECT text FROM thema_fassung WHERE thema_id = ? AND nr = ?", (tid, nr)).fetchone() or [""])[0] or ""
            for nr in (alt, neu)}
    t = con.execute("SELECT name FROM thema WHERE id = ?", (tid,)).fetchone()
    diff = list(difflib.unified_diff(text[alt].splitlines(), text[neu].splitlines(), f"Fassung {alt}", f"Fassung {neu}", n=0, lineterm=""))
    return (f"# TH{tid} {t['name'] if t else ''} – Unterschied Fassung {alt} → {neu}\n\nNur diese Zeilen sind neu (+) oder entfallen"
            " (-); alles andere ist schon geplant.\n\n```diff\n" + ("\n".join(diff) or "(kein Unterschied)") + "\n```\n")


def bestand_text(con, pid, zeilen, themen):
    """A3075: gebaut.md – alle Pakete der Meilensteine (jeder Status, auch verworfen) und die fertigen Pakete der Themen."""
    from . import planer
    ms = [f"- M{b['nr']}: A{a['id']} [{a['status']}] {a['titel']}" for b in zeilen
          for a in con.execute("SELECT id, titel, status FROM aufgabe WHERE bogen_id = ? ORDER BY id", (b["id"],)).fetchall()]
    th = [f"- TH{tid}: A{i} [fertig] {t}" for tid in themen for i, t in planer.gebaut_zum_thema(con, pid, tid)]
    return ("# Bestand – nichts davon noch einmal planen, Verworfenes kommt nicht wieder\n\n## Pakete dieser Meilensteine\n\n"
            + ("\n".join(ms) or "(keine)") + "\n\n## Fertig zu diesen Themen\n\n" + ("\n".join(th) or "(nichts)") + "\n")


LEER_GUELTIG = ("\n## Nachtrag\n\nPlane nur für das, was neu oder geändert ist. Ist nichts zu bauen, ist die leere Liste die richtige"
                " Antwort: {\"pakete\": []}.\n")


def _dateien(con, pid, zeilen, hinweis, ordner, aenderung=None, nacharbeit=False):
    from . import grobplan
    os.makedirs(os.path.join(ordner, "themen"), exist_ok=True)
    themen = []
    for b in zeilen:
        themen += [t for t in themen_der(con, pid, b) if t not in themen]
    ms = []
    for b in zeilen:
        ms.append(f"## M{b['nr']} {b['titel']}\n\nZiel: {b['ziel'] or '–'}\nFertig, wenn: {b['abnahme'] or '–'}\n"
                  f"Themen: {', '.join(f'TH{t}' for t in themen_der(con, pid, b)) or '–'}\n")
    teile = {"meilenstein.md": "# Fein zu planen\n\n" + "\n".join(ms)}
    for tid in themen:
        t = con.execute("SELECT name FROM thema WHERE id = ?", (tid,)).fetchone()
        frei = (grobplan.themen_frei(con, pid).get(tid) or {})
        teile[f"themen/TH{tid}.md"] = grobplan.thema_datei(tid, {"name": t["name"] if t else "", **frei})   # A2194: wartende Fassung als Entwurf
    if aenderung and aenderung.get("thema") in themen:                       # A3075: beim Nachtrag nur der Unterschied
        teile[f"themen/TH{aenderung['thema']}.md"] = unterschied(con, aenderung["thema"], aenderung["alt"], aenderung["neu"])
    b = con.execute("SELECT id, thema, stichwort, regel FROM beschluss WHERE projekt_id = ? AND status = 'gilt' ORDER BY thema, id",
                    (pid,)).fetchall()
    teile["beschluesse.md"] = "# Geltende Beschlüsse\n\n" + ("\n".join(f"- B{x['id']} [{x['thema'] or '–'}] {x['stichwort']}: {x['regel']}"
                                                                      for x in b) or "(keine)") + "\n"
    ja = grobplan.angenommen(con, pid) or {}
    alle = con.execute("SELECT nr, titel, status, ziel FROM bogen WHERE projekt_id = ? AND status IN ('geplant', 'aktiv', 'fertig')"
                       " ORDER BY nr", (pid,)).fetchall()
    zeilen_ms = []
    for x in alle:
        k = f"M{x['nr']}"
        nach, gleich = (ja.get("nach") or {}).get(k) or [], (ja.get("gleichzeitig") or {}).get(k) or []
        zeilen_ms.append(f"- {k}: {x['titel']} [{x['status']}]" + (f" – Ziel: {x['ziel']}" if x["ziel"] else "")
                         + (" – nach " + ", ".join(nach) if nach else "") + (" – gleichzeitig mit " + ", ".join(gleich) if gleich else ""))
    teile["meilensteine.md"] = "# Grobplan – alle Meilensteine\n\n" + ("\n".join(zeilen_ms) or "(keine)") + "\n"
    offen = con.execute("SELECT id, titel, status FROM aufgabe WHERE projekt_id = ? AND status NOT IN ('fertig', 'verworfen')"
                        " ORDER BY id DESC LIMIT 200", (pid,)).fetchall()
    teile["pakete.md"] = "# Offene Pakete des Projekts\n\n" + ("\n".join(f"- A{x['id']} [{x['status']}] {x['titel']}" for x in offen)
                                                             or "(keine)") + "\n"
    teile["gebaut.md"] = bestand_text(con, pid, zeilen, themen)              # A3075
    teile["hinweise.md"] = ("# Hinweise des Menschen\n\n" + ((hinweis or "").strip() or "(keine)") + "\n" + antworten_text(con, pid, zeilen)
                            + (LEER_GUELTIG if aenderung or nacharbeit else ""))
    teile["schema.md"] = "# Antwort-Format\n\n" + SCHEMA_TEXT + "\n"
    teile["sperrliste.md"] = sperrliste_text(con, pid)                       # A2067
    from . import arbeiter
    teile["befehle.md"] = arbeiter.befehle_text()                            # A2076
    for name, text in teile.items():
        with open(os.path.join(ordner, *name.split("/")), "w", encoding="utf-8", newline="\n") as d:
            d.write(text)
    return sorted(teile)


def sperrliste_text(con, pid):
    """A2067: die gesperrten Bereiche für den Planer – feste Liste (abnahme.GESPERRT) und Muster des Projekts, mit der Regel."""
    from . import abnahme
    fest = [f"- `{m}` – {g}" for m, art, g in abnahme.GESPERRT if art == "fest"]
    test = [f"- `{m}` – {g} (frei nur mit pakettyp test-schreiben oder test-ergaenzen)" for m, art, g in abnahme.GESPERRT if art == "test"]
    projekt = [f"- `{m}` – Sperrmuster des Projekts" for m in abnahme.projekt_muster(con, pid)]
    return ("# Gesperrte Bereiche – ein p-Paket ändert sie nie\n\n"
            "Regel: Ein Paket mit \"ausfuehrung\": \"p\" nennt in \"bereiche\" keinen dieser Pfade. Testdateien nur mit \"pakettyp\": "
            "\"test-schreiben\" oder \"test-ergaenzen\" (oder ein eigenes Test-Paket als Vorgänger); fehlt der Typ, setzt die AMW selbst auf "
            "test-schreiben. Braucht ein Paket einen anderen "
            "gesperrten Pfad, läuft es als \"agent\" mit \"interaktiv_grund\": \"gesperrter Bereich\".\n\n"
            "## Testdateien\n\n" + ("\n".join(test) or "(keine)") + "\n\n## Immer gesperrt\n\n" + ("\n".join(fest) or "(keine)")
            + "\n\n## Muster des Projekts\n\n" + ("\n".join(projekt) or "(keine)") + "\n")


def planen_mit_nachbesserung(con, pid, boegen, zeilen, hinweis, modell, prog=None, zusatz=None, melden=None, nacharbeit=False,
                             aenderung=None):
    """A2067: planen; passt die Antwort nicht zum Schema (pruefen), geht der Fund EINMAL automatisch zurück an den Planer – erst
    eine zweite Antwort, die nicht passt, sieht der Mensch als „Plan passte nicht“. Kosten beider Läufe zählen zusammen."""
    from . import planer, planpruefung
    mehr = {**({"nacharbeit": True} if nacharbeit else {}), **({"aenderung": aenderung} if aenderung else {})}   # A3075
    aus = planen(con, pid, zeilen, hinweis, modell, prog=prog, zusatz=zusatz, **mehr)
    if aus.get("fehler") or aus.get("ergebnis") is None:
        return aus
    try:
        befunde = planpruefung.pruefen(con, pid, pruefen(aus["ergebnis"], con, pid, boegen, nacharbeit=nacharbeit))   # A2263: Plan-Prüfung
        if not befunde:
            return aus
        warum = planer.nachbessern_geht_nicht(con, pid, aus.get("usd"))   # Rücklauf nur innerhalb der Tagesgrenze
        if warum:
            return {**aus, "nicht_nachgebessert": warum}
        text = planpruefung.hinweis(befunde)
    except planer.PlanFehler as e:
        text = ("Deine erste Antwort passte nicht zum Schema bzw. zu den Regeln. Bessere genau diese Funde nach und antworte wieder nur "
                "mit dem JSON:\n" + "\n".join(f"- {f}" for f in e.fehler[:25]))
        befunde = e.fehler
    if melden:
        melden(f"Antwort passte nicht ({len(befunde)} Funde) – eine Nachbesserung")
    zweiter = ((hinweis or "").strip() + "\n\n" if (hinweis or "").strip() else "") + text + (
        "" if text.startswith("Deine") else "\nAntworte wieder nur mit dem JSON.")
    neu = planen(con, pid, zeilen, zweiter, modell, prog=prog, zusatz=zusatz, **mehr)
    usd = [x for x in (aus.get("usd"), neu.get("usd")) if isinstance(x, (int, float))]
    return {**neu, "usd": round(sum(usd), 4) if usd else None,
            "nachgebessert": [x["text"] if isinstance(x, dict) else x for x in befunde]}


PLAN_ORDNER = "_amw_plan"            # A3075: die Dateien der AMW neben dem Stand des Projekts, nicht darin


def planen(con, pid, zeilen, hinweis, modell, prog=None, zusatz=None, nacharbeit=False, aenderung=None):
    """Der Feinplaner selbst, in einem eigenen Ordner (wie ein Platz) – A3075: ein Klon des Projektordners (nur lesen), die Dateien
    der AMW darin unter PLAN_ORDNER. Rückgabe {"ergebnis", "usd", "fehler"}."""
    quelle = (con.execute("SELECT pfad_repo FROM projekt WHERE id = ?", (pid,)).fetchone() or [None])[0]

    def vorbereiten(klon):
        namen = _dateien(con, pid, zeilen, hinweis, os.path.join(klon, PLAN_ORDNER), aenderung=aenderung, nacharbeit=nacharbeit)
        return AUFTRAG + f"\n\nDateien (im Ordner {PLAN_ORDNER}/): " + ", ".join(namen)
    r = claude_start.zuarbeit(con, "feinplan", vorbereiten, modell, EFFORT, prog=prog, zusatz=zusatz, frist_s=FRIST_S,   # A2304
                              quelle=quelle)
    erg = r.get("ergebnis") or {}
    usd = erg.get("total_cost_usd")
    if r.get("abweichungen"):
        return {"ergebnis": None, "usd": usd, "fehler": "; ".join(r["abweichungen"])[:500]}
    text = (erg.get("result") or "").strip()
    if r.get("rc") != 0 or erg.get("is_error") or not text:
        return {"ergebnis": None, "usd": usd, "fehler": r.get("fehler") or f"kein Ergebnis (rc {r.get('rc')})"}
    return {"ergebnis": planer.json_aus_text(text), "usd": usd, "fehler": None}


def ausfuehren(con, pid, boegen, fassung, prog=None, zusatz=None):
    """Als angemeldeter Lauf der Lauf-Schlange (leicht): warten, bis er dran ist, planen, Entwurf eintragen (auch einen Fehler)."""
    from . import belegung, betrieb, planer_fortschritt
    boegen = sorted(boegen)
    an = next((e for e in _ereignisse(con, pid, ANGESTOSSEN, boegen) if e.get("fassung") == fassung), {})
    modell = an.get("modell") or MODELL
    zeilen = _zeilen(con, pid, boegen)
    namen = ", ".join(f"M{b['nr']}" for b in zeilen)
    agent = kern.lead(con, pid) or kern.ENTWICKLER
    lid = betrieb.lauf_start(con, pid, agent, f"Feinplaner {namen} Fassung {fassung} ({modell}, A2031, automatisch)", None,
                             False, False, None, warten=True, waechter=os.getpid(), befehl=None, ordner=None, selbst=True)
    belegung.lauf_merken(lid, os.getpid())
    fortschritt = functools.partial(planer_fortschritt.melden_still, con, pid, lid, art=FORTSCHRITT, agent=agent, modell=modell, ziel=namen, fassung=fassung,
                                    **planer_fortschritt.vom(an))
    fortschritt(was=f"Feinplan {namen} Fassung {fassung}: wartet auf einen Platz in der Lauf-Schlange",
                dauer_s=planer_fortschritt.schaetzung(con, pid, FORTSCHRITT), sofort=True)
    aus = None
    try:
        while True:
            l = betrieb.lauf_zeile(con, pid, lid)
            if l["status"] == "laeuft":
                break
            if l["status"] in ("fertig", "abgebrochen"):
                raise RuntimeError(f"L{lid} ist {l['status']} – nicht geplant")
            time.sleep(5)
        betrieb.lauf_uebernehmen(con, lid, "agent")
        fortschritt(was=f"Feinplan {namen} Fassung {fassung}: Meilenstein wird in Pakete zerlegt", sofort=True)
        aus = planen_mit_nachbesserung(con, pid, boegen, zeilen, an.get("hinweis"), modell, prog=prog, zusatz=zusatz,   # A2067
                                       melden=lambda t: fortschritt(was=f"Feinplan {namen} Fassung {fassung}: {t}", sofort=True),
                                       nacharbeit=bool(an.get("nacharbeit")), aenderung=an.get("aenderung"))
    except Exception as e:                                # noqa: BLE001 – niemand sieht die Ausgabe: als Fehler eintragen
        aus = {"ergebnis": None, "usd": None, "fehler": f"{type(e).__name__}: {e}"[:300]}
    finally:
        aus = aus or {"ergebnis": None, "usd": None, "fehler": "abgebrochen"}
        kosten = f"{aus['usd']:.2f} $" if isinstance(aus.get("usd"), (int, float)) else "Kosten unbekannt"
        try:
            betrieb.lauf_ende(con, pid, agent, lid, 1 if aus.get("fehler") else 0,
                              (f"Feinplaner {namen} Fassung {fassung}: " + (f"Fehler – {aus['fehler']}" if aus.get("fehler") else "fertig")
                               + f" · {kosten}")[:500])
        finally:
            belegung.lauf_vergessen(lid)
    e = entwurf_eintragen(con, pid, boegen, fassung, aus.get("ergebnis"), modell=modell, usd=aus.get("usd"), lauf=lid,
                          fehler=aus.get("fehler"))
    if e.get("fehler"):
        fortschritt(was=f"Feinplan {namen} Fassung {fassung}: nicht geplant", usd=aus.get("usd"), zustand="fehler",
                    fehler="; ".join(e["fehler"])[:300])
    else:
        fortschritt(was=f"Feinplan {namen} Fassung {fassung}: {len(e['angelegt'])} Pakete angelegt", usd=aus.get("usd"), zustand="fertig")
    return aus


# --- Entwurf prüfen, Pakete anlegen ----------------------------------------------------------------------------------------

ERSETZT = "Feinplan Fassung % ersetzt"     # Beleg von _verwerfen_alt – so verworfen zählt nicht als Bestand (A3075)


def _ersetzbar(con, pid, boegen):
    """Die nicht begonnenen Pakete früherer Fassungen dieser Meilensteine – die nächste Fassung ersetzt sie (_verwerfen_alt)."""
    alt = [int(v[1:]) for e in _ereignisse(con, pid, ENTWURF, boegen) for v in (e.get("angelegt") or {}).values()]
    if not alt:
        return []
    return [r[0] for r in con.execute(f"SELECT id FROM aufgabe WHERE id IN ({','.join('?' * len(alt))}) AND status = 'wartet'"
                                      " AND begonnen_utc IS NULL", alt)]


def doppelte(con, pid, boegen, themen, pakete, ausser=()):
    """A3075: Doppelprüfung – je Paket, dessen Titel einem Paket dieser Meilensteine (jeder Status, auch verworfen: Verworfenes kommt
    nicht wieder) oder einem fertigen Paket der Themen gleicht (planer.aehnlich), ein Fund. Nicht gezählt: was eine neue Fassung des
    Feinplans ersetzt hat (ERSETZT) und `ausser` (die die nächste Fassung ersetzt). Für Feinplaner und Abschlussprüfung (über
    pruefen, abschluss._nacharbeit_teilen)."""
    from . import planer
    bestand, ausser = {}, set(ausser)
    for bid in boegen:
        for a in con.execute("SELECT id, titel, status FROM aufgabe WHERE bogen_id = ? AND NOT (status = 'verworfen' AND"
                             " coalesce(beleg, '') LIKE ?) ORDER BY id", (bid, ERSETZT)).fetchall():
            if a["id"] not in ausser:
                bestand[a["id"]] = (a["titel"], a["status"])
    for tid in themen:
        for i, t in planer.gebaut_zum_thema(con, pid, tid):
            bestand.setdefault(i, (t, "fertig"))
    aus = []
    for p in pakete:
        treffer = [f"A{i} „{t}“ [{st}]" for i, (t, st) in bestand.items() if planer.aehnlich(p.get("titel"), t)]
        if treffer:
            aus.append(f"Paket {p.get('schluessel')}: gibt es schon: " + ", ".join(treffer[:3]))
    return aus


def bestand_fund(con, pid, p):
    """A3075: das Feld „bestand“ eines Pakets – „fehlt: …“ oder Datei:Zeile im Projektordner (mehrere mit Komma). Rückgabe: der Fund
    oder None. Ohne Projektordner prüft die AMW nur die Form."""
    wo = f"Paket {p.get('schluessel')}"
    v = str(p.get("bestand") or "").strip()
    if not v:
        return f"{wo}: bestand fehlt – Datei:Zeile des Vorhandenen oder „fehlt: <was>“"
    if v.lower().startswith("fehlt"):
        return None if v[5:].strip(" :") else f"{wo}: bestand „{v}“ – was fehlt?"
    wurzel = (con.execute("SELECT pfad_repo FROM projekt WHERE id = ?", (pid,)).fetchone() or [None])[0]
    for teil in (x.strip() for x in v.replace(";", ",").split(",") if x.strip()):
        m = re.fullmatch(r"(.+?):(\d+)(?:-\d+)?", teil)
        if not m:
            return f"{wo}: bestand „{teil}“ – Datei:Zeile oder „fehlt: …“"
        if wurzel and os.path.isdir(wurzel):
            pfad = os.path.normpath(os.path.join(wurzel, m.group(1)))
            if not pfad.startswith(os.path.normpath(wurzel)) or not os.path.isfile(pfad):
                return f"{wo}: bestand nennt {m.group(1)} – die Datei gibt es im Projektordner nicht"
            with open(pfad, encoding="utf-8", errors="replace") as d:
                if int(m.group(2)) > sum(1 for _ in d):
                    return f"{wo}: bestand nennt {m.group(1)}:{m.group(2)} – so viele Zeilen hat die Datei nicht"
    return None


def pruefen(daten, con, pid, boegen, nacharbeit=False, bestand=True):
    """Prüft einen Feinplan gegen das Schema: das Paket-Schema von planer.py (über planer.pruefen, mit den Meilensteinen als
    „bestehend“), dazu je Paket ein Thema seines Meilensteins, jeder Meilenstein mit Paketen (Nacharbeit: auch keins – A3075),
    der Bestand belegt (bestand – nur der Feinplaner, nicht die Nacharbeit der Abschlussprüfung) und nichts, was es schon gibt
    (doppelte, für beide), Fragen. Rückgabe vereinheitlicht; Fehler: planer.PlanFehler mit allen Funden."""
    from . import planer
    if isinstance(daten, str):
        try:
            daten = json.loads(daten)
        except ValueError as e:
            raise planer.PlanFehler([f"kein JSON: {e}"]) from None
    if not isinstance(daten, dict):
        raise planer.PlanFehler(["oben muss ein Objekt stehen"])
    f = []
    unbekannt = set(daten) - {"pakete", "fragen", "grund"}
    if unbekannt:
        f.append("unbekannte Felder: " + ", ".join(sorted(unbekannt)))
    zeilen = _zeilen(con, pid, boegen)
    themen = {f"M{b['nr']}": themen_der(con, pid, b) for b in zeilen}
    roh = daten.get("pakete")
    pakete: list = roh if isinstance(roh, list) else []
    zu = {}
    for i, p in enumerate(pakete, 1):
        if not isinstance(p, dict):
            continue
        wo = f"Paket {p.get('schluessel') or i}"
        m, t = str(p.get("meilenstein") or "").strip(), str(p.get("thema") or "").strip()
        n = _TH.fullmatch(t)
        if m in themen and not n:
            f.append(f"{wo}: thema fehlt (TH-Nummer eines Themas von {m})")
        elif n and m in themen and themen[m] and int(n.group(1)) not in themen[m]:
            f.append(f"{wo}: {t} gehört nicht zu {m} (Themen: {', '.join(f'TH{x}' for x in themen[m])})")
        if n:
            zu[str(p.get("schluessel") or "").strip()] = int(n.group(1))
        fund = bestand_fund(con, pid, p) if bestand else None                # A3075: was vorgefunden, belegt
        if fund:
            f.append(fund)
    if nacharbeit and isinstance(roh, list) and not roh:                     # A3075: beim Nachtrag ist nichts zu bauen gültig
        e = {"pakete": []}
    else:
        try:
            e = planer.pruefen({"nichts_zu_bauen": False, "meilensteine": [{"schluessel": f"M{b['nr']}", "bestehend": b["nr"]}
                                                                          for b in zeilen], "pakete": pakete}, con, pid)
        except planer.PlanFehler as x:
            f += x.fehler
            e = None
    if e:
        for m in themen if not nacharbeit else ():
            if not any(p["meilenstein"] == m for p in e["pakete"]):
                f.append(f"{m}: kein Paket – jeder Meilenstein bekommt mindestens eins")
        for p in e["pakete"]:
            p["thema"] = zu.get(p["schluessel"])
        f += doppelte(con, pid, boegen, sorted({t for x in themen.values() for t in x}), e["pakete"],
                      ausser=() if nacharbeit else _ersetzbar(con, pid, boegen))
    fragen = daten.get("fragen") or []
    if not isinstance(fragen, list) or len(fragen) > MAX_FRAGEN:
        f.append(f"fragen: Liste mit höchstens {MAX_FRAGEN}")
        fragen = []
    aus_q = []
    for i, q in enumerate(fragen, 1):
        o = q.get("optionen") if isinstance(q, dict) else None
        if not isinstance(q, dict) or not str(q.get("frage") or "").strip() or not isinstance(o, dict) or len(o) < 2 \
                or q.get("empfehlung") not in o or not str(q.get("grund") or "").strip():
            f.append(f"Frage {i}: frage, mindestens zwei optionen, empfehlung (eine der Optionen) und grund")
            continue
        aus_q.append({"frage": str(q["frage"]).strip()[:300], "optionen": {str(k): str(v)[:300] for k, v in o.items()},
                      "empfehlung": q["empfehlung"], "grund": str(q["grund"]).strip()[:1000]})
    if f or e is None:
        raise planer.PlanFehler(f or ["kein Entwurf"])
    return {"pakete": e["pakete"], "fragen": aus_q, "grund": str(daten.get("grund") or "").strip()[:1500] or None}


def _verwerfen_alt(con, pid, boegen, fassung):
    """Die nicht begonnenen Pakete früherer Fassungen dieser Meilensteine verwerfen (nie löschen) – die neue Fassung ersetzt sie."""
    weg = _ersetzbar(con, pid, boegen)
    if not weg:
        return []
    with db.schreiben(con):
        for aid in weg:
            con.execute("UPDATE aufgabe SET status = 'verworfen', beleg = ?, geaendert_utc = ? WHERE id = ?",
                        (f"Feinplan Fassung {fassung} ersetzt", db.jetzt(), aid))
            kern.paketende(con, pid, con.execute("SELECT * FROM aufgabe WHERE id = ?", (aid,)).fetchone())   # A2172
    return weg


def _anlegen(con, pid, zeilen, entwurf):
    """Die Pakete eines geprüften Feinplans anlegen – mit dem Thema je Paket (einziger Anlege-Weg für Pakete aus Themen, A2950), auch
    bei der Nacharbeit; ohne Thema im Plan erben sie den Bezug des Meilensteins (A2930, bezug_erben). Rückgabe {Schlüssel: "A<id>"}."""
    from . import arbeitspaket, bezug_erben, fertigquelle, planer, planung, themen
    von = kern.lead(con, pid) or kern.ENTWICKLER
    bogen = {f"M{b['nr']}": b["id"] for b in zeilen}
    angelegt = {}
    for p in planer.reihenfolge(entwurf):
        nach = [int(v[1:]) if v.startswith("A") else int(angelegt[v][1:]) for v in p["nach"]]
        auftrag = p["auftrag"] + (f"\n\nInteraktiv, Grund: {p['interaktiv_grund']}" if p.get("interaktiv_grund") else "")
        aid = planung.schritt_setzen(con, pid, von, titel=p["titel"], auftrag=auftrag, bogen_id=bogen[p["meilenstein"]],
                                     groesse=p["groesse"], art=p["art"], pruefbefehl=p["abnahme_befehl"], nach=nach or None,
                                     **({"dateibereich": p["bereiche"]} if p.get("bereiche") else {}))
        modell, effort = planer.p_modell(con, pid, p) if p["ausfuehrung"] == "p" else (p["modell"], p["effort"])
        arbeitspaket.setzen(con, pid, von, aid, art=p["ausfuehrung"], **({"modell": modell} if modell else {}),
                            **({"effort": effort} if effort else {}), **({"pakettyp": p["pakettyp"]} if p.get("pakettyp") else {}),
                            **({"gleiche_ressource": p["gleiche_ressource"]} if p.get("gleiche_ressource") else {}))   # A2153
        if p.get("thema"):
            themen.verweise_setzen(con, pid, von, aid, [p["thema"]])
        else:                                                       # A2930: ohne Thema im Plan die des Meilensteins, sonst Auffang
            bezug_erben.zuordnen(con, pid, von, aid, bezug_erben.meilenstein_themen(con, bogen[p["meilenstein"]]))
        with db.schreiben(con):
            db.einfuegen(con, "plan_ereignis", projekt_id=pid, zeit_utc=db.jetzt(), von=von, art=fertigquelle.ART, aufgabe_id=aid,
                         text=json.dumps(planer.fertig_aus_plan(p["fertig_quelle"] if p.get("thema") or p["fertig_quelle"] != "thema"
                                                                else "ja", p.get("thema")), ensure_ascii=False))
            if p.get("lead_liest"):                                 # A2054: „Lead liest“ – nie automatisch abnehmen
                db.einfuegen(con, "plan_ereignis", projekt_id=pid, zeit_utc=db.jetzt(), von=von, art="lead_liest", aufgabe_id=aid,
                             text=json.dumps({"an": True}))
        angelegt[p["schluessel"]] = f"A{aid}"
    planer.nie_gleichzeitig_setzen(con, pid, von, entwurf, angelegt)          # A2153: erst jetzt gibt es alle Nummern
    return angelegt


def reihenfolge_fehlt(con, fehlt):
    """A2083: Zeilen „starten noch nicht – Angaben fehlen“ für Meldungen an den Lead."""
    titel = {a: (con.execute("SELECT titel FROM aufgabe WHERE id = ?", (a,)).fetchone() or [""])[0] for a in fehlt}
    return "\n\nStarten noch nicht, Angaben fehlen:\n" + "\n".join(f"- A{a} {titel[a]}: {', '.join(f)}" for a, f in fehlt.items())


def entwurf_eintragen(con, pid, boegen, fassung, ergebnis, modell=None, usd=None, lauf=None, fehler=None):
    """Das Ergebnis eines Laufs als Fassung eintragen: geprüft → die Pakete anlegen (die der vorigen Fassung, nicht begonnen,
    verwerfen) – oder mit den Funden als Fehler. Fragen gehen an den Lead (A2021), der Lead bekommt eine Meldung; der Plan
    wartet dann auf das Ja („Plan freigeben und starten“). Rückgabe: das Ereignis (dict)."""
    from . import planer
    boegen = sorted(boegen)
    zeilen = _zeilen(con, pid, boegen)
    namen = ", ".join(f"M{b['nr']}" for b in zeilen)
    an = next((e for e in _ereignisse(con, pid, ANGESTOSSEN, boegen) if e.get("fassung") == fassung), {})
    nacharbeit = bool(an.get("nacharbeit"))                 # A2029: neue Pakete im laufenden Meilenstein, starten gleich
    entwurf, funde, angelegt, verworfen, fehlt = None, None, {}, [], {}
    if fehler:
        funde = [f"Feinplaner-Lauf: {fehler}"]
    else:
        try:
            entwurf = pruefen(planer.json_aus_text(ergebnis) if isinstance(ergebnis, str) else ergebnis, con, pid, boegen,
                              nacharbeit=nacharbeit)
        except planer.PlanFehler as e:
            funde = e.fehler
    if entwurf and nacharbeit:
        if any(b["status"] != "aktiv" for b in zeilen):
            entwurf, funde = None, [f"{namen} läuft nicht mehr – Nacharbeit nicht angelegt"]
    elif entwurf:
        if any(b["status"] != "geplant" for b in zeilen) or any((_zustaende(con, pid).get((b["id"], "plan")) or {}).get("an") for b in zeilen):
            entwurf, funde = None, [f"{namen} läuft schon oder der Plan ist freigegeben – Entwurf nicht angelegt"]
    durch, anteil = None, []
    if entwurf and entwurf["pakete"]:                     # A2263: Plan-Prüfung – durchgefallen kommt nicht zum Ja und nicht in Für dich;
                                                          # A3075: auch die Nacharbeit, sie startet erst danach
        from . import planpruefung
        befunde = planpruefung.pruefen(con, pid, entwurf)
        if befunde:
            entwurf, funde, durch = None, [b["text"] for b in befunde], planpruefung.regeln(befunde)
        else:
            anteil = planpruefung.anteil_text(con, pid, entwurf)
    if entwurf is not None:
        verworfen = [] if nacharbeit else _verwerfen_alt(con, pid, boegen, fassung)
        angelegt = _anlegen(con, pid, zeilen, entwurf)
        if nacharbeit:                                    # kein neues Start-Ja: der Meilenstein läuft schon
            from . import reihenfolge
            for b in zeilen:                              # A2083: nur diese Pakete, der Plan-Stand bleibt
                fehlt.update(reihenfolge.neue_startklar(con, pid, kern.lead(con, pid) or kern.ENTWICKLER, b["id"],
                                                        [int(v[1:]) for v in angelegt.values()]))
    werte = {"boegen": boegen, "fassung": fassung, "modell": modell, "usd": usd, "lauf": lauf, **({"nacharbeit": True} if nacharbeit else {})}
    werte.update({"entwurf": entwurf, "angelegt": angelegt} if entwurf is not None else
                 {"fehler": funde, **({"durchgefallen": durch} if durch else {})})
    lead = kern.lead(con, pid) or kern.ENTWICKLER
    kosten = f"{usd:.2f} $" if isinstance(usd, (int, float)) else "Kosten unbekannt"
    with db.schreiben(con):
        eid = _ereignis(con, pid, "AMW", ENTWURF, **werte)
        if entwurf is not None and not angelegt:              # A3075: Nachtrag ohne Pakete – nichts zu bauen
            kern._posten(con, pid, "AMW", lead, "info", f"Nacharbeit {namen}: nichts zu bauen"[:140],
                         (entwurf.get("grund") or "Der Planer fand nichts Neues zu bauen.") + f"\n\n({modell or '–'}, {kosten})")
        elif entwurf is None:
            kern._posten(con, pid, "AMW", lead, "meldung", (f"Feinplan {namen} Fassung {fassung}: "
                                                            + ("fällt durch die Plan-Prüfung" if durch else "Planer-Ergebnis passt nicht"))[:140],
                         ("Befunde (nicht in Für dich):\n" if durch else "Funde:\n") + "\n".join(f"- {x}" for x in (funde or ["kein Entwurf"])[:20])
                         + f"\n\n({modell or '–'}, {kosten})\n"
                         f"Neu planen lassen: amw bogen feinplanen {boegen[0]} [--hinweis …]")
        else:
            kern._posten(con, pid, "AMW", lead, "meldung",
                         (f"Nacharbeit {namen}: {len(angelegt)} Pakete angelegt und gestartet" if nacharbeit else
                          f"Feinplan {namen} Fassung {fassung}: {len(angelegt)} Pakete angelegt – wartet auf das Ja")[:140],
                         planer.zusammenfassung({"nichts_zu_bauen": False, "pakete": entwurf["pakete"],
                                                 "meilensteine": [{"schluessel": f"M{b['nr']}", "bestehend": b["nr"]} for b in zeilen]})
                         + ("\n\n" + "\n".join(anteil) if anteil else "")
                         + (reihenfolge_fehlt(con, fehlt) if fehlt else "")
                         + (f"\n\nVerworfen (vorige Fassung, nicht begonnen): {', '.join(f'A{x}' for x in verworfen)}" if verworfen else "")
                         + f"\n\n({modell or '–'}, {kosten})\n"
                         + ("Der Meilenstein läuft schon – es braucht kein neues Ja." if nacharbeit else      # A2086 (9)
                            f"Ja = Start: Planung › Pakete › „Plan freigeben und starten“ (amw bogen freigeben {boegen[0]} --art plan --starten)"
                            f" · überarbeiten: amw bogen feinplanen {boegen[0]} --hinweis …"))
    for q in (entwurf or {}).get("fragen") or []:
        try:
            kern.frage_neu(con, pid, "AMW", "tl", f"Feinplan {namen}: {q['frage']}"[:200], list(q["optionen"].items()),
                           empfehlung=q["empfehlung"], grund=q["grund"], pruefen=False)
        except kern.AmwFehler:
            pass                                          # eine Frage, die nicht durchgeht, hält den Entwurf nicht auf
    return {**werte, "id": eid}


def heute_usd(con, pid, tag=None):
    """Kosten der Feinplaner des Projekts an diesem Tag (zählen zur gemeinsamen Tagesgrenze, planer.heute_usd)."""
    from . import planer
    tag = tag or planer._tag()
    return round(sum(e["usd"] for e in _ereignisse(con, pid, ENTWURF)
                     if isinstance(e.get("usd"), (int, float)) and planer._tag(e["zeit_utc"]) == tag), 2)


# --- Einstieg für amw-planer.py --fein -------------------------------------------------------------------------------------

def main(argv):
    import argparse
    ap = argparse.ArgumentParser(prog="amw-planer --fein")
    ap.add_argument("--projekt-id", type=int, required=True)
    ap.add_argument("--boegen", required=True, help="Meilensteine (Id), mit Komma")
    ap.add_argument("--fassung", type=int, required=True)
    x = ap.parse_args(argv)
    con = db.verbinde()
    try:
        ausfuehren(con, x.projekt_id, [int(b) for b in x.boegen.split(",") if b.strip()], x.fassung)
    finally:
        con.close()
