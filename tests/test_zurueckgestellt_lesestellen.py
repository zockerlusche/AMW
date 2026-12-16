"""A2949 (TH200 J1): Seit der Sollwert gilt, kann bogen.status „zurueckgestellt“ sein (Entscheidung oder Parken). Je Lesestelle ist
entschieden, ob ein zurückgestellter Meilenstein dort als offen zählt:
- zählt (Federführung, Verschieben, Zuordnen neuer Aufgaben, „Für dich“ unter „Geparkt“, Projekt nicht „erreicht“),
- zählt nicht (Planer, Automatik, Abschluss, Prognose, Disponent – dort ruht die Arbeit)."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import contextlib
import io

from amw import cli, db, fuer_dich, kern, parken, planansicht, planautomatik, planung, projektzustand
from tests import gleich_schalter
from tests.test_leitstand_daten import Grund


class Lage(Grund):
    def bid(self, titel="Kern", **kw):
        return planung.bogen_neu(self.con, self.pid, "TL", titel, ziel="Z", abnahme="Vorführung", **kw)

    def zurueck(self, bid, grund="bis nach M17"):
        parken.bogen_parken(self.con, self.pid, "TL", bid, grund)
        self.assertEqual(planung.bogen_zeile(self.con, self.pid, bid)["status"], "zurueckgestellt")


class ZaehltAlsOffen(Lage):
    def test_federfuehrung(self):
        bid = self.bid()
        kern.federfuehrung_setzen(self.con, self.pid, "TL", "bogen", bid, "CC1")
        self.zurueck(bid)
        self.assertEqual([b["id"] for b in kern.fuehrt(self.con, self.pid, "CC1")[0]], [bid])

    def test_verschieben(self):
        a, b = self.bid("Erst"), self.bid("Dann")
        self.zurueck(b)
        planansicht.verschieben(self.con, self.pid, "TL", a, "spaeter")
        nr = {x: planung.bogen_zeile(self.con, self.pid, x)["nr"] for x in (a, b)}
        self.assertGreater(nr[a], nr[b])
        planansicht.verschieben(self.con, self.pid, "TL", b, "spaeter")                  # auch der zurückgestellte selbst
        nr = {x: planung.bogen_zeile(self.con, self.pid, x)["nr"] for x in (a, b)}
        self.assertGreater(nr[b], nr[a])

    def test_zuordnen_neuer_aufgaben_nennt_ihn(self):
        bid = self.bid()
        self.zurueck(bid)
        nr = planung.bogen_zeile(self.con, self.pid, bid)["nr"]
        aus = io.StringIO()
        with contextlib.redirect_stdout(aus), contextlib.redirect_stderr(aus):
            rc = cli.main(["aufgabe", "neu", "--titel", "Knopf", "--von", "TL"])
        self.assertNotEqual(rc, 0)
        self.assertRegex(aus.getvalue(), rf"--bogen M{nr} .*\(zurueckgestellt\)")

    def test_fuer_dich_unter_geparkt(self):
        bid = self.bid()
        planung.schritt_setzen(self.con, self.pid, "TL", titel="Plan 1", bogen_id=bid, agent="TL")
        self.zurueck(bid, "erst nach dem Umbau")
        fd = fuer_dich.sammeln(self.con, self.pid)
        m = "M" + str(planung.bogen_zeile(self.con, self.pid, bid)["nr"])
        g = {e["id"]: e for e in fd["geparkt"]}
        self.assertEqual(g[m]["geparkt"]["grund"], "erst nach dem Umbau")
        self.assertNotIn(m, [e["id"] for e in fd["eintraege"]])

    def test_projekt_nicht_erreicht(self):
        fertig = self.bid("Fertig")
        planung.bogen_status(self.con, self.pid, kern.ENTWICKLER, fertig, "fertig", erzwingen=True)
        self.assertEqual(projektzustand.zustand(self.con, self.pid)["art"], "erreicht")
        self.zurueck(self.bid("Später"))
        self.assertNotEqual(projektzustand.zustand(self.con, self.pid)["art"], "erreicht")


class ZaehltNicht(Lage):
    def test_prognose_ohne_seine_pakete(self):
        bid = self.bid()
        planung.bogen_status(self.con, self.pid, "TL", bid, "aktiv")
        aid = self.paket("läuft", bogen=bid)
        self.assertIn(bid, planung.prognose(self.con, self.pid, laeufe=10)["boegen"])
        self.zurueck(bid)
        self.assertNotIn(bid, planung.prognose(self.con, self.pid, laeufe=10)["boegen"])
        self.assertTrue(aid)

    def test_automatik_schliesst_ihn_nicht(self):
        bid = self.bid()
        aid = self.paket("fertig", bogen=bid)
        self.setzen(aid, status="fertig", begonnen_utc=db.jetzt(), fertig_utc=db.jetzt(), beleg="abc1234")
        self.zurueck(bid)
        gleich_schalter.setzen(self.con, self.pid, meilenstein_fertig='automatisch')
        kern.projekt_einstellen(self.con, self.pid, 'TL', plan_automatik='an')
        with contextlib.redirect_stdout(io.StringIO()):
            planautomatik.meilenstein_projekt(self.con, self.pid)
        self.assertEqual(planung.bogen_zeile(self.con, self.pid, bid)["status"], "zurueckgestellt")


if __name__ == "__main__":
    import unittest
    unittest.main()
