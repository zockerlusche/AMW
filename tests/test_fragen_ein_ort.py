"""A2856 (Marcel 12.12. 06:42, TL #46629): „Dafür haben wir im Menü das Wort Fragen mit einem Kreis, Markierung und die Anzahl. Und ich möchte
keine weiteren Hinweise, dass vorhandene Fragen sind, im Leitstand sehen.“ Offene Fragen erscheinen NUR als Zahl am Menüpunkt „Fragen“.
Im Leitstand entfallen: die Zeile „Fragen n · Öffnen ›“ (A2677), Fragen als Warnung (A2532, z. B. die Tagesgrenze der Planer) und
„Wartet auf dich · n Frage(n)“ auf der AMW-Karte (A2734) – dort steht dann neutral „Steht – nichts läuft“."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import json

from amw import db, kern, menschfrage, planer, planung, projektzustand, ueberwachung
from tests.rundgang import Rundgang
from tests.test_leitstand_abnahme import FERTIG

KARTE = FERTIG + " && document.querySelector('.ls-amw:not(.platz) .ls-ziel')"


class FragenEinOrt(Rundgang):
    def daten(self):
        kern.agent_neu(self.con, self.pid, "CC1")
        m = planung.bogen_neu(self.con, self.pid, kern.ENTWICKLER, "Bauen")
        planung.schritt_setzen(self.con, self.pid, "TL", titel="Bauen", agent="CC1", bogen_id=m)
        kern.frage_neu(self.con, self.pid, "TL", "entwickler", "Welche Farbe?", [("A", "rot"), ("B", "blau")], empfehlung="A",
                       grund="rot passt", pruefen=False)
        with db.schreiben(self.con):                                       # dazu die Frage der AMW an der Tagesgrenze der Planer (A2532)
            db.einfuegen(self.con, "plan_ereignis", projekt_id=self.pid, zeit_utc=db.jetzt(), von="AMW", art=planer.ENTWURF,
                         text=json.dumps({"thema": 1, "fassung": 1, "usd": 5.01}))
            planer._grenze_erreicht(self.con, self.pid, 7, 1, None)
        self.mfrage = menschfrage.planer_grenze_fragen(self.con, self.pid)

    # --- Server ------------------------------------------------------------------------------------

    def test_keine_frage_als_warnung(self):
        self.assertTrue(self.mfrage)
        self.assertEqual([w for w in ueberwachung.warnungen(self.con, self.pid) if w["art"] == "frage"], [])

    def test_amw_karte_neutral_statt_wartet(self):
        self.assertNotIn("wartet", projektzustand.ARTEN)
        self.assertEqual(projektzustand.zustand(self.con, self.pid)["art"], "steht")

    # --- Seite -------------------------------------------------------------------------------------

    def test_leitstand_ohne_fragen_hinweis_menue_mit_zahl(self):
        for g in ("pc", "handy"):
            self.groesse(g)
            self.oeffnen("start", KARTE)
            n = int(self.tab.js("zustand.start.fragen_anzahl || 0"))
            self.assertGreaterEqual(n, 2, g)
            self.assertEqual(self.tab.js("document.querySelectorAll('#inhalt .ls-fuer-zeile, #inhalt .ls-fuer-platz').length"), 0, g)
            self.assertEqual(self.tab.js("document.querySelectorAll('#inhalt .ls-warnungen [data-frage], #inhalt .ls-z-wartet').length"), 0, g)
            ziel = self.tab.js("document.querySelector('.ls-amw .ls-ziel').textContent.trim()")
            self.assertEqual(ziel, "Steht – nichts läuft", g)
            self.assertNotRegex(self.tab.js("document.querySelector('#inhalt').innerText"), r"(?i)\bfrage", g)   # kein Fragen-Hinweis
        self.groesse("pc")
        self.assertEqual(self.tab.js("document.querySelector('nav a[data-sicht=fuerdich] .zahl').textContent"), str(n))   # nur am Menüpunkt

    def test_bilder(self):
        self.ueberall("start", ort="a2856-leitstand-ohne-fragen", bereit=KARTE)
