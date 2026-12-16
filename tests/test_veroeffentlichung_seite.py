"""A1928 (TH158) in der Seite, seit A2679 (Marcel 08.12. 06:46): Das Abschluss-Ja im Projektweg ist die Freigabe zur Veröffentlichung.
Der obere Knopf „„…“ ist fertig – abnehmen [Abnehmen]“ (A2389) ist weg – im Projektweg, auf der Startseite und unter „Für dich“. Nach
dem Ja steht im Projektweg › Abschluss nur eine Zeile als Wert: „veröffentlicht 1.154.0“ – seit A2942 im Seitenfenster des
Meilensteins (Feld „Veröffentlicht“, A3087). Bilder PC/Handy hell/dunkel über AMW_RUNDGANG_BILDER."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import json

from amw import db, kern, veroeffentlichung
from tests.rundgang import Rundgang


class Abnahme(Rundgang):
    def daten(self):
        with db.schreiben(self.con):
            db.einfuegen(self.con, "plan_ereignis", projekt_id=self.pid, zeit_utc="2026-11-22T01:00:00Z", von="CCamw",
                         art=veroeffentlichung.LOKAL, text=json.dumps({"version": "1.154.0", "sha": "d507c67"}))
            self.bogen = db.einfuegen(self.con, "bogen", projekt_id=self.pid, nr=50, titel="AMW 2.0 Stufe 1 – Mischbetrieb",
                                      status="fertig", angelegt_von="TL", angelegt_utc="2026-11-01T08:00:00Z",
                                      fertig_utc="2026-11-22T02:00:00Z")

    def abgeschlossen(self):
        """Das Abschluss-Ja des Menschen, die Abnahme daraus und die Veröffentlichung durch die Runde (hier als Ereignisse)."""
        with db.schreiben(self.con):
            db.einfuegen(self.con, "plan_ereignis", projekt_id=self.pid, zeit_utc="2026-11-22T03:00:00Z", von=kern.ENTWICKLER,
                         art="meilenstein_frei", bogen_id=self.bogen, text=json.dumps({"bogen": self.bogen, "art": "abschluss", "an": True}))
            db.einfuegen(self.con, "plan_ereignis", projekt_id=self.pid, zeit_utc="2026-11-22T03:00:00Z", von=kern.ENTWICKLER,
                         art=veroeffentlichung.ABNAHME, bogen_id=self.bogen,
                         text=json.dumps({"text": "M50 abgenommen", "quelle": veroeffentlichung.QUELLE_JA}))
            db.einfuegen(self.con, "plan_ereignis", projekt_id=self.pid, zeit_utc="2026-11-22T03:01:00Z", von="AMW",
                         art=veroeffentlichung.FERTIG, bogen_id=self.bogen,
                         text=json.dumps({"version": "1.154.0", "versionen": ["1.154.0"], "bogen": self.bogen}))

    BEREIT = "zustand.start && document.querySelector('#fuer-dich')"
    ABSCHLUSS = "zustand.pwSicht = PW_SCHRITTE.indexOf('abschluss'); zustand.pwOffen = true; pwStand = null; void zeige('projektweg', true)"
    WERT = ("[...document.querySelectorAll('.pjw-sf-feld')].find(f => f.querySelector('h4')?.textContent === t('sa_veroeffentlicht'))"
            "?.querySelector('div')")                                                  # A3087: Seitenfenster des Meilensteins (A2942)

    def fenster(self):
        return f"zustand.pwFenster = {{ art: 'sa', id: {self.bogen} }}; {self.ABSCHLUSS}"

    def test_kein_zweiter_knopf(self):
        self.oeffnen("fuerdich", self.BEREIT)
        self.assertFalse(self.tab.js("!!document.querySelector('.ab-zeile')"))
        self.tab.js(self.ABSCHLUSS)
        self.warten("document.querySelector('.pjw-ast.auf[data-schritt=abschluss]')")      # leer bleibt leer (Paket 2573): ohne Inhalt keine .pjw-ansicht
        self.assertFalse(self.tab.js("!!document.querySelector('.ab-zeile')"))               # auch im Projektweg nicht
        self.assertNotIn("ist fertig – abnehmen", self.tab.js("document.body.textContent"))

    def test_nach_dem_ja_veroeffentlicht_als_wert(self):
        self.abgeschlossen()
        self.oeffnen("fuerdich", self.BEREIT)
        self.tab.js(self.fenster())
        self.warten(self.WERT)
        self.assertEqual(self.tab.js(f"{self.WERT}.textContent"), "veröffentlicht 1.154.0")
        self.assertFalse(self.tab.js("!!document.querySelector('.ab-zeile')"))

    def test_bilder(self):
        self.abgeschlossen()
        for g in ("pc", "handy"):
            for th in ("hell", "dunkel"):
                self.assertEqual(self.besuchen("fuerdich", "a2679-projektweg-abschluss-veroeffentlicht", bereit=self.BEREIT, tun=self.fenster(),
                                               danach=f"(e => !!e && (e.scrollIntoView({{ block: 'center' }}), true))({self.WERT})",   # am Handy: ins Bild
                                               g=g, t=th), [], f"{g} {th}")
