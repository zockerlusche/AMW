"""A2134: Das Urteil zeigt beim Prüfpunkt (A2389: im Paket-Fenster, vorher „Für dich“) den Titel des Pakets davor (PC/Handy, hell/dunkel; Bilder über AMW_RUNDGANG_BILDER)."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import unittest

from amw import db, dokumente, kern, planung, zwischenpruefung
from tests.rundgang import Rundgang


class Zeile(Rundgang):
    def daten(self):
        kern.agent_neu(self.con, self.pid, "CC1")
        kern.projekt_einstellen(self.con, self.pid, kern.ENTWICKLER, entwickler_name="Alex")
        self.b = planung.bogen_neu(self.con, self.pid, "TL", "Spielstände", ziel="Z", abnahme="V")
        planung.bogen_status(self.con, self.pid, "TL", self.b, "aktiv")
        eins = planung.schritt_setzen(self.con, self.pid, "TL", titel="Speichern und Laden mit drei Speicherplätzen", bogen_id=self.b, agent="CC1")
        zwei = planung.schritt_setzen(self.con, self.pid, "TL", titel="Anzeige der Spielstände", bogen_id=self.b, agent="CC1")
        planung.abhaengigkeit_setzen(self.con, self.pid, "TL", zwei, [eins])
        self.p = zwischenpruefung.einfuegen(self.con, self.pid, kern.ENTWICKLER, eins)["paket"]
        with db.schreiben(self.con):
            self.con.execute("UPDATE aufgabe SET status = 'fertig', beleg = 'abc1234', fertig_utc = ? WHERE id = ?", (db.jetzt(), eins))
            self.con.execute("UPDATE aufgabe SET agent = 'CC1', status = 'laeuft', begonnen_utc = ? WHERE id = ?", (db.jetzt(), self.p))
        dokumente.ablegen_inhalt(self.con, self.pid, "CC1", b"Stand liegt in dist/", "stand.md", titel="Stand", art="ergebnis", aufgabe=self.p)

    def zeile(self):
        return f"document.querySelector('.au-urteil .ua-zeile[data-aufgabe=\"{self.p}\"]')"   # A2389: das Urteil steht im Paket-Fenster

    BEREIT = "zustand.start && document.querySelector('#fuer-dich')"

    def fenster(self):
        """A2389: nicht mehr in „Fragen“ – das Paket-Fenster des Prüfpunkts zeigt die Zeile mit Ja/Zurück."""
        self.oeffnen("fuerdich", self.BEREIT)
        self.assertFalse(self.tab.js("!!document.querySelector('#fuer-dich .ua-zeile')"))
        self.tab.js(f"void aufgabeDialog({self.p})")
        self.warten(self.zeile())

    def test_titel_davor(self):
        self.fenster()
        self.assertIn("Stand ist gepackt – testen: „Speichern und Laden mit drei Speicherplätzen“", self.tab.js(self.zeile() + ".innerText"))
        self.tab.js("localStorage.setItem('amw-sprache', 'en')")
        self.fenster()
        self.assertIn("Build is packed – please test: “Speichern und Laden", self.tab.js(self.zeile() + ".innerText"))

    def test_rundgang(self):
        for g in ("pc", "handy"):
            for th in ("hell", "dunkel"):
                self.assertEqual(self.besuchen("fuerdich", "a2134-zeile", bereit=self.BEREIT,                      # A2389: im Paket-Fenster
                                               tun=f"void aufgabeDialog({self.p}).then(() => {self.zeile()}?.scrollIntoView({{block: 'center'}}))",
                                               danach=self.zeile(), g=g, t=th), [], f"{g} {th}")


if __name__ == "__main__":
    unittest.main()
