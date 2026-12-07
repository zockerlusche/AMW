"""A2596 (Marcel F5478 A, Mockup D3335 aus A2574): der Begleiter auf jeder Seite statt nur im Projektweg.
(1) Icon rechts unten auf jeder Seite, ohne Zahl. (2) Am PC eine Leiste rechts, die den Inhalt zur Seite schiebt; Breite ziehbar und
gemerkt; bleibt offen (auch beim Seitenwechsel), bis man sie zuklappt. (3) Am Handy Vollbild mit „Zurück“. (4) Er kennt die Stelle
(angeklickte Zeile, offener Schritt) und zeigt oben 2–3 passende Vorschläge; jede Frage bekommt die Stelle mit. (5) „Wunsch aufnehmen“:
der Wortlaut geht als Konzeptpunkt an den Lead, ohne Lead an den Menschen. Der bisherige Begleiter im Projektweg ist ersetzt."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import time
import unittest
from unittest import mock

from amw import db, grobplan, kern, onboarding_agent, planer
from tests.rundgang import Rundgang
from tests.test_a2408_begleiter import sitzung
from tests.test_projektweg_seite import Grund, demo

AUF = "document.querySelector('#begleiter.auf')"


def an(con, pid, wer):
    return [dict(r) for r in con.execute("SELECT n.von, n.art, n.kurz, n.text FROM nachricht n JOIN empfang e ON e.nachricht_id = n.id"
                                         " WHERE n.projekt_id = ? AND e.agent = ? ORDER BY n.id", (pid, wer))]


class Wunsch(Grund):
    def test_an_den_lead_im_wortlaut_mit_stelle(self):                                  # Grund legt TL als Lead an
        r = onboarding_agent.api(self.con, self.pid, "/api/onboarding/wunsch", {"text": "Abnahmen auch am Handy", "stelle": "Projektweg › M3"})
        self.assertEqual((r["an"], r["lead"]), ("TL", True))
        n = an(self.con, self.pid, "TL")[-1]
        self.assertEqual(n["von"], kern.ENTWICKLER)
        self.assertIn("„Abnahmen auch am Handy“", n["text"])
        self.assertIn("Projektweg › M3", n["text"])
        self.assertIn("Konzeptpunkt", n["kurz"])

    def test_ohne_lead_an_den_menschen(self):
        with db.schreiben(self.con):
            self.con.execute("UPDATE agent SET rolle = NULL WHERE projekt_id = ? AND kennung = 'TL'", (self.pid,))
        r = onboarding_agent.api(self.con, self.pid, "/api/onboarding/wunsch", {"text": "Dunkles Thema heller", "stelle": "Wissen"})
        self.assertEqual((r["an"], r["lead"]), (kern.ENTWICKLER, False))
        self.assertIn("„Dunkles Thema heller“", an(self.con, self.pid, kern.ENTWICKLER)[-1]["text"])

    def test_leer_geht_nicht(self):
        with self.assertRaises(kern.AmwFehler):
            onboarding_agent.api(self.con, self.pid, "/api/onboarding/wunsch", {"text": "  "})


class Seite(Rundgang):
    def daten(self):
        kern.agent_neu(self.con, self.pid, "CC1")
        if not kern.lead(self.con, self.pid):
            kern.agent_neu(self.con, self.pid, "TL", rolle="lead")
        for ziel in (grobplan, planer):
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

    def auf(self):
        if not self.tab.js("!!" + AUF):                                                  # offen gemerkt (Speicher des Browsers) – sonst tippen
            self.tippen("#bg-icon")
        self.warten(AUF + " && bgZ.daten && document.querySelector('#begleiter .bg-vorschlag')", 10)   # mit den Daten des PCs (Angebot, Stand)

    def test_icon_ohne_zahl_auf_jeder_seite(self):
        self.groesse("pc")
        self.oeffnen("start", "document.querySelector('#bg-icon')")
        for s in ("start", "fuerdich", "projektweg", "ablauf", "wissen", "betrieb", "einstellungen"):
            self.tab.js(f"zeige('{s}'); true")
            self.warten(f"zustand.sicht === '{s}' && document.querySelector('#bg-icon')")
            self.assertTrue(self.tab.js("(i => getComputedStyle(i).display !== 'none' && !i.querySelector('.zahl') && !/\\d/.test(i.textContent))"
                                        "(document.querySelector('#bg-icon'))"), s)
        self.assertFalse(self.tab.js("!!document.querySelector('#inhalt .pjw-bg-platz, #inhalt .pjw-begleiter')"))   # ersetzt, nicht daneben

    def test_pc_leiste_schiebt_bleibt_offen_breite_gemerkt(self):
        self.groesse("pc")
        self.oeffnen("start", "document.querySelector('#bg-icon')")
        self.auf()
        lage = self.tab.js("[document.querySelector('#inhalt').getBoundingClientRect().right, document.querySelector('#begleiter').getBoundingClientRect().left,"
                           " getComputedStyle(document.querySelector('#bg-icon')).display]")
        self.assertLessEqual(lage[0], lage[1] + 1, lage)                                # der Inhalt rückt zur Seite, nichts liegt darüber
        self.assertEqual(lage[2], "none")                                               # offen: kein Icon über der Leiste
        b0 = self.tab.js("document.querySelector('#begleiter').getBoundingClientRect().width")
        self.tab.js("(g => { const r = g.getBoundingClientRect(), x = r.left + 2, y = r.top + r.height / 2;"
                    " g.dispatchEvent(new PointerEvent('pointerdown', { clientX: x, clientY: y, bubbles: true, pointerId: 1 }));"
                    " window.dispatchEvent(new PointerEvent('pointermove', { clientX: x - 80, clientY: y, bubbles: true, pointerId: 1 }));"
                    " window.dispatchEvent(new PointerEvent('pointerup', { clientX: x - 80, clientY: y, bubbles: true, pointerId: 1 })); return true; })"
                    "(document.querySelector('#begleiter .bg-griff'))")
        b1 = self.tab.js("document.querySelector('#begleiter').getBoundingClientRect().width")
        self.assertGreater(b1, b0 + 40, (b0, b1))
        self.tab.js("zeige('wissen'); true")
        self.warten("zustand.sicht === 'wissen' && " + AUF)                            # bleibt offen beim Seitenwechsel
        self.tab.js("location.reload(); true")
        time.sleep(0.5)
        self.warten("typeof zeige === 'function' && " + AUF, 15)                       # und nach dem Neuladen, mit derselben Breite
        self.assertAlmostEqual(self.tab.js("document.querySelector('#begleiter').getBoundingClientRect().width"), b1, delta=2)
        self.tippen("#begleiter .bg-zu")
        self.warten("!" + AUF + " && getComputedStyle(document.querySelector('#bg-icon')).display !== 'none'")

    def test_handy_vollbild_mit_zurueck(self):
        self.groesse("handy")
        self.oeffnen("start", "document.querySelector('#bg-icon')")
        self.auf()
        r = self.tab.js("(b => [b.left, b.top, b.width - innerWidth, b.height - innerHeight])(document.querySelector('#begleiter').getBoundingClientRect())")
        self.assertEqual([round(x) for x in r], [0, 0, 0, 0], r)                         # Vollbild
        self.assertTrue(self.tab.js("document.documentElement.scrollWidth <= innerWidth"))
        self.assertIn("Zurück", self.tab.js("document.querySelector('#begleiter .bg-zu').textContent"))
        self.assertEqual(*self.tab.js("[getComputedStyle(document.querySelector('#begleiter .bg-eingabe')).backgroundColor,"
                                      " getComputedStyle(document.body).backgroundColor]"))     # Bild L6489: Feld in den Farben des Themas, nicht weiß
        self.tippen("#begleiter .bg-zu")
        self.warten("!" + AUF)

    def test_kennt_die_stelle_vorschlaege_und_frage(self):
        self.groesse("pc")
        self.oeffnen("start", "document.querySelector('#bg-icon')")
        self.tab.js("(k => { k.className = 'karte'; k.textContent = 'CC1 · A12 programmiert'; document.querySelector('#inhalt').append(k); k.click(); return true; })"
                    "(document.createElement('div'))")
        self.auf()
        self.assertIn("CC1", self.tab.js("document.querySelector('#begleiter .bg-ort').textContent"))
        v = self.tab.js("[...document.querySelectorAll('#begleiter .bg-vorschlag')].map(b => b.textContent)")
        self.assertTrue(2 <= len(v) <= 3, v)
        self.assertIn("CC1", v[0])                                                      # passend zur Stelle, der erste empfohlen
        self.assertTrue(self.tab.js("document.querySelector('#begleiter .bg-vorschlag').classList.contains('empfohlen')"))
        self.tippen("#begleiter .bg-vorschlag")
        ende = time.time() + 20
        while time.time() < ende and not self.anfragen:
            time.sleep(0.2)
        self.assertTrue(self.anfragen, "keine Anfrage")
        self.assertIn("CC1", self.anfragen[-1].split("Stand im Projektweg:")[1])         # die Stelle geht mit
        self.warten("document.querySelector('#begleiter .bg-verlauf').innerText.includes('M1 zuerst')", 10)

    def test_stelle_aus_langer_karte(self):
        """Bild L6485: textContent klebte „F5478“ und „von CCamwTL“ zusammen – die Nummer der Frage fehlte in der Stelle."""
        self.groesse("pc")
        self.oeffnen("fuerdich", "document.querySelector('#bg-icon')")
        self.tab.js("(k => { k.innerHTML = '<span>F12</span><span>von TL</span><span>beantwortet 07.12.</span><b>' + 'Lange Frage '.repeat(8) + '</b>';"
                    " document.querySelector('#inhalt').append(k); k.querySelector('b').click(); return true; })(document.createElement('div'))")
        self.auf()
        self.assertIn("F12", self.tab.js("document.querySelector('#begleiter .bg-ort').textContent"))
        self.assertIn("F12", self.tab.js("document.querySelector('#begleiter .bg-vorschlag').textContent"))

    def test_projektweg_angebot_und_nummer_ist_knopf(self):
        self.groesse("pc")
        self.oeffnen("projektweg", "document.querySelector('#bg-icon')")
        self.auf()
        self.assertTrue(self.tab.js("document.querySelector('#begleiter .bg-vorschlaege').innerText.includes('Meilenstein für Meilenstein')"))
        self.assertTrue(self.tab.js("document.querySelector('#begleiter .bg-stand').innerText.includes('Grobplan')"))
        self.assertNotIn("null", self.tab.js("document.querySelector('#begleiter').innerText"))   # Bild L6483: leere Teile nicht als Text
        self.tab.js("(i => { i.value = '1'; i.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true })); return true; })"
                    "(document.querySelector('#begleiter .bg-eingabe'))")
        ende = time.time() + 20
        while time.time() < ende and not self.anfragen:
            time.sleep(0.2)
        self.assertTrue(self.anfragen and "Meilenstein für Meilenstein" in self.anfragen[-1], self.anfragen)

    def test_wunsch_aufnehmen_an_den_lead(self):
        self.groesse("pc")
        self.oeffnen("wissen", "document.querySelector('#bg-icon')")
        self.auf()
        self.tippen("#begleiter .bg-wunsch-knopf")
        self.warten("document.querySelector('#begleiter .bg-wunsch textarea')")
        self.assertIn("TL", self.tab.js("document.querySelector('#begleiter .bg-wunsch').textContent"))   # sagt, wohin es geht
        self.tab.js("document.querySelector('#begleiter .bg-wunsch textarea').value = 'Themen nach Datum sortieren'; true")
        self.tippen("#begleiter .bg-wunsch-senden")
        self.warten("document.querySelector('#begleiter .bg-wunsch-fertig')", 10)
        n = an(self.con, self.pid, "TL")[-1]
        self.assertIn("„Themen nach Datum sortieren“", n["text"])
        self.assertIn("Wissen", n["text"])

    def test_bilder(self):
        self.ueberall("start", "a2596-begleiter-icon", bereit="document.querySelector('#bg-icon')")
        self.ueberall("projektweg", "a2596-begleiter-projektweg", bereit="document.querySelector('#bg-icon')",
                      tun="bgOeffnen()", danach=AUF + " && document.querySelector('#begleiter .bg-vorschlag')")


if __name__ == "__main__":
    unittest.main()
