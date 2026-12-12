"""Skill-Ordner lesen und prüfen (A2868): Format, Lizenz, Skripte.

Ein Skill-Ordner hat eine SKILL.md: oben ein YAML-Kopf zwischen zwei Zeilen `---` mit `name`, `description` und optional
`license`, darunter die Anleitung. Optional liegen daneben Beispiele (examples/, beispiele/), Vorlagen (templates/, vorlagen/)
und Skripte (scripts/, skripte/ – oder irgendwo im Ordner eine Datei mit Skript-Endung oder `#!`-Zeile).

- lesen(ordner) liest den Ordner und wirft SkillFehler, wenn das Format nicht stimmt (alle Mängel in einer Meldung).
- pruefen(ordner) prüft nach E4: übernommen wird nur, was unter Apache 2.0, MIT oder CC-BY steht; ohne Lizenz nichts. Die
  Lizenz wird je Skill-Ordner gelesen – aus `license` im Kopf und aus Lizenzdateien (LICENSE, LICENSE.txt, COPYING, …) im
  Ordner selbst, nie aus einem Elternordner. Widersprechen sich die Angaben, wird nichts übernommen. Skripte meldet die Prüfung
  als Sicherheitshinweis (KR23) – sie sperren die Übernahme nicht, müssen aber vorher gelesen werden.
- pruefen_alle(wurzel) prüft jeden Skill-Ordner unter wurzel einzeln.
Hier wird nur gelesen: nichts ausgeführt, nichts kopiert, nichts geschrieben.
"""
import os
import re
from dataclasses import dataclass, field

DATEI = "SKILL.md"
ZUGELASSEN = ("Apache 2.0", "MIT", "CC-BY")                 # E4 – sonst nichts
NAME_MUSTER = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
NAME_LAENGE, BESCHREIBUNG_LAENGE = 64, 1024
BEISPIEL_ORDNER = ("examples", "beispiele")
VORLAGEN_ORDNER = ("templates", "vorlagen")
SKRIPT_ORDNER = ("scripts", "skripte")
SKRIPT_ENDUNGEN = frozenset((".py", ".pyw", ".sh", ".bash", ".zsh", ".fish", ".ps1", ".psm1", ".bat", ".cmd", ".vbs", ".js",
                             ".mjs", ".cjs", ".ts", ".rb", ".pl", ".php", ".lua", ".r", ".exe", ".dll", ".so", ".dylib", ".jar",
                             ".msi", ".com", ".scr", ".applescript"))
LIZENZ_DATEI = re.compile(r"^(?:LICEN[CS]E|LIZENZ|COPYING)(?:[._-][\w.-]*)?$", re.IGNORECASE)
LIZENZ_VERWEIS = re.compile(r"\b(?:LICEN[CS]E|LIZENZ|COPYING)\w*\.\w+|\b(?:LICEN[CS]E|COPYING)\b(?=\s*$)", re.IGNORECASE)
LESE_GRENZE = 200_000                                        # Zeichen je Lizenzdatei


class SkillFehler(ValueError):
    """Das Format des Skill-Ordners stimmt nicht; .maengel enthält jeden Mangel einzeln."""

    def __init__(self, maengel):
        self.maengel = list(maengel)
        super().__init__("; ".join(self.maengel))


@dataclass
class Skill:
    ordner: str
    name: str
    beschreibung: str
    anleitung: str
    lizenz_angabe: str | None = None                       # `license` aus dem Kopf, wie sie dort steht
    felder: dict = field(default_factory=dict)              # der ganze Kopf
    beispiele: list = field(default_factory=list)           # Pfade relativ zum Ordner, mit /
    vorlagen: list = field(default_factory=list)
    skripte: list = field(default_factory=list)


@dataclass
class Pruefung:
    ordner: str
    skill: Skill | None
    lizenz: str | None                                      # erkannte, zugelassene Lizenz (z. B. "MIT", "CC-BY-4.0") oder None
    zugelassen: bool
    skripte: list = field(default_factory=list)
    hinweise: list = field(default_factory=list)
    fehler: list = field(default_factory=list)              # Formatfehler – dann wird nie übernommen

    @property
    def hat_skripte(self):
        return bool(self.skripte)

    @property
    def uebernehmen(self):
        return self.zugelassen and not self.fehler and self.skill is not None


# ---------------------------------------------------------------- Lizenz

def _ohne_raum(text):
    return re.sub(r"\s+", " ", text).strip()


