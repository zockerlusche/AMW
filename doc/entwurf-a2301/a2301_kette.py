"""A2301 Teil 3 (A2302): Prüfungen, Merge-OK und Release-Kette aus amw/betrieb.py nach amw/betrieb_kette.py."""
import ast
import re
import sys

p = "amw/betrieb.py"
s = open(p, encoding="utf-8").read()
a = s.index("# --- Prüfungen ---")
b = s.index("# --- Hinweis-Sperren ---")
block = s[a:b]
rest = s[:a] + s[b:]

namen = []
for n in ast.parse(block).body:
    if isinstance(n, ast.FunctionDef):
        namen.append(n.name)
    elif isinstance(n, ast.Assign):
        namen += [t.id for t in n.targets if isinstance(t, ast.Name)]

# Rechte im Kern der Kette über rechte.py (riskant.py merkt das Streichen einer Zeile mit „rechte.“)
block = block.replace("kern.ist_lead(", "rechte.ist_lead(")
block, n1 = re.subn(r'von not in \("AMW", kern\.ENTWICKLER\)', "not rechte.amw_oder_mensch(von)", block)

kopf = '''"""Prüfungen, Merge-OK und Release-Kette (A2301, D2290 Gruppe 3; vorher in betrieb.py): Prüfbitte und ihre Regeln (fremde
A-Nummern, Versions-Fehler), Ergebnis und Rücknahme einer Prüfung, das Merge-OK (freigabe_merge, wer es geben darf) und die
Merge-Bitte an den Merge-Dienst. Gesperrt (abnahme.GESPERRT, Grund „Merge-Reihe, Auslieferung“) – betrieb.py mit Lauf-Anzeige und
Meldungen ist frei und reicht diese Namen weiter (betrieb.pruefbitte … bleiben gültig)."""
import json
import re

from . import db, kern, rechte


'''
block = block.replace("# --- Prüfungen ---------------------------------------------------------------------------------------\n\n", "")
open("amw/betrieb_kette.py", "w", encoding="utf-8", newline="").write(kopf + block.rstrip("\n") + "\n")

import textwrap
weiter = ("from .betrieb_kette import (  # noqa: F401 – A2301: Prüfungen und Merge-OK liegen gesperrt in betrieb_kette.py\n"
          + textwrap.fill(", ".join(namen), 130, initial_indent="    ", subsequent_indent="    ") + ")\n")
zeile = "from . import schirm as schirm_mod     # „schirm“ ist hier schon der Name der Spalte/des Parameters\n"
assert zeile in rest
rest = rest.replace(zeile, zeile + weiter, 1)
rest = rest.replace("from . import db, kern\n", "from . import db, kern, rechte\n", 1)
rest = rest.replace("kern.ist_lead(", "rechte.ist_lead(")
alt = "    mensch = von == kern.ENTWICKLER\n"
assert alt in rest
rest = rest.replace(alt, "    mensch = rechte.ist_mensch(von)\n")
open(p, "w", encoding="utf-8", newline="").write(rest)
print(len(namen), "Namen,", n1, "amw_oder_mensch,", block.count("\n"), "Zeilen verschoben")
