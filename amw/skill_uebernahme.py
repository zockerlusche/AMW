"""Übernahme eines Skills aus dem Katalog: Prüfung, Freigabe, fester Stand (A2870). Reine Logik – die Seite kommt in P13.

Weg (die AMW schlägt nur vor, sie installiert nie selbst):
1. vorschlagen(con, katalog, name) – für einen Eintrag des Katalogs (Katalog-Bezug, P4) wird die Lizenz- und Skript-Prüfung
   (skill_format.pruefen, P3) am Skill-Ordner wiederholt und ein Vorschlag gebaut: Inhalt (die SKILL.md), Lizenz, Lizenztext,
   Urheber, Quelle und Commit als fester Stand, gefundene Skripte, Hinweise und – falls nicht übernehmbar – die Gründe. Dabei wird
   nichts gespeichert, nichts kopiert und nichts ausgeführt.
2. freigabe(vorschlag, …) – die ausdrückliche Freigabe des Menschen gilt genau für diesen Vorschlag (Fingerabdruck über alles,
   was übernommen würde, auch den Inhalt der Skripte). Enthält der Skill Skripte, nur mit skripte_gelesen=True (KR23).
3. uebernehmen(con, katalog, freigabe) – nur der Mensch im eigenen Terminal (nie aus einer Agenten-Sitzung, auch nicht der Lead):
   baut den Vorschlag neu und übernimmt nur, wenn er noch genau dem freigegebenen entspricht und die Prüfung bestanden ist. Neu:
   skill_sammlung.anlegen (Art fach, Lizenztext, Urheber, Commit als Stand). In den Ordner wird nichts geschrieben.

Update nur auf Wunsch: update_vorschlagen(con, katalog, name) zeigt vorher den Unterschied zur aktuellen Fassung (Inhalt als
unified diff, Quelle, Stand, Lizenz, Urheber, Lizenztext); erst uebernehmen mit Freigabe dieses Vorschlags legt über
skill_sammlung.aendern eine neue Fassung an – die alte bleibt unverändert. Einordnung (wofür, Kategorien, Ebene, Projekte) bleibt,
außer die Freigabe nennt sie neu. Nichts ruft dies von selbst auf.

Urheber: author bzw. metadata.author im Kopf der SKILL.md, sonst die Copyright-Zeile einer Lizenzdatei im Skill-Ordner, sonst der
Eigentümer der https-Quelle (github.com/<eigentümer>/…). Ohne Urheber, ohne festen Stand (Commit, 40 oder 64 Hex-Zeichen) oder ohne
bestandene Prüfung wird nicht übernommen.
"""
import difflib
import hashlib
import json
import os
import re
from dataclasses import dataclass, field

from . import rechte, skill_format, skill_sammlung

ARTEN = ("neu", "update")
_STAND = re.compile(r"[0-9a-f]{40}(?:[0-9a-f]{24})?")
_SATZ_ENDE = re.compile(r"(?<!\b\w)[.!?](?=\s+\S)")       # wie skill_sammlung: ein Satz endet hier
# A2878: „©“ bzw. „(c)“ allein am Zeilenanfang nur mit Jahr – der volle Apache-Text hat den Listenpunkt „(c) You must retain …“
_COPYRIGHT = re.compile(r"^\s*(?:Copyright\s*(?:\(c\)|©)|Copyright\s+(?=\d{4})|(?:©|\(c\))(?=\s*\d{4}))\s*(.*)$", re.IGNORECASE)
_JAHRE = re.compile(r"^(?:\d{4}(?:\s*[-–]\s*\d{4})?\s*,?\s*)+")
_VORBEHALT = re.compile(r"[.,;]?\s*All rights reserved\.?\s*$", re.IGNORECASE)


class NurMensch(PermissionError):
    """Übernehmen darf nur der Mensch im eigenen Terminal – nicht aus einer Agenten-Sitzung."""


class FreigabeFehlt(PermissionError):
    """Ohne ausdrückliche Freigabe genau dieses Vorschlags (bei Skripten: gelesen) wird nichts übernommen."""


class StandGeaendert(FreigabeFehlt):
    """Was jetzt übernommen würde, ist nicht mehr der freigegebene Vorschlag – neu vorschlagen und freigeben."""


