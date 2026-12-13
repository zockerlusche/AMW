"""A2989 (Marcel 13.12. 19:15: „überall steht Pause“): die Pause von Hand gilt nur im Projekt, in dem sie gesetzt ist. Eine Pause in
GlassWorld (pause.an, Ereignis pause_an) setzte zugleich die Pause des Wächters, und die gilt für den ganzen PC. Regel 20 hielt darum die
p-Starts aller Projekte an, und jede Seite zeigte „Pause“. Jetzt ist die Quelle das Ereignis des Projekts (pause.aktuell). Für den ganzen
PC gelten nur Ausfall (Regel 17), Fehlserie (Regel 9, unverändert) und Wartungsmodus. Eine Hand-Pause, die noch in der Datei des Wächters
steht, gilt nicht mehr für alle; die Pause im Projekt bleibt über ihr Ereignis."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import os
import tempfile
import unittest
from unittest import mock

from amw import arbeitspaket, db, kern, leitstand_statuszeile, paketliste, pause, ueberwachung, waechter


class Grund(unittest.TestCase):
    def setUp(self):
        self.ordner = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.ordner.cleanup)
        self.pfad = os.path.join(self.ordner.name, "amw.db")
        u = mock.patch.dict(os.environ, {"AMW_DB": self.pfad, "LOCALAPPDATA": os.path.join(self.ordner.name, "lad")})
        u.start()
        self.addCleanup(u.stop)
        os.environ.pop("AMW_AGENT", None)
        self.con = db.anlegen(self.pfad)
        self.addCleanup(self.con.close)
        self.a, self.aid_a = self.projekt("GlassWorld")
        self.b, self.aid_b = self.projekt("AMW")
        self.addCleanup(waechter._setzen, pause=None)

    def projekt(self, name):
        with db.schreiben(self.con):
            pid = db.einfuegen(self.con, "projekt", name=name, angelegt_utc=db.jetzt())
        kern.agent_neu(self.con, pid, f"TL{pid}", rolle="lead")
        kern.projekt_einstellen(self.con, pid, kern.ENTWICKLER, platz_wurzel=os.path.join(self.ordner.name, f"plaetze{pid}"), plaetze=1)
        aid = kern.aufgabe_neu(self.con, pid, f"TL{pid}", "Paket", f"TL{pid}")
        arbeitspaket.setzen(self.con, pid, f"TL{pid}", aid, art="p")
        with db.schreiben(self.con):
            self.con.execute("UPDATE aufgabe SET pruefbefehl = 'python -m unittest tests.test_x', dateibereich = 'web/hilfe/' WHERE id = ?",
                             (aid,))
        arbeitspaket.zustand_setzen(self.con, pid, f"TL{pid}", aid, "startklar")
        return pid, aid

    def regel(self, pid, aid):
        return waechter.pruefen(self.con, pid, aid, limit=10)["regel"]


class Start(Grund):
    def test_pause_in_a_haelt_nur_a(self):
        frei_b = self.regel(self.b, self.aid_b)
        pause.an(self.con, self.a, kern.ENTWICKLER, grund="Umbau")
        self.assertEqual(self.regel(self.a, self.aid_a), 20)
        self.assertEqual(self.regel(self.b, self.aid_b), frei_b)          # in B wie ohne Pause
        self.assertNotEqual(frei_b, 20)
        self.assertIsNone(waechter.zustand()["pause"])                    # nichts PC-weit

    def test_pause_aus_in_a_hebt_nur_a_auf(self):
        pause.an(self.con, self.a, kern.ENTWICKLER, grund="Umbau")
        pause.an(self.con, self.b, kern.ENTWICKLER, grund="Mittag")
        pause.aus(self.con, self.a, kern.ENTWICKLER)
        self.assertNotEqual(self.regel(self.a, self.aid_a), 20)
        self.assertEqual(self.regel(self.b, self.aid_b), 20)
        self.assertIsNotNone(pause.aktuell(self.con, self.b))

    def test_pause_aus_laesst_den_ausfall_stehen(self):
        """Ein Ausfall gilt für den PC – „Pause aus“ in einem Projekt hebt ihn nicht auf (das tut amw waechter weiter)."""
        pause.an(self.con, self.a, kern.ENTWICKLER, grund="Umbau")
        waechter.ausfall_an("anmeldung", "401")
        pause.aus(self.con, self.a, kern.ENTWICKLER)
        self.assertEqual(self.regel(self.b, self.aid_b), 17)
        self.assertEqual(self.regel(self.a, self.aid_a), 17)

    def test_fehlserie_bleibt_fuer_alle(self):
        waechter.fehlserie_pause(self.con, self.a)
        self.assertEqual(self.regel(self.b, self.aid_b), 9)

    def test_pause_mit_abgelaufenem_ende_haelt_nicht_mehr(self):
        pause.an(self.con, self.a, kern.ENTWICKLER, bis="2026-01-01T00:00:00Z", grund="kurz")
        self.assertNotEqual(self.regel(self.a, self.aid_a), 20)

    def test_alte_hand_pause_in_der_datei_gilt_nicht_mehr_fuer_alle(self):
        frei_b = self.regel(self.b, self.aid_b)
        waechter._setzen(pause={"seit": "2026-12-13T16:33:00Z", "grund": "Pause für alles: Tokens", "art": "hand"})
        self.assertIsNone(waechter.zustand()["pause"])
        self.assertEqual(self.regel(self.b, self.aid_b), frei_b)
        waechter._setzen(pause={"seit": "2026-12-12T05:00:00Z", "grund": "Pause für alles: Tokens verbraucht"})   # von vor A2855, ohne art
        self.assertIsNone(waechter.zustand()["pause"])
        waechter._setzen(pause={"seit": "2026-12-12T05:00:00Z", "grund": "zweimal hintereinander unklar oder abgebrochen – Pause bis 06:00"})
        self.assertIsNotNone(waechter.zustand()["pause"])                 # die Fehlserie bleibt

    def test_kein_pc_weiter_weg_fuer_die_hand_pause(self):
        import inspect
        self.assertNotIn("waechter.pause_an", inspect.getsource(pause))
        self.assertNotIn("waechter.pause_an", inspect.getsource(paketliste))
        self.assertNotIn("art", inspect.signature(waechter.pause_an).parameters)      # nur noch die Fehlserie setzt sie


class Alle(Grund):
    """Nachtrag 19:25 (Marcel über TL #48733): die Pause über alle Projekte gibt es nur ausdrücklich und nur für den Menschen – eigener
    Befehl (amw pause an --alle) und eigener Knopf. Agenten und Leads setzen nur die Pause ihres Projekts."""

    def test_nur_der_mensch(self):
        with self.assertRaises(kern.AmwFehler):
            pause.an_alle(self.con, f"TL{self.a}", grund="alle")
        with self.assertRaises(kern.AmwFehler):
            pause.aus_alle(self.con, f"TL{self.a}")
        self.assertIsNone(pause.aktuell(self.con, self.a))
        self.assertIsNone(pause.aktuell(self.con, self.b))

    def test_an_und_aus_in_allen_projekten_je_mit_eigenem_ereignis(self):
        pause.an(self.con, self.b, kern.ENTWICKLER, grund="Mittag")
        r = pause.an_alle(self.con, kern.ENTWICKLER, grund="Umzug")
        self.assertEqual((r["projekte"], r["schon"]), ([self.a], [self.b]))       # B pausiert schon und bleibt, wie es ist
        self.assertEqual((pause.aktuell(self.con, self.a) or {}).get("grund"), "Umzug")
        self.assertEqual((pause.aktuell(self.con, self.b) or {}).get("grund"), "Mittag")
        self.assertIsNone(waechter.zustand()["pause"])                           # kein PC-weiter Weg
        self.assertEqual((self.regel(self.a, self.aid_a), self.regel(self.b, self.aid_b)), (20, 20))
        self.assertEqual(pause.aus_alle(self.con, kern.ENTWICKLER)["projekte"], [self.a, self.b])
        self.assertIsNone(pause.aktuell(self.con, self.a))
        self.assertIsNone(pause.aktuell(self.con, self.b))

    def test_befehl_mit_alle(self):
        import contextlib
        import io
        from amw import cli
        from amw import rechte
        terminal = mock.patch.object(rechte, "aus_agenten_sitzung", return_value=False)     # der Mensch im eigenen Terminal
        terminal.start()
        self.addCleanup(terminal.stop)
        aus = io.StringIO()
        with contextlib.redirect_stdout(aus):
            cli.main(["pause", "an", "--alle", "--grund", "Umzug", "--projekt", "AMW", "--von", kern.ENTWICKLER])
        self.assertIn("Pause an in 2 Projekt", aus.getvalue())
        self.assertIsNotNone(pause.aktuell(self.con, self.a))
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertNotEqual(cli.main(["pause", "aus", "--alle", "--projekt", "AMW", "--von", f"TL{self.b}"]), 0)   # nicht der Lead
        self.assertIsNotNone(pause.aktuell(self.con, self.a))

    def test_knopf_in_allen_projekten(self):
        from amw import aktionen
        r = aktionen.ausfuehren(self.con, self.b, "/api/pause", {"an": True, "alle": True, "grund": "Umzug"})
        self.assertEqual(set(r["projekte"]), {self.a, self.b})
        aktionen.ausfuehren(self.con, self.b, "/api/pause", {"an": False})        # der Schalter hebt nur dieses Projekt auf
        self.assertIsNone(pause.aktuell(self.con, self.b))
        self.assertIsNotNone(pause.aktuell(self.con, self.a))

    def test_weiter_hebt_ausfall_und_fehlserie_auf(self):
        """TL #48773: der Schalter „Weiter“ hebt die Pause des PCs auf (waechter.weiter) – mit Ereignis waechter_weiter."""
        from amw import aktionen
        waechter.ausfall_an("anmeldung", "401")
        aktionen.ausfuehren(self.con, self.b, "/api/pause", {"weiter": True})
        self.assertIsNone(waechter.zustand()["pause"])
        self.assertTrue(self.con.execute("SELECT 1 FROM plan_ereignis WHERE projekt_id = ? AND art = 'waechter_weiter'", (self.b,)).fetchone())


class Anzeige(Grund):
    def test_b_zeigt_keine_pause(self):
        pause.an(self.con, self.a, kern.ENTWICKLER, bis="2099-01-01T00:00:00Z", grund="Umbau")
        self.assertEqual(leitstand_statuszeile.statuszeile(self.con, self.a)["zustand"], "pause")
        self.assertNotEqual(leitstand_statuszeile.statuszeile(self.con, self.b)["zustand"], "pause")
        self.assertTrue(paketliste.daten(self.con, self.a)["pause"])
        self.assertFalse(paketliste.daten(self.con, self.b)["pause"])
        self.assertEqual(ueberwachung.leerlauf_sperre(self.con, self.a), "Pause")
        self.assertIsNone(ueberwachung.leerlauf_sperre(self.con, self.b))
        self.assertIsNotNone(waechter.pause_fuer(self.con, self.a))
        self.assertIsNone(waechter.pause_fuer(self.con, self.b))

    def test_knopf_in_der_workbench_setzt_die_pause_des_projekts(self):
        z = paketliste.pause(self.con, self.a, True, "Umbau")
        self.assertTrue(z["pause"])
        self.assertIsNotNone(pause.aktuell(self.con, self.a))
        self.assertIsNone(pause.aktuell(self.con, self.b))
        self.assertIsNone(waechter.zustand()["pause"])
        self.assertNotEqual(self.regel(self.b, self.aid_b), 20)
        z = paketliste.pause(self.con, self.a, False)
        self.assertFalse(z["pause"])
        self.assertIsNone(pause.aktuell(self.con, self.a))

    def test_knopf_aus_hebt_eine_pc_pause_weiter_auf(self):
        """Ohne Pause im Projekt hebt „Pause aus“ wie bisher die Pause des Wächters auf (Fehlserie) – mit Ereignis waechter_weiter."""
        waechter.fehlserie_pause(self.con, self.a)
        paketliste.pause(self.con, self.b, False)
        self.assertIsNone(waechter.zustand()["pause"])

    def test_waechter_zustand_auf_der_kommandozeile(self):
        import contextlib
        import io
        from amw import cli
        pause.an(self.con, self.a, kern.ENTWICKLER, grund="Umbau")
        for pid, erwartet in ((self.a, "Pause: an"), (self.b, "Pause: aus")):
            name = self.con.execute("SELECT name FROM projekt WHERE id = ?", (pid,)).fetchone()[0]
            aus = io.StringIO()
            with contextlib.redirect_stdout(aus):
                cli.main(["waechter", "zustand", "--projekt", name, "--von", kern.ENTWICKLER])
            self.assertIn(erwartet, aus.getvalue())


if __name__ == "__main__":
    unittest.main()
