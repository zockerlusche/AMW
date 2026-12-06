"""A2532 (Marcel 15:15): im Leitstand unter Team › Im Hintergrund die Tagesgrenze der Planer – „Planer · 3,20 / 5 $ heute“; an der Grenze rot
„Grenze erreicht · weiter morgen“, ein Klick führt zur Frage in „Für dich“. Test-Browser gegen die echte Rückseite; Bilder über
AMW_RUNDGANG_BILDER."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import json

from amw import db, kern, menschfrage, planer
from tests.rundgang import Rundgang
from tests.test_leitstand_abnahme import FERTIG

ZEILE = "#team [data-k=planer], #team [data-platz=planer]"   # klickbar (data-k) nur mit Frage
IM_BILD = f"document.querySelector('{ZEILE}').scrollIntoView({{ block: 'center' }})"   # am Handy steht das Team unten


class PlanerZeile(Rundgang):
    def daten(self):
        kern.agent_neu(self.con, self.pid, "CC1")

    def kosten(self, usd):
        with db.schreiben(self.con):
            db.einfuegen(self.con, "plan_ereignis", projekt_id=self.pid, zeit_utc=db.jetzt(), von="AMW", art=planer.ENTWURF,
                         text=json.dumps({"thema": 1, "fassung": 1, "usd": usd}))

    def test_heute_unter_der_grenze(self):
        self.kosten(3.2)
        self.groesse("pc")
        self.oeffnen("start", FERTIG + f" && document.querySelector('{ZEILE}')")
        self.assertEqual(self.tab.js(f"document.querySelector('{ZEILE}').querySelector('.st').textContent"), "3,20 / 5 $ heute")
        self.assertFalse(self.tab.js(f"document.querySelector('{ZEILE}').querySelector('.st').classList.contains('r')"))
        for g, t in (("pc", "hell"), ("handy", "dunkel")):
            self.assertEqual(self.besuchen("start", "a2532-planer-heute", bereit=FERTIG + f" && document.querySelector('{ZEILE}')", g=g, t=t, tun=IM_BILD, danach="true"), [])

    def test_grenze_rot_und_weg_zur_frage(self):
        self.kosten(5.01)
        with db.schreiben(self.con):
            planer._grenze_erreicht(self.con, self.pid, 7, 1, None)
        self.assertTrue(menschfrage.planer_grenze_fragen(self.con, self.pid))
        self.groesse("pc")
        self.oeffnen("start", FERTIG + f" && document.querySelector('{ZEILE}')")
        self.assertEqual(self.tab.js(f"document.querySelector('{ZEILE}').querySelector('.st').textContent"), "Grenze erreicht · weiter morgen")
        self.assertTrue(self.tab.js(f"document.querySelector('{ZEILE}').querySelector('.st').classList.contains('r')"))
        for g, t in (("pc", "dunkel"), ("handy", "hell")):
            self.assertEqual(self.besuchen("start", "a2532-planer-grenze", bereit=FERTIG + f" && document.querySelector('{ZEILE}')", g=g, t=t, tun=IM_BILD, danach="true"), [])
        self.groesse("pc")
        self.oeffnen("start", FERTIG + f" && document.querySelector('{ZEILE}')")
        self.tippen(ZEILE)
        self.warten("zustand.sicht === 'fuerdich'")

    def test_warnzeile_fuehrt_zur_frage(self):
        """Die offene Entscheidung steht in der Warnzeile des Leitstands; ein Klick führt nach „Für dich“."""
        self.kosten(5.01)
        with db.schreiben(self.con):
            planer._grenze_erreicht(self.con, self.pid, 7, 1, None)
        fid = menschfrage.planer_grenze_fragen(self.con, self.pid)
        w = f".ls-warnungen [data-frage=\"{fid}\"]"
        for g, t in (("pc", "hell"), ("handy", "dunkel")):
            self.assertEqual(self.besuchen("start", "a2532-warnzeile", bereit=FERTIG + f" && document.querySelector('{w}')", g=g, t=t), [])
        self.groesse("pc")
        self.oeffnen("start", FERTIG + f" && document.querySelector('{w}')")
        self.assertIn("Tagesgrenze", self.tab.js(f"document.querySelector('{w}').textContent"))
        self.tippen(w)
        self.warten("zustand.sicht === 'fuerdich'")
