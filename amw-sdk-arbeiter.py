"""SDK-Starter (A2323, D2386; TH159 F6 Motor 3): Ersatz für `claude -p` im p-Lauf – läuft NUR mit dem Python der SDK-venv
(Projekt-Einstellung sdk_python), nie mit dem Python der AMW.

Versteht genau die Argumente, die arbeiter.befehl() für claude baut (-p, --model, --effort, --restricted, --tools,
--strict-mcp-config, --settings, --permission-mode, --output-format stream-json, --verbose, --disable-slash-commands,
--mcp-config, --session-id), dazu --max-turns und --max-budget-usd. Den Auftrag liest er von stdin, die Ereignisse gibt er als
dieselben stream-json-Zeilen aus wie claude -p – so bleiben arbeiter.laufen (init-Prüfung, Werkzeugliste, Ergebnis), das
Job-Objekt, der Rückmelde-Connector (--mcp-config), das Diff-Tor, Prüfung C und E1–E8 unverändert.

Dazu, was claude -p nicht hat (D2355, Pflichtpunkte):
- Systemprompt bewusst gesetzt: das Claude-Code-Preset (wie claude -p; die SDK-Vorgabe wäre leer).
- Keine Dateieinstellungen (setting_sources=[]): keine Hooks, keine CLAUDE.md, keine Benutzer-MCPs – die Freigabeliste kommt
  wie bei p aus --settings (deny geht vor allow).
- PreToolUse-Hook als zweite Linie: Edit/Write/NotebookEdit außerhalb des Arbeitsordners oder auf Steuerdateien (.git, .claude,
  CLAUDE.md, .mcp.json) lehnt er ab – je Aufruf, als Code.
- PreCompact-Hook: vor jeder Komprimierung wird der volle Verlauf neben die Einstellungen archiviert (verlauf/).
- Füllstand je Zug als zusätzliche Zeile {"type": "system", "subtype": "amw_kontext", ...} (arbeiter liest nur das erste
  system-Ereignis als init).
- Zuggrenze (--max-turns) und Budget (--max-budget-usd) als Notgrenzen; kein Modellwechsel im Lauf.
- Hängt nie an stdout: jede Zeile steht zusätzlich in sdk-lauf.jsonl neben den Einstellungen; bricht stdout weg, läuft er weiter.

Der Bindestrich im Namen ist Absicht: nicht importierbar, verdeckt das Paket `amw` nicht.
"""
import argparse
import json
import os
import shutil
import sys

STEUER = (".git", ".claude", "CLAUDE.md", ".mcp.json")
# A2901: das SDK bricht den Lauf ab, sobald eine JSON-Zeile der CLI größer ist als max_buffer_size (Vorgabe 1 MB) – ein Werkzeug-
# Ergebnis zu einer großen Datei (Edit an web/inc/seite.html, 12.12. rund 1,4 MB) sprengte ihn zweimal. 16 MB: mehr als das Zehnfache
# der größten Datei heute; die Grenze schützt nur vor einer endlos wachsenden Zeile, Speicher kostet sie erst, wenn eine so groß wird.
PUFFER_BYTES = 16 * 1024 * 1024


def argumente(argv):
    p = argparse.ArgumentParser(prog="amw-sdk-arbeiter", add_help=False)
    p.add_argument("-p", "--print", dest="drucken", action="store_true")
    p.add_argument("--model", required=True)
    p.add_argument("--effort", default="high")
    p.add_argument("--restricted", action="store_true")
    p.add_argument("--tools", default="")
    p.add_argument("--strict-mcp-config", dest="strict", action="store_true")
    p.add_argument("--settings", required=True)
    p.add_argument("--permission-mode", dest="modus", default="dontAsk")
    p.add_argument("--output-format", dest="format", default="stream-json")
    p.add_argument("--verbose", action="store_true")
    p.add_argument("--disable-slash-commands", dest="ohne_slash", action="store_true")
    p.add_argument("--mcp-config", dest="mcp")
    p.add_argument("--session-id", dest="sitzung")
    p.add_argument("--max-turns", dest="max_turns", type=int)
    p.add_argument("--max-budget-usd", dest="budget", type=float)
    a = p.parse_args(argv)
    if not a.drucken or a.format != "stream-json":
        p.error("nur -p mit --output-format stream-json (wie der p-Arbeiter)")
    return a


def steuerdatei(pfad, cwd):
    """Pfad liegt außerhalb des Arbeitsordners oder trifft eine Steuerdatei → Grund, sonst None."""
    if not pfad:
        return None
    voll = os.path.normcase(os.path.abspath(os.path.join(cwd, pfad)))
    wurzel = os.path.normcase(os.path.abspath(cwd))
    if voll != wurzel and not voll.startswith(wurzel + os.sep):
        return f"außerhalb des Arbeitsordners: {pfad}"
    teile = os.path.relpath(voll, wurzel).replace("\\", "/").lower().split("/")     # normcase schreibt unter Windows klein
    if any(t in {x.lower() for x in STEUER} for t in teile):
        return f"Steuerdatei: {pfad}"
    return None


class Ausgabe:
    """Jede Zeile nach stdout (für arbeiter.laufen) und in die eigene Datei; stdout darf wegbrechen."""

    def __init__(self, datei):
        self.f = open(datei, "a", encoding="utf-8")
        self.stdout = True

    def __call__(self, d):
        z = json.dumps(d, ensure_ascii=False, default=str)
        self.f.write(z + "\n")
        self.f.flush()
        if self.stdout:
            try:
                sys.stdout.buffer.write(z.encode("utf-8") + b"\n")
                sys.stdout.buffer.flush()
            except OSError:
                self.stdout = False


