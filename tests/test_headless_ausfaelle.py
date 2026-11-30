"""A2280 (TH178): Headless-Ausfälle, die die AMW selbst regelt – über den echten Weg (Disponent-Runde, Starter mit Attrappe):
Hänger (doppelte Stille-Grenze) wird beendet, zählt nicht zur Fehlserie, der Prüfer bekommt Bescheid; dreimal gescheiterter Start →
zurückgestellt, Meldung an den, der das Paket geschnitten hat; Wächter weist ab → Meldung mit der Regel (vorübergehende Regeln nicht);
Pause nach einer Fehlserie hat ein Ende, danach zählen nur neue Enden; Wochenlimit nach dem Reset ohne neue Messung kein Halt mehr;
Platte rot → kein neuer Start; Anbieter nicht freigegeben → Frage an den Menschen, nichts gestartet."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import datetime
import os
import sqlite3
import time
import unittest
from unittest import mock

from amw import arbeitspaket, db, disponent, entscheidung, kern, platte, platz, tokenprognose, waechter
from tests import test_p_ausfaelle as tpa
from tests.test_disponent import prog


def iso(stunden):
    return (datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(hours=stunden)).strftime("%Y-%m-%dT%H:%M:%SZ")


class Grund(unittest.TestCase):
    con: sqlite3.Connection
    pid: int
    setUp_basis, paket, vorbereitet = tpa.Stehenlassen.setUp, tpa.Stehenlassen.paket, tpa.Stehenlassen.vorbereitet

    def setUp(self):
        self.setUp_basis()
        p = mock.patch.object(platte, "laufwerke", return_value=[])             # nicht die echte Platte dieses PCs
        p.start()
        self.addCleanup(p.stop)

    def geschnitten_von(self, aid, wer="CC1"):
        with db.schreiben(self.con):
            self.con.execute("UPDATE aufgabe SET angelegt_von = ? WHERE id = ?", (wer, aid))

    def nachrichten(self, an, aid=None):
        """[(art, kurz, text)] an einen Empfänger (zu einem Paket)."""
        sql = ("SELECT n.art, n.kurz, n.text FROM nachricht n JOIN empfang e ON e.nachricht_id = n.id WHERE e.agent = ?"
               + (" AND n.aufgabe_id = ?" if aid else "") + " ORDER BY n.id")
        return [tuple(r) for r in self.con.execute(sql, (an, aid) if aid else (an,)).fetchall()]

    def zustand(self, aid):
        self.con.execute("SELECT 1")
        return arbeitspaket.lesen(self.con, aid)["zustand"]


@unittest.skipUnless(os.name == "nt", "Job-Objekt nur unter Windows")
class Haenger(Grund):
    def test_doppelte_stille_beendet_zaehlt_nicht_meldet_pruefer(self):
        kern.projekt_einstellen(self.con, self.pid, kern.ENTWICKLER, paket_pruefer="CC1")
        enden = []
        for n in range(2):                                                    # zwei Hänger hintereinander: keine Fehlserie
            aid = self.paket(f"hängt {n}", bereiche=f"lib{n}/")
            _, basis, vid = self.vorbereitet(aid)
            t0 = time.monotonic()
            with mock.patch.object(entscheidung, "haenge_werte", return_value={"stille_s": 0.5, "runden": 999}):
                self.assertEqual(disponent.starter(self.pid, aid, 1, prog=prog("haengt"), lauf_schlange=False, basis=basis, vid=vid), "E1n")
            self.assertLess(time.monotonic() - t0, 60)                        # die Attrappe hängt 600 s – die AMW hat beendet
            self.assertEqual(self.zustand(aid), "abgebrochen")
            m = [x for x in self.nachrichten("CC1", aid) if x[1].startswith("E1n Hänger")]
            self.assertEqual(len(m), 1, self.nachrichten("CC1", aid))
            self.assertEqual(m[0][0], "meldung")
            self.assertIn("keine Ausgabe", m[0][2])
            enden.append(aid)
        self.assertEqual(waechter._letzte_enden(self.con, self.pid, nach=0), [])   # Hänger zählen nicht
        b = self.paket("danach", bereiche="doc/")
        self.assertNotEqual(waechter.pruefen(self.con, self.pid, b, limit=0)["regel"], 9)


class StartFehler(Grund):
    def test_dreimal_gescheitert_zurueckgestellt_mit_meldung(self):
        aid = self.paket()
        self.geschnitten_von(aid)
        with mock.patch.object(platz, "vorbereiten", side_effect=OSError("Zugriff verweigert")):
            for n in (1, 2):
                aus = disponent.runde(self.con)
                self.assertTrue(any(f"Versuch {n} von 3" in t for t in aus), aus)
                self.assertEqual(self.zustand(aid), "startklar")
            aus = disponent.runde(self.con)
        self.assertTrue(any("zurückgestellt" in t for t in aus), aus)
        self.assertEqual(self.zustand(aid), "zurueckgestellt")
        grund = self.con.execute("SELECT text FROM plan_ereignis WHERE aufgabe_id = ? AND art = 'paket_zustand' ORDER BY id DESC LIMIT 1",
                                 (aid,)).fetchone()[0]
        self.assertIn("Start 3× fehlgeschlagen", grund)
        self.assertIn("Zugriff verweigert", grund)
        m = self.nachrichten("CC1", aid)
        self.assertEqual([x[1] for x in m], [f"A{aid} zurückgestellt: Start 3× fehlgeschlagen"])
        self.assertIn(f"amw paket zustand {aid} startklar", m[0][2])
        self.assertEqual(self.nachrichten("TL", aid), [])                    # der Schneider, nicht der Lead

    def test_wieder_startklar_zaehlt_neu(self):
        aid = self.paket()
        with mock.patch.object(platz, "vorbereiten", side_effect=OSError("weg")):
            for _ in range(3):
                disponent.runde(self.con)
            arbeitspaket.zustand_setzen(self.con, self.pid, "TL", aid, "startklar", grund="Platz repariert")
            aus = disponent.runde(self.con)
        self.assertTrue(any("Versuch 1 von 3" in t for t in aus), aus)
        self.assertEqual(self.zustand(aid), "startklar")


class Abgewiesen(Grund):
    def test_regel_an_den_schneider_einmal(self):
        aid = self.paket(bereiche="")                                         # Regel 1: ohne Bereiche
        self.geschnitten_von(aid)
        disponent.runde(self.con)
        disponent.runde(self.con)
        m = self.nachrichten("CC1", aid)
        self.assertEqual([x[1] for x in m], [f"A{aid} nicht gestartet, Regel 1"])
        self.assertIn(waechter.REGELN[1], m[0][2])

    def test_voruebergehende_regel_meldet_nichts(self):
        aid = self.paket()
        self.geschnitten_von(aid)
        with mock.patch.object(waechter, "pruefen", return_value=waechter._nein(4, "1 von 1 belegt")):
            disponent.runde(self.con)
        self.assertEqual(self.nachrichten("CC1", aid), [])

    def test_anbieter_nicht_freigegeben_frage_an_den_menschen(self):
        aid = self.paket()
        arbeitspaket.setzen(self.con, self.pid, "TL", aid, modell="minimax@MiniMax-M2")
        with mock.patch.object(disponent, "starten") as starten:
            disponent.runde(self.con)
            disponent.runde(self.con)
        starten.assert_not_called()                                           # nichts gestartet
        self.assertEqual(self.zustand(aid), "startklar")
        f = self.con.execute("SELECT an, kurz, status FROM frage WHERE aufgabe_id = ?", (aid,)).fetchall()
        self.assertEqual([tuple(x) for x in f], [("entwickler", f"Anbieter minimax für A{aid} freigeben?", "offen")])


class FehlseriePause(Grund):
    def enden(self, *zustaende):
        for n, z in enumerate(zustaende):
            a = self.paket(f"Ende {n}", bereiche=f"x{n}/")
            arbeitspaket.zustand_setzen(self.con, self.pid, "AMW", a, "laeuft")
            arbeitspaket.zustand_setzen(self.con, self.pid, "AMW", a, z, grund="E1 Prozess" if z == "abgebrochen" else "E2 keine Meldung")

    def test_pause_hat_ein_ende_danach_weiter(self):
        self.enden("abgebrochen", "unklar")
        b = self.paket("wartet", bereiche="doc/")
        r = waechter.pruefen(self.con, self.pid, b, limit=0)
        self.assertEqual(r["regel"], 9)
        pause = waechter.zustand()["pause"]
        self.assertIsNotNone(pause)
        bis = (pause or {})["bis"]
        self.assertIn(f"Pause bis {bis}", r["grund"])
        self.assertAlmostEqual(datetime.datetime.fromisoformat(bis.replace("Z", "+00:00")).timestamp() - time.time(),
                               waechter.FEHLSERIE_PAUSE_MIN * 60, delta=120)
        self.assertEqual(waechter.pruefen(self.con, self.pid, b, limit=0)["regel"], 9)          # während der Pause
        with mock.patch.object(waechter, "_jetzt", return_value=iso(2)):
            self.assertIsNone(waechter.zustand()["pause"])
            r = waechter.pruefen(self.con, self.pid, b, limit=0)
            self.assertTrue(r["ok"], r)                                       # danach weiter – dieselbe alte Folge zählt nicht
            self.enden("abgebrochen", "abgebrochen")                          # zwei NEUE Enden: wieder Pause
            self.assertEqual(waechter.pruefen(self.con, self.pid, b, limit=0)["regel"], 9)


class Wochenlimit(Grund):
    def lage(self, gemessen_h, reset_h):
        return {"wert": 97.0, "gemessen_utc": iso(gemessen_h), "letzter_reset_utc": iso(reset_h), "reset_utc": None}

    def test_nach_dem_reset_ohne_neue_messung_kein_halt(self):
        aid = self.paket()
        for titel, lage, regel in (("vor dem Reset", self.lage(-1, -48), 8),                       # Reset in 5 Tagen: Halt
                                   ("Reset vorbei, Messung von davor", self.lage(-8 * 24, -9 * 24), None)):
            with self.subTest(titel), mock.patch.object(tokenprognose, "lage_gemerkt", return_value=lage), \
                    mock.patch.object(tokenprognose, "reset_angekuendigt", return_value=None):
                r = waechter.pruefen(self.con, self.pid, aid)
                self.assertEqual(r["regel"], regel, r)
                self.assertEqual(bool(disponent._regel_7_8(self.con, self.pid)), regel == 8)   # auch vor dem Nachbesserungslauf
                if regel is None:
                    self.assertIn("Wochenwechsel", r["hinweis"])


class PlatteRot(Grund):
    def test_rot_kein_start_gelb_schon(self):
        aid = self.paket()
        for stufe, regel in (("rot", 18), ("gelb", None)):
            lw = [{"laufwerk": "F:", "frei_gb": 9.5, "gesamt_gb": 900.0, "frei_prozent": 1.1, "stufe": stufe, "projekte": [self.pid],
                   "daten": False}]
            with self.subTest(stufe), mock.patch.object(platte, "laufwerke", return_value=lw):
                r = waechter.pruefen(self.con, self.pid, aid, limit=0)
                self.assertEqual(r["regel"], regel, r)
                if regel:
                    self.assertTrue(r["warten"])                              # startet von selbst, wenn wieder Platz ist
                    self.assertIn("F: 1.1 % frei", r["grund"])
        lw[0]["stufe"] = "rot"
        with mock.patch.object(platte, "laufwerke", return_value=lw), mock.patch.object(disponent, "starten") as starten:
            disponent.runde(self.con)
        starten.assert_not_called()
        self.assertEqual(self.zustand(aid), "startklar")


if __name__ == "__main__":
    unittest.main()
