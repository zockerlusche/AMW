"""A2462 (B3010 Teil a, Marcel 08:02): Minuten von „fertig programmiert“ bis live.
Punkt 7: Von Hand gelieferte Pakete schließt die AMW selbst ab – A2455, A2459 (1.221.0), A2408 (1.222.0), A2431 (1.223.0) standen auf
„wartet auf Bündel“, weil ihr Inhalt als Kopie (andere SHAs) auf main kam; das Bündel nahm sie weiter als Kandidaten (Konflikt add/add,
#41089). Die AMW erkennt „Inhalt schon in main“ (Patch-Gleichheit je Commit, git cherry; zusammengefasst: jede Datei des Pakets steht
in main genau so) und schließt mit Beleg ab – Release-Commit und Version aus dem Tag. Der echte Weg: temporäres Repo, bz.kandidaten,
ba.runde.

A3019 (TL #50231): geteilt – Hand-Abschluss in test_b3010_von_hand; Takt, Teil-Prüfbitte, „wartet auf Bündel“, hängender Ablauf,
die Runde ohne Auslieferung (SofortLiveRunde) und Release-Nachtrag in test_b3010_ablauf; hier die gemeinsame Vorlage (Grund,
SofortLiveGrund) und das Ausliefern (SofortLive)."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import json
import os
import shutil
import subprocess
import tempfile
import time
import unittest

from amw import buendel_auslieferung as ba, buendel_zusammensetzen as bz, db, kern, testlauf
from tests.test_a2123_buendel_ohne_agent import Grund as A2123
from tests.test_a2438_teststufen_nacht import TAG
from tests.test_buendel_zusammensetzen import OHNE, T1, T2


class Grund(A2123):
    """A3019 (TL #50201: das Modul brauchte 180–212 s und blieb im Kurztest an der Zeitgrenze offen): dieselben Stände mit weniger
    git-Aufrufen – das Grund-Repo von ZGrund/A2123.setUp entsteht einmal je Testprozess per git und wird je Test kopiert; Paket-Zweige
    (commit) entstehen in einem git-Aufruf (fast-import). Der geprüfte Weg (Bündel, Kette, runde) bleibt echtes git."""
    _vorlage: "tuple[str, list[str]] | None" = None   # (Ordner, [main nach „basis“, main nach „version“]) – nach dem ersten setUp
    _vorlage_ordner = None                             # dieses Prozesses
    _aus_vorlage: "list[str] | None" = None
    _merken: "list[str] | None" = None

    def setUp(self):
        v = Grund._vorlage
        self._aus_vorlage, merken = (list(v[1]), None) if v else (None, [])
        self._merken = merken
        super().setUp()
        if v:
            self.assertEqual(self._aus_vorlage, [], "setUp der Vorlage fragte main seltener ab als beim Anlegen")
        elif merken is not None:
            Grund._vorlage_ordner = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)    # bis zum Ende des Testprozesses
            ziel = os.path.join(Grund._vorlage_ordner.name, "projekt")
            shutil.copytree(self.repo, ziel)
            Grund._vorlage = (ziel, list(merken))
        self._aus_vorlage = self._merken = None

    def git(self, *a, ordner=None):
        if self._aus_vorlage is not None and ordner is None and Grund._vorlage:   # nur während setUp: die Schritte von ZGrund/A2123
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


class SofortLiveGrund(Grund):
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


class SofortLive(SofortLiveGrund):
    """Ausliefern mit Kurztest-Beleg, mehrere gemeinsam, ohne Kurztest (A3019: die Runde ohne Auslieferung steht in
    test_b3010_ablauf.SofortLiveRunde, Paket-Tests beim Live-Gang in test_b3010_von_hand.PaketTestsBeimLive)."""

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


if __name__ == "__main__":
    unittest.main()
