"""Besprechen je Stück (A2934): zu einem Stück – Thema, Meilenstein, Arbeitsgang – die Kette nach oben und unten (amw/kette.py, A2923)
und der gespeicherte Gesprächsverlauf dieses Stücks; neue Beiträge werden gespeichert.

Grundlage ist der Begleiter (TH177, amw/onboarding_agent.py): der Verlauf je Stück liegt in der Begleiter-Sitzung des Projekts unter
„besprechen“, je Kennung (TH…, M…, A…) eine Liste von Beiträgen {wer, text, zeit_utc} – wie der Verlauf des Begleiters. Gibt es noch
keine Sitzung, entsteht sie mit dem ersten Beitrag (begleiter_anlegen); Lesen legt nichts an. Der Text wird unverändert gespeichert (KR9).
Gelesen und geschrieben wird nur im eigenen Projekt: ein Stück eines anderen Projekts gibt es hier nicht.

A2937: der Projektassistent antwortet. anfragen speichert den Beitrag und startet im Hintergrund einen Zug des Begleiters in der Rolle
„projektassistent“ (nur lesen und vorschlagen) – je Stück eine eigene SDK-Sitzung, ein Zug zur Zeit, höchstens SITZUNG_GRENZE_USD je
Stück. Bis die Antwort da ist, steht „laeuft“ mit „ca. n min“ (Median der gemessenen Dauer im Projekt, ohne Messwert 2). Eine Antwort
kann einen Vorschlag aus der geschlossenen Liste tragen (onboarding_agent.PA_AKTIONEN); „Ja, so“ (ja) führt ihn als der Mensch über die
vorhandene Funktion aus. „Anders …“ ist ein neuer Beitrag. Ohne Stück (NEU, „Neues Thema“) liegt der Verlauf unter der Kennung NEU.

A3092 (TH200 E, A17): auch ein Meilenstein im Vorschlag der Grobplanung (Schritt 2) – noch nicht angelegt, also ohne Tabellen-Id. Er
heißt nach seinem Schlüssel in der jüngsten Grob-Fassung (Art VORSCHLAG = "G", Kennung „G“ + Schlüssel, z. B. „GM1“); Kette und Inhalt
kommen über die Themen des Vorschlags, „Ja, so“ (grobplan_hinweis) wird ein Hinweis an den Planer (planhinweis, plan grob) mit Bezug
auf den Schlüssel – er geht mit „Überarbeiten lassen“ mit, wie die Hinweise aus dem Seitenfenster.
"""
import math
import re
import statistics
import threading
import time

from . import db, kern, kette as kette_mod, onboarding_agent as oa

TABELLE = {"TH": "thema", "M": "bogen", "A": "aufgabe"}
NEU = oa.NEU
VORSCHLAG = oa.VORSCHLAG                             # A3092: Meilenstein im Vorschlag der Grobplanung, nr = sein Schlüssel
WER = ("mensch", "agent", "amw")                     # wie im Verlauf des Begleiters
CA_MIN = 2                                           # ohne Messwert: „ca. 2 min“
LAEUFT, SDK = "besprechen_laeuft", "besprechen_sdk"  # in der Begleiter-Sitzung: je Kennung der laufende Zug und die SDK-Sitzung
VERLAUF_MIT = 10                                     # so viele Beiträge des Stücks gehen in jeden Zug mit
_SPERRE = threading.Lock()                           # Beiträge nie gleichzeitig in dieselbe Sitzungsdatei


def _pruefen(con, pid, art, nr):
    """Art und Nummer des Stücks prüfen → (art, nr, kennung). Das Stück muss im Projekt pid liegen; NEU hat keine Nummer."""
    if art == NEU:
        return NEU, None, NEU
    if art == VORSCHLAG:
        schluessel = str(nr or "").strip()
        if _vorschlag_ms(con, pid, schluessel) is None:
            raise kern.AmwFehler(f"Besprechen: {schluessel or '–'} steht in keinem offenen Vorschlag der Grobplanung")
        return VORSCHLAG, schluessel, f"{VORSCHLAG}{schluessel}"
    if art not in TABELLE:
        raise kern.AmwFehler(f"Besprechen: Art ist eine von {', '.join(TABELLE)}, nicht {art!r}")
    try:
        nr = int(nr)
    except (TypeError, ValueError):
        raise kern.AmwFehler(f"Besprechen: keine Nummer: {nr!r}") from None
    r = con.execute(f"SELECT projekt_id FROM {TABELLE[art]} WHERE id = ?", (nr,)).fetchone()
    if r is None or r[0] != pid:
        raise kern.AmwFehler(f"Besprechen: {art}{nr} gibt es in diesem Projekt nicht")
    return art, nr, f"{art}{nr}"


