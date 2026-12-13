"""Quellen-Liste für Skills und Katalog-Bezug per Git (A2869, E3, KR23).

Quellen-Liste: gespeicherte Einstellung dieses PCs in %LOCALAPPDATA%\\amw\\skill_quellen.json (neben einstellungen.json, nie
im Repo). Fehlt die Datei oder ist sie unlesbar, gilt die Vorgabe https://github.com/anthropics/skills (E3). Eine Quelle ist
eine https-Adresse eines Git-Repos oder ein vollständiger Pfad zu einem Ordner auf diesem PC (z. B. ein lokaler Spiegel).

Ändern nur durch den Menschen im eigenen Terminal (nicht von Hand in der Datei, Lead 12.12.):
  python -m amw.skill_quellen dazu <quelle>  ·  python -m amw.skill_quellen weg <quelle>  ·  lesen darf jeder: … liste

Bezug (Weg nach außen, fremde Software nach KR23):
- Nur auf ausdrücklichen Befehl des Menschen:  python -m amw.skill_quellen holen https://github.com/anthropics/skills
  Kein anderes Modul ruft holen() auf – nie automatisch, nie im Hintergrund, nie durch einen Agenten: aus einer Agenten-Sitzung
  (AMW_AGENT, CLAUDECODE – auch der Lead) weist holen() ab (NurMensch, rechte.aus_agenten_sitzung wie die Rechte-Einstellungen).
- Vor dem Holen: die Quelle muss in der Quellen-Liste stehen (sonst NichtInListe, nichts wird angelegt oder aufgerufen),
  und die Betriebsart muss die Verbindung zulassen (betriebsart.pruefe).
- Zielort: ein eigener, neuer, leerer Ordner %LOCALAPPDATA%\\amw\\skill_bezug\\<quelle>\\<zeitstempel> (je Holen ein neuer).
- Befehl: git clone --no-local --depth 1 --no-tags --single-branch --no-recurse-submodules -- <quelle> <zielort>
  mit -c protocol.allow=never (nur https bzw. file für lokale Ordner), core.symlinks=false, ohne Rückfrage nach Zugangsdaten
  und ohne LFS-Inhalte; danach git rev-parse HEAD für den Stand. Aus dem geholten Ordner wird nichts ausgeführt.

Katalog: aus .claude-plugin/marketplace.json (Plugins → Skill-Ordner) oder, wenn die Datei fehlt, aus jeder SKILL.md im
geholten Ordner. Jeder Skill-Ordner wird mit skill_format.pruefen geprüft; die Lizenz klärt deren Parser je Ordner (E4: nur
Apache 2.0, MIT, CC-BY). In den Katalog kommt nur, was zugelassen ist – mit Name, Beschreibung, Lizenz und Herkunft (Quelle,
Stand, Pfad, Plugin); alles andere steht mit Grund unter „abgelehnt“. Skripte werden als Hinweis gemeldet, nie ausgeführt.
"""
import argparse
import datetime
import json
import os
import posixpath
import re
import subprocess
import sys
from dataclasses import asdict, dataclass, field

from . import einstellungen_ort, rechte, skill_format

VORGABE = ("https://github.com/anthropics/skills",)
DATEINAME = "skill_quellen.json"
ABLAGE_NAME = "skill_bezug"
MARKETPLACE = (".claude-plugin", "marketplace.json")
FRIST_S = 600
_URL = re.compile(r"^https://([A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?)+)"
                  r"((?:/[A-Za-z0-9_][A-Za-z0-9._-]*)+)/?$")


class NichtInListe(PermissionError):
    """Die Quelle steht nicht in der Quellen-Liste – es wird nichts geholt."""


class NurMensch(PermissionError):
    """Holen und die Quellen-Liste ändern darf nur der Mensch im eigenen Terminal – nicht aus einer Agenten-Sitzung."""


def nur_mensch(was, *, am_pc=False):
    """Wirft NurMensch, wenn der Aufruf aus einer Agenten-Sitzung kommt (AMW_AGENT, CLAUDECODE …) – auch für den Lead.
    am_pc=True setzt NUR der POST-Weg der Workbench hinter workbench_zugang (Rechner + Schlüssel): dort klickt der Mensch am PC,
    auch wenn der Dienst die Umgebung einer Agenten-Sitzung geerbt hat (A2878, F5626). Nie in der Befehlszeile."""
    if not am_pc and rechte.aus_agenten_sitzung("cli"):                 # dieselbe Prüfung wie die Nur-Mensch-Befehle der Befehlszeile (A2301)
        wer = os.environ.get("AMW_AGENT")
        raise NurMensch(f"{was}: nur der Mensch im eigenen Terminal – nicht aus einer Agenten-Sitzung"
                        f" ({'AMW_AGENT=' + wer if wer else 'Claude-Sitzung'})")


