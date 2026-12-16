"""Projekt-Assistent Schritte 6, 7 und 9 (A2205): Regeln, Freigaben, Schalter, Rang/Kosten, Benutzer und Rechte."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import json
import os
import tempfile
import unittest
from unittest import mock

from amw import db, einstellungen, kern, planer, regelwerk
from amw import projekt_assistent_regeln as par
from amw.projekt_assistent import GEPRUEFT, OFFEN, UEBERSPRUNGEN, ProjektAssistent

M = kern.ENTWICKLER


class Basis(unittest.TestCase):
    def setUp(self):
        self.ordner = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.ordner.cleanup)
        lokal = os.path.join(self.ordner.name, "lokal")
        os.makedirs(os.path.join(lokal, "amw"))
        p = mock.patch.dict(os.environ, {"LOCALAPPDATA": lokal, "AMW_DB": os.path.join(self.ordner.name, "t.db")})
        p.start()
        self.addCleanup(p.stop)
        self.con = db.anlegen(os.path.join(self.ordner.name, "t.db"))
        self.addCleanup(lambda: self.con.close())
        with db.schreiben(self.con):
            self.pid = db.einfuegen(self.con, "projekt", name="Demo", angelegt_utc=db.jetzt(),
                                    einstellungen=kern.neue_projekt_einstellungen())
            self.anderes = db.einfuegen(self.con, "projekt", name="Anderes", angelegt_utc=db.jetzt())
        kern.agent_neu(self.con, self.pid, "TL", rolle="lead")
        kern.agent_neu(self.con, self.pid, "CC1")

    def einstellung(self, k):
        return json.loads(self.con.execute("SELECT einstellungen FROM projekt WHERE id = ?", (self.pid,)).fetchone()[0] or "{}").get(k)


class Vorgaben(unittest.TestCase):
    def test_vorgaben_nur_aus_kern(self):
        v = par.vorgaben_neu()
        for k, wert in json.loads(kern.neue_projekt_einstellungen()).items():   # A3021: nur noch Anlegewerte
            self.assertEqual(v[k], wert)
        for k in par.FREIGABEN:
            self.assertEqual(v[k], kern.PROJEKT_WAHL[k][0])
        self.assertNotIn("thema_freigabe", par.FREIGABEN)                    # A3021: Regel statt Wahl
        with mock.patch.object(kern, "neue_projekt_einstellungen", lambda: json.dumps({"takt_min": 7})):   # nichts doppelt: folgt kern
            self.assertEqual(par.vorgaben_neu()["takt_min"], 7)
        self.assertIn("sicherung_ziel", par.NUR_MENSCH)


class Schritt6(Basis):
    def test_regelwerk_uebernehmen_und_nachziehen(self):
        self.assertEqual(par.regeln_stand(self.con, self.pid)["regelwerk"]["uebernommen"], 0)
        self.assertTrue(par.regeln_pruefen(self.con, self.pid))
        with self.assertRaises(kern.AmwFehler):
            par.regelwerk_uebernehmen(self.con, self.pid, "CC1")
        n = par.regelwerk_uebernehmen(self.con, self.pid, "TL", auswahl=["G1", "G2"])
        self.assertEqual(n, ["G1", "G2"])
        self.assertEqual(par.regeln_pruefen(self.con, self.pid), [])
        rest = par.regelwerk_uebernehmen(self.con, self.pid, "TL")            # Rest einzeln nachziehen
        self.assertEqual(rest, regelwerk.vorgabe()[2:])   # A2564: aus der Vorlage – eine neue Grundregel macht nichts rot
        s = par.regeln_stand(self.con, self.pid)
        self.assertEqual(s["regelwerk"], {"uebernommen": len(regelwerk.vorgabe()), "fehlen": []})
        self.assertEqual(regelwerk.alle_fehlenden(self.con, self.pid), [])
        self.assertEqual(par.regelwerk_uebernehmen(self.con, self.pid, "TL"), [])

    def test_freigaben_nur_der_mensch(self):
        for von in ("TL", "CC1"):
            with self.assertRaises(kern.AmwFehler):
                par.freigaben_setzen(self.con, self.pid, von, grobplan_freigabe="co+lead")
        self.assertIsNone(self.einstellung("grobplan_freigabe"))
        f = par.freigaben_setzen(self.con, self.pid, M, grobplan_freigabe="co+lead", abschluss_freigabe="co+lead")
        self.assertEqual(f["grobplan_freigabe"], "co+lead")
        self.assertEqual(f["feinplan_freigabe"], "mensch")
        self.assertEqual(par.regeln_stand(self.con, self.pid)["freigaben"], f)
        with self.assertRaises(kern.AmwFehler):
            par.freigaben_setzen(self.con, self.pid, M, verteilen="aus")      # gehört nicht hierher
        with self.assertRaises(kern.AmwFehler):
            par.freigaben_setzen(self.con, self.pid, M, feinplan_freigabe="irgendwer")

    def test_schalter_ueber_vorhandene_befehle(self):
        with self.assertRaises(kern.AmwFehler):
            par.schalter_stellen(self.con, self.pid, "TL", "aus")             # nur der Mensch
        self.assertEqual(par.schalter_stellen(self.con, self.pid, M, "aus"), "aus")
        with self.assertRaises(kern.AmwFehler):
            par.schalter_stellen(self.con, self.pid, M, "an")                 # erst nach bestandener Probe
        with self.assertRaises(kern.AmwFehler):
            par.schalter_stellen(self.con, self.pid, M, "halb")
        with mock.patch("amw.schalter.probe", return_value={"stufe": "probe"}) as probe:
            self.assertEqual(par.schalter_stellen(self.con, self.pid, "TL", "probe"), "probe")
        probe.assert_called_once_with(self.con, self.pid, "TL")
        r = par.regeln_stand(self.con, self.pid)                              # A2430 (B2985): kein Schalter-Schritt mehr
        self.assertEqual(([b for b in r["befehle"] if "schalter" in b], "schalter" in r), ([], False))


class Schritt7(Basis):
    def test_stand_mit_vorgaben(self):
        s = par.rang_kosten_stand(self.con, self.pid)
        self.assertIsNone(s["rang"])
        self.assertEqual(s["vorrang"], "normal")
        self.assertIsNone(s["lauf_fenster"])
        self.assertEqual(s["plaetze"], 0)
        self.assertEqual(s["planer_tagesgrenze_usd"], planer.TAGESGRENZE_USD)

    def test_fenster_und_wochenlimit_lead_darf(self):
        s = par.rang_kosten_setzen(self.con, self.pid, "TL", lauf_fenster="18-07", limit_halt=80)
        self.assertEqual((s["lauf_fenster"], s["limit_halt"]), ("18:00-07:00", 80))
        with self.assertRaises(kern.AmwFehler):
            par.rang_kosten_setzen(self.con, self.pid, "CC1", limit_halt=70)
        with self.assertRaises(kern.AmwFehler):
            par.rang_kosten_setzen(self.con, self.pid, "TL", limit_halt=150)
        with self.assertRaises(kern.AmwFehler):
            par.rang_kosten_setzen(self.con, self.pid, "TL", verteilen="aus")

    def test_ressourcen_nur_der_mensch(self):
        with self.assertRaises(kern.AmwFehler):
            par.rang_kosten_setzen(self.con, self.pid, "TL", plaetze=2)
        self.assertEqual(par.rang_kosten_setzen(self.con, self.pid, M, plaetze=2)["plaetze"], 2)

    def test_tagesgrenze_erhoehen_nur_der_mensch(self):
        self.assertEqual(par.rang_kosten_setzen(self.con, self.pid, "TL", planer_tagesgrenze_usd="2,5")["planer_tagesgrenze_usd"], 2.5)
        for hoeher in ("4", "", "0"):                                       # 0 = keine Grenze, leer = Vorgabe 5 – beides höher
            with self.assertRaises(kern.AmwFehler):
                par.rang_kosten_setzen(self.con, self.pid, "TL", planer_tagesgrenze_usd=hoeher)
        self.assertEqual(self.einstellung("planer_tagesgrenze_usd"), 2.5)
        self.assertEqual(par.rang_kosten_setzen(self.con, self.pid, M, planer_tagesgrenze_usd=20)["planer_tagesgrenze_usd"], 20)
        self.assertEqual(par.rang_kosten_setzen(self.con, self.pid, "TL", planer_tagesgrenze_usd=10)["planer_tagesgrenze_usd"], 10)

    def test_rang_und_vorrang_nur_der_mensch(self):
        with self.assertRaises(kern.AmwFehler):
            par.rang_kosten_setzen(self.con, self.pid, "TL", rang=1)
        einstellungen.speichern({"projekt_rang": ["Anderes"]})
        s = par.rang_kosten_setzen(self.con, self.pid, M, rang=1, vorrang="hoch")
        self.assertEqual((s["rang"], s["rang_liste"], s["vorrang"]), (1, ["Demo", "Anderes"], "hoch"))
        s = par.rang_kosten_setzen(self.con, self.pid, M, rang=9)
        self.assertEqual((s["rang"], s["rang_liste"]), (2, ["Anderes", "Demo"]))
        with self.assertRaises(kern.AmwFehler):
            par.rang_kosten_setzen(self.con, self.pid, M, rang=0)
        with self.assertRaises(kern.AmwFehler):
            par.rang_kosten_setzen(self.con, self.pid, M, vorrang="ganz oben")


class Schritt9UndAssistent(Basis):
    def test_benutzer_ohne_online_offen_spaeter(self):
        b = par.benutzer_rechte_stand(self.con, self.pid)
        self.assertEqual((b["zustand"], b["benutzer"]), (par.OFFEN_SPAETER, 0))
        self.assertIn("TH150", b["hinweis"])
        with db.schreiben(self.con):
            bid = db.einfuegen(self.con, "benutzer", name="anna", rolle="leser", angelegt_utc=db.jetzt(), angelegt_von=M)
            self.con.execute("INSERT INTO benutzer_projekt (benutzer_id, projekt_id) VALUES (?, ?)", (bid, self.pid))
        self.assertEqual(par.benutzer_rechte_stand(self.con, self.pid)["zustand"], "da")
        self.assertEqual(par.benutzer_rechte_stand(self.con, self.pid, online=False)["zustand"], par.OFFEN_SPAETER)

    def test_in_den_assistenten(self):
        a = ProjektAssistent()
        st = par.uebernehmen(a, self.con, self.pid)
        self.assertEqual(st, {"regeln": OFFEN, "rang_kosten": GEPRUEFT, "benutzer_rechte": UEBERSPRUNGEN})
        self.assertEqual(a.eingaben["benutzer_rechte"]["zustand"], par.OFFEN_SPAETER)
        par.regelwerk_uebernehmen(self.con, self.pid, "TL")
        self.assertEqual(par.uebernehmen(a, self.con, self.pid)["regeln"], GEPRUEFT)
        with tempfile.TemporaryDirectory() as d:                           # Zustandsdatei bleibt speicherbar (JSON)
            pfad = os.path.join(d, "assistent.json")
            a.speichern(pfad)
            b = ProjektAssistent.laden(pfad)
        self.assertEqual(b.eingaben["rang_kosten"]["planer_tagesgrenze_usd"], planer.TAGESGRENZE_USD)
        self.assertEqual(b.status["benutzer_rechte"], UEBERSPRUNGEN)


if __name__ == "__main__":
    unittest.main()
