"""A2855 (Marcel 12.12. 06:40 über TL #46628; Befund #46573: 586 Weckrufe an den Lead im Halt): die Pause für alles von Hand ist eine
eigene Wächter-Regel mit eigenem Text – „Pause für alles bis HH:MM – <Grund>“ –, nicht mehr Regel 9 („zweimal hintereinander unklar
oder abgebrochen“). Regel 9 nur noch für die echte Fehlserie, Regel 17 für einen Ausfall. Im Leitstand steht neben „Pause“ der Knopf
„Fortsetzen“ (vorhandenes /api/pause aus – kein zweiter Weg), nur bei der Pause von Hand."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import datetime
import os
import tempfile
import unittest
from unittest import mock

from amw import arbeitspaket, db, kern, pause, waechter
from tests.rundgang import Rundgang


class Grund(unittest.TestCase):
    def setUp(self):
        self.ordner = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.ordner.cleanup)
        self.pfad = os.path.join(self.ordner.name, "amw.db")
        u = mock.patch.dict(os.environ, {"AMW_DB": self.pfad, "LOCALAPPDATA": os.path.join(self.ordner.name, "lad")})
        u.start()
        self.addCleanup(u.stop)
        os.environ.pop("AMW_AGENT", None)
        self.con = db.anlegen(self.pfad)
        self.addCleanup(self.con.close)
        with db.schreiben(self.con):
            self.pid = db.einfuegen(self.con, "projekt", name="Spiel", angelegt_utc=db.jetzt())
        kern.agent_neu(self.con, self.pid, "TL", rolle="lead")
        kern.projekt_einstellen(self.con, self.pid, kern.ENTWICKLER, platz_wurzel=os.path.join(self.ordner.name, "plaetze"), plaetze=1)
        self.aid = kern.aufgabe_neu(self.con, self.pid, "TL", "Paket", "TL")
        arbeitspaket.setzen(self.con, self.pid, "TL", self.aid, art="p")
        with db.schreiben(self.con):
            self.con.execute("UPDATE aufgabe SET pruefbefehl = 'python -m unittest tests.test_x', dateibereich = 'web/hilfe/' WHERE id = ?",
                             (self.aid,))
        arbeitspaket.zustand_setzen(self.con, self.pid, "TL", self.aid, "startklar")
        self.addCleanup(waechter._setzen, pause=None)

    def pruefen(self):
        return waechter.pruefen(self.con, self.pid, self.aid, limit=10)


class Regel(Grund):
    def test_pause_von_hand_eigene_regel_mit_ende_und_grund(self):
        bis = (datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(hours=2)).strftime("%Y-%m-%dT%H:%M:%SZ")
        pause.an(self.con, self.pid, kern.ENTWICKLER, bis=bis, grund="Tokens verbraucht")
        r = self.pruefen()
        uhr = datetime.datetime.fromisoformat(bis.replace("Z", "+00:00")).astimezone().strftime("%H:%M")
        self.assertEqual(r["regel"], 20)                                                    # P1845: 19 hat A2851 („kein Arbeitsordner“)
        self.assertEqual(r["grund"], f"Pause für alles bis {uhr} – Tokens verbraucht")
        self.assertNotIn("unklar oder abgebrochen", r["grund"])
        self.assertTrue(r["warten"])                                                        # vorübergehend: später wieder prüfen

    def test_ohne_ende(self):
        pause.an(self.con, self.pid, kern.ENTWICKLER, grund="Urlaub")
        self.assertEqual(self.pruefen()["grund"], "Pause für alles – Urlaub")

    def test_regel_9_nur_fuer_die_fehlserie(self):
        waechter.fehlserie_pause(self.con, self.pid)
        r = self.pruefen()
        self.assertEqual(r["regel"], 9)
        self.assertIn("zweimal hintereinander unklar oder abgebrochen", r["grund"])

    def test_ausfall_bleibt_regel_17(self):
        waechter.ausfall_an("anmeldung", "401")
        self.assertEqual(self.pruefen()["regel"], 17)

    def test_alte_pause_ohne_art(self):
        """Eine Pause aus der Datei von vor A2855 (ohne „art“): die Fehlserie erkennt man an ihrem Text. Alles andere war von Hand und
        gilt seit A2989 nicht mehr für den ganzen PC – die Pause von Hand steht im Projekt (Ereignis pause_an)."""
        waechter._setzen(pause={"seit": "2026-12-12T05:00:00Z", "grund": "zweimal hintereinander unklar oder abgebrochen – Pause bis 06:00"})
        self.assertEqual(self.pruefen()["regel"], 9)
        waechter._setzen(pause={"seit": "2026-12-12T05:00:00Z", "grund": "Pause für alles: Tokens verbraucht"})
        self.assertNotIn(self.pruefen()["regel"], (9, 20))


class Seite(Rundgang):
    """Kein zweiter Weg: solange der Halt der Pause steht, hebt das Band „Angehalten“ mit seinem „Fortsetzen“ (/api/weiter, beendet die
    Pause mit, A2221) sie auf. Der Knopf neben „Pause“ fehlte genau dann, wenn der Halt weg ist, die Pause aber bleibt (so Marcels
    Pause vom 10.12.: das Selbst-Weiter beim Wochenlimit hob die Sperren auf, die Pause blieb – #46573 Punkt 2/3)."""

    def setUp(self):
        super().setUp()
        self.addCleanup(waechter._setzen, pause=None)      # der Wächter-Zustand gilt je Testprozess (abschotten) – nichts für spätere Tests stehen lassen

    def halt_weg(self):
        with db.schreiben(self.con):
            self.con.execute("UPDATE sperre SET aufgehoben_utc = ? WHERE projekt_id = ? AND art = 'halt' AND aufgehoben_utc IS NULL",
                             (db.jetzt(), self.pid))

    def test_fortsetzen_neben_pause_wenn_kein_halt_mehr_steht(self):
        pause.an(self.con, self.pid, kern.ENTWICKLER, grund="Tokens verbraucht")
        self.halt_weg()
        for g in ("pc", "handy"):
            self.groesse(g)
            self.oeffnen("start", "document.querySelector('.ls-wort[data-zustand=pause]') || document.querySelector('.ls-wort')")
            self.warten("document.querySelector('.ls-fortsetzen')")
            self.assertEqual(self.tab.js("document.querySelector('.ls-fortsetzen').textContent"), "Fortsetzen", g)
            self.warten("document.querySelector('.ls-amw .ls-wort')")                                       # die AMW-Karte steht
            self.assertEqual(self.tab.js("document.querySelectorAll('.ls-fortsetzen').length"), 1, g)       # P1845: ein Weg je Sache –
            self.assertTrue(self.tab.js("!!document.querySelector('.ls-kopf .ls-fortsetzen')"), g)          # nur oben im Kopf
            self.assertFalse(self.tab.js("!!document.querySelector('.ls-amw .ls-fortsetzen')"), g)
        self.tab.js("document.querySelector('.ls-fortsetzen').click()")
        for _ in range(50):
            if pause._letzte(self.con, self.pid) is None:
                break
            import time
            time.sleep(0.1)
        self.assertIsNone(pause._letzte(self.con, self.pid))                              # über das vorhandene /api/pause aus
        self.assertIsNone(waechter.zustand()["pause"])

    def test_steht_der_halt_nur_das_band(self):
        pause.an(self.con, self.pid, kern.ENTWICKLER, grund="Tokens verbraucht")
        self.groesse("pc")
        self.oeffnen("start", "document.querySelector('.band-halt')")
        self.warten("document.querySelector('.ls-wort')")
        self.assertTrue(self.tab.js("!!document.querySelector('.band-halt button')"))       # der vorhandene Weg
        self.assertFalse(self.tab.js("!!document.querySelector('.ls-fortsetzen')"))         # kein zweiter

    def test_bei_der_fehlserie_kein_knopf(self):
        waechter.fehlserie_pause(self.con, self.pid)
        self.groesse("pc")
        self.oeffnen("start", "document.querySelector('.ls-kopf')")
        self.warten("document.querySelector('.ls-wort')")
        self.assertFalse(self.tab.js("!!document.querySelector('.ls-fortsetzen')"))


if __name__ == "__main__":
    unittest.main()
