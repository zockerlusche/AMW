"""A2304 (D2290 Gruppe 5, F5409 A): claude -p und der losgelöste Start nur über amw/claude_start.py (gesperrt).

Planer, Grob- und Feinplaner, Gegenleser, Stil-Leser und Folgen-Prüfer sind dafür frei: sie bauen nur Auftrag und Dateien.
Gegenrichtung: kein freies Modul ruft claude, arbeiter.laufen/befehl oder subprocess selbst auf – ein direkter Aufruf macht den
Test rot. zuarbeit läuft immer nur lesend (kein Parameter dafür), losgeloest nimmt nur feste Einstiege und Schalter/Zahlen.
"""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import glob
import inspect
import os
import re
import unittest
from unittest import mock

from amw import abnahme, claude_start

WURZEL = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FREI = ("planer", "grobplan", "feinplanung", "gegenlesen", "stil", "folgen")
ATTRAPPE = ["python", "-X", "utf8", os.path.join(WURZEL, "tests", "arbeiter_attrappe.py")]


def startet_selbst(text):
    """Was ein freies Modul nicht darf: claude -p direkt, arbeiter.laufen/befehl, einen eigenen Prozess (subprocess)."""
    funde = []
    if re.search(r"[\"']claude", text) and re.search(r"[\"']-p[\"']", text):
        funde.append("claude -p")
    funde += [m for m in ("arbeiter.laufen(", "arbeiter.befehl(") if m in text]
    if re.search(r"^\s*(import subprocess|from subprocess import)", text, re.M):
        funde.append("subprocess")
    return funde


class Gegenrichtung(unittest.TestCase):
    def test_kein_freies_modul_startet_selbst(self):
        offen = {}
        for f in sorted(glob.glob(os.path.join(WURZEL, "amw", "*.py"))):
            rel = os.path.relpath(f, WURZEL).replace(os.sep, "/")
            if abnahme.gesperrt([rel]):
                continue
            with open(f, encoding="utf-8") as d:
                text = d.read()
            funde = [x for x in startet_selbst(text) if x != "subprocess" or rel[4:-3] in FREI]
            if funde:
                offen[rel] = funde
        self.assertEqual(offen, {}, "Start nur über amw/claude_start.py (gesperrt)")

    def test_die_sechs_sind_frei_claude_start_gesperrt(self):
        for m in FREI:
            self.assertEqual(abnahme.gesperrt([f"amw/{m}.py"]), [], m)
        for pfad in ("amw/claude_start.py", "amw/arbeiter.py", "amw/abschluss.py", "amw/vorpruefung.py", "amw-planer.py",
                     "amw-gegenlesen.py", "amw-stil.py", "amw-folgen.py"):
            self.assertTrue(abnahme.gesperrt([pfad]), pfad)

    def test_erkennt_einen_direkten_aufruf(self):
        """Gegenprobe des Prüfers selbst: diese Zeilen in einem freien Modul machen den Test oben rot."""
        self.assertEqual(startet_selbst("befehl = ['claude', '-p', 'x']\n"), ["claude -p"])
        self.assertEqual(startet_selbst("r = arbeiter.laufen(p, a, None)\n"), ["arbeiter.laufen("])
        self.assertEqual(startet_selbst("import subprocess\n"), ["subprocess"])
        self.assertEqual(startet_selbst("r = claude_start.zuarbeit(con, 'planer', f, 'sonnet', 'medium')\n"), [])