class BezugFehler(RuntimeError):
    """git clone (oder das Lesen des Stands) ist fehlgeschlagen."""


# ---------------------------------------------------------------- Quellen-Liste

def pfad():
    """Ort der Quellen-Liste: neben einstellungen.json dieses PCs."""
    return os.path.join(os.path.dirname(einstellungen_ort.pfad()), DATEINAME)


def _ablage():
    return os.path.join(os.path.dirname(einstellungen_ort.pfad()), ABLAGE_NAME)


def quelle_pruefen(quelle):
    """Bereinigte Quelle (https-Adresse ohne / und .git am Ende, oder normalisierter Pfad) – ValueError, wenn ungültig."""
    q = str(quelle or "").strip()
    if not q:
        raise ValueError("Quelle ist leer")
    if "://" in q:
        m = _URL.match(q)
        if not m:
            raise ValueError(f"Quelle „{q[:120]}“ ungültig: nur https://host/pfad mit Buchstaben, Ziffern, . _ -")
        weg = m.group(2)
        if weg.endswith(".git"):
            weg = weg[:-4]
        if not weg.strip("/"):
            raise ValueError(f"Quelle „{q[:120]}“ ungültig: Pfad zum Repo fehlt")
        return f"https://{m.group(1).lower()}{weg}"
    if q.startswith("-") or "::" in q or not os.path.isabs(q):
        raise ValueError(f"Quelle „{q[:120]}“ ungültig: https-Adresse oder vollständiger Pfad zu einem Ordner")
    q = os.path.normpath(q)
    if not os.path.isdir(q):
        raise ValueError(f"Ordner gibt es nicht: {q}")
    return q


def _ist_adresse(quelle):
    return quelle.startswith("https://")


def _gleich(a, b):
    if _ist_adresse(a) or _ist_adresse(b):
        return a == b
    return os.path.normcase(os.path.normpath(a)) == os.path.normcase(os.path.normpath(b))


def laden(datei=None):
    """Die gespeicherte Quellen-Liste; ohne (lesbare) Datei die Vorgabe."""
    try:
        with open(datei or pfad(), encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError):
        return list(VORGABE)
    liste = d.get("quellen") if isinstance(d, dict) else None
    if not isinstance(liste, list):
        return list(VORGABE)
    return [q for q in liste if isinstance(q, str) and q.strip()]


def speichern(quellen, datei=None, *, am_pc=False):
    """Quellen prüfen, doppelte entfernen und speichern → die gespeicherte Liste. ValueError, wenn eine Quelle ungültig ist.
    NurMensch aus einer Agenten-Sitzung (außer am_pc, siehe nur_mensch)."""
    nur_mensch("Quellen-Liste ändern", am_pc=am_pc)
    aus = []
    for q in quellen:
        q = quelle_pruefen(q)
        if not any(_gleich(q, x) for x in aus):
            aus.append(q)
    datei = datei or pfad()
    os.makedirs(os.path.dirname(datei), exist_ok=True)
    neu = datei + ".neu"
    with open(neu, "w", encoding="utf-8") as f:
        json.dump({"quellen": aus}, f, ensure_ascii=False, indent=2)
    os.replace(neu, datei)
    return aus


def in_liste(quelle, datei=None):
    """Die Quelle so, wie sie in der Liste steht – NichtInListe, wenn sie dort nicht steht (oder ungültig ist)."""
    try:
        q = quelle_pruefen(quelle)
    except ValueError as e:
        raise NichtInListe(f"Quelle nicht in der Quellen-Liste: {e}") from None
    for x in laden(datei):
        try:
            if _gleich(q, quelle_pruefen(x)):
                return q
        except ValueError:
            continue
    raise NichtInListe(f"Quelle nicht in der Quellen-Liste: {q} – erst eintragen: python -m amw.skill_quellen dazu {q}")


def dazu(quelle, datei=None, *, am_pc=False):
    """Eine Quelle an die Liste hängen (nur der Mensch) → die gespeicherte Liste."""
    return speichern([*laden(datei), quelle], datei, am_pc=am_pc)


def weg(quelle, datei=None, *, am_pc=False):
    """Eine Quelle aus der Liste nehmen (nur der Mensch) → die gespeicherte Liste. ValueError, wenn sie nicht drinsteht."""
    nur_mensch("Quellen-Liste ändern", am_pc=am_pc)
    alt = laden(datei)
    try:
        q = quelle_pruefen(quelle)
    except ValueError:
        q = str(quelle or "").strip()
    rest = [x for x in alt if not _gleich_roh(q, x)]
    if len(rest) == len(alt):
        raise ValueError(f"steht nicht in der Quellen-Liste: {q}")
    return speichern(rest, datei, am_pc=am_pc)