def lizenz_erkennen(text):
    """Kurzangabe oder Lizenztext → "Apache-2.0", "MIT", "CC-BY" / "CC-BY-<version>" – None für alles andere (auch leer)."""
    if not text or not text.strip():
        return None
    t = _ohne_raum(text[:LESE_GRENZE])
    if re.search(r"\b[AL]?GPL|\bGNU\b|\bCC0\b|\bMPL\b|\bEUPL\b", t, re.IGNORECASE):
        return None
    if re.search(r"\bCC[\s_-]*BY[\s_-]*(?:SA|NC|ND)\b|Share[\s-]?Alike|Non[\s-]?Commercial|No[\s-]?Deriv", t, re.IGNORECASE):
        return None
    if re.search(r"\bApache\b", t, re.IGNORECASE):
        return "Apache-2.0" if re.search(r"(?<![\d.])2\.0(?![\d.]\d)", t) else None
    if re.search(r"\bMIT\b", t) or re.search(r"Permission is hereby granted, free of charge, to any person obtaining a copy", t,
                                             re.IGNORECASE):   # „MIT“ nur groß – „mit“ ist ein deutsches Wort
        return "MIT"
    if re.search(r"\bCC[\s_-]*BY\b|Creative Commons Attribution\b", t, re.IGNORECASE):
        v = re.search(r"(?<![\d.])([1-4]\.0)(?![\d.]\d)", t)
        return "CC-BY-" + v.group(1) if v else "CC-BY"
    return None


def _familie(kennung):
    return "CC-BY" if kennung.startswith("CC-BY") else kennung


def _lizenz_dateien(ordner):
    try:
        namen = sorted(os.listdir(ordner))
    except OSError:
        return []
    return [n for n in namen if LIZENZ_DATEI.match(n) and os.path.isfile(os.path.join(ordner, n))]


def _datei_lesen(pfad, grenze=None):
    with open(pfad, encoding="utf-8-sig", errors="replace") as f:
        return f.read(grenze) if grenze else f.read()


def _lizenz_bestimmen(ordner, angabe):
    """(lizenz, zugelassen, hinweise) – je Skill-Ordner, aus Kopf und Lizenzdateien im Ordner selbst."""
    quellen = []                                            # (wo, wie es dort steht, erkannte Kennung oder None)
    if angabe and angabe.strip():
        kennung = lizenz_erkennen(angabe)
        if kennung or not LIZENZ_VERWEIS.search(angabe):   # „Complete terms in LICENSE.txt“ ist nur ein Verweis auf die Datei
            quellen.append((DATEI, _ohne_raum(angabe), kennung))
    for name in _lizenz_dateien(ordner):
        try:
            text = _datei_lesen(os.path.join(ordner, name), LESE_GRENZE)
        except OSError:
            text = ""
        erste = next((z.strip() for z in text.splitlines() if z.strip()), "(leer)")
        quellen.append((name, erste[:80], lizenz_erkennen(text)))
    erlaubt = ", ".join(ZUGELASSEN)
    if not quellen:
        return None, False, [f"keine Lizenz im Skill-Ordner – wird nicht übernommen (E4: nur {erlaubt})"]
    fremd = [q for q in quellen if q[2] is None]
    if fremd:
        return None, False, [f"Lizenz nicht zugelassen: {wie} ({wo}) – wird nicht übernommen (E4: nur {erlaubt})"
                             for wo, wie, _ in fremd]
    if len({_familie(k) for _, _, k in quellen}) > 1:
        return None, False, ["Lizenzangaben widersprechen sich: " + ", ".join(f"{k} ({wo})" for wo, _, k in quellen)
                             + " – wird nicht übernommen (E4)"]
    return max((k for _, _, k in quellen), key=len), True, []


# ---------------------------------------------------------------- Kopf und Anleitung

def _skalar(wert):
    wert = wert.strip()
    if len(wert) >= 2 and wert[0] == wert[-1] == "'":
        return wert[1:-1].replace("''", "'")
    if len(wert) >= 2 and wert[0] == wert[-1] == '"':
        return re.sub(r'\\(["\\])', r"\1", wert[1:-1]).replace("\\n", "\n").replace("\\t", "\t")
    return re.split(r"\s+#", wert, maxsplit=1)[0].strip()  # Kommentar am Zeilenende


def _block(zeilen, art):
    """Eingerückter Block nach `key: >` oder `key: |`."""
    tiefe = min((len(z) - len(z.lstrip(" ")) for z in zeilen if z.strip()), default=0)
    teile = [z[tiefe:].rstrip() if z.strip() else "" for z in zeilen]
    if art.startswith("|"):
        text = "\n".join(teile)
    else:                                                   # gefaltet: Zeilen mit Leerzeichen, Leerzeile = Absatz
        absaetze, jetzt = [], []
        for t in teile:
            if t:
                jetzt.append(t.strip())
            else:
                absaetze.append(" ".join(jetzt))
                jetzt = []
        absaetze.append(" ".join(jetzt))
        text = "\n".join(absaetze)
    return text.strip("\n") if not art.endswith("+") else text


