"""Läufe überleben den Warte-Prozess (A1640) und die AMW lernt ihren Bedarf (A1641) – im Dienst, je Runde.

- Übernehmen: Ein Lauf von „amw lauf ausfuehren“ ist dran, aber sein Warte-Prozess im Fenster des Agenten lebt nicht mehr
  (Claude Code beendet Hintergrund-Prozesse bei knappem Speicher). Dann startet der Dienst genau den beim Einreihen
  gespeicherten Befehl im gespeicherten Ordner – nie etwas anderes. Die Ausgabe geht direkt in die Ergebnis-Datei, am Ende
  steht der Lauf mit seinem Rückgabewert da und der Agent bekommt eine Meldung (die einzige, die ihn weckt).
  Läufe mit Fenster (Bildschirm) übernimmt der Dienst nicht.
- Umgebung: die des Dienstes ohne AMW_AGENT, AMW_PROJEKT und alles von Claude Code (CLAUDE_CODE_*) – gespeichert wird keine.
- Neustart des Dienstes: Lebt ein vom Dienst gestarteter Befehl noch, passt die neue Runde weiter auf ihn auf (Rückgabewert
  dann unbekannt); ist er weg, endet der Lauf mit diesem Hinweis. Die Nummer allein zählt nicht – auch die Startzeit (A2074).
- Tote Läufe (Rechner-Neustart, Warte-Prozess weg): laufabbruch, zu Beginn jeder Runde.
- Läufe der AMW selbst (A3014: Nachtlauf, Bündel, Kurztest der Prüfbitte – betrieb.selbst_gestartet) rechnet der Dienst nie ohne
  ihren Besitzer: ist der Warte-Prozess weg (Dienst neu), gilt der Lauf als „Warte-Prozess weg“ abgebrochen; die AMW setzt ihn auf
  ihrem eigenen Weg neu an. Keine Ordner-Prüfung wie bei Agenten-Läufen.
- Spitze: je laufendem Lauf mit bekanntem Prozess der belegte Speicher des Prozessbaums, das Maximum steht in lauf.spitze_gb.
- Keine feste Testzeit (A2386, Marcel W2564): ein Gesamtlauf hat keine Frist mehr, es sei denn, jemand wählt sie bewusst (--frist
  oder Projekt-Einstellung gesamtlauf_frist_min, Vorgabe 0 = keine); das Ende geht dann als AMW_LAUF_ENDE an den Befehl. Statt der
  Uhr zählt die Stille: amw.testlauf schreibt spätestens alle 5 min eine Zeile und beendet hängende Arbeiter nach 10 min Stille
  selbst (Einstellungen › Läufe). Steht die Ausgabe eines Gesamtlaufs noch einen Takt länger ganz still (Vorgabe 15 min), hängt der
  Lauf selbst – dann endet er mit rc 124.
  Endet ein Gesamtlauf mit rc 124, bekommt der Lead eine Meldung mit dem zuletzt laufenden Modul.
- Frist zählt nicht als rot (A2279): steht ein vom Dienst gerechneter Gesamtlauf an der Frist, reiht der Dienst denselben Befehl
  einmal neu ein (Ereignis lauf_frist_neu, Wartegründe gehen mit, der Agent erfährt es); erst die zweite Frist meldet er dem Lead.
"""
import json
import logging
import os
import re
import shutil
import subprocess
import threading
import time

from . import anfragezeit, belegung, betrieb, db, kern

log = logging.getLogger("amw.laufdienst")
PRUEF_S = 5
RC_FRIST, RC_BEENDET = 124, 202          # wie „amw lauf ausfuehren“


def umgebung():
    """Umgebung für einen Dienst-Lauf: die des Dienstes, ohne Kennung des Agenten und ohne alles von Claude Code; mit der festen
    Datei der Testdauern (A3044 – der Lauf bekommt einen eigenen TEMP, die Messwerte bleiben die des Dienstes)."""
    from . import testlauf
    return {**{k: v for k, v in os.environ.items()
               if k not in ("AMW_AGENT", "AMW_PROJEKT") and not k.startswith("CLAUDE_CODE_") and k != "CLAUDECODE"},
            "AMW_TESTDAUER": testlauf.dauer_pfad()}