def _gleich_roh(q, x):
    try:
        return _gleich(q, quelle_pruefen(x))
    except ValueError:
        return q == x


# ---------------------------------------------------------------- Bezug (nur auf Befehl des Menschen)

@dataclass
class Bezug:
    quelle: str
    ordner: str
    stand: str


def _kurzname(quelle):
    roh = quelle[len("https://"):] if _ist_adresse(quelle) else os.path.basename(os.path.normpath(quelle))
    return re.sub(r"[^A-Za-z0-9._-]+", "-", roh).strip("-.")[:80] or "quelle"


def _neuer_ordner(ablage, quelle):
    basis = os.path.join(ablage, _kurzname(quelle))
    stempel = datetime.datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    ziel, n = os.path.join(basis, stempel), 1
    while os.path.exists(ziel):
        n += 1
        ziel = os.path.join(basis, f"{stempel}-{n}")
    return ziel


def _git_umgebung():
    env = dict(os.environ)
    env.update(GIT_TERMINAL_PROMPT="0", GIT_LFS_SKIP_SMUDGE="1", GCM_INTERACTIVE="never", GIT_ASKPASS="", SSH_ASKPASS="")
    return env


def _git(args, frist=FRIST_S):
    try:
        return subprocess.run(["git", *args], capture_output=True, text=True, encoding="utf-8", errors="replace",
                              stdin=subprocess.DEVNULL, env=_git_umgebung(), timeout=frist,
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.TimeoutExpired) as e:
        raise BezugFehler(f"git {args[0] if args else ''}: {e}") from None


def holen(quelle, einstellung=None, ablage=None, ziel=None, *, am_pc=False):
    """Quelle per git clone in einen eigenen, leeren Ordner holen → Bezug. Nur vom Befehl `holen` aufrufen.
    NurMensch aus einer Agenten-Sitzung; NichtInListe, wenn die Quelle nicht in der Quellen-Liste steht; FileExistsError, wenn ziel
    schon Inhalt hat."""
    nur_mensch("Skills holen", am_pc=am_pc)             # zuerst: nur auf Befehl des Menschen (KR23, Lead 12.12.)
    q = in_liste(quelle, einstellung)                   # dann: ohne Eintrag geschieht nichts
    if ziel is None:
        ziel = _neuer_ordner(ablage or _ablage(), q)
    ziel = os.path.abspath(ziel)
    if os.path.exists(ziel) and (not os.path.isdir(ziel) or os.listdir(ziel)):
        raise FileExistsError(f"Zielordner ist nicht leer: {ziel}")
    if _ist_adresse(q):
        from . import betriebsart
        betriebsart.pruefe(q, "Skill-Bezug")
        erlaubt = ["-c", "protocol.allow=never", "-c", "protocol.https.allow=always"]
    else:
        erlaubt = ["-c", "protocol.allow=never", "-c", "protocol.file.allow=always"]
    os.makedirs(ziel, exist_ok=True)
    r = _git([*erlaubt, "-c", "core.symlinks=false", "-c", "core.autocrlf=false", "-c", "credential.interactive=false",
              "clone", "-q", "--no-local", "--depth", "1", "--no-tags", "--single-branch", "--no-recurse-submodules",
              "--", q if _ist_adresse(q) else os.path.abspath(q), ziel])
    if r.returncode:
        raise BezugFehler(f"git clone {q}: {(r.stderr or r.stdout).strip()[-400:]}")
    s = _git(["-C", ziel, "rev-parse", "HEAD"], 60)
    stand = s.stdout.strip()
    if s.returncode or not re.fullmatch(r"[0-9a-f]{40,64}", stand):
        raise BezugFehler(f"Stand von {ziel} nicht lesbar: {(s.stderr or s.stdout).strip()[-200:]}")
    return Bezug(quelle=q, ordner=ziel, stand=stand)


# ---------------------------------------------------------------- Katalog (nur lesen)

@dataclass
class Eintrag:
    name: str
    beschreibung: str
    lizenz: str
    herkunft: dict                                       # quelle, stand, pfad (relativ, mit /), plugin
    skripte: list = field(default_factory=list)
    hinweise: list = field(default_factory=list)


@dataclass
class Abgelehnt:
    pfad: str
    grund: str
    plugin: str | None = None


