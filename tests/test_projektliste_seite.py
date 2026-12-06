"""A2528 (Marcel 14:30 „Projektweg zeichnet nichts“): kam die Projektliste beim Laden mit einem Fehler zurück (500 von /api/projekte),
blieb die Seite leer, bis man neu lud. Soll: die Seite fragt die Projektliste nach kurzer Pause noch einmal und zeichnet dann."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
from unittest import mock

from amw import workbench
from tests.rundgang import Rundgang


class ProjektlisteFehler(Rundgang):
    def test_erster_abruf_scheitert_seite_zeichnet_trotzdem(self):
        echt, n = workbench.daten_projekte, {"n": 0}

        def einmal_kaputt(con, pid, *a, **k):
            n["n"] += 1
            if n["n"] == 1:
                raise RuntimeError("Projektliste kaputt")
            return echt(con, pid, *a, **k)
        with mock.patch.object(workbench, "daten_projekte", einmal_kaputt), self.assertLogs("amw.workbench", level="ERROR"):
            self.groesse("pc")
            self.oeffnen("projektweg", "typeof projekt === 'string' && !!document.querySelector('#inhalt > .seitenkopf')")
        self.assertGreaterEqual(n["n"], 2)                                         # noch einmal gefragt
        self.assertTrue(self.tab.js("typeof projekt === 'string' && projekt.length > 0"))
        self.assertEqual(self.tab.js("zustand.sicht"), "projektweg")


if __name__ == "__main__":
    import unittest
    unittest.main()
