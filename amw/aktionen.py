"""Was der Entwickler über eine Seite tun darf – ein Schreibweg für die lokale Workbench und den Briefkasten aus dem
Netz (→ doc/architektur.md, doc/online.md). Absender ist immer der Entwickler; erlaubt sind nur diese Aktionen:
Frage beantworten oder parken, Nachricht an Agenten, Nachrichten an dich als gelesen markieren, Halt, Weiter, Einstellungen.
Einstellungen „pc“ (Datenbank-Pfad, Port, Takte) und „turso“ (Zugang) nur am PC (kanal „seite“), nie aus dem Netz:
wer sich online anmeldet, soll die AMW nicht auf eine andere Datenbank umbiegen oder den Zugang aussperren können.
"""
import os
import subprocess
import sys
import threading

from . import db, kern

NACHRICHT_ARTEN = ("auftrag", "frage", "info", "korrektur", "freigabe")


class Ungueltig(ValueError):
    """Eingabe unvollständig oder nicht erlaubt (HTTP 400)."""


# A2078: Klicks, die einen Lauf starten, den der Mensch als Fenster sehen will – nicht die Freigabe eines Themas (Folge)
LAUF_KLICKS = ("/api/projektweg/konzept-abschliessen", "/api/projektweg/ueberarbeiten", "/api/projektweg/pruefung-starten",
               "/api/meilenstein/fein-neu", "/api/meilenstein/nacharbeit", "/api/meilenstein/neu-planen")


def ausfuehren(con, pid, weg, daten, kanal="seite", speicher=None):
    """Führt die Aktion aus. Jede Eingabe des Entwicklers in der Workbench am PC heißt: er sitzt davor – ein freier
    Schirm geht zu. Online (Handy) nicht: er ist unterwegs, der Bildschirm bleibt frei."""
    from . import benutzer                           # von der Online-Seite: Rolle und Zuweisung prüft auch der PC
    name = daten.pop("_benutzer", None) if isinstance(daten, dict) else None
    if kanal != "netz":
        name = None                                  # am PC sitzt der Mensch selbst (System-Admin)
    else:                                            # von der Online-Seite: immer prüfen, auch ohne Namen (dann nur Altbetrieb)
        ok, grund = benutzer.darf(con, name, pid, benutzer.klasse(weg, daten))
        if not ok:
            raise Ungueltig(f"Nicht erlaubt: {grund}")
    from . import planer_fortschritt
    klick = planer_fortschritt.KLICK.set({"ausloeser": kern.ENTWICKLER, "anlass": "klick"} if kanal == "seite" and weg in LAUF_KLICKS else None)
    marke = benutzer.AKTUELL.set(name if name and name != benutzer.ZUGANG else None)
    try:
        if weg == "/api/schirm":
            return schirm_setzen(con, pid, daten, kanal, name)
        aus = _ausfuehren(con, pid, weg, daten, kanal, speicher)
    finally:
        benutzer.AKTUELL.reset(marke)
        planer_fortschritt.KLICK.reset(klick)
    # A2534 (Marcel 16:05): Klicks in der Workbench schließen den freien Bildschirm nie – nur Maus/Tastatur am PC, Fernsitzung, Uhrzeit
    return aus


def schirm_setzen(con, pid, d, kanal, wer=None):
    """Zu geht überall. Frei am PC – und online nur für einen System-Admin (der Zugang der Seite oder ein Benutzer mit dieser
    Rolle); die Uhrzeit, bis wann, ist freiwillig; der Name steht im Grund."""
    from . import benutzer, schirm
    frei = bool(d.get("frei"))
    grund = (d.get("grund") or "").strip() or None
    if frei and kanal != "seite":
        b = benutzer.finden(con, wer) if wer and wer != benutzer.ZUGANG else None
        if not (wer == benutzer.ZUGANG or (b and b["rolle"] == "system_admin" and not b["gesperrt"])):
            raise Ungueltig("Bildschirm freigeben darf online nur ein System-Admin – belegen geht für alle")
        name = b["anzeige"] or b["name"] if b else kern.entwickler_name(con)
        grund = f"{grund or 'online freigegeben'} – online von {name}"
    try:
        z = schirm.setzen(con, pid, kern.ENTWICKLER, frei, grund, d.get("bis") or None,
                          "workbench" if kanal == "seite" else "netz")
    except kern.AmwFehler as e:
        raise Ungueltig(str(e)) from None
    return {"schirm": z, "text": schirm.text(z)}


def benutzer_verwalten(con, was, d, speicher=None, kanal="seite", pid=None):
    """neu (name, rolle?, projekte?, anzeige?, email?) · aendern (name, rolle?, projekte?, gesperrt?, email?) · freischalten (name, stunden?).
    Online (kanal netz) handelt der angemeldete Benutzer: benutzer.darf_verwalten prüft hier noch einmal, was die Seite
    schon geprüft hat. Projekte kommen von der Seite als Kennung (uid), am PC als Nummer."""
    from . import abgleich, benutzer
    name = (d.get("name") or "").strip()
    projekte = d.get("projekte")
    if projekte is not None:
        if not isinstance(projekte, list) or not all(isinstance(p, (int, str)) for p in projekte):
            raise Ungueltig("projekte: Liste von Projekten")
        ids = []
        for p in projekte:
            r = con.execute("SELECT id FROM projekt WHERE id = ? OR uid = ?", (p if isinstance(p, int) else -1, str(p))).fetchone()
            if not r:
                raise Ungueltig(f"Projekt {p} gibt es nicht")
            ids.append(r[0])
        projekte = ids
    rolle = d.get("rolle") or None
    if kanal == "netz":
        wer = benutzer.AKTUELL.get() or benutzer.ZUGANG          # ohne Namen kommt online nur der Zugang der Seite bis hier
        if was == "code_online":
            return _code_online_nachpruefen(con, pid, wer, name, d.get("bis"), speicher)
        if was == "freischalten":
            raise Ungueltig("Den Freischalt-Code erzeugst du am PC")
        g = d.get("gesperrt")
        ok, grund = benutzer.darf_verwalten(con, wer, name, rolle, projekte, None if g is None else bool(g), neu=was == "neu")
        if not ok:
            raise Ungueltig(f"Nicht erlaubt: {grund}")
    try:
        if was == "neu":
            benutzer.neu(con, kern.ENTWICKLER, name, rolle, d.get("anzeige"), d.get("email"), projekte or ())
            return {"benutzer": benutzer.finden(con, name)}
        if was == "aendern":
            g = d.get("gesperrt")
            return {"benutzer": benutzer.aendern(con, kern.ENTWICKLER, name, rolle, None if g is None else bool(g), projekte, d.get("email"))}
        if was == "freischalten":
            sp = speicher if speicher is not None else abgleich.speicher_aus_zugang()
            code, bis = benutzer.freischalten(con, kern.ENTWICKLER, name, sp, d.get("stunden") or benutzer.CODE_STUNDEN)
            return {"code": code, "bis": bis}
    except kern.AmwFehler as e:
        raise Ungueltig(str(e)) from None
    raise Ungueltig("unbekannt")


def _code_online_nachpruefen(con, pid, wer, name, bis, speicher=None):
    """Die Online-Seite hat einen Freischalt-Code erzeugt (A1615 a, F1) – hier prüft der PC das Recht nach. Ist es nicht
    gedeckt, macht er genau diesen Code sofort ungültig; der Mensch erfährt es in beiden Fällen."""
    from . import abgleich, benutzer
    b = benutzer.finden(con, name)
    ok, grund = benutzer.darf_verwalten(con, wer, name, freischalten=True) if b else (False, f"Benutzer {name} gibt es nicht")
    if ok and b["gesperrt"]:
        ok, grund = False, f"{name} ist gesperrt"
    anzeige = kern.entwickler_name(con) if wer == benutzer.ZUGANG else wer
    if not ok:
        sp = speicher if speicher is not None else abgleich.speicher_aus_zugang()
        if sp is not None:
            sp.ausfuehren([("UPDATE benutzer SET code_hash = NULL, code_bis = NULL WHERE name = ? AND code_bis = ?", [name, bis])])
        kern._posten(con, pid, "AMW", kern.ENTWICKLER, "info", f"Freischalt-Code für {name} ungültig gemacht – {anzeige} durfte ihn nicht erzeugen",
                     f"Grund: {grund}. Der Code war online erzeugt und ist jetzt ungültig.")
        raise Ungueltig(f"Nicht erlaubt: {grund} – der Code ist ungültig")
    kern._posten(con, pid, "AMW", kern.ENTWICKLER, "info", f"{anzeige} hat online einen Freischalt-Code für {name} erzeugt (gültig bis {bis or '?'})")
    return {"geprueft": True}


