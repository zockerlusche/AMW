"""A2446 (Fix-Fenster B2994, Marcel „keine halben Sachen“): die Hilfe erklärt die Teststufen – Sammelstand und Volltest nachts
(buendel_nacht), Fix mit OK des Menschen (amw freigabe fix), Teilen nur mit roten Tests. Den Kurztest mit Zeitbudget erklärt A2443.
In der bestehenden Seite „schwere Läufe“, Deutsch und Englisch, und online gebaut (web/hilfe/*.json)."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import json
import os
import unittest

WURZEL = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FRAGEN = {"de": ("### Wann wird ausgeliefert?", "### Wie geht ein dringender Fix live?", "### Was passiert, wenn der Volltest rot ist?"),
          "en": ("### When does a release go live?", "### How does an urgent fix go live?", "### What happens if the full test fails?")}
WOERTER = ("klick_nacht", "02:00", "amw freigabe fix", "ausliefern-buendel")   # A2467: der Nacht-Volltest auf main statt Nacht-Bündel


def lesen(*teile):
    with open(os.path.join(WURZEL, *teile), encoding="utf-8") as f:
        return f.read()


class HilfeTeststufen(unittest.TestCase):
    def test_fragen_und_begriffe_in_beiden_sprachen(self):
        for spr, pfad in (("de", ("doc", "hilfe", "schwere-laeufe.md")), ("en", ("doc", "hilfe", "en", "schwere-laeufe.md"))):
            t = lesen(*pfad)
            for frage in FRAGEN[spr]:
                self.assertIn(frage, t, spr)
            for wort in WOERTER:
                self.assertIn(wort, t, (spr, wort))

    def test_online_gebaut(self):
        for spr in ("de", "en"):
            t = json.dumps(json.loads(lesen("web", "hilfe", f"schwere-laeufe.{spr}.json")), ensure_ascii=False)
            for frage in FRAGEN[spr]:
                self.assertIn(frage[4:], t, spr)
            self.assertIn("klick_nacht", t, spr)


if __name__ == "__main__":
    unittest.main()
