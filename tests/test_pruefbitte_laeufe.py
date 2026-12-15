"""A2688 (TL, 08.12.: P1605/P1616/P1619/P1622 ohne Beleg der Testläufe – mehrfach → Automatismus): `amw pruefung bitte` und `paket fertig`
nehmen im Projekt AMW eine Prüfbitte für ein Paket mit Code nur mit Belegen an – (a) ein roter Lauf auf dem Test-Commit oder Basis-Stand
(--rot L<nr>), (b) ein grüner Lauf auf genau dem SHA (--gruen L<nr>). Den Kurztest findet oder startet die AMW selbst (A3011).
Ausnahmen: nur Doku/Texte (rot entfällt), Fix-OK."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import io
import json
import os
import subprocess
from contextlib import redirect_stdout
from unittest import mock

from amw import betrieb, buendel_auslieferung, cli, db, einrichtung, kern, testlauf
from tests.test_projekte import ZweiProjekte

OHNE = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def g(ordner, *args):
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "-C", ordner, *args], check=True, capture_output=True,
                          text=True, creationflags=OHNE).stdout.strip()


class Grund(ZweiProjekte):
    def setUp(self):
        super().setUp()
        self.repo = os.path.join(self.ordner.name, "repo")
        os.makedirs(self.repo)
        g(self.repo, "init", "-q", "-b", "main")
        self.schreiben("amw/x.py", "x = 1\n")
        self.basis = self.commit("Basis")
        g(self.repo, "checkout", "-q", "-b", "a1")
        kern.projekt_ordner_setzen(self.con, self.a, self.repo)
        self.aid = kern.aufgabe_neu(self.con, self.a, "TL", "Etwas", "Shop1", "Interaktiv, Grund: Test")
        p = mock.patch.object(einrichtung, "WURZEL", self.repo)                # Projekt AMW = Projektordner ist der AMW-Ordner
        p.start()
        self.addCleanup(p.stop)

    def schreiben(self, pfad, text):
        voll = os.path.join(self.repo, pfad)
        os.makedirs(os.path.dirname(voll), exist_ok=True)
        with open(voll, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        g(self.repo, "add", pfad)

    def commit(self, betreff):
        g(self.repo, "commit", "-q", "-m", betreff)
        return g(self.repo, "rev-parse", "HEAD")

    def lauf(self, sha, rc=0, befehl="python -X utf8 -m unittest tests.test_x", aufgabe=None, status="fertig"):
        with db.schreiben(self.con):
            return db.einfuegen(self.con, "lauf", projekt_id=self.a, agent="Shop1", beschreibung="Lauf", status=status, rc=rc,
                                angemeldet_utc=db.jetzt(), befehl=json.dumps(befehl.split()), aufgabe_id=aufgabe,
                                ergebnis=f"rc {rc} · Stand {sha} sauber · Ausgabe: x")

    def code_paket(self):
        self.schreiben("tests/test_x.py", "import tests.abschotten  # noqa\n")
        test = self.commit("A1: Test zuerst")
        self.schreiben("amw/x.py", "x = 2\n")
        return test, self.commit("A1: Fix")

    def bitte(self, sha, **kw):
        return betrieb.pruefbitte(self.con, self.a, "Shop1", "TL", "a1", sha, "Punkte", self.aid, ohne_bild="nur Code", belege=True, **kw)

    def abgewiesen(self, sha, **kw):
        with self.assertRaises(kern.AmwFehler) as e:
            self.bitte(sha, **kw)
        self.assertIn("Prüfbitte ohne Beleg der Testläufe", str(e.exception))
        return str(e.exception)

    def angenommen(self, sha, **kw):
        try:
            self.bitte(sha, **kw)
        except kern.AmwFehler as e:                                            # andere Prüfungen dürfen noch etwas sagen
            self.assertNotIn("Prüfbitte ohne Beleg der Testläufe", str(e))


class Laeufe(Grund):
    def test_ohne_roten_lauf_abgewiesen_mit_hinweis(self):
        test, fix = self.code_paket()
        gruen = self.lauf(fix)
        self.lauf(fix, befehl=testlauf.KURZ_BEFEHL + " --basis main")
        text = self.abgewiesen(fix, gruen=f"L{gruen}")
        self.assertIn("--rot L<nr>", text)
        self.assertIn(test[:8], text)                                          # sagt, wo der rote Lauf hingehört
        self.assertNotIn("Kurztest", text)                                     # den hat sie selbst gefunden

    def test_mit_l_nummern_angenommen(self):
        test, fix = self.code_paket()
        rot, gruen = self.lauf(test, rc=1), self.lauf(fix)
        self.lauf(fix, befehl=testlauf.KURZ_BEFEHL + " --basis main")
        self.angenommen(fix, rot=f"L{rot}", gruen=str(gruen))
        self.assertEqual(betrieb.laeufe_fehlen(self.con, self.a, fix, self.aid, f"L{rot}", f"L{gruen}"), [])

    def test_l_nummern_muessen_passen(self):
        test, fix = self.code_paket()
        self.lauf(fix, befehl=testlauf.KURZ_BEFEHL + " --basis main")
        rot_gruen, rot_anderer = self.lauf(test, rc=0), self.lauf("c" * 40, rc=1)
        gruen_alt, gruen_rot, offen = self.lauf(test), self.lauf(fix, rc=1), self.lauf(fix, status="laeuft")
        f = lambda r, gr: " ".join(betrieb.laeufe_fehlen(self.con, self.a, fix, self.aid, r, gr))
        self.assertIn(f"L{rot_gruen} ist nicht rot", f(f"L{rot_gruen}", f"L{gruen_alt}"))
        self.assertIn(f"L{rot_anderer} lief nicht auf einem Stand vor", f(f"L{rot_anderer}", None))
        self.assertIn(f"L{gruen_alt} lief nicht auf genau {fix[:8]}", f(None, f"L{gruen_alt}"))
        self.assertIn(f"L{gruen_rot} ist nicht grün", f(None, f"L{gruen_rot}"))
        self.assertIn(f"L{offen} ist noch nicht fertig", f(None, f"L{offen}"))
        self.assertIn("L99999 gibt es nicht", f("L99999", None))
        self.assertEqual(f(f"L{self.lauf(self.basis, rc=1)}", f"L{self.lauf(fix)}"), "")     # rot auf dem Basis-Stand zählt auch

    def test_doku_paket_ohne_rot_angenommen(self):
        self.schreiben("doc/hilfe/x.md", "# Hilfe\n")
        self.schreiben("amw/workbench/texte/de.json", "{}\n")
        doku = self.commit("A1: Hilfe")
        gruen = self.lauf(doku)
        self.lauf(doku, befehl=testlauf.KURZ_BEFEHL + " --basis main")
        self.angenommen(doku, gruen=f"L{gruen}")
        self.assertEqual(betrieb.laeufe_fehlen(self.con, self.a, doku, self.aid, None, f"L{gruen}"), [])

    def test_test_ergaenzen_braucht_kein_rot(self):
        """A3015 (Lead #49935, A3010): ein Paket vom Typ test-ergaenzen (A1895: nur Tests für bestehenden Code) braucht keinen roten
        Lauf – grün auf genau dem SHA bleibt Pflicht. Ein normales Paket mit denselben Dateien braucht rot weiter."""
        from amw import arbeitspaket
        self.schreiben("tests/test_x.py", "import tests.abschotten  # noqa – stabiler\n")
        nur_tests = self.commit("A1: Test stabilisiert")
        gruen = self.lauf(nur_tests)
        self.assertIn("rot", " ".join(betrieb.laeufe_fehlen(self.con, self.a, nur_tests, self.aid, None, f"L{gruen}")))
        arbeitspaket.setzen(self.con, self.a, "TL", self.aid, art="p", pakettyp="test-ergaenzen")
        self.assertEqual(betrieb.laeufe_fehlen(self.con, self.a, nur_tests, self.aid, None, f"L{gruen}"), [])
        self.assertIn("grün", " ".join(betrieb.laeufe_fehlen(self.con, self.a, nur_tests, self.aid, None, None)))

    def test_fix_ok_braucht_kein_rot_grün(self):
        _, fix = self.code_paket()
        self.lauf(fix, befehl=testlauf.KURZ_BEFEHL + " --basis main")
        with db.schreiben(self.con):
            db.einfuegen(self.con, "plan_ereignis", projekt_id=self.a, zeit_utc=db.jetzt(), von=kern.ENTWICKLER, art=buendel_auslieferung.FIX,
                         aufgabe_id=self.aid, text="Fix-OK")
        self.assertEqual(betrieb.laeufe_fehlen(self.con, self.a, fix, self.aid, None, None), [])

    def test_ohne_belege_flag_wie_bisher(self):
        _, fix = self.code_paket()                                             # Prüfung C / Rückmeldung der Arbeiter: die AMW rechnet selbst
        self.lauf(fix, befehl=testlauf.KURZ_BEFEHL + " --basis main")
        try:
            betrieb.pruefbitte(self.con, self.a, "Shop1", "TL", "a1", fix, "Punkte", self.aid, ohne_bild="nur Code")
        except kern.AmwFehler as e:
            self.assertNotIn("Prüfbitte ohne Beleg der Testläufe", str(e))

    def test_andere_projekte_nicht(self):
        _, fix = self.code_paket()
        with mock.patch.object(einrichtung, "WURZEL", os.path.join(self.ordner.name, "anderswo")):
            self.assertEqual(betrieb.laeufe_fehlen(self.con, self.a, fix, self.aid, None, None), [])


class Befehl(Grund):
    def test_cli_reicht_rot_und_gruen_durch(self):
        gesehen = {}
        with mock.patch.object(betrieb, "pruefbitte", side_effect=lambda *a, **k: gesehen.update(k) or 7):
            with redirect_stdout(io.StringIO()):
                cli.main(["pruefung", "bitte", "--pruefer", "TL", "--zweig", "a1", "--sha", "abc", "--aufgabe", str(self.aid),
                          "--rot", "L5", "--gruen", "L6", "--projekt", "Webshop", "--von", "Shop1"])
        self.assertEqual((gesehen.get("rot"), gesehen.get("gruen"), gesehen.get("belege")), ("L5", "L6", True))
