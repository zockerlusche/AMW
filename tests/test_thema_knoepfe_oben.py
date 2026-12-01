"""A2351 (Nachtrag A2345, Marcel 01.12. 03:49/03:51 am Handy bei TH177): In der Themen-Ansicht stehen die Knöpfe (Freigeben,
Zurück, Bearbeiten …) gleich unter der Statuszeile – vor dem Gegenlese-Ergebnis und dem Text; kein eigener Hinweistext, der Knopf
allein sagt „du kannst freigeben“. Sind alle Einwände des Gegenlesers beantwortet, ist ihr Block zugeklappt; offene Einwände
bleiben aufgeklappt (test_gegenlesen_einwaende). Nachgestellt wie TH177 F8 (wie_th157: Autor Co, zwei Runden Einwände, die zweite
beantwortet) nach dem Ja des Leads."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
from tests.rundgang import Rundgang
from tests.test_themen_freigabe_knopf import LISTE, pruefer_ja, wie_th157

OFFEN = ("document.querySelector('.th-thema h2')?.textContent === 'Wecken' && !!document.querySelector('.th-gegengelesen summary')"
         " && !!document.querySelector('.th-knoepfe button[data-h=freigeben]')")
REIHE = """[...document.querySelector('.th-thema').children].filter(e => e.offsetHeight > 0)
  .map(e => e.classList.contains('th-kopf') ? 'kopf' : e.classList.contains('th-knoepfe') ? 'knoepfe'
    : e.classList.contains('th-gegengelesen') ? 'gegengelesen' : e.classList.contains('th-text') ? 'text' : e.className)"""


class Seite(Rundgang):
    def daten(self):
        self.tid, self.nr = wie_th157(self)
        pruefer_ja(self.con, self.pid, self.tid)                                    # das Ja des Leads liegt vor (wie TH177 F8)

    def thema_oeffnen(self, g):
        self.groesse(g)
        self.oeffnen("themen", LISTE)
        self.tab.js(f"document.querySelector('.th-zeile[data-th=\"{self.tid}\"]').click()")
        self.warten(OFFEN)

    def test_knoepfe_gleich_unter_der_statuszeile(self):
        for g in ("handy", "pc"):
            self.thema_oeffnen(g)
            self.assertEqual(self.tab.js(REIHE), ["kopf", "knoepfe", "gegengelesen", "text"], g)
            self.assertEqual(self.tab.js("[...document.querySelectorAll('.th-knoepfe button')].map(b => b.dataset.h)"),
                             ["freigeben", "zurueck", "bearbeiten", "markieren", "unterschied"], g)
            self.assertEqual(self.tab.js("document.querySelectorAll('.th-thema .th-grund').length"), 0, g)   # kein Hinweistext

    def test_beantwortete_einwaende_zugeklappt(self):
        self.thema_oeffnen("handy")
        self.assertFalse(self.tab.js("document.querySelector('.th-gegengelesen').open"))
        self.assertEqual(self.tab.js("document.querySelector('.th-gegengelesen summary').textContent"),
                         "Gegengelesen: Fassung 3 · opus · 0.40 $")
        self.tab.js("document.querySelector('.th-gegengelesen summary').click()")                 # auf Klick: Einwände und Antwort
        self.assertTrue(self.tab.js("document.querySelector('.th-gegengelesen').open"))
        self.assertIn("Kein Blocker", self.tab.js("document.querySelector('.th-antwort').innerText"))

    def test_bilder(self):
        for g in ("pc", "handy"):
            for th in ("hell", "dunkel"):
                tun = f"document.querySelector('.th-zeile[data-th=\"{self.tid}\"]').click()"
                self.assertEqual(self.besuchen("themen", "a2351-thema-knoepfe-oben", bereit=LISTE, tun=tun, danach=OFFEN, g=g, t=th),
                                 [], f"{g} {th}")