@dataclass
class Katalog:
    quelle: str
    stand: str | None
    ordner: str
    aus_marketplace: bool
    eintraege: list = field(default_factory=list)
    abgelehnt: list = field(default_factory=list)

    def als_dict(self):
        return asdict(self)

    @classmethod
    def aus_dict(cls, d):
        """Gegenstück zu als_dict (ein gespeicherter Katalog wird wieder lesbar)."""
        return cls(quelle=d["quelle"], stand=d.get("stand"), ordner=d["ordner"], aus_marketplace=bool(d.get("aus_marketplace")),
                   eintraege=[Eintrag(**e) for e in d.get("eintraege") or []],
                   abgelehnt=[Abgelehnt(**a) for a in d.get("abgelehnt") or []])

    def eintrag(self, name):
        """Der zugelassene Eintrag dieses Namens – LookupError, wenn er nicht im Katalog steht (auch wenn abgelehnt)."""
        for e in self.eintraege:
            if e.name == name:
                return e
        raise LookupError(f"Skill {name} steht nicht im Katalog von {self.quelle}")

    def skill_ordner(self, eintrag):
        """Ordner des Eintrags im geholten Ordner – ValueError, wenn sein Pfad außerhalb des geholten Ordners läge."""
        rel = str(eintrag.herkunft.get("pfad") or "")
        if not rel or not _innen(self.ordner, rel):
            raise ValueError(f"Skill-Pfad {rel[:120]} liegt außerhalb des geholten Ordners – wird nicht gelesen")
        return self.ordner if rel == "." else os.path.join(self.ordner, *rel.split("/"))


def _innen(wurzel, rel):
    """Liegt rel (relativ, mit /) innerhalb von wurzel – auch nach Auflösen von Verknüpfungen?"""
    if rel.startswith("../") or rel == ".." or posixpath.isabs(rel) or re.match(r"^[A-Za-z]:", rel):
        return False
    w = os.path.realpath(wurzel)
    z = os.path.realpath(os.path.join(wurzel, *rel.split("/")))
    return z == w or z.startswith(w.rstrip(os.sep) + os.sep)


def _rel(*teile):
    r = posixpath.normpath(posixpath.join(*[str(t).replace("\\", "/") for t in teile]))
    return "." if r in ("", ".") else r


def _marketplace(ordner):
    """[(rel, plugin)] aus marketplace.json oder None, wenn die Datei fehlt. ValueError, wenn sie unlesbar ist."""
    datei = os.path.join(ordner, *MARKETPLACE)
    if not os.path.isfile(datei):
        return None
    try:
        with open(datei, encoding="utf-8-sig") as f:
            d = json.load(f)
    except (OSError, ValueError) as e:
        raise ValueError(f"{'/'.join(MARKETPLACE)} nicht lesbar: {e}") from None
    plugins = d.get("plugins") if isinstance(d, dict) else None
    if not isinstance(plugins, list):
        raise ValueError(f"{'/'.join(MARKETPLACE)}: plugins fehlt")
    aus = []
    for p in plugins:
        if not isinstance(p, dict):
            continue
        name = p.get("name") if isinstance(p.get("name"), str) else None
        quelle = p.get("source", "./")
        if not isinstance(quelle, str):
            aus.append((None, name, "Plugin-Quelle liegt außerhalb dieses Repos – wird nicht geholt"))
            continue
        skills = p.get("skills")
        if isinstance(skills, list):
            for s in skills:
                if isinstance(s, str) and s.strip():
                    aus.append((_rel(quelle, s.strip()), name, None))
        else:
            aus.append((_rel(quelle), name, "alle"))
    return aus


def _grund(pr):
    if pr.fehler:
        return "; ".join(pr.fehler)
    lizenz = [h for h in pr.hinweise if "Lizenz" in h]
    return "; ".join(lizenz or pr.hinweise) or "nicht zugelassen"


