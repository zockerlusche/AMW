"""A2699 (TH156 Regel 4 und 7; Marcel 08.12. 17:04 über TL, F5542 C): „Ich möchte da einfach nur eine kurze faktische Erklärung
haben.“ Jeder Hilfesatz *_h ist EIN kurzer Satz – was das Feld bewirkt oder wofür es da ist. Weg sind Prosa, Beispiele und Befehle
zum Abtippen; das gilt auch für Sätze, die der PC selbst baut (Abdeckung im Grobplan, Sperre „Konzept abschließen“)."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import inspect
import json
import os
import re
import unittest

from amw import grobplan

TEXTE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "amw", "workbench", "texte")
BEFEHL = re.compile(r"\bamw [a-z]+ [a-z]")                             # „amw aufgabe aendern …“, „amw thema planen …“
BEISPIEL = re.compile(r"\bz\. ?B\.|zum Beispiel|\be\.g\.|for example", re.I)
SATZENDE = re.compile(r"[.!?] +(?=[A-ZÄÖÜ„“])")                         # ein zweiter Satz beginnt
LAENGE = 130


def hilfesaetze(sprache):
    with open(os.path.join(TEXTE, sprache + ".json"), encoding="utf-8") as f:
        return {k: v for k, v in json.load(f).items() if k.endswith("_h")}


class Hilfesaetze(unittest.TestCase):
    def test_ein_kurzer_satz_ohne_beispiel_und_befehl(self):
        fehler = []
        for sprache in ("de", "en"):
            for k, v in hilfesaetze(sprache).items():
                if BEFEHL.search(v):
                    fehler.append(f"{sprache}:{k} Befehl")
                if BEISPIEL.search(v):
                    fehler.append(f"{sprache}:{k} Beispiel")
                if SATZENDE.search(v.replace("…", "")):
                    fehler.append(f"{sprache}:{k} mehr als ein Satz")
                if len(v) > LAENGE:
                    fehler.append(f"{sprache}:{k} {len(v)} Zeichen")
        self.assertEqual(fehler, [])

    def test_beide_sprachen_gleich(self):
        self.assertEqual(sorted(hilfesaetze("de")), sorted(hilfesaetze("en")))

    def test_einrichten_ohne_satz_zum_knopf(self):
        """P1678: „Ist alles eingestellt: oben „Konzept abschließen …““ wiederholt nur den Knopf oben – Schlüssel und Ausgabe weg."""
        for sprache in ("de", "en"):
            with open(os.path.join(TEXTE, sprache + ".json"), encoding="utf-8") as f:
                self.assertNotIn("pjw_e_danach", json.load(f))
        with open(os.path.join(TEXTE, "..", "skript", "08-wissen.js"), encoding="utf-8") as f:
            self.assertNotIn("pjw_e_danach", f.read())

    def test_pc_saetze_ohne_befehl(self):
        """Abdeckung des Grobplans (Fassung 0) und die Sperre „Konzept abschließen“ stehen auf der Seite."""
        self.assertNotRegex(grobplan.BESTAND, BEFEHL)
        self.assertNotIn("amw thema planen", inspect.getsource(grobplan.abschliessen))
        self.assertNotIn("(amw thema planen", inspect.getsource(grobplan))


if __name__ == "__main__":
    unittest.main()