def _ausfuehren(con, pid, weg, daten, kanal="seite", speicher=None):
    teile = weg.strip("/").split("/")
    if teile[:2] == ["api", "frage"] and len(teile) == 4 and teile[3] == "antwort":
        art = daten.get("art")
        wert = (daten.get("wert") or "").strip()
        if art not in ("option", "text", "rueckfrage") or not wert:
            raise Ungueltig("art/wert fehlt")
        try:
            fid = int(teile[2])
        except ValueError:
            raise Ungueltig("Fragenummer")
        return {"status": kern.frage_antworten(con, pid, fid, art, wert, kanal, anmerkung=str(daten.get("anmerkung") or "") or None)}
    if teile[:2] == ["api", "frage"] and len(teile) == 4 and teile[3] in ("parken", "aufnehmen"):
        try:
            fid = int(teile[2])
        except ValueError:
            raise Ungueltig("Fragenummer")
        try:
            return {"status": kern.frage_parken(con, pid, kern.ENTWICKLER, fid, teile[3] == "parken",
                                                (daten.get("grund") or "").strip()[:2000] or None)}
        except kern.AmwFehler as e:                  # schon geparkt/beantwortet (z. B. doppelt aus dem Netz): kein Fehler-Stau
            raise Ungueltig(str(e)) from None
    if weg == "/api/nachricht":
        art = daten.get("art") or "auftrag"
        if art not in NACHRICHT_ARTEN:
            raise Ungueltig("Art nicht erlaubt")
        kurz = (daten.get("kurz") or "").strip()
        if not kurz or not (daten.get("an") or "").strip():
            raise Ungueltig("an/kurz fehlt")
        auf = int(daten["antwort_auf"]) if str(daten.get("antwort_auf") or "").isdigit() else None
        try:                                         # Bezug: mitgegeben (von dort, wo geschrieben wurde) oder geerbt
            nid, namen = kern.posten(con, pid, kern.ENTWICKLER, daten["an"], art, kurz[:300],
                                     (daten.get("text") or "").strip()[:20000] or None, antwort_auf=auf,
                                     bezug=(str(daten.get("bezug") or "").strip() or None))
        except kern.AmwFehler as e:
            raise Ungueltig(str(e)) from None
        return {"nachricht": nid, "an": namen}
    if weg == "/api/gelesen":
        ids = daten.get("ids")
        if not isinstance(ids, list) or not ids or not all(isinstance(i, int) for i in ids):
            raise Ungueltig("ids fehlen")
        return {"erledigt": kern.erledigt(con, pid, kern.ENTWICKLER, ids[:100])}
    if weg.startswith("/api/einstellungen/"):
        return einstellen(con, pid, weg.rsplit("/", 1)[1], daten, kanal, speicher)
    if weg == "/api/agent/startvorschlag_nein":       # A1867: „Nicht jetzt“ zu einem Startvorschlag – nur am PC
        if kanal != "seite":
            raise Ungueltig("Startvorschläge beantwortest du am PC")
        from . import steuerung
        try:
            return steuerung.startvorschlag_ablehnen(con, pid, daten.get("kennung") or "")
        except (kern.AmwFehler, LookupError) as e:
            raise Ungueltig(str(e)) from None
    if weg in ("/api/agent/start", "/api/agent/stop"):     # nur am PC: startet/beendet Programme auf diesem PC
        if kanal != "seite":
            raise Ungueltig("Agenten starten und beenden geht nur am PC")
        from . import steuerung
        try:
            if weg.endswith("start"):
                text = steuerung.starten(con, pid, daten.get("kennung") or "", neu=bool(daten.get("neu")))
                if daten.get("vorschlag"):               # A1867: Start auf einen Vorschlag der AMW – im Planungs-Protokoll
                    with db.schreiben(con):
                        db.einfuegen(con, "plan_ereignis", projekt_id=pid, zeit_utc=db.jetzt(), von=kern.ENTWICKLER,
                                     art="startvorschlag_ja", text=f"{daten.get('kennung')}: {str(daten.get('vorschlag'))[:200]}")
                return {"text": text}
            return {"text": steuerung.beenden(con, pid, daten.get("kennung") or "")}
        except (kern.AmwFehler, LookupError, OSError) as e:
            raise Ungueltig(str(e)) from None
    if weg in ("/api/agent/ende", "/api/agent/start-fehlende", "/api/dienst/neustart"):   # Steuerung – nur am PC
        if kanal != "seite":
            raise Ungueltig("Sitzungen und den Dienst steuerst du nur am PC")
        from . import steuerung
        try:
            if weg == "/api/agent/ende":             # sichern & beenden lassen: einer (kennung) oder alle laufenden
                k = (daten.get("kennung") or "").strip()
                return steuerung.ende_anfordern(con, pid, [k] if k else None)
            if weg == "/api/agent/start-fehlende":
                namen = steuerung.fehlende(con, pid)
                if namen:                            # nacheinander mit Abstand, ohne die Seite warten zu lassen
                    threading.Thread(target=steuerung.fehlende_starten, args=(db.verbinde, pid, namen), daemon=True).start()
                return {"agenten": namen, "abstand_s": steuerung.STARTSKRIPT_ABSTAND_S}
            from . import einrichtung                # Wächter neu: als eigener Prozess, sonst beendete er sich mitten in der Antwort
            fremd = einrichtung.fremde_aufgabe()
            if fremd:
                raise Ungueltig(fremd)
            subprocess.Popen([sys.executable, "-X", "utf8", os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "amw-cli.py"),
                              "dienst", "neustart"], close_fds=True,
                             creationflags=getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NO_WINDOW", 0))
            return {"text": "Dienst startet neu"}
        except (kern.AmwFehler, LookupError, OSError) as e:
            raise Ungueltig(str(e)) from None
    if weg.startswith("/api/dokument/"):             # Dokumente: kommentieren, zuordnen, archivieren; löschen nur am PC
        return dokument(con, pid, weg.rsplit("/", 1)[1], daten, kanal, speicher)
    if weg == "/api/hochladen":                      # am PC: Teile in den Datenordner (online legt die Seite sie in den Speicher)
        if kanal != "seite":
            raise Ungueltig("Hochladen läuft online über die Seite")
        return hochladen(daten)
    if weg == "/api/aufgabe/abnehmen":                # A1939 (K3): Ja oder Zurück – der Mensch am PC, den Status setzt die AMW
        if kanal != "seite":
            raise Ungueltig("Abnehmen geht am PC (Workbench), im Fenster des Pakets")
        from . import urteil
        try:
            r = urteil.entscheiden(con, pid, kern.ENTWICKLER, int(daten.get("aufgabe") or 0), bool(daten.get("ja", True)), daten.get("grund"))
        except (kern.AmwFehler, ValueError, TypeError) as e:
            raise Ungueltig(str(e)) from None
        return {"text": "fertig" if r == "fertig" else "zurueck"}
    if weg.startswith("/api/aufgabe/"):              # Aufgabe: erledigt / später (eigene), Antwort an den Zuständigen
        return aufgabe(con, pid, weg.rsplit("/", 1)[1], daten)
    if weg.startswith("/api/plan/"):                 # Planung – auch von unterwegs (Freigaben!)
        return planen(con, pid, weg.rsplit("/", 1)[1], daten)
    if weg == "/api/regelwerk/uebernehmen":           # Grundregel ins bestehende Projekt (G-3) – Lead oder Mensch
        from . import regelwerk
        try:
            return regelwerk.nachziehen(con, pid, kern.ENTWICKLER, daten.get("nr"))
        except kern.AmwFehler as e:
            raise Ungueltig(str(e)) from None
    if weg == "/api/nachricht/zurueckziehen":         # eigene Nachricht, solange niemand sie gelesen hat
        from . import benutzer
        try:
            return kern.zurueckziehen(con, pid, kern.ENTWICKLER, int(daten.get("id") or 0), benutzer.AKTUELL.get() if kanal == "netz" else None)
        except (kern.AmwFehler, ValueError) as e:
            raise Ungueltig(str(e)) from None
    if weg == "/api/benutzer/eingerichtet":          # von der Seite selbst: erstes Anmelden fertig → Meldung an den Menschen
        from . import benutzer
        if kanal != "netz" or not benutzer.AKTUELL.get():
            raise Ungueltig("Diese Meldung kommt nur von der Online-Seite")
        return benutzer.eingerichtet_melden(con, pid, benutzer.AKTUELL.get(), daten.get("weg"))
    if weg.startswith("/api/benutzer/"):             # Benutzer verwalten: am PC alles, online nach benutzer.darf_verwalten (A1615 a)
        if kanal not in ("seite", "netz"):
            raise Ungueltig("Benutzer verwaltest du am PC oder auf der Online-Seite")
        return benutzer_verwalten(con, weg.rsplit("/", 1)[1], daten, speicher, kanal, pid)
    if weg in ("/api/agent/entfernen", "/api/agent/wiederaufnehmen", "/api/agent/loeschen"):   # nur der Mensch (online: System-Admin)
        k = (daten.get("kennung") or "").strip()
        tun = {"entfernen": kern.agent_entfernen, "wiederaufnehmen": kern.agent_wiederaufnehmen, "loeschen": kern.agent_loeschen}
        try:
            return tun[weg.rsplit("/", 1)[1]](con, pid, kern.ENTWICKLER, k)
        except kern.AmwFehler as e:
            raise Ungueltig(str(e)) from None
    if weg == "/api/projekt/neu":                    # nur am PC: richtet Ordner und Startskript auf diesem PC ein
        if kanal != "seite":
            raise Ungueltig("Ein neues Projekt legst du am PC an")
        return projekt_neu(con, daten)
    if weg in ("/api/projekt/loeschen", "/api/projekt/loeschen-vorschau"):   # A2336 (TH177 F6, G12): nur der Mensch am PC
        if kanal != "seite":
            raise Ungueltig("Ein Projekt löschst du am PC (Workbench › Einstellungen › Projekt)")
        from . import projekt_loeschen
        try:
            if weg.endswith("-vorschau"):
                return projekt_loeschen.vorschau(con, pid)
            r = projekt_loeschen.loeschen(con, pid, kern.ENTWICKLER, daten.get("bestaetigung"),   # A2363: „1 = nur hier“ / „2 = überall“
                                          ueberall=None if daten.get("ueberall") is None else bool(daten.get("ueberall")))
        except (kern.AmwFehler, OSError) as e:
            raise Ungueltig(str(e)) from None
        return r | {"text": projekt_loeschen.meldung(r)}
    if weg == "/api/konzept/kopf":                   # A2315: Vorschlag Name/Satz aus einer Markdown-Datei – liest nur den Anfang
        if kanal != "seite":
            raise Ungueltig("Ein Konzept wählst du am PC")
        return konzept_kopf(daten.get("pfad"))
    if weg == "/api/ordner/waehlen":                 # A2335: Windows-Dialog „Ordner auswählen“ auf dem PC – nur der Mensch davor
        if kanal != "seite":
            raise Ungueltig("Einen Ordner wählst du am PC")
        from . import ordnerdialog
        try:
            return ordnerdialog.waehlen(daten.get("titel"), daten.get("start"))
        except kern.AmwFehler as e:
            raise Ungueltig(str(e)) from None
    if weg == "/api/konzept/uebernehmen":            # A2315: Konzept-Markdown im Projektordner → Vorschau oder Themen (konzept_uebernahme)
        if kanal != "seite":
            raise Ungueltig("Ein Konzept übernimmst du am PC")
        from . import konzept_uebernahme
        pfad = (daten.get("pfad") or "").strip().strip('"')
        if not pfad:
            raise Ungueltig("Pfad der Markdown-Datei fehlt")
        ordner = kern.projekt_ordner(con, pid)
        if ordner and not os.path.isabs(pfad):       # relativ: zum Projektordner (nicht zum Ordner des Dienstes)
            pfad = os.path.join(ordner, pfad)
        try:
            ebene = int(daten["ebene"]) if str(daten.get("ebene") or "").strip() else None
            r = konzept_uebernahme.uebernehmen(con, pid, kern.ENTWICKLER, pfad, ebene, bool(daten.get("anlegen")))
        except (kern.AmwFehler, ValueError, TypeError, OSError) as e:
            raise Ungueltig(str(e)) from None
        return {"ebene": r["ebene"], "angelegt": r["angelegt"], "rest": len(r["rest"]), "datei": r["datei"],
                "themen": [{k: x.get(k) for k in ("id", "name", "zeichen")} | {"aehnlich": [a["name"] for a in x["aehnlich"]]}
                           for x in r["themen"]]}
    if weg == "/api/mcp/stand":                      # A2315: „So geht es weiter“ – Konfig-Block, Anweisung, letzter Aufruf; liest nur
        if kanal != "seite":
            raise Ungueltig("Den Connector richtest du am PC ein")
        return konnektor_stand(con, pid)
    if weg in ("/api/bestand/vorschau", "/api/bestand/starten", "/api/bestand/bestaetigen"):   # A2110: Bestand sichten lassen
        if kanal != "seite":
            raise Ungueltig("Einen Bestand sichten lässt du am PC")
        from . import bestand_lesen
        try:
            if weg == "/api/bestand/bestaetigen":
                return bestand_lesen.bestaetigen(con, pid, kern.ENTWICKLER, int(daten.get("sichtung") or 0),
                                                 daten.get("themen"), daten.get("bestand"))
            if weg == "/api/bestand/vorschau":
                return bestand_lesen.vorschau(con, pid, kern.ENTWICKLER, daten.get("ordner"), daten.get("arbeitsordner"))
            usd = daten.get("usd_gesehen")
            return bestand_lesen.starten(con, pid, kern.ENTWICKLER, daten.get("ordner"), daten.get("arbeitsordner"),
                                         usd if usd is not None else ("unbekannt" if daten.get("gesehen") else None))
        except (kern.AmwFehler, ValueError, TypeError, OSError) as e:
            raise Ungueltig(str(e)) from None
    if weg == "/api/mcp/schluessel":                 # A1826: neuer MCP-Schlüssel – nur der Mensch am PC, Klartext einmal
        if kanal == "netz":
            raise Ungueltig("Den MCP-Schlüssel erzeugst du am PC")
        from . import mcp_schluessel
        name = con.execute("SELECT name FROM projekt WHERE id = ?", (pid,)).fetchone()[0]
        return {"schluessel": mcp_schluessel.erzeugen(name), "projekt": name}
    if weg == "/api/bogen/abnehmen":                  # A1928 (TH158): Meilenstein abnehmen – der Mensch, danach veröffentlichen
        if kanal not in ("seite", "netz"):            # A2224: auch online (nur System-Admin, benutzer.FREIGABE_WEGE)
            raise Ungueltig("Einen Meilenstein nimmst du in der Workbench oder auf der Online-Seite ab, unter Projektweg › Abschluss")
        from . import veroeffentlichung
        try:
            return {"text": veroeffentlichung.abnehmen(con, pid, kern.ENTWICKLER, int(daten.get("bogen") or 0))}
        except (kern.AmwFehler, ValueError, TypeError) as e:
            raise Ungueltig(str(e)) from None
    if weg.startswith("/api/meilenstein/"):           # A1950 (K6): Grob-/Feinplanung – Freigeben, Zurück, Früher/Später, Jetzt starten
        from . import benutzer
        if kanal != "seite" and not (kanal == "netz" and weg in benutzer.FREIGABE_WEGE):   # A2224: Freigaben auch online
            raise Ungueltig("Das geht nur am PC (Workbench) – online gibst du Meilensteine und Pläne frei")
        from . import planansicht
        was = weg.rsplit("/", 1)[1]
        try:
            bid = int(daten.get("bogen") or 0)
            if was == "freigeben":
                return planansicht.freigeben(con, pid, kern.ENTWICKLER, bid, daten.get("art"))
            if was == "zurueck":
                return planansicht.zurueck(con, pid, kern.ENTWICKLER, bid, daten.get("art"), daten.get("notiz"))
            if was in ("frueher", "spaeter"):
                return planansicht.verschieben(con, pid, kern.ENTWICKLER, bid, was)
            if was == "starten":
                return {"gestartet": planansicht.jetzt_starten(con, pid, kern.ENTWICKLER)}
            if was == "plan-starten":                 # A2031: „Plan freigeben und starten“ – das Feinplan-Ja ist der Start
                from . import feinplanung
                return feinplanung.plan_starten(con, pid, kern.ENTWICKLER, bid)
            if was == "ms-starten":                   # A2353: „M<n> starten?“ in „Für dich“ – Meilenstein und Plan frei, gestartet
                from . import feinplanung
                return feinplanung.meilenstein_starten(con, pid, kern.ENTWICKLER, bid)
            if was == "nacharbeit":                   # A2029: „Nacharbeit anfordern“ – neue Pakete im selben Meilenstein
                from . import abschluss
                return abschluss.nacharbeit(con, pid, kern.ENTWICKLER, bid, daten.get("hinweis"))
            if was == "fein-neu":                     # A2031: „Überarbeiten lassen“ – neue Fassung des Feinplans mit Hinweis
                from . import feinplanung
                return feinplanung.neu_planen(con, pid, kern.ENTWICKLER, bid, daten.get("hinweis"))
            if was == "bericht":                      # K7 (A1944): Abschlussbericht neu erstellen (nach einem Zurück)
                from . import tore
                return {"dokument": tore.bericht_erstellen(con, pid, bid)}
            if was == "plan-ja":                      # A1940: Ja zum Entwurf des Planers
                return {"angelegt": planansicht.entwurf_ja(con, pid, kern.ENTWICKLER, daten.get("thema"), daten.get("eid"))}
            if was == "anhalten":                     # K8 (A1942): nicht begonnene Pakete eines geänderten Themas anhalten
                return {"angehalten": planansicht.anhalten(con, pid, kern.ENTWICKLER, int(daten.get("thema")), bid or None)}
            if was in ("aenderung-ja", "aenderung-verwerfen"):   # A1957: über die eigene Änderung entscheiden
                from . import folgen
                return {"stand": folgen.entscheiden(con, pid, kern.ENTWICKLER, int(daten.get("aenderung")), was == "aenderung-ja")}
            if was == "neu-planen":
                return {"text": planansicht.neu_planen(con, pid, kern.ENTWICKLER, daten.get("thema"))}
        except (kern.AmwFehler, ValueError, TypeError) as e:
            raise Ungueltig(str(e)) from None
        raise LookupError("unbekannt")
    if weg.startswith("/api/projektweg/"):            # A2033: Projektweg – Konzept abschließen, Grobplan freigeben, Hinweis, Überarbeiten
        from . import benutzer
        if kanal != "seite" and not (kanal == "netz" and weg in benutzer.FREIGABE_WEGE):   # A2224: Freigaben auch online
            raise Ungueltig("Das geht nur am PC (Workbench) – online gibst du den Grobplan frei, beantwortest Fragen und lässt überarbeiten")
        from . import grobplan, planhinweis
        was = weg.rsplit("/", 1)[1]
        try:
            if was == "konzept-abschliessen":         # A2030: Konzept-Ja – startet den Grob-Planer
                return grobplan.abschliessen(con, pid, kern.ENTWICKLER)
            if was == "grob-freigeben":               # A2030: Grobplan-Ja – legt die Meilensteine an
                f = daten.get("fassung")
                f = int(f) if f not in (None, "") else None
                ms, fr = grobplan.offen(con, pid, f)  # A2408 (P1292): das Gesamt-Ja erst nach dem Durchsprechen – auch hier, nicht nur in der Seite
                if ms or fr:
                    raise Ungueltig(f"Erst durchsprechen: {len(ms)} Meilenstein(e) ohne „passt“, {len(fr)} Frage(n) ohne Antwort")
                return grobplan.annehmen(con, pid, kern.ENTWICKLER, f)
            if was == "hinweis":                      # A2028: Hinweis an den Planer (ganzer Plan oder eine Karte)
                return {"hinweis": planhinweis.hinweis(con, pid, kern.ENTWICKLER, daten.get("plan") or "grob", daten.get("text"),
                                                       daten.get("zu") or None)}
            if was == "ms-passt":                     # A2408: Einzelfreigabe je Meilenstein im Grobplan
                return grobplan.ms_passt(con, pid, kern.ENTWICKLER, daten.get("fassung"), daten.get("ms"), an=daten.get("an", True) is not False)
            if was == "frage-antwort":                # A2408: Antwort auf eine Frage des Planers an ihrer Zeile
                return grobplan.frage_antwort(con, pid, kern.ENTWICKLER, daten.get("fassung"), daten.get("frage"), daten.get("option"))
            if was == "pruefung-starten":             # A2064: Abschlussprüfung für Meilensteine nachholen, die vor A2029 bereit wurden
                from . import projektweg_seite
                return projektweg_seite.pruefung_starten(con, pid, kern.ENTWICKLER, int(daten.get("bogen") or 0))
            if was == "ms-verwerfen":                 # A2569 (7): Meilenstein verwerfen an der Zeile – nur der Mensch, mit Grund
                from . import projektweg_seite
                return projektweg_seite.meilenstein_verwerfen(con, pid, kern.ENTWICKLER, int(daten.get("bogen") or 0), daten.get("grund"),
                                                              daten.get("pakete") or "ohne")
            if was == "delta-starten":                # A2080: Meilenstein einer freigegebenen Änderung freigeben und starten (nachholen)
                from . import delta_start
                return delta_start.nachholen(con, pid, kern.ENTWICKLER, int(daten.get("bogen") or 0))
            if was == "ueberarbeiten":                # A2028: Planer mit den offenen Hinweisen neu starten
                plan = daten.get("plan") or "grob"
                if (daten.get("text") or "").strip():
                    planhinweis.hinweis(con, pid, kern.ENTWICKLER, plan, daten.get("text"), daten.get("zu") or None)
                return {"text": str(planhinweis.ueberarbeiten(con, pid, kern.ENTWICKLER, plan))}
        except (kern.AmwFehler, ValueError, TypeError) as e:
            raise Ungueltig(str(e)) from None
        raise LookupError("unbekannt")
    if weg.startswith("/api/thema/"):                 # A1896: Themen – Freigeben/Zurück/Bearbeiten/Löschen markieren, der Mensch am PC
        if kanal != "seite":
            raise Ungueltig("Themen freigeben und bearbeiten geht nur am PC (Workbench), online liest du mit")
        from . import themen
        was, tid = weg.rsplit("/", 1)[1], daten.get("thema")
        try:
            if was == "freigeben":
                return themen.freigeben(con, pid, kern.ENTWICKLER, tid, daten.get("fassung"))   # A2555: nur die gesehene, neueste Fassung
            if was == "zurueck":
                return themen.zurueck(con, pid, kern.ENTWICKLER, tid, daten.get("notiz"))
            if was == "bearbeiten":
                from . import planer                      # A2086 (7): plant der Planer jetzt? Die Seite sagt es nach dem Speichern
                s = themen.bearbeiten(con, pid, kern.ENTWICKLER, tid, daten.get("text"), daten.get("fassung"))
                return {**s, "planer": bool(planer.laeuft(con, pid, tid))}
            if was == "neu":                          # F5360 A: „+ Thema“ – Titel und Text, danach „in Arbeit“ für die KI
                return {"thema": themen.anlegen_mensch(con, pid, kern.ENTWICKLER, daten.get("name") or "", daten.get("text") or "")}
            if was in ("markieren", "entmarkieren"):
                return themen.markieren(con, pid, kern.ENTWICKLER, tid, an=was == "markieren")
        except kern.AmwFehler as e:
            raise Ungueltig(str(e)) from None
        raise LookupError("unbekannt")
    if weg.startswith("/api/paket/"):                 # A1850: Eingriffe in p-Pakete – nur der Mensch am PC, nie online/Handy
        if kanal != "seite":
            raise Ungueltig("Arbeitspakete steuerst du nur am PC (Workbench), nicht online")
        from . import paketliste
        was = weg.rsplit("/", 1)[1]
        try:
            aid = int(daten["aufgabe"]) if daten.get("aufgabe") not in (None, "") else None
            if was == "vorziehen" and aid:
                return paketliste.vorziehen(con, pid, aid)
            if was == "zurueckstellen" and aid:
                return paketliste.zurueckstellen(con, pid, aid)
            if was == "pause":
                return paketliste.pause(con, pid, bool(daten.get("an")), (daten.get("grund") or "").strip()[:300] or None)
            if was == "notbremse":
                return paketliste.notbremse(con, pid, int(daten.get("platz") or 0), aid)
            if was == "freigeben":                    # A1858: eine Freigabe über alle (oder ein Paket mit Blick) – der Mensch
                from . import mergeliste
                r = mergeliste.freigeben(con, pid, kern.ENTWICKLER, [aid] if aid else None, blick=[aid] if aid and daten.get("blick") else ())
                ok = [x for x in r if x["ok"]]
                return {"ergebnis": r, "text": f"{len(ok)} von {len(r)} freigegeben"
                        + "".join(f" · A{x['aufgabe']}: {x['text']}" for x in r if not x["ok"])}
        except (kern.AmwFehler, ValueError, TypeError, OSError) as e:
            raise Ungueltig(str(e)) from None
        raise LookupError("unbekannt")
    if weg == "/api/lauf/vorziehen":                 # A1764: wartenden Lauf an die Spitze – der Mensch (online nur System-Admin)
        try:
            lid = int(daten.get("lauf"))
        except (TypeError, ValueError):
            raise Ungueltig("Welcher Lauf?") from None
        from . import betrieb
        try:
            betrieb.lauf_vorziehen(con, pid, kern.ENTWICKLER, lid)
        except kern.AmwFehler as e:
            raise Ungueltig(str(e)) from None
        return {"lauf": lid}
    if weg == "/api/archivieren":                    # Aufräumvorschläge ins Archiv verschieben – der Mensch, nie löschen
        from . import platte
        namen = daten.get("namen") or []
        if not isinstance(namen, list) or not namen or not all(isinstance(n, str) for n in namen):
            raise Ungueltig("Welche Sicherungen?")
        try:
            erg = platte.archivieren(con, namen[:500])
        except kern.AmwFehler as e:
            raise Ungueltig(str(e)) from None
        except OSError as e:
            raise Ungueltig(f"Verschieben ging nicht: {e}") from None
        return {"verschoben": len(erg), "ziel": os.path.dirname(erg[0][1]) if erg else ""}
    if weg == "/api/push/probe":                     # nur am PC: verschickt wirklich
        if kanal != "seite":
            raise Ungueltig("Die Probe geht nur am PC")
        from . import push
        try:
            return {"probe": push.probe(daten.get("anbieter") or None)}
        except kern.AmwFehler as e:
            raise Ungueltig(str(e)) from None
    if weg.startswith("/api/ablauf/haltepunkt-"):     # A2568: Haltepunkte im Ablauf – nur am PC (wie die Reihenfolge)
        if kanal != "seite":
            raise Ungueltig("Haltepunkte setzt du in der Workbench am PC")
        from . import ablauf_api, haltepunkte
        try:
            return ablauf_api.haltepunkt(con, pid, weg.rsplit("-", 1)[-1], daten)
        except (haltepunkte.HaltepunktFehler, kern.AmwFehler) as e:
            raise Ungueltig(str(e)) from None
    if weg in ("/api/ablauf/ordnung-speichern", "/api/ablauf/ordnung-verwerfen"):   # A2565: Ordnen im Ablauf – nur am PC (wie Haltepunkte)
        if kanal != "seite":
            raise Ungueltig("Den Ablauf ordnest du in der Workbench am PC")
        from . import ablauf_api
        try:
            if weg.endswith("speichern"):
                return ablauf_api.ordnung_speichern(con, pid, daten.get("zeilen"), kern.ENTWICKLER)
            return ablauf_api.ordnung_verwerfen(con, pid, kern.ENTWICKLER)
        except kern.AmwFehler as e:
            raise Ungueltig(str(e)) from None
    if weg == "/api/pause":                          # A2042: Pause für alles – an (mit Ende) oder aus; wie Halt: PC oder Online-Seite
        if kanal not in ("seite", "netz"):
            raise Ungueltig("Die Pause gibt es nur in der Workbench am PC oder auf der Online-Seite")
        from . import pause
        try:
            if daten.get("an"):
                return pause.an(con, pid, kern.ENTWICKLER, pause.bis_aus(daten.get("bis")), daten.get("grund"))
            return pause.aus(con, pid, kern.ENTWICKLER)
        except kern.AmwFehler as e:
            raise Ungueltig(str(e)) from None
    if weg in ("/api/halt", "/api/weiter") and kanal not in ("seite", "netz"):   # A2038: nur Workbench am PC (Token) oder Online-Seite
        raise Ungueltig("Halt und Weiter gibt es nur in der Workbench am PC oder auf der Online-Seite")
    if weg == "/api/halt":
        return {"halt": kern.halt(con, pid, kern.ENTWICKLER, daten.get("fuer") or "alle",
                                  (daten.get("text") or "Halt vom Entwickler").strip()[:2000])}
    if weg == "/api/weiter":
        return {"aufgehoben": kern.weiter(con, pid, kern.ENTWICKLER, daten.get("fuer") or "alle")}
    raise LookupError("unbekannt")


