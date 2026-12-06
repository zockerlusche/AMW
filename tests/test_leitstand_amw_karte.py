"""A2372 (Leitstand neu 2/4, Mockup D2646 Fassung 6, Marcel B2954, W2546): die AMW-Karte. Daten (amw/leitstand_amw.py, Schlüssel „amw“
in /api/leitstand, kein eigener Abruf): Kette Start › Bündeln › Test › Freigabe › Live aus den Bündel-Ereignissen, Herzschlag als
Ich-Sätze mit Bezug „M › TH › A“, Fortschritt des Gesamttests aus der Ausgabe (Lücke L1), „wartet, k von n bereit“ als Ereignis je
Bündel-Runde (Lücke L2), feste Zahl Abfragen. Seite: Karte nach der Zahlen-Zeile, Ziel, fünf Glieder, Takt-Zeile (A2389), Herzschlag mit
fester Höhe, Knöpfe Entscheidungen · Schritte, Maschinenraum. PC und Handy."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import json
import os
import sys
import unittest
from unittest import mock

from amw import buendel_auslieferung, db, leitstand_amw, leitstand_daten
from tests.rundgang import Rundgang
from tests.test_leitstand_daten import Grund

FERTIG = "document.querySelector('.ls-amw .ls-herz-liste li') && document.querySelector('.ls-zahlen:not(.platz)')"


def ereignis(con, pid, art, aufgabe=None, zeit=None, **werte):
    with db.schreiben(con):
        return db.einfuegen(con, "plan_ereignis", projekt_id=pid, zeit_utc=zeit or db.jetzt(), von="AMW", art=art, aufgabe_id=aufgabe,
                            text=json.dumps(werte, ensure_ascii=False))


def buendel(con, pid, schritte, zeit="2026-12-02T08:00:00Z"):
    """Ein Bündel-Ablauf: angestossen, zusammengesetzt (1.300.0 aus zwei Paketen), dann die weiteren Schritte."""
    ereignis(con, pid, "buendel_auslieferung", zeit=zeit, schritt="angestossen", grund="4 Pakete bereit (ab 4)")
    ereignis(con, pid, "buendel_auslieferung", zeit=zeit, schritt="zusammengesetzt", version="1.300.0", aufgaben=[11, 12], raus=[])
    for s in schritte:
        ereignis(con, pid, "buendel_auslieferung", zeit=zeit, **s)


class Daten(Grund):
    def test_kette_aus_den_buendel_schritten(self):
        ereignis(self.con, self.pid, "buendel_auslieferung", schritt="ausgeliefert", version="1.299.0")      # ein früherer Ablauf zählt nicht
        buendel(self.con, self.pid, [{"schritt": "gesamtlauf", "lauf": 7, "rc": 0}])
        k = leitstand_amw.karte(self.con, self.pid)
        self.assertEqual([s["schritt"] for s in k["kette"]], ["angestossen", "zusammengesetzt", "gesamtlauf"])
        self.assertTrue(k["offen"])
        self.assertEqual(k["ziel"], {"version": "1.300.0"})
        ereignis(self.con, self.pid, "buendel_auslieferung", schritt="freigabe")
        ereignis(self.con, self.pid, "buendel_auslieferung", schritt="ausgeliefert", version="1.300.0")
        k = leitstand_amw.karte(self.con, self.pid)
        self.assertFalse(k["offen"])
        self.assertEqual(set(k["ziel"]), {"letzte_utc", "x_h"})                        # „Ziel nächste Version, spätestens etwa …“

    def test_herzschlag_ich_saetze_mit_bezug(self):
        m = self.meilenstein("Laden")
        nr = self.con.execute("SELECT nr FROM bogen WHERE id = ?", (m,)).fetchone()[0]
        a = self.paket("Anmeldung", bogen=m)
        b = self.paket("Ohne Thema", bogen=m)
        ereignis(self.con, self.pid, "aufgabe_thema", aufgabe=a, thema=5, an=True)
        ereignis(self.con, self.pid, "headless_start", aufgabe=a, platz=2)
        ereignis(self.con, self.pid, "verteilt", aufgabe=b, agent="CC1", grund="frei; passt")
        ereignis(self.con, self.pid, "thema_gegenlesen", thema=5, fassung=2, modell="sonnet")
        ereignis(self.con, self.pid, "limit_halt")
        with db.schreiben(self.con):
            db.einfuegen(self.con, "plan_ereignis", projekt_id=self.pid, zeit_utc=db.jetzt(), von="AMW", art="nachgeweckt", text="4711")
        h = leitstand_amw.karte(self.con, self.pid)["herzschlag"]
        self.assertGreaterEqual(len(h), 5)
        je = {z["art"]: z for z in h}
        self.assertEqual(je["headless_start"]["bezug"], f"M{nr} › TH5 › A{a}")         # Bezug vollständig, wo es ihn gibt
        self.assertEqual(je["headless_start"]["w"], {"a": f"A{a}", "platz": 2})
        self.assertEqual(je["verteilt"]["bezug"], f"M{nr} › – › A{b}")                   # A2385 (W2563): immer dreistellig
        self.assertEqual(je["gegenlesen"]["bezug"], f"M{nr} › TH5 › –")                       # Meilenstein eines Themas über seine Pakete
        self.assertEqual(je["limit_halt"]["bezug"], "")                                   # ohne jeden Bezug leer
        self.assertEqual(je["nachgeweckt"]["w"], {"nr": "4711"})
        self.assertTrue(all(z["gruppe"] in leitstand_amw.GRUPPEN for z in h))
        self.assertEqual(h, sorted(h, key=lambda z: z["zeit"], reverse=True))            # neueste oben

    def test_fortschritt_des_gesamttests_aus_der_ausgabe(self):
        datei = os.path.join(self.ordner.name, "gesamt.txt")
        with open(datei, "w", encoding="utf-8", newline="\n") as f:
            f.write("Stand abc\n[1/40] test_a ok 2.0s (p1)\n[2/40] test_b ROT 3.0s (p2)\nFAIL: x\n[17/40] test_c ok 1.0s (p1)\nnoch etwas\n")
        with db.schreiben(self.con):
            lid = db.einfuegen(self.con, "lauf", projekt_id=self.pid, agent="AMW", beschreibung="Gesamtlauf Bündel 1.300.0 @abc", status="laeuft",
                               angemeldet_utc=db.jetzt(), start_utc=db.jetzt(), ergebnis_datei=datei)
        t = leitstand_amw.karte(self.con, self.pid)["test"]
        self.assertEqual((t["lauf"], t["n"], t["gesamt"]), (lid, 17, 40))
        self.assertIsNone(leitstand_amw.fortschritt("Ran 3 tests\nOK\n"))

    def test_wartet_k_von_n_als_ereignis_nur_bei_aenderung(self):
        """A2456 (A2433 Punkt 5/6): ohne den alten Auslöser-Wert n – n = bereit + fehlend; ein neu bereites Paket nennt die Herzschlag-Zeile."""
        self.assertTrue(buendel_auslieferung.wartet_merken(self.con, self.pid, [11, 12]))
        self.assertFalse(buendel_auslieferung.wartet_merken(self.con, self.pid, [11, 12]))   # gleiche Lage: kein neues Ereignis
        self.assertTrue(buendel_auslieferung.wartet_merken(self.con, self.pid, [11, 12, 13]))
        n = self.con.execute("SELECT count(*) FROM plan_ereignis WHERE art = 'buendel_wartet'").fetchone()[0]
        self.assertEqual(n, 2)
        k = leitstand_amw.karte(self.con, self.pid)
        self.assertEqual((k["wartet"]["bereit"], k["wartet"]["n"], k["wartet"]["pakete"]), (3, 3, [11, 12, 13]))
        self.assertIn(("wartet_neu", {"a": "A13", "k": 3, "n": 3}), [(z["art"], z["w"]) for z in k["herzschlag"]])

    def test_runde_ohne_anstoss_schreibt_die_lage(self):
        with mock.patch.object(buendel_auslieferung, "hindernis", return_value=None), \
                mock.patch("amw.kern.projekt_wahl", return_value="an"), \
                mock.patch("amw.buendel_zusammensetzen.kandidaten", return_value=[]), \
                mock.patch("amw.reihenfolge.berechnen", return_value=[{"zustand": "startklar", "agent": "CC1"}]), \
                mock.patch.object(buendel_auslieferung, "_letzte_auslieferung", return_value=db.jetzt()), \
                mock.patch.object(buendel_auslieferung, "volltest_min", return_value=50):   # A2456: langer Volltest – nachts
            self.assertEqual(buendel_auslieferung.runde(self.con, jetzt="2026-12-02T12:00:00Z"), [])   # nichts bereit – kein Anstoß
        w = leitstand_amw.karte(self.con, self.pid)["wartet"]
        self.assertEqual((w["bereit"], w["n"], w["wann"]), (0, 0, "live"))                  # A2467: grün geht sofort live

    def test_in_den_leitstand_daten(self):
        self.assertEqual(set(leitstand_daten.daten(self.con, self.pid)["amw"]),
                         {"kette", "offen", "wartet", "test", "ziel", "herzschlag", "schritte", "bahnen", "team", "saetze", "versuche"})   # team: A2373, saetze: A2374, versuche: A2389

    def zaehlen(self):
        eigene = []
        datei, dbdatei = (os.path.normcase(os.path.abspath(str(m.__file__))) for m in (leitstand_amw, db))

        def spur(sql):
            f = sys._getframe(1)
            while f is not None and os.path.normcase(os.path.abspath(f.f_code.co_filename)) == dbdatei:
                f = f.f_back
            if f is not None and os.path.normcase(os.path.abspath(f.f_code.co_filename)) == datei:
                eigene.append(sql)
        self.con.set_trace_callback(spur)
        try:
            leitstand_amw.karte(self.con, self.pid)
        finally:
            self.con.set_trace_callback(None)
        return len(eigene)

    def fuellen(self, n, m):
        for i in range(n):
            a = self.paket(f"P{i}", bogen=m)
            ereignis(self.con, self.pid, "headless_start", aufgabe=a, platz=1)
            ereignis(self.con, self.pid, "aufgabe_thema", aufgabe=a, thema=i % 7 + 1, an=True)

    def test_feste_zahl_abfragen(self):
        m = self.meilenstein("Laden")
        self.fuellen(10, m)
        klein = self.zaehlen()
        self.fuellen(150, m)
        gross = self.zaehlen()
        self.assertGreater(klein, 3)
        self.assertEqual(klein, gross)
        self.assertLessEqual(gross, 19)                 # gemessen 18 (L5129), A2381: +1 für Runden und Fäden – fest, wächst nicht mit den Paketen


class Seite(Rundgang):
    def daten(self):
        b = buendel_auslieferung
        with db.schreiben(self.con):
            lid = db.einfuegen(self.con, "lauf", projekt_id=self.pid, agent="AMW", beschreibung="Gesamtlauf Bündel 1.300.0 @abc", status="laeuft",
                               angemeldet_utc=db.jetzt(), start_utc=db.jetzt())
        buendel(self.con, self.pid, [], zeit=db.jetzt())
        for i in range(6):
            ereignis(self.con, self.pid, "nachgeweckt" if i % 2 else "limit_halt")
        b.wartet_merken(self.con, self.pid, [11, 12])                     # A2465 (aus Paket 2456): n = bereit + fehlend
        self.lid = lid

    def test_karte_mit_ziel_kette_runden_herzschlag(self):
        for g in ("pc", "handy"):
            self.groesse(g)
            self.oeffnen("start", FERTIG)
            k = ".ls-amw"
            self.assertEqual(self.tab.js(f"document.querySelector('{k} .ls-ziel').textContent.trim()"), "Ziel 1.300.0", g)
            glieder = self.tab.js(f"[...document.querySelectorAll('{k} .ls-glied')].map(x => x.textContent.trim())")
            self.assertEqual(len(glieder), 5, (g, glieder))
            for gl, wort in zip(glieder, ("Start", "Bündeln", "Test", "Freigabe", "Live")):
                self.assertIn(wort, gl, (g, glieder))
            self.assertIn("✓", glieder[0])                                                       # angestoßen: erledigt
            gekuerzt = self.tab.js(f"[...document.querySelectorAll('{k} .ls-glied')].filter(x => x.scrollWidth > x.clientWidth).map(x => x.textContent)")
            self.assertEqual(gekuerzt, [], g)                                                    # Bilder L5173: am Handy kein „Bün…“
            self.assertTrue(self.tab.js(f"document.querySelectorAll('{k} .ls-glied')[2].classList.contains('jetzt')"), g)   # Test läuft
            self.assertEqual(self.tab.js(f"document.querySelectorAll('{k} .ls-takt-zeile').length"), 1, g)   # A2389: Takt-Zeile statt Runden-Leiste
            zeilen = self.tab.js(f"[...document.querySelectorAll('{k} .ls-herz-liste li')].map(x => x.textContent)")
            self.assertGreaterEqual(len(zeilen), 5, g)
            self.assertTrue(any("Wochenlimit" in z for z in zeilen), zeilen)
            self.assertTrue(any("2 von 2" in z for z in zeilen), zeilen)
            self.assertFalse(self.tab.js(f"!!document.querySelector('{k} .ls-wort')"), g)       # Normalbetrieb: kein Status-Wort
            oben = self.tab.js("['.ls-zahlen', '.ls-amw'].map(s => Math.round(document.querySelector(s).getBoundingClientRect().top + scrollY))")
            self.assertEqual(oben, sorted(oben), g)                                              # nach der Zahlen-Zeile, auch am Handy

    def test_schritte_und_maschinenraum(self):
        self.groesse("pc")
        self.oeffnen("start", FERTIG)
        hoehe = self.tab.js("document.querySelector('.ls-herz-liste').getBoundingClientRect().height")
        self.tab.js("[...document.querySelectorAll('.ls-amw .ls-schalter button')][1].click()")
        self.warten(f"[...document.querySelectorAll('.ls-herz-liste li')].some(x => x.textContent.includes('L{self.lid}'))")
        self.assertEqual(self.tab.js("document.querySelector('.ls-herz-liste').getBoundingClientRect().height"), hoehe)   # feste Höhe
        self.tab.js("document.querySelector('.ls-amw .ls-maschinenraum').click()")
        self.warten("document.querySelector('#ls-fenster .ls-bahnen')")
        self.assertEqual(self.tab.js("document.querySelectorAll('#ls-fenster .ls-bahn').length"), 4)


if __name__ == "__main__":
    unittest.main()
