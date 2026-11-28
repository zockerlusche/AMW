"""Fristen- und Besitzertabelle für Probleme (TH178, Paket A2266).

Reine Logik: kein Speicher, kein DB-Zugriff. Die Projekt-Einstellung
``problem_fristen`` wird als dict übergeben, z. B.::

    {"bauer": 45, "pruefer:headless_annahme": 720}

Schlüssel ist ``"<rolle>"`` oder ``"<rolle>:<art>"``, Wert sind Minuten.

Reihenfolge bei ``frist``: das Genauere schlägt das Allgemeinere –
Einstellung ``rolle:art`` → Vorgabe ``rolle:art`` (Ausnahme/Sonderweg)
→ Einstellung ``rolle`` → Vorgabe der Rolle.
"""

from __future__ import annotations

from typing import NamedTuple, Optional

STUFEN = ("S1", "S2", "S3", "S4")
STUFE_NAMEN = {
    "S1": "Regel der AMW",
    "S2": "Zuständiger",
    "S3": "Lead",
    "S4": "Marcel",
}

ROLLEN = (
    "bauer",
    "pruefer",
    "schneider",
    "starter",
    "laufbesitzer",
    "lead",
    "marcel",
)

# Vorgabe je Rolle in Minuten. None = keine Frist (marcel) bzw. keine
# allgemeine Vorgabe (Rolle hat nur Fristen auf Sonderwegen).
VORGABE_ROLLE = {
    "bauer": 60,
    "pruefer": 240,
    "lead": 240,
    "marcel": None,
    "schneider": None,
    "starter": None,
    "laufbesitzer": None,
}

# Ausnahmen je (rolle, art) in Minuten.
VORGABE_AUSNAHMEN = {
    ("bauer", "pruefbitte_rot"): 120,
    ("bauer", "gesamtlauf_rot"): 120,
    ("bauer", "speichergrenze"): 15,
    ("pruefer", "headless_annahme"): 1440,  # E4
    ("pruefer", "nachbesserung_erfolglos"): 1440,  # E6
    ("lead", "planentwurf"): 1440,
    ("lead", "delta_freigabe"): 1440,
    ("lead", "abnahme_empfehlung"): 1440,
    ("lead", "thema_ohne_paket"): 1440,
    ("lead", "main_rot"): 120,
    ("lead", "freigabe_fenster"): 15,  # danach S4
}

# Marcel: keine Frist zum Weitergeben.
MARCEL_ZWEITER_PUSH = 1440
MARCEL_CO_UND_LEAD = 4320


class Sonderweg(NamedTuple):
    """Fester Weg einer Art.

    s1: Wartezeit der AMW-Regel in Minuten (None = keine S1-Stufe)
    einmal_neu: vor der Stufe wird einmal neu versucht/eingereiht
    stufe, rolle, frist: die zuständige Stufe danach
    danach: nächste Stufe nach Ablauf (z. B. "S4")
    danach_nur_bei: Bedingung für ``danach`` (None = immer)
    parallel: (stufe, rolle), die gleichzeitig informiert wird
    """

    s1: Optional[int]
    stufe: str
    rolle: Optional[str]
    frist: Optional[int]
    einmal_neu: bool = False
    danach: Optional[str] = None
    danach_nur_bei: Optional[str] = None
    parallel: Optional[tuple] = None


SONDERWEGE = {
    "wartung_kette": Sonderweg(30, "S2", "starter", 60),
    "versionsprobe": Sonderweg(
        30, "S3", "lead", 240, einmal_neu=True, danach="S4", danach_nur_bei="sicherheit"
    ),
    "platz_reset": Sonderweg(10, "S3", "lead", 240),
    "schlange_passt_nicht": Sonderweg(None, "S2", "laufbesitzer", 60),
    "headless_haengt": Sonderweg(None, "S2", "pruefer", 240),
    "headless_start_3x": Sonderweg(None, "S2", "schneider", 240),
    "waechter_absage": Sonderweg(None, "S2", "schneider", 240),
    "fehlserie": Sonderweg(None, "S2", "pruefer", 240),
    "online_sync": Sonderweg(60, "S3", "lead", 240, danach="S4"),
    "gesamtlauf_zeitgrenze": Sonderweg(None, "S3", "lead", 240, einmal_neu=True),
    "gesamtlauf_rot": Sonderweg(None, "S2", "bauer", 120),
    "anbieter": Sonderweg(None, "S4", "marcel", None, parallel=("S2", "lead")),
}