def optionen(a, cwd, aus, archiv):
    from claude_agent_sdk import ClaudeAgentOptions, HookMatcher  # pyright: ignore[reportMissingImports] – nur in der SDK-venv

    async def sperre(eingabe, _tool_use_id, _ctx):
        ti = eingabe.get("tool_input") or {}
        grund = steuerdatei(ti.get("file_path") or ti.get("notebook_path"), cwd)
        if grund:
            aus({"type": "system", "subtype": "amw_sperre", "werkzeug": eingabe.get("tool_name"), "grund": grund})
            return {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                           "permissionDecisionReason": f"Gesperrt (AMW): {grund}"}}
        return {}

    async def vor_kompakt(eingabe, _tool_use_id, _ctx):
        quelle = eingabe.get("transcript_path")
        os.makedirs(archiv, exist_ok=True)
        ziel = os.path.join(archiv, f"{len(os.listdir(archiv)) + 1:02d}_{eingabe.get('trigger')}.jsonl")
        if quelle and os.path.exists(quelle):
            shutil.copyfile(quelle, ziel)
        aus({"type": "system", "subtype": "amw_kompakt", "trigger": eingabe.get("trigger"), "archiv": ziel})
        return {}

    extra = {}
    if a.restricted:
        extra["restricted"] = None
    if a.ohne_slash:
        extra["disable-slash-commands"] = None
    return ClaudeAgentOptions(
        model=a.model, effort=a.effort, tools=[t for t in a.tools.split(",") if t], allowed_tools=[],
        permission_mode=a.modus, settings=a.settings, strict_mcp_config=a.strict, mcp_servers=a.mcp or {},
        setting_sources=[], extra_args=extra, session_id=a.sitzung, max_turns=a.max_turns, max_budget_usd=a.budget, cwd=cwd,
        max_buffer_size=PUFFER_BYTES,
        system_prompt={"type": "preset", "preset": "claude_code"},
        hooks={"PreToolUse": [HookMatcher(matcher="Edit|Write|NotebookEdit", hooks=[sperre])],
               "PreCompact": [HookMatcher(hooks=[vor_kompakt])]},
        stderr=lambda zeile: aus({"type": "system", "subtype": "amw_stderr", "text": zeile[:500]}))


async def lauf(a, auftrag, aus, archiv):
    from claude_agent_sdk import ClaudeSDKClient  # pyright: ignore[reportMissingImports] – nur in der SDK-venv
    ergebnis, fenster, gezaehlt = None, None, set()
    async with ClaudeSDKClient(optionen(a, os.getcwd(), aus, archiv)) as c:
        try:
            fenster = (await c.get_context_usage()).get("rawMaxTokens")
        except Exception:                                        # noqa: BLE001 – Füllstand ist Zugabe, kein Grund zum Abbruch
            fenster = None
        await c.query(auftrag)
        roh = c._query                                           # nach dem Verbinden gesetzt; None nur ohne Verbindung
        if roh is None:
            raise RuntimeError("SDK nicht verbunden")
        async for d in roh.receive_messages():                   # die rohen stream-json-Zeilen der CLI (wie claude -p)
            aus(d)
            m = d.get("message")
            nachricht = m if isinstance(m, dict) else {}         # bei manchen Arten ist message ein Text
            mid = nachricht.get("id")
            if d.get("type") == "assistant" and fenster and not d.get("parent_tool_use_id") and mid not in gezaehlt:
                gezaehlt.add(mid)                                # eine Modell-Antwort kommt in mehreren Zeilen – einmal zählen
                u = nachricht.get("usage")
                u = u if isinstance(u, dict) else {}
                t = (u.get("input_tokens") or 0) + (u.get("cache_read_input_tokens") or 0) + (u.get("cache_creation_input_tokens") or 0)
                if t:
                    aus({"type": "system", "subtype": "amw_kontext", "tokens": t, "fenster": fenster,
                         "prozent": round(100 * t / fenster, 1)})
            elif d.get("type") == "result":
                ergebnis = d
                break
    return ergebnis


def main(argv=None):
    a = argumente(sys.argv[1:] if argv is None else argv)
    neben = os.path.dirname(os.path.abspath(a.settings))
    aus = Ausgabe(os.path.join(neben, "sdk-lauf.jsonl"))
    auftrag = sys.stdin.buffer.read().decode("utf-8", "replace")
    try:
        import anyio
        ergebnis = anyio.run(lauf, a, auftrag, aus, os.path.join(neben, "verlauf"))
    except Exception as x:                                       # noqa: BLE001 – jeder Fehler endet mit einer result-Zeile
        ergebnis = {"type": "result", "subtype": "error_during_execution", "is_error": True, "result": f"{type(x).__name__}: {x}"[:2000]}
        aus(ergebnis)
    if ergebnis is None:
        ergebnis = {"type": "result", "subtype": "error_during_execution", "is_error": True, "result": "Lauf ohne Ergebnis beendet"}
        aus(ergebnis)
    return 0 if ergebnis.get("subtype") == "success" and not ergebnis.get("is_error") else 1


if __name__ == "__main__":
    sys.exit(main())
