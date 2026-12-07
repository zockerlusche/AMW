"""A2358 (TH156 Regel 1, W2514): keine internen Begriffe auf der Oberfläche. Geprüft werden die sichtbaren Texte der Workbench –
amw/workbench/texte/de.json und en.json, aus denen PC und Online-Seite ihre Texte nehmen – als ganze Wörter. Bezeichner im Code und
Inhalte von Menschen oder Agenten zählen nicht.

Wörterbuch (Regel 1): Schritt statt „Tor“ und „Phase“; Fenster statt „interaktiv“; Headless statt „Platz“, „-p“, „Einmal-Agent“;
kein „Rhythmus“. „Platz“ im gewöhnlichen Sinn (Stelle in einer Schlange, Platz auf der Platte, Arbeitsspeicher) ist kein interner
Begriff – diese Texte stehen unten mit Grund einzeln erlaubt."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import json
import os
import re
import unittest

TEXTE = os.path.join(os.path.dirname(__file__), "..", "amw", "workbench", "texte")

VERBOTEN = {
    "de": [r"Rhythmus\w*", r"Tore?", r"Phasen?", r"interaktiv\w*", r"Platz", r"Plätzen?", r"Einmal-Agent\w*"],
    "en": [r"rhythms?", r"gates?", r"phases?", r"interactive\w*", r"slots?", r"one-shot agents?", r"single-use agents?"],
}
MINUS_P = re.compile(r"(?<![\w-])-p\b")                 # „-p“ als eigenes Wort, nicht in „Headless-Paket“
PLATZHALTER = re.compile(r"\{\w+\}")

ERLAUBT = {                                             # Schlüssel → warum das Wort hier gewöhnlich gemeint ist
    "lst_kz_platte_ok": "Platz auf der Platte",
    "e_vr_platz": "Arbeitsspeicher für einen Lauf mit Vorrang freihalten",
    "re_platz": "Stelle in der Schlange der Läufe",
    "tm_platz": "Stelle in der Schlange der Läufe",
    "tm_platz_hinter": "Stelle in der Schlange der Läufe",
    "mk_lauf_platz": "Stelle in der Schlange der Läufe",
}


def texte(sprache):
    with open(os.path.join(TEXTE, f"{sprache}.json"), encoding="utf-8") as f:
        return json.load(f)


def muster(sprache):                                    # ganze Wörter, auch als Teil eines Bindestrich-Worts („Headless-Plätze“)
    return re.compile(r"(?i)(?<!\w)(" + "|".join(VERBOTEN[sprache]) + r")(?!\w)")


def funde(sprache):
    m_ = muster(sprache)
    aus = []
    for k, v in texte(sprache).items():
        if not isinstance(v, str) or k in ERLAUBT:
            continue
        v = PLATZHALTER.sub("", v)                      # „{platz}“ ist ein Name im Code, kein sichtbares Wort
        for m in [*m_.finditer(v), *MINUS_P.finditer(v)]:
            aus.append(f"{sprache} {k}: „{m.group(0)}“ in „{v}“")
    return aus


class Begriffe(unittest.TestCase):
    def test_keine_internen_begriffe(self):
        for sprache in ("de", "en"):
            with self.subTest(sprache=sprache):
                self.assertEqual(funde(sprache), [])

    def test_erlaubte_gibt_es_noch(self):
        """Die Ausnahmen bleiben ehrlich: jeder erlaubte Schlüssel steht noch in beiden Sprachen."""
        for sprache in ("de", "en"):
            fehlt = sorted(set(ERLAUBT) - set(texte(sprache)))
            self.assertEqual(fehlt, [], sprache)

    def test_muster_greift(self):
        """Der Wächter selbst: ganze Wörter, Groß/klein egal, Teilwörter nicht."""
        de, en = muster("de"), muster("en")
        for satz in ("Rhythmus für den Lead", "Alle Headless-Plätze", "Platz 2", "Diff-Tor", "interaktive Pakete", "ein Einmal-Agent", "Phase 3"):
            self.assertTrue(de.search(satz), satz)
        for satz in ("Release rhythm", "headless slots", "Gate", "interactive", "a one-shot agent"):
            self.assertTrue(en.search(satz), satz)
        self.assertFalse(de.search("Torte, Phasenwechsel, Platzhalter, Tortendiagramm"))
        self.assertFalse(en.search("gateway, slotted"))
        self.assertTrue(MINUS_P.search("startet mit -p"))
        self.assertFalse(MINUS_P.search("Headless-Pakete"))
        self.assertFalse(de.search(PLATZHALTER.sub("", "{a} gestartet · Headless {platz}")))   # Platzhalter zählen nicht


if __name__ == "__main__":
    unittest.main()
