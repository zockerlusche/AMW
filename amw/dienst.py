"""amw-dienst – der Wächter (→ doc/architektur.md).

Läuft außerhalb von Claude Code (gestartet von der Windows-Aufgabenplanung, Stufe 1). Aufgaben:
- Wecker: neue Empfänge, deren Art weckt, werden dem Empfänger über die Pipe seiner angemeldeten Sitzung
  zugestellt (eine Sammelzeile je Agent und Durchgang); empfang.geweckt_utc wird gesetzt. Infos wecken nie. Arbeitet der
  Empfänger gerade (Hook „arbeitet“, Puls jünger als ARBEITET_S), wartet alles bis zu seinem nächsten Halt und kommt dann
  gesammelt als EIN Weckruf – sofort nur stopp, korrektur und was der Mensch schreibt (A1645).
  Während eines Halts nur stopp/freigabe. Agenten ohne lebende Sitzung werden nicht geweckt – ihre
  Nachrichten bleiben offen, bis sich die Sitzung anmeldet.
- Aufsicht: lebt die Pipe einer angemeldeten Sitzung noch? Sonst Sitzung → beendet. Schirm-Schalter: zu, sobald
  der Entwickler wieder da ist (schirm.py). Leerlauf: wer frei ist, obwohl eine seiner Aufgaben auf nichts mehr wartet,
  wird geweckt (wartegrund.py).
Erkennen wie die alte Wache über PRAGMA data_version (billig, nur Änderungen anderer Verbindungen).
- KI-Arbeiter (ki.py): führt KI-Aufträge aus, sobald ihr Lauf dran ist (über die lokale HTTP-Schnittstelle).
Der Dienst beendet nie Claude-Code-Sitzungen und startet keine Agenten; er beendet auch keine KI (nur entladen über die API).

Aufruf: python -X utf8 -m amw.dienst [--einmal] [--takt 1.0]
"""
import argparse
import json
import logging
import logging.handlers
import os
import sys
import threading
import time

from . import anfragezeit, betrieb, db, einmal, kern, mitschrift, pipe, push, schirm, statusline, steuerung, ueberwachung, wartegrund

AUFSICHT_S = 30           # Puls-Prüfung und Wiederholung fehlgeschlagener Zustellungen
NUR_IM_HALT = ("stopp", "freigabe")
AN_DEN_MENSCHEN = ("frage", "abgelehnt")             # A2852: Frage und Ablehnung an den Lead gehen im Halt einmal an den Menschen (Meldungen nicht – Befund P1829: Flut)
HALT_WEITER = "halt_an_mensch"                        # plan_ereignis (Text: Nachrichten-Nr.): diese Nachricht ging im Halt an den Menschen


def still(con, pid, agent):
    """A2852 (Marcel 12.12. 06:40): weckt die AMW diesen Agenten gerade nicht (außer stopp/freigabe)? Eigener Halt, der Wochenlimit-Halt
    des Projekts (gilt dann für alle, auch den Lead – keine Tokens) oder die Pause für alles. Ein fremder Halt eines Coders stillt
    den Lead nicht. Die eine Stelle für Zustellen, Nachwecken und Rhythmus."""
    from . import limithalt, pause
    return bool(kern.halt_gilt(con, pid, agent) or limithalt.aktive(con, pid) or pause._letzte(con, pid))


def an_den_menschen(con, pid, agent, zeilen):
    """A2852: im Halt Frage und Ablehnung an den Lead einmal als Meldung an den Menschen (Für dich, Push); die
    Nachricht selbst bleibt beim Lead offen und weckt nach dem Halt. Rückgabe: weitergegebene Nummern."""
    if kern.rechte.ist_mensch(agent) or not kern.ist_lead(con, pid, agent):   # der Mensch zählt als Lead – an ihn nicht noch einmal
        return []
    aus = []
    for z in zeilen:
        if z["art"] not in AN_DEN_MENSCHEN or con.execute(
                "SELECT 1 FROM plan_ereignis WHERE projekt_id = ? AND art = ? AND text = ?", (pid, HALT_WEITER, str(z["nachricht_id"]))).fetchone():
            continue
        with db.schreiben(con):
            kern._posten(con, pid, "AMW", kern.ENTWICKLER, "meldung", f"Im Halt statt an {agent}: {z['kurz']}"[:200],
                         f"Während des Halts weckt die AMW den Lead nicht. Von {z['von']} an {agent} (#{z['nachricht_id']}):" + chr(10) * 2
                         + z["kurz"] + ((chr(10) * 2 + z["text"]) if z["text"] else "") + chr(10) * 2 + f"Nach dem Halt bekommt {agent} sie auch.")
            db.einfuegen(con, "plan_ereignis", projekt_id=pid, zeit_utc=db.jetzt(), von="AMW", art=HALT_WEITER, text=str(z["nachricht_id"]))
        aus.append(z["nachricht_id"])
    return aus


ARBEITET_S = 120          # so frisch muss das Lebenszeichen sein, damit „arbeitet gerade“ gilt (sonst wecken wie bisher)
LUECKEN_S = 600           # A1947: Lücken Thema ↔ Paket höchstens alle 10 min prüfen (Status je Thema kostet Abfragen)
BUENDEL_S = 60            # A2465 (B3010 Punkt 5): die Bündel-Runde jede Minute – grün geht in Minuten live, nicht erst im 10-min-Block
NACHWECKEN_S = 600        # A1897 (c): so lange still nach einem Weckruf (ungelesen, nichts gesendet), dann einmal nachwecken
SOFORT = ("stopp", "korrektur")   # wecken auch mitten in der Arbeit – dazu alles, was der Mensch schreibt
ZEILE_MAX = 160
TEXT_GESAMT = 2400        # Weckruf mit Inhalt (A1645): so viele Zeichen Nachrichtentext insgesamt, je Nachricht mind. TEXT_MIN
TEXT_MIN = 240
TEXT_ZEILEN = 12
NEU_MAX = 12              # „seit deinem letzten Halt neu“: höchstens so viele Zeilen
log = logging.getLogger("amw.dienst")


def _kuerzen(text, zeichen, zeilen=TEXT_ZEILEN):
    """(gekürzter Text, ganz?) – auf Zeichen und Zeilen begrenzt, am Wortende abgeschnitten."""
    text = (text or "").strip()
    teile = text.splitlines()
    kurz = "\n".join(teile[:zeilen])
    if len(kurz) > zeichen:
        kurz = kurz[:zeichen].rsplit(" ", 1)[0]
    return kurz, kurz == text


def _aufgabe_kurz(con, aid):
    """Die betroffene Aufgabe in einer Zeile: Nummer, Titel, Status, Wartegrund."""
    a = con.execute("SELECT id, titel, status, wartet_auf FROM aufgabe WHERE id = ?", (aid,)).fetchone()
    if not a:
        return None
    gruende = [r[0] for r in con.execute("SELECT bezug FROM wartegrund WHERE aufgabe_id = ? AND erledigt_utc IS NULL ORDER BY id", (aid,))]
    warte = ", ".join(gruende) or (a["wartet_auf"] or "")
    return f"→ A{a['id']} {a['titel'][:ZEILE_MAX]} · {a['status']}" + (f" · wartet auf {warte[:80]}" if a["status"] in ("wartet", "blockiert") and warte else "")


def seit_halt(con, pid, agent, seit):
    """„Seit deinem letzten Halt neu“: eigene Läufe fertig/abgebrochen und Ergebnisse eigener Prüfbitten seit `seit`."""
    aus = []
    for l in con.execute("SELECT id, status, rc, beschreibung FROM lauf WHERE projekt_id = ? AND agent = ? AND ende_utc > ?"
                         " AND status IN ('fertig', 'abgebrochen') ORDER BY ende_utc", (pid, agent, seit)):
        aus.append(f"L{l['id']} {l['status']}" + (f" rc {l['rc']}" if l["rc"] is not None else "") + f" – {(l['beschreibung'] or '')[:100]}")
    from .betrieb import ergebnis_text               # A2219: ersetzte Prüfbitten stehen als „ersetzt“, nicht als ROT
    for p in con.execute("SELECT id, ergebnis, bemerkung, pruefer, zweig, sha FROM pruefung WHERE projekt_id = ? AND bauer = ?"
                         " AND ergebnis != 'offen' AND ergebnis_utc > ? ORDER BY ergebnis_utc", (pid, agent, seit)):
        aus.append(f"P{p['id']} {ergebnis_text(p)} ({p['pruefer']}) – {p['zweig']}@{p['sha'][:7]}")
    if len(aus) > NEU_MAX:
        aus = aus[:NEU_MAX - 1] + [f"… und {len(aus) - NEU_MAX + 1} weitere"]
    return aus