def hochladen(d):
    from . import dokumente
    try:
        if d.get("schritt") == "start":
            return {"id": dokumente.hoch_start(d.get("name"), d.get("groesse"), d.get("sha"), d.get("teile"))}
        if d.get("schritt") == "teil":
            dokumente.hoch_teil(d.get("id"), d.get("nr"), d.get("inhalt"))
            return {"ok": True}
    except (kern.AmwFehler, ValueError, TypeError) as x:
        raise Ungueltig(str(x)) from None
    raise Ungueltig("schritt start|teil")


def dokument(con, pid, was, d, kanal, speicher=None):
    from . import dokumente
    e = kern.ENTWICKLER
    try:
        if was == "neu":                              # hochgeladene Datei → Dokument (am PC aus hoch/, online aus dem Speicher)
            if kanal == "seite":
                roh, name = dokumente.hoch_fertig(d.get("hoch"))
            else:
                from . import abgleich
                if speicher is None:
                    raise Ungueltig("Kein Online-Speicher")
                roh, name = abgleich.hoch_holen(speicher, d.get("hoch"))
            bezug = {k: d.get(k) for k in ("bogen", "aufgabe", "frage", "beschluss") if d.get(k)}
            did = dokumente.ablegen_inhalt(con, pid, e, roh, name, d.get("titel"), d.get("art") or None,
                                           (d.get("notiz") or "").strip()[:500] or None, bool(d.get("online")), **bezug)
            return {"dokument": did}
        did = int(d.get("id") or 0)
        if was == "text":
            return {"version": dokumente.text_version(con, pid, e, did, d.get("text"), d.get("basis"), d.get("notiz"),
                                                      d.get("melden", True) is not False)}
        if was == "kommentar":
            nid, namen = dokumente.melden(con, pid, e, did, d.get("text"), bool(d.get("ueberarbeiten")))
            return {"nachricht": nid, "an": namen}
        if was == "setzen":
            bezug = {"bogen": None} if d.get("loesen") else {k: d.get(k) for k in ("bogen", "aufgabe", "frage", "beschluss") if d.get(k)}
            dokumente.setzen(con, pid, e, did, d.get("titel"), d.get("art"), **bezug)
            return {"ok": True}
        if was == "status":
            dokumente.status_setzen(con, pid, e, did, d.get("status"))
            return {"ok": True}
        if was == "online":
            dokumente.online_setzen(con, pid, e, did, bool(d.get("an")))
            return {"ok": True}
        if was == "vermerk":                          # KI-Ergebnis ausgewählt / verworfen / nachbearbeitet (auch am Handy)
            from . import ki
            return {"vermerk": ki.vermerken(con, pid, e, did, d.get("art"), d.get("text"), "workbench" if kanal == "seite" else "netz")}
        if was == "loeschen":
            if kanal != "seite":
                raise Ungueltig("Endgültig löschen geht nur am PC")
            return {"dateien": dokumente.loeschen(con, pid, e, did)}
    except (kern.AmwFehler, ValueError, TypeError) as x:
        raise Ungueltig(str(x)) from None
    raise LookupError("unbekannt")


