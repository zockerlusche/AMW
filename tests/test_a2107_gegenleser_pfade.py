"""A2107 (D1856 Befund 2; Marcel 09.12. 17:02 über TL #44149): der Gegenleser sieht das Repo nicht und bemängelte deshalb, eine im
Thema genannte Datei fehle. Jetzt sucht die AMW vor dem Gegenlesen alle Dateipfade im Thementext heraus, gleicht sie mit `git ls-files`
des Projektordners ab (nur lesend) und gibt dem Gegenleser je Pfad „existiert“ oder „fehlt“ mit (dateien.md) – keine ganze Dateiliste
(Tokens). Im Auftrag: „Du siehst keine Dateien. Fehlen zählt nur, wenn es in dieser Liste als ‚fehlt‘ steht.“ Seine Antwort geht
unverändert weiter – die AMW streicht keine Einwände (P1741: „In X fehlt der Abschnitt Y“ ist ein echter Befund). Global für alle
Projekte."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import json
import os
import shutil
import subprocess
import unittest

from amw import gegenlesen, kern, themen
from tests.test_gegenlesen import ATTRAPPE, Basis

TEXT = ("Die Anmeldung baut auf `app/vorhanden.py` auf und legt `app/neu_fehlt.py` an; die Hilfe steht in doc/hilfe/. "
        "Version 1.243.0, z. B. mit Firmen-Konto (siehe auch seite.html).")
INHALT = "- In app/vorhanden.py fehlt der Abschnitt zur Abmeldung (Abschnitt 3)."          # echter Befund, kein „Datei fehlt“
RICHTIG = "- app/neu_fehlt.py fehlt, Abschnitt 2 setzt sie aber als gebaut voraus (Widerspruch)."


class Pfade(unittest.TestCase):
    def test_pfade_aus_dem_text(self):
        self.assertEqual(gegenlesen.pfade(TEXT), ["app/vorhanden.py", "app/neu_fehlt.py", "doc/hilfe/", "seite.html"])

    def test_keine_pfade(self):
        self.assertEqual(gegenlesen.pfade("Anmeldung mit Firmen-Konto, z. B. ab Version 1.2.3 – siehe https://example.org/x."), [])


@unittest.skipUnless(os.name == "nt" and shutil.which("git"), "Arbeiter nur unter Windows (Job-Objekt)")
class EchterWeg(Basis):
    """Über den echten Weg (gegenlesen.lesen mit der Attrappe als claude -p): dateien.md im Ordner des Gegenlesers und der Satz im
    Auftrag; die Antwort des Gegenlesers kommt unverändert an."""

    def repo(self):
        r = os.path.join(self.ordner.name, "projekt")
        os.makedirs(os.path.join(r, "app"))
        with open(os.path.join(r, "app", "vorhanden.py"), "w", encoding="utf-8", newline="\n") as f:
            f.write("x = 1\n")
        for befehl in (["init", "-q"], ["add", "app/vorhanden.py"]):
            subprocess.run(["git", "-C", r, *befehl], check=True, capture_output=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        kern.projekt_ordner_setzen(self.con, self.pid, r)

    def lesen(self, ergebnis, text=TEXT, name="aufruf.json"):
        nr = themen.pflegen(self.con, self.pid, "CC1", self.tid, text)
        datei = os.path.join(self.ordner.name, name)
        aus = gegenlesen.lesen(self.con, self.pid, themen.finden(self.con, self.pid, self.tid), nr, "haiku", prog=ATTRAPPE,
                               zusatz={"ATTRAPPE_ART": "gegenlesen", "ATTRAPPE_UMGEBUNG": datei, "ATTRAPPE_ERGEBNIS": ergebnis})
        with open(datei, encoding="utf-8") as f:
            return aus, json.load(f)

    def test_liste_und_satz_die_antwort_bleibt_unveraendert(self):
        self.repo()
        aus, aufruf = self.lesen(INHALT + "\n" + RICHTIG)
        self.assertEqual(aus["einwaende"], INHALT + "\n" + RICHTIG)                       # die AMW streicht nichts
        self.assertIn("dateien.md", aufruf["dateien"])
        self.assertIn("`app/vorhanden.py`: existiert", aufruf["dateien_md"])
        self.assertIn("`app/neu_fehlt.py`: fehlt", aufruf["dateien_md"])
        self.assertIn("`doc/hilfe/`: fehlt", aufruf["dateien_md"])
        self.assertNotIn("x = 1", aufruf["dateien_md"])                                    # nur die Lage, kein Inhalt
        self.assertIn("Du siehst keine Dateien. Fehlen zählt nur, wenn es in dieser Liste als ‚fehlt‘ steht", aufruf["auftrag"])

    def test_ohne_projektordner_unbekannt(self):
        _, aufruf = self.lesen(RICHTIG)
        self.assertIn("`app/neu_fehlt.py`: unbekannt", aufruf["dateien_md"])                # nicht „fehlt“ – Fehlen zählt dann nie
        self.assertNotIn(": fehlt", aufruf["dateien_md"])

    def test_ohne_pfade_keine_liste_aber_der_satz(self):
        _, aufruf = self.lesen("Keine Einwände.", text="Anmeldung mit Firmen-Konto.", name="aufruf2.json")
        self.assertNotIn("dateien.md", aufruf["dateien"])
        self.assertIn("Du siehst keine Dateien.", aufruf["auftrag"])


if __name__ == "__main__":
    unittest.main()
