"""A2018 (TH156): das Menü hat fünf Punkte (A2113: „Fragen“ ist in „Für dich“ im Leitstand aufgegangen) – PC, Handy und Online-Seite. Jede alte Adresse geht weiter
und gehört zu ihrem neuen Punkt, auch aus Push-Meldungen. Der frühere Abschnitt „Leitstand“ heißt „Steuerung“. Die Zahl am Projektweg
zählt jedes Ding einmal und nur, was der Mensch tun muss."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import re
import unittest
from unittest import mock

from amw import db, kern, planung, push, themen, workbench
from tests import gleich_schalter
from tests.rundgang import PHP, OnlineRundgang, Rundgang
from tests.test_rundgang_2 import Daten
from tests.test_wege import Grund

# alte Adresse → (leuchtender Menüpunkt, gewählter Reiter der Reihe)
# A2408: über dem Projektweg (und #themen, #planung, #arbeit, #verlauf, #releases) steht keine Reihe mehr – nur der Menüpunkt leuchtet
ALT = {"start": ("start", None), "projektweg": ("projektweg", None), "themen": ("projektweg", None), "planung": ("projektweg", None),
       "arbeit": ("projektweg", None), "verlauf": ("projektweg", None), "fragen": ("fuerdich", None), "wissen": ("wissen", None),
       "nachrichten": ("wissen", "Nachrichten"), "teamchat": ("wissen", "Mitlesen"), "dokumente": ("wissen", None), "releases": ("projektweg", None),   # A2012
       "betrieb": ("betrieb", "betrieb:auslieferungen"), "termine": ("betrieb", "termine"), "einstellungen": ("einstellungen", None)}
MENUE = ["start", "fuerdich", "projektweg", "ablauf", "wissen", "betrieb", "einstellungen"]   # A2564: + Ablauf (TH156 F12)
KENNT = "document.querySelector('#inhalt .seitenkopf h1') && zustand.sicht === '%s'"
LANDET = {"fragen": "fuerdich", "verlauf": "projektweg", "arbeit": "projektweg"}   # A2371: #fragen → „Für dich“; A2084: #verlauf; A2862: #arbeit im Projektweg


def alle_adressen(test, sichten, g):
    test.groesse(g)
    for s in sichten:
        punkt, reiter = ALT[s]
        with test.subTest(sicht=s, g=g):
            test.oeffnen(s, KENNT % LANDET.get(s, s))
            test.assertEqual(test.tab.js("[...document.querySelectorAll('nav a[data-sicht].an')].map(a => a.dataset.sicht)"), [punkt])
            an = test.tab.js("(() => { const b = document.querySelector('.bereich-reihe .an'); return b ? (b.dataset.s || b.textContent) : null; })()")
            test.assertEqual(an, reiter)
            if punkt == "projektweg":                                          # A2408: keine Reihe im Bereich Projektweg
                test.assertFalse(test.tab.js("!!document.querySelector('#inhalt .bereich-reihe')"))


class Seite(Daten, Rundgang):
    def test_jede_alte_adresse_pc(self):
        alle_adressen(self, ALT, "pc")

    def test_jede_alte_adresse_handy(self):
        alle_adressen(self, [s for s in ALT if s not in ("betrieb", "einstellungen", "termine")], "handy")

    def test_menue_pc_und_handy(self):
        self.groesse("pc")
        self.oeffnen("start", "document.querySelector('.ls-kopf')")
        self.assertEqual(self.tab.js("[...document.querySelectorAll('nav a[data-sicht]')].map(a => a.dataset.sicht)"), MENUE)
        self.assertEqual(self.tab.js("[...document.querySelectorAll('nav a[data-sicht] [data-t]')].filter(x => !x.hidden).map(x => x.textContent)"),
                         ["Leitstand", "Fragen", "Projektweg", "Ablauf", "Wissen", "Betrieb", "Einstellungen"])   # A2389 (B2967 Punkt 6); A2564: + Ablauf
        self.tab.js("sprache_setzen('en')")
        self.warten("document.querySelector('#inhalt h1')?.textContent === 'Control room'")
        self.assertEqual(self.tab.js("[...document.querySelectorAll('nav a[data-sicht] [data-t]')].filter(x => !x.hidden).map(x => x.textContent)"),
                         ["Control room", "Questions", "Project path", "Flow", "Knowledge", "Operations", "Settings"])
        self.tab.js("sprache_setzen('de')")
        self.groesse("handy")
        self.oeffnen("start", "document.querySelector('.ls-kopf')")
        self.assertEqual(self.tab.js("[...document.querySelectorAll('nav a')].filter(a => a.offsetParent !== null).map(a => a.dataset.sicht || a.id)"),
                         ["start", "fuerdich", "projektweg", "wissen", "mehr"])

    def test_steuerung_knopf_und_adresse(self):
        """A2381 (Mockup v5): die Steuerung ist kein Block im Leitstand mehr – „Zur Steuerung“ und die Adresse #steuerung führen nach
        Betrieb › Rechner (Warteschlange, Sitzungen)."""
        self.groesse("pc")
        self.oeffnen("start", "document.querySelector('.ls-kopf')")
        self.assertFalse(self.tab.js("!!document.querySelector('#steuerung, #steuerung-titel')"))
        self.tab.js("zurSteuerung()")
        self.warten("zustand.sicht === 'betrieb' && document.querySelector('#bt-steuerung')")
        self.oeffnen("steuerung", "zustand.sicht === 'betrieb' && document.querySelector('#bt-steuerung')")      # Adresse #steuerung
        self.assertNotIn("zum Leitstand", self.tab.js("document.body.innerText"))

    def test_reihe_ohne_zahl_und_umschalten(self):
        self.groesse("pc")
        # A2408: über dem Projektweg und der Planung keine Reihe mehr (Themen, Planung, Versionshinweise stehen im Baum bzw. hinten im Seitenfenster)
        self.oeffnen("projektweg", "document.querySelector('.pjw-baum')")
        self.assertFalse(self.tab.js("!!document.querySelector('#inhalt .bereich-reihe')"))
        self.assertFalse(self.tab.js("!!document.querySelector('.pjw-hinten')"))       # A2942 (TH200 K4): auch keine Chips unten
        self.oeffnen("planung", "document.querySelector('#inhalt .pl-wege')")
        self.assertFalse(self.tab.js("!!document.querySelector('#inhalt .bereich-reihe')"))
        self.oeffnen("betrieb", "document.querySelector('.bereich-reihe')")
        self.tab.js("document.querySelector('.bereich-reihe [data-s=termine]').click()")
        self.warten("zustand.sicht === 'termine' && ([...document.querySelectorAll('#inhalt .leer')].some(x => x.textContent === t('tm_leer'))"
                    " || document.querySelector('#inhalt .tm-tag'))")                               # die Termine selbst, nicht Reste der Seite davor
        self.oeffnen("planung", "document.querySelector('#inhalt .pl-wege')")
        self.assertFalse(self.tab.js("!!document.querySelector('#inhalt .bereich-reiter')"))   # A2862 (F5610=A): keine Reiterleiste mehr – Termine stehen im Betrieb

    def test_bilder(self):
        # A2408: #themen hat keine Reihe mehr – fertig, wenn die Themen-Seite steht
        for sicht, ort, bereit in (("start", "leitstand", "document.querySelector('.ls-kopf')"), ("projektweg", "projektweg", "document.querySelector('.pjw-seite')"),
                                   ("themen", "themen", "document.querySelector('#inhalt .th-dich')"), ("planung", "planung", "document.querySelector('#inhalt .pl-wege')"),
                                   ("nachrichten", "nachrichten", "document.querySelector('.nr-reiter')"), ("termine", "termine", "document.querySelector('.bereich-reihe')")):
            for g in ("pc", "handy"):
                for t in ("hell", "dunkel"):
                    self.assertEqual(self.besuchen(sicht, "a2018-" + ort, bereit=bereit, g=g, t=t), [], f"{ort} {g} {t}")
        for t in ("hell", "dunkel"):
            self.assertEqual(self.besuchen("start", "a2018-steuerung", bereit="document.querySelector('.ls-kopf')", tun="zurSteuerung()",
                                           danach="zustand.sicht === 'betrieb' && document.querySelector('#bt-steuerung')", g="pc", t=t), [], t)
            self.assertEqual(self.besuchen("start", "a2018-mehr", bereit="document.querySelector('#mehr')", tun="document.getElementById('mehr').click()",
                                           danach="document.querySelector('.mehr-liste')", g="handy", t=t), [], t)


@unittest.skipUnless(PHP, "php nicht installiert")
class Online(Daten, OnlineRundgang):
    def test_jede_alte_adresse_online(self):
        alle_adressen(self, [s for s in ALT if s not in ("einstellungen", "betrieb", "termine")], "pc")
        alle_adressen(self, [s for s in ALT if s not in ("einstellungen",)], "handy")


class Push(unittest.TestCase):
    def test_jeder_push_link_fuehrt_auf_eine_seite(self):
        """Jede Seite, die eine Meldung öffnet, kennt die Workbench – als Menüpunkt oder als Adresse seines Bereichs."""
        with open(push.__file__, encoding="utf-8") as f:
            quelle = f.read()
        ziele = set(re.findall(r'"(start|fragen|planung|themen|nachrichten|projektweg|arbeit|wissen|betrieb|termine)"\)\)?', quelle))
        self.assertTrue({"start", "fragen", "planung"} <= ziele, ziele)
        html = workbench.seite()
        sichten = html.split("const sichten = ({")[1].split("});")[0]
        bereich = dict(re.findall(r'(\w+): "(\w+)"', html.split("const BEREICH = {")[1].split("};")[0]))
        for z in ziele:
            self.assertIn(f"{z}: sicht", sichten)
            self.assertIn(bereich.get(z, z), MENUE)


class Zahl(Grund):
    """Die Menüzahl am Projektweg: Themen, Spezifikationen, Pläne und eigene Aufgaben – jedes Ding einmal, nur für den Menschen."""

    def setUp(self):
        super().setUp()
        kern.agent_neu(self.con, self.pid, "CC1")

    def zahl(self):
        return workbench.daten_start(self.con, self.pid)["zaehler"]["projektweg"]

    def thema(self, name):
        t = themen.neu(self.con, self.pid, "TL", name, pfleger="CC1")
        themen.pflegen(self.con, self.pid, "CC1", t, "Text")
        return t

    def test_themen_zaehlen_einmal_und_nur_beim_menschen(self):
        self.assertEqual(self.zahl(), 0)
        a = self.thema("Eins")
        self.thema("Zwei")
        self.assertEqual(self.zahl(), 2)
        themen.freigeben(self.con, self.pid, kern.ENTWICKLER, a)
        self.assertEqual(self.zahl(), 1)
        with mock.patch("amw.projektweg._freigebende", return_value=["TL"]):                         # Paket 2860: steht „wartet auf dich“ mit Knopf
            self.assertEqual(self.zahl(), 1)                                                           # da, zählt es – auch wenn Co und Lead freigeben

    def test_eigene_aufgaben_ohne_geparkte_und_kein_ding_doppelt(self):
        a = kern.aufgabe_neu(self.con, self.pid, "TL", "Schlüssel eintragen", kern.ENTWICKLER)
        b = kern.aufgabe_neu(self.con, self.pid, "TL", "Später", kern.ENTWICKLER)
        self.assertEqual(self.zahl(), 2)
        with db.schreiben(self.con):
            self.con.execute("UPDATE aufgabe SET einstufung = 'geparkt' WHERE id = ?", (b,))
            self.con.execute("UPDATE aufgabe SET plan_status = 'vorgelegt', verantwortlich = ? WHERE id = ?", (planung.MENSCH, a))
        self.assertEqual(self.zahl(), 1)                                                               # als eigene Aufgabe und als Plan: einmal

    def test_spezifikation_beim_lead_zaehlt_nicht(self):
        wartet = {"spezifikationen": [{"bogen_id": 1, "teil": "entwurf"}], "plaene": [], "eigene": []}
        self.assertEqual(workbench._projektweg_zahl(self.con, self.pid, wartet, []), 1)
        gleich_schalter.setzen(self.con, self.pid, spec_frei='lead')
        self.assertEqual(workbench._projektweg_zahl(self.con, self.pid, wartet, []), 0)

    def test_startdaten_ohne_viele_abfragen(self):
        """Ohne Offenes kostet die Zahl keine Abfrage; mit Themen nur die Projekt-Einstellung."""
        n = []
        self.con.set_trace_callback(n.append)
        workbench._projektweg_zahl(self.con, self.pid, {"spezifikationen": [], "plaene": [], "eigene": []}, [])
        self.assertEqual(n, [])
        workbench._projektweg_zahl(self.con, self.pid, {"spezifikationen": [], "plaene": [], "eigene": []}, [{"id": 1, "status": "dich"}])
        self.con.set_trace_callback(None)
        self.assertLessEqual(len(n), 4)


if __name__ == "__main__":
    unittest.main()
