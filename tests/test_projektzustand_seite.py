"""AMW-Karte ehrlich (Paket 2734) auf der Seite: „✓ Ziel erreicht“ mit „n zurückgestellt“, „Wartet auf dich · n Frage(n)“ als Weg nach
„Für dich“, Info-Knopf (i) neben dem Zustand öffnet die Projekt-Statistik im wegklickbaren Fenster. Rundgang in allen Größen und Themen
(Bilder mit AMW_RUNDGANG_BILDER)."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import unittest

from amw import db, kern, planung, veroeffentlichung
from tests.rundgang import Rundgang

KARTE = "document.querySelector('.ls-amw .ls-ziel-zeile')"


class Erreicht(Rundgang):
    def daten(self):
        super().daten()
        m = planung.bogen_neu(self.con, self.pid, kern.ENTWICKLER, "Bauen")
        a = planung.schritt_setzen(self.con, self.pid, "TL", titel="Bauen", agent="CC1", bogen_id=m)
        z = planung.schritt_setzen(self.con, self.pid, "TL", titel="Später", agent="CC1")
        with db.schreiben(self.con):
            self.con.execute("UPDATE aufgabe SET status = 'fertig', beleg = 'abc1234', begonnen_utc = ?, fertig_utc = ? WHERE id = ?",
                             ("2026-12-01T08:00:00Z", "2026-12-01T10:00:00Z", a))
            self.con.execute("UPDATE aufgabe SET einstufung = 'geparkt' WHERE id = ?", (z,))
            self.con.execute("UPDATE bogen SET status = 'fertig', fertig_utc = ? WHERE id = ?", (db.jetzt(), m))
            db.einfuegen(self.con, "plan_ereignis", projekt_id=self.pid, zeit_utc=db.jetzt(), von=kern.ENTWICKLER, art=veroeffentlichung.ABNAHME,
                         bogen_id=m, text='{"text": "abgenommen"}')

    def test_ziel_erreicht_und_statistik(self):
        self.groesse("pc")
        self.oeffnen("start", KARTE)
        self.assertEqual(self.tab.js("document.querySelector('.ls-amw .ls-ziel').textContent.trim()"), "✓ Ziel erreicht1 zurückgestellt")
        self.tab.js("document.querySelector('.ls-amw .ls-info').click()")
        self.warten("document.querySelector('.dialog .ls-stat-gruppe')")
        text = self.tab.js("document.querySelector('.dialog').textContent")
        for teil in ("Projekt-Statistik", "Umfang", "Pakete", "längstes Paket"):
            self.assertIn(teil, text)
        self.assertNotIn("Kosten", text)                                      # keine Kosten erfasst: keine Gruppe

    def test_rundgang(self):
        self.ueberall("start", ort="a2734-ziel-erreicht", bereit=KARTE)
        self.ueberall("start", ort="a2734-statistik", bereit=KARTE, tun="document.querySelector('.ls-amw .ls-info').click()",
                      danach="document.querySelector('.dialog .ls-stat-gruppe')")


class Wartet(Rundgang):
    def daten(self):
        super().daten()
        m = planung.bogen_neu(self.con, self.pid, kern.ENTWICKLER, "Bauen")
        planung.schritt_setzen(self.con, self.pid, "TL", titel="Bauen", agent="CC1", bogen_id=m)
        kern.frage_neu(self.con, self.pid, "TL", "entwickler", "Welche Farbe?", [("A", "rot"), ("B", "blau")], empfehlung="A",
                       grund="rot passt", pruefen=False)

    def test_wartet_auf_dich_fuehrt_nach_fuer_dich(self):
        self.groesse("handy")
        self.oeffnen("start", KARTE)
        n = self.con.execute("SELECT count(*) FROM frage WHERE an = 'entwickler' AND status = 'offen'").fetchone()[0]
        self.assertEqual(self.tab.js("document.querySelector('.ls-amw .ls-ziel').textContent.trim()"), f"Wartet auf dich · {n} Frage(n)")
        self.tab.js("document.querySelector('.ls-amw .ls-z-wartet').click()")
        self.warten("document.querySelector('#fuer-dich')")

    def test_rundgang(self):
        self.ueberall("start", ort="a2734-wartet-auf-dich", bereit=KARTE)


if __name__ == "__main__":
    unittest.main()
