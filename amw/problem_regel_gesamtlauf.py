"""A2271: Feste Regeln für den Gesamtlauf – Wiederholen, wackelnde Tests, Zeitgrenze (TH178).

Reine Logik: keine Datenbank, keine Uhr. Das Wiederholen roter Tests im Lauf selbst baut P20;
dieses Modul entscheidet nur, was aus dem Ergebnis folgt.

Regeln:
- Rote Tests werden im selben Lauf wiederholt. Ist ein Test dann grün, „wackelt“ er; die AMW legt
  ein Headless-Paket „Test stabilisieren“ an. Sind alle roten Tests in der Wiederholung grün,
  gilt der Lauf als grün.
- Bleibt ein Test in der Wiederholung rot (oder wurde er nicht wiederholt), bleibt der Lauf rot,
  und ein Fall geht an S2 Bauer (Frist 2 h).
- Ein roter Lauf wird nie grün durch ein Grün in einem anderen Lauf: Ergebnisse mit fremder
  Lauf-Kennung zählen nicht.
- Die Zeitgrenze zählt nicht als rot: beim ersten Mal wird der Lauf einmal neu eingereiht,
  bei der zweiten Zeitgrenze geht ein Fall an S3 Lead (Frist 4 h).
"""
from dataclasses import dataclass
from typing import Iterable, Optional

from amw import problem_fristen

GRUEN = "gruen"
ROT = "rot"
ZEITGRENZE = "zeitgrenze"
ERGEBNISSE = (GRUEN, ROT, ZEITGRENZE)

ART_ROT = "gesamtlauf_rot"
ART_ZEITGRENZE = "gesamtlauf_zeitgrenze"
PAKET_TITEL = "Test stabilisieren"
PAKET_ART = "headless"

# Aktionen der Zeitgrenze
NEU_EINREIHEN = "neu_einreihen"
FALL = "fall"


@dataclass(frozen=True)
class Testergebnis:
    lauf: str
    test: str
    ergebnis: str                                          # gruen | rot


@dataclass(frozen=True)
class Paketvorschlag:
    titel: str
    art: str
    test: str
    lauf: str


@dataclass(frozen=True)
class Fallvorschlag:
    art: str
    stufe: str
    rolle: str
    frist_min: int
    lauf: str
    grund: str
    tests: tuple = ()


@dataclass(frozen=True)
class Entscheidung:
    lauf: str
    gruen: bool
    wackelt: tuple = ()                                    # Tests, die erst rot, dann grün waren
    rot: tuple = ()                                        # Tests, die rot blieben
    pakete: tuple = ()                                     # Paketvorschlag je wackelndem Test
    fall: Optional[Fallvorschlag] = None                   # S2 Bauer, wenn rot bleibt


@dataclass(frozen=True)
class Zeitgrenzenentscheidung:
    lauf: str
    aktion: str                                            # neu_einreihen | fall
    zaehlt_als_rot: bool = False                           # immer False
    fall: Optional[Fallvorschlag] = None


def _ergebnis_pruefen(ergebnis):
    if ergebnis not in (GRUEN, ROT):
        raise ValueError(f"unbekanntes Testergebnis: {ergebnis!r}")


def _frist(art: str, rolle: str, einstellung: Optional[dict]) -> int:
    """Frist in Minuten; Bauer und Lead haben immer eine Frist."""
    minuten = problem_fristen.frist(art, rolle, einstellung)
    if minuten is None:
        raise ValueError(f"keine Frist für {rolle} bei {art}")
    return minuten


def _sortiert(tests):
    return tuple(sorted(set(tests)))


def nach_wiederholung(lauf: str, erst_rot: Iterable[str],
                      wiederholung: Iterable[Testergebnis],
                      einstellung: Optional[dict] = None) -> Entscheidung:
    """Entscheidet einen Gesamtlauf nach der Wiederholung seiner roten Tests.

    `erst_rot`: Tests, die im ersten Durchgang von `lauf` rot waren.
    `wiederholung`: Ergebnisse der Wiederholung; nur solche mit `lauf == lauf` zählen –
    ein Grün aus einem anderen Lauf macht einen roten Lauf nie grün.
    `einstellung`: Projekt-Einstellung `problem_fristen` (siehe problem_fristen.frist)."""
    if not lauf:
        raise ValueError("Lauf ohne Kennung")
    rote = _sortiert(erst_rot)
    if not rote:
        return Entscheidung(lauf=lauf, gruen=True)

    im_lauf = {}
    for e in wiederholung:
        _ergebnis_pruefen(e.ergebnis)
        if e.lauf != lauf:
            continue
        # Mehrfach wiederholt: ein Rot im selben Lauf bleibt rot.
        if im_lauf.get(e.test) == ROT:
            continue
        im_lauf[e.test] = e.ergebnis

    wackelt = tuple(t for t in rote if im_lauf.get(t) == GRUEN)
    bleibt_rot = tuple(t for t in rote if im_lauf.get(t) != GRUEN)
    pakete = tuple(Paketvorschlag(PAKET_TITEL, PAKET_ART, t, lauf) for t in wackelt)

    fall = None
    if bleibt_rot:
        fall = Fallvorschlag(
            art=ART_ROT, stufe="S2", rolle="bauer",
            frist_min=_frist(ART_ROT, "bauer", einstellung),
            lauf=lauf,
            grund="Gesamtlauf bleibt nach Wiederholung rot: " + ", ".join(bleibt_rot),
            tests=bleibt_rot,
        )
    return Entscheidung(lauf=lauf, gruen=not bleibt_rot, wackelt=wackelt,
                        rot=bleibt_rot, pakete=pakete, fall=fall)


def nach_zeitgrenze(lauf: str, bisherige_zeitgrenzen: int = 0,
                    einstellung: Optional[dict] = None) -> Zeitgrenzenentscheidung:
    """Ein Gesamtlauf hat die Zeitgrenze erreicht. Das zählt nicht als rot.

    `bisherige_zeitgrenzen`: wie oft dieser Lauf die Zeitgrenze schon vorher erreicht hat.
    Beim ersten Mal: einmal neu einreihen. Ab dem zweiten Mal: Fall an S3 Lead (4 h)."""
    if not lauf:
        raise ValueError("Lauf ohne Kennung")
    if isinstance(bisherige_zeitgrenzen, bool) or not isinstance(bisherige_zeitgrenzen, int) \
            or bisherige_zeitgrenzen < 0:
        raise ValueError("bisherige_zeitgrenzen muss eine Zahl ≥ 0 sein")
    if bisherige_zeitgrenzen == 0:
        return Zeitgrenzenentscheidung(lauf=lauf, aktion=NEU_EINREIHEN)
    fall = Fallvorschlag(
        art=ART_ZEITGRENZE, stufe="S3", rolle="lead",
        frist_min=_frist(ART_ZEITGRENZE, "lead", einstellung),
        lauf=lauf,
        grund="Gesamtlauf erreicht zum zweiten Mal die Zeitgrenze",
    )
    return Zeitgrenzenentscheidung(lauf=lauf, aktion=FALL, fall=fall)
