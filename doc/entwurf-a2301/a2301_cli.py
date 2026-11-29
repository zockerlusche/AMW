import re, sys
p = "amw/cli.py"
s = open(p, encoding="utf-8").read()
n0 = s
def ers(alt, neu, anzahl=None):
    global s
    c = s.count(alt)
    if c == 0 or (anzahl is not None and c != anzahl):
        sys.exit(f"{c}x: {alt!r}")
    s = s.replace(alt, neu)
ers("from . import betrieb, db, kern, schirm, ueberwachung, wissen", "from . import betrieb, db, kern, rechte, schirm, ueberwachung, wissen", 1)
ers("_von(a) != kern.ENTWICKLER or _aus_agenten_sitzung()", "not rechte.mensch_im_terminal(_von(a), KANAL.get())")
ers("_von(a) == kern.ENTWICKLER and not _aus_agenten_sitzung()", "rechte.mensch_im_terminal(_von(a), KANAL.get())")
ers("_von(a) == kern.ENTWICKLER and _aus_agenten_sitzung()", "rechte.mensch_aus_sitzung(_von(a), KANAL.get())")
# Helfer: Rumpf über rechte
ers('''    if rechte.mensch_aus_sitzung(_von(a), KANAL.get()):
        raise kern.AmwFehler(f"{was}: als Entwickler nur im eigenen Terminal des Menschen oder in der Workbench am PC –"
                             " nicht aus einer Agenten-Sitzung")


def _rolle_nur_mensch_oder_lead''', '''    rechte.kein_mensch_aus_sitzung(_von(a), KANAL.get(), was)


def _rolle_nur_mensch_oder_lead''', 1)
ers('''    if rechte.mensch_aus_sitzung(_von(a), KANAL.get()):
        raise kern.AmwFehler(f"{was}: als Entwickler nur im eigenen Terminal des Menschen oder in der Workbench am PC –"
                             " nicht aus einer Agenten-Sitzung")
    if not kern.ist_lead(con, pid, _von(a)):
        raise kern.AmwFehler(f"{was}: nur der Lead oder der Mensch")
''', '''    rechte.nur_mensch_oder_lead(con, pid, _von(a), KANAL.get(), was)
''', 1)
# Aufrufe des Helfers: die Prüfung selbst steht als rechte.… im Befehl (riskant.py merkt das Streichen)
s = re.sub(r"_rolle_nur_mensch_oder_lead\(con, ([^,]+), a, ", r"rechte.nur_mensch_oder_lead(con, \1, _von(a), KANAL.get(), ", s)
s = re.sub(r"_nicht_als_mensch_aus_sitzung\(a, ", r"rechte.kein_mensch_aus_sitzung(_von(a), KANAL.get(), ", s)
# Definitionen der beiden Helfer entfernen
s = re.sub(r"\ndef _nicht_als_mensch_aus_sitzung\(a, was\):\n(    .*\n)+\n\n", "\n", s)
s = re.sub(r"\ndef _rolle_nur_mensch_oder_lead\(con, pid, a, was\):\n(    .*\n)+\n\n", "\n", s)
ers('''def _aus_agenten_sitzung():
    """Läuft dieser Befehl nicht im eigenen Terminal des Menschen? (Dateiaustausch/MCP/Seite, oder aus einer Claude-Sitzung:
    AMW_AGENT, Postfach, CLAUDECODE – jede Sitzung, P256)."""
    return (KANAL.get() != "cli" or bool(os.environ.get("AMW_AGENT") or os.environ.get("CLAUDE_CODE_MESSAGING_SOCKET")
                                          or os.environ.get("CLAUDECODE")))
''', '''def _aus_agenten_sitzung():
    """Läuft dieser Befehl nicht im eigenen Terminal des Menschen? (rechte.aus_agenten_sitzung, A2301)"""
    return rechte.aus_agenten_sitzung(KANAL.get())
''', 1)
s = s.replace("not _aus_agenten_sitzung()", "not rechte.aus_agenten_sitzung(KANAL.get())")
s = s.replace("    if not rechte.aus_agenten_sitzung(KANAL.get()):\n        return\n    von = getattr(a, \"von\", None) or os.environ.get(\"AMW_AGENT\")",
              "    if not rechte.aus_agenten_sitzung(KANAL.get()):\n        return\n    von = getattr(a, \"von\", None) or os.environ.get(\"AMW_AGENT\")")