def aufgabe(con, pid, was, d):
    """Aus der Aufgaben-Ansicht: „erledigt“ (mit Notiz als Beleg) und „später“ nur für Aufgaben des Entwicklers;
    „antwort“ zu jeder Aufgabe. Jede Änderung erfährt der Zuständige (wer sie angelegt hat, sonst Federführung/Lead)."""
    e = kern.ENTWICKLER
    try:
        aid = int(d.get("id") or 0)
    except (TypeError, ValueError):
        raise Ungueltig("Aufgabennummer") from None
    a = con.execute("SELECT * FROM aufgabe WHERE id = ? AND projekt_id = ?", (aid, pid)).fetchone()
    if not a:
        raise Ungueltig(f"A{aid} gibt es nicht")
    text = (d.get("text") or "").strip()[:4000]
    an = a["angelegt_von"] if a["angelegt_von"] not in (None, "", e, "AMW") else kern.zustaendig(con, pid, aid)
    if was in ("erledigt", "spaeter") and a["agent"] != e:
        raise Ungueltig(f"A{aid} ist nicht deine Aufgabe – schreib dem Bearbeiter eine Antwort")
    if a["status"] in ("fertig", "verworfen") and was != "antwort":
        raise Ungueltig(f"A{aid} ist schon {a['status']}")
    try:
        if was == "erledigt":
            if not text:
                raise Ungueltig("Bitte kurz notieren, was erledigt ist (das ist der Beleg)")
            kern.aufgabe_status(con, pid, e, aid, "fertig", beleg=f"{kern.entwickler_name(con, pid)}: {text[:300]}", zusammenfassung=text)
            kurz = f"A{aid} erledigt: {text[:200]}"
        elif was == "dazwischen":                    # nur hier, beim Menschen: vor das laufende Stück des Agenten
            if not text:
                raise Ungueltig("Bitte den Grund eintragen – er geht an den Agenten")
            from . import arbeitsliste
            _, unterbrochen = arbeitsliste.dazwischen(con, pid, e, aid, text)
            kurz = f"A{aid} dazwischengeschoben" + (f" (A{unterbrochen} wartet)" if unterbrochen else "") + f": {text[:150]}"
        elif was == "spaeter":
            from . import arbeitsliste
            arbeitsliste.schieben(con, pid, e, aid, unten=True, grund=f"später (Workbench){': ' + text[:200] if text else ''}")
            kurz = f"A{aid} später" + (f": {text[:200]}" if text else " (ans Ende meiner Liste)")
        elif was == "antwort":
            if not text:
                raise Ungueltig("Text fehlt")
            kurz = f"A{aid}: {text[:200]}"
        else:
            raise LookupError("unbekannt")
        nid = None
        if an:                                      # auch zu einer gerade abgeschlossenen Aufgabe (kern.posten lehnt die ab)
            with db.schreiben(con):
                nid, _ = kern._posten(con, pid, e, an, "info", kurz[:300], text if len(text) > 200 else None, aufgabe_id=aid)
        return {"ok": True, "an": an, "nachricht": nid}
    except kern.AmwFehler as x:
        raise Ungueltig(str(x)) from None


