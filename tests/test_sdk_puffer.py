"""SDK-Arbeiter: Puffergrenze (Paket 2901). Das Claude Agent SDK bricht einen Lauf ab, sobald eine JSON-Zeile der CLI größer ist als
max_buffer_size (Vorgabe 1 MB) – so endeten am 12.12. zwei Läufe nach einem Edit an web/inc/seite.html (über 1 MB) mit
„JSON message exceeded maximum buffer size of 1048576 bytes“. amw-sdk-arbeiter.py setzt die Grenze deshalb selbst (PUFFER_BYTES).
Der Weg wird echt gegangen: arbeiter.laufen mit dem echten amw-sdk-arbeiter.py, nur das SDK ist die Attrappe (tests/sdk_attrappe),
die wie das echte SDK an der Grenze abbricht."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import json
import os
import unittest

from amw import arbeiter
from tests.sdk_attrappe import claude_agent_sdk as attrappe
from tests import test_sdk_motor as motor


class Puffer(motor.EchterWeg):
    test_laeuft_wie_claude_p = None                                                       # die geerbten Tests laufen in test_sdk_motor
    test_fehler_endet_mit_result_und_rc_1 = None

    def test_grenze_gesetzt_und_gross_genug(self):
        m = motor.starter_modul()
        self.assertGreaterEqual(m.PUFFER_BYTES, 16 * 1024 * 1024)
        self.assertGreater(m.PUFFER_BYTES, 4 * os.path.getsize(os.path.join(motor.WURZEL, "web", "inc", "seite.html")))   # Luft nach oben
        r = self.laufen()
        self.assertEqual(r["rc"], 0, r)
        with open(os.path.join(arbeiter.ordner(self.p), "sdk-optionen.json"), encoding="utf-8") as f:
            self.assertEqual(json.load(f)["max_buffer_size"], m.PUFFER_BYTES)

    def test_werkzeug_ergebnis_ueber_1_mb_bricht_nicht_ab(self):
        self.assertGreater(attrappe.GROSS_BYTES, attrappe.STANDARD_PUFFER)               # ohne Grenze bräche die Attrappe ab
        os.makedirs(arbeiter.ordner(self.p), exist_ok=True)
        with open(os.path.join(arbeiter.ordner(self.p), "attrappe-art.txt"), "w", encoding="utf-8") as f:
            f.write("gross")
        r = self.laufen()
        self.assertEqual((r["rc"], r["fehler"]), (0, None), r)
        self.assertEqual(r["ergebnis"]["subtype"], "success")


if __name__ == "__main__":
    unittest.main()
