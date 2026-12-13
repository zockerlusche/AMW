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
    """A2989 (Marcel 13.12. 19:27: „es gibt kein Button/Schalter wo ich Pause deaktivieren kann“): der Knopf „Pausieren“ in der Kopfleiste
    (A2433, auf allen Seiten, PC und Handy) öffnete immer nur den Dialog zum Setzen. Jetzt ist er der Schalter für die Pause dieses
    Projekts: „Pause aus“, solange sie steht (auch mit ihrem Halt), sonst „Pausieren“ mit dem vorhandenen Dialog; bei Ausfall oder
    Fehlserie „Weiter“ (waechter.weiter, Grund im Tooltip; TL #48773). Ein Schalter, je nach Lage beschriftet – er ersetzt den Knopf
    „Fortsetzen“ neben dem Wort „Pause“ (KR28); im Leitstand-Kopf bleibt nur die Notbremse."""
    KNOPF = "document.querySelector('#kopf-knoepfe [data-kopf=pause]')"

    def setUp(self):
        super().setUp()
        self.addCleanup(waechter._setzen, pause=None)      # der Wächter-Zustand gilt je Testprozess (abschotten) – nichts für spätere Tests stehen lassen

    def schalter(self, erwartet):
        self.warten(f"{self.KNOPF} && {self.KNOPF}.textContent === {erwartet!r}")
        return self.tab.js(f"{self.KNOPF}.textContent")

    def bis(self, bedingung):
        import time
        for _ in range(80):
            if bedingung():
                return True
            time.sleep(0.1)
        return False

    def test_pause_aus_mit_halt_am_pc_und_handy(self):
        pause.an(self.con, self.pid, kern.ENTWICKLER, grund="Tokens verbraucht")
        for g in ("pc", "handy"):
            self.groesse(g)
            self.oeffnen("start", "document.querySelector('.ls-kopf')")
            self.assertEqual(self.schalter("Pause aus"), "Pause aus", g)
            self.assertTrue(self.tab.js(f"{self.KNOPF}.getBoundingClientRect().width > 0"), g)              # sichtbar, auch am Handy
            self.warten("document.querySelector('.ls-amw .ls-wort')")                                       # die AMW-Karte steht
            self.assertFalse(self.tab.js("!!document.querySelector('.ls-fortsetzen')"), g)                  # KR28: der alte Knopf ist weg
            self.assertEqual(self.tab.js("[...document.querySelectorAll('.ls-kopf .ls-knoepfe button')].map(b => b.textContent.trim().toLowerCase())"),
                             ["notbremse"], g)                                                              # kein zweiter Knopf
        self.tab.js(f"{self.KNOPF}.click()")
        self.assertTrue(self.bis(lambda: pause._letzte(self.con, self.pid) is None))                      # über das vorhandene /api/pause aus
        self.schalter("Pausieren")

    def test_pausieren_oeffnet_den_dialog_mit_allen_projekten(self):
        self.groesse("pc")
        self.oeffnen("start", "document.querySelector('.ls-kopf')")
        self.schalter("Pausieren")
        self.tab.js(f"{self.KNOPF}.click()")
        self.warten("document.querySelector('[data-eg=pause-an]') && document.querySelector('[data-eg=pause-alle]')")
        self.tab.js("document.querySelector('.dialog input').value = 'Mittag'; document.querySelector('[data-eg=pause-an]').click()")
        self.assertTrue(self.bis(lambda: pause._letzte(self.con, self.pid) is not None))
        self.assertEqual((pause._letzte(self.con, self.pid) or {}).get("grund"), "Mittag")
        self.assertIsNone(waechter.zustand()["pause"])                                                     # nur dieses Projekt
        self.schalter("Pause aus")

    def test_bei_der_fehlserie_heisst_er_weiter_mit_grund(self):
        waechter.fehlserie_pause(self.con, self.pid)
        for g in ("handy", "pc"):
            self.groesse(g)
            self.oeffnen("start", "document.querySelector('.ls-kopf')")
            self.schalter("Weiter")
            self.assertIn("zweimal hintereinander", self.tab.js(f"{self.KNOPF}.title"), g)
        self.tab.js(f"{self.KNOPF}.click()")
        self.assertTrue(self.bis(lambda: waechter.zustand()["pause"] is None))
        self.schalter("Pausieren")


if __name__ == "__main__":
    unittest.main()