def weckruf(con, pid, agent, zeilen, halt, projekt=None, seit=None):
    """Weckruf MIT Inhalt (A1645, Marcel 13.11.): die Nachrichten mit Text (gekürzt, Rest per `amw lesen <nr>`), je betroffene
    Aufgabe eine Zeile, dazu was seit dem letzten Halt neu ist – damit ein Weckruf möglichst ein Durchgang ist.
    Rückgabe: (Text, Nummern der Nachrichten, die ganz drinstehen)."""
    vor = f"[{projekt}] " if projekt else ""
    kopf = f"AMW-Benachrichtigung für {agent}: {len(zeilen)} neue Nachricht(en)" + (" – HALT GILT, nichts Neues anfangen" if halt else "")
    teile, ganz, aufgaben = [kopf], [], set()
    je = max(TEXT_MIN, TEXT_GESAMT // max(1, min(len(zeilen), 10)))
    for z in zeilen[:10]:
        teile.append(f"\n#{z['nachricht_id']} {vor}{z['von']} [{z['art']}] {z['kurz'][:ZEILE_MAX]}")
        text, voll = _kuerzen(z["text"] if "text" in z.keys() else "", je)
        if text:
            teile.append("\n".join("  " + x for x in text.splitlines()) + ("" if voll else f" … (ganz: amw lesen {z['nachricht_id']})"))
        if voll:
            ganz.append(z["nachricht_id"])
        aid = z["aufgabe_id"]
        if aid and aid not in aufgaben:
            aufgaben.add(aid)
            a = _aufgabe_kurz(con, aid)
            if a:
                teile.append("  " + a)
    if len(zeilen) > 10:
        teile.append(f"\n… und {len(zeilen) - 10} weitere (amw lesen)")
    neu = seit_halt(con, pid, agent, seit) if seit else []
    if neu:
        teile.append("\nSeit deinem letzten Halt neu:\n" + "\n".join("  " + x for x in neu))
    nummern = " ".join(str(z["nachricht_id"]) for z in zeilen[:10])
    teile.append(f"\nAbhaken: amw erledigt {nummern} · ganz lesen: amw lesen <Nr>")
    from . import nummern as nr_je_projekt          # A2344: A/TH/F/B/D als Nummer im Projekt (nur nummern=je_projekt)
    return nr_je_projekt.text(con, pid, "\n".join(teile)), ganz


def grobplan_nachholen(con):
    """A2419: ausstehenden Grob-Planer nach dem Konzept-Abschluss einmal anstoßen (grobplan.nachholen). Rückgabe: Texte."""
    from . import grobplan
    return grobplan.nachholen(con)


def weckzeile(agent, zeilen, halt, projekt=None):
    vor = f"[{projekt}] " if projekt else ""                # Entwickler-Kanal: aus welchem Projekt
    teile = [f"#{z['nachricht_id']} {vor}{z['von']} [{z['art']}] {z['kurz'][:ZEILE_MAX]}" for z in zeilen[:10]]
    if len(zeilen) > 10:
        teile.append(f"… und {len(zeilen) - 10} weitere")
    kopf = f"AMW-Benachrichtigung für {agent}: {len(zeilen)} neue Nachricht(en)"
    if halt:
        kopf += " – HALT GILT, nichts Neues anfangen"
    return kopf + "\n" + "\n".join(teile) + "\nLies mit `amw lesen` bzw. `amw lesen <Nr>` und arbeite sie ab."


def arbeitet_gerade(s, jetzt=None):
    """Ist die Sitzung mitten in einem Arbeitsschritt? Hook-Ereignis „arbeitet“ (seit dem Absenden bis zum Halt) und ein
    Lebenszeichen (Statusleiste, Tätigkeit oder das Ereignis selbst) jünger als ARBEITET_S. Ohne Hook-Ereignisse (Chat,
    Desktop-App): nein – dann wird wie bisher sofort geweckt."""
    if not s or s["ereignis"] != "arbeitet":
        return False
    zeiten = [_sekunden(x) for x in (s["status_utc"], s["letzter_puls_utc"], s["ereignis_utc"]) if x]
    return bool(zeiten) and (time.time() if jetzt is None else jetzt) - max(zeiten) < ARBEITET_S


def zurueckhalten(con, pid, agent, s, zeilen):
    """Eins nach dem anderen: Ein Auftrag zu einer anderen Aufgabe als dem laufenden Stück bleibt draußen – aber nur, solange
    die Sitzung wirklich arbeitet und das Stück auf nichts wartet. A1910 (21.11.: das Merge-OK für A1909 weckte CCamw zwei
    Stunden nicht, weil A1906 auf „läuft“ stand, er selbst aber frei war): Ist der Agent frei (arbeitet_gerade nein) oder hat
    sein Stück einen offenen Wartegrund, weckt der Auftrag. Ein Auftrag zu einer Aufgabe mit kleinerem Rang (früher in der
    Liste) als das laufende Stück weckt immer. Rückgabe: die Zeilen, die wecken dürfen."""
    from . import arbeitsliste
    x = arbeitsliste.laufend(con, pid, agent)
    if not x or not arbeitet_gerade(s):
        return zeilen
    if x.get("wartet_auf") or con.execute("SELECT 1 FROM wartegrund WHERE aufgabe_id = ? AND erledigt_utc IS NULL",
                                          (x["id"],)).fetchone():
        return zeilen

    def vorrang(aid):
        r = con.execute("SELECT rang FROM aufgabe WHERE id = ?", (aid,)).fetchone() if aid else None
        return bool(r and r["rang"] is not None and x["rang"] is not None and r["rang"] < x["rang"])
    return [z for z in zeilen if not (z["art"] == "auftrag" and z["aufgabe_id"] != x["id"] and not vorrang(z["aufgabe_id"]))]


def sofort(z):
    """Diese Nachricht weckt auch mitten in der Arbeit."""
    return z["art"] in SOFORT or z["von"] == kern.ENTWICKLER


def aktive_sitzung(con, pid, kennung):
    s = con.execute(
        "SELECT s.* FROM sitzung s JOIN agent g ON g.id = s.agent_id WHERE g.projekt_id = ? AND g.kennung = ?"
        " AND s.zustand = 'aktiv' AND s.schluessel_datei IS NOT NULL ORDER BY s.id DESC LIMIT 1", (pid, kennung)).fetchone()
    if s is None and kennung == db.produkt_entwickler():      # Entwickler-Kanal: seine Sitzung, egal in welchem Projekt
        s = con.execute(
            "SELECT s.* FROM sitzung s JOIN agent g ON g.id = s.agent_id WHERE g.kennung = ?"
            " AND s.zustand = 'aktiv' AND s.schluessel_datei IS NOT NULL ORDER BY s.id DESC LIMIT 1", (kennung,)).fetchone()
    return s


def lies_schluessel(sitzung):
    with open(sitzung["schluessel_datei"], encoding="utf-8") as f:
        d = json.load(f)
    if sitzung["claude_sitzung"] and d.get("sitzung") and d["sitzung"] != sitzung["claude_sitzung"]:
        raise pipe.ZustellFehler("Schlüssel-Datei gehört zu einer neueren Sitzung")
    return d["pipe"], d["schluessel"]


TAKT_MIN = 120            # Vorgabe; je Projekt: einstellungen {"takt_min": …}, 0 = aus


def takt_text(con, pid, lead, seit):
    """Kurze Zusammenfassung für den Lead seit dem letzten Takt – nur Zahlen und Nummern, Details per amw.
    „>=“: Zeitstempel sind sekundengenau; lieber ein Ereignis an der Grenze doppelt zählen als eins verlieren."""
    z = lambda sql, *p: con.execute(sql, (pid, *p)).fetchone()[0]
    neu_an_lead = z("SELECT count(*) FROM empfang e JOIN nachricht n ON n.id = e.nachricht_id WHERE n.projekt_id = ?"
                    " AND e.agent = ? AND n.zeit_utc >= ? AND n.art != 'takt'", lead, seit)
    beantwortet = con.execute("SELECT id FROM frage WHERE projekt_id = ? AND antwort_utc >= ? AND status = 'beantwortet'"
                              " ORDER BY id", (pid, seit)).fetchall()
    offen_entw = z("SELECT count(*) FROM frage WHERE projekt_id = ? AND an = 'entwickler' AND status = 'offen'"
                   " AND geparkt_utc IS NULL")
    fertig = z("SELECT count(*) FROM aufgabe WHERE projekt_id = ? AND fertig_utc >= ?", seit)
    laeufe = z("SELECT count(*) FROM lauf WHERE projekt_id = ? AND status = 'laeuft'")
    teile = [f"{neu_an_lead} neue Nachricht(en) an dich", f"{fertig} Aufgabe(n) abgeschlossen",
             f"{offen_entw} Frage(n) warten auf den Entwickler", f"{laeufe} Lauf/Läufe aktiv"]
    if beantwortet:
        teile.insert(0, "beantwortet: " + ", ".join(f"F{r[0]}" for r in beantwortet) + " → abarbeiten")
    return "Rhythmus seit " + seit[11:16] + " UTC: " + " · ".join(teile)


class Dienst:
    def __init__(self, con):
        self.con = con
        self.sperre_bis = {}      # (projekt_id, agent) → Zeitpunkt des nächsten Versuchs nach Fehlschlag
        self._luecken_zuletzt = 0.0
        self._buendel_zuletzt = 0.0
        self.buendel_faden = None   # A2523: die Bündel-Runde läuft in einem eigenen Faden
        self.ueberwachung = ueberwachung.Waechter(con)
        self.neustarter = steuerung.Neustarter(con)
        from . import gpu
        self.gpu = gpu.Wache(con)     # fremde GPU-Last: nur melden
        from . import platte
        self.platte = platte.Wache(con)   # Laufwerk wird knapp: nur melden
        from . import laufdienst
        self.laufdienst = laufdienst.Laufdienst(con)   # verwaiste Läufe rechnen, Spitzen messen (A1640/A1641)
        self.messung = None               # Ordnergrößen: eigener Faden, einmal am Tag
        self.sicherung = None             # A2369: Tagessicherung, eigener Faden
        self.seit = db.jetzt()    # Start des Dienstes (Infos wecken seit A1645 gar nicht mehr)

    def takt(self):
        """Regelmäßige Zusammenfassung an den Lead: je Projekt alle takt_min Minuten eine
        weckende Takt-Nachricht an jeden Lead mit lebender Sitzung. Im Halt nicht (weckt dann ohnehin nicht)."""
        jetzt = time.time()
        for p in self.con.execute("SELECT id, einstellungen FROM projekt").fetchall():
            try:
                minuten = float(json.loads(p["einstellungen"] or "{}").get("takt_min", TAKT_MIN))
            except ValueError:
                minuten = TAKT_MIN
            if minuten <= 0:
                continue
            for lead in self.con.execute("SELECT kennung FROM agent WHERE projekt_id = ? AND rolle = 'lead'", (p["id"],)):
                kennung = lead["kennung"]
                if not aktive_sitzung(self.con, p["id"], kennung) or still(self.con, p["id"], kennung):   # A2852
                    continue
                letzte = self.con.execute("SELECT max(n.zeit_utc) FROM nachricht n JOIN empfang e ON e.nachricht_id = n.id"
                                          " WHERE n.projekt_id = ? AND n.art = 'takt' AND e.agent = ?",
                                          (p["id"], kennung)).fetchone()[0]
                if letzte and jetzt - _sekunden(letzte) < minuten * 60:
                    continue
                seit = letzte or self.con.execute("SELECT min(gestartet_utc) FROM sitzung s JOIN agent g ON g.id = s.agent_id"
                                                  " WHERE g.projekt_id = ? AND g.kennung = ? AND s.zustand = 'aktiv'",
                                                  (p["id"], kennung)).fetchone()[0] or db.jetzt()
                kern.posten(self.con, p["id"], "AMW", kennung, "takt", takt_text(self.con, p["id"], kennung, seit))
                log.info("Rhythmus an %s", kennung)

    def ordner_messen(self):
        """Startet die Messung der Ordnergrößen in einem eigenen Faden mit eigener Verbindung, wenn sie fällig ist und
        gerade kein schwerer Lauf läuft (sie liest viel von der Platte). Läuft schon eine, passiert nichts."""
        import threading
        from . import platte, work_aufraeumen
        if (self.messung and self.messung.is_alive()) or not (platte.faellig(self.con) or platte.altlast_offen()
                                                              or any(work_aufraeumen.altlast_offen(p) for p, _ in work_aufraeumen.wurzeln(self.con))):
            return False
        pfad = self.con.execute("PRAGMA database_list").fetchone()[2]

        def lauf():
            con = db.verbinde(pfad)
            try:
                try:                                     # A2370: einmal je PC die Altlast der Läufe in %TEMP% (B2955)
                    platte.altlast_raeumen(con, log=log)
                except Exception as e:                   # noqa: BLE001 – die Messung geht trotzdem
                    log.warning("TEMP-Altlast: %s: %s", type(e).__name__, e)
                try:                                     # A2376: Arbeitsordner fertiger Pakete wegräumen (erste Runde: Altlast mit Liste)
                    work_aufraeumen.runde(con, log=log)
                except Exception as e:                   # noqa: BLE001 – die Messung geht trotzdem
                    log.warning("Arbeitsordner: %s: %s", type(e).__name__, e)
                log.info("Ordnergrößen: %d Ordner gemessen", platte.messen(con))
            except Exception as e:
                log.warning("Ordnergrößen: %s: %s", type(e).__name__, e)
            finally:
                con.close()
        self.messung = threading.Thread(target=lauf, name="ordner-messen", daemon=True)
        self.messung.start()
        return True

    def buendel_runde(self):
        """A2523 (CCamwTL #41481): die Bündel-Runde (Hand-Abschluss, Kandidaten, Anstoß) in einem eigenen Faden mit eigener Verbindung –
        sie rief jede Minute git für jedes Paket und hielt die Aufsicht 55–254 s auf. Läuft die vorige noch, fällt diese aus (nie zwei).
        Ihre Dauer steht in der mitschrift („buendel Runde … s“). Ohne Datei-Datenbank (Speicher): gleich hier. Rückgabe: gestartet?"""
        import threading
        if self.buendel_faden and self.buendel_faden.is_alive():
            mitschrift.zeile("buendel", "Runde läuft noch – diese fällt aus")
            return False
        pfad = self.con.execute("PRAGMA database_list").fetchone()[2]

        def lauf(con):
            from . import buendel_auslieferung
            t = time.time()
            try:
                for e in buendel_auslieferung.runde(con):
                    log.info("Bündel: %s", e)
            except Exception as e:
                log.warning("Bündel: %s: %s", type(e).__name__, e)
            finally:
                mitschrift.zeile("buendel", f"Runde {time.time() - t:.1f} s")

        if not pfad:
            lauf(self.con)
            return True

        def faden():
            con = db.verbinde(pfad)
            try:
                lauf(con)
            finally:
                con.close()
        self.buendel_faden = threading.Thread(target=faden, name="buendel-runde", daemon=True)
        self.buendel_faden.start()
        return True

    def tagessichern(self, jetzt=None):
        """A2369 (B2951): einmal am Tag ab 03:00 eine Sicherung der Datenbank samt Ablage, in einem eigenen Faden mit eigener
        Verbindung – nicht während eines schweren Laufs oder Bündel-Gesamtlaufs (dann beim nächsten Takt). 7 bleiben, ältere
        verschiebt platte.tagessichern in den Archiv-Ordner. Rückgabe: True, wenn eine gestartet wurde."""
        import threading
        from . import platte
        if (self.sicherung and self.sicherung.is_alive()) or platte.tages_faellig(self.con, jetzt) is not True:
            return False
        pfad = self.con.execute("PRAGMA database_list").fetchone()[2]

        def lauf():
            con = db.verbinde(pfad)
            try:
                erg = platte.tagessichern(con)
                log.info("Tagessicherung: %s (%d ins Archiv)%s", erg["sicherung"], len(erg["archiviert"]),
                         f" – {erg['warnung']}" if erg["warnung"] else "")
            except Exception as e:
                log.warning("Tagessicherung: %s: %s", type(e).__name__, e)
            finally:
                con.close()
        self.sicherung = threading.Thread(target=lauf, name="tagessicherung", daemon=True)
        self.sicherung.start()
        return True

    def zustellen(self):
        offen = self.con.execute(
            "SELECT e.nachricht_id, e.agent, n.projekt_id, n.von, n.art, n.kurz, n.text, n.aufgabe_id FROM empfang e"
            " JOIN nachricht n ON n.id = e.nachricht_id JOIN nachricht_art k ON k.art = n.art"
            " WHERE e.status = 'offen' AND e.geweckt_utc IS NULL AND " + kern.WECKT_SQL + " ORDER BY n.id").fetchall()
        gruppen = {}
        for z in offen:
            gruppen.setdefault((z["projekt_id"], z["agent"]), []).append(z)
        geweckt = 0
        for (pid, agent), zeilen in gruppen.items():
            if self.sperre_bis.get((pid, agent), 0) > time.time():
                continue
            halt = still(self.con, pid, agent)              # A2852: Wochenlimit-Halt und Pause stillen auch den Lead
            if halt:
                an_den_menschen(self.con, pid, agent, zeilen)
                zeilen = [z for z in zeilen if z["art"] in NUR_IM_HALT]
                if not zeilen:
                    continue
            from . import herausnehmen                     # A2095: nur noch zu seinem laufenden Stück; alles andere wartet bis zum Freigeben
            zeilen = [z for z in zeilen if herausnehmen.darf_wecken(self.con, pid, agent, z["aufgabe_id"], z["art"])]
            if not zeilen:
                continue
            s = aktive_sitzung(self.con, pid, agent)
            if not s:
                continue                                   # nicht gestartet: bleibt offen bis zur Anmeldung
            zeilen = zurueckhalten(self.con, pid, agent, s, zeilen)
            if not zeilen:
                continue
            if arbeitet_gerade(s) and not any(sofort(z) for z in zeilen):
                continue                                   # arbeitet gerade: kommt gesammelt beim nächsten Halt (A1645)
            try:
                p, k = lies_schluessel(s)
                fremd = agent == db.produkt_entwickler() and not self.con.execute(
                    "SELECT 1 FROM agent WHERE id = ? AND projekt_id = ?", (s["agent_id"], pid)).fetchone()
                seit = self.con.execute("SELECT max(geweckt_utc) FROM empfang e JOIN nachricht n ON n.id = e.nachricht_id"
                                        " WHERE e.agent = ? AND n.projekt_id = ?", (agent, pid)).fetchone()[0] or s["gestartet_utc"]
                text, ganz = weckruf(self.con, pid, agent, zeilen, halt, db.projekt_name(self.con, pid) if fremd else None, seit)
                pipe.senden(p, k, text)
                mitschrift.zeile("wecken", agent, " ".join(f"#{z['nachricht_id']}" for z in zeilen[:10]),   # A2390
                                 "Halt" if halt else None)
            except (OSError, ValueError, KeyError, pipe.ZustellFehler) as e:
                log.warning("Wecken %s fehlgeschlagen: %s", agent, e)
                self.sperre_bis[(pid, agent)] = time.time() + AUFSICHT_S
                self.pruefe_sitzung(s)
                continue
            t = db.jetzt()
            with db.schreiben(self.con):
                for z in zeilen:
                    self.con.execute("UPDATE empfang SET geweckt_utc = ? WHERE nachricht_id = ? AND agent = ?",
                                     (t, z["nachricht_id"], agent))
                for n in ganz:                             # stand ganz im Weckruf: gilt als gelesen (Gesendet › gelesen)
                    self.con.execute("UPDATE empfang SET status = 'gelesen', gelesen_utc = ? WHERE nachricht_id = ? AND agent = ?"
                                     " AND status = 'offen'", (t, n, agent))
            self.sperre_bis.pop((pid, agent), None)
            log.info("%s benachrichtigt: %s", agent, ", ".join(f"#{z['nachricht_id']}" for z in zeilen))
            geweckt += 1
        return geweckt

    def nachwecken(self, jetzt=None):
        """A1897 (c): Der Lead wurde zu einer Nachricht geweckt, sie ist nach NACHWECKEN_S noch ungelesen, und er hat seit dem
        Weckruf nichts gesendet → einmal nachwecken (höchstens einmal je Nachricht, plan_ereignis „nachgeweckt“). Nur aus den
        Daten; geweckt_utc bleibt der erste Weckruf. Wie beim Zustellen: nicht im Halt (außer stopp/freigabe), nicht ohne
        lebende Sitzung, nicht während er gerade arbeitet. Rückgabe: Texte fürs Protokoll.
        A2147 (TH157 Ausfälle): ebenso ein Agent mit laufendem Paket – aber gar nicht im Halt oder in der Pause. Bleibt er danach
        still, gibt verteilen.still sein Paket nach ausfall_min in den Pool."""
        from . import pause, verteilen
        jetzt = jetzt or time.time()
        grenze = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(jetzt - NACHWECKEN_S))
        aus = []
        wer = []
        for pr in self.con.execute("SELECT id FROM projekt").fetchall():
            pid, lead = pr["id"], kern.lead(self.con, pr["id"])
            if lead:
                wer.append((pid, lead, True))
            if not pause._letzte(self.con, pid):
                wer += [(pid, k, False) for k in sorted({a["agent"] for a in verteilen._laufende(self.con, pid)} - {lead, kern.ENTWICKLER})
                        if not kern.halt_gilt(self.con, pid, k)]
        for pid, lead, ist_lead in wer:                       # lead: hier der, der geweckt wurde
            zeilen = self.con.execute(
                "SELECT e.nachricht_id, e.agent, n.projekt_id, n.von, n.art, n.kurz, n.text, n.aufgabe_id, e.geweckt_utc FROM empfang e"
                " JOIN nachricht n ON n.id = e.nachricht_id JOIN nachricht_art k ON k.art = n.art"
                " WHERE e.agent = ? AND n.projekt_id = ? AND " + ("e.status = 'offen'" if ist_lead else verteilen.UNGELESEN_SQL) +
                " AND e.geweckt_utc IS NOT NULL AND e.geweckt_utc <= ?"
                " AND " + kern.WECKT_SQL +
                " AND NOT EXISTS (SELECT 1 FROM nachricht x WHERE x.projekt_id = n.projekt_id AND x.von = e.agent AND x.zeit_utc > e.geweckt_utc)"
                " AND NOT EXISTS (SELECT 1 FROM plan_ereignis p WHERE p.projekt_id = n.projekt_id AND p.art = 'nachgeweckt'"
                "   AND p.text = CAST(n.id AS TEXT)) ORDER BY n.id", (lead, pid, grenze)).fetchall()
            if not zeilen or self.sperre_bis.get((pid, lead), 0) > jetzt:
                continue
            halt = still(self.con, pid, lead)               # A2852
            if halt:
                zeilen = [z for z in zeilen if z["art"] in NUR_IM_HALT]
            s = aktive_sitzung(self.con, pid, lead)
            if s and not ist_lead:                            # A2147: hat er seit dem Weckruf reagiert, ist er nicht still
                zeilen = [z for z in zeilen if not verteilen.reagiert(s, z["geweckt_utc"])]
            if not zeilen or not s or arbeitet_gerade(s, jetzt):
                continue
            try:
                p, k = lies_schluessel(s)
                text, _ = weckruf(self.con, pid, lead, zeilen, halt)
                pipe.senden(p, k, "Nachgeweckt – seit dem Weckruf vor über 10 min still:\n" + text)
                mitschrift.zeile("wecken", lead, "nachgeweckt", " ".join(f"#{z['nachricht_id']}" for z in zeilen[:10]))   # A2390
            except (OSError, ValueError, KeyError, pipe.ZustellFehler) as f:
                log.warning("Nachwecken %s fehlgeschlagen: %s", lead, f)
                self.sperre_bis[(pid, lead)] = jetzt + AUFSICHT_S
                continue
            with db.schreiben(self.con):
                for z in zeilen:
                    db.einfuegen(self.con, "plan_ereignis", projekt_id=pid, zeit_utc=db.jetzt(), von="AMW", art="nachgeweckt",
                                 aufgabe_id=z["aufgabe_id"], text=str(z["nachricht_id"]))
            aus.append(f"{lead}: " + ", ".join(f"#{z['nachricht_id']}" for z in zeilen))
        return aus

    def pruefe_ruhend(self, s):
        """Ruhende Sitzung: lebt ihr Postfach noch (Fenster offen, Claude wartet), bleibt sie; sonst beendet. Kein Puls."""
        try:
            p, _ = lies_schluessel(s)
            lebend = pipe.lebt(p)
        except (OSError, ValueError, KeyError, pipe.ZustellFehler):
            lebend = False
        if not lebend:
            with db.schreiben(self.con):
                self.con.execute("UPDATE sitzung SET zustand = 'beendet', beendet_utc = ? WHERE id = ? AND zustand = 'ruht'",
                                 (db.jetzt(), s["id"]))
            log.info("Ruhende Sitzung %s beendet (Prozess weg)", s["id"])
        return lebend

    def pruefe_sitzung(self, s):
        try:
            p, _ = lies_schluessel(s)
            lebend = pipe.lebt(p)
        except (OSError, ValueError, KeyError, pipe.ZustellFehler):
            lebend = False
        t = db.jetzt()
        with db.schreiben(self.con):
            if lebend:
                self.con.execute("UPDATE sitzung SET letzter_puls_utc = ? WHERE id = ?", (t, s["id"]))
            else:
                self.con.execute("UPDATE sitzung SET zustand = 'beendet', beendet_utc = ? WHERE id = ?", (t, s["id"]))
                log.info("Sitzung %s beendet (Pipe weg)", s["id"])
        return lebend

    def aufsicht(self):
        # A1965: auch abgemeldete Sitzungen („ruht“) mit eigenem Postfach – ist ihr Prozess weg, sind sie beendet (sonst bliebe die
        # Kachel auf „läuft“ und „Starten“ grau, obwohl nichts mehr läuft)
        for s in self.con.execute("SELECT * FROM sitzung WHERE zustand = 'ruht' AND schluessel_datei IS NOT NULL").fetchall():
            self.pruefe_ruhend(s)
        for s in self.con.execute("SELECT * FROM sitzung WHERE zustand = 'aktiv'").fetchall():
            if s["schluessel_datei"] is None:            # Brücken-Sitzung (TL): kein Postfach, lebt vom Puls
                grenze = self.con.execute("SELECT puls_grenze_s FROM agent WHERE id = ?", (s["agent_id"],)).fetchone()[0]
                if time.time() - _sekunden(s["letzter_puls_utc"] or s["gestartet_utc"]) > (grenze or 10800):
                    with db.schreiben(self.con):
                        self.con.execute("UPDATE sitzung SET zustand = 'beendet', beendet_utc = ? WHERE id = ?",
                                         (db.jetzt(), s["id"]))
                    log.info("Sitzung über den Dateiaustausch %s beendet (kein Puls)", s["id"])
                continue
            self.pruefe_sitzung(s)
        try:                                                                 # Schirm: zu, sobald der Entwickler da ist
            for e in schirm.pruefen(self.con):
                log.info("Bildschirm: %s", e)
        except Exception as e:
            log.warning("Bildschirm: %s: %s", type(e).__name__, e)
        try:                                                                 # A1759: Dauerlauf hält seine Grenze?
            for lid, grund in betrieb.dauerlauf_pruefen(self.con):
                log.info("Dauerlauf L%s: %s", lid, grund)
        except Exception as e:
            log.warning("Dauerlauf: %s: %s", type(e).__name__, e)
        try:                                                                 # A1742: Meilenstein mit allen Aufgaben fertig
            from . import planautomatik
            for bid, was in planautomatik.meilensteine(self.con):
                log.info("Meilenstein %s: %s", bid, was)
        except Exception as e:
            log.warning("Meilensteine: %s: %s", type(e).__name__, e)
        try:                                                                 # A2867: Richtlinien – heutigen Wortlaut selbst übernehmen
            from . import richtlinien_db
            for pid, n in richtlinien_db.runde(self.con).items():
                log.info("Richtlinien: Projekt %s – %s neu angelegt", pid, n)
        except Exception as e:
            log.warning("Richtlinien: %s: %s", type(e).__name__, e)
        try:                                                                 # A3009 (TH200 J1): Meilenstein-Status auf den Sollwert
            from . import status_abgleich                                    # korrigiert, je Korrektur bogen_status_abgleich + Log-Zeile
            for d in status_abgleich.runde(self.con):
                if d.get("fehler"):                                          # ein Fehler hält die Runde nicht an
                    log.warning("Meilenstein-Status: Projekt %s M%s %s → %s – nicht korrigiert: %s", d["projekt"], d["nr"], d["alt"],
                                d["soll"], d["fehler"])
                else:
                    log.info("Meilenstein-Status: Projekt %s M%s %s → %s (%s) – korrigiert", d["projekt"], d["nr"], d["alt"], d["soll"],
                             d["grund"][:80])
        except Exception as e:
            log.warning("Meilenstein-Status: %s: %s", type(e).__name__, e)
        try:                                                                 # A3049 (TH200 D): Thema durch Beschluss veraltet →
            from . import thema_veraltet                                     # eine Aufgabe an den Pfleger (A3048)
            for p in self.con.execute("SELECT id FROM projekt").fetchall():
                aus = thema_veraltet.runde(self.con, p["id"])
                for was, liste in (("angelegt", aus["neu"]), ("erledigt", aus["erledigt"])):
                    for tid, aid in liste:
                        log.info("Thema veraltet: Projekt %s TH%s – Aufgabe A%s %s", p["id"], tid, aid, was)
        except Exception as e:
            log.warning("Thema veraltet: %s: %s", type(e).__name__, e)
        try:                                                                 # A2419: Grob-Planer nach Konzept-Abschluss nachholen
            for z in grobplan_nachholen(self.con):
                log.info("Grobplanung: %s", z)
        except Exception as e:
            log.warning("Grobplanung: %s: %s", type(e).__name__, e)
        try:                                                                 # A2031: rollende Feinplanung des nächsten Meilensteins
            from . import feinplanung
            for bid, was in feinplanung.runde(self.con):
                log.info("Feinplanung Meilenstein %s: %s", bid, was)
        except Exception as e:
            log.warning("Feinplanung: %s: %s", type(e).__name__, e)
        try:                                                                 # A2062 (b): Bestand als Grobplan Fassung 0 übernehmen
            from . import grobplan
            for e in grobplan.uebernahme_runde(self.con):
                log.info("Grobplan: %s", e)
        except Exception as e:
            log.warning("Grobplan-Übernahme: %s: %s", type(e).__name__, e)
        try:                                                                 # A2042: Pause mit abgelaufenem Ende aufheben
            from . import pause
            for pid, was in pause.runde(self.con):
                log.info("Projekt %s: %s", pid, was)
        except Exception as e:
            log.warning("Pause: %s: %s", type(e).__name__, e)
        try:                                                                 # A2004: Anteil p unter dem Ziel → Lead, einmal je Tag
            from . import messung
            for e in messung.p_quote_runde(self.con):
                log.info("Anteil p: %s", e)
        except Exception as e:
            log.warning("Anteil p: %s: %s", type(e).__name__, e)
        try:                                                                 # A1747: Lauf ohne --schirm mit Fenster → melden
            from . import fenster
            for lid, programm in fenster.pruefen(self.con):
                log.info("Fenster ohne --schirm: L%s (%s)", lid, programm)
        except Exception as e:
            log.warning("Fenster: %s: %s", type(e).__name__, e)
        for lid in betrieb.warteschlange(self.con):                         # eine Warteschlange je Rechner, über alle Projekte
            log.info("Warteschlange: L%s freigegeben", lid)
        try:                                                                 # A1874: startklare p-Pakete selbst starten
            from . import disponent
            for e in disponent.runde(self.con):
                log.info("Disponent: %s", e)
                mitschrift.zeile("verteilen", e)                        # A2390
        except Exception as e:
            log.warning("Disponent: %s: %s", type(e).__name__, e)
        try:                                                                 # Warte-Prozess weg → der Dienst rechnet (A1640)
            for e in self.laufdienst.runde():
                log.info("Laufdienst: %s", e)
        except Exception as e:
            log.warning("Laufdienst: %s: %s", type(e).__name__, e)
        try:                                                                 # A2307: Gegenleser-Prozess weggefallen → einmal neu
            from . import gegenlesen
            for e in gegenlesen.waechter(self.con):
                log.info("Gegenlesen: %s", e)
        except Exception as e:
            log.warning("Gegenlesen: %s: %s", type(e).__name__, e)
        try:                                                                 # Vorrang-Lauf wartet zu lange → Mensch
            for e in betrieb.vorrang_meldungen(self.con):
                log.info("Vorrang: %s", e)
        except Exception as e:
            log.warning("Vorrang: %s: %s", type(e).__name__, e)
        statusline.uebernehmen(self.con)                                     # Kontext, Grenzen, Kosten je Sitzung
        try:                                                                 # „Sichern & beenden“: abgemeldet oder Frist um
            for e in steuerung.ende_pruefen(self.con):
                log.info("Sichern & beenden: %s", e)
        except Exception as e:
            log.warning("Sichern & beenden: %s: %s", type(e).__name__, e)
        try:                                                                 # A1881: gestartet, meldet sich nicht an
            for e in steuerung.anmeldung_pruefen(self.con):
                log.info("Anmeldung: %s", e)
        except Exception as e:
            log.warning("Anmeldung: %s: %s", type(e).__name__, e)
        try:                                                                 # abgestürzte Agenten fortsetzen (Profil)
            for e in self.neustarter.runde():
                log.info("Neustart: %s", e)
        except Exception as e:
            log.warning("Neustart: %s: %s", type(e).__name__, e)
        for e in self.ueberwachung.runde():                                  # Projekt-Server, Stillstand
            log.info("Überwachung: %s", e)
        try:                                                                 # A1888: Halt beim Wochenlimit
            from . import limithalt
            for e in limithalt.runde(self.con):
                log.info("Wochenlimit-Halt: %s", e)
        except Exception as e:
            log.warning("Wochenlimit-Halt: %s: %s", type(e).__name__, e)
        try:                                                                 # A2096: Prüfpunkte (A2566/A2669: Handordnung und
            from . import zwischenpruefung                                   # „früher/später“ sind Ablauf-Ordnung, enden nur durch Verwerfen)
            for (pid_,) in self.con.execute("SELECT id FROM projekt").fetchall():
                for e in zwischenpruefung.nachziehen(self.con, pid_):
                    log.info("Reihenfolge: %s", e)
        except Exception as e:
            log.warning("Reihenfolge: %s: %s", type(e).__name__, e)
        try:                                                                 # A1938 (K2): Fertig-Quellen und Prüfquellen
            from . import fertigquelle
            for e in fertigquelle.runde(self.con):
                log.info("Fertig-Quelle: %s", e)
        except Exception as e:
            log.warning("Fertig-Quelle: %s: %s", type(e).__name__, e)
        try:                                                                 # A1945 (K10): Frist der Fragen an den Menschen
            from . import fragentopf
            for e in fragentopf.runde(self.con):
                log.info("Fragen-Topf: %s", e)
        except Exception as e:
            log.warning("Fragen-Topf: %s: %s", type(e).__name__, e)
        try:                                                                 # A1929: tägliche Sicherung – eigener Faden (P408)
            from . import sicherung
            sicherung.im_hintergrund(self.con.execute("PRAGMA database_list").fetchone()[2])
        except Exception as e:
            log.warning("Sicherung: %s: %s", type(e).__name__, e)
        try:                                                                 # A2054: Prüfung C für Fenster-Pakete (eigener Faden)
            from . import fensterpruefung
            for e in fensterpruefung.runde(self.con) + fensterpruefung.bericht_runde(self.con):
                log.info("Fenster-Prüfung: %s", e)
        except Exception as e:
            log.warning("Fenster-Prüfung: %s: %s", type(e).__name__, e)
        try:                                                                 # A1927: Ausfall zurück, freie Agenten bekommen Arbeit
            from . import verteilen
            for e in verteilen.runde(self.con):
                log.info("Verteilen: %s", e)
        except Exception as e:
            log.warning("Verteilen: %s: %s", type(e).__name__, e)
        try:                                                                 # A1997: Warten auf einen Agenten ohne Nachricht
            from . import warten_agent
            for e in warten_agent.runde(self.con):
                log.info("Warten auf Agent: %s", e)
        except Exception as e:
            log.warning("Warten auf Agent: %s: %s", type(e).__name__, e)
        try:                                                                 # frei, obwohl Arbeit da ist
            for e in wartegrund.leerlauf(self.con):
                log.info("Leerlauf: %s", e)
        except Exception as e:
            log.warning("Leerlauf: %s: %s", type(e).__name__, e)
        try:                                                                 # A2533: Tätigkeit nennt ein fertiges Paket → einmal fragen
            from . import leitstand_amw
            for e in leitstand_amw.taetigkeit_fertig_fragen(self.con):
                log.info("Tätigkeit: %s", e)
        except Exception as e:
            log.warning("Tätigkeit fertig: %s: %s", type(e).__name__, e)
        try:                                                                 # A2533: Lauf wartet auf den Bildschirm → Frage unter Für dich
            from . import menschfrage
            for p in self.con.execute("SELECT id FROM projekt").fetchall():
                for f in menschfrage.bildschirm_fragen(self.con, p["id"]):
                    log.info("Bildschirm: Frage F%s", f)
                for f in menschfrage.text_nachholen(self.con, p["id"]):            # A2710: heutige Text-Antwort, die verworfen wurde
                    log.info("Text-Antwort nachgeholt: F%s", f)
        except Exception as e:
            log.warning("Bildschirm-Frage: %s: %s", type(e).__name__, e)
        try:                                                                 # A2734: Ziel erreicht → einmal Push
            from . import projektzustand
            for t in projektzustand.push_runde(self.con):
                log.info("Push: %s", t)
        except Exception as e:
            log.warning("Ziel-Push: %s: %s", type(e).__name__, e)
        try:                                                                 # Testbuild-Frist ohne Meldung → Lead
            from . import termine
            for p in self.con.execute("SELECT id FROM projekt").fetchall():
                for e in termine.runde(self.con, p["id"]):
                    log.info("Termin: %s", e)
        except Exception as e:
            log.warning("Termin: %s: %s", type(e).__name__, e)
        try:                                                                 # A2672 Punkt 10: was von selbst wegfällt, löst die AMW
            from . import stillstand
            for p in self.con.execute("SELECT id FROM projekt").fetchall():
                for e in stillstand.runde(self.con, p["id"]):
                    log.info("Selbst gelöst: %s", e)
        except Exception as e:
            log.warning("Selbst gelöst: %s: %s", type(e).__name__, e)
        try:                                                                 # A2679: nach dem Abschluss-Ja veröffentlichen (einmal)
            from . import veroeffentlichung
            for p in self.con.execute("SELECT id FROM projekt").fetchall():
                for e in veroeffentlichung.runde(self.con, p["id"]):
                    log.info("Veröffentlichung: %s", e)
        except Exception as e:
            log.warning("Veröffentlichung: %s: %s", type(e).__name__, e)
        if time.time() - self._buendel_zuletzt >= BUENDEL_S:              # A2123: Bündel ohne Agent; A2465: jede Minute, eigener Takt
            self._buendel_zuletzt = time.time()
            self.buendel_runde()                                             # A2523: eigener Faden – die Aufsicht wartet nie auf git
        try:                                                                 # A1947: Lücken Thema ↔ Paket → Lead (je Lücke einmal)
            if time.time() - self._luecken_zuletzt >= LUECKEN_S:
                self._luecken_zuletzt = time.time()
                from . import themen
                for p in self.con.execute("SELECT id FROM projekt").fetchall():
                    for e in themen.luecken_melden(self.con, p["id"]):
                        log.info("Lücken: %s", e)
                from . import tore                                           # K7 (A1944): Abschlussberichte, Prognose, Tore
                for p in self.con.execute("SELECT id FROM projekt").fetchall():
                    try:
                        for e in tore.runde(self.con, p["id"]):
                            log.info("Tore: %s", e)
                    except Exception as e:
                        log.warning("Tore P%s: %s: %s", p["id"], type(e).__name__, e)
                    try:                                                     # A2590 (A2169): Reste älter als 24 h → einmal an den Lead
                        from . import betrieb as _betrieb
                        for e in _betrieb.reste_alt(self.con, p["id"]):
                            log.info("Reste: %s", e)
                    except Exception as e:
                        log.warning("Reste: %s: %s", type(e).__name__, e)
                    try:                                                     # A2431: fehlt einem Projekt, was ein Bündel braucht → Für dich
                        from . import buendel
                        if p["id"] == self.con.execute("SELECT min(id) FROM projekt").fetchone()[0]:
                            for e in buendel.auslieferung_runde(self.con):
                                log.info("Auslieferung: %s", e)
                    except Exception as e:
                        log.warning("Auslieferung: %s: %s", type(e).__name__, e)
                    try:                                                     # A2463: Fehlerweg – Frist ohne Entscheidung → zurücknehmen
                        from . import zurueckrollen
                        if p["id"] == self.con.execute("SELECT min(id) FROM projekt").fetchone()[0]:
                            for e in zurueckrollen.runde(self.con):
                                log.info("Fehlerweg: %s", e)
                    except Exception as e:
                        log.warning("Fehlerweg: %s: %s", type(e).__name__, e)
                    try:                                                     # A2681: Abschlussprüfung und Feinplan, die an der Tagesgrenze warteten
                        from . import abschluss, feinplanung
                        for e in abschluss.nachholen(self.con, p["id"]) + feinplanung.nachholen(self.con, p["id"]):
                            log.info("Planer: %s", e)
                    except Exception as e:
                        log.warning("Planer P%s: %s: %s", p["id"], type(e).__name__, e)
                    try:                                                     # Frist-Weg: hängende Abnahme nach Ablauf → Frage an den Menschen
                        from . import abnahme_frist
                        for fid in abnahme_frist.runde(self.con, p["id"]):
                            log.info("Abnahme-Frist: Frage F%s", fid)
                    except Exception as e:
                        log.warning("Abnahme-Frist P%s: %s: %s", p["id"], type(e).__name__, e)
                    try:                                                     # A2046: Schätzung gegen Ist je fertigem Paket
                        from . import prognosemessung
                        for e in prognosemessung.runde(self.con, p["id"]):
                            log.info("Prognose: %s", e)
                    except Exception as e:
                        log.warning("Prognose P%s: %s: %s", p["id"], type(e).__name__, e)
        except Exception as e:
            log.warning("Lücken: %s: %s", type(e).__name__, e)
        try:                                                                 # Grafikkarte belegt ohne Lauf → Leads
            for e in self.gpu.runde():
                log.info("GPU: %s", e)
        except Exception as e:
            log.warning("GPU: %s: %s", type(e).__name__, e)
        try:                                                                 # Laufwerk wird knapp → Leads und Mensch
            for e in self.platte.runde():
                log.info("Laufwerk: %s", e)
        except Exception as e:
            log.warning("Laufwerk: %s: %s", type(e).__name__, e)
        try:                                                                 # Meldungen mit erfülltem Bezug (bis)
            for nid, grund in kern.bezuege_erledigen(self.con):
                log.info("Erledigt von selbst: #%s (%s)", nid, grund)
        except Exception as e:
            log.warning("Bezug: %s: %s", type(e).__name__, e)
        try:                                                                 # liegt beim Federführenden → Lead
            for p in self.con.execute("SELECT id FROM projekt").fetchall():
                for nid in kern.eskalieren(self.con, p["id"]):
                    log.info("Eskalation: #%s an den Lead", nid)
        except Exception as e:
            log.warning("Eskalation: %s: %s", type(e).__name__, e)
        try:                                                                 # Push aufs Handy (eigene Fehler nie störend)
            for p in self.con.execute("SELECT id FROM projekt").fetchall():
                for e in push.runde(self.con, p["id"]):
                    log.info("Push: %s", e)
        except Exception as e:
            log.warning("Push: %s: %s", type(e).__name__, e)