# A2370 (Marcel 02.12. 06:03–06:06, B2955, W2550): Testläufe hinterließen ~60 GB in %TEMP% auf C: (Edge entpackt bei jedem Start
# nach msedge_chrome_Unpacker_*, tempfile der Tests). Wer TEMP anlegt, räumt es weg: jeder Lauf bekommt einen eigenen TEMP-Ordner an
# EINEM festen Ort je Projekt im Work-Verzeichnis – <Work>/<projekt-kurzname>/temp/L<nr> (heute F:\amw-work\amw\temp\L<nr>) –,
# Edge und die Tests erben TEMP/TMP, und nach dem Lauf (grün, rot, Abbruch) löscht die AMW genau diesen Ordner: nur Ordner, die sie
# selbst angelegt hat (Name L<nr> und Marke darin). Was ein Abbruch liegen lässt, räumt die Runde des Laufdienstes (auch gleich nach
# dem Dienststart) nach. Das Work-Verzeichnis ist fest: „amw-work“ neben dem Ordner der AMW (AMW_WORK nur für Tests).
TEMP_ORDNER, TEMP_MARKE = "temp", ".amw-lauf-temp"
TEMP_NAME = re.compile(r"L\d+|lauf-temp")              # L<nr>: Lauf der Schlange; lauf-temp: im Prüfordner der Prüfung C


def work_ordner():
    """Das Work-Verzeichnis: „amw-work“ neben dem Ordner der AMW (der Ordner über daten/ der Datenbank) – heute F:/amw-work."""
    if os.environ.get("AMW_WORK"):
        return os.environ["AMW_WORK"]
    amw = os.path.dirname(os.path.dirname(os.path.abspath(db.db_pfad())))     # F:\amw\daten\amw.db → F:\amw
    return os.path.join(os.path.dirname(amw), "amw-work")


def temp_wurzel(con, pid):
    """Der feste TEMP-Ort eines Projekts: <Arbeitsordner des Projekts>/temp (A2847, Marcel 12.12.: alles Temporäre im Arbeitsordner);
    ohne Arbeitsordner wie bisher <Work>/<projekt-kurzname>/temp."""
    arbeit = kern.arbeitsorte(con, pid)[1]
    if arbeit:
        return os.path.join(arbeit, TEMP_ORDNER)
    r = con.execute("SELECT name FROM projekt WHERE id = ?", (pid,)).fetchone()
    return os.path.join(work_ordner(), db.kurzname(r[0] if r else "", f"projekt-{pid}"), TEMP_ORDNER)


def temp_an(con, pid, lid, env=None):
    """Eigener TEMP-Ordner für Lauf `lid`: anlegen (mit Marke), TEMP/TMP/TMPDIR in die Umgebung. Rückgabe (Umgebung, Ordner) –
    geht der Ordner nicht anzulegen, bleibt die Umgebung, wie sie war (Ordner None): der Lauf rechnet trotzdem."""
    return _temp_anlegen(os.path.join(temp_wurzel(con, pid), f"L{lid}"), env)


def temp_bei(eltern, env=None):
    """Eigener TEMP-Ordner <eltern>/lauf-temp (Prüfung C: im Prüfordner auf dem Datenlaufwerk). Rückgabe wie temp_an."""
    return _temp_anlegen(os.path.join(eltern, "lauf-temp"), env)


def _temp_anlegen(ordner, env):
    from . import sicherung
    env = sicherung.ohne_anmeldung(os.environ if env is None else env)   # A2976: kein Anmeldefenster aus einem Lauf, auch nicht von Kindern
    try:
        os.makedirs(ordner, exist_ok=True)
        with open(os.path.join(ordner, TEMP_MARKE), "w", encoding="utf-8") as f:
            f.write("AMW\n")
    except OSError as e:
        log.warning("Eigener TEMP-Ordner %s geht nicht anzulegen: %s", ordner, e)
        return env, None
    for k in ("TEMP", "TMP", "TMPDIR"):
        env[k] = ordner
    return env, ordner


def temp_weg(ordner, versuche=5):
    """Den TEMP-Ordner eines Laufs wegräumen – nur einen, den die AMW selbst angelegt hat (Name L<nr>, Marke darin). Ein Browser
    gibt seine Dateien manchmal erst kurz nach dem Ende frei: einige Versuche. Rückgabe: True, wenn er weg ist."""
    if not ordner or not TEMP_NAME.fullmatch(os.path.basename(os.path.normpath(ordner))) \
            or not os.path.isfile(os.path.join(ordner, TEMP_MARKE)):
        return False
    for i in range(versuche):
        shutil.rmtree(ordner, ignore_errors=True)
        if not os.path.exists(ordner):
            return True
        if i + 1 < versuche:
            time.sleep(min(2, 0.2 * (i + 1)))
    log.info("TEMP-Ordner %s noch nicht ganz weg (Dateien belegt) – die Runde des Laufdienstes räumt ihn nach", ordner)
    return False


