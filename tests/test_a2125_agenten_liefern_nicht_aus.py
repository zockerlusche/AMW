"""A2125 (F5402 A, TL #34834): Mit buendel_ausliefern = an stapeln, nummerieren und liefern Agenten nicht mehr aus – das macht
allein der feste Ablauf der AMW (Bündeln ohne Agent), und die AMW schickt Agenten dafür keine Aufträge mehr. Das Merge-OK gibt der
Lead nur noch bei „Lead liest“ (TH167 F4). Ein Stapel, auf dem schon Prüfbitten liegen, läuft zu Ende. Bei aus bleibt alles wie heute."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import json
import os
import subprocess
import tempfile
import unittest
from unittest import mock

from amw import betrieb, buendel_auslieferung as ba, cli, db, freigabereif, kern, rechte, releasetakt, riskant


class Grund(unittest.TestCase):
    def setUp(self):
        self.ordner = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.ordner.cleanup)
        umgebung = mock.patch.dict(os.environ, {"AMW_DB": os.path.join(self.ordner.name, "amw.db")})
        umgebung.start()
        self.addCleanup(umgebung.stop)
        for k in ("AMW_PROJEKT", "AMW_AGENT"):
            os.environ.pop(k, None)
        self.con = db.anlegen()
        self.addCleanup(self.con.close)
        with db.schreiben(self.con):
            self.pid = db.einfuegen(self.con, "projekt", name="AMW", angelegt_utc=db.jetzt())
        for k, r in (("TL", "lead"), ("CC1", None), ("CC2", None), ("CC3", None)):
            kern.agent_neu(self.con, self.pid, k, rolle=r)
        self.a = kern.aufgabe_neu(self.con, self.pid, "TL", "Feature bauen", agent="CC1", auftrag="bauen")

    def schalter(self, wert):
        kern.projekt_einstellen(self.con, self.pid, kern.ENTWICKLER, buendel_ausliefern=wert)
        self.assertEqual(ba.agenten_aus(self.con, self.pid), wert == "an")

    def post(self, an):
        return [dict(r) for r in self.con.execute("SELECT n.art, n.kurz, n.text FROM nachricht n JOIN empfang e ON e.nachricht_id = n.id"
                                                  " WHERE e.agent = ? ORDER BY n.id", (an,))]

    def lead_liest(self, aid):
        with db.schreiben(self.con):
            db.einfuegen(self.con, "plan_ereignis", projekt_id=self.pid, zeit_utc=db.jetzt(), von="AMW", art=riskant.LEAD_LIEST,
                         aufgabe_id=aid, text=json.dumps({"an": True}))

    def amw(self, *args):
        """Befehl aus einer Agenten-Sitzung; Rückgabe: Rückgabewert, die Ausgabe steht in self.ausgabe."""
        import contextlib
        import io
        puffer = io.StringIO()
        with mock.patch.object(rechte, "aus_agenten_sitzung", return_value=True), contextlib.redirect_stdout(puffer),                 contextlib.redirect_stderr(puffer):
            rc = cli.main([*args, "--projekt", "AMW"])
        self.ausgabe = puffer.getvalue()
        return rc


class NurDerAblauf(Grund):
    def test_pruefstelle(self):
        self.schalter("aus")
        ba.nur_ablauf(self.con, self.pid, "TL", "x")                                     # aus: wie heute
        self.schalter("an")
        with self.assertRaises(kern.AmwFehler) as f:
            ba.nur_ablauf(self.con, self.pid, "TL", "amw release ausliefern")
        self.assertIn("macht die AMW selbst", str(f.exception))
        ba.nur_ablauf(self.con, self.pid, "AMW", "x")                                    # der feste Ablauf
        ba.nur_ablauf(self.con, self.pid, kern.ENTWICKLER, "x", mensch_am_terminal=True)  # Marcel im eigenen Terminal
        with self.assertRaises(kern.AmwFehler):
            ba.nur_ablauf(self.con, self.pid, kern.ENTWICKLER, "x", mensch_am_terminal=False)

    def test_release_merge_version_und_buendeln_aus_einer_sitzung(self):
        self.schalter("an")
        n = self.con.execute("SELECT count(*) FROM release").fetchone()[0]
        self.assertNotIn(self.amw("release", "merge", "--titel", "Stapel", "--von", "TL"), (0, None))
        self.assertNotIn(self.amw("release", "version", "--version", "9.9.9", "--titel", "x", "--von", "TL"), (0, None))
        self.assertNotIn(self.amw("paket", "buendeln", "--alle", "--von", "TL"), (0, None))
        self.assertIn("macht die AMW selbst", self.ausgabe)                               # die Sperre, nicht „keine Pakete“
        self.assertEqual(self.con.execute("SELECT count(*) FROM release").fetchone()[0], n)
        self.schalter("aus")
        self.assertIn(self.amw("release", "merge", "--titel", "Stapel", "--von", "TL"), (0, None))   # aus: wie heute
        self.assertEqual(self.con.execute("SELECT count(*) FROM release").fetchone()[0], n + 1)

    def test_merge_ok_nur_lead_bei_lead_liest(self):
        self.schalter("an")
        with self.assertRaises(kern.AmwFehler):
            betrieb.freigabe_merge(self.con, self.pid, "TL", self.a)
        self.lead_liest(self.a)
        betrieb.freigabe_merge(self.con, self.pid, "TL", self.a)                          # Riskantes: der Lead liest und gibt frei
        b = kern.aufgabe_neu(self.con, self.pid, "TL", "anderes", agent="CC1", auftrag="bauen")
        prid = betrieb.pruefbitte(self.con, self.pid, "CC1", "CC2", "feat-b", "abc1234567", aufgabe_id=b)
        betrieb.pruefung_ergebnis(self.con, self.pid, "CC2", prid, "gruen", "gut")
        with self.assertRaises(kern.AmwFehler):
            betrieb.freigabe_merge(self.con, self.pid, "CC2", b)                         # der Prüfer nicht mehr
        betrieb.freigabe_merge(self.con, self.pid, "TL", self.a, zurueck=True)           # zurücknehmen geht immer
        betrieb.freigabe_merge(self.con, self.pid, kern.ENTWICKLER, b)                   # der Mensch
        betrieb.freigabe_merge(self.con, self.pid, "TL", b, zurueck=True)                # zurücknehmen geht auch ohne „Lead liest“
        self.schalter("aus")
        c = kern.aufgabe_neu(self.con, self.pid, "TL", "drittes", agent="CC1", auftrag="bauen")
        betrieb.freigabe_merge(self.con, self.pid, "TL", c)                              # aus: wie heute


class KeineAuftraege(Grund):
    def gruen(self, aid, zweig="feat"):
        prid = betrieb.pruefbitte(self.con, self.pid, "CC1", "CC2", zweig, "abc1234567", aufgabe_id=aid)
        betrieb.pruefung_ergebnis(self.con, self.pid, "CC2", prid, "gruen", "gut")
        return prid

    def test_gruen_ohne_merge_ok_frage_und_ohne_merge_bitte(self):
        kern.projekt_einstellen(self.con, self.pid, "TL", abnahme_kette="an", merge_dienst="CC3")
        self.schalter("an")
        self.gruen(self.a)
        self.assertFalse([p for p in self.post("TL") if "Merge-OK" in p["kurz"]])
        self.assertFalse([p for p in self.post("CC3") if "Merge-Bitte" in p["kurz"]])
        b = kern.aufgabe_neu(self.con, self.pid, "TL", "riskant", agent="CC1", auftrag="bauen")
        self.lead_liest(b)
        self.gruen(b, "feat-r")
        self.assertTrue([p for p in self.post("TL") if f"A{b}" in p["kurz"] and "Lead liest" in p["kurz"]])
        self.schalter("aus")
        c = kern.aufgabe_neu(self.con, self.pid, "TL", "wie heute", agent="CC1", auftrag="bauen")
        self.gruen(c, "feat-c")
        self.assertTrue([p for p in self.post("TL") if f"A{c}" in p["kurz"] and "Merge-OK" in p["kurz"]])

    def test_freigabereif_und_release_takt_schweigen(self):
        p = {"id": 1, "aufgabe_id": self.a, "zweig": "feat", "pruefer": "CC2", "bauer": "CC1"}
        self.schalter("an")
        self.assertIsNone(freigabereif._freigabereif(self.con, self.pid, p, 7, "abc1234567"))
        self.assertFalse(self.post("CC2"))
        kern.projekt_einstellen(self.con, self.pid, "TL", release_takt="sofort")
        kandidat = [{"aufgabe_id": self.a, "zweig": "feat", "sha": "abc1234567", "pruefung": 1, "lauf": 7, "bogen_id": None}]
        with mock.patch.object(releasetakt, "bereit", return_value=kandidat), mock.patch.object(betrieb, "merge_dienst", return_value="CC3"):
            self.assertEqual(releasetakt.anstossen(self.con, self.pid), [])
            self.assertFalse(self.post("CC3"))
            self.schalter("aus")
            self.assertEqual(len(releasetakt.anstossen(self.con, self.pid)), 1)            # aus: wie heute
        self.assertIsNotNone(freigabereif._freigabereif(self.con, self.pid, p, 7, "abc1234567"))

    def test_starttext(self):
        with db.schreiben(self.con):
            db.einfuegen(self.con, "release", projekt_id=self.pid, art="version", version="1.0.0", titel="x", zeit_utc=db.jetzt(),
                         eingetragen_von="TL")
        self.schalter("an")
        text = kern.kontext(self.con, self.pid, "CC1")                                   # ein Text (Startkontext)
        self.assertIn("macht die AMW", text)
        self.assertNotIn("amw release version", text)
        self.assertIn("Bündeln ohne Agent an", kern.kontext(self.con, self.pid, "TL"))      # Wege des Leads
        self.schalter("aus")
        self.assertIn("jede Auslieferung eintragen: `amw release version`", kern.kontext(self.con, self.pid, "CC1"))


class HandStapel(Grund):
    def git(self, *args):
        subprocess.run(["git", "-C", self.repo, *args], check=True, capture_output=True, stdin=subprocess.DEVNULL)
        return subprocess.run(["git", "-C", self.repo, "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()

    def setUp(self):
        super().setUp()
        self.repo = os.path.join(self.ordner.name, "repo")
        os.makedirs(self.repo)
        self.git("init", "-q", "-b", "main")
        self.git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", "Anfang")
        self.git("checkout", "-q", "-b", "arbeit")                                       # main bleibt beim Anfang
        kern.projekt_ordner_setzen(self.con, self.pid, self.repo)
        self.paket = self.git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", f"A{self.a}: Feature")
        self.git("branch", "-q", "paket", self.paket)
        self.stapel = self.git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", f"1.0.1: Bündel – A{self.a}")
        self.git("checkout", "-q", "main")

    def test_neuer_stapel_abgewiesen_paket_und_laufender_stapel_gehen(self):
        self.schalter("an")
        with self.assertRaises(kern.AmwFehler) as f:
            betrieb.pruefbitte(self.con, self.pid, "CC1", "TL", "st9", self.stapel, aufgabe_id=self.a)
        self.assertIn("neuen Stapel", str(f.exception))
        betrieb.pruefbitte(self.con, self.pid, "CC1", "TL", "paket", self.paket, aufgabe_id=self.a)   # der Paket-Zweig
        self.schalter("aus")
        betrieb.pruefbitte(self.con, self.pid, "CC1", "TL", "st9", self.stapel, aufgabe_id=self.a)     # aus: wie heute
        self.schalter("an")
        b = kern.aufgabe_neu(self.con, self.pid, "TL", "zweites", agent="CC2", auftrag="bauen")
        betrieb.pruefbitte(self.con, self.pid, "CC2", "TL", "st9", self.stapel, aufgabe_id=b)          # läuft zu Ende


if __name__ == "__main__":
    unittest.main()
