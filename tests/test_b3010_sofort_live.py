"""A2462 (B3010 Teil a, Marcel 08:02): Minuten von „fertig programmiert“ bis live.
Punkt 7: Von Hand gelieferte Pakete schließt die AMW selbst ab – A2455, A2459 (1.221.0), A2408 (1.222.0), A2431 (1.223.0) standen auf
„wartet auf Bündel“, weil ihr Inhalt als Kopie (andere SHAs) auf main kam; das Bündel nahm sie weiter als Kandidaten (Konflikt add/add,
#41089). Die AMW erkennt „Inhalt schon in main“ (Patch-Gleichheit je Commit, git cherry; zusammengefasst: jede Datei des Pakets steht
in main genau so) und schließt mit Beleg ab – Release-Commit und Version aus dem Tag. Der echte Weg: temporäres Repo, bz.kandidaten,
ba.runde."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import datetime
import json
import os
import shutil
import subprocess
import tempfile
import time
import unittest
from unittest import mock

from amw import betrieb, buendel_auslieferung as ba, buendel_zusammensetzen as bz, db, dienst, kern, pipe, testlauf
from tests.test_a2123_buendel_ohne_agent import Grund as A2123
from tests.test_a2438_teststufen_nacht import TAG
from tests.test_buendel_zusammensetzen import OHNE, T1, T2


class Grund(A2123):
    """A3019 (TL #50201: das Modul brauchte 180–212 s und blieb im Kurztest an der Zeitgrenze offen): dieselben Stände mit weniger
    git-Aufrufen – das Grund-Repo von ZGrund/A2123.setUp entsteht einmal je Testprozess per git und wird je Test kopiert; Paket-Zweige
    (commit) entstehen in einem git-Aufruf (fast-import). Der geprüfte Weg (Bündel, Kette, runde) bleibt echtes git."""
    _vorlage = None                     # (Ordner, [main nach „basis“, main nach „version“]) – nach dem ersten setUp dieses Prozesses
    _vorlage_ordner = None

    def setUp(self):
        v = Grund._vorlage
        self._aus_vorlage, self._merken = (list(v[1]), None) if v else (None, [])
        super().setUp()
        if v:
            self.assertEqual(self._aus_vorlage, [], "setUp der Vorlage fragte main seltener ab als beim Anlegen")
        else:
            Grund._vorlage_ordner = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)    # bis zum Ende des Testprozesses
            ziel = os.path.join(Grund._vorlage_ordner.name, "projekt")
            shutil.copytree(self.repo, ziel)
            Grund._vorlage = (ziel, list(self._merken))
        self._aus_vorlage = self._merken = None

    def git(self, *a, ordner=None):
        if self._aus_vorlage is not None and ordner is None:               # nur während setUp: die Schritte von ZGrund/A2123
            if a[0] == "init":
                shutil.copytree(Grund._vorlage[0], self.repo, dirs_exist_ok=True)
                return ""
            if a[0] in ("add", "commit"):
                return ""                                                  # dieselben Dateien stehen schon so in der Vorlage
            if a[:2] == ("rev-parse", "main"):
                return self._aus_vorlage.pop(0)
            raise AssertionError(f"git {' '.join(a)} im setUp – die Vorlage kennt den Schritt nicht")
        aus = super().git(*a, ordner=ordner)
        if self._merken is not None and a[:2] == ("rev-parse", "main"):
            self._merken.append(aus)
        return aus

    def commit(self, zweig, *staende):
        """Wie ZGrund.commit – Zweig von main mit einem Commit je Stand ({pfad: text}), die Arbeitskopie bleibt auf main; Rückgabe: Kopf –
        in einem git-Aufruf (fast-import) statt checkout/add/commit/rev-parse/checkout."""
        jetzt, strom = int(time.time()), []
        for nr, dateien in enumerate(staende, 1):
            text = f"{zweig} {nr}".encode()
            strom += [f"commit refs/heads/{zweig}".encode(), f"mark :{nr}".encode(), f"committer t <t@t> {jetzt} +0000".encode(),
                      b"data %d" % len(text), text] + ([f"from {self.main}".encode()] if nr == 1 else [])
            for rel, inhalt in dateien.items():
                b = inhalt.encode("utf-8")
                strom += [f"M 100644 inline {rel}".encode(), b"data %d" % len(b), b]
            strom.append(b"")
        marken = os.path.join(self.ordner.name, f"marken-{zweig.replace('/', '_')}.txt")
        subprocess.run(["git", "-C", self.repo, "fast-import", "--quiet", f"--export-marks={marken}"], input=b"\n".join(strom) + b"\n",
                       check=True, capture_output=True, creationflags=OHNE)
        with open(marken, encoding="utf-8") as f:
            return dict(z.split() for z in f.read().splitlines() if z.strip())[f":{len(staende)}"]

    def hand(self, kopf, version, quetschen=False, nur=None, ohne=(), dazu=None):
        """Wie 1.221.0 „Fix von Hand“: die Commits des Pakets als Kopie auf main (andere SHAs), Versions-Commit, Tag.
        ohne: Dateien, die beim Live-Gang gelöscht werden; dazu: {pfad: text}, beim Live-Gang neu geschrieben (gebaute Dateien)."""
        self.git("checkout", "-q", "main")
        if quetschen:                                                   # zusammengefasst in einen Commit
            self.git("merge", "--squash", "-q", kopf)
            self.git("commit", "-q", "-m", "Paket zusammengefasst")
        else:
            self.git("cherry-pick", nur or f"{self.main}..{kopf}")
        if ohne:
            self.git("rm", "-q", "--", *ohne)
        self.schreiben({"amw/__init__.py": f'__version__ = "{version}"\n', **(dazu or {})})
        self.git("add", "-A")
        self.git("commit", "-q", "-m", f"{version}: von Hand")
        self.git("tag", f"v{version}")
        return self.git("rev-parse", "main")

    def paket(self):
        a = self.fenster("Brett", T1, {"lib/a.py": "A = 1\n"}, {"lib/b.py": "B = 1\n"})
        return a, self.git("rev-parse", f"fenster-A{a}")

    def runde(self):
        return ba.runde(self.con, jetzt=TAG, starten=[].append)

    def aufgabe(self, a):
        return self.con.execute("SELECT status, beleg, zusammenfassung FROM aufgabe WHERE id = ?", (a,)).fetchone()

    def kandidat(self, a):
        return a in [p["id"] for p in bz.kandidaten(self.con, self.pid)]


class VonHandGeliefert(Grund):
    def test_kopie_auf_main_wird_fertig_mit_beleg_und_version(self):
        a, kopf = self.paket()
        rel = self.hand(kopf, "1.2.4")
        self.assertTrue(self.kandidat(a))
        self.runde()                                                    # Schalter aus: abschließen gilt trotzdem (kein Ausliefern)
        z = self.aufgabe(a)
        self.assertEqual(z["status"], "fertig")
        self.assertTrue(rel.startswith(z["beleg"]) and len(z["beleg"]) >= 7, z["beleg"])
        self.assertIn("1.2.4", z["zusammenfassung"])
        self.assertFalse(self.kandidat(a))
        self.assertIn(a, [r[0] for r in self.con.execute("SELECT aufgabe_id FROM plan_ereignis WHERE art = 'auto_fertig'")])
        self.assertTrue([k for k in self.an_lead() if f"A{a}" in k and "1.2.4" in k], self.an_lead())
        self.runde()
        self.assertEqual(len([k for k in self.an_lead() if f"A{a}" in k]), 1)   # einmal, nicht je Runde

    def test_zusammengefasst_auf_main_wird_fertig(self):
        a, kopf = self.paket()
        self.hand(kopf, "1.2.4", quetschen=True)
        self.runde()
        self.assertEqual(self.aufgabe(a)["status"], "fertig")

    def test_nur_ein_teil_auf_main_bleibt_offen(self):
        a, kopf = self.paket()
        self.hand(kopf, "1.2.4", nur=self.git("rev-parse", f"{kopf}~1"))     # nur der erste der beiden Commits
        self.runde()
        self.assertNotEqual(self.aufgabe(a)["status"], "fertig")
        self.assertTrue(self.kandidat(a))

    def test_nicht_auf_main_bleibt_offen(self):
        a, _ = self.paket()
        self.runde()
        self.assertNotEqual(self.aufgabe(a)["status"], "fertig")
        self.assertTrue(self.kandidat(a))

    def test_in_main_erkennt_kopie_und_teil(self):
        _, kopf = self.paket()
        self.assertIsNone(bz.in_main(self.repo, kopf))
        rel = self.hand(kopf, "1.2.4")
        self.assertEqual(bz.in_main(self.repo, kopf), {"sha": rel, "version": "1.2.4"})


class InMainNachtrag(Grund):
    """A2465: main hat Dateien gelöscht, die das Paket änderte (Paket-Tests beim Live-Gang gelöscht, A2408) – trotzdem „drin“;
    eine Teil-Lieferung schließt die Aufgabe nicht ab: nur der letzte grüne Stand zählt. Pakete mit zwei Commits: zusammengefasst auf
    main hat der eine Commit einen anderen Patch – so greift der Vergleich Datei für Datei (L5876: mit einem Commit fand git cherry ihn)."""

    def ohne(self, *pfade):
        self.git("checkout", "-q", "main")
        self.git("rm", "-q", "--", *pfade)
        self.git("commit", "-q", "-m", "Paket-Tests gelöscht")

    def test_paket_test_auf_main_geloescht_zaehlt_als_drin(self):
        a = self.fenster("Brett", T1, {"lib/a.py": "A = 1\n"}, {"tests/test_a9999_brett.py": "# Paket-Test\n"})
        kopf = self.git("rev-parse", f"fenster-A{a}")
        self.git("checkout", "-q", "main")
        self.git("merge", "--squash", "-q", kopf)
        self.git("commit", "-q", "-m", "von Hand")
        self.ohne("tests/test_a9999_brett.py")
        self.schreiben({"amw/__init__.py": '__version__ = "1.2.4"\n'})
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "1.2.4: von Hand")
        self.git("tag", "v1.2.4")
        self.assertEqual(bz.in_main(self.repo, kopf)["version"], "1.2.4")
        self.runde()
        self.assertEqual(self.aufgabe(a)["status"], "fertig")

    def test_geaenderte_datei_auf_main_geloescht_zaehlt_als_drin(self):
        a = self.fenster("Brett", T1, {"lib/a.py": "A = 1\n"}, {"lib/y.py": "Y = 2\n"})      # lib/y.py gab es schon
        kopf = self.git("rev-parse", f"fenster-A{a}")
        self.hand(kopf, "1.2.4", quetschen=True, ohne=("lib/y.py",))                         # zusammengefasst: Datei für Datei
        self.assertEqual(bz.in_main(self.repo, kopf)["version"], "1.2.4")

    def test_neue_datei_fehlt_in_main_nicht_drin(self):
        a = self.fenster("Brett", T1, {"lib/a.py": "A = 1\n"}, {"lib/neu.py": "N = 1\n"})
        kopf = self.git("rev-parse", f"fenster-A{a}")
        self.hand(kopf, "1.2.4", quetschen=True, ohne=("lib/neu.py",))                       # Code, den das Paket neu brachte
        self.assertIsNone(bz.in_main(self.repo, kopf))

    def test_spaetere_version_aendert_weiter_erster_passender_tag(self):
        """CCamwTL #41209: A2408 (1.222.0), A2460 (1.225.0) blieben offen – spätere Versionen änderten dieselben Dateien weiter; die
        gebaute Seite baut jede Auslieferung neu."""
        a = self.fenster("Brett", T1, {"lib/a.py": "A = 1\n"}, {"web/inc/seite.html": "<p>Paket</p>\n"})
        kopf = self.git("rev-parse", f"fenster-A{a}")
        rel = self.hand(kopf, "1.2.4", quetschen=True, dazu={"web/inc/seite.html": "<p>gebaut 1.2.4</p>\n"})
        self.schreiben({"lib/a.py": "A = 2\n"})                                                # 1.2.5 ändert dieselbe Datei weiter
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "weiter")
        self.schreiben({"amw/__init__.py": '__version__ = "1.2.5"\n'})
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "1.2.5: später")
        self.git("tag", "v1.2.5")
        self.assertEqual(bz.in_main(self.repo, kopf), {"sha": rel, "version": "1.2.4"})
        self.runde()
        self.assertEqual(self.aufgabe(a)["status"], "fertig")

    def test_teil_lieferung_schliesst_nicht_ab(self):
        a, kopf = self.paket()
        self.hand(kopf, "1.2.4")                                                               # Teil 1 von Hand live
        self.pruefung(a, f"fenster-A{a}-2", "e" * 40, T1, ergebnis="offen")                    # Teil 2: Prüfbitte offen
        self.runde()
        self.assertNotEqual(self.aufgabe(a)["status"], "fertig")
        self.pruefung(a, f"fenster-A{a}-2", self.commit(f"fenster-A{a}-2", {"lib/c.py": "C = 1\n"}), T1)   # Teil 2 grün, nicht in main
        self.runde()
        self.assertNotEqual(self.aufgabe(a)["status"], "fertig")


class Takt(unittest.TestCase):
    """A2465 Punkt 5: die Bündel-Runde jede Minute – eigener Takt, nicht im 10-min-Block (LUECKEN_S)."""

    def setUp(self):
        self.ordner = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.ordner.cleanup)
        self.con = db.anlegen(os.path.join(self.ordner.name, "t.db"))
        self.addCleanup(self.con.close)
        with db.schreiben(self.con):
            db.einfuegen(self.con, "projekt", name="P", angelegt_utc=db.jetzt())
        for p in (mock.patch.dict(os.environ, {"LOCALAPPDATA": self.ordner.name}), mock.patch.object(pipe, "senden"),
                  mock.patch.object(pipe, "lebt", return_value=False)):
            p.start()
            self.addCleanup(p.stop)
        self.runden = mock.patch.object(ba, "runde", return_value=[])
        self.gerufen = self.runden.start()
        self.addCleanup(self.runden.stop)

    def test_jede_minute_unabhaengig_vom_luecken_block(self):
        d = dienst.Dienst(self.con)
        d.aufsicht()
        if d.buendel_faden:                                                                    # eigener Faden
            d.buendel_faden.join(30)
        self.assertEqual(self.gerufen.call_count, 1)
        d._luecken_zuletzt = time.time()                                                       # 10-min-Block nicht fällig
        d.aufsicht()
        if d.buendel_faden:                                                                    # eigener Faden
            d.buendel_faden.join(30)
        self.assertEqual(self.gerufen.call_count, 1)                                           # nach 30 s noch nicht
        d._buendel_zuletzt -= dienst.BUENDEL_S + 1
        d.aufsicht()
        if d.buendel_faden:                                                                    # eigener Faden
            d.buendel_faden.join(30)
        self.assertEqual(self.gerufen.call_count, 2)                                           # nach einer Minute wieder
        self.assertEqual(dienst.BUENDEL_S, 60)


class TeilPruefbitte(Grund):
    """A2465 (CCamwTL #41158): eine Prüfbitte mit --teil liefert nur einen Teil der Aufgabe. Kommt ihr Stand auf main, schließt Punkt 7 die
    Aufgabe NICHT ab (wie A2462 am 06.12., von seinem eigenen Punkt 7 ganz abgeschlossen) – das Paket ist aber auch kein Kandidat mehr
    (sonst stieße das Bündel wieder auf sich selbst), und der Lead erfährt einmal „Teil live“."""

    def bitte(self, a, zweig, kopf, teil):
        with mock.patch("amw.vorpruefung.anstossen"), mock.patch("amw.versionsnummer.pruefen"), \
                mock.patch("amw.betrieb.fremde_a_nummern", lambda *x: []):
            prid = betrieb.pruefbitte(self.con, self.pid, "CC1", "TL", zweig, kopf, "Punkte", a, ohne_bild="nur Code", teil=teil)
        betrieb.pruefung_ergebnis(self.con, self.pid, "TL", prid, "gruen")
        return prid

    def geliefert(self, teil):
        a = kern.aufgabe_neu(self.con, self.pid, "TL", "Umbau", "CC1")
        kopf = self.commit(f"umbau-A{a}", {"lib/a.py": "A = 1\n"})
        self.bitte(a, f"umbau-A{a}", kopf, teil)
        self.hand(kopf, "1.2.4")
        self.runde()
        return a

    def test_teil_live_schliesst_nicht_ab_und_ist_kein_kandidat(self):
        a = self.geliefert(teil=True)
        self.assertNotEqual(self.aufgabe(a)["status"], "fertig")
        self.assertFalse(self.kandidat(a))
        self.assertTrue([k for k in self.an_lead() if f"A{a}" in k and "Teil" in k and "1.2.4" in k], self.an_lead())
        self.runde()
        self.assertEqual(len([k for k in self.an_lead() if f"A{a}" in k and "Teil" in k]), 1)   # einmal

    def test_ohne_teil_wie_bisher_fertig(self):
        a = self.geliefert(teil=False)
        self.assertEqual(self.aufgabe(a)["status"], "fertig")

    def test_teil_nur_mit_aufgabe_und_als_befehl(self):
        with self.assertRaises(kern.AmwFehler):
            betrieb.pruefbitte(self.con, self.pid, "CC1", "TL", "z", "a" * 40, teil=True)
        from amw import cli
        self.assertTrue(cli.parser().parse_args(["pruefung", "bitte", "--teil"]).teil)


class SofortLive(Grund):
    """A2467 (B3010 Punkte 1/8/9/10/13): ein grünes Paket geht in der nächsten Runde (jede Minute) live – kein Nacht-Bündel, kein Fix-OK,
    kein zweiter Testlauf: der grüne Kurztest auf genau dem Paket-Stand ist der Beleg (die Kette nimmt ihn nur mit der Bündel-Marke).
    Mehrere grüne einer Runde gehen gemeinsam (EIN Neustart). Konflikt mit main → Befund an den Agenten. Ohne Kurztest rechnet das
    Bündel die Tests der Änderung (wie bisher der Fix). Die Paket-Tests der gelieferten Pakete (tests/test_a<nr>*) gehen beim Live-Gang."""

    def setUp(self):
        super().setUp()
        self.an()
        kern.projekt_einstellen(self.con, self.pid, "TL", kurztest_befehl=testlauf.KURZ_BEFEHL)   # A3019: wie die AMW (vorgaben_amw)

    def kurztest(self, sha):
        with db.schreiben(self.con):
            return db.einfuegen(self.con, "lauf", projekt_id=self.pid, agent="CC1", beschreibung=f"Kurztest @{sha[:8]}", status="fertig", rc=0,
                                befehl=json.dumps(testlauf.KURZ_BEFEHL.split() + ["--basis", "main"]), ergebnis=f"Stand {sha} sauber",
                                angemeldet_utc=db.jetzt(), start_utc=db.jetzt(), ende_utc=db.jetzt())

    def gruen(self, titel, zeit, *staende, kurz=True):
        a = self.fenster(titel, zeit, *staende)
        kopf = self.git("rev-parse", f"fenster-A{a}")
        return a, (self.kurztest(kopf) if kurz else None)

    def anstoesse(self):
        return [e for e in self.ereignisse() if e.get("schritt") == "angestossen"]

    def laeufe(self):
        return self.con.execute("SELECT count(*) FROM lauf WHERE projekt_id = ?", (self.pid,)).fetchone()[0]

    def tags(self):
        return self.git("tag", "--list").split()

    def test_gruen_mit_kurztest_geht_ohne_zweiten_lauf_live(self):
        """Mit dem Kurztest-Beleg (A3019: früher ein eigener Test mit demselben Ablauf): nur mit Marke und grünem Kurztest."""
        a, kl = self.gruen("Brett", T1, {"lib/a.py": "A = 1\n"})
        self.assertIsNone(ba.kurztest_beleg(self.con, self.pid, "buendel-1.2.4", "f" * 40))     # ohne Bündel: nichts
        n = self.laeufe()
        self.assertEqual(len(self.runde()), 1)                                                # am Tag, ohne Fix-OK
        (e,) = self.anstoesse()
        self.assertEqual((e["art"], e["pakete"]), (ba.LIVE, [a]))
        self.assertEqual(self.los(), "ausgeliefert")
        self.assertEqual(self.laeufe(), n)                                                     # kein zweiter Testlauf
        self.assertEqual(self.git("rev-parse", "main"), self.git("rev-parse", "buendel-1.2.4"))
        self.assertEqual(self.tags(), ["v1.2.4"])
        sha = self.git("rev-parse", "main")
        self.assertEqual(ba.kurztest_beleg(self.con, self.pid, "buendel-1.2.4", sha), [kl])
        self.assertEqual(self.runde(), [])                                                     # danach nichts mehr
        self.assertIsNone(ba.kurztest_beleg(self.con, self.pid, "buendel-1.2.4", "e" * 40))     # anderer Stand: keine Marke
        with db.schreiben(self.con):
            self.con.execute("UPDATE lauf SET rc = 1 WHERE id = ?", (kl,))
        self.assertIsNone(ba.kurztest_beleg(self.con, self.pid, "buendel-1.2.4", sha))          # Kurztest nicht grün: kein Beleg

    def test_mehrere_gruene_gemeinsam_ein_live(self):
        a, _ = self.gruen("Brett", T1, {"lib/a.py": "A = 1\n"})
        b, _ = self.gruen("Menü", T2, {"lib/b.py": "B = 1\n"})
        self.assertEqual(len(self.runde()), 1)
        self.assertEqual(self.anstoesse()[-1]["pakete"], [a, b])
        self.assertEqual(self.los(), "ausgeliefert")
        self.assertEqual(self.tags(), ["v1.2.4"])                                              # eine Version, ein Neustart
        self.assertEqual(self.git("show", "main:lib/b.py"), "B = 1")

    def test_ohne_kurztest_rechnet_die_tests_der_aenderung(self):
        self.gruen("Brett", T1, {"lib/a.py": "A = 1\n"}, kurz=False)
        n = self.laeufe()
        self.runde()
        self.assertEqual(self.los(), "ausgeliefert")
        self.assertEqual(self.laeufe(), n + 1)

    def test_paket_tests_beim_live_geloescht(self):
        a = kern.aufgabe_neu(self.con, self.pid, "TL", "Brett", "CC1")
        kopf = self.commit(f"fenster-A{a}", {"lib/a.py": "A = 1\n", f"tests/test_a{a:04d}_brett.py": "# Paket-Test\n"})   # wie A0001_…
        self.pruefung(a, f"fenster-A{a}", kopf, T1)
        self.kurztest(kopf)
        self.runde()
        self.assertEqual(self.los(), "ausgeliefert")
        self.assertEqual(self.git("ls-tree", "--name-only", "main", "tests/"), "")             # Paket-Test weg, in Git bleibt er
        self.assertIn("Paket-Tests", self.git("log", "--format=%s", "main"))
        self.assertEqual(self.git("show", "main:lib/a.py"), "A = 1")

    def test_konflikt_mit_main_zurueck_an_den_agenten(self):
        a, _ = self.gruen("Brett", T1, {"lib/x.py": "def f():\n    return 2\n"})
        self.git("checkout", "-q", "main")
        self.schreiben({"lib/x.py": "def f():\n    return 9\n"})
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "main bewegt")
        self.runde()
        self.assertEqual(self.los(), "nichts")
        self.assertTrue([e for e in self.ereignisse(ba.BEFUND) if e.get("aufgabe") == a and e.get("art") == "konflikt"])
        self.assertEqual(self.runde(), [])                                                     # dieselben Pakete nicht immer wieder

    def test_wann_sagt_live(self):
        self.assertEqual(ba.wann(self.con, self.pid)["wann"], ba.LIVE)

    def test_abnahme_kette_an_erst_mit_merge_ok(self):
        """A2467 Punkt 11 (#41127): die Projekt-Wahl abnahme_kette (A1858 „Freigabe über alle“) bleibt – mit „an“ geht ein grünes Paket erst
        mit dem Merge-OK des Merge-Dienstes live (im Projekt AMW ist sie aus)."""
        with db.schreiben(self.con):
            e = json.loads(self.con.execute("SELECT einstellungen FROM projekt WHERE id = ?", (self.pid,)).fetchone()[0] or "{}")
            e.update({"abnahme_kette": "an", "merge_dienst": "TL"})
            self.con.execute("UPDATE projekt SET einstellungen = ? WHERE id = ?", (json.dumps(e), self.pid))
        a, _ = self.gruen("Brett", T1, {"lib/a.py": "A = 1\n"})
        self.assertEqual(self.runde(), [])
        self.assertEqual(self.anstoesse(), [])
        self.merge_ereignis(a, f"fenster-A{a}")
        self.assertEqual(len(self.runde()), 1)
        self.assertEqual(self.anstoesse()[-1]["pakete"], [a])

    def test_p_pakete_laufen_kein_warten_keine_neuen_starts(self):
        """A2467 Punkt 13 (CCamwTL #41322): laufen p-Pakete, wartet die AMW nicht 30 min im Wartungsmodus – die Runde liefert nicht aus
        und versucht es in der nächsten Minute wieder; solange ein grünes Paket wartet, startet die AMW keine NEUEN p-Pakete, die
        laufenden enden normal. Nur im Projekt AMW (dort startet die Auslieferung den Dienst neu)."""
        from amw import waechter
        a, _ = self.gruen("Brett", T1, {"lib/a.py": "A = 1\n"})
        with mock.patch.object(ba, "ist_amw", return_value=True), mock.patch.object(waechter, "p_laufend", return_value=True):
            self.assertEqual(self.runde(), [])
        self.assertEqual(self.anstoesse(), [])
        lw = waechter.live_wartet()
        assert lw is not None
        self.assertEqual(lw["pakete"], [a])
        self.assertEqual(waechter.zustand()["wartung"], None)                                  # kein Wartungsmodus – kein Warten
        p = kern.aufgabe_neu(self.con, self.pid, "TL", "Neu", "CC1")
        from amw import arbeitspaket
        arbeitspaket.setzen(self.con, self.pid, "TL", p, art="p")
        r = waechter.pruefen(self.con, self.pid, p)
        self.assertFalse(r["ok"])
        self.assertIn("Grüne Pakete warten", r["grund"])                                       # kein neuer p-Start
        with mock.patch.object(ba, "ist_amw", return_value=True), mock.patch.object(waechter, "p_laufend", return_value=False):
            self.assertEqual(len(self.runde()), 1)                                             # nächste Minute: live
        self.assertIsNone(waechter.live_wartet())
        self.assertEqual((waechter.vor_auslieferung.__defaults__ or (None,))[0], 1800)         # von Hand: wie bisher

    def test_p_pakete_anderes_projekt_haelt_nicht_auf(self):
        from amw import waechter
        self.gruen("Brett", T1, {"lib/a.py": "A = 1\n"})
        with mock.patch.object(ba, "ist_amw", return_value=False), mock.patch.object(waechter, "p_laufend", return_value=True):
            self.assertEqual(len(self.runde()), 1)                                             # ohne Dienst-Neustart: nicht warten
        self.assertIsNone(waechter.live_wartet())


class WartetAufBuendel(Grund):
    """CCamwTL #41245: A2460 (1.225.0) und A2458 (1.227.0) blieben nach dem Hand-Live offen – grün, Wartegrund stapel:buendel offen, aber
    nicht unter bz.kandidaten (z. B. ein p-Paket außerhalb der Merge-Reihe). Punkt 7 schließt auch sie ab."""

    def test_gruen_wartet_auf_buendel_ohne_kandidat_wird_fertig(self):
        from amw import arbeitspaket, wartegrund
        a = kern.aufgabe_neu(self.con, self.pid, "TL", "Kerne", "CC1")
        arbeitspaket.setzen(self.con, self.pid, "TL", a, art="p")                              # p-Paket, nie in merge_reihe
        kopf = self.commit(f"kerne-A{a}", {"lib/k.py": "K = 1\n"})
        self.pruefung(a, f"kerne-A{a}", kopf, T1)
        with db.schreiben(self.con):
            wartegrund.anlegen(self.con, self.pid, "AMW", a, ba.BUENDEL_GRUND)
        self.assertFalse(self.kandidat(a))
        self.hand(kopf, "1.2.4")
        self.runde()
        z = self.aufgabe(a)
        self.assertEqual(z["status"], "fertig")
        self.assertIn("1.2.4", z["zusammenfassung"])

    def test_ohne_wartegrund_und_ohne_kandidat_bleibt(self):
        from amw import arbeitspaket
        a = kern.aufgabe_neu(self.con, self.pid, "TL", "Kerne", "CC1")
        arbeitspaket.setzen(self.con, self.pid, "TL", a, art="p")
        kopf = self.commit(f"kerne-A{a}", {"lib/k.py": "K = 1\n"})
        self.pruefung(a, f"kerne-A{a}", kopf, T1)
        self.hand(kopf, "1.2.4")
        self.runde()
        self.assertNotEqual(self.aufgabe(a)["status"], "fertig")                               # nur, wer auf das Bündel wartet


class AblaufHaengt(Grund):
    """A2527 Punkt 16 (06.12. 11:07–12:41: ein Bündel-Ablauf hing nach seinem abgebrochenen Gesamtlauf, pulste weiter und sperrte jede
    Auslieferung im Projekt AMW 94 min): endet der Lauf als „abgebrochen“, beendet sich der Ablauf selbst (frei, Meldung an den Lead);
    ein Ablauf ohne Fortschritt > 15 min gibt das Projekt frei – der Prozess wird gemeldet, nicht beendet."""

    def setUp(self):
        super().setUp()
        self.an()

    def test_abgebrochener_lauf_beendet_den_ablauf(self):
        self.fenster("Brett", T1, {"lib/a.py": "A = 1\n"})                                    # ohne Kurztest: das Bündel rechnet
        with db.schreiben(self.con):
            lid = db.einfuegen(self.con, "lauf", projekt_id=self.pid, agent="TL", beschreibung="Gesamtlauf Bündel 1.2.4 @x", status="abgebrochen",
                               angemeldet_utc=db.jetzt())
        self.runde()
        self.assertEqual(self.los(rechnen=lambda stand: (None, lid, None)), "abgebrochen")     # rc None ohne Grund: kein „rot“, kein Teilen
        self.assertIsNone(ba.ablauf_sperre(self.con, self.pid))
        self.assertNotIn("geteilt", [e.get("schritt") for e in self.ereignisse()])
        self.assertTrue([k for k in self.an_lead() if "abgebrochen" in k], self.an_lead())

    def sperre_alt(self, minuten):
        alt = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(minutes=minuten)).strftime("%Y-%m-%dT%H:%M:%SZ")
        with db.schreiben(self.con):
            db.einfuegen(self.con, "plan_ereignis", projekt_id=self.pid, zeit_utc=alt, von="AMW", art=ba.ART,
                         text=json.dumps({"schritt": "zusammengesetzt"}))
            return db.einfuegen(self.con, "plan_ereignis", projekt_id=self.pid, zeit_utc=alt, von="AMW", art=ba.SPERRE,
                                text=json.dumps({"prozess": os.getpid(), "puls": db.jetzt()}))   # Prozess lebt, Herzschlag frisch

    def test_ohne_fortschritt_15_min_frei_und_gemeldet(self):
        self.sperre_alt(20)
        self.assertIsNone(ba.hindernis(self.con, self.pid))
        self.assertTrue([k for k in self.an_lead() if "ohne Fortschritt" in k and str(os.getpid()) in k], self.an_lead())
        self.assertIsNone(ba.hindernis(self.con, self.pid))
        self.assertEqual(len([k for k in self.an_lead() if "ohne Fortschritt" in k]), 1)      # einmal

    def test_mit_laufendem_gesamtlauf_kein_stillstand(self):
        self.sperre_alt(20)
        with db.schreiben(self.con):
            db.einfuegen(self.con, "lauf", projekt_id=self.pid, agent="TL", beschreibung="Gesamtlauf Bündel 1.2.4 @x", status="laeuft",
                         angemeldet_utc=db.jetzt(), start_utc=db.jetzt())
        self.assertIn("Ablauf läuft", ba.hindernis(self.con, self.pid) or "")

    def test_kurz_still_bleibt_gesperrt(self):
        self.sperre_alt(5)
        self.assertIn("Ablauf läuft", ba.hindernis(self.con, self.pid) or "")


class ReleaseNachtragen(Grund):
    """A2527 Punkt 17: von Hand gelieferte Versionen (1.221.0–1.231.0) hatten keinen Release-Eintrag – „Versionen heute“ im Leitstand
    stimmte nicht. Die Runde trägt für einen Versions-Tag ohne Eintrag einen nach (Titel und Text aus dem CHANGELOG an dem Stand)."""

    def test_tag_ohne_eintrag_wird_nachgetragen(self):
        a, kopf = self.paket()
        self.hand(kopf, "1.2.4", dazu={"CHANGELOG.md": "# Änderungen\n\n## 1.2.4 – 06.12.2026 · Von Hand geliefert\n- Brett\n\n## 1.2.3 – 01.11.2026 · Alt\n- alt\n"})
        with db.schreiben(self.con):                                                           # die Kette trug die nächste ein
            db.einfuegen(self.con, "release", projekt_id=self.pid, art="version", version="1.2.5", zeit_utc=db.jetzt(), titel="1.2.5",
                         eingetragen_von="AMW")
        self.runde()
        r = self.con.execute("SELECT titel, text_oeffentlich, eingetragen_von FROM release WHERE projekt_id = ? AND art = 'version' AND version = '1.2.4'",
                             (self.pid,)).fetchone()
        self.assertIsNotNone(r)
        self.assertEqual((r["titel"], r["text_oeffentlich"], r["eingetragen_von"]), ("Von Hand geliefert", "- Brett", "AMW"))
        self.runde()
        self.assertEqual(self.con.execute("SELECT count(*) FROM release WHERE version = '1.2.4'").fetchone()[0], 1)   # einmal