# A2556 (Marcel 17:40 über TL #41996): Ein Agent legte Probe-Ordner direkt unter der Laufwerkswurzel an (F:/<ordner>) – dort fragt
# Claude Code selbst ein rm -rf mit festem Pfad nach („critical path“) und lehnt nach der Frist ab. Automatismus statt Gebot: die AMW
# gibt jedem Agenten im Pflicht-Kontext seinen Temp-Pfad vor – <Work>/<projekt>/temp/agenten/<kennung> (mit Marke) – und räumt ihn
# weg, sobald der Agent keine aktive oder ruhende Sitzung mehr hat (temp_aufraeumen).
AGENT_TEMP, AGENT_MARKE = "agenten", ".amw-agent-temp"


def agent_temp(con, pid, kennung):
    """A2556: der Temp-Pfad des Agenten `kennung` im Arbeitsordner des Projekts – angelegt (mit Marke). None, wenn er nicht anzulegen
    geht (dann nennt der Pflicht-Kontext keinen)."""
    ordner = os.path.join(temp_wurzel(con, pid), AGENT_TEMP, db.kurzname(kennung, "agent"))
    try:
        os.makedirs(ordner, exist_ok=True)
        marke = os.path.join(ordner, AGENT_MARKE)
        if not os.path.isfile(marke):
            with open(marke, "w", encoding="utf-8") as f:
                f.write("AMW\n")
    except OSError as e:
        log.warning("Temp-Pfad %s für %s geht nicht anzulegen: %s", ordner, kennung, e)
        return None
    return ordner


def _agent_temp_weg(con, pid, wurzel):
    """A2556: Temp-Pfade von Agenten ohne aktive oder ruhende Sitzung wegräumen – nur Ordner mit Marke. Rückgabe: Zahl."""
    aktiv = {db.kurzname(k, "agent") for (k,) in con.execute(
        "SELECT a.kennung FROM sitzung s JOIN agent a ON a.id = s.agent_id WHERE a.projekt_id = ? AND s.zustand IN ('aktiv', 'ruht')",
        (pid,))}
    n = 0
    try:
        eintraege = list(os.scandir(os.path.join(wurzel, AGENT_TEMP)))
    except OSError:
        return 0
    for e in eintraege:
        if e.is_dir(follow_symlinks=False) and e.name not in aktiv and os.path.isfile(os.path.join(e.path, AGENT_MARKE)):
            shutil.rmtree(e.path, ignore_errors=True)
            n += not os.path.exists(e.path)
    return n


def temp_aufraeumen(con):
    """Liegengebliebene TEMP-Ordner beendeter Läufe (Dienst neu, Abbruch, Datei belegt) wegräumen, dazu die Temp-Pfade von Agenten
    ohne aktive Sitzung (A2556). Rückgabe: Zahl der Ordner."""
    offen = {r[0] for r in con.execute("SELECT id FROM lauf WHERE status IN ('angemeldet', 'laeuft')")}
    pids = [pid for (pid,) in con.execute("SELECT id FROM projekt").fetchall()]
    wurzeln = {temp_wurzel(con, pid) for pid in pids}
    n = sum(_agent_temp_weg(con, pid, temp_wurzel(con, pid)) for pid in pids)
    for w in sorted(wurzeln):
        try:
            eintraege = list(os.scandir(w))
        except OSError:
            continue
        for e in eintraege:
            if e.is_dir(follow_symlinks=False) and re.fullmatch(r"L\d+", e.name) and int(e.name[1:]) not in offen \
                    and temp_weg(e.path, 1):
                n += 1
    return n


FRIST_GESAMTLAUF_MIN = 0                 # A2386: keine Vorgabe-Frist – nur noch als bewusste Wahl (Projekt-Einstellung)
STILLE_S = 15 * 60                       # A2386: Vorgabe – Lebenszeichen + Gnadenfrist + noch ein Lebenszeichen (5 + 5 + 5 min)
SHELLS = ("sh", "bash")


def stille_s():
    """Sekunden ohne neue Ausgabe, nach denen ein Gesamtlauf als hängend gilt: AMW_LAUF_STILLE_S (Zeitraffer in Tests), sonst aus
    Einstellungen › Läufe: amw.testlauf beendet hängende Arbeiter selbst nach Lebenszeichen + Gnadenfrist und schreibt spätestens nach
    einem Lebenszeichen-Takt eine Zeile – erst nach noch einem Takt Stille hängt der Lauf selbst (Vorgabe 15 min)."""
    try:
        s = float(os.environ.get("AMW_LAUF_STILLE_S") or 0)
    except ValueError:
        s = 0
    if s > 0:
        return s
    try:
        from . import einstellungen
        return (2 * float(einstellungen.wert("lauf_lebenszeichen_min")) + float(einstellungen.wert("lauf_gnadenfrist_min"))) * 60
    except Exception:                                   # noqa: BLE001 – ohne lesbare Einstellung gilt die Vorgabe
        return STILLE_S


