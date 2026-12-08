"""Abschluss-Gesamttest ohne Tageslauf (Paket 2715, TL #43736: L7219 belegte ab 19:45 den Rechner, vier Kurztests warteten).
(1) Die Abschlussprüfung eines Meilensteins nutzt den letzten Nacht-Volltest auf main, wenn er grün ist und alle Pakete des Meilensteins
enthält (lief nach dem letzten fertigen Paket) – kein eigener Gesamtlauf. (2) Sonst wartet sie auf den nächsten Nacht-Volltest, die Zeile
sagt „Gesamttest kommt mit dem Nacht-Volltest“. (3) Tagsüber startet kein schwerer Gesamtlauf der Abschlussprüfung – auch nicht über
„Prüfung starten“ bzw. Vorlegen (erneut)."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import json
from unittest import mock

from amw import abschluss, abschlusslage, betrieb, db, freigabereif, nachtlauf
from tests import test_a2082_abschlusslage

SHA = "a" * 40


class NachtVolltest(test_a2082_abschlusslage.Grund):
    def setUp(self):
        super().setUp()
        self.gestartet = []
        for ziel, name, wert in ((abschluss, "STARTER", lambda pid, bid, eid: self.gestartet.append(eid) or 4711),
                                 (nachtlauf, "an", lambda con, pid: True),
                                 (freigabereif, "_gesamtlauf_befehl", lambda con, pid, amw: "python -X utf8 -m amw.testlauf"),
                                 (abschluss.kern, "projekt_ordner", lambda con, pid: self.ordner_name()),
                                 (abschluss, "_vorhandener", lambda *a: None)):       # kein Lauf auf genau dem ausgelieferten Stand
            p = mock.patch.object(ziel, name, wert)
            p.start()
            self.addCleanup(p.stop)
        with db.schreiben(self.con):                                          # alle Pakete des Meilensteins am 08.12. 12:00 fertig
            self.con.execute("UPDATE aufgabe SET status = 'fertig', beleg = coalesce(beleg, 'abc1234'), fertig_utc = ? WHERE bogen_id = ?",
                             ("2026-12-08T12:00:00Z", self.m))

    def ordner_name(self):
        return self.ordner.name if hasattr(self, "ordner") else "."

    def nacht(self, zeit, rc=0, lauf=5832):
        with db.schreiben(self.con):
            db.einfuegen(self.con, "plan_ereignis", projekt_id=self.pid, zeit_utc=zeit, von="AMW", art=nachtlauf.ART,
                         text=json.dumps({"datum": zeit[:10], "sha": SHA, "lauf": lauf, "rc": rc}))

    def bereit(self, erneut=False):
        return abschluss.vor_bereit(self.con, self.pid, self.b(), self.jetzt(), erneut=erneut)

    def test_gruener_nacht_volltest_mit_allen_paketen_genuegt(self):
        self.nacht("2026-12-09T01:00:00Z")
        self.assertEqual(self.bereit(), "pruefung")
        with mock.patch.object(betrieb, "lauf_start", side_effect=AssertionError("kein eigener Gesamtlauf")):
            t = abschluss.gesamttest(self.con, self.pid, self.b())
        self.assertEqual((t["lauf"], t["rc"]), (5832, 0))
        self.assertIn("Nacht-Volltest", t["ende"])

    def test_nacht_volltest_vor_dem_letzten_paket_zaehlt_nicht(self):
        self.nacht("2026-12-08T01:00:00Z")
        self.assertEqual(self.bereit(), "nacht")
        self.assertEqual(self.gestartet, [])

    def test_roter_letzter_nacht_volltest_zaehlt_nicht(self):
        self.nacht("2026-12-09T01:00:00Z", rc=1)
        self.assertEqual(self.bereit(), "nacht")

    def test_auch_von_hand_tagsueber_kein_gesamtlauf(self):
        self.assertEqual(self.bereit(erneut=True), "nacht")
        self.assertEqual(self.gestartet, [])

    def test_zeile_sagt_gesamttest_kommt_mit_dem_nacht_volltest(self):
        self.assertEqual(abschlusslage.TEXT.get("nacht"), "Gesamttest kommt mit dem Nacht-Volltest")
        with mock.patch("amw.planautomatik.bereit_zur_abnahme", return_value=True), \
                mock.patch.object(abschlusslage, "auslieferung", return_value=[]):
            self.assertEqual(self.lage(), "nacht")
