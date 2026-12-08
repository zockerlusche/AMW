"""A2532 (Marcel 15:15) / A2678 (TH179 F5 Punkt 5): die Tagesgrenze der Planer steht im Leitstand als Schlagzahl – „3,20 / 5 $“,
darunter „Planer heute“ (mit Gegenlesern: „Planer heute · Gegenleser 0,40 $“). An der Grenze ist der Wert rot, ein Klick führt zur Frage in
„Für dich“. Im Team stehen keine Kostenzeilen (planer, gegenleser) mehr – jede Sache an genau einem Ort. Test-Browser gegen die echte
Rückseite; Bilder über AMW_RUNDGANG_BILDER."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import json

from amw import db, kern, menschfrage, planer
from tests.rundgang import Rundgang
from tests.test_leitstand_abnahme import FERTIG

WERT = ".ls-zahlen [data-k=planer]"
IM_TEAM = "#team [data-k=planer], #team [data-platz=planer], #team [data-platz=gegenleser], #team [data-k=gegenleser]"


class PlanerWert(Rundgang):
    def daten(self):
        kern.agent_neu(self.con, self.pid, "CC1")

    def kosten(self, usd):
        with db.schreiben(self.con):
            db.einfuegen(self.con, "plan_ereignis", projekt_id=self.pid, zeit_utc=db.jetzt(), von="AMW", art=planer.ENTWURF,
                         text=json.dumps({"thema": 1, "fassung": 1, "usd": usd}))

    def gegenlesen(self, usd):
        from amw import gegenlesen
        with db.schreiben(self.con):
            db.einfuegen(self.con, "plan_ereignis", projekt_id=self.pid, zeit_utc=db.jetzt(), von="AMW", art=gegenlesen.FERTIG,
                         text=json.dumps({"thema": 1, "fassung": 1, "usd": usd, "modell": "haiku"}))

    def oeffnen_start(self):
        self.groesse("pc")
        self.oeffnen("start", FERTIG + f" && document.querySelector('{WERT} b').textContent !== '…'")

    def test_heute_unter_der_grenze_als_schlagzahl(self):
        self.kosten(3.2)
        self.gegenlesen(0.4)
        self.oeffnen_start()
        self.assertEqual(self.tab.js(f"document.querySelector('{WERT} b').textContent"), "3,20 / 5 $")
        self.assertEqual(self.tab.js(f"document.querySelector('{WERT} span').textContent"), "Planer heute · Gegenleser 0,40 $")
        self.assertFalse(self.tab.js(f"document.querySelector('{WERT} b').classList.contains('r')"))
        self.assertFalse(self.tab.js(f"!!document.querySelector('{IM_TEAM}')"))                    # im Team keine Kostenzeile
        for g, t in (("pc", "hell"), ("pc", "dunkel"), ("handy", "hell"), ("handy", "dunkel")):
            self.assertEqual(self.besuchen("start", "a2678-planer-schlagzahl", bereit=FERTIG + f" && document.querySelector('{WERT}')", g=g, t=t), [])

    def test_grenze_rot_und_weg_zur_frage(self):
        self.kosten(5.01)
        with db.schreiben(self.con):
            planer._grenze_erreicht(self.con, self.pid, 7, 1, None)
        self.assertTrue(menschfrage.planer_grenze_fragen(self.con, self.pid))
        self.oeffnen_start()
        self.assertEqual(self.tab.js(f"document.querySelector('{WERT} b').textContent"), "5,01 / 5 $")
        self.assertTrue(self.tab.js(f"document.querySelector('{WERT} b').classList.contains('r')"))
        self.assertFalse(self.tab.js(f"!!document.querySelector('{IM_TEAM}')"))
        for g, t in (("pc", "dunkel"), ("handy", "hell")):
            self.assertEqual(self.besuchen("start", "a2678-planer-grenze", bereit=FERTIG + f" && document.querySelector('{WERT}')", g=g, t=t), [])
        self.oeffnen_start()
        self.tippen(WERT)
        self.warten("zustand.sicht === 'fuerdich'")

    def test_ohne_planer_heute_ein_strich(self):
        self.groesse("pc")
        self.oeffnen("start", FERTIG + f" && document.querySelector('{WERT}')")
        self.assertEqual(self.tab.js(f"document.querySelector('{WERT} b').textContent"), "–")
        self.assertEqual(self.tab.js(f"document.querySelector('{WERT} span').textContent"), "Planer heute")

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
