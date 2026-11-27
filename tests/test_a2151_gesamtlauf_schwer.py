"""A2151 (26.11. L3949/L3950): ein Gesamtlauf und jeder Lauf mit Browser-Tests gilt immer als schwer, egal wie er angemeldet
wurde; ein schwerer Lauf wartet auch auf einen laufenden Gesamtlauf – auch wenn der (alt) als leicht eingetragen ist."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import json
import os
from unittest import mock

from amw import betrieb, db
from tests.test_rechner_schlange import Grund

GESAMT = ["python -X utf8 -m unittest discover -s tests"]


class GesamtlaufIstSchwer(Grund):
    def setUp(self):
        super().setUp()
        p = mock.patch.object(betrieb, "cpu_laeufe", return_value=2)       # Platz auf der CPU-Spur wäre frei – es zählt der Gesamtlauf
        p.start()
        self.addCleanup(p.stop)
        p = mock.patch.object(betrieb, "leichte_laeufe", return_value=4)
        p.start()
        self.addCleanup(p.stop)

    def schwer(self, lid):
        return self.con.execute("SELECT schwer FROM lauf WHERE id = ?", (lid,)).fetchone()[0]

    def grund(self, projekt, lid):
        return betrieb.wartegrund(self.con, self.p[projekt], betrieb.lauf_zeile(self.con, self.p[projekt], lid))

    def test_leicht_angemeldeter_gesamtlauf_wird_schwer(self):
        a = self.start("Eins", "A", "Gesamtlauf", schwer=False, befehl=GESAMT)
        self.assertEqual((self.status(a), self.schwer(a)), ("laeuft", 1))

    def test_schwerer_lauf_wartet_auf_den_alten_leichten_gesamtlauf(self):
        """Genau der Fall vom 26.11.: der Gesamtlauf steht (noch nach alter Regel) als leicht in der Tabelle."""
        with db.schreiben(self.con):
            g = db.einfuegen(self.con, "lauf", projekt_id=self.p["Eins"], agent="A", beschreibung="Gesamtlauf", schwer=0, schirm=0, gpu=0,
                             status="laeuft", angemeldet_utc=db.jetzt(), start_utc=db.jetzt(), rechner=betrieb.rechner(),
                             befehl=json.dumps(GESAMT))
        b = self.start("Eins", "B", "Browser-Tests", schwer=True, befehl=["python -m unittest tests.test_bedienung"])
        self.assertEqual(self.status(b), "angemeldet")
        self.assertIn(f"L{g}", self.grund("Eins", b))
        self.assertIn("ein schwerer Lauf wartet", self.grund("Eins", b))
        c = self.start("Zwei", "C", "schwer im anderen Projekt", schwer=True, befehl=["python bau.py"])
        self.assertEqual(self.status(c), "angemeldet")                                  # der Rechner ist für alle Projekte belegt
        d = self.start("Eins", "C", "leichter Teil", schwer=False, befehl=["python -m unittest tests.test_kern"])
        self.assertEqual(self.status(d), "laeuft")                                      # leichte Teil-Läufe bleiben, wie sie waren
        betrieb.lauf_ende(self.con, self.p["Eins"], "A", g, 0, "fertig")
        betrieb.warteschlange(self.con)
        self.assertEqual(self.status(b), "laeuft")

    def test_gegenprobe_ohne_gesamtlauf_startet_der_schwere_sofort(self):
        a = self.start("Eins", "A", "Teil", schwer=False, befehl=["python -m unittest tests.test_kern"])
        b = self.start("Eins", "B", "schwer", schwer=True, befehl=["python bau.py"])
        self.assertEqual((self.status(a), self.status(b)), ("laeuft", "laeuft"))

    def test_zweiter_gesamtlauf_nennt_weiter_den_alten_grund(self):
        self.start("Eins", "A", "Gesamtlauf eins", schwer=False, befehl=GESAMT)
        b = self.start("Zwei", "B", "Gesamtlauf zwei", schwer=False, befehl=GESAMT)
        self.assertEqual(self.status(b), "angemeldet")
        self.assertIn("höchstens einer zur Zeit", self.grund("Zwei", b))

    def test_browser_tests_sind_schwer(self):
        tests = os.path.join(self.ordner.name, "baum", "tests")
        os.makedirs(tests)
        with open(os.path.join(tests, "test_seite.py"), "w", encoding="utf-8") as f:
            f.write("from tests.rundgang import Rundgang\n")
        with open(os.path.join(tests, "test_rechnen.py"), "w", encoding="utf-8") as f:
            f.write("import unittest\n")
        baum = os.path.join(self.ordner.name, "baum")
        for befehl, ordner, ja in ((["python -m unittest tests.test_seite"], baum, True),
                                   ([f"cd /d {baum} && python -m unittest tests/test_seite.py"], None, True),
                                   (["python -m unittest tests.test_rechnen"], baum, False),
                                   (["msedge --headless about:blank"], None, True),
                                   (["python -m unittest tests.test_seite"], None, False),     # ohne Ordner nicht zu sehen
                                   (None, baum, False)):
            self.assertEqual(betrieb.mit_browser(befehl, ordner), ja, befehl)
        a = self.start("Eins", "A", "Seite", schwer=False, befehl=["python -m unittest tests.test_seite"], ordner=baum)
        b = self.start("Eins", "B", "Rechnen", schwer=False, befehl=["python -m unittest tests.test_rechnen"], ordner=baum)
        self.assertEqual((self.schwer(a), self.schwer(b)), (1, 0))

    def test_dauerlauf_bleibt_leicht(self):
        a = self.start("Eins", "A", "Dauerlauf", schwer=False, befehl=["python wache.py --headless"], dauerlauf=True, braucht_gb=1)
        self.assertEqual(self.schwer(a), 0)                                              # kopflos, ohne Tests: immer leicht (A1759)

    def test_wartender_schwerer_haelt_grafikkarte_nicht_auf(self):
        """Wer auf Speicher wartet, sperrt in der Schlange seine Plätze – der Platz „neben Gesamtlauf“ gehört nicht dazu, sonst
        stünde ein schwerer Lauf auf der Grafikkarte grundlos hinter einem schweren Lauf auf der CPU."""
        a = betrieb.lauf_start(self.con, self.p["Eins"], "A", "braucht viel", warten=True, speicher_frei=10.0, braucht_gb=20, befehl=["python bau.py"])
        self.assertEqual(self.status(a), "angemeldet")
        b = betrieb.lauf_start(self.con, self.p["Eins"], "B", "Bild", warten=True, speicher_frei=32.0, braucht_gb=1, gpu=True, befehl=["python bild.py"])
        self.assertEqual(self.status(b), "laeuft")