def planen(con, pid, was, d):
    """Entscheidungen und Pflege der Planung durch den Entwickler (Gate-Rolle: Freigaben gibt nur er)."""
    from . import planung
    e = kern.ENTWICKLER
    zahl = lambda k: int(d[k]) if d.get(k) not in (None, "") else None
    try:
        if was == "spec":
            planung.spec_entscheiden(con, pid, e, zahl("bogen"), d.get("teil"), bool(d.get("frei")), (d.get("kommentar") or "").strip() or None)
            return {"ok": True}
        if was == "planfrei":
            planung.plan_entscheiden(con, pid, e, zahl("aufgabe"), bool(d.get("frei")), (d.get("kommentar") or "").strip() or None)
            return {"ok": True}
        if was == "leitbild":
            zeilen = lambda k: [x for x in (d.get(k) or "").splitlines()] if d.get(k) is not None else None
            return {"leitbild": planung.leitbild_setzen(con, pid, e, d.get("ziel"), zeilen("kennzahlen"), zeilen("nicht_ziele"),
                                                        zeilen("prinzipien"), zeilen("dod"))}
        if was == "bogen":
            if d.get("aktion") == "neu":
                return {"bogen": planung.bogen_neu(con, pid, e, d.get("titel"), d.get("ziel"), d.get("abnahme"), d.get("zieldatum") or None)}
            if d.get("aktion") == "status":
                planung.bogen_status(con, pid, e, zahl("bogen"), d.get("status"), bool(d.get("erzwingen")))
                return {"ok": True}
            if d.get("aktion") == "vorziehen":            # A1777: der Knopf des Menschen auf der Meilenstein-Karte
                return planung.bogen_vorziehen(con, pid, e, zahl("bogen"))
            from . import folgen                       # A1957: die eigene Änderung erst als Vorschlag, ein Prüfer prüft die Folgen
            if zahl("nr") is not None:                 # die Reihenfolge ist keine inhaltliche Änderung
                planung.bogen_aendern(con, pid, e, zahl("bogen"), nr=zahl("nr"))
            r = folgen.vorschlagen(con, pid, e, "meilenstein", zahl("bogen"), grund=d.get("grund"), titel=d.get("titel"),
                                   ziel=d.get("ziel"), abnahme=d.get("abnahme"), zieldatum=d.get("zieldatum") or None)
            return {"ok": True, **r}
        if was == "schieben":                      # A2094: Paket früher/später (wie Vorziehen: am PC und online)
            from . import paket_schieben
            if zahl("aufgabe") is None:
                raise Ungueltig("Aufgabe fehlt")
            return {"ok": True, **paket_schieben.verschieben(con, pid, e, zahl("aufgabe"), d.get("richtung"), str(d.get("grund") or ""))}
        if was == "parken":                        # A2436: Paket parken/fortsetzen im Paket-Fenster – nur der Mensch
            from . import parken
            if zahl("aufgabe") is None:
                raise Ungueltig("Aufgabe fehlt")
            return {"ok": True, **parken.aufgabe_parken(con, pid, e, zahl("aufgabe"), bool(d.get("an")), str(d.get("grund") or ""))}
        if was == "agent":                         # A2095: Agent herausnehmen/freigeben, Vorschau (am PC und online)
            from . import herausnehmen
            k, tun, art = str(d.get("kennung") or ""), d.get("was"), d.get("laufendes") or "zu_ende"
            if tun == "folgen":
                return {"ok": True, **herausnehmen.folgen(con, pid, k, art)}
            if tun == "herausnehmen":
                return {"ok": True, **herausnehmen.nehmen(con, pid, e, k, art, str(d.get("grund") or ""))}
            if tun == "freigeben":
                return {"ok": True, **herausnehmen.freigeben(con, pid, e, k, str(d.get("grund") or ""))}
            raise Ungueltig("was: folgen | herausnehmen | freigeben")
        if was == "pruefpunkt":                    # A2096: Prüfpunkt hinter ein Paket setzen oder wieder wegnehmen
            from . import zwischenpruefung
            if zahl("aufgabe") is None:
                raise Ungueltig("Aufgabe fehlt")
            grund = str(d.get("grund") or "")
            return {"ok": True, **(zwischenpruefung.entfernen(con, pid, e, zahl("aufgabe"), grund) if d.get("entfernen") else
                                   zwischenpruefung.einfuegen(con, pid, e, zahl("aufgabe"), d.get("agent") or None, grund, str(d.get("hinweis") or "")[:500] or None))}
        if was == "check":                         # Befund bewusst akzeptieren oder wieder zählen lassen
            if d.get("wieder"):
                planung.check_wieder(con, pid, e, d.get("schluessel") or "")
            else:
                planung.check_akzeptieren(con, pid, e, d.get("schluessel") or "", d.get("grund"))
            return {"ok": True}
        if was == "rueckblick":
            from . import verlauf
            return {"rueckblick": verlauf.rueckblick_neu(con, pid, e, zahl("bogen"), d.get("art"), d.get("text"))}
        if was == "uebernehmen":
            from . import verlauf
            return {"nr": verlauf.massnahme_uebernehmen(con, pid, e, zahl("id"), d.get("als"), d.get("agent") or None)}
        if was == "risiko":
            felder = {k: d.get(k) for k in ("titel", "ursache", "wirkung", "strategie", "massnahme", "verantwortlich", "ausloeser", "status")}
            felder.update(wahrscheinlichkeit=zahl("wahrscheinlichkeit"), auswirkung=zahl("auswirkung"), bogen_id=zahl("bogen"))
            return {"risiko": planung.risiko_setzen(con, pid, e, zahl("id"), **{k: (v or None) if isinstance(v, str) else v
                                                                               for k, v in felder.items()})}
    except kern.AmwFehler as x:
        raise Ungueltig(str(x)) from None
    raise LookupError("unbekannt")


