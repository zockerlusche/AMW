"""Geheimnis-Prüfer (A2826, TH169, Grundregel G13 „Keine Geheimnisse“): erkennt Geheimnisse in einem Text und sagt nur, WAS und WO –
den Wert nie, nur maskiert.

Erkannt werden:
- Schlüssel und Tokens bekannter Anbieter (Anthropic, OpenAI, GitHub, AWS, Slack, Google, Stripe, JWT),
- private Schlüssel (PEM-Block),
- Zuweisungen wie passwort=/token=/secret=/api_key= mit einem Wert,
- lange zufällige Zeichenfolgen in Schlüsselnähe (Schlüssel, Bearer, Authorization … in derselben Zeile).

Beispielwerte und Platzhalter (<key>, xxx, ${VAR}, $VAR, %VAR%, ***, …, your_…, changeme, EXAMPLE …) und Werte, die Code sind
(os.environ[…], ein Aufruf), sind keine Treffer.

pruefen(text, ort) → [{"art", "ort", "zeile", "spalte", "maske"}]. Dazu nur lesend: dateien_pruefen(ordner) für einen Arbeitsstand,
diff_pruefen(diff) für die hinzugefügten Zeilen eines Diffs, datenbank_pruefen(con, pid) für Texte in Nachrichten, Beschlüssen und
Dokumenten. Kein Netz, kein Prozess, kein Schreiben. Anschluss an die Schreibwege und an Prüfung C kommt in einem eigenen Paket.
"""
import math
import os
import re

