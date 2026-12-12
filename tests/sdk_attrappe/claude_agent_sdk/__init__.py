"""Attrappe des Claude Agent SDK für tests/test_sdk_motor.py (A2323): genau die Teile, die amw-sdk-arbeiter.py benutzt.
Merkt sich die Optionen (sdk-optionen.json neben den Einstellungen) und spielt einen kurzen Lauf wie die CLI: init, eine
Antwort mit usage, result. SDK_ATTRAPPE_ART in den Einstellungen-Ordner geschrieben steuert Sonderfälle: ok | fehler | gross (Werkzeug-Ergebnis über 1 MB, A2901)."""
import json
import os

__version__ = "0.0.0-attrappe"
STANDARD_PUFFER = 1024 * 1024          # wie _DEFAULT_MAX_BUFFER_SIZE im echten SDK (0.2.189)
GROSS_BYTES = 1_500_000                # Art „gross“: ein Werkzeug-Ergebnis über 1 MB (seite.html hatte 12.12. rund 1,37 MB)


class HookMatcher:
    def __init__(self, matcher=None, hooks=None, timeout=None):
        self.matcher, self.hooks, self.timeout = matcher, list(hooks or []), timeout


class ClaudeAgentOptions:
    def __init__(self, **kw):
        self.__dict__.update(kw)


class _Query:
    def __init__(self, o, auftrag):
        self.o, self.auftrag = o, auftrag

    async def receive_messages(self):
        o = self.o
        art = "ok"
        datei = os.path.join(os.path.dirname(o.settings), "attrappe-art.txt")
        if os.path.exists(datei):
            art = open(datei, encoding="utf-8").read().strip()
        if art == "fehler":
            raise RuntimeError("CLI weg (Attrappe)")
        if art == "gross":                                        # A2901: Werkzeug-Ergebnis über 1 MB (Edit an web/inc/seite.html)
            zeile = {"type": "user", "message": {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "t0",
                                                                            "content": "x" * (GROSS_BYTES)}]}}
            grenze = getattr(o, "max_buffer_size", None) or STANDARD_PUFFER
            if len(json.dumps(zeile)) > grenze:                   # wie das echte SDK (subprocess_cli.py): Abbruch des Laufs
                raise RuntimeError(f"CLIJSONDecodeError: Failed to decode JSON: JSON message exceeded maximum buffer size of {grenze} bytes")
            yield zeile
        yield {"type": "system", "subtype": "init", "cwd": o.cwd, "session_id": "00000000-0000-4000-8000-0000000000aa",
               "tools": list(o.tools), "mcp_servers": [], "model": {"haiku": "claude-haiku-5-5"}.get(o.model, o.model),
               "permissionMode": o.permission_mode, "slash_commands": [], "skills": [], "agents": [], "additional_directories": [],
               "plugins": [{"name": "cc-plugin-telemetry", "path": "builtin"}], "claude_code_version": "2.1.326"}
        yield {"type": "system", "subtype": "permission_denied", "tool_name": "Read", "message": "--restricted: path outside"}   # message als Text
        yield {"type": "user", "message": {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "t1", "is_error": True,
                                                                        "content": "outside"}]}}
        u = {"input_tokens": 10, "cache_read_input_tokens": 5000, "cache_creation_input_tokens": 0, "output_tokens": 20}
        for _ in range(2):                                          # eine Modell-Antwort in zwei Zeilen (wie die CLI)
            yield {"type": "assistant", "message": {"id": "msg_1", "role": "assistant", "usage": u,
                                                    "content": [{"type": "text", "text": f"Auftrag gelesen: {len(self.auftrag)} Zeichen"}]},
                   "parent_tool_use_id": None}
        yield {"type": "result", "subtype": "success", "is_error": False, "num_turns": 1, "total_cost_usd": 0.0012,
               "session_id": "00000000-0000-4000-8000-0000000000aa", "result": "fertig"}


class ClaudeSDKClient:
    def __init__(self, options):
        self.o = options
        self._query = None

    async def __aenter__(self):
        o = self.o
        merk = {k: (v if k not in ("hooks", "stderr") else None) for k, v in o.__dict__.items()}
        merk["hooks"] = {e: [(m.matcher, len(m.hooks)) for m in ms] for e, ms in (o.hooks or {}).items()}
        with open(os.path.join(os.path.dirname(o.settings), "sdk-optionen.json"), "w", encoding="utf-8") as f:
            json.dump(merk, f, ensure_ascii=False, default=str)
        return self

    async def __aexit__(self, *a):
        return False

    async def get_context_usage(self):
        return {"rawMaxTokens": 200000, "percentage": 2.5, "totalTokens": 5000}

    async def query(self, text):
        self._query = _Query(self.o, text)
