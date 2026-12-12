"""A2436 (Marcel 05.12. 13:33–13:37, TL #40268): Paket parken und fortsetzen als Knopf im Paket-Fenster – nur der Mensch.
Über den echten Weg: Klick im Fenster der Aufgabe (und im Seitenfenster des Projektwegs) → Rückfrage mit optionalem Grund →
Einstufung „geparkt“, der Agent bekommt einen Auftrag (weckt); „Fortsetzen“ → aktiv. Ein laufender oder angemeldeter Lauf des
Pakets bleibt unberührt (KR14) – das Fenster nennt ihn. Im Projektweg ist ein geparktes Paket markiert („Für dich › Geparkt“ bleibt, wie es ist).
Bilder PC/Handy hell/dunkel."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
from typing import Any

from amw import aktionen, db, kern, parken, planung, projektweg_seite, workbench
from tests.rundgang import Rundgang
from tests.test_aktualisieren import Grund


class Lage:
    con: Any
    pid: int
    a: int
    b: int
    m: int

    def daten(self):
        kern.agent_neu(self.con, self.pid, "CC1")
        self.m = planung.bogen_neu(self.con, self.pid, "TL", "Anmelden", abnahme="Vorführung")
        self.a = planung.schritt_setzen(self.con, self.pid, "TL", titel="Abmelden oben rechts", bogen_id=self.m, agent="CC1")
        self.b = planung.schritt_setzen(self.con, self.pid, "TL", titel="Passwort vergessen", bogen_id=self.m, agent="CC1", nach=[self.a])
        planung.bogen_status(self.con, self.pid, "TL", self.m, "aktiv")

    def einstufung(self, aid):
        return self.con.execute("SELECT einstufung FROM aufgabe WHERE id = ?", (aid,)).fetchone()[0]

    def an_cc1(self):
        return [dict(r) for r in self.con.execute("SELECT n.art, n.kurz, n.text, n.von FROM nachricht n JOIN empfang e"
                                                  " ON e.nachricht_id = n.id WHERE e.agent = 'CC1' ORDER BY n.id")]

    def lauf(self, aid, status="laeuft"):
        with db.schreiben(self.con):
            return db.einfuegen(self.con, "lauf", projekt_id=self.pid, agent="CC1", beschreibung="Tests", status=status,
                                angemeldet_utc=db.jetzt(), aufgabe_id=aid)


class Wirkung(Lage, Grund):                          # ohne Browser
    def setUp(self):
        super().setUp()
        self.daten()

    def test_parken_und_fortsetzen_wie_der_befehl(self):
        r = parken.aufgabe_parken(self.con, self.pid, kern.ENTWICKLER, self.a, True, "bis nach dem Abnahmetest")
        self.assertEqual((self.einstufung(self.a), r["geparkt"], r["lauf"]), ("geparkt", True, None))
        self.assertEqual(parken.geparkte_aufgaben(self.con, self.pid)[self.a]["grund"], "bis nach dem Abnahmetest")
        n = self.an_cc1()[-1]
        self.assertEqual((n["art"], n["von"]), ("auftrag", kern.ENTWICKLER))                        # weckt den Agenten
        self.assertIn(f"A{self.a}", n["kurz"])
        self.assertIn("bis nach dem Abnahmetest", n["kurz"] + (n["text"] or ""))
        r = parken.aufgabe_parken(self.con, self.pid, kern.ENTWICKLER, self.a, False)
        self.assertEqual((self.einstufung(self.a), r["geparkt"]), ("aktiv", False))
        self.assertNotIn(self.a, parken.geparkte_aufgaben(self.con, self.pid))

    def test_grund_ist_frei(self):
        parken.aufgabe_parken(self.con, self.pid, kern.ENTWICKLER, self.a, True, "")
        self.assertEqual(self.einstufung(self.a), "geparkt")

    def test_nur_der_mensch(self):
        for wer in ("TL", "CC1"):
            with self.assertRaises(kern.AmwFehler):
                parken.aufgabe_parken(self.con, self.pid, wer, self.a, True, "x")
        self.assertEqual(self.einstufung(self.a), "aktiv")

    def test_laufender_lauf_bleibt(self):
        lid = self.lauf(self.a)
        r = parken.aufgabe_parken(self.con, self.pid, kern.ENTWICKLER, self.a, True, None)
        self.assertEqual(r["lauf"], {"id": lid, "agent": "CC1"})
        self.assertEqual(self.con.execute("SELECT status FROM lauf WHERE id = ?", (lid,)).fetchone()[0], "laeuft")   # KR14
        self.assertIn(f"L{lid}", " ".join((n["kurz"] + " " + (n["text"] or "")) for n in self.an_cc1()))

    def test_fertige_nicht(self):
        with db.schreiben(self.con):
            self.con.execute("UPDATE aufgabe SET status = 'fertig', beleg = 'x' WHERE id = ?", (self.a,))
        with self.assertRaises(kern.AmwFehler):
            parken.aufgabe_parken(self.con, self.pid, kern.ENTWICKLER, self.a, True, None)

    def test_daten_im_fenster(self):
        e = workbench.daten_aufgabe(self.con, self.pid, self.a)["eingriffe"]
        self.assertEqual((e["geparkt"], e["lauf"]), (None, None))
        lid = self.lauf(self.a, "angemeldet")
        parken.aufgabe_parken(self.con, self.pid, kern.ENTWICKLER, self.a, True, "Probe")
        e = workbench.daten_aufgabe(self.con, self.pid, self.a)["eingriffe"]
        self.assertEqual((e["geparkt"]["grund"], e["lauf"]), ("Probe", {"id": lid, "agent": "CC1"}))

    def test_api_der_seite(self):
        r = aktionen.ausfuehren(self.con, self.pid, "/api/plan/parken", {"aufgabe": self.a, "an": True, "grund": "Probe"})
        self.assertEqual((r["ok"], r["geparkt"], self.einstufung(self.a)), (True, True, "geparkt"))
        aktionen.ausfuehren(self.con, self.pid, "/api/plan/parken", {"aufgabe": self.a, "an": False})
        self.assertEqual(self.einstufung(self.a), "aktiv")

    def test_projektweg_markiert(self):
        parken.aufgabe_parken(self.con, self.pid, kern.ENTWICKLER, self.a, True, "Probe")
        pakete = {p["id"]: p for ms in projektweg_seite.daten(self.con, self.pid)["fein"]["meilensteine"] for p in ms["pakete"]}
        self.assertEqual((pakete[self.a]["geparkt"], pakete[self.b]["geparkt"]), (True, False))


FENSTER = "[...document.querySelectorAll('.dialog')].pop()"


class Fenster(Lage, Rundgang):
    def dialog(self, aid, bereit):
        self.groesse("pc")
        self.oeffnen("planung", "typeof aufgabeDialog === 'function'")
        self.tab.js(f"aufgabeDialog({aid})")
        self.warten(f"{FENSTER}.querySelector('{bereit}')")

    def test_mensch_parkt_im_fenster_und_setzt_fort(self):
        self.dialog(self.a, "[data-eg=parken]")
        self.tippen(".dialog [data-eg=parken]")
        self.rueckfrage(True, "bis nach dem Abnahmetest")
        self.warten(f"{FENSTER}.querySelector('[data-eg=fortsetzen]')")
        self.assertEqual(self.einstufung(self.a), "geparkt")
        self.assertEqual(self.an_cc1()[-1]["art"], "auftrag")
        self.assertIn("bis nach dem Abnahmetest", self.tab.js(f"{FENSTER}.querySelector('.eg-geparkt').textContent"))
        self.tippen(".dialog [data-eg=fortsetzen]")
        self.warten(f"{FENSTER}.querySelector('[data-eg=parken]')")
        self.assertEqual(self.einstufung(self.a), "aktiv")

    def test_ohne_grund(self):
        self.dialog(self.a, "[data-eg=parken]")
        self.tippen(".dialog [data-eg=parken]")
        self.rueckfrage(True)
        self.warten(f"{FENSTER}.querySelector('[data-eg=fortsetzen]')")
        self.assertEqual(self.einstufung(self.a), "geparkt")

    def test_abbrechen_tut_nichts(self):
        self.dialog(self.a, "[data-eg=parken]")
        self.tippen(".dialog [data-eg=parken]")
        self.rueckfrage(False)
        self.assertEqual(self.einstufung(self.a), "aktiv")
        self.assertEqual([n for n in self.an_cc1() if n["art"] == "auftrag"], [])

    def test_lauf_laeuft_weiter(self):
        lid = self.lauf(self.a)
        parken.aufgabe_parken(self.con, self.pid, kern.ENTWICKLER, self.a, True, "Probe")
        self.dialog(self.a, "[data-eg=fortsetzen]")
        self.assertIn(f"L{lid}", self.tab.js(f"{FENSTER}.querySelector('.eg-lauf').textContent"))
        self.assertIn("CC1", self.tab.js(f"{FENSTER}.querySelector('.eg-lauf').textContent"))

    def test_projektweg_fenster_und_markierung(self):
        parken.aufgabe_parken(self.con, self.pid, kern.ENTWICKLER, self.a, True, "Probe")
        self.groesse("pc")
        self.oeffnen("projektweg", "document.querySelector('.pjw-suche input')")
        # A2594: der Projektweg klappt nur den Schritt auf, der dran ist – das Paket über die Suche öffnen wie der Mensch
        self.stabil("document.querySelector('.pjw-baum')")
        self.tab.js(f"{{ const f = document.querySelector('.pjw-suche'); f.elements.a.value = 'A{self.a}'; f.requestSubmit(); }} true")
        # A2731: das geparkte Paket steht unter „Zurückgestellt“ seines Schritts – die Suche öffnet die Gruppe und markiert die Zeile
        zeile = f"document.querySelector('.pjw-zurueckgestellt[open] .pjw-zg-zeile.gesucht[data-ding=\"A{self.a}\"]')"
        self.warten(zeile, 10)
        self.assertFalse(self.tab.js(f"!!document.querySelector('.pjw-zg-zeile[data-ding=\"A{self.b}\"]')"))   # das andere ist nicht geparkt
        self.tab.js(f"{zeile}.querySelector('a.verweis:not(.nr)').click()")      # der Titel – seit A2733 sind die Nummern im Pfad eigene Links
        self.warten("document.querySelector('#pjw-fenster [data-eg=fortsetzen]')")
        self.tippen("#pjw-fenster [data-eg=fortsetzen]")
        self.warten(f"!document.querySelector('.pjw-zg-zeile[data-ding=\"A{self.a}\"]')")
        self.assertEqual(self.einstufung(self.a), "aktiv")

    def test_bilder(self):
        lid = self.lauf(self.a)
        parken.aufgabe_parken(self.con, self.pid, kern.ENTWICKLER, self.a, True, "bis nach dem Abnahmetest")
        self.ueberall("planung", "a2436-geparkt", bereit="typeof aufgabeDialog === 'function'", tun=f"aufgabeDialog({self.a})",
                      danach="document.querySelector('.dialog .eg-geparkt')")
        self.assertTrue(lid)
        self.ueberall("planung", "a2436-parken", bereit="typeof aufgabeDialog === 'function'", tun=f"aufgabeDialog({self.b})",
                      danach="document.querySelector('.dialog [data-eg=parken]')")


if __name__ == "__main__":
    import unittest
    unittest.main()
