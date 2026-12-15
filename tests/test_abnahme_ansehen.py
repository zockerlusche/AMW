"""A3012 (TH200 H6): in Schritt 5 Abnahme startet „Ansehen“ den aktuellen Live-Stand. Einstellung je Projekt „ansehen“ (Lead oder
Mensch): eine Adresse (http/https) öffnet der Knopf, sonst ist es ein Befehl, den die AMW im Projektordner losgelöst startet – nur
der Mensch, nur am PC. Leer: kein Knopf – auch beim Projekt AMW (keine Sonderregel, B3091)."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import os
from unittest import mock

from amw import aktionen, einrichtung, kern, schritt_abnahme
from tests.test_schritt_abnahme import Grund


class Einstellung(Grund):
    def test_leer_kein_knopf(self):
        self.assertIsNone(schritt_abnahme.ansehen(self.con, self.pid))
        self.assertIsNone(schritt_abnahme.daten(self.con, self.pid)["ansehen"])

    def test_adresse(self):
        kern.projekt_einstellen(self.con, self.pid, "TL", ansehen="  https://example.test/spiel ")
        self.assertEqual(schritt_abnahme.ansehen(self.con, self.pid), {"art": "adresse", "wert": "https://example.test/spiel"})
        self.assertEqual(schritt_abnahme.daten(self.con, self.pid)["ansehen"]["art"], "adresse")

    def test_befehl_ohne_wert_an_die_seite(self):
        kern.projekt_einstellen(self.con, self.pid, kern.ENTWICKLER, ansehen="godot --path . ")
        self.assertEqual(schritt_abnahme.ansehen(self.con, self.pid), {"art": "befehl"})    # der Befehl selbst bleibt am PC

    def test_nur_lead_oder_mensch(self):
        with self.assertRaises(kern.AmwFehler):
            kern.projekt_einstellen(self.con, self.pid, "CC1", ansehen="https://example.test")
        with self.assertRaises(kern.AmwFehler):
            kern.projekt_einstellen(self.con, self.pid, "TL", ansehen="x" * 301)

    def test_projekt_amw_wie_jedes(self):
        """B3091 (Lead #50028): keine Sonderregel – auch das Projekt AMW hat ohne Einstellung keinen Knopf."""
        ordner = os.path.join(self.ordner.name, "amw-ordner")
        os.makedirs(ordner)
        kern.projekt_ordner_setzen(self.con, self.pid, ordner)
        with mock.patch.object(einrichtung, "WURZEL", ordner):
            self.assertIsNone(schritt_abnahme.ansehen(self.con, self.pid))


class Starten(Grund):
    def setUp(self):
        super().setUp()
        self.ordner_p = os.path.join(self.ordner.name, "projekt")
        os.makedirs(self.ordner_p)
        kern.projekt_ordner_setzen(self.con, self.pid, self.ordner_p)
        self.gestartet = []
        p = mock.patch.object(schritt_abnahme, "STARTER", lambda befehl, ordner: self.gestartet.append((befehl, ordner)) or 4711)
        p.start()
        self.addCleanup(p.stop)

    def test_befehl_im_projektordner_nur_der_mensch_am_pc(self):
        kern.projekt_einstellen(self.con, self.pid, "TL", ansehen="godot --path .")
        with self.assertRaises(aktionen.Ungueltig):                                         # online nicht
            aktionen.ausfuehren(self.con, self.pid, "/api/projektweg/ansehen", {}, kanal="netz")
        with self.assertRaises(kern.AmwFehler):
            schritt_abnahme.ansehen_starten(self.con, self.pid, "TL")
        self.assertEqual(self.gestartet, [])
        aktionen.ausfuehren(self.con, self.pid, "/api/projektweg/ansehen", {})
        self.assertEqual(self.gestartet, [("godot --path .", self.ordner_p)])

    def test_adresse_oder_leer_startet_nichts(self):
        with self.assertRaises(kern.AmwFehler):
            schritt_abnahme.ansehen_starten(self.con, self.pid, kern.ENTWICKLER)
        kern.projekt_einstellen(self.con, self.pid, "TL", ansehen="https://example.test")
        with self.assertRaises(kern.AmwFehler):
            schritt_abnahme.ansehen_starten(self.con, self.pid, kern.ENTWICKLER)
        self.assertEqual(self.gestartet, [])


if __name__ == "__main__":
    import unittest
    unittest.main()
