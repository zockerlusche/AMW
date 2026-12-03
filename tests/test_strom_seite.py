"""A2156 (D1834 §5/§7): die echte Seite mit dem Strom (/api/strom). Steht er, fragt die Seite nicht mehr im 15-s-Takt; eine Änderung
in der Datenbank kommt ohne Takt an; reißt er still ab (nichts kommt mehr), gilt wieder der alte Takt; trennt der Dienst, verbindet
die Seite neu und gleicht einmal ab; verdeckt schließt sie den Strom, beim Zeigen öffnet sie ihn neu; Schalter aus: alter Takt.
Die Zeiten der Seite (60 s Netz, 20 s Stille, 15 s Takt) sind im Test verkürzt; gezählt werden die Abrufe am Dienst."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import os
import time
from unittest import mock

from amw import einstellungen, kern, stand, strom
from tests.rundgang import ZEIT, Rundgang


class StromSeite(Rundgang):
    def setUp(self):
        u = mock.patch.dict(os.environ, {"AMW_STROM": "an", "AMW_STAND_WACHE": "an", "AMW_STROM_PULS_S": "1",
                                         "AMW_STROM_PRUEF_S": "0.2", "AMW_STROM_RUHE_S": "0", "AMW_STROM_RUHE_LEITSTAND_S": "0"})
        u.start()
        self.addCleanup(u.stop)
        stand.leeren()
        self.abrufe = []
        super().setUp()
        self.addCleanup(stand.leeren)                                          # vor dem Aufräumen des Ordners: Wach-Verbindung zu
        self.addCleanup(strom.trennen)

    def server_starten(self):
        basis = super().server_starten()
        h, abrufe = self.srv.RequestHandlerClass, self.abrufe
        alt = h.do_GET

        def gezaehlt(handler):
            abrufe.append(handler.path.split("?", 1)[0])
            return alt(handler)
        h.do_GET = gezaehlt
        return basis

    def takte(self):
        return self.abrufe.count("/api/projekte")                             # jeder Takt holt die Projektliste

    def bereit(self, netz=60000, still=20000, alt=60000):
        self.groesse("pc")
        self.oeffnen("start", "document.querySelector('#inhalt > .seitenkopf')")
        self.tab.js(f"Object.assign(STROM, {{ netz: {netz}, still: {still}, alt: {alt} }}); true")
        self.warten("stromSteht()", 10)
        time.sleep(1)
        self.abrufe.clear()

    def warte_bis(self, bedingung, sekunden):
        ende = time.time() + sekunden * ZEIT
        while time.time() < ende:
            if bedingung():
                return True
            time.sleep(0.1)
        return False

    def test_steht_der_strom_fragt_die_seite_nicht(self):
        self.bereit(alt=2000)                                                  # ohne Strom käme alle 2 s ein Takt
        time.sleep(5)
        self.assertEqual(self.takte(), 0, self.abrufe)
        self.assertNotIn("/api/start", self.abrufe)
        self.assertTrue(self.tab.js("stromSteht()"))

    def test_aenderung_kommt_ohne_takt(self):
        self.bereit()
        kern.agent_neu(self.con, self.pid, "CC2")
        self.assertTrue(self.warte_bis(lambda: self.takte() > 0, 8), self.abrufe)
        self.assertIn("/api/start", self.abrufe)

    def test_still_abgerissen_alter_takt(self):
        self.bereit(still=3000, alt=2000)
        with mock.patch.object(strom, "_schreiben", lambda h, art, d: None):  # Verbindung offen, aber es kommt nichts mehr
            self.assertTrue(self.warte_bis(lambda: self.takte() >= 2, 12), self.abrufe)
            self.assertFalse(self.tab.js("stromSteht()"))

    def test_dienst_trennt_seite_verbindet_neu(self):
        self.bereit()
        strom.trennen()
        self.assertTrue(self.warte_bis(lambda: self.abrufe.count("/api/strom") >= 1, 10), self.abrufe)   # retry 3 s
        self.assertTrue(self.warte_bis(lambda: self.takte() >= 1, 5), self.abrufe)                       # einmal abgleichen
        self.warten("stromSteht()", 5)

    def test_verdeckt_zu_beim_zeigen_neu(self):
        self.bereit()
        self.tab.js("Object.defineProperty(document, 'hidden', { value: true, configurable: true });"
                    " document.dispatchEvent(new Event('visibilitychange')); true")
        self.assertTrue(self.warte_bis(lambda: strom.verbindungen() == 0, 8))
        self.abrufe.clear()
        self.tab.js("Object.defineProperty(document, 'hidden', { value: false, configurable: true });"
                    " document.dispatchEvent(new Event('visibilitychange')); true")
        self.assertTrue(self.warte_bis(lambda: strom.verbindungen() == 1 and self.takte() >= 1, 8), self.abrufe)

    def test_herzschlag_geht_an_die_anzeige(self):
        self.bereit()
        self.tab.js("window.__herz = []; window.addEventListener('amw-strom', e => window.__herz.push(e.detail)); true")
        strom.aufsicht_start(self.con)
        strom.aufsicht_ende(self.con)
        self.warten("window.__herz.map(x => x.art).join() === 'aufsicht_start,aufsicht_ende'", 5)
        self.assertEqual(self.tab.js("window.__herz[1].pid"), self.pid)
        self.assertEqual(self.takte(), 0, self.abrufe)                        # kein Abruf dafür

    def test_schalter_aus_alter_takt(self):
        with mock.patch.object(einstellungen, "wert", side_effect=lambda k: False if k == "seite_push" else einstellungen.laden()[k]):
            self.groesse("pc")
            self.oeffnen("start", "document.querySelector('#inhalt > .seitenkopf')")
            self.tab.js("STROM.alt = 2000; true")
            self.warten("STROM.zu_um > 0 && !STROM.quelle", 10)                # 204: die Seite fragt wie bisher
            self.abrufe.clear()
            self.assertTrue(self.warte_bis(lambda: self.takte() >= 2, 10), self.abrufe)
        self.assertEqual(strom.verbindungen(), 0)


if __name__ == "__main__":
    import unittest
    unittest.main()