class NichtUebernehmbar(ValueError):
    """Die Prüfung ist nicht bestanden (Lizenz, Format, Stand, Urheber, Name) – auch eine Freigabe ändert daran nichts."""


@dataclass
class Vorschlag:
    art: str                                               # neu | update
    name: str
    wofuer: str | None
    beschreibung: str
    inhalt: str                                            # die SKILL.md, wie sie im Ordner steht
    lizenz: str | None
    lizenztext: str | None
    urheber: str | None
    quelle: str | None
    stand: str | None                                      # Commit
    pfad: str | None
    plugin: str | None = None
    skripte: list = field(default_factory=list)
    hinweise: list = field(default_factory=list)
    gruende: list = field(default_factory=list)            # leer = Prüfung bestanden
    unterschied: str = ""                                  # nur beim Update
    basis_fassung: int | None = None                       # nur beim Update: die Fassung, gegen die verglichen wurde
    fingerabdruck: str = ""

    @property
    def uebernehmbar(self):
        return not self.gruende


@dataclass(frozen=True)
class Freigabe:
    name: str
    fingerabdruck: str
    art: str = "neu"
    skripte_gelesen: bool = False
    wofuer: str | None = None
    kategorien: dict | None = None
    ebene: str | None = None
    projekte: tuple | None = None


def freigabe(vorschlag, skripte_gelesen=False, wofuer=None, kategorien=None, ebene=None, projekte=None):
    """Die ausdrückliche Freigabe des Menschen für genau diesen Vorschlag (optional mit Einordnung)."""
    return Freigabe(name=vorschlag.name, fingerabdruck=vorschlag.fingerabdruck, art=vorschlag.art,
                    skripte_gelesen=bool(skripte_gelesen), wofuer=wofuer, kategorien=kategorien, ebene=ebene,
                    projekte=tuple(projekte) if projekte is not None else None)


# ---------------------------------------------------------------- lesen (nur lesen, nie ausführen)

def _lesen(pfad):
    with open(pfad, encoding="utf-8-sig", errors="replace") as f:
        return f.read().replace("\r\n", "\n").replace("\r", "\n")


def _lizenz_dateien(ordner):
    try:
        namen = sorted(os.listdir(ordner))
    except OSError:
        return []
    return [n for n in namen if skill_format.LIZENZ_DATEI.match(n) and os.path.isfile(os.path.join(ordner, n))]


def _lizenztext(ordner, angabe):
    """Der Lizenztext aus den Lizenzdateien im Skill-Ordner – ohne Datei die Angabe im Kopf."""
    texte = []
    for n in _lizenz_dateien(ordner):
        try:
            texte.append((n, _lesen(os.path.join(ordner, n))))
        except OSError:
            continue
    if len(texte) == 1:
        return texte[0][1]
    if texte:
        return "\n\n".join(f"== {n} ==\n{t}" for n, t in texte)
    return angabe or None


def _urheber(ordner, felder, quelle):
    for wert in (felder.get("author"), (felder.get("metadata") or {}).get("author")
                 if isinstance(felder.get("metadata"), dict) else None):
        if isinstance(wert, str) and wert.strip():
            return wert.strip()
    for n in _lizenz_dateien(ordner):
        try:
            zeilen = _lesen(os.path.join(ordner, n)).split("\n")
        except OSError:
            continue
        for z in zeilen:
            m = _COPYRIGHT.match(z)
            if not m:
                continue
            wer = _VORBEHALT.sub("", _JAHRE.sub("", m.group(1).strip())).strip(" .,;")
            if wer and "[" not in wer:
                return wer
    if isinstance(quelle, str) and quelle.startswith("https://"):
        teile = quelle[len("https://"):].split("/")
        if len(teile) > 1 and teile[1]:
            return teile[1]
    return None


def _ein_satz(beschreibung):
    text = re.sub(r"\s+", " ", beschreibung or "").strip()
    m = _SATZ_ENDE.search(text)
    return text[:m.end()] if m else (text or None)


def _skript_stand(ordner, skripte):
    aus = []
    for rel in skripte:
        try:
            with open(os.path.join(ordner, *rel.split("/")), "rb") as f:
                aus.append([rel, hashlib.sha256(f.read()).hexdigest()])
        except OSError:
            aus.append([rel, None])
    return aus