def _sekunden(utc):
    return db.utc_sek(utc)


def einrichten_log():
    ordner = os.path.dirname(db.db_pfad())
    os.makedirs(ordner, exist_ok=True)
    h = logging.handlers.RotatingFileHandler(os.path.join(ordner, "dienst.log"), maxBytes=1_000_000,
                                             backupCount=3, encoding="utf-8")
    h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    oben = logging.getLogger("amw")                   # auch Brücke und Abgleich (amw.bruecke, amw.abgleich) ins Log
    oben.addHandler(h)
    oben.setLevel(logging.INFO)
    if sys.stderr:
        oben.addHandler(logging.StreamHandler())


def einzige_instanz():
    """Hält eine Sperre auf daten/dienst.lock, solange der Prozess lebt. None = läuft schon."""
    import msvcrt
    f = open(os.path.join(os.path.dirname(db.db_pfad()), "dienst.lock"), "a+")
    try:
        msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
    except OSError:
        f.close()
        return None
    return f


def dienst_projekt(con):
    """Wohin PC-weite Meldungen des Dienstes gehen: ins Projekt „AMW“, sonst ins erste Projekt (TL 14.11.: nie in ein
    fremdes Projekt, wenn es AMW gibt)."""
    p = con.execute("SELECT id FROM projekt WHERE name = 'AMW' COLLATE NOCASE").fetchone() or         con.execute("SELECT id FROM projekt ORDER BY id LIMIT 1").fetchone()
    return p["id"] if p else None


