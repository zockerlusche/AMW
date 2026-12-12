"""Menü nach TH156 (A2018): Leitstand · Projektweg · Wissen · Betrieb · Einstellungen (A2113: Fragen in „Für dich“ im Leitstand). Was früher ein eigener Menüpunkt war, gehört zu einem dieser Bereiche; die alten Adressen bleiben gültig."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import io
import os
import re
import unittest

from amw import workbench


class Menue(unittest.TestCase):
    def setUp(self):
        with io.StringIO(workbench.seite()) as f:
            self.html = f.read()

    def test_punkte_und_namen(self):
        nav = self.html.split('<nav id="nav">')[1].split("</nav>")[0]
        self.assertEqual(re.findall(r'<a data-sicht="(\w+)"', nav),
                         ["start", "fuerdich", "projektweg", "ablauf", "wissen", "betrieb", "einstellungen"])   # A2564: + Ablauf (TH156 F12, TH180); A2113: − Fragen; A1896: + Themen (W2429/W2431); A2033: + Projektweg (TL #31935, bis A2018)
        self.assertEqual(re.findall(r'<a data-sicht="(\w+)" class="im-mehr"', nav), ["ablauf", "betrieb", "einstellungen"])   # am Handy unter „Mehr“
        for x in ('n_start: "Leitstand"', 'n_start: "Control room"', 'n_projektweg: "Project path"', 'n_fragen: "Fragen"', 'n_planung: "Planung"', 'n_nachrichten: "Nachrichten"'):
            self.assertIn(x, self.html)
        self.assertIn('<span data-t="uk_fuer_dich"></span>', nav)                              # A2389: der Menüpunkt „fuerdich“ heißt „Fragen“
        for x in ('uk_fuer_dich: "Fragen"', 'uk_fuer_dich: "Questions"'):
            self.assertIn(x, self.html)

    def test_alte_seiten_sind_reiter_ihres_bereichs(self):
        bereich = dict(re.findall(r'(\w+): "(\w+)"', self.html.split("const BEREICH = {")[1].split("};")[0]))
        self.assertEqual(bereich, {"planung": "projektweg", "themen": "projektweg", "arbeit": "projektweg", "verlauf": "projektweg", "nachrichten": "wissen",
                                   "teamchat": "wissen", "runde": "wissen", "dokumente": "wissen", "ergebnisse": "wissen", "releases": "projektweg",
                                   "termine": "betrieb", "fragen": "start"})   # A2012: Versionshinweise beim Projektweg, #ergebnisse alte Adresse · A2113: Fragen in „Für dich“
        sichten = self.html.split("const sichten = ({")[1].split("});")[0]
        for s in ("planung", "themen", "nachrichten", "verlauf", "teamchat", "runde", "dokumente", "releases", "termine"):   # alte Adressen gehen weiter
            self.assertIn(f"{s}: sicht", sichten)
        self.assertIn('if (sicht === "arbeit") return zeige("projektweg", still);', self.html)   # A2862: #arbeit aufgelöst – Weg zum Projektweg
        self.assertNotIn("planReiter(", self.html)                                             # A2862 (F5610=A): keine Reiterleiste der Planung
        self.assertIn('m.append(wissenReiter("dokumente"))', self.html)                       # A2012: Mitlesen und Beschlüsse sind Reiter des Wissens
        self.assertIn('m.append(wissenReiter("beschluesse"))', self.html)
        self.assertNotIn('["releases", "n_releases"]', self.html)                              # A2408: keine Reihe mehr über dem Projektweg –
        self.assertIn('"releases"', self.html.split("const PW_HINTEN = [")[1].split("]")[0])      # Versionshinweise stehen hinten im Baum


if __name__ == "__main__":
    unittest.main()
