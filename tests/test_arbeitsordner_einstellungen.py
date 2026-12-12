"""A2849 (Marcel 12.12. 06:20/06:25, TL #46595; Vorschlag F5608: „<Projektordner>-Arbeit“ nach B2987): Projektordner und Arbeitsordner
sehen und ändern.
- Einstellungen › Projekt zeigt beide Ordner. Am PC sind es Felder, ändern darf nur der Mensch; online stehen sie nur zum Lesen da, und der
  Dienst weist eine Änderung von unterwegs ab (Pfade dieses PCs).
- Ein Wert, ein Ort (TH156 Regel 13): der Arbeitsordner ist platz_wurzel – geprüft wie bisher (vollständiger Pfad, nicht im
  Projektordner, nie auf dem Systemlaufwerk, nicht der eines anderen Projekts). Der Projektordner prüft wie projekt_ordner_setzen.
- „Neues Projekt“ schlägt zum Projektordner den Arbeitsordner „<Projektordner>-Arbeit“ vor, bis der Mensch ihn selbst ändert."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import json
import os
import tempfile
import time
import unittest
from unittest import mock

from amw import aktionen, db, kern, workbench
from tests.rundgang import Rundgang


def einst(con, pid):
    return json.loads(con.execute("SELECT einstellungen FROM projekt WHERE id = ?", (pid,)).fetchone()[0] or "{}")


class Grund(unittest.TestCase):
    def setUp(self):
        self.ordner = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.ordner.cleanup)
        o = self.ordner.name
        s = mock.patch.dict(os.environ, {"AMW_SYSTEMLAUFWERK": "-"})                    # die Testordner liegen sonst evtl. auf C:
        s.start()
        self.addCleanup(s.stop)
        self.con = db.anlegen(os.path.join(o, "amw.db"))
        self.addCleanup(self.con.close)
        self.projekt = os.path.join(o, "Webshop")
        self.anderes = os.path.join(o, "Spiel")
        for p in (self.projekt, self.anderes):
            os.makedirs(p)
        with db.schreiben(self.con):
            self.pid = db.einfuegen(self.con, "projekt", name="Webshop", angelegt_utc=db.jetzt(),
                                    einstellungen=json.dumps({"ordner": self.projekt}))
            self.spiel = db.einfuegen(self.con, "projekt", name="Spiel", angelegt_utc=db.jetzt(),
                                      einstellungen=json.dumps({"ordner": self.anderes, "platz_wurzel": self.anderes + "-Arbeit"}))
        kern.agent_neu(self.con, self.pid, "TL", rolle="lead")

    def speichern(self, kanal="seite", **werte):
        return aktionen.einstellen(self.con, self.pid, "projekt", werte, kanal)


class Daten(Grund):
    def test_einstellungen_zeigen_beide_ordner(self):
        kern.projekt_einstellen(self.con, self.pid, kern.ENTWICKLER, platz_wurzel=self.projekt + "-Arbeit")
        p = workbench.daten_einstellungen(self.con, self.pid)["projekt"]
        self.assertEqual((p["ordner"], p["arbeitsordner"]), (self.projekt, self.projekt + "-Arbeit"))

    def test_arbeitsordner_aendern_mit_pruefung(self):
        self.speichern(platz_wurzel=self.projekt + "-Arbeit")
        self.assertEqual(einst(self.con, self.pid)["platz_wurzel"], self.projekt + "-Arbeit")
        for falsch, satz in ((os.path.join(self.projekt, "tmp"), "nicht im Projektordner"),
                             (self.anderes + "-Arbeit", "gehört zu Projekt Spiel"),
                             ("relativ\\ordner", "vollständiger Pfad")):
            with self.assertRaises((kern.AmwFehler, aktionen.Ungueltig)) as e:
                self.speichern(platz_wurzel=falsch)
            self.assertIn(satz, str(e.exception), falsch)
        self.assertEqual(einst(self.con, self.pid)["platz_wurzel"], self.projekt + "-Arbeit")   # nichts übernommen

    def test_nie_auf_dem_systemlaufwerk(self):
        lw = os.path.splitdrive(os.path.abspath(self.projekt))[0]
        if not lw:
            self.skipTest("ohne Laufwerksbuchstaben")
        with mock.patch.dict(os.environ, {"AMW_SYSTEMLAUFWERK": lw.lower()}), self.assertRaises((kern.AmwFehler, aktionen.Ungueltig)) as e:
            self.speichern(platz_wurzel=self.projekt + "-Arbeit")
        self.assertIn("Systemlaufwerk", str(e.exception))

    def test_projektordner_aendern_wie_beim_anlegen(self):
        neu = os.path.join(self.ordner.name, "Webshop2")
        os.makedirs(neu)
        self.speichern(ordner=neu)
        self.assertEqual(einst(self.con, self.pid)["ordner"], neu)
        for falsch, satz in ((os.path.join(self.ordner.name, "gibt-es-nicht"), "gibt es nicht"),
                             (self.anderes, "gehört schon zum Projekt Spiel"),
                             ("relativ", "vollständiger Pfad")):
            with self.assertRaises((kern.AmwFehler, aktionen.Ungueltig)) as e:
                self.speichern(ordner=falsch)
            self.assertIn(satz, str(e.exception), falsch)

    def test_nur_der_mensch(self):
        with self.assertRaisesRegex(kern.AmwFehler, "nur der Mensch"):
            kern.projekt_einstellen(self.con, self.pid, "TL", ordner=self.anderes + "-x")
        with self.assertRaisesRegex(kern.AmwFehler, "nur der Mensch"):
            kern.projekt_einstellen(self.con, self.pid, "TL", platz_wurzel=self.projekt + "-Arbeit")

    def test_von_unterwegs_nicht(self):
        with self.assertRaisesRegex(aktionen.Ungueltig, "nur am PC"):
            self.speichern("netz", platz_wurzel=self.projekt + "-Arbeit")
        self.assertNotIn("platz_wurzel", einst(self.con, self.pid))

    def test_unveraenderter_projektordner_ist_kein_wechsel(self):
        kern.projekt_einstellen(self.con, self.pid, "TL", ordner=self.projekt, takt_min=30)   # derselbe Wert: auch der Lead darf speichern
        self.assertEqual(einst(self.con, self.pid)["takt_min"], 30)


class Seite(Rundgang):
    def daten(self):
        self.wurzel = tempfile.mkdtemp(dir=self.ordner.name)
        self.p = os.path.join(self.wurzel, "Webshop")
        os.makedirs(self.p)
        with db.schreiben(self.con):
            e = json.loads(self.con.execute("SELECT einstellungen FROM projekt WHERE id = ?", (self.pid,)).fetchone()[0] or "{}")
            self.con.execute("UPDATE projekt SET einstellungen = ? WHERE id = ?", (json.dumps(e | {"ordner": self.p}), self.pid))
        s = mock.patch.dict(os.environ, {"AMW_SYSTEMLAUFWERK": "-"})
        s.start()
        self.addCleanup(s.stop)

    def test_einstellungen_projekt_beide_ordner_aendern(self):
        for g in ("pc", "handy"):
            self.groesse(g)
            self.oeffnen("einstellungen", "document.querySelector('#e-arbeitsordner')")
            self.assertEqual(self.tab.js("document.querySelector('#e-projektordner').value"), self.p, g)
            self.assertEqual(self.tab.js("document.querySelector('#e-arbeitsordner').placeholder"), self.p + "-Arbeit", g)   # Vorschlag
            self.assertIn("Arbeitsordner", self.tab.js("document.querySelector('#e-arbeitsordner').closest('.karte').innerText"), g)
        arbeit = self.p + "-Arbeit"
        self.tab.js(f"(() => {{ const x = document.querySelector('#e-arbeitsordner'); x.value = {json.dumps(arbeit)};"
                    " [...x.closest('.karte').querySelectorAll('button.knopf.haupt')].pop().click(); })()")
        for _ in range(50):                                                                # der Dienst speichert im Hintergrund
            if einst(self.con, self.pid).get("platz_wurzel") == arbeit:
                break
            time.sleep(0.1)
        self.assertEqual(einst(self.con, self.pid).get("platz_wurzel"), arbeit)

    def test_neues_projekt_schlaegt_den_arbeitsordner_vor(self):
        self.groesse("pc")
        self.oeffnen("start", "typeof projektNeuDialog === 'function'")
        self.tab.js("try { sessionStorage.clear() } catch (e) {}; projektNeuDialog()")
        self.warten("document.querySelector('#np-ordner') && document.querySelector('#np-arbeitsordner')")
        setze = "(v => { const o = document.querySelector('#np-ordner'); o.value = v; o.dispatchEvent(new Event('input')); " \
                "return document.querySelector('#np-arbeitsordner').value; })"
        self.assertEqual(self.tab.js(f"{setze}({json.dumps('F:' + chr(92) + 'Webshop' + chr(92))})"), "F:\\Webshop-Arbeit")
        self.assertEqual(self.tab.js(f"{setze}({json.dumps('F:' + chr(92) + 'Laden')})"), "F:\\Laden-Arbeit")   # folgt, solange unverändert
        self.tab.js("document.querySelector('#np-arbeitsordner').value = 'G:\\\\eigener'")
        self.assertEqual(self.tab.js(f"{setze}({json.dumps('F:' + chr(92) + 'Neu')})"), "G:\\eigener")              # eigene Wahl bleibt


if __name__ == "__main__":
    unittest.main()