def still_seit(pfad, start):
    """Sekunden seit der letzten Änderung der Ausgabe-Datei (frühestens seit `start`, time.time()-Sekunden)."""
    try:
        return time.time() - max(os.path.getmtime(pfad), start)
    except (OSError, TypeError):
        return time.time() - start


def still_grund(sekunden):
    return f"Ausgabe seit {sekunden / 60:.0f} min still (kein Lebenszeichen)"


def befehl_mit_stille(befehl, ordner, env, aus):
    """A2386: einen Gesamtlauf-Befehl (eine Zeile für die Shell) rechnen, ohne feste Frist. Seine Ausgabe geht in die offene Datei
    `aus`; steht sie stille_s() Sekunden ganz still, wird der Befehl samt Kindern beendet. Rückgabe (rc, Grund oder None)."""
    start = time.time()
    proc = subprocess.Popen(befehl, shell=True, cwd=ordner, env=env, stdout=aus, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), start_new_session=os.name != "nt")
    grenze = stille_s()
    while proc.poll() is None:
        try:
            proc.wait(timeout=min(PRUEF_S, max(grenze / 10, 0.1)))
        except subprocess.TimeoutExpired:
            pass
        still = still_seit(aus.name, start)
        if proc.poll() is None and still > grenze:
            _baum_beenden(proc.pid)
            try:
                proc.wait(timeout=30)
            except subprocess.TimeoutExpired:
                pass
            return RC_FRIST, still_grund(still)
    return proc.returncode, None


def mit_pipefail(befehl):
    """A2182: Ein Lauf über sh -c '… | grep …' meldete den Rückgabewert des letzten Gliedes (grep, cut) – ein roter Test wurde
    so zu rc 0. Vor das Skript einer sh/bash -c-Zeile kommt deshalb „set -o pipefail;“: das rc ist dann das letzte, das nicht 0 ist.
    Andere Befehle bleiben, wie sie sind."""
    if len(befehl) < 3 or befehl[1] != "-c":
        return befehl
    name = os.path.basename(str(befehl[0])).lower()
    if (name[:-4] if name.endswith(".exe") else name) not in SHELLS or "pipefail" in befehl[2]:
        return befehl
    return [befehl[0], befehl[1], "set -o pipefail; " + befehl[2], *befehl[3:]]


def ist_gesamtlauf(con, pid, befehl, beschreibung=""):
    """Ist dieser Befehl die ganze Suite (freigabereif.ist_gesamtlauf; der Befehl als Liste wie beim Einreihen)?"""
    from . import freigabereif
    try:
        return freigabereif.ist_gesamtlauf(con, pid, {"befehl": json.dumps(list(befehl)), "beschreibung": beschreibung or ""})
    except Exception:                                   # nie den Lauf stören
        return False


def gesamtlauf_frist(con, pid):
    """Vorgabe-Frist eines Gesamtlaufs in Minuten (Projekt-Einstellung gesamtlauf_frist_min, sonst 0 = keine – A2386)."""
    try:
        e = json.loads(con.execute("SELECT einstellungen FROM projekt WHERE id = ?", (pid,)).fetchone()[0] or "{}")
        v = e.get("gesamtlauf_frist_min")
        return FRIST_GESAMTLAUF_MIN if v is None or v == "" else float(v)
    except (TypeError, ValueError):
        return FRIST_GESAMTLAUF_MIN


def frist_melden(con, pid, lid, agent, beschreibung, pfad, aufgabe_id=None, grund=None):
    """Gesamtlauf mit rc 124 (Frist oder – A2386 – Ausgabe zu lange still): Meldung an den Lead (sonst an den Agenten), welches Modul
    und welcher Test zuletzt liefen."""
    from . import testlauf
    try:
        with open(pfad, encoding="utf-8", errors="replace") as f:
            zeilen = testlauf.haenger(f.read())
    except (OSError, TypeError):
        zeilen = []
    an = kern.lead(con, pid) or agent
    kurz = f"L{lid} Gesamtlauf {'ohne Lebenszeichen' if grund and 'still' in grund else 'an der Frist'} beendet (rc 124): " \
        + (zeilen[0][:90] if zeilen else "Stand unbekannt")
    text = (f"{betrieb.kurzfassung(beschreibung, 120)} · von {agent}\n" + (f"{grund}\n" if grund else "")
            + ("\n".join(zeilen[:8]) or "Keine Zeile „Läuft gerade“ in der Ausgabe.")
            + f"\nAusgabe: {pfad}")
    try:
        with db.schreiben(con):
            kern._posten(con, pid, "AMW", an, "meldung", kurz[:200], text, aufgabe_id=aufgabe_id)
    except kern.AmwFehler as e:
        log.warning("L%s: Frist-Meldung ging nicht: %s", lid, e)


