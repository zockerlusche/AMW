"""A2229 (D2179, B2907): Worauf wartet die AMW – je aktuellem Wartegrund des Disponenten art, seit und (falls bekannt) bis, nur Werte."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import datetime
import os
import tempfile
import unittest
from unittest import mock

from amw import arbeitspaket, db, kern, leitstand_warten, pause, waechter

JETZT = "2026-11-28T12:00:00Z"
RESET = datetime.datetime(2026, 11, 30, 8, 0, tzinfo=datetime.timezone.utc)
UNTER = {"wert": 20.0, "gemessen_utc": "2026-11-28T11:00:00Z", "reset_utc": RESET, "letzter_reset_utc": None}


class Warten(unittest.TestCase):
    def setUp(self):
        self.ordner = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.ordner.cleanup)
        pfad = os.path.join(self.ordner.name, "amw.db")
        u = mock.patch.dict(os.environ, {"AMW_DB": pfad, "LOCALAPPDATA": os.path.join(self.ordner.name, "lad")})
        u.start()
        self.addCleanup(u.stop)
        self.con = db.anlegen(pfad)
        self.addCleanup(self.con.close)
        with db.schreiben(self.con):
            self.pid = db.einfuegen(self.con, "projekt", name="P", angelegt_utc=db.jetzt())
        kern.agent_neu(self.con, self.pid, "TL", rolle="lead")
        kern.agent_neu(self.con, self.pid, "CC1")
        kern.projekt_einstellen(self.con, self.pid, kern.ENTWICKLER, platz_wurzel=os.path.join(self.ordner.name, "plaetze"), plaetze=1)

    def paket(self, bereiche="web/x/", zustand="startklar", zeit="2026-11-28T09:00:00Z", **felder):
        aid = kern.aufgabe_neu(self.con, self.pid, "TL", "Paket", "TL")
        with db.schreiben(self.con):
            self.con.execute("UPDATE aufgabe SET pruefbefehl = 'python -m unittest tests.test_x', dateibereich = ? WHERE id = ?",
                             (bereiche, aid))
        arbeitspaket.setzen(self.con, self.pid, "TL", aid, art="p", **felder)
        with db.schreiben(self.con):                                 # Zustand direkt: hier zählt nur der Stand, nicht der Weg
            self.con.execute("UPDATE paket SET zustand = ?, zustand_utc = ? WHERE aufgabe_id = ?", (zustand, zeit, aid))
        return aid

    def daten(self, lage=UNTER):
        return leitstand_warten.daten(self.con, self.pid, jetzt=JETZT, lage=lage)

    def arten(self, d=None):
        return [g["art"] for g in (d or self.daten())["gruende"]]

    def test_nichts_wartet(self):
        self.assertEqual(self.daten(), {"aktiv": True, "gruende": []})

    def test_ohne_plaetze_nicht_aktiv(self):
        kern.projekt_einstellen(self.con, self.pid, kern.ENTWICKLER, plaetze=0)
        self.assertFalse(self.daten()["aktiv"])

    def test_pause_mit_seit_und_bis(self):
        pause.an(self.con, self.pid, kern.ENTWICKLER, bis="2026-11-28T15:00:00Z", grund="Mittag")
        g = self.daten()["gruende"]
        self.assertEqual([x["art"] for x in g], ["pause"])          # die Wächter-Pause ist dieselbe – nicht doppelt
        self.assertEqual(g[0]["bis"], "2026-11-28T15:00:00Z")
        self.assertTrue(g[0]["seit"])
        self.assertIsNone(g[0]["aid"])

    def test_pause_mit_abgelaufenem_ende_zaehlt_nicht(self):
        pause.an(self.con, self.pid, kern.ENTWICKLER, bis="2026-11-28T11:00:00Z")
        self.assertNotIn("pause", self.arten())

    def test_fehlserie_und_wartung(self):
        waechter.pause_an("zweimal hintereinander unklar oder abgebrochen")
        waechter.wartung_an("Auslieferung der AMW")
        g = {x["art"]: x for x in self.daten()["gruende"]}
        self.assertEqual(set(g), {"fehlserie", "wartung"})
        self.assertTrue(g["fehlserie"]["seit"] and g["wartung"]["seit"])
        self.assertIsNone(g["wartung"]["bis"])

    def test_wochenlimit_an_der_grenze_bis_reset(self):
        lage = dict(UNTER, wert=97.0)
        g = self.daten(lage)["gruende"]
        self.assertEqual([x["art"] for x in g], ["wochenlimit"])
        self.assertEqual(g[0]["seit"], "2026-11-28T11:00:00Z")      # ohne Halt und Protokoll: seit der Messung
        self.assertEqual(g[0]["bis"], "2026-11-30T08:00:00Z")

    def test_wochenlimit_halt_seit_dem_halt(self):
        with db.schreiben(self.con):
            db.einfuegen(self.con, "sperre", projekt_id=self.pid, art="halt", gilt_fuer="CC1", von="AMW",
                         text="Wochenlimit bei 96 % (Schwelle 95 %)", seit_utc="2026-11-28T10:30:00Z")
        g = self.daten()["gruende"]                                  # Messung schon darunter, der Halt steht noch
        self.assertEqual([(x["art"], x["seit"]) for x in g], [("wochenlimit", "2026-11-28T10:30:00Z")])

    def test_wochenlimit_ueberholt_nach_dem_reset(self):
        lage = {"wert": 99.0, "gemessen_utc": "2026-11-27T10:00:00Z", "reset_utc": None,
                "angekuendigt_utc": "2026-11-28T08:00:00Z", "letzter_reset_utc": None}
        self.assertEqual(self.arten(self.daten(lage)), [])

    def test_a2419_schalter_aus_ist_kein_wartegrund(self):
        """A2419 (B2985): der Projekt-Schalter sperrt nichts mehr (Regel 12 entfällt) – also auch kein Wartegrund
        „headless_gesperrt“ im Leitstand, bei aus wie bei probe."""
        self.paket()
        for wert in ("aus", "probe"):
            with db.schreiben(self.con):
                self.con.execute("UPDATE projekt SET einstellungen = json_set(einstellungen, '$.schalter', ?) WHERE id = ?", (wert, self.pid))
            self.assertEqual([x for x in self.daten()["gruende"] if x["art"] == "headless_gesperrt"], [], wert)

    def test_version_noch_nicht_geprueft(self):
        with mock.patch.dict(os.environ, {"AMW_CLAUDE_VERSION": "9.9.9"}):
            g = [x for x in self.daten()["gruende"] if x["art"] == "version"]
        self.assertEqual(len(g), 1)
        self.assertEqual(g[0]["bezug"], "9.9.9")

    def test_wartet_auf_vorgaenger(self):
        vor = self.paket(bereiche="web/a/", zustand="entwurf")
        nach = self.paket(bereiche="web/b/")
        with db.schreiben(self.con):
            db.einfuegen(self.con, "abhaengigkeit", vor=vor, nach=nach, geaendert_utc="2026-11-28T10:00:00Z")
        g = self.daten()["gruende"]
        self.assertEqual(g, [{"art": "wartet_paket", "seit": "2026-11-28T10:00:00Z", "bis": None, "bezug": f"A{vor}", "aid": nach}])

    def test_wartet_auf_paket_mit_gleichen_bereichen_und_platz(self):
        laeuft = self.paket(bereiche="web/a/", zustand="laeuft", zeit="2026-11-28T11:15:00Z")
        wartet = self.paket(bereiche="web/a/datei.py", zeit="2026-11-28T08:00:00Z")
        g = self.daten()["gruende"]
        self.assertEqual([(x["art"], x["bezug"], x["aid"], x["seit"]) for x in g],
                         [("platz", f"A{laeuft}", None, "2026-11-28T11:15:00Z"),
                          ("wartet_paket", f"A{laeuft}", wartet, "2026-11-28T11:15:00Z")])

    def test_nie_gleichzeitig_einmal(self):
        kern.projekt_einstellen(self.con, self.pid, kern.ENTWICKLER, plaetze=2)
        laeuft = self.paket(bereiche="web/a/", zustand="laeuft", zeit="2026-11-28T11:00:00Z")
        wartet = self.paket(bereiche="web/b/", nie_gleichzeitig=f"A{laeuft}")
        g = self.daten()["gruende"]
        self.assertEqual([(x["art"], x["bezug"], x["aid"]) for x in g], [("wartet_paket", f"A{laeuft}", wartet)])

    def test_keine_konzeptaenderung_mehr(self):
        """A2950: den Grund „angehalten bis zum Ja zu einer Konzeptänderung“ (Delta-Weg) gibt es nicht mehr – ein alter Wartegrund
        dieser Form ist ein gewöhnlicher Monitor-Grund und erzeugt keinen eigenen Leitstand-Grund."""
        aid = self.paket()
        with db.schreiben(self.con):
            db.einfuegen(self.con, "wartegrund", projekt_id=self.pid, aufgabe_id=aid, art="monitor", bezug="das Ja zur Änderung TH7",
                         angelegt_utc="2026-11-28T10:00:00Z", angelegt_von="AMW")
        self.assertNotIn("konzeptaenderung", leitstand_warten.ARTEN)
        self.assertEqual([g for g in self.daten()["gruende"] if g["aid"] == aid and g["art"] == "konzeptaenderung"], [])

    def test_nur_werte_bekannte_arten(self):
        pause.an(self.con, self.pid, kern.ENTWICKLER)
        self.paket(bereiche="web/a/", zustand="laeuft")
        self.paket(bereiche="web/a/")
        for g in self.daten(dict(UNTER, wert=99.0))["gruende"]:
            self.assertIn(g["art"], leitstand_warten.ARTEN)
            self.assertEqual(set(g), {"art", "seit", "bis", "bezug", "aid"})
            self.assertRegex(g["seit"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")


if __name__ == "__main__":
    unittest.main()
