"""A2897 (Schleife A2883 14:52–17:28, A2892 17:12–18:04): Prüfung C gab E5 C/rot; galt in diesem Moment Regel 7 (Wartungsmodus oder
„grüne Pakete warten auf das Live“), setzte der Starter E6 „Regel 7“ (Platz ins Archiv). stillstand.runde machte das Paket startklar,
sobald die Sperre weg war – der neue Lauf startete aber frisch OHNE den Befund, der Arbeiter baute dasselbe noch einmal, wieder C/rot,
wieder Regel 7 … Zugleich wartete das Bündel auf genau diese laufenden p-Pakete. Soll:
(a) der Befund der E5 bleibt am Paket; der Neustart nach E6 Regel 7/8 ist ein Nachbesserungslauf mit diesem Befund, auf dem gesicherten
    Stand (refs/amw/paket-A<n>); ein weiteres C/rot zählt als nachgebessert (E6 C/rot, Fehlserie wie bisher);
(b) „grüne Pakete warten auf das Live“ hält einen Nachbesserungslauf nicht an – er ist kein neuer p-Start (Regel 7 soll neue Starts
    verhindern, nicht laufende Arbeit zerschlagen); ein echter Wartungsmodus (eine Auslieferung wartet, bis alle p-Pakete fertig
    sind) und Regel 8 (Wochenlimit) halten ihn weiter an.
Der echte Weg: temporäres Repo, Platz, Starter im selben Prozess, Arbeiter-Attrappe, Prüfung C ohne Lauf-Schlange."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import json
import os
import shutil
import subprocess
import unittest
from typing import Any
from unittest import mock

from amw import arbeiter, disponent, entscheidung, mergeliste, platz, stillstand, waechter
from tests import test_disponent as td
from tests.test_disponent import g, prog

ROT = "python -X utf8 -m unittest tests.test_immer_rot"


@unittest.skipUnless(shutil.which("git") and os.name == "nt", "git/Windows fehlt")
class Grund(unittest.TestCase):
    con: Any
    pid: int
    repo: str
    setUp = td.Disponent.setUp
    plaetze = td.Disponent.plaetze
    paket = td.Disponent.paket
    vorbereitet = td.Disponent.vorbereitet
    zeilen = td.Disponent.zeilen

    def rot_paket(self):
        """Ein Paket, dessen Abnahme immer rot bleibt – C/rot nach jedem Lauf."""
        self.plaetze()
        with open(os.path.join(self.repo, "tests", "test_immer_rot.py"), "w", encoding="utf-8", newline="\n") as f:
            f.write("import unittest\n\n\nclass T(unittest.TestCase):\n    def test_rot(self):\n        self.fail('BEFUND-IMMER-ROT')\n")
        g(self.repo, "add", "-A")
        g(self.repo, "commit", "-q", "-m", "roter Test")
        return self.paket(befehl=ROT)

    def entscheidungen(self, aid):
        return [json.loads(x[0]) for x in self.con.execute("SELECT text FROM plan_ereignis WHERE aufgabe_id = ? AND art = 'paket_entscheidung'"
                                                           " ORDER BY id", (aid,))]

    def starter(self, aid, basis, vid):
        with mock.patch.object(arbeiter, "laufen", wraps=arbeiter.laufen) as lauf:
            zeile = disponent.starter(self.pid, aid, 1, prog("bauen"), lauf_schlange=False, basis=basis, vid=vid)
        return zeile, [c.args[1] for c in lauf.call_args_list]

    def neu_starten(self, aid):
        """Wie die Runde des Disponenten: starten() bereitet den Platz vor und startet den Starter losgelöst – hier abgefangen und im
        selben Prozess ausgeführt. Rückgabe (Zeile, Aufträge der Arbeiter-Läufe, Kopf des Platzes beim Start, Basis)."""
        p = platz.plaetze(self.con, self.pid)[0]
        echt, gestartet = subprocess.Popen, []

        def popen(befehl, *a, **k):                                   # nur der Starter wird abgefangen, git läuft echt
            if disponent.EINSTIEG not in befehl:
                return echt(befehl, *a, **k)
            gestartet.append(befehl)
            return mock.Mock(pid=4711)
        with mock.patch.object(subprocess, "Popen", popen):
            aus = disponent.starten(self.con, self.pid, aid, p, self.repo, prog("bauen"))
        self.assertIn(f"A{aid} gestartet", aus)
        (befehl,) = gestartet
        basis, vid = befehl[befehl.index("--basis") + 1], int(befehl[befehl.index("--vermerk") + 1])
        kopf = g(p["klon"], "rev-parse", "HEAD")
        zeile, auftraege = self.starter(aid, basis, vid)
        return zeile, auftraege, kopf, basis

    def e5_unter(self, sperre):
        """Erster Lauf: C/rot → E5; dann gilt die Sperre. Rückgabe (aid, Zeile, Aufträge)."""
        aid = self.rot_paket()
        _, basis, vid = self.vorbereitet(aid)
        sperre()
        zeile, auftraege = self.starter(aid, basis, vid)
        return aid, zeile, auftraege


class WartungHaeltAn(Grund):
    def test_befund_bleibt_und_neustart_bessert_auf_dem_gesicherten_stand_nach(self):
        aid, zeile, auftraege = self.e5_unter(lambda: waechter.wartung_an("Auslieferung der AMW"))
        self.addCleanup(waechter.wartung_aus)
        self.assertEqual((zeile, len(auftraege)), ("E6", 1))                                  # kein zweiter Lauf im Wartungsmodus
        self.assertEqual(self.zeilen(aid), ["E5 C/rot", "E6 Regel 7"])
        e6 = self.entscheidungen(aid)[-1]
        self.assertIn("BEFUND-IMMER-ROT", e6.get("nachbessern") or "")                       # (a) der Befund bleibt am Paket
        self.assertTrue(e6["gesichert"])
        gesichert = g(self.repo, "rev-parse", mergeliste.gesichert(aid))
        self.assertEqual(gesichert, e6["kopf"])
        self.assertEqual(stillstand.runde(self.con, self.pid), [])                            # die Sperre gilt noch
        waechter.wartung_aus()
        self.assertEqual(len(stillstand.runde(self.con, self.pid)), 1)                        # Sperre weg → startklar
        zeile, auftraege, kopf, basis = self.neu_starten(aid)
        fort = [r[0] for r in self.con.execute("SELECT text FROM plan_ereignis WHERE aufgabe_id = ? AND art = 'paket_fortsetzung'", (aid,))]
        self.assertEqual(len(fort), 1)
        self.assertIn("auf dem gesicherten Stand", fort[0])
        self.assertEqual(kopf, gesichert)                                                     # auf dem gesicherten Stand
        self.assertEqual(basis, g(self.repo, "rev-parse", "main"))
        (auftrag,) = auftraege                                                                 # genau ein Lauf: die Nachbesserung
        self.assertIn("bessere nach", auftrag)
        self.assertIn("BEFUND-IMMER-ROT", auftrag)
        self.assertEqual(zeile, "E6")
        self.assertEqual(self.zeilen(aid), ["E5 C/rot", "E6 Regel 7", "E6 C/rot"])           # zweites C/rot = nachgebessert

    def test_nachgebessert_ueber_den_neustart_hinweg(self):
        aid, _, _ = self.e5_unter(lambda: waechter.wartung_an("Auslieferung der AMW"))
        self.addCleanup(waechter.wartung_aus)
        self.assertTrue(entscheidung.nachgebessert(self.con, self.pid, aid))
        waechter.wartung_aus()
        stillstand.runde(self.con, self.pid)                                                   # startklar nach E6 Regel 7: kein „nochmal frisch“
        self.assertTrue(entscheidung.nachgebessert(self.con, self.pid, aid))
        f = entscheidung.fortsetzung(self.con, self.pid, aid)
        assert f is not None
        self.assertEqual(f["kopf"], self.entscheidungen(aid)[-1]["kopf"])

    def test_nochmal_frisch_nach_anderer_entscheidung_beginnt_von_vorn(self):
        """P269 (2) bleibt: ein Neustart nach einer anderen Entscheidung (hier E6 C/rot beim Lead) beginnt ohne Nachbesserung."""
        from amw import arbeitspaket
        aid = self.rot_paket()
        _, basis, vid = self.vorbereitet(aid)
        self.assertEqual(self.starter(aid, basis, vid)[0], "E6")
        self.assertEqual(self.zeilen(aid), ["E5 C/rot", "E6 C/rot"])
        arbeitspaket.zustand_setzen(self.con, self.pid, "TL", aid, "startklar")
        self.assertFalse(entscheidung.nachgebessert(self.con, self.pid, aid))
        self.assertIsNone(entscheidung.fortsetzung(self.con, self.pid, aid))


class LiveWartetHaeltNichtAn(Grund):
    def test_nachbesserung_laeuft_wenn_gruene_pakete_warten(self):
        """(b): live_wartet hält neue p-Starts an – den Nachbesserungslauf eines laufenden Pakets nicht."""
        aid, zeile, auftraege = self.e5_unter(lambda: waechter.live_wartet_an([999]))
        self.addCleanup(waechter.live_wartet_aus)
        self.assertEqual(len(auftraege), 2)                                                    # Arbeiter, dann die Nachbesserung
        self.assertIn("BEFUND-IMMER-ROT", auftraege[1])
        self.assertEqual(self.zeilen(aid), ["E5 C/rot", "E6 C/rot"])
        self.assertEqual(zeile, "E6")

    def test_neue_starts_haelt_live_wartet_weiter_an(self):
        waechter.live_wartet_an([999])
        self.addCleanup(waechter.live_wartet_aus)
        self.assertEqual((disponent._regel_7_8(self.con, self.pid) or [None])[0], 7)                      # Neustart (stillstand): Sperre gilt
        self.assertIsNone(disponent._regel_7_8(self.con, self.pid, nachbesserung=True))
        waechter.wartung_an("Auslieferung der AMW")
        self.addCleanup(waechter.wartung_aus)
        self.assertEqual((disponent._regel_7_8(self.con, self.pid, nachbesserung=True) or [None])[0], 7)  # echter Wartungsmodus hält an
