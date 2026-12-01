"""A2331 (F5422 B), ersetzt durch A2351 (W2527, TH163 F7 FREIGABE-ABLAUF): bei thema_freigabe = co+lead hat der Mensch den Knopf
„Freigeben“ erst nach dem Ja des Prüfers, der nicht Autor der Fassung ist – vorher steht „wartet auf Ja: Lead“ (die Freigabe trotz
fehlendem Ja aus A2331 entfällt). Den Knopf gibt es auf der Themen-Seite und im Projektweg › Konzept (F5422 B bleibt).
Nachgestellt wie TH177 F8 am 01.12.: Pfleger und Autor ist der Co-Entwickler; freigegebene Fassung, zwei neue Fassungen, beide mit
Einwänden des Gegenlesers, die zweite Runde beantwortet; danach das Ja des Leads – dann zeigt die Seite „Freigeben“."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import json

from amw import db, gegenlesen, kern, themen
from tests.rundgang import Rundgang
from tests.test_aktualisieren import Grund

KNOPF = "document.querySelector('.th-knoepfe button[data-h=freigeben]')"
PW_KNOPF = "[...document.querySelectorAll('.pjw-fenster .pjw-handlungen button')].find(b => b.textContent === 'Freigeben')"
LISTE = "document.querySelector('.th-liste .th-zeile')"


def wie_th157(test):
    """Thema „Wecken“ (Pfleger TL = Lead) im Stand von TH157 vor dem Lead-Ja; dazu ein zweites, offenes Thema (das Tor bleibt offen)."""
    con, pid = test.con, test.pid
    kern.agent_neu(con, pid, "CO")
    kern.projekt_einstellen(con, pid, kern.ENTWICKLER, co_entwickler="CO", thema_freigabe="co+lead")
    tid = themen.neu(con, pid, "TL", "Wecken", pfleger="CO")                     # wie TH177: der Co schreibt
    themen.pflegen(con, pid, "CO", tid, "Die AMW weckt mit Inhalt.")
    themen.ja_geben(con, pid, "TL", tid)                                           # A2351: erst das Ja des Leads (Prüfer) …
    themen.freigeben(con, pid, kern.ENTWICKLER, tid)                                # … dann Fassung 1 freigegeben (wie F7 am 26.11.)
    for text, einw in (("Die AMW weckt mit Inhalt; kein Loop.", "- Z. 2 gegen B1."),
                       ("Die AMW weckt mit Inhalt; kein Loop, nur der Dienst zählt die Zeit.", "- Z. 3 gegen B1 (Stufen).")):
        nr = themen.pflegen(con, pid, "CO", tid, text)
        with db.schreiben(con):
            db.einfuegen(con, "plan_ereignis", projekt_id=pid, zeit_utc=db.jetzt(), von="AMW", art=gegenlesen.ANGESTOSSEN,
                         text=json.dumps({"thema": tid, "fassung": nr, "rolle": "gegenlesen", "modell": "opus"}))
        gegenlesen.abschliessen(con, pid, tid, nr, {"einwaende": einw, "usd": 0.4, "modell": "opus"}, lauf=8)
    themen.einwaende_erledigt(con, pid, "CO", tid, "Kein Blocker: die Stufen stehen in B1.")
    offen = themen.neu(con, pid, "TL", "Verteilen", pfleger="TL")
    themen.pflegen(con, pid, "TL", offen, "Ein Agent baut ein Paket.")
    return tid, nr


def pruefer_ja(con, pid, tid):
    """A2351: das Ja des Prüfers, auf das ein Thema wartet (Lead TL oder Co CO) – danach kann der Mensch freigeben."""
    s = themen.status(con, themen.finden(con, pid, tid))
    for r in s.get("ja_warten") or []:
        themen.ja_geben(con, pid, "TL" if r == "lead" else "CO", tid)


class Daten(Grund):                                                                 # ohne Browser
    def setUp(self):
        super().setUp()
        self.tid, self.nr = wie_th157(self)

    def test_erst_das_ja_des_leads_dann_der_knopf(self):
        s = themen.status(self.con, themen.finden(self.con, self.pid, self.tid))
        self.assertEqual((s["status"], s["text"], s["fassung"], s["ja_warten"], s["einwaende_offen"]),
                         ("ja", "wartet auf Ja: Lead", self.nr, ["lead"], None))
        self.assertNotIn("freigeben", themen.seite(self.con, self.pid, self.tid)["handlungen"])
        with self.assertRaisesRegex(kern.AmwFehler, "wartet auf Ja: Lead"):
            themen.freigeben(self.con, self.pid, kern.ENTWICKLER, self.tid)          # A2331 entfällt: nicht trotz fehlendem Ja
        themen.ja_geben(self.con, self.pid, "TL", self.tid)                         # Lead-Ja – das Co-Ja (Autor) braucht es nicht
        d = themen.seite(self.con, self.pid, self.tid)
        self.assertEqual((d["zustand"]["status"], d["zustand"]["ja_fehlt"]), ("dich", ["Co-Entwickler"]))
        self.assertIn("freigeben", d["handlungen"])


class Seite(Rundgang):
    def daten(self):
        self.tid, self.nr = wie_th157(self)

    def thema_oeffnen(self):
        self.oeffnen("themen", LISTE)
        self.tab.js(f"document.querySelector('.th-zeile[data-th=\"{self.tid}\"]').click()")
        self.warten("document.querySelector('.th-thema h2')?.textContent === 'Wecken'")

    def test_knopf_erst_nach_dem_ja_freigabe_klappt(self):
        self.thema_oeffnen()
        self.assertEqual(self.tab.js("document.querySelector('.th-thema .th-status').textContent"), "wartet auf Ja: Lead")
        self.assertFalse(self.tab.js(f"!!{KNOPF}"))
        self.assertNotIn("Ja fehlt", self.tab.js("document.querySelector('.th-thema').innerText"))   # kein eigener Hinweistext
        themen.ja_geben(self.con, self.pid, "TL", self.tid)
        self.thema_oeffnen()
        self.assertEqual(self.tab.js("document.querySelector('.th-thema .th-status').textContent"), "wartet auf dich")
        self.tab.js(f"{KNOPF}.click()")
        self.warten("document.querySelector('.th-thema h2')?.textContent === 'Wecken' && !document.querySelector('.th-knoepfe button[data-h=freigeben]')")
        s = themen.status(self.con, themen.finden(self.con, self.pid, self.tid))
        self.assertEqual((s["status"], s["freigegeben"]), ("frei", self.nr))

    def test_bilder(self):
        for ort, warten in (("a2351-thema-wartet-auf-ja", f"!{KNOPF}"), ("a2351-thema-knopf-nach-ja", f"!!{KNOPF}")):
            if ort.endswith("nach-ja"):
                themen.ja_geben(self.con, self.pid, "TL", self.tid)
            for g in ("pc", "handy"):
                for th in ("hell", "dunkel"):
                    tun = (f"document.querySelector('.th-zeile[data-th=\"{self.tid}\"]').click()",
                           f"document.querySelector('.th-thema h2')?.textContent === 'Wecken' && {warten}")
                    self.assertEqual(self.besuchen("themen", ort, bereit=LISTE, tun=tun[0], danach=tun[1], g=g, t=th), [], f"{ort} {g} {th}")


class Projektweg(Rundgang):
    """F5422 B: Marcel sah TH157 unter Projektweg › Konzept – dort fehlte der Knopf ganz."""
    def daten(self):
        self.tid, self.nr = wie_th157(self)
        self.leer = themen.neu(self.con, self.pid, "TL", "Ohne Fassung", pfleger="TL")     # in Arbeit: kein Knopf

    def fenster(self, tid):
        self.oeffnen("projektweg", "document.querySelector('.pjw-schritt')")
        self.tab.js("zustand.pwSicht = 0; zeige('projektweg', true)")
        self.warten(f"document.querySelector('.pjw-zeile[data-th=\"{tid}\"]')")
        self.tab.js(f"document.querySelector('.pjw-zeile[data-th=\"{tid}\"]').click()")
        self.warten(f"document.querySelector('.pjw-fenster h3')?.textContent.startsWith('TH{tid} ')")
        return self.tab.js("document.querySelector('.pjw-fenster').innerText")

    def test_knopf_im_projektweg_freigabe_klappt(self):
        text = self.fenster(self.tid)
        self.assertIn("wartet auf Ja: Lead", text)
        self.assertFalse(self.tab.js(f"!!({PW_KNOPF})"))
        self.assertNotIn("wartet auf Ja", self.fenster(self.leer))
        self.assertFalse(self.tab.js(f"!!({PW_KNOPF})"))
        themen.ja_geben(self.con, self.pid, "TL", self.tid)
        self.assertNotIn("wartet auf Ja", self.fenster(self.tid))
        self.tab.js(f"({PW_KNOPF}).click()")
        self.warten("!document.getElementById('pjw-fenster')")
        s = themen.status(self.con, themen.finden(self.con, self.pid, self.tid))
        self.assertEqual((s["status"], s["freigegeben"]), ("frei", self.nr))

    def test_letztes_thema_fragt_vorher(self):
        themen.pflegen(self.con, self.pid, "TL", self.leer, "Jetzt mit Text.")
        for tid in (themen.finden(self.con, self.pid, "Verteilen")["id"], self.leer, self.tid):   # A2351: erst das Ja des Prüfers
            pruefer_ja(self.con, self.pid, tid)
        for tid in ("Verteilen", self.leer):                                        # alle anderen frei: Wecken schließt das Konzept
            themen.freigeben(self.con, self.pid, kern.ENTWICKLER, tid)
        self.fenster(self.tid)
        self.tab.js(f"({PW_KNOPF}).click()")
        self.rueckfrage(False)                                                      # Abbrechen: nichts geschieht
        self.assertEqual(themen.status(self.con, themen.finden(self.con, self.pid, self.tid))["status"], "dich")

    def test_bilder(self):
        pruefer_ja(self.con, self.pid, self.tid)                                    # A2351: mit Knopf
        for g in ("pc", "handy"):
            for th in ("hell", "dunkel"):
                self.groesse(g)
                self.fenster(self.tid)
                self.thema(th)
                self.assertEqual(self.pruefen("a2351-projektweg-knopf-nach-ja", g, th), [], f"{g} {th}")


def runde(con, pid, tid, text, einw):
    """Eine neue Fassung des Pflegers (TL) mit Gegenleser: einw=None – er liest noch; sonst seine Einwände."""
    nr = themen.pflegen(con, pid, "TL", tid, text)
    with db.schreiben(con):
        db.einfuegen(con, "plan_ereignis", projekt_id=pid, zeit_utc=db.jetzt(), von="AMW", art=gegenlesen.ANGESTOSSEN,
                     text=json.dumps({"thema": tid, "fassung": nr, "rolle": "gegenlesen", "modell": "opus"}))
    if einw is not None:
        gegenlesen.abschliessen(con, pid, tid, nr, {"einwaende": einw, "usd": 0.4, "modell": "opus"}, lauf=8)
    return nr


class ProjektwegGrund(Rundgang):
    """A2345 (TL #37359: Marcel stand zweimal ohne Knopf da): ohne Freigeben-Knopf steht im Projektweg-Fenster der Grund in einem
    Satz – dieselben Texte und Daten wie die Themen-Seite. Nach zwei Runden entscheidet der Mensch: Satz und Knopf."""
    def daten(self):
        con, pid = self.con, self.pid
        self.liest = themen.neu(con, pid, "TL", "Liest", pfleger="TL")
        runde(con, pid, self.liest, "Erste Fassung.", None)
        self.einw = themen.neu(con, pid, "TL", "Einwand", pfleger="TL")
        runde(con, pid, self.einw, "Erste Fassung.", "- Z. 1 gegen B1.")
        self.zwei = themen.neu(con, pid, "TL", "Zwei Runden", pfleger="TL")
        runde(con, pid, self.zwei, "Erste Fassung.", "- Z. 1 gegen B1.")
        runde(con, pid, self.zwei, "Zweite Fassung.", "- Z. 1 gegen B1.\n- Z. 2 unklar.")

    def fenster(self, tid):                                                          # wie Projektweg.fenster
        self.oeffnen("projektweg", "document.querySelector('.pjw-schritt')")
        self.tab.js("zustand.pwSicht = 0; zeige('projektweg', true)")
        self.warten(f"document.querySelector('.pjw-zeile[data-th=\"{tid}\"]')")
        self.tab.js(f"document.querySelector('.pjw-zeile[data-th=\"{tid}\"]').click()")
        self.warten(f"document.querySelector('.pjw-fenster h3')?.textContent.startsWith('TH{tid} ')")
        return self.tab.js("document.querySelector('.pjw-fenster').innerText")

    def test_grund_in_einem_satz(self):
        text = self.fenster(self.liest)
        self.assertIn("wird gegengelesen · seit", text)
        self.assertFalse(self.tab.js(f"!!({PW_KNOPF})"))
        text = self.fenster(self.einw)
        self.assertIn("Ein Einwand des Gegenlesers offen – der Pfleger ist dran", text)
        self.assertFalse(self.tab.js(f"!!({PW_KNOPF})"))
        text = self.fenster(self.zwei)
        self.assertIn("Nach zwei Runden noch Einwände offen (2) – du entscheidest", text)
        self.assertTrue(self.tab.js(f"!!({PW_KNOPF})"))                                  # dann ist der Knopf da

    def test_gleich_wie_die_themen_seite(self):
        for tid in (self.liest, self.einw, self.zwei):
            pw = self.fenster(tid)
            self.oeffnen("themen", LISTE)
            self.tab.js(f"document.querySelector('.th-zeile[data-th=\"{tid}\"]').click()")
            self.warten(f"document.querySelector('.th-zeile.gewaehlt[data-th=\"{tid}\"]') && document.querySelector('.th-thema .th-grund')")
            th = self.tab.js("[...document.querySelectorAll('.th-thema .th-grund')].map(x => x.textContent)")
            self.assertTrue(th and all(x in pw for x in th), (tid, th, pw))

    def test_bilder(self):
        for g in ("pc", "handy"):
            for th in ("hell", "dunkel"):
                for tid, ort in ((self.einw, "a2345-projektweg-einwand"), (self.zwei, "a2345-projektweg-zwei-runden")):
                    self.groesse(g)
                    self.fenster(tid)
                    self.thema(th)
                    self.assertEqual(self.pruefen(ort, g, th), [], f"{ort} {g} {th}")


if __name__ == "__main__":
    import unittest
    unittest.main()
