"""A2520 (Marcel 12:39 über TL #41445: Abgleich Mockup D2844 v7 gegen den Bau, auf A2513/A2569; Teilung mit A2555 nach #42040):
(1) Konzept – kein Sprung auf die alte Themen-Seite („Erst alle Themen freigeben … Zu den Themen →“); Freigeben an der Zeile, Inhalt,
    Bearbeiten und Zurück im Seitenfenster.
(2) Jede Themen-Zeile sagt, wer dran ist und was als Nächstes passiert: „wartet auf Ja von TL (Lead)“ mit „Freigeben ohne Ja“
    (Rückfrage), „veraltet seit B… (Titel)“ mit „gilt trotzdem weiter“, „in Arbeit · <Pfleger>“; ein Knopf nur, wo der Mensch kann.
(3) Ein Meilenstein als Ganzes (Ziel, Themen, Pakete, Stand) im Seitenfenster an seiner Zeile.
(5) Der Begleiter auf jedem Schritt in ALLEN Projekten – auch im Bestand ohne Onboarding; die Sitzung entsteht mit dem ersten Satz.
(4) „Feinplanung nur Wartendes“ ist A2569 (#42040: nur einmal bauen)."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import unittest
from unittest import mock

from amw import db, feinplanung, grobplan, kern, onboarding_agent, planer, projektweg_seite, themen, wissen
from tests.rundgang import Rundgang
from tests.test_projektweg_seite import Grund as PwGrund, demo
from tests.test_thema_freigabe_ablauf import Grund


def pw(test, tid):
    return next(x for x in projektweg_seite.konzept(test.con, test.pid)["themen"] if x["id"] == tid)


def frueher(con, tid):
    """Fassungen und Ereignisse zurückdatieren – ein Beschluss „danach“ liegt dann sicher später (wie in A2555)."""
    with db.schreiben(con):
        con.execute("UPDATE thema_fassung SET zeit_utc = '2026-01-01T00:00:00Z' WHERE thema_id = ?", (tid,))
        con.execute("UPDATE plan_ereignis SET zeit_utc = '2026-01-01T00:00:01Z' WHERE text LIKE ?", (f'{{"thema": {tid},%',))


def lage(con, pid):
    """Drei Themen unter „co+lead“: ja (vom Co, das Ja des Leads fehlt) · pruefen (frei, danach ein Beschluss) · arbeit (beim Pfleger)."""
    da = {r[0] for r in con.execute("SELECT kennung FROM agent WHERE projekt_id = ?", (pid,))}
    for k, r in (("TL", "lead"), ("CO", None)):
        if k not in da:                                                              # Grund legt TL/CO schon an, Rundgang nicht
            kern.agent_neu(con, pid, k, rolle=r)
    kern.projekt_einstellen(con, pid, kern.ENTWICKLER, co_entwickler="CO", thema_freigabe="co+lead")
    ja = themen.neu(con, pid, "TL", "Anmeldung", pfleger="CO")
    themen.pflegen(con, pid, "CO", ja, "Fassung eins.")
    alt = themen.neu(con, pid, "TL", "Abmelden", pfleger="TL")
    themen.pflegen(con, pid, "TL", alt, "Fassung eins.")
    themen.freigeben(con, pid, kern.ENTWICKLER, alt)                                  # ohne Ja (A2555) – danach kommt ein Beschluss
    frueher(con, alt)
    bid = wissen.beschluss_neu(con, pid, "TL", "Abmelden nur nach Rückfrage", "Regel", "Entwickler", thema="Abmelden")
    arbeit = themen.neu(con, pid, "TL", "Profil", pfleger="TL")
    return ja, alt, bid, arbeit


class Daten(Grund):
    def test_2_zeile_kennt_pfleger_grund_und_handlungen(self):
        ja, alt, bid, arbeit = lage(self.con, self.pid)
        z = pw(self, ja)
        self.assertEqual((z["status"], z["pfleger"], z["ja_wer"], z["freigeben_ohne_ja"]), ("ja", "CO", [{"rolle": "lead", "wer": "TL"}], True))
        self.assertIn("zurueck", z["handlungen"])
        z = pw(self, alt)
        self.assertEqual(z["status"], "pruefen")
        self.assertTrue(z["grund"].startswith(f"B{bid}"), z["grund"])
        self.assertIn("freigeben", z["handlungen"])                                    # „gilt trotzdem weiter“ geht
        z = pw(self, arbeit)
        self.assertEqual((z["status"], z["pfleger"]), ("arbeit", "TL"))


class Begleiter(PwGrund):
    def test_5_im_bestand_entsteht_die_sitzung_mit_dem_ersten_satz(self):
        self.assertIsNone(onboarding_agent.begleiter(self.con, self.pid)["sitzung"])   # vorher nichts angelegt, nichts gekostet
        z = onboarding_agent.api(self.con, self.pid, "/api/onboarding/begleiter-anlegen", {})
        uid = self.con.execute("SELECT uid FROM projekt WHERE id = ?", (self.pid,)).fetchone()[0]
        roh = onboarding_agent.laden(z["id"])
        self.assertEqual((roh["rolle"], roh["projekt"]["uid"], roh.get("bestand"), roh.get("co_neu")), ("co", uid, True, True))
        self.assertEqual(onboarding_agent.begleiter(self.con, self.pid)["sitzung"]["id"], z["id"])
        self.assertEqual(onboarding_agent.begleiter_anlegen(self.con, self.pid)["id"], z["id"])   # bleibt dieselbe

    def test_5_erster_zug_sagt_bestehendes_projekt(self):
        z = onboarding_agent.begleiter_anlegen(self.con, self.pid)
        gesehen = []
        onboarding_agent.frage(self.con, self.pid, z["id"], "Was ist offen?", laeufer=lambda _py, _z, a: gesehen.append(a) or {"antwort": "Nichts."})
        self.assertIn("bestehende Projekt", gesehen[0])
        self.assertNotIn("ist angelegt", gesehen[0])


BAUM = ".pjw-baum"
UEBER = "[document.documentElement, document.querySelector('main#inhalt')].some(e => e && e.scrollWidth > e.clientWidth + 1)"   # wie pruefen
ZEILE = "document.querySelector('.pjw-ast[data-schritt=konzept] .pjw-zeile[data-th=\"{}\"]')"


class SeiteKonzept(Rundgang):
    def daten(self):
        for ziel in (grobplan, planer):
            p = mock.patch.object(ziel, "STARTER", lambda *a, **k: 4711)
            p.start()
            self.addCleanup(p.stop)
        self.ja, self.alt, self.bid, self.arbeit = lage(self.con, self.pid)

    def konzept_auf(self):
        self.oeffnen("projektweg", f"document.querySelector('{BAUM}') && zustand.start")
        if not self.tab.js("document.querySelector('.pjw-ast[data-schritt=konzept]').classList.contains('auf')"):
            self.tab.js("document.querySelector('.pjw-ast[data-schritt=konzept] .pjw-schritt').click(); true")
        self.warten(f"{ZEILE.format(self.ja)}")

    def status(self, tid):
        self.con.commit()                                                                # was der Server schrieb, frisch lesen
        return themen.status(self.con, themen.finden(self.con, self.pid, tid))["status"]

    def test_1_2_zeilen_sagen_wer_dran_ist_kein_sprung(self):
        for g in ("pc", "handy"):
            with self.subTest(g=g):
                self.groesse(g)
                self.konzept_auf()
                ast = "document.querySelector('.pjw-ast[data-schritt=konzept]')"
                self.assertFalse(self.tab.js(f"!!{ast}.querySelector('a[href=\"#themen\"]')"), g)          # (1) kein Sprung
                self.assertNotIn("Zu den Themen", self.tab.js(f"{ast}.textContent"))
                self.assertNotIn(self.tab.js("t('pjw_k_abschliessen')"), self.tab.js(f"{ast}.textContent"))   # noch nicht alle frei
                ja = self.tab.js(f"{ZEILE.format(self.ja)}.textContent")
                self.assertIn(self.tab.js("t('pjw_th_ja', { x: 'TL (Lead)' })"), ja)
                self.assertIn(self.tab.js("t('pjw_th_ohne_ja')"), ja)
                alt = self.tab.js(f"{ZEILE.format(self.alt)}.textContent")
                self.assertIn(f"B{self.bid} Abmelden nur nach Rückfrage", alt)
                self.assertIn(self.tab.js("t('pjw_th_gilt_weiter')"), alt)
                arbeit = self.tab.js(f"{ZEILE.format(self.arbeit)}")
                self.assertIsNotNone(arbeit)
                self.assertIn(self.tab.js("t('pjw_th_arbeit_bei', { x: 'TL' })"), self.tab.js(f"{ZEILE.format(self.arbeit)}.textContent"))
                self.assertFalse(self.tab.js(f"!!{ZEILE.format(self.arbeit)}.querySelector('button')"))       # kein Knopf, der Pfleger ist dran
                self.assertFalse(self.tab.js(UEBER), g)

    def test_2_freigeben_ohne_ja_mit_rueckfrage(self):
        self.groesse("pc")
        self.konzept_auf()
        self.tab.js(f"{ZEILE.format(self.ja)}.querySelector('.pjw-th-knopf').click(); true")
        self.assertIn("TL (Lead)", self.rueckfrage(True))
        self.warten(f"{ZEILE.format(self.ja)}?.dataset.status === 'frei'", 15)
        self.assertEqual(self.status(self.ja), "frei")

    def test_2_gilt_trotzdem_weiter(self):
        self.groesse("pc")
        self.konzept_auf()
        self.tab.js(f"{ZEILE.format(self.alt)}.querySelector('.pjw-th-knopf').click(); true")
        self.assertIn(f"B{self.bid}", self.rueckfrage(True))
        self.warten(f"{ZEILE.format(self.alt)}?.dataset.status === 'frei'", 15)
        self.assertIsNone(themen.veraltet(self.con, themen.finden(self.con, self.pid, self.alt)))

    def test_1_zurueck_im_seitenfenster(self):
        for g in ("pc", "handy"):
            with self.subTest(g=g):
                self.groesse(g)
                self.konzept_auf()
                self.tab.js(f"{ZEILE.format(self.ja)}.click(); true")
                self.warten("document.querySelector('#pjw-fenster .pjw-handlungen')")
                knoepfe = self.tab.js("[...document.querySelectorAll('#pjw-fenster .pjw-handlungen button')].map(b => b.textContent)")
                for k in ("th2_h_bearbeiten", "th2_h_zurueck"):
                    self.assertIn(self.tab.js(f"t('{k}')"), knoepfe, g)
                self.assertFalse(self.tab.js(UEBER), g)
        self.tab.js("[...document.querySelectorAll('#pjw-fenster .pjw-handlungen button')].find(b => b.textContent === t('th2_h_zurueck')).click(); true")
        self.warten("document.querySelector('#pjw-fenster #pjw-th-feld')")
        self.tab.js("document.querySelector('#pjw-th-feld').value = 'Bitte kürzer.'; true")
        self.tab.js("[...document.querySelectorAll('#pjw-fenster .pjw-handlungen button')].find(b => b.textContent === t('th2_zurueckgeben')).click(); true")
        self.warten(f"{ZEILE.format(self.ja)}?.dataset.status === 'arbeit'", 15)
        self.assertEqual(self.status(self.ja), "arbeit")


class SeiteMeilenstein(Rundgang):
    def daten(self):
        kern.agent_neu(self.con, self.pid, "CC1")
        for ziel in (grobplan, planer):
            p = mock.patch.object(ziel, "STARTER", lambda *a, **k: 4711)
            p.start()
            self.addCleanup(p.stop)
        demo(self.con, self.pid, "fein")
        self.m1 = self.con.execute("SELECT id FROM bogen WHERE projekt_id = ? AND nr = 1", (self.pid,)).fetchone()[0]
        feinplanung.plan_starten(self.con, self.pid, kern.ENTWICKLER, self.m1)
        p = mock.patch.object(onboarding_agent, "_zug_im_prozess", lambda py, z, anfrage: self.anfragen.append(anfrage) or {"antwort": "Gern."})
        p.start()
        self.addCleanup(p.stop)
        p = mock.patch.object(onboarding_agent, "_sdk_python", lambda con, pid: "python")
        p.start()
        self.addCleanup(p.stop)
        self.anfragen = []

    def test_3_meilenstein_als_ganzes_im_seitenfenster(self):
        for g in ("pc", "handy"):
            with self.subTest(g=g):
                self.groesse(g)
                self.oeffnen("projektweg", f"document.querySelector('{BAUM}') && zustand.start")
                self.tab.js("zustand.pwAuf = [3]; zustand.pwUms = %d; zeige('projektweg', true); true" % self.m1)
                self.warten(f"document.querySelector('.pjw-ums.auf[data-bogen=\"{self.m1}\"] .pjw-ms-ansehen')")
                self.tab.js(f"document.querySelector('.pjw-ums.auf[data-bogen=\"{self.m1}\"] .pjw-ms-ansehen').click(); true")
                self.warten("document.querySelector('#pjw-fenster h3')")
                self.assertTrue(self.tab.js("document.querySelector('#pjw-fenster h3').textContent.startsWith('M1 ')"), g)
                felder = self.tab.js("[...document.querySelectorAll('#pjw-fenster .pjw-felder > span')].map(s => s.textContent)")
                for k in ("pjw_ziel", "pjw_themen", "pjw_pakete_k", "pjw_status"):
                    self.assertIn(self.tab.js(f"t('{k}')"), felder, g)
                i = felder.index(self.tab.js("t('pjw_themen')"))
                self.assertIn("TH", felder[i + 1])                                        # Themen aus dem angenommenen Grobplan
                self.assertEqual(felder[felder.index(self.tab.js("t('pjw_status')")) + 1], self.tab.js("t('pjw_laeuft')"))
                self.assertFalse(self.tab.js(UEBER), g)

    def test_5_begleiter_auch_ohne_onboarding(self):
        self.groesse("pc")
        self.oeffnen("projektweg", f"document.querySelector('{BAUM}') && document.querySelector('.pjw-begleiter .pjw-bg-eingabe')")
        self.tab.js("(f => { f.value = 'Was ist offen?'; f.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter' })); })"
                    "(document.querySelector('.pjw-begleiter .pjw-bg-eingabe')); true")
        self.warten("document.querySelector('.pjw-begleiter').innerText.includes('Gern.')", 20)
        self.assertIn("bestehende Projekt", self.anfragen[0])
        self.assertIsNotNone(onboarding_agent.begleiter_sitzung(self.con, self.pid))


if __name__ == "__main__":
    unittest.main()
