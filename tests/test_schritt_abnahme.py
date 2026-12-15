"""A2942 (TH200 H, I): Daten für Schritt 5 Abnahme und Archiv – Karte mit Prüfanleitung, eine Zeile „geprüft“, Knöpfe nur nach Lage,
Archiv „Abgenommen (n)“ mit wann/von und „ohne Abnahme“, Seitenfenster mit „Abnahme zurücknehmen“ nur am abgenommenen Meilenstein."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import json
import unittest

from amw import abnahme_frist, abnahme_ruecksprung, abschluss, db, kern, planansicht, planung, schritt_abnahme, verknuepfung
from tests import test_a2029_abschluss as a2029


class Grund(a2029.Grund):
    def setUp(self):
        super().setUp()
        for tid in (self.t1, self.t2):
            if tid not in [t["thema_id"] for t in verknuepfung.themen_meilenstein(self.con, self.m)]:
                verknuepfung.meilenstein_verknuepfen(self.con, self.m, tid, "TL")
        with db.schreiben(self.con):
            self.con.execute("UPDATE aufgabe SET hinweis = 'Anmelden mit Firmenkonto' WHERE id = ?", (self.a1,))

    def bereit(self):
        self.runde()
        e = abschluss.eintragen(self.con, self.pid, self.m, self.stand(), {"lauf": 7, "rc": 0, "befehl": "python -m unittest"}, self.urteil())
        self.assertTrue(e["ok"])
        self.runde()

    def abnehmen(self, bid=None):
        planung.bogen_status(self.con, self.pid, kern.ENTWICKLER, bid or self.m, "fertig", erzwingen=True, automatik=True)
        with db.schreiben(self.con):
            db.einfuegen(self.con, "plan_ereignis", projekt_id=self.pid, zeit_utc="2026-12-14T10:00:00Z", von=kern.ENTWICKLER,
                         art=planansicht.FREI, bogen_id=bid or self.m, text=json.dumps({"bogen": bid or self.m, "art": "abschluss", "an": True}))


class Karte(Grund):
    def test_ohne_pruefung_keine_karte(self):
        self.assertEqual(schritt_abnahme.daten(self.con, self.pid)["karten"], [])

    def test_karte_mit_anleitung_geprueft_und_knoepfen(self):
        self.bereit()
        k, = schritt_abnahme.daten(self.con, self.pid)["karten"]
        self.assertEqual(k["bogen"], self.m)
        self.assertEqual([t["id"] for t in k["themen"]], [t["thema_id"] for t in verknuepfung.themen_meilenstein(self.con, self.m)])
        self.assertEqual(k["geprueft"], {"test": True, "konzept": True})
        self.assertEqual(k["anleitung"], abnahme_ruecksprung.pruefanleitung(self.con, self.pid, self.m))
        self.assertIn("Anmelden mit Firmenkonto", [p["was"] for p in k["anleitung"]])
        self.assertEqual(k["lage"], "abnehmbar")
        self.assertEqual(k["knoepfe"], ["abnehmen", "nachbessern", "zurueckrollen"])
        self.assertNotIn("ansehen", k["knoepfe"])                                           # Lead #49764: nicht gebaut

    def test_haengt_kein_abnehmen(self):
        self.bereit()
        abnahme_frist.haengen(self.con, self.pid, "TL", self.m, "Vorführung am Gerät", "kein Gerät da", "CC1", "2026-12-20T10:00:00Z")
        k, = schritt_abnahme.daten(self.con, self.pid)["karten"]
        self.assertEqual(k["lage"], "haengt")
        self.assertNotIn("abnehmen", k["knoepfe"])
        self.assertEqual(k["haengt"][0]["punkt"], "Vorführung am Gerät")

    def test_nicht_erfuellt_keine_karte(self):
        """TH200 G7: Nacharbeit → zurück nach 4 – ein nicht erfülltes Ergebnis zeigt keine Abnahme-Karte."""
        self.runde()
        abschluss.eintragen(self.con, self.pid, self.m, self.stand(), {"lauf": 7, "rc": 1, "befehl": "python -m unittest"}, self.urteil(erfuellt=(False, True)))
        self.runde()
        self.assertEqual(schritt_abnahme.daten(self.con, self.pid)["karten"], [])

    def test_geprueft_eine_zeile(self):
        g = schritt_abnahme._geprueft
        self.assertEqual(g({"pruefung": None}), {"test": None, "konzept": None})
        p = {"test": {"befehl": "x", "rc": 1}, "themen": [{"erfuellt": True}, {"erfuellt": False}], "ziel": {"erfuellt": True}, "fehler": False}
        self.assertEqual(g({"pruefung": p}), {"test": False, "konzept": False})
        p = {"test": {}, "themen": [{"erfuellt": True}], "ziel": {"erfuellt": True}, "fehler": False}
        self.assertEqual(g({"pruefung": p}), {"test": None, "konzept": True})                # kein Gesamttest eingestellt
        self.assertEqual(g({"pruefung": {**p, "fehler": True}})["konzept"], False)


class Archiv(Grund):
    def test_abgenommen_mit_wann_und_von(self):
        self.abnehmen()
        d = schritt_abnahme.daten(self.con, self.pid)
        self.assertEqual(d["n"], 1)
        a, = d["archiv"]
        self.assertEqual((a["bogen"], a["wann"], a["von"], a["ohne_abnahme"]),
                         (self.m, "2026-12-14T10:00:00Z", kern.entwickler_name(self.con, self.pid), False))
        self.assertEqual(d["karten"], [])

    def test_alter_weg_ohne_abnahme(self):
        planung.bogen_status(self.con, self.pid, kern.ENTWICKLER, self.m, "fertig", erzwingen=True, automatik=True)
        a, = schritt_abnahme.daten(self.con, self.pid)["archiv"]
        self.assertTrue(a["ohne_abnahme"])
        self.assertIsNone(a["von"])
        self.assertTrue(a["wann"])

    def test_neueste_zuerst(self):
        m2 = planung.bogen_neu(self.con, self.pid, "TL", "Zweiter", ziel=f"TH{self.t1}", abnahme="Vorführung", thema=f"TH{self.t1}")
        self.abnehmen()
        planung.bogen_status(self.con, self.pid, kern.ENTWICKLER, m2, "fertig", erzwingen=True, automatik=True)
        with db.schreiben(self.con):
            db.einfuegen(self.con, "plan_ereignis", projekt_id=self.pid, zeit_utc="2026-12-15T10:00:00Z", von=kern.ENTWICKLER,
                         art=planansicht.FREI, bogen_id=m2, text=json.dumps({"bogen": m2, "art": "abschluss", "an": True}))
        self.assertEqual([a["bogen"] for a in schritt_abnahme.daten(self.con, self.pid)["archiv"]], [m2, self.m])


class Fenster(Grund):
    def test_zuruecknehmen_nur_am_abgenommenen(self):
        f = schritt_abnahme.fenster(self.con, self.pid, self.m)
        self.assertFalse(f["zuruecknehmen"])
        self.assertIsNone(f["abgenommen"])
        self.abnehmen()
        f = schritt_abnahme.fenster(self.con, self.pid, self.m)
        self.assertTrue(f["zuruecknehmen"])
        self.assertEqual(f["abgenommen"]["wann"], "2026-12-14T10:00:00Z")
        self.assertEqual([v["was"] for v in f["verlauf"]], ["abgenommen"])

    def test_verlauf_mit_zuruecknehmen_und_ruecksprung(self):
        self.abnehmen()
        planansicht.abnahme_zuruecknehmen(self.con, self.pid, kern.ENTWICKLER, self.m, "Knopf fehlt")
        abnahme_ruecksprung.einordnen(self.con, self.pid, "TL", self.m, "falsch_geschnitten", "zu groß geschnitten")
        f = schritt_abnahme.fenster(self.con, self.pid, self.m)
        self.assertEqual([v["was"] for v in f["verlauf"]], ["abgenommen", "zurueck", "zurueckgenommen", "ruecksprung"])
        self.assertEqual(f["verlauf"][-1]["art"], "falsch_geschnitten")
        self.assertEqual(f["verlauf"][2]["grund"], "Knopf fehlt")
        self.assertFalse(f["zuruecknehmen"])                                                # läuft wieder
        self.assertIsNone(f["abgenommen"])

    def test_unbekannter_meilenstein(self):
        with self.assertRaises(kern.AmwFehler):
            schritt_abnahme.fenster(self.con, self.pid, 9999)


if __name__ == "__main__":
    unittest.main()
