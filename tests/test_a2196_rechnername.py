"""A2196 (TH156): Im Kasten „Was der Rechner heute gemacht hat“ steht der Rechnername nur, wenn es mehrere Rechner gibt – und dann
mit Beschriftung („Rechner: dad“). Mehrere = ein Lauf wurde auf einem anderen PC angemeldet (lauf.rechner). Bilder PC/Handy über
AMW_RUNDGANG_BILDER."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import unittest

from amw import betrieb, db
from tests.rundgang import Rundgang
from tests.test_aktualisieren import Grund

NAME = "document.querySelector('#rechner-heute .rh-rechner')?.textContent"


def lauf(test, rechner):
    with db.schreiben(test.con):
        db.einfuegen(test.con, "lauf", projekt_id=test.pid, agent="CC1", beschreibung="Build", status="fertig", angemeldet_utc=db.jetzt(),
                     start_utc=db.jetzt(), ende_utc=db.jetzt(), rechner=rechner)


class Daten(Grund):
    def test_ein_rechner(self):
        lauf(self, None)
        lauf(self, betrieb.rechner())
        self.assertFalse(betrieb.tagesverlauf(self.con, self.pid)["mehrere_rechner"])

    def test_ein_lauf_von_einem_anderen_pc(self):
        lauf(self, "Laptop")
        self.assertTrue(betrieb.tagesverlauf(self.con, self.pid)["mehrere_rechner"])


class Seite(Rundgang):
    def test_ein_rechner_ohne_namen(self):
        lauf(self, None)
        for g in ("pc", "handy"):
            for t in ("hell", "dunkel"):
                self.assertEqual(self.besuchen("planung", "a2196-ein-rechner", bereit="document.querySelector('#rechner-heute summary')", g=g, t=t), [])
                self.assertEqual(self.tab.js(NAME), "")
                self.assertNotIn(betrieb.rechner(), self.tab.js("document.querySelector('#rechner-heute summary').textContent"))

    def test_mehrere_rechner_mit_beschriftung(self):
        lauf(self, "Laptop")
        for g in ("pc", "handy"):
            for t in ("hell", "dunkel"):
                self.assertEqual(self.besuchen("planung", "a2196-mehrere", bereit="document.querySelector('#rechner-heute summary')", g=g, t=t), [])
                self.assertEqual(self.tab.js(NAME), f"Rechner: {betrieb.rechner()}")
        self.tab.js("sprache_setzen('en')")
        self.warten(NAME + f" === 'Computer: {betrieb.rechner()}'")
        self.tab.js("sprache_setzen('de')")


if __name__ == "__main__":
    unittest.main()