# --- Muster --------------------------------------------------------------------------------------------------------------------
ANBIETER = (
    ("anthropic", re.compile(r"\bsk-ant-[A-Za-z0-9_-]{20,}")),
    ("openai", re.compile(r"\bsk-(?!ant-)(?:proj-|svcacct-)?[A-Za-z0-9_-]{20,}")),
    ("github", re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{40,})")),
    ("aws", re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b")),
    ("slack", re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}")),
    ("google", re.compile(r"\bAIza[0-9A-Za-z_-]{35}")),
    ("stripe", re.compile(r"\b[sr]k_live_[0-9A-Za-z]{20,}")),
    ("jwt", re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}")),
)
PRIVAT = re.compile(r"-----BEGIN (?:[A-Z]+ )*PRIVATE KEY(?: BLOCK)?-----")
NAME = (r"passw(?:or)?t|password|passwd|pwd|kennwort|secret|client[_-]?secret|token|access[_-]?token|auth[_-]?token|"
        r"api[_-]?key|apikey|access[_-]?key|private[_-]?key|schl(?:ü|ue)ssel")
ZUWEISUNG = re.compile(r"(?i)(?<![A-Za-z0-9])[\"']?(?:[A-Za-z0-9]+[_-])*(?:" + NAME + r")[\"']?\s*(?::|=|:=)\s*"
                       r"(\"[^\"\n]*\"|'[^'\n]*'|[^\s,;)\]}]+)")
NAEHE = re.compile(r"(?i)\b(?:" + NAME + r"|bearer|authorization|zugang|credential)")
ZUFALL = re.compile(r"(?<![A-Za-z0-9+/_=-])[A-Za-z0-9+/_=-]{32,}(?![A-Za-z0-9+/_=-])")

PLATZHALTER = re.compile(
    r"(?i)^(?:<[^>]*>|\$\{[^}]*\}|\$[A-Za-z_][A-Za-z0-9_]*|%[A-Za-z_][A-Za-z0-9_]*%|\{\{[^}]*\}\}|\{[A-Za-z_]\w*\}|[xX*•.…_-]{3,}|"
    r"none|null|nil|true|false|leer|empty|todo|tbd|redacted|verdeckt|geheim|secret|changeme|change[_-]?me|password|passwort|"
    r"token|example|beispiel\w*|dummy\w*|placeholder|platzhalter|test|test123|abc123|foo|bar|baz|1234\w*)$")
PLATZHALTER_TEIL = re.compile(r"(?i)x{4,}|\*{3,}|•{2,}|EXAMPLE|your[_-]|dein(?:en)?[_ -]|<[^>]+>|\$\{|changeme|placeholder|"
                              r"beispiel|redacted")
CODE = re.compile(r"(?i)^(?:[A-Za-z_][\w.]*\s*\(|[A-Za-z_][\w]*(?:\.[A-Za-z_]\w*)+(?:\[|\(|$)|[A-Za-z_]\w*\[|os\.|self\.)")


def _platzhalter(wert):
    w = wert.strip().strip("\"'").strip()
    return not w or bool(PLATZHALTER.match(w) or PLATZHALTER_TEIL.search(w) or CODE.match(w))


def _entropie(s):
    n = len(s)
    return -sum(c / n * math.log2(c / n) for c in (s.count(x) for x in set(s)))


def _zufaellig(s):
    """Sieht die Folge wie ein Schlüssel aus? Gemischte Zeichenarten, hohe Entropie; reine Hex-Werte (SHA, UID, Commit) nicht."""
    if re.fullmatch(r"[0-9a-fA-F]+", s) or PLATZHALTER_TEIL.search(s):
        return False
    arten = sum(bool(re.search(p, s)) for p in (r"[a-z]", r"[A-Z]", r"[0-9]"))
    return arten >= 3 and _entropie(s) >= 4.0


def maske(wert, art):
    """Nie der Wert: bei Anbieter-Schlüsseln der öffentliche Anfang (Art des Schlüssels), sonst nichts – dazu die Länge."""
    anfang = re.match(r"(sk-ant-|sk-proj-|sk-|gh[pousr]_|github_pat_|AKIA|ASIA|xox[baprs]-|AIza|[sr]k_live_|eyJ)", wert) \
        if art in dict(ANBIETER) else None
    return f"{anfang.group(1) if anfang else ''}… ({len(wert)} Zeichen)"


# --- Prüfen --------------------------------------------------------------------------------------------------------------------
def pruefen(text, ort=""):
    """Fundstellen im Text: [{"art", "ort", "zeile", "spalte", "maske"}], nach Zeile und Spalte; je Stelle höchstens ein Fund
    (ein Anbieter-Schlüssel in einer Zuweisung zählt als Anbieter-Schlüssel). Der Wert steht nie im Ergebnis."""
    funde, belegt = [], []

    def frei(a, b):
        return not any(a < y and x < b for x, y in belegt)

    def dazu(art, a, b, wert):
        if not frei(a, b):
            return
        belegt.append((a, b))
        zeile = text.count("\n", 0, a) + 1
        spalte = a - (text.rfind("\n", 0, a) + 1) + 1
        funde.append({"art": art, "ort": ort, "zeile": zeile, "spalte": spalte, "maske": maske(wert, art)})

    for m in PRIVAT.finditer(text or ""):
        ende = text.find("-----END", m.end())
        dazu("privater_schluessel", m.start(), (ende if ende >= 0 else m.end()) + 1, m.group(0))
    for art, muster in ANBIETER:
        for m in muster.finditer(text or ""):
            if not PLATZHALTER_TEIL.search(m.group(0)):
                dazu(art, m.start(), m.end(), m.group(0))
    for m in ZUWEISUNG.finditer(text or ""):
        wert = m.group(1)
        if len(wert.strip("\"'")) >= 6 and not _platzhalter(wert):
            dazu("zuweisung", m.start(1), m.end(1), wert.strip("\"'"))
    for m in ZUFALL.finditer(text or ""):
        a = (text.rfind("\n", 0, m.start()) + 1)
        e = text.find("\n", m.end())
        zeile = text[a:e if e >= 0 else len(text)]
        if _zufaellig(m.group(0)) and NAEHE.search(zeile) and not re.search(r"(?i)https?://\S*$", text[a:m.start()]):
            dazu("zufall", m.start(), m.end(), m.group(0))
    return sorted(funde, key=lambda f: (f["zeile"], f["spalte"]))


# --- Lesewege ------------------------------------------------------------------------------------------------------------------
NICHT_ORDNER = {".git", "node_modules", "__pycache__", ".venv", "venv", ".mypy_cache", ".pytest_cache", "dist", "build", ".godot"}
GROESSE_MAX = 2 * 1024 * 1024


def _text_der_datei(pfad):
    try:
        if os.path.getsize(pfad) > GROESSE_MAX:
            return None
        with open(pfad, "rb") as f:
            roh = f.read()
    except OSError:
        return None
    if b"\x00" in roh[:8192]:                                     # binär
        return None
    return roh.decode("utf-8", errors="replace")


def dateien_pruefen(ordner, dateien=None):
    """Dateien eines Arbeitsstands prüfen (dateien: Pfade relativ zum Ordner; sonst alle, ohne Git-Interna, fremde Pakete, Caches und
    Binärdateien). Ort = Pfad relativ zum Ordner."""
    if dateien is None:
        dateien = []
        for wurzel, unter, namen in os.walk(ordner):
            unter[:] = sorted(u for u in unter if u not in NICHT_ORDNER)
            dateien += [os.path.relpath(os.path.join(wurzel, n), ordner) for n in sorted(namen)]
    funde = []
    for rel in dateien:
        text = _text_der_datei(os.path.join(ordner, rel))
        if text is not None:
            funde += pruefen(text, rel)
    return funde


HUNK = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@")


def diff_pruefen(diff):
    """Nur die hinzugefügten Zeilen eines unified Diffs; Ort = Datei aus „+++ b/…“, Zeile = Zeile in der neuen Fassung."""
    funde, datei, nr = [], "", 0
    for z in (diff or "").splitlines():
        if z.startswith("+++ "):
            datei = re.sub(r"^b/", "", z[4:].strip().split("\t")[0])
            continue
        if z.startswith("--- ") or z.startswith("diff "):
            continue
        h = HUNK.match(z)
        if h:
            nr = int(h.group(1))
            continue
        if z.startswith("+"):
            for f in pruefen(z[1:], datei):
                funde.append({**f, "zeile": nr})
            nr += 1
        elif not z.startswith("-"):
            nr += 1
    return funde


def datenbank_pruefen(con, pid=None):
    """Text-Einträge der Datenbank nur lesend prüfen: Nachrichten (#n), Beschlüsse (B…), Dokumente (D… vN, Suchtext der Fassung).
    Nur SELECT – die Verbindung darf schreibgeschützt sein. pid: nur dieses Projekt."""
    wo, arg = (" WHERE projekt_id = ?", (pid,)) if pid is not None else ("", ())
    funde = []
    for nid, kurz, text in con.execute(f"SELECT id, kurz, text FROM nachricht{wo} ORDER BY id", arg):
        funde += pruefen(f"{text or ''}", f"#{nid}") + [f for f in pruefen(kurz or "", f"#{nid} Kurz")]
    for bid, stichwort, regel, quelle in con.execute(f"SELECT id, stichwort, regel, quelle FROM beschluss{wo} ORDER BY id", arg):
        funde += pruefen("\n".join(x or "" for x in (regel, stichwort, quelle)), f"B{bid}")
    dwo = " WHERE d.projekt_id = ?" if pid is not None else ""
    for did, nr, titel, such in con.execute("SELECT d.id, v.nr, d.titel, v.suchtext FROM dokument_version v JOIN dokument d"
                                            f" ON d.id = v.dokument_id{dwo} ORDER BY d.id, v.nr", arg):
        funde += pruefen(such or "", f"D{did} v{nr}") + pruefen(titel or "", f"D{did} Titel")
    return funde
