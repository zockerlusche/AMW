"""Ordnerregeln (Paket 2782, TH169, B2892): eine Prüffunktion für Pfade – erlaubt oder abgelehnt mit Grund.
- Nichts Neues direkt in F:\\ (kein Ordner und keine Datei unmittelbar unter der Laufwerkswurzel).
- Interaktive Agenten arbeiten unter dem Projektordner oder unter dem Work-Verzeichnis (F:\\amw-work).
- -p-Plätze liegen unter der Platz-Wurzel des Projekts (AMW: F:\\amw\\arbeitsplaetze\\platz<n>) und nur auf F:."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import unittest

from amw import ordnerregeln as o

PROJEKT, WORK, PLAETZE = "F:\\amw", "F:\\amw-work", "F:\\amw\\arbeitsplaetze"


class Laufwerkswurzel(unittest.TestCase):
    def test_nichts_neues_direkt_in_f(self):
        for pfad in ("F:\\neu", "F:\\neu\\", "f:/neu", "F:\\datei.txt"):
            with self.subTest(pfad=pfad):
                r = o.neu_anlegen(pfad)
                self.assertFalse(r["erlaubt"])
                self.assertIn("Laufwerkswurzel", r["grund"])

    def test_darunter_erlaubt(self):
        self.assertTrue(o.neu_anlegen("F:\\amw-work\\amw\\temp\\x")["erlaubt"])

    def test_die_wurzel_selbst_ist_kein_neuer_ordner(self):
        self.assertFalse(o.neu_anlegen("F:\\")["erlaubt"])


class Agent(unittest.TestCase):
    def pruefen(self, pfad):
        return o.agent_ordner(pfad, projektordner=PROJEKT, work=WORK)

    def test_unter_projekt_oder_work(self):
        for pfad in ("F:\\amw\\tests", "F:\\amw-work\\sdk\\a2782", "f:/amw-work/sdk/a2782"):
            with self.subTest(pfad=pfad):
                self.assertTrue(self.pruefen(pfad)["erlaubt"], pfad)

    def test_ausserhalb_abgelehnt_mit_grund(self):
        for pfad in ("F:\\anderes\\x", "C:\\Users\\x\\amw", "F:\\amw-workx\\a", "F:\\amwx\\y"):   # kein Präfix-Trick
            with self.subTest(pfad=pfad):
                r = self.pruefen(pfad)
                self.assertFalse(r["erlaubt"])
                self.assertIn("Projektordner", r["grund"])

    def test_auch_der_agent_nie_direkt_in_f(self):
        r = o.agent_ordner("F:\\neu", projektordner="F:\\", work=WORK)
        self.assertFalse(r["erlaubt"])
        self.assertIn("Laufwerkswurzel", r["grund"])

    def test_aufwaerts_zaehlt_nicht(self):
        self.assertFalse(self.pruefen("F:\\amw-work\\..\\anderes")["erlaubt"])


class Platz(unittest.TestCase):
    def pruefen(self, pfad, wurzel=PLAETZE):
        return o.platz_ordner(pfad, platz_wurzel=wurzel)

    def test_unter_der_platz_wurzel(self):
        self.assertTrue(self.pruefen("F:\\amw\\arbeitsplaetze\\platz1")["erlaubt"])

    def test_ausserhalb_der_platz_wurzel(self):
        r = self.pruefen("F:\\amw-work\\platz1")
        self.assertFalse(r["erlaubt"])
        self.assertIn("Platz-Wurzel", r["grund"])

    def test_nur_auf_f(self):
        r = self.pruefen("D:\\plaetze\\platz1", wurzel="D:\\plaetze")
        self.assertFalse(r["erlaubt"])
        self.assertIn("F:", r["grund"])

    def test_ohne_platz_wurzel_abgelehnt(self):
        r = self.pruefen("F:\\amw\\arbeitsplaetze\\platz1", wurzel="")
        self.assertFalse(r["erlaubt"])
        self.assertIn("Platz-Wurzel", r["grund"])


if __name__ == "__main__":
    unittest.main()
