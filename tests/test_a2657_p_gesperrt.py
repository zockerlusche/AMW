"""A2657 (Befund Lead 07.12., A2656, und am 06.12. A2534/A2380/A2562): Ein von Hand angelegtes p-Paket (aufgabe neu --paket p,
aufgabe aendern --paket p oder --dateien) mit gesperrten Bereichen wurde startklar – erst der Wächter meldete „nicht gestartet,
Regel 5“, das Paket lag still. Jetzt prüft die AMW beim Anlegen und Ändern dieselbe Sperrliste wie Regel 5 (wie A2591 beim
Planer): gesperrt → agent, „Interaktiv, Grund: …“ im Auftrag, ein Satz in der Ausgabe. Nur Testdateien bleiben p (test-schreiben)."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import contextlib
import io
import unittest

from amw import abnahme, arbeitspaket, cli, kern, waechter
from tests.test_planer import Grund

ABNAHME = "python -m unittest tests.test_x"


class Gesperrt(Grund):
    def befehl(self, *args):
        aus = io.StringIO()
        with contextlib.redirect_stdout(aus), contextlib.redirect_stderr(aus):
            rc = cli.main(["--projekt", "Produkt", *args])
        return rc, aus.getvalue()

    def neu(self, dateien):
        rc, aus = self.befehl("aufgabe", "neu", "--titel", "Kleinigkeit", "--auftrag", "Text ändern.", "--groesse", "S", "--art",
                              "mechanisch", "--paket", "p", "--pruefbefehl", ABNAHME, "--dateien", dateien, "--von", "TL")
        self.assertEqual(rc, 0, aus)
        aid = self.con.execute("SELECT max(id) FROM aufgabe").fetchone()[0]
        return aid, aus

    def auftrag(self, aid):
        return self.con.execute("SELECT auftrag FROM aufgabe WHERE id = ?", (aid,)).fetchone()[0]

    def test_neu_mit_gesperrtem_bereich_wird_agent(self):
        aid, aus = self.neu("amw/wissen.py")
        self.assertEqual(arbeitspaket.lesen(self.con, aid)["art"], "agent")
        self.assertIsNone(arbeitspaket.lesen(self.con, aid)["zustand"])
        self.assertIn("Interaktiv, Grund: gesperrter Bereich: amw/wissen.py", self.auftrag(aid))
        self.assertTrue(self.auftrag(aid).startswith("Text ändern."))
        satz = [z for z in aus.splitlines() if "auf agent" in z]
        self.assertEqual(len(satz), 1, aus)
        self.assertIn("amw/wissen.py", satz[0])
        self.assertIn("Regel 5", satz[0])

    def test_nur_testdatei_bleibt_p(self):
        aid, aus = self.neu("tests/test_x.py")
        f = arbeitspaket.lesen(self.con, aid)
        self.assertEqual((f["art"], f["pakettyp"]), ("p", abnahme.TEST_SCHREIBEN), aus)
        self.assertNotIn("Interaktiv, Grund", self.auftrag(aid))
        self.assertNotIn("auf agent", aus)
        # der Wächter sieht dasselbe: Regel 5 hält es nicht an
        self.assertEqual(abnahme.startregel(waechter.bereiche("tests/test_x.py"), f["pakettyp"], abnahme.projekt_muster(self.con, self.pid)), [])

    def test_aendern_bereiche_auf_gesperrt_wird_agent(self):
        aid, _ = self.neu("tests/test_x.py")
        rc, aus = self.befehl("aufgabe", "aendern", str(aid), "--dateien", "tests/test_x.py, amw/wissen.py", "--von", "TL")
        self.assertEqual(rc, 0, aus)
        self.assertEqual(arbeitspaket.lesen(self.con, aid)["art"], "agent")
        self.assertIn("Interaktiv, Grund: gesperrter Bereich: amw/wissen.py", self.auftrag(aid))
        self.assertEqual(len([z for z in aus.splitlines() if "auf agent" in z]), 1, aus)

    def test_aendern_paket_p_mit_gesperrtem_bereich(self):
        aid = kern.aufgabe_neu(self.con, self.pid, "TL", "Schon da", "CC1", "Bauen.")
        with self.con:
            self.con.execute("UPDATE aufgabe SET dateibereich = 'amw/wissen.py', pruefbefehl = ? WHERE id = ?", (ABNAHME, aid))
        rc, aus = self.befehl("aufgabe", "aendern", str(aid), "--paket", "p", "--von", "TL")
        self.assertEqual(rc, 0, aus)
        self.assertEqual(arbeitspaket.lesen(self.con, aid)["art"], "agent")
        self.assertIn("Interaktiv, Grund: gesperrter Bereich", self.auftrag(aid))

    def test_einmal_im_auftrag(self):
        aid, _ = self.neu("amw/wissen.py")
        arbeitspaket.setzen(self.con, self.pid, "TL", aid, art="p")
        self.assertEqual(arbeitspaket.lesen(self.con, aid)["art"], "agent")
        self.assertEqual(self.auftrag(aid).count("Interaktiv, Grund:"), 1)


if __name__ == "__main__":
    unittest.main()