FRIST_NEU = "lauf_frist_neu"            # A2279: plan_ereignis {alt, neu} – ein Gesamtlauf an der Frist, einmal neu eingereiht


def frist_neu_einreihen(con, l):
    """A2279 (Lead F5419 A): ein vom Dienst gerechneter Gesamtlauf an der Frist zählt nicht als rot – einmal mit demselben Befehl im
    selben Ordner neu einreihen (wer auf ihn wartete, wartet auf den neuen), der Agent erfährt es. Ist er selbst schon so ein
    neuer Lauf, None: dann bekommt der Lead die Frist-Meldung. Rückgabe: Nummer des neuen Laufs oder None."""
    from . import wartegrund
    pid, lid = l["projekt_id"], l["id"]
    for r in con.execute("SELECT text FROM plan_ereignis WHERE projekt_id = ? AND art = ?", (pid, FRIST_NEU)):
        try:
            if json.loads(r["text"] or "{}").get("neu") == lid:
                return None                             # schon die Wiederholung – zweite Frist
        except ValueError:
            continue
    try:
        befehl = json.loads(l["befehl"] or "[]")
    except ValueError:
        befehl = []
    if not befehl or not l["ordner"] or darf_ausfuehren(con, l):
        return None
    try:
        neu = betrieb.lauf_start(con, pid, l["agent"], f"{l['beschreibung']} (neu nach der Frist von L{lid})"[:500], None, bool(l["schwer"]),
                                 False, l["aufgabe_id"], warten=True, erwartet_min=l["erwartet_min"], braucht_gb=l["braucht_gb"],
                                 befehl=befehl, ordner=l["ordner"], frist_min=l["frist_min"])
    except kern.AmwFehler as e:
        log.info("L%s: nach der Frist nicht neu eingereiht: %s", lid, e)
        return None
    with db.schreiben(con):
        db.einfuegen(con, "plan_ereignis", projekt_id=pid, zeit_utc=db.jetzt(), von="AMW", art=FRIST_NEU, aufgabe_id=l["aufgabe_id"],
                     text=json.dumps({"alt": lid, "neu": neu}))
        wartegrund.lauf_ersetzen(con, pid, lid, neu)
        kern._posten(con, pid, "AMW", l["agent"], "meldung", f"L{lid} an der Frist – als L{neu} einmal neu eingereiht"[:200],
                     f"{betrieb.kurzfassung(l['beschreibung'], 160)}\nEin Gesamtlauf an der Frist zählt nicht als rot (A2279). L{neu} rechnet "
                     "denselben Befehl im selben Ordner – nicht selbst starten. Steht auch er an der Frist, bekommt der Lead eine Meldung.",
                     aufgabe_id=l["aufgabe_id"])
    return neu


def ergebnis_pfad(l):
    """Die gespeicherte Ergebnis-Datei, sonst daten/laeufe/L<nr>.txt neben der Datenbank."""
    if l["ergebnis_datei"]:
        return l["ergebnis_datei"]
    ordner = os.path.join(os.path.dirname(db.db_pfad()), "laeufe")
    os.makedirs(ordner, exist_ok=True)
    return os.path.join(ordner, f"L{l['id']}.txt")


def _baum_beenden(prozess_id):
    """Den selbst gestarteten Befehl samt Kindern beenden (nur eigene Prozesse des Dienstes)."""
    if os.name == "nt":
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(prozess_id)], capture_output=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    else:
        import signal
        try:
            os.killpg(prozess_id, signal.SIGKILL)
        except OSError:
            pass


def darf_ausfuehren(con, l):
    """Grund, warum der Dienst diesen Lauf NICHT ausführen darf – oder None (TL D982): Agent entfernt oder angehalten; Ordner
    nicht innerhalb seines Arbeitsordners oder eines Zusatzordners (aufgelöster Pfad, keine Umwege über ..)."""
    a = con.execute("SELECT ordner, zusatzordner, entfernt_utc FROM agent WHERE projekt_id = ? AND kennung = ?",
                    (l["projekt_id"], l["agent"])).fetchone()
    if not a or a["entfernt_utc"]:
        return f"{l['agent']} ist entfernt"
    if kern.halt_gilt(con, l["projekt_id"], l["agent"]):
        return "HALT gilt"
    if not l["ordner"]:
        return "kein Ordner gespeichert"
    try:
        zusatz = json.loads(a["zusatzordner"] or "[]")
    except ValueError:
        zusatz = []
    basen = [b for b in [a["ordner"], *zusatz] if b]
    if not basen:
        return f"für {l['agent']} ist kein Arbeitsordner eingetragen"
    norm = lambda x: os.path.normcase(os.path.realpath(x))
    ziel = norm(l["ordner"])
    for b in basen:
        try:
            if os.path.commonpath([ziel, norm(b)]) == norm(b):
                return None
        except ValueError:                              # anderes Laufwerk
            continue
    return f"Ordner {l['ordner']} liegt nicht im Arbeitsordner von {l['agent']}"


