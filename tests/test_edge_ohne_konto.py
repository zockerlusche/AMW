"""A3001: ein Test-Edge aus tests/test_aktualisieren.edge_starten meldet sich nicht mit dem Windows-Konto an.

Ohne den Schalter trägt ein frisches Profil nach wenigen Sekunden das Windows-Konto (Preferences account_info, Probe L9373) – die
stille Anmeldung läuft über den Konto-Broker, viele davon bringen das Windows-Fenster „zu viele Anfragen“ (0x80860010).
"""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import json
import os
import tempfile
import time
import unittest

from tests.test_aktualisieren import EDGE, edge_beenden, edge_starten, freier_port


def konten(profil):
    """Konten im Profil, None solange Edge die Einstellungen noch nicht geschrieben hat."""
    try:
        with open(os.path.join(profil, "Default", "Preferences"), encoding="utf-8") as f:
            p = json.load(f)
    except (OSError, ValueError):
        return None
    return len(p.get("account_info", [])) + len(p.get("signin", {}).get("accounts_metadata_dict", {}))


@unittest.skipUnless(EDGE, "Edge nicht installiert")
class OhneKonto(unittest.TestCase):
    def test_frisches_profil_bleibt_ohne_konto(self):
        ordner = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(ordner.cleanup)
        profil = os.path.join(ordner.name, "edge")
        edge = edge_starten(profil, freier_port())
        self.addCleanup(edge_beenden, edge)
        gesehen = []
        ende = time.time() + 20                      # ohne Schalter steht das Konto nach wenigen Sekunden im Profil
        while time.time() < ende:
            gesehen.append(konten(profil))
            self.assertFalse(gesehen[-1], "Edge hat sich mit dem Windows-Konto angemeldet")
            time.sleep(1)
        self.assertIsNotNone(gesehen[-1], "Edge hat keine Einstellungen geschrieben – nichts geprüft")


if __name__ == "__main__":
    unittest.main()