def konnektor_stand(con, pid):
    """A2315 (Marcel 13:13): alles für die geführte Einrichtung des Co-Entwicklers als Chat in der Claude-App über den
    Connector (Hilfe „mcp“) – ohne Schlüssel; die Projekt-Anweisung baut die Seite aus den Texten. letzter: der jüngste
    Aufruf über den Connector dieses Projekts (Protokoll mcp_aufruf des MCP-Servers), None = noch keiner. Schreibt nichts."""
    import json
    from . import mcp_schluessel
    name = con.execute("SELECT name FROM projekt WHERE id = ?", (pid,)).fetchone()[0]
    lead = kern.lead(con, pid) or "TL"
    eintrag = mcp_schluessel.eintrag(name, lead)
    kennung = eintrag.split('"')[1]
    r = con.execute("SELECT zeit_utc, text FROM plan_ereignis WHERE projekt_id = ? AND art = 'mcp_aufruf' ORDER BY id DESC LIMIT 1",
                    (pid,)).fetchone()
    letzter = None
    if r:
        text = str(r[1] or "")
        letzter = {"zeit_utc": r[0], "text": text, "ok": "abgelehnt" not in text}
    return {"projekt": name, "lead": lead, "name": kennung, "eintrag": eintrag,
            "konfig": json.dumps({"mcpServers": json.loads("{" + eintrag + "}")}, ensure_ascii=False, indent=2),
            **mcp_schluessel.stand(name), "letzter": letzter}


