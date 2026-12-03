"""A2386 (Marcel 09:48, TL #39059): Einstellungen › Läufe – Lebenszeichen und Gnadenfrist (Minuten) für alle Läufe dieses PCs,
ein Wort und eine Zahl je Feld; gespeichert als PC-Einstellung (lauf_lebenszeichen_min, lauf_gnadenfrist_min). PC und Handy, hell und
dunkel."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import json
import os
import unittest
from unittest import mock

from amw import einstellungen, laufdienst, testlauf
from tests.rundgang import Rundgang

BEREIT = "document.querySelector('.eg-inhalt[data-g=laeufe] .karte')"
FELD = "[...document.querySelectorAll('.eg-inhalt .feld')].find(f => f.querySelector('label').textContent === t('{k}'))"


class Seite(Rundgang):
    def test_zwei_felder_ein_wort_und_zahl_gespeichert(self):
        self.addCleanup(Wirkung.zurueck, einstellungen._datei_zum_schreiben())   # gespeicherte 7 min nicht an spätere Tests weitergeben (L5317)
        self.oeffnen("einstellungen-laeufe", BEREIT)
        self.assertEqual(self.tab.js("[...document.querySelectorAll('.eg-inhalt .feld label')].map(l => l.textContent)"),
                         [self.tab.js("t('e_lebenszeichen')"), self.tab.js("t('e_gnadenfrist')")])
        for k in ("e_lebenszeichen", "e_gnadenfrist"):
            self.assertEqual(self.tab.js(FELD.replace("{k}", k) + ".querySelector('input').value"), "5", k)   # Vorgabe 5 min
        self.assertIn(self.tab.js("t('eg_laeufe')"), self.tab.js("[...document.querySelectorAll('.eg-zeile')].map(x => x.textContent)"))
        self.tab.js(f"{{ const s = {FELD.replace('{k}', 'e_lebenszeichen')}.querySelector('input'); s.value = '7'; s.dispatchEvent(new Event('change')); }}")
        self.tab.js("[...document.querySelectorAll('.eg-inhalt .karte button')].find(b => b.textContent === t('speichern')).click()")
        self.warten("[...document.querySelectorAll('.toast')].some(t => t.textContent.startsWith('Gespeichert'))")
        self.assertEqual((einstellungen.wert("lauf_lebenszeichen_min"), einstellungen.wert("lauf_gnadenfrist_min")), (7, 5))

    def test_bilder(self):
        self.ueberall("einstellungen-laeufe", "a2386-laeufe", bereit=BEREIT)


class Wirkung(unittest.TestCase):
    """Die Einstellung wirkt auf testlauf (Takt und Gnadenfrist) und auf die Stille-Prüfung des Gesamtlaufs; der Zeitraffer geht vor."""

    def setUp(self):
        alt = {k: os.environ.get(k) for k in ("AMW_LEBENSZEICHEN_S", "AMW_GNADENFRIST_S", "AMW_LAUF_STILLE_S")}
        for k in alt:
            os.environ.pop(k, None)
        self.addCleanup(lambda: [os.environ.__setitem__(k, v) for k, v in alt.items() if v is not None])
        vorher = einstellungen._datei_zum_schreiben()          # der Testordner (tests.abschotten) – danach wie vorher
        self.addCleanup(self.zurueck, vorher)

    @staticmethod
    def zurueck(vorher):
        os.makedirs(os.path.dirname(einstellungen.pfad()), exist_ok=True)
        with open(einstellungen.pfad(), "w", encoding="utf-8") as f:
            json.dump(vorher, f)

    def test_vorgabe_5_und_5(self):
        einstellungen.speichern({"lauf_lebenszeichen_min": 5, "lauf_gnadenfrist_min": 5})
        self.assertEqual((testlauf.lebenszeichen_s(), testlauf.gnadenfrist_s(), testlauf.stille_grenze()), (300, 300, 600))
        self.assertEqual(laufdienst.stille_s(), 15 * 60)

    def test_eingestellt_wirkt(self):
        einstellungen.speichern({"lauf_lebenszeichen_min": 2, "lauf_gnadenfrist_min": 8})
        self.assertEqual((testlauf.lebenszeichen_s(), testlauf.gnadenfrist_s(), testlauf.stille_grenze()), (120, 480, 600))
        self.assertEqual(laufdienst.stille_s(), (2 + 8 + 2) * 60)
        with mock.patch.dict(os.environ, {"AMW_LEBENSZEICHEN_S": "1.5", "AMW_GNADENFRIST_S": "2"}):
            self.assertEqual(testlauf.stille_grenze(), 3.5)                              # Zeitraffer geht vor

    def test_grenzen(self):
        for k in ("lauf_lebenszeichen_min", "lauf_gnadenfrist_min"):
            with self.assertRaises(ValueError):
                einstellungen.speichern({k: 0})
        self.assertEqual(json.loads(json.dumps({k: einstellungen.FELDER[k][0] for k in ("lauf_lebenszeichen_min", "lauf_gnadenfrist_min")})),
                         {"lauf_lebenszeichen_min": 5, "lauf_gnadenfrist_min": 5})


if __name__ == "__main__":
    unittest.main()
