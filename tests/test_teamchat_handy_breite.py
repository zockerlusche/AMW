"""A2223 (Fund aus der Vorführung A2015, #35469; TH156 Regel 8): Der Team-Chat (Wissen › Mitlesen) ragt am Handy nicht über den Rand –
auch nicht mit langen Wörtern, Pfaden, vielen Empfängern, einem langen Bezug und aufgeklapptem Text. Bilder Handy hell/dunkel
über AMW_RUNDGANG_BILDER."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner

from amw import db, kern
from tests.rundgang import Rundgang

LANG = "F:/amw-work/dev2-e/tests/test_messung_limits_und_rate_limit_ereignisse_aller_sitzungen_ohne_umbruch.py"
RAND = ("document.documentElement.scrollWidth > innerWidth + 1 || [...document.querySelectorAll('#inhalt .tc-liste, #inhalt .tc-eintrag,"
        " #inhalt .tc-eintrag > *')].some(e => e.scrollWidth > e.clientWidth + 1)")
BEREIT = "document.querySelectorAll('#inhalt .tc-eintrag').length >= 3"


class TeamchatHandy(Rundgang):
    def daten(self):
        for k in ("CC1", "CCamw2", "CCamw3", "Ganzlangername-Agent"):
            kern.agent_neu(self.con, self.pid, k)
        with db.schreiben(self.con):
            aid = db.einfuegen(self.con, "aufgabe", projekt_id=self.pid, titel="Limit- und Rate-Limit-Ereignisse aller Sitzungen aufzeichnen"
                               " (andere Projekte erst nach dem Ja des Menschen, Projektgrenze als Einstellung)", agent="CC1",
                               einstufung="aktiv", angelegt_utc=db.jetzt(), angelegt_von="TL")
        kern.posten(self.con, self.pid, "CC1", "TL", "info", f"Lauf rot: {LANG}", text=f"Ausgabe {LANG}\n{'x' * 160}", bezug=f"A{aid}")
        kern.posten(self.con, self.pid, "TL", "CC1,CCamw2,CCamw3,Ganzlangername-Agent", "auftrag",
                    "Prüfbitten_auf_ccamw-st81@e82e7a45d1f0c2b3a4_neu_stellen_ohne_Leerzeichen_dazwischen")
        kern.posten(self.con, self.pid, "CCamw2", "TL", "antwort", "kurz und gut")

    def test_nichts_ueber_den_rand(self):
        """390 px, hell und dunkel: Seite und jede Zeile ohne Überlauf, auch mit aufgeklapptem Text."""
        for th in ("hell", "dunkel"):
            self.assertEqual(self.besuchen("teamchat", "a2223-teamchat-handy", bereit=BEREIT, g="handy", t=th), [], th)
            self.assertFalse(self.tab.js(RAND), th)
            self.tab.js("document.querySelectorAll('#inhalt .tc-text').forEach(d => d.open = true)")
            self.assertFalse(self.tab.js(RAND), f"{th}: aufgeklappt")
            self.assertEqual(self.pruefen("a2223-teamchat-handy-offen", "handy", th), [], f"{th}: aufgeklappt")

    def test_pc_bleibt_einzeilig(self):
        """Am PC steht der Kopf einer kurzen Zeile weiter in einer Zeile (Umbruch nur, wo es nötig ist)."""
        self.groesse("pc")
        self.oeffnen("teamchat", BEREIT)
        hoehe = self.tab.js("[...document.querySelectorAll('#inhalt .tc-eintrag')].find(e => e.textContent.includes('kurz und gut'))"
                            ".querySelector('.nr-kopf').getBoundingClientRect().height")
        self.assertLess(hoehe, 30)
        self.assertFalse(self.tab.js(RAND))