KOPF_BYTES = 32768                                  # /api/konzept/kopf liest höchstens so viel vom Anfang der Datei


def _konzept_quelle(pfad):
    """A2315: ganzer Pfad einer vorhandenen Markdown-Datei (Original – wird nur gelesen)."""
    import os
    p = str(pfad or "").strip().strip('"')
    if not p:
        raise Ungueltig("Pfad der Markdown-Datei fehlt")
    if not os.path.isabs(p):
        raise Ungueltig("Bitte den ganzen Pfad der Markdown-Datei angeben (z. B. D:\\Vorarbeit\\konzept.md)")
    if os.path.splitext(p)[1].lower() not in (".md", ".markdown"):
        raise Ungueltig("Nur Markdown (.md, .markdown)")
    if not os.path.isfile(p):
        raise Ungueltig(f"Datei {p} gibt es nicht")
    return os.path.realpath(p)


def _md_schlicht(text):
    import re
    text = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", text)      # Links/Bilder → ihr Text
    return " ".join(re.sub(r"[*_`]+", "", text).split())


def konzept_kopf(pfad):
    """A2315: Vorschlag aus dem Anfang einer Markdown-Datei – erste Überschrift → Name (bis 60 Zeichen), erster Absatz →
    ein Satz. Liest nur die ersten KOPF_BYTES, schreibt nichts, gibt nichts sonst zurück."""
    import os
    import re
    p = _konzept_quelle(pfad)
    with open(p, "rb") as f:
        text = f.read(KOPF_BYTES).decode("utf-8-sig", errors="replace")
    name, absatz, zaun = "", [], False
    for z in text.splitlines():
        s = z.strip()
        if s.startswith(("```", "~~~")):
            zaun = not zaun
            continue
        if zaun:
            continue
        u = re.match(r"^#{1,6}[ \t]+(.*?)(?:[ \t]+#+)?$", s)
        if u:
            if absatz:
                break
            name = name or _md_schlicht(u.group(1))
            continue
        if not s or s.startswith(("---", "<!--", "|")):
            if absatz:
                break
            continue
        absatz.append(re.sub(r"^(?:[>*+-]|\d+[.)])\s+", "", s))
    satz = _md_schlicht(" ".join(absatz))
    m = re.match(r"(.+?[.!?])(?:\s|$)", satz)
    satz = (m.group(1) if m else satz)[:200].strip()
    name = name or os.path.splitext(os.path.basename(p))[0]
    return {"name": name[:60].strip(), "satz": satz}


def _konzept_kopie(quelle, ordner):
    """A2315: Kopie des Originals nach <Projektordner>/konzept/<Dateiname> – nie überschreiben. Gibt (relativer Pfad oder
    None, Schritt-Text) zurück; liegt dort schon dieselbe Datei, gilt sie."""
    import os
    rel = "konzept/" + os.path.basename(quelle)
    ziel = os.path.join(ordner, "konzept", os.path.basename(quelle))
    with open(quelle, "rb") as f:
        roh = f.read()
    os.makedirs(os.path.dirname(ziel), exist_ok=True)
    try:
        with open(ziel, "xb") as f:                     # x: nur wenn es die Datei noch nicht gibt
            f.write(roh)
        return rel, f"Konzept als Kopie abgelegt: {rel} (Original unverändert)"
    except FileExistsError:
        with open(ziel, "rb") as f:
            if f.read() == roh:
                return rel, f"Konzept liegt schon als {rel} im Projektordner"
        return None, f"Konzept nicht kopiert – {rel} gibt es schon mit anderem Inhalt (nichts überschrieben)"


def _kennung_sprache(con, d):
    """A2342: Kennung (Regeln aus Schritt 1, A2202; eindeutig unter den Projekten) und Sprache (de/en) – leer bleibt leer."""
    import json
    from . import projekt_assistent_grunddaten as g
    kennung = str(d.get("kennung") or "").strip()
    sprache = str(d.get("sprache") or "").strip().lower()
    vorhanden = [json.loads(r[0] or "{}").get("kennung") for r in con.execute("SELECT einstellungen FROM projekt")]
    fehler = g.kennung_fehler(kennung, [v for v in vorhanden if v]) if kennung else None
    if fehler:
        raise Ungueltig(fehler)
    if sprache and sprache not in g.SPRACHEN:
        raise Ungueltig("Sprache: de oder en")
    return kennung, sprache


def projekt_neu(con, d):
    """Workbench „Neues Projekt“ – wie `amw einrichten`: Projekt, Lead, Agenten mit Profil, Projektordner (Hooks,
    AMW_PROJEKT), Startskript je Projekt; auf Wunsch eine Kopie der Arbeitsregeln eines anderen Projekts."""
    import os
    from . import assistent
    name = " ".join(str(d.get("name") or "").split())
    if not name or len(name) > 60:
        raise Ungueltig("Name fehlt (bis 60 Zeichen)")
    if con.execute("SELECT 1 FROM projekt WHERE name = ?", (name,)).fetchone():
        raise Ungueltig(f"Projekt {name} gibt es schon")
    ordner = str(d.get("ordner") or "").strip().strip('"')
    if not ordner or not os.path.isdir(ordner):
        raise Ungueltig("Projektordner fehlt oder gibt es nicht – lege ihn zuerst an (z. B. im Explorer) und trage den Pfad ein")
    agenten = [x.strip() for x in str(d.get("agenten") or "").split(",") if x.strip()]
    quelle = _konzept_quelle(d["konzept_pfad"]) if str(d.get("konzept_pfad") or "").strip() else None   # A2315: vorher prüfen
    kennung, sprache = _kennung_sprache(con, d)      # A2342: aus dem Onboarding – vorher prüfen, dann in die Einstellungen
    arbeit = _arbeitsordner(con, d, ordner)           # A2406: Arbeitsordner der Agenten (platz_wurzel) – vorher prüfen
    vorschlag = _themen_vorschlag(d)                  # A2406 (B19): Themen aus der Sichtung des Bestands
    try:
        schritte = assistent.schnell(name, str(d.get("lead") or "").strip() or None, agenten, os.path.abspath(ordner),
                                     d.get("rechte") or "vorgabe", None, False, startskript=assistent.STARTSKRIPT, ausgabe=lambda *_: None,
                                     regeln_von=d.get("regeln_von") or None, farbe=d.get("farbe") or None,
                                     lead_chat=bool(d.get("lead_chat")),
                                     regelwerk=d.get("regelwerk") if isinstance(d.get("regelwerk"), dict) else None)
    except (kern.AmwFehler, LookupError, ValueError, OSError) as e:
        raise Ungueltig(str(e)) from None
    aus = {"uid": con.execute("SELECT uid FROM projekt WHERE name = ?", (name,)).fetchone()[0], "schritte": schritte}
    from . import schalter                           # A2334 (TH177 A6): nach Teil A pausiert – kein Agent, kein Paket bis Teil B;
    neu_pid = con.execute("SELECT id FROM projekt WHERE name = ?", (name,)).fetchone()[0]    # angelegt hat der Mensch per Klick
    schalter.umschalten(con, neu_pid, kern.ENTWICKLER, "aus")
    schritte.append("Projekt pausiert (Schalter aus) – einschalten erst nach dem Einrichten")
    beschreibung = " ".join(str(d.get("beschreibung") or "").split())[:300]
    if beschreibung:
        with db.schreiben(con):
            con.execute("UPDATE projekt SET beschreibung = ? WHERE name = ?", (beschreibung, name))
    if kennung or sprache:
        import json
        with db.schreiben(con):
            e = json.loads(con.execute("SELECT einstellungen FROM projekt WHERE id = ?", (neu_pid,)).fetchone()[0] or "{}")
            e |= {k: v for k, v in (("kennung", kennung), ("sprache", sprache)) if v}
            con.execute("UPDATE projekt SET einstellungen = ? WHERE id = ?", (json.dumps(e, ensure_ascii=False), neu_pid))
    if arbeit:
        import json
        os.makedirs(arbeit, exist_ok=True)
        with db.schreiben(con):
            e = json.loads(con.execute("SELECT einstellungen FROM projekt WHERE id = ?", (neu_pid,)).fetchone()[0] or "{}")
            con.execute("UPDATE projekt SET einstellungen = ? WHERE id = ?", (json.dumps(e | {"platz_wurzel": arbeit}, ensure_ascii=False), neu_pid))
        schritte.append(f"Arbeitsordner der Agenten: {arbeit}")
    from . import buendel                            # A2431: Gesamtlauf-Befehl, Versions- und CHANGELOG-Datei – im Onboarding gewählt
    from . import zurueckrollen                      # A2466: Gesundheits-Check und sofort_zurueck aus dem Onboarding
    ausl = {k: str(d.get(k)).strip() for k in buendel.AUSLIEFERUNG + zurueckrollen.ONBOARDING if str(d.get(k) or "").strip()}
    if ausl:
        try:
            kern.projekt_einstellen(con, neu_pid, kern.ENTWICKLER, **ausl)
            schritte.append("Auslieferung: " + " · ".join(f"{k}={v}" for k, v in ausl.items()))
        except kern.AmwFehler as e:                  # das Projekt steht – fehlt es, fragt die AMW später in „Für dich“
            schritte.append(f"Auslieferung nicht gesetzt: {e}")
    if vorschlag:
        aus["themen"] = _themen_entwurf(con, neu_pid, vorschlag)
        if aus["themen"]:
            schritte.append(f"Themen-Entwurf aus der Sichtung: {len(aus['themen'])} Themen ({', '.join(aus['themen'])}) – freigeben tust du")
    if quelle:
        try:
            aus["konzept"], schritt = _konzept_kopie(quelle, os.path.abspath(ordner))
        except OSError as e:
            aus["konzept"], schritt = None, f"Konzept nicht kopiert ({e})"
        schritte.append(schritt)
    return aus


