"""A2374 (Leitstand neu 4/4, Mockup D2646 Fassung 6, Marcel B2954, TL #38437): Pakete – nur „Als Nächstes“ und „Heute fertig“ (ohne
„In Arbeit“: das steht im Team). Je Paket der Satz für den Menschen aus hinweis statt des technischen Titels; fehlt er, der Titel gekürzt
mit Lücken-Marke. Rechts der Zustand als Wert. Unter AMW und Team, PC und Handy."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import unittest

from amw import db, kern, planung
from tests.rundgang import Rundgang

FERTIG = "document.querySelector('.ls-pakete:not(.platz)') && document.querySelector('.ls-amw:not(.platz)')"


class Pakete(Rundgang):
    def daten(self):
        kern.agent_neu(self.con, self.pid, "CC1")
        b = planung.bogen_neu(self.con, self.pid, "TL", "Laden", ziel="Z", abnahme="Vorführung")
        planung.bogen_status(self.con, self.pid, "TL", b, "aktiv")
        self.mit = planung.schritt_setzen(self.con, self.pid, "TL", titel="lsAmw: Kette aus buendel_auslieferung", groesse="S", art="mechanisch",
                                          bogen_id=b, agent="CC1")
        self.ohne = planung.schritt_setzen(self.con, self.pid, "TL", titel="Technischer Titel ohne Satz für Menschen, der sehr lang ist und gekürzt wird",
                                           groesse="S", art="mechanisch", bogen_id=b)
        self.fertig = kern.aufgabe_neu(self.con, self.pid, "TL", "erledigt_heute()", agent="CC1")
        with db.schreiben(self.con):
            self.con.execute("UPDATE aufgabe SET hinweis = ? WHERE id = ?", ("Die AMW zeigt, wo das Bündel gerade steht.", self.mit))
            self.con.execute("UPDATE aufgabe SET hinweis = ?, status = 'fertig', beleg = 'abc1234', fertig_utc = ? WHERE id = ?",
                             ("Heute fertig: der Leitstand springt nicht mehr.", db.jetzt(), self.fertig))

    def test_zwei_gruppen_satz_aus_hinweis(self):
        for g in ("pc", "handy"):
            self.groesse(g)
            self.oeffnen("start", FERTIG)
            p = ".ls-pakete"
            self.assertEqual(self.tab.js(f"[...document.querySelectorAll('{p} .ls-grp')].map(x => x.textContent)"), ["Als Nächstes", "Heute fertig · 1"], g)
            self.assertNotIn("In Arbeit", self.tab.js(f"document.querySelector('{p}').textContent"))
            zeile = self.tab.js(f"document.querySelector('{p} .ls-pk[data-nr=A{self.mit}]').textContent")
            self.assertIn("Die AMW zeigt, wo das Bündel gerade steht.", zeile)              # Satz statt technischem Titel
            self.assertNotIn("buendel_auslieferung", zeile)
            self.assertEqual(self.tab.js(f"document.querySelector('{p} .ls-pk[data-nr=A{self.mit}] .wer').textContent"), "CC1")   # A2433: Agent vorn
            self.assertIn("wartet auf CC1", zeile)                                            # Zustand als Wert, in Klartext
            ohne = f"document.querySelector('{p} .ls-pk[data-nr=A{self.ohne}]')"
            self.assertTrue(self.tab.js(f"!!{ohne}.querySelector('.ls-luecke-marke')"), g)   # Lücke sichtbar
            self.assertIn("…", self.tab.js(f"{ohne}.textContent"))
            self.assertIn("Heute fertig: der Leitstand springt nicht mehr.", self.tab.js(f"document.querySelector('{p} .ls-heute').textContent"))
            oben = self.tab.js("['.ls-amw-reihe', '.ls-pakete'].map(s => Math.round(document.querySelector(s).getBoundingClientRect().top + scrollY))")
            self.assertEqual(oben, sorted(oben), g)


if __name__ == "__main__":
    unittest.main()
