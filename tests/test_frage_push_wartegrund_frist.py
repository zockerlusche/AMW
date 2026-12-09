"""A2277 (TH178, zwei Haltepunkte): 1. Eine Frage an den Menschen bekommt nach 24 h ohne Antwort einen zweiten Push; bis dahin
plant die AMW um – nur der Gegenstand der Frage wartet, der Agent ist nach HALTEN_MIN frei für anderes. 2. Ein Wartegrund ohne
bestimmbaren Besitzer wird nicht angenommen (die Meldung nennt die Möglichkeiten, B2793); jeder Grund hat eine Frist je Rolle des
Besitzers (wartegrund.FRIST_MIN), nach Ablauf geht einmal eine Meldung an Besitzer und Lead – über die echte Dienst-Runde."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import contextlib
import io
import time
from unittest import mock

from amw import db, kern, push, wartegrund
from tests import test_push_zustand as tp
from tests import test_wartegrund as tw


def vor(stunden):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - stunden * 3600))


class ZweiterPush(tp.Grund):
    """Wie test_push_zustand.Push (Sender abgefangen), ohne dessen Tests zu erben."""
    senden, runde, frage = tp.Push.senden, tp.Push.runde, tp.Push.frage

    def setUp(self):
        super().setUp()
        self.gesendet, self.fehler = [], None
        push.speichern({"ntfy": {"an": True, "topic": "amw-test"}, "link": "https://amw.example/"})
        push.speichern({"an": True})
        self.cfg = push.laden()
        self.cfg["seit_utc"] = "2000-01-01T00:00:00Z"
        self.cfg["ereignisse"]["rueckblick"] = False
        s = mock.patch.dict(push.SENDER, {"ntfy": self.senden})
        s.start()
        self.addCleanup(s.stop)

    def altern(self, fid, stunden):
        """Die Zeit vergeht: Frage und bisherige Pushes um `stunden` älter (auch der Takt des Fragen-Topfs)."""
        with db.schreiben(self.con):
            self.con.execute("UPDATE frage SET zeit_utc = ? WHERE id = ?", (vor(stunden), fid))
            self.con.execute("UPDATE push_versand SET zeit_utc = ?, geaendert_utc = ?", (vor(stunden), vor(stunden)))

    def titel(self):
        return [t for t, *_ in self.gesendet]

    def test_nach_24_h_ein_zweiter_push(self):
        fid = self.frage()
        self.runde()                                                         # neue Frage
        self.altern(fid, 2)
        self.runde()                                                         # Erinnerung nach 60 min
        self.altern(fid, 23)
        self.runde()
        self.assertFalse([t for t in self.titel() if "24 h" in t])            # nach 23 h noch nicht
        self.altern(fid, 25)
        self.runde()
        self.runde()
        zweite = [t for t in self.titel() if "24 h" in t]
        self.assertEqual(zweite, [f"AMW: Frage F{fid} seit 24 h offen"])     # genau einmal
        self.assertNotIn("Wie?", " ".join(x for _, x, *_ in self.gesendet))  # ohne Inhalt der Frage, wie der erste

    def test_beantwortet_kein_zweiter_push(self):
        fid = self.frage()
        self.runde()
        kern.frage_antworten(self.con, self.pid, fid, "option", "A", "seite")
        self.altern(fid, 25)
        self.runde()
        self.assertFalse([t for t in self.titel() if "24 h" in t])


class Grund(tw.Grund):
    def warten(self, auf, aid=None, von="CC1"):
        return kern.aufgabe_status(self.con, self.pid, von, aid or self.a, "wartet", auf=auf)

    def runde(self, stunden):
        """Die echte Dienst-Runde (wartegrund.leerlauf) zu einer Zeit `stunden` nach jetzt."""
        return wartegrund.leerlauf(self.con, time.time() + stunden * 3600)

    def frist_meldungen(self, an):
        return [k for k in self.post(an) if k.startswith("Frist abgelaufen")]


class Besitzer(Grund):
    def test_ohne_besitzer_nicht_angenommen(self):
        for auf in ("Monitor",):
            with self.subTest(auf=auf), self.assertRaises(kern.AmwFehler) as f:
                self.warten(auf)
            self.assertIn("auf wen wird gewartet", str(f.exception))
            self.assertIn("F<nr> (Frage), A<nr> (Paket), L<nr> (Lauf), P<nr> (Prüfung)", str(f.exception))
        self.assertEqual(wartegrund.offene(self.con, self.a), [])
        self.assertEqual(self.con.execute("SELECT status FROM aufgabe WHERE id = ?", (self.a,)).fetchone()[0], "laeuft")

    def test_ohne_besitzer_auch_ueber_die_befehlszeile(self):
        fehler = io.StringIO()
        with contextlib.redirect_stderr(fehler):                            # die Fehlermeldung steht auf stderr (L4687)
            rc, aus = self.cli("--von", "CC1", "aufgabe", "wartet", str(self.a), "--auf", "Monitor")
        aus += fehler.getvalue()
        self.assertNotEqual(rc, 0)
        self.assertIn("auf wen wird gewartet", aus)

    def test_jeder_verweis_ergibt_den_besitzer(self):
        fid = self.frage()
        b = kern.aufgabe_neu(self.con, self.pid, "TL", "Liste bauen", agent="CC2")
        ohne = kern.aufgabe_neu(self.con, self.pid, "TL", "Noch niemand")
        with db.schreiben(self.con):
            lid = db.einfuegen(self.con, "lauf", projekt_id=self.pid, agent="CC3", beschreibung="Tests", status="angemeldet",
                               angemeldet_utc=db.jetzt())
        erwartet = {f"F{fid}": (kern.ENTWICKLER, "entwickler"), f"A{b}": ("CC2", "paket"), f"A{ohne}": ("TL", "paket"),
                    f"L{lid}": ("CC3", "lauf"), "CC2": ("CC2", "agent"), "Entwickler": (kern.ENTWICKLER, "entwickler"),
                    "stapel:buendel": ("AMW", "stapel"), "Monitor: Online-Seite": ("CC1", "monitor")}
        for auf, (wer, rolle) in erwartet.items():
            with self.subTest(auf=auf):
                art, bezug = wartegrund.bezug_lesen(self.con, self.pid, auf)
                self.assertEqual(wartegrund.besitzer(self.con, self.pid, art, bezug, self.a), (wer, rolle))
                self.assertIn(rolle, wartegrund.FRIST_MIN)
        art, bezug = wartegrund.bezug_lesen(self.con, self.pid, "Monitor: Endbewertung")
        self.assertEqual(wartegrund.besitzer(self.con, self.pid, art, bezug, ohne), ("TL", "monitor"))   # ohne Bearbeiter: Lead (L4687)
        neu = [x for x in erwartet if x != "Entwickler"]                    # A2725: „Entwickler“ liest die AMW noch (Altfälle), nimmt ihn aber nicht mehr an
        self.warten(",".join(neu))                                          # alle übrigen zusammen angenommen
        self.assertEqual(len(wartegrund.offene(self.con, self.a)), len(neu))

    def test_frage_an_den_lead_gehoert_dem_lead(self):
        fid = kern.frage_neu(self.con, self.pid, "CC1", "tl", "Welcher Zweig?", [("A", "a1")], "A", "weil", pruefen=False)
        self.assertEqual(wartegrund.besitzer(self.con, self.pid, "frage", f"F{fid}"), ("TL", "lead"))


class Frist(Grund):
    def test_nach_ablauf_einmal_an_besitzer_und_lead(self):
        b = kern.aufgabe_neu(self.con, self.pid, "TL", "Liste bauen", agent="CC2")
        self.warten(f"A{b}")
        self.runde(23)
        self.assertEqual(self.frist_meldungen("CC2"), [])                    # Paket: 24 h
        self.runde(25)
        self.runde(30)
        self.assertEqual(len(self.frist_meldungen("CC2")), 1)                # einmal je Grund
        self.assertEqual(len(self.frist_meldungen("TL")), 1)
        self.assertIn(f"auf A{b} (CC2)", self.frist_meldungen("TL")[0])
        self.assertEqual(self.frist_meldungen("CC1"), [])                    # der Wartende ist nicht der Besitzer

    def test_drei_abgelaufene_eine_meldung_je_empfaenger(self):
        """P1052: beim ersten Durchgang nach Live wären es Dutzende Meldungen – je Empfänger und Runde EINE mit der Liste."""
        pakete = [kern.aufgabe_neu(self.con, self.pid, "TL", f"Paket {n}", agent="CC2") for n in range(3)]
        wartende = [kern.aufgabe_neu(self.con, self.pid, "TL", f"Wartet {n}", agent="CC1") for n in range(3)]
        with db.schreiben(self.con):                                          # wie self.a: in Arbeit
            self.con.execute(f"UPDATE aufgabe SET status = 'laeuft' WHERE id IN ({','.join('?' * 3)})", wartende)
        for w, p in zip(wartende, pakete):
            self.warten(f"A{p}", aid=w)
        self.runde(25)
        for an in ("CC2", "TL"):
            with self.subTest(an=an):
                m = self.con.execute("SELECT n.kurz, n.text FROM nachricht n JOIN empfang e ON e.nachricht_id = n.id"
                                     " WHERE e.agent = ? AND n.kurz LIKE 'Frist abgelaufen%' ORDER BY n.id", (an,)).fetchall()
                self.assertEqual([r["kurz"] for r in m], ["Frist abgelaufen: 3 Wartegründe"])
                zeilen = m[0]["text"].splitlines()
                self.assertEqual(len(zeilen), 3, zeilen)
                for w, p, z in zip(wartende, pakete, zeilen):
                    self.assertIn(f"A{w} „Wartet", z)
                    self.assertIn(f"auf A{p}", z)
                    self.assertIn(f"amw aufgabe wartet {w} --auf", z)
        self.runde(30)
        self.assertEqual(len(self.frist_meldungen("CC2")), 1)                # gemerkt je Grund: kein zweites Mal

    def test_frage_an_den_menschen_nach_24_h(self):
        fid = self.frage()
        self.warten(f"F{fid}")
        self.runde(23)
        self.assertEqual(self.frist_meldungen("TL"), [])
        self.runde(25)
        self.assertEqual(len(self.frist_meldungen("TL")), 1)
        self.assertEqual(len(self.frist_meldungen(kern.ENTWICKLER)), 1)

    def test_lauf_zaehlt_erst_ab_dem_ende(self):
        with db.schreiben(self.con):
            lid = db.einfuegen(self.con, "lauf", projekt_id=self.pid, agent="CC1", beschreibung="Tests", status="angemeldet",
                               angemeldet_utc=db.jetzt())
        self.warten(f"L{lid}")
        self.runde(5)
        self.assertEqual(self.frist_meldungen("TL"), [])                     # in der Schlange: nichts zu tun
        with db.schreiben(self.con):                                          # abgebrochen: der Grund bleibt offen (A2074)
            self.con.execute("UPDATE lauf SET status = 'abgebrochen', ende_utc = ? WHERE id = ?", (db.jetzt(), lid))
        self.runde(0.5)
        self.assertEqual(self.frist_meldungen("TL"), [])
        self.runde(1.5)
        self.assertEqual(len(self.frist_meldungen("TL")), 1)

    def test_agent_grund_meldet_warten_agent_nicht_doppelt(self):
        self.warten("CC2")
        self.runde(48)
        self.assertEqual(self.frist_meldungen("TL"), [])                     # A1997 (warten_agent) meldet das schon

    def test_erledigter_grund_keine_meldung(self):
        b = kern.aufgabe_neu(self.con, self.pid, "TL", "Liste bauen", agent="CC2")
        self.warten(f"A{b}")
        kern.aufgabe_status(self.con, self.pid, "CC1", self.a, "wartet", erledigt=f"A{b}")
        self.runde(30)
        self.assertEqual(self.frist_meldungen("TL"), [])


class PlantUm(Grund):
    def test_nur_der_gegenstand_wartet(self):
        """Bis zur Antwort plant die AMW um: der Grund F… hält den Agenten nur HALTEN_MIN fest, dann bekommt er anderes."""
        fid = self.frage()
        self.warten(f"F{fid}")
        self.assertEqual(wartegrund.haelt_fest(self.con, self.pid, "CC1"), f"F{fid}")
        self.assertIsNone(wartegrund.haelt_fest(self.con, self.pid, "CC1", time.time() + (wartegrund.HALTEN_MIN + 1) * 60))
        self.assertEqual(self.con.execute("SELECT status FROM aufgabe WHERE id = ?", (self.a,)).fetchone()[0], "wartet")


if __name__ == "__main__":
    import unittest
    unittest.main()