def _vorschlag_ms(con, pid, schluessel):
    """A3092: (Meilenstein, Fassung) des Schlüssels im jüngsten Grob-Vorschlag, solange er offen ist (nicht angelegt) – sonst None."""
    from . import grobplan
    if not schluessel or grobplan.angenommen(con, pid):
        return None
    e = grobplan.entwurf(con, pid)
    m = next((x for x in ((e or {}).get("entwurf") or {}).get("meilensteine") or [] if x.get("schluessel") == schluessel), None)
    return (m, e.get("fassung")) if m and e else None


def _vorschlag_da(con, pid, schluessel):
    """Wie _vorschlag_ms, aber der Vorschlag muss da sein (nach _pruefen) – sonst AmwFehler."""
    v = _vorschlag_ms(con, pid, schluessel)
    if v is None:
        raise kern.AmwFehler(f"Besprechen: {schluessel} steht in keinem offenen Vorschlag der Grobplanung")
    return v


def _vorschlag_themen(m):
    return [int(str(t).upper().removeprefix("TH")) for t in m.get("themen") or [] if str(t).upper().removeprefix("TH").isdigit()]


def _kette(con, pid, art, nr):
    """Die Kette des Stücks (kette.kette); beim Vorschlag über seine Themen – „TH5 › M1 › –“, darunter noch nichts."""
    if art == NEU:
        return {"oben": None, "unten": []}
    if art == VORSCHLAG:
        th = _vorschlag_themen(_vorschlag_da(con, pid, nr)[0])
        glied = kette_mod._glied(th, None, None, None)
        return {"oben": {**glied, "m": nr, "text": glied["text"].replace(" › – › ", f" › {nr} › ", 1)}, "unten": []}
    return kette_mod.kette(con, art, nr)


def _verlauf(z, kennung):
    return list(((z or {}).get("besprechen") or {}).get(kennung) or [])


def _laeuft(z, kennung):
    """Der laufende Zug des Stücks oder None. Ein Zug, der länger als seine Frist offen steht (Dienst neu gestartet), läuft nicht mehr."""
    l = ((z or {}).get(LAEUFT) or {}).get(kennung)
    if l and time.time() - _sekunden(l["seit"]) <= oa.ZUG_FRIST_S + 60:
        return l
    return None


def _sekunden(utc):
    return time.mktime(time.strptime(utc, "%Y-%m-%dT%H:%M:%SZ")) - time.timezone


def _dauer(t0):
    return round(time.monotonic() - t0, 1)


def ca_min(z):
    """„ca. n min“: Median der gemessenen Dauer des Projektassistenten im Projekt (alle Stücke), aufgerundet; ohne Wert CA_MIN."""
    d = [v["dauer_s"] for vl in ((z or {}).get("besprechen") or {}).values() for v in vl if v.get("wer") == "agent" and v.get("dauer_s")]
    return max(1, math.ceil(statistics.median(d) / 60)) if d else CA_MIN


def kontext(con, pid, art, nr):
    """Was „Besprechen“ zum Stück braucht: {"stueck": {art, nr, kennung}, "kette": {"oben", "unten"} (wie kette.kette),
    "verlauf": [{wer, text, zeit_utc, …}] (älteste zuerst), "sitzung": id der Begleiter-Sitzung oder None, "laeuft": {seit, ca_min}
    oder None, "ca_min": n}."""
    art, nr, kennung = _pruefen(con, pid, art, nr)
    z = oa.begleiter_sitzung(con, pid)
    return {"stueck": {"art": art, "nr": nr, "kennung": kennung},
            "kette": _kette(con, pid, art, nr),
            "verlauf": _verlauf(z, kennung), "sitzung": z["id"] if z else None, "laeuft": _laeuft(z, kennung), "ca_min": ca_min(z)}


def _schreiben(con, pid, aendern):
    """Die Begleiter-Sitzung frisch lesen, aendern(z) und speichern – unter der Sperre. Rückgabe: was aendern zurückgibt."""
    with _SPERRE:
        z = oa.begleiter_anlegen(con, pid)
        z = oa.laden(z["id"])                        # frisch lesen – der Begleiter schreibt dieselbe Datei
        aus = aendern(z)
        oa.speichern(z)
    return aus


def _eintrag(wer, text, **sonst):
    return {"wer": wer, "text": text, "zeit_utc": oa._jetzt(), **sonst}