def ausfall_melden(melden=None):
    """A1877 (a): War der Dienst vor diesem Start lange weg (Absturz, beendet, PC aus)? Dann einmal Meldung + Push an den
    Menschen. Maß: Alter der Herzschlag-Datei (der Aufpasser schreibt sie alle AUFPASSER_S s). Rückgabe: Text oder None."""
    from . import herzschlag
    try:
        weg = herzschlag.still_seit()
        if weg is None or weg <= 3 * herzschlag.AUFPASSER_S + 60:
            return None
        text = f"war {round(weg / 60)} min weg (letztes Lebenszeichen vor diesem Start) – jetzt wieder an"
        (melden or aufpasser_melden)(text, "hauptschleife")
        return text
    except Exception:                             # nie den Start aufhalten
        log.exception("Ausfall-Meldung")
        return None


def aufpasser_melden(text, teil=None):
    """Der Aufpasser (A1655) meldet einen stillen Strang einmal je Vorfall dem Menschen – im Projekt AMW, eigene Verbindung
    (er läuft in seinem eigenen Faden). Steht die Hauptschleife, verschickt niemand mehr Pushs – dann schickt er ihn selbst."""
    con = db.verbinde()
    try:
        pid = dienst_projekt(con)
        if pid:
            with db.schreiben(con):
                kern._posten(con, pid, "AMW", kern.ENTWICKLER, "info", f"Dienst: {text}")        # A2108: nur wissen
    finally:
        con.close()
    if teil == "hauptschleife":
        from . import push
        try:
            cfg = push.laden()
            if cfg["an"]:
                for anbieter, fehler in push.senden(cfg, "AMW: Dienst steht", text, 5, push._link(cfg, "betrieb")).items():
                    if fehler:
                        log.warning("Aufpasser: Push über %s fehlgeschlagen: %s", anbieter, fehler)
        except Exception as x:                       # noqa: BLE001 – der Aufpasser bleibt am Leben
            log.warning("Aufpasser: Push nicht möglich: %s", x)


