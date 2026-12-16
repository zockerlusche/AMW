"""A2440 (B2993 Punkt 1, Fix-Fenster B2994; TL #40362 Variante A): Kurztest je Änderung – die AMW wählt die Tests aus den geänderten
Dateien, nicht der Agent.
- amw.testlauf --kurz: geänderte Dateien gegen main → testkarte.tests_fuer() (A2439; bis dahin testlauf.betroffene) + Immer-Tests; nur
  diese Module. Über 5 min (bekannte Dauern): die langsamsten Browser-Module laufen zuletzt, Meldung mit Zahl – nichts weggelassen.
  Ein Kurztest ist kein Gesamtlauf.
- amw test kurz [--zweig X | --dateien …]: reiht genau diesen Lauf über die Schlange ein.
- Prüfbitte im Projekt AMW: der grüne Kurztest auf genau dem SHA ist ihr Beleg (A3011: fehlt er, startet die AMW ihn selbst –
  tests/test_pruefbitte_kurztest.py).
- Der Prüfbefehl bleibt die Abnahme (rot vor dem Bau, Regel 6); ein Interaktiv-Paket ohne eigenen Prüfbefehl bekommt den Kurztest."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import io
import json
import os
import sys
import types
import unittest
from unittest import mock

from amw import betrieb, buendel, cli, db, einrichtung, freigabereif, kern, testlauf
from tests import amw_werte
from tests.test_projekte import ZweiProjekte

WURZEL = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ALLE = {n for n, _ in testlauf.module(WURZEL)}


class Auswahl(unittest.TestCase):
    def test_grobplan_geaendert_test_grobplan_und_immer_tests_nicht_alles(self):
        namen = testlauf.kurz_auswahl(["amw/grobplan.py"], WURZEL)
        self.assertIn("test_grobplan", namen)
        self.assertTrue(set(testlauf.IMMER) <= set(namen), set(testlauf.IMMER) - set(namen))
        self.assertLess(len(namen), len(ALLE) / 2)                             # nicht die ganze Suite
        self.assertTrue(set(namen) <= ALLE)

    def test_die_karte_aus_a2439_geht_vor(self):
        karte = types.ModuleType("amw.testkarte")
        karte.tests_fuer = lambda dateien, **k: {"test_platz", "test_gibt_es_nicht"}  # type: ignore[attr-defined]
        import amw                                                             # L5707: ist das echte amw.testkarte (A2439) schon geladen,
        with mock.patch.dict(sys.modules, {"amw.testkarte": karte}), \
                mock.patch.object(amw, "testkarte", karte, create=True):     # nimmt „from . import testkarte“ das Paket-Attribut
            namen = testlauf.kurz_auswahl(["amw/grobplan.py"], WURZEL)
        self.assertIn("test_platz", namen)                                     # die Karte entscheidet über die Treffer …
        self.assertIn("test_grobplan", namen)                                  # … A2443: der direkte Test (Name) kommt immer dazu
        self.assertNotIn("test_gibt_es_nicht", namen)                          # nur Module, die es gibt

    def test_neues_testmodul_laeuft_mit(self):
        self.assertIn("test_a2440_kurztest", testlauf.kurz_auswahl(["tests/test_a2440_kurztest.py"], WURZEL))

    def test_ueber_fuenf_minuten_langsame_browser_zuletzt_mit_zahl(self):
        mods = [("test_a", "a.py"), ("test_b", "b.py"), ("test_c", "c.py"), ("test_d", "d.py")]
        dauern = {"test_a": 200.0, "test_b": 30.0, "test_c": 150.0, "test_d": 5.0}
        reihe, zeile = testlauf.kurz_reihenfolge(mods, dauern, browser={"test_a", "test_c"})
        self.assertEqual([n for n, _ in reihe][-2:], ["test_c", "test_a"])     # die langsamsten Browser-Module zuletzt
        self.assertEqual(sorted(n for n, _ in reihe), ["test_a", "test_b", "test_c", "test_d"])   # nichts weggelassen
        self.assertIn("6 min", zeile)                                          # 385 s geschätzt
        self.assertIn("2 Browser-Module", zeile)
        reihe, zeile = testlauf.kurz_reihenfolge(mods[1:2], dauern, browser=set())
        self.assertNotIn("zuletzt", zeile)

    def test_kurztest_ist_kein_gesamtlauf(self):
        self.assertEqual(testlauf.KURZ_BEFEHL, "python -X utf8 -m amw.testlauf --kurz")
        muster = freigabereif.re.escape(buendel.GESAMTLAUF_PARALLEL) + freigabereif.TRENNER
        self.assertFalse(freigabereif.re.fullmatch(muster, testlauf.KURZ_BEFEHL))   # nach dem Gesamtlauf-Befehl folgt ein Argument

    def test_lauf_nur_mit_den_gewaehlten_modulen(self):
        aus = io.StringIO()
        with mock.patch.object(testlauf, "geaendert_seit", return_value=["amw/grobplan.py"]), \
                mock.patch.object(testlauf, "funktion_diff", return_value=""), \
                mock.patch.object(testlauf, "_Steuerung") as st, mock.patch.object(testlauf, "verteilen", return_value=[]) as v:
            st.return_value.laufend = False   # funktion_diff: nicht der echte Diff des Zweigs, in dem der Test läuft (A2976)
            st.return_value.summe = {"failures": 0, "errors": 0, "unexpected_successes": 0, "ran": 0}
            st.return_value.rote = []
            try:
                testlauf.steuern(n=2, wurzel=WURZEL, aus=aus, kurz="main")
            except Exception:                                                  # noqa: BLE001 – nur Auswahl und Kopfzeile zählen
                pass
        kopf = aus.getvalue()
        self.assertIn("Kurztest", kopf)
        self.assertNotIn("Gesamtlauf", kopf)
        gewaehlt = {n for n, _ in v.call_args[0][0]}
        self.assertIn("test_grobplan", gewaehlt)
        self.assertLess(len(gewaehlt), len(ALLE) / 2)


class Befehl(ZweiProjekte):
    def setUp(self):
        super().setUp()
        repo = os.path.join(self.ordner.name, "repo")
        os.makedirs(repo)
        kern.projekt_ordner_setzen(self.con, self.a, repo)
        amw_werte.setzen(self.con, self.a)                                      # A3076: Projekt AMW = seine Projektwerte
        p = mock.patch.object(einrichtung, "WURZEL", repo)                     # A3019: Projekt AMW – sein Kurztest ist amw.testlauf --kurz
        p.start()
        self.addCleanup(p.stop)

    def test_amw_test_kurz_reiht_den_kurztest_ein(self):
        gesehen = {}

        def ausfuehren(con, pid, a):
            gesehen.update(befehl=a.befehl, beschreibung=a.beschreibung, leicht=a.leicht, schwer=a.schwer)
            return 0
        with mock.patch.object(cli, "_lauf_ausfuehren", ausfuehren), mock.patch.object(cli, "_aus_agenten_sitzung", return_value=False):
            cli.main(["test", "kurz", "--zweig", "ccamw-a2440", "--projekt", "Webshop", "--von", "Shop1"])
        self.assertEqual(" ".join(gesehen["befehl"]), testlauf.KURZ_BEFEHL + " --basis main")
        self.assertIn("Kurztest", gesehen["beschreibung"])
        self.assertIn("ccamw-a2440", gesehen["beschreibung"])
        self.assertNotIn("Gesamtlauf", gesehen["beschreibung"])

    def test_mit_dateien(self):
        gesehen = {}
        with mock.patch.object(cli, "_lauf_ausfuehren", lambda con, pid, a: gesehen.update(befehl=a.befehl) or 0), \
                mock.patch.object(cli, "_aus_agenten_sitzung", return_value=False):
            cli.main(["test", "kurz", "--dateien", "amw/grobplan.py", "amw/kern.py", "--projekt", "Webshop", "--von", "Shop1"])
        self.assertEqual(gesehen["befehl"][-2:], ["--dateien", "amw/grobplan.py;amw/kern.py"])


class Pruefbitte(ZweiProjekte):
    def setUp(self):
        super().setUp()
        self.repo = os.path.join(self.ordner.name, "repo")
        os.makedirs(self.repo)
        kern.projekt_ordner_setzen(self.con, self.a, self.repo)
        self.sha = "a" * 40
        self.aid = kern.aufgabe_neu(self.con, self.a, "TL", "Etwas", "Shop1", "Interaktiv, Grund: Test")
        amw_werte.setzen(self.con, self.a)                                      # A3076: Projekt AMW = seine Projektwerte
        p = mock.patch.object(einrichtung, "WURZEL", self.repo)                # Projekt AMW = Projektordner ist der AMW-Ordner
        p.start()
        self.addCleanup(p.stop)
        q = mock.patch.object(betrieb, "voller_sha", side_effect=lambda con, pid, sha: sha)
        q.start()
        self.addCleanup(q.stop)

    def lauf(self, befehl, rc=0, sha=None):
        with db.schreiben(self.con):
            return db.einfuegen(self.con, "lauf", projekt_id=self.a, agent="Shop1", beschreibung="Kurztest", status="fertig", rc=rc,
                                angemeldet_utc=db.jetzt(), befehl=json.dumps(befehl.split()),
                                ergebnis=f"# Stand {sha or self.sha} sauber\nOK")

    def bitte(self):
        return betrieb.pruefbitte(self.con, self.a, "Shop1", "TL", "ccamw-a1", self.sha, "Punkte", self.aid, ohne_bild="nur Code")

    def test_mit_gruenem_kurztest_auf_dem_sha_geht_es_weiter(self):
        lid = self.lauf(testlauf.KURZ_BEFEHL + " --basis main")
        self.assertEqual(betrieb.kurztest_gruen(self.con, self.a, self.sha), lid)
        try:
            self.bitte()
        except kern.AmwFehler as e:                                            # andere Prüfungen dürfen noch etwas sagen
            self.assertNotIn("Kurztest", str(e))

    def test_andere_projekte_brauchen_keinen(self):
        with mock.patch.object(einrichtung, "WURZEL", os.path.join(self.ordner.name, "anderswo")):
            try:
                self.bitte()
            except kern.AmwFehler as e:
                self.assertNotIn("Kurztest", str(e))


class Pruefbefehl(unittest.TestCase):
    def test_interaktiv_ohne_eigenen_bekommt_den_kurztest(self):
        a = types.SimpleNamespace(bogen=3, pool=False, pruefbefehl="", art="mechanisch", paket=None, groesse="S", dateien="amw/x.py",
                                  auftrag="Interaktiv, Grund: Testdateien gesperrt für p.")
        self.assertEqual(cli._einstufung(a, kurz=testlauf.KURZ_BEFEHL), "agent")
        self.assertEqual(a.pruefbefehl, testlauf.KURZ_BEFEHL)

    def test_eigener_pruefbefehl_bleibt_die_abnahme(self):
        a = types.SimpleNamespace(bogen=3, pool=False, pruefbefehl="python -m unittest tests.abnahme_x", art="mechanisch", paket=None,
                                  groesse="S", dateien="amw/x.py", auftrag="Interaktiv, Grund: x")
        cli._einstufung(a, kurz=testlauf.KURZ_BEFEHL)
        self.assertEqual(a.pruefbefehl, "python -m unittest tests.abnahme_x")

    def test_ohne_kurztest_vorgabe_wie_bisher_abgelehnt(self):
        a = types.SimpleNamespace(bogen=3, pool=False, pruefbefehl="", art="mechanisch", paket=None, groesse="S", dateien="amw/x.py",
                                  auftrag="Interaktiv, Grund: x")
        with self.assertRaises(kern.AmwFehler):
            cli._einstufung(a)


if __name__ == "__main__":
    unittest.main()
