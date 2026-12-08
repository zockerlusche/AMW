"""A2468 (Umbau B3010, aus A2467 abgetrennt): (3) Klick-Test der Nacht raus – der Nacht-Volltest auf main rechnet alles; (4) „Lead
liest“ nur noch bei echten Gründen (weg: oberflaeche, Prüfstufe hoch, pruefung); (12) Prüfung C nutzt den Kurztest; (14) Meilenstein-
Gesamttest nicht tagsüber; (15) Lead zieht einen gemerkten Lauf vor → der vorgezogene wird der wartende. Test zuerst je Punkt."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import json
import unittest
from unittest import mock

from amw import betrieb, buendel_auslieferung, buendel_zusammensetzen, db, kern, pruefstufe, riskant
from tests.test_rechner_schlange import Grund


def diff(*dateien, plus=()):
    """riskant.aus_git-Ersatz: geänderte Dateien, hinzugefügte Zeilen [(Pfad, Zeile)]."""
    return {"geaendert": list(dateien), "plus": list(plus), "minus": [], "geloescht": [], "lesen": lambda p: ""}


class LeadLiestNurEchteGruende(Grund):
    """(4) D3038 Zeilen 8/9: „Lead liest“ traf 38 von 39 Paketen. Weg: oberflaeche, Prüfstufe hoch, pruefung. Bleiben: schema, g12
    (Löschen, Kosten, Außenwirkung), aussen, server, claude_p, der Rest von schutz, lead_liest, auffaellig, tests_geschwaecht."""

    def setUp(self):
        super().setUp()
        self.aid = kern.aufgabe_neu(self.con, self.p["Eins"], "Chef", "Paket", agent="A")

    def regeln(self, d, hoch=False):
        with mock.patch.object(pruefstufe, "einstufen", lambda g, m: ("hoch", g[:1]) if hoch else ("niedrig", [])):
            return {r for r, _ in riskant.einordnen(self.con, self.p["Eins"], self.aid, d)}

    def test_oberflaeche_pruefstufe_hoch_und_pruefung_zaehlen_nicht(self):
        self.assertEqual(self.regeln(diff("web/inc/seite.html", "amw/workbench/skript/13-betrieb.js", "doc/hilfe/dienst.md")), set())
        self.assertEqual(self.regeln(diff("amw/kern.py"), hoch=True), set())   # nur Prüfstufe hoch, nicht gesperrt
        self.assertEqual(self.regeln(diff("amw/testlauf.py", "amw/stil.py", "amw/freigabereif.py")), set())   # Prüfung selbst, nicht gesperrt
        self.assertEqual(self.regeln(diff("amw/buendel_auslieferung.py", "amw/cli.py", "amw/abnahme.py")), set())   # TL #41223: gesperrt allein nicht

    def test_echte_gruende_bleiben(self):
        self.assertIn("schema", self.regeln(diff("amw/schema.sql")))
        self.assertIn("server", self.regeln(diff("web/api.php")))
        self.assertIn("g12", self.regeln(diff("amw/x.py", plus=[("amw/x.py", "    os.remove(pfad)")])))
        self.assertIn("g12", self.regeln(diff("amw/push_handy.py")))

    def test_version_genannt(self):
        self.assertIn("v5", riskant.beleg([]))


class FixOkVomLead(Grund):
    """(4) D3038 Zeile 12: der Lead darf ein Fix-OK geben – für Pakete ohne „Lead liest“; mit „Lead liest“ nur der Mensch."""

    def setUp(self):
        super().setUp()
        self.aid = kern.aufgabe_neu(self.con, self.p["Eins"], "Chef", "Paket", agent="A")
        k = mock.patch.object(buendel_zusammensetzen, "kandidaten", lambda con, pid: [{"id": self.aid}])
        k.start()
        self.addCleanup(k.stop)

    def fix(self):
        return self.con.execute("SELECT von FROM plan_ereignis WHERE aufgabe_id = ? AND art = ?",
                                (self.aid, buendel_auslieferung.FIX)).fetchall()

    def test_lead_ohne_lead_liest(self):
        buendel_auslieferung.fix_freigeben(self.con, self.p["Eins"], "Chef", self.aid)
        self.assertEqual([r[0] for r in self.fix()], ["Chef"])

    def test_lead_liest_nur_der_mensch(self):
        with db.schreiben(self.con):
            db.einfuegen(self.con, "plan_ereignis", projekt_id=self.p["Eins"], zeit_utc=db.jetzt(), von="AMW", art=riskant.LEAD_LIEST,
                         aufgabe_id=self.aid, text=json.dumps({"an": True}))
        with self.assertRaises(kern.AmwFehler):
            buendel_auslieferung.fix_freigeben(self.con, self.p["Eins"], "Chef", self.aid)
        buendel_auslieferung.fix_freigeben(self.con, self.p["Eins"], kern.ENTWICKLER, self.aid)
        self.assertEqual(len(self.fix()), 1)

    def test_cli_lead(self):
        import contextlib
        import io
        import os
        pfad = self.con.execute("PRAGMA database_list").fetchone()[2]
        with mock.patch.dict(os.environ, {"AMW_DB": pfad}), contextlib.redirect_stdout(io.StringIO()):
            from amw import cli
            rc = cli.main(["freigabe", "fix", f"A{self.aid}", "--von", "Chef", "--projekt", "Eins"])
        self.assertEqual(rc, 0)
        self.assertEqual([r[0] for r in self.fix()], ["Chef"])

    def test_kein_agent(self):
        with self.assertRaises(kern.AmwFehler):
            buendel_auslieferung.fix_freigeben(self.con, self.p["Eins"], "A", self.aid)


class VorziehenGemerkt(Grund):
    """(15) A2451 merkt je Agent und Spur alle schweren Läufe bis auf den ältesten. Zieht der Lead einen gemerkten vor, wartet ER –
    die anderen sind hinter ihm gemerkt (vorher blieb der vorgezogene gemerkt und rückte nicht vor)."""

    def setUp(self):
        super().setUp()
        self.start("Eins", "C", "belegt die CPU-Spur", schwer=True)               # cpu_laeufe = 1: alles Weitere wartet

    def test_vorgezogener_wird_der_wartende(self):
        a, b, c = (self.start("Eins", "A", f"Lauf {i}", schwer=True) for i in range(3))
        self.assertEqual(betrieb.gemerkte(self.con), {b: a, c: a})
        betrieb.lauf_vorziehen(self.con, self.p["Eins"], "Chef", c)
        self.assertEqual(betrieb.gemerkte(self.con), {a: c, b: c})
        self.assertEqual(self.reihenfolge(), [c])
        grund = betrieb.wartegrund(self.con, self.p["Eins"], betrieb.lauf_zeile(self.con, self.p["Eins"], a))
        self.assertIn(f"gemerkt hinter L{c}", grund)
        d = self.start("Eins", "A", "danach angemeldet", schwer=True)                # ein neuer merkt sich hinter dem vorgezogenen
        self.assertEqual(betrieb.gemerkte(self.con)[d], c)

    def test_zweimal_vorziehen_der_juengste_vorgezogene_wartet(self):
        a, b, c = (self.start("Eins", "A", f"Lauf {i}", schwer=True) for i in range(3))
        betrieb.lauf_vorziehen(self.con, self.p["Eins"], "Chef", b)
        betrieb.lauf_vorziehen(self.con, self.p["Eins"], "Chef", c)                   # zuletzt vorgezogen = höchster Rang
        self.assertEqual(betrieb.gemerkte(self.con), {a: c, b: c})



class NachtlaufNurOhneNachtBuendel(unittest.TestCase):
    """(3) D3038 Zeile 19: der volle Testlauf der Nacht auf main lief doppelt – seit A2438 rechnet das Nacht-Bündel schon alle
    Klick-Tests. Er rechnet nur noch in Nächten ohne Nacht-Bündel; ist das Bündel fällig und hat es Pakete, wartet er."""

    def setUp(self):
        from tests.test_nachtlauf_klick import Basis
        self.b = Basis()
        Basis.setUp(self.b)
        self.addCleanup(self.b.doCleanups)
        self.con, self.pid = self.b.con, self.b.pid
        k = mock.patch.object(buendel_zusammensetzen, "kandidaten", lambda con, pid: [])
        k.start()
        self.addCleanup(k.stop)

    def jetzt(self, h, m=0):
        import datetime
        return datetime.datetime(2026, 12, 2, h, m).astimezone()

    def buendel_angestossen(self, h):
        import datetime
        t = self.jetzt(h).astimezone(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        with db.schreiben(self.con):
            db.einfuegen(self.con, "plan_ereignis", projekt_id=self.pid, zeit_utc=t, von="AMW", art=buendel_auslieferung.ART,
                         text=json.dumps({"schritt": "angestossen", "art": "nacht"}))

    def test_ohne_nacht_buendel_rechnet_er(self):
        from amw import nachtlauf
        self.assertTrue(nachtlauf.faellig(self.con, self.pid, self.jetzt(2, 30)))

    def test_nach_einem_nacht_buendel_nicht(self):
        from amw import nachtlauf
        self.buendel_angestossen(2)
        self.assertFalse(nachtlauf.faellig(self.con, self.pid, self.jetzt(2, 30)))
        self.assertFalse(nachtlauf.faellig(self.con, self.pid, self.jetzt(4, 52)))

    def test_buendel_vom_vortag_zaehlt_nicht(self):
        from amw import nachtlauf
        import datetime
        t = (self.jetzt(2) - datetime.timedelta(days=1)).astimezone(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        with db.schreiben(self.con):
            db.einfuegen(self.con, "plan_ereignis", projekt_id=self.pid, zeit_utc=t, von="AMW", art=buendel_auslieferung.ART,
                         text=json.dumps({"schritt": "angestossen", "art": "nacht"}))
        self.assertTrue(nachtlauf.faellig(self.con, self.pid, self.jetzt(2, 30)))

    def test_buendel_faellig_mit_paketen_er_wartet(self):
        from amw import nachtlauf
        with mock.patch.object(buendel_zusammensetzen, "kandidaten", lambda con, pid: [{"id": 1}]):
            self.assertFalse(nachtlauf.faellig(self.con, self.pid, self.jetzt(2, 1)))



class PruefungCNutztKurztest(unittest.TestCase):
    """(12) Prüfung C (A2054) rechnete im Projekt AMW eine feste Auswahl (pruefung_c.REGRESSION) – jetzt den Kurztest dieser Änderung
    gegen den merge-base. Ein eigener regression_befehl eines Projekts bleibt, „aus“ bleibt aus."""

    def test_amw_ohne_eigene_einstellung_kurztest(self):
        from amw import fensterpruefung, pruefung_c
        b = fensterpruefung.regression({"regression": pruefung_c.REGRESSION}, "abc1234")
        self.assertIn("-m amw.testlauf --kurz --basis abc1234", b)

    def test_eigener_befehl_und_aus_bleiben(self):
        from amw import fensterpruefung
        self.assertEqual(fensterpruefung.regression({"regression": "npm test"}, "abc1234"), "npm test")
        self.assertIsNone(fensterpruefung.regression({"regression": None}, "abc1234"))

    def test_ohne_basis_wie_bisher(self):
        from amw import fensterpruefung, pruefung_c
        self.assertEqual(fensterpruefung.regression({"regression": pruefung_c.REGRESSION}, ""), pruefung_c.REGRESSION)



from tests import test_a2082_abschlusslage  # noqa: E402 – Grund der Abschluss-Tests


class MeilensteinGesamttestNachts(test_a2082_abschlusslage.Grund):
    """(14) Der automatische Gesamttest eines Meilensteins (A2029) startet nicht mehr selbst (tagsüber belegte er den Rechner) – der
    Meilenstein schließt mit dem nächsten grünen Nacht-Volltest auf genau dem ausgelieferten Stand (_vorhandener, A2093). Ohne
    Nachtlauf im Projekt wie bisher; von Hand vorgelegt (erneut) startet er sofort."""

    def setUp(self):
        super().setUp()
        from amw import abschluss, freigabereif, nachtlauf
        self.abschluss, self.gestartet = abschluss, []
        for ziel, name, wert in ((abschluss, "STARTER", lambda pid, bid, eid: self.gestartet.append(eid) or 4711),
                                 (nachtlauf, "an", lambda con, pid: True),
                                 (freigabereif, "_gesamtlauf_befehl", lambda con, pid, amw: "python -X utf8 -m amw.testlauf"),
                                 (abschluss.kern, "projekt_ordner", lambda con, pid: "F:/projekt")):
            p = mock.patch.object(ziel, name, wert)
            p.start()
            self.addCleanup(p.stop)

    def bereit(self, gruen=None, erneut=False):
        with mock.patch.object(self.abschluss, "_vorhandener", return_value=gruen):
            return self.abschluss.vor_bereit(self.con, self.pid, self.b(), self.jetzt(), erneut=erneut)

    def test_ohne_gruenen_nacht_volltest_wartet_er(self):
        self.assertEqual(self.bereit(), "nacht")
        self.assertEqual(self.gestartet, [])

    def test_gruener_nacht_volltest_da(self):
        self.assertEqual(self.bereit(gruen={"lauf": 5832, "rc": 0}), "pruefung")
        self.assertEqual(len(self.gestartet), 1)

    def test_ohne_nachtlauf_wie_bisher(self):
        from amw import nachtlauf
        with mock.patch.object(nachtlauf, "an", lambda con, pid: False):
            self.assertEqual(self.bereit(), "pruefung")

    def test_von_hand_vorgelegt_wartet_auch(self):
        self.assertEqual(self.bereit(erneut=True), "nacht")                             # Paket 2715: tagsüber kein Gesamtlauf, auch von Hand


if __name__ == "__main__":
    unittest.main()