def _letzte_zeile(pfad):
    try:
        with open(pfad, encoding="utf-8", errors="replace") as f:
            zeilen = [z.strip() for z in f.readlines()[-20:] if z.strip() and not z.startswith("# ")]
        return zeilen[-1][:200] if zeilen else ""
    except OSError:
        return ""


def _abschliessen(con, l, rc, pfad, grund=None, rc_bekannt=True, stand=None):
    """Lauf beenden, Fuß in die Ergebnis-Datei, Meldung an den Agenten."""
    try:
        with open(pfad, "a", encoding="utf-8") as f:
            f.write(f"# Ende: {time.strftime('%Y-%m-%d %H:%M:%S')} · rc {rc if rc_bekannt else '?'}"
                    + (f" · abgebrochen: {grund}" if grund else "") + " · gerechnet vom Dienst\n")
    except OSError:
        pass
    letzte = _letzte_zeile(pfad)
    text = (f"rc {rc if rc_bekannt else '?'}" + (f" · {stand}" if stand else "") + f" · Ausgabe: {pfad}" + (f" · {letzte}" if letzte and not grund else "")
            + (f" · abgebrochen: {grund}" if grund else ""))[:500]
    jetzt = betrieb.lauf_zeile(con, l["projekt_id"], l["id"])
    if jetzt["status"] == "laeuft":
        betrieb.lauf_ende(con, l["projekt_id"], l["agent"], l["id"], rc if rc_bekannt else None, text, abgebrochen=bool(grund),
                          unbekannt=not rc_bekannt, melden=False)
    kurz = (f"L{l['id']} {'abgebrochen' if grund else 'fertig'}, rc {rc if rc_bekannt else '?'} – vom Dienst gerechnet "
            f"(dein Warte-Prozess war weg): {betrieb.kurzfassung(l['beschreibung'], 70)}")
    text = f"Ausgabe: {pfad}" + (f"\n{letzte}" if letzte else "")
    from . import wartegrund
    warten = wartegrund.wartet_auf_lauf(con, l["projekt_id"], l["id"])    # A2074: ohne Ergebnis bleibt der Grund offen – eine Nachricht
    if warten:
        text += wartegrund.warteliste(l["id"], warten)
        an = dict.fromkeys([kern.lead(con, l["projekt_id"])] + [a["agent"] for a in warten])
        an = [k for k in an if k and k != l["agent"] and con.execute("SELECT 1 FROM agent WHERE projekt_id = ? AND kennung = ?"
                                                                     " AND entfernt_utc IS NULL", (l["projekt_id"], k)).fetchone()]
        if an:
            with db.schreiben(con):
                kern._posten(con, l["projekt_id"], "AMW", ",".join(an), "meldung", kurz, text)
    try:
        with db.schreiben(con):
            kern._posten(con, l["projekt_id"], "AMW", l["agent"], "meldung", kurz, text, aufgabe_id=l["aufgabe_id"])
    except kern.AmwFehler:                              # Agent entfernt: dann erfährt es sein Lead
        lead = kern.lead(con, l["projekt_id"])
        if lead and lead != l["agent"]:
            with db.schreiben(con):
                kern._posten(con, l["projekt_id"], "AMW", lead, "meldung", kurz, text)


