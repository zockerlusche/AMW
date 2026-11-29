"""A2228: Live-Protokoll für den Leitstand v4 (amw/leitstand_protokoll.py) – alle sieben Arten in einem Strom, neueste zuerst,
je Eintrag Projekt, Paket, Agent, Art; nur Werte, höchstens eine Abfrage je Quelle."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import unittest

from amw import db, leitstand_protokoll as lp, pause, waechter
from tests.test_leitstand_daten import Grund, um

FELDER = {"id", "zeit_utc", "art", "was", "projekt", "gegenstand", "paket", "agent", "grund"}


class Protokoll(Grund):
    def strom(self, **kw):
        return lp.strom(self.con, self.pid, **kw)

    def art(self, art):
        return [e for e in self.strom() if e["art"] == art]

    def pruefung(self, aid, minute, ergebnis="offen", bemerkung=None, ende=None):
        with db.schreiben(self.con):
            return db.einfuegen(self.con, "pruefung", projekt_id=self.pid, aufgabe_id=aid, zweig="z", sha="abcdef123456", bauer="CC1", pruefer="CC2",
                                ergebnis=ergebnis, bemerkung=bemerkung, angefragt_utc=um(minute), ergebnis_utc=um(ende) if ende is not None else None)

    def sperre(self, minute, aufgehoben=None, gilt="CC1", art="halt"):
        with db.schreiben(self.con):
            return db.einfuegen(self.con, "sperre", projekt_id=self.pid, art=art, gilt_fuer=gilt, von="TL", text="Halt  bitte",
                                seit_utc=um(minute), aufgehoben_utc=um(aufgehoben) if aufgehoben is not None else None)

    # --- je Art ------------------------------------------------------------------------------------------------------------

    def test_1_entscheidung_der_verteilung(self):
        a = self.paket("Kasse")
        b = self.paket("Bon", p=True)
        self.ereignis("verteilt", um(-30), {"agent": "CC2"}, aufgabe=a)
        self.ereignis("headless_start", um(-20), {"von": "AMW"}, aufgabe=b)
        e = self.art("entscheidung")
        self.assertEqual([(x["was"], x["paket"], x["gegenstand"], x["agent"]) for x in e],
                         [("headless_start", f"A{b}", f"A{b}", "Headless"), ("verteilt", f"A{a}", f"A{a}", "CC2")])
        self.assertTrue(all(x["projekt"] == "Laden" for x in e))

    def test_2_pruefbitten_gestellt_gruen_rot_ersetzt(self):
        a = self.paket("Kasse")
        p1 = self.pruefung(a, -50, "rot", "veraltet – ersetzt durch P9 (grün)", ende=-10)
        p2 = self.pruefung(a, -40, "rot", "Test fehlt", ende=-30)
        p3 = self.pruefung(a, -20, "gruen", "passt", ende=-5)
        p4 = self.pruefung(a, -1)
        e = self.art("pruefung")
        self.assertEqual([(x["was"], x["gegenstand"]) for x in e],
                         [("gestellt", f"P{p4}"), ("gruen", f"P{p3}"), ("ersetzt", f"P{p1}"), ("gestellt", f"P{p3}"), ("rot", f"P{p2}"),
                          ("gestellt", f"P{p2}"), ("gestellt", f"P{p1}")])
        gruen = next(x for x in e if x["was"] == "gruen")
        self.assertEqual((gruen["grund"], gruen["agent"], gruen["paket"]), ("passt", "CC2", f"A{a}"))
        self.assertEqual(next(x for x in e if x["was"] == "rot")["grund"], "Test fehlt")
        self.assertEqual(e[0]["agent"], "CC1")                                    # gestellt hat der Bauer

    def test_3_rueckmeldung_und_e_zeile(self):
        a = self.paket("Bon", p=True)
        self.ereignis("paket_ergebnis", um(-9), {"quelle": "p", "meldung": {"status": "blockiert", "zusammenfassung": "x", "frage": "Welche Datei?"}},
                      aufgabe=a, von="CC1")
        self.ereignis("paket_entscheidung", um(-8), {"zeile": "E5", "code": "abnahme/rot", "grund": "Test rot"}, aufgabe=a)
        e = self.art("rueckmeldung")
        self.assertEqual([(x["was"], x["grund"], x["agent"]) for x in e], [("E5", "Test rot", "Headless"), ("blockiert", "Welche Datei?", "Headless")])
        self.assertEqual((e[0]["zeile"], e[0]["code"], e[1]["herkunft"]),("E5", "abnahme/rot", "p"))
        self.assertTrue(all(x["paket"] == f"A{a}" for x in e))

    def test_4_absage_des_waechters_mit_regel(self):
        a = self.paket("Bon", p=True)
        self.ereignis("waechter", um(-5), f"A{a} nicht gestartet, Regel 2: Dateikonflikt mit A1", aufgabe=a)
        self.ereignis("waechter", um(-4), f"A{a} gestartet", aufgabe=a)            # keine Absage – nicht im Strom
        e = self.art("waechter")
        self.assertEqual([(x["was"], x["regel"], x["grund"], x["paket"]) for x in e], [("absage", 2, "Dateikonflikt mit A1", f"A{a}")])

    def test_5_laeufe_gestartet_und_fertig_mit_rc(self):
        a = self.paket("Kasse")
        l1 = self.lauf("Gesamtlauf", 60, aufgabe=a)
        l2 = self.lauf("Probe", 30, agent="CC2")
        with db.schreiben(self.con):
            self.con.execute("UPDATE lauf SET status = 'fertig', ende_utc = ?, rc = 1 WHERE id = ?", (um(-10), l1))
        self.lauf("angemeldet", 0, status="angemeldet")
        with db.schreiben(self.con):
            self.con.execute("UPDATE lauf SET start_utc = NULL WHERE status = 'angemeldet'")
        e = self.art("lauf")
        self.assertEqual([(x["was"], x["gegenstand"], x["agent"]) for x in e],
                         [("fertig", f"L{l1}", "CC1"), ("gestartet", f"L{l2}", "CC2"), ("gestartet", f"L{l1}", "CC1")])
        self.assertEqual((e[0]["rc"], e[0]["grund"], e[0]["status"], e[0]["paket"]), (1, "Rückgabewert 1", "fertig", f"A{a}"))   # A2311

    def test_6_halt_weiter_pause_wartung(self):
        self.sperre(-50, aufgehoben=-40)
        self.sperre(-45, art="hinweis")                                             # ein Hinweis ist kein Halt
        self.ereignis(pause.AN, um(-30), {"grund": "Mittag", "bis": um(30)}, von="TL")
        self.ereignis(pause.AUS, um(-20), {"durch": "TL"}, von="TL")
        self.ereignis("waechter_weiter", um(-15), "Wartungsmodus und Pause aufgehoben", von="TL")
        waechter.wartung_an("Auslieferung")
        self.addCleanup(waechter.wartung_aus)
        e = self.art("halt")
        self.assertEqual([x["was"] for x in e], ["wartung", "weiter", "pause_aus", "pause", "weiter", "halt"])
        self.assertEqual(e[0]["grund"], "Auslieferung")
        self.assertEqual((e[3]["grund"], e[3]["agent"], e[3]["bis"]), ("Mittag", "TL", um(30)))
        self.assertEqual((e[-1]["agent"], e[-1]["grund"]), ("CC1", "Halt bitte"))

    def test_7_abschlusspruefungen(self):
        bid = self.meilenstein("Kasse")
        nr = self.con.execute("SELECT nr FROM bogen WHERE id = ?", (bid,)).fetchone()[0]
        self.ereignis("abschluss_ergebnis", um(-30), {"ok": True}, bogen=bid)
        self.ereignis("abschluss_ergebnis", um(-20), {"angelegt": [1, 2]}, bogen=bid)
        self.ereignis("abschluss_ergebnis", um(-10), {"fehler": "irgendwas"}, bogen=bid)
        self.ereignis("abschluss_bericht", um(-5), {"bogen": bid, "dokument": 7}, bogen=bid)
        e = self.art("abschluss")
        self.assertEqual([(x["was"], x["gegenstand"]) for x in e], [("bericht", f"M{nr}"), ("fehler", f"M{nr}"), ("nacharbeit", f"M{nr}"), ("erfuellt", f"M{nr}")])
        self.assertEqual(e[2]["grund"], "2")
        self.assertIsNone(e[0]["paket"])

    # --- ein Strom ---------------------------------------------------------------------------------------------------------

    def bestand(self, n=1):
        bid = self.meilenstein("Kasse")
        for i in range(n):
            a = self.paket(f"Paket {i}", p=True, bogen=bid)
            self.ereignis("verteilt", um(-100 + i), {"agent": "CC1"}, aufgabe=a)
            self.ereignis("paket_ergebnis", um(-90 + i), {"quelle": "p", "meldung": {"status": "erledigt"}}, aufgabe=a)
            self.ereignis("waechter", um(-80 + i), f"A{a} nicht gestartet, Regel 7: Wartung", aufgabe=a)
            self.pruefung(a, -70 + i, "gruen", "ok", ende=-60 + i)
            l = self.lauf("Lauf", 50 - i, aufgabe=a)
            with db.schreiben(self.con):
                self.con.execute("UPDATE lauf SET status = 'fertig', ende_utc = ?, rc = 0 WHERE id = ?", (um(-40 + i), l))
            self.sperre(-30 + i, aufgehoben=-25 + i)
        self.ereignis(pause.AN, um(-20), {"grund": "x"}, von="TL")
        self.ereignis("abschluss_ergebnis", um(-10), {"ok": True}, bogen=bid)

    def test_alle_sieben_arten_neueste_zuerst_mit_feldern(self):
        self.bestand()
        s = self.strom()
        self.assertEqual({e["art"] for e in s}, set(lp.ARTEN))
        zeiten = [e["zeit_utc"] for e in s]
        self.assertEqual(zeiten, sorted(zeiten, reverse=True))
        for e in s:
            self.assertLessEqual(FELDER, set(e))
            self.assertIn(e["art"], lp.ARTEN)
            self.assertEqual(e["projekt"], "Laden")
            self.assertNotIn("_rang", e)
        self.assertEqual(len({e["id"] for e in s}), len(s))

    def test_grenze(self):
        self.bestand(3)
        s = self.strom(grenze=5)
        self.assertEqual(len(s), 5)
        self.assertEqual(s, self.strom()[:5])

    def test_anderes_projekt_fehlt(self):
        fremd = self.projekt("Fremd")
        self.ereignis("verteilt", um(-1), {"agent": "CC1"}, pid=fremd)
        self.assertEqual(self.strom(), [])

    def test_eine_abfrage_je_quelle_auch_bei_vielen(self):
        def zaehlen():
            n = []
            self.con.set_trace_callback(n.append)
            try:
                self.strom()
            finally:
                self.con.set_trace_callback(None)
            return len([x for x in n if x.lstrip().upper().startswith("SELECT")])
        self.bestand(1)
        klein = zaehlen()
        self.bestand(6)
        self.assertLessEqual(klein, 5)                    # Projekt, plan_ereignis, pruefung, lauf, sperre
        self.assertEqual(zaehlen(), klein)


if __name__ == "__main__":
    unittest.main()
