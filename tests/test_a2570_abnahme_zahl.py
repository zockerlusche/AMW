"""A2570 (Befund CCamw3 in P1441, Bild D3261): Schritt 5 Abschluss stand auf „wartet auf dich“ (Meilensteine bereit zur Abnahme, Prüfung
fehlt oder ging nicht – ohne Lead oder mit ausgeschaltetem Planer ist dann der Mensch dran, abschlusslage.bei_mensch), die Menüzahl
Projektweg zählte diese Abnahmen aber nicht: „Für dich“ nimmt nur abnehmbare Meilensteine als Abnahme-Eintrag. A2513 Punkt 3 verlangt:
Summe der „wartet auf dich (n)“ an den Schrittzeilen = Zahl am Menü. Jetzt zählt jede Abnahme, bei der die Abschluss-Zeile „bei dir“ sagt,
einmal im Schritt Abschluss. Ist der Lead dran (Planer an), zählt sie nicht – Zeile und Zahl stimmen weiter überein."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import os
from unittest import mock

from amw import workbench
from tests.test_projektweg_seite import Grund, demo


class Zahl(Grund):
    def lage(self):
        d = self.daten()
        schritt = next(s for s in d["schritte"] if s["schritt"] == "abschluss")
        s = workbench.daten_start(self.con, self.pid)
        return d["abschluss"][0], schritt, s["pw_dich"], s["zaehler"]["projektweg"]

    def test_pruefung_fehlt_planer_aus_zaehlt_im_abschluss(self):
        demo(self.con, self.pid, "abschluss-ohne")
        x, schritt, je, menue = self.lage()
        self.assertEqual((x["lage"], x["bei_dir"], schritt["bei_dir"]), ("fehlt", True, True))     # Zeile: wartet auf dich
        self.assertEqual(je.get("abschluss"), 1, je)                                               # … und die Zahl zählt sie
        self.assertEqual(sum(je.values()), menue)                                                  # Summe = Zahl am Menü

    def test_lead_ist_dran_zaehlt_nicht(self):
        demo(self.con, self.pid, "abschluss-ohne")
        with mock.patch.dict(os.environ, {"AMW_PLANER_AUS": ""}):
            x, schritt, je, menue = self.lage()
        self.assertEqual((x["lage"], x["bei_dir"], schritt["bei_dir"]), ("fehlt", False, False))   # der Lead holt die Prüfung nach
        self.assertNotIn("abschluss", je)
        self.assertEqual(sum(je.values()), menue)

    def test_abnehmbar_zaehlt_einmal(self):
        demo(self.con, self.pid, "abschluss")
        x, schritt, je, menue = self.lage()
        self.assertEqual((x["lage"], x["bei_dir"]), ("abnehmbar", True))
        self.assertEqual(je.get("abschluss"), 1, je)                                               # nicht doppelt (Für dich + Abschluss)
        self.assertEqual(sum(je.values()), menue)


if __name__ == "__main__":
    import unittest
    unittest.main()
