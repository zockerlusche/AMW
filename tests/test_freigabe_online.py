"""A2224 (Marcel 28.11. 08:37, F5426 A): Plan-Freigaben auch online am Handy – Grobplan, Feinplan („Plan freigeben und starten“, auch
eine Änderung nachholen), Meilenstein freigeben/zurück (grob, plan, abschluss), Nacharbeit, Abnahme, Änderung ja/verwerfen, Ja zum
Entwurf und Überarbeiten mit Hinweis. Nur der Mensch: online heißt das ein System-Admin (neue Klasse „freigabe“, am PC und auf der
Online-Seite gleich), derselbe Weg wie am PC (aktionen → planansicht, feinplanung …) über den Briefkasten. Früher/Später, Jetzt
starten, Neu planen, Anhalten und die Prüfung nachholen bleiben am PC. Ein Bearbeiter oder Projekt-Admin sieht online statt des
Knopfs „Online nur für System-Admins“.
Neu gebaut auf main (TL #42147, F5475 A): die Knöpfe online sind die heutigen an den Zeilen im Projektweg (A2408/A2513/A2569/A2520), dazu
online „passt“ je Meilenstein und Antworten auf Fragen des Planers im Grobplan; Meilenstein verwerfen und Themen bleiben am PC."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import json
import os
import shutil
import subprocess
import tempfile
import time
import unittest

from amw import aktionen, benutzer, db, kern, planansicht
from tests.rundgang import ALS_BEARBEITER, OnlineRundgang
from tests.test_fuer_dich_ziele import FEIN, KOPF, lage

WURZEL = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PHP = shutil.which("php")
FREIGABE = ["/api/meilenstein/freigeben", "/api/meilenstein/zurueck", "/api/meilenstein/plan-starten", "/api/meilenstein/ms-starten",
            "/api/meilenstein/fein-neu", "/api/projektweg/nachbessern", "/api/meilenstein/aenderung-ja",   # A2942: statt nacharbeit
            "/api/meilenstein/aenderung-verwerfen", "/api/projektweg/grob-freigeben",
            "/api/projektweg/thema-uebernehmen",                      # A2950: plan-ja und delta-starten gibt es nicht mehr
            "/api/projektweg/thema-nein",                             # A3005: Gegenstück zu Übernehmen (TL #49724)
            "/api/projektweg/hinweis", "/api/projektweg/ueberarbeiten", "/api/bogen/abnehmen"]
NUR_PC = ["/api/meilenstein/frueher", "/api/meilenstein/spaeter", "/api/meilenstein/starten",
          "/api/meilenstein/anhalten", "/api/meilenstein/bericht", "/api/projektweg/konzept-abschliessen", "/api/projektweg/pruefung-starten",
          "/api/projektweg/ms-verwerfen", "/api/projektweg/zurueckrollen", "/api/thema/freigeben"]   # A2942: Zurückrollen nur am PC


class Klasse(unittest.TestCase):
    def test_freigaben_sind_eine_klasse_nur_fuer_system_admins(self):
        self.assertEqual(benutzer.KLASSEN["freigabe"], "system_admin")
        for weg in FREIGABE:
            self.assertEqual(benutzer.klasse(weg), "freigabe", weg)

    def test_briefkasten_nimmt_genau_die_freigaben_an(self):
        with open(os.path.join(WURZEL, "web", "inc", "lib.php"), encoding="utf-8") as f:
            zeile = next(z for z in f if z.startswith("const FREIGABE_WEGE"))                         # die Liste steht in lib.php
        for weg in FREIGABE:
            self.assertIn(f"'{weg}'", zeile, weg)
        for weg in NUR_PC:
            self.assertNotIn(f"'{weg}'", zeile, weg)                                                  # bleibt am PC
        with open(os.path.join(WURZEL, "web", "api.php"), encoding="utf-8") as f:
            self.assertIn("in_array($pfad, FREIGABE_WEGE, true)", f.read())                         # der Briefkasten nimmt genau sie an
        self.assertEqual(sorted(benutzer.FREIGABE_WEGE), sorted(FREIGABE))                            # PC und Seite dieselbe Liste


@unittest.skipUnless(PHP, "PHP nicht installiert")
class PhpGleichPc(unittest.TestCase):
    def test_php_kennt_dieselbe_klasse_und_rolle(self):
        ordner = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(ordner.cleanup)
        datei = os.path.join(ordner.name, "probe.php")
        with open(datei, "w", encoding="utf-8") as f:
            f.write("<?php require getenv('AMW_LIB'); $aus = ['k' => []];\n"
                    f"foreach (json_decode('{json.dumps(FREIGABE + NUR_PC)}') as $p) $aus['k'][$p] = eingabe_klasse($p);\n"
                    "foreach (['bearbeiter', 'projekt_admin', 'system_admin'] as $r) $aus['r'][$r] = rolle_reicht($r, 'freigabe');\n"
                    "echo json_encode($aus);\n")
        konfig = os.path.join(ordner.name, "amw-konfig.php")
        with open(konfig, "w", encoding="utf-8") as f:
            f.write("<?php return ['sqlite' => 'nicht-benutzt.db', 'benutzer' => 'p', 'passwort_hash' => 'x'];\n")
        env = {**os.environ, "AMW_LIB": os.path.join(WURZEL, "web", "inc", "lib.php").replace(os.sep, "/"), "AMW_KONFIG": konfig}
        r = subprocess.run([PHP or "php", "-d", "extension=mbstring", datei], capture_output=True, text=True, env=env, timeout=60)
        aus = json.loads(r.stdout.strip().splitlines()[-1])
        for weg, k in aus["k"].items():
            self.assertEqual(k, benutzer.klasse(weg), weg)                                          # PHP und PC sind sich einig
        self.assertEqual(aus["r"], {"bearbeiter": False, "projekt_admin": False, "system_admin": True})


class AmPcAusgefuehrt(unittest.TestCase):
    """Der PC führt die Zeile aus dem Briefkasten aus (kanal netz) und prüft die Rolle noch einmal – wie bei jeder Online-Eingabe."""
    def setUp(self):
        self.ordner = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.ordner.cleanup)
        self.con = db.anlegen(os.path.join(self.ordner.name, "amw.db"))
        self.addCleanup(self.con.close)
        with db.schreiben(self.con):
            self.pid = db.einfuegen(self.con, "projekt", name="Spiel", angelegt_utc=db.jetzt())
        E = kern.ENTWICKLER
        kern.agent_neu(self.con, self.pid, "TL", rolle="lead")                                       # schlägt die Meilensteine vor (lage)
        benutzer.neu(self.con, E, "sam", "system_admin")
        benutzer.neu(self.con, E, "pia", "projekt_admin", projekte=["Spiel"])
        benutzer.neu(self.con, E, "bert", "bearbeiter", projekte=["Spiel"])
        self.grob, self.fein, self.m_grob, self.m_fein = lage(self)

    def netz(self, weg, daten, wer):
        return aktionen.ausfuehren(self.con, self.pid, weg, {**daten, "_benutzer": wer}, kanal="netz")

    def grob_frei(self):
        """Ist der Meilenstein selbst (grob) freigegeben? (Seit A2389 steht der Grobplan nicht mehr als eigener Eintrag in „Für dich“.)"""
        self.con.commit()
        return bool((planansicht._zustaende(self.con, self.pid).get((self.grob, "grob")) or {}).get("an"))

    def test_system_admin_gibt_den_grobplan_frei(self):
        self.assertFalse(self.grob_frei())
        self.netz("/api/meilenstein/freigeben", {"bogen": self.grob, "art": "grob"}, "sam")
        self.assertTrue(self.grob_frei())                                                          # derselbe Weg wie am PC

    def test_zugang_der_seite_ist_system_admin(self):
        self.netz("/api/meilenstein/ms-starten", {"bogen": self.fein}, benutzer.ZUGANG)
        self.assertEqual(self.con.execute("SELECT status FROM bogen WHERE id = ?", (self.fein,)).fetchone()[0], "aktiv")

    def test_bearbeiter_und_projekt_admin_nicht(self):
        for wer in ("bert", "pia"):
            with self.subTest(wer=wer), self.assertRaisesRegex(aktionen.Ungueltig, "Nicht erlaubt"):
                self.netz("/api/meilenstein/freigeben", {"bogen": self.grob, "art": "grob"}, wer)
        self.assertFalse(self.grob_frei())                                                         # nichts geändert

    def test_frueher_spaeter_bleiben_am_pc(self):
        with self.assertRaisesRegex(aktionen.Ungueltig, "am PC"):
            self.netz("/api/meilenstein/spaeter", {"bogen": self.grob, "art": "grob"}, "sam")
        with self.assertRaisesRegex(aktionen.Ungueltig, "am PC"):
            self.netz("/api/projektweg/pruefung-starten", {"bogen": self.grob}, "sam")


PLAN = "[...document.querySelectorAll('.pjw-ast-leiste button')].find(b => b.textContent === t('fu_starten'))"   # A2941: im Kopf der Feinplanung


class Seite(OnlineRundgang):
    """Echte Online-Seite (PHP) mit dem Zugang der Konfiguration = System-Admin; als Bearbeiter über rundgang.ALS_BEARBEITER."""
    def daten(self):
        self.grob, self.fein, self.m_grob, self.m_fein = lage(self)

    def fein_auf(self):
        self.oeffnen("projektweg", "document.querySelector('.pjw-schritt')")
        self.tab.js(FEIN.format(b=self.fein))
        self.warten(KOPF.format(m=self.m_fein))

    def test_admin_gibt_den_plan_online_frei_ueber_den_briefkasten(self):
        self.groesse("handy")
        self.fein_auf()
        knopf = PLAN
        self.warten(knopf)                                                                          # derselbe Knopf wie am PC
        self.assertFalse(self.tab.js("document.body.innerText.includes(t('nur_admin_online'))"))
        self.tab.js(f"({knopf}).click(); true")
        self.warten("document.body.innerText.includes('wird übertragen') || document.body.innerText.includes('gespeichert')"
                    f" || !({PLAN})", 15)
        status = lambda: self.con.execute("SELECT status FROM bogen WHERE id = ?", (self.fein,)).fetchone()[0]
        ende = time.time() + 15                                                                     # „wird übertragen“ steht schon vor der Ablage
        while self.ab.eingang() == 0 and time.time() < ende:                                        # der PC holt ab und führt aus
            time.sleep(0.3)
        self.assertEqual(status(), "aktiv")

    def test_bearbeiter_sieht_den_satz_statt_des_knopfs(self):
        for g in ("pc", "handy"):
            with self.subTest(g=g):
                self.groesse(g)
                self.fein_auf()
                self.tab.js(ALS_BEARBEITER)
                self.tab.js(FEIN.format(b=self.fein))
                self.warten("(document.querySelector('.pjw-ast-leiste')?.innerText || '').includes(t('nur_admin_online'))")
                self.assertIn("Online nur für System-Admins", self.tab.js("document.querySelector('.pjw-ast-leiste').innerText"))
                self.assertFalse(self.tab.js(f"!!({PLAN})"), g)
                self.tab.js("window.fetch = window.__fetchEcht || window.fetch; delete window.__fetchEcht; true")

    def test_bilder_online(self):
        self.ueberall("projektweg", "a2224-online-feinplanung", bereit="document.querySelector('.pjw-schritt')", tun=FEIN.format(b=self.fein),
                      danach=PLAN + " && !document.getElementById('ladeanzeige')")


if __name__ == "__main__":
    unittest.main()
