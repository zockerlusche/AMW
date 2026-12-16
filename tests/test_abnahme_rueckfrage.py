"""A2894 (Marcel 12.12. 14:03, TL #47178, TH200 Station 4): M27 wurde per Klick „Abnehmen“ fertig, ohne dass Marcel abnehmen wollte
(vermutlich ein Fehlklick bei verzögerter Seite). (1) Der Knopf auf der Abschluss-Karte heißt eindeutig „Meilenstein abnehmen (fertig)“
(„Trotz Vorbehalt abnehmen (fertig)“) und fragt vor dem Auslösen zurück: Titel des Meilensteins, „wird danach veröffentlicht“, Abnehmen
oder Abbrechen – Abbrechen ändert nichts. (2) „Abnahme zurücknehmen“ nur für den Menschen: fertig → aktiv mit Pflicht-Grund und Ereignis
bogen_abnahme_zurueck (wer, wann, Grund) – als Knopf in Schritt 5 (seit A2942, TH200 H13: nur im Seitenfenster des abgenommenen
Meilensteins unter ⋯, nur am PC) und als Befehl „amw bogen zuruecknehmen M<n> --grund …“ (nur der Mensch im eigenen Terminal). Eine schon
erfolgte Veröffentlichung bleibt. A2942 (TH200 H3): kein „Trotz Vorbehalt abnehmen“ mehr."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import contextlib
import io
import json
import os
import time
from unittest import mock

from amw import abschluss, abschlusslage, aktionen, cli, db, kern, planansicht, planautomatik, planung, themen
from tests import gleich_schalter
from tests import mit_thema
from tests import test_a2029_abschluss as a2029
from tests.rundgang import Rundgang

GRUND = "Fehlklick – ich habe nichts abgenommen"


def abgenommen_setzen(con, pid, bid):
    """Wie nach dem Abschluss-Ja des Menschen: fertig, Freigabe „abschluss“ an."""
    planung.bogen_status(con, pid, kern.ENTWICKLER, bid, "fertig", erzwingen=True, automatik=True)
    with db.schreiben(con):
        db.einfuegen(con, "plan_ereignis", projekt_id=pid, zeit_utc=db.jetzt(), von=kern.ENTWICKLER, art=planansicht.FREI, bogen_id=bid,
                     text=json.dumps({"bogen": bid, "art": "abschluss", "an": True}))


class Zuruecknehmen(a2029.Grund):
    def setUp(self):
        super().setUp()
        gleich_schalter.alt(self.con, self.pid, "buendel_ausliefern", "versionen")   # A3021: Test des alten Wegs
        abgenommen_setzen(self.con, self.pid, self.m)
        self.nr = self.con.execute("SELECT nr FROM bogen WHERE id = ?", (self.m,)).fetchone()[0]

    def bogen(self):
        return self.con.execute("SELECT * FROM bogen WHERE id = ?", (self.m,)).fetchone()

    def ereignisse(self):
        return self.con.execute("SELECT * FROM plan_ereignis WHERE bogen_id = ? AND art = 'bogen_abnahme_zurueck' ORDER BY id",
                                (self.m,)).fetchall()

    def amw(self, *args, von="Entwickler", sitzung=False):
        aus = io.StringIO()
        env = {"AMW_AGENT": "", "CLAUDECODE": "1" if sitzung else "", "CLAUDE_CODE_MESSAGING_SOCKET": ""}
        with mock.patch.dict(os.environ, env), contextlib.redirect_stdout(aus), contextlib.redirect_stderr(aus):
            rc = cli.main(["--projekt", "P", "--von", von, *args])
        return rc, aus.getvalue()

    def test_mensch_mit_grund_setzt_aktiv_und_schreibt_ereignis(self):
        planansicht.abnahme_zuruecknehmen(self.con, self.pid, kern.ENTWICKLER, self.m, GRUND)
        b = self.bogen()
        self.assertEqual((b["status"], b["fertig_utc"]), ("aktiv", None))
        e = self.ereignisse()
        self.assertEqual(len(e), 1)
        self.assertEqual(e[0]["von"], kern.ENTWICKLER)                                            # wer
        self.assertTrue(e[0]["zeit_utc"])                                                         # wann
        self.assertEqual(json.loads(e[0]["text"])["grund"], GRUND)                                # Grund
        self.assertFalse(planansicht._zustaende(self.con, self.pid)[(self.m, "abschluss")]["an"])   # das Abschluss-Ja gilt nicht mehr

    def test_nur_der_mensch(self):
        for von in ("TL", "CC1"):
            with self.assertRaises(kern.AmwFehler):
                planansicht.abnahme_zuruecknehmen(self.con, self.pid, von, self.m, GRUND)
        self.assertEqual(self.bogen()["status"], "fertig")
        self.assertEqual(self.ereignisse(), [])

    def test_nur_mit_grund(self):
        for grund in (None, "", "   "):
            with self.assertRaises(kern.AmwFehler):
                planansicht.abnahme_zuruecknehmen(self.con, self.pid, kern.ENTWICKLER, self.m, grund)
        self.assertEqual(self.bogen()["status"], "fertig")
        self.assertEqual(self.ereignisse(), [])

    def test_nur_ein_fertiger_meilenstein(self):
        planansicht.abnahme_zuruecknehmen(self.con, self.pid, kern.ENTWICKLER, self.m, GRUND)
        with self.assertRaises(kern.AmwFehler):                                                   # schon aktiv: nichts zurückzunehmen
            planansicht.abnahme_zuruecknehmen(self.con, self.pid, kern.ENTWICKLER, self.m, GRUND)
        self.assertEqual(len(self.ereignisse()), 1)

    def test_befehl_nur_der_mensch_im_terminal(self):
        rc, text = self.amw("bogen", "zuruecknehmen", f"M{self.nr}", "--grund", GRUND, von="TL")
        self.assertNotEqual(rc, 0, text)
        rc, text = self.amw("bogen", "zuruecknehmen", f"M{self.nr}", "--grund", GRUND, sitzung=True)   # „--von Entwickler“ aus einer Agenten-Sitzung
        self.assertNotEqual(rc, 0, text)
        rc, text = self.amw("bogen", "zuruecknehmen", f"M{self.nr}")                                   # ohne Grund
        self.assertNotEqual(rc, 0, text)
        self.assertEqual(self.bogen()["status"], "fertig")
        rc, text = self.amw("bogen", "zuruecknehmen", f"M{self.nr}", "--grund", GRUND)
        self.assertEqual(rc, 0, text)
        self.assertEqual(self.bogen()["status"], "aktiv")
        self.assertEqual(len(self.ereignisse()), 1)

    def test_seite_nur_am_pc(self):
        weg = "/api/projektweg/abnahme-zuruecknehmen"
        with self.assertRaises(aktionen.Ungueltig):
            aktionen.ausfuehren(self.con, self.pid, weg, {"bogen": self.m, "grund": GRUND}, kanal="netz")
        with self.assertRaises(aktionen.Ungueltig):
            aktionen.ausfuehren(self.con, self.pid, weg, {"bogen": self.m, "grund": " "})
        self.assertEqual(self.bogen()["status"], "fertig")
        aktionen.ausfuehren(self.con, self.pid, weg, {"bogen": self.m, "grund": GRUND})
        self.assertEqual(self.bogen()["status"], "aktiv")


class _Karte(Rundgang):
    """Ein Meilenstein, bereit zur Abnahme durch den Menschen – ohne Vorbehalt (VORBEHALT False) oder mit einem."""
    VORBEHALT = False

    def daten(self):
        gleich_schalter.alt(self.con, self.pid, "buendel_ausliefern", "versionen")   # A3021: Test des alten Wegs
        kern.agent_neu(self.con, self.pid, "CC1")
        gleich_schalter.setzen(self.con, self.pid, veroeffentlichen='meilenstein')
        kern.projekt_einstellen(self.con, self.pid, 'TL', plan_automatik='an')
        t1, t2 = (themen.neu(self.con, self.pid, "TL", n, pfleger="CC1") for n in ("Anmeldung", "Sicherung"))
        for t in (t1, t2):
            themen.pflegen(self.con, self.pid, "CC1", t, "Konzept")
            themen.freigeben(self.con, self.pid, kern.ENTWICKLER, t)
        m = self.m = mit_thema.bogen_neu(self.con, self.pid, "TL", "Anmelden", ziel=f"TH{t1} Anmeldung, TH{t2} Sicherung", abnahme="Vorführung beim Menschen")
        for titel, th in (("Login", t1), ("Nachtsicherung", t2)):
            aid = planung.schritt_setzen(self.con, self.pid, "TL", titel=titel, bogen_id=m, agent="CC1")
            themen.verweise_setzen(self.con, self.pid, "TL", aid, [th])
        planung.bogen_status(self.con, self.pid, kern.ENTWICKLER, m, "aktiv")
        with db.schreiben(self.con):
            self.con.execute("UPDATE aufgabe SET status = 'fertig', beleg = 'abc1234', fertig_utc = ? WHERE bogen_id = ?", (db.jetzt(), m))
        with mock.patch.object(abschluss, "vor_bereit", return_value="melden"), mock.patch.object(abschlusslage, "nur_lead", return_value=False):
            b = self.con.execute("SELECT * FROM bogen WHERE id = ?", (m,)).fetchone()
            pak = [{"paket": i, "titel": ti, "quelle": "commit", "befund": "ok", "grund": None, "sha": sha, "dateien": da, "mehr": False,
                    "commits": [], "themen": [th]}
                   for i, ti, sha, da, th in ((1, "Login", "a" * 40, ["app/login.py"], t1), (2, "Nachtsicherung", "b" * 40, ["app/sicherung.py"], t2))]
            u = {"themen": [{"thema": f"TH{t1}", "erfuellt": True, "beleg": "app/login.py, Funktion login"},
                            {"thema": f"TH{t2}", "erfuellt": True, "beleg": "app/sicherung.py, Funktion nachts"}],
                 "ziel": {"erfuellt": True, "beleg": "Anmeldung und Sicherung sind für die Vorführung da"},
                 "vorbehalte": ["Der Ausfall des Firmenkontos ließ sich am Code nicht prüfen"] if self.VORBEHALT else [],
                 "vorfuehrung": ["Seite öffnen", "anmelden"]}
            abschluss.eintragen(self.con, self.pid, m, abschlusslage.stand(self.con, b), {"befehl": "python -m unittest", "rc": 0, "lauf": 7},
                                json.dumps(u), bef={"zweig": "main", "sha": "c" * 40, "pakete": pak, "code": {"dateien": 2, "bytes": 10, "weg": 0}})
            planautomatik.meilenstein_projekt(self.con, self.pid)

    def auf(self):
        self.oeffnen("projektweg", "document.querySelector('.pjw-schritt')")
        self.tab.js("zustand.pwSicht = 4; zustand.pwOffen = true; zeige('projektweg', true)")
        self.warten("document.querySelector('.sa-karte')")

    def knopf(self, schluessel):
        return f"[...document.querySelectorAll('.pjw-ansicht button')].find(b => b.textContent === t('{schluessel}'))"

    def status(self):
        return self.con.execute("SELECT status FROM bogen WHERE id = ?", (self.m,)).fetchone()[0]

    def warten_status(self, soll):
        ende = time.time() + 8
        while time.time() < ende and self.status() != soll:
            time.sleep(0.2)
        self.assertEqual(self.status(), soll)


class Abnehmen(_Karte):
    def test_knopf_heisst_eindeutig_und_fragt_zurueck(self):
        self.auf()
        k = self.knopf("pjw_abnehmen_m")
        self.assertTrue(self.tab.js(f"!!{k}"))
        self.assertEqual(self.tab.js(f"{k}.textContent"), "Meilenstein abnehmen (fertig)")
        self.tab.js(f"{k}.click()")
        self.warten("document.querySelector('.rueckfrage-hg .knopf.haupt')")
        self.assertEqual(self.tab.js("document.querySelector('.rueckfrage-hg .knopf.haupt').textContent"), "Abnehmen")
        self.assertEqual(self.tab.js("document.querySelector('.rueckfrage-hg .knopf.still').textContent"), "Abbrechen")
        frage = self.rueckfrage(False)                                                            # Abbrechen
        self.assertIn("Anmelden", frage)                                                         # Titel des Meilensteins
        self.assertIn("veröffentlicht", frage)
        time.sleep(0.5)
        self.assertEqual(self.status(), "aktiv")                                                 # Abbrechen ändert nichts
        self.assertFalse((planansicht._zustaende(self.con, self.pid).get((self.m, "abschluss")) or {}).get("an"))
        self.tab.js(f"{k}.click()")
        self.rueckfrage(True)
        self.warten_status("fertig")

    def test_rundgang(self):
        tun = ("zustand.pwSicht = 4; zustand.pwOffen = true; zeige('projektweg', true);"
               " (function klick() { const k = " + self.knopf("pjw_abnehmen_m") + "; if (k) k.click(); else setTimeout(klick, 100); })()")
        for g, th in (("pc", "hell"), ("pc", "dunkel"), ("handy", "hell"), ("handy", "dunkel")):
            fehler = self.besuchen("projektweg", "abnahme-rueckfrage", bereit="document.querySelector('.pjw-schritt')", tun=tun,
                                   danach="document.querySelector('.rueckfrage-hg')", g=g, t=th)
            self.assertEqual(fehler, [], f"{g} {th}")
            self.rueckfrage(False)


class OhneTrotzdem(_Karte):
    """A2942 (TH200 H3): kein „Trotzdem selbst entscheiden“ und kein „Trotz Vorbehalt abnehmen“ – auch mit Vorbehalt nicht."""
    VORBEHALT = True

    def test_kein_trotz_vorbehalt(self):
        self.auf()
        texte = self.tab.js("[...document.querySelectorAll('.sa-karte button, .sa-karte summary')].map(b => b.textContent)")
        self.assertNotIn("Trotz Vorbehalt abnehmen (fertig)", texte)
        self.assertNotIn("Trotzdem selbst entscheiden ›", texte)


class ZuruecknehmenSeite(_Karte):
    def daten(self):
        super().daten()
        gleich_schalter.alt(self.con, self.pid, "buendel_ausliefern", "versionen")   # A3021: Test des alten Wegs
        abgenommen_setzen(self.con, self.pid, self.m)

    def auf(self):
        self.oeffnen("projektweg", "document.querySelector('.pjw-schritt')")
        self.tab.js("zustand.pwSicht = 4; zustand.pwOffen = true; zeige('projektweg', true)")
        self.warten("document.querySelector('.sa-archiv')")

    def menue(self):
        return f"[...document.querySelectorAll('#pjw-fenster .pjw-sf-menue button')].find(b => b.textContent === t('pjw_zuruecknehmen'))"

    def test_knopf_in_schritt_5_mit_grund(self):
        self.auf()
        self.assertFalse(self.tab.js("!!" + self.knopf("pjw_zuruecknehmen")))                       # H13: nur im Seitenfenster
        self.tab.js("document.querySelector('.sa-archiv').open = true")
        self.assertIn("Anmelden", self.tab.js("document.querySelector('.sa-archiv').innerText"))
        self.tab.js(f"document.querySelector('.sa-archiv .sa-zeile[data-bogen=\"{self.m}\"]').click()")
        self.warten(f"!!{self.menue()}")
        k = self.menue()
        self.assertEqual(self.tab.js(f"{k}.textContent"), "Abnahme zurücknehmen")
        self.tab.js(f"{k}.click()")
        self.warten("document.querySelector('.rueckfrage-hg .knopf.haupt')")
        self.assertTrue(self.tab.js("document.querySelector('.rueckfrage-hg .knopf.haupt').disabled"))   # ohne Grund geht es nicht
        frage = self.rueckfrage(False)
        self.assertIn("Anmelden", frage)
        self.assertIn("bleibt", frage)                                                           # die Veröffentlichung bleibt
        time.sleep(0.5)
        self.assertEqual(self.status(), "fertig")                                                # Abbrechen ändert nichts
        self.warten(f"!!{k}")
        self.tab.js(f"{k}.click()")
        self.rueckfrage(True, GRUND)
        self.warten_status("aktiv")
        e = self.con.execute("SELECT von, text FROM plan_ereignis WHERE bogen_id = ? AND art = 'bogen_abnahme_zurueck'", (self.m,)).fetchone()
        self.assertEqual((e["von"], json.loads(e["text"])["grund"]), (kern.ENTWICKLER, GRUND))

    def test_rundgang(self):
        tun = ("zustand.pwSicht = 4; zustand.pwOffen = true; zeige('projektweg', true);"
               f" (function klick() {{ const k = {self.menue()};"
               f" if (k) k.click(); else {{ pwOeffne({{ art: 'sa', id: {self.m} }}); setTimeout(klick, 100); }} }})()")
        for g, th in (("pc", "hell"), ("pc", "dunkel"), ("handy", "hell"), ("handy", "dunkel")):
            fehler = self.besuchen("projektweg", "abnahme-zuruecknehmen", bereit="document.querySelector('.pjw-schritt')", tun=tun,
                                   danach="document.querySelector('.rueckfrage-hg')", g=g, t=th)
            self.assertEqual(fehler, [], f"{g} {th}")
            self.rueckfrage(False)