def main(argv=None):
    p = argparse.ArgumentParser(prog="amw-dienst")
    p.add_argument("--einmal", action="store_true", help="ein Durchgang (Test)")
    p.add_argument("--takt", type=float, default=1.0)
    p.add_argument("--port", type=int, default=None, help="Workbench-Oberfläche auf 127.0.0.1 (Vorgabe: Einstellung „port“)")
    p.add_argument("--ohne-web", action="store_true")
    a = p.parse_args(argv)
    global AUFSICHT_S
    from . import einstellungen                      # Zahnrad: Einstellungen dieses PCs (wirken beim Start)
    e = einstellungen.laden()
    AUFSICHT_S = e["aufsicht_s"]
    # die Einstellung geht vor dem Startparameter der geplanten Aufgabe (die immer --port 8780 mitgibt)
    port = e["port"] if "port" in einstellungen._datei() or a.port is None else a.port
    einrichten_log()
    sperre = einzige_instanz()
    if sperre is None:
        log.info("Dienst läuft schon – Ende")
        return 0
    while not os.path.exists(db.db_pfad()):        # vor der Übernahme: warten statt abstürzen
        if a.einmal:
            log.error("Datenbank %s fehlt", db.db_pfad())
            return 1
        log.warning("Datenbank %s fehlt – warte (amw einrichten)", db.db_pfad())
        time.sleep(AUFSICHT_S)
    try:
        con = db.verbinde()
    except db.LiveSchutz as e:                        # A1862 (P252): fremder Code hebt die Datenbank nicht auf sein Schema
        log.error("Dienst startet nicht: %s", e)
        return 2
    if con.fremd:                                     # A1862 (P252): ein Dienst aus einem anderen Ordner übernimmt den Vermerk nie
        log.error("Dienst startet nicht: %s", db._schutz_meldung(con, "als Dienst übernehmen"))
        con.close()
        return 2
    d = Dienst(con)
    log.info("Dienst gestartet (PID %s, %s)", os.getpid(), db.db_pfad())
    db.vermerken(db.db_pfad())                    # A1862: nur Code aus diesem Ordner migriert/beschreibt diese Datenbank
    ausfall_melden()                              # A1877 (a): vor dem ersten Herzschlag dieses Starts
    try:                                                  # F5336 B: frühere Programmnamen aus dem Bildschirm-Verlauf
        if (n := schirm.programmnamen_entfernen(con)):
            log.info("Bildschirm-Verlauf: Programmname aus %s Wechseln entfernt", n)
    except Exception:                                     # nie den Start aufhalten
        log.exception("Bildschirm-Verlauf")
    if not (a.einmal or a.ohne_web):
        from . import workbench
        try:
            srv = workbench.starten(port)
            netz = workbench.heimnetz()                   # A1703: die tatsächliche Adresse – mit Heimnetz lauscht sie auf allen
            log.info("Workbench: http://%s:%s/%s", srv.server_address[0], port, f" (Heimnetz {netz} erlaubt)" if netz else "")
        except OSError as x:                         # Port belegt – Wecker läuft trotzdem
            log.error("Workbench nicht gestartet (Port %s): %s", port, x)
        from . import abgleich, herzschlag            # Fäden als Stränge: der Aufpasser ersetzt einen, der still steht (A1655)
        abgleich.HOCH_S, abgleich.PULS_S, abgleich.EINGANG_S = e["abgleich_hoch_s"], e["abgleich_puls_s"], e["abgleich_eingang_s"]
        if abgleich.speicher_aus_zugang() is not None:   # Stufe 2: nur mit "abgleich": true in turso.json
            herzschlag.strang("synchronisierung", abgleich.schleife)
            log.info("Synchronisierung mit dem Online-Speicher an")
        from . import ki                              # lokale KIs: Aufträge ausführen, wenn ihr Lauf dran ist
        herzschlag.strang("ki", ki.arbeiten, ersetzbar=False)
        log.info("KI-Arbeiter an")
        from . import bruecke                         # Lesekopie + Befehlsdateien für den TL (FUSE, kein WAL)
        if e["bruecke_an"]:
            bruecke.KOPIE_S, bruecke.VON = e["bruecke_kopie_s"], e["bruecke_absender"]
            bruecke.LESEKOPIE = bool(e.get("bruecke_lesekopie"))
            herzschlag.strang("dateiaustausch", bruecke.schleife)
            log.info("Dateiaustausch an: %s (Absender %s)", bruecke.EINGANG, bruecke.VON)
        herzschlag.aufpasser_starten(melden=aufpasser_melden)
    from . import herzschlag                        # auch mit --einmal/--ohne-web (dort fehlt der Import oben)
    herzschlag.anmelden("hauptschleife")            # A2522: vor der ersten Runde „läuft“ statt „aus“
    d.aufsicht()
    d.zustellen()
    if a.einmal:
        return 0
    d.ordner_messen()                               # Ordnergrößen: einmal am Tag im Hintergrund (nur im laufenden Dienst)
    d.tagessichern()                                # A2369: einmal am Tag ab 03:00 (eigener Faden)
    stand, letzte_aufsicht = None, time.time()
    from . import herzschlag
    gh_faden = None
    while True:
        t0, fehler = time.time(), None
        try:
            v = con.execute("PRAGMA data_version").fetchone()[0]
            if v != stand:
                stand = v
                with anfragezeit.taetig("Takt: zustellen"):    # A2680: die Messung der Seitenanfragen nennt den Takt-Schritt
                    d.zustellen()
            if time.time() - letzte_aufsicht >= AUFSICHT_S:
                letzte_aufsicht = time.time()
                strom_aufsicht(con, True)           # A2156: Herzschlag der Seite – die Runde beginnt
                with einmal.merken(con):            # A2081: in einer Runde dasselbe nur einmal rechnen
                    with anfragezeit.taetig("Takt: aufsicht"):
                        d.aufsicht()
                mitschrift.zeile("aufsicht", f"Runde {time.time() - letzte_aufsicht:.1f} s")   # A2390
                with anfragezeit.taetig("Takt: takt"):
                    d.takt()
                from . import releasetakt           # A1656: bereit zum Ausliefern anstoßen (pusht nie selbst)
                with anfragezeit.taetig("Takt: Release-Takt"):
                    for z in releasetakt.runde(con):
                        log.info("Release-Takt: %s", z)
                from . import nachtlauf             # A2360: voller Klick-Test in der Nacht (eigener Faden), morgens Meldung
                with anfragezeit.taetig("Takt: Nachtlauf"):
                    for z in nachtlauf.runde(con, con.execute("PRAGMA database_list").fetchone()[2]):
                        log.info("Nachtlauf: %s", z)
                from . import regelwerk             # A1782: Projektregeln, die G21 „Nur über die Schnittstelle“ widersprechen
                if (n := regelwerk.widersprueche_melden(con)):
                    log.info("Regeln gegen G21: %s Meldung(en) an Leads", n)
                if (n := regelwerk.fassungen_melden(con)):      # A1825: neue Fassung einer übernommenen Grundregel
                    log.info("Grundregeln mit neuer Fassung: %s Meldung(en) an Leads", n)
                if not (gh_faden and gh_faden.is_alive()):   # A1738 (2): gemergte PRs – eigener Faden, gh kann dauern
                    from . import planautomatik
                    gh_faden = threading.Thread(target=lambda: [log.info("Planung nach Merge: %s", x) for x in planautomatik.github_runde()],
                                                name="amw-github", daemon=True)
                    gh_faden.start()
                with anfragezeit.taetig("Takt: zustellen"):
                    d.zustellen()                   # Wiederholung nach Fehlschlag, neue Anmeldungen, Takt
                    for z in d.nachwecken():         # A1897 (c): Lead geweckt, aber still → einmal nachwecken
                        log.info("Nachgeweckt: %s", z)
                with anfragezeit.taetig("Takt: Ordner messen"):
                    d.ordner_messen()
                d.tagessichern()
                strom_aufsicht(con, False)          # A2156: … und ist fertig (Zahl der Taten, neue Herzschlag-Zeilen)
        except Exception as x:                      # nie sterben; Fehler protokollieren und weiter
            log.exception("Fehler im Durchgang")
            fehler = x
        herzschlag.schlag("hauptschleife", time.time() - t0, fehler)   # A1655: die Dauer je Runde zeigt die Last (A1648)
        time.sleep(a.takt)


def strom_aufsicht(con, beginn):
    """A2156 (Marcel 21:34): Beginn und Ende einer Runde der Aufsicht an die offenen Seiten (amw/strom.py) – nie die Runde aufhalten."""
    try:
        from . import strom
        (strom.aufsicht_start if beginn else strom.aufsicht_ende)(con)
    except Exception as x:
        log.warning("Strom (Aufsicht): %s: %s", type(x).__name__, x)


if __name__ == "__main__":
    sys.exit(main())