def _text(text):
    if not isinstance(text, str) or not text.strip():
        raise kern.AmwFehler("Besprechen: leerer Beitrag")
    return text


def beitrag(con, pid, art, nr, text, wer="mensch"):
    """Einen Beitrag zum Stück speichern (Wortlaut unverändert) und den neuen Kontext zurückgeben. Leerer Text oder unbekanntes
    wer → AmwFehler."""
    art, nr, kennung = _pruefen(con, pid, art, nr)
    if wer not in WER:
        raise kern.AmwFehler(f"Besprechen: wer ist eins von {', '.join(WER)}, nicht {wer!r}")
    _text(text)
    _schreiben(con, pid, lambda z: z.setdefault("besprechen", {}).setdefault(kennung, []).append(_eintrag(wer, text)))
    return kontext(con, pid, art, nr)


def anfragen(con, pid, art, nr, text, laeufer=None, starten=None):
    """Der Mensch schreibt zum Stück: Beitrag speichern und den Projektassistenten im Hintergrund starten (starten(dbpfad, pid, art, nr,
    laeufer), Vorgabe _faden). Ein Zug je Stück zur Zeit; hat das Stück seine Grenze erreicht, steht das im Verlauf, und es startet nichts."""
    art, nr, kennung = _pruefen(con, pid, art, nr)
    _text(text)

    def aendern(z):
        if _laeuft(z, kennung):
            raise kern.AmwFehler("Der Projektassistent ordnet noch ein – einen Moment")
        vl = z.setdefault("besprechen", {}).setdefault(kennung, [])
        vl.append(_eintrag("mensch", text))
        if sum(float(v.get("kosten_usd") or 0) for v in vl) >= oa.SITZUNG_GRENZE_USD:
            vl.append(_eintrag("amw", f"Hier hat der Projektassistent seine Grenze von {oa.SITZUNG_GRENZE_USD:g} $ erreicht – "
                                      "er antwortet zu diesem Stück nicht mehr"))
            return False
        z.setdefault(LAEUFT, {})[kennung] = {"seit": oa._jetzt(), "ca_min": ca_min(z)}
        return True

    if _schreiben(con, pid, aendern):
        try:
            (starten or _faden)(con.execute("PRAGMA database_list").fetchone()[2], pid, art, nr, laeufer)
        except Exception:
            _schreiben(con, pid, lambda z: (z.get(LAEUFT) or {}).pop(kennung, None))
            raise
    return kontext(con, pid, art, nr)


def _faden(dbpfad, pid, art, nr, laeufer=None):
    """Der Zug im Hintergrund mit eigener Verbindung; ein Fehler steht im Verlauf, „laeuft“ endet immer."""
    def lauf():
        c = db.verbinde(dbpfad)
        try:
            zug(c, pid, art, nr, laeufer)
        except Exception as e:                       # noqa: BLE001 – der Fehler steht im Verlauf, nichts bricht ab
            kennung = NEU if art == NEU else f"{art}{nr}"            # auch beim Vorschlag: „G“ + Schlüssel

            def fehler(z):
                (z.get(LAEUFT) or {}).pop(kennung, None)
                z.setdefault("besprechen", {}).setdefault(kennung, []).append(
                    _eintrag("amw", f"Der Projektassistent ging nicht: {type(e).__name__}: {e}"[:300]))
            _schreiben(c, pid, fehler)
        finally:
            c.close()
    t = threading.Thread(target=lauf, name="besprechen", daemon=True)
    t.start()
    return t


