"""A2447 (B2995, Marcel 05.12. 19:57 W2598; Fix-Fenster B2994): Fix-OK ohne Terminal.
1. Fix-Frage (amw frage neu … --fix A…): beantwortet der Mensch sie unter „Fragen“ mit der Fix-Option (A), gibt das jedes genannte Paket
   als Fix frei – wie amw freigabe fix, in allen Projekten. Protokoll „Fix-OK <Name> (Fragen F…)“.
2. amw freigabe fix A… --von <TL> --wortlaut W<nr> – nur der TL (Co-Entwickler, P1286), nicht der Lead; W gibt es im selben Projekt
   und ist jünger als 24 h. Protokoll „Fix-OK <Name> (über <TL>, W…)“. Ohne/fremde/alte W → abgelehnt; Lead oder anderer Agent →
   abgelehnt; --von Entwickler bleibt nur dem Menschen im eigenen Terminal. Seit A3020 (B3091) in allen Projekten gleich
   (tests/test_projekt_gleich_buendel).
3. Das Paket muss im Sammelstand sein (grün) – wie bisher.
Echter Weg wie test_a2438_teststufen_nacht. Seit A2467 geht jedes grüne Paket ohnehin in der nächsten Runde live (alle grünen
gemeinsam) – das Fix-OK schadet nicht und bleibt als Protokoll; die Runde stößt keinen eigenen Fix mehr an (A2595)."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import datetime
import io
import json
import unittest
from contextlib import redirect_stderr, redirect_stdout
from typing import Any
from unittest import mock

from amw import buendel_auslieferung as ba, cli, db, kern, wissen
from tests import test_a2123_buendel_ohne_agent as a2123, test_a2438_teststufen_nacht as a2438

TAG = a2438.TAG


class Teststufen(a2123.Grund):
    """Wie a2438.Teststufen (zwei grüne p-Pakete, langer Volltest), aber ohne deren Tests – die liefen hier sonst je Klasse noch einmal
    mit (darunter eine ganze Auslieferung), A3020: 179 s → Kurztest-Grenze."""

    def setUp(self):
        super().setUp()
        self.an()
        from tests.test_a2456_sofort_buendeln import volltest
        volltest(self.con, self.pid, 50)
        self.a = self.p_paket("Plus", a2123.T1, {"lib/a.py": "A = 1\n", "tests/test_plus.py": a2438.TEST_PLUS})
        self.b = self.p_paket("Minus", a2123.T2, {"lib/b.py": "B = 1\n"})

    def runde(self, jetzt):
        return ba.runde(self.con, jetzt=jetzt, starten=[].append)

    def angestossen(self):
        return [e for e in self.ereignisse() if e.get("schritt") == "angestossen"]


class Leicht(a2123.Grund):
    """Für Ablehnungen, die nie bis zum Sammelstand kommen: zwei Aufgaben ohne Zweig und Commit – spart je Test die Git-Aufrufe der
    p-Pakete (A3020: Kurztest-Grenze)."""

    def setUp(self):
        super().setUp()
        with db.schreiben(self.con):
            self.a, self.b = (db.einfuegen(self.con, "aufgabe", projekt_id=self.pid, titel=t, angelegt_von="TL", angelegt_utc=db.jetzt(),
                                           status="wartet") for t in ("Plus", "Minus"))


def vor(stunden):
    t = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(hours=stunden)
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


class FrageHilfe:
    con: Any
    pid: int

    def frage(self, *aids, **mehr):
        return kern.frage_neu(self.con, self.pid, "TL", "entwickler", "Plus jetzt als Fix live?", [], empfehlung="A",
                              grund="dringend", pruefen=False, fix=list(aids), **mehr)

    def fix_ereignisse(self):
        return [dict(r) for r in self.con.execute("SELECT von, aufgabe_id, text FROM plan_ereignis WHERE projekt_id = ? AND art = ?",
                                                  (self.pid, ba.FIX))]


class FixFrage(FrageHilfe, Teststufen):
    def test_antwort_unter_fragen_stoesst_den_fix_an(self):
        fid = self.frage(self.a)
        f = self.con.execute("SELECT optionen FROM frage WHERE id = ?", (fid,)).fetchone()
        self.assertEqual([o["kenn"] for o in json.loads(f[0])], ["A", "B"])                # Ja/Nein setzt die AMW selbst
        self.assertEqual(self.fix_ereignisse(), [])                                          # vor der Antwort: kein Fix-OK
        kern.frage_antworten(self.con, self.pid, fid, "option", "A", "seite", von=kern.ENTWICKLER)
        (e,) = self.fix_ereignisse()
        self.assertEqual(e["aufgabe_id"], self.a)
        self.assertIn(f"(Fragen F{fid})", e["text"])
        self.assertTrue(e["text"].startswith("Fix-OK "))
        self.assertEqual(len(self.runde(TAG)), 1)                                            # die nächste Runde liefert aus –
        (a,) = self.angestossen()                                                            # A2467: mit allen grünen
        self.assertEqual((a["art"], a["pakete"]), (ba.LIVE, [self.a, self.b]))

    def test_nicht_im_sammelstand_meldet_es(self):
        fid = self.frage(self.b)
        with mock.patch.object(ba, "_fix_eintragen", side_effect=kern.AmwFehler("A nicht im Sammelstand")):
            kern.frage_antworten(self.con, self.pid, fid, "option", "A", "seite", von=kern.ENTWICKLER)   # die Antwort zählt trotzdem
        n = self.con.execute("SELECT kurz FROM nachricht WHERE projekt_id = ? AND kurz LIKE ?", (self.pid, "%kein Fix%")).fetchall()
        self.assertTrue(n)

    def test_cli_frage_neu_mit_fix(self):
        with mock.patch.object(cli, "_aus_agenten_sitzung", return_value=False):
            aus, fehler = self.cli("frage", "neu", "--an", "entwickler", "--kurz", "Plus als Fix?", "--empfehlung", "A", "--grund", "eilt",
                              "--fix", f"A{self.a}", "--geprueft", "keine Treffer", "--von", "TL")
        self.assertIn("angelegt", aus, fehler)
        fid = int(aus.split("F", 1)[1].split()[0])
        kern.frage_antworten(self.con, self.pid, fid, "option", "A", "seite", von=kern.ENTWICKLER)
        self.assertEqual([e["aufgabe_id"] for e in self.fix_ereignisse()], [self.a])

    def cli(self, *args):
        aus, fehler = io.StringIO(), io.StringIO()
        with redirect_stdout(aus), redirect_stderr(fehler):
            cli.main([*args, "--projekt", db.projekt_name(self.con, self.pid)])
        return aus.getvalue(), fehler.getvalue()


class FixFrageOhneFix(FrageHilfe, Leicht):
    def test_nein_oder_lead_gibt_nichts_frei(self):
        fid = self.frage(self.a)
        kern.frage_antworten(self.con, self.pid, fid, "option", "B", "seite", von=kern.ENTWICKLER)
        fid2 = self.frage(self.a)
        kern.frage_antworten(self.con, self.pid, fid2, "option", "A", "cli", von="TL")      # der Lead zählt nicht als OK
        self.assertEqual(self.fix_ereignisse(), [])

    def test_eigene_optionen_brauchen_die_fix_option_a(self):
        with self.assertRaisesRegex(kern.AmwFehler, "Fix-Frage"):
            kern.frage_neu(self.con, self.pid, "TL", "entwickler", "Fix?", [("X", "ja"), ("Y", "nein")], empfehlung="X", grund="g",
                           pruefen=False, fix=[self.a])
        with self.assertRaisesRegex(kern.AmwFehler, "A99999"):
            self.frage(99999)


class TlHilfe(unittest.TestCase):
    """Der TL (Co-Entwickler) und sein Wortlaut – vor Teststufen oder Leicht (keine eigenen Tests)."""
    con: Any
    pid: int

    def setUp(self):
        super().setUp()
        kern.agent_neu(self.con, self.pid, "CoTL")                                          # der TL = Co-Entwickler (B2995), nicht der Lead
        kern.projekt_einstellen(self.con, self.pid, "TL", co_entwickler="CoTL")

    def w(self, pid=None, zeit=None):
        return wissen.wortlaut_neu(self.con, pid or self.pid, "TL", "ja, A als Fix live", "chat-tl", zeit_utc=zeit)

    def fix_ereignisse(self):
        return self.con.execute("SELECT text FROM plan_ereignis WHERE projekt_id = ? AND art = ?", (self.pid, ba.FIX)).fetchall()


class TlMitWortlaut(TlHilfe, Teststufen):
    def test_gueltiger_wortlaut_gibt_den_fix_frei(self):
        w = self.w()
        ba.fix_freigeben_lead(self.con, self.pid, "CoTL", self.a, f"W{w}")
        (e,) = [dict(r) for r in self.con.execute("SELECT von, text FROM plan_ereignis WHERE projekt_id = ? AND art = ?",
                                                  (self.pid, ba.FIX))]
        self.assertIn(f"(über CoTL, W{w})", e["text"])
        self.assertEqual(len(self.runde(TAG)), 1)                                            # A2467: grün geht mit allen live
        self.assertEqual((self.angestossen()[0]["art"], self.angestossen()[0]["pakete"]), (ba.LIVE, [self.a, self.b]))

    def test_nicht_im_sammelstand(self):
        with self.assertRaisesRegex(kern.AmwFehler, "Sammelstand"):
            ba.fix_freigeben_lead(self.con, self.pid, "CoTL", 99999, f"W{self.w()}")

    def test_cli_tl_mit_wortlaut_aus_der_sitzung(self):
        w = self.w()
        with mock.patch.object(cli, "_aus_agenten_sitzung", return_value=True):
            self.assertEqual(cli.main(["freigabe", "fix", f"A{self.a}", "--wortlaut", f"W{w}", "--von", "CoTL",
                                       "--projekt", db.projekt_name(self.con, self.pid)]), 0)
            fehler = io.StringIO()
            with redirect_stderr(fehler):                                                       # Entwickler bleibt dem eigenen Terminal
                rc = cli.main(["freigabe", "fix", f"A{self.b}", "--von", kern.ENTWICKLER, "--projekt", db.projekt_name(self.con, self.pid)])
        self.assertEqual(rc, 1)
        self.assertIn("nur der Mensch", fehler.getvalue())
        self.assertEqual(len(self.runde(TAG)), 1)


class TlAbgelehnt(TlHilfe, Leicht):
    def test_ohne_fremde_alte_wortlaute_abgelehnt(self):
        for w, muster in ((None, "Wortlaut"), ("W99999", "W99999"), (f"W{self.w(zeit=vor(30))}", "24 h")):
            with self.assertRaisesRegex(kern.AmwFehler, muster):
                ba.fix_freigeben_lead(self.con, self.pid, "CoTL", self.a, w)
        with db.schreiben(self.con):
            anderes = db.einfuegen(self.con, "projekt", name="SweepIt3D", angelegt_utc=db.jetzt())
        kern.agent_neu(self.con, anderes, "TL", rolle="lead")                               # er erfasst dort den Wortlaut
        fremd = self.w(pid=anderes)
        with self.assertRaisesRegex(kern.AmwFehler, f"W{fremd}"):
            ba.fix_freigeben_lead(self.con, self.pid, "CoTL", self.a, f"W{fremd}")            # Wortlaut aus einem anderen Projekt
        self.assertEqual(self.fix_ereignisse(), [])

    def test_nur_der_tl_nicht_der_lead_nicht_jeder_agent(self):
        w = self.w()
        for wer in ("TL", "CC1"):                                                           # TL ist hier der Lead des Projekts
            with self.subTest(wer=wer), self.assertRaisesRegex(kern.AmwFehler, "nur der TL"):
                ba.fix_freigeben_lead(self.con, self.pid, wer, self.a, f"W{w}")
        self.assertEqual(self.fix_ereignisse(), [])
