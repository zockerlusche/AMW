"""A2028: Hinweise an den Planer und „Überarbeiten lassen“ – für den Grobplan und den Plan je Thema; jede Fassung bleibt,
Änderungen gegenüber der vorigen sind markiert, der Verlauf zeigt die Hinweise."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import contextlib
import copy
import io
import json
import os
import tempfile
import unittest
from unittest import mock

from amw import arbeiter, db, grobplan, kern, planhinweis, themen, verlauf

PLAN = {"meilensteine": [{"schluessel": "M1", "titel": "Anmelden online", "endet_mit": "vorfuehrung"}],
        "pakete": [{"schluessel": "P1", "meilenstein": "M1", "titel": "Anmeldung mit Firmen-Konto", "auftrag": "SSO bauen.",
                    "groesse": "M", "art": "sicherheit", "ausfuehrung": "agent", "interaktiv_grund": "gesperrter Bereich", "fertig_quelle": "release"},
                   {"schluessel": "P2", "meilenstein": "M1", "titel": "Abmelden", "auftrag": "Knopf.",
                    "groesse": "S", "art": "oberflaeche", "ausfuehrung": "agent", "interaktiv_grund": "Oberfläche", "fertig_quelle": "commit"}]}


def grob(tid, **mehr):
    d = {"befunde": [], "fragen": [], "meilensteine": [
        {"schluessel": "M1", "titel": "Anmelden", "ziel": f"TH{tid}", "themen": [f"TH{tid}"], "fertig_wenn": "vorgeführt",
         "endet_mit": "vorfuehrung", "nach": [], "gleichzeitig": [], "aufwand": "M"}]}
    d.update(mehr)
    return d


class Grund(unittest.TestCase):
    def setUp(self):
        self.ordner = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.ordner.cleanup)
        u = mock.patch.dict(os.environ, {"AMW_DB": os.path.join(self.ordner.name, "amw.db")})
        u.start()
        self.addCleanup(u.stop)
        os.environ.pop("AMW_PLANER_AUS", None)
        self.con = db.anlegen(os.environ["AMW_DB"])
        self.addCleanup(self.con.close)
        with db.schreiben(self.con):
            self.pid = db.einfuegen(self.con, "projekt", name="Produkt", angelegt_utc=db.jetzt())
        kern.agent_neu(self.con, self.pid, "TL", rolle="lead")
        kern.agent_neu(self.con, self.pid, "CC1")
        from amw import schalter
        with db.schreiben(self.con):
            schalter._setzen(self.con, self.pid, "an")
        self.gestartet = []
        p = mock.patch.object(grobplan, "STARTER", lambda pid, fassung: self.gestartet.append(("grob", fassung)) or 1)
        p.start()
        self.addCleanup(p.stop)
        self.tid = themen.neu(self.con, self.pid, "TL", "Anmeldung", pfleger="CC1")
        themen.pflegen(self.con, self.pid, "CC1", self.tid, "Anmelden mit Firmen-Konto.")
        themen.freigeben(self.con, self.pid, kern.ENTWICKLER, self.tid)

    def befehl(self, *args, von="TL"):
        from amw import cli
        aus = io.StringIO()
        with contextlib.redirect_stdout(aus):
            rc = cli.main(["thema", *args, "--projekt", "Produkt", "--von", von])
        return rc, aus.getvalue()


class Hinweise(Grund):
    def test_nur_der_grobplan(self):
        """A2950: Pläne je Thema gibt es nicht mehr – Hinweise und Überarbeiten nur für den Grobplan."""
        for tun in (lambda: planhinweis.hinweis(self.con, self.pid, "TL", f"TH{self.tid}", "Passkey auch"),
                    lambda: planhinweis.hinweis(self.con, self.pid, "TL", self.tid, "Passkey auch"),
                    lambda: planhinweis.ueberarbeiten(self.con, self.pid, "TL", f"TH{self.tid}"),
                    lambda: planhinweis.offene(self.con, self.pid, f"TH{self.tid}")):
            with self.assertRaisesRegex(kern.AmwFehler, "Pläne je Thema gibt es nicht mehr"):
                tun()
        with self.assertRaisesRegex(kern.AmwFehler, "noch keinen Grobplan"):
            planhinweis.hinweis(self.con, self.pid, "TL", "grob", "Passkey auch")
        self.assertEqual(self.gestartet, [])


class Grobplan(Grund):
    def setUp(self):
        super().setUp()
        grobplan.abschliessen(self.con, self.pid, kern.ENTWICKLER)
        grobplan.entwurf_eintragen(self.con, self.pid, 1, json.dumps(grob(self.tid)))

    def test_nur_mensch_lead_co_und_gueltige_karte(self):
        with self.assertRaisesRegex(kern.AmwFehler, "der Mensch, der Lead und der Co-Entwickler"):
            planhinweis.hinweis(self.con, self.pid, "CC1", "grob", "x")
        for bezug, text in (("Q1", "x"), (None, "  ")):
            with self.assertRaises(kern.AmwFehler):
                planhinweis.hinweis(self.con, self.pid, "TL", "grob", text, bezug)
        with self.assertRaises(kern.AmwFehler):
            planhinweis.hinweis(self.con, self.pid, "TL", "irgendwas", "x")
        with self.assertRaisesRegex(kern.AmwFehler, "Keine offenen Hinweise"):
            planhinweis.ueberarbeiten(self.con, self.pid, "TL", "grob")
        planhinweis.hinweis(self.con, self.pid, kern.ENTWICKLER, "grob", "Passkey auch", "m1")
        h = planhinweis.offene(self.con, self.pid, "grob")
        self.assertEqual([(x["von"], x["bezug"], x["text"]) for x in h], [(kern.ENTWICKLER, "M1", "Passkey auch")])

    def test_hinweis_ueberarbeiten_neue_fassung_markiert(self):
        planhinweis.hinweis(self.con, self.pid, kern.ENTWICKLER, "grob", "Anmelden ist größer – L", "M1")
        self.assertIn("Grobplan Fassung 2: Planer (opus) angestoßen",
                      planhinweis.ueberarbeiten(self.con, self.pid, kern.ENTWICKLER, "grob") or "")
        gesehen = {}

        def laufen(p, auftrag, *_a, **_k):
            gesehen["auftrag"], gesehen["dateien"] = auftrag, sorted(os.listdir(p["klon"]))
            d = grob(self.tid)
            d["meilensteine"][0]["aufwand"] = "L"
            return {"rc": 0, "ergebnis": {"result": json.dumps(d), "total_cost_usd": 0.5}}
        with mock.patch.object(arbeiter, "laufen", side_effect=laufen):
            grobplan.ausfuehren(self.con, self.pid, 2)
        self.assertIn("ÜBERARBEITEN", gesehen["auftrag"])
        self.assertIn("hinweise.md", gesehen["dateien"])
        self.assertEqual([f["fassung"] for f in grobplan.fassungen(self.con, self.pid)], [1, 2])
        rc, aus = self.befehl("grobplan")
        self.assertIn("Änderungen gegenüber Fassung 1:", aus)
        self.assertIn("~ geändert: Meilenstein „Anmelden“ (aufwand)", aus)
        rc, aus = self.befehl("grobplan", "--fassung", "1")
        self.assertNotIn("Änderungen gegenüber", aus)                        # Fassung 1 hat keine davor
        weg = [e["text"] for e in verlauf.projektweg(self.con, self.pid)]
        self.assertIn("Hinweis an den Planer – Grobplan, zu M1: Anmelden ist größer – L", weg)


class Vergleich(unittest.TestCase):
    def test_ueber_titel_nicht_schluessel(self):
        alt = copy.deepcopy(PLAN)
        neu = copy.deepcopy(PLAN)
        neu["pakete"][0]["schluessel"], neu["pakete"][1]["schluessel"] = "P2", "P1"     # nur umnummeriert
        v = planhinweis.vergleich(alt, neu)
        self.assertEqual(v["pakete"], {"neu": [], "geaendert": [], "entfallen": []})
        self.assertEqual(planhinweis.zeilen(alt, neu, "Fassung 1"), [])


if __name__ == "__main__":
    unittest.main()
