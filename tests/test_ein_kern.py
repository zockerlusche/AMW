"""A3076 (Marcel 16.12. 04:52/04:54 über TL, höchste Priorität): ein Kern für alle Projekte, Teil 1 – keine Ausnahme für das Projekt
AMW im Code, keine Verzweigung nach Projektordner. Was die AMW für sich braucht, ist ein Projektwert, den jedes Projekt haben kann.

- migration_48 schreibt die bisherigen AMW-Vorgaben (version_datei, changelog_datei, buendel_schritt, gesamtlauf_befehl) als
  Projektwerte des Projekts, dessen Ordner der AMW-Ordner ist – nur, wo ein Wert fehlt (db.migrieren sichert vorher, KR17).
- Danach lesen Bündel-Einstellungen, Kurztest-Vorgabe und Gesamtlauf-Erkennung nur noch Projektwerte: ein Projekt mit einem anderen
  Ordner und denselben Werten verhält sich gleich; das Projekt im AMW-Ordner ohne Werte bekommt keine stillen Vorgaben.
- Grundregel-Vorlagen und Auftragssätze (G…, AP…) ändert nur der Mensch – kein Sonderrecht für den Lead des AMW-Projekts.
- PC-weite Meldungen des Dienstes gehen ins Projekt mit dem Projektwert dienst_meldungen = an (migration_48 setzt ihn für das Projekt
  im AMW-Ordner), ohne ihn ins erste Projekt – nie nach dem Namen „AMW“ (Lead F5757 A).
- sdk_python (Python der SDK-venv) ist ein Wert dieses PCs (Einstellungen › Dieser PC, nur der Mensch); ein Projektwert geht vor.
  EINE Funktion (arbeiter.sdk_python) liefert ihn für Begleiter/Besprechen, Motor der p-Pakete und Leitstand – kein Rückgriff auf ein
  anderes Projekt nach Namen; ohne beides: Motor cli, Begleiter mit Meldung. migration_48 übernimmt einmal den ersten gesetzten
  Projektwert in die PC-Datei, wenn dort noch keiner steht (Lead P2241)."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import inspect
import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest import mock

from amw import (arbeiter, buendel, cli, db, dienst, einstellungen, freigabereif, kern, onboarding_agent, pruefung_c, richtlinien_db as rl,
                 testlauf)

WURZEL = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))     # der AMW-Ordner dieses Baums (wie db.py ihn sieht)
WERTE = {"version_datei": "amw/__init__.py", "changelog_datei": "CHANGELOG.md",
         "buendel_schritt": json.dumps({"befehl": "python -X utf8 amw-cli.py web bauen",
                                        "dateien": ["web/inc/VERSION", "web/hilfe/*.json", "web/inc/seite.html"]}),
         "gesamtlauf_befehl": "python -X utf8 -m amw.testlauf"}


class Grund(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        u = mock.patch.dict(os.environ, {"AMW_DB": os.path.join(self.tmp.name, "amw.db")})
        u.start()
        self.addCleanup(u.stop)
        self.con = db.anlegen()
        self.addCleanup(self.con.close)
        self.fremd_ordner = os.path.join(self.tmp.name, "kopie")
        os.makedirs(self.fremd_ordner)

    def projekt(self, name, **e):
        with db.schreiben(self.con):
            return db.einfuegen(self.con, "projekt", name=name, angelegt_utc=db.jetzt(), einstellungen=json.dumps(e))

    def einst(self, pid):
        return json.loads(self.con.execute("SELECT einstellungen FROM projekt WHERE id = ?", (pid,)).fetchone()[0] or "{}")


class Migration(Grund):
    def migrieren(self):
        """Wie beim ersten Start der neuen Version: Schema 47 → aktuell über db.migrieren (mit Sicherung, KR17)."""
        self.con.execute("PRAGMA user_version = 47")
        self.con.commit()
        db.migrieren(self.con)

    def test_amw_vorgaben_werden_projektwerte_des_projekts_im_amw_ordner(self):
        amw = self.projekt("Eigen", ordner=WURZEL.replace("\\", "/").upper(), plaetze=2)     # Schreibweise egal
        fremd = self.projekt("Fremd", ordner=self.fremd_ordner)
        self.migrieren()
        e = self.einst(amw)
        self.assertEqual({k: e.get(k) for k in WERTE}, WERTE)
        self.assertEqual(e["dienst_meldungen"], "an")
        self.assertEqual(e["plaetze"], 2)                                             # sonst nichts geändert
        self.assertEqual(self.einst(fremd), {"ordner": self.fremd_ordner})

    def python(self, name="sdk"):
        self.addCleanup(einstellungen.speichern, {"sdk_python": ""})        # die PC-Datei gilt für den ganzen Testprozess
        ordner = os.path.join(self.tmp.name, name)
        os.makedirs(ordner)
        py = os.path.join(ordner, "python.exe")
        open(py, "w").close()
        return py

    def test_sdk_python_des_ersten_projekts_wird_pc_wert(self):
        self.assertEqual(einstellungen.wert("sdk_python"), "")
        self.projekt("Ohne", ordner=self.fremd_ordner)
        py = self.python()
        self.projekt("Mit", sdk_python=py)
        self.projekt("Auch", sdk_python=self.python("zweites"))
        self.migrieren()
        self.assertEqual(einstellungen.wert("sdk_python"), py)                         # der erste gesetzte – nicht nach Name/Ordner

    def test_vorhandener_pc_wert_bleibt(self):
        alt = self.python("pc")
        einstellungen.speichern({"sdk_python": alt})
        self.projekt("Mit", sdk_python=self.python())
        self.migrieren()
        self.assertEqual(einstellungen.wert("sdk_python"), alt)

    def test_vorhandene_werte_bleiben(self):
        amw = self.projekt("Eigen", ordner=WURZEL, changelog_datei="DOC/CHANGES.md", gesamtlauf_befehl="")
        self.migrieren()
        e = self.einst(amw)
        self.assertEqual(e["changelog_datei"], "DOC/CHANGES.md")
        self.assertEqual(e["gesamtlauf_befehl"], WERTE["gesamtlauf_befehl"])          # leer zählt als fehlend
        self.assertTrue(os.path.isfile(os.path.join(WURZEL, "amw", "migration_48.sql")))


class GleichWieDieAmw(Grund):
    """Ein Projekt mit einem anderen Ordner und denselben Projektwerten verhält sich wie das Projekt im AMW-Ordner."""

    def setUp(self):
        super().setUp()
        self.amw = self.projekt("AMW", ordner=WURZEL, **WERTE)
        self.kopie = self.projekt("Kopie", ordner=self.fremd_ordner, **WERTE)

    def test_kurztest_vorgabe(self):
        self.assertEqual(pruefung_c.kurztest_vorgabe(self.con, self.kopie), testlauf.KURZ_BEFEHL)
        self.assertEqual(pruefung_c.kurztest_vorgabe(self.con, self.amw), pruefung_c.kurztest_vorgabe(self.con, self.kopie))

    def test_gesamtlauf_erkennung(self):
        for befehl, soll in ((json.dumps(["python", "-X", "utf8", "-m", "amw.testlauf"]), True),
                             (json.dumps(["python", "-X", "utf8", "-m", "unittest", "tests.test_x"]), False)):
            l = {"befehl": befehl, "beschreibung": "A1 Lauf"}
            with self.subTest(befehl=befehl):
                self.assertIs(freigabereif.ist_gesamtlauf(self.con, self.kopie, l), soll)
                self.assertIs(freigabereif.ist_gesamtlauf(self.con, self.amw, l), soll)
        self.assertEqual(freigabereif._gesamtlauf_befehl(self.con, self.kopie), WERTE["gesamtlauf_befehl"])

    def test_buendel_einstellungen(self):
        self.assertEqual(buendel.einstellungen(self.con, self.amw), buendel.einstellungen(self.con, self.kopie))
        self.assertEqual(buendel.auslieferung_fehlt(self.con, self.kopie), [])


class OhneWerteKeineVorgabe(Grund):
    """Das Projekt im AMW-Ordner ohne Projektwerte bekommt keine stillen Vorgaben mehr – wie jedes andere Projekt."""

    def setUp(self):
        super().setUp()
        self.amw = self.projekt("AMW", ordner=WURZEL)

    def test_buendel_braucht_die_werte(self):
        with self.assertRaises(buendel.BuendelFehler):
            buendel.einstellungen(self.con, self.amw)
        self.assertEqual(buendel.auslieferung_fehlt(self.con, self.amw), ["gesamtlauf_befehl", "version_datei", "changelog_datei"])

    def test_kein_kurztest_und_kein_gesamtlauf_befehl(self):
        self.assertIsNone(pruefung_c.kurztest_vorgabe(self.con, self.amw))
        self.assertIsNone(freigabereif._gesamtlauf_befehl(self.con, self.amw))


class Dienst(Grund):
    def test_meldungen_ins_projekt_mit_dem_wert_nicht_nach_namen(self):
        erstes = self.projekt("Erstes", ordner=self.fremd_ordner)
        self.projekt("AMW", ordner=WURZEL)                                            # Name und Ordner zählen nicht
        self.assertEqual(dienst.dienst_projekt(self.con), erstes)                     # ohne Wert: das erste Projekt
        ziel = self.projekt("Leitstand", dienst_meldungen="an")
        self.assertEqual(dienst.dienst_projekt(self.con), ziel)


class SdkPython(Grund):
    """Projektwert, sonst der Wert dieses PCs – für Begleiter (Besprechen, Projektassistent), Motor und Leitstand gleich."""

    def setUp(self):
        super().setUp()
        self.addCleanup(einstellungen.speichern, {"sdk_python": ""})
        ordner = os.path.join(self.tmp.name, "venv")
        os.makedirs(ordner)
        self.pc = os.path.join(ordner, "python.exe")
        open(self.pc, "w").close()
        self.amw = self.projekt("AMW", ordner=WURZEL, sdk_python=os.path.realpath(__file__))
        self.neu = self.projekt("Neu", ordner=self.fremd_ordner)

    def test_ohne_beides_meldung_und_cli_kein_rueckgriff_auf_ein_anderes_projekt(self):
        with self.assertRaises(kern.AmwFehler) as x:
            onboarding_agent._sdk_python(self.con, self.neu)
        self.assertNotIn("--projekt AMW", str(x.exception))
        self.assertEqual(arbeiter.sdk_python(self.con, self.neu), "")
        self.assertEqual(arbeiter.motor(self.con, self.neu, {}), "cli")

    def test_pc_wert_fuer_jedes_projekt(self):
        einstellungen.speichern({"sdk_python": self.pc})
        self.assertEqual(onboarding_agent._sdk_python(self.con, self.neu), self.pc)
        self.assertEqual(arbeiter.sdk_python(self.con, self.neu), self.pc)
        self.assertEqual(arbeiter.motor(self.con, self.neu, {}), "sdk")
        self.assertEqual(arbeiter.sdk_programm(self.con, self.neu)[0], self.pc)

    def test_projektwert_geht_vor(self):
        einstellungen.speichern({"sdk_python": self.pc})
        self.assertEqual(arbeiter.sdk_python(self.con, self.amw), os.path.realpath(__file__))

    def test_nur_der_mensch_stellt_den_pc_wert(self):
        from amw import rechte
        self.assertIn("sdk_python", rechte.PC_NUR_MENSCH)


class Abschluss(Grund):
    """Der Gesamttest einer Abschlussprüfung übernimmt einen vorhandenen grünen Gesamtlauf auf genau dem Stand – mit dem Projektwert,
    ohne Erkennung nach Ordner (A3076: Weg durch freigabereif ohne Parameter amw)."""

    def test_vorhandener_gruener_gesamtlauf_wird_uebernommen(self):
        from amw import abschluss, betrieb
        arbeit = os.path.join(self.tmp.name, "arbeit")
        os.makedirs(arbeit)
        pid = self.projekt("Kopie", ordner=self.fremd_ordner, platz_wurzel=arbeit, **WERTE)
        kern.agent_neu(self.con, pid, "TL", rolle="lead")
        with db.schreiben(self.con):
            bid = db.einfuegen(self.con, "bogen", projekt_id=pid, nr=1, titel="M", status="aktiv", angelegt_von="TL", angelegt_utc=db.jetzt())
        sha = "c" * 40
        lid = betrieb.lauf_start(self.con, pid, "TL", "Gesamtlauf auf main", schwer=False)
        betrieb.lauf_ende(self.con, pid, "TL", lid, 0, f"rc 0 · Stand {sha} sauber · Ausgabe: x")
        b = self.con.execute("SELECT * FROM bogen WHERE id = ?", (bid,)).fetchone()
        with mock.patch.object(abschluss, "_ausgeliefert", return_value=sha):
            t = abschluss.gesamttest(self.con, pid, b)
        self.assertEqual((t["lauf"], t["rc"], t["befehl"], t.get("uebernommen")), (lid, 0, WERTE["gesamtlauf_befehl"], True))


class KeineSonderstelle(unittest.TestCase):
    def test_keine_amw_vorgaben_und_kein_parameter_amw(self):
        self.assertFalse(hasattr(buendel, "vorgaben_amw"))
        self.assertFalse(hasattr(buendel, "ist_amw"))
        for f in (freigabereif._gesamtlauf_befehl, freigabereif.ist_gesamtlauf, freigabereif.gruener_gesamtlauf):
            self.assertNotIn("amw", inspect.signature(f).parameters, f.__name__)


class Richtlinie(Grund):
    """G…/AP… gelten für alle Projekte – ändern nur der Mensch, auch nicht der Lead des Projekts im AMW-Ordner."""

    def setUp(self):
        super().setUp()
        self.amw = self.projekt("AMW", ordner=WURZEL)
        kern.agent_neu(self.con, self.amw, "TL", rolle="lead")
        rl.importieren(self.con, self.amw)

    def lies(self, kennung):
        r = rl.lesen(self.con, kennung)
        assert r is not None, kennung
        return r

    def cli(self, *args):
        aus = io.StringIO()
        with redirect_stdout(aus), redirect_stderr(aus):
            rc = cli.main([*args, "--projekt", "AMW"])
        return rc, aus.getvalue()

    def test_lead_des_amw_projekts_nur_kr(self):
        for kennung in ("AP1", "G14"):
            rc, aus = self.cli("richtlinie", "aendern", kennung, "--text", "Vom Lead.", "--von", "TL")
            self.assertNotEqual(rc, 0, kennung)
            self.assertIn("Mensch", aus)
            self.assertEqual(self.lies(kennung)["fassung"], 1, kennung)
        with mock.patch.object(cli, "_aus_agenten_sitzung", return_value=False):
            rc, aus = self.cli("richtlinie", "aendern", "AP1", "--text", "Vom Menschen.", "--von", "Entwickler")
        self.assertEqual(rc, 0, aus)
        self.assertEqual(self.lies("AP1")["text"], "Vom Menschen.")


if __name__ == "__main__":
    unittest.main()
