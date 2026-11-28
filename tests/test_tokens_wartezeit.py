"""A2236 (TH168 „Messen“): Wartezeit je Paket = startklar → läuft + abgegeben → gemergt, aufgeteilt nach Grund, je Projekt und
Zeitraum – nur aus vorhandenen Ereignissen (paket_zustand, wartegrund)."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import datetime
import os
import tempfile
import unittest

from amw import db, tokens_wartezeit as tw

T0 = datetime.datetime(2026, 11, 17, 8, 0, tzinfo=datetime.timezone.utc)
z = lambda m: (T0 + datetime.timedelta(minutes=m)).strftime("%Y-%m-%dT%H:%M:%SZ")
M = 60


class Wartezeit(unittest.TestCase):
    def setUp(self):
        self.ordner = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.ordner.cleanup)
        self.con = db.anlegen(os.path.join(self.ordner.name, "amw.db"))
        self.addCleanup(self.con.close)
        with db.schreiben(self.con):
            self.pid = db.einfuegen(self.con, "projekt", name="Spiel", angelegt_utc=db.jetzt())
            self.pid2 = db.einfuegen(self.con, "projekt", name="Zwei", angelegt_utc=db.jetzt())
        self.jetzt = T0 + datetime.timedelta(hours=20)

    def aufgabe(self, pid=None):
        with db.schreiben(self.con):
            return db.einfuegen(self.con, "aufgabe", projekt_id=pid or self.pid, titel="x", angelegt_utc=z(0), angelegt_von="TL")

    def wege(self, aid, *schritte, pid=None):
        """schritte: (minute, neu) – schreibt paket_zustand wie arbeitspaket._log."""
        alt = None
        with db.schreiben(self.con):
            for m, neu in schritte:
                db.einfuegen(self.con, "plan_ereignis", projekt_id=pid or self.pid, zeit_utc=z(m), von="AMW", art="paket_zustand",
                             aufgabe_id=aid, text=f"{alt or '–'} → {neu or '–'}")
                alt = neu

    def grund(self, aid, art, bezug, von, bis=None, pid=None):
        with db.schreiben(self.con):
            db.einfuegen(self.con, "wartegrund", projekt_id=pid or self.pid, aufgabe_id=aid, art=art, bezug=bezug,
                         angelegt_utc=z(von), angelegt_von="CC1", erledigt_utc=z(bis) if bis is not None else None)

    def paket(self, aid, jetzt=None):
        w = tw.je_paket(self.con, self.pid, aid, jetzt=jetzt)
        self.assertIsNotNone(w)
        assert w is not None
        return w

    def hauptweg(self, aid, pid=None):
        # Entwurf 0, startklar 10, läuft 40 (30 min vor dem Start), abgegeben 100, abnahme 110, merge_reihe 130, gemergt 160
        self.wege(aid, (0, "entwurf"), (10, "startklar"), (40, "laeuft"), (100, "abgegeben"), (110, "abnahme"),
                  (130, "merge_reihe"), (160, "gemergt"), (170, "fertig"), pid=pid)

    def test_hauptweg_ohne_gruende(self):
        aid = self.aufgabe()
        self.hauptweg(aid)
        w = self.paket(aid, jetzt=self.jetzt)
        self.assertEqual(w["phasen"], {"vor_start": 30 * M, "nach_abgabe": 60 * M})
        self.assertEqual(w["warten_s"], 90 * M)
        self.assertEqual(w["je_grund"], {"ohne_grund": 90 * M})
        self.assertEqual(w["je_zustand"], {"startklar": 30 * M, "abgegeben": 10 * M, "abnahme": 20 * M, "merge_reihe": 30 * M})
        self.assertFalse(w["offen"])

    def test_gruende_ueberlappend_einmal_und_nur_in_der_wartezeit(self):
        aid = self.aufgabe()
        self.hauptweg(aid)
        self.grund(aid, "monitor", "pruefung:P5", 105, 140)          # 35 min, alles nach der Abgabe
        self.grund(aid, "frage", "F9", 120, 150)                     # 30 min, 20 davon gleichzeitig mit der Prüfung
        self.grund(aid, "lauf", "L3", 50, 90)                        # beim Bauen: keine Wartezeit
        self.grund(aid, "monitor", "stapel:z", 0, 20)                # vor startklar zum Teil: zählt nur 10–20
        w = self.paket(aid, jetzt=self.jetzt)
        self.assertEqual(w["warten_s"], 90 * M)
        self.assertEqual(w["je_grund"], {"wartet_stapel": 10 * M, "wartet_pruefung": 35 * M, "wartet_antwort": 10 * M,
                                         "ohne_grund": 35 * M})
        self.assertEqual(sum(w["je_grund"].values()), w["warten_s"])
        self.assertEqual(sum(w["je_zustand"].values()), w["warten_s"])

    def test_nacharbeit_ist_keine_wartezeit(self):
        aid = self.aufgabe()
        self.wege(aid, (0, "entwurf"), (10, "startklar"), (20, "laeuft"), (30, "abgegeben"), (40, "abnahme"),
                  (50, "laeuft"), (100, "abgegeben"), (105, "abnahme"), (110, "merge_reihe"), (115, "gemergt"))
        w = self.paket(aid, jetzt=self.jetzt)
        self.assertEqual(w["phasen"], {"vor_start": 10 * M, "nach_abgabe": (20 + 15) * M})

    def test_offenes_paket_bis_jetzt_und_wartet_interaktiv(self):
        aid = self.aufgabe()
        self.wege(aid, (0, "entwurf"), (10, "startklar"), (20, "laeuft"), (30, "abgegeben"), (40, "abnahme"),
                  (50, "wartet_interaktiv"))
        self.grund(aid, "agent", "TL", 50)                           # offen: bis jetzt
        jetzt = T0 + datetime.timedelta(minutes=80)
        w = self.paket(aid, jetzt=jetzt)
        self.assertTrue(w["offen"])
        self.assertEqual(w["phasen"], {"vor_start": 10 * M, "nach_abgabe": 50 * M})
        self.assertEqual(w["je_zustand"]["wartet_interaktiv"], 30 * M)
        self.assertEqual(w["je_grund"]["wartet_antwort"], 30 * M)

    def test_blockiert_beim_bauen_zaehlt_nicht(self):
        aid = self.aufgabe()
        self.wege(aid, (0, "entwurf"), (10, "startklar"), (20, "laeuft"), (30, "blockiert"), (60, "wartet_interaktiv"),
                  (70, "startklar"), (75, "laeuft"))
        w = self.paket(aid, jetzt=T0 + datetime.timedelta(minutes=90))
        self.assertEqual(w["phasen"], {"vor_start": 15 * M, "nach_abgabe": 0})

    def test_ohne_ereignisse_keine_naeherung(self):
        aid = self.aufgabe()
        self.assertIsNone(tw.je_paket(self.con, self.pid, aid, jetzt=self.jetzt))
        p = tw.projekt(self.con, self.pid, jetzt=self.jetzt)
        self.assertEqual((p["pakete"], p["warten_s"], p["je_paket"], p["median_s"]), (0, 0, {}, None))

    def test_projekt_und_zeitraum(self):
        a1, a2 = self.aufgabe(), self.aufgabe()
        self.hauptweg(a1)                                             # 90 min
        self.wege(a2, (0, "entwurf"), (10, "startklar"), (70, "laeuft"), (80, "abgegeben"), (90, "gemergt"))   # 60 + 10
        a3 = self.aufgabe(self.pid2)
        self.hauptweg(a3, pid=self.pid2)
        p = tw.projekt(self.con, self.pid, jetzt=self.jetzt)
        self.assertEqual((p["pakete"], p["warten_s"]), (2, 160 * M))
        self.assertEqual(p["je_paket"], {a1: 90 * M, a2: 70 * M})
        self.assertEqual(p["phasen"], {"vor_start": 90 * M, "nach_abgabe": 70 * M})
        self.assertEqual(p["median_s"], 80 * M)
        # Zeitraum 30–105: a1 startklar 30–40 + abgegeben 100–105 = 15; a2 startklar 30–70 + 80–90 = 50
        q = tw.projekt(self.con, self.pid, von=z(30), bis=z(105), jetzt=self.jetzt)
        self.assertEqual(q["je_paket"], {a1: 15 * M, a2: 50 * M})
        self.assertEqual(q["je_zustand"], {"startklar": 50 * M, "abgegeben": 15 * M})
        leer = tw.projekt(self.con, self.pid, von=z(200), bis=z(300), jetzt=self.jetzt)
        self.assertEqual(leer["pakete"], 0)
        alle = tw.alle_projekte(self.con, jetzt=self.jetzt)
        self.assertEqual({k: v["warten_s"] for k, v in alle.items()}, {self.pid: 160 * M, self.pid2: 90 * M})

    def test_zeitraeume_neuester_zuerst(self):
        aid = self.aufgabe()
        self.hauptweg(aid)
        r = tw.zeitraeume(self.con, self.pid, tage=7, anzahl=2, jetzt=T0 + datetime.timedelta(days=8))
        self.assertEqual([x["warten_s"] for x in r], [0, 90 * M])

    def test_aus_echtem_automaten(self):
        """Die Ereignisse, die arbeitspaket.zustand_setzen schreibt, ergeben dieselbe Rechnung."""
        from amw import arbeitspaket, kern
        kern.agent_neu(self.con, self.pid, "TL", rolle="lead")
        aid = self.aufgabe()
        arbeitspaket.setzen(self.con, self.pid, "TL", aid, art="p")
        for neu in ("startklar", "laeuft", "abgegeben"):
            arbeitspaket.zustand_setzen(self.con, self.pid, "AMW", aid, neu)
        w = self.paket(aid)
        self.assertTrue(w["offen"])
        self.assertEqual(set(w["phasen"]), {"vor_start", "nach_abgabe"})
        self.assertEqual(sum(w["je_grund"].values()), w["warten_s"])


if __name__ == "__main__":
    unittest.main()
