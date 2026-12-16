"""A3012 (TH200 H6): in Schritt 5 Abnahme startet „Ansehen“ den aktuellen Live-Stand. Einstellung je Projekt „ansehen“ (Lead oder
Mensch): eine Adresse (http/https) öffnet der Knopf, sonst ist es ein Befehl, den die AMW im Projektordner losgelöst startet – nur
der Mensch, nur am PC. Leer: kein Knopf – auch beim Projekt AMW (keine Sonderregel, B3091)."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import os
import time
from unittest import mock

from amw import aktionen, einrichtung, feinplanung, grobplan, kern, schritt_abnahme
from tests import gleich_schalter
from tests.rundgang import Rundgang
from tests.test_projektweg_seite import demo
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


class Wege(Grund):
    def test_online_nur_eine_adresse(self):
        """Ein Befehl läuft später am PC – online eingetragen wäre er ein Weg von außen auf den PC (wie Ordner, A2849)."""
        with self.assertRaises(aktionen.Ungueltig):
            aktionen.einstellen(self.con, self.pid, "projekt", {"ansehen": "calc.exe"}, "netz")
        aktionen.einstellen(self.con, self.pid, "projekt", {"ansehen": "https://example.test"}, "netz")
        aktionen.einstellen(self.con, self.pid, "projekt", {"ansehen": "godot --path ."}, "seite")
        self.assertEqual(schritt_abnahme.ansehen(self.con, self.pid), {"art": "befehl"})
        aktionen.einstellen(self.con, self.pid, "projekt", {"ansehen": "godot --path .", "takt_min": 5}, "netz")   # unverändert mitgeschickt
        with self.assertRaises(aktionen.Ungueltig):
            aktionen.einstellen(self.con, self.pid, "projekt", {"ansehen": "godot --path . --anders"}, "netz")

    def test_einstellungen_zeigen_wert_und_farbe(self):
        """P2158: daten_einstellungen nennt „ansehen“ und weiter die Projektfarbe (sie war in einen Kommentar gerutscht)."""
        from amw import workbench
        kern.projekt_einstellen(self.con, self.pid, "TL", ansehen="https://example.test")
        p = workbench.daten_einstellungen(self.con, self.pid)["projekt"]
        self.assertEqual(p["ansehen"], "https://example.test")
        self.assertEqual(p["farbe"], kern.projekt_wahl(self.con, self.pid, "farbe"))
        self.assertIn("dateien_online", p)

    def test_aus_dem_onboarding(self):
        from amw import onboarding_agent, zurueckrollen
        self.assertIn("ansehen", zurueckrollen.ONBOARDING)
        live = next(s for s in onboarding_agent.MASKE if s["schritt"] == "live")             # im Schritt „Live-Weg“
        f = next(f for f in live["felder"] if f["feld"] == "ansehen")
        self.assertEqual((f["art"], f["max"], f["pflicht"]), ("text", 300, False))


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
        gleich_schalter.ausgeliefert(self.con, self.pid, zeit="2099-01-01T00:00:00Z")   # A3074: Versionen Pflicht – alles ausgeliefert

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


class Seite(Rundgang):
    """Im echten Browser: an der Karte (der Mensch ist dran) steht „Ansehen“ nur mit Einstellung; eine Adresse öffnet ein Fenster, ein
    Befehl geht an die AMW."""
    ANSEHEN = None

    def daten(self):
        gleich_schalter.ausgeliefert(self.con, self.pid, zeit="2099-01-01T00:00:00Z")   # A3074: Versionen Pflicht – alles ausgeliefert
        kern.agent_neu(self.con, self.pid, "CC1")
        for ziel in (grobplan, feinplanung):
            p = mock.patch.object(ziel, "STARTER", lambda *a, **k: 4711)
            p.start()
            self.addCleanup(p.stop)
        demo(self.con, self.pid, "abschluss")
        if self.ANSEHEN:
            kern.projekt_einstellen(self.con, self.pid, "TL", ansehen=self.ANSEHEN)

    KNOPF = "document.querySelector('.sa-karte .sa-ansehen')"

    def auf(self):
        self.oeffnen("projektweg", "document.querySelector('.pjw-kacheln')")
        self.tab.js("document.querySelector('.pjw-kachel[data-schritt=abschluss]').click(); true")
        self.warten("document.querySelector('.sa-karte button.haupt')")


class SeiteOhne(Seite):
    def test_ohne_einstellung_kein_knopf(self):
        self.auf()
        self.assertFalse(self.tab.js(f"!!{self.KNOPF}"))


class SeiteAdresse(Seite):
    ANSEHEN = "https://example.test/spiel"

    def test_adresse_oeffnet_ein_fenster(self):
        self.auf()
        self.tab.js("window.__offen = []; window.open = (...a) => { window.__offen.push(a); return null; }; true")
        self.assertEqual(self.tab.js(f"{self.KNOPF}.textContent"), "Ansehen")
        self.tab.js(f"{self.KNOPF}.click(); true")
        self.assertEqual(self.tab.js("window.__offen[0].slice(0, 2)"), ["https://example.test/spiel", "_blank"])

    def test_bilder(self):
        for g, t in (("pc", "hell"), ("pc", "dunkel"), ("handy", "hell"), ("handy", "dunkel")):
            self.assertEqual(self.besuchen("projektweg", "a3012-ansehen-adresse", bereit="document.querySelector('.pjw-kacheln')",
                                           tun="document.querySelector('.pjw-kachel[data-schritt=abschluss]').click()",
                                           danach="document.querySelector('.sa-karte .sa-ansehen')", g=g, t=t), [], f"{g} {t}")


class SeiteBefehl(Seite):
    ANSEHEN = "godot --path ."

    def test_befehl_geht_an_die_amw(self):
        gestartet = []
        p = mock.patch.object(schritt_abnahme, "STARTER", lambda befehl, ordner: gestartet.append(befehl) or 1)
        p.start()
        self.addCleanup(p.stop)
        ordner = os.path.join(self.ordner.name, "projekt")
        os.makedirs(ordner, exist_ok=True)
        kern.projekt_ordner_setzen(self.con, self.pid, ordner)
        self.auf()
        self.tab.js(f"{self.KNOPF}.click(); true")
        ende = time.time() + 8
        while not gestartet and time.time() < ende:
            time.sleep(0.2)
        self.assertEqual(gestartet, ["godot --path ."])


if __name__ == "__main__":
    import unittest
    unittest.main()
