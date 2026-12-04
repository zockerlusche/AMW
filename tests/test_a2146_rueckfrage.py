"""A2146 (Rest aus A2117): Rückfragen beim Freigeben und Abnehmen sind ein Dialog der Seite statt confirm/prompt – Esc, ✕ und Klick
daneben brechen ab, die Haupthandlung hat den Fokus, am Handy volle Breite. Ein Doppelklick bei Themen-Ja und bei einer Antwort auf
eine Frage schickt einmal. Kommt beim Nachschicken ein Zeichen aus einer neueren Version, bleibt „Neu laden“ stehen. PC und Handy."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import glob
import os
import re
import time
import unittest
from unittest import mock

from amw import db, kern, themen
from tests import test_a2117_klick as k17
from tests import test_urteil_seite as urt
from tests import test_veroeffentlichung_seite as ver
from tests.rundgang import Rundgang

SKRIPT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "amw", "workbench", "skript")
# die Rückfragen auf Freigabe- und Abnahme-Wegen (Textschlüssel)
FRAGEN = ("ab_frage", "ua_frage", "ua_zurueck_frage", "pjw_wartet_frage", "pjw_trotzdem_frage", "pm_start_frage", "th2_tor_frage")
ZAEHLEN = ("window.__post = []; window.__fetch = window.fetch; window.fetch = (u, o) => { if (o && o.method === 'POST') window.__post.push(String(u));"
           " return window.__fetch(u, o); }")
OFFEN = "document.querySelectorAll('.rueckfrage-hg').length"
# wie ZAEHLEN, nur kommt jede Antwort auf ein POST erst nach 1,5 s – so liegt ein zweiter Klick sicher in der laufenden Anfrage
LANGSAM = ("window.__post = []; window.__fetch = window.fetch; window.fetch = (u, o) => { if (o && o.method === 'POST') {"
           " window.__post.push(String(u)); return new Promise(r => setTimeout(r, 1500)).then(() => window.__fetch(u, o)); }"
           " return window.__fetch(u, o); }")


class Quelle(unittest.TestCase):
    def test_kein_confirm_und_kein_prompt_auf_freigabe_wegen(self):
        gefunden = {k: 0 for k in FRAGEN}
        for datei in glob.glob(os.path.join(SKRIPT, "*.js")):
            with open(datei, encoding="utf-8") as f:
                for nr, zeile in enumerate(f, 1):
                    for k in FRAGEN:
                        if f'"{k}"' in zeile:
                            self.assertFalse(re.search(r"\b(confirm|prompt)\(", zeile), f"{os.path.basename(datei)}:{nr} {k}")
                            gefunden[k] += "rueckfrage(" in zeile
        self.assertTrue(all(gefunden.values()), gefunden)


def posts(test, teil):
    return [u for u in test.tab.js("window.__post") if teil in u]


class Abnahme(Rundgang):
    """„Abnehmen“ eines fertigen Meilensteins im Projektweg › Abschluss (A2389, vorher „Für dich“): die Rückfrage als Dialog."""
    daten = ver.Abnahme.daten
    ZEILE = ver.Abnahme.ZEILE
    BEREIT, ABSCHLUSS, auf_abschluss = ver.Abnahme.BEREIT, ver.Abnahme.ABSCHLUSS, ver.Abnahme.auf_abschluss   # A2389
    KNOPF = ZEILE + ".querySelector('button')"

    def auf(self, g="pc"):
        self.groesse(g)
        self.auf_abschluss()                                                  # A2389: Projektweg › Abschluss
        self.tab.js(ZAEHLEN)

    def test_esc_kreuz_und_daneben_brechen_ab_ja_schickt_einmal(self):
        self.auf()
        for abbrechen in ("window.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }))",
                          "document.querySelector('.rueckfrage-hg .dialog-zu').click()",
                          "document.querySelector('.rueckfrage-hg').click()",
                          "document.querySelector('.rueckfrage-hg .knopf.still').click()"):
            with self.subTest(abbrechen=abbrechen):
                self.tab.js(self.KNOPF + ".click()")
                self.warten("document.querySelector('.rueckfrage-hg .dialog-zu')")
                self.assertIn("Danach veröffentlicht die AMW", self.tab.js("document.querySelector('.rueckfrage-text').textContent"))
                self.assertTrue(self.tab.js("document.activeElement === document.querySelector('.rueckfrage .knopf.haupt')"))   # Fokus: die Handlung
                self.assertEqual(self.tab.js("document.querySelector('.rueckfrage .knopf.haupt').textContent"), "Abnehmen")
                self.tab.js(abbrechen)
                self.warten("!document.querySelector('.rueckfrage-hg')")
                self.assertEqual(posts(self, "abnehmen"), [])
                self.assertFalse(self.tab.js(self.KNOPF + ".disabled"))
                self.assertTrue(self.tab.js(f"document.activeElement === {self.KNOPF}"))            # der Fokus ist wieder beim Knopf, der fragte
        self.tab.js(f"const b = {self.KNOPF}; b.click(); b.click()")                       # Doppelklick: eine Rückfrage
        self.assertEqual(self.tab.js(OFFEN), 1)
        self.rueckfrage(True)
        self.warten("window.__post.length")
        self.assertEqual(len(posts(self, "/api/bogen/abnehmen")), 1)

    def test_handy_volle_breite_und_bilder(self):
        for g in ("pc", "handy"):
            for t in ("hell", "dunkel"):
                self.auf(g)
                self.thema(t)
                self.tab.js(self.KNOPF + ".click()")
                self.warten("document.querySelector('.rueckfrage .knopf.haupt')")
                if g == "handy":
                    self.assertGreaterEqual(self.tab.js("document.querySelector('.rueckfrage').getBoundingClientRect().width"),
                                            self.tab.js("innerWidth") - 20)
                self.assertEqual(self.pruefen("a2146-rueckfrage", g, t), [], f"{g} {t}")
                self.rueckfrage(False)


class Zurueck(Rundgang):
    """„Zurück“ bei einer Aufgabe, die an einem Urteil hängt: der Grund im Dialog statt prompt (A2389: im Paket-Fenster)."""
    aid: int
    daten = urt.UrteilSeite.daten
    zeile = urt.UrteilSeite.zeile
    BEREIT, fenster = urt.UrteilSeite.BEREIT, urt.UrteilSeite.fenster                  # A2389

    def knopf(self, text):
        return f"[...{self.zeile()}.querySelectorAll('button')].find(b => b.textContent === {text!r})"

    def test_grund_im_dialog_leer_geht_nicht_enter_schickt(self):
        self.fenster()                                                                            # A2389: Paket-Fenster
        self.tab.js(ZAEHLEN)
        self.tab.js(self.knopf("Zurück") + ".click()")
        self.warten("document.querySelector('.rueckfrage input')")
        self.assertTrue(self.tab.js("document.activeElement === document.querySelector('.rueckfrage input')"))
        self.assertTrue(self.tab.js("document.querySelector('.rueckfrage .knopf.haupt').disabled"))          # ohne Grund nicht
        self.tab.js("const f = document.querySelector('.rueckfrage input'); f.value = 'Die Quellen fehlen'; f.dispatchEvent(new Event('input'));"
                    " f.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true }))")
        self.warten("!document.querySelector('.rueckfrage-hg') && window.__post.length")
        self.assertEqual(len(posts(self, "/api/aufgabe/abnehmen")), 1)
        self.con.commit()
        self.assertNotEqual(self.con.execute("SELECT status FROM aufgabe WHERE id = ?", (self.aid,)).fetchone()[0], "fertig")

    def test_ja_doppelklick_schickt_einmal(self):
        self.fenster()                                                                            # A2389: Paket-Fenster
        self.tab.js(ZAEHLEN)
        self.tab.js(f"const b = {self.knopf('Ja')}; b.click(); b.click()")
        self.assertEqual(self.tab.js(OFFEN), 1)
        self.rueckfrage(True)
        self.warten("window.__post.length")
        self.assertEqual(len(posts(self, "/api/aufgabe/abnehmen")), 1)
        ende = time.time() + 8                                                                    # gesendet heißt noch nicht verarbeitet
        while time.time() < ende and self.con.execute("SELECT status FROM aufgabe WHERE id = ?", (self.aid,)).fetchone()[0] != "fertig":
            self.con.commit()
            time.sleep(0.2)
        self.assertEqual(self.con.execute("SELECT status FROM aufgabe WHERE id = ?", (self.aid,)).fetchone()[0], "fertig")
        self.assertEqual(len(posts(self, "/api/aufgabe/abnehmen")), 1)


class Einmal(Rundgang):
    """Themen-Ja und Antwort auf eine Frage: ein Doppelklick schickt einmal."""

    def daten(self):
        kern.agent_neu(self.con, self.pid, "CC1")
        self.tid = themen.neu(self.con, self.pid, "TL", "Marktlage", pfleger="CC1")
        themen.pflegen(self.con, self.pid, "CC1", self.tid, "Wer baut so etwas schon?")
        self.fid = kern.frage_neu(self.con, self.pid, "CC1", "entwickler", "Welche Farbe?", [("A", "blau"), ("B", "grün")], "A", "weil",
                                  pruefen=False)
        with db.schreiben(self.con):
            self.con.execute("UPDATE frage SET an = 'entwickler' WHERE id = ?", (self.fid,))

    def frage_auf(self):
        """A2113: Fragen beantwortet man in „Für dich“ im Leitstand – die Zeile aufklappen, dann steht die Karte da."""
        self.oeffnen("fuerdich", f"document.querySelector('#fuer-dich .fd-zeile[data-id=F{self.fid}]')")
        self.tippen(f"#fuer-dich .fd-zeile[data-id=F{self.fid}]")
        self.warten("document.querySelector('#fuer-dich .karte.frage .optionen button')")

    def test_themen_ja_doppelklick(self):
        self.oeffnen("themen", "document.querySelector('.th-liste .th-zeile')")
        self.tab.js(f"zustand.themaOffen = {self.tid}; zeige('themen', true)")
        self.warten("document.querySelector('.th-knoepfe button[data-h=freigeben]')")
        self.tab.js(ZAEHLEN)
        self.tab.js("const b = document.querySelector('.th-knoepfe button[data-h=freigeben]'); b.click(); b.click()")
        if self.tab.js(OFFEN):                                                                    # schließt es den Schritt Konzept: eine Rückfrage
            self.assertEqual(self.tab.js(OFFEN), 1)
            self.rueckfrage(True)
        self.warten("window.__post.length")
        self.warten(f"document.querySelector('.th-zeile[data-th=\"{self.tid}\"] .th-status.frei')")
        self.assertEqual(len(posts(self, "/api/thema/freigeben")), 1)

    def test_antwort_doppelklick(self):
        self.frage_auf()
        self.tab.js(ZAEHLEN)
        n = self.tab.js("document.querySelectorAll('.karte.frage:not(.weg)').length")             # die Grund-Frage „Erste Frage?“ bleibt offen
        self.tab.js("const b = document.querySelector('.karte.frage .optionen button'); b.click(); b.click()")
        self.warten("window.__post.length")
        self.warten(f"document.querySelectorAll('.karte.frage:not(.weg)').length === {n - 1}")
        self.assertEqual(len(posts(self, f"/api/frage/{self.fid}/antwort")), 1)

    def test_antwort_dann_parken_geht_nur_eins(self):
        """Erst eine Antwort, dann „Parken“, solange die Antwort noch unterwegs ist: je Frage geht eins zur Zeit hinaus (Sperre je Frage,
        nicht je Knopf – zwei Optionen sperren sich schon über den Knopf)."""
        self.frage_auf()
        self.tab.js(LANGSAM)
        self.tab.js("const k = document.querySelectorAll('.karte.frage')[0]; k.querySelector('.optionen button').click();"
                    " [...k.querySelectorAll('button')].find(b => b.textContent === t('f_parken')).click()")
        self.warten("window.__post.length")
        time.sleep(2.5)
        self.assertEqual([u.split("?")[0].rsplit("/", 1)[-1] for u in self.tab.js("window.__post")], ["antwort"])

    def test_nach_der_rueckfrage_bleibt_die_karte_gesperrt(self):
        """Eine Rückfrage lässt die Karte stehen – ihre Knöpfe bleiben aus, auch nach dem Freigeben der Sperre (bleibtAus)."""
        self.frage_auf()
        self.tab.js(ZAEHLEN)
        # Lokal zeichnet die Seite nach ~1 s neu (frische Karte „wartet auf …“) – online oder bei langsamer Antwort nicht. Genau dann zählt
        # bleibtAus; deshalb hier kein Neuzeichnen (Messung L4054).
        self.tab.js("window.zeige = () => Promise.resolve()")
        self.tab.js("const k = document.querySelectorAll('.karte.frage')[0]; const n = k.querySelector('textarea'); n.value = 'Was heißt grün genau?';"
                    " [...k.querySelectorAll('button')].find(b => b.textContent === t('rueckfrage')).click()")
        self.warten("window.__post.length")
        self.warten("document.querySelectorAll('.karte.frage')[0].querySelector('.rueckmeldung').textContent === t('rueckfrage_gesendet')")
        time.sleep(2.5)                                                                           # einmalTun gibt nach 1,5 s frei
        self.assertTrue(self.tab.js("[...document.querySelectorAll('.karte.frage')[0].querySelectorAll('button')].every(b => b.disabled)"))

    def test_rueckfrage_bleibt_gesperrt_auch_nach_dem_neuzeichnen(self):
        """A2165: Die Sperre hängt an der Frage – nach dem Neuzeichnen bleiben die Knöpfe aus, solange die Rückfrage beim Fragesteller liegt;
        antwortet er, ist die Karte wieder frei."""
        self.frage_auf()                                                                  # A2113: Fragen stehen in „Für dich“
        karte = f"[...document.querySelectorAll('.karte.frage')].find(k => k.querySelector('.ref')?.textContent === 'F{self.fid}')"
        self.tab.js(f"const k = {karte}; k.querySelector('textarea').value = 'Was heißt grün genau?';"
                    " [...k.querySelectorAll('button')].find(b => b.textContent === t('rueckfrage')).click()")
        self.warten(f"{karte}.querySelector('.rueckmeldung').textContent === t('rueckfrage_gesendet')")
        self.tab.js("void zeige('fuerdich', true)")                                                # neu gezeichnet: frische Karte
        self.warten(f"{karte} && {karte}.querySelector('.rueckmeldung').textContent === t('rueckfrage_gesendet')")
        self.assertTrue(self.tab.js(f"[...{karte}.querySelectorAll('.aktionen button:not([data-h=parken]), .optionen button')].every(b => b.disabled)"))
        self.warten(f"!{karte}.querySelector('button[data-h=parken]').disabled")                # Lead #34421: Parken geht (nach der 1,5-s-Sperre)
        nid = self.con.execute("SELECT nachricht_id FROM frage_verlauf WHERE frage_id = ? AND art = 'rueckfrage' ORDER BY id DESC",
                               (self.fid,)).fetchone()[0]
        kern.posten(self.con, self.pid, "CC1", kern.ENTWICKLER, "antwort", "grün wie Gras", antwort_auf=nid)   # der Fragesteller antwortet
        self.tab.js("void zeige('fuerdich', true)")
        self.warten(f"{karte} && [...{karte}.querySelectorAll('.optionen button')].every(b => !b.disabled)")

    def test_waehrend_der_rueckfrage_parken_ja_option_nein(self):
        """Lead #34421: Liegt die Rückfrage beim Fragesteller, lässt sich die Frage parken; Option und Anhängen bleiben aus."""
        self.frage_auf()                                                                  # A2113: Fragen stehen in „Für dich“
        karte = f"[...document.querySelectorAll('.karte.frage')].find(k => k.querySelector('.ref')?.textContent === 'F{self.fid}')"
        self.tab.js(f"const k = {karte}; k.querySelector('textarea').value = 'Welches Grün?';"
                    " [...k.querySelectorAll('button')].find(b => b.textContent === t('rueckfrage')).click()")
        self.warten(f"{karte}.querySelector('.rueckmeldung').textContent === t('rueckfrage_gesendet')")
        self.tab.js("void zeige('fuerdich', true)")
        self.warten(f"{karte} && !{karte}.querySelector('button[data-h=parken]').disabled")
        self.assertTrue(self.tab.js(f"[...{karte}.querySelectorAll('.optionen button')].every(b => b.disabled)"))
        self.assertTrue(self.tab.js(f"[...{karte}.querySelectorAll('.aktionen button')].find(b => b.textContent === t('dk_anhaengen')).disabled"))
        self.warten(f"!einmalLaeuft.has('frage/{self.fid}')")                     # die Doppelklick-Sperre der Rückfrage (1,5 s) ist frei
        self.tab.js(f"{karte}.querySelector('button[data-h=parken]').click()")
        self.warten(f"!{karte} || {karte}.classList.contains('weg')")
        self.con.commit()
        self.assertTrue(self.con.execute("SELECT geparkt_utc FROM frage WHERE id = ?", (self.fid,)).fetchone()[0])

    def test_themen_ja_neu_gezeichnet_zaehlt_einmal(self):
        """Das Ja zu einem Thema, die Seite zeichnet neu, solange es unterwegs ist: der neue Knopf schickt es nicht noch einmal."""
        self.oeffnen("themen", "document.querySelector('.th-liste .th-zeile')")
        self.tab.js(f"zustand.themaOffen = {self.tid}; zeige('themen', true)")
        self.warten("document.querySelector('.th-knoepfe button[data-h=freigeben]')")
        self.tab.js(LANGSAM)
        self.tab.js("const b = document.querySelector('.th-knoepfe button[data-h=freigeben]'); b.dataset.alt = '1'; b.click()")
        if self.tab.js(OFFEN):
            self.rueckfrage(True)
        self.tab.js("zeige('themen', true)")
        self.warten("document.querySelector('.th-knoepfe button[data-h=freigeben]:not([data-alt])')")
        self.tab.js("document.querySelector('.th-knoepfe button[data-h=freigeben]:not([data-alt])').click()")
        time.sleep(0.3)
        if self.tab.js(OFFEN):                                                                    # schließt den Schritt: auch hier ja sagen
            self.rueckfrage(True)
        time.sleep(2.5)
        self.assertEqual(len(posts(self, "/api/thema/freigeben")), 1)

    def test_antwort_bei_fehler_satz_und_knopf_wieder_da(self):
        self.frage_auf()
        self.tab.js("window.__fetch = window.fetch; window.fetch = (u, o) => o && o.method === 'POST' ? Promise.reject(new TypeError('Failed to fetch')) : window.__fetch(u, o)")
        self.tab.js("document.querySelector('.karte.frage .optionen button').click()")
        self.warten("document.querySelector('.toast')")
        self.assertNotIn("fetch", self.tab.js("document.querySelector('.toast').textContent"))
        self.assertFalse(self.tab.js("document.querySelector('.karte.frage .optionen button').disabled"))


class Version(Rundgang):
    """Beim Nachschicken kommt das neue Zeichen von einem Dienst mit neuerer Version: die Leiste „Neu laden“ bleibt stehen."""
    daten = k17.Klick.daten
    neu_starten = k17.Klick.neu_starten
    seite = k17.Klick.seite

    def test_neuere_version_leiste_bleibt(self):
        self.seite("pc", "hell")
        p = mock.patch("amw.__version__", "9.9.9")
        p.start()
        self.addCleanup(p.stop)
        self.neu_starten()
        self.tab.js(k17.KNOPF + ".click()")
        self.warten(k17.ZULETZT)
        self.assertTrue(self.tab.js("!!document.getElementById('neu-laden')"))
        self.tab.js("kopfAktualisieren()")                                                      # der Takt holt den Kopf neu
        self.stabil("document.getElementById('neu-laden')", ruhe=1.5)


if __name__ == "__main__":
    unittest.main()
