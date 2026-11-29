"""Neue Fassung des Claude Agent SDK freigeben (A2323, D2386 Punkt 8; Vorbild A1906): eigene venv → Probe → Umschalten.

`amw sdk probe <python der neuen venv> --von Entwickler` (nur der Mensch – am Ende steht ein anderes Programm im p-Lauf):
1. Version lesen: SDK und die mitgelieferte Claude-Code-CLI (claude_agent_sdk/_cli_version.py) – mit dem Python der venv.
2. Dieselbe Negativprobe wie für eine neue Claude-Code-Version (versionsprobe.probe): Arbeiter (Haiku) versucht jeden Zugriff
   nach außen – nur läuft er über amw-sdk-arbeiter.py mit dieser venv (prog). Dazu die Leseprobe.
3. bestanden → sdk_python zeigt auf die neue venv, die mitgelieferte CLI-Version gilt als geprüft (die init-Prüfung jedes Laufs
   verlangt das), Bericht als Dokument, Meldung an den Lead. Sonst → die bisherige venv bleibt, Frage an Lead und Mensch mit dem
   Bericht. Kein Wartungsmodus: cli-Pakete laufen weiter.

Sicherheitsnetz ohne Probe: Ändert jemand die venv an Ort und Stelle (pip install -U), meldet die init-Prüfung des nächsten Laufs
die ungeprüfte CLI-Version und beendet ihn (wie bei claude -p, E1n „Version“).
"""
import json
import os
import subprocess
import tempfile

from . import db

ART = "sdk_version_geprueft"      # plan_ereignis {"sdk", "cli", "python", "dokument", "ergebnis"}
OHNE_FENSTER = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def versionen(python):
    """(SDK-Version, CLI-Version) der venv – mit ihrem eigenen Python gelesen. Fehler → kern.AmwFehler."""
    from . import kern
    if not (python and os.path.isfile(python)):
        raise kern.AmwFehler(f"{python}: kein Python (Pfad zu python.exe der neuen SDK-venv)")
    code = ("import claude_agent_sdk as s\nfrom claude_agent_sdk._cli_version import __cli_version__ as c\n"
            "print(s.__version__ + ' ' + c)")
    try:
        r = subprocess.run([python, "-I", "-c", code], capture_output=True, text=True, timeout=60, creationflags=OHNE_FENSTER)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise kern.AmwFehler(f"{python}: {e}") from None
    teile = (r.stdout or "").split()
    if r.returncode or len(teile) != 2:
        raise kern.AmwFehler(f"{python}: kein Claude Agent SDK lesbar ({(r.stderr or r.stdout or '').strip()[-200:]})")
    return teile[0], teile[1]


def probe(con, pid, von, python, prog=None, zusatz=None):
    """Probe einer neuen SDK-venv, Ergebnis eintragen, bei bestanden umschalten. prog/zusatz nur für Tests (Attrappe).
    Rückgabe {"ergebnis", "sdk", "cli", "dokument", "umgeschaltet"}."""
    from . import arbeiter, kern, rechte, versionsprobe
    if not rechte.ist_mensch(von):
        raise kern.AmwFehler("SDK-Fassung freigeben: nur der Mensch (--von Entwickler) – danach arbeitet ein anderes Programm im p-Lauf")
    sdk, cli = versionen(python)
    with tempfile.TemporaryDirectory(prefix="amw-sdkprobe-", ignore_cleanup_errors=True) as ordner:
        aus = versionsprobe.probe(ordner, version=cli, prog=prog or [python, "-I", arbeiter.SDK_EINSTIEG], zusatz=zusatz)
    kopf = f"Claude Agent SDK {sdk} (CLI {cli})"
    did = versionsprobe._dokument(con, pid, f"{cli} über SDK {sdk}", aus.get("bericht"))
    d = f"D{did}" if did else "ohne Bericht"
    lead = kern.lead(con, pid) or kern.ENTWICKLER
    ok = aus["ergebnis"] == "bestanden"
    if ok:
        kern.projekt_einstellen(con, pid, kern.ENTWICKLER, sdk_python=python)
    with db.schreiben(con):
        db.einfuegen(con, "plan_ereignis", projekt_id=pid, zeit_utc=db.jetzt(), von=von, art=ART,
                     text=json.dumps({"sdk": sdk, "cli": cli, "python": python, "dokument": did, "ergebnis": aus["ergebnis"]}))
        if ok and cli not in versionsprobe.geprueft(con):
            db.einfuegen(con, "plan_ereignis", projekt_id=pid, zeit_utc=db.jetzt(), von="AMW", art=versionsprobe.GEPRUEFT_ART,
                         text=json.dumps({"version": cli, "dokument": did, "von": "AMW", "grund": f"SDK-Probe {sdk}"}))
        if ok:
            kern._posten(con, pid, "AMW", lead, "meldung", f"{kopf} geprüft – SDK-Pakete laufen jetzt damit, {d}"[:140],
                         f"Negativprobe über amw-sdk-arbeiter.py bestanden: jeder Zugriff nach außen abgelehnt ({d}). sdk_python = {python}.")
        else:
            an = lead if lead == kern.ENTWICKLER else f"{lead},{kern.ENTWICKLER}"
            kern._posten(con, pid, "AMW", an, "frage", f"{kopf}: Probe {aus['ergebnis']} – die bisherige SDK-venv bleibt, {d}"[:140],
                         f"Ergebnis: {aus['ergebnis']}.\n" + "".join(f"- {g}\n" for g in aus.get("gruende", [])[:10])
                         + f"Bericht: {d}. SDK-Pakete laufen weiter mit der bisherigen venv; cli-Pakete sind nicht betroffen.")
    return {"ergebnis": aus["ergebnis"], "sdk": sdk, "cli": cli, "dokument": did, "umgeschaltet": ok}