class Losgeloest(unittest.TestCase):
    def starten(self, *args):
        with mock.patch.object(claude_start.subprocess, "Popen") as popen:
            popen.return_value.pid = 4711
            self.assertEqual(claude_start.losgeloest(*args), 4711)
        return popen.call_args

    def test_fester_einstieg_mit_schaltern_und_zahlen(self):
        a = self.starten("planer", "--fein", "--projekt-id", 3, "--boegen", "12,13", "--fassung", 2)
        befehl = a.args[0]
        self.assertEqual(befehl[1:4], ["-I", "-X", "utf8"])
        self.assertEqual(befehl[4], os.path.join(WURZEL, "amw-planer.py"))
        self.assertEqual(befehl[5:], ["--fein", "--projekt-id", "3", "--boegen", "12,13", "--fassung", "2"])
        self.assertNotIn("env", a.kwargs)                                  # erbt die Umgebung, keine fremde
        if os.name == "nt":
            self.assertEqual(a.kwargs["creationflags"], claude_start.LOSGELOEST | claude_start.OHNE_FENSTER)

    def test_kein_freier_pfad_und_kein_text(self):
        for args in (("amw-planer.py",), ("../x",), ("cmd",), ("planer", "--thema", "1 & calc"), ("planer", "C:/x.py"),
                     ("planer", "--fassung", None), ("planer", "-p")):
            with self.subTest(args=args), mock.patch.object(claude_start.subprocess, "Popen") as popen:
                with self.assertRaises(claude_start.StartFehler):
                    claude_start.losgeloest(*args)
                popen.assert_not_called()

    def test_startfehler_ist_ein_oserror(self):
        """Die Module fangen OSError beim Start schon ab („ließ sich nicht starten …“)."""
        self.assertTrue(issubclass(claude_start.StartFehler, OSError))

    def test_die_module_starten_nur_so(self):
        from amw import feinplanung, folgen, gegenlesen, grobplan, stil
        faelle = ((grobplan._spawn, (1, 4), "amw-planer.py", ["--projekt-id", "1", "--grob", "--fassung", "4"]),
                  (feinplanung._spawn, (1, [7, 8], 2), "amw-planer.py", ["--fein", "--projekt-id", "1", "--boegen", "7,8", "--fassung", "2"]),
                  (gegenlesen._spawn, (1, 2, 3), "amw-gegenlesen.py", ["--projekt-id", "1", "--thema", "2", "--fassung", "3"]),
                  (stil._spawn, (1, 9), "amw-stil.py", ["--projekt-id", "1", "--pruefung", "9"]),
                  (folgen._spawn, (1, 5), "amw-folgen.py", ["--projekt-id", "1", "--aenderung", "5"]))
        for f, args, einstieg, rest in faelle:
            with self.subTest(f=f.__module__), mock.patch.object(claude_start.subprocess, "Popen") as popen:
                popen.return_value.pid = 1
                f(*args)
                befehl = popen.call_args.args[0]
                self.assertEqual((befehl[4], befehl[5:]), (os.path.join(WURZEL, einstieg), rest))


class Zuarbeit(unittest.TestCase):
    def laufen(self, **kw):
        gesehen = {}

        def vorbereiten(klon):
            gesehen["git"] = os.path.isdir(os.path.join(klon, ".git"))
            with open(os.path.join(klon, "a.md"), "w", encoding="utf-8") as d:
                d.write("x")
            return "Auftrag\n\nDateien: a.md"
        with mock.patch("amw.arbeiter.laufen", return_value={"rc": 0}) as laufen, \
                mock.patch("amw.versionsprobe.geprueft", return_value="2.1.0"):
            self.assertEqual(claude_start.zuarbeit(None, "planer", vorbereiten, "sonnet", "medium", **kw), {"rc": 0})
        return laufen.call_args, gesehen

    def test_immer_nur_lesend_im_leeren_platz(self):
        a, gesehen = self.laufen(frist_s=60)
        self.assertTrue(gesehen["git"])                                    # leerer Platz mit eigenem git
        self.assertEqual(a.args[1:3], ("Auftrag\n\nDateien: a.md", None))   # kein Abnahme-Befehl
        self.assertEqual({k: a.kwargs[k] for k in ("modell", "effort", "nur_lesen", "geprueft", "frist_s")},
                         {"modell": "sonnet", "effort": "medium", "nur_lesen": True, "geprueft": "2.1.0", "frist_s": 60})
        self.assertNotIn("nur_lesen", inspect.signature(claude_start.zuarbeit).parameters)    # F5409 Punkt 1: kein Schalter dafür

    def test_programm_und_umgebung_nur_fuer_die_attrappe(self):
        a, _ = self.laufen(prog=ATTRAPPE, zusatz={"ATTRAPPE_ART": "gegenlesen"})
        self.assertEqual(a.kwargs["prog"], ATTRAPPE)
        for kw in ({"prog": "cmd.exe"}, {"prog": ["python", "x.py"]}, {"prog": []}, {"zusatz": {"PATH": "C:/x"}},
                   {"zusatz": {"ATTRAPPE_ART": "x", "CLAUDE_CONFIG_DIR": "C:/x"}}):
            with self.subTest(kw=kw), self.assertRaises(claude_start.StartFehler):
                self.laufen(**kw)

    def test_feinplaner_liest_die_antwort(self):
        """L4446: der Erfolgsweg nach zuarbeit (JSON aus der Antwort) – vorher fehlte dort der Import von planer."""
        from amw import feinplanung
        r = {"rc": 0, "ergebnis": {"result": '{"pakete": []}', "total_cost_usd": 0.12}}
        import sqlite3
        con = sqlite3.connect(":memory:")                                  # A3075: planen liest den Projektordner (pfad_repo)
        self.addCleanup(con.close)
        con.execute("CREATE TABLE projekt (id INTEGER PRIMARY KEY, pfad_repo TEXT)")
        with mock.patch.object(claude_start, "zuarbeit", return_value=r) as z:
            aus = feinplanung.planen(con, 1, [], None, "sonnet")
        self.assertEqual(aus, {"ergebnis": "{\"pakete\": []}", "usd": 0.12, "fehler": None})
        self.assertEqual(z.call_args.args[1], "feinplan")

    def test_art_nur_ein_wort(self):
        with mock.patch("amw.arbeiter.laufen") as laufen, self.assertRaises(claude_start.StartFehler):
            claude_start.zuarbeit(None, "../x", lambda k: "", "haiku", "low")
        laufen.assert_not_called()