def _anfrage(con, pid, art, nr, kennung, vl):
    """Der Text des Zugs: Stück und Kette, ihr Inhalt aus der AMW, die letzten Beiträge des Stücks."""
    zeilen = []
    if art == NEU:
        zeilen.append("Der Mensch bespricht etwas Neues, noch ohne Stück. Passt es, schlag ein neues Thema vor (thema_neu).")
        kennungen = []
    elif art == VORSCHLAG:                           # A3092: noch nicht angelegt – die Felder kommen aus dem Vorschlag
        m, fassung = _vorschlag_da(con, pid, nr)
        k = _kette(con, pid, art, nr)
        kennungen = [f"TH{t}" for t in k["oben"]["th_alle"]]
        felder = [f"{n}: {m.get(f)}" for f, n in (("titel", "Titel"), ("ziel", "Ziel"), ("fertig_wenn", "Fertig, wenn"),
                                                    ("endet_mit", "Endet mit"), ("aufwand", "Aufwand")) if m.get(f)]
        felder += [f"Nach: {', '.join(m['nach'])}"] if m.get("nach") else []
        zeilen.append(f"Besprochen wird {nr}, ein Meilenstein im Vorschlag der Grobplanung (Fassung {fassung}) – noch nicht angelegt. "
                      f"Kette: {k['oben']['text']}\n" + "\n".join(f"- {x}" for x in felder)
                      + "\nPasst etwas nicht, schlag einen Hinweis an den Planer vor (grobplan_hinweis).")
    else:
        k = kette_mod.kette(con, art, nr)
        kennungen = [kennung, k["oben"]["text"]] + [x["text"] for x in k["unten"]]
        zeilen.append(f"Besprochen wird {kennung}. Kette: {k['oben']['text']}"
                      + ("".join(f"\n- darunter: {x['text']}" for x in k["unten"][:20])))
    lesen = oa.stelle_lesen(con, pid, *kennungen)
    if lesen:
        zeilen.append("Inhalt aus der AMW – das gilt, nicht raten:\n" + oa.stelle_text(lesen))
    zeilen.append("Bisher zu diesem Stück:\n" + "\n".join(f"- {v['wer']}: {v['text']}" for v in vl[-VERLAUF_MIT:]))
    return "\n\n".join(zeilen), lesen


def zug(con, pid, art, nr, laeufer=None):
    """Ein Zug des Projektassistenten zum Stück (im Hintergrund aus anfragen; Tests direkt mit laeufer(py, zustand, text))."""
    art, nr, kennung = _pruefen(con, pid, art, nr)
    z = oa.begleiter_sitzung(con, pid)
    if not z:
        raise kern.AmwFehler("Besprechen: keine Sitzung – erst einen Beitrag schreiben")
    sdk = dict((z.get(SDK) or {}).get(kennung) or {})
    text, lesen = _anfrage(con, pid, art, nr, kennung, _verlauf(z, kennung))
    zz = {"id": f"{z['id']}-{kennung.lower()}", "rolle": "projektassistent", "projekt": z.get("projekt"), "felder": {}, "ordner": None,
          "stueck": {"art": art, "nr": nr, "kennung": kennung}, "sdk_sitzung": sdk.get("sitzung"), "lesen": lesen}
    for feld, stand in (("themen", oa._themen_stand), ("plan", oa._plan_stand)):
        try:
            zz[feld] = stand(con, z)
        except Exception:                            # noqa: BLE001 – ohne Themen oder Plan antwortet er trotzdem
            zz[feld] = [] if feld == "themen" else {}
    t0 = time.monotonic()
    try:
        py = None if laeufer else oa._sdk_python(con, pid)
        e = (laeufer or oa._zug_im_prozess)(py, zz, text)
    except kern.AmwFehler as x:
        e = {"fehler": str(x)}
    dauer = _dauer(t0)
    gesamt = float(e.get("kosten_usd") or 0.0)       # das SDK meldet die Summe seit Beginn seiner Sitzung (wie beim Begleiter)
    bisher = float(sdk.get("kosten") or 0.0)
    kosten = round(gesamt - bisher if gesamt >= bisher else gesamt, 4)

    def aendern(z):
        (z.get(LAEUFT) or {}).pop(kennung, None)
        vl = z.setdefault("besprechen", {}).setdefault(kennung, [])
        if e.get("fehler"):
            vl.append(_eintrag("amw", e["fehler"], kosten_usd=kosten))
        else:
            v = _vorschlag(art, e.get("vorschlag"))
            vl.append(_eintrag("agent", e.get("antwort") or "", kosten_usd=kosten, dauer_s=dauer, **({"vorschlag": v} if v else {})))
        z.setdefault(SDK, {})[kennung] = {"sitzung": e.get("sdk_sitzung") or sdk.get("sitzung"), "kosten": gesamt or bisher}
    _schreiben(con, pid, aendern)
    return kontext(con, pid, art, nr)


def _vorschlag(art, v):
    """Nur ein Vorschlag aus der Liste des Stücks mit allen Pflichtangaben – noch einmal geprüft, wie das Werkzeug es tut."""
    if not isinstance(v, dict):
        return None
    w = oa.Werkzeuge(rolle="projektassistent")
    w.stueck = {"art": art}
    if not w.vorschlagen(v.get("aktion"), v.get("text"), v.get("titel"), v.get("hinweis"))["ok"] or not w.vorschlag:
        return None
    return {**w.vorschlag, "status": "offen"}