def _fingerabdruck(v, skripte_stand):
    teile = {k: getattr(v, k) for k in ("art", "name", "wofuer", "inhalt", "lizenz", "lizenztext", "urheber", "quelle", "stand",
                                         "pfad", "plugin", "skripte", "gruende", "unterschied", "basis_fassung")}
    teile["skript_stand"] = skripte_stand
    return hashlib.sha256(json.dumps(teile, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()


# ---------------------------------------------------------------- Vorschlag

def _unterschied(alt, v):
    zeilen = []
    for feld, name in (("quelle", "Quelle"), ("stand", "Stand"), ("lizenz", "Lizenz"), ("urheber", "Urheber")):
        if alt.get(feld) != getattr(v, feld):
            zeilen.append(f"{name}: {alt.get(feld)} → {getattr(v, feld)}")
    if (alt.get("lizenztext") or "") != (v.lizenztext or ""):
        zeilen.append("Lizenztext:")
        zeilen += difflib.unified_diff((alt.get("lizenztext") or "").split("\n"), (v.lizenztext or "").split("\n"),
                                       "Lizenztext (Sammlung)", "Lizenztext (Katalog)", lineterm="")
    if (alt.get("inhalt") or "") != v.inhalt:
        zeilen += difflib.unified_diff((alt.get("inhalt") or "").split("\n"), v.inhalt.split("\n"),
                                       f"Fassung {alt['fassung']} ({alt.get('stand')})", f"Katalog ({v.stand})", lineterm="")
    return "\n".join(zeilen)


def _bauen(con, katalog, name, art):
    if art not in ARTEN:
        raise ValueError(f"Art des Vorschlags ist {' oder '.join(ARTEN)}")
    eintrag = katalog.eintrag(name)                       # LookupError, wenn nicht (zugelassen) im Katalog
    herkunft = eintrag.herkunft or {}
    quelle, stand = herkunft.get("quelle") or katalog.quelle, herkunft.get("stand") or katalog.stand
    v = Vorschlag(art=art, name=eintrag.name, wofuer=None, beschreibung=eintrag.beschreibung, inhalt="", lizenz=None,
                  lizenztext=None, urheber=None, quelle=quelle, stand=stand, pfad=herkunft.get("pfad"),
                  plugin=herkunft.get("plugin"))
    skripte_stand = []
    try:
        ordner = katalog.skill_ordner(eintrag)
    except ValueError as e:
        ordner = None
        v.gruende.append(str(e))
    if ordner:
        pr = skill_format.pruefen(ordner)                 # P3 noch einmal – am Ordner, wie er jetzt ist
        try:
            v.inhalt = _lesen(os.path.join(ordner, skill_format.DATEI))
        except OSError:
            pass
        v.skripte, v.hinweise, v.lizenz = list(pr.skripte), list(pr.hinweise), pr.lizenz
        skripte_stand = _skript_stand(ordner, v.skripte)
        if not pr.uebernehmen:
            v.gruende += pr.fehler or [h for h in pr.hinweise if "Lizenz" in h] or ["Prüfung nicht bestanden"]
        if pr.skill is not None:
            if pr.skill.name != eintrag.name:
                v.gruende.append(f"Name im Skill-Ordner ist jetzt {pr.skill.name} – Katalog neu lesen")
            v.beschreibung = pr.skill.beschreibung
            v.wofuer = _ein_satz(pr.skill.beschreibung)
            v.urheber = _urheber(ordner, pr.skill.felder, quelle)
        if pr.uebernehmen:
            v.lizenztext = _lizenztext(ordner, pr.skill.lizenz_angabe if pr.skill else None)
            if not v.lizenztext:
                v.gruende.append("Lizenztext fehlt")
    if not (isinstance(stand, str) and _STAND.fullmatch(stand)):
        v.gruende.append(f"kein fester Stand (Commit) – {stand or 'leer'}")
    if not quelle:
        v.gruende.append("Quelle fehlt")
    if ordner and not v.urheber:
        v.gruende.append("Urheber nicht feststellbar (weder im Kopf noch in der Lizenzdatei noch aus der Quelle)")
    alt = skill_sammlung.lesen(con, eintrag.name)
    if art == "neu":
        if alt is not None:
            v.gruende.append(f"{eintrag.name} steht schon in der Sammlung – Update nur auf Wunsch (update_vorschlagen)")
    elif alt is None:
        v.gruende.append(f"{eintrag.name} ist nicht in der Sammlung – erst übernehmen")
    elif alt["art"] != "fach":
        v.gruende.append(f"{eintrag.name} ist in der Sammlung ein eigener Skill (Art {alt['art']}) – kein Update aus dem Katalog")
    else:
        v.basis_fassung = alt["fassung"]
        v.wofuer = alt["wofuer"]
        v.unterschied = _unterschied(alt, v)
        if not v.unterschied:
            v.gruende.append("kein Unterschied zur Sammlung – nichts zu aktualisieren")
    v.fingerabdruck = _fingerabdruck(v, skripte_stand)
    return v


def vorschlagen(con, katalog, name):
    """Vorschlag zur Übernahme eines Katalog-Skills (prüft, speichert nichts). LookupError, wenn er nicht im Katalog steht."""
    return _bauen(con, katalog, name, "neu")


def update_vorschlagen(con, katalog, name):
    """Vorschlag für ein Update eines übernommenen Skills – nur auf Wunsch; .unterschied zeigt vorher, was sich ändert."""
    return _bauen(con, katalog, name, "update")


# ---------------------------------------------------------------- Übernahme (nur mit Freigabe des Menschen)

def _nur_mensch():
    if rechte.aus_agenten_sitzung("cli"):
        wer = os.environ.get("AMW_AGENT")
        raise NurMensch("Skill übernehmen: nur der Mensch im eigenen Terminal – nicht aus einer Agenten-Sitzung"
                        f" ({'AMW_AGENT=' + wer if wer else 'Claude-Sitzung'}); die AMW schlägt nur vor")


def uebernehmen(con, katalog, freigabe, *, am_pc=False):
    """Den freigegebenen Vorschlag übernehmen → neu: id des Skills, update: Nummer der neuen Fassung.
    NurMensch aus einer Agenten-Sitzung; FreigabeFehlt ohne passende Freigabe (bei Skripten: nicht gelesen); StandGeaendert,
    wenn sich Ordner, Katalog oder Sammlung seit dem Vorschlag geändert haben; NichtUebernehmbar, wenn die Prüfung nicht besteht.
    am_pc=True setzt NUR der POST-Weg der Workbench hinter workbench_zugang (Rechner + Schlüssel) – der Mensch klickt dort am PC,
    auch wenn der Dienst die Umgebung einer Agenten-Sitzung geerbt hat (A2878, F5626). Nie in der Befehlszeile."""
    if not am_pc:
        _nur_mensch()
    if not isinstance(freigabe, Freigabe):
        raise FreigabeFehlt("Skill übernehmen: ohne ausdrückliche Freigabe des Menschen wird nichts übernommen")
    v = _bauen(con, katalog, freigabe.name, freigabe.art)
    if freigabe.fingerabdruck != v.fingerabdruck:
        raise StandGeaendert(f"Skill {v.name}: die Freigabe gilt nicht für das, was jetzt übernommen würde (Ordner, Katalog oder"
                             " Sammlung geändert oder anderer Vorschlag) – neu vorschlagen und freigeben")
    if not v.uebernehmbar:
        raise NichtUebernehmbar(f"Skill {v.name} wird nicht übernommen: " + "; ".join(v.gruende))
    if v.skripte and not freigabe.skripte_gelesen:
        raise FreigabeFehlt(f"Skill {v.name} enthält Skripte ({', '.join(v.skripte)}) – Freigabe nur, wenn sie gelesen sind (KR23)")
    einordnung = {k: getattr(freigabe, k) for k in ("wofuer", "kategorien", "ebene") if getattr(freigabe, k) is not None}
    if freigabe.projekte is not None:
        einordnung["projekte"] = list(freigabe.projekte)
    fest = dict(inhalt=v.inhalt, quelle=v.quelle, lizenz=v.lizenz, lizenztext=v.lizenztext, urheber=v.urheber, stand=v.stand)
    if v.art == "neu":
        einordnung.setdefault("wofuer", v.wofuer)
        einordnung.setdefault("ebene", "allgemein")
        return skill_sammlung.anlegen(con, v.name, art="fach", **einordnung, **fest)
    return skill_sammlung.aendern(con, v.name, **einordnung, **fest)
