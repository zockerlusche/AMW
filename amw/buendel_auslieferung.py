"""Gesamtlauf und lokales Ausliefern eines Bündels ohne Agent (A2123, TH158 Fassung 5 „Bündeln ohne Agent“, Plan CCamwTL #33741/#33743).

Ein losgelöster Prozess (`python -m amw.buendel_auslieferung <projekt>`, der Dienst startet sich bei der Auslieferung neu) macht:
1. Zusammensetzen (A2120) – ein Paket mit Konflikt bleibt draußen (mit seinen Nachfolgern), der Rest wird ohne es neu
   zusammengesetzt; der Befund steht als Ereignis buendel_befund und geht an genau den Bauer (A2124, befund). Ein Konflikt nur in gebauten Dateien (GEBAUT)
   ist keiner: sie werden nach dem Zusammensetzen einmal neu gebaut (eigener Commit).
2. Version (A2121): Nummer, CHANGELOG, Versionsdatei; Versions-Commit nur mit diesen Dateien (und web/inc/VERSION); Zweig buendel-X.Y.Z.
3. Gesamtlauf über die Lauf-Schlange auf genau diesem Stand (buendel.gesamtlauf_rechnen).
4. Grün → mit buendel_ausliefern = an: je Paket GRÜN und Merge-OK der AMW auf den Bündel-Stand, dazu die Marke (Ereignis
   buendel_auslieferung, schritt „freigabe“) – nur dieser Prozess setzt sie; die Release-Kette nimmt ein Merge-OK der AMW für ein Bündel
   nur mit ihr an. Dann die Kette als AMW: Wartungsmodus mit ihrem Prozess, Warten auf Arbeiter, eine Sicherung, Fast-Forward, Tag, ein
   Neustart. Mit buendel_ausliefern = aus (Vorgabe, Einschalten nur durch Marcel): Ende bei „bereit“ wie A1876 (GRÜN mit dem Lead als
   Prüfer, Meldung mit den Befehlen).
5. Rot → teilen (A2122): jede Teilmenge wird mit Versions-Commit als losgelöster Commit (ohne Zweig) gebaut und gerechnet, höchstens
   TEILUNGEN_MAX Teilungsläufe. Die grün gelaufene Menge geht weiter wie in 4 – genau dieser Stand bekommt den Zweig.
   A2298: Pakete, die voneinander abhängen (nach, Wartegrund A<n>, Testdatei nennt ein Modul des anderen – zusammen()), bleiben in
   einem Teil. Ist ein Teil im Wächter rot (waechter_fehler), wird nicht weiter geteilt: der Lead bekommt die Wächter-Fehler.
Nach jedem Schritt: gilt eine Pause oder ein Wartungsmodus, den nicht diese Auslieferung gesetzt hat, endet sie. Bricht sie ab, wo auch
immer: der Arbeitsbaum steht wieder auf main, main bewegt nur die Kette, ein Wartungsmodus dieser Auslieferung wird aufgehoben, und
der Lead bekommt eine Meldung mit Stand und Zweig. Ende immer mit buendel_ende.

Angestoßen wird sie vom Dienst (runde: nur mit buendel_ausliefern = an und wenn der Auslöser A2119 es sagt) oder von Hand
(`amw paket ausliefern-buendel`, Lead oder Mensch). Nie, solange ein Bündel offen ist, ein Gesamtlauf läuft oder wartet, ein
Wartungsmodus, eine Pause oder ein Wochenlimit-Halt gilt – und nie, solange ein Ablauf dieses Projekts läuft (A2294).

Ein Ablauf je Projekt (A2294): beim Anstoßen setzt die AMW eine Sperre (Ereignis buendel_ablauf {"prozess", "puls", "frei"}); der
Ablauf übernimmt sie mit seiner Prozessnummer, schreibt jede Minute einen Herzschlag und löst sie am Ende (fertig oder abgebrochen).
Ist der Prozess weg oder der Herzschlag älter als PULS_TOT_S (bzw. startet er nicht binnen START_S), gilt die Sperre als tot und wird
gelöst. Ein Ablauf, der eine fremde lebende Sperre vorfindet, fasst nichts an (auch den Arbeitsbaum nicht).

Ereignisse (plan_ereignis, kein Schema): buendel_auslieferung {"schritt", …} – angestossen, zusammengesetzt, gesamtlauf, freigabe
(die Marke: zweig, sha, lauf, aufgaben), teil (A2294: Stand eines Teil-Laufs mit sha und aufgaben), ausgeliefert, bereit, geteilt,
abgebrochen; buendel_befund {"aufgabe", "art": konflikt|rot, …}; buendel_ablauf (die Sperre, A2294); buendel_wartet {"bereit", "n"}
(A2372: eine Runde ohne Anstoß, nur wenn sich die Zahl geändert hat).
"""
import calendar
import json
import os
import re
import subprocess
import sys
import threading
import time

from . import db, kern

ART, BEFUND, SPERRE = "buendel_auslieferung", "buendel_befund", "buendel_ablauf"
WARTET = "buendel_wartet"                       # A2372 (L2): Runde ohne Anstoß, {"bereit", "n"} – nur bei Änderung
PULS_S, PULS_TOT_S, START_S = 60, 15 * 60, 180   # A2294: Herzschlag; ohne ihn so lange gilt ein Ablauf als tot; so lange darf der Start dauern
SCHALTER = "buendel_ausliefern"
# A2438 (Teststufen 2/4, B2993 Punkte 3, 5, 7): tagsüber sammeln sich grüne Pakete (Merge-OK) – kein Volltest. EINMAL nachts
# (buendel_nacht, Vorgabe 02:00, Fenster NACHT_FENSTER_H) ein Bündel mit Volltest (alle Klick-Tests). Ein Fix geht jederzeit, aber nur mit
# dem OK des Menschen (Ereignis FIX je Paket): nur diese Pakete, Kurztest und die betroffenen Klick-Tests. Von Hand nur der Mensch.
NACHT, NACHT_VORGABE, NACHT_FENSTER_H, FIX = "buendel_nacht", "02:00", 4, "buendel_fix"
SOFORT, SOFORT_SCHWELLE, SOFORT_VORGABE, SOFORT_LAEUFE = "sofort", "buendel_sofort_min", 10, 5   # A2456: kurzer Volltest → sofort
LIVE = "live"                                 # A2467 (B3010 Punkt 1): grün → sofort live, Kurztest als Beleg, kein Nacht-Bündel
BEREIT = "bereit"                             # A2455: Anstoß wegen eines hängenden „bereit“-Bündels (ausliefern oder auflösen + neu)
ZURUECK = "zurueckgestellt"                   # A2895: grün, aber die Kette hielt nur wegen laufender p-Pakete an
VON_HAND = ("Bündel von Hand nur der Mensch – sonst bündelt die AMW nachts mit Volltest (buendel_nacht) oder als Fix mit"
            " amw freigabe fix A… (B2993)")
BUENDEL_GRUND = "stapel:buendel"              # A2124: GRÜN im Bündelbetrieb – die Aufgabe wartet still auf das Bündel
GEBAUT = ("web/inc/seite.html", "web/hilfe/*.json", "web/inc/VERSION")
TEILUNGEN_MAX = 3
RC_FRIST = 124                                            # A2279: Gesamtlauf an der Frist – wie laufdienst.RC_FRIST
ZUSAMMENSETZEN_MAX = 20                       # Konflikte hintereinander, dann Halt (je Runde fällt ein Paket heraus)
BASIS_ROT_MIN, BASIS_ROT_VORGABE = "buendel_basis_rot_min", 120   # A2888 (P1877): spätestens nach so vielen Minuten neu
FIX_MAIN = re.compile(r"main\s+(ist\s+)?rot|fix\s+main", re.I)   # A2888: so heißen Pakete, die ein rotes main reparieren (A2886, A2887)


AGENTEN_AUS = ("Stapeln, Nummerieren und Ausliefern macht die AMW selbst (Bündeln ohne Agent, buendel_ausliefern = an) –"
               " nicht ein Agent (A2125)")


def agenten_aus(con, pid):
    """A2125 (F5402 A): Ist Bündeln ohne Agent eingeschaltet? Dann stapeln, nummerieren und liefern Agenten nicht mehr aus, und die
    AMW schickt ihnen dafür keine Aufträge. Bei „aus“ (Vorgabe) bleibt alles wie vorher – sonst könnte niemand ausliefern."""
    return kern.projekt_wahl(con, pid, SCHALTER) == "an"


def nur_ablauf(con, pid, von, was, mensch_am_terminal=False):
    """A2125: bei buendel_ausliefern = an nur die AMW selbst – und der Mensch in seinem eigenen Terminal. Sonst AmwFehler."""
    if not agenten_aus(con, pid) or von == "AMW" or (von == kern.ENTWICKLER and mensch_am_terminal):
        return
    raise kern.AmwFehler(f"{was}: {AGENTEN_AUS}")


class Abbruch(kern.AmwFehler):
    """Die Auslieferung endet – mit Grund; was schon geschah, steht in der Meldung."""


def _ereignis(con, pid, ereignis, **werte):
    with db.schreiben(con):
        return db.einfuegen(con, "plan_ereignis", projekt_id=pid, zeit_utc=db.jetzt(), von="AMW", art=ereignis,
                            aufgabe_id=werte.get("aufgabe"), text=json.dumps(werte, ensure_ascii=False))


def _melden(con, pid, kurz, text):
    lead = kern.lead(con, pid) or kern.ENTWICKLER
    with db.schreiben(con):
        kern._posten(con, pid, "AMW", lead, "meldung", kurz[:200], text)