def katalog_lesen(ordner, herkunft):
    """Geholten Ordner lesen → Katalog. herkunft: {"quelle", "stand"}. Liest nur, führt nichts aus."""
    quelle, stand = herkunft.get("quelle"), herkunft.get("stand")
    ziele = _marketplace(ordner)
    k = Katalog(quelle=quelle, stand=stand, ordner=ordner, aus_marketplace=ziele is not None)
    pruefungen = []                                      # (rel, plugin, Pruefung oder Grund)
    if ziele is None:
        for rel, pr in skill_format.pruefen_alle(ordner).items():
            if rel.split("/", 1)[0] != ".git":
                pruefungen.append((rel, None, pr))
    else:
        for rel, plugin, art in ziele:
            if rel is None:
                pruefungen.append((f"({plugin or 'Plugin'})", plugin, art))
            elif not _innen(ordner, rel):
                pruefungen.append((rel, plugin, "liegt außerhalb des geholten Ordners – wird nicht gelesen"))
            elif art == "alle":
                basis = os.path.join(ordner, *rel.split("/")) if rel != "." else ordner
                for unter, pr in skill_format.pruefen_alle(basis).items():
                    r = _rel(rel, unter)
                    if r.split("/", 1)[0] != ".git":
                        pruefungen.append((r, plugin, pr))
            else:
                pruefungen.append((rel, plugin, skill_format.pruefen(os.path.join(ordner, *rel.split("/")))))
    gesehen, namen = set(), set()
    for rel, plugin, pr in pruefungen:
        if rel in gesehen:
            continue
        gesehen.add(rel)
        if isinstance(pr, str):
            k.abgelehnt.append(Abgelehnt(pfad=rel, grund=pr, plugin=plugin))
        elif not pr.uebernehmen:
            k.abgelehnt.append(Abgelehnt(pfad=rel, grund=_grund(pr), plugin=plugin))
        elif pr.skill.name in namen:
            k.abgelehnt.append(Abgelehnt(pfad=rel, grund=f"Name {pr.skill.name} steht schon im Katalog", plugin=plugin))
        else:
            namen.add(pr.skill.name)
            k.eintraege.append(Eintrag(name=pr.skill.name, beschreibung=pr.skill.beschreibung, lizenz=pr.lizenz,
                                       herkunft={"quelle": quelle, "stand": stand, "pfad": rel, "plugin": plugin},
                                       skripte=list(pr.skripte), hinweise=list(pr.hinweise)))
    return k


def katalog_holen(quelle, einstellung=None, ablage=None, *, am_pc=False):
    """Holen und lesen → Katalog. Nur vom Befehl `holen` oder vom Knopf „Katalog holen“ der Workbench (am_pc) aufrufen."""
    b = holen(quelle, einstellung=einstellung, ablage=ablage, am_pc=am_pc)
    return katalog_lesen(b.ordner, {"quelle": b.quelle, "stand": b.stand})


# ---------------------------------------------------------------- Befehl des Menschen

def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m amw.skill_quellen", description="Quellen-Liste und Katalog-Bezug für Skills")
    teil = ap.add_subparsers(dest="befehl", required=True)
    li = teil.add_parser("liste", help="Quellen-Liste zeigen")
    li.add_argument("--einstellung", default=None, help=argparse.SUPPRESS)
    for name, hilfe in (("dazu", "Quelle an die Liste hängen (nur der Mensch)"), ("weg", "Quelle aus der Liste nehmen (nur der Mensch)")):
        x = teil.add_parser(name, help=hilfe)
        x.add_argument("quelle")
        x.add_argument("--einstellung", default=None, help=argparse.SUPPRESS)
    ho = teil.add_parser("holen", help="Quelle aus der Liste per git clone holen und den Katalog zeigen")
    ho.add_argument("quelle")
    ho.add_argument("--einstellung", default=None, help=argparse.SUPPRESS)
    ho.add_argument("--ablage", default=None, help=argparse.SUPPRESS)
    a = ap.parse_args(argv)
    if a.befehl == "liste":
        for q in laden(a.einstellung):
            print(q)
        return 0
    if a.befehl in ("dazu", "weg"):
        try:
            liste = (dazu if a.befehl == "dazu" else weg)(a.quelle, a.einstellung)
        except (NurMensch, ValueError, OSError) as e:
            print(f"Nicht geändert: {e}")
            return 1
        print("Quellen-Liste:")
        for q in liste:
            print(f"  {q}")
        return 0
    try:
        k = katalog_holen(a.quelle, einstellung=a.einstellung, ablage=a.ablage)
    except (NurMensch, NichtInListe, FileExistsError, BezugFehler, ValueError, OSError) as e:
        print(f"Nicht geholt: {e}")
        return 1
    print(f"Geholt: {k.quelle} @ {(k.stand or '')[:12]} nach {k.ordner}"
          f" ({'marketplace.json' if k.aus_marketplace else 'alle SKILL.md'})")
    print(f"Katalog: {len(k.eintraege)} Skill(s)")
    for e in k.eintraege:
        print(f"  {e.name} [{e.lizenz}] – {e.beschreibung[:100]} ({e.herkunft['pfad']})")
        for h in e.hinweise:
            print(f"    Hinweis: {h}")
    if k.abgelehnt:
        print(f"Nicht übernommen: {len(k.abgelehnt)}")
        for x in k.abgelehnt:
            print(f"  {x.pfad}: {x.grund}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
