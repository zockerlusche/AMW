"""A2198 (TH161, #34944 d): p-Pakete gehen nur an Headless (Disponent). Nur wenn die Headless gesperrt sind (Wächter-Regel 8
9/17 Pause, 10 keine Plätze), darf ein startklares p-Paket an einen freien Fenster-Coder – das Paket wird Art agent
(sonst startete der Disponent es zusätzlich), der Lead bekommt „p-Paket A… an <Coder>, weil Headless gesperrt: <Grund>“.
agent-Pakete unverändert. Dazu der Haltepunkt aus A2309: ein angemeldeter oder laufender Lauf des Agenten ist Aktivität – keine
Ruhig-Meldung, die Stille zählt ab dem Lauf-Ende (seit A2316 in aktivitaet_agent); A2198 ergänzt den Lauf eines anderen zum Paket."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import sqlite3
import time
import unittest
from unittest import mock

from amw import arbeitspaket, db, kern, verteilen, waechter
from tests import test_dienst as td
from tests.test_a2160_ruhig import iso
from tests.test_verteilen import Grund

FREI = {"ok": True, "regel": None, "grund": None, "warten": False}


class PNurHeadless(Grund):
    def p_paket(self, titel="Liste schneller machen", rang=50):
        aid = self.aufgabe(titel, rang=rang, art="mechanisch")
        with db.schreiben(self.con):
            self.con.execute("UPDATE aufgabe SET pruefbefehl = 'python -m unittest tests.test_x', dateibereich = 'amw/x.py' WHERE id = ?",
                             (aid,))
        arbeitspaket.setzen(self.con, self.pid, "TL", aid, art="p")
        arbeitspaket.zustand_setzen(self.con, self.pid, "TL", aid, "startklar")
        return aid

    def test_headless_frei_p_bleibt_beim_disponenten(self):
        kern.projekt_einstellen(self.con, self.pid, "TL", verteilen="an")
        a = self.p_paket()
        with mock.patch.object(waechter, "pruefen", return_value=FREI):
            self.assertEqual(verteilen.verteilen(self.con, self.pid), [])
            self.assertEqual(verteilen.p_ausweich(self.con, self.pid), {})
        self.assertIsNone(self.agent_von(a))
        f = arbeitspaket.lesen(self.con, a)
        self.assertEqual((f["art"], f["zustand"]), ("p", "startklar"))
        self.assertEqual(self.post("TL"), [])

    def test_sperre_ohne_bezug_zu_den_headless_haelt_das_p_paket_zurueck(self):
        kern.projekt_einstellen(self.con, self.pid, "TL", verteilen="an")
        a = self.p_paket()
        for regel in (2, 4, 5, 16):                              # Bereiche, belegt, gesperrter Bereich, nacheinander: kein Ausweichen
            with self.subTest(regel=regel), mock.patch.object(waechter, "pruefen", return_value=waechter._nein(regel)):
                self.assertEqual(verteilen.verteilen(self.con, self.pid), [])
        self.assertIsNone(self.agent_von(a))

    def test_ohne_plaetze_an_den_fenster_coder_mit_meldung(self):
        kern.projekt_einstellen(self.con, self.pid, "TL", verteilen="an")
        a = self.p_paket()                                       # echter Wächter: keine Headless-Plätze eingerichtet (Regel 10)
        aus = verteilen.verteilen(self.con, self.pid)
        self.assertEqual(self.agent_von(a), "CC1", aus)
        f = arbeitspaket.lesen(self.con, a)
        self.assertEqual((f["art"], f["zustand"]), ("agent", None))           # der Disponent startet es nicht zusätzlich
        kurz = [k for _, k, _ in self.post("TL", "meldung")]
        self.assertEqual(kurz, [f"p-Paket A{a} an CC1, weil Headless gesperrt: {waechter.REGELN[10]}"])
        self.assertIn(f"p-Paket, Headless gesperrt: {waechter.REGELN[10]}", self.post("CC1", "auftrag")[-1][2])

    def test_wochenlimit_haelt_das_p_paket_zurueck(self):
        """P1048: Regel 8 ist ein Kostenhalt für alle – kein Fenster-Coder und kein Lead (den limithalt nicht anhält) überbrückt ihn."""
        kern.projekt_einstellen(self.con, self.pid, "TL", verteilen="an")
        a = self.p_paket()
        with mock.patch.object(waechter, "pruefen", return_value=waechter._nein(8, "96 % verbraucht, Grenze 95 %")):
            verteilen.verteilen(self.con, self.pid)
        self.assertIsNone(self.agent_von(a))
        self.assertEqual(arbeitspaket.lesen(self.con, a)["art"], "p")
        self.assertFalse([k for _, k, _ in self.post("TL", "meldung") if k.startswith("p-Paket")])

    def test_pause_sperrt_die_headless(self):
        kern.projekt_einstellen(self.con, self.pid, "TL", verteilen="an")
        for regel, zusatz in ((9, None), (17, "Ausfall anmeldung")):
            with self.subTest(regel=regel):
                a = self.p_paket(f"Paket Regel {regel}")
                with mock.patch.object(waechter, "pruefen", return_value=waechter._nein(regel, zusatz)):
                    verteilen.verteilen(self.con, self.pid)
                self.assertEqual(self.agent_von(a), "CC1")
                self.assertIn(f"p-Paket A{a} an CC1, weil Headless gesperrt: {waechter._nein(regel, zusatz)['grund']}"[:200],
                              [k for _, k, _ in self.post("TL", "meldung")])
                with db.schreiben(self.con):                     # CC1 wieder frei für die nächste Regel
                    self.con.execute("UPDATE aufgabe SET status = 'fertig', beleg = 'abc1234' WHERE id = ?", (a,))

    def test_vorschlag_nennt_paket_agent(self):
        a = self.p_paket()
        with mock.patch.object(waechter, "pruefen", return_value=waechter._nein(10)):     # keine Plätze (8 sperrt seit P1048 nicht mehr)
            self.assertIn(f"Vorschlag A{a} an CC1", verteilen.verteilen(self.con, self.pid)[0])
        _, kurz, text = self.post("TL", "frage")[-1]
        self.assertIn(f"amw aufgabe aendern {a} --agent CC1 --paket agent", text)
        self.assertIn("p-Paket, Headless gesperrt:", text)
        self.assertEqual(arbeitspaket.lesen(self.con, a)["art"], "p")          # nur vorgeschlagen – nichts umgestellt

    def test_agent_pakete_unveraendert(self):
        kern.projekt_einstellen(self.con, self.pid, "TL", verteilen="an")
        a = self.aufgabe("Normales Paket", art="mechanisch")
        with mock.patch.object(waechter, "pruefen", return_value=waechter._nein(8, "96 %")) as w:
            verteilen.verteilen(self.con, self.pid)
        w.assert_not_called()                                    # ohne p-Paket fragt die Verteilung den Wächter gar nicht
        self.assertEqual(self.agent_von(a), "CC1")
        self.assertEqual([k for _, k, _ in self.post("TL", "meldung")], [f"Verteilt: A{a} an CC1"])
        self.assertNotIn("Headless", self.post("CC1", "auftrag")[-1][2])


class RuhigMitLauf(unittest.TestCase):
    con: sqlite3.Connection
    pid: int
    t0: float
    aid: int
    setUp, tearDown, anmelden = td.Wecker.setUp, td.Wecker.tearDown, td.Wecker.anmelden   # wie test_a2160_ruhig, ohne dessen Tests

    def uhr(self, minuten):
        return self.t0 + minuten * 60

    def vorbereiten(self, wer="CC1"):
        self.t0 = time.time()
        self.anmelden(wer)
        self.aid = kern.aufgabe_neu(self.con, self.pid, "TL", "Speichern bauen", wer)
        kern.aufgabe_status(self.con, self.pid, wer, self.aid, "start")

    def lauf(self, status, **zeiten):
        with db.schreiben(self.con):
            return db.einfuegen(self.con, "lauf", projekt_id=self.pid, agent="CC1", beschreibung="Tests", status=status,
                                angemeldet_utc=iso(self.uhr(0)), **zeiten)

    def test_wartender_lauf_zaehlt_als_aktivitaet(self):
        self.vorbereiten()
        lid = self.lauf("angemeldet")
        self.assertEqual(verteilen.ruhig(self.con, self.pid, self.uhr(200)), [])          # über 90 min in der Schlange
        with db.schreiben(self.con):
            self.con.execute("UPDATE lauf SET status = 'laeuft', start_utc = ? WHERE id = ?", (iso(self.uhr(210)), lid))
        self.assertEqual(verteilen.ruhig(self.con, self.pid, self.uhr(320)), [])          # läuft lange
        with db.schreiben(self.con):
            self.con.execute("UPDATE lauf SET status = 'fertig', ende_utc = ? WHERE id = ?", (iso(self.uhr(330)), lid))
        self.assertEqual(verteilen.ruhig(self.con, self.pid, self.uhr(340)), [])          # die Stille zählt ab dem Ende (A2316: 15 min)
        r = verteilen.ruhig(self.con, self.pid, self.uhr(350))
        self.assertEqual(len(r), 1)
        self.assertIn("Lauf", r[0])

    def test_lauf_zur_aufgabe_von_anderem_zaehlt(self):
        self.vorbereiten()
        with db.schreiben(self.con):
            db.einfuegen(self.con, "lauf", projekt_id=self.pid, agent="TL", aufgabe_id=self.aid, beschreibung="Prüfung", status="angemeldet",
                         angemeldet_utc=iso(self.uhr(0)))
        self.assertEqual(verteilen.ruhig(self.con, self.pid, self.uhr(200)), [])

    def test_ohne_offenen_lauf_meldung(self):
        self.vorbereiten()
        self.lauf("fertig", start_utc=iso(self.uhr(0)), ende_utc=iso(self.uhr(5)))
        self.assertEqual(len(verteilen.ruhig(self.con, self.pid, self.uhr(100))), 1)