def zusammen(con, pid, repo, drin):
    """A2298: was beim Teilen zusammenhängt, außer „nach“ aus buendel._vor → {"vor": {a: [b]}, "paare": [(a, b)]}:
    - a wartet (oder wartete) auf A<b> (wartegrund, Art aufgabe): steht b im Bündel vor a, zählt es wie „nach“ (vor), sonst als Paar;
    - eine Testdatei, die a ändert, nennt in einer neuen Zeile ein Modul amw/<name>.py, das b ändert oder anlegt – etwa die
      Einordnung neuer Module in test_sperrliste: Paar. Lässt sich ein Paket nicht lesen (git), fehlt nur sein Paar."""
    from . import riskant
    ids = [p["id"] for p in drin]
    stelle = {i: n for n, i in enumerate(ids)}
    paare, vor = set(), {}
    if ids:
        for a, bezug in con.execute(f"SELECT aufgabe_id, bezug FROM wartegrund WHERE art = 'aufgabe' AND aufgabe_id IN "
                                    f"({','.join('?' * len(ids))})", ids):
            m = re.fullmatch(r"A(\d+)", (bezug or "").strip())
            b = int(m.group(1)) if m else None
            if b in stelle and b != a:
                if stelle[b] < stelle[a]:
                    vor.setdefault(a, set()).add(b)
                else:
                    paare.add((a, b))
    module, tests = {}, {}
    for p in drin:
        try:
            basis = subprocess.run(["git", "-C", repo, "merge-base", "main", p["kopf"]], capture_output=True, text=True, timeout=120,
                                   stdin=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout.strip()
            d = riskant.aus_git(["git", "-C", repo], basis, p["kopf"])
        except Exception:                                              # noqa: BLE001 – ohne Diff kein Paar, das Teilen geht trotzdem
            continue
        module[p["id"]] = {f[4:-3] for f in d["geaendert"] if f.startswith("amw/") and f.endswith(".py") and "/" not in f[4:]}
        tests[p["id"]] = [z for f, z in d["plus"] if f.startswith("tests/") and f.endswith(".py")]
    for a, zeilen in tests.items():
        for b, namen in module.items():
            if a != b and any(re.search(rf"\bamw\b.*\b{re.escape(n)}\b", z) for n in namen for z in zeilen):
                paare.add((a, b))
    return {"vor": {a: sorted(v) for a, v in vor.items()}, "paare": sorted(paare)}


def gruen_auf(con, pid, befehl, sha):
    """A2404: der letzte grüne Gesamtlauf (derselbe Befehl) auf genau `sha` – Bündel-Lauf der letzten Auslieferung oder Nachtlauf
    (beide tragen „Stand <sha> sauber“ im Ergebnis). Rückgabe: Lauf-Nr. oder None."""
    for l in con.execute("SELECT id, befehl FROM lauf WHERE projekt_id = ? AND status = 'fertig' AND rc = 0 AND ergebnis LIKE ? ORDER BY id DESC",
                         (pid, f"%Stand {sha} sauber%")):
        try:
            if json.loads(l["befehl"] or "[]") == [befehl]:
                return l["id"]
        except ValueError:
            continue
    return None


def rote_module(con, pid, lid):
    """A2377: die roten Testmodule des Gesamtlaufs L<lid> (aus seiner Ausgabe, nach der Wiederholung) – [] ohne Ausgabe."""
    from . import betrieb, laufdienst, nachtlauf
    try:
        with open(laufdienst.ergebnis_pfad(betrieb.lauf_zeile(con, pid, lid)), encoding="utf-8", errors="replace") as f:
            return [m["modul"] for m in nachtlauf.rote_module(f.read())]
    except Exception:                                                  # noqa: BLE001 – ohne Ausgabe keine Zuordnung, das Teilen geht trotzdem
        return []


def beruehrt(repo, drin, wurzel):
    """A2377: je Paket die Testmodule, die seine Änderungen (seit main) berühren können – testlauf.betroffene über die Testmodule in
    wurzel. Lässt sich ein Paket nicht lesen (git), fehlt es: es berührt dann alles."""
    from . import riskant, testlauf
    aus = {}
    for p in drin:
        try:
            basis = subprocess.run(["git", "-C", repo, "merge-base", "main", p["kopf"]], capture_output=True, text=True, timeout=120,
                                   stdin=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout.strip()
            aus[p["id"]] = sorted(testlauf.betroffene(riskant.aus_git(["git", "-C", repo], basis, p["kopf"])["geaendert"], wurzel))
        except Exception:                                              # noqa: BLE001 – ohne Diff berührt das Paket alles
            continue
    return aus


def waechter_fehler(con, pid, lid):
    """A2298: brach der Gesamtlauf L<lid> nach den Wächtern ab (testlauf: „!! Wächter rot“), die Fehlerzeilen daraus – sonst ""."""
    from . import betrieb, laufdienst
    try:
        with open(laufdienst.ergebnis_pfad(betrieb.lauf_zeile(con, pid, lid)), encoding="utf-8", errors="replace") as f:
            text = f.read()
    except Exception:                                                  # noqa: BLE001 – ohne Ausgabe kein Wächter-Befund
        return ""
    if "!! Wächter rot" not in text:
        return ""
    zeilen = [z.strip() for z in text.splitlines() if re.match(r"(FAIL|ERROR): ", z.strip())]
    return "; ".join(zeilen[:8]) or "Wächter rot (ohne Fehlerzeile)"


def gruen_ins_buendel(con, pid, p, ergebnis):
    """A2124: GRÜN auf ein Fenster-Paket bei buendel_ausliefern = an weckt nicht – die Aufgabe wartet still auf das Bündel (Grund
    BUENDEL_GRUND, Sorte wartet_stapel: gibt den Agenten frei, A2053) statt „alle Gründe erledigt – weiter“. A2316 (Kernmotor): den
    Grund bekommt die Aufgabe immer, auch bei aus – sonst wartet sie ohne Grund beim Agenten, er gilt als beschäftigt und bekommt
    keinen Nachschub (CCamw2, 29.11.); eine noch „laufende“ Aufgabe geht dabei auf „wartet“. Nur das stille Wecken gilt allein bei an.
    p = Zeile der Prüfung; läuft im Schreibvorgang des Aufrufers. Rückgabe: True = Bündelbetrieb (der Aufrufer weckt nicht)."""
    if ergebnis != "gruen" or not p["aufgabe_id"] or str(p["zweig"] or "").startswith("buendel-"):
        return False
    a = con.execute("SELECT status FROM aufgabe WHERE id = ?", (p["aufgabe_id"],)).fetchone()
    if a and a["status"] in ("wartet", "blockiert", "laeuft"):
        from . import wartegrund
        if a["status"] == "laeuft":
            con.execute("UPDATE aufgabe SET status = 'wartet', geaendert_utc = ? WHERE id = ?", (db.jetzt(), p["aufgabe_id"]))
        wartegrund.anlegen(con, pid, "AMW", p["aufgabe_id"], BUENDEL_GRUND)
    return kern.projekt_wahl(con, pid, SCHALTER) == "an"


def befund_offen(con, pid, aid, kopf):
    """A2124: Art des Befunds (konflikt|rot), der für genau diesen Stand des Pakets schon gilt, sonst None. Ein solches Paket bleibt
    draußen, bis sein Bauer einen neuen Stand hat (neue grüne Prüfung bzw. neuer Kopf) – kein zweiter Weckruf zum selben Befund.
    A2717: eine grüne Prüfung auf genau diesem SHA NACH dem Befund (nicht die eines Bündel-Zweigs, nicht die der AMW) ist ein neuer
    Stand – der Befund gilt dann nicht mehr."""
    if not kopf:
        return None
    for text, zeit in con.execute("SELECT text, zeit_utc FROM plan_ereignis WHERE projekt_id = ? AND aufgabe_id = ? AND art = ?"
                                  " ORDER BY id DESC", (pid, aid, BEFUND)):
        try:
            d = json.loads(text or "{}")
        except ValueError:
            continue
        if d.get("kopf") == kopf:
            neu = con.execute("SELECT 1 FROM pruefung WHERE projekt_id = ? AND aufgabe_id = ? AND sha = ? AND ergebnis = 'gruen'"
                              " AND zweig NOT LIKE 'buendel-%' AND bauer != 'AMW' AND coalesce(ergebnis_utc, '') > ? LIMIT 1",
                              (pid, aid, kopf, zeit or "")).fetchone()
            return None if neu else d.get("art")
    return None


def _bauer(con, pid, aid, kopf, agent):
    """Wer genau diesen Stand gebaut hat: Bauer der Prüfung auf genau diesem SHA, sonst der Besitzer der Aufgabe."""
    r = con.execute("SELECT bauer FROM pruefung WHERE projekt_id = ? AND aufgabe_id = ? AND sha = ? AND zweig NOT LIKE 'buendel-%'"
                    " AND bauer != 'AMW' ORDER BY id DESC LIMIT 1", (pid, aid, kopf or "")).fetchone()
    return (r[0] if r else None) or agent


def befund_text(b, art):
    """Der Befund in Worten – genau das, was der Bauer zum Nachbessern braucht."""
    stand = f"Stand {str(b.get('kopf') or '')[:8]}" + (f" (Zweig {b['zweig']})" if b.get("zweig") else "")
    if art == "konflikt":
        zeilen = [f"Konflikt beim Zusammensetzen auf main: {stand}" + (f", Commit {str(b['commit'])[:8]}" if b.get("commit") else ""),
                  f"Dateien: {', '.join(b.get('dateien') or []) or '–'}"]
        if b.get("nach"):
            zeilen.append("Davor im Bündel: " + ", ".join(f"A{x}" for x in b["nach"]))
    else:
        zeilen = [f"Gesamtlauf rot, beim Teilen als schuldig gefunden: {stand}"]
    if b.get("meldung"):
        zeilen.append(f"Meldung: {str(b['meldung'])[:800]}")
    zeilen.append("Das Paket bleibt mit diesem Stand draußen, der Rest geht ohne es weiter. Mit einem neuen Stand (neue Prüfbitte) nimmt"
                  " die AMW es wieder mit.")
    return "\n".join(zeilen)


def befund(con, pid, b, art, felder):
    """A2124 (TH158 F5): ein Befund weckt genau den Bauer des Pakets mit genau diesem Befund – einmal je Paket, Stand und Art; sonst
    niemanden. Fenster-Paket: Auftrag an den Bauer. p-Paket (ein Headless, kein Resume in Stufe 1): E8 an den Paket-Prüfer.
    Rückgabe: an wen (None: derselbe Befund galt schon)."""
    from . import arbeitspaket
    aid = b["aufgabe"]
    if befund_offen(con, pid, aid, b.get("kopf")) == art:
        return None
    text = befund_text(b, art)
    titel = (con.execute("SELECT titel FROM aufgabe WHERE id = ?", (aid,)).fetchone() or [""])[0]
    if arbeitspaket.lesen(con, aid).get("art") == "p":
        from . import entscheidung
        try:
            an = entscheidung.anwenden(con, pid, aid, "E8", f"Bündel/{art}", befund={"grund": text, "kopf": b.get("kopf")})["an"]
        except arbeitspaket.Ungueltig as e:                           # nicht (mehr) in merge_reihe – der Befund steht trotzdem
            an = None
            felder = {**felder, "nicht_gesetzt": str(e)[:200]}
    else:
        an = _bauer(con, pid, aid, b.get("kopf"), b.get("agent"))
        if not an or not con.execute("SELECT 1 FROM agent WHERE projekt_id = ? AND kennung = ? AND entfernt_utc IS NULL",
                                     (pid, an)).fetchone():
            an = kern.lead(con, pid) or kern.ENTWICKLER              # Bauer unbekannt oder entfernt: dann weiß es der Lead
        kurz = (f"A{aid}: Bündel – Konflikt in {', '.join((b.get('dateien') or [])[:3]) or 'deinem Stand'}" if art == "konflikt"
                else f"A{aid}: Bündel – Gesamtlauf rot, dein Stand ist schuldig")
        with db.schreiben(con):
            kern._posten(con, pid, "AMW", an, "auftrag", f"{kurz} – weiter: amw aufgabe start {aid}"[:200],
                         f"„{titel[:120]}“\n{text}", aufgabe_id=aid)
    from . import wartegrund
    g_art, g_bezug = wartegrund.bezug_lesen(con, pid, BUENDEL_GRUND)
    with db.schreiben(con):                                           # das Warten auf das Bündel endet – geweckt ist er oben
        wartegrund.erledige(con, pid, g_art, g_bezug, f"Befund aus dem Bündel ({art})", aufgabe_id=aid, leise=True)
    _ereignis(con, pid, BEFUND, aufgabe=aid, art=art, an=an, **felder)
    return an


def ist_amw(con, pid):
    from . import einrichtung
    ordner = kern.projekt_ordner(con, pid)
    return bool(ordner) and os.path.normcase(os.path.abspath(ordner)) == os.path.normcase(os.path.abspath(einrichtung.WURZEL))


# --- Ein Ablauf je Projekt (A2294) ----------------------------------------------------------------------------------------------

def _sek(iso):
    try:
        return calendar.timegm(time.strptime(iso, "%Y-%m-%dT%H:%M:%SZ"))
    except (TypeError, ValueError):
        return 0


def _lebt(prozess):
    from . import steuerung
    try:
        return steuerung.lebt(prozess)
    except Exception:                                                  # noqa: BLE001 – ohne Abfrage zählt allein der Herzschlag
        return True


def _sperre_schreiben(con, sid, **werte):
    r = con.execute("SELECT text FROM plan_ereignis WHERE id = ?", (sid,)).fetchone()
    d = {**json.loads((r[0] if r else None) or "{}"), **werte}
    with db.schreiben(con):
        con.execute("UPDATE plan_ereignis SET text = ? WHERE id = ?", (json.dumps(d, ensure_ascii=False), sid))


def sperre_setzen(con, pid, prozess=None):
    with db.schreiben(con):
        return db.einfuegen(con, "plan_ereignis", projekt_id=pid, zeit_utc=db.jetzt(), von="AMW", art=SPERRE,
                            text=json.dumps({"prozess": prozess, "puls": db.jetzt(), "frei": None}))


def sperre_frei(con, sid, grund):
    _sperre_schreiben(con, sid, frei=db.jetzt(), grund=grund)


def ablauf_sperre(con, pid):
    """Die offene Sperre des Projekts {"id", "seit", "prozess", "puls"} oder None. Eine tote (Prozess weg, Herzschlag älter als
    PULS_TOT_S, ohne Prozess älter als START_S) wird dabei gelöst – nach einem Absturz hängt nichts für immer."""
    r = con.execute("SELECT id, zeit_utc, text FROM plan_ereignis WHERE projekt_id = ? AND art = ? ORDER BY id DESC LIMIT 1",
                    (pid, SPERRE)).fetchone()
    if not r:
        return None
    try:
        d = json.loads(r["text"] or "{}")
    except ValueError:
        d = {}
    if d.get("frei"):
        return None
    alter = time.time() - _sek(d.get("puls") or r["zeit_utc"])
    tot = (not _lebt(d["prozess"]) or alter > PULS_TOT_S) if d.get("prozess") else alter > START_S
    if tot:
        sperre_frei(con, r["id"], "Prozess tot" if d.get("prozess") else "nicht gestartet")
        return None
    if d.get("prozess") and _ohne_fortschritt(con, pid, r["zeit_utc"]):   # A2527 Punkt 16: lebt, pulst, tut aber nichts mehr
        sperre_frei(con, r["id"], "ohne Fortschritt")
        _melden(con, pid, f"Bündel-Ablauf ohne Fortschritt seit {STILL_S // 60} min – Projekt freigegeben (Prozess {d['prozess']})",
                f"Der Ablauf (Prozess {d['prozess']}) pulst noch, hat aber seit {STILL_S // 60} Minuten keinen Schritt gemacht und keinen"
                " laufenden Gesamtlauf. Die AMW gibt das Projekt für die nächste Runde frei; den Prozess beendet sie nicht – bitte"
                " nachsehen und, wenn er hängt, beenden.")
        return None
    return {"id": r["id"], "seit": r["zeit_utc"], "prozess": d.get("prozess"), "puls": d.get("puls")}


STILL_S = 900                                 # A2527: so lange ohne Schritt und ohne eigenen Gesamtlauf gilt ein Ablauf als hängend


def _ohne_fortschritt(con, pid, seit):
    """A2527 Punkt 16 (06.12. 11:07–12:41: 94 min gesperrt): seit STILL_S kein Schritt des Ablaufs (Ereignis ART) und kein Gesamtlauf
    des Bündels, der läuft oder wartet."""
    if con.execute("SELECT 1 FROM lauf WHERE projekt_id = ? AND status IN ('angemeldet', 'laeuft') AND beschreibung LIKE 'Gesamtlauf Bündel%'"
                   " LIMIT 1", (pid,)).fetchone():
        return False
    letzt = (con.execute("SELECT max(zeit_utc) FROM plan_ereignis WHERE projekt_id = ? AND art = ?", (pid, ART)).fetchone() or [None])[0]
    return time.time() - _sek(max(x for x in (letzt, seit) if x)) > STILL_S


def releases_nachtragen(con, pid, tage=14):
    """A2527 Punkt 17: von Hand gelieferte Versionen (1.221.0–1.231.0) hatten keinen Release-Eintrag – der Leitstand zählte sie nicht.
    Für jeden Versions-Tag auf main der letzten `tage` Tage ohne Eintrag einen nachtragen (wissen.release_version nachtrag: Zeit des
    Commits, Titel und Text aus dem CHANGELOG an dem Stand). Nur kleinere als die letzte eingetragene Version. Rückgabe: Versionen."""
    import subprocess
    from . import wissen
    repo = kern.projekt_ordner(con, pid)
    if not repo:
        return []
    try:
        r = subprocess.run(["git", "-C", repo, "for-each-ref", "--merged", "main", "--format=%(refname:short) %(creatordate:unix)", "refs/tags/v*"],
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60, stdin=subprocess.DEVNULL,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.SubprocessError):
        return []
    grenze = time.time() - tage * 86400
    da = {x for (x,) in con.execute("SELECT version FROM release WHERE projekt_id = ? AND art = 'version'", (pid,))}
    neu = []
    for z in (r.stdout or "").splitlines():
        name, _, zeit = z.partition(" ")
        v = name[1:]
        if not kern.version_teile(v) or v in da or not zeit.strip().isdigit() or int(zeit) < grenze:
            continue
        try:
            wissen.release_version(con, pid, "AMW", v, None, nachtrag=True, kette=True)
            neu.append(v)
        except kern.AmwFehler:
            continue
    return neu


def _uebernehmen(con, pid):
    """Der Ablauf nimmt die Sperre: die vom Anstoßen (ohne Prozess oder mit dem Starter – unter Windows ist das oft der Elternprozess)
    oder eine neue. Rückgabe: ihre Nummer, oder None, wenn ein anderer lebender Ablauf sie hält."""
    s = ablauf_sperre(con, pid)
    if s and s["prozess"] not in (None, os.getpid(), os.getppid()):
        return None
    if not s:
        return sperre_setzen(con, pid, os.getpid())
    _sperre_schreiben(con, s["id"], prozess=os.getpid(), puls=db.jetzt())
    return s["id"]


def _herzschlag(pfad, sid, halt):
    """Eigener Faden mit eigener Verbindung: jede PULS_S Sekunden ein Lebenszeichen in die Sperre."""
    while not halt.wait(PULS_S):
        try:
            c = db.verbinde(pfad)
            try:
                _sperre_schreiben(c, sid, puls=db.jetzt())
            finally:
                c.close()
        except Exception:                                              # noqa: BLE001 – der nächste Schlag versucht es wieder
            pass


def _seit(iso):
    return time.strftime("%H:%M", time.localtime(_sek(iso))) if _sek(iso) else "?"


# --- Darf sie jetzt? ------------------------------------------------------------------------------------------------------------

def hindernis(con, pid, eigener=False):
    """Warum jetzt keine Auslieferung beginnt – Text oder None. eigener: der Ablauf selbst fragt (seine eigene Sperre zählt nicht)."""
    from . import buendel, limithalt, pause, waechter
    if not eigener:
        s = ablauf_sperre(con, pid)
        if s:
            return f"Ablauf läuft (seit {_seit(s['seit'])})"
    offen = buendel.offenes_buendel(con, pid)
    if offen:
        return f"Bündel {offen['zweig']} ist noch offen"
    z = waechter.zustand()
    if z["wartung"]:
        return "Wartungsmodus ist an"
    if z["pause"]:
        return "Pause für die Headless-Pakete"
    if pause.zustand(con, pid).get("an"):
        return "Pause im Projekt"
    if limithalt.aktive(con, pid):
        return "Wochenlimit-Halt"
    g = con.execute("SELECT id FROM lauf WHERE status IN ('angemeldet', 'laeuft') AND beschreibung LIKE '%Gesamtlauf%' ORDER BY id LIMIT 1").fetchone()
    if g:
        return f"Gesamtlauf L{g[0]} läuft oder wartet"
    return None


def _zwischendurch(con, pid, eigene_wartung=False):
    """Nach jedem Schritt (Vorgabe 3, #33743): Pause oder ein fremder Wartungsmodus beendet die Auslieferung."""
    from . import pause, waechter
    z = waechter.zustand()
    if z["wartung"] and not (eigene_wartung and (z["wartung"] or {}).get("kette") == os.getpid()):
        raise Abbruch("Wartungsmodus von außen gesetzt")
    if z["pause"] or pause.zustand(con, pid).get("an"):
        raise Abbruch("Pause gesetzt")


# --- Anstoßen -------------------------------------------------------------------------------------------------------------------

def starter_starten(pid):
    """Losgelöster Prozess (wie buendel.starter_starten) – Rückgabe: PID."""
    from . import einrichtung
    u = {k: v for k, v in os.environ.items() if k not in ("AMW_AGENT", "AMW_PROJEKT") and not k.startswith("CLAUDE")}
    flags = (0x00000008 | 0x00000200 | getattr(subprocess, "CREATE_NO_WINDOW", 0)) if os.name == "nt" else 0   # DETACHED, NEW_GROUP
    proc = subprocess.Popen([sys.executable, "-X", "utf8", "-m", "amw.buendel_auslieferung", str(pid)], cwd=einrichtung.WURZEL,
                            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True,
                            creationflags=flags, env=u, start_new_session=os.name != "nt")
    return proc.pid


def anstossen(con, pid, von, grund, starten=None, stufe=None, fix=None, pakete=None):
    """Vom Dienst (von „AMW“: stufe nacht | fix) oder von Hand – A2438: nur der Mensch (stufe hand). Rückgabe {"starter", "ausliefern"}."""
    if von not in ("AMW", kern.ENTWICKLER):
        raise kern.AmwFehler(VON_HAND)
    stufe = stufe or ("hand" if von != "AMW" else "nacht")
    h = hindernis(con, pid)
    if h:
        raise kern.AmwFehler(f"Jetzt kein Bündel: {h}")
    an = kern.projekt_wahl(con, pid, SCHALTER) == "an"
    sid = sperre_setzen(con, pid)                                      # A2294: ab jetzt stößt niemand ein zweites an
    _ereignis(con, pid, ART, schritt="angestossen", von=von, grund=grund, ausliefern=an, sperre=sid, art=stufe, fix=list(fix or []),
              pakete=sorted(pakete or []))                              # A2456: welche Pakete bereitstanden
    try:
        starter = (starten or starter_starten)(pid)
    except Exception:
        sperre_frei(con, sid, "Start fehlgeschlagen")
        raise
    if starter:
        _sperre_schreiben(con, sid, prozess=starter, puls=db.jetzt())
    return {"starter": starter, "ausliefern": an}


def _letzte_auslieferung(con, pid):
    r = con.execute("SELECT max(zeit_utc) FROM release WHERE projekt_id = ? AND art = 'version'", (pid,)).fetchone()
    return r[0] if r else None


def _wartet_auf_buendel(con, pid):
    """A2467 (CCamwTL #41245): grüne Aufgaben, die still auf das Bündel warten (Wartegrund stapel:buendel offen), auch wenn kandidaten()
    sie nicht liefert (p-Paket außerhalb der Merge-Reihe: A2460, A2458) – Stand ist ihre jüngste grüne Prüfung."""
    from . import buendel_zusammensetzen as bz, wartegrund
    art, bezug = wartegrund.bezug_lesen(con, pid, BUENDEL_GRUND)
    aus = []
    for (aid,) in con.execute("SELECT DISTINCT w.aufgabe_id FROM wartegrund w JOIN aufgabe a ON a.id = w.aufgabe_id WHERE w.projekt_id = ?"
                              " AND w.art = ? AND w.bezug = ? AND w.erledigt_utc IS NULL AND a.status NOT IN ('fertig', 'verworfen')"
                              " ORDER BY w.aufgabe_id", (pid, art, bezug)):
        g = bz._gruen(con, pid, aid)
        if g and g["sha"] and not bz.teil_geliefert(con, pid, aid, g["sha"]):   # ein gelieferter Teil: schon gemeldet (L5921)
            aus.append({"id": aid, "kopf": g["sha"], "zweig": g["zweig"], "art": "fenster"})
    return aus


def von_hand_abschliessen(con, pid):
    """A2462 Punkt 7 (B3010): ein grünes Paket, dessen Inhalt schon in main steht – von Hand geliefert, als Kopie mit anderen SHAs
    (1.221.0: A2455, A2459) –, schließt die AMW als fertig ab: Beleg = Release-Commit, Version aus dem Tag. Sonst bliebe es Kandidat,
    und das Bündel stieße beim Zusammensetzen auf sich selbst (add/add, #41089). Unabhängig vom Schalter (liefert nichts aus).
    Der Lead erfährt es einmal. Rückgabe: [{aufgabe, beleg, version}]."""
    from . import betrieb, buendel_zusammensetzen as bz
    repo = kern.projekt_ordner(con, pid)
    if not repo:
        return []
    fertig, teile = [], []
    liste = bz.kandidaten(con, pid)
    liste += [p for p in _wartet_auf_buendel(con, pid) if p["id"] not in {x["id"] for x in liste}]   # CCamwTL #41245
    for p in liste:
        a = con.execute("SELECT status FROM aufgabe WHERE id = ?", (p["id"],)).fetchone()
        if not a or a["status"] in ("fertig", "verworfen"):
            continue                                                     # fertig, nie ausgeliefert (A2292): nicht hier
        t = bz.in_main(repo, p["kopf"])
        if not t:
            continue
        beleg, v = t["sha"][:8], t["version"]
        g = bz._gruen(con, pid, p["id"]) if p.get("art") == "fenster" else None
        if g and betrieb.pruefung_teil(con, g["id"]):                    # A2465: nur ein Teil – Aufgabe bleibt offen, kein Kandidat mehr
            with db.schreiben(con):
                db.einfuegen(con, "plan_ereignis", projekt_id=pid, zeit_utc=db.jetzt(), von="AMW", art=bz.TEIL_GELIEFERT, aufgabe_id=p["id"],
                             text=p["kopf"])
            teile.append({"aufgabe": p["id"], "beleg": beleg, "version": v, "pruefung": g["id"]})
            continue
        zus = (f"Inhalt schon in main (von Hand geliefert){' – Version ' + v if v else ''}: {p.get('zweig') or ''}@{p['kopf'][:8]}"
               f" → {beleg}. Abgeschlossen von der AMW (A2462).")
        try:
            kern.aufgabe_status(con, pid, "AMW", p["id"], "fertig", beleg=beleg, zusammenfassung=zus, automatik=True)
        except kern.AmwFehler:
            continue
        with db.schreiben(con):
            db.einfuegen(con, "plan_ereignis", projekt_id=pid, zeit_utc=db.jetzt(), von="AMW", art="auto_fertig", aufgabe_id=p["id"],
                         text=f"schon in main · {beleg}" + (f" · {v}" if v else ""))
        fertig.append({"aufgabe": p["id"], "beleg": beleg, "version": v})
    for x in teile:
        _melden(con, pid, f"A{x['aufgabe']}: Teil live" + (f" ({x['version']})" if x["version"] else "") + " – die Aufgabe bleibt offen",
                f"P{x['pruefung']} war eine Teil-Lieferung (--teil). Ihr Stand ist in main (Beleg {x['beleg']}); die Aufgabe bleibt offen.")
    if fertig:
        liste = ", ".join(f"A{x['aufgabe']}" + (f" ({x['version']})" if x["version"] else "") for x in fertig)
        _melden(con, pid, f"Von Hand geliefert, abgeschlossen: {liste}",
                "\n".join(f"A{x['aufgabe']}: Inhalt schon in main → fertig, Beleg {x['beleg']}" + (f", Version {x['version']}" if x["version"] else "")
                          for x in fertig))
    return fertig


LIVE_HALT = "Monitor: Live: "     # A2890: Wartegrund eines gehaltenen grünen Pakets – „Monitor: Live: <Grund>“ (Klartext im Leitstand)


def live_halten(con, pid, kand):
    """A2890 (TH180 OP4/OP6): vor „grün → live“ fragt jeder Kandidat live_haltepunkt.entscheidung (A2584). Gehaltene bleiben
    zurück, ihr Grund steht als Wartegrund (einmal, ein geänderter Grund ersetzt den alten); wer nicht mehr gehalten wird, verliert
    ihn. Rückgabe: die Kandidaten, die weiter dürfen."""
    from . import live_haltepunkt, wartegrund
    weiter = []
    for p in kand:
        e = live_haltepunkt.entscheidung(con, pid, p["id"])
        soll = LIVE_HALT + re.sub(r"\s*[,;]\s*", " · ", e["grund"] or "") if e["halten"] else None   # Komma/Semikolon trennt Gründe
        offen = [g for g in wartegrund.offene(con, p["id"]) if g["art"] == "monitor" and g["bezug"].startswith(LIVE_HALT)]
        if [g["bezug"] for g in offen] != ([soll] if soll else []):
            with db.schreiben(con):
                for g in offen:
                    con.execute("UPDATE wartegrund SET erledigt_utc = ?, erledigt_durch = ? WHERE id = ?",
                                (db.jetzt(), "Live frei" if not soll else "Grund geändert", g["id"]))
                if soll:
                    wartegrund.anlegen(con, pid, "AMW", p["id"], soll)
        if not soll:
            weiter.append(p)
    return weiter


def runde(con, jetzt=None, starten=None):
    """Dienst: je Projekt mit buendel_ausliefern = an fragt der Auslöser (A2119), ob jetzt gebündelt wird. Rückgabe: Texte."""
    import time
    from . import buendel_zusammensetzen, mitschrift, waechter
    aus, zeiten = [], []
    for (pid,) in con.execute("SELECT id FROM projekt ORDER BY id").fetchall():
        t = time.time()
        von_hand_abschliessen(con, pid)                                  # A2462 Punkt 7: meldet selbst (Lead, auto_fertig); aus = nur Anstöße
        releases_nachtragen(con, pid)                                    # A2527 Punkt 17: Versions-Tags ohne Release-Eintrag
        zeiten.append(f"P{pid} Hand-Abschluss {time.time() - t:.1f} s")   # A2523: Zeit je Schritt in die mitschrift
        if kern.projekt_wahl(con, pid, SCHALTER) != "an" or hindernis(con, pid):
            continue
        h = haengendes_bereit(con, pid)                                  # A2455: ein grünes „bereit“-Bündel hängt nie – gleich jetzt
        if h and not h["zurueckgestellt"]:                               # A2895: zurückgestellt (p-Pakete liefen) – unten, nach p_laufend
            text = (f"Bündel {h['version']} lag bereit – " + ("ausliefern (main unverändert)" if h["ff"] else "main bewegt: auflösen, neu bündeln"))
            anstossen(con, pid, "AMW", text, starten, stufe=BEREIT)
            aus.append(f"P{pid}: Bündel angestoßen – {text}")
            continue
        t = time.time()
        kand = [p for p in buendel_zusammensetzen.kandidaten(con, pid) if not p.get("befund")]   # A2124: Befund offen zählt nicht
        from . import betrieb
        if betrieb.kette_an(con, pid):                                   # A2467 Punkt 11: Abnahme-Kette an – erst mit dem Merge-OK
            kand = [p for p in kand if betrieb.merge_ok(con, pid, p["id"], p.get("zweig"))]   # des Merge-Dienstes
        kand = live_halten(con, pid, kand)                               # A2890: Prüfpunkt und „Live erst nach Freigabe“ halten
        bereit = [p["id"] for p in kand]
        zeiten.append(f"P{pid} Kandidaten {time.time() - t:.1f} s")
        w = wann(con, pid)                                               # A2456: kurzer Volltest sofort, langer nachts
        # A3020 (B3091): einzige Ausnahme mit technischem Grund – nur das Live der AMW startet den Dienst neu (die AMW liefert sich selbst
        # aus, auslieferung.Kette mit Wartungsmodus); dabei darf kein p-Paket laufen. live_wartet ist ein Schalter des Wächters für den
        # ganzen PC. Das Live eines anderen Projekts ist ein Fast-Forward in dessen Ordner – laufende p-Pakete stören es nicht.
        amw = ist_amw(con, pid)
        if not bereit:
            if amw:
                waechter.live_wartet_aus()
            wartet_merken(con, pid, [], w)
            continue
        if amw and waechter.p_laufend(con):                              # A2467 Punkt 13: p-Pakete laufen – nicht warten, nächste
            waechter.live_wartet_an(bereit)                              # Minute neu; bis dahin keine neuen p-Starts
            wartet_merken(con, pid, bereit, w)
            continue
        if amw:
            waechter.live_wartet_aus()
        if h and h["ff"] and sorted(h["drin"]) == sorted(bereit):        # A2895: derselbe grüne Stand – kein neuer Gesamtlauf
            text = f"Bündel {h['version']} lag zurückgestellt (Gesamtlauf L{h['lauf']} grün) – ausliefern ohne neuen Gesamtlauf"
            anstossen(con, pid, "AMW", text, starten, stufe=BEREIT)
            aus.append(f"P{pid}: Bündel angestoßen – {text}")
            continue
        b = basis_rot(con, pid)                                        # A2888: main selbst rot – nicht die Schuld der Pakete:
        rot = basis_rot_wartet(con, pid, kand, b, jetzt) if b else None         # erst neu bei neuem main oder grünem Fix, dann auch dieselben
        if rot:
            basis_rot_melden(con, pid, rot)
            wartet_merken(con, pid, bereit, w, main_rot=rot["main"])
            continue
        if not b and sofort_versucht(con, pid, bereit):                  # A2467: dieselben Pakete endeten ohne Live – erst ein neues
            wartet_merken(con, pid, bereit, w)
            continue
        text = "grün → live: " + ", ".join(f"A{a}" for a in bereit)      # A2467 (B3010 Punkt 1/9/13): jedes grüne Paket, alle einer Runde
        anstossen(con, pid, "AMW", text, starten, stufe=LIVE, pakete=bereit)   # gemeinsam (ein Neustart) – kein Nacht-Bündel, kein Fix-OK
        aus.append(f"P{pid}: Bündel angestoßen – {text}")
    mitschrift.zeile("buendel", *zeiten)
    return aus


def nachtzeit(con, pid):
    """A2438: die Uhrzeit des nächtlichen Bündels (HH:MM, Ortszeit) – fehlt sie oder ist sie kaputt, die Vorgabe."""
    r = con.execute("SELECT einstellungen FROM projekt WHERE id = ?", (pid,)).fetchone()
    try:
        v = str(json.loads((r[0] if r else None) or "{}").get(NACHT) or "").strip()
    except (ValueError, AttributeError):
        v = ""
    m = re.fullmatch(r"([01]?\d|2[0-3]):([0-5]\d)", v)
    return f"{int(m.group(1)):02d}:{m.group(2)}" if m else NACHT_VORGABE


def volltest_min(con, pid):
    """A2456: Median der Dauer (Minuten, gerundet) der letzten SOFORT_LAEUFE grünen Gesamtläufe des Projekts – None ohne Messung."""
    d = sorted(x for (x,) in con.execute(
        "SELECT (julianday(ende_utc) - julianday(start_utc)) * 1440 FROM lauf WHERE projekt_id = ? AND beschreibung LIKE 'Gesamtlauf%'"
        " AND status = 'fertig' AND rc = 0 AND start_utc IS NOT NULL AND ende_utc IS NOT NULL ORDER BY id DESC LIMIT ?", (pid, SOFORT_LAEUFE))
        if x is not None)
    return round(d[len(d) // 2]) if d else None


def schwelle_min(con, pid):
    """A2456: bis zu so vielen Minuten Volltest wird tagsüber sofort gebündelt (Projekteinstellung, sonst die Vorgabe)."""
    r = con.execute("SELECT einstellungen FROM projekt WHERE id = ?", (pid,)).fetchone()
    try:
        v = float(str(json.loads((r[0] if r else None) or "{}").get(SOFORT_SCHWELLE) or "").replace(",", "."))
        return int(v) if v >= 0 else SOFORT_VORGABE
    except (ValueError, AttributeError):
        return SOFORT_VORGABE


def wann(con, pid):
    """A2456: wann gebündelt wird – {"wann": sofort|nacht, "volltest_min", "nacht", "schwelle"}. Ohne Messung: sofort."""
    d, s = volltest_min(con, pid), schwelle_min(con, pid)
    return {"wann": LIVE, "volltest_min": d, "nacht": nachtzeit(con, pid), "schwelle": s}     # A2467: grün geht sofort live


def sofort_versucht(con, pid, bereit):
    """A2456: der letzte Anstoß war ein Sofort-Bündel mit genau diesen Paketen und hat nichts ausgeliefert (Konflikt, Abbruch,
    rot) – dann nicht immer wieder: erst ein neues Paket oder die Nacht. A2895: zurückgestellt (nur p-Pakete liefen) ist kein Fehlschlag."""
    r = con.execute("SELECT id, text FROM plan_ereignis WHERE projekt_id = ? AND art = ? AND text LIKE ? ORDER BY id DESC LIMIT 1",
                    (pid, ART, '%"schritt": "angestossen"%')).fetchone()
    try:
        d = json.loads((r["text"] if r else None) or "{}")
    except ValueError:
        return False
    if d.get("art") not in (SOFORT, LIVE) or sorted(d.get("pakete") or []) != sorted(bereit):
        return False
    return not con.execute("SELECT 1 FROM plan_ereignis WHERE projekt_id = ? AND art = ? AND id > ? AND (text LIKE ? OR text LIKE ?) LIMIT 1",
                           (pid, ART, r["id"], '%"schritt": "ausgeliefert"%', f'%"schritt": "{ZURUECK}"%')).fetchone()


def nacht_faellig(con, pid, jetzt):
    """A2438: im Fenster ab der Nachtzeit (NACHT_FENSTER_H Stunden) und in dieser Nacht noch kein Nacht-Bündel angestoßen."""
    import datetime
    lokal = db.utc_lesen(jetzt).astimezone()
    h, m = (int(x) for x in nachtzeit(con, pid).split(":"))
    beginn = lokal.replace(hour=h, minute=m, second=0, microsecond=0)
    if not beginn <= lokal < beginn + datetime.timedelta(hours=NACHT_FENSTER_H):
        return False
    ab = beginn.astimezone(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return not con.execute("SELECT 1 FROM plan_ereignis WHERE projekt_id = ? AND art = ? AND zeit_utc >= ? AND text LIKE ? AND text LIKE ?"
                           " LIMIT 1", (pid, ART, ab, '%"schritt": "angestossen"%', '%"art": "nacht"%')).fetchone()


def fix_freigeben(con, pid, von, aid):
    """A2438 (B2993 Punkt 5): ein Paket aus dem Sammelstand als Fix freigeben – die nächste Runde liefert es allein aus. A2468 (B3010,
    D3038 Zeile 12): der Mensch immer, der Lead für Pakete ohne „Lead liest“ (keine echte Riskant-Regel)."""
    from . import riskant
    if von != kern.ENTWICKLER and not (kern.ist_lead(con, pid, von) and not riskant.lead_liest(con, aid)):
        raise kern.AmwFehler("Einen Fix gibt der Mensch frei – der Lead nur für Pakete ohne „Lead liest“ (amw freigabe fix A…)")
    wer = kern.entwickler_name(con, pid) if von == kern.ENTWICKLER else von
    _fix_eintragen(con, pid, von, aid, f"Fix-OK {wer} (Terminal)")


def _fix_eintragen(con, pid, von, aid, protokoll):
    """Das Fix-OK für A<aid> festhalten (die nächste Runde stößt es an) – nur aus dem Sammelstand. protokoll: wer, über welchen Weg."""
    from . import buendel_zusammensetzen
    if aid not in {p["id"] for p in buendel_zusammensetzen.kandidaten(con, pid)}:
        raise kern.AmwFehler(f"A{aid} ist nicht im Sammelstand (grün und Merge-OK) – erst dann als Fix")
    with db.schreiben(con):
        db.einfuegen(con, "plan_ereignis", projekt_id=pid, zeit_utc=db.jetzt(), von=von, art=FIX, aufgabe_id=aid, text=protokoll)


# A2447 (B2995, Marcel W2598): Fix-OK ohne Terminal – (1) Antwort des Menschen auf eine Fix-Frage unter „Fragen“, (2) der TL
# (Co-Entwickler) mit einem jungen Wortlaut des Menschen als Beleg – beides in allen Projekten gleich (A3020, B3091)
FIX_FRAGE, FIX_OPTION, WORTLAUT_FRIST_H = "buendel_fix_frage", "A", 24
FIX_OPTIONEN = [(FIX_OPTION, "Ja – jetzt als Fix live (Kurztest, ohne Volltest)"), ("B", "Nein – nachts mit dem Volltest")]


def fix_frage_merken(con, pid, fid, aids):
    """Gehört in die Transaktion von kern.frage_neu: F<fid> ist eine Fix-Frage für diese Pakete."""
    db.einfuegen(con, "plan_ereignis", projekt_id=pid, zeit_utc=db.jetzt(), von="AMW", art=FIX_FRAGE,
                 text=json.dumps({"frage": fid, "aufgaben": list(aids), "option": FIX_OPTION}))


def fix_aus_antwort(con, pid, fid, von, option):
    """Der Mensch hat F<fid> mit `option` beantwortet: ist es eine Fix-Frage und die Fix-Option, jedes Paket als Fix freigeben.
    → ([frei], [(aid, grund)]). Ein Paket außerhalb des Sammelstands bekommt kein Fix – das steht in der Antwort an den Fragesteller."""
    from . import rechte
    if not rechte.ist_mensch(von):
        return [], []
    r = con.execute("SELECT text FROM plan_ereignis WHERE projekt_id = ? AND art = ? AND text LIKE ? ORDER BY id DESC LIMIT 1",
                    (pid, FIX_FRAGE, f'{{"frage": {int(fid)},%')).fetchone()
    d = json.loads(r[0]) if r else {}
    if not d or option != d.get("option"):
        return [], []
    frei, nicht = [], []
    for aid in d.get("aufgaben") or []:
        try:
            _fix_eintragen(con, pid, von, int(aid), f"Fix-OK {kern.entwickler_name(con, pid)} (Fragen F{fid})")
            frei.append(int(aid))
        except kern.AmwFehler as e:
            nicht.append((int(aid), str(e)))
    return frei, nicht


def fix_freigeben_lead(con, pid, von, aid, wortlaut):
    """Der TL (Co-Entwickler des Projekts, hält das Chat-OK des Menschen – B2995) gibt einen Fix frei, belegt mit einem Wortlaut des
    Menschen (W<nr>, dieses Projekt, < 24 h). Der Lead des Projekts nicht. A3020 (B3091): in allen Projekten gleich."""
    from . import rechte
    if rechte.ist_mensch(von) or not rechte.ist_co(con, pid, von):
        raise kern.AmwFehler("Fix-OK mit Wortlaut gibt nur der TL (Co-Entwickler, mit dem Chat-OK des Menschen) – nicht der Lead,"
                             " kein anderer Agent")
    m = re.fullmatch(r"[Ww]?(\d+)", str(wortlaut or "").strip())
    if not m:
        raise kern.AmwFehler("Fix-OK über den TL braucht den Wortlaut des Menschen als Beleg: --wortlaut W<nr>")
    w = con.execute("SELECT id, zeit_utc FROM wortlaut WHERE id = ? AND projekt_id = ?", (int(m.group(1)), pid)).fetchone()
    if not w:
        raise kern.AmwFehler(f"W{m.group(1)} gibt es im Projekt {db.projekt_name(con, pid)} nicht – nur ein Wortlaut des Menschen aus"
                             " diesem Projekt belegt das OK")
    alter_h = (time.time() - db.utc_sek(w["zeit_utc"])) / 3600
    if alter_h > WORTLAUT_FRIST_H:
        raise kern.AmwFehler(f"W{w['id']} ist älter als {WORTLAUT_FRIST_H} h ({alter_h:.0f} h) – für einen Fix zählt nur ein frisches OK")
    _fix_eintragen(con, pid, von, aid, f"Fix-OK {kern.entwickler_name(con, pid)} (über {von}, W{w['id']})")


def fix_offen(con, pid, bereit):
    """Die als Fix freigegebenen Pakete, die noch im Sammelstand bereitstehen – ein OK gilt für EINEN Fix-Anstoß (L5683: das gelieferte
    Paket stand bis zum Aufräumen noch unter den Kandidaten und wurde sonst gleich noch einmal angestoßen)."""
    frei = {}
    for r in con.execute("SELECT id, aufgabe_id FROM plan_ereignis WHERE projekt_id = ? AND art = ? ORDER BY id", (pid, FIX)):
        frei[r[1]] = r[0]
    for r in con.execute("SELECT id, text FROM plan_ereignis WHERE projekt_id = ? AND art = ? AND text LIKE ? AND text LIKE ?",
                         (pid, ART, '%"schritt": "angestossen"%', '%"art": "fix"%')):
        try:
            erledigt = json.loads(r[1] or "{}").get("fix") or []
        except ValueError:
            continue
        for a in erledigt:
            if a in frei and frei[a] < r[0]:
                del frei[a]
    return [a for a in bereit if a in frei]


def _anstoss(con, pid):
    """Der letzte Anstoß des Projekts {stufe, fix} – ohne einen: von Hand (wie vor A2438)."""
    r = con.execute("SELECT text FROM plan_ereignis WHERE projekt_id = ? AND art = ? AND text LIKE ? ORDER BY id DESC LIMIT 1",
                    (pid, ART, '%"schritt": "angestossen"%')).fetchone()
    try:
        d = json.loads((r[0] if r else None) or "{}")
    except ValueError:
        d = {}
    return {"stufe": d.get("art") or "hand", "fix": [int(x) for x in d.get("fix") or []], "pakete": [int(x) for x in d.get("pakete") or []]}


def fehlende(con, pid, ohne=()):
    """A2456 (A2433 Punkt 5): Pakete, die noch fehlen – mit offener Prüfbitte, also bald im Sammelstand. Nummern, aufsteigend."""
    return sorted({r[0] for r in con.execute(
        "SELECT DISTINCT p.aufgabe_id FROM pruefung p JOIN aufgabe a ON a.id = p.aufgabe_id WHERE p.projekt_id = ? AND p.ergebnis = 'offen'"
        " AND a.status NOT IN ('fertig', 'verworfen')", (pid,)) if r[0] and r[0] not in set(ohne)})


def _main_sha(con, pid):
    repo = kern.projekt_ordner(con, pid)
    if not repo:
        return None
    try:
        r = subprocess.run(["git", "-C", repo, "rev-parse", "main"], capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=30, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.SubprocessError):
        return None
    return r.stdout.strip() if r.returncode == 0 else None


def basis_rot(con, pid):
    """A2888: endete der letzte angestoßene Ablauf mit basis_rot (main ohne Pakete rot, main-Stand bekannt) – {"zeit", "d"}, sonst None."""
    a = con.execute("SELECT max(id) FROM plan_ereignis WHERE projekt_id = ? AND art = ? AND text LIKE ?",
                    (pid, ART, '%"schritt": "angestossen"%')).fetchone()[0]
    r = con.execute("SELECT id, zeit_utc, text FROM plan_ereignis WHERE projekt_id = ? AND art = ? AND id > ? AND text LIKE ?"
                    " ORDER BY id DESC LIMIT 1", (pid, ART, a or 0, '%"schritt": "geteilt"%')).fetchone()
    try:
        d = json.loads((r["text"] if r else None) or "{}")
    except ValueError:
        return None
    if not isinstance(d, dict) or d.get("status") != "basis_rot" or not d.get("main"):
        return None
    return {"zeit": r["zeit_utc"], "d": d}


def basis_rot_min(con, pid):
    """A2888 (P1877): Rückfallgrenze nach basis_rot in Minuten – Projekteinstellung buendel_basis_rot_min, sonst die Vorgabe."""
    r = con.execute("SELECT einstellungen FROM projekt WHERE id = ?", (pid,)).fetchone()
    try:
        v = int(json.loads((r[0] if r else None) or "{}").get(BASIS_ROT_MIN) or 0)
    except (ValueError, TypeError, AttributeError):
        v = 0
    return v if v > 0 else BASIS_ROT_VORGABE


def basis_rot_wartet(con, pid, kand, b, jetzt=None):
    """A2888 (12.12.: L8191, L8202, L8207 – jeder Versuch drei Gesamtläufe auf unverändert rotem main): nach basis_rot (b aus basis_rot)
    wartet das Bündel, bis main sich ändert oder unter den Kandidaten `kand` ein Fix für main grün wird (FIX_MAIN im Titel, abgenommen
    nach dem Abbruch). Rückfall (P1877): spätestens basis_rot_min Minuten nach dem Abbruch ein neuer Versuch – heißt ein Fix anders,
    wartet das Bündel sonst für immer (main ändert sich nur durch ein Bündel). jetzt: UTC-Zeit (Tests), sonst die Uhr.
    Rückgabe {"main", "lauf", "zeit", "min", "bis"} = warten, None = anstoßen."""
    d = b["d"]
    if _main_sha(con, pid) != d["main"]:
        return None
    frist = basis_rot_min(con, pid)
    bis = db.utc_sek(b["zeit"]) + frist * 60
    if (db.utc_sek(jetzt) if jetzt else time.time()) >= bis:
        return None
    for p in kand:                                                       # Kandidaten (kandidaten): titel, abgenommen = grün seit
        if FIX_MAIN.search(p.get("titel") or "") and (p.get("abgenommen") or "") >= b["zeit"]:
            return None
    laeufe = [x.get("meldung") for x in d.get("laeufe") or [] if isinstance(x, dict) and not x.get("pakete")]
    m = re.search(r"L(\d+)", laeufe[-1] or "") if laeufe else None
    return {"main": d["main"], "lauf": int(m.group(1)) if m else d.get("lauf"), "zeit": b["zeit"], "min": frist,
            "bis": time.strftime("%H:%M", time.localtime(bis))}


def basis_rot_melden(con, pid, rot):
    """A2888: der Lead erfährt das Warten einmal je main-Stand (die Lage buendel_wartet trägt main_rot)."""
    if con.execute("SELECT 1 FROM plan_ereignis WHERE projekt_id = ? AND art = ? AND text LIKE ? LIMIT 1",
                   (pid, WARTET, f'%"main_rot": "{rot["main"]}"%')).fetchone():
        return False
    _melden(con, pid, f"Bündel wartet: main rot ({rot['main'][:8]}" + (f", L{rot['lauf']}" if rot["lauf"] else "") + ")",
            f"main {rot['main'][:8]} ist schon ohne Pakete rot" + (f" (Gesamtlauf L{rot['lauf']})" if rot["lauf"] else "") + ".\n"
            "Das Bündel stößt erst wieder an, wenn main sich ändert oder ein Fix für main grün wird (Titel mit „main rot“ oder"
            f" „Fix main“) – kein neuer Versuch je neuem grünem Paket. Spätestens um {rot['bis']} (nach {rot['min']} min,"
            f" Einstellung {BASIS_ROT_MIN}) versucht es das Bündel trotzdem wieder.")
    return True


def wartet_merken(con, pid, bereit, w=None, main_rot=None):
    """A2372 (Lücke L2): eine Runde ohne Anstoß als Ereignis buendel_wartet – nur, wenn sich die Lage seit dem letzten geändert hat (die
    Runde läuft oft). A2456 (A2433 Punkt 5/6): bereit = die Nummern im Sammelstand; ohne den alten Auslöser-Wert n – n = bereit +
    fehlend; „neu“ = das zuletzt bereit gewordene Paket (Herzschlag-Zeile „A… bereit · k von n“); w = wann gebündelt wird."""
    ids = sorted(bereit) if isinstance(bereit, (list, tuple, set)) else []
    k = len(ids) if isinstance(bereit, (list, tuple, set)) else int(bereit or 0)
    fehlen = fehlende(con, pid, ids)
    r = con.execute("SELECT text FROM plan_ereignis WHERE projekt_id = ? AND art = ? ORDER BY id DESC LIMIT 1", (pid, WARTET)).fetchone()
    try:
        alt = json.loads(r[0]) if r else {}
    except ValueError:
        alt = {}
    alt = alt if isinstance(alt, dict) else {}
    lage = {"bereit": k, "n": k + len(fehlen), "pakete": ids, "fehlen": fehlen,
            **({x: w[x] for x in ("wann", "volltest_min", "nacht")} if w else {}), **({"main_rot": main_rot} if main_rot else {})}
    if {x: v for x, v in alt.items() if x != "neu"} == lage:
        return False
    neu = [a for a in ids if a not in set(alt.get("pakete") or [])]
    _ereignis(con, pid, WARTET, **lage, neu=neu[-1] if neu else None)
    return True


# --- Der Ablauf (eigener Prozess) -----------------------------------------------------------------------------------------------

class Lauf:
    """Ein Durchgang. rechnen(stand) → (rc, lauf, Grund) ist der Gesamtlauf (Tests: eine Attrappe); kette(zweig, lauf) liefert aus."""

    def __init__(self, con, pid, rechnen=None, kette=None, warte=None, waechter=None):
        from . import buendel
        self.con, self.pid = con, pid
        self.e = buendel.einstellungen(con, pid)
        self.repo = kern.projekt_ordner(con, pid)
        self.ziel = buendel.arbeitsbaum(con, pid)
        self.daten = os.path.join(os.path.dirname(self.ziel), "buendel-daten")
        os.makedirs(self.daten, exist_ok=True)
        self.rechnen = rechnen or self._rechnen
        self.kette = kette or self._kette
        self.warte = warte
        self.waechter = waechter or (lambda lid: waechter_fehler(con, pid, lid))       # A2298: Wächter-Fehler eines Teil-Laufs
        self.ausliefern = kern.projekt_wahl(con, pid, SCHALTER) == "an"     # A2455: jedes Projekt (ohne Dienst/Web/GitHub außer AMW)
        self.zweig = None
        self.erledigt = []
        self.teilungen = 0
        a = _anstoss(con, pid)                                               # A2438: nacht (Volltest) | fix (nur diese) | hand
        self.stufe, self.fix = a["stufe"], (set(a["fix"]) if a["stufe"] == "fix" else None)
        self.pakete = set(a["pakete"]) if a["stufe"] == LIVE and a["pakete"] else None   # A2467: genau die grünen dieser Runde

    def git(self, *args, ok=(0,)):
        from . import buendel
        return buendel._git(self.ziel, self.daten, *args, ok=ok)

    def git_repo(self, *args, ok=(0,)):
        from . import buendel
        return buendel._git(self.repo, self.daten, *args, ok=ok)

    def schritt(self, text, **werte):
        self.erledigt.append(text)
        from . import mitschrift                                       # A2390
        for z in mitschrift.buendel_schritt(text, werte):
            mitschrift.zeile("bündel", z)
        _ereignis(self.con, self.pid, ART, **werte)
        _zwischendurch(self.con, self.pid)

    # Stand bauen: Pakete, gebaute Dateien, Version
    def zusammensetzen(self, nur=None, ohne=()):
        from . import buendel_zusammensetzen as bz
        ohne = set(ohne)
        for _ in range(ZUSAMMENSETZEN_MAX):
            r = bz.zusammensetzen(self.con, self.pid, ohne=ohne, gebaut=GEBAUT, nur=nur)
            if r["ok"]:
                return r, ohne
            b = r["befund"]
            befund(self.con, self.pid, b, "konflikt", {k: b.get(k) for k in ("agent", "zweig", "kopf", "commit", "dateien", "meldung", "nach")})
            ohne.add(b["aufgabe"])
        raise Abbruch(f"nach {ZUSAMMENSETZEN_MAX} Konflikten kein Bündel")

    def bauen(self, r):
        """Gebaute Dateien neu (eigener Commit), dann Version und Versions-Commit. Rückgabe {"version", "sha"}."""
        from . import buendel, buendel_version
        self.paket_tests_loeschen(r)
        if self.e["schritt_befehl"]:
            self._schritt_befehl()
            self._commit(["*"], "Online-Seite gebaut", nur_gebaut=True)
        v = buendel_version.schreiben(self.con, self.pid, r["drin"], self.ziel)
        if self.e["schritt_befehl"]:
            self._schritt_befehl()
        eigene = list(v["dateien"]) + ["web/inc/VERSION"]
        self._commit(eigene, f"{v['version']}: Bündel ({len(r['drin'])} Paket{'e' if len(r['drin']) != 1 else ''})", genau=True)
        return {"version": v["version"], "sha": self.git("rev-parse", "HEAD")[1]}

    def paket_tests_live(self, r):
        """A2467 (B3010 Punkt 8): beim Live-Gang die Paket-Tests der gelieferten Pakete (tests/test_a<nr>_*.py) – nicht erst nach drei
        Nächten. Bleibt, was ein anderer Test noch nennt (wie A2459)."""
        from . import nachtlauf, nummern
        nrn = set()
        for p in r["drin"]:
            try:
                nrn.add(int(str(nummern.nr(self.con, self.pid, "A", p["id"]))))
            except (kern.AmwFehler, TypeError, ValueError):
                nrn.add(p["id"])
        ordner = os.path.join(self.ziel, "tests")
        namen = {f[:-3] for f in (os.listdir(ordner) if os.path.isdir(ordner) else [])
                 if (m := nachtlauf.PAKET_TEST.match(f)) and int(m.group(1)) in nrn}
        return sorted(namen - nachtlauf._genannt(self.ziel, namen))

    def paket_tests_loeschen(self, r=None):
        """A2459 (B3001, KR14 neu): nachts die reifen Paket-Tests löschen (git rm – in Git bleiben sie); eigener Commit vor der
        Version, der Volltest rechnet schon ohne sie. Protokoll: Namen und Größe. Ein Fehler hier hält das Bündel nicht auf."""
        from . import nachtlauf
        if self.stufe not in ("nacht", LIVE):
            return []
        try:
            namen = self.paket_tests_live(r) if self.stufe == LIVE else nachtlauf.paket_tests_reif(self.con, self.pid, self.ziel)
            if not namen:
                return []
            groesse = sum(os.path.getsize(os.path.join(self.ziel, "tests", f"{n}.py")) for n in namen)
            self.git("rm", "-q", "--", *[f"tests/{n}.py" for n in namen])
            self.git("commit", "-q", "-m", f"Paket-Tests gelöscht: {len(namen)} (live mit dem Paket)" if self.stufe == LIVE
                     else f"Paket-Tests gelöscht: {len(namen)} (live, {nachtlauf.LOESCHEN_NAECHTE} Nächte grün)")
        except Exception as x:                                                         # noqa: BLE001 – das Bündel geht weiter
            self.git("reset", "-q", "--hard", "HEAD", ok=(0, 1, 128))
            self.schritt(f"Paket-Tests nicht gelöscht: {type(x).__name__}: {x}"[:200], schritt="paket_tests", fehler=str(x)[:300])
            return []
        self.schritt(f"Paket-Tests gelöscht: {len(namen)} ({groesse // 1024} KB)", schritt="paket_tests", module=namen, bytes=groesse)
        return namen

    def _schritt_befehl(self):
        u = {k: v for k, v in os.environ.items() if k not in ("AMW_AGENT", "AMW_PROJEKT") and not k.startswith("CLAUDE")}
        u["AMW_DB"] = os.path.join(self.daten, "schritt.db")             # nie die Live-Datenbank
        if not os.path.exists(u["AMW_DB"]):
            db.anlegen(u["AMW_DB"]).close()
        r = subprocess.run(self.e["schritt_befehl"], shell=True, cwd=self.ziel, env=u, capture_output=True, text=True, encoding="utf-8",
                           errors="replace", stdin=subprocess.DEVNULL, timeout=600, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if r.returncode != 0:
            raise Abbruch(f"Nacharbeit „{self.e['schritt_befehl']}“ endete mit {r.returncode}: {(r.stdout + r.stderr).strip()[-300:]}")

    def _commit(self, erlaubt, betreff, nur_gebaut=False, genau=False):
        """Diff-Tor: nur gebaute (bzw. die genannten) Dateien; jede andere Änderung hält an. Ohne Änderung kein Commit."""
        import fnmatch
        pfade = [x.strip() for x in self.git("diff", "--name-only", "HEAD")[1].splitlines() if x.strip()]
        gut = lambda p: any(fnmatch.fnmatchcase(p, m) for m in (GEBAUT if nur_gebaut else erlaubt))
        fremd = [p for p in pfade if not gut(p)]
        if fremd:
            raise Abbruch("Diff-Tor: auch andere Dateien geändert: " + ", ".join(fremd[:8]))
        if not pfade:
            if genau:
                raise Abbruch("Versions-Commit ohne Änderung")
            return
        self.git("add", "--", *pfade)
        self.git("commit", "-q", "-m", betreff)

    def _rechnen(self, stand):
        from . import buendel
        nur = stand.get("nur_module")                                                    # A2437: Hälften beim Teilen
        return buendel.gesamtlauf_rechnen(self.con, self.pid, self.ziel, stand["sha"],
                                          f"Gesamtlauf Bündel {stand['version'] or 'main'} @{stand['sha'][:8]}",   # A2404: „nur main“ ohne Version
                                          (stand["aufgaben"] or [None])[0], self.warte, **({"nur_module": nur} if nur else {}),
                                          **({"klick_basis": None} if self.stufe in ("nacht", BEREIT, SOFORT) and not nur else {}))   # A2438: nachts Volltest

    def fix_module(self, sha):
        """A2438 (CCamwTL #40428): die Testmodule der Fix-Änderung gegen main – über die Testkarte (A2439), ohne sie über
        testlauf.betroffene. Nur vorhandene Module; ohne Ergebnis (fremder Testbefehl, keine Tests) None = der übliche Lauf.
        A2443: dieselbe Auswahl wie der Kurztest (testlauf.kurz_plan) im Zeitbudget kurztest_min; was nicht passt, steht als Schritt
        da und läuft im nächtlichen Volltest."""
        from . import testlauf
        try:
            dateien = [x.strip() for x in self.git("diff", "--name-only", "main", sha)[1].splitlines() if x.strip()]
            vorhanden = {n for n, _ in testlauf.module(self.ziel)}
            e = json.loads(self.con.execute("SELECT einstellungen FROM projekt WHERE id = ?", (self.pid,)).fetchone()[0] or "{}")
            budget = testlauf.kurz_budget_s(e.get("kurztest_min"))                      # A2443: wie der Kurztest – im Zeitbudget
            namen, weg = testlauf.kurz_plan(dateien, self.ziel, testlauf.dauern_lesen(), budget, testlauf.prozesse(),
                                            vorher=lambda d: self.git("show", f"main:{d}", ok=(0, 128))[1])
            if weg:
                self.schritt(f"Fix: {len(weg)} Testmodule erst im Nachtlauf (Budget {budget // 60} min)", schritt="fix_budget",
                             verschoben=weg)
            return sorted(set(namen) & vorhanden) or None
        except Exception:                                                              # noqa: BLE001 – dann der übliche Lauf
            return None

    def gesamtlauf(self, stand):
        """A2279 (Lead F5419 A): wie rechnen – ein Gesamtlauf an der Frist (rc 124) zählt aber nicht als rot: einmal neu über die
        Schlange. Steht auch der zweite an der Frist, (None, Lauf, Grund) – der Ablauf bricht ab, der Lead bekommt die Meldung."""
        rc, lid, grund = self.rechnen(stand)
        if rc is None and not grund:                                       # A2527: ohne Ergebnis (abgebrochen) ist nie „rot“ – nicht teilen
            grund = f"Gesamtlauf L{lid} ohne Ergebnis" + (" (abgebrochen)" if lid and (self.con.execute(
                "SELECT status FROM lauf WHERE id = ?", (lid,)).fetchone() or [None])[0] == "abgebrochen" else "")
        if grund or rc != RC_FRIST:
            return rc, lid, grund
        self.schritt(f"Gesamtlauf L{lid} an der Frist – neu eingereiht", schritt="gesamtlauf", lauf=lid, rc=rc, sha=stand["sha"], neu_eingereiht=True)
        rc2, lid2, grund2 = self.rechnen(stand)
        if grund2 or rc2 != RC_FRIST:
            return rc2, lid2, grund2
        return None, lid2, f"Gesamtlauf {stand['version'] or 'main'} zweimal an der Frist (L{lid}, L{lid2}) – kein Release"

    def wackler_melden(self, stand, lid, wie):
        """A2279: der grüne Gesamtlauf hatte wackelnde Module (erst rot, bei der Wiederholung grün) – der Lead erfährt sie mit dem Bündel."""
        from . import betrieb, laufdienst, testlauf
        try:
            with open(laufdienst.ergebnis_pfad(betrieb.lauf_zeile(self.con, self.pid, lid)), encoding="utf-8", errors="replace") as f:
                module = list(dict.fromkeys(testlauf.wackler(f.read())))
        except (OSError, TypeError, kern.AmwFehler):
            return []
        if module:
            _melden(self.con, self.pid, f"Bündel {stand['version']} {wie} – wackelt: {', '.join(module)}"[:200],
                    f"Gesamtlauf L{lid} grün auf {stand['sha'][:8]}; erst rot, bei der Wiederholung im selben Lauf grün: {', '.join(module)}.\n"
                    "Der Lauf zählt als grün. Wackelt ein Modul zum zweiten Mal, kommt eine eigene Meldung.")
        return module

    # Grün: Freigabe und Kette
    def freigeben(self, stand, lid, kurz=None):
        """GRÜN und Merge-OK der AMW je Paket auf den Bündel-Stand, dazu die Marke. Nur hier – kein Befehl, keine Seite.
        A2467: kurz – die grünen Kurztests der Pakete statt eines Gesamtlaufs (die Kette liest sie mit der Marke: kurztest_beleg)."""
        from . import betrieb
        jetzt = db.jetzt()
        beleg = f"Gesamtlauf L{lid} grün" if lid else "Kurztest " + ", ".join(f"L{x}" for x in kurz or []) + " grün auf den Paket-Ständen"
        text = (f"Bündel {stand['version']} ohne Agent (A2123): abgenommen ({', '.join(stand['abnahme'])}), {beleg}, Stand"
                f" {stand['sha'][:8]}")
        with db.schreiben(self.con):
            for aid in stand["aufgaben"]:
                prid = db.einfuegen(self.con, "pruefung", projekt_id=self.pid, aufgabe_id=aid, zweig=self.zweig, sha=stand["sha"], bauer="AMW",
                                    pruefer="AMW", punkte=text, ergebnis="gruen", bemerkung="von der AMW (Bündel ohne Agent, A2123)",
                                    angefragt_utc=jetzt, ergebnis_utc=jetzt)
                betrieb.pruefungen_veraltet(self.con, self.pid, aid, f"ersetzt durch P{prid} (Bündel {stand['version']})", neu=prid)   # A2169
                db.einfuegen(self.con, "plan_ereignis", projekt_id=self.pid, zeit_utc=jetzt, von="AMW", art="merge_ok", aufgabe_id=aid,
                             text=self.zweig)
            db.einfuegen(self.con, "plan_ereignis", projekt_id=self.pid, zeit_utc=jetzt, von="AMW", art=ART,
                         text=json.dumps({"schritt": "freigabe", "zweig": self.zweig, "sha": stand["sha"], "lauf": lid,
                                          "aufgaben": stand["aufgaben"], "prozess": os.getpid(), "kurztest": list(kurz or [])},
                                         ensure_ascii=False))

    def _kette(self, zweig, lid):
        from . import auslieferung
        # A3020 (B3091): amw=ist_amw mit technischem Grund – es wählt in der Kette Dienst-Neustart, Schema und Web (die AMW liefert sich
        # selbst aus); alle übrigen Schritte (Sicherung, Fast-Forward, Tag, Aufgaben fertig) sind für jedes Projekt dieselben.
        k = auslieferung.Kette(self.con, self.pid, "AMW", self.repo, ausgabe=lambda _: None, amw=ist_amw(self.con, self.pid))
        k.ausliefern(zweig, gesamtlauf=lid)

    def zweig_setzen(self, stand):
        self.zweig = f"buendel-{stand['version']}"
        if self.git_repo("rev-parse", "--verify", "--quiet", f"refs/heads/{self.zweig}", ok=(0, 1))[0] == 0:
            raise Abbruch(f"Zweig {self.zweig} gibt es schon – nichts überschrieben")
        self.git_repo("branch", self.zweig, stand["sha"])
        with db.schreiben(self.con):                                   # wie buendel.buendeln: das Bündel gilt als offen
            db.einfuegen(self.con, "plan_ereignis", projekt_id=self.pid, zeit_utc=db.jetzt(), von="AMW", art="buendel",
                         text=json.dumps({"version": stand["version"], "zweig": self.zweig, "sha": stand["sha"], "drin": stand["aufgaben"],
                                          "raus": stand["raus"], "ohne_agent": True}, ensure_ascii=False))

    def kurztests(self, r):
        """A2467: je geliefertem Paket der grüne Kurztest auf genau seinem Stand – alle da: die Lauf-Nummern, sonst None."""
        from . import betrieb
        ids = [betrieb.kurztest_gruen(self.con, self.pid, p["kopf"]) for p in r["drin"]]
        da = [int(x) for x in ids if x]
        return sorted(set(da)) if ids and len(da) == len(ids) else None

    def gruen(self, stand, lid, kurz=None):
        from . import buendel
        self.zweig_setzen(stand)
        if not self.ausliefern:
            v = {"version": stand["version"], "sha": stand["sha"], "drin": stand["aufgaben"]}
            buendel.bereit_melden(self.con, self.pid, self.zweig, v, 0, lid, self.e["gesamtlauf_befehl"])
            self.schritt(f"bereit {stand['version']}", schritt="bereit", zweig=self.zweig, version=stand["version"], lauf=lid)
            self.wackler_melden(stand, lid, "bereit")
            return "bereit"
        self.freigeben(stand, lid, kurz)
        self.liefern(stand["version"], stand["sha"], stand["aufgaben"], lid)
        self.schritt(f"ausgeliefert {stand['version']}", schritt="ausgeliefert", zweig=self.zweig, version=stand["version"], lauf=lid,
                     aufgaben=stand["aufgaben"], **({"kurztest": list(kurz)} if kurz else {}))
        if lid:
            self.wackler_melden(stand, lid, "ausgeliefert")
        return "ausgeliefert"

    def liefern(self, version, sha, aufgaben, lid):
        """Die Kette. A2895 (#47213, #47223): hält sie nur an, weil p-Pakete laufen, bleibt der Stand mit seinem grünen Gesamtlauf
        zurückgestellt – die Runde liefert genau ihn aus, sobald keine mehr laufen (gleiche Pakete, main unverändert), ohne neuen Lauf.
        Ohne Gesamtlauf (Kurztest-Beleg) gibt es nichts zu bewahren: Abbruch wie bisher."""
        from . import auslieferung
        try:
            self.kette(self.zweig, lid)
        except auslieferung.PLaufend as x:
            if not lid:
                raise
            _ereignis(self.con, self.pid, ART, schritt=ZURUECK, zweig=self.zweig, version=version, sha=sha, lauf=lid, aufgaben=list(aufgaben),
                      grund=str(x)[:300])                       # ohne _zwischendurch: der Wartungsmodus der Kette ist noch an
            self.erledigt.append(f"zurückgestellt {version}")
            raise Abbruch(f"Bündel {version} zurückgestellt, Gesamtlauf L{lid} grün auf {sha[:8]} bleibt – die nächste Runde liefert ohne"
                          f" neuen Gesamtlauf aus, sobald keine p-Pakete mehr laufen ({str(x)[:200]})") from x

    def bereit_ausliefern(self, alt):
        """A2455: ein grünes „bereit“-Bündel, main unverändert – ohne neuen Gesamtlauf freigeben und ausliefern wie nach Grün."""
        from . import buendel_zusammensetzen as bz
        abnahme = {p["id"]: p.get("abnahme") or "AMW" for p in bz.kandidaten(self.con, self.pid)}
        self.zweig = alt["zweig"]
        stand = {"version": alt["version"], "sha": alt["sha"], "aufgaben": alt["drin"],
                 "abnahme": sorted({abnahme.get(a, "AMW") for a in alt["drin"]})}
        self.schritt(f"bereit {alt['version']} wird ausgeliefert", schritt="bereit_ausliefern", zweig=self.zweig, version=alt["version"],
                     lauf=alt["lauf"])
        self.freigeben(stand, alt["lauf"])
        self.liefern(alt["version"], alt["sha"], alt["drin"], alt["lauf"])
        self.schritt(f"ausgeliefert {alt['version']}", schritt="ausgeliefert", zweig=self.zweig, version=alt["version"], lauf=alt["lauf"],
                     aufgaben=alt["drin"])
        return "ausgeliefert"

    def aufloesen(self, alt, warum):
        """A2455: ein „bereit“-Bündel, das nicht mehr ausgeliefert wird (main bewegt oder ein jüngeres liegt bereit). Nichts löschen: der
        Zweig heißt danach verworfen/<zweig> (gibt die Nummer frei), das Bündel gilt als beendet; derselbe Ablauf bündelt neu."""
        from . import buendel
        self.git_repo("branch", "-m", alt["zweig"], f"verworfen/{alt['zweig']}")
        buendel._ende(self.con, self.pid, alt["zweig"], {"ohne_agent": True, "aufgeloest": True})
        self.schritt(f"aufgelöst {alt['version']} ({warum})", schritt="aufgeloest", zweig=alt["zweig"], version=alt["version"],
                     lauf=alt["lauf"], grund=warum)

    def stand(self, r):
        s = self.bauen(r)
        return {**s, "aufgaben": [p["id"] for p in r["drin"]], "abnahme": sorted({p.get("abnahme") or "AMW" for p in r["drin"]}),
                "raus": [{"id": p["id"], "grund": p["grund"]} for p in r["raus"]]}

    # Rot: teilen
    def teilen(self, r, lid):
        from . import buendel, buendel_teilen
        gelaufen = {}

        rote = rote_module(self.con, self.pid, lid)                                       # A2437: nur sie rechnen die Hälften

        def pruefer(teil):
            ids = [p["id"] for p in teil]
            if not ids:                                                                  # A2404: „nur main“ – ein grüner Lauf genügt
                sha = self.git_repo("rev-parse", "main")[1].strip()
                frueher = gruen_auf(self.con, self.pid, self.e["gesamtlauf_befehl"], sha)
                if frueher:
                    return {"ok": True, "meldung": f"main grün in L{frueher} auf {sha[:8]} (kein neuer Lauf)"}
            self.teilungen += 1
            if self.teilungen > TEILUNGEN_MAX:
                return {"ok": None, "meldung": f"mehr als {TEILUNGEN_MAX} Teilungsläufe"}
            if ids:
                rr, _ = self.zusammensetzen(nur=set(ids))
                if [p["id"] for p in rr["drin"]] != ids:
                    return {"ok": False, "meldung": "Teilmenge lässt sich nicht genau so zusammensetzen"}
                s = self.stand(rr)
            else:                                                                        # A2404: main ohne Version (kein Paket, keine)
                buendel.baum_auf(self.repo, self.ziel, self.daten, "main")
                s = {"version": None, "sha": self.git("rev-parse", "HEAD")[1].strip(), "aufgaben": []}
            _ereignis(self.con, self.pid, ART, schritt="teil", version=s["version"], sha=s["sha"], aufgaben=s["aufgaben"])   # A2294: wem sein Lauf gehört
            rc, l, grund = self.gesamtlauf({**s, "nur_module": rote} if rote else s)     # A2279: Frist zählt nicht als rot; A2437: nur die roten
            if grund:
                return {"ok": None, "meldung": grund}
            gelaufen[tuple(ids)] = (s, l)
            buendel.baum_auf(self.repo, self.ziel, self.daten, "main")
            return {"ok": rc == 0, "meldung": f"Gesamtlauf L{l} rc {rc}", "waechter": self.waechter(l) if rc else "",
                    "rot": rote_module(self.con, self.pid, l) if rc else []}                   # A2377
        vor = {p["id"]: buendel._vor(self.con, p["id"]) for p in r["drin"]}
        z = zusammen(self.con, self.pid, self.repo, r["drin"])                                   # A2298
        for a, v in z["vor"].items():
            vor[a] = sorted(set(vor.get(a, [])) | set(v))
        paare = z["paare"]
        rot = {"meldung": f"Gesamtlauf L{lid} (Bündel) rot", "module": rote}             # A2377: läuft nicht noch einmal
        t = buendel_teilen.teilen(r["drin"], pruefer, vor, paare, rot=rot,
                                  beruehrt=beruehrt(self.repo, r["drin"], self.ziel) if rot["module"] else None)
        for b in t["befunde"]:
            befund(self.con, self.pid, b, "rot", {k: b.get(k) for k in ("agent", "zweig", "kopf", "meldung", "nach")})
        main = self.git_repo("rev-parse", "main")[1].strip() if t["status"] == buendel_teilen.BASIS_ROT else None   # A2888
        self.schritt("geteilt", schritt="geteilt", status=t["status"], frei=[p["id"] for p in t["frei"]],
                     befunde=[b["aufgabe"] for b in t["befunde"]], wartet=[p["id"] for p in t["wartet"]], laeufe=t["laeufe"], lauf=lid,
                     zusammen=paare, module=rote, **({"main": main} if main else {}))
        if t["status"] == buendel_teilen.GETEILT and t["frei"]:                                  # A2437: Ergebnis der Hälften an den Lead
            raus = ", ".join(f"A{b['aufgabe']}" for b in t["befunde"]) or "keins"
            _melden(self.con, self.pid, f"Bündel geteilt: {raus} raus, Rest live – Hälften nur mit {', '.join(rote) or 'dem ganzen Test'}"[:200],
                    f"Volltest L{lid} rot. Die Hälften rechneten "
                    + (f"nur die roten Module ({', '.join(rote)})" if rote else "den ganzen Testbefehl (keine roten Module erkennbar)")
                    + f" in {len(t['laeufe'])} Teil-Läufen.\nDraußen: {raus}.\nWeiter: " + ", ".join(f"A{p['id']}" for p in t["frei"])
                    + (f"\nWartet: " + ", ".join(f"A{p['id']}" for p in t["wartet"]) if t["wartet"] else ""))
        if t["status"] == buendel_teilen.WAECHTER:                                              # A2298: Befund an den Lead
            drin = ", ".join("A" + str(p["id"]) for p in r["drin"])
            _melden(self.con, self.pid, "Bündel: Teil im Wächter rot – nicht weiter geteilt",
                    f"{t['meldung']}\nIm Bündel: {drin} · Teil-Läufe: {len(t['laeufe'])}\n"
                    "Die Wächter-Fehler gelten für jeden Teil mit diesen Paketen – bitte das Paket mit dem Fehler zurückgeben.")
        if t["status"] != buendel_teilen.GETEILT or not t["frei"]:
            raise Abbruch(f"Bündel rot, Teilen ohne grünes Ergebnis ({t['status']}: {t['meldung'] or 'kein Paket grün'})")
        s, l = gelaufen[tuple(p["id"] for p in t["frei"])]
        return self.gruen(s, l)

    # Ablauf
    def los(self):
        from . import buendel
        h = hindernis(self.con, self.pid, eigener=True)
        if h:
            raise Abbruch(f"jetzt nicht: {h}")
        haengend = haengende_bereit(self.con, self.pid) if self.ausliefern else []   # A2455: erst die hängenden „bereit“-Bündel –
        for aelter in haengend[1:]:                                                     # ältere aufgelöst (CCamwTL #40826),
            self.aufloesen(aelter, "ein jüngeres liegt bereit")
        if haengend:                                                                    # das jüngste ausgeliefert, sonst neu
            alt = haengend[0]
            gleich = not alt["zurueckgestellt"] or self.stufe == BEREIT                 # A2895: zurückgestellt – nur der Anstoß „bereit“
            if alt["ff"] and alt["lauf"] and alt["drin"] and gleich:                     # (gleiche Pakete); sonst neu mit Gesamtlauf
                return self.bereit_ausliefern(alt)
            self.aufloesen(alt, "main bewegt" if not alt["ff"] else "andere Pakete")
        r, _ = self.zusammensetzen(nur=self.fix or self.pakete)
        if not r["drin"]:
            self.schritt("nichts", schritt="nichts", raus=[{"id": p["id"], "grund": p["grund"]} for p in r["raus"]])
            return "nichts"
        s = self.stand(r)
        if self.stufe == LIVE:                                                           # A2467: der Kurztest auf dem Paket-Stand zählt –
            kurz = self.kurztests(r)                                                     # kein zweiter Lauf
            if kurz:
                self.schritt(f"zusammengesetzt {s['version']}", schritt="zusammengesetzt", version=s["version"], sha=s["sha"],
                             aufgaben=s["aufgaben"], raus=s["raus"])
                self.schritt("Kurztest grün: " + ", ".join(f"L{x}" for x in kurz) + " – kein zweiter Lauf", schritt="kurztest", laeufe=kurz,
                             sha=s["sha"])
                return self.gruen(s, None, kurz)
        if self.stufe in ("fix", LIVE):                                                  # #40428: Fix nur mit Kurztest; A2467: ohne Kurztest
            s["nur_module"] = self.fix_module(s["sha"])                                  # die Tests der Änderung
        self.schritt(f"zusammengesetzt {s['version']}", schritt="zusammengesetzt", version=s["version"], sha=s["sha"], aufgaben=s["aufgaben"],
                     raus=s["raus"])
        rc, lid, grund = self.gesamtlauf(s)                                              # A2279: Frist einmal neu eingereiht
        if grund:
            raise Abbruch(f"Gesamtlauf: {grund}")
        self.schritt(f"Gesamtlauf L{lid} rc {rc}", schritt="gesamtlauf", lauf=lid, rc=rc, sha=s["sha"])
        if rc == 0:
            return self.gruen(s, lid)
        buendel.baum_auf(self.repo, self.ziel, self.daten, "main")
        return self.teilen(r, lid)

    def aufraeumen(self, fehler):
        """Nach einem Abbruch: Arbeitsbaum auf main, eigener Wartungsmodus aus, Meldung an den Lead."""
        from . import buendel, waechter
        try:
            buendel.baum_auf(self.repo, self.ziel, self.daten, "main")
        except Exception:                                              # noqa: BLE001 – die Meldung geht trotzdem
            pass
        w = waechter.zustand()["wartung"] or {}
        if w.get("kette") == os.getpid() or (w.get("kette") and waechter.wartung_von_kette()):
            waechter.wartung_aus()
        _ereignis(self.con, self.pid, ART, schritt="abgebrochen", grund=str(fehler)[:500], zweig=self.zweig, erledigt=self.erledigt)
        _melden(self.con, self.pid, f"Bündel ohne Agent abgebrochen: {str(fehler)[:120]}",
                f"{fehler}\nErledigt: {', '.join(self.erledigt) or 'nichts'}\n"
                + (f"Zweig {self.zweig} liegt noch (nicht ausgeliefert, main unverändert)." if self.zweig else "Kein Zweig angelegt, main unverändert.")
                + "\nWartungsmodus dieser Auslieferung ist aufgehoben.")


def kurztest_beleg(con, pid, zweig, sha):
    """A2467 (B3010 Punkt 1): Beleg für auslieferung.Kette.pruefen statt eines Gesamtlaufs – nur, wenn der Bündel-Prozess genau
    `zweig`@`sha` selbst freigegeben hat (Marke) und jeder seiner Kurztests grün fertig ist. Rückgabe: [Lauf-Nr.] oder None."""
    from . import betrieb
    if not marke(con, pid, zweig, sha):
        return None
    ids = []
    for r in con.execute("SELECT text FROM plan_ereignis WHERE projekt_id = ? AND art = ? AND von = 'AMW' AND text LIKE ? ORDER BY id DESC",
                         (pid, ART, '%"schritt": "freigabe"%')):
        d = json.loads(r[0] or "{}")
        if d.get("zweig") == zweig and d.get("sha") == sha:
            ids = [int(x) for x in d.get("kurztest") or []]
            break
    for i in ids:
        l = con.execute("SELECT status, rc, befehl FROM lauf WHERE id = ? AND projekt_id = ?", (i, pid)).fetchone()
        if not l or l["status"] != "fertig" or l["rc"] != 0 or not betrieb.ist_kurztest(l["befehl"]):
            return None
    return ids or None


def marke(con, pid, zweig, sha):
    """Hat dieser Prozess (und nur er) das Bündel `zweig`@`sha` selbst freigegeben? Für auslieferung.Kette.pruefen."""
    for r in con.execute("SELECT text FROM plan_ereignis WHERE projekt_id = ? AND art = ? AND von = 'AMW' AND text LIKE ? ORDER BY id DESC",
                         (pid, ART, '%"schritt": "freigabe"%')):
        d = json.loads(r[0] or "{}")
        if d.get("zweig") == zweig and d.get("sha") == sha:
            return True
    return False


def haengende_bereit(con, pid):
    """A2455 (SweepIt3D 0.2.0): Bündel, die bei „bereit“ endeten und weder ausgeliefert noch aufgelöst sind – jüngstes zuerst, je
    {"zweig", "version", "sha", "drin", "lauf", "ff"}. ff: main ist Vorfahre des Bündels (main hat sich seit dem Zusammensetzen nicht
    bewegt). Von Hand ausgeliefert (Tag da oder main enthält es) oder Zweig nicht mehr da: nicht dabei. Nur lesen."""
    from . import buendel, buendel_version
    repo = kern.projekt_ordner(con, pid)
    if not repo:
        return []
    erledigt, aus = set(), []
    for r in con.execute("SELECT text FROM plan_ereignis WHERE projekt_id = ? AND art = ? AND (text LIKE ? OR text LIKE ? OR text LIKE ? OR text LIKE ?)"
                         " ORDER BY id DESC LIMIT 200", (pid, ART, '%"schritt": "bereit"%', '%"schritt": "ausgeliefert"%', '%"schritt": "aufgeloest"%',
                                                         f'%"schritt": "{ZURUECK}"%')):
        try:
            d = json.loads(r["text"] or "{}")
        except ValueError:
            continue
        zweig = d.get("zweig") if isinstance(d, dict) else None
        if not zweig or zweig in erledigt:
            continue
        erledigt.add(zweig)                                                        # jüngstes Ereignis je Zweig zählt
        if d.get("schritt") not in ("bereit", ZURUECK):
            continue
        try:
            v = buendel._vermerk(con, pid, zweig)
            git = lambda *a: buendel_version._git(repo, *a, ok=None)               # noqa: E731
            rc, sha, _ = git("rev-parse", "--verify", "--quiet", f"refs/heads/{zweig}^{{commit}}")
            if rc != 0 or sha.strip() != v["sha"]:
                continue                                                           # Zweig weg oder verschoben: nichts raten
            version = d.get("version") or v["version"]
            if git("rev-parse", "--verify", "--quiet", f"refs/tags/v{version}")[0] == 0 or git("merge-base", "--is-ancestor", v["sha"], "main")[0] == 0:
                continue                                                           # von Hand ausgeliefert
            ff = git("merge-base", "--is-ancestor", "main", v["sha"])[0] == 0
        except Exception:                                                          # noqa: BLE001 – ohne Repo/Vermerk: hängt nicht
            continue
        aus.append({"zweig": zweig, "version": version, "sha": v["sha"], "drin": list(v.get("drin") or []), "lauf": d.get("lauf"), "ff": ff,
                    "zurueckgestellt": d.get("schritt") == ZURUECK})
    return aus


def haengendes_bereit(con, pid):
    """Das jüngste hängende „bereit“-Bündel oder None (haengende_bereit)."""
    alle = haengende_bereit(con, pid)
    return alle[0] if alle else None


ENDE = ("ausgeliefert", "bereit", "abgebrochen", "nichts")


def ablaeufe(con, pid, grenze=20):
    """A2127 (Kleinprobe D1898 v3): die letzten Auslieferungen aus den Ereignissen, jüngste zuerst – nur lesen. Je Ablauf:
    beginn, ende (ausgeliefert|bereit|abgebrochen|nichts, None = läuft noch), ende_utc, version, drin, befunde [{aufgabe, art, an,
    nach, dateien, zeit}], gesamtlaeufe [{lauf, rc, zeit}], geteilt ({status, frei, befunde} oder None), basis_rot (main selbst rot),
    grund (beim Abbruch), lauf (der grüne Gesamtlauf). Befunde gehören zu dem Ablauf, in dessen Zeit sie fallen."""
    zeilen = con.execute("SELECT id, zeit_utc, art, aufgabe_id, text FROM plan_ereignis WHERE projekt_id = ? AND art IN (?, ?) ORDER BY id DESC LIMIT ?",
                         (pid, ART, BEFUND, grenze * 40)).fetchall()
    aus = []
    for r in reversed(zeilen):
        try:
            d = json.loads(r["text"] or "{}")
        except ValueError:
            continue
        if not isinstance(d, dict):
            continue
        if r["art"] == ART and d.get("schritt") == "angestossen":
            a = {"id": r["id"], "beginn": r["zeit_utc"], "ende": None, "ende_utc": None, "version": None, "drin": [], "befunde": [],
                 "gesamtlaeufe": [], "geteilt": None, "basis_rot": False, "grund": None, "lauf": None}
            aus.append(a)
            continue
        if not aus:
            continue
        a = aus[-1]
        if r["art"] == BEFUND:
            a["befunde"].append({"aufgabe": d.get("aufgabe") or r["aufgabe_id"], "art": d.get("art"), "an": d.get("an"), "nach": d.get("nach") or [],
                                 "dateien": d.get("dateien") or [], "zeit": r["zeit_utc"]})
            continue
        s = d.get("schritt")
        if s == "zusammengesetzt":
            a.update(version=d.get("version"), drin=list(d.get("aufgaben") or []), zusammengesetzt=r["zeit_utc"])
        elif s == "gesamtlauf":
            a["gesamtlaeufe"].append({"lauf": d.get("lauf"), "rc": d.get("rc"), "zeit": r["zeit_utc"]})
        elif s == "geteilt":
            a["geteilt"] = {"status": d.get("status"), "frei": d.get("frei") or [], "befunde": d.get("befunde") or [], "zeit": r["zeit_utc"]}
            a["basis_rot"] = d.get("status") == "basis_rot"
            if d.get("status") == "geteilt" and d.get("frei"):
                a["drin"] = list(d["frei"])                  # nach dem Teilen geht nur der freie Teil weiter
        elif s == "freigabe":
            a.update(freigabe=r["zeit_utc"], drin=list(d.get("aufgaben") or a["drin"]), lauf=d.get("lauf"))
        elif s in ENDE:
            a.update(ende=s, ende_utc=r["zeit_utc"], version=d.get("version") or a["version"], grund=d.get("grund"))
            if d.get("lauf"):
                a["lauf"] = d["lauf"]
    return list(reversed(aus))[:grenze]


def ausfuehren(con, pid, rechnen=None, kette=None, warte=None):
    """Ein Durchgang mit Aufräumen. Rückgabe: „ausgeliefert“ | „bereit“ | „nichts“ | „abgebrochen“ | „besetzt“ (A2294: ein anderer
    Ablauf dieses Projekts lebt – dann fasst dieser nichts an, auch den Arbeitsbaum nicht)."""
    from . import buendel
    sid = _uebernehmen(con, pid)
    if sid is None:
        _ereignis(con, pid, ART, schritt="besetzt", grund="ein anderer Ablauf dieses Projekts läuft", prozess=os.getpid())
        return "besetzt"
    halt = threading.Event()
    threading.Thread(target=_herzschlag, args=(con.execute("PRAGMA database_list").fetchone()[2], sid, halt), daemon=True).start()
    ende = "abgebrochen"
    try:
        l = Lauf(con, pid, rechnen, kette, warte)
        try:
            ende = l.los()
            return ende
        except Exception as x:                                         # noqa: BLE001 – jeder Abbruch wird gemeldet
            l.aufraeumen(f"{type(x).__name__}: {x}" if not isinstance(x, kern.AmwFehler) else str(x))
            return "abgebrochen"
        finally:
            if l.zweig:
                buendel._ende(con, pid, l.zweig, {"ohne_agent": True})
    finally:
        halt.set()
        sperre_frei(con, sid, ende)


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    con = db.verbinde()
    try:
        ausfuehren(con, int(argv[0]))
    finally:
        con.close()


if __name__ == "__main__":
    main()