# Listen nach rechte.py
a_ = s.index("# A1892 (P294): Projekt-Einstellungen, die Rechte vergeben")
b_ = s.index("# eine Stelle für alle Einstellungen mit dieser Sperre")
s = s[:a_] + s[b_:]
ers("GESPERRTE_EINSTELLUNGEN = RECHTE_EINSTELLUNGEN + kern.BUENDEL_EINSTELLUNGEN", "GESPERRTE_EINSTELLUNGEN = rechte.RECHTE_EINSTELLUNGEN + kern.BUENDEL_EINSTELLUNGEN", 1)
ers('''PC_NUR_MENSCH = ("projekt_rang", "limit_projekte")       # A1925 (E1), A2288: nur der Mensch im eigenen Terminal
PC_LEAD_ODER_MENSCH = ("plaetze_pc", "limit_halt")        # A1925 (E2, E4): Lead oder Mensch, gesperrt wie RECHTE_EINSTELLUNGEN
''', "", 1)
ers("if k in PC_NUR_MENSCH:", "if k in rechte.PC_NUR_MENSCH:", 1)
ers("elif k in PC_LEAD_ODER_MENSCH:", "elif k in rechte.PC_LEAD_ODER_MENSCH:", 1)
ers("hier nur {', '.join(PC_NUR_MENSCH + PC_LEAD_ODER_MENSCH)}", "hier nur {', '.join(rechte.PC_NUR_MENSCH + rechte.PC_LEAD_ODER_MENSCH)}", 1)
ers('if k == "limit_halt" and _von(a) != kern.ENTWICKLER:', 'if k == "limit_halt" and not rechte.ist_mensch(_von(a)):', 1)
ers("runde.darf(con, pid, von) and von != kern.ENTWICKLER and", "runde.darf(con, pid, von) and not rechte.ist_mensch(von) and", 1)
ers('''    z = con.execute("SELECT rolle FROM agent WHERE projekt_id = ? AND kennung = ?", (pid, von)).fetchone()
    if von != kern.ENTWICKLER and not (z and z["rolle"] == "lead"):''', '''    if not rechte.mensch_oder_lead(con, pid, von):''', 1)
ers("if not kern.ist_lead(con, pid, _von(a)) and _von(a) != kern.ENTWICKLER:", "if not rechte.mensch_oder_lead(con, pid, _von(a)):", 1)
ers('''    if (KANAL.get() != "cli" or _von(a) != kern.ENTWICKLER or os.environ.get("AMW_AGENT")
            or os.environ.get("CLAUDE_CODE_MESSAGING_SOCKET")):    # nie aus einer Agenten-/Claude-Sitzung''',
    '''    if not rechte.mcp_schluessel_erlaubt(_von(a), KANAL.get()):    # nie aus einer Agenten-/Claude-Sitzung''', 1)
ers('if _von(a) not in (r["pruefer"], kern.ENTWICKLER) and not kern.ist_lead(con, pid, _von(a)):',
    'if _von(a) != r["pruefer"] and not rechte.mensch_oder_lead(con, pid, _von(a)):', 1)
ers("if not (von == kern.ENTWICKLER or kern.ist_lead(con, pid, von) or kern.ist_co(con, pid, von)):",
    "if not (rechte.mensch_oder_lead(con, pid, von) or rechte.ist_co(con, pid, von)):", 1)
ers('if a.aktion == "freigeben" and _von(a) != kern.ENTWICKLER and themen.freigabe_regel', 'if a.aktion == "freigeben" and not rechte.ist_mensch(_von(a)) and themen.freigabe_regel', 1)
ers("    if von and von != kern.ENTWICKLER:\n        con = db.verbinde()", "    if von and not rechte.ist_mensch(von):\n        con = db.verbinde()", 1)
ers("if any(kern.ist_lead(con, pid, von) for (pid,)", "if any(rechte.ist_lead(con, pid, von) for (pid,)", 1)
ers('_von(a) not in (kern.ENTWICKLER, "AMW"):   # A1757', 'not rechte.amw_oder_mensch(_von(a)):   # A1757', 1)
ers('if wer and wer not in (kern.ENTWICKLER, "AMW"):', 'if wer and not rechte.amw_oder_mensch(wer):', 1)
s = s.replace("kern.ist_lead(", "rechte.ist_lead(").replace("kern.ist_co(", "rechte.ist_co(").replace("kern.co_entwickler(", "rechte.co_entwickler(")
open(p, "w", encoding="utf-8", newline="").write(s)
print("ok", n0.count("\n"), s.count("\n"))
