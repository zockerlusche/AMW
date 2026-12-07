"""A2447 (B2995, Marcel 05.12. 19:57 W2598; Fix-Fenster B2994): Fix-OK ohne Terminal.
1. Fix-Frage (amw frage neu … --fix A…): beantwortet der Mensch sie unter „Fragen“ mit der Fix-Option (A), gibt das jedes genannte Paket
   als Fix frei – wie amw freigabe fix, in allen Projekten. Protokoll „Fix-OK <Name> (Fragen F…)“.
2. Nur im Projekt AMW: amw freigabe fix A… --von <TL> --wortlaut W<nr> – nur der TL (Co-Entwickler, P1286), nicht der Lead; W gibt es
   im Projekt AMW und ist jünger als 24 h. Protokoll „Fix-OK <Name> (über <TL>, W…)“. Ohne/fremde/alte W → abgelehnt; Lead oder anderer
   Agent → abgelehnt; TL in einem anderen Projekt → abgelehnt; --von Entwickler bleibt
   nur dem Menschen im eigenen Terminal.
3. Das Paket muss im Sammelstand sein (grün) – wie bisher.
Echter Weg wie test_a2438_teststufen_nacht. Seit A2467 geht jedes grüne Paket ohnehin in der nächsten Runde live (alle grünen
gemeinsam) – das Fix-OK schadet nicht und bleibt als Protokoll; die Runde stößt keinen eigenen Fix mehr an (A2595)."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import datetime
import io
import json
from contextlib import redirect_stderr, redirect_stdout
from unittest import mock

from amw import buendel, buendel_auslieferung as ba, cli, db, kern, wissen
from tests.test_a2438_teststufen_nacht import TAG, Teststufen


def vor(stunden):
    t = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(hours=stunden)
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


class FixFrage(Teststufen):
    def frage(self, *aids, **mehr):
        return kern.frage_neu(self.con, self.pid, "TL", "entwickler", "Plus jetzt als Fix live?", [], empfehlung="A",
                              grund="dringend", pruefen=False, fix=list(aids), **mehr)

    def fix_ereignisse(self):
        return [dict(r) for r in self.con.execute("SELECT von, aufgabe_id, text FROM plan_ereignis WHERE projekt_id = ? AND art = ?",
                                                  (self.pid, ba.FIX))]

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

    def test_nein_oder_lead_gibt_nichts_frei(self):
        fid = self.frage(self.a)
        kern.frage_antworten(self.con, self.pid, fid, "option", "B", "seite", von=kern.ENTWICKLER)
        fid2 = self.frage(self.a)
        kern.frage_antworten(self.con, self.pid, fid2, "option", "A", "cli", von="TL")      # der Lead zählt nicht als OK
        self.assertEqual(self.fix_ereignisse(), [])

    def test_nicht_im_sammelstand_meldet_es(self):
        fid = self.frage(self.b)
        with mock.patch.object(ba, "_fix_eintragen", side_effect=kern.AmwFehler("A nicht im Sammelstand")):
            kern.frage_antworten(self.con, self.pid, fid, "option", "A", "seite", von=kern.ENTWICKLER)   # die Antwort zählt trotzdem
        n = self.con.execute("SELECT kurz FROM nachricht WHERE projekt_id = ? AND kurz LIKE ?", (self.pid, "%kein Fix%")).fetchall()
        self.assertTrue(n)

    def test_eigene_optionen_brauchen_die_fix_option_a(self):
        with self.assertRaisesRegex(kern.AmwFehler, "Fix-Frage"):
            kern.frage_neu(self.con, self.pid, "TL", "entwickler", "Fix?", [("X", "ja"), ("Y", "nein")], empfehlung="X", grund="g",
                           pruefen=False, fix=[self.a])
        with self.assertRaisesRegex(kern.AmwFehler, "A99999"):
            self.frage(99999)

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


class TlMitWortlaut(Teststufen):
    def setUp(self):
        super().setUp()
        p = mock.patch.object(buendel, "ist_amw", side_effect=lambda con, pid: pid == self.pid)
        p.start()
        self.addCleanup(p.stop)
        kern.agent_neu(self.con, self.pid, "CoTL")                                          # der TL = Co-Entwickler (B2995), nicht der Lead
        kern.projekt_einstellen(self.con, self.pid, "TL", co_entwickler="CoTL")

    def w(self, pid=None, zeit=None):
        return wissen.wortlaut_neu(self.con, pid or self.pid, "TL", "ja, A als Fix live", "chat-tl", zeit_utc=zeit)

    def test_gueltiger_wortlaut_gibt_den_fix_frei(self):
        w = self.w()
        ba.fix_freigeben_lead(self.con, self.pid, "CoTL", self.a, f"W{w}")
        (e,) = [dict(r) for r in self.con.execute("SELECT von, text FROM plan_ereignis WHERE projekt_id = ? AND art = ?",
                                                  (self.pid, ba.FIX))]
        self.assertIn(f"(über CoTL, W{w})", e["text"])
        self.assertEqual(len(self.runde(TAG)), 1)                                            # A2467: grün geht mit allen live
        self.assertEqual((self.angestossen()[0]["art"], self.angestossen()[0]["pakete"]), (ba.LIVE, [self.a, self.b]))

    def fix_ereignisse(self):
        return self.con.execute("SELECT text FROM plan_ereignis WHERE projekt_id = ? AND art = ?", (self.pid, ba.FIX)).fetchall()

    def test_ohne_fremde_alte_wortlaute_abgelehnt(self):
        for w, muster in ((None, "Wortlaut"), ("W99999", "W99999"), (f"W{self.w(zeit=vor(30))}", "24 h")):
            with self.assertRaisesRegex(kern.AmwFehler, muster):
                ba.fix_freigeben_lead(self.con, self.pid, "CoTL", self.a, w)
        with db.schreiben(self.con):
            anderes = db.einfuegen(self.con, "projekt", name="SweepIt3D", angelegt_utc=db.jetzt())
        kern.agent_neu(self.con, anderes, "TL", rolle="lead")
        kern.agent_neu(self.con, anderes, "CoTL")
        kern.projekt_einstellen(self.con, anderes, "TL", co_entwickler="CoTL")
        fremd = self.w(pid=anderes)
        with self.assertRaisesRegex(kern.AmwFehler, f"W{fremd}"):
            ba.fix_freigeben_lead(self.con, self.pid, "CoTL", self.a, f"W{fremd}")            # Wortlaut aus einem anderen Projekt
        with self.assertRaisesRegex(kern.AmwFehler, "Projekt AMW"):
            ba.fix_freigeben_lead(self.con, anderes, "CoTL", self.a, f"W{fremd}")           # TL im Projekt SweepIt3D
        self.assertEqual(self.fix_ereignisse(), [])

    def test_nur_der_tl_nicht_der_lead_nicht_jeder_agent(self):
        w = self.w()
        for wer in ("TL", "CC1"):                                                           # TL ist hier der Lead des Projekts
            with self.subTest(wer=wer), self.assertRaisesRegex(kern.AmwFehler, "nur der TL"):
                ba.fix_freigeben_lead(self.con, self.pid, wer, self.a, f"W{w}")
        self.assertEqual(self.fix_ereignisse(), [])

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
