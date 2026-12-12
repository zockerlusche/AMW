"""A2829 (TH169 M29, F5597 = A, F5607 = A): die vorhandene Aufräumfunktion (work_aufraeumen A2376, platte A2459/A2460) gegen die
geltenden Beschlüsse festgeschrieben – kein zweiter Lösch- oder Archiv-Weg (B3035), der gesperrte Code bleibt unverändert. Alles mit
Wegwerf-Repos im Temp-Pfad.
- Ein Worktree geht nur, wenn sein Arbeitsbaum sauber ist – auch keine unversionierten Dateien.
- Entfernt wird mit git worktree remove (B3023), nie roh. Der Zweig bleibt – auch mit eigenen, nicht gemergten Commits eines fertigen
  oder verworfenen Pakets: „Was in Git steht, bleibt in Git (Zweige, Tags)“ (KR14, B3001 – neuer als B2912); der Zweig ist die Sicherung.
- Jeder Durchgang steht im Protokoll (was, wie groß).
- Weg geht nur, was einem Paket der AMW zugeordnet ist (B3001): fremde Ordner und der Live-Ordner des Projekts bleiben.
- Sicherungen (B3002, B3005): zuerst ins Archiv, Löschen nach Frist – je Kalenderwoche die neueste ins Archiv, die übrigen dieser Woche
  weg, im Archiv nach 2 Monaten weg (A2581 ergänzt die tägliche Regel innerhalb der Tage)."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import datetime
import os
import unittest
from unittest import mock

from amw import einstellungen, platte, work_aufraeumen
from tests.test_work_aufraeumen import Grund, git, schreiben


class Worktrees(Grund):
    def test_unversionierte_datei_haelt_den_worktree(self):
        pfad = self.baum(f"a{self.fertig}")
        schreiben(os.path.join(pfad, "neu-nicht-versioniert.txt"))
        erg = self.runde()
        self.assertTrue(os.path.isdir(pfad))
        self.assertIn("ungesicherte Änderungen", self.gruende(erg)[f"a{self.fertig}"])

    def test_entfernt_mit_git_worktree_remove_zweig_bleibt(self):
        pfad = self.baum(f"a{self.fertig}")
        aufrufe = []
        echt = work_aufraeumen._git
        with mock.patch.object(work_aufraeumen, "_git", side_effect=lambda *a, **k: aufrufe.append(a[1:]) or echt(*a, **k)), \
                mock.patch.object(work_aufraeumen.shutil, "rmtree", side_effect=AssertionError("roh gelöscht")):
            erg = self.runde()
        self.assertIn(f"a{self.fertig}", self.entfernt(erg))
        self.assertIn(("worktree", "remove"), [x[:2] for x in aufrufe])                   # B3023: über git
        self.assertFalse(any("--force" in x for x in aufrufe))                             # nie --force
        self.assertFalse(os.path.exists(pfad))
        self.assertIn(f"zweig-a{self.fertig}", git(self.repo, "branch", "--list"))       # Zweige bleiben

    def test_eigener_commit_eines_verworfenen_pakets_bleibt_im_zweig(self):
        """KR14/B3001: der Worktree geht, der Zweig mit dem nicht gemergten Commit bleibt – er ist die Sicherung."""
        pfad = self.baum(f"a{self.verworfen}")
        schreiben(os.path.join(pfad, "nur-hier.txt"), "eigener Inhalt")
        git(pfad, "add", "nur-hier.txt")
        git(pfad, "commit", "-q", "-m", "nicht in main")
        sha = git(pfad, "rev-parse", "HEAD").strip()
        erg = self.runde()
        self.assertIn(f"a{self.verworfen}", self.entfernt(erg))
        self.assertFalse(os.path.exists(pfad))
        self.assertEqual(git(self.repo, "rev-parse", f"zweig-a{self.verworfen}").strip(), sha)   # Commit im Zweig erhalten

    def test_offenes_paket_und_fremder_ordner_bleiben(self):
        offen = self.baum(f"a{self.offen}")
        fremd = os.path.join(self.work, "urlaubsfotos")
        schreiben(os.path.join(fremd, "bild.png"), "0", 1024)
        erg = self.runde()
        self.assertTrue(os.path.isdir(offen) and os.path.isdir(fremd))
        g = self.gruende(erg)
        self.assertIn("offen", g[f"a{self.offen}"])                                      # Zweig gehört zu einem offenen Paket
        self.assertEqual(g["urlaubsfotos"], "kein Paket zugeordnet")                       # B3001: nur Eigenes
        self.assertTrue(os.path.isdir(self.repo))                                          # Live-Ordner nie

    def test_protokoll_was_und_wie_gross(self):
        self.ordner_ohne_git(f"bilder-a{self.fertig}-1", kb=8)
        self.runde()
        z = [x for x in work_aufraeumen.protokoll() if x["was"].endswith(f"bilder-a{self.fertig}-1")]
        self.assertEqual(len(z), 1)
        self.assertGreaterEqual(z[0]["bytes"], 8 * 1024)


class Sicherungen(Grund):
    """B3002/B3005: zuerst ins Archiv, Löschen nach Frist – so, wie platte.sicherungen_rotieren es tut."""

    def setUp(self):
        super().setUp()
        self.daten = os.path.dirname(os.environ["AMW_DB"])
        self.archiv = os.path.join(self.ordner.name, "archiv")
        os.makedirs(self.archiv)
        werte = lambda k: self.archiv if k == "archiv_ordner" else einstellungen.FELDER[k][0]
        e = mock.patch.object(einstellungen, "wert", side_effect=werte)
        e.start()
        self.addCleanup(e.stop)
        work_aufraeumen.freigeben("Entwickler")
        self.jetzt = datetime.datetime(2026, 12, 12, 12, 0)                                # Samstag, KW 50

    def sicherung(self, ordner, zeit):
        n = f"sicherung-{zeit:%Y-%m-%d-%H%M}.db"
        schreiben(os.path.join(ordner, n), "s", 100)
        return n

    def da(self, ordner, n):
        return os.path.exists(os.path.join(ordner, n))

    def test_zuerst_ins_archiv_dann_loeschen_nach_frist(self):
        t = lambda *a: datetime.datetime(2026, *a)
        jung = self.sicherung(self.daten, t(12, 10, 3, 0))                                 # in den letzten 7 Tagen: bleibt
        woche = [self.sicherung(self.daten, t(11, 24, 3, 0)), self.sicherung(self.daten, t(11, 26, 3, 0))]   # KW 48
        alt_im_archiv = self.sicherung(self.archiv, t(10, 1, 3, 0))                        # über 2 Monate im Archiv
        jung_im_archiv = self.sicherung(self.archiv, t(11, 1, 3, 0))
        erg = platte.sicherungen_rotieren(None, self.daten, jetzt=self.jetzt, warnen=lambda c, t: None)
        self.assertTrue(self.da(self.daten, jung))
        self.assertTrue(self.da(self.archiv, woche[1]) and not self.da(self.daten, woche[1]))   # die neueste der Woche: ins Archiv
        self.assertFalse(self.da(self.daten, woche[0]) or self.da(self.archiv, woche[0]))      # die übrige der Woche: weg
        self.assertFalse(self.da(self.archiv, alt_im_archiv))                                   # nach 2 Monaten im Archiv weg
        self.assertTrue(self.da(self.archiv, jung_im_archiv))
        self.assertIsNone(erg["warnung"])

    def test_ohne_archiv_wird_nichts_geloescht(self):
        n = self.sicherung(self.daten, datetime.datetime(2026, 11, 1, 3, 0))
        os.rmdir(self.archiv)
        erg = platte.sicherungen_rotieren(None, self.daten, jetzt=self.jetzt, warnen=lambda c, t: None)
        self.assertTrue(self.da(self.daten, n))
        self.assertIn("Gelöscht wird nichts", erg["warnung"])


if __name__ == "__main__":
    unittest.main()