def rechnen(lid):
    """Faden des Dienstes: genau den gespeicherten Befehl im gespeicherten Ordner ausführen und den Lauf abschließen."""
    con = db.verbinde()
    try:
        l = con.execute("SELECT * FROM lauf WHERE id = ?", (lid,)).fetchone()
        befehl = mit_pipefail(json.loads(l["befehl"]))      # A2182: eine Pipe verschluckt kein rot mehr
        pfad = ergebnis_pfad(l)
        with anfragezeit.taetig("Lauf-Start"):         # A2680: Messung der Seitenanfragen nennt es als gleichzeitig
            stand = betrieb.stand_text(betrieb.pruefstand(befehl, l["ordner"]))   # was beim Start wirklich dort liegt (TL #24259)
        with open(pfad, "w", encoding="utf-8", errors="replace") as f:
            f.write(f"# AMW L{lid} · {l['agent']} · {l['beschreibung']}\n# Befehl: {' '.join(befehl)}\n"
                    f"# Ordner: {l['ordner']}\n# {stand}\n# Start: {time.strftime('%Y-%m-%d %H:%M:%S')} · gerechnet vom Dienst (Warte-Prozess war weg)\n")
        eins = len(befehl) == 1
        gesamt = ist_gesamtlauf(con, l["projekt_id"], befehl, l["beschreibung"])
        frist_min = l["frist_min"] or (gesamtlauf_frist(con, l["projekt_id"]) if gesamt else None)
        frist = time.time() + frist_min * 60 if frist_min else None
        env, temp = temp_an(con, l["projekt_id"], lid, umgebung())   # A2370: eigener TEMP auf dem Platz-Laufwerk
        if frist:                                       # A2051: der Gesamtlauf hört kurz vorher selbst auf
            env["AMW_LAUF_ENDE"] = str(int(frist))
        try:
            with open(pfad, "a", encoding="utf-8", errors="replace") as aus, anfragezeit.taetig("Lauf-Start"):
                proc = subprocess.Popen(befehl[0] if eins else befehl, shell=eins, cwd=l["ordner"] or None, env=env,
                                        stdout=aus, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), start_new_session=os.name != "nt")
        except OSError as e:
            temp_weg(temp)
            _abschliessen(con, l, 127, pfad, f"Start fehlgeschlagen: {e}")
            return
        belegung.lauf_merken(lid, proc.pid)
        log.info("L%s: Befehl gestartet (PID %s)", lid, proc.pid)
        grund, rc_grund = None, None
        start = time.time()
        while proc.poll() is None:
            time.sleep(PRUEF_S)
            if proc.poll() is not None:
                break
            s = con.execute("SELECT status FROM lauf WHERE id = ?", (lid,)).fetchone()["status"]
            if s != "laeuft":
                grund, rc_grund = f"L{lid} wurde beendet ({s})", RC_BEENDET
            elif frist and time.time() >= frist:
                grund, rc_grund = f"Frist {frist_min:g} min erreicht", RC_FRIST
            elif gesamt and still_seit(pfad, start) > stille_s():      # A2386: Stille der Ausgabe statt Uhrzeit
                grund, rc_grund = still_grund(still_seit(pfad, start)), RC_FRIST
            if grund:
                _baum_beenden(proc.pid)
                try:
                    proc.wait(timeout=30)
                except subprocess.TimeoutExpired:
                    pass
                break
        belegung.lauf_vergessen(lid)
        temp_weg(temp)
        rc = rc_grund if grund else proc.returncode
        neu = None
        if gesamt and rc == RC_FRIST:                   # A2279: vor dem Abschluss einreihen – sonst sind die Gründe auf L<lid> schon erledigt
            try:
                neu = frist_neu_einreihen(con, l)
            except Exception as e:                      # noqa: BLE001 – der Lauf muss trotzdem abgeschlossen werden
                log.warning("L%s: nach der Frist nicht neu eingereiht: %s: %s", lid, type(e).__name__, e)
        _abschliessen(con, l, rc, pfad, grund, stand=stand)
        if gesamt and rc == RC_FRIST and not neu:
            frist_melden(con, l["projekt_id"], lid, l["agent"], l["beschreibung"], pfad, l["aufgabe_id"], grund)
    except Exception as e:                              # nie den Dienst stören – aber den Lauf nicht hängen lassen
        log.warning("L%s: %s: %s", lid, type(e).__name__, e)
        try:
            l = con.execute("SELECT * FROM lauf WHERE id = ?", (lid,)).fetchone()
            if l and l["status"] == "laeuft":
                betrieb.lauf_ende(con, l["projekt_id"], l["agent"], lid, None, f"Dienst-Fehler: {type(e).__name__}: {e}"[:500], abgebrochen=True)
        except Exception:
            pass
    finally:
        con.close()


def aufpassen(lid, prozess_id):
    """Nach einem Neustart des Dienstes: auf einen noch laufenden, früher gestarteten Befehl warten (Rückgabewert unbekannt)."""
    from . import laufabbruch
    con = db.verbinde()
    try:
        while laufabbruch.Prozesse().lebt(prozess_id, belegung.lauf_pid_zeit(lid)):
            s = con.execute("SELECT status FROM lauf WHERE id = ?", (lid,)).fetchone()["status"]
            if s != "laeuft":
                _baum_beenden(prozess_id)
                break
            time.sleep(PRUEF_S)
        l = con.execute("SELECT * FROM lauf WHERE id = ?", (lid,)).fetchone()
        belegung.lauf_vergessen(lid)
        temp_weg(os.path.join(temp_wurzel(con, l["projekt_id"]), f"L{lid}"))   # A2370
        if l["status"] == "laeuft":
            _abschliessen(con, l, None, ergebnis_pfad(l), rc_bekannt=False)
    finally:
        con.close()


