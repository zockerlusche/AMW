"""A2408 Teil 3 (B14/B25, B21b; Marcel 08:47: „Begleiter bietet von sich aus an und bleibt auf allen Schritten“): der Onboarding-Agent
des Projekts begleitet im Projektweg – als Seitenleiste (am Handy als Leiste mit Blatt) auf jedem Schritt. Er kennt den Stand des
Projektwegs (jeder Zug bekommt ihn mit), bietet von sich aus an, was jetzt dran ist (Thema für Thema / Meilenstein für Meilenstein),
eine getippte Nummer gilt wie der Knopf. Zählungen „0 von 0 …“ stehen nicht im Stand (Lead #40026)."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import time
import unittest
from unittest import mock

from amw import db, feinplanung, grobplan, kern, onboarding_agent
from tests.rundgang import Rundgang
from tests.test_projektweg_seite import Grund, demo


def sitzung(con, pid, rolle="co"):
    """Eine Onboarding-Sitzung, die nach dem Anlegen als Co für dieses Projekt weiterläuft."""
    uid, name = con.execute("SELECT uid, name FROM projekt WHERE id = ?", (pid,)).fetchone()
    z = onboarding_agent.neu("bestand")
    z.update(rolle=rolle, projekt={"uid": uid, "name": name, "kennung": "", "sprache": "de"},
             verlauf=[{"wer": "agent", "text": "Damit sind meine offenen Fragen beantwortet.", "zeit_utc": "2026-12-04T20:33:00Z"}])
    onboarding_agent.speichern(z)
    return z["id"]


class Daten(Grund):
    def test_sitzung_des_projekts_und_kein_fremder_begleiter(self):
        demo(self.con, self.pid, "grob1")
        sid = sitzung(self.con, self.pid)
        b = onboarding_agent.api(self.con, self.pid, "/api/onboarding/begleiter", {})
        self.assertEqual(b["sitzung"]["id"], sid)
        with db.schreiben(self.con):
            anderes = db.einfuegen(self.con, "projekt", name="Q", angelegt_utc=db.jetzt())
        self.assertIsNone(onboarding_agent.api(self.con, anderes, "/api/onboarding/begleiter", {})["sitzung"])

    def test_stand_ohne_null_von_null_und_angebot_was_dran_ist(self):
        demo(self.con, self.pid, "grob1")
        sitzung(self.con, self.pid)
        b = onboarding_agent.api(self.con, self.pid, "/api/onboarding/begleiter", {})
        self.assertFalse([z for z in b["stand"] if "0 von 0" in z], b["stand"])
        self.assertTrue(any("Grobplan" in z and "Fassung 1" in z for z in b["stand"]), b["stand"])
        titel = [a["titel"] for a in b["angebot"]]
        self.assertIn("Meilenstein für Meilenstein mit mir", titel)                    # der Grobplan wartet auf dich

    def test_eine_frage_in_der_einzahl(self):
        demo(self.con, self.pid, "grob1")
        sitzung(self.con, self.pid)
        b = onboarding_agent.begleiter(self.con, self.pid)
        self.assertTrue(any(z.endswith("· 1 Frage offen") for z in b["stand"]), b["stand"])

    def test_feinplan_wartet_angebot(self):
        demo(self.con, self.pid, "fein")
        sitzung(self.con, self.pid)
        b = onboarding_agent.begleiter(self.con, self.pid)
        self.assertIn("Plan M1 mit mir durchgehen", [a["titel"] for a in b["angebot"]])         # der Feinplan wartet auf das Ja

    def test_jeder_zug_kennt_den_stand(self):
        demo(self.con, self.pid, "grob1")
        sid = sitzung(self.con, self.pid)
        gesehen = []

        def laeufer(_py, z, anfrage):
            gesehen.append(anfrage)
            return {"antwort": "M1 ist der headless Kern."}

        onboarding_agent.frage(self.con, self.pid, sid, "Was steht in M1?", laeufer=laeufer)
        self.assertIn("Stand im Projektweg", gesehen[0])
        self.assertIn("Grobplan Fassung 1", gesehen[0])
        self.assertTrue(gesehen[0].rstrip().endswith("Was steht in M1?"))


class Seite(Rundgang):
    def daten(self):
        kern.agent_neu(self.con, self.pid, "CC1")
        for ziel in (grobplan, feinplanung):                  # A2950: den Planer je Thema gibt es nicht mehr
            p = mock.patch.object(ziel, "STARTER", lambda *a, **k: 4711)
            p.start()
            self.addCleanup(p.stop)
        demo(self.con, self.pid, "grob1")
        self.sid = sitzung(self.con, self.pid)
        self.anfragen = []
        p = mock.patch.object(onboarding_agent, "_zug_im_prozess", lambda py, z, anfrage: self.anfragen.append(anfrage) or {"antwort": "Gern – M1 zuerst."})
        p.start()
        self.addCleanup(p.stop)
        p = mock.patch.object(onboarding_agent, "_sdk_python", lambda con, pid: "python")
        p.start()
        self.addCleanup(p.stop)

    # A2596: der Begleiter steht auf jeder Seite (#begleiter, Icon #bg-icon) – nicht mehr als Spalte im Projektweg
    def oeffnen_mit_begleiter(self, sicht="projektweg"):
        self.oeffnen(sicht, "document.querySelector('#bg-icon')")
        self.tab.js("bgOeffnen(); true")
        self.warten("bgZ.daten && document.querySelector('#begleiter.auf .bg-vorschlag')", 10)

    def test_begleiter_auf_allen_schritten_bietet_an_nummer_ist_knopf(self):
        self.groesse("pc")
        self.oeffnen_mit_begleiter()
        self.assertTrue(self.tab.js("document.querySelector('#begleiter').innerText.includes('Meilenstein für Meilenstein')"))
        self.tab.js("document.querySelector('.pjw-kachel[data-schritt=konzept]').click(); true")   # anderer Schritt offen
        self.warten("document.querySelector('.pjw-ast.auf[data-schritt=konzept]') && document.querySelector('#begleiter.auf')")
        self.tab.js("(i => { i.value = '1'; i.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true })); return true; })"
                    "(document.querySelector('#begleiter .bg-eingabe'))")
        ende = time.time() + 20
        while time.time() < ende and not self.anfragen:
            time.sleep(0.2)
        self.assertTrue(self.anfragen and "Meilenstein für Meilenstein" in self.anfragen[-1], self.anfragen)
        self.warten("document.querySelector('#begleiter').innerText.includes('M1 zuerst')")

    def test_bleibt_beim_scrollen_sichtbar(self):
        """P1292-Bilder: der Begleiter lag in einer Spalte, die nur so hoch war wie er – beim Scrollen rollte er mit weg."""
        self.tab.senden("Emulation.setDeviceMetricsOverride", width=1500, height=420, deviceScaleFactor=1, mobile=False)
        self.oeffnen_mit_begleiter()                                                          # A2935: der wartende Grobplan ist offen
        self.warten("document.querySelector('.pjw-ast.auf[data-schritt=grob]')")
        m = "document.querySelector('main:not([aria-hidden])')"
        self.tab.js(f"{m}.scrollTop = {m}.scrollHeight; true")
        self.warten(f"{m}.scrollTop > 100")                                                   # es wurde wirklich gescrollt
        lage = self.tab.js(f"(b => [Math.round(b.getBoundingClientRect().top), Math.round({m}.getBoundingClientRect().top)])"
                           "(document.querySelector('#begleiter .bg-kopf'))")
        self.assertGreaterEqual(lage[0], lage[1], lage)                                       # der Kopf des Begleiters bleibt sichtbar

    def test_handy_icon_und_vollbild(self):
        self.groesse("handy")
        self.oeffnen("projektweg", "document.querySelector('#bg-icon')")
        self.assertTrue(self.tab.js("getComputedStyle(document.querySelector('#begleiter')).display === 'none'"))
        self.tab.js("document.querySelector('#bg-icon').click(); true")
        self.warten("getComputedStyle(document.querySelector('#begleiter')).display !== 'none' && document.querySelector('#begleiter .bg-eingabe')")
        self.assertTrue(self.tab.js("document.documentElement.scrollWidth <= innerWidth"))
        self.assertTrue(self.tab.js("(i => i.getBoundingClientRect().width > i.nextElementSibling.getBoundingClientRect().width)"
                                    "(document.querySelector('#begleiter .bg-eingabe'))"))     # das Feld ist breiter als der Knopf


if __name__ == "__main__":
    unittest.main()