def _arbeitsordner(con, d, ordner):
    """A2406: Arbeitsordner der Agenten aus dem Assistenten – ganzer Pfad, nicht im Projektordner, nie Systemlaufwerk."""
    import os
    a = str(d.get("arbeitsordner") or "").strip().strip('"')
    if not a:
        return ""
    if not os.path.isabs(a):
        raise Ungueltig("Arbeitsordner: ganzer Pfad, z. B. F:\\projekt-Arbeit")
    a = os.path.normpath(a)
    o, w = os.path.normcase(os.path.abspath(ordner)), os.path.normcase(a)
    if w == o or w.startswith(o.rstrip("\\/") + os.sep) or o.startswith(w.rstrip("\\/") + os.sep):
        raise Ungueltig("Der Arbeitsordner der Agenten ist ein eigener Ordner – nicht im Projektordner")
    try:
        kern.platz_wurzel_pruefen(con, -1, a)
    except kern.AmwFehler as e:
        raise Ungueltig(str(e)) from None
    return a


def _themen_vorschlag(d):
    """A2406 (B19): der Themenvorschlag der Onboarding-Sitzung (vom Dienst gelesen, nicht aus der Anfrage)."""
    if not d.get("onboarding"):
        return None
    from . import onboarding_agent
    try:
        return (onboarding_agent.laden(str(d["onboarding"])).get("themen_vorschlag") or {}).get("themen") or None
    except kern.AmwFehler:
        return None


def _themen_entwurf(con, pid, themen_liste):
    """Je vorgeschlagenem Thema ein Thema mit erster Fassung (Text und Fundstellen) – als Entwurf, freigeben tut der Mensch."""
    from . import themen
    von, namen = kern.lead(con, pid) or kern.ENTWICKLER, []
    for t in themen_liste[:40]:
        name = " ".join(str(t.get("name") or "").split())[:120]
        if not name:
            continue
        stellen = [str(x) for x in t.get("fundstellen") or []][:30]
        text = (str(t.get("text") or "").strip() + ("\n\nFundstellen im Bestand: " + ", ".join(stellen) if stellen else "")).strip()
        try:
            tid = themen.neu(con, pid, von, name)
            if text:
                themen.pflegen(con, pid, von, tid, text)
            namen.append(name)
        except kern.AmwFehler:
            continue
    return namen


NUR_AM_PC = ("pc", "turso", "push", "profil")   # Profil: Ordner/Startsatz landen in einem Befehl auf diesem PC


def einstellen(con, pid, teil, daten, kanal, speicher=None):
    from . import abgleich, einstellungen
    if teil in NUR_AM_PC and kanal != "seite":
        raise Ungueltig("Diese Einstellung lässt sich nur am PC ändern")
    werte = {k: v for k, v in daten.items() if k not in ("kennung", "neu")}
    try:
        if teil == "projekt":
            return {"projekt": kern.projekt_einstellen(con, pid, kern.ENTWICKLER, **werte)}
        if teil == "agent":
            return {"agent": kern.agent_einstellen(con, pid, kern.ENTWICKLER, daten.get("kennung"),
                                                   neu=bool(daten.get("neu")), **werte)}
        if teil == "sso":                             # Firmen-Anmeldung (R2): nur am PC, ohne Geheimnis (das liegt beim Webhoster)
            if kanal != "seite":
                raise Ungueltig("Die Firmen-Anmeldung stellst du am PC ein")
            sp = speicher or abgleich.speicher_aus_zugang(nur_wenn_an=False)
            if sp is None:
                raise Ungueltig("Kein Online-Speicher eingerichtet")
            return {"sso": abgleich.sso_setzen(sp, werte)}
        if teil == "web":
            sp = speicher or abgleich.speicher_aus_zugang(nur_wenn_an=False)   # aus dem Briefkasten: derselbe Speicher
            if sp is None:
                raise Ungueltig("Kein Online-Speicher eingerichtet")
            return {"web": abgleich.web_einstellungen_setzen(sp, werte)}
        if teil == "pc":
            return {"pc": einstellungen.speichern(werte), "hinweis": "wirkt beim nächsten Start des Dienstes"}
        if teil == "turso":
            return {"turso": turso_einstellen(daten), "hinweis": "wirkt beim nächsten Start des Dienstes"}
        if teil == "profil":
            from . import steuerung
            return {"profil": steuerung.profil_setzen(con, pid, kern.ENTWICKLER, daten.get("kennung"),
                                                       **{k: v for k, v in werte.items()})}
        if teil == "push":
            from . import push
            return {"push": push.speichern(daten), "hinweis": "wirkt in der nächsten Runde des Dienstes"}
    except ValueError as e:
        raise Ungueltig(str(e)) from None
    raise LookupError("unbekannt")


def turso_einstellen(daten):
    """Art/Adresse/Schlüssel/Zertifikat/Abgleich am PC. Neue Werte werden vor dem Speichern geprüft (Verbindung, Tabellen).
    Art „turso“ (Cloud) oder „libsql“ (eigener libSQL-Server im Firmennetz, Stufe R3a)."""
    import json
    import os
    from . import abgleich
    pfad = abgleich.zugang_pfad()
    try:
        with open(pfad, encoding="utf-8") as f:
            z = json.load(f)
    except (OSError, ValueError):
        z = {}
    art = daten.get("art") or z.get("art") or "turso"
    url = (daten.get("url") or z.get("url") or "").strip()
    token = (daten.get("token") or "").strip() or z.get("token", "")
    ca = (daten["ca"] or "").strip() if "ca" in daten else z.get("ca", "")
    if art == "turso":
        ca = ""
    if url != z.get("url") or token != z.get("token") or art != (z.get("art") or "turso") or ca != z.get("ca", ""):
        try:
            url = abgleich.speicher_adresse(art, url)
        except ValueError as e:
            raise Ungueltig(str(e)) from None
        if not token:
            raise Ungueltig("Schlüssel nötig")
        if ca and not os.path.isfile(ca):
            raise Ungueltig(f"Zertifikat-Datei gibt es nicht: {ca}")
        try:
            abgleich.TursoSpeicher(url, token, ca).ausfuehren([(s, []) for s in abgleich.SCHEMA])
            abgleich.nachruesten(abgleich.TursoSpeicher(url, token, ca))
        except OSError as e:
            wer = "Turso" if art == "turso" else "Der eigene Server"
            raise Ungueltig(f"{wer} nicht erreichbar oder Schlüssel abgelehnt ({e}) – nichts gespeichert") from None
    z.update({"art": art, "url": url, "token": token, "ca": ca})
    if "abgleich" in daten:
        z["abgleich"] = bool(daten["abgleich"])
    os.makedirs(os.path.dirname(pfad), exist_ok=True)
    with open(pfad + ".neu", "w", encoding="utf-8") as f:
        json.dump(z, f, indent=2)
    os.replace(pfad + ".neu", pfad)
    return {"art": art, "url": url, "ca": ca, "abgleich": bool(z.get("abgleich")), "schluessel_gespeichert": bool(token)}