DIREKT_S4 = frozenset(
    {
        "loeschen",
        "daten",
        "kosten",  # auch Grenzen lockern
        "rechte",
        "sicherheit",
        "aussen",
        "freigabe_fenster",  # nach 15 Minuten beim Lead
        "agent_neustart",
        "anbieter",
        "sicherung_2x",
        "platte_rot",
    }
)


def _rolle_pruefen(rolle: str) -> None:
    if rolle not in ROLLEN:
        raise ValueError(f"unbekannte Rolle: {rolle!r}")


def _minuten(wert, schluessel: str) -> int:
    if isinstance(wert, bool) or not isinstance(wert, int) or wert <= 0:
        raise ValueError(f"problem_fristen[{schluessel!r}] muss eine positive Minutenzahl sein")
    return wert


def einstellung_pruefen(einstellung: Optional[dict]) -> dict:
    """Prüft die Projekt-Einstellung und gibt sie (oder {}) zurück."""
    if not einstellung:
        return {}
    if not isinstance(einstellung, dict):
        raise ValueError("problem_fristen muss ein dict sein")
    for schluessel, wert in einstellung.items():
        if not isinstance(schluessel, str) or not schluessel:
            raise ValueError(f"ungültiger Schlüssel: {schluessel!r}")
        rolle, _, art = schluessel.partition(":")
        _rolle_pruefen(rolle)
        if ":" in schluessel and not art:
            raise ValueError(f"ungültiger Schlüssel: {schluessel!r}")
        _minuten(wert, schluessel)
    return einstellung


def vorgabe(art: str, rolle: str) -> Optional[int]:
    """Vorgabe-Frist ohne Projekt-Einstellung."""
    _rolle_pruefen(rolle)
    if (rolle, art) in VORGABE_AUSNAHMEN:
        return VORGABE_AUSNAHMEN[(rolle, art)]
    weg = SONDERWEGE.get(art)
    if weg is not None and weg.rolle == rolle and weg.frist is not None:
        return weg.frist
    return VORGABE_ROLLE[rolle]


def frist(art: str, rolle: str, einstellung: Optional[dict] = None) -> Optional[int]:
    """Frist in Minuten für ``rolle`` bei Problemen der ``art``.

    None heißt: keine Frist (Marcel bzw. Rolle ohne Vorgabe).
    """
    _rolle_pruefen(rolle)
    einstellung = einstellung_pruefen(einstellung)
    genau = f"{rolle}:{art}"
    if genau in einstellung:
        return einstellung[genau]
    spezifisch = (rolle, art) in VORGABE_AUSNAHMEN or (
        art in SONDERWEGE
        and SONDERWEGE[art].rolle == rolle
        and SONDERWEGE[art].frist is not None
    )
    if spezifisch:
        return vorgabe(art, rolle)
    if rolle in einstellung:
        return einstellung[rolle]
    return VORGABE_ROLLE[rolle]


def sonderweg(art: str) -> Optional[Sonderweg]:
    """Fester Sonderweg der Art oder None."""
    return SONDERWEGE.get(art)


def s1(art: str) -> Optional[tuple]:
    """(Wartezeit, nächste Stufe, Rolle), wenn die Art eine S1-Regel hat."""
    weg = SONDERWEGE.get(art)
    if weg is None or weg.s1 is None:
        return None
    return (weg.s1, weg.stufe, weg.rolle)


def direkt_s4(art: str) -> bool:
    """True, wenn die Art direkt zu Marcel (S4) geht."""
    return art in DIREKT_S4


def marcel_zweiter_push(minuten_offen: int) -> bool:
    """Zweiter Push an Marcel nach 1440 Minuten."""
    return minuten_offen >= MARCEL_ZWEITER_PUSH


def co_und_lead_duerfen(minuten_offen: int, ruecknehmbar: bool, g12: bool) -> bool:
    """Nach 4320 Minuten dürfen Co und Lead gemeinsam entscheiden –
    nur bei rücknehmbaren Fällen und nie bei G12."""
    return minuten_offen >= MARCEL_CO_UND_LEAD and ruecknehmbar and not g12


def darf_aendern(wer: str, alt: int, neu: int) -> bool:
    """Darf ``wer`` eine Frist von ``alt`` auf ``neu`` Minuten ändern?

    Kürzen: lead und marcel. Verlängern (Lockern): nur marcel.
    """
    if isinstance(neu, bool) or not isinstance(neu, int) or neu <= 0:
        return False
    if neu > alt:
        return wer == "marcel"
    return wer in ("lead", "marcel")