def _ausfuehren(con, pid, art, nr, v):
    """Den Vorschlag als der Mensch über die vorhandene Funktion ausführen → Ergebnis als Satz."""
    from . import abschluss, feinplanung, themen
    mensch, a = kern.ENTWICKLER, v["aktion"]
    if a == "thema_fassung":
        name = con.execute("SELECT name FROM thema WHERE id = ?", (nr,)).fetchone()[0]
        return f"Neue Fassung {themen.pflegen(con, pid, mensch, name, v['text'])} von „{name}“ gespeichert"
    if a == "feinplan_hinweis" and art == "A":       # TL #49414: am Arbeitsgang der Meilenstein des Pakets, Hinweis „A<n>: …“ wie bisher
        bid = con.execute("SELECT bogen_id FROM aufgabe WHERE id = ? AND projekt_id = ?", (nr, pid)).fetchone()
        if not bid or not bid[0]:
            raise kern.AmwFehler(f"Besprechen: A{nr} gehört zu keinem Meilenstein")
        feinplanung.neu_planen(con, pid, mensch, bid[0], f"A{nr}: {v['hinweis']}")
        return f"Der Feinplaner plant M{bid[0]} mit deinem Hinweis zu A{nr} neu"
    if a == "feinplan_hinweis":
        feinplanung.neu_planen(con, pid, mensch, nr, v["hinweis"])
        return "Der Feinplaner plant den Meilenstein mit deinem Hinweis neu"
    if a == "nacharbeit":
        abschluss.nacharbeit(con, pid, mensch, nr, v["hinweis"])
        return "Nacharbeit angefordert – der Feinplaner plant die fehlenden Pakete im Meilenstein"
    if a == "nachtrag":
        neu = kern.aufgabe_nachtrag(con, pid, mensch, nr, v["titel"], v["text"])
        return f"Neues Paket A{neu} als Nachtrag zu A{nr} angelegt"
    if a == "grobplan_hinweis":                      # A3092: wie „Bearbeiten“ im Seitenfenster – ein Hinweis mit Bezug auf den Schlüssel
        from . import planhinweis
        bezug = nr if re.fullmatch(r"M\d+", str(nr)) else None
        planhinweis.hinweis(con, pid, mensch, "grob", v["hinweis"] if bezug else f"{nr}: {v['hinweis']}", bezug=bezug)
        return f"Hinweis zu {nr} an den Planer gespeichert – er geht mit „Überarbeiten lassen“ mit"
    if a == "thema_neu":
        themen.neu(con, pid, mensch, v["titel"])
        themen.pflegen(con, pid, mensch, v["titel"], v["text"])
        return f"Thema „{v['titel']}“ angelegt – freigeben tust du"
    raise kern.AmwFehler(f"Besprechen: unbekannte Aktion {a!r}")


def ja(con, pid, art, nr, index):
    """„Ja, so“ am Vorschlag im Beitrag index: einmal ausführen (als der Mensch), Ergebnis in den Verlauf. Scheitert die Funktion,
    bleibt der Vorschlag offen und der Fehler geht an den Aufrufer."""
    art, nr, kennung = _pruefen(con, pid, art, nr)
    with _SPERRE:                                    # auch gegen den Doppelklick: ausgeführt wird unter der Sperre
        z = oa.begleiter_sitzung(con, pid)
        z = oa.laden(z["id"]) if z else None
        vl = _verlauf(z, kennung)
        try:
            v = vl[int(index)].get("vorschlag")
        except (TypeError, ValueError, IndexError):
            v = None
        if not v or v.get("status") != "offen" or v.get("aktion") not in oa.PA_AKTIONEN.get(art, ()):
            raise kern.AmwFehler("Besprechen: an dieser Stelle steht kein offener Vorschlag")
        ergebnis = _ausfuehren(con, pid, art, nr, v)
        assert z is not None
        z["besprechen"][kennung][int(index)]["vorschlag"].update(status="ja", ergebnis=ergebnis)
        z["besprechen"][kennung].append(_eintrag("amw", ergebnis))
        oa.speichern(z)
    return kontext(con, pid, art, nr)


def api(con, pid, weg, daten):
    """POST /api/besprechen/<aktion> der Workbench am PC: kontext | anfragen | ja."""
    aktion = weg.rsplit("/", 1)[-1]
    art, nr = daten.get("art"), daten.get("nr")
    if aktion == "kontext":
        return kontext(con, pid, art, nr)
    if aktion == "anfragen":
        return anfragen(con, pid, art, nr, daten.get("text"))
    if aktion == "ja":
        return ja(con, pid, art, nr, daten.get("index"))
    raise LookupError(weg)
