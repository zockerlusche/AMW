"""A3011 (Marcel 15.12., TH188 Teststufen): Den Kurztest der Prüfbitte startet die AMW selbst, statt ihn vom Coder zu verlangen.

- Prüfbitte im Projekt AMW ohne grünen Kurztest auf genau dem SHA: angenommen, der Kurztest wird als losgelöster Lauf angestoßen
  (vorpruefung.kurztest_anstossen), der Prüfer bekommt noch nichts.
- Grün: die Prüfbitte geht an den Prüfer, „Läufe: …“ nennt „Kurztest L<nr>“; erst dann Stil und Sprachprüfung (betrieb.nach_annahme).
- Rot: die AMW setzt die Prüfbitte auf ROT, Meldung an den Bauer mit den roten Modulen, Fehlerblock und Ausgabe-Datei – nicht an den Prüfer.
- Technik (Zeitlimit, nicht ausführbar): Meldung an den Lead, die Prüfbitte bleibt zurückgehalten.
- A3054: fehlen NUR direkte Module an der Zeitgrenze (rc RC_OFFEN), geht die Bitte trotzdem an den Prüfer – mit „Kurztest unvollständig
  (L…): nicht gelaufen … – kein Sofort-Live“; der Kurztest bleibt nicht grün, das Paket geht mit dem Bündel und dessen Gesamtlauf.
- Liegt schon ein grüner Kurztest auf genau dem SHA vor, startet keiner; die Bitte geht gleich an den Prüfer.
- Der Lauf trägt „Stand <sha> sauber“ und den Kurztest-Befehl – betrieb.kurztest_gruen findet ihn als Beleg."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import io
import os
import subprocess
import tempfile
from contextlib import redirect_stdout
from unittest import mock

from amw import betrieb, cli, pruefung_c, testlauf, vorpruefung, waechter
from tests.test_pruefbitte_laeufe import Grund

ROT_AUSGABE = ("[1/2] test_x ROT 0.4s (p1)\n[2/2] test_y ok 0.1s (p1)\n" + "=" * 70 + "\nFAIL: test_wert (tests.test_x.Wert.test_wert)\n"
               + "-" * 70 + "\nTraceback (most recent call last):\n  File \"tests/test_x.py\", line 3, in test_wert\nAssertionError: 2 != 1\n\n"
               + "-" * 70 + "\nRan 4 tests in 0.5s\n\nFAILED (failures=1)\n")


class Kurztest(Grund):
    def setUp(self):
        super().setUp()
        self.gestartet = []
        for p in (mock.patch.dict(os.environ, {"AMW_KURZTEST_AUS": ""}),
                  mock.patch.object(vorpruefung, "KURZ_STARTER", lambda pid, prid: self.gestartet.append((pid, prid)) or 4242),
                  mock.patch.object(betrieb, "nach_annahme"),
                  mock.patch.object(waechter, "arbeitsordner_fehlt", return_value=None)):
            p.start()
            self.addCleanup(p.stop)
        self.nach_annahme = betrieb.nach_annahme

    def an(self, wer, art=None):
        """[(art, kurz, text)] der Nachrichten an `wer`."""
        return [(r[0], r[1], r[2] or "") for r in self.con.execute(
            "SELECT n.art, n.kurz, n.text FROM nachricht n JOIN empfang e ON e.nachricht_id = n.id WHERE e.agent = ? ORDER BY n.id", (wer,))
            if art is None or r[0] == art]

    def gestellt(self):
        test, fix = self.code_paket()
        rot, gruen = self.lauf(test, rc=1), self.lauf(fix)
        return fix, self.bitte(fix, rot=f"L{rot}", gruen=f"L{gruen}")

    def ausfuehren(self, prid, ergebnis):
        with mock.patch.object(vorpruefung, "kurztest_rechnen", return_value=ergebnis), mock.patch.object(vorpruefung.time, "sleep"):
            return vorpruefung.kurztest_ausfuehren(self.con, self.a, prid)

    def pruefung(self, prid):
        return self.con.execute("SELECT * FROM pruefung WHERE id = ?", (prid,)).fetchone()


class Annahme(Kurztest):
    def test_ohne_kurztest_angenommen_lauf_angestossen_pruefer_still(self):
        fix, prid = self.gestellt()
        self.assertEqual(self.gestartet, [(self.a, prid)])
        self.assertEqual(self.an("TL", "pruefbitte"), [])
        self.assertTrue(vorpruefung.kurztest_offen(self.con, self.a, prid))
        self.assertIn(vorpruefung.KURZ_FOLGT, self.pruefung(prid)["punkte"])
        self.assertEqual(self.pruefung(prid)["ergebnis"], "offen")
        self.nach_annahme.assert_not_called()                                  # Stil und Sprache erst bei Grün

    def test_vorhandener_gruener_kurztest_kein_zweiter_lauf(self):
        test, fix = self.code_paket()
        rot, gruen = self.lauf(test, rc=1), self.lauf(fix)
        kurz = self.lauf(fix, befehl=testlauf.KURZ_BEFEHL + " --basis main")
        prid = self.bitte(fix, rot=f"L{rot}", gruen=f"L{gruen}")
        self.assertEqual(self.gestartet, [])
        self.assertFalse(vorpruefung.kurztest_offen(self.con, self.a, prid))
        (_, kurzz, text), = self.an("TL", "pruefbitte")
        self.assertIn(f"P{prid}", kurzz)
        self.assertIn(f"Kurztest L{kurz}", text)
        self.nach_annahme.assert_called_once()

    def test_cli_sagt_angenommen_statt_an_den_pruefer(self):
        _, prid = self.gestellt()
        self.assertIn("angenommen", cli._pruefbitte_zeile(self.con, self.a, prid, "TL"))
        self.assertNotIn(f"P{prid} an TL", cli._pruefbitte_zeile(self.con, self.a, prid, "TL"))

    def test_beleg_kurztest_wird_nicht_mehr_verlangt(self):
        test, fix = self.code_paket()
        rot, gruen = self.lauf(test, rc=1), self.lauf(fix)
        self.assertEqual(betrieb.laeufe_fehlen(self.con, self.a, fix, self.aid, f"L{rot}", f"L{gruen}"), [])


class Befund(Kurztest):
    def test_gruen_pruefer_bekommt_die_bitte_mit_dem_lauf(self):
        fix, prid = self.gestellt()
        self.assertEqual(self.ausfuehren(prid, {"rc": 0, "ausgabe": "Ran 4 tests in 0.5s\n\nOK\n", "befund": None}), "gruen")
        lid = betrieb.kurztest_gruen(self.con, self.a, fix)
        self.assertTrue(lid)
        l = betrieb.lauf_zeile(self.con, self.a, lid)
        self.assertEqual((l["status"], l["rc"]), ("fertig", 0))
        self.assertIn(f"Kurztest P{prid} (automatisch)", l["beschreibung"])
        (_, kurz, text), = self.an("TL", "pruefbitte")
        self.assertIn(f"P{prid}", kurz)
        self.assertIn(f"Kurztest L{lid}", text)
        self.assertNotIn(vorpruefung.KURZ_FOLGT, text)
        self.assertIn(f"Kurztest L{lid}", self.pruefung(prid)["punkte"])
        self.assertFalse(vorpruefung.kurztest_offen(self.con, self.a, prid))
        self.nach_annahme.assert_called_once_with(self.con, self.a, prid, False)

    def test_rot_geht_als_rot_an_den_bauer_mit_modulen(self):
        fix, prid = self.gestellt()
        self.assertEqual(self.ausfuehren(prid, {"rc": 1, "ausgabe": ROT_AUSGABE, "befund": "C/rot"}), "rot")
        self.assertIsNone(betrieb.kurztest_gruen(self.con, self.a, fix))
        p = self.pruefung(prid)
        self.assertEqual(p["ergebnis"], "rot")
        self.assertIn("test_x", p["bemerkung"])
        (_, kurz, text), = [m for m in self.an("Shop1", "meldung") if f"P{prid} ROT" in m[1]]
        self.assertIn("test_x", kurz)
        self.assertIn("Rote Module: test_x", text)
        self.assertIn("AssertionError: 2 != 1", text)
        self.assertIn("Ganze Ausgabe:", text)
        self.assertEqual(self.an("TL", "pruefbitte"), [])                      # nicht an den Prüfer
        self.nach_annahme.assert_not_called()

    def test_technik_an_den_lead_bitte_bleibt_zurueck(self):
        _, prid = self.gestellt()
        self.assertEqual(self.ausfuehren(prid, {"rc": None, "ausgabe": "", "befund": "C/technik", "grund": "Zeitlimit 600 s"}), "technik")
        meldung = [m for m in self.an("TL", "meldung") if "Kurztest nicht gelaufen" in m[1]]
        self.assertEqual(len(meldung), 1)
        self.assertIn("Zeitlimit 600 s", meldung[0][2])
        self.assertEqual(self.an("TL", "pruefbitte"), [])
        self.assertEqual(self.pruefung(prid)["ergebnis"], "offen")

    def test_nur_zeitgrenze_geht_an_den_pruefer_ohne_sofort_live(self):
        """A3054 (TH188): fehlen nur direkte Module an der Zeitgrenze (sonst nichts rot), geht die Bitte an den Prüfer – mit der Zeile
        „Kurztest unvollständig“; der Kurztest bleibt nicht grün (kein Sofort-Live, B3010), keine Meldung „zurückgehalten“ an den Lead."""
        fix, prid = self.gestellt()
        grenze = f"!! {testlauf.ZEITGRENZE_DIREKT}: 2 – test_b3010_sofort_live, test_platz"
        ausgabe = f"[1/3] test_x ok 2.0s (p1)\n!! Zeitgrenze 5 min erreicht – 2 Module nicht gelaufen\n{grenze}\nRan 40 tests in 300s\n\nFAILED (nicht gelaufen=2)\n"
        r = {"rc": testlauf.RC_OFFEN, "ausgabe": ausgabe, "befund": "C/technik", "grund": grenze}
        self.assertEqual(self.ausfuehren(prid, r), "unvollstaendig")
        self.assertIsNone(betrieb.kurztest_gruen(self.con, self.a, fix))                      # kein Sofort-Live
        lid = self.con.execute("SELECT id FROM lauf WHERE beschreibung LIKE ? ORDER BY id DESC", (f"Kurztest P{prid}%",)).fetchone()[0]
        l = betrieb.lauf_zeile(self.con, self.a, lid)
        self.assertEqual((l["status"], l["rc"]), ("fertig", testlauf.RC_OFFEN))
        zeile = (f"Kurztest unvollständig (L{lid}): nicht gelaufen test_b3010_sofort_live, test_platz – kein Sofort-Live;"
                 " die rechnet der Gesamtlauf des Bündels")
        (_, kurz, text), = self.an("TL", "pruefbitte")
        self.assertIn(f"P{prid}", kurz)
        self.assertIn(zeile, text)
        self.assertNotIn(vorpruefung.KURZ_FOLGT, text)
        p = self.pruefung(prid)
        self.assertIn(zeile, p["punkte"])
        self.assertEqual(p["ergebnis"], "offen")
        self.assertEqual([m for m in self.an("TL", "meldung") if "Kurztest nicht gelaufen" in m[1]], [])
        self.assertFalse(vorpruefung.kurztest_offen(self.con, self.a, prid))
        self.nach_annahme.assert_called_once_with(self.con, self.a, prid, False)

    def test_haenger_an_der_zeitgrenze_bleibt_zurueck(self):
        """A3054: ein Hänger (Frist, rc 124) bleibt Technik – auch wenn die Ausgabe zusätzlich die Zeitgrenze nennt."""
        _, prid = self.gestellt()
        ausgabe = f"Läuft gerade: test_platz\n!! {testlauf.ZEITGRENZE_DIREKT}: 1 – test_platz\n"
        self.assertEqual(self.ausfuehren(prid, {"rc": 124, "ausgabe": ausgabe, "befund": "C/technik"}), "technik")
        self.assertEqual(len([m for m in self.an("TL", "meldung") if "Kurztest nicht gelaufen" in m[1]]), 1)
        self.assertEqual(self.an("TL", "pruefbitte"), [])
        self.assertEqual(self.pruefung(prid)["ergebnis"], "offen")
        self.nach_annahme.assert_not_called()

    def test_ersetzte_pruefbitte_bekommt_nur_den_befund(self):
        _, prid = self.gestellt()
        betrieb.pruefung_ersetzt(self.con, self.a, "Shop1", prid, "a1@abcdef12")
        self.ausfuehren(prid, {"rc": 0, "ausgabe": "OK\n", "befund": None})
        self.assertEqual(self.an("TL", "pruefbitte"), [])
        self.assertFalse(vorpruefung.kurztest_offen(self.con, self.a, prid))

    def test_startet_nicht_an_den_lead(self):
        def kaputt(pid, prid):
            raise OSError("kein Python")
        with mock.patch.object(vorpruefung, "KURZ_STARTER", kaputt):
            _, prid = self.gestellt()
        self.assertTrue([m for m in self.an("TL", "meldung") if f"P{prid}: Kurztest nicht gelaufen" in m[1] and "kein Python" in m[2]])


class Rechnen(Kurztest):
    def test_im_frischen_checkout_genau_des_stands_gegen_den_start_commit(self):
        fix, prid = self.gestellt()
        basis = vorpruefung._kurz_angestossen(self.con, self.a, prid)[1]["basis"]
        self.assertEqual(basis, self.basis)                                    # merge-base mit main zur Zeit der Prüfbitte
        gesehen = {}

        def laufen(q, befehl, frist, werkzeuge=None, extra=None):
            gesehen.update(befehl=befehl, frist=frist, extra=extra, kopf=subprocess.run(
                ["git", "-C", q["klon"], "rev-parse", "HEAD"], capture_output=True, text=True,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout.strip())
            return {"rc": 0, "ausgabe": "OK", "befund": None}
        with tempfile.TemporaryDirectory() as arbeit, mock.patch.object(pruefung_c, "_laufen", laufen):
            r = vorpruefung.kurztest_rechnen(self.con, self.a, fix, basis, arbeit, 5)
        self.assertIsNone(r["befund"])
        self.assertEqual(gesehen["kopf"], fix)
        self.assertEqual(gesehen["befehl"], f"{testlauf.KURZ_BEFEHL} --basis {basis} --ausgabe {os.path.join(arbeit, 'ausgabe.txt')}")   # A3017
        self.assertEqual(gesehen["extra"], {"AMW_KURZTEST_MIN": "5"})
        self.assertGreater(gesehen["frist"], 5 * 60)

    def test_unbekannter_stand_ist_technik(self):
        with tempfile.TemporaryDirectory() as arbeit:
            r = vorpruefung.kurztest_rechnen(self.con, self.a, "f" * 40, self.basis, arbeit, 5)
        self.assertEqual(r["befund"], "C/technik")

    def test_rote_module_aus_der_ausgabe(self):
        self.assertEqual(vorpruefung.rote_module(ROT_AUSGABE), ["test_x"])
        self.assertEqual(vorpruefung.rote_module("ERROR: test_a (tests.test_kern.K.test_a)\n"), ["test_kern"])
        self.assertEqual(vorpruefung.rote_module("OK"), [])


class Hilfe(Kurztest):
    def test_pflicht_hinweis_ist_weg(self):
        for pfad in ("doc/hilfe/schwere-laeufe.md", "doc/hilfe/release-takt.md"):
            with open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), pfad), encoding="utf-8") as f:
                text = f.read()
            self.assertNotIn("braucht jede Prüfbitte einen grünen Kurztest", text)
            self.assertNotIn("(`amw test kurz`, den findet sie selbst)", text)
        out = io.StringIO()
        with redirect_stdout(out):
            try:
                cli.main(["test", "--help"])
            except SystemExit:
                pass
        self.assertNotIn("Pflicht-Lauf jeder Prüfbitte", out.getvalue())


if __name__ == "__main__":
    import unittest
    unittest.main()
