"""A2833 (TH169 „Startprofile“, B2897): vor jedem Start eines interaktiven Agenten aus seinem Startprofil läuft die Vorabprüfung
(startprofil_pruefung.pruefen, A2827). Bei Rot startet nichts; der Befund steht im Klartext in der Rückmeldung des Befehls bzw. beim
Start-Knopf (Fehlertext von /api/agent/start). Nur der Anschluss – die Prüfungen selbst stehen in test_startprofil."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import tempfile
from unittest import mock

from amw import aktionen, kern, startprofil_pruefung, steuerung
from tests.test_steuerung import Grund, amw_hook


class Anschluss(Grund):
    def setUp(self):
        super().setUp()
        self.profil()

    def test_gruen_startet(self):
        self.assertIn("CC1", self.starten())
        self.assertEqual(len(self.gestartet), 1)

    def test_jeder_start_fragt_die_pruefung(self):
        echt = startprofil_pruefung.pruefen
        with mock.patch.object(startprofil_pruefung, "pruefen", side_effect=echt) as p:
            self.starten()
        p.assert_called_once_with(self.con, self.pid, "CC1")

    def test_ordner_ausserhalb_startet_nicht_mit_befund(self):
        fremd = tempfile.TemporaryDirectory()
        self.addCleanup(fremd.cleanup)
        amw_hook(fremd.name)
        steuerung.profil_setzen(self.con, self.pid, kern.ENTWICKLER, "CC1", ordner=fremd.name)
        with self.assertRaises(kern.AmwFehler) as e:
            self.starten()
        self.assertIn("CC1 nicht gestartet", str(e.exception))
        self.assertIn("ein Agent arbeitet unter dem Projektordner", str(e.exception))
        self.assertEqual(self.gestartet, [])

    def test_geheimnis_im_profil_startet_nicht(self):
        steuerung.profil_setzen(self.con, self.pid, kern.ENTWICKLER, "CC1", startsatz="Du bist CC1. Schlüssel sk-ant-api03-" + "aB3dE5fG7h" * 4)
        with self.assertRaises(kern.AmwFehler) as e:
            self.starten()
        self.assertIn("Geheimnisse gehören nie ins Profil", str(e.exception))
        self.assertNotIn("aB3dE5fG7h" * 4, str(e.exception))                                  # nie der Wert
        self.assertEqual(self.gestartet, [])

    def test_alle_roten_befunde_auf_einmal(self):
        fremd = tempfile.TemporaryDirectory()
        self.addCleanup(fremd.cleanup)
        steuerung.profil_setzen(self.con, self.pid, kern.ENTWICKLER, "CC1", ordner=fremd.name,
                                startsatz="Schlüssel sk-ant-api03-" + "Kq8Lm2Np4R" * 4)
        with self.assertRaises(kern.AmwFehler) as e:
            self.starten()
        t = str(e.exception)
        self.assertIn("ein Agent arbeitet unter dem Projektordner", t)
        self.assertIn("Geheimnisse gehören nie ins Profil", t)
        self.assertEqual(self.gestartet, [])

    def test_start_knopf_zeigt_den_befund(self):
        steuerung.profil_setzen(self.con, self.pid, kern.ENTWICKLER, "CC1", startsatz="sk-ant-api03-" + "z" * 40)
        with mock.patch.object(steuerung, "_shell", return_value="pwsh"), \
                mock.patch("subprocess.Popen", side_effect=AssertionError("darf nicht starten")):
            with self.assertRaisesRegex(aktionen.Ungueltig, "Geheimnisse gehören nie ins Profil"):
                aktionen.ausfuehren(self.con, self.pid, "/api/agent/start", {"kennung": "CC1"})


if __name__ == "__main__":
    import unittest
    unittest.main()