class Laufdienst:
    """Je Runde des Dienstes: Spitzen messen, verwaiste Läufe übernehmen, nach einem Neustart weiter aufpassen."""

    def __init__(self, con, starten=None):
        self.con, self.faeden = con, {}
        self.starten = starten or (lambda ziel, *args: threading.Thread(target=ziel, args=args, daemon=True).start())

    def spitzen(self):
        laufend = self.con.execute("SELECT id, spitze_gb FROM lauf l WHERE status = 'laeuft' AND " + betrieb.HIER,
                                   (betrieb.rechner(),)).fetchall()
        mit_pid = [(l, belegung.lauf_pid(l["id"])) for l in laufend]
        mit_pid = [(l, p) for l, p in mit_pid if p]
        if not mit_pid:
            return
        liste = belegung.prozesse()
        with db.schreiben(self.con):
            for l, p in mit_pid:
                gb = belegung.baum_gb(liste, p) or 0.0
                if gb > (l["spitze_gb"] or 0):
                    self.con.execute("UPDATE lauf SET spitze_gb = ? WHERE id = ?", (round(gb, 2), l["id"]))

    def runde(self):
        ereignisse = []
        try:
            self.spitzen()
        except Exception as e:
            log.warning("Spitzen: %s: %s", type(e).__name__, e)
        from . import laufabbruch
        prozesse, start = laufabbruch.Prozesse(), laufabbruch.rechnerstart()
        try:                                             # A2074: tote Läufe abschließen, melden, Gesamtläufe ersetzen
            ereignisse += laufabbruch.runde(self.con, self.faeden, start, prozesse)
        except Exception as e:                           # nie die Übernahme aufhalten
            log.warning("Tote Läufe: %s: %s", type(e).__name__, e)
        for l in self.con.execute("SELECT * FROM lauf l WHERE status = 'laeuft' AND befehl IS NOT NULL AND schirm = 0 AND "
                                  + betrieb.HIER, (betrieb.rechner(),)).fetchall():
            lid = l["id"]
            if lid in self.faeden:
                continue
            if l["ausfuehrer"] is None and not prozesse.warte_prozess(l):
                if betrieb.selbst_gestartet(self.con, lid):   # A3014: ein Lauf der AMW selbst – nur ihr Besitzer verwertet ihn
                    try:                                     # (Nachtlauf, Bündel, Kurztest der Prüfbitte); sie setzt ihn neu an
                        laufabbruch.abschliessen(self.con, l, laufabbruch.WARTE_WEG)
                        ereignisse.append(f"L{lid} abgebrochen: {laufabbruch.WARTE_WEG} (Lauf der AMW, nicht vom Dienst gerechnet)")
                    except kern.AmwFehler as e:              # im selben Moment von seinem Besitzer beendet
                        log.info("L%s: %s", lid, e)
                    continue
                if betrieb.lauf_uebernehmen(self.con, lid, "dienst"):
                    self.faeden[lid] = True
                    grund = darf_ausfuehren(self.con, l)
                    if grund:                           # nicht ausführen – Lauf beenden, Agent erfährt warum
                        _abschliessen(self.con, l, None, ergebnis_pfad(l), f"nicht ausgeführt: {grund}", rc_bekannt=False)
                        ereignisse.append(f"L{lid} nicht ausgeführt: {grund}")
                        continue
                    self.starten(rechnen, lid)
                    ereignisse.append(f"L{lid} übernommen – Warte-Prozess {l['waechter']} lebt nicht mehr")
            elif l["ausfuehrer"] == "dienst":           # vom Dienst gestartet, aber nicht von diesem: Neustart dazwischen
                self.faeden[lid] = True
                p = belegung.lauf_pid(lid)
                if prozesse.befehl(l):
                    self.starten(aufpassen, lid, p)
                    ereignisse.append(f"L{lid}: passe nach Neustart weiter auf (PID {p})")
                else:
                    pfad = ergebnis_pfad(l)
                    _abschliessen(self.con, l, None, pfad, "Dienst neu gestartet, der Befehl lief nicht mehr", rc_bekannt=False)
                    ereignisse.append(f"L{lid}: nach Neustart beendet (Befehl lief nicht mehr)")
        try:                                             # A2370: TEMP-Ordner beendeter Läufe, die beim Ende noch belegt waren
            n = temp_aufraeumen(self.con)
            if n:
                ereignisse.append(f"{n} TEMP-Ordner beendeter Läufe weggeräumt")
        except Exception as e:                           # noqa: BLE001 – nie die Übernahme aufhalten
            log.warning("TEMP-Ordner: %s: %s", type(e).__name__, e)
        return ereignisse