def _verschachtelt(zeilen):
    """Eingerückte Zeilen ohne Blockzeichen: Liste (`- a`), Abbildung (`k: v`) oder fortgesetzter Text."""
    inhalt = [z.strip() for z in zeilen if z.strip() and not z.strip().startswith("#")]
    if inhalt and all(z.startswith("- ") or z == "-" for z in inhalt):
        return [_skalar(z[1:]) for z in inhalt]
    paare = [re.match(r"^([\w.-]+):\s*(.*)$", z) for z in inhalt]
    if inhalt and all(paare):
        return {m.group(1): _skalar(m.group(2)) for m in paare if m}
    return " ".join(inhalt)


def _kopf_lesen(text):
    """SKILL.md-Text → (felder, anleitung). SkillFehler, wenn der Kopf fehlt oder nicht lesbar ist."""
    zeilen = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    if not zeilen or zeilen[0].strip() != "---":
        raise SkillFehler([f"{DATEI}: YAML-Kopf fehlt (die erste Zeile muss --- sein)"])
    ende = next((i for i in range(1, len(zeilen)) if zeilen[i].rstrip() in ("---", "...")), None)
    if ende is None:
        raise SkillFehler([f"{DATEI}: YAML-Kopf nicht abgeschlossen (zweite Zeile --- fehlt)"])
    kopf, anleitung = zeilen[1:ende], "\n".join(zeilen[ende + 1:]).strip()
    felder, i = {}, 0
    while i < len(kopf):
        z = kopf[i]
        i += 1
        if not z.strip() or z.lstrip().startswith("#"):
            continue
        m = re.match(r"^([A-Za-z_][\w.-]*):(?:\s+(.*))?$|^([A-Za-z_][\w.-]*):$", z)
        if not m:
            raise SkillFehler([f"{DATEI}: Kopf, Zeile {i + 1} nicht lesbar: {z.strip()[:60]}"])
        schluessel, wert = m.group(1) or m.group(3), (m.group(2) or "").strip()
        if schluessel in felder:
            raise SkillFehler([f"{DATEI}: Kopf, „{schluessel}“ steht doppelt"])
        eingerueckt = []
        while i < len(kopf) and (not kopf[i].strip() or kopf[i][:1] in (" ", "\t")):
            eingerueckt.append(kopf[i].replace("\t", "    "))
            i += 1
        while eingerueckt and not eingerueckt[-1].strip():
            eingerueckt.pop()
        if re.fullmatch(r"[>|][+-]?", wert):
            felder[schluessel] = _block(eingerueckt, wert)
        elif not wert:
            felder[schluessel] = _verschachtelt(eingerueckt) if eingerueckt else ""
        elif eingerueckt and wert[0] not in "'\"":           # mehrzeiliger einfacher Text
            felder[schluessel] = " ".join([_skalar(wert)] + [e.strip() for e in eingerueckt if e.strip()])
        else:
            felder[schluessel] = _skalar(wert)
    return felder, anleitung


def _maengel(felder, anleitung):
    maengel = []
    name = felder.get("name")
    if not isinstance(name, str) or not name.strip():
        maengel.append(f"{DATEI}: name fehlt im Kopf")
    elif len(name) > NAME_LAENGE or not NAME_MUSTER.match(name):
        maengel.append(f"{DATEI}: name „{name[:80]}“ ungültig (nur a–z, 0–9 und -, höchstens {NAME_LAENGE} Zeichen)")
    beschreibung = felder.get("description")
    if not isinstance(beschreibung, str) or not beschreibung.strip():
        maengel.append(f"{DATEI}: description fehlt im Kopf")
    elif len(beschreibung) > BESCHREIBUNG_LAENGE:
        maengel.append(f"{DATEI}: description zu lang (höchstens {BESCHREIBUNG_LAENGE} Zeichen)")
    lizenz = felder.get("license")
    if lizenz is not None and not isinstance(lizenz, str):
        maengel.append(f"{DATEI}: license muss Text sein")
    if not anleitung:
        maengel.append(f"{DATEI}: Anleitung fehlt (unter dem Kopf steht nichts)")
    return maengel


# ---------------------------------------------------------------- Dateien im Ordner