class RechteGleich(unittest.TestCase):
    """A2304 auf main (A2300, Lead #36896): die vier frei gewordenen Module prüfen Rechte über rechte.py statt selbst – mit gleichem
    Verhalten: gleiche Bedingung für jeden Handelnden, und jede der fünf Sperren hält den Agenten auf und lässt Mensch bzw. Lead durch."""

    def setUp(self):
        import tempfile
        from amw import db, kern
        self.ordner = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.ordner.cleanup)
        u = mock.patch.dict(os.environ, {"AMW_DB": os.path.join(self.ordner.name, "amw.db")})
        u.start()
        self.addCleanup(u.stop)
        self.con = db.anlegen(os.environ["AMW_DB"])
        self.addCleanup(self.con.close)
        with db.schreiben(self.con):
            self.pid = db.einfuegen(self.con, "projekt", name="P", angelegt_utc=db.jetzt())
        kern.agent_neu(self.con, self.pid, "TL", rolle="lead")
        kern.agent_neu(self.con, self.pid, "CC1")

    def test_gleiche_bedingung_wie_vorher(self):
        from amw import kern, rechte
        for von in (kern.ENTWICKLER, "TL", "CC1", kern.ENTWICKLER.lower(), "", None, "Unbekannt"):
            with self.subTest(von=von):
                self.assertEqual(rechte.ist_mensch(von), von == kern.ENTWICKLER)                     # folgen (2×), grobplan
                self.assertEqual(rechte.mensch_oder_lead(self.con, self.pid, von),                   # feinplanung, planer
                                 von == kern.ENTWICKLER or kern.ist_lead(self.con, self.pid, von))

    def sperre(self, aufruf, meldung, darf, darf_nicht):
        """darf_nicht: die Sperre greift mit `meldung`; darf: sie greift nicht (ein späterer Fehler ist egal)."""
        with self.assertRaisesRegex(Exception, meldung):
            aufruf(darf_nicht)
        for von in darf:
            with self.subTest(von=von):
                try:
                    aufruf(von)
                except Exception as e:                                       # noqa: BLE001 – nur: nicht die Rechte-Sperre
                    self.assertNotRegex(str(e), meldung)

    def test_die_vier_sperren(self):                                         # A2950: die Sperre des Planers je Thema entfiel mit ihm
        from amw import feinplanung, folgen, grobplan, kern
        mensch_lead = (kern.ENTWICKLER, "TL")
        self.sperre(lambda v: feinplanung.neu_planen(self.con, self.pid, v, 999999), "Neu fein planen lassen", mensch_lead, "CC1")
        self.sperre(lambda v: folgen.vorschlagen(self.con, self.pid, v, "keine", 1), "Folgenprüfung gilt", (kern.ENTWICKLER,), "TL")
        self.sperre(lambda v: folgen.entscheiden(self.con, self.pid, v, 999999, True), "entscheidet der Mensch", (kern.ENTWICKLER,), "TL")
        self.assertEqual(grobplan._stimme(self.con, self.pid, kern.ENTWICKLER, "x", "b", "konzept"), ("mensch", [kern.ENTWICKLER]))
        with self.assertRaises(kern.AmwFehler):                               # der Lead allein ist nicht der Mensch
            grobplan._stimme(self.con, self.pid, "TL", "x", "b", "konzept")


if __name__ == "__main__":
    unittest.main()
