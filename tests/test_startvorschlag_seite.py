"""Startvorschlag in der Seite (A1867): „CC1 starten?“ – A2389: nicht mehr in „Für dich“/„Fragen“, gestartet wird im Agenten-Fenster;
„Nicht jetzt“ (der Weg dahinter) nimmt den Vorschlag weg. Rundgang PC/Handy (Bilder über AMW_RUNDGANG_BILDER). Starten wird nicht geklickt – es
öffnete ein echtes Terminal."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
from amw import kern, steuerung
from tests.rundgang import Rundgang


class Startvorschlag(Rundgang):
    def daten(self):                                                     # TL (Lead) legt schon das Gerüst an
        kern.agent_neu(self.con, self.pid, "CC1")
        steuerung.profil_setzen(self.con, self.pid, kern.ENTWICKLER, "CC1", ordner=self.ordner.name)
        kern.aufgabe_neu(self.con, self.pid, "TL", "Statuszeile kürzer", agent="CC1")

    ZEILE = "document.querySelector('.sv-zeile[data-k=CC1]')"
    # A2389: der Vorschlag steht nicht mehr in „Fragen“ – gestartet wird im Agenten-Fenster (agentDialog, Knopf „Starten“)
    BEREIT = "zustand.start && document.querySelector('#fuer-dich')"
    STARTEN = "document.querySelector('.agent-dialog .knopf.haupt')"

    def test_vorschlag_und_nicht_jetzt(self):
        v = steuerung.startvorschlaege(self.con, self.pid)                  # A2389: der Vorschlag selbst (Daten) – mit Grund
        self.assertEqual([x["kennung"] for x in v], ["CC1"])
        self.oeffnen("fuerdich", self.BEREIT)
        self.assertFalse(self.tab.js(f"!!{self.ZEILE}"))                     # A2389: nicht in „Fragen“
        self.assertEqual(self.tab.js("zustand.start.startvorschlaege.map(x => x.kennung)"), ["CC1"])
        self.tab.js("void agentDialog('CC1')")                               # A2389: dort steht „Starten“ (nicht geklickt: echtes Terminal)
        self.warten(self.STARTEN)
        self.assertIn(self.tab.js(f"{self.STARTEN}.textContent"), ("Starten", "Fortsetzen"))
        # „Nicht jetzt“ gibt es nur noch in startvorschlagZeile (nicht mehr gezeigt) – der Weg dahinter nimmt den Vorschlag weiter weg
        self.tab.js("schicken('/api/agent/startvorschlag_nein', { kennung: 'CC1' }).then(() => { window.__nein = true; })")
        self.warten("window.__nein")
        self.assertEqual(steuerung.startvorschlaege(self.con, self.pid), [])

    def test_rundgang(self):
        for g in ("pc", "handy"):
            for th in ("hell", "dunkel"):
                self.assertEqual(self.besuchen("fuerdich", "startvorschlag", bereit=self.BEREIT, tun="void agentDialog('CC1')",
                                               danach=self.STARTEN, g=g, t=th), [], f"{g} {th}")   # A2389: Agenten-Fenster
