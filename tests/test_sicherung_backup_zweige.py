"""A2464 (Paketstopp-Umbau, Marcel 08:30; Befund Lead #41128): die nächtliche Sicherung endete seit 27.11. mit rc 1, weil ~20
Paket-Zweige nach einem Rebase am Ziel nicht mehr vorspulbar waren. Jetzt: Paket-Zweige (alle refs/heads außer main und web) gehen
an das Sicherungsziel mit Gewalt (+refspec) – nur dort, nie an origin. main, web und Tags werden nie erzwungen: weichen sie ab, bleiben
sie am Ziel unverändert und stehen in „abgewiesen“. Gelöscht wird am Ziel weiterhin nichts."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import unittest
from typing import Any

from amw import kern, sicherung
from tests import test_sicherung as ts

g = ts.g


class BackupZweige(unittest.TestCase):
    con: Any
    pid: int
    repo: str
    ziel: str
    setUp = ts.Sicherung.setUp                                    # Wegwerf-Repo, Bare-Repo als Ziel (Remote „sicherung“) – ohne die Tests
    commit = ts.Sicherung.commit                                  # von test_sicherung noch einmal auszuführen

    def refs_am_ziel(self) -> dict[str, str]:
        return {ref: sha for sha, ref in (z.split(" ", 1) for z in g(self.ziel, "for-each-ref", "--format=%(objectname) %(refname)").splitlines())}

    def neu_aufsetzen(self, zweig, text):
        """zweig lokal neu aufsetzen (wie ein Rebase): ein Stand, der am Ziel nicht vorspulbar ist."""
        g(self.repo, "checkout", "-q", "--orphan", "x-neu")
        neu = self.commit(text, f"{zweig}.txt")
        g(self.repo, "branch", "-f", zweig, "x-neu")
        g(self.repo, "checkout", "-q", "main")
        g(self.repo, "branch", "-D", "x-neu")
        return neu

    def test_paket_zweig_nach_rebase_wird_gesichert(self):
        sicherung.pushen(self.con, self.pid)
        neu = self.neu_aufsetzen("a1", "rebase")
        e = sicherung.pushen(self.con, self.pid)
        self.assertEqual((e["rc"], e["fehler"], e["abgewiesen"]), (0, None, []))
        self.assertEqual(self.refs_am_ziel()["refs/heads/a1"], neu)                                  # der neue Stand ist gesichert
        self.assertFalse(self.con.execute("SELECT 1 FROM nachricht WHERE kurz LIKE 'Sicherung nach%'").fetchone())   # keine Meldung

    def test_main_web_und_tags_nie_erzwungen(self):
        g(self.repo, "branch", "web")
        sicherung.pushen(self.con, self.pid)
        alt = self.refs_am_ziel()
        self.neu_aufsetzen("main", "main anders")
        self.neu_aufsetzen("web", "web anders")
        g(self.repo, "tag", "-f", "v1.0.0", "web")                                                    # Tag lokal verschoben
        neu_a1 = self.neu_aufsetzen("a1", "rebase")
        e = sicherung.pushen(self.con, self.pid)
        self.assertNotEqual(e["rc"], 0)
        self.assertEqual(e["abgewiesen"], ["refs/heads/main", "refs/heads/web", "refs/tags/v1.0.0"])
        r = self.refs_am_ziel()
        for k in ("refs/heads/main", "refs/heads/web", "refs/tags/v1.0.0"):
            self.assertEqual(r[k], alt[k], k)                                                         # am Ziel unverändert
        self.assertEqual(r["refs/heads/a1"], neu_a1)                                                  # der Paket-Zweig trotzdem gesichert
        m = self.con.execute("SELECT n.text FROM nachricht n WHERE n.kurz LIKE 'Sicherung nach%'").fetchone()
        self.assertIn("refs/heads/main", m["text"])

    def test_nie_an_origin_erzwingen(self):
        g(self.repo, "remote", "add", "origin", self.ziel)                                            # das Ziel ist zugleich origin
        kern.projekt_einstellen(self.con, self.pid, kern.ENTWICKLER, sicherung_ziel="origin")
        sicherung.pushen(self.con, self.pid)
        alt = self.refs_am_ziel()["refs/heads/a1"]
        self.neu_aufsetzen("a1", "rebase")
        e = sicherung.pushen(self.con, self.pid)
        self.assertEqual(e["abgewiesen"], ["refs/heads/a1"])
        self.assertEqual(self.refs_am_ziel()["refs/heads/a1"], alt)
        kern.projekt_einstellen(self.con, self.pid, kern.ENTWICKLER, sicherung_ziel="sicherung")       # gleiche URL unter anderem Namen
        e = sicherung.pushen(self.con, self.pid)
        self.assertEqual(e["abgewiesen"], ["refs/heads/a1"])
        self.assertEqual(self.refs_am_ziel()["refs/heads/a1"], alt)

    def test_geloeschter_zweig_bleibt_am_ziel(self):
        sicherung.pushen(self.con, self.pid)
        g(self.repo, "branch", "-D", "a1")
        e = sicherung.pushen(self.con, self.pid)
        self.assertEqual(e["rc"], 0)
        self.assertIn("refs/heads/a1", self.refs_am_ziel())                                          # kein --prune, kein Löschen


if __name__ == "__main__":
    unittest.main()