def _dateien(ordner):
    """Alle Dateien unter ordner, relativ und mit / (sortiert); Ordner-Verknüpfungen werden nicht verfolgt."""
    aus = []
    for wurzel, unter, namen in os.walk(ordner):
        unter[:] = sorted(u for u in unter if not os.path.islink(os.path.join(wurzel, u)))
        for n in sorted(namen):
            aus.append(os.path.relpath(os.path.join(wurzel, n), ordner).replace(os.sep, "/"))
    return aus


def _unter(dateien, ordnernamen):
    return [d for d in dateien if "/" in d and d.split("/", 1)[0].lower() in ordnernamen]


def _ist_skript(ordner, rel):
    if "/" in rel and rel.split("/", 1)[0].lower() in SKRIPT_ORDNER:
        return True                                         # im Skript-Ordner zählt jede Datei
    if os.path.splitext(rel)[1].lower() in SKRIPT_ENDUNGEN:
        return True
    try:
        with open(os.path.join(ordner, *rel.split("/")), "rb") as f:
            return f.read(2) == b"#!"
    except OSError:
        return False


def skripte_finden(ordner):
    """Pfade (relativ, mit /) aller Skripte im Ordner: Skript-Ordner, Skript-Endung oder #!-Zeile."""
    return [d for d in _dateien(ordner) if _ist_skript(ordner, d)]


# ---------------------------------------------------------------- lesen und prüfen

def _skill_bauen(ordner, felder, anleitung, dateien):
    lizenz = felder.get("license")
    return Skill(ordner=ordner, name=felder["name"].strip(), beschreibung=felder["description"].strip(), anleitung=anleitung,
                 lizenz_angabe=lizenz.strip() if isinstance(lizenz, str) and lizenz.strip() else None, felder=felder,
                 beispiele=_unter(dateien, BEISPIEL_ORDNER), vorlagen=_unter(dateien, VORLAGEN_ORDNER),
                 skripte=[d for d in dateien if _ist_skript(ordner, d)])


def _skill_md(ordner):
    pfad = os.path.join(ordner, DATEI)
    if not os.path.isfile(pfad):
        raise SkillFehler([f"{DATEI} fehlt im Ordner {os.path.basename(os.path.normpath(ordner))}"])
    try:
        return _datei_lesen(pfad)
    except OSError as e:
        raise SkillFehler([f"{DATEI} nicht lesbar: {e}"]) from None


def lesen(ordner):
    """Skill-Ordner → Skill. SkillFehler, wenn SKILL.md fehlt oder Kopf, Name, Beschreibung oder Anleitung nicht stimmen."""
    felder, anleitung = _kopf_lesen(_skill_md(ordner))
    maengel = _maengel(felder, anleitung)
    if maengel:
        raise SkillFehler(maengel)
    return _skill_bauen(ordner, felder, anleitung, _dateien(ordner))


def pruefen(ordner):
    """Skill-Ordner nach E4 und KR23 prüfen → Pruefung. Wirft nie wegen des Formats – Mängel stehen in .fehler."""
    skill, fehler, angabe = None, [], None
    try:
        felder, anleitung = _kopf_lesen(_skill_md(ordner))
        if isinstance(felder.get("license"), str):
            angabe = felder["license"]
        fehler = _maengel(felder, anleitung)
        if not fehler:
            skill = _skill_bauen(ordner, felder, anleitung, _dateien(ordner))
    except SkillFehler as e:
        fehler = e.maengel
    lizenz, zugelassen, hinweise = _lizenz_bestimmen(ordner, angabe)
    skripte = skill.skripte if skill else skripte_finden(ordner)
    if skripte:
        hinweise.append("enthält Skripte: " + ", ".join(skripte) + " – vor der Übernahme lesen, nie ungeprüft ausführen (KR23)")
    return Pruefung(ordner=ordner, skill=skill, lizenz=lizenz, zugelassen=zugelassen, skripte=skripte, hinweise=hinweise,
                    fehler=fehler)


def pruefen_alle(wurzel):
    """Jeden Skill-Ordner (Ordner mit SKILL.md) unter wurzel einzeln prüfen → {relativer Pfad mit /: Pruefung}.
    In einen Skill-Ordner wird nicht weiter hinabgestiegen; wurzel selbst heißt ".", wenn sie eine SKILL.md hat."""
    aus = {}
    for ort, unter, namen in os.walk(wurzel):
        unter[:] = sorted(u for u in unter if not os.path.islink(os.path.join(ort, u)))
        if DATEI in namen:
            aus[os.path.relpath(ort, wurzel).replace(os.sep, "/")] = pruefen(ort)
            unter[:] = []
    return aus
